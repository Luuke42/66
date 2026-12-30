class_name TempleAstromech
extends Node
## v1.31.0 I4 — Living Interactive Temple R2 Astromech Droid Behavior.
## Attached as a child of every spawned `astromech_r2*` PhysicsProp:
##   - Organic dome swivel & curious scanning toward nearby characters.
##   - Panic-rolling away from combat / blaster fire with expressive R2 chirps.
##   - Clone Trooper tactical slice/hack (`E` / `R1`): triggers a 10 s Temple-wide Jedi radar scan pulse!
##   - Jedi interact / Force-Push: happy chirp & evasive roll boost away from Clones.

signal droid_hacked(hacker: Node3D, revealed_count: int)
signal droid_panicked(pos: Vector3)

const PANIC_DETECT_RADIUS := 7.5
const HACK_COOLDOWN_SEC := 20.0
const HACK_SCAN_RADIUS := 42.0
const HACK_REVEAL_DURATION := 10.0

var prop: PhysicsProp = null
var _dome_node: Node3D = null
var _scan_phase: float = 0.0
var _panic_timer: float = 0.0
var _panic_dir: Vector3 = Vector3.ZERO
var _chirp_cd: float = 2.0
var _hack_cd: float = 0.0
var _hack_count: int = 0
var _panic_count: int = 0
var _rng := RandomNumberGenerator.new()


func _ready() -> void:
	_rng.randomize()
	var p_raw: Variant = get_parent()
	prop = p_raw as PhysicsProp if is_instance_valid(p_raw) else null
	if prop == null:
		return
	prop.add_to_group("temple_astromech")
	prop.set_meta("temple_astromech", self)
	_scan_phase = _rng.randf_range(0.0, TAU)
	_find_dome_node()


func _find_dome_node() -> void:
	if not is_instance_valid(prop):
		return
	for raw_ch: Variant in prop.find_children("*", "Node3D", true, false):
		if not is_instance_valid(raw_ch):
			continue
		var ch := raw_ch as Node3D
		if ch == null:
			continue
		var nm := String(ch.name).to_lower()
		if nm.contains("dome") or nm.contains("head"):
			_dome_node = ch
			return


func _physics_process(delta: float) -> void:
	if prop == null or not is_instance_valid(prop) or prop.is_shattered:
		return
	_scan_phase += delta
	_chirp_cd = maxf(0.0, _chirp_cd - delta)
	_hack_cd = maxf(0.0, _hack_cd - delta)

	# 1. Gentle curious dome swivel (even when calm)
	if _dome_node != null and is_instance_valid(_dome_node):
		var swivel_spd := 4.8 if _panic_timer > 0.0 else 0.9
		var swivel_amp := 0.85 if _panic_timer > 0.0 else 0.42
		_dome_node.rotation.y = sin(_scan_phase * swivel_spd) * swivel_amp

	# Never interfere with telekinetic Force Grab or thrown physics!
	if prop.is_force_grabbed or prop.is_thrown():
		return

	# 2. Detect nearby combat threat and panic-roll away cleanly!
	if _panic_timer <= 0.0 and is_inside_tree():
		_probe_nearby_combat()
	if _panic_timer > 0.0:
		_panic_timer = maxf(0.0, _panic_timer - delta)
		if _panic_dir.length_squared() > 0.01:
			var cur_h := Vector3(prop.linear_velocity.x, 0.0, prop.linear_velocity.z)
			if cur_h.length() < 3.4:
				prop.apply_central_force(_panic_dir * prop.mass * 12.5)


func _probe_nearby_combat() -> void:
	var r2 := PANIC_DETECT_RADIUS * PANIC_DETECT_RADIUS
	var my_pos := prop.global_position
	var threat_pos := Vector3.ZERO
	var found := false
	for raw_b: Variant in get_tree().get_nodes_in_group("blaster_bolts"):
		if not is_instance_valid(raw_b):
			continue
		var bn := raw_b as Node3D
		if bn != null and bn.global_position.distance_squared_to(my_pos) <= r2:
			threat_pos = bn.global_position
			found = true
			break
	if not found:
		for raw_cn: Variant in get_tree().get_nodes_in_group("character"):
			if not is_instance_valid(raw_cn):
				continue
			var c := raw_cn as CharacterBase
			if c == null or c.is_dead:
				continue
			if c.global_position.distance_squared_to(my_pos) <= 4.5 * 4.5 and c.velocity.length() > 3.5:
				threat_pos = c.global_position
				found = true
				break
	if found:
		trigger_panic_roll(my_pos - threat_pos)


func trigger_panic_roll(away_vec: Vector3) -> void:
	if not is_instance_valid(prop):
		return
	var flat := Vector3(away_vec.x, 0.0, away_vec.z)
	if flat.length_squared() < 0.01:
		flat = Vector3(_rng.randf_range(-1.0, 1.0), 0.0, _rng.randf_range(-1.0, 1.0))
	_panic_dir = flat.normalized()
	_panic_timer = 2.6
	_panic_count += 1
	if _chirp_cd <= 0.0:
		_chirp_cd = 2.8
		AudioManager.play_3d("r2_chirp", prop.global_position + Vector3.UP * 0.7, -5.0, 0.14, 1.24)
	droid_panicked.emit(prop.global_position)


func on_force_pushed(vel: Vector3, _source: Node3D = null) -> void:
	trigger_panic_roll(vel)


## Unified interact entrypoint:
## - Clone Trooper: slices/hacks droid -> 10 s Temple-wide Jedi radar scan pulse!
## - Jedi: calms/protects droid with grateful chirp & speed roll away from nearby Troopers!
func interact_droid(actor: Node3D) -> bool:
	if prop == null or not is_instance_valid(prop) or prop.is_shattered:
		return false
	var actor_valid: Node3D = actor if is_instance_valid(actor) else null
	var team := str(actor_valid.get("team")) if actor_valid != null else ""
	var dpos := prop.global_position + Vector3.UP * 0.75
	if team == "trooper":
		if _hack_cd > 0.0:
			return false
		_hack_cd = HACK_COOLDOWN_SEC
		_hack_count += 1
		var revealed := 0
		var r2 := HACK_SCAN_RADIUS * HACK_SCAN_RADIUS
		if is_inside_tree():
			for raw_jn: Variant in get_tree().get_nodes_in_group("jedi"):
				if not is_instance_valid(raw_jn):
					continue
				var j := raw_jn as CharacterBase
				if j == null or j.is_dead:
					continue
				if j.global_position.distance_squared_to(dpos) <= r2:
					if VfxManager.has_method("apply_scan_reveal"):
						VfxManager.call("apply_scan_reveal", j, HACK_REVEAL_DURATION)
					revealed += 1
		if VfxManager.has_method("spawn_scan_pulse_ring"):
			VfxManager.call("spawn_scan_pulse_ring", dpos, HACK_SCAN_RADIUS)
		AudioManager.play_3d("scan_dart_ping", dpos, -2.0, 0.04, 1.08)
		AudioManager.play_3d("r2_chirp", dpos, -4.5, 0.10, 1.15)
		droid_hacked.emit(actor_valid, revealed)
		return true
	else:
		# Jedi calming / directing astromech to roll to safety
		var away := prop.global_position - (actor_valid.global_position if actor_valid != null else Vector3.ZERO)
		trigger_panic_roll(away)
		return true


func get_droid_state() -> Dictionary:
	return {
		"panicking": _panic_timer > 0.0,
		"panic_count": _panic_count,
		"hack_count": _hack_count,
		"hack_cd": _hack_cd,
	}
