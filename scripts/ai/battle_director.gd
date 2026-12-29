class_name BattleDirector
extends Node
## Server-authoritative dynamic combat pacing director for Order 66: Fall of the Temple.
##
## Cycles organically through three systemic combat intensity phases driven by live
## battlefield telemetry (gunfire, Force powers, visual contacts, kills, damage, ambushes):
##   - QUIET_HUNT     (~16-26 s): deliberate room-clearing sweeps, tighter callouts, quiet echoes,
##                                stealth Jedi retract blades and stalk dark sanctuaries.
##   - SKIRMISH       (~14-22 s): tactical cover-to-cover firefights, flanking bounds, pinning fire.
##   - HECTIC_ASSAULT (~15-24 s): full 501st legion surge, expanded callout radius, higher shooter
##                                cap, tight siege echoes, Jedi unleash full Force repertoire.
##
## Strictly systemic: never announces phase changes on the HUD.

enum Phase { QUIET_HUNT, SKIRMISH, HECTIC_ASSAULT }

signal phase_changed(new_phase: int, old_phase: int)

const QUIET_DURATION_MIN := 16.0
const QUIET_DURATION_MAX := 26.0
const SKIRMISH_DURATION_MIN := 14.0
const SKIRMISH_DURATION_MAX := 22.0
const ASSAULT_DURATION_MIN := 15.0
const ASSAULT_DURATION_MAX := 24.0

const INTENSITY_MAX := 100.0
const SKIRMISH_ENTER_INTENSITY := 18.0
const ASSAULT_ENTER_INTENSITY := 58.0
const ASSAULT_EXIT_INTENSITY := 42.0
const QUIET_RETURN_INTENSITY := 14.0

const _PHASE_NAMES := ["QUIET_HUNT", "SKIRMISH", "HECTIC_ASSAULT"]

## Pre-built phase parameter tables (zero per-frame heap allocations on queries).
static var _PHASE_PARAMS: Array[Dictionary] = [
	{
		"phase": Phase.QUIET_HUNT,
		"name": "QUIET_HUNT",
		"shooter_cap": 2,
		"shooter_cap_easy": 2,
		"shooter_cap_normal": 2,
		"shooter_cap_hard": 3,
		"callout_radius": 22.0,
		"speed_scale": 0.56,
		"echo_interval_min": 14.0,
		"echo_interval_max": 24.0,
		"force_cd_scale": 1.15,
		"stealth_bias": 1.0,
		"cover_bound_interval": 4.6,
		"bound_sprint": false,
		"max_concurrent_bounds": 1,
		"max_concurrent_grenades": 1,
		"grenade_cooldown": 14.0,
		"grenade_cd": 14.0,
		"suppress_burst_mult": 1.0,
		"suppressor_burst": [6, 8],
		"flanker_cap": 1,
		"regroup_threshold": 2,
	},
	{
		"phase": Phase.SKIRMISH,
		"name": "SKIRMISH",
		"shooter_cap": 4,
		"shooter_cap_easy": 3,
		"shooter_cap_normal": 4,
		"shooter_cap_hard": 5,
		"callout_radius": 32.0,
		"speed_scale": 0.72,
		"echo_interval_min": 8.0,
		"echo_interval_max": 14.0,
		"force_cd_scale": 1.0,
		"stealth_bias": 0.30,
		"cover_bound_interval": 3.4,
		"bound_sprint": true,
		"max_concurrent_bounds": 2,
		"max_concurrent_grenades": 1,
		"grenade_cooldown": 9.5,
		"grenade_cd": 9.5,
		"suppress_burst_mult": 1.45,
		"suppressor_burst": [7, 9],
		"flanker_cap": 2,
		"regroup_threshold": 2,
	},
	{
		"phase": Phase.HECTIC_ASSAULT,
		"name": "HECTIC_ASSAULT",
		"shooter_cap": 6,
		"shooter_cap_easy": 5,
		"shooter_cap_normal": 6,
		"shooter_cap_hard": 7,
		"callout_radius": 45.0,
		"speed_scale": 0.86,
		"echo_interval_min": 4.0,
		"echo_interval_max": 8.0,
		"force_cd_scale": 0.72,
		"stealth_bias": 0.0,
		"cover_bound_interval": 2.4,
		"bound_sprint": true,
		"max_concurrent_bounds": 3,
		"max_concurrent_grenades": 1,
		"grenade_cooldown": 7.0,
		"grenade_cd": 7.0,
		"suppress_burst_mult": 1.85,
		"suppressor_burst": [8, 10],
		"flanker_cap": 3,
		"regroup_threshold": 3,
	},
]

const CONTACT_SECTOR_SIZE := 12.0
const CONTACT_MAX_ENTRIES := 32
const CONTACT_HARD_PRUNE_AGE := 24.0

static var _instance: BattleDirector = null
static var _phase: int = Phase.QUIET_HUNT
static var _intensity: float = 0.0
static var _clock: float = 0.0
static var _phase_elapsed: float = 0.0
static var _phase_target_duration: float = 20.0
static var _last_combat_time: float = -1000.0
static var _last_gunfire_report_time: float = -1000.0
static var _last_event_pos: Vector3 = Vector3.ZERO
static var _forced_timer: float = 0.0
static var _cooldown_recovery_timer: float = 0.0
static var _rng: RandomNumberGenerator = null
## Multi-sector contact board keyed by target_id -> {pos, time, last_seen_by, zone_pos, target_id}.
static var _sector_contacts: Dictionary = {}


func _ready() -> void:
	_instance = self
	_ensure_rng()
	reset()


func _exit_tree() -> void:
	if _instance == self:
		_instance = null


func _physics_process(delta: float) -> void:
	if not NetworkManager.is_authority():
		return
	if GameConfig.is_explore_mode() or not MatchManager.match_active:
		return
	tick_director(delta)


static func _ensure_rng() -> void:
	if _rng == null:
		_rng = RandomNumberGenerator.new()
		_rng.randomize()


## Resets the director cleanly to QUIET_HUNT at match start or teardown.
static func reset() -> void:
	_ensure_rng()
	_phase = Phase.QUIET_HUNT
	_intensity = 0.0
	_clock = 0.0
	_phase_elapsed = 0.0
	_phase_target_duration = _roll_duration(Phase.QUIET_HUNT)
	_last_combat_time = -1000.0
	_last_gunfire_report_time = -1000.0
	_last_event_pos = Vector3.ZERO
	_forced_timer = 0.0
	_cooldown_recovery_timer = 0.0
	clear_contacts()


# -----------------------------------------------------------------------------
# Multi-Sector Contact Board (replaces single global callout bottleneck)
# -----------------------------------------------------------------------------

static func _quantize_zone_pos(pos: Vector3) -> Vector3:
	return Vector3(
		floorf(pos.x / CONTACT_SECTOR_SIZE) * CONTACT_SECTOR_SIZE + CONTACT_SECTOR_SIZE * 0.5,
		roundf(pos.y / 4.0) * 4.0,
		floorf(pos.z / CONTACT_SECTOR_SIZE) * CONTACT_SECTOR_SIZE + CONTACT_SECTOR_SIZE * 0.5
	)


## Reports a visual or combat contact on `target` by `reporter` into the multi-sector contact board.
static func report_contact(target: Node3D, reporter: Node3D = null) -> void:
	if target == null or not is_instance_valid(target):
		return
	var dead_v: Variant = target.get("is_dead")
	if dead_v is bool and bool(dead_v):
		_sector_contacts.erase(target.get_instance_id())
		return
	var target_id: int = target.get_instance_id()
	var pos: Vector3 = target.global_position
	var reporter_id: int = reporter.get_instance_id() if (reporter != null and is_instance_valid(reporter)) else 0
	_sector_contacts[target_id] = {
		"pos": pos,
		"time": _clock,
		"last_seen_by": reporter_id,
		"zone_pos": _quantize_zone_pos(pos),
		"target_id": target_id,
	}
	_prune_contact_board_overflow()


## Reports an unattributed acoustic/noise contact at a world position (scoped to its sector).
static func report_pos_contact(pos: Vector3, reporter: Node3D = null) -> void:
	var zone_pos: Vector3 = _quantize_zone_pos(pos)
	var sx: int = int(floorf(pos.x / CONTACT_SECTOR_SIZE))
	var sy: int = int(roundf(pos.y / 4.0))
	var sz: int = int(floorf(pos.z / CONTACT_SECTOR_SIZE))
	# Negative synthetic key per sector so audio alerts never collide with real target instance IDs
	# and never overwrite sightings in distant Temple wings.
	var noise_key: int = -100000 - ((sx * 73856093) ^ (sy * 19349663) ^ (sz * 83492791))
	if noise_key >= 0:
		noise_key = -noise_key - 1
	var reporter_id: int = reporter.get_instance_id() if (reporter != null and is_instance_valid(reporter)) else 0
	_sector_contacts[noise_key] = {
		"pos": pos,
		"time": _clock,
		"last_seen_by": reporter_id,
		"zone_pos": zone_pos,
		"target_id": noise_key,
	}
	_prune_contact_board_overflow()


## Queries the nearest fresh contact within `max_radius` and `max_age` seconds from `from_pos`.
## Returns {} when no valid contact matches.
static func query_nearest_contact(from_pos: Vector3, max_radius: float = 35.0, max_age: float = 8.0) -> Dictionary:
	if _sector_contacts.is_empty():
		return {}
	var max_r2: float = maxf(max_radius, 0.0) * maxf(max_radius, 0.0)
	var hard_age: float = maxf(max_age, CONTACT_HARD_PRUNE_AGE)
	var best_entry: Dictionary = {}
	var best_d2: float = INF
	var stale_keys: Array = []
	for key in _sector_contacts.keys():
		var entry: Dictionary = _sector_contacts[key]
		var age: float = _clock - float(entry.get("time", -1000.0))
		if age < -0.001 or age > hard_age:
			stale_keys.append(key)
			continue
		var tid: int = int(entry.get("target_id", int(key)))
		if tid > 0:
			var obj: Object = instance_from_id(tid)
			if obj == null or not is_instance_valid(obj):
				stale_keys.append(key)
				continue
			var dead_v: Variant = obj.get("is_dead")
			if dead_v is bool and bool(dead_v):
				stale_keys.append(key)
				continue
		if age > max_age:
			continue
		var cpos_v: Variant = entry.get("pos", Vector3.ZERO)
		if not (cpos_v is Vector3):
			continue
		var cpos: Vector3 = cpos_v
		var d2: float = from_pos.distance_squared_to(cpos)
		if d2 <= max_r2 and d2 < best_d2:
			best_d2 = d2
			best_entry = entry
	for sk in stale_keys:
		_sector_contacts.erase(sk)
	if best_entry.is_empty():
		return {}
	var out: Dictionary = best_entry.duplicate()
	out["distance"] = sqrt(best_d2)
	return out


## Phase-aware convenience alias using current phase callout_radius.
static func get_nearest_callout(from_pos: Vector3, max_age: float = 8.0) -> Dictionary:
	var radius: float = float(get_phase_params().get("callout_radius", 35.0))
	return query_nearest_contact(from_pos, radius, max_age)


## Clears all recorded multi-sector contacts (call on match reset / test teardown).
static func clear_contacts() -> void:
	_sector_contacts.clear()


static func _prune_contact_board_overflow() -> void:
	while _sector_contacts.size() > CONTACT_MAX_ENTRIES:
		var oldest_key: Variant = null
		var oldest_time: float = INF
		for k in _sector_contacts.keys():
			var e: Dictionary = _sector_contacts[k]
			var t: float = float(e.get("time", -1000.0))
			if t < oldest_time:
				oldest_time = t
				oldest_key = k
		if oldest_key == null:
			break
		_sector_contacts.erase(oldest_key)


static func get_phase() -> int:
	return _phase


static func get_phase_name() -> String:
	return _PHASE_NAMES[clampi(_phase, 0, _PHASE_NAMES.size() - 1)]


static func get_intensity() -> float:
	return _intensity


static func get_last_combat_pos() -> Vector3:
	return _last_event_pos


static func get_time_since_combat() -> float:
	return maxf(0.0, _clock - _last_combat_time)


static func get_phase_params() -> Dictionary:
	return _PHASE_PARAMS[clampi(_phase, 0, _PHASE_PARAMS.size() - 1)]


static func get_shooter_cap(difficulty: int = -1) -> int:
	var params := get_phase_params()
	var diff := difficulty
	if diff < 0:
		diff = int(GameConfig.difficulty)
	match diff:
		0:
			return int(params["shooter_cap_easy"])
		2:
			return int(params["shooter_cap_hard"])
		_:
			return int(params["shooter_cap_normal"])


## Deterministic test hook: forces a specific phase for `duration` seconds (0 = until telemetry changes it).
static func force_phase(phase: int, duration: float = 0.0) -> void:
	_ensure_rng()
	var clamped := clampi(phase, Phase.QUIET_HUNT, Phase.HECTIC_ASSAULT)
	_forced_timer = maxf(duration, 0.0)
	_transition_to(clamped)
	match clamped:
		Phase.QUIET_HUNT:
			_intensity = minf(_intensity, 6.0)
		Phase.SKIRMISH:
			_intensity = clampf(_intensity, 28.0, 48.0)
		Phase.HECTIC_ASSAULT:
			_intensity = maxf(_intensity, 72.0)


## Deterministic test hook: sets raw combat intensity and immediately evaluates phase transitions.
static func simulate_intensity(val: float) -> void:
	_ensure_rng()
	_forced_timer = 0.0
	_intensity = clampf(val, 0.0, INTENSITY_MAX)
	if _intensity >= SKIRMISH_ENTER_INTENSITY:
		_last_combat_time = _clock
	else:
		_last_combat_time = _clock - 12.0
	_evaluate_transitions(true)


## Feeds live combat telemetry into the director without per-frame allocations.
static func report_event(kind: String, pos: Vector3 = Vector3.ZERO) -> void:
	if _instance != null and is_instance_valid(_instance):
		if not NetworkManager.is_authority():
			return
	_ensure_rng()
	var delta_intensity := 0.0
	var is_immediate_contact := false
	match kind:
		"gunfire":
			# Light throttle so simultaneous volley frames build intensity smoothly.
			if _clock - _last_gunfire_report_time < 0.08:
				delta_intensity = 0.9
			else:
				_last_gunfire_report_time = _clock
				delta_intensity = 3.2
			is_immediate_contact = true
		"contact":
			delta_intensity = 14.0
			is_immediate_contact = true
		"force_power":
			delta_intensity = 15.0
			is_immediate_contact = true
		"damage":
			delta_intensity = 8.5
			is_immediate_contact = true
		"kill":
			delta_intensity = 22.0
			is_immediate_contact = true
		"ambush":
			delta_intensity = 26.0
			is_immediate_contact = true
		"saber_clash":
			delta_intensity = 9.0
			is_immediate_contact = true
		"guard_break":
			delta_intensity = 14.0
			is_immediate_contact = true
		"cover_ripped":
			delta_intensity = 10.0
			is_immediate_contact = true
		"grenade_flush":
			delta_intensity = 12.0
			is_immediate_contact = true
		_:
			delta_intensity = 4.0

	if pos != Vector3.ZERO:
		_last_event_pos = pos
	_last_combat_time = _clock
	# During post-assault recovery breath, dampen upward spikes slightly so QUIET_HUNT holds briefly.
	if _cooldown_recovery_timer > 0.0 and kind == "gunfire":
		delta_intensity *= 0.55
	_intensity = clampf(_intensity + delta_intensity, 0.0, INTENSITY_MAX)
	if _forced_timer <= 0.0:
		if _phase == Phase.QUIET_HUNT and is_immediate_contact and (_intensity >= SKIRMISH_ENTER_INTENSITY or kind == "ambush" or kind == "kill" or kind == "contact"):
			_transition_to(Phase.SKIRMISH)
		else:
			_evaluate_transitions(false)


## Advances director clocks, smooth intensity decay, and organic phase transitions.
static func tick_director(delta: float) -> void:
	if delta <= 0.0:
		return
	_ensure_rng()
	_clock += delta
	_phase_elapsed += delta
	if _forced_timer > 0.0:
		_forced_timer = maxf(_forced_timer - delta, 0.0)
	if _cooldown_recovery_timer > 0.0:
		_cooldown_recovery_timer = maxf(_cooldown_recovery_timer - delta, 0.0)

	var quiet_secs := _clock - _last_combat_time
	var decay := 1.6
	if quiet_secs > 2.5:
		decay = 5.8
	elif quiet_secs > 1.2:
		decay = 3.2
	if _phase == Phase.HECTIC_ASSAULT and _phase_elapsed >= _phase_target_duration:
		decay = maxf(decay, 7.2)
	elif _phase == Phase.SKIRMISH and _phase_elapsed >= _phase_target_duration and quiet_secs > 2.0:
		decay = maxf(decay, 6.2)

	_intensity = maxf(_intensity - decay * delta, 0.0)

	if _forced_timer <= 0.0:
		_evaluate_transitions(false)


static func _evaluate_transitions(immediate: bool) -> void:
	var quiet_secs := _clock - _last_combat_time
	match _phase:
		Phase.QUIET_HUNT:
			if _intensity >= ASSAULT_ENTER_INTENSITY:
				_transition_to(Phase.HECTIC_ASSAULT)
			elif _intensity >= SKIRMISH_ENTER_INTENSITY:
				_transition_to(Phase.SKIRMISH)
		Phase.SKIRMISH:
			if _intensity >= ASSAULT_ENTER_INTENSITY:
				_transition_to(Phase.HECTIC_ASSAULT)
			elif immediate and _intensity <= QUIET_RETURN_INTENSITY:
				_transition_to(Phase.QUIET_HUNT)
			elif _intensity <= QUIET_RETURN_INTENSITY and quiet_secs >= 4.5:
				_transition_to(Phase.QUIET_HUNT)
			elif _phase_elapsed >= _phase_target_duration and quiet_secs >= 3.5 and _intensity < 24.0:
				_transition_to(Phase.QUIET_HUNT)
		Phase.HECTIC_ASSAULT:
			if immediate and _intensity <= QUIET_RETURN_INTENSITY:
				_transition_to(Phase.QUIET_HUNT)
			elif immediate and _intensity <= ASSAULT_EXIT_INTENSITY:
				_transition_to(Phase.SKIRMISH)
			elif _phase_elapsed >= _phase_target_duration and _intensity <= ASSAULT_EXIT_INTENSITY:
				_cooldown_recovery_timer = 5.0
				_transition_to(Phase.SKIRMISH)
			elif quiet_secs >= 7.0 and _intensity <= ASSAULT_EXIT_INTENSITY:
				_cooldown_recovery_timer = 5.0
				_transition_to(Phase.SKIRMISH)
			elif _intensity <= QUIET_RETURN_INTENSITY:
				_cooldown_recovery_timer = 6.0
				_transition_to(Phase.QUIET_HUNT)


static func _transition_to(new_phase: int) -> void:
	if new_phase == _phase:
		return
	var old_phase := _phase
	_phase = new_phase
	_phase_elapsed = 0.0
	_phase_target_duration = _roll_duration(new_phase)
	if _instance != null and is_instance_valid(_instance):
		_instance.phase_changed.emit(new_phase, old_phase)


static func _roll_duration(phase: int) -> float:
	_ensure_rng()
	match phase:
		Phase.QUIET_HUNT:
			return _rng.randf_range(QUIET_DURATION_MIN, QUIET_DURATION_MAX)
		Phase.SKIRMISH:
			return _rng.randf_range(SKIRMISH_DURATION_MIN, SKIRMISH_DURATION_MAX)
		_:
			return _rng.randf_range(ASSAULT_DURATION_MIN, ASSAULT_DURATION_MAX)
