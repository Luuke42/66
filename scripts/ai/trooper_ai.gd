class_name TrooperAI
extends Node
## Tactical 501st Clone Trooper brain. Attach as a child of a non-player TrooperController.
##
## State machine:
##   PATROL     -> no contact: advance toward the Grand Hall / nearest Jedi sector / ally callouts.
##   ADVANCE    -> move to last known Jedi position or a squad callout.
##   SEEK_COVER -> contact at engagement range (10..22 m): path to the best cover anchor.
##   IN_COVER   -> hide / pop-up or lean peek / disciplined 3-5 round bursts.
##   ENGAGE     -> no cover available: strafe, hold 10..22 m, fire bursts.
##   EVADE      -> Jedi inside 4.5 m: Battlefront combat roll sideways/backward, fall back firing.
##   MELEE      -> Jedi inside 1.7 m: DC-15S rifle-butt bash, then evade.
##   DEAD       -> idle until freed/respawned.
##
## Perception: 36 m detection range. A Jedi standing in a dark stealth zone with the saber
## retracted and NOT inside this trooper's flashlight cone (dot > 0.85, < 22 m) is only
## detected inside 9 m. The tactical flashlight switches on automatically in dark areas and
## while hunting a target last seen in the dark.

enum State { PATROL, ADVANCE, SEEK_COVER, IN_COVER, ENGAGE, EVADE, MELEE, DEAD }

const DETECTION_RANGE := 36.0
const STEALTH_DETECTION_RANGE := 9.0
const FLASHLIGHT_CONE_DOT := 0.85
const FLASHLIGHT_CONE_RANGE := 22.0
const HEARING_RANGE := 6.0
const FOV_DOT := 0.34
const ENGAGE_MIN := 12.0
const ENGAGE_MAX := 25.0
const EVADE_RANGE := 4.5
const EVADE_EXIT_RANGE := 7.0
const MELEE_RANGE := 1.7
const COVER_MAX_TRAVEL := 16.0
const COVER_MIN_TARGET_DIST := 8.0
const COVER_MAX_TARGET_DIST := 26.0
const COVER_ABORT_DIST := 7.0
const MEMORY_TIME := 6.0
const CALLOUT_RANGE := 45.0
const CALLOUT_TTL := 10.0
const THINK_INTERVAL := 0.14
const REPATH_INTERVAL := 0.25
const ROLL_COOLDOWN := 2.4
const BOLT_SPEED_GUESS := 46.0 # BlasterBolt.DEFAULT_SPEED
const LOS_MASK := 1 | 4
const GRAND_HALL_FALLBACK := Vector3(0.0, 0.0, -8.0)
const SEPARATION_RADIUS := 1.6
const MAX_ADVANCERS := 6

## Squad-wide shared tactical state (reset cleanly between matches via reset_squad()).
static var _callout_pos: Vector3 = Vector3.ZERO
static var _callout_time: float = -1000.0
static var _clock: float = 0.0
static var _shooter_tokens: Dictionary = {} # target_id -> Array[trooper_id]
static var _reserved_anchors: Dictionary = {} # trooper_id -> Vector3
static var _nav_ready_global: bool = false
static var _cache_frame: int = -1
static var _cached_jedi: Array[Node3D] = []
static var _cached_troopers: Array[Node3D] = []


static func reset_squad() -> void:
	_callout_pos = Vector3.ZERO
	_callout_time = -1000.0
	_clock = 0.0
	_shooter_tokens.clear()
	_reserved_anchors.clear()
	_nav_ready_global = false
	_cache_frame = -1
	_cached_jedi.clear()
	_cached_troopers.clear()


static func set_nav_baked(baked: bool) -> void:
	_nav_ready_global = baked

var trooper: TrooperController = null
var level: Node = null
var agent: NavigationAgent3D = null
var state: State = State.PATROL

var target: Node3D = null
var target_visible: bool = false
var last_known_pos: Vector3 = Vector3.ZERO
var last_seen_time: float = -1000.0

var _rng := RandomNumberGenerator.new()
var _think_t: float = 0.0
var _track_time: float = 0.0
var _roll_cd: float = 0.0
var _melee_cd: float = 0.0
var _vault_cd: float = 0.0
var _cover_retry_t: float = 0.0
var _cover_goal: Vector3 = Vector3.ZERO
var _cover_travel_t: float = 0.0
var _cover_phase: String = "hide"
var _cover_phase_t: float = 0.0
var _burst_left: int = 0
var _burst_cd: float = 0.0
var _no_los_t: float = 0.0
var _strafe_sign: float = 1.0
var _strafe_t: float = 0.0
var _dark_timer: float = 0.0
var _bright_timer: float = 0.0
var _patrol_goal: Vector3 = Vector3.ZERO
var _patrol_t: float = 0.0
var _patrol_pause_t: float = 0.0
var _opening_hold_t: float = 0.0
var _has_patrol_goal: bool = false
var _advance_goal: Vector3 = Vector3.ZERO
var _stuck_ref: Vector3 = Vector3.ZERO
var _stuck_t: float = 0.0
var _sidestep_t: float = 0.0
var _sidestep_dir: Vector3 = Vector3.ZERO
var _separation: Vector3 = Vector3.ZERO
var _want_move: bool = false
var _repath_t: float = 0.0
var _react_delay: float = 0.0
var _safe_avoid_vel: Vector3 = Vector3.ZERO
var _has_avoid_vel: bool = false
var _squad_slot_idx: int = 0
var _obs_cd: float = 0.0
var _obs_cached_raw: Vector3 = Vector3.ZERO
var _obs_cached_out: Vector3 = Vector3.ZERO
var _engage_nav_cd: float = 0.0
var _cached_slot_goal: Vector3 = Vector3.ZERO
var _nav_probe_cd: float = 0.0
var _nav_probe_ok: bool = false


func _ready() -> void:
	_rng.randomize()
	trooper = get_parent() as TrooperController
	if trooper == null:
		push_warning("TrooperAI must be a child of a TrooperController.")
		set_physics_process(false)
		return
	agent = trooper.get_node_or_null("NavigationAgent3D") as NavigationAgent3D
	if agent == null:
		agent = NavigationAgent3D.new()
		agent.name = "NavigationAgent3D"
		agent.path_desired_distance = 0.7
		agent.target_desired_distance = 0.9
		agent.radius = 0.45
		agent.height = 1.8
		agent.avoidance_enabled = true
		agent.max_neighbors = 4
		trooper.add_child.call_deferred(agent)
	else:
		agent.radius = 0.45
		agent.avoidance_enabled = true
		agent.max_neighbors = 4
	if agent != null and not agent.velocity_computed.is_connected(_on_velocity_computed):
		agent.velocity_computed.connect(_on_velocity_computed)
	if AudioManager.has_signal("noise_reported") and not AudioManager.noise_reported.is_connected(_on_noise_reported):
		AudioManager.noise_reported.connect(_on_noise_reported)
	_squad_slot_idx = abs(trooper.get_instance_id()) % 12
	_think_t = _rng.randf_range(0.0, THINK_INTERVAL)
	_stuck_ref = trooper.global_position
	call_deferred("_init_opening_wave_hold")


func _init_opening_wave_hold() -> void:
	if trooper == null or not is_instance_valid(trooper):
		return
	var z := trooper.global_position.z
	if z >= 40.0:
		_opening_hold_t = _rng.randf_range(3.5, 6.2)
	elif z >= 35.0:
		_opening_hold_t = _rng.randf_range(1.6, 3.4)
	else:
		_opening_hold_t = _rng.randf_range(0.0, 0.8)


func _exit_tree() -> void:
	_release_token()
	_release_anchor()
	if AudioManager.has_signal("noise_reported") and AudioManager.noise_reported.is_connected(_on_noise_reported):
		AudioManager.noise_reported.disconnect(_on_noise_reported)
	if agent != null and is_instance_valid(agent) and agent.velocity_computed.is_connected(_on_velocity_computed):
		agent.velocity_computed.disconnect(_on_velocity_computed)


func _on_velocity_computed(safe_vel: Vector3) -> void:
	_safe_avoid_vel = safe_vel
	_has_avoid_vel = true


func _on_noise_reported(pos: Vector3, radius: float, source_team: String) -> void:
	if trooper == null or not is_instance_valid(trooper) or trooper.is_dead or trooper.is_player_controlled:
		return
	if source_team == "trooper":
		return
	if trooper.global_position.distance_to(pos) <= radius:
		_callout_pos = pos
		_callout_time = _clock
		if not target_visible:
			last_known_pos = pos
			last_seen_time = _clock
			var diff := clampf(float(GameConfig.difficulty) / 2.0, 0.0, 1.0)
			_react_delay = maxf(_react_delay, lerpf(0.6, 0.25, diff))


func _physics_process(delta: float) -> void:
	if not NetworkManager.is_authority():
		return
	if trooper == null or not is_instance_valid(trooper):
		return
	if trooper.is_player_controlled:
		return
	if not MatchManager.match_active:
		trooper.ai_set_move(Vector3.ZERO)
		return
	if trooper.is_dead:
		if state != State.DEAD:
			state = State.DEAD
			_release_token()
			_release_anchor()
			trooper.ai_set_move(Vector3.ZERO)
			trooper.ai_set_flashlight(false)
		return
	if state == State.DEAD:
		state = State.PATROL
	if trooper.is_force_grabbed or trooper.is_force_held:
		return
	_clock += delta
	_tick(delta)
	_think_t -= delta
	if _think_t <= 0.0:
		var base_interval := THINK_INTERVAL
		if trooper.perf_lod_tier == 1:
			base_interval = 0.24
		elif trooper.perf_lod_tier >= 2:
			base_interval = 0.36
		_think_t = base_interval + _rng.randf_range(0.0, 0.05)
		if level == null or not is_instance_valid(level):
			level = get_tree().get_first_node_in_group("temple_level")
		_perceive()
		_update_separation()
		_update_flashlight(base_interval)
		_decide()
	_want_move = false
	_act(delta)
	if not _want_move:
		trooper.ai_set_move(Vector3.ZERO)
	_update_stuck(delta)


func _tick(delta: float) -> void:
	_roll_cd = maxf(_roll_cd - delta, 0.0)
	_melee_cd = maxf(_melee_cd - delta, 0.0)
	_vault_cd = maxf(_vault_cd - delta, 0.0)
	_cover_retry_t = maxf(_cover_retry_t - delta, 0.0)
	_burst_cd = maxf(_burst_cd - delta, 0.0)
	_sidestep_t = maxf(_sidestep_t - delta, 0.0)
	_repath_t = maxf(_repath_t - delta, 0.0)
	_react_delay = maxf(_react_delay - delta, 0.0)
	_patrol_pause_t = maxf(_patrol_pause_t - delta, 0.0)
	_obs_cd = maxf(_obs_cd - delta, 0.0)
	_engage_nav_cd = maxf(_engage_nav_cd - delta, 0.0)
	_nav_probe_cd = maxf(_nav_probe_cd - delta, 0.0)
	if _opening_hold_t > 0.0:
		if target_visible or trooper.health < trooper.max_health:
			_opening_hold_t = 0.0
		else:
			_opening_hold_t = maxf(_opening_hold_t - delta, 0.0)
	if target_visible:
		_track_time += delta
	else:
		_track_time = maxf(_track_time - delta * 2.0, 0.0)


# -----------------------------------------------------------------------------
# Perception
# -----------------------------------------------------------------------------

func _perceive() -> void:
	var best: Node3D = null
	var best_d := INF
	var my_pos := trooper.global_position
	var fwd := -trooper.global_transform.basis.z
	fwd.y = 0.0
	fwd = fwd.normalized() if fwd.length_squared() > 0.001 else Vector3.FORWARD
	for j in _get_jedi():
		var d := my_pos.distance_to(j.global_position)
		var detect_range := _detection_range_for(j, d)
		if d > detect_range:
			continue
		var to_j := j.global_position - my_pos
		to_j.y = 0.0
		var tracked := (j == target and _clock - last_seen_time < 1.5)
		if d > HEARING_RANGE and not tracked and to_j.length_squared() > 0.001:
			if fwd.dot(to_j.normalized()) < FOV_DOT:
				continue
		if not _has_los(j):
			continue
		# Prefer the current target slightly to avoid flip-flopping.
		var score := d - (3.0 if j == target else 0.0)
		if score < best_d:
			best_d = score
			best = j
	if best != null:
		if not target_visible:
			var diff := clampf(float(GameConfig.difficulty) / 2.0, 0.0, 1.0)
			_react_delay = maxf(_react_delay, lerpf(0.6, 0.25, diff))
		target = best
		target_visible = true
		last_known_pos = best.global_position
		last_seen_time = _clock
		_callout_pos = last_known_pos
		_callout_time = _clock
	else:
		target_visible = false
		if target != null and (not is_instance_valid(target) or _is_dead(target)):
			_release_token()
			target = null


func _detection_range_for(j: Node3D, dist: float) -> float:
	if level != null and level.has_method("is_position_in_dark_zone"):
		if bool(level.call("is_position_in_dark_zone", j.global_position)):
			if not _saber_ignited(j) and not _illuminated_by_flashlight(j, dist):
				return STEALTH_DETECTION_RANGE
	return DETECTION_RANGE


func _illuminated_by_flashlight(j: Node3D, dist: float) -> bool:
	if not trooper.flashlight_on or dist >= FLASHLIGHT_CONE_RANGE:
		return false
	var origin := trooper.get_flashlight_position()
	var to_j := (j.global_position + Vector3.UP * 1.1) - origin
	if to_j.length_squared() < 0.0001:
		return true
	return trooper.get_flashlight_direction().dot(to_j.normalized()) > FLASHLIGHT_CONE_DOT


func _saber_ignited(j: Node3D) -> bool:
	var saber = j.get("lightsaber")
	if saber == null:
		saber = j.get_node_or_null("Lightsaber")
	if saber == null or not is_instance_valid(saber):
		return true
	var lit = saber.get("is_ignited")
	return true if lit == null else bool(lit)


func _has_los(j: Node3D) -> bool:
	var space := trooper.get_world_3d().direct_space_state
	var from := trooper.global_position + Vector3.UP * 1.6
	var to := j.global_position + Vector3.UP * 1.2
	var excl: Array[RID] = [trooper.get_rid()]
	if j is CollisionObject3D:
		excl.append((j as CollisionObject3D).get_rid())
	var q := PhysicsRayQueryParameters3D.create(from, to, LOS_MASK, excl)
	return space.intersect_ray(q).is_empty()


func _refresh_actor_cache() -> void:
	var f := Engine.get_physics_frames()
	if f == _cache_frame:
		return
	_cache_frame = f
	_cached_jedi.clear()
	_cached_troopers.clear()
	var tree := get_tree()
	if tree == null:
		return
	for n in tree.get_nodes_in_group("jedi"):
		if n is Node3D and not _is_dead(n):
			_cached_jedi.append(n)
	for n in tree.get_nodes_in_group("trooper"):
		if n is Node3D and not _is_dead(n):
			_cached_troopers.append(n)


func _get_jedi() -> Array[Node3D]:
	_refresh_actor_cache()
	return _cached_jedi


func _get_troopers() -> Array[Node3D]:
	_refresh_actor_cache()
	return _cached_troopers


static func _flat(v: Vector3) -> Vector3:
	var f := Vector3(v.x, 0.0, v.z)
	return f.normalized() if f.length_squared() > 0.000001 else Vector3.ZERO


static func _is_dead(n: Node) -> bool:
	if not is_instance_valid(n) or not n.is_inside_tree():
		return true
	var dead = n.get("is_dead")
	return dead is bool and dead


# -----------------------------------------------------------------------------
# Flashlight automation
# -----------------------------------------------------------------------------

func _update_flashlight(dt: float) -> void:
	if level == null or not level.has_method("is_position_in_dark_zone"):
		return
	var pos := trooper.global_position + Vector3.UP * 1.0
	var fwd := -trooper.global_transform.basis.z
	var dark := bool(level.call("is_position_in_dark_zone", pos)) \
		or bool(level.call("is_position_in_dark_zone", pos + fwd * 5.0))
	var hunting_dark := target != null and _clock - last_seen_time < 8.0 \
		and bool(level.call("is_position_in_dark_zone", last_known_pos + Vector3.UP))
	if dark or hunting_dark:
		_bright_timer = 0.0
		if not trooper.flashlight_on:
			_dark_timer += dt
			if _dark_timer >= 0.25:
				trooper.ai_set_flashlight(true)
	else:
		_dark_timer = 0.0
		if trooper.flashlight_on:
			_bright_timer += dt
			if _bright_timer >= 1.5:
				trooper.ai_set_flashlight(false)


# -----------------------------------------------------------------------------
# Decision
# -----------------------------------------------------------------------------

func _decide() -> void:
	if agent != null and is_instance_valid(agent):
		agent.avoidance_enabled = (not trooper.is_dead and state != State.IN_COVER and _opening_hold_t <= 0.0 and trooper.perf_lod_tier < 2)
	if target_visible and target != null:
		var d := trooper.global_position.distance_to(target.global_position)
		if d <= MELEE_RANGE and _melee_cd <= 0.0:
			_set_state(State.MELEE)
			return
		if d <= EVADE_RANGE:
			_set_state(State.EVADE)
			return
		if state == State.EVADE and d < EVADE_EXIT_RANGE:
			return
		if state == State.IN_COVER:
			if d < COVER_ABORT_DIST or _is_flanked():
				trooper.ai_exit_cover()
				_cover_retry_t = 2.5
				_set_state(State.ENGAGE)
			return
		if state == State.SEEK_COVER:
			return
		if d <= ENGAGE_MAX + 6.0 and _cover_retry_t <= 0.0 and _pick_cover():
			_set_state(State.SEEK_COVER)
			return
		_set_state(State.ENGAGE)
		return
	if target != null and _clock - last_seen_time < MEMORY_TIME:
		if state == State.SEEK_COVER and _cover_travel_t < 6.0:
			return
		if state == State.IN_COVER and _clock - last_seen_time < 3.5:
			return
		if trooper.is_in_cover():
			trooper.ai_exit_cover()
		_release_anchor()
		_advance_goal = last_known_pos
		_set_state(State.ADVANCE)
		return
	if state == State.SEEK_COVER and _cover_travel_t < 6.0:
		return
	_release_token()
	target = null
	if _clock - _callout_time < CALLOUT_TTL and trooper.global_position.distance_to(_callout_pos) < CALLOUT_RANGE:
		if trooper.is_in_cover():
			trooper.ai_exit_cover()
		_release_anchor()
		_advance_goal = _callout_pos
		_set_state(State.ADVANCE)
		return
	if trooper.is_in_cover():
		trooper.ai_exit_cover()
	_release_anchor()
	_set_state(State.PATROL)


func _set_state(s: State) -> void:
	if s == state:
		return
	state = s
	match s:
		State.IN_COVER:
			_cover_phase = "hide"
			_cover_phase_t = _rng.randf_range(0.5, 1.1)
		State.SEEK_COVER:
			_cover_travel_t = 0.0
		State.ENGAGE:
			_strafe_t = 0.0
		State.PATROL:
			_has_patrol_goal = false


func _is_flanked() -> bool:
	if target == null or not trooper.is_in_cover():
		return false
	var to_t := target.global_position - trooper.global_position
	to_t.y = 0.0
	if to_t.length_squared() < 0.01:
		return true
	return (-trooper.cover_system.cover_normal).dot(to_t.normalized()) < -0.1


func _pick_cover() -> bool:
	if target == null:
		return false
	var my_pos := trooper.global_position
	var tpos := target.global_position
	var to_t := tpos - my_pos
	to_t.y = 0.0
	var dir := to_t.normalized() if to_t.length_squared() > 0.01 else Vector3.FORWARD
	# 1) Usable cover right here, facing the threat.
	var here: Dictionary = trooper.cover_system.probe_cover(trooper, dir)
	if str(here.get("type", "none")) != "none":
		var n: Vector3 = here["normal"]
		if (-n).dot(dir) > 0.3:
			_cover_goal = my_pos
			return true
	# 2) Level cover anchors sampled around the trooper.
	if level == null or not level.has_method("get_nearest_cover_anchor"):
		return false
	var side := Vector3.UP.cross(dir).normalized()
	var samples: Array[Vector3] = [
		my_pos, my_pos + side * 6.0, my_pos - side * 6.0,
		my_pos + dir * 5.0, my_pos - dir * 5.0, my_pos + (side + dir).normalized() * 7.0,
		my_pos + (dir - side).normalized() * 7.0,
	]
	var best := Vector3.ZERO
	var best_score := INF
	var seen: Array[Vector3] = []
	for s in samples:
		var a: Vector3 = level.call("get_nearest_cover_anchor", s)
		if a.is_equal_approx(s):
			continue # Level returned the query point: no anchors.
		var dup := false
		for p in seen:
			if p.distance_squared_to(a) < 0.25:
				dup = true
				break
		if dup:
			continue
		seen.append(a)
		var travel := my_pos.distance_to(a)
		var td := a.distance_to(tpos)
		if travel > COVER_MAX_TRAVEL or td < COVER_MIN_TARGET_DIST or td > COVER_MAX_TARGET_DIST:
			continue
		if _anchor_occupied(a):
			continue
		if not _cover_blocks_chest_and_peeks(a, tpos):
			continue
		var score := travel + absf(td - 16.0) * 0.35
		if score < best_score:
			best_score = score
			best = a
	if best_score == INF:
		return false
	_cover_goal = best
	_reserved_anchors[trooper.get_instance_id()] = best
	return true


func _release_anchor() -> void:
	if trooper != null:
		_reserved_anchors.erase(trooper.get_instance_id())


func _cover_blocks_chest_and_peeks(anchor: Vector3, threat: Vector3) -> bool:
	var space := trooper.get_world_3d().direct_space_state
	var low_from := anchor + Vector3.UP * 0.85
	var low_to := threat + Vector3.UP * 1.1
	var high_from := anchor + Vector3.UP * 1.55
	var low_hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(low_from, low_to, LOS_MASK, [trooper.get_rid()]))
	var high_hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(high_from, low_to, LOS_MASK, [trooper.get_rid()]))
	return (not low_hit.is_empty()) or high_hit.is_empty()


func _anchor_occupied(a: Vector3) -> bool:
	var my_id := trooper.get_instance_id()
	for tid in _reserved_anchors.keys():
		if int(tid) != my_id and (_reserved_anchors[tid] as Vector3).distance_squared_to(a) < 1.44:
			return true
	for t in _get_troopers():
		if t == trooper:
			continue
		if t.global_position.distance_squared_to(a) < 1.44:
			return true
	return false


func _max_shooters() -> int:
	match int(GameConfig.difficulty):
		0:
			return 3
		2:
			return 6
		_:
			return 4


func _has_attack_token() -> bool:
	if target == null or not is_instance_valid(target):
		return false
	var tkey := target.get_instance_id()
	var my_id := trooper.get_instance_id()
	var list: Array = _shooter_tokens.get(tkey, [])
	# Prune invalid / dead holders.
	var i := list.size() - 1
	while i >= 0:
		var holder := instance_from_id(int(list[i]))
		if holder == null or not is_instance_valid(holder) or _is_dead(holder as Node):
			list.remove_at(i)
		i -= 1
	if list.has(my_id):
		_shooter_tokens[tkey] = list
		return true
	if list.size() < _max_shooters():
		list.append(my_id)
		_shooter_tokens[tkey] = list
		return true
	_shooter_tokens[tkey] = list
	return false


func _release_token() -> void:
	if trooper == null:
		return
	var my_id := trooper.get_instance_id()
	for k in _shooter_tokens.keys():
		var list: Array = _shooter_tokens[k]
		list.erase(my_id)


# -----------------------------------------------------------------------------
# Action
# -----------------------------------------------------------------------------

func _act(delta: float) -> void:
	match state:
		State.PATROL:
			_act_patrol(delta)
		State.ADVANCE:
			_aim_at_point(_advance_goal + Vector3.UP * 1.2, false)
			if _move_to(_advance_goal, false, 1.8):
				if not target_visible:
					target = null
					_set_state(State.PATROL)
		State.SEEK_COVER:
			_act_seek_cover(delta)
		State.IN_COVER:
			_act_in_cover(delta)
		State.ENGAGE:
			_act_engage(delta)
		State.EVADE:
			_act_evade(delta)
		State.MELEE:
			_act_melee(delta)


func _act_patrol(delta: float) -> void:
	if _opening_hold_t > 0.0:
		trooper.ai_clear_aim()
		return
	if _patrol_pause_t > 0.0:
		trooper.ai_clear_aim()
		return
	_patrol_t -= delta
	if not _has_patrol_goal or _patrol_t <= 0.0:
		_pick_patrol_goal()
	trooper.ai_clear_aim()
	if _move_to(_patrol_goal, false, 2.0):
		_has_patrol_goal = false
		_patrol_pause_t = _rng.randf_range(1.2, 2.6)


func _pick_patrol_goal() -> void:
	_has_patrol_goal = true
	_patrol_t = _rng.randf_range(8.0, 14.0)
	var base := GRAND_HALL_FALLBACK
	if level != null:
		var gh = level.get("grand_hall_position")
		if gh is Vector3:
			base = gh
	# Callout-only patrol: no live Jedi wallhack.
	if _clock - _callout_time < CALLOUT_TTL * 2.0:
		base = _callout_pos + Vector3(_rng.randf_range(-8.0, 8.0), 0.0, _rng.randf_range(-8.0, 8.0))
	elif _rng.randf() < 0.7:
		base += Vector3(_rng.randf_range(-12.0, 12.0), 0.0, _rng.randf_range(-12.0, 12.0))
	else:
		var ang := _rng.randf() * TAU
		base = trooper.global_position + Vector3(cos(ang), 0.0, sin(ang)) * _rng.randf_range(5.0, 10.0)
	base.y = trooper.global_position.y
	if _nav_ready():
		base = NavigationServer3D.map_get_closest_point(agent.get_navigation_map(), base)
	_patrol_goal = base


func _act_seek_cover(delta: float) -> void:
	_cover_travel_t += delta
	if target != null:
		_aim_at_point(_aim_point(target), false)
	var arrived := _move_to(_cover_goal, trooper.global_position.distance_to(_cover_goal) > 9.5, 1.1)
	if arrived or _cover_travel_t > 6.0:
		var dir := Vector3.ZERO
		if target != null:
			dir = target.global_position - trooper.global_position
			dir.y = 0.0
		if arrived and trooper.ai_take_cover(dir):
			_set_state(State.IN_COVER)
		else:
			_cover_retry_t = 4.0
			_set_state(State.ENGAGE)


func _act_in_cover(delta: float) -> void:
	if not trooper.is_in_cover():
		_cover_retry_t = 2.0
		_set_state(State.ENGAGE)
		return
	var aim_pt := _aim_point(target) if target != null and is_instance_valid(target) else last_known_pos + Vector3.UP * 1.2
	_cover_phase_t -= delta
	match _cover_phase:
		"hide":
			_aim_at_point(aim_pt, false)
			if _cover_phase_t <= 0.0 and (target_visible or _clock - last_seen_time < 3.0):
				_cover_phase = "peek"
				_cover_phase_t = _rng.randf_range(0.28, 0.42)
		"peek":
			_aim_at_point(aim_pt, true)
			if _cover_phase_t <= 0.0:
				_cover_phase = "burst"
				_burst_left = _rng.randi_range(3, 4)
				_cover_phase_t = 2.0
				_no_los_t = 0.0
		"burst":
			_aim_at_point(aim_pt, true)
			if not target_visible:
				_no_los_t += delta
			if trooper.ai_try_fire():
				_burst_left -= 1
			if _burst_left <= 0 or _cover_phase_t <= 0.0 or _no_los_t > 0.6:
				_cover_phase = "hide"
				_cover_phase_t = _rng.randf_range(1.0, 1.9)


func _act_engage(delta: float) -> void:
	if target == null or not is_instance_valid(target):
		_set_state(State.PATROL)
		return
	var my_pos := trooper.global_position
	var to_t := target.global_position - my_pos
	to_t.y = 0.0
	var d := to_t.length()
	var dir := to_t / d if d > 0.01 else Vector3.FORWARD
	_strafe_t -= delta
	if _strafe_t <= 0.0:
		_strafe_t = _rng.randf_range(2.0, 3.6)
		var roll_move := _rng.randf()
		if roll_move < 0.35:
			_strafe_sign = 0.0 # Hold firing stance for disciplined bursts.
		elif _strafe_sign == 0.0 or roll_move < 0.78:
			_strafe_sign = 1.0 if _rng.randf() < 0.5 else -1.0
	var side := Vector3.UP.cross(dir).normalized() * _strafe_sign
	# Fanned firing arc slot so squads spread naturally at 13-18 m rather than clumping.
	var slot_offset := (float(_squad_slot_idx % MAX_ADVANCERS) - float(MAX_ADVANCERS - 1) * 0.5) * deg_to_rad(35.0)
	var flank_dist := 15.5
	var slot_dir := (-dir).rotated(Vector3.UP, slot_offset)
	var slot_goal := target.global_position + slot_dir * flank_dist
	if _nav_ready():
		if _engage_nav_cd <= 0.0 or _cached_slot_goal.distance_squared_to(slot_goal) > 9.0:
			_cached_slot_goal = NavigationServer3D.map_get_closest_point(agent.get_navigation_map(), slot_goal)
			_engage_nav_cd = 0.30 + _rng.randf_range(0.0, 0.08)
		slot_goal = _cached_slot_goal
	var move := side * 0.45
	if d > ENGAGE_MAX:
		move = _flat(slot_goal - my_pos)
	elif d < ENGAGE_MIN:
		move = -dir * 0.75 + side * 0.35
	elif _nav_ready() and _strafe_sign != 0.0:
		var cand := my_pos + move * 1.8
		var snapped := NavigationServer3D.map_get_closest_point(agent.get_navigation_map(), cand)
		if snapped.distance_squared_to(cand) > 0.6:
			_strafe_sign = -_strafe_sign
			move = -side * 0.45
	if move.length_squared() > 0.001:
		_steer(move.normalized(), false)
	_aim_at_point(_aim_point(target), true)
	_fire_bursts()


func _act_evade(delta: float) -> void:
	if target == null or not is_instance_valid(target):
		_set_state(State.PATROL)
		return
	var to_t := target.global_position - trooper.global_position
	to_t.y = 0.0
	var d := to_t.length()
	var dir := to_t / d if d > 0.01 else Vector3.FORWARD
	if trooper.is_in_cover():
		trooper.ai_exit_cover()
	if _roll_cd <= 0.0 and d <= EVADE_RANGE:
		var side := Vector3.UP.cross(dir).normalized() * (1.0 if _rng.randf() < 0.5 else -1.0)
		var roll_dir := (side * 0.85 - dir * 0.55).normalized()
		if trooper.ai_roll(roll_dir):
			_roll_cd = ROLL_COOLDOWN + _rng.randf_range(0.0, 0.8)
	_aim_at_point(_aim_point(target), true)
	_steer((-dir + Vector3.UP.cross(dir) * _strafe_sign * 0.4).normalized(), false)
	_fire_bursts()
	if d > EVADE_EXIT_RANGE:
		_set_state(State.ENGAGE)


func _act_melee(_delta: float) -> void:
	if target == null or not is_instance_valid(target):
		_set_state(State.PATROL)
		return
	_aim_at_point(target.global_position + Vector3.UP * 1.1, true)
	if trooper.ai_melee():
		_melee_cd = 1.6
		_set_state(State.EVADE)
	elif trooper.global_position.distance_to(target.global_position) > MELEE_RANGE + 0.6:
		_set_state(State.EVADE)


func _fire_bursts() -> void:
	if _burst_cd > 0.0 or _react_delay > 0.0:
		return
	if not _has_attack_token():
		return
	if _burst_left <= 0:
		_burst_left = _rng.randi_range(3, 5)
	if not target_visible:
		return
	if trooper.ai_try_fire():
		_burst_left -= 1
		if _burst_left <= 0:
			_burst_cd = _rng.randf_range(0.45, 1.1)


func _aim_point(t: Node3D) -> Vector3:
	var chest := t.global_position + Vector3.UP * 1.15
	var d := trooper.global_position.distance_to(chest)
	var vel := Vector3.ZERO
	if t is CharacterBody3D:
		vel = (t as CharacterBody3D).velocity
	# Imperfect lead (troopers under-lead fast Jedi).
	chest += vel * (d / BOLT_SPEED_GUESS) * 0.7
	var speed_pen := clampf(vel.length() / 8.0, 0.0, 1.0) * 1.2
	trooper.ai_spread_deg = lerpf(3.6, 1.3, clampf(_track_time / 2.5, 0.0, 1.0)) + d * 0.035 + speed_pen
	return chest


func _aim_at_point(p: Vector3, aiming: bool) -> void:
	trooper.ai_set_aim(p, aiming)


# -----------------------------------------------------------------------------
# Movement
# -----------------------------------------------------------------------------

## Moves toward goal. Returns true when within arrive_dist (horizontal).
func _move_to(goal: Vector3, sprint: bool, arrive_dist: float = 1.0) -> bool:
	var pos := trooper.global_position
	var flat := goal - pos
	flat.y = 0.0
	if flat.length() <= arrive_dist:
		return true
	var next := goal
	if _nav_ready():
		if _repath_t <= 0.0 and agent.target_position.distance_squared_to(goal) > 0.5:
			agent.target_position = goal
			_repath_t = REPATH_INTERVAL
		if not agent.is_navigation_finished():
			var np := agent.get_next_path_position()
			var step := np - pos
			step.y = 0.0
			if step.length() > 0.08:
				next = np
	var dir := next - pos
	dir.y = 0.0
	if dir.length_squared() < 0.0001:
		return true
	_steer(dir.normalized(), sprint)
	return false


func _steer(dir: Vector3, sprint: bool) -> void:
	if _sidestep_t > 0.0:
		dir = (dir * 0.3 + _sidestep_dir).normalized()
	dir = (dir + _separation * 0.6)
	dir.y = 0.0
	if dir.length_squared() < 0.0001:
		return
	var norm_dir := dir.normalized()
	if _obs_cd <= 0.0 or _obs_cached_raw.dot(norm_dir) < 0.85:
		_obs_cached_raw = norm_dir
		_obs_cached_out = _avoid_obstacles(norm_dir)
		_obs_cd = 0.12 + _rng.randf_range(0.0, 0.04)
	dir = _obs_cached_out
	if _nav_ready() and agent.avoidance_enabled:
		var spd := TrooperController.SPRINT_SPEED if sprint else TrooperController.WALK_SPEED
		agent.set_velocity(dir * spd)
		if _has_avoid_vel and _safe_avoid_vel.length_squared() > 0.01:
			dir = Vector3(_safe_avoid_vel.x, 0.0, _safe_avoid_vel.z).normalized()
	_want_move = true
	trooper.ai_set_move(dir, sprint)


func _nav_ready() -> bool:
	if agent == null or not agent.is_inside_tree():
		return false
	var map := agent.get_navigation_map()
	if not map.is_valid() or NavigationServer3D.map_get_iteration_id(map) == 0:
		return false
	if _nav_ready_global:
		return true
	if _nav_probe_cd <= 0.0:
		_nav_probe_cd = 1.0
		_nav_probe_ok = not NavigationServer3D.map_get_regions(map).is_empty()
	return _nav_probe_ok


func _avoid_obstacles(dir: Vector3) -> Vector3:
	var space := trooper.get_world_3d().direct_space_state
	var from := trooper.global_position + Vector3.UP * 0.55
	var excl: Array[RID] = [trooper.get_rid()]
	var q := PhysicsRayQueryParameters3D.create(from, from + dir * 1.1, LOS_MASK, excl)
	if space.intersect_ray(q).is_empty():
		return dir
	for ang in [35.0, -35.0, 70.0, -70.0, 110.0, -110.0]:
		var alt := dir.rotated(Vector3.UP, deg_to_rad(ang))
		var q2 := PhysicsRayQueryParameters3D.create(from, from + alt * 1.1, LOS_MASK, excl)
		if space.intersect_ray(q2).is_empty():
			return alt
	return -dir


func _update_separation() -> void:
	_separation = Vector3.ZERO
	var my_pos := trooper.global_position
	for t in _get_troopers():
		if t == trooper:
			continue
		var off := my_pos - t.global_position
		off.y = 0.0
		var d := off.length()
		if d > 0.01 and d < SEPARATION_RADIUS:
			_separation += off / d * (1.0 - d / SEPARATION_RADIUS)


func _update_stuck(delta: float) -> void:
	if not _want_move or trooper.is_busy():
		_stuck_t = 0.0
		_stuck_ref = trooper.global_position
		return
	_stuck_t += delta
	if _stuck_t < 1.3:
		return
	var moved := trooper.global_position.distance_to(_stuck_ref)
	_stuck_t = 0.0
	_stuck_ref = trooper.global_position
	if moved > 0.35:
		return
	var fwd := -trooper.global_transform.basis.z
	if _vault_cd <= 0.0:
		var info: Dictionary = trooper.climb_vault.probe(trooper, fwd)
		var ptype := str(info.get("type", "none"))
		var pheight := float(info.get("height", 0.0))
		if ptype == "vault" or (ptype == "climb" and pheight <= 1.45):
			if trooper.ai_vault_or_climb(fwd) != "none":
				_vault_cd = 3.5
				return
	var ang := _rng.randf_range(70.0, 130.0) * (1.0 if _rng.randf() < 0.5 else -1.0)
	_sidestep_dir = fwd.rotated(Vector3.UP, deg_to_rad(ang)).normalized()
	_sidestep_t = 0.9
	_has_patrol_goal = false


## Debug/HUD helper: current state name.
func get_state_name() -> String:
	return State.keys()[state]
