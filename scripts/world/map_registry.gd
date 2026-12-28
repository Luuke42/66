class_name MapRegistry
extends RefCounted
## Data-driven Multi-Map Theater Registry (v1.26.0).
##
## Defines every Order 66 theater (Coruscant Jedi Temple live today + canonical expansion theaters
## ready for seamless multi-map deployment: Utapau Sinkhole, Kashyyyk Beachhead, Mustafar Refinery,
## Venator Star Destroyer Hangar), including canon NPC Clone Legion bindings, scene paths,
## atmosphere presets, and 3-phase Siege sector objectives.

const MAPS := [
	{
		"id": "coruscant_temple",
		"name": "Coruscant — Jedi Temple",
		"era_label": "Operation Knightfall (19 BBY)",
		"scene_path": "res://scenes/temple_arena.tscn",
		"npc_legion": "501st",
		"implemented": true,
		"supports_siege": true,
		"siege_name": "Operation Knightfall",
		"siege_sectors": [
			{
				"id": "south_portico",
				"name": "South Portico Breach",
				"center": Vector3(0.0, 0.35, 29.0),
				"radius": 7.5,
				"capture_sec": 16.0,
			},
			{
				"id": "jedi_archives",
				"name": "Jedi Archives",
				"center": Vector3(34.5, 0.05, 0.0),
				"radius": 7.5,
				"capture_sec": 18.0,
			},
			{
				"id": "high_council",
				"name": "High Council Chamber",
				"center": Vector3(0.0, 1.22, -50.0),
				"radius": 7.5,
				"capture_sec": 20.0,
			},
		],
	},
	{
		"id": "utapau",
		"name": "Utapau — Pau City Sinkhole",
		"era_label": "212th Attack Battalion (19 BBY)",
		"scene_path": "res://scenes/temple_arena.tscn",
		"npc_legion": "212th",
		"implemented": false,
		"supports_siege": true,
		"siege_name": "Battle of Utapau",
		"siege_sectors": [],
	},
	{
		"id": "kashyyyk",
		"name": "Kashyyyk — Kachirho Beachhead",
		"era_label": "41st Elite Corps (19 BBY)",
		"scene_path": "res://scenes/temple_arena.tscn",
		"npc_legion": "41st",
		"implemented": false,
		"supports_siege": true,
		"siege_name": "Defense of Kachirho",
		"siege_sectors": [],
	},
	{
		"id": "mustafar",
		"name": "Mustafar — Klegger Mining Facility",
		"era_label": "Volcanic Duel & Raid (19 BBY)",
		"scene_path": "res://scenes/temple_arena.tscn",
		"npc_legion": "501st",
		"implemented": false,
		"supports_siege": false,
		"siege_name": "",
		"siege_sectors": [],
	},
	{
		"id": "venator_hangar",
		"name": "Venator-Class Star Destroyer",
		"era_label": "Order 66 Fleet Purge (19 BBY)",
		"scene_path": "res://scenes/venator_arena.tscn",
		"npc_legion": "coruscant_guard",
		"implemented": true,
		"supports_siege": true,
		"siege_name": "Deck Lockdown",
		"siege_sectors": [
			{
				"id": "main_hangar",
				"name": "Main Starfighter Hangar",
				"center": Vector3(0.0, 0.25, 6.0),
				"radius": 8.0,
				"capture_sec": 16.0,
			},
			{
				"id": "hyperdrive_reactor",
				"name": "Hyperdrive Reactor Hall",
				"center": Vector3(46.0, 0.25, 0.0),
				"radius": 8.0,
				"capture_sec": 18.0,
			},
			{
				"id": "command_bridge",
				"name": "Command Bridge",
				"center": Vector3(0.0, 5.45, -48.0),
				"radius": 7.5,
				"capture_sec": 20.0,
			},
		],
	},
]


static func get_all_maps() -> Array:
	return MAPS.duplicate(true)


static func get_playable_maps() -> Array:
	var out: Array = []
	for m in MAPS:
		if bool(m.get("implemented", false)):
			out.append((m as Dictionary).duplicate(true))
	return out


static func get_map(map_id: String) -> Dictionary:
	var target := map_id.strip_edges().to_lower()
	for m in MAPS:
		if str(m["id"]) == target:
			return (m as Dictionary).duplicate(true)
	return (MAPS[0] as Dictionary).duplicate(true)


static func get_siege_sectors(map_id: String = "coruscant_temple") -> Array:
	var m := get_map(map_id)
	var secs: Variant = m.get("siege_sectors", [])
	return (secs as Array).duplicate(true) if secs is Array else []


static func get_scene_path(map_id: String = "coruscant_temple") -> String:
	var m := get_map(map_id)
	return str(m.get("scene_path", "res://scenes/temple_arena.tscn"))


static func has_map(map_id: String) -> bool:
	var target := map_id.strip_edges().to_lower()
	for m in MAPS:
		if str(m["id"]) == target:
			return true
	return false
