class_name TrooperAI
extends Node
## Tactical 501st Clone Trooper brain. Attach as a child of a non-player TrooperController.
##
## Division 2 3-Role Interlock:
##   SUPPRESSOR -> sustained 7-10 round pinning bursts opening _suppression_windows for Flankers,
##                 guard-pressure hide cadence, corner suppression, and squad leader hand signals.
##   FLANKER    -> cover-to-cover column bounding (BOUND_COVER) to 100-145 deg flank anchors
##                 under suppression windows with tactical slide-into-cover entries.
##   GRENADIER  -> capped at 1 per target; flushes blocking/entrenched/high-ground Jedi via
##                 telegraphed 0.65 s THROW_GRENADE windup + Thermal Detonator arc.
##
## State machine:
##   PATROL        -> no contact: cautious room-clearing sweeps & 2-man flashlight sweeps.
##   ADVANCE       -> move toward nearest multi-sector contact via overwatch cover bounds.
##   SEEK_COVER    -> contact at engagement range: path/bound to best non-crowded cover anchor.
##   BOUND_COVER   -> hunched cover-to-cover sprint (flank column bound or panic re-cover) + slide.
##   IN_COVER      -> hide / high-cover corner shimmy / peek / role-disciplined bursts.
##   THROW_GRENADE -> 0.65 s telegraphed Thermal Detonator flush by GRENADIER.
##   PANIC_RECOVER -> 0.55 s oh-no stumble when cover is Force-ripped/flanked/flushed, then sprint to new cover.
##   ENGAGE        -> fallback crossfire fighting stance with friendly LOF discipline.
##   EVADE         -> Jedi inside 4.6 m or Force Push threat: un-aimed break-contact sprint to 7.0 m.
##   MELEE         -> Jedi inside 1.7 m: DC-15S rifle-butt bash, then evade.
##   REGROUP       -> nearby squad casualties with < 2 allies: brisk sprint retreat to nearest 501st cluster.
##   DEAD          -> idle until freed/respawned.
##
## Perception: 36 m detection range. A Jedi standing in a dark stealth zone with the saber
## retracted and NOT inside this trooper's flashlight cone (dot > 0.85, < 22 m) is only
## detected inside 9 m. The tactical flashlight switches on automatically in dark areas and
## while hunting a target last seen in the dark.

enum State {
	PATROL,
	ADVANCE,
	SEEK_COVER,
	IN_COVER,
	ENGAGE,
	EVADE,
	MELEE,
	REGROUP,
	DEAD,
	THROW_GRENADE,
	BOUND_COVER,
	PANIC_RECOVER,
}
enum SquadRole { SUPPRESSOR, FLANKER, GRENADIER }

const DETECTION_RANGE := 36.0
const STEALTH_DETECTION_RANGE := 9.0
const FLASHLIGHT_CONE_DOT := 0.85
const FLASHLIGHT_CONE_RANGE := 22.0
const HEARING_RANGE := 6.0
const FOV_DOT := 0.34
const ENGAGE_MIN := 10.0
const ENGAGE_MAX := 24.0
const EVADE_RANGE := 4.6
const EVADE_EXIT_RANGE := 7.0
const EVADE_BREAK_CONTACT_RANGE := 5.8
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
const SEPARATION_RADIUS := 2.4
const ANCHOR_OCCUPIED_RADIUS := 2.4
const ANCHOR_OCCUPIED_RADIUS_SQ := 5.76
const CLUSTER_CHECK_RADIUS := 6.5
const CLUSTER_CHECK_RADIUS_SQ := 42.25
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
const SHOOTER_TOKEN_LEASE_SEC := 2.2
const SUPPRESSION_WINDOW_SEC := 2.8
const SUPPRESSOR_HEAT_STOP := 0.86
const SUPPRESSOR_CORNER_SUPPRESS_SEC := 2.2
const GRENADE_RANGE_MIN := 7.5
const GRENADE_RANGE_MAX := 20.0
const GRENADE_WINDUP_SEC := 0.65
const GRENADE_FLUSH_THREAT_RADIUS := 6.5
const FLANK_BOUND_MIN_TRAVEL := 3.5
const FLANK_BOUND_MAX_TRAVEL := 15.0
const FLANK_STANDOFF_MIN := 8.5
const FLANK_STANDOFF_MAX := 19.5
const PANIC_STUMBLE_DURATION := 0.55
const BLOWN_COVER_BLACKLIST_RADIUS := 3.5
const BLOWN_COVER_BLACKLIST_SEC := 5.0
const FLANK_CHECK_RANGE := 22.0
const FLANK_EXPOSED_DOT := 0.18
const ALLY_LOF_CHECK_RANGE := 12.0
const ALLY_LOF_CLEARANCE := 0.48
const COMM_P1_COOLDOWN := 1.8
const COMM_P2_COOLDOWN := 4.5
const COMM_LOCAL_RADIUS := 28.0
const SQUAD_SIGNAL_ALLY_RADIUS := 16.0
const BattleDirectorScript := preload("res://scripts/ai/battle_director.gd")

## Squad-wide shared tactical state (reset cleanly between matches via reset_squad()).
static var _callout_pos: Vector3 = Vector3.ZERO
static var _callout_time: float = -1000.0
static var _clock: float = 0.0
static var _clock_frame: int = -1
static var _clock_leader_id: int = 0
static var _shooter_tokens: Dictionary = {} # target_id -> Dictionary { trooper_id: int -> expire_clock: float }
static var _reserved_anchors: Dictionary = {} # trooper_id -> Vector3
static var _squad_roles: Dictionary = {} # target_id -> Dictionary { trooper_id: int -> SquadRole }
static var _suppression_windows: Dictionary = {} # target_id -> float (expire timestamp = now + 2.8)
static var _active_bounds: Dictionary = {} # target_id -> Dictionary { trooper_id: int -> expire_clock: float }
static var _squad_grenade_cd: Dictionary = {} # target_id -> float (next allowed clock)
static var _active_grenadiers: Dictionary = {} # target_id -> Dictionary { trooper_id: int -> expire_clock: float }
static var _comm_history: Array[Dictionary] = [] # [{"pos": Vector3, "time": float, "priority": int}]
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
	_clock_frame = -1
	_clock_leader_id = 0
	_last_comm_time = -1000.0
	_shooter_tokens.clear()
	_reserved_anchors.clear()
	_squad_roles.clear()
	_suppression_windows.clear()
	_active_bounds.clear()
	_squad_grenade_cd.clear()
	_active_grenadiers.clear()
	_comm_history.clear()
	_deflect_alerts.clear()
	_recent_ally_deaths.clear()
	_nav_ready_global = false
	_cache_frame = -1
	_cached_jedi.clear()
	_cached_troopers.clear()
	BattleDirectorScript.clear_contacts()


static func is_target_suppressed(t: Node3D) -> bool:
	if t == null or not is_instance_valid(t):
		return false
	return float(_suppression_windows.get(t.get_instance_id(), -1000.0)) > _clock


static func get_suppression_window(t: Node3D) -> float:
	if t == null or not is_instance_valid(t):
		return -1000.0
	return float(_suppression_windows.get(t.get_instance_id(), -1000.0))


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
var _stuck_streak: int = 0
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
var _overwatch_bound_t: float = 0.0
var _cover_from_advance: bool = false
var _cover_shimmy_t: float = 0.0
var _cover_shimmy_dir: float = 0.0
var _cover_failed_peeks: int = 0
var _was_player_controlled: bool = false
var _grenade_windup_t: float = 0.0
var _grenade_target_pos: Vector3 = Vector3.ZERO
var _grenade_thrown: bool = false
var _grenade_retry_t: float = 0.0
var _target_station_t: float = 0.0
var _target_last_check_pos: Vector3 = Vector3.ZERO
var _bound_is_panic: bool = false
var _bound_slide_used: bool = false
var _flank_order_t: float = 0.0
var _panic_stumble_t: float = 0.0
var _panic_fallback_t: float = 0.0
var _panic_threat_pos: Vector3 = Vector3.ZERO
var _panic_away_dir: Vector3 = Vector3.BACK
var _blown_cover_pos: Vector3 = Vector3.ZERO
var _blown_cover_expire: float = -1000.0
var _flank_threat_pos: Vector3 = Vector3.ZERO
var _last_cover_lost_clock: float = -1000.0
var _suppress_signal_cd: float = 0.0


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
	if trooper.cover_system != null and trooper.cover_system.has_signal("cover_exited") and not trooper.cover_system.cover_exited.is_connected(on_cover_lost):
		trooper.cover_system.cover_exited.connect(on_cover_lost)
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
	_release_bound_slot()
	_release_grenadier_slot()
	if trooper != null and is_instance_valid(trooper) and trooper.cover_system != null and is_instance_valid(trooper.cover_system):
		if trooper.cover_system.has_signal("cover_exited") and trooper.cover_system.cover_exited.is_connected(on_cover_lost):
			trooper.cover_system.cover_exited.disconnect(on_cover_lost)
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
		BattleDirectorScript.report_pos_contact(pos, trooper)
		_callout_pos = pos
		_callout_time = _clock
		if not target_visible:
			last_known_pos = pos
			last_seen_time = _clock
			var diff: float = clampf(float(GameConfig.difficulty) / 2.0, 0.0, 1.0)
			_react_delay = maxf(_react_delay, lerpf(0.6, 0.25, diff))


func _physics_process(delta: float) -> void:
	if not NetworkManager.is_authority():
		return
	if trooper == null or not is_instance_valid(trooper):
		return
	if trooper.is_player_controlled:
		if not _was_player_controlled:
			_was_player_controlled = true
			_release_token()
			_release_anchor()
			_release_squad_role()
			_release_bound_slot()
			_release_grenadier_slot()
			trooper.ai_set_windup(false)
			_aim_windup_t = 0.0
			_aim_windup_ready = false
			_cover_failed_peeks = 0
			_set_state(State.PATROL)
		return
	_was_player_controlled = false
	if trooper.cover_system != null and trooper.cover_system.has_signal("cover_exited") and not trooper.cover_system.cover_exited.is_connected(on_cover_lost):
		trooper.cover_system.cover_exited.connect(on_cover_lost)
	if not MatchManager.match_active:
		trooper.ai_set_move(Vector3.ZERO)
		return
	if trooper.is_dead:
		if state != State.DEAD:
			state = State.DEAD
			notify_ally_killed(trooper.global_position)
			_try_play_comm("clone_comm_down", 2, -7.5, 0.05)
			_release_token()
			_release_anchor()
			_release_squad_role()
			_release_bound_slot()
			_release_grenadier_slot()
			trooper.ai_set_move(Vector3.ZERO)
			trooper.ai_set_flashlight(false)
			trooper.ai_set_windup(false)
			_aim_windup_t = 0.0
			_aim_windup_ready = false
		return
	if state == State.DEAD:
		state = State.PATROL
	if trooper.is_force_grabbed or trooper.is_force_held:
		_release_token()
		_release_anchor()
		_release_bound_slot()
		_release_grenadier_slot()
		trooper.ai_set_windup(false)
		_aim_windup_t = 0.0
		_aim_windup_ready = false
		if state == State.THROW_GRENADE or state == State.BOUND_COVER:
			var valid_t: bool = target != null and is_instance_valid(target) and not _is_dead(target)
			_set_state(State.ENGAGE if valid_t else State.PATROL)
		return
	# Advance shared tactical clock once per physics frame (never N-times for N troopers).
	var pf: int = Engine.get_physics_frames()
	var my_id: int = trooper.get_instance_id()
	if pf != _clock_frame or _clock_leader_id == my_id:
		_clock_frame = pf
		_clock_leader_id = my_id
		_clock += delta
	# Staggered or stunned troopers immediately release shooter tokens so squadmates are never starved.
	var stag_v: Variant = trooper.get("stagger_tier")
	if trooper.stun_timer > 0.0 or (stag_v != null and int(stag_v) > 0):
		_release_token()
	_tick(delta)
	_think_t -= delta
	if _think_t <= 0.0:
		var base_interval: float = THINK_INTERVAL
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
	_overwatch_bound_t = maxf(_overwatch_bound_t - delta, 0.0)
	_cover_shimmy_t = maxf(_cover_shimmy_t - delta, 0.0)
	_grenade_retry_t = maxf(_grenade_retry_t - delta, 0.0)
	_flank_order_t = maxf(_flank_order_t - delta, 0.0)
	_suppress_signal_cd = maxf(_suppress_signal_cd - delta, 0.0)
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
	if target != null and is_instance_valid(target) and not _is_dead(target):
		var moved_t: float = target.global_position.distance_to(_target_last_check_pos)
		if moved_t <= 2.0 * delta + 0.08:
			_target_station_t = minf(_target_station_t + delta, 6.0)
		else:
			_target_station_t = maxf(_target_station_t - delta * 2.0, 0.0)
		_target_last_check_pos = target.global_position
	else:
		_target_station_t = 0.0
	if target_visible:
		_track_time += delta
		_engagement_lost_t = 0.0
		_no_los_t = 0.0
	else:
		_track_time = maxf(_track_time - delta * 2.0, 0.0)
		_engagement_lost_t += delta
		if target != null and is_instance_valid(target):
			_no_los_t += delta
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
	if is_instance_valid(attacker) and attacker is Node3D and str(attacker.get("team")) == "jedi" and not _is_dead(attacker):
		target = attacker as Node3D
		last_known_pos = target.global_position
		last_seen_time = _clock
		_callout_pos = last_known_pos
		_callout_time = _clock
		BattleDirectorScript.report_contact(target, trooper)
	# Alert nearby squadmates within 10 m so they also duck for cover immediately.
	var my_pos: Vector3 = trooper.global_position
	for ally in _get_troopers():
		if ally == trooper or ally.global_position.distance_squared_to(my_pos) > 100.0:
			continue
		var ally_ai: Node = ally.get_node_or_null("TrooperAI")
		if ally_ai != null and ally_ai.has_method("on_ally_hit_nearby"):
			ally_ai.call("on_ally_hit_nearby", my_pos, attacker)
	if state != State.IN_COVER and state != State.EVADE and state != State.MELEE and state != State.SEEK_COVER and state != State.BOUND_COVER and state != State.PANIC_RECOVER and state != State.THROW_GRENADE:
		if target != null and is_instance_valid(target) and _pick_cover():
			_cover_from_advance = false
			_set_state(State.SEEK_COVER)


func on_ally_hit_nearby(_ally_pos: Vector3, attacker: Node = null) -> void:
	if trooper == null or not is_instance_valid(trooper) or trooper.is_dead:
		return
	_cover_retry_t = 0.0
	_under_fire_t = maxf(_under_fire_t, 2.8)
	_opening_hold_t = 0.0
	if target == null and is_instance_valid(attacker) and attacker is Node3D and str(attacker.get("team")) == "jedi" and not _is_dead(attacker):
		target = attacker as Node3D
		last_known_pos = target.global_position
		last_seen_time = _clock


## Triggered when cover is Force-ripped, shattered, knocked too low, or lost mid-fight.
## Connected directly to cover_system.cover_exited and also safely callable from TrooperController.
func on_cover_lost(reason: String) -> void:
	if trooper == null or not is_instance_valid(trooper) or trooper.is_dead or trooper.is_player_controlled:
		return
	if trooper.is_force_grabbed or trooper.is_force_held:
		return
	if _clock - _last_cover_lost_clock < 0.05:
		return
	var exposed_reasons: Array[String] = ["cover_ripped", "cover_too_low", "lost_surface"]
	if not (reason in exposed_reasons):
		return
	_last_cover_lost_clock = _clock
	if reason == "cover_ripped":
		BattleDirectorScript.report_event("cover_ripped", trooper.global_position)
	var threat_jedi: Node3D = _find_nearest_jedi_within(24.0)
	if threat_jedi == null and target != null and is_instance_valid(target) and not _is_dead(target):
		if trooper.global_position.distance_to(target.global_position) <= 28.0:
			threat_jedi = target
	if threat_jedi != null:
		target = threat_jedi
		last_known_pos = threat_jedi.global_position
		last_seen_time = _clock
		_enter_panic_recover(threat_jedi.global_position, reason)
	elif reason == "cover_ripped":
		var fallback_threat: Vector3 = last_known_pos if last_known_pos != Vector3.ZERO else (trooper.global_position + trooper.get_facing_direction() * 8.0)
		_enter_panic_recover(fallback_threat, reason)


## Receives an explicit flank-bound order from a nearby squad SUPPRESSOR hand signal.
func receive_flank_order(order_target: Node3D) -> void:
	if trooper == null or not is_instance_valid(trooper) or trooper.is_dead or trooper.is_player_controlled:
		return
	if squad_role != SquadRole.FLANKER:
		return
	if order_target != null and is_instance_valid(order_target) and not _is_dead(order_target):
		target = order_target
		last_known_pos = order_target.global_position
		last_seen_time = _clock
	_flank_order_t = 2.6
	_cover_retry_t = 0.0


func _find_nearest_jedi_within(max_dist: float) -> Node3D:
	if trooper == null or not is_instance_valid(trooper):
		return null
	var my_pos: Vector3 = trooper.global_position
	var best: Node3D = null
	var best_d2: float = max_dist * max_dist
	for j in _get_jedi():
		var d2: float = my_pos.distance_squared_to(j.global_position)
		if d2 <= best_d2:
			best_d2 = d2
			best = j
	return best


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
			var diff: float = clampf(float(GameConfig.difficulty) / 2.0, 0.0, 1.0)
			_react_delay = maxf(_react_delay, lerpf(0.45, 0.18, diff))
			_aim_windup_ready = false
			_aim_windup_t = 0.0
			BattleDirectorScript.report_event("contact", best.global_position)
			_try_play_comm("clone_comm_spotted", 2, -7.5, 0.06)
		target = best
		target_visible = true
		_engagement_lost_t = 0.0
		last_known_pos = best.global_position
		last_seen_time = _clock
		_callout_pos = last_known_pos
		_callout_time = _clock
		BattleDirectorScript.report_contact(best, trooper)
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
	var target_pt: Vector3 = j.global_position + Vector3.UP * 1.15
	return _has_clear_muzzle_point(target_pt, j)


func _has_clear_muzzle_point(target_pt: Vector3, ignore_node: Node3D = null) -> bool:
	var w: World3D = trooper.get_world_3d()
	if w == null or w.direct_space_state == null:
		return true
	var space: PhysicsDirectSpaceState3D = w.direct_space_state
	var excl: Array[RID] = [trooper.get_rid()]
	if ignore_node is CollisionObject3D:
		excl.append((ignore_node as CollisionObject3D).get_rid())
	var chest: Vector3 = trooper.get_aim_origin()
	var muzzle: Vector3 = trooper.get_muzzle_position()
	# 1) Never fire if a wall separates torso from rifle muzzle.
	if chest.distance_squared_to(muzzle) > 0.0025:
		var q_barrel := PhysicsRayQueryParameters3D.create(chest, muzzle, 1, excl)
		q_barrel.hit_from_inside = true
		q_barrel.hit_back_faces = true
		if not space.intersect_ray(q_barrel).is_empty():
			return false
	# 2) Verify clear world-wall LOS from rifle muzzle straight to aim point.
	var q_shot := PhysicsRayQueryParameters3D.create(muzzle, target_pt, 1, excl)
	q_shot.hit_from_inside = true
	q_shot.hit_back_faces = true
	if not space.intersect_ray(q_shot).is_empty():
		return false
	# 3) Friendly Line-Of-Fire discipline: never shoot through a squadmate's back!
	if _has_friendly_in_lof(muzzle, target_pt):
		return false
	return true


func _has_friendly_in_lof(muzzle: Vector3, target_pt: Vector3) -> bool:
	var seg: Vector3 = target_pt - muzzle
	var seg_len: float = seg.length()
	if seg_len < 0.35:
		return false
	var shot_dir: Vector3 = seg / seg_len
	var check_len: float = minf(seg_len, ALLY_LOF_CHECK_RANGE)
	var max_r2: float = (check_len + 1.5) * (check_len + 1.5)
	var clear_r2: float = ALLY_LOF_CLEARANCE * ALLY_LOF_CLEARANCE
	for ally in _get_troopers():
		if ally == trooper:
			continue
		if ally.global_position.distance_squared_to(muzzle) > max_r2:
			continue
		var ally_chest: Vector3 = ally.global_position + Vector3.UP * 1.1
		var rel: Vector3 = ally_chest - muzzle
		var proj: float = rel.dot(shot_dir)
		if proj <= 0.35 or proj >= check_len - 0.15:
			continue
		var closest: Vector3 = muzzle + shot_dir * proj
		if ally_chest.distance_squared_to(closest) < clear_r2:
			if not trooper.is_in_cover() and _sidestep_t <= 0.0:
				var flat_shot: Vector3 = _flat(shot_dir)
				if flat_shot != Vector3.ZERO:
					var lat: Vector3 = Vector3.UP.cross(flat_shot).normalized()
					var side_sign: float = -1.0 if (ally_chest - closest).dot(lat) >= 0.0 else 1.0
					_sidestep_dir = lat * side_sign
					_sidestep_t = 0.45
			return true
	return false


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
	for raw_n: Variant in tree.get_nodes_in_group("jedi"):
		if is_instance_valid(raw_n) and raw_n is Node3D and not _is_dead(raw_n as Node):
			_cached_jedi.append(raw_n as Node3D)
	for raw_n: Variant in tree.get_nodes_in_group("trooper"):
		if is_instance_valid(raw_n) and raw_n is Node3D and not _is_dead(raw_n as Node):
			_cached_troopers.append(raw_n as Node3D)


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
		agent.avoidance_enabled = (
			not trooper.is_dead
			and state != State.IN_COVER
			and state != State.THROW_GRENADE
			and _panic_stumble_t <= 0.0
			and _opening_hold_t <= 0.0
			and trooper.perf_lod_tier < 2
		)
	_manage_ai_sidearm()
	_force_rescue_active = false
	if state == State.PANIC_RECOVER:
		return
	if _check_force_threats():
		return
	if state == State.THROW_GRENADE:
		if target == null or not is_instance_valid(target) or _is_dead(target):
			_set_state(State.IN_COVER if trooper.is_in_cover() else State.PATROL)
			return
		if trooper.global_position.distance_to(target.global_position) <= EVADE_RANGE:
			if trooper.is_in_cover():
				trooper.ai_exit_cover()
			_set_state(State.EVADE)
		return
	if state == State.REGROUP:
		if _regroup_t > 0.0 and _count_nearby_allies(trooper.global_position, 6.5) < 2 and trooper.global_position.distance_to(_regroup_goal) > 4.5:
			return
		_regroup_t = 0.0
	if target_visible and target != null:
		_refresh_squad_role()
		var d: float = trooper.global_position.distance_to(target.global_position)
		if d <= MELEE_RANGE and _melee_cd <= 0.0:
			if trooper.is_in_cover():
				trooper.ai_exit_cover()
			_set_state(State.MELEE)
			return
		if d <= EVADE_RANGE:
			if trooper.is_in_cover():
				trooper.ai_exit_cover()
			_set_state(State.EVADE)
			return
		if state == State.EVADE and d < EVADE_EXIT_RANGE:
			return
		if not _force_rescue_active and _should_regroup(d):
			_enter_regroup()
			return
		# GRENADIER flush when Jedi is blocking, holding position, dug-in, or on high ground.
		if state != State.BOUND_COVER and state != State.SEEK_COVER and _can_start_grenade_throw(d):
			_enter_throw_grenade()
			return
		if state == State.IN_COVER:
			if d < COVER_ABORT_DIST:
				trooper.ai_exit_cover()
				_cover_retry_t = 0.0
				_set_state(State.EVADE)
				return
			if _is_flanked():
				trooper.ai_exit_cover()
				_enter_panic_recover(_flank_threat_pos, "flanked")
				return
			# FLANKER cover-to-cover column bounding under active suppression or off-cone window!
			if squad_role == SquadRole.FLANKER and not _force_rescue_active and d > 7.5:
				var want_flank_bound: bool = _is_inside_jedi_front_cone(target) or _flank_order_t > 0.0
				var green_light: bool = is_target_suppressed(target) or _flank_order_t > 0.0 or _jedi_facing_dot_to_me(target) < 0.55
				if want_flank_bound and green_light and _can_acquire_bound_slot(target) and _pick_flank_bound_cover(target):
					trooper.ai_exit_cover()
					_acquire_bound_slot(target)
					_flank_order_t = 0.0
					_bound_is_panic = false
					_bound_slide_used = false
					_try_play_comm("clone_comm_flank", 1, -7.0, 0.05)
					_maybe_trigger_squad_signal("flank_right" if _flank_side_sign > 0.0 else "flank_left")
					_set_state(State.BOUND_COVER)
					return
			return
		if state == State.SEEK_COVER or state == State.BOUND_COVER:
			return
		# FLANKER in open air bounds straight into a flank-angle cover anchor instead of slow open-field crawl!
		if squad_role == SquadRole.FLANKER and not _force_rescue_active and _is_inside_jedi_front_cone(target) and _can_acquire_bound_slot(target) and _pick_flank_bound_cover(target):
			_acquire_bound_slot(target)
			_flank_order_t = 0.0
			_bound_is_panic = false
			_bound_slide_used = false
			_try_play_comm("clone_comm_flank", 1, -7.0, 0.05)
			_maybe_trigger_squad_signal("flank_right" if _flank_side_sign > 0.0 else "flank_left")
			_set_state(State.BOUND_COVER)
			return
		# All roles use cover anchors when available (no exposed open-air crawling).
		if d <= ENGAGE_MAX + 6.0 and _cover_retry_t <= 0.0 and _pick_cover():
			_cover_from_advance = false
			_set_state(State.SEEK_COVER)
			return
		_set_state(State.ENGAGE)
		return
	if target != null and _clock - last_seen_time < MEMORY_TIME:
		# GRENADIER can flush a Jedi entrenched behind cover without direct LOS!
		var d_mem: float = trooper.global_position.distance_to(last_known_pos)
		if state != State.BOUND_COVER and state != State.SEEK_COVER and _can_start_grenade_throw(d_mem):
			_enter_throw_grenade()
			return
		if (state == State.SEEK_COVER or state == State.BOUND_COVER) and _cover_travel_t < 6.0:
			return
		if state == State.IN_COVER and _clock - last_seen_time < 3.5:
			if _is_flanked():
				trooper.ai_exit_cover()
				_enter_panic_recover(_flank_threat_pos, "flanked")
			return
		if trooper.is_in_cover():
			trooper.ai_exit_cover()
		_advance_goal = last_known_pos
		_set_state(State.ADVANCE)
		return
	if (state == State.SEEK_COVER or state == State.BOUND_COVER) and _cover_travel_t < 6.0:
		return
	# Preserve brief overwatch cover holds entered during ADVANCE bounds instead of evicting immediately.
	if state == State.IN_COVER and _overwatch_bound_t > 0.0:
		return
	_release_token()
	_release_squad_role()
	target = null
	var callout_radius: float = float(BattleDirectorScript.get_phase_params().get("callout_radius", CALLOUT_RANGE))
	var contact: Dictionary = BattleDirectorScript.query_nearest_contact(trooper.global_position, callout_radius, CALLOUT_TTL)
	if not contact.is_empty():
		var cpos_v: Variant = contact.get("pos", Vector3.ZERO)
		if cpos_v is Vector3:
			var cpos: Vector3 = cpos_v
			if trooper.is_in_cover():
				trooper.ai_exit_cover()
			_advance_goal = cpos
			_set_state(State.ADVANCE)
			return
	if trooper.is_in_cover() and not _patrol_overwatch_cover:
		trooper.ai_exit_cover()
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


## Coordinates Suppressor / Flanker / Grenadier squad roles per active Jedi target.
## Deterministic per-target interlock:
##   1st = SUPPRESSOR, 2nd = FLANKER (+side), 3rd = GRENADIER (cap 1/target),
##   4th = FLANKER (-side), 5th = SUPPRESSOR, overflow cycling smoothly FLANKER / SUPPRESSOR.
func _refresh_squad_role() -> void:
	if target == null or not is_instance_valid(target) or trooper == null:
		return
	var tkey: int = target.get_instance_id()
	var my_id: int = trooper.get_instance_id()
	var map: Dictionary = _squad_roles.get(tkey, {})
	# Prune dead/retargeted/player-controlled squadmates.
	for tid_key in map.keys():
		var holder: Variant = instance_from_id(int(tid_key))
		if holder == null or not is_instance_valid(holder) or not (holder is Node):
			map.erase(tid_key)
			continue
		var h_node: Node = holder as Node
		if _is_dead(h_node) or h_node.get("is_player_controlled") == true:
			map.erase(tid_key)
			continue
		var hai := h_node.get_node_or_null("TrooperAI") as TrooperAI
		if hai == null or hai.target != target:
			map.erase(tid_key)
	var suppressors: int = 0
	var flankers: int = 0
	var grenadiers: int = 0
	for r_val in map.values():
		var rv: int = int(r_val)
		if rv == SquadRole.SUPPRESSOR:
			suppressors += 1
		elif rv == SquadRole.FLANKER:
			flankers += 1
		elif rv == SquadRole.GRENADIER:
			grenadiers += 1
	if map.has(my_id):
		var cur_role: SquadRole = int(map[my_id]) as SquadRole
		# If the squad lost all Suppressors, promote an extra Flanker so pinning fire resumes cleanly.
		if suppressors == 0 and cur_role == SquadRole.FLANKER and flankers >= 2:
			map[my_id] = SquadRole.SUPPRESSOR
			squad_role = SquadRole.SUPPRESSOR
		else:
			squad_role = cur_role
		_squad_roles[tkey] = map
		return
	var flanker_cap: int = maxi(int(BattleDirectorScript.get_phase_params().get("flanker_cap", 2)), 1)
	var assigned: SquadRole = SquadRole.SUPPRESSOR
	if suppressors == 0:
		assigned = SquadRole.SUPPRESSOR
	elif flankers == 0:
		assigned = SquadRole.FLANKER
		_flank_side_sign = 1.0
	elif grenadiers == 0:
		assigned = SquadRole.GRENADIER
	elif flankers < flanker_cap:
		assigned = SquadRole.FLANKER
		_flank_side_sign = 1.0 if (flankers % 2 == 0) else -1.0
	elif suppressors <= flankers:
		assigned = SquadRole.SUPPRESSOR
	else:
		assigned = SquadRole.FLANKER
		_flank_side_sign = 1.0 if (flankers % 2 == 0) else -1.0
	map[my_id] = assigned
	_squad_roles[tkey] = map
	squad_role = assigned


func _release_squad_role() -> void:
	if trooper == null:
		return
	var my_id: int = trooper.get_instance_id()
	for k in _squad_roles.keys():
		var map: Dictionary = _squad_roles[k]
		map.erase(my_id)


func _jedi_facing_dot_to_me(j: Node3D) -> float:
	if j == null or not is_instance_valid(j):
		return 0.0
	var j_fwd: Vector3 = j.call("get_facing_direction") if j.has_method("get_facing_direction") else _flat(-j.global_transform.basis.z)
	if j_fwd.length_squared() < 0.001:
		j_fwd = Vector3.FORWARD
	var to_me: Vector3 = _flat(trooper.global_position - j.global_position)
	if to_me == Vector3.ZERO:
		return 1.0
	return j_fwd.normalized().dot(to_me)


func _is_inside_jedi_front_cone(j: Node3D) -> bool:
	return _jedi_facing_dot_to_me(j) >= 0.42


## Detects enemy Thermal Detonators, Force Push charge, incoming Force-thrown props, and Force-Lifted allies.
func _check_force_threats() -> bool:
	var my_pos: Vector3 = trooper.global_position
	var tree: SceneTree = get_tree()
	# 0) Enemy or Force-reflected Thermal Detonator flush reaction!
	if tree != null:
		var flush_r2: float = GRENADE_FLUSH_THREAT_RADIUS * GRENADE_FLUSH_THREAT_RADIUS
		for det_n: Variant in tree.get_nodes_in_group("thermal_detonators"):
			if not is_instance_valid(det_n) or not (det_n is Node3D):
				continue
			var det3: Node3D = det_n as Node3D
			var det_team: String = str(det3.get("team"))
			var pushed_v: Variant = det3.get("was_force_pushed")
			var caught_v: Variant = det3.get("was_force_caught")
			var hostile_det: bool = (det_team != "trooper") or (pushed_v is bool and bool(pushed_v)) or (caught_v is bool and bool(caught_v))
			if not hostile_det:
				continue
			if my_pos.distance_squared_to(det3.global_position) <= flush_r2:
				if trooper.is_in_cover():
					trooper.ai_exit_cover()
				_enter_panic_recover(det3.global_position, "grenade_flush")
				return true

	var rescue_jedi: Node3D = null
	var rescue_d: float = INF
	var any_jedi_near: bool = false
	for j in _get_jedi():
		var d: float = my_pos.distance_to(j.global_position)
		if d <= 24.0:
			any_jedi_near = true
		if d > FORCE_RESCUE_RANGE:
			continue
		var force_sys: Variant = j.get("force")
		# 1) Force Push Charge Scatter: roll perpendicularly out of the Jedi's forward Push funnel!
		if d <= FORCE_PUSH_SCATTER_RANGE and _roll_cd <= 0.0:
			var push_charging: bool = false
			if force_sys != null and is_instance_valid(force_sys) and "is_push_charging" in force_sys:
				push_charging = bool(force_sys.get("is_push_charging"))
			elif j.has_method("get_state_name") and str(j.call("get_state_name")) == "FORCE_PUSH":
				push_charging = true
			if push_charging:
				var j_fwd: Vector3 = j.call("get_facing_direction") if j.has_method("get_facing_direction") else _flat(-j.global_transform.basis.z)
				var to_me: Vector3 = _flat(my_pos - j.global_position)
				if j_fwd.length_squared() > 0.001 and to_me != Vector3.ZERO and j_fwd.normalized().dot(to_me) >= FORCE_PUSH_SCATTER_DOT:
					var lat: Vector3 = Vector3.UP.cross(j_fwd.normalized()).normalized()
					var side_sign: float = 1.0 if to_me.dot(lat) >= 0.0 else -1.0
					if absf(to_me.dot(lat)) < 0.08:
						side_sign = _flank_side_sign
					var roll_dir: Vector3 = (lat * side_sign * 0.92 - j_fwd.normalized() * 0.35).normalized()
					if trooper.is_in_cover():
						trooper.ai_exit_cover()
					if trooper.ai_roll(roll_dir):
						_roll_cd = ROLL_COOLDOWN + _rng.randf_range(0.0, 0.45)
						_last_scatter_time = _clock
						target = j
						target_visible = true
						last_known_pos = j.global_position
						last_seen_time = _clock
						BattleDirectorScript.report_contact(j, trooper)
						_set_state(State.EVADE)
						return true
		# 2) Force Lift / Grab Ally Rescue: immediately focus fire on a Jedi holding a squadmate airborne!
		if force_sys != null and is_instance_valid(force_sys):
			var grabbing_ally: bool = false
			if force_sys.has_method("is_grabbing") and bool(force_sys.call("is_grabbing")):
				var gt: Variant = force_sys.get("grabbed_target")
				if is_instance_valid(gt) and gt is Node and (gt as Node).is_in_group("trooper"):
					grabbing_ally = true
			elif force_sys.has_method("is_holding") and bool(force_sys.call("is_holding")):
				var ht: Variant = force_sys.get("held_trooper")
				if is_instance_valid(ht) and ht is Node and (ht as Node).is_in_group("trooper"):
					grabbing_ally = true
			if grabbing_ally and d < rescue_d and _has_los(j):
				rescue_d = d
				rescue_jedi = j

	# 3) Incoming Force-thrown / Force-grabbed PhysicsProp headed directly toward this clone!
	if any_jedi_near and tree != null:
		for p_node: Variant in tree.get_nodes_in_group("physics_prop"):
			if not is_instance_valid(p_node):
				continue
			var prop := p_node as PhysicsProp
			if prop == null:
				continue
			if not prop.is_force_grabbed and prop.linear_velocity.length_squared() < 42.25:
				continue
			var d_prop: float = my_pos.distance_to(prop.global_position)
			if d_prop > 8.0:
				continue
			var pvel: Vector3 = prop.linear_velocity
			var incoming: bool = false
			if pvel.length_squared() >= 42.25:
				var to_me_p: Vector3 = (my_pos + Vector3.UP * 1.0 - prop.global_position).normalized()
				incoming = pvel.normalized().dot(to_me_p) >= 0.65
			elif prop.is_force_grabbed and d_prop <= 3.8:
				incoming = true
			if incoming:
				if trooper.is_in_cover():
					trooper.ai_exit_cover()
				_enter_panic_recover(prop.global_position, "incoming_prop")
				return true

	if rescue_jedi != null:
		target = rescue_jedi
		target_visible = true
		last_known_pos = rescue_jedi.global_position
		last_seen_time = _clock
		_callout_pos = rescue_jedi.global_position
		_callout_time = _clock
		BattleDirectorScript.report_contact(rescue_jedi, trooper)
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
	var my_pos: Vector3 = trooper.global_position
	var loss_thresh: int = int(BattleDirectorScript.get_phase_params().get("regroup_threshold", REGROUP_LOSS_THRESHOLD))
	if _count_recent_nearby_deaths(my_pos) < loss_thresh:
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
	_regroup_goal = _pick_regroup_goal()
	_regroup_t = REGROUP_DURATION
	_regroup_cd = REGROUP_COOLDOWN
	_try_play_comm("clone_comm_retreat", 1, -7.0, 0.05)
	_set_state(State.REGROUP)


func _enter_panic_recover(threat_pos: Vector3, _reason: String) -> void:
	if trooper == null or not is_instance_valid(trooper) or trooper.is_dead:
		return
	var my_pos: Vector3 = trooper.global_position
	_blown_cover_pos = my_pos
	_blown_cover_expire = _clock + BLOWN_COVER_BLACKLIST_SEC
	_panic_threat_pos = threat_pos
	_panic_stumble_t = PANIC_STUMBLE_DURATION
	_panic_fallback_t = 0.0
	_cover_retry_t = 0.0
	_under_fire_t = maxf(_under_fire_t, 4.5)
	_burst_left = 0
	_aim_windup_t = 0.0
	_aim_windup_ready = false
	trooper.ai_clear_aim()
	trooper.ai_set_windup(false)
	var away: Vector3 = _flat(my_pos - threat_pos)
	if away == Vector3.ZERO:
		away = _flat(-trooper.get_facing_direction())
	if away == Vector3.ZERO:
		away = Vector3.BACK
	_panic_away_dir = away
	if trooper.has_method("ai_panic_stumble"):
		trooper.call("ai_panic_stumble", away)
	_maybe_trigger_squad_signal("cover_blown", true)
	_try_play_comm("clone_comm_retreat", 1, -6.5, 0.05)
	_set_state(State.PANIC_RECOVER)


func _set_state(s: State) -> void:
	if s == state:
		return
	var prev: State = state
	if prev == State.PATROL and _patrol_overwatch_cover:
		_patrol_overwatch_cover = false
		if trooper != null and trooper.is_in_cover() and s != State.IN_COVER:
			trooper.ai_exit_cover()
	# Centralized cover-anchor release on EVERY exit out of cover states (zero anchor leaks!).
	var keeping_cover_chain: bool = (
		(prev == State.SEEK_COVER and s == State.IN_COVER)
		or (prev == State.BOUND_COVER and s == State.IN_COVER)
		or (prev == State.IN_COVER and (s == State.BOUND_COVER or s == State.SEEK_COVER or s == State.THROW_GRENADE))
		or (prev == State.THROW_GRENADE and s == State.IN_COVER)
	)
	if (prev == State.SEEK_COVER or prev == State.BOUND_COVER or prev == State.IN_COVER or prev == State.THROW_GRENADE) and not keeping_cover_chain:
		_release_anchor()
	if prev == State.BOUND_COVER:
		_release_bound_slot()
		_bound_is_panic = false
		_bound_slide_used = false
	if prev == State.THROW_GRENADE:
		_release_grenadier_slot()
	# Auto-release shooter tokens whenever entering non-firing / repositioning states.
	if s == State.SEEK_COVER or s == State.BOUND_COVER or s == State.PANIC_RECOVER or s == State.THROW_GRENADE or s == State.PATROL or s == State.ADVANCE or s == State.MELEE or s == State.DEAD:
		_release_token()
	state = s
	if s != State.ENGAGE and s != State.IN_COVER and s != State.THROW_GRENADE:
		_aim_windup_t = 0.0
		_aim_windup_ready = false
		if trooper != null:
			trooper.ai_set_windup(false)
	match s:
		State.IN_COVER:
			_cover_phase = "hide"
			_cover_phase_t = _rng.randf_range(0.45, 0.90) if squad_role == SquadRole.SUPPRESSOR else _rng.randf_range(0.55, 1.05)
			_cover_wait_t = 0.0
			_cover_shimmy_t = 0.0
			_cover_failed_peeks = 0
		State.SEEK_COVER:
			_cover_travel_t = 0.0
			_bound_slide_used = false
			_maybe_trigger_squad_signal("take_cover")
		State.BOUND_COVER:
			_cover_travel_t = 0.0
		State.ADVANCE:
			_maybe_trigger_squad_signal("advance")
		State.ENGAGE:
			_strafe_t = 0.0
			_maybe_trigger_squad_signal("jedi_spotted")
		State.PATROL:
			_has_patrol_goal = false


## 2-tier proximity-scoped radio comm throttle:
## Priority 1 (grenade, flank, retreat): 1.8 s local cooldown within 28 m, overrides Priority 2 chatter.
## Priority 2 (spotted, down, breach): 4.5 s local cooldown within 28 m against any recent comm.
func _try_play_comm(sfx_name: String, priority: int, volume_db: float = -7.5, pitch_var: float = 0.05) -> bool:
	if trooper == null or not is_instance_valid(trooper):
		return false
	var pos: Vector3 = trooper.global_position + Vector3.UP * 1.55
	var r2: float = COMM_LOCAL_RADIUS * COMM_LOCAL_RADIUS
	var cd: float = COMM_P1_COOLDOWN if priority <= 1 else COMM_P2_COOLDOWN
	var i: int = _comm_history.size() - 1
	var blocked: bool = false
	while i >= 0:
		var ev: Dictionary = _comm_history[i]
		var age: float = _clock - float(ev.get("time", -1000.0))
		if age > 6.5:
			_comm_history.remove_at(i)
		elif not blocked:
			var ev_pos_v: Variant = ev.get("pos", Vector3.ZERO)
			var ev_pos: Vector3 = ev_pos_v if ev_pos_v is Vector3 else Vector3.ZERO
			if ev_pos.distance_squared_to(pos) <= r2:
				var ev_prio: int = int(ev.get("priority", 2))
				if priority <= 1:
					if ev_prio <= 1 and age < cd:
						blocked = true
				else:
					if age < cd:
						blocked = true
		i -= 1
	if blocked:
		return false
	_comm_history.append({"pos": pos, "time": _clock, "priority": priority})
	if _comm_history.size() > 24:
		_comm_history.remove_at(0)
	_last_comm_time = _clock
	AudioManager.play_3d(sfx_name, pos, volume_db, pitch_var)
	return true


func _maybe_trigger_squad_signal(sig_kind: String, force_telegraph: bool = false) -> void:
	if trooper == null or trooper.is_dead or trooper.is_player_controlled:
		return
	var is_urgent_telegraph: bool = force_telegraph or sig_kind == "grenade_out" or sig_kind == "cover_blown"
	if not is_urgent_telegraph:
		if (_squad_slot_idx % 3) != 0 and squad_role != SquadRole.SUPPRESSOR and sig_kind != "flank_left" and sig_kind != "flank_right":
			return
		# Require at least 1 living squadmate within 16 m for squad choreography hand signals.
		if _count_nearby_allies(trooper.global_position, SQUAD_SIGNAL_ALLY_RADIUS) < 1:
			return
	var min_cd: float = 1.6 if is_urgent_telegraph else (2.8 if sig_kind in ["suppress", "flank_left", "flank_right"] else 5.5)
	if not force_telegraph and _clock - _squad_signal_cd < min_cd:
		return
	_squad_signal_cd = _clock
	if trooper.has_method("trigger_squad_signal"):
		trooper.call("trigger_squad_signal", sig_kind)


## Multi-Jedi flank check: detects ANY living Jedi within 22 m past the 80-deg cover plane with waist LOS.
func _is_flanked() -> bool:
	if not trooper.is_in_cover():
		return false
	var my_pos: Vector3 = trooper.global_position
	var cover_fwd: Vector3 = -trooper.cover_system.cover_normal
	var max_r2: float = FLANK_CHECK_RANGE * FLANK_CHECK_RANGE
	var w: World3D = trooper.get_world_3d()
	var space: PhysicsDirectSpaceState3D = w.direct_space_state if w != null else null
	var waist_from: Vector3 = my_pos + Vector3.UP * 0.92
	for j in _get_jedi():
		if my_pos.distance_squared_to(j.global_position) > max_r2:
			continue
		var to_j: Vector3 = j.global_position - my_pos
		to_j.y = 0.0
		if to_j.length_squared() < 0.01:
			_flank_threat_pos = j.global_position
			target = j
			return true
		if cover_fwd.dot(to_j.normalized()) < FLANK_EXPOSED_DOT:
			var exposed_los: bool = true
			if space != null:
				var excl: Array[RID] = [trooper.get_rid()]
				if j is CollisionObject3D:
					excl.append((j as CollisionObject3D).get_rid())
				var q := PhysicsRayQueryParameters3D.create(waist_from, j.global_position + Vector3.UP * 1.05, LOS_MASK, excl)
				q.hit_from_inside = true
				exposed_los = space.intersect_ray(q).is_empty()
			if exposed_los:
				_flank_threat_pos = j.global_position
				target = j
				last_known_pos = j.global_position
				last_seen_time = _clock
				return true
	return false


func _is_blown_cover_blacklisted(pos: Vector3) -> bool:
	if _clock >= _blown_cover_expire:
		return false
	return pos.distance_squared_to(_blown_cover_pos) <= BLOWN_COVER_BLACKLIST_RADIUS * BLOWN_COVER_BLACKLIST_RADIUS


func _gather_cover_candidates(my_pos: Vector3, dir: Vector3, max_travel: float) -> Array[Vector3]:
	var candidates: Array[Vector3] = []
	if level != null and level.has_method("get_cover_anchors_in_radius"):
		var raw_anchors: Variant = level.call("get_cover_anchors_in_radius", my_pos, max_travel)
		if raw_anchors is Array:
			for item in (raw_anchors as Array):
				if item is Vector3:
					candidates.append(item as Vector3)
	elif level != null and level.has_method("get_nearest_cover_anchor"):
		var side: Vector3 = Vector3.UP.cross(dir).normalized()
		for s in [
			my_pos, my_pos + side * 6.0, my_pos - side * 6.0,
			my_pos + dir * 5.0, my_pos - dir * 5.0,
			my_pos + (side + dir).normalized() * 7.0,
			my_pos + (dir - side).normalized() * 7.0,
		]:
			var a_v: Variant = level.call("get_nearest_cover_anchor", s)
			if a_v is Vector3:
				var a: Vector3 = a_v
				if not a.is_equal_approx(s):
					candidates.append(a)
	if candidates.is_empty():
		candidates = _probe_local_cover_candidates(my_pos, dir)
	return candidates


func _count_cluster_allies_at(anchor: Vector3, troopers: Array[Node3D]) -> int:
	var count: int = 0
	for ally in troopers:
		if ally == trooper:
			continue
		if ally.global_position.distance_squared_to(anchor) <= CLUSTER_CHECK_RADIUS_SQ:
			count += 1
	return count


func _pick_cover(threat_override: Vector3 = Vector3.ZERO, prefer_world_walls: bool = false) -> bool:
	var has_override: bool = threat_override != Vector3.ZERO
	if target == null and not has_override:
		return false
	var my_pos: Vector3 = trooper.global_position
	var tpos: Vector3 = threat_override if has_override else target.global_position
	var to_t: Vector3 = tpos - my_pos
	to_t.y = 0.0
	var dir: Vector3 = to_t.normalized() if to_t.length_squared() > 0.01 else Vector3.FORWARD

	# 1) Usable cover right here via local physics probe (skip if current spot is blacklisted).
	if not _is_blown_cover_blacklisted(my_pos):
		var here: Dictionary = trooper.cover_system.probe_cover(trooper, dir)
		if str(here.get("type", "none")) != "none":
			var n: Vector3 = here["normal"]
			var col_here: Variant = here.get("collider")
			var here_ok: bool = (not prefer_world_walls) or (col_here == null or not (col_here is PhysicsProp))
			if here_ok and (-n).dot(dir) > 0.25 and my_pos.distance_to(tpos) >= COVER_ABORT_DIST and not _anchor_occupied(my_pos):
				_cover_goal = my_pos
				_cover_wall_dir = (-n).normalized()
				_reserved_anchors[trooper.get_instance_id()] = my_pos
				return true

	# 2) Gather ALL level cover anchors in travel radius (multi-zone stand-off points).
	var candidates: Array[Vector3] = _gather_cover_candidates(my_pos, dir, COVER_MAX_TRAVEL)

	var best: Vector3 = Vector3.ZERO
	var best_wall: Vector3 = dir
	var best_score: float = INF
	var min_td: float = COVER_ABORT_DIST if (_under_fire_t > 0.0 or prefer_world_walls or candidates.size() <= 8) else COVER_MIN_TARGET_DIST
	var troopers: Array[Node3D] = _get_troopers()

	for a in candidates:
		if absf(a.y - my_pos.y) > 2.2:
			continue
		if _is_blown_cover_blacklisted(a):
			continue
		var travel: float = my_pos.distance_to(a)
		var td: float = a.distance_to(tpos)
		if travel > COVER_MAX_TRAVEL or td < min_td or td > COVER_MAX_TARGET_DIST:
			continue
		if _anchor_occupied(a):
			continue
		var eval: Dictionary = _evaluate_cover_point(a, tpos)
		if not bool(eval.get("ok", false)):
			continue
		var wall_dir: Vector3 = eval["wall_dir"]
		# Score: travel cost + ideal range (9..24 m, sweet spot 15.5 m) + squad crossfire spread.
		var score: float = travel * 0.85 + absf(td - 15.5) * 0.42
		if td < COVER_IDEAL_MIN:
			score += (COVER_IDEAL_MIN - td) * 1.4
		elif td > COVER_IDEAL_MAX:
			score += (td - COVER_IDEAL_MAX) * 1.2
		if travel < 3.5:
			score -= 2.2
		# Prefer indestructible static World layer-1 pillars/walls when recovering from blown cover.
		if bool(eval.get("is_world_static", false)):
			score -= 2.8 if prefer_world_walls else 0.9
		if bool(eval.get("is_high", false)):
			score -= 1.0
		# Anti-Force-Push cluster penalty: avoid packing >= 3 clones into a Push funnel!
		if _count_cluster_allies_at(a, troopers) >= 2:
			score += 4.5
		# Crossfire spread bonus / bunching penalty relative to squadmates engaging the same threat.
		var vec_a: Vector3 = _flat(a - tpos)
		var has_crossfire: bool = false
		var crowded_line: bool = false
		for ally in troopers:
			if ally == trooper or ally.global_position.distance_squared_to(tpos) > 30.0 * 30.0:
				continue
			var vec_b: Vector3 = _flat(ally.global_position - tpos)
			var align: float = vec_a.dot(vec_b)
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


## Picks a flank-angle cover anchor 3.5..15.0 m away for FLANKER cover-to-cover column bounding.
func _pick_flank_bound_cover(jedi: Node3D) -> bool:
	if jedi == null or not is_instance_valid(jedi) or trooper == null:
		return false
	var my_pos: Vector3 = trooper.global_position
	var jpos: Vector3 = jedi.global_position
	var j_fwd: Vector3 = jedi.call("get_facing_direction") if jedi.has_method("get_facing_direction") else _flat(-jedi.global_transform.basis.z)
	if j_fwd.length_squared() < 0.001:
		j_fwd = _flat(my_pos - jpos)
	if j_fwd.length_squared() < 0.001:
		j_fwd = Vector3.FORWARD
	j_fwd = j_fwd.normalized()

	var desired_angle: float = deg_to_rad(122.0) * _flank_side_sign
	var desired_dir: Vector3 = j_fwd.rotated(Vector3.UP, desired_angle).normalized()
	var cur_to_me: Vector3 = _flat(my_pos - jpos)
	var cur_front_dot: float = j_fwd.dot(cur_to_me) if cur_to_me != Vector3.ZERO else 1.0
	var cur_flank_dot: float = desired_dir.dot(cur_to_me) if cur_to_me != Vector3.ZERO else -1.0

	var to_j: Vector3 = _flat(jpos - my_pos)
	var dir_for_probe: Vector3 = to_j if to_j != Vector3.ZERO else Vector3.FORWARD
	var candidates: Array[Vector3] = _gather_cover_candidates(my_pos, dir_for_probe, FLANK_BOUND_MAX_TRAVEL)
	var troopers: Array[Node3D] = _get_troopers()

	var best: Vector3 = Vector3.ZERO
	var best_wall: Vector3 = dir_for_probe
	var best_score: float = INF

	for a in candidates:
		if absf(a.y - my_pos.y) > 2.2:
			continue
		if _is_blown_cover_blacklisted(a):
			continue
		var travel: float = my_pos.distance_to(a)
		if travel < FLANK_BOUND_MIN_TRAVEL or travel > FLANK_BOUND_MAX_TRAVEL:
			continue
		var td: float = a.distance_to(jpos)
		if td < FLANK_STANDOFF_MIN or td > FLANK_STANDOFF_MAX:
			continue
		if _anchor_occupied(a):
			continue
		var cand_vec: Vector3 = _flat(a - jpos)
		if cand_vec == Vector3.ZERO:
			continue
		var cand_front_dot: float = j_fwd.dot(cand_vec)
		var cand_flank_dot: float = desired_dir.dot(cand_vec)
		# Require genuine angular progress toward 100-145 deg flank or out of Jedi front cone.
		if cand_flank_dot <= cur_flank_dot + 0.10 and cand_front_dot >= cur_front_dot - 0.12:
			continue
		var eval: Dictionary = _evaluate_cover_point(a, jpos)
		if not bool(eval.get("ok", false)):
			continue
		var wall_dir: Vector3 = eval["wall_dir"]
		var score: float = travel * 0.48 + absf(td - 13.5) * 0.35 - cand_flank_dot * 5.2
		# Bonus when candidate sits cleanly in the 100..145 deg rear-flank sweet spot!
		if cand_front_dot <= -0.17 and cand_front_dot >= -0.82:
			score -= 2.4
		# Prefer high cover / Temple pillars (+3.0 bonus) and static World geometry.
		if bool(eval.get("is_high", false)):
			score -= 3.0
		if bool(eval.get("is_world_static", false)):
			score -= 1.8
		# Anti-Force-Push cluster penalty.
		if _count_cluster_allies_at(a, troopers) >= 2:
			score += 4.5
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
	var space: PhysicsDirectSpaceState3D = trooper.get_world_3d().direct_space_state
	var excl: Array[RID] = [trooper.get_rid()]
	for ang in [0.0, 30.0, -30.0, 60.0, -60.0, 90.0, -90.0, 135.0, -135.0]:
		var ray_dir: Vector3 = threat_dir.rotated(Vector3.UP, deg_to_rad(ang)).normalized()
		var from: Vector3 = origin + Vector3.UP * 0.85
		var hit: Dictionary = space.intersect_ray(PhysicsRayQueryParameters3D.create(from, from + ray_dir * 8.0, LOS_MASK, excl))
		if hit.is_empty():
			continue
		var n: Vector3 = hit["normal"]
		if absf(n.y) > 0.55:
			continue
		var fn: Vector3 = _flat(n)
		if fn == Vector3.ZERO:
			continue
		var hp: Vector3 = hit["position"]
		out.append(Vector3(hp.x, origin.y, hp.z) + fn * 0.85)
	return out


func _release_anchor() -> void:
	if trooper != null:
		_reserved_anchors.erase(trooper.get_instance_id())


func _evaluate_cover_point(anchor: Vector3, threat: Vector3) -> Dictionary:
	var space: PhysicsDirectSpaceState3D = trooper.get_world_3d().direct_space_state
	var excl: Array[RID] = [trooper.get_rid()]
	if target is CollisionObject3D:
		excl.append((target as CollisionObject3D).get_rid())
	var threat_aim: Vector3 = threat + Vector3.UP * 1.15
	var chest_from: Vector3 = anchor + Vector3.UP * 0.85
	var low_hit: Dictionary = space.intersect_ray(PhysicsRayQueryParameters3D.create(chest_from, threat_aim, LOS_MASK, excl))
	if low_hit.is_empty():
		# Check knee-height cover (crates/railings 0.60..0.85 m).
		low_hit = space.intersect_ray(PhysicsRayQueryParameters3D.create(anchor + Vector3.UP * 0.62, threat_aim, LOS_MASK, excl))
	if low_hit.is_empty():
		return {"ok": false, "wall_dir": Vector3.ZERO, "is_high": false, "is_world_static": false}
	var hit_pos: Vector3 = low_hit["position"]
	var wall_dist: float = Vector2(hit_pos.x - anchor.x, hit_pos.z - anchor.z).length()
	if wall_dist > 2.35:
		return {"ok": false, "wall_dir": Vector3.ZERO, "is_high": false, "is_world_static": false}
	var hit_n: Vector3 = _flat(low_hit["normal"] as Vector3)
	var to_threat: Vector3 = _flat(threat - anchor)
	var wall_dir: Vector3 = (-hit_n) if hit_n != Vector3.ZERO else to_threat
	if wall_dir.dot(to_threat) < 0.25:
		return {"ok": false, "wall_dir": Vector3.ZERO, "is_high": false, "is_world_static": false}
	var hit_col: Variant = low_hit.get("collider")
	var is_world_static: bool = hit_col != null and not (hit_col is PhysicsProp)
	# Verify trooper can peek over top (low cover) OR lean out left/right (high cover / pillar).
	var top_clear: bool = space.intersect_ray(PhysicsRayQueryParameters3D.create(anchor + Vector3.UP * 1.62, threat_aim, LOS_MASK, excl)).is_empty()
	if top_clear:
		return {"ok": true, "wall_dir": wall_dir, "is_high": false, "is_world_static": is_world_static}
	var side: Vector3 = Vector3.UP.cross(wall_dir).normalized()
	var left_clear: bool = space.intersect_ray(PhysicsRayQueryParameters3D.create(anchor - side * 0.88 + Vector3.UP * 1.35, threat_aim, LOS_MASK, excl)).is_empty()
	var right_clear: bool = space.intersect_ray(PhysicsRayQueryParameters3D.create(anchor + side * 0.88 + Vector3.UP * 1.35, threat_aim, LOS_MASK, excl)).is_empty()
	return {"ok": left_clear or right_clear, "wall_dir": wall_dir, "is_high": true, "is_world_static": is_world_static}


func _cover_blocks_chest_and_peeks(anchor: Vector3, threat: Vector3) -> bool:
	return bool(_evaluate_cover_point(anchor, threat)["ok"])


func _anchor_occupied(a: Vector3) -> bool:
	var my_id: int = trooper.get_instance_id()
	var stale_ids: Array = []
	var occupied: bool = false
	for tid_key in _reserved_anchors.keys():
		var tid: int = int(tid_key)
		if tid == my_id:
			continue
		var holder: Variant = instance_from_id(tid)
		if holder == null or not is_instance_valid(holder) or not (holder is Node):
			stale_ids.append(tid_key)
			continue
		var h_node: Node = holder as Node
		if _is_dead(h_node) or h_node.get("is_player_controlled") == true:
			stale_ids.append(tid_key)
			continue
		if not occupied and (_reserved_anchors[tid_key] as Vector3).distance_squared_to(a) < ANCHOR_OCCUPIED_RADIUS_SQ:
			occupied = true
	for sid in stale_ids:
		_reserved_anchors.erase(sid)
	if occupied:
		return true
	for t in _get_troopers():
		if t == trooper:
			continue
		if t.global_position.distance_squared_to(a) < ANCHOR_OCCUPIED_RADIUS_SQ:
			return true
	return false


func _max_shooters() -> int:
	return BattleDirectorScript.get_shooter_cap(int(GameConfig.difficulty))


func _has_living_suppressor_for(t: Node3D) -> bool:
	if t == null or not is_instance_valid(t):
		return false
	var map: Dictionary = _squad_roles.get(t.get_instance_id(), {})
	for tid_key in map.keys():
		if int(map[tid_key]) != SquadRole.SUPPRESSOR:
			continue
		var holder: Variant = instance_from_id(int(tid_key))
		if holder != null and is_instance_valid(holder) and holder is Node:
			var h_node: Node = holder as Node
			if not _is_dead(h_node) and h_node.get("is_player_controlled") != true:
				return true
	return false


## Leased shooter token allocator (2.2 s lease, priority slot for active SUPPRESSOR, zero hoarding).
func _has_attack_token() -> bool:
	if target == null or not is_instance_valid(target) or trooper == null:
		return false
	var stag_v: Variant = trooper.get("stagger_tier")
	if trooper.is_dead or trooper.stun_timer > 0.0 or trooper.is_force_grabbed or trooper.is_force_held or (stag_v != null and int(stag_v) > 0):
		_release_token()
		return false
	if trooper.has_method("ai_is_weapon_overheated") and bool(trooper.ai_is_weapon_overheated()):
		_release_token()
		return false
	var tkey: int = target.get_instance_id()
	var my_id: int = trooper.get_instance_id()
	var leases: Dictionary = _shooter_tokens.get(tkey, {})
	var stale_ids: Array[int] = []
	var has_active_suppressor: bool = false
	for tid_key in leases.keys():
		var tid: int = int(tid_key)
		var exp_t: float = float(leases[tid_key])
		if _clock >= exp_t:
			stale_ids.append(tid)
			continue
		var holder: Variant = instance_from_id(tid)
		if holder == null or not is_instance_valid(holder) or not (holder is Node):
			stale_ids.append(tid)
			continue
		var h_node: Node = holder as Node
		if _is_dead(h_node) or h_node.get("is_player_controlled") == true:
			stale_ids.append(tid)
			continue
		var h_stun: Variant = h_node.get("stun_timer")
		var h_stag: Variant = h_node.get("stagger_tier")
		if (h_stun != null and float(h_stun) > 0.0) or (h_stag != null and int(h_stag) > 0):
			stale_ids.append(tid)
			continue
		var hai := h_node.get_node_or_null("TrooperAI") as TrooperAI
		if hai == null or hai.target != target:
			stale_ids.append(tid)
			continue
		if hai.state == State.SEEK_COVER or hai.state == State.BOUND_COVER or hai.state == State.PANIC_RECOVER or hai.state == State.THROW_GRENADE or hai.state == State.PATROL or hai.state == State.ADVANCE or hai.state == State.DEAD:
			stale_ids.append(tid)
			continue
		if hai.state == State.IN_COVER and hai._cover_phase == "hide":
			stale_ids.append(tid)
			continue
		if hai.squad_role == SquadRole.SUPPRESSOR:
			has_active_suppressor = true
	for sid in stale_ids:
		leases.erase(sid)

	if leases.has(my_id):
		_shooter_tokens[tkey] = leases
		return true

	var cap: int = maxi(_max_shooters(), 1)
	var effective_cap: int = cap
	if squad_role != SquadRole.SUPPRESSOR and cap >= 2 and not has_active_suppressor and _has_living_suppressor_for(target):
		effective_cap = cap - 1

	if leases.size() < effective_cap:
		leases[my_id] = _clock + SHOOTER_TOKEN_LEASE_SEC
		_shooter_tokens[tkey] = leases
		return true

	_shooter_tokens[tkey] = leases
	return false


func _release_token() -> void:
	if trooper == null:
		return
	var my_id: int = trooper.get_instance_id()
	for k in _shooter_tokens.keys():
		var leases: Dictionary = _shooter_tokens[k]
		leases.erase(my_id)


# -----------------------------------------------------------------------------
# Concurrent Bound & Grenadier Budgets
# -----------------------------------------------------------------------------

func _prune_bound_slots(tkey: int) -> Dictionary:
	var slots: Dictionary = _active_bounds.get(tkey, {})
	var stale: Array[int] = []
	for tid_key in slots.keys():
		var tid: int = int(tid_key)
		if _clock >= float(slots[tid_key]):
			stale.append(tid)
			continue
		var holder: Variant = instance_from_id(tid)
		if holder == null or not is_instance_valid(holder) or not (holder is Node):
			stale.append(tid)
			continue
		var h_node: Node = holder as Node
		if _is_dead(h_node) or h_node.get("is_player_controlled") == true:
			stale.append(tid)
			continue
		var hai := h_node.get_node_or_null("TrooperAI") as TrooperAI
		if hai == null or hai.state != State.BOUND_COVER:
			stale.append(tid)
	for sid in stale:
		slots.erase(sid)
	_active_bounds[tkey] = slots
	return slots


func _can_acquire_bound_slot(t: Node3D) -> bool:
	if t == null or not is_instance_valid(t) or trooper == null:
		return false
	var tkey: int = t.get_instance_id()
	var slots: Dictionary = _prune_bound_slots(tkey)
	var my_id: int = trooper.get_instance_id()
	if slots.has(my_id):
		return true
	var max_bounds: int = maxi(int(BattleDirectorScript.get_phase_params().get("max_concurrent_bounds", 2)), 1)
	return slots.size() < max_bounds


func _acquire_bound_slot(t: Node3D) -> void:
	if t == null or not is_instance_valid(t) or trooper == null:
		return
	var tkey: int = t.get_instance_id()
	var slots: Dictionary = _prune_bound_slots(tkey)
	slots[trooper.get_instance_id()] = _clock + 6.5
	_active_bounds[tkey] = slots


func _release_bound_slot() -> void:
	if trooper == null:
		return
	var my_id: int = trooper.get_instance_id()
	for k in _active_bounds.keys():
		var slots: Dictionary = _active_bounds[k]
		slots.erase(my_id)


func _prune_grenadier_slots(tkey: int) -> Dictionary:
	var slots: Dictionary = _active_grenadiers.get(tkey, {})
	var stale: Array[int] = []
	for tid_key in slots.keys():
		var tid: int = int(tid_key)
		if _clock >= float(slots[tid_key]):
			stale.append(tid)
			continue
		var holder: Variant = instance_from_id(tid)
		if holder == null or not is_instance_valid(holder) or not (holder is Node):
			stale.append(tid)
			continue
		var h_node: Node = holder as Node
		if _is_dead(h_node) or h_node.get("is_player_controlled") == true:
			stale.append(tid)
			continue
		var hai := h_node.get_node_or_null("TrooperAI") as TrooperAI
		if hai == null or hai.state != State.THROW_GRENADE:
			stale.append(tid)
	for sid in stale:
		slots.erase(sid)
	_active_grenadiers[tkey] = slots
	return slots


func _release_grenadier_slot() -> void:
	if trooper == null:
		return
	var my_id: int = trooper.get_instance_id()
	for k in _active_grenadiers.keys():
		var slots: Dictionary = _active_grenadiers[k]
		slots.erase(my_id)


func _can_start_grenade_throw(dist: float) -> bool:
	if squad_role != SquadRole.GRENADIER:
		return false
	if target == null or not is_instance_valid(target) or _is_dead(target):
		return false
	if _grenade_retry_t > 0.0 or not trooper.can_act():
		return false
	var cd_v: Variant = trooper.get("_grenade_cd")
	if cd_v != null and float(cd_v) > 0.0:
		return false
	if dist < GRENADE_RANGE_MIN or dist > GRENADE_RANGE_MAX:
		return false
	var tkey: int = target.get_instance_id()
	if _clock < float(_squad_grenade_cd.get(tkey, -1000.0)):
		return false
	var params: Dictionary = BattleDirectorScript.get_phase_params()
	var max_conc: int = maxi(int(params.get("max_concurrent_grenades", 1)), 1)
	var active_slots: Dictionary = _prune_grenadier_slots(tkey)
	if active_slots.size() >= max_conc:
		return false
	# Never stack a second Thermal Detonator while a friendly detonator is already live near the target.
	var tree: SceneTree = get_tree()
	if tree != null:
		var live_friendly_dets: int = 0
		for dn: Variant in tree.get_nodes_in_group("thermal_detonators"):
			if is_instance_valid(dn) and dn is Node3D and str(dn.get("team")) == "trooper":
				if (dn as Node3D).global_position.distance_to(target.global_position) <= 16.0:
					live_friendly_dets += 1
		if live_friendly_dets >= max_conc:
			return false
	# Flush triggers: blocking Jedi, holding/stationary position, high ground, or dug-in behind cover.
	var def_v: Variant = target.get("is_defending")
	var j_defending: bool = def_v is bool and bool(def_v)
	var j_vel: Vector3 = (target as CharacterBody3D).velocity if target is CharacterBody3D else Vector3.ZERO
	var j_holding: bool = Vector2(j_vel.x, j_vel.z).length() < 1.8 and _target_station_t >= 1.0
	var j_high_ground: bool = (target.global_position.y - trooper.global_position.y) > 1.2
	var j_behind_cover: bool = (not target_visible or not _has_clear_muzzle_shot(target)) and (_clock - last_seen_time) <= 3.5 and _no_los_t >= 1.0
	if not (j_defending or j_holding or j_high_ground or j_behind_cover):
		return false
	# Overhead arc clearance check so Grenadiers never bounce grenades off low lintels onto themselves.
	var w: World3D = trooper.get_world_3d()
	if w != null and w.direct_space_state != null:
		var origin: Vector3 = trooper.global_position + Vector3.UP * 1.65
		var q_up := PhysicsRayQueryParameters3D.create(origin, origin + Vector3.UP * 1.55, 1, [trooper.get_rid()])
		if not w.direct_space_state.intersect_ray(q_up).is_empty():
			return false
	return true


func _compute_grenade_lead_pos(t: Node3D) -> Vector3:
	if t == null or not is_instance_valid(t):
		return last_known_pos
	if not target_visible:
		return last_known_pos
	var pos: Vector3 = t.global_position
	var vel: Vector3 = (t as CharacterBody3D).velocity if t is CharacterBody3D else Vector3.ZERO
	var d: float = trooper.global_position.distance_to(pos)
	var lead_t: float = clampf(d / 16.0, 0.2, 0.75) * 0.55
	return pos + Vector3(vel.x, 0.0, vel.z) * lead_t


func _enter_throw_grenade() -> void:
	if target == null or not is_instance_valid(target):
		return
	var tkey: int = target.get_instance_id()
	var slots: Dictionary = _prune_grenadier_slots(tkey)
	slots[trooper.get_instance_id()] = _clock + 2.2
	_active_grenadiers[tkey] = slots
	_grenade_windup_t = GRENADE_WINDUP_SEC
	_grenade_thrown = false
	_grenade_target_pos = _compute_grenade_lead_pos(target)
	_maybe_trigger_squad_signal("grenade_out", true)
	_try_play_comm("clone_comm_grenade", 1, -6.5, 0.05)
	AudioManager.play_3d("grenade_pin_pull", trooper.global_position + Vector3.UP * 1.4, -7.0, 0.05)
	_set_state(State.THROW_GRENADE)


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
	if trooper != null:
		_try_play_comm("clone_comm_breach", 2, -7.0, 0.05)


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
		State.BOUND_COVER:
			_act_bound_cover(delta)
		State.IN_COVER:
			_act_in_cover(delta)
		State.THROW_GRENADE:
			_act_throw_grenade(delta)
		State.PANIC_RECOVER:
			_act_panic_recover(delta)
		State.ENGAGE:
			_act_engage(delta)
		State.EVADE:
			_act_evade(delta)
		State.MELEE:
			_act_melee(delta)
		State.REGROUP:
			_act_regroup(delta)


func _act_advance(_delta: float) -> void:
	var phase_params: Dictionary = BattleDirectorScript.get_phase_params()
	var spd_scale: float = clampf(float(phase_params.get("speed_scale", 0.72)), 0.52, 0.84)
	var dist_to_goal: float = trooper.global_position.distance_to(_advance_goal)
	# Never blindly march straight onto last_known_pos inside 9.0 m into lightsaber reach: take overwatch cover!
	if dist_to_goal <= 9.0:
		if _cover_retry_t <= 0.0 and _pick_cover(_advance_goal):
			_cover_from_advance = true
			_set_state(State.SEEK_COVER)
			return
		if dist_to_goal <= 5.5 and not target_visible:
			target = null
			_set_state(State.PATROL)
			return
	# Tactical cover-to-cover bounding during ADVANCE toward known threat sectors.
	if _bound_t <= 0.0 and _cover_retry_t <= 0.0 and dist_to_goal > 10.5 and dist_to_goal < 32.0:
		_bound_t = float(phase_params.get("cover_bound_interval", 3.4)) + _rng.randf_range(0.0, 1.2)
		if _pick_cover(_advance_goal):
			_cover_from_advance = true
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
	var callout_radius: float = float(BattleDirectorScript.get_phase_params().get("callout_radius", CALLOUT_RANGE))
	# Multi-sector contact patrol: no live Jedi wallhack.
	var sector_contact: Dictionary = BattleDirectorScript.query_nearest_contact(trooper.global_position, callout_radius * 1.35, CALLOUT_TTL * 2.0)
	if not sector_contact.is_empty():
		var sc_pos_v: Variant = sector_contact.get("pos", base)
		if sc_pos_v is Vector3:
			base = (sc_pos_v as Vector3) + Vector3(_rng.randf_range(-7.0, 7.0), 0.0, _rng.randf_range(-7.0, 7.0))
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


func _try_slide_into_cover(to_goal_flat: Vector3, dist_h: float, dy: float) -> void:
	if _bound_slide_used or trooper.is_sliding or dist_h > 2.3 or dist_h < 0.85 or dy >= 0.8:
		return
	var slide_dir: Vector3 = to_goal_flat.normalized() if to_goal_flat.length_squared() > 0.01 else Vector3.ZERO
	if slide_dir == Vector3.ZERO:
		return
	if trooper.has_method("ai_slide"):
		if bool(trooper.call("ai_slide", slide_dir)):
			_bound_slide_used = true
	elif trooper.has_method("start_slide"):
		if bool(trooper.call("start_slide", slide_dir)):
			_bound_slide_used = true


func _act_seek_cover(delta: float) -> void:
	_cover_travel_t += delta
	var to_goal_flat: Vector3 = _cover_goal - trooper.global_position
	var dy: float = absf(to_goal_flat.y)
	to_goal_flat.y = 0.0
	var dist_h: float = to_goal_flat.length()
	var threat_dir: Vector3 = Vector3.ZERO
	if target != null and is_instance_valid(target):
		threat_dir = _flat(target.global_position - trooper.global_position)
	var wall_dir: Vector3 = _cover_wall_dir if _cover_wall_dir.length_squared() > 0.01 else threat_dir

	# Clear ADS during cover travel so clones move at full tactical speed; face wall on final approach.
	if dist_h <= 2.4 and wall_dir != Vector3.ZERO:
		_aim_at_point(trooper.global_position + Vector3.UP * 1.2 + wall_dir * 3.0, false)
	elif target != null and is_instance_valid(target):
		_aim_at_point(_aim_point(target), false)
	else:
		_aim_at_point(_cover_goal + Vector3.UP * 1.2, false)

	var phase_params: Dictionary = BattleDirectorScript.get_phase_params()
	var bound_sprint: bool = bool(phase_params.get("bound_sprint", false))
	var urgent_cover: bool = _under_fire_t > 0.0 or (bound_sprint and dist_h > 3.2 and target != null)

	if urgent_cover and _under_fire_t > 0.0:
		_try_slide_into_cover(to_goal_flat, dist_h, dy)

	var arrived: bool = (dist_h <= 1.25 and dy < 1.35) and (not trooper.is_sliding or dist_h <= 0.65)
	if not arrived:
		arrived = _move_to(_cover_goal, urgent_cover, 1.25, 0.92 if urgent_cover else 0.74) and (not trooper.is_sliding or dist_h <= 0.65)
		# Opportunistic early snap when right next to the destination wall.
		if not arrived and not trooper.is_sliding and dist_h <= 2.0 and dy < 1.2:
			var early: Dictionary = trooper.cover_system.probe_cover(trooper, wall_dir)
			if str(early.get("type", "none")) != "none" and (threat_dir == Vector3.ZERO or (-(early["normal"] as Vector3)).dot(threat_dir) > 0.2):
				arrived = true

	if arrived or _cover_travel_t > 6.0:
		var locked: bool = false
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
			if _cover_from_advance and target == null:
				_overwatch_bound_t = _rng.randf_range(1.2, 2.0)
			_cover_from_advance = false
			AudioManager.play_3d("cover_snap_armor", trooper.global_position + Vector3.UP * 0.9, -9.0, 0.06)
			_set_state(State.IN_COVER)
		else:
			if _bound_slide_used:
				trooper.ai_set_crouch(false)
			_cover_from_advance = false
			_cover_retry_t = 1.4
			_set_state(State.ENGAGE if target != null else State.ADVANCE)


## Hunched Division 2 cover-to-cover column sprint + tactical slide-into-cover entry.
func _act_bound_cover(delta: float) -> void:
	_cover_travel_t += delta
	var to_goal_flat: Vector3 = _cover_goal - trooper.global_position
	var dy: float = absf(to_goal_flat.y)
	to_goal_flat.y = 0.0
	var dist_h: float = to_goal_flat.length()
	var threat_dir: Vector3 = Vector3.ZERO
	if target != null and is_instance_valid(target):
		threat_dir = _flat(target.global_position - trooper.global_position)
	var wall_dir: Vector3 = _cover_wall_dir if _cover_wall_dir.length_squared() > 0.01 else threat_dir

	# Never ADS while bounding cover-to-cover so SPRINT_SPEED engages cleanly.
	if dist_h <= 2.4 and wall_dir != Vector3.ZERO:
		_aim_at_point(trooper.global_position + Vector3.UP * 1.2 + wall_dir * 3.0, false)
	else:
		_aim_at_point(_cover_goal + Vector3.UP * 1.2, false)

	var phase_params: Dictionary = BattleDirectorScript.get_phase_params()
	var sprint_bound: bool = bool(phase_params.get("bound_sprint", true)) or _bound_is_panic or _under_fire_t > 0.0
	var bound_speed_scale: float = 0.98 if _bound_is_panic else (0.94 if sprint_bound else 0.78)

	# Tactical crouch-slide into final 2.3 m of destination cover!
	if sprint_bound or _under_fire_t > 0.0 or _bound_is_panic:
		_try_slide_into_cover(to_goal_flat, dist_h, dy)

	var arrived: bool = (dist_h <= 1.25 and dy < 1.35) and (not trooper.is_sliding or dist_h <= 0.65)
	if not arrived:
		arrived = _move_to(_cover_goal, sprint_bound, 1.25, bound_speed_scale) and (not trooper.is_sliding or dist_h <= 0.65)
		if not arrived and not trooper.is_sliding and dist_h <= 2.0 and dy < 1.2:
			var early: Dictionary = trooper.cover_system.probe_cover(trooper, wall_dir)
			if str(early.get("type", "none")) != "none" and (threat_dir == Vector3.ZERO or (-(early["normal"] as Vector3)).dot(threat_dir) > 0.2):
				arrived = true

	if arrived or _cover_travel_t > 5.5:
		var locked: bool = false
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
			AudioManager.play_3d("cover_snap_armor", trooper.global_position + Vector3.UP * 0.9, -8.5, 0.06)
			_set_state(State.IN_COVER)
		else:
			if _bound_slide_used:
				trooper.ai_set_crouch(false)
			_cover_retry_t = 0.6
			_set_state(State.ENGAGE if target != null else State.ADVANCE)


## Telegraphed 0.65 s Grenadier Thermal Detonator throw state.
func _act_throw_grenade(delta: float) -> void:
	if target == null or not is_instance_valid(target) or _is_dead(target):
		trooper.ai_set_windup(false)
		_set_state(State.IN_COVER if trooper.is_in_cover() else State.PATROL)
		return
	if target_visible:
		_grenade_target_pos = _compute_grenade_lead_pos(target)
	_aim_at_point(_grenade_target_pos + Vector3.UP * 0.5, true)
	if not _grenade_thrown:
		_grenade_windup_t -= delta
		var prog: float = 1.0 - clampf(_grenade_windup_t / GRENADE_WINDUP_SEC, 0.0, 1.0)
		trooper.ai_set_windup(true, prog)
		if _grenade_windup_t <= 0.0:
			_grenade_thrown = true
			trooper.ai_set_windup(false)
			var thrown_ok: bool = false
			if trooper.has_method("ai_throw_grenade_at"):
				thrown_ok = bool(trooper.call("ai_throw_grenade_at", _grenade_target_pos))
			elif trooper.has_method("throw_thermal_detonator"):
				var to_g: Vector3 = _grenade_target_pos - trooper.get_aim_origin()
				var flat_d: float = Vector2(to_g.x, to_g.z).length()
				var pitch_lift: float = clampf(flat_d * 0.022 + (to_g.y / maxf(flat_d, 1.0)), 0.08, 0.55)
				var throw_dir: Vector3 = (_flat(to_g) + Vector3.UP * pitch_lift).normalized()
				var det: Variant = trooper.call("throw_thermal_detonator", throw_dir)
				thrown_ok = det != null
			if thrown_ok:
				var g_cd: float = float(BattleDirectorScript.get_phase_params().get("grenade_cooldown", 9.5))
				_squad_grenade_cd[target.get_instance_id()] = _clock + g_cd
				_grenade_retry_t = 3.0
				BattleDirectorScript.report_event("grenade_flush", _grenade_target_pos)
			else:
				_grenade_retry_t = 2.0
			_set_state(State.IN_COVER if trooper.is_in_cover() else State.ENGAGE)


## 0.55 s exposed panic stumble -> urgent sprint straight to safe static fallback cover.
func _act_panic_recover(delta: float) -> void:
	trooper.ai_clear_aim()
	trooper.ai_set_windup(false)
	if _panic_stumble_t > 0.0:
		_panic_stumble_t = maxf(_panic_stumble_t - delta, 0.0)
		_steer(_panic_away_dir, false, 0.65)
		return
	# Phase B: Immediately sprint to a safe non-ripped World-wall cover anchor!
	if _panic_fallback_t <= 0.0:
		_cover_retry_t = 0.0
		var threat_ref: Vector3 = target.global_position if (target != null and is_instance_valid(target)) else _panic_threat_pos
		if _pick_cover(threat_ref, true):
			_bound_is_panic = true
			_bound_slide_used = false
			_set_state(State.BOUND_COVER)
			return
		# No cover anchor within 18 m: urgent lateral sprint out of the Jedi's forward cone!
		_panic_fallback_t = 1.35
	_panic_fallback_t -= delta
	var evade_dir: Vector3 = _panic_away_dir
	if target != null and is_instance_valid(target):
		var to_me: Vector3 = _flat(trooper.global_position - target.global_position)
		if to_me != Vector3.ZERO:
			var lat: Vector3 = Vector3.UP.cross(to_me).normalized() * _flank_side_sign
			evade_dir = (to_me * 0.72 + lat * 0.68).normalized()
	_steer(evade_dir, true, 0.96)
	if _panic_fallback_t <= 0.0 or (target != null and is_instance_valid(target) and trooper.global_position.distance_to(target.global_position) >= 13.0):
		_panic_fallback_t = 0.0
		_set_state(State.ENGAGE if target != null else State.PATROL)


func _roll_burst_size(split_active: bool) -> int:
	if split_active:
		return 2
	if squad_role == SquadRole.SUPPRESSOR:
		var phase_params: Dictionary = BattleDirectorScript.get_phase_params()
		var mult: float = clampf(float(phase_params.get("suppress_burst_mult", 1.45)), 0.85, 2.0)
		var lo: int = clampi(int(roundf(5.0 * mult)), 7, 9)
		var hi: int = clampi(int(roundf(6.5 * mult)), 8, 10)
		return _rng.randi_range(mini(lo, hi), maxi(lo, hi))
	return _rng.randi_range(3, 5)


func _target_is_defending_or_high_force(t: Node3D) -> bool:
	if t == null or not is_instance_valid(t):
		return false
	var def_v: Variant = t.get("is_defending")
	if def_v is bool and bool(def_v):
		return true
	var fs: Variant = t.get("force")
	if fs != null and is_instance_valid(fs):
		var fe_v: Variant = fs.get("force_energy")
		if fe_v != null and float(fe_v) > 15.0:
			return true
	return false


func _record_suppression_window(t: Node3D) -> void:
	if t == null or not is_instance_valid(t):
		return
	var tkey: int = t.get_instance_id()
	_suppression_windows[tkey] = _clock + SUPPRESSION_WINDOW_SEC
	if t.has_method("apply_suppression"):
		t.call("apply_suppression", 12.0, trooper.global_position)


func _maybe_command_nearby_flanker(t: Node3D) -> void:
	if t == null or not is_instance_valid(t) or squad_role != SquadRole.SUPPRESSOR:
		return
	if _suppress_signal_cd > 0.0:
		return
	_suppress_signal_cd = 3.2
	var my_pos: Vector3 = trooper.global_position
	var ordered_flanker: TrooperAI = null
	var best_d2: float = SQUAD_SIGNAL_ALLY_RADIUS * SQUAD_SIGNAL_ALLY_RADIUS
	for ally in _get_troopers():
		if ally == trooper:
			continue
		var d2: float = my_pos.distance_squared_to(ally.global_position)
		if d2 > best_d2:
			continue
		var a_ai := ally.get_node_or_null("TrooperAI") as TrooperAI
		if a_ai != null and a_ai.squad_role == SquadRole.FLANKER and a_ai.state == State.IN_COVER and a_ai.target == t:
			best_d2 = d2
			ordered_flanker = a_ai
	if ordered_flanker != null:
		ordered_flanker.receive_flank_order(t)
		_maybe_trigger_squad_signal("flank_right" if ordered_flanker._flank_side_sign > 0.0 else "flank_left")
	else:
		_maybe_trigger_squad_signal("suppress")


func _act_in_cover(delta: float) -> void:
	if not is_instance_valid(target):
		target = null
		target_visible = false
	# Frame-1 proactive cover-ripped detection when a Jedi Force-grabs/shatters/launches PhysicsProp cover!
	if trooper.is_in_cover() and trooper.cover_system != null:
		var col: Variant = trooper.cover_system.cover_collider
		if typeof(col) != TYPE_NIL:
			var ripped: bool = not is_instance_valid(col)
			if not ripped and col is PhysicsProp:
				var pcol: PhysicsProp = col as PhysicsProp
				ripped = pcol.is_force_grabbed or pcol.is_shattered or pcol.is_exploded or pcol.linear_velocity.length() > 3.0
			if ripped:
				trooper.cover_system.exit_cover("cover_ripped")
				return
	if not trooper.is_in_cover():
		_cover_retry_t = 0.0
		_set_state(State.ENGAGE if target != null else State.PATROL)
		return
	var aim_pt: Vector3 = _aim_point(target) if target != null and is_instance_valid(target) else last_known_pos + Vector3.UP * 1.2
	var is_suppressor: bool = (squad_role == SquadRole.SUPPRESSOR)
	_cover_phase_t -= delta
	match _cover_phase:
		"hide":
			trooper.ai_set_windup(false)
			_aim_at_point(aim_pt, false)
			if _cover_shimmy_t > 0.0 and trooper.cover_system != null:
				trooper.ai_set_move(trooper.cover_system.cover_tangent * _cover_shimmy_dir * 0.85, false)
				_want_move = true
			_cover_wait_t += delta
			if _cover_phase_t <= 0.0 and _cover_shimmy_t <= 0.0 and (target_visible or (target != null and _clock - last_seen_time < 3.5)):
				if _force_rescue_active or _has_attack_token():
					_cover_phase = "peek"
					_aim_windup_total = _rng.randf_range(0.32, 0.44)
					_cover_phase_t = _aim_windup_total
					_cover_wait_t = 0.0
				else:
					_cover_phase_t = 0.25
		"peek":
			var peek_prog: float = 1.0 - clampf(_cover_phase_t / maxf(_aim_windup_total, 0.1), 0.0, 1.0)
			trooper.ai_set_windup(true, peek_prog)
			_aim_at_point(aim_pt, true)
			if _cover_phase_t <= 0.0 and trooper.cover_system.peek_blend >= 0.55:
				# High-cover pillar LOS shimmy: slide toward the nearer pillar edge if peek is still obstructed!
				if target != null and is_instance_valid(target) and trooper.cover_system.cover_type == "high" and not _has_clear_muzzle_shot(target):
					_cover_failed_peeks += 1
					trooper.ai_set_windup(false)
					_release_token()
					if _cover_failed_peeks >= 2:
						_cover_failed_peeks = 0
						_blown_cover_pos = trooper.global_position
						_blown_cover_expire = _clock + 3.0
						trooper.ai_exit_cover()
						_cover_retry_t = 0.35
						if _pick_cover():
							_set_state(State.SEEK_COVER)
						else:
							_set_state(State.ENGAGE)
						return
					var l_d: float = trooper.cover_system.left_edge_distance
					var r_d: float = trooper.cover_system.right_edge_distance
					if l_d < INF or r_d < INF:
						_cover_shimmy_dir = -1.0 if l_d <= r_d else 1.0
					else:
						var to_aim_p: Vector3 = _flat(aim_pt - trooper.global_position)
						_cover_shimmy_dir = 1.0 if to_aim_p.dot(trooper.cover_system.cover_tangent) >= 0.0 else -1.0
					_cover_shimmy_t = 0.55
					_cover_phase = "hide"
					_cover_phase_t = 0.58
					return
				trooper.ai_set_windup(false)
				_aim_windup_ready = true
				_cover_failed_peeks = 0
				_cover_phase = "burst"
				var split_now: bool = is_split_timing_active()
				_burst_left = _roll_burst_size(split_now)
				_cover_phase_t = 2.8 if (is_suppressor and not split_now) else 1.9
				_no_los_t = 0.0
				if is_suppressor and target != null and is_instance_valid(target):
					_record_suppression_window(target)
					_maybe_command_nearby_flanker(target)
			elif (_cover_phase_t <= -0.18 and trooper.cover_system.cover_type == "high" and trooper.cover_system.peek_blend < 0.55) or _cover_phase_t <= -0.6:
				# High-cover mid-wall or obstructed peek: shimmy toward nearer edge (or along cover tangent toward target),
				# and exit/repick cover after 2 failed peeks so AI never loops hide/peek forever.
				trooper.ai_set_windup(false)
				_release_token()
				_cover_failed_peeks += 1
				if _cover_failed_peeks >= 2:
					_cover_failed_peeks = 0
					_blown_cover_pos = trooper.global_position
					_blown_cover_expire = _clock + 3.0
					trooper.ai_exit_cover()
					_cover_retry_t = 0.35
					if target != null and is_instance_valid(target) and _pick_cover():
						_set_state(State.SEEK_COVER)
					else:
						_set_state(State.ENGAGE if target != null else State.PATROL)
					return
				if trooper.cover_system.cover_type == "high":
					var l_d2: float = trooper.cover_system.left_edge_distance
					var r_d2: float = trooper.cover_system.right_edge_distance
					var shimmy_dir: float = 0.0
					if l_d2 < INF or r_d2 < INF:
						shimmy_dir = -1.0 if l_d2 <= r_d2 else 1.0
					else:
						var to_aim: Vector3 = _flat(aim_pt - trooper.global_position)
						shimmy_dir = 1.0 if to_aim.dot(trooper.cover_system.cover_tangent) >= 0.0 else -1.0
					_cover_shimmy_dir = shimmy_dir
					_cover_shimmy_t = 0.72
					_cover_phase = "hide"
					_cover_phase_t = 0.76
					return
				_cover_phase = "hide"
				_cover_phase_t = _rng.randf_range(0.65, 1.15)
		"burst":
			trooper.ai_set_windup(false)
			_aim_at_point(aim_pt, true)
			_manage_ai_sidearm()
			var split_active: bool = is_split_timing_active()
			var suppressor_hot: bool = (
				is_suppressor
				and trooper.get_active_weapon() == TrooperController.WEAPON_RIFLE
				and trooper.has_method("ai_get_weapon_heat")
				and float(trooper.ai_get_weapon_heat(TrooperController.WEAPON_RIFLE)) >= SUPPRESSOR_HEAT_STOP
			)
			if not suppressor_hot and (not split_active or _split_shot_delay <= 0.0):
				if target_visible and target != null and is_instance_valid(target):
					if _has_clear_muzzle_shot(target) and trooper.ai_try_fire():
						_on_ai_shot_fired()
						_burst_left -= 1
						if is_suppressor:
							_record_suppression_window(target)
						if split_active and _burst_left > 0:
							_split_shot_delay = _rng.randf_range(0.10, 0.24)
				elif is_suppressor and _clock - last_seen_time <= SUPPRESSOR_CORNER_SUPPRESS_SEC and _no_los_t <= SUPPRESSOR_CORNER_SUPPRESS_SEC:
					# Corner-suppression pinning rounds at last_known_pos for 2.2 s after LOS breaks.
					var corner_pt: Vector3 = last_known_pos + Vector3.UP * 1.15
					_aim_at_point(corner_pt, true)
					if _has_clear_muzzle_point(corner_pt) and trooper.ai_try_fire():
						_on_ai_shot_fired()
						_burst_left -= 1
						if target != null and is_instance_valid(target):
							_record_suppression_window(target)
						if split_active and _burst_left > 0:
							_split_shot_delay = _rng.randf_range(0.10, 0.24)
			var max_no_los: float = SUPPRESSOR_CORNER_SUPPRESS_SEC if is_suppressor else 0.55
			if suppressor_hot or _burst_left <= 0 or _cover_phase_t <= 0.0 or _no_los_t > max_no_los:
				_cover_phase = "hide"
				_release_token()
				if is_suppressor and not split_active and _target_is_defending_or_high_force(target):
					_cover_phase_t = _rng.randf_range(0.35, 0.65)
				elif split_active:
					_cover_phase_t = _rng.randf_range(0.45, 1.05)
				else:
					_cover_phase_t = _rng.randf_range(0.75, 1.45)


func _act_engage(delta: float) -> void:
	if target == null or not is_instance_valid(target):
		_set_state(State.PATROL)
		return
	var my_pos: Vector3 = trooper.global_position
	var to_t: Vector3 = target.global_position - my_pos
	to_t.y = 0.0
	var d: float = to_t.length()
	var dir: Vector3 = to_t / d if d > 0.01 else Vector3.FORWARD
	# If Jedi pushed inside ENGAGE_MIN, immediately check for rearward cover before falling back!
	if d < ENGAGE_MIN and _cover_retry_t <= 0.0 and _pick_cover():
		_cover_from_advance = false
		_set_state(State.SEEK_COVER)
		return
	_strafe_t -= delta
	if _strafe_t <= 0.0:
		_strafe_t = _rng.randf_range(2.0, 3.6)
		var roll_move: float = _rng.randf()
		if roll_move < 0.35:
			_strafe_sign = 0.0 # Hold firing stance for disciplined bursts.
		elif _strafe_sign == 0.0 or roll_move < 0.78:
			_strafe_sign = 1.0 if _rng.randf() < 0.5 else -1.0
	var side: Vector3 = Vector3.UP.cross(dir).normalized() * _strafe_sign
	# Squad-coordinated crossfire: FLANKERs swing 100-145 deg around the Jedi's frontal deflect cone!
	var flank_dist: float = 14.5 if squad_role == SquadRole.FLANKER else 15.5
	var slot_goal: Vector3
	if squad_role == SquadRole.FLANKER:
		var j_fwd: Vector3 = target.call("get_facing_direction") if target.has_method("get_facing_direction") else _flat(-target.global_transform.basis.z)
		if j_fwd.length_squared() < 0.001:
			j_fwd = -dir
		var flank_angle: float = deg_to_rad(122.0) * _flank_side_sign
		var flank_vec: Vector3 = j_fwd.normalized().rotated(Vector3.UP, flank_angle)
		slot_goal = target.global_position + flank_vec * flank_dist
	else:
		var slot_offset: float = (float(_squad_slot_idx % MAX_ADVANCERS) - float(MAX_ADVANCERS - 1) * 0.5) * deg_to_rad(35.0)
		var slot_dir: Vector3 = (-dir).rotated(Vector3.UP, slot_offset)
		slot_goal = target.global_position + slot_dir * flank_dist
	if _nav_ready():
		if _engage_nav_cd <= 0.0 or _cached_slot_goal.distance_squared_to(slot_goal) > 9.0:
			_cached_slot_goal = NavigationServer3D.map_get_closest_point(agent.get_navigation_map(), slot_goal)
			_engage_nav_cd = 0.30 + _rng.randf_range(0.0, 0.08)
		slot_goal = _cached_slot_goal
	var move: Vector3 = side * 0.45
	var repositioning: bool = false
	if squad_role == SquadRole.FLANKER and _is_inside_jedi_front_cone(target) and my_pos.distance_to(slot_goal) > 2.6:
		_try_play_comm("clone_comm_flank", 1, -7.5, 0.05)
		var to_flank: Vector3 = _flat(slot_goal - my_pos)
		if d < ENGAGE_MIN:
			move = (-dir * 0.55 + to_flank * 0.75).normalized()
			repositioning = true
		else:
			move = to_flank
	elif d > ENGAGE_MAX:
		move = _flat(slot_goal - my_pos)
	elif d < ENGAGE_MIN:
		move = (-dir * 0.78 + side * 0.35).normalized()
		repositioning = true
	elif _nav_ready() and _strafe_sign != 0.0:
		var cand: Vector3 = my_pos + move * 1.8
		var snapped: Vector3 = NavigationServer3D.map_get_closest_point(agent.get_navigation_map(), cand)
		if snapped.distance_squared_to(cand) > 0.6:
			_strafe_sign = -_strafe_sign
			move = -side * 0.45
	if repositioning:
		# Un-aimed brisk tactical reposition (eliminates 0.48 m/s ADS-backpedal freeze!).
		_aim_at_point(_aim_point(target), false)
		trooper.ai_set_windup(false)
		if move.length_squared() > 0.001:
			_steer(move.normalized(), false, 0.86)
		return
	if move.length_squared() > 0.001:
		var combat_scale: float = 0.22 if _aim_windup_t > 0.0 else (0.64 if squad_role == SquadRole.FLANKER else 0.54)
		_steer(move.normalized(), false, combat_scale)
	_aim_at_point(_aim_point(target), true)
	_fire_bursts(delta)


func _act_evade(_delta: float) -> void:
	if target == null or not is_instance_valid(target):
		_set_state(State.PATROL)
		return
	var to_t: Vector3 = target.global_position - trooper.global_position
	to_t.y = 0.0
	var d: float = to_t.length()
	var dir: Vector3 = to_t / d if d > 0.01 else Vector3.FORWARD
	if trooper.is_in_cover():
		trooper.ai_exit_cover()
	# Rare, heavy armored combat dive only when a Jedi closes to blade reach.
	if _roll_cd <= 0.0 and d <= 2.9:
		if _rng.randf() < 0.38:
			var side: Vector3 = Vector3.UP.cross(dir).normalized() * (1.0 if _rng.randf() < 0.5 else -1.0)
			var roll_dir: Vector3 = (side * 0.85 - dir * 0.55).normalized()
			if trooper.ai_roll(roll_dir):
				_roll_cd = ROLL_COOLDOWN + _rng.randf_range(0.0, 1.5)
		else:
			_roll_cd = 1.6
	# Turn OFF _ai_aiming during evade so troopers execute a brisk break-contact sprint (~3.7 m/s) instead of a 0.48 m/s ADS crawl!
	var retreat_dir: Vector3 = (-dir + Vector3.UP.cross(dir) * _flank_side_sign * 0.35).normalized()
	_aim_at_point(trooper.global_position + Vector3.UP * 1.2 + retreat_dir * 8.0, false)
	trooper.ai_set_windup(false)
	var break_sprint: bool = d < EVADE_BREAK_CONTACT_RANGE or _under_fire_t > 0.0
	_steer(retreat_dir, break_sprint, 0.92 if break_sprint else 0.84)
	if d >= EVADE_EXIT_RANGE:
		if _cover_retry_t <= 0.0 and _pick_cover():
			_cover_from_advance = false
			_set_state(State.SEEK_COVER)
		else:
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
	# Turn OFF _ai_aiming during regroup so isolated troopers sprint briskly to nearest 501st cluster!
	trooper.ai_set_windup(false)
	_aim_at_point(_regroup_goal + Vector3.UP * 1.2, false)
	var arrived: bool = _move_to(_regroup_goal, true, 3.8, 0.92)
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
			var diff: float = clampf(float(GameConfig.difficulty) / 2.0, 0.0, 1.0)
			_aim_windup_total = lerpf(AIM_WINDUP_EASY_SEC, AIM_WINDUP_HARD_SEC, diff) + _rng.randf_range(-0.04, 0.06)
			_aim_windup_t = _aim_windup_total
		_aim_windup_t = maxf(0.0, _aim_windup_t - delta)
		var prog: float = 1.0 - clampf(_aim_windup_t / maxf(_aim_windup_total, 0.1), 0.0, 1.0)
		trooper.ai_set_windup(true, prog)
		if _aim_windup_t > 0.0:
			return
		_aim_windup_ready = true
		trooper.ai_set_windup(false)
	var split_active: bool = is_split_timing_active()
	var is_suppressor: bool = (squad_role == SquadRole.SUPPRESSOR)
	if is_suppressor and trooper.get_active_weapon() == TrooperController.WEAPON_RIFLE and trooper.has_method("ai_get_weapon_heat") and float(trooper.ai_get_weapon_heat(TrooperController.WEAPON_RIFLE)) >= SUPPRESSOR_HEAT_STOP:
		_burst_left = 0
		_aim_windup_ready = false
		_burst_cd = _rng.randf_range(0.45, 0.75)
		_release_token()
		return
	if _burst_left <= 0:
		_burst_left = _roll_burst_size(split_active)
		if is_suppressor:
			_record_suppression_window(target)
			_maybe_command_nearby_flanker(target)
	if split_active and _split_shot_delay > 0.0:
		return
	if not _has_clear_muzzle_shot(target):
		return
	if trooper.ai_try_fire():
		_on_ai_shot_fired()
		_burst_left -= 1
		if is_suppressor:
			_record_suppression_window(target)
		if split_active and _burst_left > 0:
			_split_shot_delay = _rng.randf_range(0.10, 0.24)
		elif _burst_left <= 0:
			_aim_windup_ready = false
			_release_token()
			if split_active:
				_burst_cd = _rng.randf_range(0.28, 0.92)
			elif is_suppressor and _target_is_defending_or_high_force(target):
				_burst_cd = _rng.randf_range(0.35, 0.65)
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
		_stuck_streak = 0
		_stuck_ref = trooper.global_position
		return
	_stuck_t += delta
	if _stuck_t < 1.05:
		return
	var moved := trooper.global_position.distance_to(_stuck_ref)
	_stuck_t = 0.0
	_stuck_ref = trooper.global_position
	if moved > 0.35:
		_stuck_streak = 0
		return
	_stuck_streak += 1
	_repath_t = 0.0
	var fwd := _flat(-trooper.global_transform.basis.z)
	if fwd == Vector3.ZERO:
		fwd = Vector3.FORWARD
	if _vault_cd <= 0.0:
		var info: Dictionary = trooper.climb_vault.probe(trooper, fwd)
		var ptype := str(info.get("type", "none"))
		var pheight := float(info.get("height", 0.0))
		if ptype == "vault" or (ptype == "climb" and pheight <= 1.45):
			if trooper.ai_vault_or_climb(fwd) != "none":
				_vault_cd = 3.5
				_stuck_streak = 0
				return
	# Pick a ray-verified clear detour direction (never sidestep blindly back into the same wall/shelf!)
	var space := trooper.get_world_3d().direct_space_state
	var from := trooper.global_position + Vector3.UP * 0.65
	var excl: Array[RID] = [trooper.get_rid()]
	var best_dir := Vector3.ZERO
	var pref_sign := 1.0 if (_stuck_streak % 2 == 1) else -1.0
	for deg_base in [65.0, 105.0, 145.0, 180.0]:
		for sgn in [pref_sign, -pref_sign]:
			var cand := fwd.rotated(Vector3.UP, deg_to_rad(deg_base * sgn)).normalized()
			var q := PhysicsRayQueryParameters3D.create(from, from + cand * 2.0, LOS_MASK, excl)
			if space.intersect_ray(q).is_empty():
				best_dir = cand
				break
		if best_dir != Vector3.ZERO:
			break
	if best_dir == Vector3.ZERO:
		var ang := _rng.randf_range(85.0, 155.0) * pref_sign
		best_dir = fwd.rotated(Vector3.UP, deg_to_rad(ang)).normalized()
	_sidestep_dir = best_dir
	_sidestep_t = 0.95
	_has_patrol_goal = false
	# If stuck twice trying to reach a cover/flank spot, drop the bad spot and re-engage cleanly!
	if _stuck_streak >= 2 and (state == State.SEEK_COVER or state == State.BOUND_COVER):
		_cover_retry_t = 2.5
		_release_bound_slot()
		_set_state(State.ENGAGE if (target != null and is_instance_valid(target)) else State.PATROL)
		_stuck_streak = 0


## Debug/HUD helper: current state name.
func get_state_name() -> String:
	return State.keys()[state]


func get_squad_role_name() -> String:
	return SquadRole.keys()[squad_role]


func get_flashlight_sweep_angle_deg() -> float:
	return _sweep_angle_deg
