class_name VRLightsaberHandler
extends Node3D
## Vader Immortal VR-style physical lightsaber handler for Order 66 (v1.4.0).
##
## - Right A (ax_button): Toggle lightsaber ignition ON / OFF with haptic ignition pulse.
## - 2-hand pommel grip: bringing Left Hand near lower hilt + Left Grip locks coaxial two-hand aim.
## - Rig-space controller velocity slashing (0 Force cost): running / snap-turning never counts as swinging!
##     tip_speed >= 2.2 m/s -> Light strike (34 dmg)
##     tip_speed >= 4.8 m/s -> Heavy strike (120 dmg, 1-hit kill)
## - Swept segment-to-segment bolt deflection (registered in group "vr_blades"):
##     contact_speed >= 2.0 m/s AND swinging into bolt -> Perfect Deflect (0 Force, physical reflection + 30 deg assist)
##     steady blade -> Block (10 Force drain, 15 deg assist; Guard Break when Force depleted)

const LIGHT_SWING_SPEED := 2.2
const HEAVY_SWING_SPEED := 4.8
const SWING_STOP_SPEED := 1.3
const FLICK_DEFLECT_SPEED := 2.0
const FLICK_TOWARD_DOT := 0.25
const BLADE_INTERCEPT_RADIUS := 0.12
const TWO_HAND_GRAB_RADIUS := 0.22
const GRIP_HOLD_THRESHOLD := 0.65
const VELOCITY_SMOOTH_RATE := 25.0

var jedi: JediController = null
var saber: Lightsaber = null
var right_ctrl: XRController3D = null
var left_ctrl: XRController3D = null
var xr_origin: XROrigin3D = null
var weapon_mount: Node3D = null

var is_two_handed: bool = false
var current_tip_speed: float = 0.0
var _smoothed_tip_vel: Vector3 = Vector3.ZERO
var _smoothed_base_vel: Vector3 = Vector3.ZERO

var _prev_tip: Vector3 = Vector3.ZERO
var _prev_base: Vector3 = Vector3.ZERO
var _prev_tip_local: Vector3 = Vector3.ZERO
var _prev_base_local: Vector3 = Vector3.ZERO
var _has_prev: bool = false
var _last_swing_audio_t: float = 0.0
var _default_mount_xf: Transform3D = Transform3D.IDENTITY


func setup(jedi_node: JediController, right_c: XRController3D, left_c: XRController3D, mount: Node3D, origin: XROrigin3D = null) -> void:
	jedi = jedi_node
	saber = jedi_node.lightsaber if jedi_node != null else null
	right_ctrl = right_c
	left_ctrl = left_c
	weapon_mount = mount
	xr_origin = origin
	_has_prev = false
	_smoothed_tip_vel = Vector3.ZERO
	_smoothed_base_vel = Vector3.ZERO
	add_to_group("vr_blades")
	if saber != null:
		saber.vr_physical_mode = true
		saber.add_to_group("fpv_visible")
	if right_ctrl != null and not right_ctrl.button_pressed.is_connected(_on_right_button_pressed):
		right_ctrl.button_pressed.connect(_on_right_button_pressed)


func teardown() -> void:
	if is_in_group("vr_blades"):
		remove_from_group("vr_blades")
	if right_ctrl != null and is_instance_valid(right_ctrl) and right_ctrl.button_pressed.is_connected(_on_right_button_pressed):
		right_ctrl.button_pressed.disconnect(_on_right_button_pressed)
	if saber != null and is_instance_valid(saber):
		saber.vr_physical_mode = false
		saber.set_vr_tip_speed(-1.0)
		saber.end_swing()
	is_two_handed = false


func _input_blocked() -> bool:
	return bool(GameConfig.get("gameplay_input_blocked")) if "gameplay_input_blocked" in GameConfig else false


func _on_right_button_pressed(btn_name: String) -> void:
	if btn_name != "ax_button" or _input_blocked():
		return
	if jedi == null or jedi.is_dead or saber == null:
		return
	saber.toggle_ignition()
	XRManager.trigger_haptic("right", 0.55 if saber.is_ignited else 0.35, 0.14, 140.0)


func get_vr_blade_sweep() -> Dictionary:
	if saber == null or not is_instance_valid(saber) or jedi == null or not is_instance_valid(jedi) or jedi.is_dead:
		return {"ignited": false}
	var cur_b := saber.get_blade_base()
	var cur_t := saber.get_blade_tip()
	return {
		"ignited": saber.is_ignited,
		"jedi": jedi,
		"base": cur_b,
		"tip": cur_t,
		"prev_base": _prev_base if _has_prev else cur_b,
		"prev_tip": _prev_tip if _has_prev else cur_t,
		"radius": BLADE_INTERCEPT_RADIUS,
	}


func on_swept_bolt_hit(bolt: BlasterBolt, hit_pt: Vector3) -> String:
	if bolt == null or saber == null or not saber.is_ignited:
		return "none"
	var b := saber.get_blade_base()
	var t := saber.get_blade_tip()
	var seg := t - b
	var frac := clampf((hit_pt - b).dot(seg) / maxf(seg.length_squared(), 0.0001), 0.0, 1.0)
	var v_c := _smoothed_base_vel.lerp(_smoothed_tip_vel, frac)
	return try_physical_deflect_bolt(bolt, hit_pt, v_c)


func _physics_process(delta: float) -> void:
	if jedi == null or not is_instance_valid(jedi) or jedi.is_dead or saber == null or not is_instance_valid(saber):
		return
	if _input_blocked():
		saber.end_swing()
		return
	_update_two_hand_grip(delta)

	var base := saber.get_blade_base()
	var tip := saber.get_blade_tip()
	var raw_tip_vel := Vector3.ZERO
	var raw_base_vel := Vector3.ZERO
	var used_pose := false
	if xr_origin != null and right_ctrl != null and right_ctrl.has_method("get_pose"):
		var pose: XRPose = right_ctrl.get_pose()
		if pose != null and pose.has_tracking_data:
			var ob := xr_origin.global_basis
			var lin := ob * pose.linear_velocity
			var ang := ob * pose.angular_velocity
			raw_tip_vel = lin + ang.cross(tip - right_ctrl.global_position)
			raw_base_vel = lin + ang.cross(base - right_ctrl.global_position)
			used_pose = true
	if not used_pose and delta > 0.0001:
		var ob2 := xr_origin.global_basis if xr_origin != null else Basis.IDENTITY
		var tip_loc := xr_origin.to_local(tip) if xr_origin != null else tip
		var base_loc := xr_origin.to_local(base) if xr_origin != null else base
		if _has_prev:
			raw_tip_vel = ob2 * ((tip_loc - _prev_tip_local) / delta)
			raw_base_vel = ob2 * ((base_loc - _prev_base_local) / delta)
		_prev_tip_local = tip_loc
		_prev_base_local = base_loc
	elif xr_origin != null:
		_prev_tip_local = xr_origin.to_local(tip)
		_prev_base_local = xr_origin.to_local(base)

	var k := 1.0 - exp(-VELOCITY_SMOOTH_RATE * delta)
	_smoothed_tip_vel = _smoothed_tip_vel.lerp(raw_tip_vel, k)
	_smoothed_base_vel = _smoothed_base_vel.lerp(raw_base_vel, k)
	current_tip_speed = _smoothed_tip_vel.length()
	saber.set_vr_tip_speed(current_tip_speed)

	if saber.is_ignited:
		_tick_velocity_slash(delta)
	else:
		saber.end_swing()

	_prev_base = base
	_prev_tip = tip
	_has_prev = true


func _update_two_hand_grip(delta: float) -> void:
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
			weapon_mount.global_basis = weapon_mount.global_basis.slerp(world_b, 1.0 - exp(-26.0 * delta))
	else:
		weapon_mount.transform = weapon_mount.transform.interpolate_with(_default_mount_xf, 1.0 - exp(-18.0 * delta))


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
			var sfx_name := "saber_swing_light" if kind == "light" else "saber_swing_heavy"
			var pitch := 1.0 + clampf((current_tip_speed - LIGHT_SWING_SPEED) / 10.0, 0.0, 0.3)
			AudioManager.play_3d(sfx_name, saber.get_blade_tip(), -4.0 if kind == "light" else -1.5, 0.04, pitch)
			XRManager.trigger_haptic("right", 0.16 if kind == "light" else 0.34, 0.06)
	else:
		saber.end_swing()


## Resolves a physical blade-to-bolt deflection (testable headless).
## `tip_speed_or_vel` accepts either a Vector3 contact velocity or a scalar float speed (for headless unit tests).
## Returns "perfect", "block", "guard_break", or "none".
func try_physical_deflect_bolt(bolt: BlasterBolt, hit_pt: Vector3, tip_speed_or_vel: Variant) -> String:
	if bolt == null or jedi == null or saber == null or not saber.is_ignited:
		return "none"
	if bolt.team == "jedi" or bolt.was_deflected:
		return "none"
	var d := bolt.direction.normalized() if bolt.direction.length_squared() > 0.0001 else Vector3.BACK
	var v_c := Vector3.ZERO
	var spd := 0.0
	var toward_ok := true
	if tip_speed_or_vel is Vector3:
		v_c = tip_speed_or_vel
		spd = v_c.length()
		toward_ok = spd > 0.01 and v_c.normalized().dot(-d) > FLICK_TOWARD_DOT
	else:
		spd = float(tip_speed_or_vel)
		v_c = -d * spd
		toward_ok = true
	var is_flick := spd >= FLICK_DEFLECT_SPEED and toward_ok

	var a := (saber.get_blade_tip() - saber.get_blade_base())
	a = a.normalized() if a.length_squared() > 0.0001 else Vector3.UP
	var perp := -d - a * (-d).dot(a)
	var n := perp.normalized() if perp.length_squared() > 0.0001 else -d
	var reflected := d - 2.0 * d.dot(n) * n
	var phys_dir := (reflected * 46.0 + v_c * 0.6).normalized()
	if phys_dir.length_squared() < 0.0001:
		phys_dir = -d

	if is_flick:
		var out_dir := _apply_aim_assist(hit_pt, phys_dir, 30.0, 1.0, bolt)
		bolt.deflect(out_dir, jedi, true)
		XRManager.trigger_haptic("right", 0.85, 0.11, 220.0)
		jedi.bolt_deflected.emit("perfect")
		return "perfect"
	# P2-5: Guard break fires at most once per bolt.
	if bolt.has_meta("vr_gb"):
		return "none"
	if jedi.force != null and not jedi.force.consume_block_bolt():
		bolt.set_meta("vr_gb", true)
		jedi.stun_timer = maxf(jedi.stun_timer, ForceSystem.GUARD_BREAK_STUN)
		AudioManager.play_3d("melee_bash", hit_pt, -1.5)
		VfxManager.spawn_spark_burst(hit_pt, Color(1.0, 0.62, 0.22), 14, n, 45.0)
		XRManager.trigger_haptic("right", 0.92, 0.24, 90.0)
		jedi.bolt_deflected.emit("guard_break")
		return "guard_break"
	var blk_dir := _apply_aim_assist(hit_pt, phys_dir, 15.0, 0.7, bolt)
	bolt.deflect(blk_dir, jedi, false)
	XRManager.trigger_haptic("right", 0.45, 0.08, 160.0)
	jedi.bolt_deflected.emit("block")
	return "block"


func _apply_aim_assist(hit_pt: Vector3, phys_dir: Vector3, cone_deg: float, weight: float, bolt: BlasterBolt) -> Vector3:
	if not is_inside_tree():
		return phys_dir
	var cos_cone := cos(deg_to_rad(cone_deg))
	var best_dir := Vector3.ZERO
	var best_dot := cos_cone
	var tree := get_tree()
	if tree != null:
		for n in tree.get_nodes_in_group("trooper"):
			var c := n as CharacterBase
			if c == null or c.is_dead or c.team == "jedi":
				continue
			var to := c.get_chest_position() - hit_pt
			var lsq := to.length_squared()
			if lsq < 0.25 or lsq > 4900.0:
				continue
			var nd := to / sqrt(lsq)
			var dt := nd.dot(phys_dir)
			if dt > best_dot:
				best_dot = dt
				best_dir = nd
	if best_dir != Vector3.ZERO:
		return phys_dir.lerp(best_dir, weight).normalized()
	if weight >= 0.99 and bolt != null:
		var cand := bolt.compute_perfect_return_dir(hit_pt)
		if cand.dot(phys_dir) > cos_cone:
			return cand
	return phys_dir


static func _closest_point_on_segment(p: Vector3, a: Vector3, b: Vector3) -> Vector3:
	var ab := b - a
	var lsq := ab.length_squared()
	if lsq < 0.000001:
		return a
	return a + ab * clampf((p - a).dot(ab) / lsq, 0.0, 1.0)
