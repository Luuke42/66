class_name TrooperAI
extends Node
## Tactical 501st Clone Trooper brain. Attach as a child of a non-player TrooperController.
##
## State machine:
##   PATROL     -> no contact: advance toward the Grand Hall / nearest Jedi sector / ally callouts,
##                 running 2-man Breach & Clear flashlight sweeps in dark zones and Archives.
##   ADVANCE    -> move to last known Jedi position or a squad callout via cover-to-cover bounds.
##   SEEK_COVER -> contact at engagement range (10..22 m): path to the best cover anchor.
##   IN_COVER   -> hide / pop-up or lean peek / disciplined bursts (split-timing after perfect deflect).
##   ENGAGE     -> Suppressor/Flanker/Breacher crossfire arcs (90-150 deg behind Jedi deflect cone).
##   EVADE      -> Jedi inside 4.5 m or charging Force Push: combat roll sideways/backward, fall back firing.
##   MELEE      -> Jedi inside 1.7 m: DC-15S rifle-butt bash, then evade.
##   REGROUP    -> >= 2 nearby squad casualties with < 2 nearby allies: fighting retreat to nearest 501st cluster.
##   DEAD       -> idle until freed/respawned.
##
## Perception: 36 m detection range. A Jedi standing in a dark stealth zone with the saber
## retracted and NOT inside this trooper's flashlight cone (dot > 0.85, < 22 m) is only
## detected inside 9 m. The tactical flashlight switches on automatically in dark areas and
## while hunting a target last seen in the dark.

enum State { PATROL, ADVANCE, SEEK_COVER, IN_COVER, ENGAGE, EVADE, MELEE, REGROUP, DEAD }
enum SquadRole { SUPPRESSOR, FLANKER, BREACHER }

const DETECTION_RANGE := 36.0
const STEALTH_DETECTION_RANGE := 9.0
const FLASHLIGHT_CONE_DOT := 0.85
const FLASHLIGHT_CONE_RANGE := 22.0
const HEARING_RANGE := 6.0
const FOV_DOT := 0.34
const ENGAGE_MIN := 10.0
const ENGAGE_MAX := 24.0
const EVADE_RANGE := 3.4
const EVADE_EXIT_RANGE := 5.0
const MELEE_RANGE := 1.7
const COVER_MAX_TRAVEL := 18.0
const COVER_MIN_TARGET_DIST := 6.5
const COVER_MAX_TARGET_DIST := 26.0
const COVER_IDEAL_MIN := 9.0
const COVER_IDEAL_MAX := 24.0
const COVER_ABORT_DIST := 5.5
const MEMORY_TIME := 6.0
const CALLOUT_RANGE := 45.0
const CALLOUT_TTL := 10.0
const THINK_INTERVAL := 0.14
const REPATH_INTERVAL := 0.25
const ROLL_COOLDOWN := 6.5
const BOLT_SPEED_GUESS := 46.0 # BlasterBolt.DEFAULT_SPEED
const LOS_MASK := 1 | 4
const GRAND_HALL_FALLBACK := Vector3(0.0, 0.0, -8.0)
const SEPARATION_RADIUS := 1.6
const MAX_ADVANCERS := 6
const SPLIT_TIMING_DURATION := 3.6
const SPLIT_TIMING_ALERT_RADIUS := 18.0
const FORCE_PUSH_SCATTER_RANGE := 16.5
const FORCE_PUSH_SCATTER_DOT := 0.50
const FORCE_RESCUE_RANGE := 22.0
const REGROUP_LOSS_RADIUS := 12.5
const REGROUP_LOSS_WINDOW := 14.0
const REGROUP_LOSS_THRESHOLD := 2
const REGROUP_ALLY_RADIUS := 12.0
const REGROUP_DURATION := 4.2
const REGROUP_COOLDOWN := 14.0
const REGROUP_FALLBACK_RALLY := Vector3(0.0, 0.1, 34.0)
const FLASHLIGHT_SWEEP_MAX_DEG := 35.0
const FLASHLIGHT_SWEEP_SPEED := 1.85
const AIM_WINDUP_EASY_SEC := 0.50
const AIM_WINDUP_HARD_SEC := 0.34
const WARNING_MISS_SHOTS_NORMAL := 3
const WARNING_MISS_SHOTS_HARD := 2
const WARNING_MISS_RESET_SEC := 3.5
const WARNING_MISS_OFFSET_MIN := 0.78
const WARNING_MISS_OFFSET_MAX := 1.22
const BattleDirectorScript := preload("res://scripts/ai/battle_director.gd")

## Squad-wide shared tactical state (reset cleanly between matches via reset_squad()).
static var _callout_pos: Vector3 = Vector3.ZERO
static var _callout_time: float = -1000.0
static var _clock: float = 0.0
static var _shooter_tokens: Dictionary = {} # target_id -> Array[trooper_id]
static var _reserved_anchors: Dictionary = {} # trooper_id -> Vector3
static var _squad_roles: Dictionary = {} # target_id -> Dictionary { trooper_id: int -> SquadRole }
static var _deflect_alerts: Array[Dictionary] = [] # [{"pos": Vector3, "expire": float}]
static var _recent_ally_deaths: Array[Dictionary] = [] # [{"pos": Vector3, "time": float}]
static var _nav_ready_global: bool = false
static var _cache_frame: int = -1
static var _cached_jedi: Array[Node3D] = []
static var _cached_troopers: Array[Node3D] = []
static var _last_comm_time: float = -1000.0


static func reset_squad() -> void:
	_callout_pos = Vector3.ZERO
	_callout_time = -1000.0
	_clock = 0.0
	_last_comm_time = -1000.0
	_shooter_tokens.clear()
	_reserved_anchors.clear()
	_squad_roles.clear()
	_deflect_alerts.clear()
	_recent_ally_deaths.clear()
	_nav_ready_global = false
	_cache_frame = -1
	_cached_jedi.clear()
	_cached_troopers.clear()


## Called by BlasterBolt when a Jedi lands a Perfect Deflect: triggers split-timing fire discipline nearby.
static func notify_perfect_deflect(jedi_pos: Vector3, shooter: Node = null) -> void:
	_deflect_alerts.append({"pos": jedi_pos, "expire": _clock + SPLIT_TIMING_DURATION})
	if _deflect_alerts.size() > 10:
		_deflect_alerts.remove_at(0)
	if shooter != null and is_instance_valid(shooter):
		var sai := shooter.get_node_or_null("TrooperAI")
		if sai != null and sai.has_method("trigger_split_timing"):
			sai.call("trigger_split_timing", SPLIT_TIMING_DURATION)
	for t in _cached_troopers:
		if not is_instance_valid(t):
			continue
		if t.global_position.distance_squared_to(jedi_pos) <= SPLIT_TIMING_ALERT_RADIUS * SPLIT_TIMING_ALERT_RADIUS:
			var tai := t.get_node_or_null("TrooperAI")
			if tai != null and tai.has_method("trigger_split_timing"):
				tai.call("trigger_split_timing", SPLIT_TIMING_DURATION)


## Called when a 501st Clone Trooper falls in battle: feeds tactical regroup / fighting retreat awareness.
static func notify_ally_killed(death_pos: Vector3) -> void:
	_recent_ally_deaths.append({"pos": death_pos, "time": _clock})
	if _recent_ally_deaths.size() > 24:
		_recent_ally_deaths.remove_at(0)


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
var _cover_wall_dir: Vector3 = Vector3.FORWARD
var _cover_travel_t: float = 0.0
var _cover_phase: String = "hide"
var _cover_phase_t: float = 0.0
var _cover_wait_t: float = 0.0
var _under_fire_t: float = 0.0
var _last_hp: float = -1.0
var _bound_t: float = 0.0
var _patrol_wing_cursor: int = 0
var _patrol_overwatch_cover: bool = false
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
var _drop_charge_t: float = 0.0
var _drop_charge_goal: Vector3 = Vector3.ZERO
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
var squad_role: SquadRole = SquadRole.SUPPRESSOR
var _flank_side_sign: float = 1.0
var _split_timing_t: float = 0.0
var _split_shot_delay: float = 0.0
var _weapon_swap_cd: float = 0.0
var _sweep_phase: float = 0.0
var _sweep_angle_deg: float = 0.0
var _last_sweep_dir: Vector3 = Vector3.FORWARD
var _force_rescue_active: bool = false
var _last_scatter_time: float = -1000.0
var _regroup_t: float = 0.0
var _regroup_cd: float = 0.0
var _regroup_goal: Vector3 = REGROUP_FALLBACK_RALLY
var _aim_windup_t: float = 0.0
var _aim_windup_total: float = 0.42
var _aim_windup_ready: bool = false
var _engagement_target_id: int = 0
var _engagement_shots_fired: int = 0
var _engagement_lost_t: float = 99.0
var _warning_miss_side: float = 1.0
var _squad_signal_cd: float = 0.0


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
	_patrol_wing_cursor = (_squad_slot_idx / 2) * 3
	_flank_side_sign = 1.0 if (_squad_slot_idx % 2 == 0) else -1.0
	_sweep_phase = float(_squad_slot_idx) * 1.15
	_last_hp = trooper.health
	_bound_t = _rng.randf_range(1.5, 3.5)
	_think_t = _rng.randf_range(0.0, THINK_INTERVAL)
	_stuck_ref = trooper.global_position
	call_deferred("_init_opening_wave_hold")


func _init_opening_wave_hold() -> void:
	if trooper == null or not is_instance_valid(trooper):
		return
	# Never freeze troopers charging out of a Republic LAAT/i Gunship on the Terrace!
	if _drop_charge_t > 0.0:
		_opening_hold_t = 0.0
		return
	_opening_hold_t = _rng.randf_range(0.0, 0.5)


func _exit_tree() -> void:
	_release_token()
	_release_anchor()
	_release_squad_role()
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
			notify_ally_killed(trooper.global_position)
			if _clock - _last_comm_time >= 4.5:
				_last_comm_time = _clock
				AudioManager.play_3d("clone_comm_down", trooper.global_position + Vector3.UP * 1.4, -7.5, 0.05)
			_release_token()
			_release_anchor()
			_release_squad_role()
			trooper.ai_set_move(Vector3.ZERO)
			trooper.ai_set_flashlight(false)
			trooper.ai_set_windup(false)
			_aim_windup_t = 0.0
			_aim_windup_ready = false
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
	_under_fire_t = maxf(_under_fire_t - delta, 0.0)
	_bound_t = maxf(_bound_t - delta, 0.0)
	_split_timing_t = maxf(_split_timing_t - delta, 0.0)
	_split_shot_delay = maxf(_split_shot_delay - delta, 0.0)
	_weapon_swap_cd = maxf(_weapon_swap_cd - delta, 0.0)
	_regroup_t = maxf(_regroup_t - delta, 0.0)
	_regroup_cd = maxf(_regroup_cd - delta, 0.0)
	_sweep_phase += delta * FLASHLIGHT_SWEEP_SPEED
	# Bulletproof taking-fire cover reflex even if health drops directly.
	if _last_hp >= 0.0 and trooper.health < _last_hp - 0.1:
		on_damaged(null)
	_last_hp = trooper.health
	if _opening_hold_t > 0.0:
		if target_visible or trooper.health < trooper.max_health or _under_fire_t > 0.0:
			_opening_hold_t = 0.0
		else:
			_opening_hold_t = maxf(_opening_hold_t - delta, 0.0)
	if _drop_charge_t > 0.0:
		if target_visible and target != null and is_instance_valid(target) and trooper.global_position.distance_to(target.global_position) < 9.0:
			_drop_charge_t = 0.0
		else:
			_drop_charge_t = maxf(_drop_charge_t - delta, 0.0)
	if target_visible:
		_track_time += delta
		_engagement_lost_t = 0.0
	else:
		_track_time = maxf(_track_time - delta * 2.0, 0.0)
		_engagement_lost_t += delta
		if _engagement_lost_t >= 1.5:
			_aim_windup_ready = false
			_aim_windup_t = 0.0
			trooper.ai_set_windup(false)
		if _engagement_lost_t >= WARNING_MISS_RESET_SEC:
			_engagement_shots_fired = 0


## Immediate taking-fire / ally-hit cover reflex: drops retry timer and snaps squadmates toward cover.
func on_damaged(attacker: Node = null) -> void:
	if trooper == null or not is_instance_valid(trooper) or trooper.is_dead:
		return
	_cover_retry_t = 0.0
	_under_fire_t = 4.0
	_opening_hold_t = 0.0
	_patrol_pause_t = 0.0
	if attacker is Node3D and is_instance_valid(attacker) and str(attacker.get("team")) == "jedi" and not _is_dead(attacker):
		target = attacker as Node3D
		last_known_pos = target.global_position
		last_seen_time = _clock
		_callout_pos = last_known_pos
		_callout_time = _clock
	# Alert nearby squadmates within 10 m so they also duck for cover immediately.
	var my_pos := trooper.global_position
	for ally in _get_troopers():
		if ally == trooper or ally.global_position.distance_squared_to(my_pos) > 100.0:
			continue
		var ally_ai := ally.get_node_or_null("TrooperAI")
		if ally_ai != null and ally_ai.has_method("on_ally_hit_nearby"):
			ally_ai.call("on_ally_hit_nearby", my_pos, attacker)
	if state != State.IN_COVER and state != State.EVADE and state != State.MELEE and state != State.SEEK_COVER:
		if target != null and is_instance_valid(target) and _pick_cover():
			_set_state(State.SEEK_COVER)


func on_ally_hit_nearby(_ally_pos: Vector3, attacker: Node = null) -> void:
	if trooper == null or not is_instance_valid(trooper) or trooper.is_dead:
		return
	_cover_retry_t = 0.0
	_under_fire_t = maxf(_under_fire_t, 2.8)
	_opening_hold_t = 0.0
	if target == null and attacker is Node3D and is_instance_valid(attacker) and str(attacker.get("team")) == "jedi" and not _is_dead(attacker):
		target = attacker as Node3D
		last_known_pos = target.global_position
		last_seen_time = _clock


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
		var best_id := best.get_instance_id()
		if best_id != _engagement_target_id or _engagement_lost_t >= WARNING_MISS_RESET_SEC:
			_engagement_target_id = best_id
			_engagement_shots_fired = 0
			_warning_miss_side = 1.0 if _rng.randf() < 0.5 else -1.0
		if not target_visible or best != target:
			var diff := clampf(float(GameConfig.difficulty) / 2.0, 0.0, 1.0)
			_react_delay = maxf(_react_delay, lerpf(0.45, 0.18, diff))
			_aim_windup_ready = false
			_aim_windup_t = 0.0
			BattleDirectorScript.report_event("contact", best.global_position)
			if _clock - _last_comm_time >= 4.5:
				_last_comm_time = _clock
				AudioManager.play_3d("clone_comm_spotted", trooper.global_position + Vector3.UP * 1.55, -7.5, 0.06)
		target = best
		target_visible = true
		_engagement_lost_t = 0.0
		last_known_pos = best.global_position
		last_seen_time = _clock
		_callout_pos = last_known_pos
		_callout_time = _clock
	else:
		target_visible = false
		if target != null and (not is_instance_valid(target) or _is_dead(target)):
			_release_token()
			target = null
			_engagement_target_id = 0
			_engagement_shots_fired = 0
			_aim_windup_ready = false
			_aim_windup_t = 0.0
			trooper.ai_set_windup(false)


func _detection_range_for(j: Node3D, dist: float) -> float:
	var in_dark := false
	if level != null and level.has_method("is_position_in_dark_zone"):
		in_dark = bool(level.call("is_position_in_dark_zone", j.global_position))
	var jedi_ai := j.get_node_or_null("JediAI")
	var hiding_stealth := jedi_ai != null and jedi_ai.has_method("get_state_name") and str(jedi_ai.call("get_state_name")) == "HIDE_AMBUSH"
	var lit_by_beam := _illuminated_by_flashlight(j, dist)
	if lit_by_beam and hiding_stealth and _has_los(j) and jedi_ai.has_method("on_flashlight_spotted"):
		jedi_ai.call("on_flashlight_spotted", trooper)
	if (in_dark or hiding_stealth) and not _saber_ignited(j) and not lit_by_beam:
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
	var from := trooper.global_position + Vector3.UP * 1.55
	var to := j.global_position + Vector3.UP * 1.18
	var excl: Array[RID] = [trooper.get_rid()]
	if j is CollisionObject3D:
		excl.append((j as CollisionObject3D).get_rid())
	var q := PhysicsRayQueryParameters3D.create(from, to, LOS_MASK, excl)
	q.hit_from_inside = true
	q.hit_back_faces = true
	return space.intersect_ray(q).is_empty()


func _has_clear_muzzle_shot(j: Node3D) -> bool:
	if j == null or not is_instance_valid(j):
		return false
	var w := trooper.get_world_3d()
	if w == null or w.direct_space_state == null:
		return true
	var space := w.direct_space_state
	var excl: Array[RID] = [trooper.get_rid()]
	if j is CollisionObject3D:
		excl.append((j as CollisionObject3D).get_rid())
	var chest := trooper.get_aim_origin()
	var muzzle := trooper.get_muzzle_position()
	var target_pt := j.global_position + Vector3.UP * 1.15
	# 1) Never fire if a wall separates torso from rifle muzzle.
	if chest.distance_squared_to(muzzle) > 0.0025:
		var q_barrel := PhysicsRayQueryParameters3D.create(chest, muzzle, 1, excl)
		q_barrel.hit_from_inside = true
		q_barrel.hit_back_faces = true
		if not space.intersect_ray(q_barrel).is_empty():
			return false
	# 2) Verify clear world-wall LOS from rifle muzzle straight to target.
	var q_shot := PhysicsRayQueryParameters3D.create(muzzle, target_pt, 1, excl)
	q_shot.hit_from_inside = true
	q_shot.hit_back_faces = true
	return space.intersect_ray(q_shot).is_empty()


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
	_manage_ai_sidearm()
	_force_rescue_active = false
	if _check_force_threats():
		return
	if state == State.REGROUP:
		if _regroup_t > 0.0 and _count_nearby_allies(trooper.global_position, 6.5) < 2 and trooper.global_position.distance_to(_regroup_goal) > 4.5:
			return
		_regroup_t = 0.0
	if target_visible and target != null:
		_refresh_squad_role()
		var d := trooper.global_position.distance_to(target.global_position)
		if d <= MELEE_RANGE and _melee_cd <= 0.0:
			_set_state(State.MELEE)
			return
		if d <= EVADE_RANGE:
			_set_state(State.EVADE)
			return
		if state == State.EVADE and d < EVADE_EXIT_RANGE:
			return
		if not _force_rescue_active and _should_regroup(d):
			_enter_regroup()
			return
		if state == State.IN_COVER:
			if d < COVER_ABORT_DIST or _is_flanked():
				trooper.ai_exit_cover()
				_cover_retry_t = 2.5
				_set_state(State.ENGAGE)
			elif squad_role == SquadRole.FLANKER and not _force_rescue_active and _under_fire_t <= 0.0 and d > 8.0 and _is_inside_jedi_front_cone(target):
				trooper.ai_exit_cover()
				_release_anchor()
				_cover_retry_t = 3.2
				_set_state(State.ENGAGE)
			return
		if state == State.SEEK_COVER:
			return
		# SUPPRESSOR / BREACHER prioritize cover; FLANKER moves around the Jedi's 90-150 deg rear/flank arc unless pinned.
		var wants_cover := (squad_role != SquadRole.FLANKER) or _under_fire_t > 0.0 or not _is_inside_jedi_front_cone(target)
		if wants_cover and d <= ENGAGE_MAX + 6.0 and _cover_retry_t <= 0.0 and _pick_cover():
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
	_release_squad_role()
	target = null
	var callout_radius := float(BattleDirectorScript.get_phase_params().get("callout_radius", CALLOUT_RANGE))
	if _clock - _callout_time < CALLOUT_TTL and trooper.global_position.distance_to(_callout_pos) < callout_radius:
		if trooper.is_in_cover():
			trooper.ai_exit_cover()
		_release_anchor()
		_advance_goal = _callout_pos
		_set_state(State.ADVANCE)
		return
	if trooper.is_in_cover() and not _patrol_overwatch_cover:
		trooper.ai_exit_cover()
	_release_anchor()
	_set_state(State.PATROL)


## Triggers irregular 2-round split-timing fire discipline after a Jedi Perfect Deflect.
func trigger_split_timing(duration: float = SPLIT_TIMING_DURATION) -> void:
	_split_timing_t = maxf(_split_timing_t, duration)
	_burst_left = mini(_burst_left, 2)


func is_split_timing_active() -> bool:
	if _split_timing_t > 0.0:
		return true
	if trooper == null or not is_instance_valid(trooper):
		return false
	var my_pos := trooper.global_position
	var r2 := SPLIT_TIMING_ALERT_RADIUS * SPLIT_TIMING_ALERT_RADIUS
	for entry in _deflect_alerts:
		if float(entry["expire"]) >= _clock and (entry["pos"] as Vector3).distance_squared_to(my_pos) <= r2:
			return true
	return false


## Draws DC-17 sidearm immediately when DC-15S overheats during combat; swaps back once cooled.
func _manage_ai_sidearm() -> void:
	if _weapon_swap_cd > 0.0 or trooper == null or not is_instance_valid(trooper):
		return
	if not trooper.has_method("ai_switch_weapon") or not trooper.has_method("ai_is_weapon_overheated"):
		return
	var in_fight := target_visible or state == State.ENGAGE or state == State.IN_COVER or state == State.EVADE or state == State.REGROUP
	var cur_wpn := str(trooper.get_active_weapon())
	var rifle_hot := bool(trooper.ai_is_weapon_overheated(TrooperController.WEAPON_RIFLE))
	var pistol_hot := bool(trooper.ai_is_weapon_overheated(TrooperController.WEAPON_PISTOL))
	var rifle_heat := float(trooper.ai_get_weapon_heat(TrooperController.WEAPON_RIFLE))
	if cur_wpn == TrooperController.WEAPON_RIFLE:
		if in_fight and rifle_hot and not pistol_hot:
			if trooper.ai_switch_weapon(TrooperController.WEAPON_PISTOL):
				_weapon_swap_cd = 0.65
				_burst_cd = 0.0
	else:
		if (not rifle_hot and rifle_heat <= 0.25) or (pistol_hot and not rifle_hot) or (not in_fight and not rifle_hot):
			if trooper.ai_switch_weapon(TrooperController.WEAPON_RIFLE):
				_weapon_swap_cd = 0.65


## Coordinates Suppressor / Flanker / Breacher squad roles per active Jedi target.
func _refresh_squad_role() -> void:
	if target == null or not is_instance_valid(target) or trooper == null:
		return
	var tkey := target.get_instance_id()
	var my_id := trooper.get_instance_id()
	var map: Dictionary = _squad_roles.get(tkey, {})
	# Prune dead/retargeted squadmates.
	for tid_key in map.keys():
		var holder := instance_from_id(int(tid_key))
		if holder == null or not is_instance_valid(holder) or _is_dead(holder as Node):
			map.erase(tid_key)
			continue
		var hai := (holder as Node).get_node_or_null("TrooperAI") as TrooperAI
		if hai == null or hai.target != target:
			map.erase(tid_key)
	if map.has(my_id):
		squad_role = int(map[my_id]) as SquadRole
		_squad_roles[tkey] = map
		return
	var suppressors := 0
	var flankers := 0
	for r_val in map.values():
		var rv := int(r_val)
		if rv == SquadRole.SUPPRESSOR:
			suppressors += 1
		elif rv == SquadRole.FLANKER:
			flankers += 1
	var assigned: SquadRole = SquadRole.BREACHER
	if suppressors == 0:
		assigned = SquadRole.SUPPRESSOR
	elif flankers < 2:
		assigned = SquadRole.FLANKER
		_flank_side_sign = 1.0 if (flankers % 2 == 0) else -1.0
	elif suppressors < 2:
		assigned = SquadRole.SUPPRESSOR
	else:
		assigned = SquadRole.BREACHER
	map[my_id] = assigned
	_squad_roles[tkey] = map
	squad_role = assigned


func _release_squad_role() -> void:
	if trooper == null:
		return
	var my_id := trooper.get_instance_id()
	for k in _squad_roles.keys():
		var map: Dictionary = _squad_roles[k]
		map.erase(my_id)


func _is_inside_jedi_front_cone(j: Node3D) -> bool:
	if j == null or not is_instance_valid(j):
		return false
	var j_fwd: Vector3 = j.call("get_facing_direction") if j.has_method("get_facing_direction") else _flat(-j.global_transform.basis.z)
	if j_fwd.length_squared() < 0.001:
		j_fwd = Vector3.FORWARD
	var to_me := _flat(trooper.global_position - j.global_position)
	if to_me == Vector3.ZERO:
		return true
	return j_fwd.normalized().dot(to_me) >= 0.42


## Detects Jedi charging Force Push (triggers lateral scatter roll) or Force-Lifting an ally (triggers rescue focus fire).
func _check_force_threats() -> bool:
	var my_pos := trooper.global_position
	var rescue_jedi: Node3D = null
	var rescue_d := INF
	for j in _get_jedi():
		var d := my_pos.distance_to(j.global_position)
		if d > FORCE_RESCUE_RANGE:
			continue
		var force_sys: Variant = j.get("force")
		# 1) Force Push Charge Scatter: roll perpendicularly out of the Jedi's forward Push funnel!
		if d <= FORCE_PUSH_SCATTER_RANGE and _roll_cd <= 0.0:
			var push_charging := false
			if force_sys != null and is_instance_valid(force_sys) and "is_push_charging" in force_sys:
				push_charging = bool(force_sys.get("is_push_charging"))
			elif j.has_method("get_state_name") and str(j.call("get_state_name")) == "FORCE_PUSH":
				push_charging = true
			if push_charging:
				var j_fwd: Vector3 = j.call("get_facing_direction") if j.has_method("get_facing_direction") else _flat(-j.global_transform.basis.z)
				var to_me := _flat(my_pos - j.global_position)
				if j_fwd.length_squared() > 0.001 and to_me != Vector3.ZERO and j_fwd.normalized().dot(to_me) >= FORCE_PUSH_SCATTER_DOT:
					var lat := Vector3.UP.cross(j_fwd.normalized()).normalized()
					var side_sign := 1.0 if to_me.dot(lat) >= 0.0 else -1.0
					if absf(to_me.dot(lat)) < 0.08:
						side_sign = _flank_side_sign
					var roll_dir := (lat * side_sign * 0.92 - j_fwd.normalized() * 0.35).normalized()
					if trooper.is_in_cover():
						trooper.ai_exit_cover()
					if trooper.ai_roll(roll_dir):
						_roll_cd = ROLL_COOLDOWN + _rng.randf_range(0.0, 0.45)
						_last_scatter_time = _clock
						target = j
						target_visible = true
						last_known_pos = j.global_position
						last_seen_time = _clock
						_set_state(State.EVADE)
						return true
		# 2) Force Lift / Grab Ally Rescue: immediately focus fire on a Jedi holding a squadmate airborne!
		if force_sys != null and is_instance_valid(force_sys):
			var grabbing_ally := false
			if force_sys.has_method("is_grabbing") and bool(force_sys.call("is_grabbing")):
				var gt: Variant = force_sys.get("grabbed_target")
				if gt is Node and is_instance_valid(gt) and (gt as Node).is_in_group("trooper"):
					grabbing_ally = true
			elif force_sys.has_method("is_holding") and bool(force_sys.call("is_holding")):
				var ht: Variant = force_sys.get("held_trooper")
				if ht is Node and is_instance_valid(ht) and (ht as Node).is_in_group("trooper"):
					grabbing_ally = true
			if grabbing_ally and d < rescue_d and _has_los(j):
				rescue_d = d
				rescue_jedi = j
	if rescue_jedi != null:
		target = rescue_jedi
		target_visible = true
		last_known_pos = rescue_jedi.global_position
		last_seen_time = _clock
		_callout_pos = rescue_jedi.global_position
		_callout_time = _clock
		_force_rescue_active = true
		_burst_cd = 0.0
		if state == State.IN_COVER and _cover_phase == "hide":
			_cover_phase = "peek"
			_cover_phase_t = 0.12
	return false


func _count_recent_nearby_deaths(pos: Vector3) -> int:
	var r2 := REGROUP_LOSS_RADIUS * REGROUP_LOSS_RADIUS
	var count := 0
	var i := _recent_ally_deaths.size() - 1
	while i >= 0:
		var ev: Dictionary = _recent_ally_deaths[i]
		if _clock - float(ev["time"]) > REGROUP_LOSS_WINDOW:
			_recent_ally_deaths.remove_at(i)
		elif (ev["pos"] as Vector3).distance_squared_to(pos) <= r2:
			count += 1
		i -= 1
	return count


func _count_nearby_allies(pos: Vector3, radius: float) -> int:
	var r2 := radius * radius
	var count := 0
	for ally in _get_troopers():
		if ally == trooper:
			continue
		if ally.global_position.distance_squared_to(pos) <= r2:
			count += 1
	return count


func _should_regroup(target_dist: float) -> bool:
	if _regroup_cd > 0.0 or target_dist > 20.0:
		return false
	var my_pos := trooper.global_position
	if _count_recent_nearby_deaths(my_pos) < REGROUP_LOSS_THRESHOLD:
		return false
	return _count_nearby_allies(my_pos, REGROUP_ALLY_RADIUS) < 2


func _pick_regroup_goal() -> Vector3:
	var my_pos := trooper.global_position
	var best_pos := REGROUP_FALLBACK_RALLY
	var best_score := INF
	var troopers := _get_troopers()
	for ally in troopers:
		if ally == trooper:
			continue
		var d := my_pos.distance_to(ally.global_position)
		if d < 5.0 or d > 48.0:
			continue
		var cluster_n := 1
		for other in troopers:
			if other != trooper and other != ally and other.global_position.distance_squared_to(ally.global_position) <= 100.0:
				cluster_n += 1
		if cluster_n < 2:
			continue
		var score := d - float(cluster_n) * 4.0
		if target != null and is_instance_valid(target):
			var td := ally.global_position.distance_to(target.global_position)
			if td < 10.0:
				score += 18.0
		if score < best_score:
			best_score = score
			best_pos = ally.global_position
	if _nav_ready():
		var snapped := NavigationServer3D.map_get_closest_point(agent.get_navigation_map(), best_pos)
		if absf(snapped.y - best_pos.y) <= 2.2:
			best_pos = snapped
	return best_pos


func _enter_regroup() -> void:
	if trooper.is_in_cover():
		trooper.ai_exit_cover()
	_release_anchor()
	_regroup_goal = _pick_regroup_goal()
	_regroup_t = REGROUP_DURATION
	_regroup_cd = REGROUP_COOLDOWN
	if _clock - _last_comm_time >= 4.5:
		_last_comm_time = _clock
		AudioManager.play_3d("clone_comm_retreat", trooper.global_position + Vector3.UP * 1.55, -7.5, 0.05)
	_set_state(State.REGROUP)


func _set_state(s: State) -> void:
	if s == state:
		return
	if state == State.PATROL and _patrol_overwatch_cover:
		_patrol_overwatch_cover = false
		if trooper != null and trooper.is_in_cover() and s != State.IN_COVER:
			trooper.ai_exit_cover()
	state = s
	if s != State.ENGAGE and s != State.EVADE and s != State.IN_COVER and s != State.REGROUP:
		_aim_windup_t = 0.0
		_aim_windup_ready = false
		if trooper != null:
			trooper.ai_set_windup(false)
	match s:
		State.IN_COVER:
			_cover_phase = "hide"
			_cover_phase_t = _rng.randf_range(0.55, 1.05)
			_cover_wait_t = 0.0
		State.SEEK_COVER:
			_cover_travel_t = 0.0
			_maybe_trigger_squad_signal("take_cover")
		State.ADVANCE:
			_maybe_trigger_squad_signal("advance")
		State.ENGAGE:
			_strafe_t = 0.0
			_maybe_trigger_squad_signal("jedi_spotted")
		State.PATROL:
			_has_patrol_goal = false


func _maybe_trigger_squad_signal(sig_kind: String) -> void:
	if trooper == null or trooper.is_dead or trooper.is_player_controlled:
		return
	if (_squad_slot_idx % 3) != 0 and squad_role != SquadRole.SUPPRESSOR:
		return
	if _clock - _squad_signal_cd < 5.5:
		return
	_squad_signal_cd = _clock
	if trooper.has_method("trigger_squad_signal"):
		trooper.call("trigger_squad_signal", sig_kind)


func _is_flanked() -> bool:
	if target == null or not trooper.is_in_cover():
		return false
	var to_t := target.global_position - trooper.global_position
	to_t.y = 0.0
	if to_t.length_squared() < 0.01:
		return true
	return (-trooper.cover_system.cover_normal).dot(to_t.normalized()) < -0.1


func _pick_cover(threat_override: Vector3 = Vector3.ZERO) -> bool:
	var has_override := threat_override != Vector3.ZERO
	if target == null and not has_override:
		return false
	var my_pos := trooper.global_position
	var tpos := threat_override if has_override else target.global_position
	var to_t := tpos - my_pos
	to_t.y = 0.0
	var dir := to_t.normalized() if to_t.length_squared() > 0.01 else Vector3.FORWARD

	# 1) Usable cover right here via local physics probe, facing the threat.
	var here: Dictionary = trooper.cover_system.probe_cover(trooper, dir)
	if str(here.get("type", "none")) != "none":
		var n: Vector3 = here["normal"]
		if (-n).dot(dir) > 0.25 and my_pos.distance_to(tpos) >= COVER_ABORT_DIST:
			_cover_goal = my_pos
			_cover_wall_dir = (-n).normalized()
			_reserved_anchors[trooper.get_instance_id()] = my_pos
			return true

	# 2) Gather ALL level cover anchors in travel radius (multi-zone stand-off points).
	var candidates: Array[Vector3] = []
	if level != null and level.has_method("get_cover_anchors_in_radius"):
		candidates = level.call("get_cover_anchors_in_radius", my_pos, COVER_MAX_TRAVEL)
	elif level != null and level.has_method("get_nearest_cover_anchor"):
		var side := Vector3.UP.cross(dir).normalized()
		for s in [
			my_pos, my_pos + side * 6.0, my_pos - side * 6.0,
			my_pos + dir * 5.0, my_pos - dir * 5.0,
			my_pos + (side + dir).normalized() * 7.0,
			my_pos + (dir - side).normalized() * 7.0,
		]:
			var a: Vector3 = level.call("get_nearest_cover_anchor", s)
			if not a.is_equal_approx(s):
				candidates.append(a)

	# 3) Local physics-wall fallback probes (handles moved props or minimal test arenas).
	if candidates.is_empty():
		candidates = _probe_local_cover_candidates(my_pos, dir)

	var best := Vector3.ZERO
	var best_wall := dir
	var best_score := INF
	var min_td := COVER_ABORT_DIST if (_under_fire_t > 0.0 or candidates.size() <= 8) else COVER_MIN_TARGET_DIST
	var troopers := _get_troopers()

	for a in candidates:
		if absf(a.y - my_pos.y) > 2.2:
			continue
		var travel := my_pos.distance_to(a)
		var td := a.distance_to(tpos)
		if travel > COVER_MAX_TRAVEL or td < min_td or td > COVER_MAX_TARGET_DIST:
			continue
		if _anchor_occupied(a):
			continue
		var eval := _evaluate_cover_point(a, tpos)
		if not bool(eval["ok"]):
			continue
		var wall_dir: Vector3 = eval["wall_dir"]
		# Score: travel cost + ideal range (9..24 m, sweet spot 15.5 m) + squad crossfire spread.
		var score := travel * 0.85 + absf(td - 15.5) * 0.42
		if td < COVER_IDEAL_MIN:
			score += (COVER_IDEAL_MIN - td) * 1.4
		elif td > COVER_IDEAL_MAX:
			score += (td - COVER_IDEAL_MAX) * 1.2
		if travel < 3.5:
			score -= 2.2
		# Crossfire spread bonus / bunching penalty relative to squadmates engaging the same threat.
		var vec_a := _flat(a - tpos)
		var has_crossfire := false
		var crowded_line := false
		for ally in troopers:
			if ally == trooper or ally.global_position.distance_squared_to(tpos) > 30.0 * 30.0:
				continue
			var vec_b := _flat(ally.global_position - tpos)
			var align := vec_a.dot(vec_b)
			if align > 0.92:
				crowded_line = true
			elif align >= -0.35 and align <= 0.65:
				has_crossfire = true
		if has_crossfire:
			score -= 2.4
		if crowded_line:
			score += 3.6
		if score < best_score:
			best_score = score
			best = a
			best_wall = wall_dir

	if best_score == INF:
		return false
	_cover_goal = best
	_cover_wall_dir = best_wall
	_reserved_anchors[trooper.get_instance_id()] = best
	return true


func _probe_local_cover_candidates(origin: Vector3, threat_dir: Vector3) -> Array[Vector3]:
	var out: Array[Vector3] = []
	var space := trooper.get_world_3d().direct_space_state
	var excl: Array[RID] = [trooper.get_rid()]
	for ang in [0.0, 30.0, -30.0, 60.0, -60.0, 90.0, -90.0, 135.0, -135.0]:
		var ray_dir := threat_dir.rotated(Vector3.UP, deg_to_rad(ang)).normalized()
		var from := origin + Vector3.UP * 0.85
		var hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(from, from + ray_dir * 8.0, LOS_MASK, excl))
		if hit.is_empty():
			continue
		var n: Vector3 = hit["normal"]
		if absf(n.y) > 0.55:
			continue
		var fn := _flat(n)
		if fn == Vector3.ZERO:
			continue
		var hp: Vector3 = hit["position"]
		out.append(Vector3(hp.x, origin.y, hp.z) + fn * 0.85)
	return out


func _release_anchor() -> void:
	if trooper != null:
		_reserved_anchors.erase(trooper.get_instance_id())


func _evaluate_cover_point(anchor: Vector3, threat: Vector3) -> Dictionary:
	var space := trooper.get_world_3d().direct_space_state
	var excl: Array[RID] = [trooper.get_rid()]
	if target is CollisionObject3D:
		excl.append((target as CollisionObject3D).get_rid())
	var threat_aim := threat + Vector3.UP * 1.15
	var chest_from := anchor + Vector3.UP * 0.85
	var low_hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(chest_from, threat_aim, LOS_MASK, excl))
	if low_hit.is_empty():
		# Check knee-height cover (crates/railings 0.60..0.85 m).
		low_hit = space.intersect_ray(PhysicsRayQueryParameters3D.create(anchor + Vector3.UP * 0.62, threat_aim, LOS_MASK, excl))
	if low_hit.is_empty():
		return {"ok": false, "wall_dir": Vector3.ZERO}
	var hit_pos: Vector3 = low_hit["position"]
	var wall_dist := Vector2(hit_pos.x - anchor.x, hit_pos.z - anchor.z).length()
	if wall_dist > 2.35:
		return {"ok": false, "wall_dir": Vector3.ZERO}
	var hit_n := _flat(low_hit["normal"] as Vector3)
	var to_threat := _flat(threat - anchor)
	var wall_dir := (-hit_n) if hit_n != Vector3.ZERO else to_threat
	if wall_dir.dot(to_threat) < 0.25:
		return {"ok": false, "wall_dir": Vector3.ZERO}
	# Verify trooper can peek over top (low cover) OR lean out left/right (high cover / pillar).
	var top_clear := space.intersect_ray(PhysicsRayQueryParameters3D.create(anchor + Vector3.UP * 1.62, threat_aim, LOS_MASK, excl)).is_empty()
	if top_clear:
		return {"ok": true, "wall_dir": wall_dir}
	var side := Vector3.UP.cross(wall_dir).normalized()
	var left_clear := space.intersect_ray(PhysicsRayQueryParameters3D.create(anchor - side * 0.88 + Vector3.UP * 1.35, threat_aim, LOS_MASK, excl)).is_empty()
	var right_clear := space.intersect_ray(PhysicsRayQueryParameters3D.create(anchor + side * 0.88 + Vector3.UP * 1.35, threat_aim, LOS_MASK, excl)).is_empty()
	return {"ok": left_clear or right_clear, "wall_dir": wall_dir}


func _cover_blocks_chest_and_peeks(anchor: Vector3, threat: Vector3) -> bool:
	return bool(_evaluate_cover_point(anchor, threat)["ok"])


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
	return BattleDirectorScript.get_shooter_cap(int(GameConfig.difficulty))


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

## Immediately sprints a freshly deployed LAAT trooper straight out of the bay toward the breach.
func start_laat_drop_charge(goal_pos: Vector3, duration: float = 2.0) -> void:
	_drop_charge_goal = goal_pos
	_drop_charge_t = maxf(duration, 0.2)
	_opening_hold_t = 0.0
	_patrol_pause_t = 0.0
	_patrol_goal = goal_pos
	_has_patrol_goal = true
	_patrol_t = 6.0
	if trooper != null and _clock - _last_comm_time >= 4.5:
		_last_comm_time = _clock
		AudioManager.play_3d("clone_comm_breach", trooper.global_position + Vector3.UP * 1.55, -7.0, 0.05)


func _act(delta: float) -> void:
	if _drop_charge_t > 0.0:
		_aim_at_point(_drop_charge_goal + Vector3.UP * 1.25, false)
		if _move_to(_drop_charge_goal, false, 1.3, 0.92):
			_drop_charge_t = 0.0
		return
	match state:
		State.PATROL:
			_act_patrol(delta)
		State.ADVANCE:
			_act_advance(delta)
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
		State.REGROUP:
			_act_regroup(delta)


func _act_advance(delta: float) -> void:
	var phase_params := BattleDirectorScript.get_phase_params()
	var spd_scale := clampf(float(phase_params.get("speed_scale", 0.72)), 0.52, 0.84)
	var dist_to_goal := trooper.global_position.distance_to(_advance_goal)
	# Tactical cover-to-cover bounding during ADVANCE toward known threat sectors.
	if _bound_t <= 0.0 and _cover_retry_t <= 0.0 and dist_to_goal > 10.5 and dist_to_goal < 32.0:
		_bound_t = float(phase_params.get("cover_bound_interval", 3.4)) + _rng.randf_range(0.0, 1.2)
		if _pick_cover(_advance_goal):
			_set_state(State.SEEK_COVER)
			return
	_aim_at_point(_advance_goal + Vector3.UP * 1.2, false)
	if _move_to(_advance_goal, false, 1.8, spd_scale):
		if not target_visible:
			target = null
			_set_state(State.PATROL)


func _act_patrol(delta: float) -> void:
	if _opening_hold_t > 0.0:
		trooper.ai_clear_aim()
		return
	var phase := BattleDirectorScript.get_phase()
	var phase_params := BattleDirectorScript.get_phase_params()
	var sweep_scale := clampf(float(phase_params.get("speed_scale", 0.56)), 0.48, 0.74)
	if _patrol_pause_t > 0.0:
		# During QUIET_HUNT pauses at doorways/corners, take brief cover overwatch if available.
		if phase == BattleDirectorScript.Phase.QUIET_HUNT and not trooper.is_in_cover():
			var fwd := -trooper.global_transform.basis.z
			var overwatch := trooper.cover_system.probe_cover(trooper, fwd)
			if str(overwatch.get("type", "none")) != "none":
				if trooper.ai_take_cover(-(overwatch["normal"] as Vector3)):
					_patrol_overwatch_cover = true
		trooper.ai_clear_aim()
		return
	if _patrol_overwatch_cover and trooper.is_in_cover():
		trooper.ai_exit_cover()
		_patrol_overwatch_cover = false
	_patrol_t -= delta
	if not _has_patrol_goal or _patrol_t <= 0.0:
		_pick_patrol_goal()
	var move_goal := _patrol_goal
	var in_dark_sweep := trooper.flashlight_on or (level != null and level.has_method("is_position_in_dark_zone") and bool(level.call("is_position_in_dark_zone", trooper.global_position + Vector3.UP)))
	var sweep_partner: Node3D = null
	# In QUIET_HUNT or dark sectors, pair odd-slot troopers into 2-man Breach & Clear sweep teams.
	if (phase == BattleDirectorScript.Phase.QUIET_HUNT or in_dark_sweep) and (_squad_slot_idx % 2) == 1:
		sweep_partner = _find_sweep_partner()
		if sweep_partner != null:
			var p_ai := sweep_partner.get_node_or_null("TrooperAI") as TrooperAI
			if p_ai != null and p_ai.state == State.PATROL and p_ai._has_patrol_goal:
				var partner_to_goal := _flat(p_ai._patrol_goal - sweep_partner.global_position)
				var flank := Vector3.UP.cross(partner_to_goal).normalized() if partner_to_goal != Vector3.ZERO else Vector3.RIGHT
				move_goal = sweep_partner.global_position + flank * 1.45 - partner_to_goal * 2.35
				_patrol_goal = p_ai._patrol_goal
	# Dynamic Breach & Clear flashlight sweep: lead smoothly sweeps +/-35 deg ahead; partner covers overwatch sector.
	if in_dark_sweep or phase == BattleDirectorScript.Phase.QUIET_HUNT:
		var base_dir := _flat(_patrol_goal - trooper.global_position)
		if base_dir == Vector3.ZERO:
			base_dir = _flat(-trooper.global_transform.basis.z)
		if base_dir == Vector3.ZERO:
			base_dir = Vector3.FORWARD
		if sweep_partner != null:
			var p_ai := sweep_partner.get_node_or_null("TrooperAI") as TrooperAI
			var cover_dir: Vector3 = p_ai._last_sweep_dir if (p_ai != null and p_ai._last_sweep_dir.length_squared() > 0.01) else base_dir
			_sweep_angle_deg = 0.0
			_last_sweep_dir = cover_dir
			_aim_at_point(sweep_partner.global_position + Vector3.UP * 1.25 + cover_dir * 10.5, true)
		else:
			_sweep_angle_deg = sin(_sweep_phase) * FLASHLIGHT_SWEEP_MAX_DEG
			var sweep_dir := base_dir.rotated(Vector3.UP, deg_to_rad(_sweep_angle_deg)).normalized()
			_last_sweep_dir = sweep_dir
			_aim_at_point(trooper.global_position + Vector3.UP * 1.25 + sweep_dir * 10.0, true)
		if in_dark_sweep:
			sweep_scale = minf(sweep_scale, 0.56)
	else:
		_sweep_angle_deg = 0.0
		trooper.ai_clear_aim()
	# Deliberate, cautious tactical walking patrol by default (never frantic sprinting).
	if _move_to(move_goal, false, 2.1, sweep_scale):
		_has_patrol_goal = false
		_patrol_pause_t = _rng.randf_range(2.0, 3.6) if phase == BattleDirectorScript.Phase.QUIET_HUNT else _rng.randf_range(1.1, 2.0)


func _find_sweep_partner() -> Node3D:
	var my_pair := _squad_slot_idx / 2
	var my_pos := trooper.global_position
	var best: Node3D = null
	var best_d2 := 16.0 * 16.0
	for ally in _get_troopers():
		if ally == trooper:
			continue
		var ally_ai := ally.get_node_or_null("TrooperAI") as TrooperAI
		if ally_ai == null or (ally_ai._squad_slot_idx / 2) != my_pair or (ally_ai._squad_slot_idx % 2) != 0:
			continue
		var d2 := my_pos.distance_squared_to(ally.global_position)
		if d2 < best_d2:
			best_d2 = d2
			best = ally
	return best


func _pick_patrol_goal() -> void:
	_has_patrol_goal = true
	_patrol_t = _rng.randf_range(10.0, 16.0)
	var base := GRAND_HALL_FALLBACK
	if level != null:
		var gh = level.get("grand_hall_position")
		if gh is Vector3:
			base = gh
	var callout_radius := float(BattleDirectorScript.get_phase_params().get("callout_radius", CALLOUT_RANGE))
	# Callout-only patrol: no live Jedi wallhack.
	if _clock - _callout_time < CALLOUT_TTL * 2.0 and trooper.global_position.distance_to(_callout_pos) < callout_radius * 1.35:
		base = _callout_pos + Vector3(_rng.randf_range(-7.0, 7.0), 0.0, _rng.randf_range(-7.0, 7.0))
	elif level != null and level.has_method("get_patrol_waypoints"):
		var waypoints: Array = level.call("get_patrol_waypoints")
		if not waypoints.is_empty():
			# Methodically sweep ALL Temple wings — explicitly including Archives & Black Vault!
			var wp_idx := _patrol_wing_cursor % waypoints.size()
			_patrol_wing_cursor += 1
			var wp: Dictionary = waypoints[wp_idx]
			base = wp.get("pos", base) as Vector3
			base += Vector3(_rng.randf_range(-2.2, 2.2), 0.0, _rng.randf_range(-2.2, 2.2))
	elif _rng.randf() < 0.7:
		base += Vector3(_rng.randf_range(-12.0, 12.0), 0.0, _rng.randf_range(-12.0, 12.0))
	else:
		var ang := _rng.randf() * TAU
		base = trooper.global_position + Vector3(cos(ang), 0.0, sin(ang)) * _rng.randf_range(5.0, 10.0)
	if _nav_ready():
		var snapped := NavigationServer3D.map_get_closest_point(agent.get_navigation_map(), base)
		if absf(snapped.y - base.y) <= 1.8:
			base = snapped
	_patrol_goal = base


func _act_seek_cover(delta: float) -> void:
	_cover_travel_t += delta
	var to_goal_flat := _cover_goal - trooper.global_position
	var dy := absf(to_goal_flat.y)
	to_goal_flat.y = 0.0
	var dist_h := to_goal_flat.length()
	var threat_dir := Vector3.ZERO
	if target != null and is_instance_valid(target):
		threat_dir = _flat(target.global_position - trooper.global_position)
	var wall_dir := _cover_wall_dir if _cover_wall_dir.length_squared() > 0.01 else threat_dir

	# Face the cover wall on final approach so probe_cover locks with >= 85% reliability.
	if dist_h <= 2.4 and wall_dir != Vector3.ZERO:
		_aim_at_point(trooper.global_position + Vector3.UP * 1.2 + wall_dir * 3.0, false)
	elif target != null and is_instance_valid(target):
		_aim_at_point(_aim_point(target), false)

	var arrived := (dist_h <= 1.25 and dy < 1.35)
	if not arrived:
		var urgent_cover := _under_fire_t > 0.0 and dist_h > 7.0
		arrived = _move_to(_cover_goal, urgent_cover, 1.25, 0.88 if urgent_cover else 0.70)
		# Opportunistic early snap when right next to the destination wall.
		if not arrived and dist_h <= 2.0 and dy < 1.2:
			var early := trooper.cover_system.probe_cover(trooper, wall_dir)
			if str(early.get("type", "none")) != "none" and (threat_dir == Vector3.ZERO or (-(early["normal"] as Vector3)).dot(threat_dir) > 0.2):
				arrived = true

	if arrived or _cover_travel_t > 6.0:
		var locked := false
		if arrived:
			trooper.ai_set_move(Vector3.ZERO)
			if wall_dir != Vector3.ZERO:
				trooper.face_direction(wall_dir, 0.25, 40.0)
				locked = trooper.ai_take_cover(wall_dir)
			if not locked and threat_dir != Vector3.ZERO:
				locked = trooper.ai_take_cover(threat_dir)
			if not locked:
				locked = trooper.ai_take_cover(Vector3.ZERO)
		if locked:
			_set_state(State.IN_COVER)
		else:
			_release_anchor()
			_cover_retry_t = 2.0
			_set_state(State.ENGAGE if target != null else State.ADVANCE)


func _act_in_cover(delta: float) -> void:
	if target != null and not is_instance_valid(target):
		target = null
		target_visible = false
	if not trooper.is_in_cover():
		_release_anchor()
		_cover_retry_t = 1.6
		_set_state(State.ENGAGE if target != null else State.PATROL)
		return
	var aim_pt := _aim_point(target) if target != null and is_instance_valid(target) else last_known_pos + Vector3.UP * 1.2
	_cover_phase_t -= delta
	match _cover_phase:
		"hide":
			trooper.ai_set_windup(false)
			_aim_at_point(aim_pt, false)
			_cover_wait_t += delta
			if _cover_phase_t <= 0.0 and (target_visible or _clock - last_seen_time < 3.5):
				if _has_attack_token() or _cover_wait_t >= 1.35:
					_cover_phase = "peek"
					_aim_windup_total = _rng.randf_range(0.32, 0.44)
					_cover_phase_t = _aim_windup_total
					_cover_wait_t = 0.0
				else:
					_cover_phase_t = 0.25
		"peek":
			var peek_prog := 1.0 - clampf(_cover_phase_t / maxf(_aim_windup_total, 0.1), 0.0, 1.0)
			trooper.ai_set_windup(true, peek_prog)
			_aim_at_point(aim_pt, true)
			if _cover_phase_t <= 0.0 and trooper.cover_system.peek_blend >= 0.55:
				trooper.ai_set_windup(false)
				_aim_windup_ready = true
				_cover_phase = "burst"
				_burst_left = 2 if is_split_timing_active() else _rng.randi_range(3, 5)
				_cover_phase_t = 1.9
				_no_los_t = 0.0
			elif _cover_phase_t <= -0.6:
				# Fallback if peek blend was obstructed: duck back into cover.
				trooper.ai_set_windup(false)
				_cover_phase = "hide"
				_cover_phase_t = _rng.randf_range(0.75, 1.35)
		"burst":
			trooper.ai_set_windup(false)
			_aim_at_point(aim_pt, true)
			_manage_ai_sidearm()
			if not target_visible:
				_no_los_t += delta
			var split_active := is_split_timing_active()
			if (not split_active or _split_shot_delay <= 0.0) and target != null and is_instance_valid(target) and _has_clear_muzzle_shot(target) and trooper.ai_try_fire():
				_on_ai_shot_fired()
				_burst_left -= 1
				if split_active and _burst_left > 0:
					_split_shot_delay = _rng.randf_range(0.10, 0.24)
			if _burst_left <= 0 or _cover_phase_t <= 0.0 or _no_los_t > 0.55:
				_cover_phase = "hide"
				_cover_phase_t = _rng.randf_range(0.45, 1.05) if split_active else _rng.randf_range(0.75, 1.45)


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
	# Squad-coordinated crossfire: FLANKERs swing 90-150 deg around the Jedi's frontal deflect cone!
	var flank_dist := 14.5 if squad_role == SquadRole.FLANKER else 15.5
	var slot_goal: Vector3
	if squad_role == SquadRole.FLANKER:
		var j_fwd: Vector3 = target.call("get_facing_direction") if target.has_method("get_facing_direction") else _flat(-target.global_transform.basis.z)
		if j_fwd.length_squared() < 0.001:
			j_fwd = -dir
		var flank_angle := deg_to_rad(122.0) * _flank_side_sign
		var flank_vec := j_fwd.normalized().rotated(Vector3.UP, flank_angle)
		slot_goal = target.global_position + flank_vec * flank_dist
	else:
		var slot_offset := (float(_squad_slot_idx % MAX_ADVANCERS) - float(MAX_ADVANCERS - 1) * 0.5) * deg_to_rad(35.0)
		var slot_dir := (-dir).rotated(Vector3.UP, slot_offset)
		slot_goal = target.global_position + slot_dir * flank_dist
	if _nav_ready():
		if _engage_nav_cd <= 0.0 or _cached_slot_goal.distance_squared_to(slot_goal) > 9.0:
			_cached_slot_goal = NavigationServer3D.map_get_closest_point(agent.get_navigation_map(), slot_goal)
			_engage_nav_cd = 0.30 + _rng.randf_range(0.0, 0.08)
		slot_goal = _cached_slot_goal
	var move := side * 0.45
	if squad_role == SquadRole.FLANKER and _is_inside_jedi_front_cone(target) and my_pos.distance_to(slot_goal) > 2.6:
		# Actively orbit out of the Jedi's frontal deflect arc while keeping distance safe.
		if _clock - _last_comm_time >= 5.5:
			_last_comm_time = _clock
			AudioManager.play_3d("clone_comm_flank", my_pos + Vector3.UP * 1.55, -7.5, 0.05)
		var to_flank := _flat(slot_goal - my_pos)
		if d < ENGAGE_MIN:
			move = (-dir * 0.55 + to_flank * 0.75).normalized()
		else:
			move = to_flank
	elif d > ENGAGE_MAX:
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
		var backpedaling := d < ENGAGE_MIN
		var combat_scale := 0.22 if _aim_windup_t > 0.0 else (0.42 if backpedaling else (0.58 if squad_role == SquadRole.FLANKER else 0.52))
		_steer(move.normalized(), false, combat_scale)
	_aim_at_point(_aim_point(target), true)
	_fire_bursts(delta)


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
	# Rare, heavy armored combat dive only when a Jedi closes to blade reach (never constant tumbling away).
	if _roll_cd <= 0.0 and d <= 2.8:
		if _rng.randf() < 0.38:
			var side := Vector3.UP.cross(dir).normalized() * (1.0 if _rng.randf() < 0.5 else -1.0)
			var roll_dir := (side * 0.85 - dir * 0.55).normalized()
			if trooper.ai_roll(roll_dir):
				_roll_cd = ROLL_COOLDOWN + _rng.randf_range(0.0, 1.5)
		else:
			_roll_cd = 1.6
	_aim_at_point(_aim_point(target), true)
	_steer((-dir + Vector3.UP.cross(dir) * _strafe_sign * 0.4).normalized(), false, 0.42)
	_fire_bursts(delta)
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


func _act_regroup(_delta: float) -> void:
	if trooper.is_in_cover():
		trooper.ai_exit_cover()
	var arrived := _move_to(_regroup_goal, false, 3.8, 0.46)
	if target != null and is_instance_valid(target) and not _is_dead(target):
		_aim_at_point(_aim_point(target), true)
		_fire_bursts(_delta)
	else:
		trooper.ai_set_windup(false)
		_aim_at_point(last_known_pos + Vector3.UP * 1.2, false)
	if arrived or _regroup_t <= 0.0 or _count_nearby_allies(trooper.global_position, 6.5) >= 2:
		_regroup_t = 0.0
		_set_state(State.ENGAGE if target != null else State.PATROL)


func _warning_miss_quota() -> int:
	return WARNING_MISS_SHOTS_HARD if GameConfig.difficulty >= 2 else WARNING_MISS_SHOTS_NORMAL


func is_warning_miss_active() -> bool:
	return _engagement_shots_fired < _warning_miss_quota()


func is_aim_winding_up() -> bool:
	return _aim_windup_t > 0.0


func get_engagement_shots_fired() -> int:
	return _engagement_shots_fired


func _on_ai_shot_fired() -> void:
	_engagement_shots_fired += 1
	# Alternate left/right warning tracer streaks past the Jedi's shoulders on opening shots.
	_warning_miss_side = -_warning_miss_side


func _fire_bursts(delta: float = 0.016) -> void:
	_manage_ai_sidearm()
	if _burst_cd > 0.0 or _react_delay > 0.0:
		trooper.ai_set_windup(false)
		return
	if not _force_rescue_active and not _has_attack_token():
		trooper.ai_set_windup(false)
		return
	if not target_visible or target == null or not is_instance_valid(target):
		trooper.ai_set_windup(false)
		return
	# Visible aiming wind-up telegraph before opening fire: clone plants & shoulders DC-15S into ADS!
	if not _aim_windup_ready:
		if _aim_windup_t <= 0.0:
			var diff := clampf(float(GameConfig.difficulty) / 2.0, 0.0, 1.0)
			_aim_windup_total = lerpf(AIM_WINDUP_EASY_SEC, AIM_WINDUP_HARD_SEC, diff) + _rng.randf_range(-0.04, 0.06)
			_aim_windup_t = _aim_windup_total
		_aim_windup_t = maxf(0.0, _aim_windup_t - delta)
		var prog := 1.0 - clampf(_aim_windup_t / maxf(_aim_windup_total, 0.1), 0.0, 1.0)
		trooper.ai_set_windup(true, prog)
		if _aim_windup_t > 0.0:
			return
		_aim_windup_ready = true
		trooper.ai_set_windup(false)
	var split_active := is_split_timing_active()
	if _burst_left <= 0:
		_burst_left = 2 if split_active else _rng.randi_range(3, 5)
	if split_active and _split_shot_delay > 0.0:
		return
	if not _has_clear_muzzle_shot(target):
		return
	if trooper.ai_try_fire():
		_on_ai_shot_fired()
		_burst_left -= 1
		if split_active and _burst_left > 0:
			_split_shot_delay = _rng.randf_range(0.10, 0.24)
		elif _burst_left <= 0:
			_aim_windup_ready = false
			if split_active:
				_burst_cd = _rng.randf_range(0.28, 0.92)
			else:
				_burst_cd = _rng.randf_range(0.45, 1.1)


func _aim_point(t: Node3D) -> Vector3:
	var chest := t.global_position + Vector3.UP * 1.15
	var d := trooper.global_position.distance_to(chest)
	var vel := Vector3.ZERO
	if t is CharacterBody3D:
		vel = (t as CharacterBody3D).velocity
	# Imperfect lead (troopers under-lead fast Jedi).
	chest += vel * (d / BOLT_SPEED_GUESS) * 0.7
	# First 2-3 shots of every fresh engagement purposefully streak visibly past the Jedi's shoulder
	# so the player clearly sees/hears where enemy fire is coming from instead of taking cheap blind hits!
	if is_warning_miss_active():
		var to_j := chest - trooper.global_position
		to_j.y = 0.0
		var fwd_xz := to_j.normalized() if to_j.length_squared() > 0.001 else Vector3.FORWARD
		var side_xz := Vector3.UP.cross(fwd_xz).normalized()
		var miss_mag := lerpf(WARNING_MISS_OFFSET_MAX, WARNING_MISS_OFFSET_MIN, clampf(float(_engagement_shots_fired) / float(max(_warning_miss_quota(), 1)), 0.0, 1.0))
		chest += side_xz * (_warning_miss_side * miss_mag) + Vector3.UP * (0.18 if (_engagement_shots_fired % 2) == 0 else -0.10)
		trooper.ai_spread_deg = 0.65 # Tight enough that the warning bolt stays clearly beside the Jedi rather than drifting onto them!
		return chest
	var speed_pen := clampf(vel.length() / 8.0, 0.0, 1.0) * 1.2
	trooper.ai_spread_deg = lerpf(3.6, 1.3, clampf(_track_time / 2.5, 0.0, 1.0)) + d * 0.035 + speed_pen
	return chest


func _aim_at_point(p: Vector3, aiming: bool) -> void:
	trooper.ai_set_aim(p, aiming)


# -----------------------------------------------------------------------------
# Movement
# -----------------------------------------------------------------------------

## Moves toward goal. Returns true when within arrive_dist (horizontal).
func _move_to(goal: Vector3, sprint: bool, arrive_dist: float = 1.0, speed_scale: float = 1.0) -> bool:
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
	_steer(dir.normalized(), sprint, speed_scale)
	return false


func _steer(dir: Vector3, sprint: bool, speed_scale: float = 1.0) -> void:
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
	var clamped_scale := clampf(speed_scale, 0.20, 1.0)
	if _nav_ready() and agent.avoidance_enabled:
		var spd := (TrooperController.SPRINT_SPEED if sprint else TrooperController.WALK_SPEED) * clamped_scale
		agent.set_velocity(dir * spd)
		if _has_avoid_vel and _safe_avoid_vel.length_squared() > 0.01:
			dir = Vector3(_safe_avoid_vel.x, 0.0, _safe_avoid_vel.z).normalized()
	_want_move = true
	trooper.ai_set_move(dir * clamped_scale, sprint)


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


func get_squad_role_name() -> String:
	return SquadRole.keys()[squad_role]


func get_flashlight_sweep_angle_deg() -> float:
	return _sweep_angle_deg
