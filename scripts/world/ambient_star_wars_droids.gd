class_name AmbientStarWarsDroid
extends Node
## v1.38.0 — Living Interactive Star Wars Droids powered by CC-BY 4.0 Sketchfab Hero Assets:
##   - "gonk"  : GNK Power Droid (waddling patrol, iconic bass "GONK!" voice, Force-throwable,
##               Clone Trooper E/R1 interact cools blasters + grants 2.5 s Super-Cool + refreshes Thermal Detonator!)
##   - "mouse" : MSE-6 Mouse Droid (zipping Venator corridor/hangar patrol, startled mechanical warble &
##               high-speed evasive dart when blaster bolts, combat, or Force Push approach!)
##   - "jn66"  : JN-66 Jedi Archives Analysis Droid (serene repulsor hover along Archives holoshelf aisles,
##               cyan optical scanner beam, archival scan pulse & smooth Force Grab/Push physics!)

signal gonk_recharged(actor: Node3D)
signal mouse_panicked(pos: Vector3)
signal jn66_scanned(actor: Node3D, revealed_count: int)

const GONK_RECHARGE_CD := 15.0
const MOUSE_PANIC_RADIUS := 7.5
const JN66_SCAN_CD := 16.0
const JN66_SCAN_RADIUS := 18.0

@export var droid_kind: String = "gonk"
@export var patrol_points: Array[Vector3] = []

var prop: PhysicsProp = null
var _visual_anchor: Node3D = null
var _scan_light: OmniLight3D = null
var _patrol_idx: int = 0
var _phase: float = 0.0
var _voice_cd: float = 4.0
var _interact_cd: float = 0.0
var _panic_timer: float = 0.0
var _panic_dir: Vector3 = Vector3.ZERO
var _home_y: float = 0.0
var _yaw: float = 0.0
var _recharge_count: int = 0
var _panic_count: int = 0
var _scan_count: int = 0
var _rng := RandomNumberGenerator.new()


func _ready() -> void:
	_rng.randomize()
	var p_raw: Variant = get_parent()
	prop = p_raw as PhysicsProp if is_instance_valid(p_raw) else null
	if prop == null:
		return
	prop.add_to_group("ambient_star_wars_droid")
	prop.add_to_group("droid_%s" % droid_kind)
	prop.set_meta("ambient_star_wars_droid", self)
	prop.set_meta("droid_kind", droid_kind)
	var va_raw: Variant = prop.get_node_or_null("VisualAnchor")
	_visual_anchor = va_raw as Node3D if is_instance_valid(va_raw) else null
	_home_y = prop.global_position.y
	_yaw = prop.rotation.y
	_phase = _rng.randf_range(0.0, TAU)
	_voice_cd = _rng.randf_range(3.5, 11.0)
	if patrol_points.is_empty():
		patrol_points.append(prop.global_position)

	if droid_kind == "jn66":
		prop.gravity_scale = 0.0
		prop.linear_damp = 2.8
		prop.angular_damp = 4.0
		if DisplayServer.get_name() != "headless":
			_scan_light = OmniLight3D.new()
			_scan_light.name = "JN66OpticalScanLight"
			_scan_light.position = Vector3(0.0, 0.88, -0.34)
			_scan_light.light_color = Color(0.28, 0.86, 1.0)
			_scan_light.light_energy = 1.45
			_scan_light.omni_range = 4.2
			_scan_light.shadow_enabled = false
			prop.add_child(_scan_light)
	elif droid_kind == "mouse":
		prop.linear_damp = 1.6
		prop.angular_damp = 5.0
	else:
		# Gonk droid: stable heavy bipedal chassis
		prop.linear_damp = 2.2
		prop.angular_damp = 5.5


func _physics_process(delta: float) -> void:
	if prop == null or not is_instance_valid(prop) or prop.is_shattered:
		return
	_phase += delta
	_voice_cd = maxf(0.0, _voice_cd - delta)
	_interact_cd = maxf(0.0, _interact_cd - delta)

	# Never fight telekinetic Force Grab or active Force Throw trajectories!
	if prop.is_force_grabbed or prop.is_thrown():
		if droid_kind == "jn66":
			prop.gravity_scale = 1.0
		return

	if droid_kind == "gonk":
		_tick_gonk(delta)
	elif droid_kind == "mouse":
		_tick_mouse(delta)
	elif droid_kind == "jn66":
		_tick_jn66(delta)


func _tick_gonk(delta: float) -> void:
	var target := _current_patrol_target()
	var to_t := Vector3(target.x - prop.global_position.x, 0.0, target.z - prop.global_position.z)
	var dist := to_t.length()
	if dist < 0.75 and patrol_points.size() > 1:
		_patrol_idx = (_patrol_idx + 1) % patrol_points.size()
		target = _current_patrol_target()
		to_t = Vector3(target.x - prop.global_position.x, 0.0, target.z - prop.global_position.z)
		dist = to_t.length()

	var moving := dist > 0.45 and patrol_points.size() > 1
	if moving:
		var dir := to_t / dist
		var desired_vel := dir * 0.72
		prop.linear_velocity.x = lerpf(prop.linear_velocity.x, desired_vel.x, clampf(delta * 4.5, 0.0, 1.0))
		prop.linear_velocity.z = lerpf(prop.linear_velocity.z, desired_vel.z, clampf(delta * 4.5, 0.0, 1.0))
		_steer_yaw_toward(dir, delta * 2.8)
	# Keep heavy boxy chassis gently upright on flat floors
	_stabilize_upright(delta, 6.0)

	# Iconic side-to-side Gonk bipedal waddle roll on visual mesh
	if _visual_anchor != null and is_instance_valid(_visual_anchor):
		var waddle_amp := 0.085 if moving else 0.015
		_visual_anchor.rotation.z = sin(_phase * 4.4) * waddle_amp
		_visual_anchor.position.y = absf(sin(_phase * 4.4)) * (0.025 if moving else 0.0)

	if _voice_cd <= 0.0:
		_voice_cd = _rng.randf_range(12.0, 22.0)
		AudioManager.play_3d("droid_gonk", prop.global_position + Vector3.UP * 0.65, -7.5, 0.08, _rng.randf_range(0.94, 1.06))


func _tick_mouse(delta: float) -> void:
	if _panic_timer <= 0.0 and is_inside_tree():
		_probe_mouse_threat()

	var move_dir := Vector3.ZERO
	var spd := 2.65
	if _panic_timer > 0.0:
		_panic_timer = maxf(0.0, _panic_timer - delta)
		move_dir = _panic_dir
		spd = 5.15
		# Keep panicked mouse droid inside reasonable leash around home patrol loop
		var anchor := patrol_points[0]
		var offset := Vector3(prop.global_position.x - anchor.x, 0.0, prop.global_position.z - anchor.z)
		if offset.length() > 16.0:
			move_dir = -offset.normalized()
			_panic_dir = move_dir
	else:
		var target := _current_patrol_target()
		var to_t := Vector3(target.x - prop.global_position.x, 0.0, target.z - prop.global_position.z)
		var dist := to_t.length()
		if dist < 0.85 and patrol_points.size() > 1:
			_patrol_idx = (_patrol_idx + 1) % patrol_points.size()
			target = _current_patrol_target()
			to_t = Vector3(target.x - prop.global_position.x, 0.0, target.z - prop.global_position.z)
			dist = to_t.length()
		if dist > 0.25:
			move_dir = to_t / dist

	if move_dir.length_squared() > 0.001:
		prop.linear_velocity.x = lerpf(prop.linear_velocity.x, move_dir.x * spd, clampf(delta * 6.5, 0.0, 1.0))
		prop.linear_velocity.z = lerpf(prop.linear_velocity.z, move_dir.z * spd, clampf(delta * 6.5, 0.0, 1.0))
		_steer_yaw_toward(move_dir, delta * (9.0 if _panic_timer > 0.0 else 5.5))
	_stabilize_upright(delta, 8.0)

	if _voice_cd <= 0.0 and _panic_timer <= 0.0:
		_voice_cd = _rng.randf_range(10.0, 19.0)
		AudioManager.play_3d("droid_mouse_chirp", prop.global_position + Vector3.UP * 0.25, -9.0, 0.12, _rng.randf_range(0.95, 1.12))


func _tick_jn66(delta: float) -> void:
	prop.gravity_scale = 0.0
	var target := _current_patrol_target()
	var hover_y := _home_y + 0.82 + sin(_phase * 1.85) * 0.12
	var to_t := Vector3(target.x - prop.global_position.x, 0.0, target.z - prop.global_position.z)
	var dist := to_t.length()
	if dist < 0.85 and patrol_points.size() > 1:
		_patrol_idx = (_patrol_idx + 1) % patrol_points.size()
		target = _current_patrol_target()
		to_t = Vector3(target.x - prop.global_position.x, 0.0, target.z - prop.global_position.z)
		dist = to_t.length()

	var desired_h := (to_t / dist) * 1.05 if (dist > 0.30 and patrol_points.size() > 1) else Vector3.ZERO
	var desired_vy := clampf((hover_y - prop.global_position.y) * 3.8, -2.5, 2.5)
	prop.linear_velocity = prop.linear_velocity.lerp(Vector3(desired_h.x, desired_vy, desired_h.z), clampf(delta * 4.2, 0.0, 1.0))

	if desired_h.length_squared() > 0.01:
		_steer_yaw_toward(desired_h.normalized(), delta * 2.4)
	_stabilize_upright(delta, 7.0)

	if _scan_light != null and is_instance_valid(_scan_light):
		_scan_light.light_energy = 1.25 + 0.35 * sin(_phase * 3.6)

	if _voice_cd <= 0.0:
		_voice_cd = _rng.randf_range(14.0, 24.0)
		AudioManager.play_3d("droid_jn66_scan", prop.global_position + Vector3.UP * 0.75, -8.5, 0.06, _rng.randf_range(0.96, 1.05))


func _current_patrol_target() -> Vector3:
	if patrol_points.is_empty():
		return prop.global_position
	return patrol_points[_patrol_idx % patrol_points.size()]


func _steer_yaw_toward(dir_xz: Vector3, step: float) -> void:
	# Model front faces -Z in Godot, so forward (0,0,-1) corresponds to atan2(-x, -z)
	var target_yaw := atan2(-dir_xz.x, -dir_xz.z)
	_yaw = lerp_angle(_yaw, target_yaw, clampf(step, 0.0, 1.0))
	prop.rotation.y = _yaw


func _stabilize_upright(delta: float, rate: float) -> void:
	var k := clampf(delta * rate, 0.0, 1.0)
	prop.rotation.x = lerpf(prop.rotation.x, 0.0, k)
	prop.rotation.z = lerpf(prop.rotation.z, 0.0, k)
	prop.angular_velocity = prop.angular_velocity.lerp(Vector3.ZERO, k)


func _probe_mouse_threat() -> void:
	var r2 := MOUSE_PANIC_RADIUS * MOUSE_PANIC_RADIUS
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
			if c.global_position.distance_squared_to(my_pos) <= 4.8 * 4.8 and c.velocity.length() > 3.2:
				threat_pos = c.global_position
				found = true
				break
	if found:
		trigger_panic_flee(my_pos - threat_pos)


func trigger_panic_flee(away_vec: Vector3) -> void:
	if not is_instance_valid(prop):
		return
	var flat := Vector3(away_vec.x, 0.0, away_vec.z)
	if flat.length_squared() < 0.01:
		flat = Vector3(_rng.randf_range(-1.0, 1.0), 0.0, _rng.randf_range(-1.0, 1.0))
	_panic_dir = flat.normalized()
	_panic_timer = 3.2
	_panic_count += 1
	if _voice_cd <= 0.6:
		_voice_cd = 2.4
		AudioManager.play_3d("droid_mouse_chirp", prop.global_position + Vector3.UP * 0.25, -4.5, 0.12, 1.18)
	mouse_panicked.emit(prop.global_position)


func on_force_pushed(vel: Vector3, _source: Node3D = null) -> void:
	if not is_instance_valid(prop):
		return
	if droid_kind == "mouse":
		trigger_panic_flee(vel)
	elif droid_kind == "gonk":
		AudioManager.play_3d("droid_gonk", prop.global_position + Vector3.UP * 0.65, -4.0, 0.10, 0.90)
	elif droid_kind == "jn66":
		AudioManager.play_3d("droid_jn66_scan", prop.global_position + Vector3.UP * 0.75, -5.0, 0.08, 1.14)


## Unified interact entrypoint called from CharacterBase.try_interact_nearest_blast_door().
func interact_droid(actor: Node3D) -> bool:
	if prop == null or not is_instance_valid(prop) or prop.is_shattered:
		return false
	var dpos := prop.global_position + Vector3.UP * 0.72
	var actor_valid: Node3D = actor if is_instance_valid(actor) else null
	var team := str(actor_valid.get("team")) if actor_valid != null else ""

	if droid_kind == "gonk":
		if _interact_cd > 0.0:
			return false
		_interact_cd = GONK_RECHARGE_CD
		_recharge_count += 1
		if team == "trooper" and actor_valid != null and actor_valid.has_method("apply_gonk_power_recharge"):
			actor_valid.call("apply_gonk_power_recharge")
		elif team == "jedi" and actor_valid != null:
			var fsys: Variant = actor_valid.get("force")
			if fsys != null and is_instance_valid(fsys) and fsys.has_method("restore_energy"):
				fsys.call("restore_energy", 22.0)
		if DisplayServer.get_name() != "headless":
			VfxManager.spawn_spark_burst(dpos, Color(0.32, 0.88, 1.0), 14, Vector3.UP, 68.0)
		AudioManager.play_3d("droid_gonk", dpos, -2.5, 0.06, 1.02)
		AudioManager.play_3d("blaster_super_cool", dpos, -4.0, 0.04, 1.05)
		gonk_recharged.emit(actor_valid)
		return true

	if droid_kind == "mouse":
		var away := prop.global_position - (actor_valid.global_position if actor_valid != null else Vector3.ZERO)
		trigger_panic_flee(away)
		return true

	if droid_kind == "jn66":
		if _interact_cd > 0.0:
			return false
		_interact_cd = JN66_SCAN_CD
		_scan_count += 1
		var revealed := 0
		var r2 := JN66_SCAN_RADIUS * JN66_SCAN_RADIUS
		var target_group := "trooper" if team == "jedi" else "jedi"
		if is_inside_tree():
			for raw_cn: Variant in get_tree().get_nodes_in_group(target_group):
				if not is_instance_valid(raw_cn):
					continue
				var ch := raw_cn as CharacterBase
				if ch == null or ch.is_dead:
					continue
				if ch.global_position.distance_squared_to(dpos) <= r2:
					if VfxManager.has_method("apply_scan_reveal"):
						VfxManager.call("apply_scan_reveal", ch, 6.0)
					revealed += 1
		if VfxManager.has_method("spawn_scan_pulse_ring"):
			VfxManager.call("spawn_scan_pulse_ring", dpos, JN66_SCAN_RADIUS)
		AudioManager.play_3d("droid_jn66_scan", dpos, -3.0, 0.05, 1.08)
		jn66_scanned.emit(actor_valid, revealed)
		return true

	return false


func get_droid_state() -> Dictionary:
	return {
		"kind": droid_kind,
		"panicking": _panic_timer > 0.0,
		"panic_count": _panic_count,
		"recharge_count": _recharge_count,
		"scan_count": _scan_count,
		"interact_cd": _interact_cd,
	}
