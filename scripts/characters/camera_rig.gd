class_name CameraRig
extends Node3D
## Third-person / first-person camera rig for player characters.
##
## - Smooth SpringArm3D orbit (collides with world layer 1 only, excludes its own body and any Force-grabbed target).
## - Yaw/pitch from mouse (GameConfig.mouse_sensitivity) and right stick (GameConfig.stick_sensitivity).
## - R3 / `camera_center` smoothly recenters behind the character's facing.
## - Division-style over-shoulder aim zoom, first-person eye camera (1.62 m / crouch 1.12 m), Force grab framing,
##   trauma-based screen shake.
## - get_camera_basis(), get_camera_position(), get_aim_ray_direction() are pure math and work headless.
##
## Lives as a child of the CharacterBody3D but runs `top_level` so it smooths independently of body rotation.

signal first_person_changed(enabled: bool)

const WORLD_COLLISION_MASK := 1
const RECENTER_PITCH := -0.18
const FPV_FORWARD_OFFSET := 0.1

@export var follow_height: float = 1.48
@export var third_person_distance: float = 2.02
@export var third_person_shoulder: float = 0.42
@export var third_person_fov: float = 68.0
@export var aim_distance: float = 1.24
@export var aim_shoulder: float = 0.58
@export var aim_height: float = 1.56
@export var aim_fov: float = 46.0
@export var fpv_ads_fov: float = 42.0
@export var fpv_pistol_ads_fov: float = 52.0
@export var fpv_ads_dof_amount: float = 0.14
@export var fpv_ads_dof_near_distance: float = 0.80
@export var fpv_ads_dof_near_transition: float = 0.38
@export var grab_distance: float = 3.35
@export var grab_shoulder: float = 0.48
@export var grab_height: float = 1.72
@export var grab_fov: float = 70.0
@export var first_person_fov: float = 78.0
@export var eye_height: float = 1.62
@export var eye_height_crouch: float = 1.12
@export var fpv_full_body_awareness: bool = true
@export var pitch_min_deg: float = -70.0
@export var pitch_max_deg: float = 62.0
@export var aim_sensitivity_scale: float = 0.6
@export var capture_mouse_on_activate: bool = true

const WORLD_PROP_MASK := 1 | 4
const STICK_DEADZONE := 0.12

var target_body: Node3D
var spring_arm: SpringArm3D
var camera: Camera3D

var yaw: float = 0.0
var pitch: float = RECENTER_PITCH
var is_active: bool = false
var is_first_person: bool = false
var is_aiming: bool = false
var is_force_framing: bool = false
var shoulder_side: float = 1.0
## Disable while the right stick / arrow keys steer a Force-grabbed target.
var stick_look_enabled: bool = true
var mouse_look_enabled: bool = true

var _cur_distance: float = 2.02
var _cur_arm_len: float = 2.02
var _cur_shoulder: float = 0.42
var _cur_height: float = 1.48
var _cur_fov: float = 68.0
var _arm_probe_shape: SphereShape3D = null
var _arm_query: PhysicsShapeQueryParameters3D = null
var _recentering: bool = false
var _shake: float = 0.0
var _shake_time: float = 0.0
var _smoothed_pos: Vector3 = Vector3.ZERO
var _recoil_pitch_offset: float = 0.0
var _recoil_yaw_offset: float = 0.0
var _stick_ramp: float = 0.0
var _fov_punch: float = 0.0
var _dip_pos: float = 0.0
var _dip_vel: float = 0.0
var _bob_phase: float = 0.0
var _bob_amp: float = 0.0
var _excluded_targets: Array[RID] = []
var _hidden_geometry: Array[GeometryInstance3D] = []
var _near_faded_nodes: Array[GeometryInstance3D] = []
var _fpv_ads_dof_blend: float = 0.0
var _fpv_dof_attrs: CameraAttributesPractical = null


func _ready() -> void:
	top_level = true
	physics_interpolation_mode = Node.PHYSICS_INTERPOLATION_MODE_OFF
	process_priority = -10
	target_body = get_parent() as Node3D
	_build_nodes()
	_cur_distance = third_person_distance
	_cur_arm_len = third_person_distance
	_cur_shoulder = third_person_shoulder
	_cur_height = follow_height
	_cur_fov = third_person_fov
	if target_body != null:
		yaw = target_body.global_rotation.y if target_body.is_inside_tree() else target_body.rotation.y
		_smoothed_pos = target_body.global_position if target_body.is_inside_tree() else target_body.position
		var body := target_body as CollisionObject3D
		if body != null:
			spring_arm.add_excluded_object(body.get_rid())
	_update_transforms(0.0, true)


## Node layout (kept compatible with scenes/characters/*.tscn): CameraRig/SpringArm3D/Camera3D.
## The SpringArm3D itself carries the yaw/pitch orbit rotation and shoulder offset.
func _build_nodes() -> void:
	spring_arm = get_node_or_null("SpringArm3D") as SpringArm3D
	if spring_arm == null:
		spring_arm = SpringArm3D.new()
		spring_arm.name = "SpringArm3D"
		add_child(spring_arm)
	var probe := SphereShape3D.new()
	probe.radius = 0.2
	spring_arm.shape = probe
	# Disable internal 60 Hz SpringArm3D snapping; collision is smoothed via cast_motion() in _update_transforms().
	spring_arm.collision_mask = 0
	spring_arm.margin = 0.06
	spring_arm.spring_length = third_person_distance
	_arm_probe_shape = SphereShape3D.new()
	_arm_probe_shape.radius = 0.22
	_arm_query = PhysicsShapeQueryParameters3D.new()
	_arm_query.shape = _arm_probe_shape
	_arm_query.collision_mask = WORLD_COLLISION_MASK
	_arm_query.collide_with_areas = false
	camera = spring_arm.get_node_or_null("Camera3D") as Camera3D
	if camera == null:
		camera = Camera3D.new()
		camera.name = "Camera3D"
		spring_arm.add_child(camera)
	camera.near = 0.05
	camera.far = 1400.0
	camera.fov = third_person_fov
	camera.current = false


func _input_blocked() -> bool:
	return bool(GameConfig.get("gameplay_input_blocked")) if "gameplay_input_blocked" in GameConfig else false


func _process(delta: float) -> void:
	if target_body == null or not is_instance_valid(target_body) or not is_active:
		return
	var dt := minf(delta, 0.05)
	if not _input_blocked():
		_handle_stick_look(dt)
		if InputMap.has_action("camera_center") and Input.is_action_just_pressed("camera_center"):
			recenter()
		if InputMap.has_action("shoulder_swap") and Input.is_action_just_pressed("shoulder_swap"):
			swap_shoulder()
	_handle_recenter(dt)
	_update_shake(dt)
	_update_recoil_and_springs(dt)
	_update_transforms(dt, false)
	_update_near_camera_fade()


func _unhandled_input(event: InputEvent) -> void:
	if not is_active or not mouse_look_enabled or _input_blocked():
		return
	var motion := event as InputEventMouseMotion
	if motion == null or Input.mouse_mode != Input.MOUSE_MODE_CAPTURED:
		return
	var fov_scale := clampf(_cur_fov / maxf(third_person_fov, 30.0), 0.45, 1.2)
	var sens := GameConfig.mouse_sensitivity * (aim_sensitivity_scale if is_aiming else 1.0) * fov_scale
	var invert_sign := -1.0 if bool(GameConfig.get("invert_y")) else 1.0
	yaw -= motion.relative.x * sens
	pitch -= motion.relative.y * sens * invert_sign
	_clamp_pitch()
	if motion.relative.length() > 2.0:
		_recentering = false


func _handle_stick_look(delta: float) -> void:
	if not stick_look_enabled:
		return
	if not InputMap.has_action("look_left"):
		return
	var look := Input.get_vector("look_left", "look_right", "look_up", "look_down")
	var mag := look.length()
	if mag < STICK_DEADZONE:
		_stick_ramp = maxf(0.0, _stick_ramp - delta * 5.0)
		return
	# P1-30: Radial deadzone + nonlinear power curve + 0.25 s ramp + FOV scaling.
	var norm := clampf((mag - STICK_DEADZONE) / (1.0 - STICK_DEADZONE), 0.0, 1.0)
	var curved := pow(norm, 1.8)
	_stick_ramp = minf(1.0, _stick_ramp + delta / 0.25)
	var fov_scale := clampf(_cur_fov / maxf(third_person_fov, 30.0), 0.45, 1.2)
	var sens := GameConfig.stick_sensitivity * (aim_sensitivity_scale if is_aiming else 1.0) * fov_scale * lerpf(0.55, 1.0, _stick_ramp)
	var dir := look / mag
	var invert_sign := -1.0 if bool(GameConfig.get("invert_y")) else 1.0
	yaw -= dir.x * curved * sens * delta
	pitch -= dir.y * curved * sens * 0.8 * delta * invert_sign
	_clamp_pitch()
	if mag > 0.25:
		_recentering = false


func swap_shoulder() -> void:
	shoulder_side = -shoulder_side


func get_shoulder_side() -> float:
	return shoulder_side


func set_shoulder_side(side: float) -> void:
	shoulder_side = -1.0 if side < 0.0 else 1.0


func add_recoil(pitch_deg: float, yaw_deg: float = 0.0) -> void:
	var pr := deg_to_rad(pitch_deg)
	var yr := deg_to_rad(yaw_deg)
	# Permanent 30% kick + decaying 70% recoverable muzzle climb.
	pitch += pr * 0.30
	yaw += yr * 0.30
	_recoil_pitch_offset = clampf(_recoil_pitch_offset + pr * 0.70, -0.18, 0.22)
	_recoil_yaw_offset = clampf(_recoil_yaw_offset + yr * 0.70, -0.14, 0.14)
	_clamp_pitch()


func add_landing_dip(amount: float) -> void:
	if (is_active and XRManager.is_vr_active()) or GameConfig.reduced_camera_shake:
		return
	_dip_vel -= clampf(amount, 0.0, 0.35) * 14.5


func add_fov_punch(delta_deg: float) -> void:
	if (is_active and XRManager.is_vr_active()) or GameConfig.reduced_camera_shake:
		return
	_fov_punch = clampf(_fov_punch + delta_deg, -6.0, 6.0)


func _update_recoil_and_springs(delta: float) -> void:
	var rk := exp(-8.5 * delta)
	_recoil_pitch_offset *= rk
	_recoil_yaw_offset *= rk
	_fov_punch *= exp(-8.0 * delta)
	# Damped vertical spring for heavy landing / roll thud camera dip.
	var force := -85.0 * _dip_pos - 14.0 * _dip_vel
	_dip_vel += force * delta
	_dip_pos = clampf(_dip_pos + _dip_vel * delta, -0.28, 0.08)


func _handle_recenter(delta: float) -> void:
	if not _recentering or target_body == null:
		return
	var target_yaw := target_body.global_rotation.y
	var k := 1.0 - exp(-10.0 * delta)
	yaw = lerp_angle(yaw, target_yaw, k)
	pitch = lerpf(pitch, RECENTER_PITCH, k)
	if absf(angle_difference(yaw, target_yaw)) < 0.01 and absf(pitch - RECENTER_PITCH) < 0.01:
		_recentering = false


func _clamp_pitch() -> void:
	pitch = clampf(pitch, deg_to_rad(pitch_min_deg), deg_to_rad(pitch_max_deg))
	yaw = wrapf(yaw, -PI, PI)


func _current_eye_height() -> float:
	if target_body != null and target_body.get("is_crouching") == true:
		return eye_height_crouch
	return eye_height


func _update_transforms(delta: float, snap: bool) -> void:
	var cfg_fov := float(GameConfig.get("camera_fov")) if "camera_fov" in GameConfig else third_person_fov
	var base_tpv_fov := clampf(cfg_fov, 55.0, 95.0)
	var is_jedi: bool = target_body != null and str(target_body.get("team")) == "jedi"
	var is_sprinting: bool = target_body != null and target_body.get("is_sprinting") == true
	var want_distance := third_person_distance
	var want_shoulder := third_person_shoulder * shoulder_side
	var want_height := follow_height
	var want_fov := base_tpv_fov
	if is_first_person:
		want_distance = 0.0
		want_shoulder = 0.0
		want_height = _current_eye_height()
		var using_pistol := target_body != null and target_body.has_method("is_using_pistol") and bool(target_body.call("is_using_pistol"))
		var want_ads_fov := fpv_pistol_ads_fov if using_pistol else fpv_ads_fov
		want_fov = want_ads_fov if is_aiming else clampf(cfg_fov + 8.0, 66.0, 104.0)
	elif is_aiming:
		want_distance = aim_distance
		want_shoulder = aim_shoulder * shoulder_side
		want_height = aim_height
		want_fov = aim_fov
	elif is_force_framing:
		want_distance = grab_distance
		want_shoulder = grab_shoulder * shoulder_side
		want_height = grab_height
		want_fov = grab_fov
	elif is_sprinting:
		want_fov += 3.5 if is_jedi else 3.0
		want_distance += 0.25 if is_jedi else 0.32
	if target_body != null and target_body.get("is_dead") == true:
		want_height = 0.45
		want_distance = maxf(want_distance, 3.8)
	var k := 1.0 if snap else 1.0 - exp(-8.5 * delta)
	var shoulder_k := 1.0 if snap else 1.0 - exp(-11.5 * delta)
	if is_first_person:
		# Snap eye height quickly so FPV never clips the inside of the head.
		k = 1.0 if snap else 1.0 - exp(-22.0 * delta)
	# Instant pull-in when shortening distance, smooth weighted ease-out when widening.
	var dk := 1.0 if snap else (1.0 - exp(-18.0 * delta) if want_distance < _cur_distance else 1.0 - exp(-5.0 * delta))
	_cur_distance = lerpf(_cur_distance, want_distance, dk)
	_cur_shoulder = lerpf(_cur_shoulder, want_shoulder, shoulder_k)
	_cur_height = lerpf(_cur_height, want_height, k)
	var fov_k := 1.0 if snap else (1.0 - exp(-12.5 * delta) if is_first_person else k)
	_cur_fov = lerpf(_cur_fov, want_fov, fov_k)
	_update_fpv_ads_dof(delta, snap)

	# Subtle grounded locomotion gait bob (muted in ADS, standing still, and VR).
	var horiz_speed := 0.0
	var grounded := true
	if target_body != null and is_instance_valid(target_body):
		var v: Variant = target_body.get("velocity")
		if v is Vector3:
			horiz_speed = Vector2((v as Vector3).x, (v as Vector3).z).length()
		if target_body.has_method("is_on_floor"):
			grounded = bool(target_body.call("is_on_floor"))
	if grounded and horiz_speed > 0.6 and not is_aiming and not GameConfig.reduced_camera_shake and not (is_active and XRManager.is_vr_active()):
		_bob_phase += delta * lerpf(5.6, 10.2, clampf(horiz_speed / 7.2, 0.0, 1.0))
		var target_amp := (0.018 if is_first_person else 0.012) * clampf(horiz_speed / 4.2, 0.3, 1.0)
		if is_sprinting:
			target_amp = 0.036 if is_first_person else 0.026
		_bob_amp = lerpf(_bob_amp, target_amp, 1.0 - exp(-10.0 * delta))
	else:
		_bob_amp = lerpf(_bob_amp, 0.0, 1.0 - exp(-10.0 * delta))
	var bob_y := sin(_bob_phase * 2.0) * _bob_amp

	if target_body != null and is_instance_valid(target_body) and target_body.is_inside_tree():
		var body_pos: Vector3 = target_body.global_position
		if snap or is_first_person:
			_smoothed_pos = body_pos
		else:
			var h_rate := 13.5 if is_jedi else 11.5
			var kh := 1.0 - exp(-h_rate * delta)
			var kv := 1.0 - exp(-9.5 * delta)
			_smoothed_pos = Vector3(
				lerpf(_smoothed_pos.x, body_pos.x, kh),
				lerpf(_smoothed_pos.y, body_pos.y, kv),
				lerpf(_smoothed_pos.z, body_pos.z, kh))
			# Clamp horizontal lag <= 0.42 m so heavy rolls/reversals stay framed.
			var lag_xz := Vector2(_smoothed_pos.x - body_pos.x, _smoothed_pos.z - body_pos.z)
			if lag_xz.length() > 0.42:
				lag_xz = lag_xz.normalized() * 0.42
				_smoothed_pos.x = body_pos.x + lag_xz.x
				_smoothed_pos.z = body_pos.z + lag_xz.y
	if is_inside_tree():
		global_transform = Transform3D(Basis.IDENTITY, _smoothed_pos)
	var basis_cam := get_camera_basis()
	var fpv_offset := Vector3.ZERO
	if is_first_person:
		var look_down_k := clampf(-pitch / deg_to_rad(55.0), 0.0, 1.0)
		fpv_offset = get_flat_forward() * (FPV_FORWARD_OFFSET + 0.115 * look_down_k)
	var arm_origin := Vector3(0.0, _cur_height + _dip_pos + bob_y, 0.0) + fpv_offset + basis_cam * Vector3(_cur_shoulder, 0.0, 0.0)
	var target_arm_len := _cur_distance
	if is_first_person or _cur_distance <= 0.01:
		target_arm_len = 0.0
	elif is_inside_tree() and get_world_3d() != null and get_world_3d().direct_space_state != null and _arm_query != null:
		var excl: Array[RID] = []
		var body_col := target_body as CollisionObject3D
		if body_col != null:
			excl.append(body_col.get_rid())
		for rid in _excluded_targets:
			excl.append(rid)
		_arm_query.transform = Transform3D(Basis.IDENTITY, _smoothed_pos + arm_origin)
		_arm_query.motion = basis_cam.z * _cur_distance
		_arm_query.exclude = excl
		var cast := get_world_3d().direct_space_state.cast_motion(_arm_query)
		if cast.size() >= 1 and cast[0] < 1.0:
			target_arm_len = clampf(_cur_distance * cast[0] - 0.06, 0.25, _cur_distance)
	if snap or is_first_person:
		_cur_arm_len = target_arm_len
	elif target_arm_len < _cur_arm_len:
		_cur_arm_len = lerpf(_cur_arm_len, target_arm_len, 1.0 - exp(-18.0 * delta))
	else:
		_cur_arm_len = lerpf(_cur_arm_len, target_arm_len, 1.0 - exp(-5.0 * delta))
	if spring_arm != null:
		spring_arm.transform = Transform3D(basis_cam, arm_origin)
		spring_arm.spring_length = _cur_arm_len
	if camera != null:
		camera.position = Vector3(0.0, 0.0, _cur_arm_len)
		camera.fov = clampf(_cur_fov + _fov_punch, 32.0, 110.0)


## Realistic near-field weapon Depth-of-Field blur during desktop First-Person ADS:
## keeps distant targets & Temple arena 100% razor sharp while softening the near blaster receiver/hands (< 0.90 m).
func _update_fpv_ads_dof(delta: float, snap: bool) -> void:
	var target_dead: bool = target_body != null and ("is_dead" in target_body) and bool(target_body.get("is_dead"))
	var overheated: bool = target_body != null and target_body.has_method("is_weapon_overheated") and bool(target_body.call("is_weapon_overheated"))
	var allow_dof: bool = is_first_person and is_aiming and not target_dead and not overheated and not (is_active and XRManager.is_vr_active())
	var want_dof := 1.0 if allow_dof else 0.0
	var dk := 1.0 if snap else 1.0 - exp(-13.0 * maxf(delta, 0.001))
	_fpv_ads_dof_blend = lerpf(_fpv_ads_dof_blend, want_dof, dk)
	if camera == null:
		return
	var enable_near := _fpv_ads_dof_blend > 0.015 and not GameConfig.is_mobile_renderer()
	if enable_near:
		if _fpv_dof_attrs == null:
			_fpv_dof_attrs = CameraAttributesPractical.new()
			_fpv_dof_attrs.auto_exposure_enabled = false
			_fpv_dof_attrs.exposure_multiplier = 1.0
			_fpv_dof_attrs.dof_blur_far_enabled = false
		_fpv_dof_attrs.dof_blur_near_enabled = true
		_fpv_dof_attrs.dof_blur_near_distance = fpv_ads_dof_near_distance
		_fpv_dof_attrs.dof_blur_near_transition = fpv_ads_dof_near_transition
		_fpv_dof_attrs.dof_blur_amount = clampf(fpv_ads_dof_amount * _fpv_ads_dof_blend, 0.0, 0.35)
		if camera.attributes != _fpv_dof_attrs:
			camera.attributes = _fpv_dof_attrs
	else:
		if _fpv_dof_attrs != null:
			_fpv_dof_attrs.dof_blur_near_enabled = false
			_fpv_dof_attrs.dof_blur_amount = 0.0
		if camera.attributes == _fpv_dof_attrs:
			camera.attributes = null


func get_fpv_ads_dof_state() -> Dictionary:
	return {
		"blend": _fpv_ads_dof_blend,
		"near_enabled": _fpv_dof_attrs != null and _fpv_dof_attrs.dof_blur_near_enabled,
		"amount": _fpv_dof_attrs.dof_blur_amount if _fpv_dof_attrs != null else 0.0,
		"near_distance": _fpv_dof_attrs.dof_blur_near_distance if _fpv_dof_attrs != null else 0.0,
		"fov": _cur_fov,
	}


func _update_near_camera_fade() -> void:
	if camera == null or not is_inside_tree() or (is_active and XRManager.is_vr_active()):
		for gi in _near_faded_nodes:
			if is_instance_valid(gi):
				gi.visible = true
		_near_faded_nodes.clear()
		return
	var cam_pos := camera.global_position
	# Hysteresis (hide < 0.42 m, restore > 0.62 m) prevents strobing near the threshold.
	var keep_hidden: Array[GeometryInstance3D] = []
	for gi in _near_faded_nodes:
		if not is_instance_valid(gi):
			continue
		if gi.global_position.distance_to(cam_pos) > 0.62:
			gi.visible = true
		else:
			keep_hidden.append(gi)
	_near_faded_nodes = keep_hidden
	var tree := get_tree()
	if tree == null:
		return
	for grp in ["jedi", "trooper"]:
		for n in tree.get_nodes_in_group(grp):
			var c := n as Node3D
			if c == null or c == target_body or not is_instance_valid(c):
				continue
			if c.global_position.distance_to(cam_pos) > 2.0:
				continue
			var vr := c.get("visual_root") as Node3D
			if vr == null:
				continue
			for child in vr.find_children("*", "GeometryInstance3D", true, false):
				var gi := child as GeometryInstance3D
				if gi != null and gi.visible and gi.global_position.distance_to(cam_pos) < 0.42:
					gi.visible = false
					_near_faded_nodes.append(gi)


func _update_shake(delta: float) -> void:
	_shake_time += delta
	_shake = maxf(0.0, _shake - 1.8 * delta)
	if camera == null:
		return
	var amp := _shake * _shake
	var t := _shake_time
	camera.h_offset = (sin(t * 47.3) * 0.10 + sin(t * 23.1 + 1.7) * 0.05) * amp
	camera.v_offset = (sin(t * 39.7 + 0.6) * 0.09 + sin(t * 19.3 + 2.4) * 0.045) * amp
	camera.rotation.z = sin(t * 31.0 + 0.3) * 0.035 * amp


# ==============================================================================
# PUBLIC API
# ==============================================================================

func set_active(enabled: bool) -> void:
	is_active = enabled
	# Inactive rigs (bots) are fully disabled so 30+ idle spring arms don't raycast every frame.
	process_mode = Node.PROCESS_MODE_INHERIT if enabled else Node.PROCESS_MODE_DISABLED
	if camera != null:
		camera.current = enabled and not XRManager.is_vr_active()
	if enabled:
		if target_body != null and target_body.is_inside_tree():
			yaw = target_body.global_rotation.y
		_update_transforms(0.0, true)
		if capture_mouse_on_activate and DisplayServer.get_name() != "headless" and not _input_blocked():
			Input.mouse_mode = Input.MOUSE_MODE_CAPTURED


func recenter() -> void:
	_recentering = true


func snap_behind_target() -> void:
	if target_body != null:
		yaw = target_body.global_rotation.y
		pitch = RECENTER_PITCH
	_recentering = false
	_update_transforms(0.0, true)


func set_yaw_pitch(new_yaw: float, new_pitch: float) -> void:
	yaw = wrapf(new_yaw, -PI, PI)
	pitch = new_pitch
	_clamp_pitch()


func set_aim_zoom(active: bool) -> void:
	is_aiming = active


func set_first_person(enabled: bool) -> void:
	if is_first_person == enabled:
		return
	is_first_person = enabled
	refresh_first_person_visibility()
	first_person_changed.emit(enabled)


## Re-applies FPV body hiding (call after the character's meshes change).
## v1.31.0 N4: Desktop Trooper FPV keeps torso chestplate, tactical chest rig, GPU Kama cloth & legs visible
## when looking down, hiding only helmet/visor/pauldron/backpack/neck/TPV arms! VR keeps full body shadow-only.
func refresh_first_person_visibility() -> void:
	for gi in _hidden_geometry:
		if is_instance_valid(gi):
			gi.cast_shadow = int(gi.get_meta("o66_fpv_shadow", GeometryInstance3D.SHADOW_CASTING_SETTING_ON)) as GeometryInstance3D.ShadowCastingSetting
			gi.remove_meta("o66_fpv_shadow")
	_hidden_geometry.clear()
	var vr_active := is_active and XRManager.is_vr_active()
	if not is_first_person and not vr_active:
		return
	if target_body == null:
		return
	var vis := target_body.get("visual_root") as Node3D
	if vis == null:
		return
	var use_full_body := fpv_full_body_awareness and is_first_person and not vr_active and str(target_body.get("team")) == "trooper"
	_collect_fpv_hidden(vis, use_full_body)


func _collect_fpv_hidden(node: Node, trooper_full_body: bool = false) -> void:
	if node.is_in_group("fpv_visible") or node.has_meta("fpv_visible"):
		return
	if trooper_full_body:
		var nm := String(node.name).to_lower()
		# Keep torso armor, utility belt, GPU Kama cloth, hip holster & boots visible when looking down!
		var hide_branch := nm.contains("modulargear_visor") or nm.contains("modulargear_pauldron") \
			or nm.contains("modulargear_backpack") or nm.contains("modulargear_chestrig") \
			or nm.contains("backslingattachment") or nm.contains("headattachment") or nm.contains("helmet")
		if hide_branch:
			_collect_fpv_hidden(node, false)
			return
		for child in node.get_children():
			_collect_fpv_hidden(child, true)
		return
	var gi := node as GeometryInstance3D
	if gi != null:
		gi.set_meta("o66_fpv_shadow", gi.cast_shadow)
		gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_SHADOWS_ONLY
		_hidden_geometry.append(gi)
	for child in node.get_children():
		_collect_fpv_hidden(child, false)


## Pulls the camera back/up to frame a Force-grabbed target; `target` is excluded from spring-arm collision.
func set_force_grab_framing(active: bool, target: Node3D = null) -> void:
	is_force_framing = active
	if spring_arm == null:
		return
	if active:
		var body := target as CollisionObject3D
		if body != null:
			var rid := body.get_rid()
			if not _excluded_targets.has(rid):
				_excluded_targets.append(rid)
				spring_arm.add_excluded_object(rid)
	else:
		for rid in _excluded_targets:
			spring_arm.remove_excluded_object(rid)
		_excluded_targets.clear()


func add_shake(amount: float) -> void:
	var scale := 0.20 if GameConfig.reduced_camera_shake else 1.0
	_shake = clampf(_shake + amount * scale, 0.0, 1.0)


func get_camera_basis() -> Basis:
	if is_active and XRManager.is_vr_active():
		return XRManager.get_head_basis()
	return Basis(Vector3.UP, yaw + _recoil_yaw_offset) * Basis(Vector3.RIGHT, clampf(pitch + _recoil_pitch_offset, deg_to_rad(pitch_min_deg), deg_to_rad(pitch_max_deg)))


func get_camera_position() -> Vector3:
	if is_active and XRManager.is_vr_active():
		return XRManager.get_head_position()
	if camera != null and camera.is_inside_tree():
		return camera.global_position
	var origin := _smoothed_pos + Vector3(0.0, _cur_height, 0.0)
	return origin + get_camera_basis() * Vector3(_cur_shoulder, 0.0, _cur_distance)


func get_aim_ray_direction() -> Vector3:
	return (-get_camera_basis().z).normalized()


func get_flat_forward() -> Vector3:
	var f := -get_camera_basis().z
	f.y = 0.0
	return f.normalized() if f.length_squared() > 0.0001 else Vector3.FORWARD


func get_flat_right() -> Vector3:
	var r := get_camera_basis().x
	r.y = 0.0
	return r.normalized() if r.length_squared() > 0.0001 else Vector3.RIGHT


## World point under the screen-center reticle (raycast against `mask`), or a far point along the aim ray.
func get_aim_point(max_distance: float = 120.0, mask: int = 1 | 2 | 4) -> Vector3:
	var from := get_camera_position()
	var dir := get_aim_ray_direction()
	var to := from + dir * max_distance
	if not is_inside_tree():
		return to
	var space := get_world_3d().direct_space_state
	if space == null:
		return to
	var exclude: Array[RID] = []
	var body := target_body as CollisionObject3D
	if body != null:
		exclude.append(body.get_rid())
	var q := PhysicsRayQueryParameters3D.create(from, to, mask, exclude)
	var hit := space.intersect_ray(q)
	if hit.is_empty():
		return to
	return hit["position"]
