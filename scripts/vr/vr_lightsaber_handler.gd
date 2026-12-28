class_name VRLightsaberHandler
extends Node3D
## Vader Immortal VR-style physical lightsaber handler for Order 66 (v1.8.0).
##
## - Dominant A (ax_button): Toggle lightsaber ignition ON / OFF with haptic ignition pulse.
## - 2-hand pommel grip with hysteresis (0.22 m enter / 0.34 m exit, grip 0.65 / 0.35).
## - Rig-space controller velocity slashing (0 Force cost), using unclipped tip for velocity
##   and finite-difference fallback whenever two-handing or pose velocity is unavailable.
##     tip_speed >= 2.2 m/s (with >= 0.18 m arc gate) -> Light strike (34 dmg)
##     tip_speed >= 4.8 m/s (4.0 m/s two-handed)     -> Heavy strike (120 dmg, 1-hit kill)
##     axial thrust >= 1.35 m/s (0.14 m gate)        -> Stab strike (120 dmg, 1-hit kill)
## - Swept segment-to-segment bolt deflection (registered in group "vr_blades"):
##     Flick (speed >= 2.0 m/s & dot > -0.15) -> Perfect Deflect (0 Force, 28 deg aim assist)
##     Steady blade -> Off-angle Block (10 Force drain, zero lethal return aim-assist)

const LIGHT_SWING_SPEED := 2.2
const HEAVY_SWING_SPEED := 4.8
const HEAVY_SWING_SPEED_2H := 4.0
const SWING_STOP_SPEED := 1.3
const AXIAL_STAB_SPEED := 1.35
const SWING_ARC_GATE := 0.18
const STAB_THRUST_GATE := 0.14
const FLICK_DEFLECT_SPEED := 1.25
const FLICK_ANGULAR_SPEED := 3.4
const FLICK_TOWARD_DOT := -0.30
const BLADE_INTERCEPT_RADIUS := 0.22
const BLADE_INTERCEPT_RADIUS_2H := 0.26
const BLADE_INTERCEPT_RADIUS_SWING := 0.30
const HILT_GUARD_EXTEND := 0.08
const BODY_GUARD_FORGIVENESS_RADIUS := 0.42
const REFLEX_TRAIL_MAX_AGE := 0.09
const AIM_ASSIST_CONE_PERFECT_DEG := 32.0
const AIM_ASSIST_CONE_BLOCK_DEG := 22.0
const VR_AIMED_BLOCK_SPEED := 46.0
const VR_AIMED_BLOCK_DAMAGE := 65.0
const TWO_HAND_GRAB_RADIUS := 0.22
const TWO_HAND_EXIT_RADIUS := 0.34
const GRIP_HOLD_THRESHOLD := 0.65
const GRIP_EXIT_THRESHOLD := 0.35
const VELOCITY_SMOOTH_RATE := 25.0
const BELT_HOLSTER_Y_OFFSET := -0.62
const BELT_HOLSTER_RADIUS := 0.30
const FORCE_RECALL_MIN_SPEED := 1.35
const VR_SABER_THROW_MIN_SPEED := 2.2
const VR_SABER_THROW_FORCE_COST := 25.0

var jedi: JediController = null
var saber: Lightsaber = null
var right_ctrl: XRController3D = null
var left_ctrl: XRController3D = null
var xr_origin: XROrigin3D = null
var xr_cam: XRCamera3D = null
var weapon_mount: Node3D = null
var hand_side: String = "right"
var off_hand_side: String = "left"
var off_hand_vis: VRHandVisual = null

var is_two_handed: bool = false
var is_holstered: bool = false
var _two_hand_toggle_locked: bool = false
var _off_two_hand_prev: bool = false
var _dom_ctrl_all_left: XRController3D = null
var _dom_ctrl_all_right: XRController3D = null
var current_tip_speed: float = 0.0
var _current_axial_speed: float = 0.0
var _current_angular_speed: float = 0.0
var _smoothed_tip_vel: Vector3 = Vector3.ZERO
var _smoothed_base_vel: Vector3 = Vector3.ZERO
var _recent_sweeps: Array[Dictionary] = []
var _prev_blade_axis: Vector3 = Vector3.UP
var _dom_grip_prev: bool = false
var _holster_cd: float = 0.0
var _prev_dom_hand_local: Vector3 = Vector3.ZERO
var _has_prev_dom_hand: bool = false
var _in_belt_zone_prev: bool = false

var _prev_tip: Vector3 = Vector3.ZERO
var _prev_base: Vector3 = Vector3.ZERO
var _prev_tip_local: Vector3 = Vector3.ZERO
var _prev_base_local: Vector3 = Vector3.ZERO
var _has_prev: bool = false
var _last_swing_audio_t: float = 0.0
var _swing_haptic_cd: float = 0.0
var _swing_arc_dist: float = 0.0
var _axial_thrust_dist: float = 0.0
var _default_mount_xf: Transform3D = Transform3D.IDENTITY


func setup(jedi_node: JediController, right_c: XRController3D, left_c: XRController3D, mount: Node3D, origin: XROrigin3D = null, dom_side: String = "right", off_vis: VRHandVisual = null, cam: XRCamera3D = null) -> void:
	jedi = jedi_node
	saber = jedi_node.lightsaber if jedi_node != null else null
	right_ctrl = right_c
	left_ctrl = left_c
	weapon_mount = mount
	xr_origin = origin
	xr_cam = cam
	hand_side = dom_side if dom_side in ["left", "right"] else "right"
	off_hand_side = "left" if hand_side == "right" else "right"
	off_hand_vis = off_vis
	_has_prev = false
	_has_prev_dom_hand = false
	is_holstered = false
	is_two_handed = false
	_two_hand_toggle_locked = false
	_off_two_hand_prev = false
	_dom_ctrl_all_left = left_c if hand_side == "right" else right_c
	_dom_ctrl_all_right = right_c if hand_side == "right" else left_c
	_smoothed_tip_vel = Vector3.ZERO
	_smoothed_base_vel = Vector3.ZERO
	_current_angular_speed = 0.0
	_recent_sweeps.clear()
	_prev_blade_axis = Vector3.UP
	_swing_arc_dist = 0.0
	_axial_thrust_dist = 0.0
	_default_mount_xf = Transform3D(Basis.from_euler(Vector3(deg_to_rad(GameConfig.vr_saber_pitch_deg), 0.0, 0.0)), Vector3.ZERO)
	add_to_group("vr_blades")
	if saber != null:
		saber.vr_physical_mode = true
		saber.visible = true
		if saber.has_method("set_hero_detail_mode"):
			saber.call("set_hero_detail_mode", true)
		saber.add_to_group("fpv_visible")
	if right_ctrl != null and not right_ctrl.button_pressed.is_connected(_on_dom_button_pressed):
		right_ctrl.button_pressed.connect(_on_dom_button_pressed)
	if left_ctrl != null and not left_ctrl.button_pressed.is_connected(_on_off_button_pressed):
		left_ctrl.button_pressed.connect(_on_off_button_pressed)


func teardown() -> void:
	if is_in_group("vr_blades"):
		remove_from_group("vr_blades")
	if right_ctrl != null and is_instance_valid(right_ctrl) and right_ctrl.button_pressed.is_connected(_on_dom_button_pressed):
		right_ctrl.button_pressed.disconnect(_on_dom_button_pressed)
	if left_ctrl != null and is_instance_valid(left_ctrl) and left_ctrl.button_pressed.is_connected(_on_off_button_pressed):
		left_ctrl.button_pressed.disconnect(_on_off_button_pressed)
	if saber != null and is_instance_valid(saber):
		saber.vr_physical_mode = false
		saber.visible = true
		saber.set_vr_tip_speed(-1.0)
		saber.set_vr_swing_velocity(Vector3.ZERO)
		saber.end_swing()
	is_two_handed = false
	_two_hand_toggle_locked = false
	is_holstered = false


func _input_blocked() -> bool:
	return bool(GameConfig.get("gameplay_input_blocked")) if "gameplay_input_blocked" in GameConfig else false


func _on_dom_button_pressed(btn_name: String) -> void:
	_handle_saber_button(hand_side, btn_name)


func _on_off_button_pressed(btn_name: String) -> void:
	_handle_saber_button(off_hand_side, btn_name)


func _handle_saber_button(side: String, btn_name: String) -> void:
	if _input_blocked() or jedi == null or jedi.is_dead or saber == null:
		return
	if GameConfig.matches_vr_button("vr_saber_ignite", side, btn_name, hand_side):
		if is_holstered:
			set_holstered(false, true)
		saber.toggle_ignition()
		XRManager.trigger_haptic(hand_side, 0.55 if saber.is_ignited else 0.35, 0.14, 140.0)


func set_holstered(holstered: bool, force_recall_sfx: bool = false) -> void:
	if is_holstered == holstered:
		return
	is_holstered = holstered
	if saber != null and is_instance_valid(saber):
		if holstered and saber.is_ignited:
			saber.retract()
		saber.visible = not holstered
		if holstered:
			saber.end_swing()
	if holstered:
		is_two_handed = false
		AudioManager.play_3d("weapon_swap", right_ctrl.global_position if right_ctrl != null else jedi.global_position, -7.0)
		XRManager.trigger_haptic(hand_side, 0.34, 0.055, 165.0)
	else:
		var pos := right_ctrl.global_position if right_ctrl != null else jedi.global_position
		AudioManager.play_3d("force_pull" if force_recall_sfx else "weapon_swap", pos, -5.5 if force_recall_sfx else -6.5)
		XRManager.trigger_haptic(hand_side, 0.52 if force_recall_sfx else 0.38, 0.075, 190.0)


## Pure testable helper: true when dominant hand is at the Jedi belt lightsaber clip.
static func evaluate_belt_holster_zone(head_pos: Vector3, head_right: Vector3, hand_pos: Vector3, dom_side_sign: float = 1.0) -> bool:
	var right := Vector3(head_right.x, 0.0, head_right.z)
	right = right.normalized() if right.length_squared() > 0.0001 else Vector3.RIGHT
	var side := 1.0 if dom_side_sign >= 0.0 else -1.0
	var belt_anchor := head_pos + Vector3(0.0, BELT_HOLSTER_Y_OFFSET, 0.0) + right * (0.20 * side)
	return hand_pos.distance_to(belt_anchor) <= BELT_HOLSTER_RADIUS


## Pure testable helper: true when flicking an empty dominant hand with Grip recalls the holstered hilt.
static func evaluate_force_saber_recall(hand_vel_world: Vector3, holstered: bool, grip_held: bool) -> bool:
	return holstered and grip_held and hand_vel_world.length() >= FORCE_RECALL_MIN_SPEED and hand_vel_world.y >= 0.35


## Pure testable helper: true when releasing Grip with Trigger held during a brisk forward VR throw.
static func evaluate_vr_saber_throw(hand_vel_world: Vector3, ignited: bool, trigger_held: bool, grip_just_released: bool) -> bool:
	return ignited and trigger_held and grip_just_released and hand_vel_world.length() >= VR_SABER_THROW_MIN_SPEED


## Physically throws the ignited VR lightsaber along hand velocity (25 Force, boomerang return).
func try_vr_saber_throw(hand_vel_world: Vector3) -> bool:
	if jedi == null or saber == null or not saber.is_ignited or saber.is_thrown() or is_holstered:
		return false
	if hand_vel_world.length() < VR_SABER_THROW_MIN_SPEED:
		return false
	if jedi.force != null and not jedi.force.spend(VR_SABER_THROW_FORCE_COST):
		return false
	var dir := hand_vel_world.normalized()
	var origin := saber.global_position + dir * 0.25
	var spd := clampf(hand_vel_world.length() * 4.5, 16.0, 24.0)
	if saber.launch_throw(origin, dir, 18.0, spd):
		is_two_handed = false
		XRManager.trigger_haptic(hand_side, 0.78, 0.11, 180.0)
		return true
	return false


func get_vr_blade_sweep() -> Dictionary:
	if saber == null or not is_instance_valid(saber) or jedi == null or not is_instance_valid(jedi) or jedi.is_dead:
		return {"ignited": false}
	var raw_b := saber.get_blade_base()
	var cur_t := saber.get_blade_tip()
	var axis := (cur_t - raw_b).normalized() if cur_t.distance_squared_to(raw_b) > 0.0001 else Vector3.UP
	# Extend virtual intercept base slightly into emitter guard so bolts grazing knuckles/hilt are cleanly deflected.
	var cur_b := raw_b - axis * HILT_GUARD_EXTEND
	var p_b := (_prev_base - axis * HILT_GUARD_EXTEND) if _has_prev else cur_b
	var p_t := _prev_tip if _has_prev else cur_t
	var dyn_radius := BLADE_INTERCEPT_RADIUS
	if current_tip_speed >= FLICK_DEFLECT_SPEED * 0.75 or _current_angular_speed >= FLICK_ANGULAR_SPEED * 0.75:
		dyn_radius = BLADE_INTERCEPT_RADIUS_SWING
	elif is_two_handed:
		dyn_radius = BLADE_INTERCEPT_RADIUS_2H
	return {
		"ignited": saber.is_ignited,
		"jedi": jedi,
		"base": cur_b,
		"tip": cur_t,
		"prev_base": p_b,
		"prev_tip": p_t,
		"radius": dyn_radius,
		"body_guard_radius": BODY_GUARD_FORGIVENESS_RADIUS,
		"recent_sweeps": _recent_sweeps,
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
	_default_mount_xf = Transform3D(Basis.from_euler(Vector3(deg_to_rad(GameConfig.vr_saber_pitch_deg), 0.0, 0.0)), Vector3.ZERO)
	_holster_cd = maxf(0.0, _holster_cd - delta)
	_tick_belt_holster_and_recall(delta)
	if saber.is_thrown():
		# Squeezing dominant Grip recalls an airborne VR lightsaber straight back to your palm!
		var dom_g := GameConfig.get_vr_action_analog("vr_saber_holster", _dom_ctrl_all_left, _dom_ctrl_all_right, hand_side)
		if dom_g >= GRIP_HOLD_THRESHOLD and not _dom_grip_prev:
			saber.recall_throw()
			XRManager.trigger_haptic(hand_side, 0.44, 0.06, 165.0)
		_dom_grip_prev = dom_g >= GRIP_HOLD_THRESHOLD
		return
	if is_holstered:
		saber.end_swing()
		return
	_update_two_hand_grip(delta)

	var base := saber.get_blade_base()
	var tip := saber.get_unclipped_blade_tip()
	var raw_tip_vel := Vector3.ZERO
	var raw_base_vel := Vector3.ZERO
	var used_pose := false
	if (not is_two_handed) and xr_origin != null and right_ctrl != null and right_ctrl.has_method("get_pose"):
		var pose: XRPose = right_ctrl.get_pose()
		if pose != null and pose.has_tracking_data and (pose.linear_velocity.length_squared() > 0.0001 or pose.angular_velocity.length_squared() > 0.0001):
			var ob := xr_origin.global_basis
			var lin := ob * pose.linear_velocity
			var ang := ob * pose.angular_velocity
			raw_tip_vel = lin + ang.cross(tip - right_ctrl.global_position)
			raw_base_vel = lin + ang.cross(base - right_ctrl.global_position)
			used_pose = true

	var tip_loc := xr_origin.to_local(tip) if xr_origin != null else tip
	var base_loc := xr_origin.to_local(base) if xr_origin != null else base
	if not used_pose and delta > 0.0001:
		var ob2 := xr_origin.global_basis if xr_origin != null else Basis.IDENTITY
		if _has_prev:
			raw_tip_vel = ob2 * ((tip_loc - _prev_tip_local) / delta)
			raw_base_vel = ob2 * ((base_loc - _prev_base_local) / delta)
	_prev_tip_local = tip_loc
	_prev_base_local = base_loc

	var k := 1.0 - exp(-VELOCITY_SMOOTH_RATE * delta)
	_smoothed_tip_vel = _smoothed_tip_vel.lerp(raw_tip_vel, k)
	_smoothed_base_vel = _smoothed_base_vel.lerp(raw_base_vel, k)
	current_tip_speed = _smoothed_tip_vel.length()
	var blade_axis := (tip - base).normalized() if tip.distance_squared_to(base) > 0.0001 else Vector3.UP
	_current_axial_speed = _smoothed_tip_vel.dot(blade_axis)
	if _has_prev and delta > 0.0001:
		var ang_rate := _prev_blade_axis.angle_to(blade_axis) / delta
		_current_angular_speed = lerpf(_current_angular_speed, ang_rate, k)
	else:
		_current_angular_speed = 0.0
	_prev_blade_axis = blade_axis

	if _has_prev:
		var step_dist := (tip - _prev_tip).length()
		var axial_step := maxf(0.0, (tip - _prev_tip).dot(blade_axis))
		if current_tip_speed >= SWING_STOP_SPEED:
			_swing_arc_dist = minf(1.5, _swing_arc_dist + step_dist)
		else:
			_swing_arc_dist = maxf(0.0, _swing_arc_dist - delta * 2.2)
		if _current_axial_speed >= 0.65:
			_axial_thrust_dist = minf(0.8, _axial_thrust_dist + axial_step)
		else:
			_axial_thrust_dist = maxf(0.0, _axial_thrust_dist - delta * 1.8)

	saber.set_vr_tip_speed(current_tip_speed)
	saber.set_vr_swing_velocity(_smoothed_tip_vel)

	if saber.is_ignited:
		_tick_velocity_slash(delta)
	else:
		saber.end_swing()

	_prev_base = base
	_prev_tip = tip
	_has_prev = true
	# Maintain a brief 90 ms swept reflex trail so crisp wrist flicks never miss incoming bolts by 1 frame.
	var now_s := Time.get_ticks_msec() * 0.001
	var ext_b := base - blade_axis * HILT_GUARD_EXTEND
	_recent_sweeps.append({"base": ext_b, "tip": tip, "t": now_s})
	while _recent_sweeps.size() > 4 or (_recent_sweeps.size() > 1 and (now_s - float(_recent_sweeps[0]["t"])) > REFLEX_TRAIL_MAX_AGE):
		_recent_sweeps.pop_front()


## Pure testable helper: persistent hold mode keeps saber in hand with ZERO buttons pressed!
static func is_persistent_grip_active(grip_mode: String = "") -> bool:
	var mode := grip_mode if not grip_mode.is_empty() else (GameConfig.vr_saber_grip_mode if GameConfig != null else "persistent")
	return mode != "hold_grip"


## Computes exact world-space lower-pommel grip Transform3D (BOTH position & hilt-aligned rotation!)
## so the off-hand palm faces INWARD and wraps 360 deg around the lower lightsaber hilt during 2H combat.
func get_two_hand_off_palm_transform() -> Transform3D:
	if saber == null or not is_instance_valid(saber):
		return Transform3D.IDENTITY
	var sb := saber.global_basis.orthonormalized()
	var pommel_pos := saber.global_position - sb.y * 0.095
	# Both left & right vr_hand_*.glb share the exact same canonical hilt frame (+Y = thumb/blade axis,
	# -Z = fingers forward, +X = right dorsal / left palm), so keeping sb with a subtle natural forearm
	# angle around the hilt axis locks the left palm flush against the lower sleeve & pommel!
	var yaw_nudge := deg_to_rad(18.0) if off_hand_side == "left" else deg_to_rad(-18.0)
	var hand_b := (sb * Basis(Vector3.UP, yaw_nudge)).orthonormalized()
	return Transform3D(hand_b, pommel_pos)


func _tick_belt_holster_and_recall(delta: float) -> void:
	if right_ctrl == null or jedi == null or saber == null:
		return
	var dom_grip_val := GameConfig.get_vr_action_analog("vr_saber_holster", _dom_ctrl_all_left, _dom_ctrl_all_right, hand_side)
	var dom_grip := dom_grip_val >= GRIP_HOLD_THRESHOLD
	var dom_loc := xr_origin.to_local(right_ctrl.global_position) if (xr_origin != null and xr_origin.is_inside_tree()) else right_ctrl.position
	var ob := xr_origin.global_basis if (xr_origin != null and xr_origin.is_inside_tree()) else Basis.IDENTITY
	var hand_vel_w := Vector3.ZERO
	if _has_prev_dom_hand and delta > 0.0001:
		hand_vel_w = ob * ((dom_loc - _prev_dom_hand_local) / delta)
	_prev_dom_hand_local = dom_loc
	_has_prev_dom_hand = true

	var head_p := xr_cam.global_position if (xr_cam != null and xr_cam.is_inside_tree()) else jedi.global_position + Vector3.UP * 1.62
	var head_r := xr_cam.global_basis.x if (xr_cam != null and xr_cam.is_inside_tree()) else jedi.global_basis.x
	var dom_sign := 1.0 if hand_side == "right" else -1.0
	var in_belt := evaluate_belt_holster_zone(head_p, head_r, right_ctrl.global_position, dom_sign)
	if in_belt and not _in_belt_zone_prev and (is_holstered or not saber.is_ignited):
		XRManager.trigger_haptic(hand_side, 0.12, 0.02, 170.0)
	_in_belt_zone_prev = in_belt

	# VR Physical Saber Throw: hold dominant Trigger + release Grip while throwing forward >= 2.2 m/s!
	var dom_trig := right_ctrl.get_float("trigger") >= 0.55
	if not is_holstered and not saber.is_thrown() and evaluate_vr_saber_throw(hand_vel_w, saber.is_ignited, dom_trig, (not dom_grip and _dom_grip_prev)):
		if try_vr_saber_throw(hand_vel_w):
			_dom_grip_prev = dom_grip
			return
	# Optional "hold_grip" mode: releasing dominant grip auto-holsters; default "persistent" mode
	# holds the saber effortlessly with ZERO buttons pressed until explicitly clipped to the belt!
	if not is_persistent_grip_active():
		if not is_holstered and not dom_grip and _dom_grip_prev and not saber.is_ignited and _holster_cd <= 0.0:
			set_holstered(true, false)
			_holster_cd = 0.35

	if _holster_cd <= 0.0:
		if is_holstered:
			if in_belt and dom_grip and not _dom_grip_prev:
				set_holstered(false, false)
				_holster_cd = 0.40
			elif evaluate_force_saber_recall(hand_vel_w, true, dom_grip):
				set_holstered(false, true)
				_holster_cd = 0.45
		elif not saber.is_ignited and in_belt and dom_grip and not _dom_grip_prev:
			set_holstered(true, false)
			_holster_cd = 0.40
	_dom_grip_prev = dom_grip


func _update_two_hand_grip(delta: float) -> void:
	if weapon_mount == null or right_ctrl == null or left_ctrl == null or saber == null:
		return
	var off_grip := GameConfig.get_vr_action_analog("vr_saber_two_hand", _dom_ctrl_all_left, _dom_ctrl_all_right, hand_side)
	var pommel_pos := saber.global_position - saber.global_basis.y * 0.105
	var dist := left_ctrl.global_position.distance_to(pommel_pos)
	var radius := TWO_HAND_EXIT_RADIUS if is_two_handed else TWO_HAND_GRAB_RADIUS
	var toggle_mode := GameConfig.vr_two_hand_mode == "toggle"
	var off_down := off_grip >= (GRIP_EXIT_THRESHOLD if is_two_handed else GRIP_HOLD_THRESHOLD)
	var can_two := false
	if toggle_mode:
		if off_down and not _off_two_hand_prev:
			if _two_hand_toggle_locked:
				_two_hand_toggle_locked = false
			elif dist <= TWO_HAND_GRAB_RADIUS:
				_two_hand_toggle_locked = true
		if _two_hand_toggle_locked and dist > TWO_HAND_EXIT_RADIUS * 1.45:
			_two_hand_toggle_locked = false
		can_two = _two_hand_toggle_locked
	else:
		_two_hand_toggle_locked = false
		can_two = off_down and dist <= radius
	_off_two_hand_prev = off_down
	if jedi.force != null and jedi.force.is_grabbing():
		can_two = false
		_two_hand_toggle_locked = false
	if can_two != is_two_handed:
		is_two_handed = can_two
		if is_two_handed:
			XRManager.trigger_haptic(off_hand_side, 0.36, 0.06, 155.0)
			XRManager.trigger_haptic(hand_side, 0.24, 0.045, 155.0)
	# Physical blade-on-wall melting drag resistance slows mount response slightly while carving stone/metal
	var wall_drag_mult := 0.42 if (saber != null and saber.is_wall_melting()) else 1.0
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
			weapon_mount.global_basis = weapon_mount.global_basis.slerp(world_b, 1.0 - exp(-26.0 * wall_drag_mult * delta))
	else:
		weapon_mount.transform = weapon_mount.transform.interpolate_with(_default_mount_xf, 1.0 - exp(-18.0 * wall_drag_mult * delta))


## Pure evaluation helper for controller-velocity slashing (0 Force cost).
## Returns {"active": bool, "damage": float, "kind": String, "knockback": float}.
static func evaluate_vr_swing_damage(tip_speed: float, was_swinging: bool = false, is_two_handed_grip: bool = false, axial_speed: float = 0.0) -> Dictionary:
	if axial_speed >= AXIAL_STAB_SPEED and axial_speed >= tip_speed * 0.65:
		return {"active": true, "damage": Lightsaber.STAB_DAMAGE, "kind": "stab", "knockback": 2.2}
	var heavy_thresh := HEAVY_SWING_SPEED_2H if is_two_handed_grip else HEAVY_SWING_SPEED
	if tip_speed >= heavy_thresh:
		return {"active": true, "damage": Lightsaber.HEAVY_DAMAGE, "kind": "heavy", "knockback": 8.6}
	if tip_speed >= LIGHT_SWING_SPEED:
		return {"active": true, "damage": Lightsaber.LIGHT_DAMAGE, "kind": "light", "knockback": 4.4}
	if was_swinging and tip_speed >= SWING_STOP_SPEED:
		return {"active": true, "damage": Lightsaber.LIGHT_DAMAGE, "kind": "light", "knockback": 3.4}
	return {"active": false, "damage": 0.0, "kind": "none", "knockback": 0.0}


func _tick_velocity_slash(delta: float) -> void:
	_last_swing_audio_t = maxf(0.0, _last_swing_audio_t - delta)
	_swing_haptic_cd = maxf(0.0, _swing_haptic_cd - delta)
	var was_sw := saber.is_swinging()
	var eval := evaluate_vr_swing_damage(current_tip_speed, was_sw, is_two_handed, _current_axial_speed)
	var act := bool(eval["active"])
	if act and not was_sw:
		var kind_check := str(eval["kind"])
		if kind_check == "stab":
			act = _axial_thrust_dist >= STAB_THRUST_GATE
		else:
			act = _swing_arc_dist >= SWING_ARC_GATE
	if act:
		var kind := str(eval["kind"])
		saber.vr_update_swing(true, float(eval["damage"]), kind, float(eval["knockback"]))
		if _last_swing_audio_t <= 0.0:
			_last_swing_audio_t = 0.24 if kind == "light" else 0.34
			var sfx_name := "saber_swing_light" if kind == "light" else "saber_swing_heavy"
			var pitch := 1.0 + clampf((current_tip_speed - LIGHT_SWING_SPEED) / 10.0, 0.0, 0.3)
			AudioManager.play_3d(sfx_name, saber.get_blade_tip(), -4.0 if kind == "light" else -1.5, 0.04, pitch)
			if jedi.has_method("broadcast_vr_saber_swing"):
				jedi.call("broadcast_vr_saber_swing", kind, saber.get_blade_tip(), pitch)
		if current_tip_speed >= LIGHT_SWING_SPEED and _swing_haptic_cd <= 0.0:
			_swing_haptic_cd = 0.075
			var h_amp := clampf((current_tip_speed - LIGHT_SWING_SPEED) * 0.08 + 0.10, 0.10, 0.34)
			XRManager.trigger_haptic(hand_side, h_amp, 0.055, 130.0)
			if is_two_handed:
				XRManager.trigger_haptic(off_hand_side, h_amp * 0.72, 0.055, 130.0)
	else:
		saber.end_swing()


## Physical melee parry/block for Trooper rifle-butt bashes against an ignited VR lightsaber.
func try_block_melee(attacker: Node3D, _damage: float, _knockback: Vector3) -> String:
	if jedi == null or saber == null or not saber.is_ignited or jedi.is_dead:
		return "none"
	var mid := jedi.global_position + Vector3.UP * 1.15
	if attacker != null:
		mid = (mid + attacker.global_position + Vector3.UP * 1.15) * 0.5
	var cp := _closest_point_on_segment(mid, saber.get_blade_base(), saber.get_blade_tip())
	if cp.distance_to(mid) > 0.78:
		return "none"
	if current_tip_speed >= 1.6:
		AudioManager.play_3d(AudioManager.pick_saber_clash_sfx(), cp, -1.0)
		VfxManager.spawn_spark_burst(cp, Color(0.85, 0.95, 1.0), 16)
		XRManager.trigger_haptic(hand_side, 0.88, 0.10, 200.0)
		if is_two_handed:
			XRManager.trigger_haptic(off_hand_side, 0.65, 0.09, 200.0)
		jedi.bolt_deflected.emit("perfect")
		return "perfect"
	if jedi.force != null and not jedi.force.consume_block_bolt():
		jedi.stun_timer = maxf(jedi.stun_timer, ForceSystem.GUARD_BREAK_STUN)
		AudioManager.play_3d("melee_bash", cp, -1.5)
		VfxManager.spawn_spark_burst(cp, Color(1.0, 0.62, 0.22), 14)
		XRManager.trigger_haptic(hand_side, 0.92, 0.22, 90.0)
		jedi.bolt_deflected.emit("guard_break")
		return "none"
	AudioManager.play_3d(AudioManager.pick_saber_clash_sfx(), cp, -3.0)
	VfxManager.spawn_spark_burst(cp, Color(1.0, 0.85, 0.55), 11)
	XRManager.trigger_haptic(hand_side, 0.52, 0.08, 160.0)
	if is_two_handed:
		XRManager.trigger_haptic(off_hand_side, 0.36, 0.07, 160.0)
	jedi.bolt_deflected.emit("block")
	return "block"


## Pure, unit-testable VR directional aiming math:
## Lets the VR player intuitively SEND deflected bolts where they angle, tilt, or flick their blade!
## Combines:
##   1. Blade facing normal (`saber_forward` projected perpendicular to blade axis, oriented away from player)
##   2. Physical mirror reflection across the blade plane
##   3. Active wrist-flick / swing velocity steering (bat bolts left, right, or upward!)
##   4. Gentle HMD gaze stabilizer (16%) ONLY when blade already faces within 35 deg of look direction
static func compute_vr_aimed_deflect_dir(
	incoming_bolt_dir: Vector3,
	blade_base: Vector3,
	blade_tip: Vector3,
	saber_forward: Vector3,
	contact_vel: Vector3 = Vector3.ZERO,
	head_forward: Vector3 = Vector3.ZERO
) -> Vector3:
	var d := incoming_bolt_dir.normalized() if incoming_bolt_dir.length_squared() > 0.0001 else Vector3.BACK
	var a := (blade_tip - blade_base)
	a = a.normalized() if a.length_squared() > 0.0001 else Vector3.UP

	var fwd_ref := -d
	if head_forward.length_squared() > 0.0001:
		var hf := head_forward.normalized()
		if hf.dot(-d) > -0.15:
			fwd_ref = (hf * 0.65 + (-d) * 0.35).normalized()

	# Physical reflection across the blade plane normal
	var perp := -d - a * (-d).dot(a)
	var n_plane := perp.normalized() if perp.length_squared() > 0.0001 else -d
	var reflected := (d - 2.0 * d.dot(n_plane) * n_plane).normalized()

	# True hilt/blade facing vector: angling or rotating your wrist directly steers where the shot goes!
	var face_dir := reflected
	if saber_forward.length_squared() > 0.0001:
		var sf := saber_forward.normalized()
		var f_perp := sf - a * sf.dot(a)
		if f_perp.length_squared() > 0.001:
			face_dir = f_perp.normalized()
			if face_dir.dot(fwd_ref) < 0.0:
				face_dir = -face_dir

	var aim_dir := (face_dir * 0.68 + reflected * 0.32).normalized()
	if aim_dir.length_squared() < 0.0001:
		aim_dir = -d

	# Active wrist-flick / swing velocity steering: batting a bolt left/right/up steers it cleanly that way!
	var v_spd := contact_vel.length()
	if v_spd >= 0.75:
		var v_dir := contact_vel / v_spd
		var v_steer := v_dir
		if v_steer.dot(fwd_ref) < 0.15:
			# Cross-body flick: keep lateral/vertical intent while driving strongly forward toward enemies!
			var lateral := v_steer - fwd_ref * v_steer.dot(fwd_ref)
			v_steer = (fwd_ref * 0.68 + lateral * 0.78).normalized()
		var w_vel := clampf((v_spd - 0.75) / 2.2, 0.0, 0.44)
		aim_dir = aim_dir.lerp(v_steer, w_vel).normalized()

	# Gentle gaze micro-tremor stabilizer ONLY when blade already faces within 35 deg of player's look direction
	if head_forward.length_squared() > 0.0001:
		var hf_n := head_forward.normalized()
		if aim_dir.dot(hf_n) >= cos(deg_to_rad(35.0)):
			aim_dir = aim_dir.lerp(hf_n, 0.16).normalized()

	# Guarantee bolt never bounces backward into the VR player's chest
	if aim_dir.dot(-d) < 0.05:
		var lat := aim_dir - (-d) * aim_dir.dot(-d)
		aim_dir = ((-d) * 0.45 + lat).normalized()
	return aim_dir


## Resolves a physical blade-to-bolt deflection (testable headless).
## `tip_speed_or_vel` accepts either a Vector3 contact velocity or a scalar float speed.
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
	var angular_snap := _current_angular_speed >= FLICK_ANGULAR_SPEED
	var is_flick := (spd >= FLICK_DEFLECT_SPEED and toward_ok) or (angular_snap and spd >= 0.45)

	var b_base := saber.get_blade_base()
	var b_tip := saber.get_blade_tip()
	var a := (b_tip - b_base)
	a = a.normalized() if a.length_squared() > 0.0001 else Vector3.UP
	var perp := -d - a * (-d).dot(a)
	var n := perp.normalized() if perp.length_squared() > 0.0001 else -d
	var saber_fwd := -saber.global_basis.z if saber.is_inside_tree() else -d
	var head_fwd := -xr_cam.global_basis.z if (xr_cam != null and is_instance_valid(xr_cam) and xr_cam.is_inside_tree()) else Vector3.ZERO
	var aimed_dir := compute_vr_aimed_deflect_dir(d, b_base, b_tip, saber_fwd, v_c if is_flick else Vector3.ZERO, head_fwd)

	if is_flick:
		var out_dir := _apply_aim_assist(hit_pt, aimed_dir, AIM_ASSIST_CONE_PERFECT_DEG, 0.96, bolt)
		if bolt.is_inside_tree():
			bolt.global_position = hit_pt
		bolt.deflect(out_dir, jedi, true)
		_spawn_vr_deflect_vfx(hit_pt, out_dir, true)
		_notify_network_vr_deflect(hit_pt, out_dir, true)
		XRManager.trigger_haptic(hand_side, 0.90, 0.11, 230.0)
		if is_two_handed:
			XRManager.trigger_haptic(off_hand_side, 0.62, 0.09, 205.0)
		jedi.bolt_deflected.emit("perfect")
		return "perfect"
	# Guard break fires at most once per bolt.
	if bolt.has_meta("vr_gb"):
		return "none"
	if jedi.force != null and not jedi.force.consume_block_bolt():
		bolt.set_meta("vr_gb", true)
		jedi.stun_timer = maxf(jedi.stun_timer, ForceSystem.GUARD_BREAK_STUN)
		AudioManager.play_3d("melee_bash", hit_pt, -1.5)
		VfxManager.spawn_spark_burst(hit_pt, Color(1.0, 0.62, 0.22), 14, n, 45.0)
		XRManager.trigger_haptic(hand_side, 0.92, 0.24, 90.0)
		jedi.bolt_deflected.emit("guard_break")
		return "guard_break"
	# Forgiving directional steady block: aims where you angle your blade with smooth 22 deg magnetism!
	var blk_dir := _apply_aim_assist(hit_pt, aimed_dir, AIM_ASSIST_CONE_BLOCK_DEG, 0.80, bolt)
	if bolt.is_inside_tree():
		bolt.global_position = hit_pt
	bolt.deflect(blk_dir, jedi, false)
	bolt.speed = maxf(bolt.speed, VR_AIMED_BLOCK_SPEED)
	bolt.damage = maxf(bolt.damage, VR_AIMED_BLOCK_DAMAGE)
	_spawn_vr_deflect_vfx(hit_pt, blk_dir, false)
	_notify_network_vr_deflect(hit_pt, blk_dir, false)
	XRManager.trigger_haptic(hand_side, 0.50, 0.08, 165.0)
	if is_two_handed:
		XRManager.trigger_haptic(off_hand_side, 0.34, 0.07, 155.0)
	jedi.bolt_deflected.emit("block")
	return "block"


func _spawn_vr_deflect_vfx(hit_pt: Vector3, out_dir: Vector3, is_perfect: bool) -> void:
	if not is_inside_tree():
		return
	var spark_col := Color(0.50, 0.94, 1.0) if is_perfect else Color(1.0, 0.86, 0.48)
	VfxManager.spawn_spark_burst(hit_pt, spark_col, 16 if is_perfect else 10, out_dir, 26.0 if is_perfect else 34.0)
	if VfxManager.has_method("spawn_force_ring"):
		VfxManager.call("spawn_force_ring", hit_pt + out_dir * 0.04, out_dir, 0.68 if is_perfect else 0.42)


func _notify_network_vr_deflect(origin: Vector3, new_dir: Vector3, perfect: bool) -> void:
	if not NetworkManager.is_online or multiplayer.is_server() or not is_inside_tree() or jedi == null or not jedi.is_locally_simulated():
		return
	var lvl := get_tree().get_first_node_in_group("temple_level")
	if lvl != null and lvl.has_method("request_vr_deflected_bolt"):
		lvl.call("request_vr_deflected_bolt", origin, new_dir, String(jedi.name), perfect)


func _apply_aim_assist(hit_pt: Vector3, phys_dir: Vector3, cone_deg: float, weight: float, bolt: BlasterBolt) -> Vector3:
	if not is_inside_tree():
		return phys_dir
	var cos_cone := cos(deg_to_rad(cone_deg))
	var best_dir := Vector3.ZERO
	var best_score := cos_cone
	var tree := get_tree()
	if tree != null:
		for n in tree.get_nodes_in_group("trooper"):
			var c := n as CharacterBase
			if c == null or c.is_dead or c.team == "jedi":
				continue
			var to := c.get_chest_position() - hit_pt
			var lsq := to.length_squared()
			if lsq < 0.25 or lsq > 5625.0:
				continue
			var dist := sqrt(lsq)
			var nd := to / dist
			var dt := nd.dot(phys_dir)
			if dt >= cos_cone:
				# Strong alignment priority with gentle proximity tie-breaker so chosen targets feel effortless!
				var score := dt + clampf(1.0 - dist / 45.0, 0.0, 1.0) * 0.018
				if score > best_score:
					best_score = score
					best_dir = nd
		# Also magnetize cleanly onto explosive Power Cells when the VR player angles their blade at one!
		for p in tree.get_nodes_in_group("physics_props"):
			if p == null or not is_instance_valid(p) or not bool(p.get("is_explosive")):
				continue
			if bool(p.get("has_exploded")):
				continue
			var p_pos := (p as Node3D).global_position + Vector3(0.0, 0.45, 0.0)
			var to_p := p_pos - hit_pt
			var lsq_p := to_p.length_squared()
			if lsq_p < 0.36 or lsq_p > 3600.0:
				continue
			var nd_p := to_p / sqrt(lsq_p)
			var dt_p := nd_p.dot(phys_dir)
			if dt_p >= cos_cone and dt_p > best_score:
				best_score = dt_p
				best_dir = nd_p
	if best_dir != Vector3.ZERO:
		return phys_dir.lerp(best_dir, weight).normalized()
	if weight >= 0.95 and bolt != null:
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
