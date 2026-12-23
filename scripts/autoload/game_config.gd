extends Node
## Global configuration, weighted Jedi randomization tables, customization catalogs, and profile persistence.

const PROFILE_PATH := "user://jedi_profile.json"
const DEFAULT_TROOPER_KILL_TARGET := 50
const TOTAL_JEDI_SLOTS := 4
const TOTAL_TROOPER_SLOTS := 28

## Weighted NPC Jedi lightsaber blade colors:
## Blue 45%, Green 45%, Yellow 5%, Orange 4%, White 1%
const BLADE_COLOR_WEIGHTS := [
	{"id": "blue",   "name": "Guardian Blue",   "weight": 45, "color": Color(0.18, 0.56, 1.00)},
	{"id": "green",  "name": "Consular Green",  "weight": 45, "color": Color(0.16, 0.96, 0.30)},
	{"id": "yellow", "name": "Sentinel Yellow", "weight": 5,  "color": Color(1.00, 0.86, 0.14)},
	{"id": "orange", "name": "Sunset Orange",   "weight": 4,  "color": Color(1.00, 0.42, 0.08)},
	{"id": "white",  "name": "Ahsoka White",    "weight": 1,  "color": Color(0.92, 0.96, 1.00)},
]

const HILT_CATALOG := [
	{"id": "guardian", "name": "Temple Guardian Hilt", "path": "res://assets/weapons/hilt_guardian.glb"},
	{"id": "sentinel", "name": "Sentinel Ribbed Hilt", "path": "res://assets/weapons/hilt_sentinel.glb"},
	{"id": "consular", "name": "Consular Emitter Hilt", "path": "res://assets/weapons/hilt_consular.glb"},
	{"id": "master",   "name": "Master Thin-Neck Hilt", "path": "res://assets/weapons/hilt_master.glb"},
]

const BODY_CATALOG := [
	{"id": "male",     "name": "Male Jedi Robes",     "path": "res://assets/characters/jedi_body_male.glb"},
	{"id": "female",   "name": "Female Jedi Robes",   "path": "res://assets/characters/jedi_body_female.glb"},
	{"id": "armored",  "name": "Armored Jedi Knight", "path": "res://assets/characters/jedi_body_armored.glb"},
	{"id": "sentinel", "name": "Jedi Sentinel Coat",  "path": "res://assets/characters/jedi_body_sentinel.glb"},
]

const HEAD_CATALOG := [
	{"id": "human_male_a",        "name": "Obi-Wan Kenobi",      "species": "human",  "gender": "male",   "path": "res://assets/characters/jedi_heads/head_human_male_a.glb"},
	{"id": "human_male_b",        "name": "Anakin Skywalker",    "species": "human",  "gender": "male",   "path": "res://assets/characters/jedi_heads/head_human_male_b.glb"},
	{"id": "human_male_c",        "name": "Mace Windu",          "species": "human",  "gender": "male",   "path": "res://assets/characters/jedi_heads/head_human_male_c.glb"},
	{"id": "jedi_armored_helmet", "name": "Armored Jedi Helmet", "species": "helmet", "gender": "unisex", "path": "res://assets/characters/jedi_heads/head_jedi_armored_helmet.glb"},
]

const HOOD_CATALOG := [
	{"id": "up",   "name": "Hood Up",   "path": "res://assets/characters/jedi_hood_up.glb"},
	{"id": "down", "name": "Hood Down", "path": "res://assets/characters/jedi_hood_down.glb"},
	{"id": "none", "name": "No Hood",   "path": ""},
]

const OUTER_ROBE_CATALOG := [
	{"id": "on",  "name": "Worn (Full Cloak)",    "wear_robe": true},
	{"id": "off", "name": "No Robe (Tunic Only)", "wear_robe": false},
]

const CLONE_SKINS_MANIFEST_PATH := "res://assets/characters/clone_skins/clone_skins_manifest.json"

const CLONE_SKIN_CATALOG := [
	{
		"id": "standard_501st",
		"name": "501st Legion (Standard)",
		"callsign": "CT-501",
		"glb_path": "res://assets/characters/clone_501st.glb",
		"armor_albedo": "",
		"helmet_albedo": "",
	},
	{
		"id": "appo",
		"name": "CC-1119 'Appo' (501st Commander)",
		"callsign": "CC-1119",
		"glb_path": "res://assets/characters/clone_501st.glb",
		"armor_albedo": "res://assets/characters/clone_skins/appo_armor_albedo.png",
		"helmet_albedo": "res://assets/characters/clone_skins/appo_helmet_albedo.png",
	},
	{
		"id": "dogma",
		"name": "CT-6922 'Dogma' (501st)",
		"callsign": "CT-6922",
		"glb_path": "res://assets/characters/clone_501st.glb",
		"armor_albedo": "res://assets/characters/clone_skins/dogma_armor_albedo.png",
		"helmet_albedo": "res://assets/characters/clone_skins/dogma_helmet_albedo.png",
	},
	{
		"id": "hardcase",
		"name": "CT-5597 'Hardcase' (501st Heavy)",
		"callsign": "CT-5597",
		"glb_path": "res://assets/characters/clone_501st.glb",
		"armor_albedo": "res://assets/characters/clone_skins/hardcase_armor_albedo.png",
		"helmet_albedo": "res://assets/characters/clone_skins/hardcase_helmet_albedo.png",
	},
	{
		"id": "kix",
		"name": "CT-6116 'Kix' (501st Medic)",
		"callsign": "CT-6116",
		"glb_path": "res://assets/characters/clone_skins/clone_kix.glb",
		"armor_albedo": "",
		"helmet_albedo": "",
	},
	{
		"id": "tup",
		"name": "CT-5385 'Tup' (501st)",
		"callsign": "CT-5385",
		"glb_path": "res://assets/characters/clone_501st.glb",
		"armor_albedo": "res://assets/characters/clone_skins/tup_armor_albedo.png",
		"helmet_albedo": "res://assets/characters/clone_skins/tup_helmet_albedo.png",
	},
]

const ROBE_TINTS := [
	Color(1.00, 1.00, 1.00),
	Color(0.86, 0.78, 0.70),
	Color(0.74, 0.65, 0.56),
	Color(0.92, 0.84, 0.72),
	Color(0.68, 0.58, 0.50),
]

var trooper_kill_target: int = DEFAULT_TROOPER_KILL_TARGET
var preferred_team: String = "jedi" # "jedi" or "trooper"
var network_mode: String = "solo"   # "solo", "host", or "join"
var server_ip: String = "127.0.0.1"
var server_port: int = 7777
var mouse_sensitivity: float = 0.0024
var stick_sensitivity: float = 2.6
var player_trooper_skin: String = "standard_501st"
var randomize_npc_trooper_skins: bool = false
var npc_jedi_no_robes: bool = false
var vr_turn_mode: String = "snap" # "snap" or "smooth"
var vr_snap_angle_deg: float = 35.0
var vr_comfort_vignette: bool = true
var vr_height_offset: float = 0.0
var vr_dominant_hand: String = "right"

var _clone_skins_manifest_cache: Dictionary = {}
var _clone_skins_manifest_loaded: bool = false

var player_jedi_profile: Dictionary = {
	"body": "male",
	"head": "human_male_a",
	"hood": "up",
	"wear_robe": true,
	"robe_tint_index": 0,
	"hilt": "guardian",
	"blade_color": "blue",
}


func _ready() -> void:
	load_profile()


func get_blade_color(color_id: String) -> Color:
	for entry in BLADE_COLOR_WEIGHTS:
		if entry["id"] == color_id:
			return entry["color"]
	return Color(0.18, 0.56, 1.00)


func roll_weighted_blade_color(rng: RandomNumberGenerator = null) -> String:
	var r: int = rng.randi_range(1, 100) if rng != null else randi_range(1, 100)
	var acc := 0
	for entry in BLADE_COLOR_WEIGHTS:
		acc += int(entry["weight"])
		if r <= acc:
			return str(entry["id"])
	return "blue"


func generate_random_jedi_profile(rng: RandomNumberGenerator = null) -> Dictionary:
	var head_idx: int = rng.randi_range(0, HEAD_CATALOG.size() - 1) if rng != null else randi_range(0, HEAD_CATALOG.size() - 1)
	var head_entry: Dictionary = HEAD_CATALOG[head_idx]
	var body_pool: Array[String]
	if str(head_entry["id"]) == "jedi_armored_helmet":
		body_pool = ["armored", "sentinel", "male"]
	elif str(head_entry["gender"]) == "female":
		body_pool = ["female", "sentinel", "armored"]
	else:
		body_pool = ["male", "male", "armored", "sentinel"]
	var body_idx: int = rng.randi_range(0, body_pool.size() - 1) if rng != null else randi_range(0, body_pool.size() - 1)
	var body_id: String = body_pool[body_idx]
	var wear_robe: bool = false if npc_jedi_no_robes else ((rng.randf() if rng != null else randf()) < 0.60)
	var hood_id: String = "none"
	if wear_robe and body_id != "armored":
		hood_id = "up" if ((rng.randf() if rng != null else randf()) < 0.45) else "down"
		# Aliens with tall montrals (togruta) default hood down to avoid clipping
		if head_entry["species"] == "togruta":
			hood_id = "down"
	var hilt_idx: int = rng.randi_range(0, HILT_CATALOG.size() - 1) if rng != null else randi_range(0, HILT_CATALOG.size() - 1)
	var tint_idx: int = rng.randi_range(0, ROBE_TINTS.size() - 1) if rng != null else randi_range(0, ROBE_TINTS.size() - 1)
	return {
		"body": body_id,
		"head": str(head_entry["id"]),
		"hood": hood_id,
		"wear_robe": wear_robe,
		"robe_tint_index": tint_idx,
		"hilt": str(HILT_CATALOG[hilt_idx]["id"]),
		"blade_color": roll_weighted_blade_color(rng),
	}


func find_entry(catalog: Array, entry_id: String) -> Dictionary:
	for entry in catalog:
		if str(entry["id"]) == entry_id:
			return entry
	return catalog[0]


func _load_clone_skins_manifest() -> Dictionary:
	if _clone_skins_manifest_loaded:
		return _clone_skins_manifest_cache
	_clone_skins_manifest_loaded = true
	if not FileAccess.file_exists(CLONE_SKINS_MANIFEST_PATH):
		return _clone_skins_manifest_cache
	var f := FileAccess.open(CLONE_SKINS_MANIFEST_PATH, FileAccess.READ)
	if f == null:
		return _clone_skins_manifest_cache
	var parsed = JSON.parse_string(f.get_as_text())
	f.close()
	if typeof(parsed) == TYPE_DICTIONARY:
		_clone_skins_manifest_cache = parsed
	return _clone_skins_manifest_cache


func get_clone_skin_entry(skin_id: String) -> Dictionary:
	var base: Dictionary = find_entry(CLONE_SKIN_CATALOG, skin_id).duplicate(true)
	var manifest: Dictionary = _load_clone_skins_manifest()
	var resolved_id: String = str(base.get("id", "standard_501st"))
	var skins_dict: Dictionary = manifest.get("skins", manifest) if manifest.has("skins") and typeof(manifest["skins"]) == TYPE_DICTIONARY else manifest
	if skins_dict.has(resolved_id) and typeof(skins_dict[resolved_id]) == TYPE_DICTIONARY:
		var override_entry: Dictionary = skins_dict[resolved_id]
		for k in override_entry.keys():
			base[k] = override_entry[k]
	return base


func save_profile() -> void:
	var f := FileAccess.open(PROFILE_PATH, FileAccess.WRITE)
	if f == null:
		return
	var data: Dictionary = player_jedi_profile.duplicate(true)
	data["player_trooper_skin"] = player_trooper_skin
	data["randomize_npc_trooper_skins"] = randomize_npc_trooper_skins
	data["npc_jedi_no_robes"] = npc_jedi_no_robes
	data["vr_turn_mode"] = vr_turn_mode
	data["vr_snap_angle_deg"] = vr_snap_angle_deg
	data["vr_comfort_vignette"] = vr_comfort_vignette
	data["vr_height_offset"] = vr_height_offset
	data["vr_dominant_hand"] = vr_dominant_hand
	f.store_string(JSON.stringify(data, "\t"))
	f.close()


func load_profile() -> void:
	if not FileAccess.file_exists(PROFILE_PATH):
		return
	var f := FileAccess.open(PROFILE_PATH, FileAccess.READ)
	if f == null:
		return
	var parsed = JSON.parse_string(f.get_as_text())
	f.close()
	if typeof(parsed) == TYPE_DICTIONARY:
		for key in player_jedi_profile.keys():
			if parsed.has(key):
				player_jedi_profile[key] = parsed[key]
		# Ensure previously saved body and head ids still exist in the active catalogs
		var saved_body := str(player_jedi_profile.get("body", "male"))
		var body_found := false
		for b_entry in BODY_CATALOG:
			if str(b_entry["id"]) == saved_body:
				body_found = true
				break
		if not body_found:
			player_jedi_profile["body"] = "male"
		var saved_head := str(player_jedi_profile.get("head", "human_male_a"))
		var head_found := false
		for h_entry in HEAD_CATALOG:
			if str(h_entry["id"]) == saved_head:
				head_found = true
				break
		if not head_found:
			player_jedi_profile["head"] = "human_male_a"
		player_jedi_profile["wear_robe"] = bool(player_jedi_profile.get("wear_robe", true))
		var saved_hood := str(player_jedi_profile.get("hood", "up"))
		var hood_found := false
		for hd_entry in HOOD_CATALOG:
			if str(hd_entry["id"]) == saved_hood:
				hood_found = true
				break
		if not hood_found:
			player_jedi_profile["hood"] = "up"
		if parsed.has("player_trooper_skin"):
			var candidate_skin := str(parsed["player_trooper_skin"])
			var found := false
			for entry in CLONE_SKIN_CATALOG:
				if str(entry["id"]) == candidate_skin:
					found = true
					break
			player_trooper_skin = candidate_skin if found else "standard_501st"
		if parsed.has("randomize_npc_trooper_skins"):
			randomize_npc_trooper_skins = bool(parsed["randomize_npc_trooper_skins"])
		if parsed.has("npc_jedi_no_robes"):
			npc_jedi_no_robes = bool(parsed["npc_jedi_no_robes"])
		if parsed.has("vr_turn_mode"):
			var tm := str(parsed["vr_turn_mode"])
			vr_turn_mode = tm if (tm == "snap" or tm == "smooth") else "snap"
		if parsed.has("vr_snap_angle_deg"):
			vr_snap_angle_deg = clampf(float(parsed["vr_snap_angle_deg"]), 15.0, 90.0)
		if parsed.has("vr_comfort_vignette"):
			vr_comfort_vignette = bool(parsed["vr_comfort_vignette"])
		if parsed.has("vr_height_offset"):
			vr_height_offset = clampf(float(parsed["vr_height_offset"]), -0.5, 0.5)
		if parsed.has("vr_dominant_hand"):
			var dh := str(parsed["vr_dominant_hand"])
			vr_dominant_hand = dh if (dh == "right" or dh == "left") else "right"
