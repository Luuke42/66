# Order 66: Fall of the Temple (v1.10.0) — Destruction Assets, Burning Wreckage & Real-Time Fire VFX Specification

**Document Status:** Implementation-Ready Technical Art & Environment Blueprint  
**Target Version:** `v1.10.0` (Godot 4.8 Forward+ / Mobile Vulkan · Blender 5.3.1 · Jolt Physics)  
**Target Hardware Budgets:** NVIDIA GeForce GTX 1650 (4 GB VRAM @ 1600×900) & Meta Quest 3 Standalone (72 Hz, Mobile Vulkan, ETC2/ASTC)  
**Quality Gate:** `AGENTS.md` Film-Reference *Star Wars: Episode III – Revenge of the Sith* (Order 66 Temple Siege)  
**Coordinate Convention:** Blender Z-up `(x, y, z)` → glTF 2.0 / Godot Y-up `(x, z, -y)`; all grounded props rest flush at Blender `Z = 0.000 m` (Godot `Y = 0.000 m`).

---

## Table of Contents

1. [Visual Critique of Current Assets & Fire VFX](#1-visual-critique-of-current-assets--fire-vfx)
2. [Full Redesign Specs for Existing 3 Destruction Props](#2-full-redesign-specs-for-existing-3-destruction-props)
3. [3 NEW Iconic Order 66 Burning & Wreckage Hero GLBs](#3-3-new-iconic-order-66-burning--wreckage-hero-glbs)
4. [Architectural Breach Rubble Overhaul (`bm_add_breach_rubble`)](#4-architectural-breach-rubble-overhaul-bm_add_breach_rubble)
5. [Real-Time Multi-Layer Fire VFX Overhaul (`vfx_manager.gd` + `fire_embers.gdshader`)](#5-real-time-multi-layer-fire-vfx-overhaul-vfx_managergd--fire_embersgdshader)
6. [Blender Audit Render Checklist (`_renders/wpn_destruction_sheet.png`)](#6-blender-audit-render-checklist-_renderswpn_destruction_sheetpng)

---

## 1. Visual Critique of Current Assets & Fire VFX

Audited directly from `_renders/wpn_props_sheet.png`, `_renders/godot/17_grand_hall_entrance_battle.png`, `_renders/godot/07_terrace_coruscant_venator.png`, `_renders/godot/03_grand_hall_battle.png`, `_renders/godot/04_archives_blue_glow.png`, and source builders (`build_weapons_props.py`, `build_temple_map.py`, `vfx_manager.gd`, `fire_embers.gdshader`).

### 1.1 Existing Prop Defects (`wpn_props_sheet.png` & In-Engine Renders)

| Asset / System | Current Metrics | Observed Visual Defects | Root Cause in Source Code |
|---|---|---|---|
| **`burning_debris.glb`** (Sheet Tile 11) | `2.13 × 1.34 × 0.90 m` · `3,308 tris` · `2.14 MB` · `512px` PBR | Reads as a **flat grey clay pancake / volcano mound** with a bright orange-yellow triangle peeking out of the center. The 6 masonry blocks look like uniformly leaning rectangular bricks; the two thin girders read as straight toothpicks; the 11 rim chunks read as uniform pebble dice. | `build_burning_debris()` builds a radially symmetric elliptical dome (`m_rings` to `z=0.36m`) with a hard material ring cutoff (`k <= 3` → `mat_ember`), 3 squashed icospheres (`Debris_EmberCore`), flat-shaded `smooth=False` boxes (`bm_add_beveled_box`), and un-buckled thin I-beams (`0.13 × 0.16 m`) with zero rebar, gussets, cornice relief, or conduits. |
| **`broken_pillar_drum.glb`** (Sheet Tile 4, `03_grand_hall_battle.png`, `17_grand_hall_entrance_battle.png`) | `1.11 × 1.09 × 1.10 m` · `5,500 tris` · `1.42 MB` · `512px` PBR | **Severe material & architectural mismatch with Grand Hall pillars:** standing columns in `03_grand_hall_battle.png` are glossy crimson-burgundy veined porphyry (`R=0.72m`) wrapped in dark pewter-bronze base drums (`R=0.86m`) with a 33° angled verdigris-rimmed collar. The prop is a narrow pale grey-taupe Greek column (`R=0.43m`) with a thin bright-brass belt. Its top break is a **smooth wavy pie-wedge pinch** lacking brittle shear steps, hollow core, or rebar. Base rubble chunks look like 5 disconnected boxy cubes. | `build_broken_pillar_drum()` uses `tone="taupe"` instead of crimson porphyry, `base_r=0.43`, 3 concentric `cap_rings` joined to a single pole vertex `ctr_v` (creating radial pinch artifacts), zero internal rebar or blaster-bolt craters, and 5 flat-shaded `segments=1` stretched cubes (`PillarDrum_Rubble`) placed around an undamaged circular plinth. |
| **`temple_debris_chunks.glb`** (Sheet Tile 13, `ForceGripAura`) | `0.87 × 0.52 × 0.16 m` (array) · `2,026 tris` · `1.33 MB` · `512px` PBR | All 6 chunks look like **identical pale-grey convex river pebbles** with near-zero visual silhouette or material variety when tumbling in `ForceGripAura` (12 orbiting instances). | `build_temple_debris_chunks()` runs `bmesh.ops.bisect_plane` (`n_cuts=14..17`) on plain cubes with only 3 nearly identical light stone tones (`cream`/`taupe`/`fracture`). Pure convex half-space cuts cannot produce concave Temple cornice steps, fluted porphyry arcs, inlaid bronze plates, rebar stubs, or molten ember veins. |

### 1.2 Breach Rubble Defects (`17_grand_hall_entrance_battle.png`, `07_terrace_coruscant_venator.png`)

- **Faceted grey dome mounds:** `bm_add_breach_rubble()` Step 1 spawns `bmesh.ops.create_icosphere(subdivisions=3)` flattened at `z < 0` with identical `2.05 × 1.65` radial extents. Between slabs, the repeating grey polyhedral mound is clearly visible along the breach apron and exterior terrace foreground.
- **Repeated pillowy grey blocks:** `_bm_add_fractured_block()` bevels a cube and then adds random `±10%` vertex jitter to *all* vertices including bevel strips, turning crisp architectural masonry into lumpy grey pillows. On the dark wet-stone terrace (`07_terrace_coruscant_venator.png`), the pale `mat_marble=8` blocks stick out sharply without a dark carbonized ash skirt grounding them to the wet basalt floor.
- **Intact barrel-like column cylinders & flat rectangular bars:** Step 3 drops an undamaged flat-capped `bm_add_cylinder` with an unbroken collar ring on every `idx % 2 == 0` cluster; Step 4 pokes out 3 straight `0.07 × 0.09 m` rectangular `bm_add_box` sticks instead of flanged I-beams, stepped cornices, or bent rebar.

### 1.3 Real-Time Fire VFX Defects (`17_grand_hall_entrance_battle.png`, `07_terrace_coruscant_venator.png`, `15_exterior_processional_pad.png`)

- **Identical symmetric "campfire cone" billboards:** Every fire in both interior and exterior shots is a single vertical `QuadMesh(1.48, 2.08)` with symmetric horizontal falloff (`abs((uv.x + warp*0.38) - 0.5) * 2.0`), reading immediately as a flat triangular sticker.
- **Synchronized animation phase across all 16 fires:** `fire_embers.gdshader` drives scrolling strictly from global `TIME * speed` with **zero per-instance phase seed**, so neighboring breach fires pulse in unison.
- **Additive neon-peach blowout & floating base seam:** `blend_add` at `intensity = 2.35` clips highlights to a washed-out neon peach-white triangle with no dark crimson-soot silhouette edge, and `vertical_fade = smoothstep(0.0, 0.14, uv.y)` leaves an abrupt gap between the rubble crest and the flame card because there is **no grounded glowing ember bed**.
- **Pale orange cotton smoke instead of *Episode III* dark oil soot:** `FireSmoke` spawns warm orange (`Color(0.85, 0.36, 0.12, 0.62)`) with `underglow_strength = 0.85` and never reaches dense dark soot-black (`albedo ~0.04–0.07`) above the flame tips.
- **Unused layout metadata & zero wind shear:** `temple_layout.json` defines `radius`, `intensity`, and `smoke` (`false` on `fire_gh_north_w` and `fire_council_bridge`), yet `temple_level.gd` currently passes only `scale = intensity`, ignoring `smoke` and `radius`. Flames stand rigidly vertical even on the storm-swept exterior terrace.

---

## 2. Full Redesign Specs for Existing 3 Destruction Props

All 3 existing GLBs in `assets/environment/props/` are rebuilt in `tools/blender/build_weapons_props.py` with **1024×1024 procedural PBR maps** (packed JPEG Base Color @ quality 90 + PNG Normal / Roughness / Metallic / Emissive), **>= 24 segments** for every curved profile (48 segs for hero drums/aprons), crisp 2-segment chamfers, smooth shading + `EdgeSplit`, and exact grounding at Blender `Z = 0.000 m`.

### 2.1 `burning_debris.glb` — Shattered Temple Breach Wreckage & Molten Slag Pit

- **Filename:** `assets/environment/props/burning_debris.glb`
- **Target Dimensions (Blender X × Y × Z):** `2.40 m (W) × 1.65 m (D) × 1.18 m (H)` (Godot: `2.40 W × 1.18 H × 1.65 D`)
- **Grounding & Anchors:** Bottom apron perimeter locked strictly to `Z = 0.000 m` (zero floating vertices, zero downward poke). Export empty marker `FireAnchor` at Blender `(0.00, -0.05, 0.26)` → Godot `(0.00, 0.26, 0.05)` so fire emitters align inside the molten pocket.
- **Gameplay Tuning (`scripts/world/temple_level.gd`):**
  - `PROP_MASS_TABLE["burning_debris"] = 38.0` (heavy Force-throwable wreckage; sits between `republic_crate_tall` 38 kg and `holo_table` 44 kg)
  - `PROP_FALLBACK_SIZES["burning_debris"] = Vector3(2.30, 1.05, 1.55)`
  - `COVER_PROP_TYPES`: Keep enabled (flanks `0.68–0.85 m` vaultable; central masonry crest `1.18 m` crouch cover)

#### Multi-Part Geometry Hierarchy (Root: `Burning_Debris`)

1. **`Debris_ScorchApron` (`Z = 0.000..0.32 m`, `~1,150 tris`)**
   - **No dome or sphere.** Build a 48-segment × 10-ring irregular blast skirt (`r_x = 1.20 m`, `r_y = 0.82 m`) modulated by 3rd/5th/7th harmonic outline noise (`±22%`).
   - Sculpt a **recessed central blast crater depression** centered at `(-0.12, -0.05)` dipping to `Z = 0.08 m`, ringed by a raised scorched berm (`Z = 0.26–0.32 m`), tapering along a concave 10° slope to `Z = 0.000 m` at the outer rim.
   - Smooth shading with `EdgeSplit(55°)`.

2. **`Debris_MoltenSlagBed` (`Z = 0.08..0.40 m`, `~1,800 tris`)**
   - Replace the 3 smooth icospheres with **7 interlocking Voronoi-bisected basaltic slag crusts** (`0.22–0.38 m` polygonal plates, `2`-seg bevel `0.008 m`) separated by deep `0.025–0.045 m` V-trough fissures sitting over a glowing sub-crust liner.
   - Nest **3 charred, splintered dark-walnut Temple ceiling coffer timbers** (`0.65–0.92 × 0.11 × 0.09 m`, beveled + jagged sheared ends with exposed glowing coal notches) wedged diagonally across the pit.

3. **`Debris_TempleCorniceSlabs` (`Z = 0.002..0.94 m`, `~4,400 tris`)**
   - **Hero Left Cornice Block (`0.96 × 0.54 × 0.44 m`, pitched `24°` overhanging crater):** Sculpted 3-step Coruscant Temple entablature molding (chamfered cyma + shadow reveal groove + flat fascia with recessed rectangular relief panel) on its intact face; opposite end cleaved with 5 `bmesh.ops.bisect_plane` cuts exposing rough fracture core (`mat_fracture`). Bevel `0.014 m` (`2` segs) on intact architectural edges, `0.008 m` (`2` segs) on cleavage ridges.
   - **Hero Right Balustrade Plinth Slab (`0.88 × 0.50 × 0.38 m`, pitched `-28°`):** Shattered Grand Hall walkway curb retaining an inlaid **beveled oxidized bronze runner strip** (`0.08 × 0.03 m` proud lip) snapped cleanly at an oblique `34°` break.
   - **Rear Arch Voussoir Wedge (`0.78 × 0.46 × 0.42 m`, tilted `38°` at rear crest):** Curved `24`-segment outer extrados arc + stepped bronze soffit trim, creating an iconic asymmetric high-back silhouette.
   - **2 Secondary Fractured Ashlar Slabs (`0.58 × 0.42 × 0.22 m`, `0.52 × 0.38 × 0.19 m`)** + **12 Voronoi-cleaved micro-spalls (`0.09–0.24 m`, `2`-seg `0.006 m` bevel, smooth + `EdgeSplit(38°)`)** grounded tightly at `Z >= 0.002 m`.

4. **`Debris_PorphyryDrumShard` (`Z = 0.01..0.44 m`, `~1,100 tris`)**
   - Quarter-arc shattered **crimson porphyry column shell** (`28` radial segments over a `115°` broken arc, `R_out = 0.38 m`, `R_in = 0.29 m`, length `0.56 m`, 5 concave flutes, jagged sheared rims) wedged into front-left flank `(-0.74, -0.34, 0.20)` to anchor visual continuity with the Grand Hall colonnade.

5. **`Debris_StructuralIBeamsAndRebar` (`Z = 0.14..1.18 m`, `~3,100 tris`)**
   - **2 Heavy Buckled Durasteel H/I-Beams:** True 12-point flanged I-section (`0.14 × 0.17 m`, `flange = 0.022 m`, `web = 0.018 m`, `0.004 m` flange chamfers), swept across `20` lengthwise stations with a localized **plastic compression kink/crimp** (`32°` bend + `0.75 rad` twist) rising to `Z = 1.18 m` (primary) and `Z = 0.94 m` (secondary). Mount **2 riveted L-angle steel gusset plates** at the base/mid-web with **16 beveled 12-segment hex bolt heads** and jagged torn flange ends.
   - **6 Bent Durasteel Rebar Rods (`Ø0.022 m`, `24`-segment circular profile, `8` spine stations):** Protruding `0.24–0.46 m` directly out of the fractured cornice & balustrade masonry cores, curving organically with sheared oblique tips.

6. **`Debris_BronzeFriezeAndConduits` (`Z = 0.04..0.52 m`, `~1,650 tris`)**
   - **1 Buckled Antique-Bronze Wall Frieze Plate (`0.54 × 0.32 × 0.032 m`):** Stepped bevel frame (`0.008 m`) with recessed Jedi geometric double-chevron channels, heat-warped `14°` and half-buried in the right berm.
   - **3 Torn Armored Power/Data Conduits (`24`-segment tubes, `Ø0.038 m` and `Ø0.026 m`):** Ribbed compression collar rings (`24` segs) + 5 splayed bare-copper core strands (`24` segs, `Ø0.008 m`) curling near the molten pit rim.

#### PBR Texture Suite (1024×1024 Packed Maps)

| Material Slot | Base Color (Linear sRGB Range) | Roughness | Metallic | Normal / Emissive Notes |
|---|---|---|---|---|
| `Mat_Debris_ScorchedTravertine` | Warm travertine `(0.58, 0.53, 0.46)` → blast soot `(0.04, 0.038, 0.036)` | `0.42–0.95` | `0.00` | Multi-octave veined stone + pitted blast crater normal (`strength=3.0`) |
| `Mat_Debris_PorphyryFracture` | Deep crimson porphyry `(0.28, 0.075, 0.065)` / fracture core `(0.44, 0.40, 0.36)` | `0.28–0.94` | `0.00` | High-relief crystalline fracture strata normal (`strength=4.4`) |
| `Mat_Debris_ScorchedDurasteel` | Dark gunmetal `(0.14, 0.15, 0.17)` + heat-oxidized rust edge `(0.34, 0.18, 0.10)` | `0.26–0.88` | `0.18–0.90` | Brushed steel grain + rivet seam normal (`strength=2.4`) |
| `Mat_Debris_CharredBronze` | Antique bronze `(0.54, 0.40, 0.21)` + verdigris `(0.16, 0.25, 0.21)` + copper `(0.72, 0.36, 0.18)` | `0.24–0.86` | `0.25–0.92` | Anisotropic brushed relief + soot mask |
| `Mat_Debris_MoltenSlag` | Matte black charcoal `(0.035, 0.032, 0.030)` + incandescent seams | `0.38–0.96` | `0.00` | Deep Voronoi-ridge fissures: cherry `(0.85, 0.08, 0.01)` → orange `(1.0, 0.30, 0.03)` → gold `(1.0, 0.86, 0.36)`, `emission_strength=6.8` |

- **Budget:** `11,500–15,500 tris` (target `~13,200 tris`) · **`2.2–3.1 MB` GLB** (hard cap `<= 4.5 MB`).

---

### 2.2 `broken_pillar_drum.glb` — Sheared Grand Hall Crimson Porphyry & Pewter-Bronze Column Drum

- **Filename:** `assets/environment/props/broken_pillar_drum.glb`
- **Target Dimensions (Blender X × Y × Z):** `1.36 m (W) × 1.32 m (D) × 1.18 m (H)` (Godot: `1.36 W × 1.18 H × 1.32 D`)
- **Design Intent:** Directly matches the standing Grand Hall cathedral columns (`build_temple_map.py` lines 2989–3072: crimson-burgundy veined porphyry shaft + dark brushed pewter-bronze collar with 33° helical tilt and subtle teal-slate verdigris bevel rim), ending the washed-out grey Greek-column look seen in `03_grand_hall_battle.png`.
- **Gameplay Tuning:** `PROP_MASS_TABLE["broken_pillar_drum"] = 68.0`, `PROP_FALLBACK_SIZES = Vector3(1.36, 1.18, 1.32)`, `COVER_PROP_TYPES`: Enabled.

#### Multi-Part Geometry Hierarchy (Root: `Broken_Pillar_Drum`)

1. **`PillarDrum_SteppedPlinth` (`Z = 0.000..0.24 m`, `48` radial segments, `~2,100 tris`)**
   - Multi-tier beveled Temple column plinth profile (`R = 0.62 → 0.54 m`), matching Grand Hall base silhouette.
   - **Blasted Front-Right Notch (`55°` arc chipped away):** Replace intact smooth rings across `θ ∈ [-55°, 0°]` with recessed jagged fracture facets exposing rough buff travertine under-bedding (`mat_fracture_core`).
   - Recessed dark pewter anchor collar (`Z = 0.04..0.11 m`) bolted with **12 beveled 12-segment hex anchor bolts** + 1 severed `24`-segment bronze floor conduit stub exiting at `Z = 0.05 m`.

2. **`PillarDrum_PorphyryShaft` (`Z = 0.22..1.18 m`, `48` radial segs × `22` vertical rings, `~3,600 tris`)**
   - True thick-walled outer porphyry casing (`R_out = 0.50 m`, `R_in = 0.415 m`, shell thickness `0.085 m`) with 16 subtle architectural flutes (`depth = 0.011 m`).
   - **3 Indented Blaster-Cannon Scorch Craters:** Displace vertices radially inward (`depth = 0.026–0.038 m`, diameter `0.16–0.22 m`) at `(θ = -28°, z = 0.52)`, `(θ = +118°, z = 0.68)`, `(θ = -112°, z = 0.44)` with raised chipped rim rings (`+0.008 m`) assigned scorched fracture material!
   - **Stepped Brittle Top Cleavage Rim (`Z = 0.72..1.18 m`):** Oblique shear plane (`Z` rising from `0.72 m` rear-right to `1.18 m` front-left) sculpted as **discrete terraced fracture steps** (quantized angular plateaus + sharp vertical cleavage risers) instead of a smooth sine wave, with an explicit beveled inner lip dropping `0.06 m` down to the recessed core!

3. **`PillarDrum_FracturedCoreAndRebar` (`Z = 0.66..1.16 m`, `~2,700 tris`)**
   - **Zero center-pole pinching.** Build the broken interior stone core from **5 overlapping Voronoi-bisected horizontal strata shelves** (`bmesh.ops.bisect_plane` + `0.006 m` 2-seg bevel) seated cleanly inside `R <= 0.42 m`, with jagged rocky stair-stepping following the outer shell shear.
   - **7 Exposed Bent Durasteel Rebar Rods (`Ø0.026 m`, `24`-seg profile, `7` bend stations):** Emerging from the fractured aggregate core at `R = 0.22–0.34 m`, bent outward `18°–52°`, rising `0.12–0.26 m` above the local stone rim. Two sheared tips carry a faint glowing cherry-orange slag highlight (`emission_strength = 2.8`) indicating fresh turbolaser/thermal-detonator shear.
   - **1 Central Severed Utility Conduit (`Ø0.13 m`, `28` segs, hollow wall `0.014 m`):** Protruding `0.11 m` obliquely from the core center with 4 curled copper wires (`24` segs) emerging from the darkened bore.

4. **`PillarDrum_HelicalBronzeCollar` (`48` arc segs, `285°` wrap, `28°` helical tilt, `~2,600 tris`)**
   - Thick multi-stepped **dark oxidized pewter-bronze collar** (`R = 0.502..0.554 m`, band height `0.26 m`) with bold upper & lower stepped trim flanges (`2` bevel segs), **24 recessed rivet studs**, and an explicit upper diagonal bevel ring assigned `Mat_Pillar_VerdigrisRim` (exact visual match to `GrandHall_Pillars`!).
   - Both torn ends (`u < 0.10`, `u > 0.90`) curl outward (`+0.048 m` peel) with jagged ripped metal thickness and expose a recessed dark-steel mounting channel bolted to the porphyry shaft beneath.

5. **`PillarDrum_BaseSpallRing` (`Z = 0.000..0.24 m`, `~1,400 tris`)**
   - Thin irregular scorched plaster-dust collar (`36` segs, `Z = 0.000..0.045 m`, radius `0.62–0.76 m`) hugging the floor seamlessly around the plinth, studded with **10 interlocking Voronoi-cleaved porphyry & travertine spall wedges** (`0.12–0.26 m`, `2`-seg `0.006 m` bevel) and **1 torn curved bronze collar fragment** (`24`-seg arc) resting beside the blasted plinth notch.

#### PBR Texture Suite (1024×1024 Packed Maps)

- `Mat_Pillar_CrimsonPorphyryScorched`: Deep satin-to-gloss crimson porphyry `(0.30, 0.065, 0.058)` with golden-ivory marble veins `(0.56, 0.42, 0.34)`, heavy blast-soot carbonization `(0.04, 0.038, 0.036)` around craters & top rim; roughness `0.24` (polished flank) → `0.90` (soot).
- `Mat_Pillar_FractureCore`: Rough chiseled warm travertine-aggregate concrete `(0.48, 0.44, 0.39)`; roughness `0.82–0.96`; sharp layered fracture normal (`strength=4.8`).
- `Mat_Pillar_PewterBronzeCollar`: Oxidized dark pewter-bronze `(0.24, 0.20, 0.15)`, metallic `0.88`, roughness `0.28–0.56` + dedicated `Mat_Pillar_VerdigrisRim` `(0.20, 0.31, 0.28)`, metallic `0.42`, roughness `0.52` ONLY on the helical upper bevel rim.
- `Mat_Pillar_DurasteelRebar`: Scorched dark steel `(0.16, 0.17, 0.19)`, metallic `0.86`, roughness `0.34–0.72` + subtle hot-tip emissive `(1.0, 0.26, 0.04)` @ `2.8` on sheared rebar tips.

- **Budget:** `10,500–14,500 tris` (target `~12,400 tris`) · **`1.9–2.8 MB` GLB** (hard cap `<= 4.5 MB`).

---

### 2.3 `temple_debris_chunks.glb` — 6 Distinct Multi-Material Architectural Chunks (Force Grip)

- **Filename:** `assets/environment/props/temple_debris_chunks.glb`
- **Runtime Contract (`scripts/vfx/force_grip_aura.gd`):**
  - `ForceGripAura._load_sculpted_debris_meshes()` scans all `MeshInstance3D` nodes inside the GLB and caches their `.mesh` resources into a 6-element pool, instancing 12 orbiting/tumbling shards (`mi.mesh = sculpted[i % sculpted.size()]`).
  - **Mandatory Export Structure:** Exactly **6 separated mesh objects** named `Chunk_01` through `Chunk_06`. Each mesh's local vertex centroid **MUST equal `(0.0, 0.0, 0.0)`** so telekinetic tumbling spins cleanly around true center of mass. Place the 6 object transforms in a non-overlapping `3 × 2` display grid (`X ∈ {-0.38, 0.00, +0.38}`, `Y ∈ {-0.22, +0.22}`, `Z = -min_local_z`) for studio contact-sheet inspection.

#### 6 Distinct Architectural Chunk Archetypes (`0.15–0.24 m` Extent)

| Node Name | Archetype & Silhouette | Dimensions (m) | Concave / Multi-Part Detail | Material Slots | Target Tris |
|---|---|---|---|---|---|
| **`Chunk_01`** | **Stepped Cream-Marble Cornice Corner** | `0.21 × 0.15 × 0.13` | 2-step concave cove + chamfered fillet molding intact on 1 corner; `10` Voronoi fracture cuts on back; recessed bronze inlay bead along crease | `Mat_Chunk_CreamMarble` + `Mat_Chunk_FractureCore` + `Mat_Chunk_AntiqueBronze` | `~1,050` |
| **`Chunk_02`** | **Fluted Crimson Porphyry Column Shard** | `0.18 × 0.16 × 0.12` | Curved outer arc (`24`-seg curvature) with **2 crisp concave column flutes** + sheared dark-pewter collar tab clinging to rim | `Mat_Chunk_CrimsonPorphyry` + `Mat_Chunk_FractureCore` + `Mat_Chunk_AntiqueBronze` | `~1,150` |
| **`Chunk_03`** | **Scorched Arch Rib & Bent Rebar Wedge** | `0.23 × 0.13 × 0.11` | Chiseled angular travertine wedge with heavy carbonized blast face + **2 tiny bent `Ø0.012 m` durasteel rebar stubs (`24`-seg)** protruding `0.04–0.06 m` | `Mat_Chunk_FractureCore` + `Mat_Chunk_ScorchedEmber` + `Mat_Chunk_Durasteel` | `~1,250` |
| **`Chunk_04`** | **Chipped Antique-Bronze Relief Tile** | `0.16 × 0.15 × 0.10` | Dark obsidian-slate stone backing bonded to a beveled antique-bronze Temple wall relief plate with recessed geometric trim grooves (high specular glint in cyan Force aura!) | `Mat_Chunk_ObsidianSlate` + `Mat_Chunk_AntiqueBronze` + `Mat_Chunk_FractureCore` | `~950` |
| **`Chunk_05`** | **Molten-Vein Blast Crater Masonry** | `0.19 × 0.14 × 0.13` | Deeply cleaved charcoal-scorched stone block split by **1 recessed glowing amber-orange slag fissure** (`emission_strength=3.6`) | `Mat_Chunk_ScorchedEmber` + `Mat_Chunk_FractureCore` | `~1,000` |
| **`Chunk_06`** | **Inlaid Temple Floor Tile & Gold Trim Shard** | `0.18 × 0.17 × 0.08` | Flat cleaved Grand Hall / Archives marble floor slab featuring a recessed beveled **bronze runner strip (`0.024 m` wide)** on top and rough jagged sub-floor stone beneath | `Mat_Chunk_CreamMarble` + `Mat_Chunk_AntiqueBronze` + `Mat_Chunk_FractureCore` | `~900` |

- **Edge & Shading Standards:** After Voronoi cleavage (`bmesh.ops.bisect_plane`) and `remove_doubles(dist=0.0025)`, bevel every edge with dihedral angle `> 22°` (`offset = 0.004 m`, `segments = 2`, `clamp_overlap = True`), smooth-shade with `EdgeSplit(36°)`, triangulate cleanly.
- **Shared 1024px Texture Atlas / Material Pack:** All 6 chunks share 4–5 packed `1024×1024` procedural PBR materials (`CreamMarble/FractureCore`, `CrimsonPorphyry`, `AntiqueBronze/Durasteel`, `ScorchedEmber`), preventing duplicate image blobs in the GLB.
- **Budget:** `5,400–7,800 tris` total (`~6,300 tris` across all 6 chunks → `~12,600 tris` for all 12 orbiting `ForceGripAura` shards) · **`1.5–2.4 MB` GLB** (hard cap `<= 3.0 MB`).

---

## 3. 3 NEW Iconic Order 66 Burning & Wreckage Hero GLBs

Each new hero prop is exported from `tools/blender/build_weapons_props.py` into `assets/environment/props/`, wired into `PROP_MASS_TABLE`, `PROP_FALLBACK_SIZES`, `COVER_PROP_TYPES` (`scripts/world/temple_level.gd`), `EXPECTED_GLBS` (`tools/verify/audit_assets.py`), and `prop_raw` (`tools/blender/build_temple_map.py` → `assets/environment/temple_layout.json`).

### 3.1 `burning_arch_keystone.glb` — Fractured Temple Portal Arch Keystone & Split Jedi Crest

- **Filename:** `assets/environment/props/burning_arch_keystone.glb`
- **Target Dimensions (Blender X × Y × Z):** `2.45 m (W) × 1.55 m (D) × 1.48 m (H)` (Godot: `2.45 W × 1.48 H × 1.55 D`, grounded `Z = 0.000 m`)
- **Storytelling Role:** A massive wedge keystone blasted straight down from the Grand Hall entrance vault arch during the 501st assault — its gilded Jedi Order medallion split diagonally in two, draped with a scorched indigo-gold Order banner torn from its bronze crossbar, smoldering over a fractured travertine impact bed.

#### Multi-Layered Silhouette & Geometry Hierarchy (`~15,200 tris`)

1. **`Keystone_ImpactBed` (`Z = 0.000..0.28 m`, `~1,300 tris`):** Irregular `48`-seg blasted floor-impact crater rim & fractured dust skirt (`2.45 × 1.55 m`) with radiating radial crack channels and 10 nested Voronoi stone spalls (`Z >= 0.002 m`).
2. **`Keystone_MonolithicBody` (`Z = 0.06..1.48 m`, `~4,800 tris`):** Massive trapezoidal Temple portal keystone (`1.58 m` top × `1.12 m` base × `0.78 m` deep, resting canted `26°` backward and `12°` rolled so the carved crest faces combatants cleanly at eye/chest level!):
   - Multi-tiered stepped Temple archivolts along both arched shoulders (`24`-seg curved intrados/extrados cuts).
   - **Diagonal Structural Split Fissure:** Cleaved by an actual `0.04–0.09 m` wide jagged split running top-left to bottom-right across the keystone face, revealing rough fractured sandstone interior walls (`mat_fracture`) and a recessed **glowing molten-slag fissure core** deep inside the crack (`emission_strength = 5.8`)!
   - 2 heavy stepped bronze arch-rib mounting brackets (`0.014 m` beveled) bolted to the upper flanks + 4 exposed bent `24`-seg structural rebar dowels protruding from the sheared rear masonry face.
3. **`Keystone_SplitJediCrest` (`Z = 0.44..1.28 m`, `~4,600 tris`):**
   - Sculpted high-relief **Jedi Order Winged Starburst Crest** (`Ø0.84 m`, modeled directly in relief from extruded `36`-seg outer chamfered bronze bezel + beveled 3-tier feathered wings + central lightsaber-starburst spire — **split cleanly along the diagonal keystone fracture** with the right half displaced `0.065 m` down/outward and buckled `9°`!).
   - Dark scorched obsidian-slate medallion backing recessed `0.025 m` behind the gilded antique-gold emblem so silhouette contrast pops dramatically under Coruscant night firelight.
4. **`Keystone_CharredBannerAndBar` (`Z = 0.02..1.14 m`, `~2,800 tris`):**
   - **Bent `24`-seg Antique-Bronze Banner Crossbar (`L = 1.65 m`, `Ø0.062 m`)** with turned lathe finial cap (`28` segs) snapped in half and pinned beneath the keystone's left shoulder.
   - **Torn & Charred Deep-Indigo Jedi Banner Cloth (`18 × 26` subdivided cloth mesh with `0.008 m` solidify thickness):** Draped asymmetrically over the left arch shoulder and cascading onto the ash bed with realistic gravity folds, jagged fire-eaten hem holes, and a glowing incandescent **ember-burn fringe** tracing the charred fabric border!
5. **`Keystone_EmberPocketAndCables` (`Z = 0.08..0.38 m`, `~1,700 tris`):** Fractured glowing slag plates nestled beneath the tilted keystone soffit + 2 severed `24`-seg armored sconce power conduits hanging from the broken archivolt housing. Export empty marker `FireAnchor` at Blender `(0.00, -0.10, 0.28)` → Godot `(0.00, 0.28, 0.10)`.

#### PBR Palette (1024×1024 Packed Maps)

- `Mat_Keystone_WarmMonolith`: Honed warm-taupe Temple portal stone `(0.62, 0.56, 0.48)` heavily blast-streaked to charcoal `(0.05, 0.045, 0.042)`, roughness `0.38–0.94`.
- `Mat_Keystone_GildedCrest`: Brushed antique Temple gold `(0.82, 0.64, 0.28)` with soot-darkened recesses `(0.14, 0.10, 0.05)`, metallic `0.94 → 0.28`, roughness `0.20–0.78`.
- `Mat_Keystone_CharredBanner`: Deep Jedi indigo woven twill `(0.07, 0.11, 0.24)` with woven gold border trim `(0.76, 0.58, 0.22)` transitioning through charred ash `(0.03, 0.028, 0.028)` to an emissive burning-hem seam `(1.0, 0.28, 0.02)` @ `emission_strength = 4.6`.
- `Mat_Keystone_MoltenFissure`: Charcoal slag + bright orange-gold deep fracture glow (`emission_strength = 5.8`).

- **Budget:** `13,500–17,500 tris` (target `~15,200 tris`) · **`2.4–3.4 MB` GLB** (hard cap `<= 4.5 MB`).
- **Gameplay Table Entries (`scripts/world/temple_level.gd`):**
  - `PROP_MASS_TABLE["burning_arch_keystone"] = 74.0`
  - `PROP_FALLBACK_SIZES["burning_arch_keystone"] = Vector3(2.45, 1.48, 1.55)`
  - `COVER_PROP_TYPES`: **Add `"burning_arch_keystone"`** (`1.48 m` standing/crouch cover peak, `0.85–1.10 m` peek shoulders).

---

### 3.2 `burning_holo_wreck.glb` — Blasted Jedi Archives Bronze Holo-Console Wreck

- **Filename:** `assets/environment/props/burning_holo_wreck.glb`
- **Target Dimensions (Blender X × Y × Z):** `2.28 m (W) × 1.24 m (D) × 1.04 m (H)` (Godot: `2.28 W × 1.04 H × 1.24 D`, grounded `Z = 0.000 m`)
- **Storytelling Role:** An iconic Jedi Archives reading & holo-console table (matching the exact stadium-pill silhouette, twin fluted pedestals, walnut wings, and amber hololamps of `holo_table.glb`) **cracked violently across its center spine** by a 501st thermal breach charge — pouring charred copper data conduits, glowing embers, and shattered turquoise/amber kyber-data crystals onto the polished Archives marble floor.

#### Multi-Layered Silhouette & Geometry Hierarchy (`~13,600 tris`)

1. **`HoloWreck_BasePlinthAndPedestals` (`Z = 0.000..0.72 m`, `~3,600 tris`):**
   - Stepped dark obsidian & antique-bronze stadium plinth (`1.78 × 0.74 × 0.08 m`) **cracked in half at `X = +0.08 m`** with the right half buckled `6°` outward.
   - **Left Pedestal (`X = -0.52 m`):** Intact 32-segment fluted cream-marble column (`12` flutes) with bronze waist ring and dark blaster scorch pitting.
   - **Right Pedestal (`X = +0.56 m`):** **Sheared diagonally at `Z = 0.34 m`** exposing a hollow bronze cable chase (`24` segs) and jagged fractured marble chunks; the upper pedestal top lies collapsed beside the plinth at `(+0.86, -0.32, 0.14)`!
2. **`HoloWreck_CrackedTabletop` (`Z = 0.24..0.84 m`, `~3,800 tris`):**
   - Left stadium tabletop half (`X ∈ [-1.09, +0.08]`) remains level at `Z = 0.78 m` with multi-layer beveled bronze perimeter inlay (`36`-seg semicircular end), fractured along a jagged Voronoi fault line across the middle.
   - Right stadium tabletop slab (`X ∈ [+0.05, +1.12]`) **collapsed downward at a `31°` tilt** resting its snapped outer nose on the floor (`Z = 0.02 m`), creating an unmistakable V-buckled wreckage silhouette while preserving `~0.85–1.04 m` vaultable cover!
   - Flanking dark-walnut & bronze reading privacy wings: left wing cracked & heat-blistered; right wing sheared diagonally and tilted outward `18°`.
3. **`HoloWreck_ConsoleAndConduitGuts` (`Z = 0.16..0.92 m`, `~3,400 tris`):**
   - Central brushed-bronze Archives terminal housing split open along the central break, exposing internal **ribbed copper busbars, recessed dark circuit chassis trays, buckled cooling fins, and 9 sinuous burnt copper/braided-steel power & fiber-data conduits** (`24`-segment curved tubes `Ø0.016–0.032 m` with flanged brass collars) spilling out of the ruptured chassis cavity down onto the floor!
   - **4 Angled Touch-Screen Reader Bezels:** 2 cracked dark-glass screens with spiderweb normal cracks & faint flickering cyan diagnostic edge glow; 1 dislodged bronze screen bezel hanging crookedly by a copper conduit; 1 shattered open projector cavity exposing the `28`-seg brass octagonal hololens gimbal ring tilted `24°`.
4. **`HoloWreck_HololampsAndCrystals` (`Z = 0.01..1.04 m`, `~1,800 tris`):**
   - **Left Amber Archives Hololamp (`X = -0.60, Z = 0.79..1.04 m`, `28` segs):** Bent `11°` with cracked frosted amber diffuser sleeve (`emission_strength = 3.2`, dimmed/flickered vs intact `4.2`) and tiered bronze finial cap.
   - **Right Hololamp:** Snapped off at base; broken bronze cap & glass collar resting in floor debris at `(+0.78, +0.34, 0.04)`.
   - **Shattered Cyan & Amber Data-Crystal Shards (14 faceted hexagonal/prismatic crystals, `0.04–0.15 m`):** Clustered inside the cracked central holo-projector tray and scattered across the collapsed right tabletop & floor apron — glowing cool Archive cyan `(0.14, 0.84, 1.0)` and warm holocron amber `(1.0, 0.68, 0.22)` (`emission_strength = 4.2`) for unforgettable color contrast against the warm orange ember bed!
5. **`HoloWreck_EmberBedAndScorchSkirt` (`Z = 0.000..0.34 m`, `~1,000 tris`):** Compact `36`-seg dark soot & shattered glass/marble dust skirt beneath the collapsed right wing + recessed smoldering molten ember pocket tucked inside the ruptured central console core (`FireAnchor` empty at Blender `(0.12, 0.00, 0.42)` → Godot `(0.12, 0.42, 0.00)`).

#### PBR Palette (1024×1024 Packed Maps)

- `Mat_HoloWreck_ScorchedMarble`: Honed cream Archives marble `(0.74, 0.70, 0.63)` + charred soot streaks & rough fracture interior.
- `Mat_HoloWreck_CharredBronzeWalnut`: Antique brushed bronze `(0.58, 0.43, 0.22)` + blistered dark walnut `(0.12, 0.065, 0.035)` + exposed raw copper `(0.78, 0.40, 0.20)`, metallic `0.90` on metal/copper.
- `Mat_HoloWreck_DataCrystalCyan`: Translucent-look crystalline cyan-blue `(0.12, 0.78, 1.0)`, roughness `0.12`, `emission_strength = 4.2` (pairs with `Mat_HoloWreck_DataCrystalAmber` `(1.0, 0.68, 0.20)` @ `3.8`).
- `Mat_HoloWreck_EmberCore`: Blackened melted insulation & molten copper/slag fissures (`emission_strength = 5.6`).

- **Budget:** `11,800–15,500 tris` (target `~13,600 tris`) · **`2.2–3.1 MB` GLB** (hard cap `<= 4.5 MB`).
- **Gameplay Table Entries (`scripts/world/temple_level.gd`):**
  - `PROP_MASS_TABLE["burning_holo_wreck"] = 46.0`
  - `PROP_FALLBACK_SIZES["burning_holo_wreck"] = Vector3(2.28, 1.04, 1.24)`
  - `COVER_PROP_TYPES`: **Add `"burning_holo_wreck"`** (`1.04 m` vaultable crouch cover in Archives).

---

### 3.3 `scorched_gunship_panel.glb` — Blasted Republic LAAT/i Hull Armor Plate & Smoking Turbine Cowling

- **Filename:** `assets/environment/props/scorched_gunship_panel.glb`
- **Target Dimensions (Blender X × Y × Z):** `2.85 m (W) × 1.95 m (D) × 1.32 m (H)` (Godot: `2.85 W × 1.32 H × 1.95 D`, grounded `Z = 0.000 m`)
- **Storytelling Role:** A massive torn starboard wing-root armor panel & twin-intake turbine cowling ripped from a Republic LAAT/i Gunship during the chaotic airborne assault on the Jedi Temple Terrace — jammed nose-first into the wet Coruscant deck stone at a dramatic combat angle, glowing red-hot inside its crushed cooling louver vents and trailing torn hydraulic hoses.

#### Multi-Layered Silhouette & Geometry Hierarchy (`~16,400 tris`)

1. **`Gunship_ImpactSkidAndScorch` (`Z = 0.000..0.18 m`, `~1,100 tris`):** Directional elongated skid-gouge & scorched terrace rubble apron (`2.85 × 1.95 m`, `44`-seg asymmetric perimeter) with torn stone furrow ridges pushed up along the leading edge (`+Y` impact bow) and 8 chipped basalt deck shards.
2. **`Gunship_ArmoredHullPlate` (`Z = 0.04..1.16 m`, `~4,800 tris`):**
   - Iconic angular **LAAT/i trapezoidal fuselage/wing-root hull armor slab** (`2.68 m × 1.48 m × 0.095 m` composite plate, canted `38°` off horizontal, rolled `11°` along its long axis) with:
     - Multi-layer stepped beveled armor plating (outer ceramic-white/olive hull skin + recessed dark-gunmetal panel seams + raised chamfered maintenance hatch with `4` recessed Dzus fasteners).
     - **Jagged Torn Structural Shear Edge** along the rear/right break exposing internal **riveted aluminum-durasteel structural rib spars & honeycomb bulkhead webs** (`0.006 m` bevels, `2` segs).
     - **4 Sculpted Heavy Blaster/Lightsaber Impact Craters & 1 Diagonal Saber Slash Gouge:** True 3D recessed blast dimples (`0.14–0.24 m` wide, curled petaled metal rims) + a `0.58 m` molten-rimmed V-trough slash scoring across the 501st cobalt-blue stripe!
3. **`Gunship_TurbineCowlingAndVents` (`Z = 0.34..1.32 m`, `~5,400 tris`):**
   - Half-crushed **cylindrical-to-trapezoidal LAAT/i repulsor/turbine engine cowling** (`36`-segment curved outer shroud, `R = 0.46 m`, length `1.18 m`) bolted atop the upper hull shoulder (`Z` peaking at `1.32 m` for crisp standing/crouch cover).
   - **Recessed Multi-Slatted Cooling Louver Bay (`9` angled beveled metal vanes)** set inside a chamfered cowling shroud — glowing intensely **red-hot / molten orange (`emission_strength = 6.2`)** from the damaged turbine core behind the slats!
   - **Exposed Crushed Compressor Fan Blades (`16` twisted pitched blades inside a `36`-seg intake ring)** on the open front cowling mouth, plus an external armored intake scoop with `24`-seg riveted mounting flange.
4. **`Gunship_HydraulicTubesAndGreebles` (`Z = 0.02..0.98 m`, `~3,600 tris`):**
   - **7 Torn Braided Hydraulic Lines & Fuel Manifolds (`24`-segment curved tubes, `Ø0.022–0.044 m`):** Fitted with hexagonal brass/steel compression unions (`12`-seg nuts), corrugated flex-sleeves, and snapped leaking ends trailing across the inner bulkhead rib cage onto the deck.
   - **1 Sheared Republic Door-Rail Actuator & Mounting Strut (`24`-seg hydraulic piston cylinder + clevis yoke)** + **2 crushed dorsal sensor/antenna fins** + internal dark-grey bulkhead instrument junction box with flickering amber fault LEDs (`emission_strength = 3.2`).
5. **`Gunship_MoltenCoreInsert` (`Z = 0.14..0.76 m`, `~1,500 tris`):** Internal glowing ruptured turbine manifold & under-cowling slag pocket (`FireAnchor` empty at Blender `(-0.22, 0.14, 0.52)` → Godot `(-0.22, 0.52, -0.14)`).

#### PBR Palette (1024×1024 Packed Maps)

- `Mat_LAAT_HullArmor`: Iconic Republic military off-white composite `(0.76, 0.77, 0.74)` + Republic military olive-green trim panels `(0.24, 0.29, 0.22)` + **501st Legion Cobalt-Blue tactical stripe & battered Republic cog stencil** `(0.09, 0.25, 0.58)` + industrial amber-black hazard chevrons `(0.82, 0.56, 0.08)` + heavy chipped paint revealing bare brushed durasteel `(0.50, 0.52, 0.55)` and radial carbonized blast soot `(0.04, 0.04, 0.042)`; metallic `0.18` (paint) → `0.90` (chipped steel), roughness `0.34–0.88`.
- `Mat_LAAT_InternalFrame`: Dark gunmetal aviation alloy `(0.15, 0.16, 0.18)` + titanium heat-blued turbine shroud `(0.26, 0.22, 0.28)` + dark braided hose rubber `(0.07, 0.075, 0.08)`, metallic `0.85` (frame) / `0.08` (hose).
- `Mat_LAAT_HotCoolingVents`: Dark scorched baffle steel `(0.08, 0.05, 0.04)` transitioning to incandescent red-orange turbine glow `(1.0, 0.18, 0.015)` → yellow-orange hot spots `(1.0, 0.64, 0.14)`, `emission_strength = 6.2`.

- **Budget:** `14,000–18,500 tris` (target `~16,400 tris`) · **`2.5–3.5 MB` GLB** (hard cap `<= 4.5 MB`).
- **Gameplay Table Entries (`scripts/world/temple_level.gd`):**
  - `PROP_MASS_TABLE["scorched_gunship_panel"] = 58.0`
  - `PROP_FALLBACK_SIZES["scorched_gunship_panel"] = Vector3(2.85, 1.32, 1.95)`
  - `COVER_PROP_TYPES`: **Add `"scorched_gunship_panel"`** (`1.32 m` prime exterior barricade cover).

---

### 3.4 Conflict-Free Placement Map (Verified Against `temple_layout.json` & `build_temple_map.py`)

All coordinates below have been mathematically checked against every doorway threshold, central breach lane (`X ∈ [-3.8, +3.8]` interior / `X ∈ [-9.0, +9.0]` terrace stairs), Grand Hall pillars (`X = ±6.15, Y = -30.0..-4.2`), side step-ramps (`Y = -31.0 ± 2.6`), Grand Stairs (`X = ±10.9`), Archives shifted stacks (`X = 27.5, 31.5, 35.5, 39.5, 43.5, 47.0`), Archives busts/reading islands, Terrace bollards, static cover walls, fallen casualties, and all 4 Jedi + 28 Trooper spawn points!

| Prop Type | Zone | Blender `(X, Y, Z)` | Godot `[X, Y, Z]` | `yaw_deg` | Verified Minimum Clearance to Nearest Obstacle / Spawn | Paired Fire / Sightline Note |
|---|---|---|---|---|---|---|
| **`burning_arch_keystone`** *(Primary)* | `grand_hall` | `(8.80, -14.50, 0.00)` | `[8.80, 0.00, 14.50]` | `-35.0` | `3.15 m` to pillar `(6.15,-12.8)`, `3.61 m` to tall crate `(10.8,-11.5)`, `4.25 m` to outer col `(13.05,-14.5)`, `7.3 m` to SE stair; `3.8 m` outside walkway (`X=5.0`) | Seats directly beneath existing `fire_gh_aisle_e` (`[8.8, 0.15, 14.5]`), eliminating its bare-floor flame! |
| **`burning_arch_keystone`** *(Secondary)* | `terrace_skyline` | `(-11.80, -49.20, 0.00)` | `[-11.80, 0.00, 49.20]` | `28.0` | `3.05 m` to `charlie_03` `(-13,-52)`, `3.24 m` to `bravo_02` `(-10,-46.5)`, `3.84 m` to bollard `(-9.4,-46.2)`, `4.60 m` to crate `(-15,-52.5)`, `8.0 m` outside breach center lane | Directly in hero composition of `07_terrace_coruscant_venator.png` & `15_exterior_processional_pad.png`; add light-free smoking fire emitter at `[-11.80, 0.28, 49.20]` (`scale=1.05`). |
| **`burning_holo_wreck`** *(Primary)* | `archives` | `(29.50, -3.10, 0.00)` | `[29.50, 0.00, 3.10]` | `18.0` | `2.61 m` to ground busts `(27.5/31.5, -4.78)`, `3.38 m` to columns `(27.5/31.5, -5.82)`, `3.44 m` to reading island `(28.0, 0.0)` & `holo_table` `(31.0, 0.0)`, `3.67 m` to crate `(26.2, -1.5)` | Frames the damaged SW Archives stealth threshold right in `04_archives_blue_glow.png`; keep central reading aisle `Z ∈ [-1.75, +1.75]` 100% open. Add low ember-smoke emitter (`scale=0.72`, `cast_light=false`) at `[29.62, 0.42, 3.10]`. |
| **`burning_holo_wreck`** *(Secondary)* | `archives` | `(29.50, -13.40, 0.00)` | `[29.50, 0.00, 13.40]` | `82.0` | Aligned along bay axis (`X ∈ [28.88, 30.12]`), leaving `1.00 m` clear on both sides to stacks `X=27.5` & `31.5`, `3.4 m+` clear North/South, `1.75 m` to `fire_archives_dmg2` | Deep SW Archives dark stealth bay cover prop (pairs with `fire_archives_dmg2`). |
| **`scorched_gunship_panel`** *(Primary)* | `terrace_skyline` | `(-13.20, -56.40, 0.00)` | `[-13.20, 0.00, 56.40]` | `32.0` | `3.28 m` to South parapet (`Y=-59.68`), `4.30 m` to crate `(-15,-52.5)`, `4.39 m` to debris `(-17.5,-55.5)`, `4.52 m` to `charlie_07` `(-17.5,-55)`, `6.11 m` to bollard `(-7.5,-58.6)` | Dramatic lower-right foreground wreckage in `07_terrace_coruscant_venator.png`; add smoking turbine vent emitter at `[-13.40, 0.52, 56.25]` (`scale=1.12`, `smoke=true`). |
| **`scorched_gunship_panel`** *(Secondary)* | `terrace_skyline` | `(55.20, -63.40, 0.00)` | `[55.20, 0.00, 63.40]` | `-142.0` | `5.52 m` inside `R=11.4 m` LAAT pad bollard ring, `7.22 m` to `npc_laat_commander` `(60,-58)`, `10.4 m` to pad cover walls `(55.5,-52.5)` & `(65.5,-65)` | Iconic downed LAAT/i hull armor directly on the cantilevered East LAAT Landing Pad! |

> **Bonus Layout Fix Note:** In `temple_layout.json`, `fire_gh_north_w` (`[-9.2, 0.15, -18.5]`, Blender `(-9.2, 18.5, 0.15)`) currently floats on bare floor with `> 4.1 m` clearance to every pillar and stair. Placing an additional `burning_debris` anchor at Blender `(-9.2, 18.5, 0.00)` / Godot `[-9.2, 0.00, -18.5]` grounds that emitter cleanly.

---

## 4. Architectural Breach Rubble Overhaul (`bm_add_breach_rubble`)

Target file: `tools/blender/build_temple_map.py` (`_bm_add_fractured_block` lines 80–116 and `bm_add_breach_rubble` lines 118–188; called at line 3452 in `build_grand_hall` and line 5434 in `build_terrace_skyline`).

### 4.1 Design Principles & Zone GLB Budget Guardrails

- **Zero new textures required:** Reuse existing zone material slots (`mat_stone`, `mat_marble`, `mat_porphyry`, `mat_bronze`, `mat_scorch`) so `temple_grand_hall.glb` (`14.47 MB` → est. `~14.95 MB`) and `temple_terrace_skyline.glb` (`15.47 MB` → est. `~15.85 MB`) stay safely under the **`18.0 MB`** hard cap.
- **Zero repeated spheres / zero bare boxes / zero un-fractured flat cylinders.**
- **Every curved element `>= 24` segments** (`28` segs for porphyry drums, `24` segs for rebar/conduits/arch ribs) per `AGENTS.md`.
- **Clean floor integration:** Every outer dust-apron vertex locks strictly to `bz + 0.004 m` (eliminates Z-fighting and abrupt floor steps); collider boxes inset `0.25 m` inside the dust skirt so characters step onto plaster dust without hitting invisible walls.

### 4.2 Exact 5-Layer Geometric Recipe per Rubble Cluster `(cx, cy, bz, sc)`

1. **Layer 1 — Soft Scorched Plaster-Dust & Ash Apron (`_bm_add_ash_apron`, replaces `create_icosphere`):**
   - Generate a `36`-segment × `5`-ring radial terrain skirt around `(cx, cy)`.
   - Modulate perimeter radius with cluster-seeded asymmetric Fourier lobes:
     `r_lobe(θ) = (1.0 + 0.24 * sin(2θ + φ1) + 0.15 * cos(3θ + φ2) + 0.08 * sin(5θ + φ3))`
     scaled to `(2.35 * sc, 1.85 * sc)` and rotated by a deterministic cluster yaw `ψ`.
   - Ring heights (`frac = 0.0, 0.25, 0.55, 0.82, 1.00`):
     - `frac == 1.00` (outer feathered edge): locked flat at `z = bz + 0.004` (concave 8°–12° feather slope; zero cliff edge!).
     - `frac == 0.82`: `z = bz + 0.055 * sc + rng(-0.012, 0.018) * sc`.
     - `frac ∈ {0.25, 0.55}`: asymmetric rubble bed height `0.18–0.32 * sc` with slight trough depressions where heavy slabs press in.
   - Assign `mat_scorch` to outer & inner apron rings (`smooth_angle_deg = 55.0` or blended normals on apron vertices) so pale marble slabs transition through dark carbonized soot onto both travertine and wet terrace basalt.

2. **Layer 2 — Multi-Scale Cleaved Masonry & Stepped Cornice Slabs (Replaces `_bm_add_fractured_block`):**
   - Rewrite `_bm_add_fractured_block()` to perform **Voronoi half-space cleavage FIRST (`bmesh.ops.bisect_plane`, `3–5` oblique cuts on broken faces), `contextual_create` fill with `mat_scorch` / fracture index, THEN apply `bmesh.ops.bevel(..., segments=2, offset=0.022*sc)`** — eliminating mushy vertex-jittered pillow cubes forever!
   - Spawn **3 size tiers** per cluster (total `10–12` stones, deterministically varied by `idx`):
     - **2 Hero Architectural Slabs (`1.05–1.55 × 0.55–0.92 × 0.24–0.44 m * sc`):** Built with a **2-step Coruscant Temple cornice lip** (`bm_add_box` extrusion on the intact face + thin `0.045 m` `mat_bronze` trim reveal strip), fractured cleanly on the opposite end, resting at `14°–36°` overlapping pitch angles!
     - **4 Medium Layered Wall/Flagstone Slabs (`0.52–0.90 × 0.40–0.72 × 0.14–0.28 m * sc`):** Alternating `mat_stone`, `mat_marble` (use `mat_stone`/`mat_scorch` 70% of the time on the dark Exterior Terrace so rubble blends authentically into the nocturnal wet stone!), and `mat_porphyry`, nested in overlapping courses rather than radially uniform spokes.
     - **6 Angular Micro-Spall Wedges (`0.18–0.42 m * sc`):** Cleaved low shards scattered along the `0.60–0.95` radius apron rim to break up the perimeter outline.

3. **Layer 3 — Alternating Architectural Hero Remnant (Breaks Cluster Repetition):**
   - **Even clusters (`idx % 2 == 0`):** **Half-Buried Diagonally Sheared Porphyry Column Drum (`28` segments, `R = 0.52 * sc`, `L = 1.28 * sc`):** Sunken `35%` into the ash bed (`dcz = bz + dr * 0.48`), cleaved obliquely at `32°` on its exposed end using `bmesh.ops.bisect_plane` (exposing `mat_stone` fractured core instead of a flat cylinder cap!), wrapped with a **split `210°` open `mat_bronze` collar band** with beveled flanges.
   - **Odd clusters (`idx % 2 == 1`):** **Shattered Curved Temple Arch Voussoir Rib (`24` segments, `68°` broken arc segment, radius `1.85 * sc`, thickness `0.42 * sc`, depth `0.56 * sc`):** Built from `mat_stone` + inner `mat_bronze` trim strip, half-embedded vertically/obliquely in the rubble mound so adjacent mounds have completely distinct silhouettes!

4. **Layer 4 — Buckled Durasteel I-Beams & Bent Rebar Rods (Replaces `bm_add_box` sticks):**
   - **1–2 True Flanged H/I-Beams per cluster:** Add helper `_bm_add_rubble_ibeam(bm, p0, p1, bend_vec, twist, w=0.11*sc, h=0.14*sc, mat_idx=mat_bronze)` sweeping a 12-point flanged I-cross-section over `8` stations with an oblique sheared tip protruding `0.65–1.35 * sc` out from beneath the hero cornice slabs.
   - **4–5 Bent `24`-Segment Durasteel Rebar Rods (`Ø0.024 * sc`, `5` bend stations):** Emerging at irregular `15°–55°` splays directly out of the fractured core faces of the hero cornice slabs and sheared column drum.

5. **Layer 5 — Clean Low Traversal Collider (`bm_col`):**
   - Single centered box `(2.35 * sc, 1.85 * sc, 0.78 * sc)` at `(cx, cy, bz + 0.39 * sc)` — inset `0.25–0.40 m` inside the feathered plaster-dust skirt so AI navigation and players never snag on flat floor dust while still providing solid hip/crouch barrier collision over the stacked stone core.

- **Projected Added Zone Budget:** `~1,850 tris` per cluster (`~11,100 tris` across 6 Grand Hall clusters = `+340 KB`; `~7,400 tris` across 4 Terrace clusters = `+230 KB`). Well within `18.0 MB` zone caps and GTX 1650 / Quest 3 budgets.

---

## 5. Real-Time Multi-Layer Fire VFX Overhaul (`vfx_manager.gd` + `fire_embers.gdshader`)

Target files: `scripts/autoload/vfx_manager.gd` (`create_fire_node`), `assets/shaders/fire_embers.gdshader`, new lightweight `assets/shaders/fire_ember_bed.gdshader`, new PC-only `assets/shaders/fire_heat_shimmer.gdshader`, plus optional `temple_level.gd` parameter forwarding (`radius`, `smoke`, exterior `wind_dir`).

### 5.1 Backwards-Compatible Factory API (`vfx_manager.gd`)

```gdscript
func create_fire_node(
	pos: Vector3,
	scale_factor: float = 1.0,
	cast_light: bool = true,
	enable_smoke: bool = true,
	radius: float = 1.0,
	wind_dir: Vector2 = Vector2(0.18, 0.08)
) -> Node3D
```

- Existing 3-argument callers continue working identically; `temple_level.gd` can pass `spec.get("smoke", true)`, `clampf(float(spec.get("radius", 2.0)) / 2.2, 0.65, 1.85)` (special-casing `fire_ziggurat_crown` where `radius >= 10.0`), and stronger storm wind `Vector2(0.42, 0.18)` for `terrace_skyline` vs gentle draft `Vector2(0.14, 0.06)` indoors!
- Deterministic per-instance phase seed derived directly from world position:
  `var phase_seed := fmod(absf(pos.x * 13.37 + pos.z * 29.71 + pos.y * 7.13), 100.0)`
  so **no two fires on the map ever animate in phase!**

### 5.2 5-Layer Organic Fire Cluster Breakdown

| Layer | Node Name | Geometry / System | PC Forward+ Spec | Quest 3 Standalone Mobile Spec | Draw Calls (PC / Q3) |
|---|---|---|---|---|---|
| **1. Grounded Ember Bed** | `EmberBedMesh` | Low domed `24`-seg circular skirt mesh (`R = 0.78 * s * r_mult`, center `y = 0.11 * s`, outer rim `y = 0.015`, cached `ArrayMesh` singleton) | `fire_ember_bed.gdshader` (`blend_add`, 3-octave FBM molten coal veins pulsing at `1.4 + 2.9 Hz`) | Same mesh, `fbm_octaves = 2` | `1 / 1` |
| **2. Multi-Tongue Flame Cluster** | `FlameCore`, `FlameSideA`, `FlameSideB` | **3 varied-height offset/angled quads** (2 on Quest 3):<br>• `FlameCore`: `1.34 × 2.22 * s`, pos `(0, 0.94*s, 0)`, tilt `0°`, `intensity=1.95`<br>• `FlameSideA`: `1.04 × 1.62 * s`, pos `(-0.34*s, 0.66*s, 0.22*s)`, tilt `-11°`, `intensity=1.65`<br>• `FlameSideB`: `0.94 × 1.30 * s`, pos `(+0.36*s, 0.52*s, -0.24*s)`, tilt `+13°`, `intensity=1.50` | `fire_embers_softdepth.gdshader` (**`blend_mix` with HDR bloom core**, `fbm_octaves = 5`, `soft_fade_distance = 0.35`, stereo-safe Y-billboard + wind lean) | **2 tongues only** (`FlameCore` + `FlameSideA`), depth-copy-free `fire_embers.gdshader`, `fbm_octaves = 3` (zero depth-texture copy!) | `3 / 2` |
| **3. Dark Oil-Soot Smoke Plume** | `FireSmoke` | `GPUParticles3D` (`QuadMesh(1.45, 1.45)`, `volumetric_smoke_particle.gdshader`, spawned at `y = 1.05 * s`, gated by `enable_smoke`) | `amount = 18`, `lifetime = 3.8s`, `fbm_octaves = 4`, `opacity = 0.56`, `underglow_strength = 0.65`, dark charcoal ramp (below) | `amount = 7`, `lifetime = 3.2s`, `fbm_octaves = 2`, `scale *= 0.85` (cut fill-rate overdraw) | `1 / 1` *(0 if `smoke=false`)* |
| **4. Swirling Spark Embers** | `FireEmbers` | `GPUParticles3D` (`QuadMesh(0.08, 0.08)`, `soft_spark_particle.gdshader`, helical `orbit_velocity ±0.55`, `turbulence = 1.9`, wind drift + tapered `scale_curve`) | `amount = 30`, `lifetime = 2.2s`, `core_intensity = 5.4` | `amount = 12`, `lifetime = 1.8s` | `1 / 1` |
| **5. Heat-Shimmer Refraction** | `HeatShimmer` | Single Y-billboard quad (`1.75 × 2.55 * s`, pos `(0, 1.35*s, 0)`) | `fire_heat_shimmer.gdshader` (`hint_screen_texture`, 2-octave FBM UV warp `strength = 0.0085`, radial soft mask) | **STRICTLY GATED OFF** (`is_mobile` check — avoids expensive mobile Vulkan `SCREEN_TEXTURE` resolve!) | `1 / 0` |
| **Dynamic Light** | `FireLight` | `OmniLight3D` (`shadow_enabled = false`, warm `(1.0, 0.44, 0.12)`, micro-position jitter `±0.06 m` coupled to multi-sine flicker) | Hard cap `MAX_FIRE_LIGHTS = 6` (`temple_level.gd`) | Hard cap `MAX_FIRE_LIGHTS_QUEST3 = 3` (`temple_level.gd`) | `0` *(clustered light)* |

### 5.3 Upgraded `fire_embers.gdshader` Architecture & Uniform Specification

**Critical Visual Fix — Switch from `blend_add` to `blend_mix` with HDR Emissive Core:**
- Current `blend_add` causes multi-card overlaps to sum past `4.5+` luminance into uniform neon-peach triangles with zero dark crimson silhouette edges.
- Switching `render_mode` to `unshaded, cull_disabled, blend_mix, depth_draw_never, shadows_disabled` allows the outer fringe to render rich smoky **crimson-charcoal (`tip_color` / `soot_edge_color`)** that reads with authentic cinema contrast against Coruscant night light, while the inner turbulent core outputs HDR values (`2.6–3.8`) that drive Godot's Forward+ Glow/Bloom cleanly without clipping the outer contour!

**Stereo-Safe Cylindrical Billboard + Tilt + Quadratic Wind Shear (`vertex()`):**
1. Extract `MAIN_CAM_INV_VIEW_MATRIX[2].xz` → normalized `fwd_axis`, `right_axis = normalize(cross(UP, fwd_axis))` (identical for left & right VR eyes — zero stereo swimming).
2. Rotate `(right_axis, UP)` by `billboard_tilt` radians so angled side tongues lean organically outward from the rubble core.
3. Displace upper vertices along world-space wind: `world_bend = vec3(wind_lean.x, 0.0, wind_lean.y) * pow(1.0 - UV.y, 1.65) * scale_v.y`.

**Asymmetric Multi-Lobe Flame & Detached Lick Fragment Math (`fragment()`):**
1. Shift `t = TIME * speed + seed_offset` (guarantees unique per-tongue & per-fire animation).
2. Compute dual-scale curling domain warp (`warp_lo`, `warp_hi`) that increases with height (`0.22 + uv.y * 0.56`) and shifts horizontally by `sin(uv.y * 5.2 - t * 1.4) * 0.14 * uv.y` to break left-right cone symmetry.
3. Combine a broad grounded base lobe (`uv.y < 0.35`, `tongue_width`) with a rising narrow turbulent spire (`uv.y > 0.30`) and subtract high-frequency ridge noise above `uv.y > 0.52` so **organic flame licks tear free and evaporate at the tips**!
4. Blackbody temperature ramp: `soot_edge_color` (deep dark crimson-brown) → `tip_color` (burning vermilion) → `mid_color` (rich fire orange) → `core_color` (incandescent pale gold-white only in the bottom-center turbulence core, never filling the whole quad).
5. **PC Soft-Depth Intersection (Mobile-Safe Split):** Because merely declaring `hint_depth_texture` inside a Godot 4 shader triggers a full-screen depth copy even when branched off by a uniform, **do NOT declare `hint_depth_texture` in the mobile-shared `fire_embers.gdshader`**. Instead, keep `fire_embers.gdshader` 100% depth-copy-free (relying on smooth lower-edge vertical feathering over `EmberBedMesh`) for Quest 3 Mobile, and optionally load a thin PC-only variant `fire_embers_softdepth.gdshader` (identical math + `hint_depth_texture` linear-Z fade over `soft_fade_distance = 0.35`) only when `not is_mobile` so flame cards never slice harshly into masonry on PC while Quest 3 incurs **zero** hidden depth-resolve cost!

#### Complete `fire_embers.gdshader` Uniform Table

| Uniform | Type | Default (Core Tongue) | Purpose & Mobile Override |
|---|---|---|---|
| `core_color` | `vec4 : source_color` | `(1.0, 0.90, 0.52, 1.0)` | Incandescent HDR core tint |
| `mid_color` | `vec4 : source_color` | `(1.0, 0.34, 0.04, 1.0)` | Primary body orange-red |
| `tip_color` | `vec4 : source_color` | `(0.58, 0.06, 0.008, 1.0)` | Upper flame tongue crimson |
| `soot_edge_color` | `vec4 : source_color` | `(0.10, 0.025, 0.015, 1.0)` | Smoky dark silhouette rim (eliminates flat sticker edge) |
| `speed` | `float` (`0.5..6.0`) | `2.35` | Vertical curl scroll speed (`2.65` / `2.95` on side tongues) |
| `intensity` | `float` (`0.5..5.0`) | `1.95` | HDR core bloom multiplier (`1.65` / `1.50` on side tongues) |
| `seed_offset` | `float` | `0.0` | Per-fire + per-tongue deterministic phase seed (`0..100`) |
| `fbm_octaves` | `int` | `5` (`3` on Quest 3) | Fragment FBM loop cap |
| `billboard_tilt` | `float` (`-0.5..0.5`) | `0.0` (`±0.19..0.23` sides) | In-plane cylindrical tilt angle (radians) |
| `wind_lean` | `vec2` | `(0.18, 0.08)` | World XZ wind shear vector (`(0.42, 0.18)` on exterior terrace) |
| `tongue_width` | `float` (`0.6..1.5`) | `1.0` (`1.18` on low lick) | Horizontal flame base breadth |
| `flicker_amp` | `float` (`0.0..0.35`) | `0.14` | Subtle blackbody luminance flicker synced with height |
| `soft_fade_distance` | `float` (`0.0..1.0`) | `0.35` *(PC-only variant)* | Linear-Z depth fade in PC `fire_embers_softdepth.gdshader` (omitted on Quest 3 `fire_embers.gdshader` to prevent mobile depth-copy pass) |

### 5.4 Retuned Dark Soot Smoke Ramp (`FireSmoke` in `vfx_manager.gd`)

Replace the pale warm cotton smoke ramp with a high-contrast *Episode III* burning-Temple dark oil-soot ramp:

| Gradient Stop `t` | RGBA Color | Visual Role |
|---|---|---|
| `0.00` | `Color(0.85, 0.30, 0.06, 0.00)` | Seamless invisible spawn above flame tongues |
| `0.14` | `Color(0.55, 0.22, 0.07, 0.52)` | Warm firelit lower smoke belly |
| `0.38` | `Color(0.08, 0.075, 0.082, 0.64)` | Dense dark oil-soot plume silhouetted against Coruscant skyline |
| `0.78` | `Color(0.055, 0.058, 0.068, 0.36)` | Cooling dark nocturnal ash drift |
| `1.00` | `Color(0.04, 0.045, 0.055, 0.00)` | Clean dissolve |

Shader overrides on `volumetric_smoke_particle.gdshader`: `opacity = 0.56`, `underglow_strength = 0.65`, `smoke_dark_color = Color(0.045, 0.048, 0.058, 1.0)`, `fbm_octaves = 2 if is_mobile else 4`.

### 5.5 Total Fire VFX Draw-Call & Performance Budget (16–19 Active Emitters)

| Platform | Draw Calls / Full Fire | Worst-Case Visible Cluster Count (Grand Hall + Breach) | Total Visible Fire Draw Calls | Dynamic Fire Lights | Special Mobile Safeguards |
|---|---|---|---|---|---|
| **PC / PCVR (GTX 1650 Forward+)** | `7` (`6` w/o smoke) | `~11` simultaneous in view | `~74` draw calls | `6` shadowless `OmniLight3D` | `fbm_octaves = 5` flames / `4` smoke; soft depth fade + heat shimmer enabled |
| **Meta Quest 3 Standalone (72 Hz Mobile Vulkan)** | `5` (`4` w/o smoke) | `~11` simultaneous in view | `~52` draw calls | `3` shadowless `OmniLight3D` | **2 flame tongues max** (`fbm_octaves = 3`, depth-copy-free `fire_embers.gdshader`), **0 heat-shimmer cards** (zero depth/screen copy passes), `7` smoke particles (`2` octaves) + `12` embers per fire |

---

## 6. Blender Audit Render Checklist (`_renders/wpn_destruction_sheet.png`)

Before any redesigned or new destruction asset is committed or shipped into Godot, run the Blender 5.3 EEVEE studio contact-sheet audit (extending `render_contact_sheets()` in `tools/blender/build_weapons_props.py` with a dedicated `--only destruction` target) to generate **`_renders/wpn_destruction_sheet.png`** and inspect every tile at 1:1 resolution against `AGENTS.md`.

### 6.1 Contact Sheet Layout & Camera Framing (`4 × 3` Grid · `2880 × 1744 px`)

Use the established `AgX` tone-mapped studio scene (`_setup_studio_scene`, `_add_studio_lights`, `52 mm` lens, `_add_ground_and_scale_bar` with `1.00 m` / `1.82 m` Clone Trooper anodized scale post) at `720 × 560 px` per tile + `64 px` header bar:

| Tile # | Asset / View | Camera Direction `(dx, dy, dz)` | `fov_margin` | Ground & Scale Post | Required Inspection Focus |
|---|---|---|---|---|---|
| **1** | `burning_debris.glb` (Hero 3/4) | `(1.05, -1.30, 0.62)` | `1.18` | Ground + `1.00 m` Post | Asymmetric silhouette, recessed molten pit, buckled I-beams, porphyry shard, grounded apron |
| **2** | `broken_pillar_drum.glb` (Hero 3/4) | `(1.00, -1.25, 0.58)` | `1.20` | Ground + `1.00 m` Post | Deep crimson porphyry match, helical pewter-bronze collar w/ verdigris rim, stepped shear + rebar |
| **3** | `temple_debris_chunks.glb` (6× Array) | `(0.75, -1.20, 0.85)` | `1.16` | Ground + `1.00 m` Post | All 6 distinct architectural archetypes (cornice, porphyry flute, rebar wedge, bronze tile, ember chunk, floor inlay) |
| **4** | **Close-Up A:** `broken_pillar_drum.glb` | `(0.60, -1.35, 0.78)` | `0.68` | Off (Tight Macro) | Top stepped fracture core (zero center-pole pinch), 7 bent rebar rods, hollow conduit, blaster craters |
| **5** | `burning_arch_keystone.glb` (Hero 3/4) | `(0.85, -1.40, 0.48)` | `1.18` | Ground + `1.82 m` Post | Monumental `1.48 m` cover height vs trooper post, canted keystone, split gilded Jedi crest, charred indigo banner |
| **6** | `burning_holo_wreck.glb` (Hero 3/4) | `(0.95, -1.35, 0.62)` | `1.18` | Ground + `1.00 m` Post | Cracked stadium tabletop V-collapse, sheared right pedestal, glowing cyan/amber crystals & copper guts |
| **7** | `scorched_gunship_panel.glb` (Hero 3/4) | `(1.05, -1.30, 0.52)` | `1.18` | Ground + `1.00 m` Post | LAAT/i hull armor silhouette, white/olive/501st markings, crushed turbine cowling, torn hydraulics |
| **8** | **Close-Up B:** `burning_debris.glb` | `(0.45, -1.15, 0.68)` | `0.62` | Off (Tight Macro) | Molten slag V-fissures, riveted I-beam gusset bolts, torn copper conduit strands, cornice bevels |
| **9** | **Close-Up C:** `burning_arch_keystone.glb` | `(0.35, -1.45, 0.30)` | `0.64` | Off (Tight Macro) | Diagonal split across gilded crest wings, obsidian backing contrast, molten crack depth, burning banner hem |
| **10** | **Close-Up D:** `burning_holo_wreck.glb` | `(0.55, -1.30, 0.58)` | `0.62` | Off (Tight Macro) | Exposed copper busbars/conduits, cracked touchscreens, bent amber hololamp, faceted cyan/amber crystals |
| **11** | **Close-Up E:** `scorched_gunship_panel.glb` | `(0.70, -1.25, 0.44)` | `0.64` | Off (Tight Macro) | Recessed glowing red-hot cooling louvers, 16 compressor fan blades, saber slash gouge, blaster craters |
| **12** | **Destruction Audit Summary Card** | N/A (PIL Table) | N/A | N/A | All 6 prop GLBs: `W×D×H m`, tris, MB (`<= 4.5 MB`), `1024px` PBR check, `Z_min == 0.000`, plus `bm_add_breach_rubble` cluster metrics |

> **Recommended Nocturnal Emissive Verification:** Render Tiles 8, 9, 10, and 11 with studio `world.bg.Strength = 0.25` and `KeyLight * 0.45` (matching Coruscant night luminance) so molten fissures, glowing data-crystals, burning banner hem, and red-hot turbine louvers are verified for true night-time HDR readability rather than washed out under bright softboxes.

### 6.2 Mandatory Pass / Fail Acceptance Gates (`AGENTS.md`)

An asset **FAILS** review and must be iterated before Godot integration if **any** single check below fails:

- [ ] **Film-Reference Silhouette & Scale:** Every prop has an unmistakable asymmetric *Episode III* Star Wars architectural or Republic military silhouette from all 4 cardinal angles; height aligns cleanly against the `1.00 m` / `1.82 m` scale post.
- [ ] **Zero Cheap Primitives:** Zero un-fractured boxes, zero bare flat-capped cylinders, zero smooth dome/pancake mounds, zero icosphere blobs, zero low-poly octagons (`>= 24` segments strictly enforced on every curved column, collar, conduit, rebar, and turbine shroud).
- [ ] **Multi-Layer Beveled Geometry & Clean Normals:** Visible 2-segment chamfers on masonry/metal edges, crisp `EdgeSplit` transitions without dark smooth-shading smears, zero inverted normals, zero coplanar Z-fighting faces.
- [ ] **Real 1024px PBR Texture Completeness:** Every prop exports packed `1024×1024` Albedo + OpenGL tangent-space Normal + Roughness + Metallic (on metal slots) + Emissive maps; visible roughness separation between glossy marble/bare metal (`0.18–0.32`) and matte blast soot/fracture stone (`0.84–0.96`).
- [ ] **Grounding & Runtime Contracts:** `min_z == 0.000 ± 0.002 m` on all 5 grounded props; `temple_debris_chunks.glb` exports exactly 6 meshes (`Chunk_01..Chunk_06`) each centered at local `(0, 0, 0)`; `FireAnchor` empties verified in GLB JSON node list.
- [ ] **File Size & Performance Caps:** Every prop GLB `<= 4.5 MB` (target `1.2–3.5 MB`, `audit_assets.py` passes); `temple_grand_hall.glb` & `temple_terrace_skyline.glb` `<= 18.0 MB` after `bm_add_breach_rubble` overhaul.
- [ ] **In-Engine Godot Vulkan Verification:** Capture updated screenshots of `17_grand_hall_entrance_battle.png`, `07_terrace_coruscant_venator.png`, `04_archives_blue_glow.png`, and `quest3s_preview.png` confirming: (a) organic multi-tongue non-synchronized flames with grounded ember beds and dark oil-soot smoke, (b) zero clipping/blocking on breach lanes or trooper/Jedi spawn points, (c) seamless crimson-porphyry & wet-terrace material integration, and (d) zero Quest 3 mobile shader errors or frame drops.
