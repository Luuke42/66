class_name CampaignManager
extends RefCounted
## Order 66: Fall of the Temple — Single-Player Padawan Campaign Progress & Level Registry (v3.0.0).
##
## Static helper class managing:
## - The 5-chapter single-player campaign progression (`CAMPAIGN_LEVELS`)
## - Atomic persistent save/load (`user://campaign_progress.json`)
## - Forged modular lightsaber sync with `GameConfig.player_jedi_profile`
## - End-of-campaign unlock flags (Mace Windu Electrum preset, Darth Jar Jar Dojo Trial & Kyber Crystal)
## - Clean scene transitions via `SceneTransition` (with safe fallback to `SceneTree.change_scene_to_file`)

const PROGRESS_PATH := "user://campaign_progress.json"
const PROGRESS_SCHEMA_VERSION := 1

const CAMPAIGN_LEVELS: Array[Dictionary] = [
	{
		"index": 1,
		"id": "level1_workshop",
		"title": "I. THE FORGE OF ILUM",
		"subtitle": "Jedi Temple Lightsaber Workshop — Coruscant",
		"scene": "res://scenes/campaign/level1_saber_workshop.tscn",
	},
	{
		"index": 2,
		"id": "level2_temple_escape",
		"title": "II. FALL OF THE TEMPLE",
		"subtitle": "Burning Grand Hall to Temple Hangar — Order 66",
		"scene": "res://scenes/campaign/level2_temple_escape.tscn",
	},
	{
		"index": 3,
		"id": "level3_eta2_flight",
		"title": "III. CORUSCANT BLOCKADE",
		"subtitle": "Eta-2 Actis Interceptor — Orbital Escape",
		"scene": "res://scenes/campaign/level3_eta2_flight.tscn",
	},
	{
		"index": 4,
		"id": "level4_venator_escape",
		"title": "IV. VENATOR BREAKOUT",
		"subtitle": "Republic Star Destroyer — Tractor Beam Sabotage",
		"scene": "res://scenes/campaign/level4_venator_escape.tscn",
	},
	{
		"index": 5,
		"id": "level5_naboo_finale",
		"title": "V. SHADOW OVER NABOO",
		"subtitle": "Theed Royal Hangar — Final Reckoning",
		"scene": "res://scenes/campaign/level5_naboo_finale.tscn",
	},
]

const DEFAULT_FORGED_SABER: Dictionary = {
	"blade_color": "blue",
	"emitter": "anakin_graflex",
	"switch": "graflex_clamp",
	"sleeve": "t_track_grips",
	"pommel": "graflex_dring",
}

static var _cached_progress: Dictionary = {}
static var _cache_loaded: bool = false


static func get_level_count() -> int:
	return CAMPAIGN_LEVELS.size()


static func get_level_info(level_idx: int) -> Dictionary:
	if level_idx < 1 or level_idx > CAMPAIGN_LEVELS.size():
		return {}
	return (CAMPAIGN_LEVELS[level_idx - 1] as Dictionary).duplicate(true)


static func get_level_by_id(level_id: String) -> Dictionary:
	var target := level_id.strip_edges().to_lower()
	for entry in CAMPAIGN_LEVELS:
		if str(entry.get("id", "")).to_lower() == target:
			return entry.duplicate(true)
	return {}


static func get_default_progress() -> Dictionary:
	return {
		"schema_version": PROGRESS_SCHEMA_VERSION,
		"highest_unlocked_level": 1,
		"completed_campaign": false,
		"forged_saber": DEFAULT_FORGED_SABER.duplicate(true),
		"unlocked_mace_electrum": false,
		"unlocked_jarjar_dojo_trial": false,
		"unlocked_jarjar_crystal": false,
	}


static func sanitize_forged_saber(raw: Variant) -> Dictionary:
	var out: Dictionary = DEFAULT_FORGED_SABER.duplicate(true)
	if not (raw is Dictionary):
		return out
	var d := raw as Dictionary
	var blade := str(d.get("blade_color", out["blade_color"])).strip_edges().to_lower()
	if not blade.is_empty():
		out["blade_color"] = blade
	for key in ["emitter", "switch", "sleeve", "pommel"]:
		var alt_key := "saber_%s" % key
		var val := str(d.get(key, d.get(alt_key, out[key]))).strip_edges().to_lower()
		if not val.is_empty():
			out[key] = val
	return out


static func sanitize_progress(raw: Variant) -> Dictionary:
	var out: Dictionary = get_default_progress()
	if not (raw is Dictionary):
		return out
	var d := raw as Dictionary
	out["schema_version"] = PROGRESS_SCHEMA_VERSION
	out["highest_unlocked_level"] = clampi(int(d.get("highest_unlocked_level", 1)), 1, CAMPAIGN_LEVELS.size())
	out["completed_campaign"] = bool(d.get("completed_campaign", false))
	out["forged_saber"] = sanitize_forged_saber(d.get("forged_saber", {}))
	out["unlocked_mace_electrum"] = bool(d.get("unlocked_mace_electrum", false))
	out["unlocked_jarjar_dojo_trial"] = bool(d.get("unlocked_jarjar_dojo_trial", false))
	out["unlocked_jarjar_crystal"] = bool(d.get("unlocked_jarjar_crystal", false))
	if out["completed_campaign"]:
		out["highest_unlocked_level"] = CAMPAIGN_LEVELS.size()
	return out


static func load_progress(force_reload: bool = false) -> Dictionary:
	if _cache_loaded and not force_reload and not _cached_progress.is_empty():
		return _cached_progress.duplicate(true)
	var loaded: Dictionary = get_default_progress()
	if FileAccess.file_exists(PROGRESS_PATH):
		var f := FileAccess.open(PROGRESS_PATH, FileAccess.READ)
		if f != null:
			var raw_text := f.get_as_text()
			f.close()
			if not raw_text.strip_edges().is_empty():
				var parsed: Variant = JSON.parse_string(raw_text)
				if parsed is Dictionary:
					loaded = sanitize_progress(parsed)
	_cached_progress = loaded.duplicate(true)
	_cache_loaded = true
	return _cached_progress.duplicate(true)


static func save_progress(data: Dictionary = {}) -> bool:
	if not data.is_empty():
		_cached_progress = sanitize_progress(data)
		_cache_loaded = true
	elif not _cache_loaded or _cached_progress.is_empty():
		_cached_progress = get_default_progress()
		_cache_loaded = true
	else:
		_cached_progress = sanitize_progress(_cached_progress)

	var json_str := JSON.stringify(_cached_progress, "\t")
	var tmp_path := "%s.tmp" % PROGRESS_PATH
	var f := FileAccess.open(tmp_path, FileAccess.WRITE)
	if f == null:
		f = FileAccess.open(PROGRESS_PATH, FileAccess.WRITE)
		if f == null:
			return false
		f.store_string(json_str)
		f.close()
		return true
	f.store_string(json_str)
	f.close()

	var abs_tmp := ProjectSettings.globalize_path(tmp_path)
	var abs_dst := ProjectSettings.globalize_path(PROGRESS_PATH)
	var rename_err := DirAccess.rename_absolute(abs_tmp, abs_dst)
	if rename_err != OK:
		var direct := FileAccess.open(PROGRESS_PATH, FileAccess.WRITE)
		if direct == null:
			return false
		direct.store_string(json_str)
		direct.close()
		DirAccess.remove_absolute(abs_tmp)
	return true


static func reset_progress() -> Dictionary:
	_cached_progress = get_default_progress()
	_cache_loaded = true
	save_progress(_cached_progress)
	return _cached_progress.duplicate(true)


static func unlock_level(idx: int) -> int:
	var prog := load_progress()
	var target := clampi(idx, 1, CAMPAIGN_LEVELS.size())
	var cur := int(prog.get("highest_unlocked_level", 1))
	if target > cur:
		prog["highest_unlocked_level"] = target
		save_progress(prog)
	return int(prog["highest_unlocked_level"])


static func is_level_unlocked(idx: int) -> bool:
	var prog := load_progress()
	return idx >= 1 and idx <= int(prog.get("highest_unlocked_level", 1))


static func get_highest_unlocked_level() -> int:
	var prog := load_progress()
	return clampi(int(prog.get("highest_unlocked_level", 1)), 1, CAMPAIGN_LEVELS.size())


static func mark_campaign_completed() -> Dictionary:
	var prog := load_progress()
	prog["completed_campaign"] = true
	prog["highest_unlocked_level"] = CAMPAIGN_LEVELS.size()
	prog["unlocked_mace_electrum"] = true
	prog["unlocked_jarjar_dojo_trial"] = true
	prog["unlocked_jarjar_crystal"] = true
	save_progress(prog)
	return prog.duplicate(true)


static func is_jarjar_dojo_trial_unlocked() -> bool:
	var prog := load_progress()
	return bool(prog.get("unlocked_jarjar_dojo_trial", false))


static func is_mace_electrum_unlocked() -> bool:
	var prog := load_progress()
	return bool(prog.get("unlocked_mace_electrum", false))


static func is_jarjar_crystal_unlocked() -> bool:
	var prog := load_progress()
	return bool(prog.get("unlocked_jarjar_crystal", false))


static func set_forged_saber(cfg: Dictionary) -> Dictionary:
	var prog := load_progress()
	var san_saber := sanitize_forged_saber(cfg)
	prog["forged_saber"] = san_saber.duplicate(true)
	save_progress(prog)
	_sync_forged_saber_to_game_config(san_saber)
	return san_saber


static func get_forged_saber() -> Dictionary:
	var prog := load_progress()
	return sanitize_forged_saber(prog.get("forged_saber", {}))


static func build_jedi_profile_with_forged_saber(base_profile: Dictionary = {}) -> Dictionary:
	var game_cfg := _get_autoload("GameConfig")
	var working: Dictionary = base_profile.duplicate(true)
	if working.is_empty() and game_cfg != null and "player_jedi_profile" in game_cfg:
		var raw_p: Variant = game_cfg.get("player_jedi_profile")
		if raw_p is Dictionary:
			working = (raw_p as Dictionary).duplicate(true)
	var forged := get_forged_saber()
	working["blade_color"] = str(forged["blade_color"])
	working["saber_emitter"] = str(forged["emitter"])
	working["saber_switch"] = str(forged["switch"])
	working["saber_sleeve"] = str(forged["sleeve"])
	working["saber_pommel"] = str(forged["pommel"])
	working["saber_preset"] = "custom"
	if game_cfg != null and game_cfg.has_method("sanitize_jedi_profile"):
		return game_cfg.call("sanitize_jedi_profile", working)
	return working


static func transition_to_level(tree: SceneTree, level_idx: int) -> bool:
	var info := get_level_info(level_idx)
	if info.is_empty():
		return false
	var scene_path := str(info.get("scene", ""))
	if scene_path.is_empty() or not ResourceLoader.exists(scene_path):
		push_warning("CampaignManager: Scene does not exist yet: %s" % scene_path)
		return false

	var active_tree := tree
	if active_tree == null:
		active_tree = Engine.get_main_loop() as SceneTree
	if active_tree == null:
		return false

	var game_cfg := _get_autoload_from_tree(active_tree, "GameConfig")
	if game_cfg != null:
		if "game_mode" in game_cfg:
			game_cfg.set("game_mode", "campaign")
		if "preferred_team" in game_cfg:
			game_cfg.set("preferred_team", "jedi")
		if game_cfg.has_method("clear_gameplay_input_blocks"):
			game_cfg.call("clear_gameplay_input_blocks")

	var match_mgr := _get_autoload_from_tree(active_tree, "MatchManager")
	if match_mgr != null:
		if "match_active" in match_mgr:
			match_mgr.set("match_active", false)
		if "winner" in match_mgr:
			match_mgr.set("winner", "")

	var scene_trans := _get_autoload_from_tree(active_tree, "SceneTransition")
	var title := str(info.get("title", "ORDER 66 — CAMPAIGN"))
	var subtitle := str(info.get("subtitle", "Loading chapter..."))
	if scene_trans != null and scene_trans.has_method("transition_to_scene"):
		var busy := bool(scene_trans.call("is_transitioning")) if scene_trans.has_method("is_transitioning") else false
		if not busy:
			scene_trans.call("transition_to_scene", scene_path, title, subtitle)
			return true

	return active_tree.change_scene_to_file(scene_path) == OK


static func _sync_forged_saber_to_game_config(forged: Dictionary) -> void:
	var game_cfg := _get_autoload("GameConfig")
	if game_cfg == null:
		return
	if "player_jedi_profile" in game_cfg:
		var prof: Dictionary = {}
		var raw_p: Variant = game_cfg.get("player_jedi_profile")
		if raw_p is Dictionary:
			prof = (raw_p as Dictionary).duplicate(true)
		prof["blade_color"] = str(forged.get("blade_color", "blue"))
		prof["saber_emitter"] = str(forged.get("emitter", "anakin_graflex"))
		prof["saber_switch"] = str(forged.get("switch", "graflex_clamp"))
		prof["saber_sleeve"] = str(forged.get("sleeve", "t_track_grips"))
		prof["saber_pommel"] = str(forged.get("pommel", "graflex_dring"))
		prof["saber_preset"] = "custom"
		if game_cfg.has_method("sanitize_jedi_profile"):
			prof = game_cfg.call("sanitize_jedi_profile", prof)
		game_cfg.set("player_jedi_profile", prof)
	if game_cfg.has_method("save_profile"):
		game_cfg.call("save_profile")


static func _get_autoload(autoload_name: String) -> Node:
	var tree := Engine.get_main_loop() as SceneTree
	if tree == null:
		return null
	return _get_autoload_from_tree(tree, autoload_name)


static func _get_autoload_from_tree(tree: SceneTree, autoload_name: String) -> Node:
	if tree == null or tree.root == null:
		return null
	return tree.root.get_node_or_null(autoload_name)
