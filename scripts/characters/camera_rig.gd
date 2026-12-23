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
@export var third_person_distance: float = 3.55
@export var third_person_shoulder: float = 0.42
@export var third_person_fov: float = 74.0
@export var aim_distance: float = 1.55
@export var aim_shoulder: float = 0.72
@export var aim_height: float = 1.6
@export var aim_fov: float = 46.0
@export var grab_distance: float = 4.8
@export var grab_shoulder: float = 0.55
@export var grab_height: float = 1.85
@export var grab_fov: float = 74.0
@export var first_person_fov: float = 78.0
@export var eye_height: float = 1.62
@export var eye_height_crouch: float = 1.12
@export var pitch_min_deg: float = -70.0
@export var pitch_max_deg: float = 62.0
@export var aim_sensitivity_scale: float = 0.6
@export var capture_mouse_on_activate: bool = true

var target_body: Node3D
var spring_arm: SpringArm3D
var camera: Camera3D

var yaw: float = 0.0
var pitch: float = RECENTER_PITCH
var is_active: bool = false
var is_first_person: bool = false
var is_aiming: bool = false
var is_force_framing: bool = false
## Disable while the right stick / arrow keys steer a Force-grabbed target.
var stick_look_enabled: bool = true
var mouse_look_enabled: bool = true

var _cur_distance: float = 3.4
var _cur_shoulder: float = 0.42
var _cur_height: float = 1.55
var _cur_fov: float = 70.0
var _recentering: bool = false
var _shake: float = 0.0
var _shake_time: float = 0.0
var _smoothed_pos: Vector3 = Vector3.ZERO
var _excluded_targets: Array[RID] = []
var _hidden_geometry: Array[GeometryInstance3D] = []


func _ready() -> void:
	top_level = true
	target_body = get_parent() as Node3D
	_build_nodes()
	_cur_distance = third_person_distance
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
	spring_arm.collision_mask = WORLD_COLLISION_MASK
	spring_arm.margin = 0.06
	spring_arm.spring_length = third_person_distance
	camera = spring_arm.get_node_or_null("Camera3D") as Camera3D
	if camera == null:
		camera = Camera3D.new()
		camera.name = "Camera3D"
		spring_arm.add_child(camera)
	camera.near = 0.05
	camera.far = 900.0
	camera.fov = third_person_fov
	camera.current = false


func _process(delta: float) -> void:
	if target_body == null or not is_instance_valid(target_body) or not is_active:
		return
	_handle_stick_look(delta)
	if InputMap.has_action("camera_center") and Input.is_action_just_pressed("camera_center"):
		recenter()
	_handle_recenter(delta)
	_update_shake(delta)
	_update_transforms(delta, false)


func _unhandled_input(event: InputEvent) -> void:
	if not is_active or not mouse_look_enabled:
		return
	var motion := event as InputEventMouseMotion
	if motion == null or Input.mouse_mode != Input.MOUSE_MODE_CAPTURED:
		return
	var sens := GameConfig.mouse_sensitivity * (aim_sensitivity_scale if is_aiming else 1.0)
	yaw -= motion.relative.x * sens
	pitch -= motion.relative.y * sens
	_clamp_pitch()
	if motion.relative.length() > 2.0:
		_recentering = false


func _handle_stick_look(delta: float) -> void:
	if not stick_look_enabled:
		return
	if not InputMap.has_action("look_left"):
		return
	var look := Input.get_vector("look_left", "look_right", "look_up", "look_down")
	if look.length_squared() < 0.0001:
		return
	var sens := GameConfig.stick_sensitivity * (aim_sensitivity_scale if is_aiming else 1.0)
	yaw -= look.x * sens * delta
	pitch -= look.y * sens * 0.8 * delta
	_clamp_pitch()
	if look.length() > 0.25:
		_recentering = false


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
	var want_distance := third_person_distance
	var want_shoulder := third_person_shoulder
	var want_height := follow_height
	var want_fov := third_person_fov
	if is_first_person:
		want_distance = 0.0
		want_shoulder = 0.0
		want_height = _current_eye_height()
		want_fov = first_person_fov
	elif is_aiming:
		want_distance = aim_distance
		want_shoulder = aim_shoulder
		want_height = aim_height
		want_fov = aim_fov
	elif is_force_framing:
		want_distance = grab_distance
		want_shoulder = grab_shoulder
		want_height = grab_height
		want_fov = grab_fov
	elif target_body != null and target_body.get("is_sprinting") == true:
		want_fov += 5.0
	if target_body != null and target_body.get("is_dead") == true:
		want_height = 0.45
		want_distance = maxf(want_distance, 3.8)
	var k := 1.0 if snap else 1.0 - exp(-10.0 * delta)
	if is_first_person:
		# Snap the eye height quickly so FPV never shows the inside of the head.
		k = 1.0 if snap else 1.0 - exp(-22.0 * delta)
	_cur_distance = lerpf(_cur_distance, want_distance, k)
	_cur_shoulder = lerpf(_cur_shoulder, want_shoulder, k)
	_cur_height = lerpf(_cur_height, want_height, k)
	_cur_fov = lerpf(_cur_fov, want_fov, k)

	if target_body != null and is_instance_valid(target_body) and target_body.is_inside_tree():
		var body_pos: Vector3 = target_body.call("get_camera_follow_position") if target_body.has_method("get_camera_follow_position") else target_body.global_position
		if snap or is_first_person:
			_smoothed_pos = body_pos
		else:
			var kh := 1.0 - exp(-18.0 * delta)
			var kv := 1.0 - exp(-9.0 * delta)
			_smoothed_pos = Vector3(
				lerpf(_smoothed_pos.x, body_pos.x, kh),
				lerpf(_smoothed_pos.y, body_pos.y, kv),
				lerpf(_smoothed_pos.z, body_pos.z, kh))
	if is_inside_tree():
		global_transform = Transform3D(Basis.IDENTITY, _smoothed_pos)
	var basis_cam := get_camera_basis()
	var fpv_offset := Vector3.ZERO
	if is_first_person:
		fpv_offset = get_flat_forward() * FPV_FORWARD_OFFSET
	if spring_arm != null:
		var arm_origin := Vector3(0.0, _cur_height, 0.0) + fpv_offset + basis_cam * Vector3(_cur_shoulder, 0.0, 0.0)
		spring_arm.transform = Transform3D(basis_cam, arm_origin)
		spring_arm.spring_length = _cur_distance
	if camera != null:
		camera.fov = _cur_fov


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
		if capture_mouse_on_activate and DisplayServer.get_name() != "headless":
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
## Body meshes become shadow-only in FPV. Nodes in group "fpv_visible" (and their children) stay visible.
func refresh_first_person_visibility() -> void:
	for gi in _hidden_geometry:
		if is_instance_valid(gi):
			gi.cast_shadow = int(gi.get_meta("o66_fpv_shadow", GeometryInstance3D.SHADOW_CASTING_SETTING_ON)) as GeometryInstance3D.ShadowCastingSetting
			gi.remove_meta("o66_fpv_shadow")
	_hidden_geometry.clear()
	if not is_first_person and not (is_active and XRManager.is_vr_active()):
		return
	if target_body == null:
		return
	var vis := target_body.get("visual_root") as Node3D
	if vis == null:
		return
	_collect_fpv_hidden(vis)


func _collect_fpv_hidden(node: Node) -> void:
	if node.is_in_group("fpv_visible") or node.has_meta("fpv_visible"):
		return
	var gi := node as GeometryInstance3D
	if gi != null:
		gi.set_meta("o66_fpv_shadow", gi.cast_shadow)
		gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_SHADOWS_ONLY
		_hidden_geometry.append(gi)
	for child in node.get_children():
		_collect_fpv_hidden(child)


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
	_shake = clampf(_shake + amount, 0.0, 1.0)


func get_camera_basis() -> Basis:
	if is_active and XRManager.is_vr_active():
		return XRManager.get_head_basis()
	return Basis(Vector3.UP, yaw) * Basis(Vector3.RIGHT, pitch)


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
