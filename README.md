# Order 66: Fall of the Temple

Asymmetric singleplayer/multiplayer action game built in **Godot 4.8** (Jolt Physics, Forward+) with **Blender 5.3** assets.

**Current Version:** `1.1.0`

## Concept

- **4 Jedi** (4 robe/armor bodies: Male Robes, Female Robes, Armored Jedi Knight, Jedi Sentinel Coat; 4 heads/helmets: Obi-Wan Kenobi, Anakin Skywalker, Mace Windu, Armored Jedi Helmet) vs **28 501st Phase II Clone Troopers** (6 selectable armor skins: Standard 501st, Commander Appo, Dogma, Hardcase, Medic Kix, and Tup) in the Coruscant Jedi Temple at night during Order 66.
- Jedi play like a blend of *Ghost of Tsushima* lightsaber precision combat and *Star Wars: The Force Unleashed* telekinesis.
- Clone Troopers play like *Tom Clancy's The Division* tactical cover shooting with *Battlefront*-style dodge rolls, vaulting, climbing, and first/third-person toggling.
- **Respawn & Win Rules:**
  - A fallen Jedi respawns as a 501st Clone Trooper.
  - A fallen Clone Trooper respawns as a 501st Clone Trooper.
  - Match ends when **all Jedi are eliminated** (Trooper Victory) or **more than 50 Clone Troopers are eliminated** (Jedi Victory).

## Tech Stack

- Engine: Godot 4.8 (Forward+, Jolt Physics)
- 3D Pipeline: Blender 5.3.1 -> glTF 2.0 (`.glb`) with embedded PBR textures
- Networking: Godot `ENetMultiplayerPeer` (Solo w/ 31 bots, Host, Join)
- Language: GDScript (100% English UI, code, and documentation)

## Controls (DualShock 4 / Keyboard & Mouse)

See [docs/DESIGN.md](docs/DESIGN.md) for the complete control scheme, gameplay mechanics, and architecture, and [docs/REFERENCES.md](docs/REFERENCES.md) for the visual reference catalog.

## Building & Running

Open `project.godot` in Godot 4.8 and run the main scene (`res://scenes/ui/main_menu.tscn`).
