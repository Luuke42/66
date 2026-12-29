extends Node
## Authoritative Order 66 match state, respawn rules, and victory conditions.
##
## Rules:
## - 4 Jedi vs 501st Phase II Clone Troopers (dynamic LAAT/i wave pacing).
## - Anti-Snowball Jedi Reinforcement Pool (4 shared Jedi reinforcements): fallen Jedi respawn
##   as Jedi at a safe Temple sanctuary until the pool reaches 0.
## - Once Jedi reinforcements are exhausted, fallen Jedi convert to 501st Clone Troopers, and the
##   final 1-2 surviving Jedi receive the Heroic Last-Stand buff.
## - Dead Clone Troopers respawn via dynamic LAAT/i insertion waves.
## - Troopers win when all Jedi are eliminated (jedi_alive == 0 and no Jedi reinforcements remain).
## - Jedi win when the trooper kill target is reached (trooper_kills >= kill_target).

signal state_updated(jedi_alive: int, trooper_alive: int, trooper_kills: int, kill_target: int)
signal match_ended(winner: String, reason: String)
signal respawn_requested(team_to_spawn: String, is_player: bool, peer_id: int)
signal last_stand_changed(tier: int)
signal knightfall_updated(phase_idx: int, sector_count: int, progress: float, contested: bool, sector_name: String)

const JEDI_RESPAWN_DELAY := 1.5
const JEDI_REINFORCE_RESPAWN_DELAY := 5.0
const TROOPER_RESPAWN_DELAY := 1.5
const DEFAULT_JEDI_REINFORCEMENTS := 4
const SIEGE_SYNC_INTERVAL := 0.10
const BATTLE_DIRECTOR_SCRIPT_PATH := "res://scripts/ai/battle_director.gd"
const JEDI_AI_SCRIPT_PATH := "res://scripts/ai/jedi_ai.gd"

var match_active: bool = false
var jedi_alive: int = 0
var jedi_reinforcements: int = DEFAULT_JEDI_REINFORCEMENTS
var jedi_max_reinforcements: int = DEFAULT_JEDI_REINFORCEMENTS
var trooper_alive: int = 0
var trooper_kills: int = 0
var jedi_kills: int = 0
var kill_target: int = 50
var winner: String = ""
var elapsed_time: float = 0.0

var _pending_respawns: Array[Dictionary] = []
var _last_stand_tier: int = 0
var is_knightfall: bool = false
var knightfall_phase: int = 0
var knightfall_progress: float = 0.0
var knightfall_contested: bool = false
var knightfall_sectors: Array = []
var _siege_sync_timer: float = 0.0
var _battle_director_script: Script = null
var _jedi_ai_script: Script = null


func _exit_tree() -> void:
	Engine.time_scale = 1.0


func _get_battle_director_script() -> Script:
	if _battle_director_script == null and ResourceLoader.exists(BATTLE_DIRECTOR_SCRIPT_PATH):
		_battle_director_script = load(BATTLE_DIRECTOR_SCRIPT_PATH) as Script
	return _battle_director_script


func _get_jedi_ai_script() -> Script:
	if _jedi_ai_script == null and ResourceLoader.exists(JEDI_AI_SCRIPT_PATH):
		_jedi_ai_script = load(JEDI_AI_SCRIPT_PATH) as Script
	return _jedi_ai_script


## Clears transient round/combat runtime state so slow-mo, tactical contact boards, and
## multi-Jedi duel engagement tokens never leak across rounds, restarts, or mode transitions.
func _cleanup_round_runtime_state() -> void:
	Engine.time_scale = 1.0
	var bd: Script = _get_battle_director_script()
	if bd != null and bd.has_method("clear_contacts"):
		bd.call("clear_contacts")
	var jai: Script = _get_jedi_ai_script()
	if jai != null and jai.has_method("reset_engagement_tokens"):
		jai.call("reset_engagement_tokens")
	var nm: Node = get_node_or_null("/root/NetworkManager")
	if nm != null and nm.has_method("clear_match_replication_caches"):
		nm.call("clear_match_replication_caches")


func get_jedi_respawn_time(use_reinforcement_pool: bool = false) -> float:
	return JEDI_REINFORCE_RESPAWN_DELAY if use_reinforcement_pool else JEDI_RESPAWN_DELAY


func get_jedi_reinforce_respawn_time() -> float:
	return JEDI_REINFORCE_RESPAWN_DELAY


func get_trooper_respawn_time() -> float:
	return TROOPER_RESPAWN_DELAY


## Canonical active match mode identifier ("jedi_hunt", "order66_siege", "sandbox", "explore").
func get_active_mode_id() -> String:
	if GameConfig.is_debug_mode():
		return "sandbox"
	if GameConfig.is_explore_mode():
		return "explore"
	if is_knightfall or GameConfig.is_knightfall_mode():
		return "order66_siege"
	return "jedi_hunt"


func get_match_rules_summary() -> Dictionary:
	return {
		"mode_id": get_active_mode_id(),
		"jedi_respawn_time": get_jedi_respawn_time(false),
		"jedi_reinforce_respawn_time": get_jedi_reinforce_respawn_time(),
		"trooper_respawn_time": get_trooper_respawn_time(),
		"jedi_reinforcements": jedi_reinforcements,
		"jedi_max_reinforcements": jedi_max_reinforcements,
		"kill_target": kill_target if match_active else GameConfig.trooper_kill_target,
		"is_knightfall": is_knightfall,
		"knightfall_phase": knightfall_phase,
		"knightfall_sector_count": knightfall_sectors.size(),
	}


func reset_match(sync_clients: bool = true) -> void:
	match_active = false
	jedi_alive = 0
	jedi_reinforcements = DEFAULT_JEDI_REINFORCEMENTS
	jedi_max_reinforcements = DEFAULT_JEDI_REINFORCEMENTS
	trooper_alive = 0
	trooper_kills = 0
	jedi_kills = 0
	kill_target = GameConfig.trooper_kill_target
	winner = ""
	elapsed_time = 0.0
	_pending_respawns.clear()
	_last_stand_tier = 0
	is_knightfall = false
	knightfall_phase = 0
	knightfall_progress = 0.0
	knightfall_contested = false
	knightfall_sectors.clear()
	_siege_sync_timer = 0.0
	_cleanup_round_runtime_state()
	state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)
	_emit_knightfall_update()
	if sync_clients:
		_sync_state_to_clients()
		sync_siege_state()


func start_match(initial_jedi: int = 4, initial_troopers: int = -1, target_kills: int = -1, initial_jedi_reinforcements: int = DEFAULT_JEDI_REINFORCEMENTS) -> void:
	_cleanup_round_runtime_state()
	jedi_alive = initial_jedi
	jedi_reinforcements = maxi(0, initial_jedi_reinforcements)
	jedi_max_reinforcements = jedi_reinforcements
	trooper_alive = initial_troopers if initial_troopers >= 0 else GameConfig.trooper_count
	trooper_kills = 0
	jedi_kills = 0
	kill_target = target_kills if target_kills > 0 else GameConfig.trooper_kill_target
	winner = ""
	elapsed_time = 0.0
	_pending_respawns.clear()
	_last_stand_tier = 0
	is_knightfall = GameConfig.is_knightfall_mode()
	knightfall_phase = 0
	knightfall_progress = 0.0
	knightfall_contested = false
	knightfall_sectors = MapRegistry.get_siege_sectors(GameConfig.active_map_id) if is_knightfall else []
	_siege_sync_timer = 0.0
	match_active = true
	_refresh_last_stand_tier(false)
	state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)
	_emit_knightfall_update()
	_sync_state_to_clients()
	sync_siege_state()


func stop_match() -> void:
	match_active = false
	winner = ""
	_pending_respawns.clear()
	_last_stand_tier = 0
	is_knightfall = false
	knightfall_phase = 0
	knightfall_progress = 0.0
	knightfall_contested = false
	knightfall_sectors.clear()
	_siege_sync_timer = 0.0
	_cleanup_round_runtime_state()
	state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)
	_emit_knightfall_update()


func get_active_knightfall_sector() -> Dictionary:
	if not is_knightfall or knightfall_phase < 0 or knightfall_phase >= knightfall_sectors.size():
		return {}
	return knightfall_sectors[knightfall_phase] as Dictionary


func get_knightfall_state() -> Dictionary:
	var sec := get_active_knightfall_sector()
	return {
		"active": is_knightfall,
		"phase": knightfall_phase,
		"sector_count": knightfall_sectors.size(),
		"progress": knightfall_progress,
		"contested": knightfall_contested,
		"sector_name": str(sec.get("name", "")),
		"center": sec.get("center", Vector3.ZERO),
		"radius": float(sec.get("radius", 7.5)),
	}


func step_knightfall_capture(troopers_in_zone: int, jedi_in_zone: int, delta: float) -> void:
	if not NetworkManager.is_authority():
		return
	if not match_active or not is_knightfall or knightfall_sectors.is_empty():
		return
	if knightfall_phase >= knightfall_sectors.size():
		return
	var sec: Dictionary = knightfall_sectors[knightfall_phase]
	var cap_sec := maxf(float(sec.get("capture_sec", 16.0)), 1.0)
	var prev_prog := knightfall_progress
	var prev_cont := knightfall_contested
	knightfall_contested = (troopers_in_zone > 0 and jedi_in_zone > 0)
	if troopers_in_zone > 0 and jedi_in_zone == 0:
		var mult := 1.0 + 0.35 * minf(float(troopers_in_zone - 1), 3.0)
		knightfall_progress = minf(1.0, knightfall_progress + (mult / cap_sec) * delta)
	elif jedi_in_zone > 0 and troopers_in_zone == 0 and knightfall_progress > 0.0:
		knightfall_progress = maxf(0.0, knightfall_progress - (0.65 / cap_sec) * delta)
	if knightfall_progress >= 1.0:
		knightfall_phase += 1
		knightfall_progress = 0.0
		knightfall_contested = false
		if knightfall_phase >= knightfall_sectors.size():
			_emit_knightfall_update()
			sync_siege_state()
			var siege_msg := "The Coruscant Guard has seized the Command Bridge — Venator Deck Lockdown complete." if GameConfig.active_map_id == "venator_hangar" else "The 501st Legion has seized the High Council Chamber — Operation Knightfall complete."
			_finish_match("troopers", siege_msg)
			return
		if DisplayServer.get_name() != "headless":
			AudioManager.play_2d("force_push_charge", -7.0)
		_emit_knightfall_update()
		sync_siege_state()
		return
	var contested_changed := knightfall_contested != prev_cont
	if absf(knightfall_progress - prev_prog) > 0.002 or contested_changed:
		_emit_knightfall_update()
		_siege_sync_timer -= delta
		if contested_changed or _siege_sync_timer <= 0.0:
			_siege_sync_timer = SIEGE_SYNC_INTERVAL
			_sync_siege_progress_to_clients()


func _emit_knightfall_update() -> void:
	var sec := get_active_knightfall_sector()
	knightfall_updated.emit(
		knightfall_phase,
		knightfall_sectors.size(),
		knightfall_progress,
		knightfall_contested,
		str(sec.get("name", ""))
	)


func cancel_pending_respawns_for_peer(left_peer_id: int) -> void:
	if left_peer_id <= 0:
		return
	for i in _pending_respawns.size():
		if int(_pending_respawns[i].get("peer_id", 0)) == left_peer_id:
			# Convert disconnecting player's pending respawn into an AI unit so roster stays balanced.
			_pending_respawns[i]["is_player"] = false
			_pending_respawns[i]["peer_id"] = 0


func apply_remote_snapshot(
	ja: int,
	ta: int,
	tk: int,
	kt: int,
	active: bool,
	elapsed: float,
	jr: int = -1,
	kf_active: Variant = null,
	kf_phase: int = -1,
	kf_progress: float = -1.0,
	kf_contested: Variant = null
) -> void:
	jedi_alive = ja
	if jr >= 0:
		jedi_reinforcements = jr
	trooper_alive = ta
	trooper_kills = tk
	kill_target = kt
	match_active = active
	if active:
		winner = ""
	elapsed_time = elapsed
	if kf_active != null:
		is_knightfall = (kf_active == true)
	elif active and not is_knightfall and GameConfig.is_knightfall_mode():
		is_knightfall = true
	if is_knightfall:
		if knightfall_sectors.is_empty():
			knightfall_sectors = MapRegistry.get_siege_sectors(GameConfig.active_map_id)
		if kf_phase >= 0:
			knightfall_phase = clampi(kf_phase, 0, knightfall_sectors.size())
		if kf_progress >= 0.0:
			knightfall_progress = clampf(kf_progress, 0.0, 1.0)
		if kf_contested != null:
			knightfall_contested = (kf_contested == true)
	else:
		knightfall_sectors.clear()
		knightfall_phase = 0
		knightfall_progress = 0.0
		knightfall_contested = false
	_pending_respawns.clear()
	_refresh_last_stand_tier(false)
	state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)
	_emit_knightfall_update()


func adjust_trooper_alive(delta: int) -> void:
	if not match_active or delta == 0:
		return
	trooper_alive = maxi(1, trooper_alive + delta)
	state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)
	_sync_state_to_clients()


func _count_pending_jedi_respawns() -> int:
	var n := 0
	for req in _pending_respawns:
		if str(req.get("team", "trooper")) == "jedi":
			n += 1
	return n


func has_pending_jedi_respawn_for_peer(pid: int) -> bool:
	for req in _pending_respawns:
		if str(req.get("team", "trooper")) == "jedi" and bool(req.get("is_player", false)) and int(req.get("peer_id", 0)) == pid:
			return true
	return false


## Returns Heroic Last-Stand tier when Jedi reinforcements are exhausted:
## 0 = normal, 1 = 2 Jedi remaining, 2 = Final Jedi Standing!
func get_jedi_last_stand_tier() -> int:
	if not match_active:
		return 0
	if jedi_reinforcements > 0 or _count_pending_jedi_respawns() > 0:
		return 0
	if jedi_alive == 1:
		return 2
	if jedi_alive == 2:
		return 1
	return 0


func _refresh_last_stand_tier(play_cue: bool = true) -> void:
	var new_tier := get_jedi_last_stand_tier()
	if new_tier != _last_stand_tier:
		var prev := _last_stand_tier
		_last_stand_tier = new_tier
		last_stand_changed.emit(new_tier)
		if play_cue and new_tier > prev and DisplayServer.get_name() != "headless":
			AudioManager.play_2d("force_push_charge", -10.0)


func _process(delta: float) -> void:
	if not match_active:
		return
	elapsed_time += delta
	if not NetworkManager.is_authority():
		return
	var i := _pending_respawns.size() - 1
	while i >= 0:
		_pending_respawns[i]["timer"] -= delta
		if _pending_respawns[i]["timer"] <= 0.0:
			var req: Dictionary = _pending_respawns[i]
			_pending_respawns.remove_at(i)
			var spawn_team := str(req.get("team", "trooper"))
			if spawn_team == "jedi":
				jedi_alive += 1
				_refresh_last_stand_tier(false)
				respawn_requested.emit("jedi", bool(req["is_player"]), int(req["peer_id"]))
			else:
				trooper_alive += 1
				respawn_requested.emit("trooper", bool(req["is_player"]), int(req["peer_id"]))
			state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)
			_sync_state_to_clients()
		i -= 1


func register_jedi_death(is_player: bool, peer_id: int = 1, instant_respawn_for_test: bool = false) -> void:
	if not match_active:
		return
	jedi_alive = maxi(0, jedi_alive - 1)
	jedi_kills += 1
	# Anti-Snowball Jedi Reinforcement Pool: consume a shared reinforcement life instead of instant Trooper conversion!
	if jedi_reinforcements > 0:
		jedi_reinforcements -= 1
		if instant_respawn_for_test:
			jedi_alive += 1
			respawn_requested.emit("jedi", is_player, peer_id)
		else:
			_pending_respawns.append({
				"timer": JEDI_REINFORCE_RESPAWN_DELAY,
				"team": "jedi",
				"is_player": is_player,
				"peer_id": peer_id,
			})
		_refresh_last_stand_tier(true)
		state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)
		_sync_state_to_clients()
		return

	if jedi_alive <= 0 and _count_pending_jedi_respawns() <= 0:
		var elim_msg := "All Jedi aboard the Venator have been eliminated." if GameConfig.active_map_id == "venator_hangar" else "All Jedi in the Temple have been eliminated."
		_finish_match("troopers", elim_msg)
		return
	# Once Jedi reinforcements are exhausted, fallen Jedi convert into 501st Clone Troopers.
	if instant_respawn_for_test:
		trooper_alive += 1
		respawn_requested.emit("trooper", is_player, peer_id)
	else:
		_pending_respawns.append({
			"timer": JEDI_RESPAWN_DELAY,
			"team": "trooper",
			"is_player": is_player,
			"peer_id": peer_id,
		})
	_refresh_last_stand_tier(true)
	state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)
	_sync_state_to_clients()


func register_trooper_death(is_player: bool, peer_id: int = 1, instant_respawn_for_test: bool = false) -> void:
	if not match_active:
		return
	trooper_alive = maxi(0, trooper_alive - 1)
	trooper_kills += 1
	if trooper_kills >= kill_target:
		_finish_match("jedi", "%d Clone Troopers have fallen." % kill_target)
		return
	# Fallen Clone Troopers always respawn as 501st Clone Troopers
	if instant_respawn_for_test:
		trooper_alive += 1
		respawn_requested.emit("trooper", is_player, peer_id)
	else:
		_pending_respawns.append({
			"timer": TROOPER_RESPAWN_DELAY,
			"team": "trooper",
			"is_player": is_player,
			"peer_id": peer_id,
		})
	state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)
	_sync_state_to_clients()


func _finish_match(winning_team: String, reason: String) -> void:
	match_active = false
	winner = winning_team
	_pending_respawns.clear()
	_last_stand_tier = 0
	_cleanup_round_runtime_state()
	state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)
	if winning_team == "jedi":
		AudioManager.play_2d("victory_jedi", -4.0)
	else:
		AudioManager.play_2d("victory_trooper", -4.0)
	match_ended.emit(winning_team, reason)
	if NetworkManager.is_online and multiplayer.is_server() and is_inside_tree():
		rpc("_rpc_match_ended", winning_team, reason, jedi_alive, trooper_alive, trooper_kills, kill_target)


func _sync_state_to_clients() -> void:
	if NetworkManager.is_online and multiplayer.is_server() and is_inside_tree():
		rpc("_rpc_sync_match_state", jedi_alive, trooper_alive, trooper_kills, kill_target, match_active, jedi_reinforcements)


func get_siege_sync_payload() -> Dictionary:
	return {
		"map_id": GameConfig.active_map_id,
		"match_mode": GameConfig.match_mode,
		"game_mode": GameConfig.game_mode,
		"arena_size": GameConfig.temple_arena_size,
		"active": is_knightfall,
		"phase": knightfall_phase,
		"sector_count": knightfall_sectors.size(),
		"progress": knightfall_progress,
		"contested": knightfall_contested,
		"match_active": match_active,
		"jedi_alive": jedi_alive,
		"jedi_reinforcements": jedi_reinforcements,
		"jedi_max_reinforcements": jedi_max_reinforcements,
		"trooper_alive": trooper_alive,
		"trooper_kills": trooper_kills,
		"kill_target": kill_target,
		"elapsed_time": elapsed_time,
		"winner": winner,
	}


## Authoritative reliable Operation Knightfall Siege & ticket state broadcast (all peers or late-join peer_id).
func sync_siege_state(target_peer_id: int = 0) -> void:
	if not (NetworkManager.is_online and multiplayer.is_server() and is_inside_tree()):
		return
	var payload: Dictionary = get_siege_sync_payload()
	if target_peer_id > 1:
		rpc_id(target_peer_id, "_rpc_sync_siege_state", payload)
	else:
		rpc("_rpc_sync_siege_state", payload)


func _sync_siege_progress_to_clients() -> void:
	if NetworkManager.is_online and multiplayer.is_server() and is_inside_tree():
		rpc("_rpc_sync_siege_progress", knightfall_phase, knightfall_progress, knightfall_contested)


func apply_siege_state(state: Dictionary) -> void:
	if state.is_empty():
		return
	var map_id: String = str(state.get("map_id", ""))
	if not map_id.is_empty() and MapRegistry.has_map(map_id):
		GameConfig.active_map_id = map_id
		NetworkManager.host_map_id = map_id
	var m_mode: String = str(state.get("match_mode", ""))
	if not m_mode.is_empty() and GameConfig.MATCH_MODES.has(m_mode):
		GameConfig.match_mode = m_mode
		NetworkManager.host_match_mode = m_mode
	var a_size: String = str(state.get("arena_size", ""))
	if not a_size.is_empty() and GameConfig.TEMPLE_ARENA_SIZES.has(a_size):
		GameConfig.temple_arena_size = a_size
		NetworkManager.host_arena_size = a_size
	var prev_phase: int = knightfall_phase
	is_knightfall = state.get("active", false) == true
	if is_knightfall:
		knightfall_sectors = MapRegistry.get_siege_sectors(GameConfig.active_map_id)
		knightfall_phase = clampi(int(state.get("phase", 0)), 0, knightfall_sectors.size())
		knightfall_progress = clampf(float(state.get("progress", 0.0)), 0.0, 1.0)
		knightfall_contested = state.get("contested", false) == true
	else:
		knightfall_sectors.clear()
		knightfall_phase = 0
		knightfall_progress = 0.0
		knightfall_contested = false

	var incoming_active: bool = (state.get("match_active", false) == true)
	if incoming_active:
		if state.has("jedi_alive"):
			jedi_alive = int(state["jedi_alive"])
		if state.has("jedi_reinforcements"):
			jedi_reinforcements = maxi(0, int(state["jedi_reinforcements"]))
		if state.has("jedi_max_reinforcements"):
			jedi_max_reinforcements = maxi(0, int(state["jedi_max_reinforcements"]))
		if state.has("trooper_alive"):
			trooper_alive = int(state["trooper_alive"])
		if state.has("trooper_kills"):
			trooper_kills = int(state["trooper_kills"])
		if state.has("kill_target"):
			kill_target = maxi(1, int(state["kill_target"]))
		if state.has("elapsed_time"):
			elapsed_time = maxf(0.0, float(state["elapsed_time"]))
		match_active = true
		winner = str(state.get("winner", ""))
		_refresh_last_stand_tier(false)
		state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)
	else:
		match_active = false
		winner = str(state.get("winner", ""))
		_refresh_last_stand_tier(false)
		state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)

	_emit_knightfall_update()
	if is_knightfall and knightfall_phase > prev_phase and knightfall_phase < knightfall_sectors.size() and DisplayServer.get_name() != "headless":
		AudioManager.play_2d("force_push_charge", -7.0)
	if is_inside_tree():
		var cur: Node = get_tree().current_scene
		if cur != null and is_instance_valid(cur) and cur.has_method("_sync_knightfall_ring_to_active_sector"):
			cur.call("_sync_knightfall_ring_to_active_sector")
	if NetworkManager != null and NetworkManager.has_signal("siege_state_synced"):
		NetworkManager.siege_state_synced.emit(state)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_sync_siege_state(state: Dictionary) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	apply_siege_state(state)


@rpc("any_peer", "call_remote", "unreliable_ordered")
func _rpc_sync_siege_progress(phase_idx: int, progress: float, contested: bool) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	var prev_phase: int = knightfall_phase
	is_knightfall = true
	if knightfall_sectors.is_empty():
		knightfall_sectors = MapRegistry.get_siege_sectors(GameConfig.active_map_id)
	knightfall_phase = clampi(phase_idx, 0, knightfall_sectors.size())
	knightfall_progress = clampf(progress, 0.0, 1.0)
	knightfall_contested = contested
	_emit_knightfall_update()
	if knightfall_phase != prev_phase and is_inside_tree():
		var cur: Node = get_tree().current_scene
		if cur != null and is_instance_valid(cur) and cur.has_method("_sync_knightfall_ring_to_active_sector"):
			cur.call("_sync_knightfall_ring_to_active_sector")


@rpc("any_peer", "call_remote", "reliable")
func _rpc_sync_match_state(ja: int, ta: int, tk: int, kt: int, active: bool, jr: int = -1) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	jedi_alive = ja
	if jr >= 0:
		jedi_reinforcements = jr
	trooper_alive = ta
	trooper_kills = tk
	kill_target = kt
	match_active = active
	if active:
		winner = ""
	_refresh_last_stand_tier(true)
	state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_match_ended(winning_team: String, reason: String, ja: int, ta: int, tk: int, kt: int) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	jedi_alive = ja
	trooper_alive = ta
	trooper_kills = tk
	kill_target = kt
	match_active = false
	winner = winning_team
	_pending_respawns.clear()
	_cleanup_round_runtime_state()
	state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)
	match_ended.emit(winning_team, reason)


func get_pending_respawn_count() -> int:
	return _pending_respawns.size()
