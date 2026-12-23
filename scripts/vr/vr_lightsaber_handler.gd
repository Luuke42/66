class_name VRLightsaberHandler
extends Node3D
## Vader Immortal VR-style physical lightsaber handler for Order 66 (v1.3.0).
##
## - Right A (ax_button): Toggle lightsaber ignition ON / OFF with haptic ignition pulse.
## - 2-hand pommel grip: bringing Left Hand near lower hilt + Left Grip locks coaxial two-hand aim.
## - Real controller-velocity slashing (0 Force cost):
##     tip_speed >= 2.2 m/s -> Light strike (34 dmg)
##     tip_speed >= 4.8 m/s -> Heavy strike (120 dmg, 1-hit kill)
## - Real physical 3D swept-blade deflection of hostile BlasterBolts:
##     wrist-flick >= 1.6 m/s -> Perfect Deflect (0 Force, aimed back at shooter chest)
##     steady blade < 1.6 m/s -> Block (10 Force drain; Guard Break when Force depleted)

const LIGHT_SWING_SPEED := 2.2
const HEAVY_SWING_SPEED := 4.8
const SWING_STOP_SPEED := 1.3
const FLICK_DEFLECT_SPEED := 1.6
const BLADE_INTERCEPT_RADIUS := 0.15
const TWO_HAND_GRAB_RADIUS := 0.22
const GRIP_HOLD_THRESHOLD := 0.65

var jedi: JediController = null
var saber: Lightsaber = null
var right_ctrl: XRController3D = null
var left_ctrl: XRController3D = null
var weapon_mount: Node3D = null

var is_two_handed: bool = false
var current_tip_speed: float = 0.0

var _prev_tip: Vector3 = Vector3.ZERO
var _prev_base: Vector3 = Vector3.ZERO
var _has_prev: bool = false
var _last_swing_audio_t: float = 0.0
var _default_mount_xf: Transform3D = Transform3D(Basis(Vector3.RIGHT, deg_to_rad(-24.0)), Vector3(0.0, 0.0, -0.012))


func setup(jedi_node: JediController, right_c: XRController3D, left_c: XRController3D, mount: Node3D) -> void:
	jedi = jedi_node
	saber = jedi_node.lightsaber if jedi_node != null else null
	right_ctrl = right_c
	left_ctrl = left_c
	weapon_mount = mount
	_has_prev = false
	if saber != null:
		saber.vr_physical_mode = true
		saber.add_to_group("fpv_visible")
	if right_ctrl != null and not right_ctrl.button_pressed.is_connected(_on_right_button_pressed):
		right_ctrl.button_pressed.connect(_on_right_button_pressed)


func teardown() -> void:
	if right_ctrl != null and is_instance_valid(right_ctrl) and right_ctrl.button_pressed.is_connected(_on_right_button_pressed):
		right_ctrl.button_pressed.disconnect(_on_right_button_pressed)
	if saber != null and is_instance_valid(saber):
		saber.vr_physical_mode = false
		saber.end_swing()
	is_two_handed = false


func _on_right_button_pressed(btn_name: String) -> void:
	if btn_name != "ax_button":
		return
	if jedi == null or jedi.is_dead or saber == null:
		return
	saber.toggle_ignition()
	XRManager.trigger_haptic("right", 0.55 if saber.is_ignited else 0.35, 0.14, 140.0)


func _physics_process(delta: float) -> void:
	if jedi == null or not is_instance_valid(jedi) or jedi.is_dead or saber == null or not is_instance_valid(saber):
		return
	_update_two_hand_grip()

	var base := saber.get_blade_base()
	var tip := saber.get_blade_tip()
	if _has_prev and delta > 0.0001:
		var vel := (tip - _prev_tip) / delta
		current_tip_speed = vel.length()
	else:
		current_tip_speed = 0.0

	if saber.is_ignited:
		_tick_velocity_slash(delta)
		if _has_prev:
			_tick_physical_bolt_deflect(_prev_base, _prev_tip, base, tip)
	else:
		saber.end_swing()

	_prev_base = base
	_prev_tip = tip
	_has_prev = true


func _update_two_hand_grip() -> void:
	if weapon_mount == null or right_ctrl == null or left_ctrl == null or saber == null:
		return
	var left_grip: float = left_ctrl.get_float("grip") if left_ctrl.has_method("get_float") else 0.0
	var pommel_pos := saber.global_position - saber.global_basis.y * 0.12
	var dist := left_ctrl.global_position.distance_to(pommel_pos)
	var can_two := left_grip >= GRIP_HOLD_THRESHOLD and dist <= TWO_HAND_GRAB_RADIUS
	if jedi.force != null and jedi.force.is_grabbing():
		can_two = false
	if can_two != is_two_handed:
		is_two_handed = can_two
		if is_two_handed:
			XRManager.trigger_haptic("left", 0.32, 0.06)
	if is_two_handed:
		var dir_vec := (right_ctrl.global_position - left_ctrl.global_position)
		if dir_vec.length_squared() > 0.0004:
			var y_axis := dir_vec.normalized()
			var ref := right_ctrl.global_basis.z
			var x_axis := y_axis.cross(ref)
			if x_axis.length_squared() < 0.0001:
				x_axis = y_axis.cross(Vector3.RIGHT)
			x_axis = x_axis.normalized()
			var z_axis := x_axis.cross(y_axis).normalized()
			var world_b := Basis(x_axis, y_axis, z_axis)
			weapon_mount.global_basis = weapon_mount.global_basis.slerp(world_b, 0.65)
	else:
		weapon_mount.transform = weapon_mount.transform.interpolate_with(_default_mount_xf, 0.35)


## Pure evaluation helper for controller-velocity slashing (0 Force cost).
## Returns {"active": bool, "damage": float, "kind": String, "knockback": float}.
static func evaluate_vr_swing_damage(tip_speed: float, was_swinging: bool = false) -> Dictionary:
	if tip_speed >= HEAVY_SWING_SPEED:
		return {"active": true, "damage": Lightsaber.HEAVY_DAMAGE, "kind": "heavy", "knockback": 6.5}
	if tip_speed >= LIGHT_SWING_SPEED:
		return {"active": true, "damage": Lightsaber.LIGHT_DAMAGE, "kind": "light", "knockback": 3.2}
	if was_swinging and tip_speed >= SWING_STOP_SPEED:
		return {"active": true, "damage": Lightsaber.LIGHT_DAMAGE, "kind": "light", "knockback": 2.4}
	return {"active": false, "damage": 0.0, "kind": "none", "knockback": 0.0}


func _tick_velocity_slash(delta: float) -> void:
	_last_swing_audio_t = maxf(0.0, _last_swing_audio_t - delta)
	var eval := evaluate_vr_swing_damage(current_tip_speed, saber.is_swinging())
	if bool(eval["active"]):
		var kind := str(eval["kind"])
		saber.vr_update_swing(true, float(eval["damage"]), kind, float(eval["knockback"]))
		if _last_swing_audio_t <= 0.0:
			_last_swing_audio_t = 0.24 if kind == "light" else 0.34
			AudioManager.play_3d("saber_swing", saber.get_blade_tip(), -4.0 if kind == "light" else -1.5)
			XRManager.trigger_haptic("right", 0.16 if kind == "light" else 0.34, 0.06)
	else:
		saber.end_swing()


func _tick_physical_bolt_deflect(prev_b: Vector3, prev_t: Vector3, cur_b: Vector3, cur_t: Vector3) -> void:
	var tree := get_tree()
	if tree == null:
		return
	var bolts := tree.get_nodes_in_group("blaster_bolts")
	for n in bolts:
		var bolt := n as BlasterBolt
		if bolt == null or not is_instance_valid(bolt) or bolt.team == "jedi":
			continue
		var d_cur := _dist_point_to_segment(bolt.global_position, cur_b, cur_t)
		var d_prev := _dist_point_to_segment(bolt.global_position, prev_b, prev_t)
		var d_min := minf(d_cur, d_prev)
		if d_min <= BLADE_INTERCEPT_RADIUS:
			var hit_pt := _closest_point_on_segment(bolt.global_position, cur_b, cur_t)
			try_physical_deflect_bolt(bolt, hit_pt, current_tip_speed)


## Resolves a physical blade-to-bolt deflection (testable headless).
## Returns "perfect", "block", "guard_break", or "none".
func try_physical_deflect_bolt(bolt: BlasterBolt, hit_pt: Vector3, tip_speed: float) -> String:
	if bolt == null or jedi == null or saber == null or not saber.is_ignited:
		return "none"
	if bolt.team == "jedi":
		return "none"
	var is_flick := tip_speed >= FLICK_DEFLECT_SPEED
	if is_flick:
		# Aimed Perfect Deflect: 0 Force cost!
		var to_shooter := bolt.compute_perfect_return_dir(hit_pt)
		var refl := (-bolt.direction).normalized()
		var out_dir := to_shooter.lerp(refl, 0.28).normalized()
		bolt.deflect(out_dir, jedi, true)
		XRManager.trigger_haptic("right", 0.85, 0.11, 220.0)
		jedi.bolt_deflected.emit("perfect")
		return "perfect"
	# Steady hold block: 10 Force drain, Guard Break when depleted.
	if jedi.force != null and not jedi.force.consume_block_bolt():
		jedi.stun_timer = maxf(jedi.stun_timer, ForceSystem.GUARD_BREAK_STUN)
		AudioManager.play_3d("melee_bash", hit_pt, -1.5)
		VfxManager.spawn_spark_burst(hit_pt, Color(1.0, 0.62, 0.22), 14)
		XRManager.trigger_haptic("right", 0.92, 0.24, 90.0)
		jedi.bolt_deflected.emit("guard_break")
		return "guard_break"
	bolt.deflect(bolt.compute_block_deflect_dir(hit_pt), jedi, false)
	XRManager.trigger_haptic("right", 0.45, 0.08, 160.0)
	jedi.bolt_deflected.emit("block")
	return "block"


static func _closest_point_on_segment(p: Vector3, a: Vector3, b: Vector3) -> Vector3:
	var ab := b - a
	var lsq := ab.length_squared()
	if lsq < 0.000001:
		return a
	return a + ab * clampf((p - a).dot(ab) / lsq, 0.0, 1.0)


static func _dist_point_to_segment(p: Vector3, a: Vector3, b: Vector3) -> float:
	return p.distance_to(_closest_point_on_segment(p, a, b))
