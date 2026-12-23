extends Node
## Authoritative Order 66 match state, respawn rules, and victory conditions.
##
## Rules:
## - 4 Jedi vs 28 501st Phase II Clone Troopers (6 selectable legion skins).
## - Dead Jedi respawns as a 501st Clone Trooper after 3.0s.
## - Dead Clone Trooper respawns as a 501st Clone Trooper after 4.0s.
## - Troopers win when all Jedi are dead (jedi_alive == 0).
## - Jedi win when more than X troopers are eliminated (trooper_kills > kill_target).

signal state_updated(jedi_alive: int, trooper_alive: int, trooper_kills: int, kill_target: int)
signal match_ended(winner: String, reason: String)
signal respawn_requested(team_to_spawn: String, is_player: bool, peer_id: int)

const JEDI_RESPAWN_DELAY := 3.0
const TROOPER_RESPAWN_DELAY := 4.0

var match_active: bool = false
var jedi_alive: int = 0
var trooper_alive: int = 0
var trooper_kills: int = 0
var jedi_kills: int = 0
var kill_target: int = 50
var winner: String = ""
var elapsed_time: float = 0.0

var _pending_respawns: Array[Dictionary] = []


func start_match(initial_jedi: int = 4, initial_troopers: int = 28, target_kills: int = -1) -> void:
	jedi_alive = initial_jedi
	trooper_alive = initial_troopers
	trooper_kills = 0
	jedi_kills = 0
	kill_target = target_kills if target_kills > 0 else GameConfig.trooper_kill_target
	winner = ""
	elapsed_time = 0.0
	_pending_respawns.clear()
	match_active = true
	state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)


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
			trooper_alive += 1
			respawn_requested.emit("trooper", bool(req["is_player"]), int(req["peer_id"]))
			state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)
		i -= 1


func register_jedi_death(is_player: bool, peer_id: int = 1, instant_respawn_for_test: bool = false) -> void:
	if not match_active:
		return
	jedi_alive = max(0, jedi_alive - 1)
	jedi_kills += 1
	if jedi_alive <= 0:
		_finish_match("troopers", "All Jedi in the Temple have been eliminated.")
		return
	# Fallen Jedi always respawn as 501st Clone Troopers
	if instant_respawn_for_test:
		trooper_alive += 1
		respawn_requested.emit("trooper", is_player, peer_id)
	else:
		_pending_respawns.append({
			"timer": JEDI_RESPAWN_DELAY,
			"is_player": is_player,
			"peer_id": peer_id,
		})
	state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)


func register_trooper_death(is_player: bool, peer_id: int = 1, instant_respawn_for_test: bool = false) -> void:
	if not match_active:
		return
	trooper_alive = max(0, trooper_alive - 1)
	trooper_kills += 1
	if trooper_kills > kill_target:
		_finish_match("jedi", "More than %d Clone Troopers have fallen." % kill_target)
		return
	# Fallen Clone Troopers always respawn as 501st Clone Troopers
	if instant_respawn_for_test:
		trooper_alive += 1
		respawn_requested.emit("trooper", is_player, peer_id)
	else:
		_pending_respawns.append({
			"timer": TROOPER_RESPAWN_DELAY,
			"is_player": is_player,
			"peer_id": peer_id,
		})
	state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)


func _finish_match(winning_team: String, reason: String) -> void:
	match_active = false
	winner = winning_team
	_pending_respawns.clear()
	state_updated.emit(jedi_alive, trooper_alive, trooper_kills, kill_target)
	if winning_team == "jedi":
		AudioManager.play_2d("victory_jedi", -4.0)
	else:
		AudioManager.play_2d("victory_trooper", -4.0)
	match_ended.emit(winning_team, reason)


func get_pending_respawn_count() -> int:
	return _pending_respawns.size()
