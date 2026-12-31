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
const THROW_PEAK_WINDOW_SEC := 0.095
const THROW_TAIL_SEC := 0.016
const IMPALE_HIT_RADIUS := 0.42
const IMPALE_MIN_REL_SPEED := 1.85
const IMPALE_COOLDOWN_SEC := 0.45
const FLOURISH_HAPTIC_MIN_SPEED := 0.90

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
var physical_grab_handler: Node = null
var dom_physical_grab_handler: Node = null
var dom_hand_collider: VRPhysicalHandCollider = null
var off_hand_collider: VRPhysicalHandCollider = null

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
var _dom_grip_held: bool = false
var _holster_cd: float = 0.0
var _prev_dom_hand_local: Vector3 = Vector3.ZERO
var _has_prev_dom_hand: bool = false
var _in_belt_zone_prev: bool = false
var _dom_vel_samples: Array[Dictionary] = []
var _sample_clock: float = 0.0
var _impale_cooldowns: Dictionary = {}
var _world_1h_basis: Basis = Basis.IDENTITY
var _has_world_1h_basis: bool = false
var _kyber_crackle_cd: float = 0.0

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

# Diegetic 3D Lightsaber Hilt Switch-Collar Gauge (Guard Posture Strip, Kyber Throw-Ready Gem, 2H Lock LED)
var _saber_gauge_root: Node3D = null
var _saber_posture_bar: MeshInstance3D = null
var _saber_posture_mat: StandardMaterial3D = null
var _saber_kyber_pip: MeshInstance3D = null
var _saber_kyber_mat: StandardMaterial3D = null
var _saber_2h_pip: MeshInstance3D = null
var _saber_2h_mat: StandardMaterial3D = null
var _saber_parry_flash_t: float = 0.0

static var _saber_gauge_frame_mat: StandardMaterial3D = null
static var _saber_gauge_bezel_mat: StandardMaterial3D = null
static var _saber_gauge_track_mat: StandardMaterial3D = null


func setup(jedi_node: JediController, right_c: XRController3D, left_c: XRController3D, mount: Node3D, origin: XROrigin3D = null, dom_side: String = "right", off_vis: VRHandVisual = null, cam: XRCamera3D = null) -> void:
	jedi = jedi_node
	saber = jedi_node.lightsaber if is_instance_valid(jedi_node) else null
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
	_dom_grip_held = false
	_dom_vel_samples.clear()
	_sample_clock = 0.0
	_impale_cooldowns.clear()
	_has_world_1h_basis = false
	_kyber_crackle_cd = 0.0
	_default_mount_xf = Transform3D(Basis.from_euler(Vector3(deg_to_rad(GameConfig.vr_saber_pitch_deg), 0.0, 0.0)), Vector3.ZERO)
	add_to_group("vr_blades")
	if is_instance_valid(saber):
		saber.vr_physical_mode = true
		saber.visible = true
		if saber.has_method("set_hero_detail_mode"):
			saber.call("set_hero_detail_mode", true)
		saber.add_to_group("fpv_visible")
		_build_diegetic_saber_gauge()
	if is_instance_valid(right_ctrl) and not right_ctrl.button_pressed.is_connected(_on_dom_button_pressed):
		right_ctrl.button_pressed.connect(_on_dom_button_pressed)
	if is_instance_valid(left_ctrl) and not left_ctrl.button_pressed.is_connected(_on_off_button_pressed):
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
	if _saber_gauge_root != null and is_instance_valid(_saber_gauge_root):
		if _saber_gauge_root.get_parent() != null:
			_saber_gauge_root.get_parent().remove_child(_saber_gauge_root)
		_saber_gauge_root.queue_free()
	_saber_gauge_root = null
	_saber_posture_bar = null
	_saber_kyber_pip = null
	_saber_2h_pip = null
	is_two_handed = false
	_two_hand_toggle_locked = false
	is_holstered = false
	_dom_grip_held = false
	_dom_vel_samples.clear()
	_impale_cooldowns.clear()
	_has_world_1h_basis = false
	if weapon_mount != null and is_instance_valid(weapon_mount):
		weapon_mount.transform = Transform3D.IDENTITY


func set_hand_colliders(dom_col: VRPhysicalHandCollider, off_col: VRPhysicalHandCollider) -> void:
	dom_hand_collider = dom_col
	off_hand_collider = off_col


func is_dominant_grip_held() -> bool:
	return _dom_grip_held


func is_two_hand_guard_active() -> bool:
	return is_two_handed


func get_resolved_dom_hand_transform() -> Transform3D:
	if dom_hand_collider != null and is_instance_valid(dom_hand_collider) and GameConfig.vr_hand_collision_enabled and XRManager.is_vr_active():
		return dom_hand_collider.get_resolved_hand_transform(hand_side)
	if right_ctrl != null and is_instance_valid(right_ctrl) and right_ctrl.is_inside_tree():
		return right_ctrl.global_transform
	return Transform3D.IDENTITY


func get_resolved_off_hand_transform() -> Transform3D:
	if off_hand_collider != null and is_instance_valid(off_hand_collider) and GameConfig.vr_hand_collision_enabled and XRManager.is_vr_active():
		return off_hand_collider.get_resolved_hand_transform(off_hand_side)
	if left_ctrl != null and is_instance_valid(left_ctrl) and left_ctrl.is_inside_tree():
		return left_ctrl.global_transform
	return Transform3D.IDENTITY


func _has_audio_stream(sfx_name: String) -> bool:
	if AudioManager == null or not AudioManager.has_method("get_stream"):
		return false
	return AudioManager.call("get_stream", sfx_name) != null


func _play_haptic_stages(hand: String, stages: Array, fallback_amp: float, fallback_dur: float, fallback_freq: float) -> void:
	if XRManager.has_method("play_haptic_pattern"):
		XRManager.call("play_haptic_pattern", hand, stages)
	else:
		XRManager.trigger_haptic(hand, fallback_amp, fallback_dur, fallback_freq)


func _trigger_golden_parry_haptics() -> void:
	# Fallen Order 2-stage golden parry: sharp plasma ring snap -> deep resonant kinetic settle
	var dom_stages: Array = [
		{"amp_start": 0.96, "amp_end": 0.80, "freq_start": 215.0, "freq_end": 180.0, "duration": 0.048, "amplitude": 0.92, "frequency": 210.0},
		{"amp_start": 0.64, "amp_end": 0.14, "freq_start": 112.0, "freq_end": 78.0, "duration": 0.088, "amplitude": 0.52, "frequency": 98.0},
	]
	_play_haptic_stages(hand_side, dom_stages, 0.92, 0.11, 210.0)
	if is_two_handed:
		var off_stages: Array = [
			{"amp_start": 0.70, "amp_end": 0.52, "freq_start": 195.0, "freq_end": 160.0, "duration": 0.045, "amplitude": 0.66, "frequency": 190.0},
			{"amp_start": 0.44, "amp_end": 0.10, "freq_start": 100.0, "freq_end": 72.0, "duration": 0.075, "amplitude": 0.36, "frequency": 92.0},
		]
		_play_haptic_stages(off_hand_side, off_stages, 0.66, 0.095, 190.0)


func _trigger_guard_break_haptics() -> void:
	var gb_stages: Array = [
		{"amp_start": 0.96, "amp_end": 0.72, "freq_start": 94.0, "freq_end": 62.0, "duration": 0.12, "amplitude": 0.94, "frequency": 88.0},
		{"amp_start": 0.62, "amp_end": 0.14, "freq_start": 62.0, "freq_end": 44.0, "duration": 0.12, "amplitude": 0.48, "frequency": 56.0},
	]
	_play_haptic_stages(hand_side, gb_stages, 0.94, 0.24, 86.0)
	if is_two_handed:
		_play_haptic_stages(off_hand_side, gb_stages, 0.72, 0.20, 80.0)


func _input_blocked() -> bool:
	return GameConfig.get("gameplay_input_blocked") == true if "gameplay_input_blocked" in GameConfig else false


func _on_dom_button_pressed(btn_name: String) -> void:
	_handle_saber_button(hand_side, btn_name)


func _on_off_button_pressed(btn_name: String) -> void:
	_handle_saber_button(off_hand_side, btn_name)


func _handle_saber_button(side: String, btn_name: String) -> void:
	if _input_blocked() or not is_instance_valid(jedi) or jedi.is_dead or not is_instance_valid(saber):
		return
	if GameConfig.matches_vr_button("vr_saber_ignite", side, btn_name, hand_side):
		if is_holstered:
			set_holstered(false, true)
		saber.toggle_ignition()
		if saber.is_ignited:
			# 2-stage ignition choreography matching Lightsaber.IGNITE_TIME (0.20 s): emitter snap + resonant plasma settle
			_play_haptic_stages(hand_side, [
				{"amp_start": 0.72, "amp_end": 0.46, "freq_start": 175.0, "freq_end": 135.0, "duration": 0.075, "amplitude": 0.66, "frequency": 165.0},
				{"amp_start": 0.44, "amp_end": 0.12, "freq_start": 125.0, "freq_end": 88.0, "duration": 0.125, "amplitude": 0.34, "frequency": 108.0},
			], 0.58, 0.18, 142.0)
		else:
			_play_haptic_stages(hand_side, [
				{"amp_start": 0.40, "amp_end": 0.10, "freq_start": 130.0, "freq_end": 78.0, "duration": 0.15, "amplitude": 0.34, "frequency": 110.0},
			], 0.35, 0.14, 115.0)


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
		var h_pos: Vector3 = right_ctrl.global_position if is_instance_valid(right_ctrl) else (jedi.global_position if is_instance_valid(jedi) else Vector3.ZERO)
		AudioManager.play_3d("weapon_swap", h_pos, -7.0)
		XRManager.trigger_haptic(hand_side, 0.34, 0.055, 165.0)
	else:
		var pos := right_ctrl.global_position if is_instance_valid(right_ctrl) else (jedi.global_position if is_instance_valid(jedi) else Vector3.ZERO)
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


## Pure testable helper: true when releasing dominant Grip after a brisk forward whip while ignited.
## Uses Grip-only release (no dominant Trigger required!) so Saber Throw never collides with vr_jedi_dodge.
## `grip_armed_or_legacy` defaults to true for Grip-only throws while remaining 100% compatible with 4-arg tests.
static func evaluate_vr_saber_throw(
	hand_vel_world: Vector3,
	ignited: bool,
	grip_armed_or_legacy: bool = true,
	grip_just_released: bool = true,
	aim_forward: Vector3 = Vector3.ZERO
) -> bool:
	if not (ignited and grip_armed_or_legacy and grip_just_released):
		return false
	var spd: float = hand_vel_world.length()
	if spd < VR_SABER_THROW_MIN_SPEED:
		return false
	if aim_forward.length_squared() > 0.0001:
		var fwd: Vector3 = aim_forward.normalized()
		if (hand_vel_world / spd).dot(fwd) < 0.20:
			return false
	return true


## Pure testable helper: true when a Force-grabbed / pulled / thrown enemy impacts an active ignited VR blade.
static func evaluate_tk_blade_impalement(
	blade_base: Vector3,
	blade_tip: Vector3,
	target_pos: Vector3,
	blade_vel: Vector3,
	target_vel: Vector3,
	hit_radius: float = IMPALE_HIT_RADIUS,
	min_rel_speed: float = IMPALE_MIN_REL_SPEED
) -> bool:
	var cp: Vector3 = _closest_point_on_segment(target_pos, blade_base, blade_tip)
	if cp.distance_to(target_pos) > hit_radius:
		return false
	return (blade_vel - target_vel).length() >= min_rel_speed


func _find_saber_throw_homing_target(origin: Vector3, dir: Vector3) -> Node3D:
	if not is_inside_tree() or not is_instance_valid(jedi):
		return null
	var tree := get_tree()
	if tree == null:
		return null
	var cos_cone: float = cos(deg_to_rad(18.0))
	var best: Node3D = null
	var best_dot: float = cos_cone
	for raw_n: Variant in tree.get_nodes_in_group("character"):
		if not is_instance_valid(raw_n):
			continue
		var c := raw_n as CharacterBase
		if c == null or c == jedi or c.is_dead or c.team == jedi.team:
			continue
		var to: Vector3 = c.get_chest_position() - origin
		var d: float = to.length()
		if d < 1.5 or d > 20.0:
			continue
		var dt: float = (to / d).dot(dir)
		if dt > best_dot:
			best_dot = dt
			best = c
	return best


## Physically throws the ignited VR lightsaber along hand velocity (25 Force, boomerang return).
func try_vr_saber_throw(hand_vel_world: Vector3) -> bool:
	if not is_instance_valid(jedi) or not is_instance_valid(saber) or not saber.is_ignited or saber.is_thrown() or is_holstered:
		return false
	if hand_vel_world.length() < VR_SABER_THROW_MIN_SPEED:
		return false
	if is_instance_valid(jedi.force) and not jedi.force.spend(VR_SABER_THROW_FORCE_COST):
		return false
	var dir: Vector3 = hand_vel_world.normalized()
	var origin: Vector3 = saber.global_position + dir * 0.25
	var spd: float = clampf(hand_vel_world.length() * 4.5, 16.0, 24.0)
	var homing_target: Node3D = _find_saber_throw_homing_target(origin, dir)
	if saber.launch_throw(origin, dir, 18.0, spd, homing_target):
		is_two_handed = false
		_two_hand_toggle_locked = false
		_play_haptic_stages(hand_side, [
			{"amp_start": 0.84, "amp_end": 0.42, "freq_start": 175.0, "freq_end": 115.0, "duration": 0.065, "amplitude": 0.80, "frequency": 170.0},
			{"amp_start": 0.34, "amp_end": 0.08, "freq_start": 110.0, "freq_end": 78.0, "duration": 0.055, "amplitude": 0.26, "frequency": 96.0},
		], 0.78, 0.11, 175.0)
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
	if not is_instance_valid(bolt) or not is_instance_valid(saber) or not saber.is_ignited:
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
	_sample_clock += delta
	_holster_cd = maxf(0.0, _holster_cd - delta)
	_kyber_crackle_cd = maxf(0.0, _kyber_crackle_cd - delta)
	_saber_parry_flash_t = maxf(0.0, _saber_parry_flash_t - delta)
	_update_diegetic_saber_gauge(delta)
	_tick_belt_holster_and_recall(delta)
	if saber.is_thrown():
		# Squeezing dominant Grip recalls an airborne VR lightsaber straight back to your palm!
		var dom_g: float = GameConfig.get_vr_action_analog("vr_saber_holster", _dom_ctrl_all_left, _dom_ctrl_all_right, hand_side)
		_dom_grip_held = dom_g >= GRIP_HOLD_THRESHOLD
		if _dom_grip_held and not _dom_grip_prev:
			saber.recall_throw()
			XRManager.trigger_haptic(hand_side, 0.44, 0.06, 165.0)
		_dom_grip_prev = _dom_grip_held
		return
	if is_holstered:
		saber.end_swing()
		_has_world_1h_basis = false
		return
	_update_two_hand_grip(delta)

	var base := saber.get_blade_base()
	var tip := saber.get_unclipped_blade_tip()
	var raw_tip_vel := Vector3.ZERO
	var raw_base_vel := Vector3.ZERO
	var used_pose := false
	var dom_hand_blocked: bool = (
		dom_hand_collider != null
		and is_instance_valid(dom_hand_collider)
		and GameConfig.vr_hand_collision_enabled
		and XRManager.is_vr_active()
		and (dom_hand_collider.is_touching_surface or dom_hand_collider.penetration_dist > 0.002)
	)
	if (not is_two_handed) and (not dom_hand_blocked) and is_instance_valid(xr_origin) and is_instance_valid(right_ctrl) and right_ctrl.has_method("get_pose"):
		var pose: XRPose = right_ctrl.get_pose()
		if pose != null and pose.has_tracking_data and (pose.linear_velocity.length_squared() > 0.0001 or pose.angular_velocity.length_squared() > 0.0001):
			var ob := xr_origin.global_basis
			var lin := ob * pose.linear_velocity
			var ang := ob * pose.angular_velocity
			raw_tip_vel = lin + ang.cross(tip - right_ctrl.global_position)
			raw_base_vel = lin + ang.cross(base - right_ctrl.global_position)
			used_pose = true

	var tip_loc := xr_origin.to_local(tip) if is_instance_valid(xr_origin) else tip
	var base_loc := xr_origin.to_local(base) if is_instance_valid(xr_origin) else base
	if not used_pose and delta > 0.0001:
		var ob2 := xr_origin.global_basis if is_instance_valid(xr_origin) else Basis.IDENTITY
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
		_tick_tk_blade_impalement(delta, base, tip, blade_axis)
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


func _record_dom_hand_sample(dom_loc: Vector3, t: float) -> void:
	_dom_vel_samples.append({"t": t, "pos": dom_loc})
	while _dom_vel_samples.size() > 2 and (t - float(_dom_vel_samples[0]["t"])) > 0.14:
		_dom_vel_samples.remove_at(0)


func _compute_dom_peak_throw_vel_world() -> Vector3:
	if _dom_vel_samples.size() < 2:
		return Vector3.ZERO
	var t_now: float = float(_dom_vel_samples[_dom_vel_samples.size() - 1]["t"])
	var t_hi: float = t_now - THROW_TAIL_SEC
	var t_lo: float = t_hi - THROW_PEAK_WINDOW_SEC
	var best_v: Vector3 = Vector3.ZERO
	var best_lsq: float = 0.0
	for i in range(1, _dom_vel_samples.size()):
		var t1: float = float(_dom_vel_samples[i]["t"])
		var t0: float = float(_dom_vel_samples[i - 1]["t"])
		if t1 < t_lo or t0 > t_hi:
			continue
		var dt: float = t1 - t0
		if dt < 0.002:
			continue
		var v: Vector3 = ((_dom_vel_samples[i]["pos"] as Vector3) - (_dom_vel_samples[i - 1]["pos"] as Vector3)) / dt
		var lsq: float = v.length_squared()
		if lsq > best_lsq:
			best_lsq = lsq
			best_v = v
	var ob: Basis = xr_origin.global_basis if (is_instance_valid(xr_origin) and xr_origin.is_inside_tree()) else Basis.IDENTITY
	return ob * best_v


func _tick_belt_holster_and_recall(delta: float) -> void:
	if not is_instance_valid(right_ctrl) or not is_instance_valid(jedi) or not is_instance_valid(saber):
		return
	var dom_grip_val: float = GameConfig.get_vr_action_analog("vr_saber_holster", _dom_ctrl_all_left, _dom_ctrl_all_right, hand_side)
	var dom_grip: bool = dom_grip_val >= (GRIP_EXIT_THRESHOLD if _dom_grip_prev else GRIP_HOLD_THRESHOLD)
	_dom_grip_held = dom_grip
	var dom_loc: Vector3 = xr_origin.to_local(right_ctrl.global_position) if (is_instance_valid(xr_origin) and xr_origin.is_inside_tree()) else right_ctrl.position
	var ob: Basis = xr_origin.global_basis if (is_instance_valid(xr_origin) and xr_origin.is_inside_tree()) else Basis.IDENTITY
	var hand_vel_w: Vector3 = Vector3.ZERO
	if _has_prev_dom_hand and delta > 0.0001:
		hand_vel_w = ob * ((dom_loc - _prev_dom_hand_local) / delta)
	_prev_dom_hand_local = dom_loc
	_has_prev_dom_hand = true
	_record_dom_hand_sample(dom_loc, _sample_clock)

	var head_p: Vector3 = xr_cam.global_position if (is_instance_valid(xr_cam) and xr_cam.is_inside_tree()) else jedi.global_position + Vector3.UP * 1.62
	var head_r: Vector3 = xr_cam.global_basis.x if (is_instance_valid(xr_cam) and xr_cam.is_inside_tree()) else jedi.global_basis.x
	var head_fwd: Vector3 = (-xr_cam.global_basis.z).normalized() if (is_instance_valid(xr_cam) and xr_cam.is_inside_tree()) else jedi.get_facing_direction()
	var dom_sign: float = 1.0 if hand_side == "right" else -1.0
	var dom_phys_busy: bool = false
	if is_holstered:
		var dom_pgh := _find_dom_physical_grab_handler()
		if dom_pgh != null and is_instance_valid(dom_pgh):
			if (dom_pgh.has_method("is_holding") and dom_pgh.call("is_holding") == true) or (dom_pgh.has_method("has_touch_target") and dom_pgh.call("has_touch_target") == true):
				dom_phys_busy = true

	var in_belt: bool = evaluate_belt_holster_zone(head_p, head_r, right_ctrl.global_position, dom_sign)
	if in_belt and not _in_belt_zone_prev and (is_holstered or not saber.is_ignited) and not (is_holstered and dom_phys_busy):
		XRManager.trigger_haptic(hand_side, 0.12, 0.02, 170.0)
	_in_belt_zone_prev = in_belt

	# VR Physical Saber Throw: Grip-hold + forward whip >= 2.2 m/s + release Grip while ignited!
	# Requires ZERO dominant Trigger so it NEVER collides with vr_jedi_dodge!
	var grip_just_released: bool = (not dom_grip) and _dom_grip_prev
	if not is_holstered and not saber.is_thrown() and not in_belt and grip_just_released:
		var peak_vel_w: Vector3 = _compute_dom_peak_throw_vel_world()
		var throw_vel: Vector3 = peak_vel_w if peak_vel_w.length_squared() >= hand_vel_w.length_squared() else hand_vel_w
		if evaluate_vr_saber_throw(throw_vel, saber.is_ignited, true, true, head_fwd):
			if try_vr_saber_throw(throw_vel):
				_dom_grip_prev = dom_grip
				return
	# Optional "hold_grip" mode: releasing dominant grip auto-holsters; default "persistent" mode
	# holds the saber effortlessly with ZERO buttons pressed until explicitly clipped to the belt!
	if not is_persistent_grip_active():
		if not is_holstered and grip_just_released and not saber.is_ignited and _holster_cd <= 0.0:
			set_holstered(true, false)
			_holster_cd = 0.35

	if _holster_cd <= 0.0:
		if is_holstered:
			if not dom_phys_busy:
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


func _find_dom_physical_grab_handler() -> Node:
	if dom_physical_grab_handler != null and is_instance_valid(dom_physical_grab_handler):
		return dom_physical_grab_handler
	var p := get_parent()
	if p != null:
		var cand := p.get_node_or_null("VRDomPhysicalGrabHandler")
		if cand != null:
			dom_physical_grab_handler = cand
			return cand
	return null


func _find_physical_grab_handler() -> Node:
	if physical_grab_handler != null and is_instance_valid(physical_grab_handler):
		return physical_grab_handler
	var p := get_parent()
	if p != null:
		var cand := p.get_node_or_null("VRPhysicalGrabHandler")
		if cand != null:
			physical_grab_handler = cand
			return cand
	return null


func _update_two_hand_grip(delta: float) -> void:
	if not is_instance_valid(weapon_mount) or not is_instance_valid(right_ctrl) or not is_instance_valid(left_ctrl) or not is_instance_valid(saber):
		return
	var dom_xf: Transform3D = get_resolved_dom_hand_transform()
	var off_xf: Transform3D = get_resolved_off_hand_transform()
	var off_grip: float = GameConfig.get_vr_action_analog("vr_saber_two_hand", _dom_ctrl_all_left, _dom_ctrl_all_right, hand_side)
	var pommel_pos: Vector3 = saber.global_position - saber.global_basis.y * 0.105
	var dist: float = off_xf.origin.distance_to(pommel_pos)
	var radius: float = TWO_HAND_EXIT_RADIUS if is_two_handed else TWO_HAND_GRAB_RADIUS
	var toggle_mode: bool = GameConfig.vr_two_hand_mode == "toggle"
	var off_down: bool = off_grip >= (GRIP_EXIT_THRESHOLD if is_two_handed else GRIP_HOLD_THRESHOLD)
	var can_two: bool = false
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
	# Protect active off-hand Force states (Grab, Hold, Push Charge) & Direct Physical Grab from 2H hilt theft!
	var force_busy: bool = is_instance_valid(jedi) and is_instance_valid(jedi.force) and (
		jedi.force.is_grabbing()
		or jedi.force.is_holding()
		or jedi.force.is_push_charging
	)
	var pgh := _find_physical_grab_handler()
	var phys_busy: bool = pgh != null and pgh.has_method("is_holding") and pgh.call("is_holding") == true
	if force_busy or phys_busy:
		can_two = false
		_two_hand_toggle_locked = false
	if can_two != is_two_handed:
		is_two_handed = can_two
		if is_two_handed:
			XRManager.trigger_haptic(off_hand_side, 0.36, 0.06, 155.0)
			XRManager.trigger_haptic(hand_side, 0.24, 0.045, 155.0)

	# Note: VRPlayerRig._update_hands_and_hud() is the sole writer of weapon_mount wall-collision position
	# so palm and hilt stay rigidly coupled without dual-writer jitter!

	# Physical blade-on-wall melting drag resistance slows mount orientation response while carving stone/metal
	var wall_melting: bool = saber != null and saber.is_wall_melting()
	var wall_drag_mult: float = 0.42 if wall_melting else 1.0
	if is_two_handed:
		_has_world_1h_basis = false
		var dir_vec: Vector3 = dom_xf.origin - off_xf.origin
		if dir_vec.length_squared() > 0.0004:
			var y_axis: Vector3 = dir_vec.normalized()
			var ref: Vector3 = dom_xf.basis.z
			var x_axis: Vector3 = y_axis.cross(ref)
			if x_axis.length_squared() < 0.0001:
				x_axis = y_axis.cross(Vector3.RIGHT)
			x_axis = x_axis.normalized()
			var z_axis: Vector3 = x_axis.cross(y_axis).normalized()
			var world_b: Basis = Basis(x_axis, y_axis, z_axis).orthonormalized()
			weapon_mount.global_basis = weapon_mount.global_basis.slerp(world_b, 1.0 - exp(-26.0 * wall_drag_mult * delta))
	elif wall_melting and weapon_mount.is_inside_tree():
		# True 1H world-space rotational lag while carving Temple stone/metal
		var target_world_b: Basis = (dom_xf.basis * _default_mount_xf.basis).orthonormalized()
		if not _has_world_1h_basis:
			_world_1h_basis = weapon_mount.global_basis.orthonormalized()
			_has_world_1h_basis = true
		_world_1h_basis = _world_1h_basis.slerp(target_world_b, 1.0 - exp(-15.0 * wall_drag_mult * delta)).orthonormalized()
		weapon_mount.global_basis = _world_1h_basis
	else:
		_has_world_1h_basis = false
		weapon_mount.basis = weapon_mount.basis.slerp(_default_mount_xf.basis, 1.0 - exp(-18.0 * delta)).orthonormalized()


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
			var sfx_name: String = "saber_swing_light" if kind == "light" else "saber_swing_heavy"
			var pitch: float = 1.0 + clampf((current_tip_speed - LIGHT_SWING_SPEED) / 10.0, 0.0, 0.3)
			AudioManager.play_3d(sfx_name, saber.get_blade_tip(), -4.0 if kind == "light" else -1.5, 0.04, pitch)
			if jedi.has_method("broadcast_vr_saber_swing"):
				jedi.call("broadcast_vr_saber_swing", kind, saber.get_blade_tip(), pitch)
	else:
		saber.end_swing()

	# Continuous velocity-scaled plasma Doppler micro-haptics (0.9 m/s flourish -> 5.5 m/s heavy cleave)
	if current_tip_speed >= FLOURISH_HAPTIC_MIN_SPEED and _swing_haptic_cd <= 0.0:
		_swing_haptic_cd = 0.036
		var spd_t: float = clampf((current_tip_speed - FLOURISH_HAPTIC_MIN_SPEED) / 4.6, 0.0, 1.0)
		var h_amp: float = lerpf(0.045, 0.36, spd_t)
		var h_freq: float = lerpf(85.0, 155.0, spd_t)
		XRManager.trigger_haptic(hand_side, h_amp, 0.038, h_freq)
		if is_two_handed:
			XRManager.trigger_haptic(off_hand_side, h_amp * 0.72, 0.038, h_freq * 0.94)
	# Subtle Kyber crystal micro-crackle texture for Unstable & Darksaber blades
	elif _kyber_crackle_cd <= 0.0 and ("_blade_style" in saber):
		var bstyle: String = str(saber.get("_blade_style"))
		if bstyle == "unstable" or bstyle == "darksaber":
			_kyber_crackle_cd = 0.14 if bstyle == "unstable" else 0.18
			XRManager.trigger_haptic(hand_side, 0.055 if bstyle == "unstable" else 0.045, 0.022, 118.0 if bstyle == "unstable" else 92.0)


## Synapse TK-to-Blade Impalement: pulling or whipping a Force-grabbed enemy directly onto an active ignited
## VR lightsaber blade resolves a clean lethal stab + 55 ms tactile haptic punch + focused plasma spark burst!
func _tick_tk_blade_impalement(delta: float, blade_base: Vector3, blade_tip: Vector3, blade_axis: Vector3) -> void:
	if not is_instance_valid(jedi) or not is_instance_valid(saber) or not saber.is_ignited or not is_inside_tree():
		return
	var stale_ids: Array = []
	for k in _impale_cooldowns.keys():
		var rem: float = float(_impale_cooldowns[k]) - delta
		if rem <= 0.0:
			stale_ids.append(k)
		else:
			_impale_cooldowns[k] = rem
	for k in stale_ids:
		_impale_cooldowns.erase(k)

	var candidates: Array = []
	if is_instance_valid(jedi.force):
		var gt_raw: Variant = jedi.force.grabbed_target
		if is_instance_valid(gt_raw) and gt_raw is CharacterBase:
			var g_char := gt_raw as CharacterBase
			if not g_char.is_dead and g_char.team != jedi.team:
				candidates.append(g_char)
		var ht_raw: Variant = jedi.force.held_trooper
		if is_instance_valid(ht_raw) and ht_raw is CharacterBase:
			var h_char := ht_raw as CharacterBase
			if not h_char.is_dead and h_char.team != jedi.team and not candidates.has(h_char):
				candidates.append(h_char)
	var tree := get_tree()
	if tree != null:
		var blade_mid: Vector3 = (blade_base + blade_tip) * 0.5
		for raw_n: Variant in tree.get_nodes_in_group("character"):
			if not is_instance_valid(raw_n):
				continue
			var c := raw_n as CharacterBase
			if c == null or c == jedi or c.is_dead or c.team == jedi.team or candidates.has(c):
				continue
			if not (c.is_force_grabbed or c.is_force_held or c.is_thrown()):
				continue
			if c.get_chest_position().distance_squared_to(blade_mid) <= 4.84:
				candidates.append(c)

	for raw_c: Variant in candidates:
		if not is_instance_valid(raw_c):
			continue
		var c := raw_c as CharacterBase
		if c == null or c.is_dead:
			continue
		var cid: int = c.get_instance_id()
		if _impale_cooldowns.has(cid):
			continue
		var c_bot: Vector3 = c.global_position + Vector3.UP * 0.42
		var c_top: Vector3 = c.global_position + Vector3.UP * 1.56
		var seg_pts: Array = Lightsaber.closest_points_segments(c_bot, c_top, blade_base, blade_tip)
		var pa: Vector3 = seg_pts[0] as Vector3
		var pb: Vector3 = seg_pts[1] as Vector3
		var contact_dist: float = pa.distance_to(pb)
		if contact_dist > IMPALE_HIT_RADIUS:
			continue
		var tgt_vel: Vector3 = c.velocity
		if is_instance_valid(jedi.force) and jedi.force.grabbed_target == c and jedi.force.has_method("get_grab_carried_velocity"):
			var carried: Vector3 = jedi.force.call("get_grab_carried_velocity") as Vector3
			if carried.length_squared() > tgt_vel.length_squared():
				tgt_vel = carried
		elif is_instance_valid(jedi.force) and jedi.force.held_trooper == c and jedi.force.is_hold_pulling:
			var pull_dir: Vector3 = (pb - pa).normalized() if contact_dist > 0.01 else -blade_axis
			if tgt_vel.length() < 4.5:
				tgt_vel = pull_dir * 4.5
		var rel_spd: float = (_smoothed_tip_vel - tgt_vel).length()
		var close_hold_impale: bool = c.is_force_held and contact_dist <= 0.34
		if rel_spd < IMPALE_MIN_REL_SPEED and not close_hold_impale:
			continue
		_impale_cooldowns[cid] = IMPALE_COOLDOWN_SEC
		var was_tk_by_us: bool = is_instance_valid(jedi.force) and (jedi.force.grabbed_target == c or jedi.force.held_trooper == c)
		if is_instance_valid(jedi.force):
			if jedi.force.grabbed_target == c:
				jedi.force.grab_release_with_velocity(blade_axis * 1.8)
			elif jedi.force.held_trooper == c:
				jedi.force.release_hold(blade_axis * 1.8)
		saber.strike_target(c, Lightsaber.STAB_DAMAGE, pb, "stab", 2.4)
		var spark_col: Color = saber.blade_color.lerp(Color(1.0, 0.94, 0.68), 0.50)
		VfxManager.spawn_spark_burst(pb, spark_col, 20, blade_axis, 42.0)
		VfxManager.spawn_impact_flash(pb, Color(1.0, 0.92, 0.62), 6.2, 5.5, 0.16)
		# Crisp 55 ms tactile impalement punch on blade hand + subtle confirmation rumble on off-hand TK palm!
		_play_haptic_stages(hand_side, [
			{"amp_start": 0.95, "amp_end": 0.42, "freq_start": 165.0, "freq_end": 105.0, "duration": 0.055, "amplitude": 0.92, "frequency": 155.0},
		], 0.92, 0.055, 155.0)
		if was_tk_by_us or is_two_handed:
			_play_haptic_stages(off_hand_side, [
				{"amp_start": 0.58, "amp_end": 0.16, "freq_start": 74.0, "freq_end": 52.0, "duration": 0.055, "amplitude": 0.54, "frequency": 68.0},
			], 0.54, 0.055, 68.0)


## Fallen Order VR melee/saber parry & block resolver (matches JediController.try_parry_or_block_melee contract).
## Returns "parry", "block", "guard_break", or "none".
func try_parry_or_block_melee(attacker: Node, _damage: float, _knockback: Vector3 = Vector3.ZERO, is_saber: bool = false, is_unblockable: bool = false) -> String:
	if not is_instance_valid(jedi) or not is_instance_valid(saber) or not saber.is_ignited or jedi.is_dead:
		return "none"
	if is_unblockable:
		return "none"
	var mid: Vector3 = jedi.global_position + Vector3.UP * 1.15
	if is_instance_valid(attacker) and attacker is Node3D:
		mid = (mid + (attacker as Node3D).global_position + Vector3.UP * 1.15) * 0.5
	var cp: Vector3 = _closest_point_on_segment(mid, saber.get_blade_base(), saber.get_blade_tip())
	if cp.distance_to(mid) > 0.84:
		return "none"
	var parry_n: Vector3 = (mid - jedi.global_position)
	parry_n.y = 0.0
	parry_n = parry_n.normalized() if parry_n.length_squared() > 0.001 else Vector3.UP
	var active_parry: bool = current_tip_speed >= 1.55 or _current_angular_speed >= 3.2
	if active_parry:
		if jedi.has_method("restore_posture"):
			jedi.restore_posture(JediController.PARRY_POSTURE_RESTORE)
		if jedi.force != null:
			jedi.force.restore_energy(JediController.PARRY_FORCE_RESTORE)
		if saber.has_method("_trigger_emissive_boost"):
			saber.call("_trigger_emissive_boost", 1.88, 0.14)
		if _has_audio_stream("saber_parry_golden"):
			AudioManager.play_3d("saber_parry_golden", cp, -0.8, 0.04)
			AudioManager.play_2d("saber_parry_golden", -6.5)
		else:
			AudioManager.play_3d(AudioManager.pick_saber_clash_sfx(), cp, -1.0)
		if VfxManager.has_method("spawn_parry_golden_burst"):
			VfxManager.call("spawn_parry_golden_burst", cp, parry_n)
		else:
			VfxManager.spawn_spark_burst(cp, Color(1.0, 0.90, 0.42), 20, parry_n, 54.0)
		_trigger_golden_parry_haptics()
		_saber_parry_flash_t = 0.28
		# For non-saber melee (Trooper rifle-butt/bash), apply attacker stagger/posture here.
		# For lightsaber strikes (is_saber == true), Lightsaber.strike_target() applies attacker stagger/posture
		# once for VR defenders (defender_is_vr), so skip here to prevent double posture damage & double recoil!
		if not is_saber and attacker != null and is_instance_valid(attacker):
			var push_dir: Vector3 = ((attacker as Node3D).global_position - jedi.global_position) if attacker is Node3D else parry_n
			push_dir.y = 0.0
			push_dir = push_dir.normalized() if push_dir.length_squared() > 0.0001 else parry_n
			if attacker.has_method("trigger_hitstop"):
				attacker.call("trigger_hitstop", JediController.PARRY_HITSTOP_SEC, push_dir)
			if attacker.has_method("apply_stagger"):
				attacker.call("apply_stagger", 3, 1.25, push_dir)
			if "stun_timer" in attacker:
				attacker.set("stun_timer", maxf(float(attacker.get("stun_timer")), 1.25))
			if attacker.has_method("apply_posture_damage"):
				attacker.call("apply_posture_damage", 65.0, jedi, cp)
			if is_instance_valid(attacker) and attacker is CharacterBody3D:
				(attacker as CharacterBody3D).velocity += push_dir * 4.2
			if is_instance_valid(attacker) and attacker.has_method("get_hit_reaction_modifier"):
				var att_hrm: Variant = attacker.call("get_hit_reaction_modifier")
				if is_instance_valid(att_hrm) and att_hrm.has_method("apply_hit_impulse"):
					att_hrm.call("apply_hit_impulse", attacker, cp, push_dir * 5.0, push_dir, "parry_recoil", 60.0)
			if is_instance_valid(attacker) and attacker.has_method("_interrupt_actions"):
				attacker.call("_interrupt_actions")
		if "_riposte_window_timer" in jedi:
			jedi.set("_riposte_window_timer", JediController.RIPOSTE_WINDOW_TIME)
		if "_riposte_target" in jedi and is_instance_valid(attacker) and attacker is CharacterBase:
			jedi.set("_riposte_target", attacker as CharacterBase)
		jedi.bolt_deflected.emit("perfect")
		return "parry"
	var guard_cost: float = 24.0 if is_saber else ForceSystem.BLOCK_BOLT_COST
	var guard_held: bool = true
	if is_instance_valid(jedi.force):
		if jedi.force.has_method("consume_posture_or_guard"):
			guard_held = jedi.force.call("consume_posture_or_guard", guard_cost, attacker, cp) == true
		else:
			guard_held = jedi.force.consume_block_bolt()
	if not guard_held:
		var fx_already_played: bool = jedi.has_method("apply_posture_damage") and ("is_guard_broken" in jedi) and (jedi.get("is_guard_broken") == true)
		jedi.stun_timer = maxf(jedi.stun_timer, ForceSystem.GUARD_BREAK_STUN)
		if not fx_already_played:
			if _has_audio_stream("saber_guard_break"):
				AudioManager.play_3d("saber_guard_break", cp, -0.8, 0.04)
				AudioManager.play_2d("saber_guard_break", -5.5)
			else:
				AudioManager.play_3d("melee_bash", cp, -1.5)
			if VfxManager.has_method("spawn_guard_break_burst"):
				VfxManager.call("spawn_guard_break_burst", cp)
			else:
				VfxManager.spawn_spark_burst(cp, Color(1.0, 0.62, 0.22), 16)
			jedi.bolt_deflected.emit("guard_break")
		_trigger_guard_break_haptics()
		return "guard_break"
	AudioManager.play_3d(AudioManager.pick_saber_clash_sfx(), cp, -2.5)
	VfxManager.spawn_spark_burst(cp, Color(1.0, 0.85, 0.55), 12)
	XRManager.trigger_haptic(hand_side, 0.56, 0.08, 160.0)
	if is_two_handed:
		XRManager.trigger_haptic(off_hand_side, 0.38, 0.07, 155.0)
	jedi.bolt_deflected.emit("block")
	return "block"


## Physical melee parry/block for Trooper rifle-butt bashes against an ignited VR lightsaber.
func try_block_melee(attacker: Node3D, _damage: float, _knockback: Vector3) -> String:
	var res: String = try_parry_or_block_melee(attacker, _damage, _knockback, false, false)
	if res == "parry":
		return "perfect"
	if res == "guard_break":
		return "none"
	return res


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
	if not is_instance_valid(bolt) or not is_instance_valid(jedi) or not is_instance_valid(saber) or not saber.is_ignited:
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
		var out_dir: Vector3 = _apply_aim_assist(hit_pt, aimed_dir, AIM_ASSIST_CONE_PERFECT_DEG, 0.96, bolt)
		if bolt.is_inside_tree():
			bolt.global_position = hit_pt
		bolt.deflect(out_dir, jedi, true)
		if saber != null and is_instance_valid(saber) and saber.has_method("trigger_deflect_flare"):
			saber.call("trigger_deflect_flare", hit_pt, true)
		_spawn_vr_deflect_vfx(hit_pt, out_dir, true)
		_notify_network_vr_deflect(hit_pt, out_dir, true)
		if _has_audio_stream("saber_parry_golden"):
			AudioManager.play_3d("saber_parry_golden", hit_pt, -2.5, 0.04)
		_trigger_golden_parry_haptics()
		_saber_parry_flash_t = 0.28
		jedi.bolt_deflected.emit("perfect")
		return "perfect"
	# Guard break fires at most once per bolt.
	if bolt.has_meta("vr_gb"):
		return "none"
	if is_instance_valid(jedi.force) and not jedi.force.consume_block_bolt():
		bolt.set_meta("vr_gb", true)
		jedi.stun_timer = maxf(jedi.stun_timer, ForceSystem.GUARD_BREAK_STUN)
		if _has_audio_stream("saber_guard_break"):
			AudioManager.play_3d("saber_guard_break", hit_pt, -1.0, 0.04)
			AudioManager.play_2d("saber_guard_break", -5.5)
		else:
			AudioManager.play_3d("melee_bash", hit_pt, -1.5)
		if VfxManager.has_method("spawn_guard_break_burst"):
			VfxManager.call("spawn_guard_break_burst", hit_pt)
		else:
			VfxManager.spawn_spark_burst(hit_pt, Color(1.0, 0.62, 0.22), 14, n, 45.0)
		_trigger_guard_break_haptics()
		jedi.bolt_deflected.emit("guard_break")
		return "guard_break"
	# Forgiving directional steady block: aims where you angle your blade with smooth 22 deg magnetism!
	var blk_dir := _apply_aim_assist(hit_pt, aimed_dir, AIM_ASSIST_CONE_BLOCK_DEG, 0.80, bolt)
	if bolt.is_inside_tree():
		bolt.global_position = hit_pt
	bolt.deflect(blk_dir, jedi, false)
	bolt.speed = maxf(bolt.speed, VR_AIMED_BLOCK_SPEED)
	bolt.damage = maxf(bolt.damage, VR_AIMED_BLOCK_DAMAGE)
	if saber != null and is_instance_valid(saber) and saber.has_method("trigger_deflect_flare"):
		saber.call("trigger_deflect_flare", hit_pt, false)
	_spawn_vr_deflect_vfx(hit_pt, blk_dir, false)
	_notify_network_vr_deflect(hit_pt, blk_dir, false)
	XRManager.trigger_haptic(hand_side, 0.62, 0.09, 175.0)
	if is_two_handed:
		XRManager.trigger_haptic(off_hand_side, 0.42, 0.08, 160.0)
	jedi.bolt_deflected.emit("block")
	return "block"


func _spawn_vr_deflect_vfx(hit_pt: Vector3, out_dir: Vector3, is_perfect: bool) -> void:
	if not is_inside_tree():
		return
	# BlasterBolt.deflect() already triggers VfxManager.spawn_blaster_deflect_burst(); add crisp VR close-up ring!
	if VfxManager.has_method("spawn_force_ring"):
		VfxManager.call("spawn_force_ring", hit_pt + out_dir * 0.04, out_dir, 0.78 if is_perfect else 0.48)


func _notify_network_vr_deflect(origin: Vector3, new_dir: Vector3, perfect: bool) -> void:
	if not NetworkManager.is_online or multiplayer.is_server() or not is_inside_tree() or not is_instance_valid(jedi) or not jedi.is_locally_simulated():
		return
	var lvl := get_tree().get_first_node_in_group("temple_level")
	if is_instance_valid(lvl) and lvl.has_method("request_vr_deflected_bolt"):
		lvl.call("request_vr_deflected_bolt", origin, new_dir, String(jedi.name), perfect)


func _apply_aim_assist(hit_pt: Vector3, phys_dir: Vector3, cone_deg: float, weight: float, bolt: BlasterBolt) -> Vector3:
	if not is_inside_tree():
		return phys_dir
	var cos_cone := cos(deg_to_rad(cone_deg))
	var best_dir := Vector3.ZERO
	var best_score := cos_cone
	var tree := get_tree()
	if tree != null:
		for raw_n: Variant in tree.get_nodes_in_group("trooper"):
			if not is_instance_valid(raw_n):
				continue
			var c := raw_n as CharacterBase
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
		for raw_p: Variant in tree.get_nodes_in_group("physics_props"):
			if not is_instance_valid(raw_p) or not (raw_p is Node3D):
				continue
			var p := raw_p as Node3D
			if p.get("is_explosive") != true:
				continue
			if p.get("has_exploded") == true:
				continue
			var p_pos := p.global_position + Vector3(0.0, 0.45, 0.0)
			var to_p := p_pos - hit_pt
			var lsq_p := to_p.length_squared()
			if lsq_p < 0.36 or lsq_p > 3600.0:
				continue
			var nd_p := to_p / sqrt(lsq_p)
			var dt_p := nd_p.dot(phys_dir)
			if dt_p >= cos_cone and dt_p > best_score:
				best_score = dt_p
				best_dir = nd_p
		# Magnetize cleanly onto hovering Marksman-H Training Remotes in Lightsaber Dojo!
		for raw_rem: Variant in tree.get_nodes_in_group("dojo_remote"):
			if not is_instance_valid(raw_rem) or not (raw_rem is Node3D):
				continue
			var rem := raw_rem as Node3D
			if rem.get("is_destroyed") == true:
				continue
			var to_r := rem.global_position - hit_pt
			var lsq_r := to_r.length_squared()
			if lsq_r < 0.25 or lsq_r > 3600.0:
				continue
			var dist_r := sqrt(lsq_r)
			var nd_r := to_r / dist_r
			var dt_r := nd_r.dot(phys_dir)
			if dt_r >= cos_cone:
				var score_r := dt_r + clampf(1.0 - dist_r / 20.0, 0.0, 1.0) * 0.024
				if score_r > best_score:
					best_score = score_r
					best_dir = nd_r
	if best_dir != Vector3.ZERO:
		return phys_dir.lerp(best_dir, weight).normalized()
	if weight >= 0.95 and is_instance_valid(bolt):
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


# ==============================================================================
# DIEGETIC 3D LIGHTSABER HILT SWITCH-COLLAR GAUGE (POSTURE, KYBER, 2H LOCK)
# ==============================================================================

func get_diegetic_saber_gauge_node() -> Node3D:
	return _saber_gauge_root


func _build_diegetic_saber_gauge() -> void:
	if saber == null or not is_instance_valid(saber):
		return
	if _saber_gauge_root != null and is_instance_valid(_saber_gauge_root):
		return
	if _saber_gauge_frame_mat == null:
		_saber_gauge_frame_mat = StandardMaterial3D.new()
		_saber_gauge_frame_mat.albedo_color = Color(0.09, 0.10, 0.125, 1.0)
		_saber_gauge_frame_mat.metallic = 0.90
		_saber_gauge_frame_mat.roughness = 0.24
	if _saber_gauge_bezel_mat == null:
		_saber_gauge_bezel_mat = StandardMaterial3D.new()
		_saber_gauge_bezel_mat.albedo_color = Color(0.76, 0.60, 0.28, 1.0)
		_saber_gauge_bezel_mat.metallic = 0.94
		_saber_gauge_bezel_mat.roughness = 0.22
	if _saber_gauge_track_mat == null:
		_saber_gauge_track_mat = StandardMaterial3D.new()
		_saber_gauge_track_mat.albedo_color = Color(0.02, 0.028, 0.042, 1.0)
		_saber_gauge_track_mat.metallic = 0.35
		_saber_gauge_track_mat.roughness = 0.18

	_saber_gauge_root = Node3D.new()
	_saber_gauge_root.name = "VRDiegeticSaberGauge"
	_saber_gauge_root.add_to_group("fpv_visible")
	# Mounted flush on the user-facing side of the lightsaber switch collar (+Z toward wielder's eyes)
	_saber_gauge_root.position = Vector3(0.0, 0.068, 0.0215)
	saber.add_child(_saber_gauge_root)

	var frame := MeshInstance3D.new()
	frame.name = "SaberGaugeHousing"
	frame.mesh = VRHandVisual._make_rounded_housing_mesh(Vector3(0.0116, 0.052, 0.0056), 0.0018)
	frame.material_override = _saber_gauge_frame_mat
	frame.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	frame.add_to_group("fpv_visible")
	_saber_gauge_root.add_child(frame)

	for sy: float in [-0.0255, 0.0255]:
		var cap := MeshInstance3D.new()
		cap.mesh = VRHandVisual._make_rounded_housing_mesh(Vector3(0.0124, 0.0032, 0.0064), 0.0010)
		cap.position = Vector3(0.0, sy, 0.0002)
		cap.material_override = _saber_gauge_bezel_mat
		cap.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		cap.add_to_group("fpv_visible")
		_saber_gauge_root.add_child(cap)

	var track := MeshInstance3D.new()
	track.name = "SaberPostureTrack"
	track.mesh = VRHandVisual._make_rounded_housing_mesh(Vector3(0.0052, 0.032, 0.0018), 0.0007)
	track.position = Vector3(0.0, 0.0, 0.0024)
	track.material_override = _saber_gauge_track_mat
	track.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	track.add_to_group("fpv_visible")
	_saber_gauge_root.add_child(track)

	# Luminous Guard Posture plasma bar (scales cleanly 0..1 vertically along the switch box)
	_saber_posture_bar = MeshInstance3D.new()
	_saber_posture_bar.name = "SaberPostureBar"
	var pbm := BoxMesh.new()
	pbm.size = Vector3(0.0038, 0.030, 0.0016)
	_saber_posture_bar.mesh = pbm
	_saber_posture_mat = StandardMaterial3D.new()
	_saber_posture_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_saber_posture_mat.albedo_color = Color(0.98, 0.82, 0.28, 1.0)
	_saber_posture_bar.material_override = _saber_posture_mat
	_saber_posture_bar.position = Vector3(0.0, 0.0, 0.0032)
	_saber_posture_bar.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_saber_posture_bar.add_to_group("fpv_visible")
	_saber_gauge_root.add_child(_saber_posture_bar)

	# Top Kyber Power / Saber-Throw Ready crystal dome (matches equipped Kyber crystal color!)
	var pip_sphere := SphereMesh.new()
	pip_sphere.radius = 0.0022
	pip_sphere.height = 0.0044
	pip_sphere.radial_segments = 24
	pip_sphere.rings = 12
	_saber_kyber_pip = MeshInstance3D.new()
	_saber_kyber_pip.name = "KyberReadyPip"
	_saber_kyber_pip.mesh = pip_sphere
	_saber_kyber_mat = StandardMaterial3D.new()
	_saber_kyber_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_saber_kyber_mat.albedo_color = Color(0.28, 0.86, 1.0, 1.0)
	_saber_kyber_pip.material_override = _saber_kyber_mat
	_saber_kyber_pip.position = Vector3(0.0, 0.0205, 0.0032)
	_saber_kyber_pip.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_saber_kyber_pip.add_to_group("fpv_visible")
	_saber_gauge_root.add_child(_saber_kyber_pip)

	# Bottom 2-Handed Grip Lock indicator micro-LED
	_saber_2h_pip = MeshInstance3D.new()
	_saber_2h_pip.name = "TwoHandLockPip"
	_saber_2h_pip.mesh = pip_sphere
	_saber_2h_mat = StandardMaterial3D.new()
	_saber_2h_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_saber_2h_mat.albedo_color = Color(0.14, 0.22, 0.28, 1.0)
	_saber_2h_pip.material_override = _saber_2h_mat
	_saber_2h_pip.position = Vector3(0.0, -0.0205, 0.0032)
	_saber_2h_pip.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_saber_2h_pip.add_to_group("fpv_visible")
	_saber_gauge_root.add_child(_saber_2h_pip)


func _update_diegetic_saber_gauge(_delta: float) -> void:
	if _saber_gauge_root == null or not is_instance_valid(_saber_gauge_root):
		return
	if jedi == null or not is_instance_valid(jedi) or saber == null or not is_instance_valid(saber):
		_saber_gauge_root.visible = false
		return
	_saber_gauge_root.visible = (not jedi.is_dead) and (not is_holstered)
	if not _saber_gauge_root.visible:
		return

	var posture_r := 1.0
	var guard_broken := false
	if "posture" in jedi and "max_posture" in jedi:
		posture_r = clampf(float(jedi.get("posture")) / maxf(1.0, float(jedi.get("max_posture"))), 0.0, 1.0)
	if "is_guard_broken" in jedi:
		guard_broken = bool(jedi.get("is_guard_broken"))

	if _saber_posture_bar != null and is_instance_valid(_saber_posture_bar) and _saber_posture_mat != null:
		var bar_h := maxf(posture_r, 0.04)
		_saber_posture_bar.scale = Vector3(1.0, bar_h, 1.0)
		_saber_posture_bar.position.y = -0.015 + 0.015 * bar_h
		if _saber_parry_flash_t > 0.01:
			_saber_posture_mat.albedo_color = Color(1.0, 0.98, 0.82, 1.0)
		elif guard_broken:
			_saber_posture_mat.albedo_color = Color(1.0, 0.18, 0.12, 1.0)
		elif posture_r <= 0.30:
			_saber_posture_mat.albedo_color = Color(1.0, 0.44, 0.14, 1.0)
		else:
			_saber_posture_mat.albedo_color = Color(0.98, 0.82, 0.28, 1.0)

	if _saber_kyber_mat != null:
		var bcol: Color = saber.blade_color
		var throw_ready: bool = saber.is_ignited and is_instance_valid(jedi.force) and jedi.force.has_energy(VR_SABER_THROW_FORCE_COST)
		if throw_ready:
			_saber_kyber_mat.albedo_color = bcol.lerp(Color.WHITE, 0.22)
		elif saber.is_ignited:
			_saber_kyber_mat.albedo_color = Color(bcol.r * 0.45, bcol.g * 0.45, bcol.b * 0.45, 1.0)
		else:
			_saber_kyber_mat.albedo_color = Color(0.14, 0.16, 0.20, 1.0)

	if _saber_2h_mat != null:
		_saber_2h_mat.albedo_color = Color(0.32, 0.94, 1.0, 1.0) if is_two_handed else Color(0.14, 0.18, 0.24, 1.0)
