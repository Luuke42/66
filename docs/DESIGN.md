# Order 66: Fall of the Temple -- Design Specification

Version: `1.4.0`

## Core Loop & Match Rules

- **Teams:** 4 Jedi (player + AI or multiplayer peers) vs 28 501st Phase II Clone Troopers (players + AI bots).
- **Respawn Rules:**
  - Eliminated Jedi respawn as 501st Phase II Clone Troopers after `3.0s`.
  - Eliminated Clone Troopers respawn as 501st Phase II Clone Troopers after `4.0s`.
- **Victory Conditions:**
  - **501st Victory:** All 4 Jedi are eliminated (`jedi_alive == 0`).
  - **Jedi Victory:** `50` Clone Troopers are eliminated (`trooper_kills >= 50`; configurable via `GameConfig.trooper_kill_target`).
- **HUD Philosophy:** Clean, minimal diegetic/HUD presentation. No trick banners, trick-name popups, or combo-line overlays anywhere over the viewport (including the VR left inner-wrist micro-HUD, which displays only Health + Force/Cover/Flashlight status).

## Jedi Customization & Procedural NPCs

- Players can customize:
  - Body (`male`, `female`, `armored` Armored Jedi Knight, `sentinel` Jedi Sentinel Coat)
  - Head (`human_male_a` Obi-Wan Kenobi, `human_male_b` Anakin Skywalker, `human_male_c` Mace Windu, `jedi_armored_helmet` Armored Jedi Helmet)
  - Outer Robe (`on` Worn / Full Cloak, `off` No Robe / Tunic Only — also available as a global AI Jedi toggle)
  - Hood (`up`, `down`, `none`)
  - Robe & tunic shade (brown palette variants)
  - Lightsaber hilt (`guardian`, `sentinel`, `consular`, `master`)
  - Lightsaber blade color
- NPC Jedi are randomly generated with weighted blade colors:
  - **Blue:** 45%
  - **Green:** 45%
  - **Yellow:** 5%
  - **Orange:** 4%
  - **White:** 1%
- All Jedi share one refined single-blade fighting stance and moveset.
- Players can choose among **6 Phase II 501st Clone Trooper armor skins**:
  - **501st Legion (Standard)** (`standard_501st`)
  - **CC-1119 'Appo'** (`appo`)
  - **CT-6922 'Dogma'** (`dogma`)
  - **CT-5597 'Hardcase'** (`hardcase`)
  - **CT-6116 'Kix' (Medic)** (`kix`, dedicated rigged mesh with medic decals)
  - **CT-5385 'Tup'** (`tup`)

## DualShock 4 Control Layout (& KB/M Fallback)

### Shared Controls
| Action | DualShock 4 | Keyboard / Mouse |
|---|---|---|
| Move | Left Stick | WASD |
| Look | Right Stick | Mouse |
| Sprint Toggle | L3 (Left Stick Click) | Left Shift |
| Center Camera | R3 (Right Stick Click) | C |
| Pause / Controls | Options | Escape |

### Jedi Controls (Third-Person)
| Action | DualShock 4 | Keyboard / Mouse |
|---|---|---|
| Force Jump (hold higher) | X (Cross) | Space |
| Light Attack (3 hits to kill) | Square | Left Mouse Button |
| Heavy Attack (1 hit to kill) | Triangle | Q |
| Dodge (directional i-frames) | Circle | Left Alt |
| Defend / Timed Perfect Deflect | L1 | Right Mouse Button (hold) / E |
| Force Grab (hold; both sticks steer target) | L2 | F (hold) |
| Force Push (hold to charge) | R2 | G (hold/release) |
| Force Pull (near -> Force Hold -> Stab/Throw) | R1 | R |

*Note on Circle vs Heavy Attack (User-Confirmed):* `Triangle` is bound to Heavy Attack and `Circle` to Dodge so both remain instantaneous and non-conflicting on DualShock 4; for Troopers, `Tap Circle (< 0.25s)` rolls and `Hold Circle (>= 0.25s)` toggles crouch. Both are clearly displayed in the Pause/Controls screen.

*Weighted Combat Feel (`v1.4.0`):*
- **Jedi (*Jedi: Fallen Order*):** Deliberate acceleration/deceleration ramps (`WALK=2.3`, `RUN=5.1`, `SPRINT=7.6 m/s`), pivot reversal braking, steeper fall gravity (`1.65x`), knee-absorb landing recovery with camera dip & footsteps, heavier directional dodge envelope (`9.4 m/s`, `0.34 s`), soft-lock lunge stop (`1.05 m`), animation-clock hit windows, `combo_open >= active_end`, and melee rifle-butt parry/block (`try_block_melee`).
- **501st Clone Trooper (*The Division 2*):** Heavy armored inertia (`WALK=2.85`, `SPRINT=5.65`, `CROUCH=1.65`, `AIM=1.75 m/s`), pivot reversal braking, weighted combat roll (`7.6 m/s`, `0.56 s`, midpoint dip/shake, `0.26 s` recovery), heavy landing recovery, decaying recoil (`0.92°` pitch / `0.38°` yaw), and procedural left-arm `Foregrip` IK.

*Blaster Deflect Rule:*
- Holding `L1` forces the Jedi into a defensive walk speed and safely deflects frontal blaster bolts at non-lethal angles away from the shooter.
- Pressing `L1` within `0.22s` before a bolt arrives performs a **Perfect Deflect**, triggering sparks, micro hit-stop, and reflecting the bolt straight back at the exact trooper who fired it.

### Clone Trooper Controls (Third/First-Person)
| Action | DualShock 4 | Keyboard / Mouse |
|---|---|---|
| Toggle First/Third Person | D-Pad Down | V |
| Aim / Zoom | L2 | Right Mouse Button |
| Fire DC-15S | R2 | Left Mouse Button |
| Take Cover (Division-style) | R1 | E |
| Vault Low / Climb Tall (up to 2m) | X (Cross) | Space |
| Dodge Roll (tap) / Crouch Toggle (hold >= 0.25s) | Circle | Left Alt (roll) / Ctrl (crouch) |
| Melee Bash | Square | F |
| Toggle Tactical Flashlight | Triangle | T |

## Map: Coruscant Jedi Temple (Night)

Five seamlessly connected zones built at AAA film-reference quality:
1. **Grand Processional Hall:** Colonnade with angled-collar bronze/marble pillars, crimson-inlaid walkway, upper side galleries, staircases, debris, and fires.
2. **Jedi Archives:** Two-story vaulted hall with dark charcoal-slate neoclassical walls, luminous blue/cyan holobook stacks, polished geometric marble floors, reading tables, bronze busts, rose & lancet moonlight windows, and a darkened southern wing.
3. **High Council Chamber:** Night-graded circular spire chamber with panoramic Coruscant skyline windows and council chairs.
4. **Holomap Amphitheater & Dark Cloisters:** Semi-circular holomap room connected to pitch-dark stealth corridors for Jedi ambushes and Trooper flashlight hunting.
5. **Exterior Night Terrace & Skyline:** Landing terrace lined with vertical pillar lamps, 360-degree Coruscant night skyscrapers, burning upper Temple spires, and an overhead Republic Venator-class Star Destroyer.

## Networking Architecture

- `ENetMultiplayerPeer` with authoritative server logic in `NetworkManager` and `MatchManager`.
- **Solo Mode:** Offline local server authority with 31 AI bots.
- **Host Mode:** Hosts a match on UDP port `7777` (configurable) and backfills empty slots with AI bots up to 4 Jedi and 28 Troopers.
- **Join Mode:** Connects client to host IP/port and synchronizes character transforms, combat actions, Force interactions, projectiles, and respawn state.
