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
signal target_lock_changed(new_target: CharacterBase)
signal shoulder_swapped(side: float)

const WORLD_COLLISION_MASK := 1
const RECENTER_PITCH := -0.18
const FPV_FORWARD_OFFSET := 0.1
const RECOIL_SPRING_STIFFNESS := 180.0
const RECOIL_SPRING_DAMPING := 22.0
const LOCK_CONE_HALF_DEG := 65.0
const LOCK_LOS_BREAK_SEC := 2.0
const LOCK_SWITCH_COOLDOWN := 0.28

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
@export var crouch_follow_height: float = 1.16
@export var low_cover_height: float = 1.08
@export var low_cover_distance: float = 2.05
@export var low_cover_shoulder: float = 0.66
@export var high_cover_height: float = 1.42
@export var high_cover_distance: float = 2.12
@export var high_cover_shoulder: float = 0.72
@export var cover_peek_shoulder: float = 0.84
@export var cover_fov: float = 62.0
@export var lock_distance: float = 2.75
@export var lock_height: float = 1.66
@export var lock_shoulder: float = 0.34
@export var lock_fov: float = 66.0
@export var lock_acquire_range: float = 22.0
@export var lock_break_range: float = 26.0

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
var is_in_cover: bool = false
var cover_type: String = "none"
var cover_peek: String = "none"
var cover_peek_blend: float = 0.0
var cover_side: float = 1.0
var shoulder_side: float = 1.0
var lock_target: CharacterBase = null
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
var _recoil_pitch_vel: float = 0.0
var _recoil_yaw_vel: float = 0.0
var _recoil_roll_offset: float = 0.0
var _recoil_roll_vel: float = 0.0
var _stick_ramp: float = 0.0
var _fov_punch: float = 0.0
var _dip_pos: float = 0.0
var _dip_vel: float = 0.0
var _bob_phase: float = 0.0
var _bob_amp: float = 0.0
var _wall_run_roll_target: float = 0.0
var _wall_run_roll_cur: float = 0.0
var _lock_switch_cd: float = 0.0
var _lock_los_lost_t: float = 0.0
var _lock_ray_query: PhysicsRayQueryParameters3D = null
var _excluded_targets: Array[RID] = []
var _hidden_geometry: Array = []
var _near_faded_nodes: Array = []
var _fpv_ads_dof_blend: float = 0.0
var _fpv_dof_attrs: CameraAttributesPractical = null


func _ready() -> void:
	top_level = true
	physics_interpolation_mode = Node.PHYSICS_INTERPOLATION_MODE_OFF
	process_priority = -10
	target_body = get_parent() as Node3D
	_build_nodes()
	if GameConfig != null and GameConfig.has_method("is_left_handed") and bool(GameConfig.call("is_left_handed")):
		shoulder_side = -1.0
		cover_side = -1.0
	if GameConfig != null and GameConfig.has_signal("handedness_changed") and not GameConfig.handedness_changed.is_connected(_on_handedness_changed):
		GameConfig.handedness_changed.connect(_on_handedness_changed)
	_cur_distance = third_person_distance
	_cur_arm_len = third_person_distance
	_cur_shoulder = third_person_shoulder * shoulder_side
	_cur_height = follow_height
	_cur_fov = third_person_fov
	if is_instance_valid(target_body):
		yaw = target_body.global_rotation.y if target_body.is_inside_tree() else target_body.rotation.y
		_smoothed_pos = target_body.global_position if target_body.is_inside_tree() else target_body.position
		if target_body is CollisionObject3D:
			spring_arm.add_excluded_object((target_body as CollisionObject3D).get_rid())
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
	return (GameConfig.get("gameplay_input_blocked") == true) if (GameConfig != null and "gameplay_input_blocked" in GameConfig) else false


func _process(delta: float) -> void:
	if target_body == null or not is_instance_valid(target_body) or not is_active:
		return
	var dt := minf(delta, 0.05)
	_lock_switch_cd = maxf(0.0, _lock_switch_cd - dt)
	if not _input_blocked():
		_handle_stick_look(dt)
		var has_lock_action: bool = InputMap.has_action("target_lock")
		var owner_char: CharacterBase = (target_body as CharacterBase) if (is_instance_valid(target_body) and target_body is CharacterBase) else null
		if has_lock_action:
			var lock_mode: String = str(GameConfig.get("target_lock_mode")) if (GameConfig != null and "target_lock_mode" in GameConfig) else "toggle"
			if lock_mode == "hold":
				if Input.is_action_just_pressed("target_lock"):
					acquire_target_lock(owner_char, true)
				elif Input.is_action_just_released("target_lock"):
					clear_target_lock()
			elif Input.is_action_just_pressed("target_lock"):
				toggle_target_lock(owner_char)
		if InputMap.has_action("camera_center") and Input.is_action_just_pressed("camera_center"):
			if not has_lock_action:
				toggle_target_lock(owner_char)
			else:
				recenter()
		if InputMap.has_action("shoulder_swap") and Input.is_action_just_pressed("shoulder_swap"):
			swap_shoulder()
	_update_target_lock(dt)
	_handle_recenter(dt)
	_update_recoil_and_springs(dt)
	_update_shake(dt)
	_update_transforms(dt, false)
	_update_near_camera_fade()


func _unhandled_input(event: InputEvent) -> void:
	if not is_active or not mouse_look_enabled or _input_blocked():
		return
	var motion := event as InputEventMouseMotion
	if motion == null or Input.mouse_mode != Input.MOUSE_MODE_CAPTURED:
		return
	if lock_target != null and is_instance_valid(lock_target) and not lock_target.is_dead:
		if _lock_switch_cd <= 0.0 and absf(motion.relative.x) > 72.0:
			cycle_target_lock(1.0 if motion.relative.x > 0.0 else -1.0)
		return
	var fov_scale := clampf(_cur_fov / maxf(third_person_fov, 30.0), 0.45, 1.2)
	var sens := GameConfig.mouse_sensitivity * (aim_sensitivity_scale if is_aiming else 1.0) * fov_scale
	var invert_sign := -1.0 if bool(GameConfig.get("invert_y")) else 1.0
	var dyaw: float = -motion.relative.x * sens
	var dpitch: float = -motion.relative.y * sens * invert_sign
	_apply_look_with_recoil_cancel(dyaw, dpitch)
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
	if lock_target != null and is_instance_valid(lock_target) and not lock_target.is_dead:
		if _lock_switch_cd <= 0.0 and absf(look.x) > 0.72 and absf(look.x) > absf(look.y) * 1.25:
			cycle_target_lock(1.0 if look.x > 0.0 else -1.0)
		return
	# P1-30: Radial deadzone + nonlinear power curve + 0.25 s ramp + FOV scaling.
	var norm := clampf((mag - STICK_DEADZONE) / (1.0 - STICK_DEADZONE), 0.0, 1.0)
	var curved := pow(norm, 1.8)
	_stick_ramp = minf(1.0, _stick_ramp + delta / 0.25)
	var fov_scale := clampf(_cur_fov / maxf(third_person_fov, 30.0), 0.45, 1.2)
	var sens := GameConfig.stick_sensitivity * (aim_sensitivity_scale if is_aiming else 1.0) * fov_scale * lerpf(0.55, 1.0, _stick_ramp)
	var dir := look / mag
	var invert_sign := -1.0 if bool(GameConfig.get("invert_y")) else 1.0
	var dyaw: float = -dir.x * curved * sens * delta
	var dpitch: float = -dir.y * curved * sens * 0.8 * delta * invert_sign
	_apply_look_with_recoil_cancel(dyaw, dpitch)
	_clamp_pitch()
	if mag > 0.25:
		_recentering = false


## Division-style recoil pull-down cancellation: pulling down against active muzzle climb cancels
## _recoil_pitch_offset before pushing permanent pitch down (preventing post-burst crosshair dip).
func _apply_look_with_recoil_cancel(delta_yaw: float, delta_pitch: float) -> void:
	var dp: float = delta_pitch
	if dp < 0.0 and _recoil_pitch_offset > 0.0:
		var cancel: float = minf(_recoil_pitch_offset, -dp)
		_recoil_pitch_offset -= cancel
		if _recoil_pitch_vel > 0.0:
			_recoil_pitch_vel = 0.0
		dp += cancel
	elif dp > 0.0 and _recoil_pitch_offset < 0.0:
		var cancel_neg: float = minf(-_recoil_pitch_offset, dp)
		_recoil_pitch_offset += cancel_neg
		if _recoil_pitch_vel < 0.0:
			_recoil_pitch_vel = 0.0
		dp -= cancel_neg
	var dy: float = delta_yaw
	if dy * _recoil_yaw_offset < 0.0:
		var cancel_y: float = minf(absf(_recoil_yaw_offset), absf(dy))
		_recoil_yaw_offset -= signf(_recoil_yaw_offset) * cancel_y
		dy -= signf(dy) * cancel_y
	yaw += dy
	pitch += dp


func swap_shoulder() -> void:
	shoulder_side = -shoulder_side
	shoulder_swapped.emit(shoulder_side)


func get_shoulder_side() -> float:
	return shoulder_side


func set_shoulder_side(side: float) -> void:
	var new_side: float = -1.0 if side < 0.0 else 1.0
	if not is_equal_approx(shoulder_side, new_side):
		shoulder_side = new_side
		shoulder_swapped.emit(shoulder_side)


func _on_handedness_changed(is_left: bool) -> void:
	if not is_instance_valid(target_body):
		return
	if target_body.get("is_player_controlled") != true:
		return
	cover_side = -1.0 if is_left else 1.0
	set_shoulder_side(-1.0 if is_left else 1.0)


## Division 2 cover framing & auto-shoulder peek alignment.
func set_cover_framing(active: bool, ctype: String = "none", peek: String = "none", blend: float = 0.0, side: float = 1.0) -> void:
	var was_in_cover: bool = is_in_cover
	is_in_cover = active
	cover_type = ctype if active else "none"
	cover_peek = peek if active else "none"
	cover_peek_blend = clampf(blend, 0.0, 1.0) if active else 0.0
	cover_side = -1.0 if side < 0.0 else 1.0
	if active and not is_first_person and not (is_active and XRManager.is_vr_active()):
		var auto_sh: bool = (GameConfig.get("auto_shoulder_cover") == true) if (GameConfig != null and "auto_shoulder_cover" in GameConfig) else true
		if auto_sh:
			if absf(side) > 0.1:
				set_shoulder_side(side)
			elif cover_peek == "left_peek":
				set_shoulder_side(-1.0)
			elif cover_peek == "right_peek":
				set_shoulder_side(1.0)
	elif was_in_cover and not active and not is_aiming:
		var keep_sh: bool = (GameConfig.get("shoulder_swap_memory") == true) if (GameConfig != null and "shoulder_swap_memory" in GameConfig) else true
		if not keep_sh:
			set_shoulder_side(1.0)


## Composable additive Wall-Run Dutch-tilt roll in degrees (never conflicts with impact trauma).
func set_wall_run_roll(roll_deg: float) -> void:
	if (is_active and XRManager.is_vr_active()) or GameConfig.reduced_camera_shake:
		_wall_run_roll_target = 0.0
		return
	_wall_run_roll_target = clampf(roll_deg, -18.0, 18.0)


func get_wall_run_roll_deg() -> float:
	return _wall_run_roll_cur


func add_recoil(pitch_deg: float, yaw_deg: float = 0.0) -> void:
	var pr := deg_to_rad(pitch_deg)
	var yr := deg_to_rad(yaw_deg)
	# Crisp 2nd-order Division recoil spring: 25% permanent climb + 75% spring-damped muzzle impulse.
	pitch += pr * 0.25
	yaw += yr * 0.25
	_recoil_pitch_offset = clampf(_recoil_pitch_offset + pr * 0.45, -0.22, 0.26)
	_recoil_yaw_offset = clampf(_recoil_yaw_offset + yr * 0.45, -0.16, 0.16)
	_recoil_pitch_vel = clampf(_recoil_pitch_vel + pr * 4.6, -3.5, 4.2)
	_recoil_yaw_vel = clampf(_recoil_yaw_vel + yr * 4.2, -3.2, 3.2)
	if not (is_active and XRManager.is_vr_active()) and not GameConfig.reduced_camera_shake:
		add_fov_punch(-0.42)
		_recoil_roll_vel = clampf(_recoil_roll_vel + deg_to_rad(randf_range(-0.35, 0.35)) * 12.0, -0.35, 0.35)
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
	# 2nd-order recoil spring (stiffness = 180, damping = 22) with sub-stepping for stability.
	var sub_steps: int = 2 if delta > 0.02 else 1
	var sdt: float = delta / float(sub_steps)
	for _si in sub_steps:
		var acc_p: float = -RECOIL_SPRING_STIFFNESS * _recoil_pitch_offset - RECOIL_SPRING_DAMPING * _recoil_pitch_vel
		_recoil_pitch_vel += acc_p * sdt
		_recoil_pitch_offset = clampf(_recoil_pitch_offset + _recoil_pitch_vel * sdt, -0.22, 0.28)
		var acc_y: float = -RECOIL_SPRING_STIFFNESS * _recoil_yaw_offset - RECOIL_SPRING_DAMPING * _recoil_yaw_vel
		_recoil_yaw_vel += acc_y * sdt
		_recoil_yaw_offset = clampf(_recoil_yaw_offset + _recoil_yaw_vel * sdt, -0.16, 0.16)
		var acc_r: float = -160.0 * _recoil_roll_offset - 20.0 * _recoil_roll_vel
		_recoil_roll_vel += acc_r * sdt
		_recoil_roll_offset = clampf(_recoil_roll_offset + _recoil_roll_vel * sdt, -0.024, 0.024)
	if absf(_recoil_pitch_offset) < 0.00005 and absf(_recoil_pitch_vel) < 0.0005:
		_recoil_pitch_offset = 0.0
		_recoil_pitch_vel = 0.0
	if absf(_recoil_yaw_offset) < 0.00005 and absf(_recoil_yaw_vel) < 0.0005:
		_recoil_yaw_offset = 0.0
		_recoil_yaw_vel = 0.0
	if absf(_recoil_roll_offset) < 0.00005 and absf(_recoil_roll_vel) < 0.0005:
		_recoil_roll_offset = 0.0
		_recoil_roll_vel = 0.0

	_fov_punch *= exp(-8.0 * delta)
	# Smooth composable Wall-Run bank roll (degrees).
	var want_wr: float = 0.0 if ((is_active and XRManager.is_vr_active()) or GameConfig.reduced_camera_shake) else _wall_run_roll_target
	_wall_run_roll_cur = lerpf(_wall_run_roll_cur, want_wr, 1.0 - exp(-10.5 * delta))
	if absf(_wall_run_roll_cur) < 0.005 and absf(want_wr) < 0.005:
		_wall_run_roll_cur = 0.0

	# Damped vertical spring for heavy landing / roll thud camera dip.
	var force := -85.0 * _dip_pos - 14.0 * _dip_vel
	_dip_vel += force * delta
	_dip_pos = clampf(_dip_pos + _dip_vel * delta, -0.28, 0.08)


# ==============================================================================
# FALLEN ORDER R3 COMBAT TARGET LOCK
# ==============================================================================

func acquire_target_lock(owner_body: CharacterBase = null, recenter_if_none: bool = true) -> CharacterBase:
	if is_active and XRManager.is_vr_active():
		clear_target_lock()
		return null
	var owner: CharacterBase = owner_body if is_instance_valid(owner_body) else ((target_body as CharacterBase) if (is_instance_valid(target_body) and target_body is CharacterBase) else null)
	if lock_target != null and is_instance_valid(lock_target) and not lock_target.is_dead:
		return lock_target
	var best: CharacterBase = _find_best_lock_target(owner, lock_acquire_range, LOCK_CONE_HALF_DEG)
	if best != null:
		lock_target = best
		_lock_los_lost_t = 0.0
		_lock_switch_cd = 0.22
		_recentering = false
		target_lock_changed.emit(lock_target)
		return lock_target
	clear_target_lock()
	if recenter_if_none:
		recenter()
	return null


func toggle_target_lock(owner_body: CharacterBase = null) -> CharacterBase:
	if is_active and XRManager.is_vr_active():
		clear_target_lock()
		return null
	if lock_target != null and is_instance_valid(lock_target) and not lock_target.is_dead:
		clear_target_lock()
		return null
	return acquire_target_lock(owner_body, true)


func clear_target_lock() -> void:
	_lock_los_lost_t = 0.0
	var had_ref: bool = (lock_target != null)
	lock_target = null
	if had_ref:
		target_lock_changed.emit(null)


func get_lock_target() -> CharacterBase:
	if lock_target != null and is_instance_valid(lock_target) and not lock_target.is_dead:
		return lock_target
	return null


func cycle_target_lock(dir_sign: float) -> CharacterBase:
	if lock_target == null or not is_instance_valid(lock_target) or lock_target.is_dead:
		return null
	if absf(dir_sign) < 0.01:
		return lock_target
	var owner: CharacterBase = (target_body as CharacterBase) if (is_instance_valid(target_body) and target_body is CharacterBase) else null
	if owner == null or not owner.is_inside_tree():
		return lock_target
	var tree := get_tree()
	if tree == null:
		return lock_target
	var side_s: float = 1.0 if dir_sign > 0.0 else -1.0
	var cam_pos: Vector3 = get_camera_position()
	var cam_basis: Basis = get_camera_basis()
	var cam_fwd: Vector3 = (-cam_basis.z).normalized()
	var cam_right: Vector3 = cam_basis.x.normalized()
	var cur_dir: Vector3 = (lock_target.get_chest_position() - cam_pos).normalized()
	var cur_proj: float = cam_right.dot(cur_dir)
	var max_r_sq: float = lock_acquire_range * lock_acquire_range
	var best: CharacterBase = null
	var best_score: float = INF
	for grp in ["jedi", "trooper"]:
		for raw_n: Variant in tree.get_nodes_in_group(grp):
			if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
				continue
			var cand := raw_n as CharacterBase
			if cand == owner or cand == lock_target:
				continue
			if cand.is_dead or not cand.is_inside_tree() or cand.team == owner.team:
				continue
			var d_sq: float = owner.global_position.distance_squared_to(cand.global_position)
			if d_sq > max_r_sq or d_sq < 0.09:
				continue
			var cand_dir: Vector3 = (cand.get_chest_position() - cam_pos).normalized()
			if cam_fwd.dot(cand_dir) < 0.15:
				continue
			var delta_proj: float = (cam_right.dot(cand_dir) - cur_proj) * side_s
			if delta_proj <= 0.02:
				continue
			if not _has_lock_los(owner, cand):
				continue
			var score: float = delta_proj * 12.0 + sqrt(d_sq) * 0.12
			if score < best_score:
				best_score = score
				best = cand
	if best != null:
		lock_target = best
		_lock_los_lost_t = 0.0
		_lock_switch_cd = LOCK_SWITCH_COOLDOWN
		target_lock_changed.emit(lock_target)
	return lock_target


func _find_best_lock_target(owner: CharacterBase, max_range: float, cone_half_deg: float, exclude_target: CharacterBase = null) -> CharacterBase:
	if owner == null or not is_instance_valid(owner) or not owner.is_inside_tree():
		return null
	var tree := get_tree()
	if tree == null:
		return null
	var cam_pos: Vector3 = get_camera_position()
	var cam_fwd: Vector3 = get_aim_ray_direction()
	var min_dot: float = cos(deg_to_rad(clampf(cone_half_deg, 10.0, 175.0)))
	var max_r_sq: float = max_range * max_range
	var best: CharacterBase = null
	var best_score: float = INF
	for grp in ["jedi", "trooper"]:
		for raw_n: Variant in tree.get_nodes_in_group(grp):
			if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
				continue
			var cand := raw_n as CharacterBase
			if cand == owner or cand == exclude_target:
				continue
			if cand.is_dead or not cand.is_inside_tree() or cand.team == owner.team:
				continue
			var d_sq: float = owner.global_position.distance_squared_to(cand.global_position)
			if d_sq > max_r_sq or d_sq < 0.04:
				continue
			var to_chest: Vector3 = cand.get_chest_position() - cam_pos
			if to_chest.length_squared() < 0.0001:
				continue
			var dot: float = cam_fwd.dot(to_chest.normalized())
			if dot < min_dot:
				continue
			if not _has_lock_los(owner, cand):
				continue
			var dist: float = sqrt(d_sq)
			var score: float = dist * (1.0 + (1.0 - clampf(dot, -1.0, 1.0)) * 2.8)
			if score < best_score:
				best_score = score
				best = cand
	return best


func _has_lock_los(owner: CharacterBase, cand: CharacterBase) -> bool:
	if not is_instance_valid(owner) or not is_instance_valid(cand) or not owner.is_inside_tree():
		return false
	var world := owner.get_world_3d()
	if world == null or world.direct_space_state == null:
		return true
	if _lock_ray_query == null:
		_lock_ray_query = PhysicsRayQueryParameters3D.new()
		_lock_ray_query.collision_mask = WORLD_COLLISION_MASK
		_lock_ray_query.collide_with_areas = false
		_lock_ray_query.collide_with_bodies = true
		_lock_ray_query.hit_from_inside = false
	_lock_ray_query.from = owner.get_aim_origin()
	_lock_ray_query.to = cand.get_chest_position()
	_lock_ray_query.exclude = [owner.get_rid(), cand.get_rid()]
	return world.direct_space_state.intersect_ray(_lock_ray_query).is_empty()


func _auto_switch_lock_target(owner: CharacterBase, max_range: float = 18.0) -> bool:
	var auto_switch: bool = (GameConfig.get("target_lock_auto_switch") == true) if (GameConfig != null and "target_lock_auto_switch" in GameConfig) else true
	if not auto_switch or owner == null or not is_instance_valid(owner) or owner.is_dead:
		clear_target_lock()
		return false
	var excl: CharacterBase = lock_target if (lock_target != null and is_instance_valid(lock_target)) else null
	var next_t: CharacterBase = _find_best_lock_target(owner, max_range, 125.0, excl)
	if next_t != null:
		lock_target = next_t
		_lock_los_lost_t = 0.0
		_lock_switch_cd = 0.22
		target_lock_changed.emit(lock_target)
		return true
	clear_target_lock()
	return false


func _update_target_lock(delta: float) -> void:
	if lock_target == null:
		return
	var lock_mode: String = str(GameConfig.get("target_lock_mode")) if (GameConfig != null and "target_lock_mode" in GameConfig) else "toggle"
	if lock_mode == "hold" and InputMap.has_action("target_lock") and not Input.is_action_pressed("target_lock"):
		clear_target_lock()
		return
	if is_active and XRManager.is_vr_active():
		clear_target_lock()
		return
	var owner: CharacterBase = (target_body as CharacterBase) if (is_instance_valid(target_body) and target_body is CharacterBase) else null
	if owner == null or owner.is_dead:
		clear_target_lock()
		return
	if not is_instance_valid(lock_target) or lock_target.is_dead or not lock_target.is_inside_tree():
		_auto_switch_lock_target(owner, 18.0)
		return
	var dist: float = owner.global_position.distance_to(lock_target.global_position)
	if dist > lock_break_range:
		clear_target_lock()
		return
	if _has_lock_los(owner, lock_target):
		_lock_los_lost_t = 0.0
	else:
		_lock_los_lost_t += delta
		if _lock_los_lost_t >= LOCK_LOS_BREAK_SEC:
			_auto_switch_lock_target(owner, 18.0)
			return
	if lock_target == null or not is_instance_valid(lock_target):
		return
	var from_pos: Vector3 = owner.global_position + Vector3(0.0, _cur_height, 0.0)
	var tgt_pos: Vector3 = lock_target.get_chest_position()
	var to_tgt: Vector3 = tgt_pos - from_pos
	var flat_len: float = Vector2(to_tgt.x, to_tgt.z).length()
	if flat_len > 0.15:
		var target_yaw: float = atan2(-to_tgt.x, -to_tgt.z)
		var target_pitch: float = clampf(atan2(to_tgt.y, flat_len) - 0.05, -0.44, 0.28)
		var lk: float = 1.0 - exp(-10.5 * delta)
		yaw = lerp_angle(yaw, target_yaw, lk)
		pitch = lerpf(pitch, target_pitch, lk)
		_clamp_pitch()


func _handle_recenter(delta: float) -> void:
	if not _recentering or not is_instance_valid(target_body):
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
	if is_instance_valid(target_body) and target_body.get("is_crouching") == true:
		return eye_height_crouch
	return eye_height


func _update_transforms(delta: float, snap: bool) -> void:
	var cfg_fov := float(GameConfig.get("camera_fov")) if "camera_fov" in GameConfig else third_person_fov
	var base_tpv_fov := clampf(cfg_fov, 55.0, 95.0)
	var body_valid: bool = is_instance_valid(target_body)
	var is_jedi: bool = body_valid and str(target_body.get("team")) == "jedi"
	var is_sprinting: bool = body_valid and target_body.get("is_sprinting") == true
	var is_crouching_now: bool = body_valid and target_body.get("is_crouching") == true
	var has_lock: bool = lock_target != null and is_instance_valid(lock_target) and not lock_target.is_dead
	var want_distance := third_person_distance
	var want_shoulder := third_person_shoulder * shoulder_side
	var want_height := crouch_follow_height if is_crouching_now else follow_height
	var want_fov := base_tpv_fov
	if is_first_person:
		want_distance = 0.0
		want_shoulder = 0.0
		want_height = _current_eye_height()
		var using_pistol := body_valid and target_body.has_method("is_using_pistol") and bool(target_body.call("is_using_pistol"))
		var want_ads_fov := fpv_pistol_ads_fov if using_pistol else fpv_ads_fov
		want_fov = want_ads_fov if is_aiming else clampf(cfg_fov + 8.0, 66.0, 104.0)
	elif is_in_cover:
		var is_low_cov: bool = (cover_type == "low")
		var c_dist: float = low_cover_distance if is_low_cov else high_cover_distance
		var c_height: float = low_cover_height if is_low_cov else high_cover_height
		var c_shoulder_mag: float = low_cover_shoulder if is_low_cov else high_cover_shoulder
		var peek_b: float = maxf(cover_peek_blend, 1.0 if is_aiming else 0.0)
		if peek_b > 0.01:
			var side_peek: bool = (cover_peek == "left_peek" or cover_peek == "right_peek")
			var peek_sh_mag: float = cover_peek_shoulder if side_peek else aim_shoulder
			var peek_h: float = aim_height if (cover_peek == "top_peek" or not is_low_cov) else lerpf(low_cover_height + 0.34, aim_height, peek_b)
			want_distance = lerpf(c_dist, aim_distance, peek_b)
			want_shoulder = lerpf(c_shoulder_mag, peek_sh_mag, peek_b) * shoulder_side
			want_height = lerpf(c_height, peek_h, peek_b)
			want_fov = lerpf(cover_fov, aim_fov, peek_b)
		else:
			want_distance = c_dist
			want_shoulder = c_shoulder_mag * shoulder_side
			want_height = c_height
			want_fov = cover_fov
	elif is_aiming:
		want_distance = aim_distance
		want_shoulder = aim_shoulder * shoulder_side
		want_height = (crouch_follow_height + 0.08) if is_crouching_now else aim_height
		want_fov = aim_fov
	elif is_force_framing:
		want_distance = grab_distance
		want_shoulder = grab_shoulder * shoulder_side
		want_height = grab_height
		want_fov = grab_fov
	elif has_lock:
		want_distance = lock_distance
		want_shoulder = lock_shoulder * shoulder_side
		want_height = crouch_follow_height if is_crouching_now else lock_height
		want_fov = lock_fov
		if is_sprinting:
			want_fov += 2.5
			want_distance += 0.20
	elif is_sprinting:
		want_fov += 3.5 if is_jedi else 3.0
		want_distance += 0.25 if is_jedi else 0.32
	if body_valid and target_body.get("is_dead") == true:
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
	var spine_origin := Vector3(0.0, _cur_height + _dip_pos + bob_y, 0.0) + fpv_offset
	var safe_shoulder: float = _cur_shoulder
	var space_3d: PhysicsDirectSpaceState3D = get_world_3d().direct_space_state if (is_inside_tree() and get_world_3d() != null) else null
	var excl: Array[RID] = []
	if not is_first_person and space_3d != null and _arm_query != null:
		if is_instance_valid(target_body) and target_body is CollisionObject3D:
			excl.append((target_body as CollisionObject3D).get_rid())
		for rid in _excluded_targets:
			excl.append(rid)
		_arm_query.exclude = excl
		# Stage 1: Wall-safe lateral shoulder cast from spine center so neither left nor right shoulder clips pillars/walls.
		if absf(safe_shoulder) > 0.02:
			_arm_query.transform = Transform3D(Basis.IDENTITY, _smoothed_pos + spine_origin)
			_arm_query.motion = basis_cam.x * safe_shoulder
			var cast_lat := space_3d.cast_motion(_arm_query)
			if cast_lat.size() >= 1 and cast_lat[0] < 1.0:
				var clamped_sh: float = safe_shoulder * cast_lat[0] - signf(safe_shoulder) * 0.06
				if signf(clamped_sh) != signf(safe_shoulder):
					clamped_sh = 0.0
				safe_shoulder = clamped_sh
	var arm_origin := spine_origin + basis_cam * Vector3(safe_shoulder, 0.0, 0.0)
	var target_arm_len := _cur_distance
	if is_first_person or _cur_distance <= 0.01:
		target_arm_len = 0.0
	elif space_3d != null and _arm_query != null:
		# Stage 2: Backward spring-arm cast from the wall-safe shoulder pivot.
		_arm_query.transform = Transform3D(Basis.IDENTITY, _smoothed_pos + arm_origin)
		_arm_query.motion = basis_cam.z * _cur_distance
		_arm_query.exclude = excl
		var cast := space_3d.cast_motion(_arm_query)
		if cast.size() >= 1 and cast[0] < 1.0:
			target_arm_len = clampf(_cur_distance * cast[0] - 0.06, 0.25, _cur_distance)
	if snap or is_first_person:
		_cur_arm_len = target_arm_len
	elif target_arm_len < _cur_arm_len:
		_cur_arm_len = lerpf(_cur_arm_len, target_arm_len, 1.0 - exp(-18.0 * delta))
	else:
		_cur_arm_len = lerpf(_cur_arm_len, target_arm_len, 1.0 - exp(-5.0 * delta))
	if is_instance_valid(spring_arm):
		spring_arm.transform = Transform3D(basis_cam, arm_origin)
		spring_arm.spring_length = _cur_arm_len
	if is_instance_valid(camera):
		camera.position = Vector3(0.0, 0.0, _cur_arm_len)
		camera.fov = clampf(_cur_fov + _fov_punch, 32.0, 110.0)


## Realistic near-field weapon Depth-of-Field blur during desktop First-Person ADS:
## keeps distant targets & Temple arena 100% razor sharp while softening the near blaster receiver/hands (< 0.90 m).
func _update_fpv_ads_dof(delta: float, snap: bool) -> void:
	var body_valid: bool = is_instance_valid(target_body)
	var target_dead: bool = body_valid and ("is_dead" in target_body) and (target_body.get("is_dead") == true)
	var overheated: bool = body_valid and target_body.has_method("is_weapon_overheated") and (target_body.call("is_weapon_overheated") == true)
	var allow_dof: bool = is_first_person and is_aiming and not target_dead and not overheated and not (is_active and XRManager.is_vr_active())
	var want_dof := 1.0 if allow_dof else 0.0
	var dk := 1.0 if snap else 1.0 - exp(-13.0 * maxf(delta, 0.001))
	_fpv_ads_dof_blend = lerpf(_fpv_ads_dof_blend, want_dof, dk)
	if not is_instance_valid(camera):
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
	if not is_instance_valid(camera) or not is_inside_tree() or (is_active and XRManager.is_vr_active()):
		for raw_gi: Variant in _near_faded_nodes:
			if is_instance_valid(raw_gi) and raw_gi is GeometryInstance3D:
				(raw_gi as GeometryInstance3D).visible = true
		_near_faded_nodes.clear()
		return
	var cam_pos := camera.global_position
	# Hysteresis (hide < 0.42 m, restore > 0.62 m) prevents strobing near the threshold.
	var keep_hidden: Array = []
	for raw_gi: Variant in _near_faded_nodes:
		if not is_instance_valid(raw_gi) or not (raw_gi is GeometryInstance3D):
			continue
		var gi := raw_gi as GeometryInstance3D
		if gi.global_position.distance_to(cam_pos) > 0.62:
			gi.visible = true
		else:
			keep_hidden.append(gi)
	_near_faded_nodes = keep_hidden
	var tree := get_tree()
	if tree == null:
		return
	for grp in ["jedi", "trooper"]:
		for raw_n: Variant in tree.get_nodes_in_group(grp):
			if not is_instance_valid(raw_n) or not (raw_n is Node3D):
				continue
			var c := raw_n as Node3D
			if c == target_body:
				continue
			if c.global_position.distance_to(cam_pos) > 2.0:
				continue
			var raw_vr: Variant = c.get("visual_root")
			if not is_instance_valid(raw_vr) or not (raw_vr is Node3D):
				continue
			var vr := raw_vr as Node3D
			var cached_geoms: Array = []
			var has_cache := false
			if vr.has_meta("o66_cam_fade_geoms"):
				var raw_meta: Variant = vr.get_meta("o66_cam_fade_geoms")
				if raw_meta is Array:
					cached_geoms = raw_meta as Array
					has_cache = true
			if not has_cache:
				cached_geoms = vr.find_children("*", "GeometryInstance3D", true, false)
				vr.set_meta("o66_cam_fade_geoms", cached_geoms)
			var cache_dirty := false
			for raw_child: Variant in cached_geoms:
				if not is_instance_valid(raw_child):
					cache_dirty = true
					continue
				if not (raw_child is GeometryInstance3D):
					continue
				var gi := raw_child as GeometryInstance3D
				if gi.visible and gi.global_position.distance_to(cam_pos) < 0.42:
					gi.visible = false
					_near_faded_nodes.append(gi)
			if cache_dirty:
				cached_geoms = vr.find_children("*", "GeometryInstance3D", true, false)
				vr.set_meta("o66_cam_fade_geoms", cached_geoms)
				for raw_child: Variant in cached_geoms:
					if not is_instance_valid(raw_child) or not (raw_child is GeometryInstance3D):
						continue
					var gi := raw_child as GeometryInstance3D
					if gi.visible and gi.global_position.distance_to(cam_pos) < 0.42:
						gi.visible = false
						_near_faded_nodes.append(gi)


func _update_shake(delta: float) -> void:
	_shake_time += delta
	_shake = maxf(0.0, _shake - 1.8 * delta)
	if not is_instance_valid(camera):
		return
	var amp := _shake * _shake
	var t := _shake_time
	camera.h_offset = (sin(t * 47.3) * 0.10 + sin(t * 23.1 + 1.7) * 0.05) * amp
	camera.v_offset = (sin(t * 39.7 + 0.6) * 0.09 + sin(t * 19.3 + 2.4) * 0.045) * amp
	var shake_roll: float = sin(t * 31.0 + 0.3) * 0.035 * amp
	var wall_roll_rad: float = deg_to_rad(_wall_run_roll_cur)
	# Composable additive roll channel: Wall-Run banking + recoil micro-roll + trauma shake never fight!
	camera.rotation.z = wall_roll_rad + _recoil_roll_offset + shake_roll


# ==============================================================================
# PUBLIC API
# ==============================================================================

func set_active(enabled: bool) -> void:
	is_active = enabled
	if not enabled:
		clear_target_lock()
		_wall_run_roll_target = 0.0
		_wall_run_roll_cur = 0.0
	# Inactive rigs (bots) are fully disabled so 30+ idle spring arms don't raycast every frame.
	process_mode = Node.PROCESS_MODE_INHERIT if enabled else Node.PROCESS_MODE_DISABLED
	if is_instance_valid(camera):
		camera.current = enabled and not XRManager.is_vr_active()
	if enabled:
		if is_instance_valid(target_body) and target_body.is_inside_tree():
			yaw = target_body.global_rotation.y
		_update_transforms(0.0, true)
		if capture_mouse_on_activate and DisplayServer.get_name() != "headless" and not _input_blocked():
			Input.mouse_mode = Input.MOUSE_MODE_CAPTURED


func recenter() -> void:
	_recentering = true


func snap_behind_target() -> void:
	if is_instance_valid(target_body):
		yaw = target_body.global_rotation.y
		pitch = RECENTER_PITCH
	_recentering = false
	_update_transforms(0.0, true)


func set_yaw_pitch(new_yaw: float, new_pitch: float) -> void:
	yaw = wrapf(new_yaw, -PI, PI)
	pitch = new_pitch
	_clamp_pitch()


func set_aim_zoom(active: bool) -> void:
	var was_aiming: bool = is_aiming
	is_aiming = active
	if was_aiming and not active and not is_in_cover:
		var keep_sh: bool = (GameConfig.get("shoulder_swap_memory") == true) if (GameConfig != null and "shoulder_swap_memory" in GameConfig) else true
		if not keep_sh:
			set_shoulder_side(1.0)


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
	for raw_gi: Variant in _hidden_geometry:
		if is_instance_valid(raw_gi) and raw_gi is GeometryInstance3D:
			var gi := raw_gi as GeometryInstance3D
			gi.cast_shadow = int(gi.get_meta("o66_fpv_shadow", GeometryInstance3D.SHADOW_CASTING_SETTING_ON)) as GeometryInstance3D.ShadowCastingSetting
			gi.remove_meta("o66_fpv_shadow")
	_hidden_geometry.clear()
	var vr_active := is_active and XRManager.is_vr_active()
	if not is_first_person and not vr_active:
		return
	if not is_instance_valid(target_body):
		return
	var vis_raw: Variant = target_body.get("visual_root")
	if not is_instance_valid(vis_raw) or not (vis_raw is Node3D):
		return
	var vis := vis_raw as Node3D
	var use_full_body := fpv_full_body_awareness and is_first_person and not vr_active and str(target_body.get("team")) == "trooper"
	_collect_fpv_hidden(vis, use_full_body)


func _collect_fpv_hidden(node: Node, trooper_full_body: bool = false) -> void:
	if not is_instance_valid(node):
		return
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
	if node is GeometryInstance3D:
		var gi := node as GeometryInstance3D
		gi.set_meta("o66_fpv_shadow", gi.cast_shadow)
		gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_SHADOWS_ONLY
		_hidden_geometry.append(gi)
	for child in node.get_children():
		_collect_fpv_hidden(child, false)


## Pulls the camera back/up to frame a Force-grabbed target; `target` is excluded from spring-arm collision.
func set_force_grab_framing(active: bool, target: Node3D = null) -> void:
	is_force_framing = active
	if not is_instance_valid(spring_arm):
		return
	if active:
		if is_instance_valid(target) and target is CollisionObject3D:
			var rid := (target as CollisionObject3D).get_rid()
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
	if is_instance_valid(camera) and camera.is_inside_tree():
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
	if is_instance_valid(target_body) and target_body is CollisionObject3D:
		exclude.append((target_body as CollisionObject3D).get_rid())
	var q := PhysicsRayQueryParameters3D.create(from, to, mask, exclude)
	var hit := space.intersect_ray(q)
	if hit.is_empty():
		return to
	return hit["position"]
