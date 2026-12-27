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
		"callout_radius": 24.0,
		"speed_scale": 0.56,
		"echo_interval_min": 14.0,
		"echo_interval_max": 24.0,
		"force_cd_scale": 1.15,
		"stealth_bias": 1.0,
		"cover_bound_interval": 4.6,
		"bound_sprint": false,
	},
	{
		"phase": Phase.SKIRMISH,
		"name": "SKIRMISH",
		"shooter_cap": 4,
		"shooter_cap_easy": 3,
		"shooter_cap_normal": 4,
		"shooter_cap_hard": 5,
		"callout_radius": 40.0,
		"speed_scale": 0.72,
		"echo_interval_min": 8.0,
		"echo_interval_max": 14.0,
		"force_cd_scale": 1.0,
		"stealth_bias": 0.30,
		"cover_bound_interval": 3.4,
		"bound_sprint": false,
	},
	{
		"phase": Phase.HECTIC_ASSAULT,
		"name": "HECTIC_ASSAULT",
		"shooter_cap": 6,
		"shooter_cap_easy": 5,
		"shooter_cap_normal": 6,
		"shooter_cap_hard": 7,
		"callout_radius": 55.0,
		"speed_scale": 0.86,
		"echo_interval_min": 4.0,
		"echo_interval_max": 8.0,
		"force_cd_scale": 0.72,
		"stealth_bias": 0.0,
		"cover_bound_interval": 2.4,
		"bound_sprint": false,
	},
]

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
