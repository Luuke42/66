class_name VRTelekinesisHandler
extends Node3D
## Synapse-style Jedi Left Off-Hand VR Telekinesis handler (v1.4.0).
##
## - Gaze (60%) + Left Controller Aim (40%) targeting up to 18 m with diegetic 3D cyan halo ring.
## - Left Grip hold (>= 0.65): locks target & maps 3D hand displacement at 3.2x amplification.
## - 120 ms wrist-flick velocity buffer: releasing Grip with speed >= 1.6 m/s throws target!
## - Left Trigger while grabbing: Force Surge (10 Force, 30 m/s violent launch).
## - Left Trigger (empty hand): hold to charge Force Push, release to blast cone.
## - Left X (ax_button): Force Pull into suspended close Force Hold.

const TARGET_RANGE := 18.0
const TARGET_MIN_DOT := 0.50
const GRIP_THRESHOLD := 0.65
const TRIGGER_THRESHOLD := 0.55
const DISPLACEMENT_AMP := 3.2
const FLICK_WINDOW_SEC := 0.12
const FLICK_MIN_SPEED := 1.6
const FLICK_LAUNCH_SCALE := 3.6
const FLICK_MAX_LAUNCH_SPEED := 18.0
const POMMEL_EXCLUSION_PAD := 0.05

var jedi: JediController = null
var force: ForceSystem = null
var left_ctrl: XRController3D = null
var xr_cam: XRCamera3D = null
var xr_origin: XROrigin3D = null
var saber_handler: VRLightsaberHandler = null

var highlighted_target: Node3D = null
var _halo_mesh: MeshInstance3D = null
var _halo_mat: StandardMaterial3D = null
var _halo_time: float = 0.0

var _grip_held_prev: bool = false
var _trigger_held_prev: bool = false
var _anchor_hand_local: Vector3 = Vector3.ZERO
var _anchor_target_world: Vector3 = Vector3.ZERO
var _vel_samples: Array[Dictionary] = [] # {"t": float, "pos": Vector3}
var _sample_clock: float = 0.0


func setup(jedi_node: JediController, left_c: XRController3D, cam: XRCamera3D, origin: XROrigin3D) -> void:
	jedi = jedi_node
	force = jedi_node.force if jedi_node != null else null
	left_ctrl = left_c
	xr_cam = cam
	xr_origin = origin
	_build_halo()
	if left_ctrl != null and not left_ctrl.button_pressed.is_connected(_on_left_button_pressed):
		left_ctrl.button_pressed.connect(_on_left_button_pressed)


func teardown() -> void:
	if left_ctrl != null and is_instance_valid(left_ctrl) and left_ctrl.button_pressed.is_connected(_on_left_button_pressed):
		left_ctrl.button_pressed.disconnect(_on_left_button_pressed)
	if _halo_mesh != null and is_instance_valid(_halo_mesh):
		_halo_mesh.visible = false


func _build_halo() -> void:
	if _halo_mesh != null:
		return
	_halo_mesh = MeshInstance3D.new()
	_halo_mesh.name = "SynapseTargetHalo"
	_halo_mesh.top_level = true
	_halo_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var torus := TorusMesh.new()
	torus.inner_radius = 0.44
	torus.outer_radius = 0.50
	torus.rings = 32
	torus.ring_segments = 12
	_halo_mesh.mesh = torus
	_halo_mat = StandardMaterial3D.new()
	_halo_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_halo_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_halo_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_halo_mat.albedo_color = Color(0.24, 0.88, 1.0, 0.72)
	_halo_mesh.material_override = _halo_mat
	_halo_mesh.visible = false
	add_child(_halo_mesh)


func _input_blocked() -> bool:
	return bool(GameConfig.get("gameplay_input_blocked")) if "gameplay_input_blocked" in GameConfig else false


func _on_left_button_pressed(btn_name: String) -> void:
	if btn_name != "ax_button" or _input_blocked():
		return
	if jedi == null or jedi.is_dead or force == null:
		return
	var aim := _get_blended_aim()
	var pulled := force.pull_execute(aim)
	if pulled != null:
		XRManager.trigger_haptic("left", 0.58, 0.14, 150.0)


func _is_near_pommel_or_two_handed() -> bool:
	if saber_handler != null and saber_handler.is_two_handed:
		return true
	if jedi != null and jedi.lightsaber != null and left_ctrl != null and is_instance_valid(jedi.lightsaber):
		var pommel_pos := jedi.lightsaber.global_position - jedi.lightsaber.global_basis.y * 0.12
		if left_ctrl.global_position.distance_to(pommel_pos) <= VRLightsaberHandler.TWO_HAND_GRAB_RADIUS + POMMEL_EXCLUSION_PAD:
			return true
	return false


func _physics_process(delta: float) -> void:
	if jedi == null or not is_instance_valid(jedi) or jedi.is_dead or force == null or left_ctrl == null or _input_blocked():
		if _halo_mesh != null:
			_halo_mesh.visible = false
		return

	_halo_time += delta
	_sample_clock += delta
	# P1-25: Record origin-local hand position so walking/crouching never creates phantom flick velocity.
	_record_hand_sample(_get_hand_local(), _sample_clock)

	var grip_now: bool = (left_ctrl.get_float("grip") if left_ctrl.has_method("get_float") else 0.0) >= GRIP_THRESHOLD
	var trig_now: bool = (left_ctrl.get_float("trigger") if left_ctrl.has_method("get_float") else 0.0) >= TRIGGER_THRESHOLD
	var aim := _get_blended_aim()

	if not force.is_grabbing():
		highlighted_target = force.find_target(aim, TARGET_RANGE, TARGET_MIN_DOT, true, true)
		_update_halo(highlighted_target, false)
		# P1-24: Never hijack Left Grip when reaching for the lightsaber pommel two-hand grip.
		if grip_now and not _grip_held_prev and highlighted_target != null and not _is_near_pommel_or_two_handed():
			if begin_vr_grab(highlighted_target, _get_hand_local(), aim):
				XRManager.trigger_haptic("left", 0.62, 0.10, 120.0)
	else:
		_update_halo(force.grabbed_target, true)
		var ob := xr_origin.global_basis if xr_origin != null else Basis.IDENTITY
		var new_target_world := compute_amplified_target(_anchor_target_world, _anchor_hand_local, _get_hand_local(), ob)
		force.set_vr_grab_world_target(new_target_world)
		if trig_now and not _trigger_held_prev:
			# Synapse Force Surge violent launch!
			if force.grab_throw(aim) != null:
				XRManager.trigger_haptic("left", 0.90, 0.16, 180.0)
		elif not grip_now and _grip_held_prev:
			var flick_vel_local := compute_flick_velocity()
			var flick_vel := ob * flick_vel_local
			var launch_vel := (flick_vel * FLICK_LAUNCH_SCALE).limit_length(FLICK_MAX_LAUNCH_SPEED) if flick_vel.length() >= FLICK_MIN_SPEED else Vector3.ZERO
			if launch_vel.length() > 1.0:
				var cost := ForceSystem.GRAB_THROW_COST * clampf(launch_vel.length() / ForceSystem.GRAB_THROW_SPEED, 0.2, 1.0)
				if force.has_energy(cost):
					force.force_energy = maxf(0.0, force.force_energy - cost)
					force.energy_changed.emit(force.force_energy, ForceSystem.MAX_ENERGY)
				else:
					launch_vel = launch_vel.limit_length(6.0)
			force.grab_release_with_velocity(launch_vel)
			if launch_vel.length() > 1.0:
				XRManager.trigger_haptic("left", 0.72, 0.12, 160.0)

	# Empty-hand Force Push charge & palm release
	if not force.is_grabbing():
		if trig_now and not _trigger_held_prev:
			force.push_begin()
		elif trig_now and force.is_push_charging:
			force.push_charge(delta)
		elif not trig_now and _trigger_held_prev and force.is_push_charging:
			var palm_dir := (-left_ctrl.global_basis.z).normalized()
			var used := force.push_release(palm_dir, left_ctrl.global_position)
			if used > 0.0:
				XRManager.trigger_haptic("left", 0.55 + 0.35 * used, 0.14, 140.0)

	_grip_held_prev = grip_now
	_trigger_held_prev = trig_now


## Starts a Synapse telekinesis grab on `target` (testable headless).
func begin_vr_grab(target: Node3D, hand_local: Vector3, aim_dir: Vector3) -> bool:
	if force == null or target == null:
		return false
	var grabbed := force.grab_begin_target(target, aim_dir)
	if grabbed == null:
		return false
	_anchor_hand_local = hand_local
	_anchor_target_world = grabbed.global_position + Vector3.UP * ForceSystem.GRAB_INITIAL_LIFT
	force.set_vr_grab_world_target(_anchor_target_world)
	return true


## Amplifies 3D hand displacement by 3.2x in XR origin space (rotated by origin_basis into world space).
static func compute_amplified_target(anchor_target_world: Vector3, anchor_hand_local: Vector3, current_hand_local: Vector3, origin_basis: Basis = Basis.IDENTITY) -> Vector3:
	return anchor_target_world + origin_basis * ((current_hand_local - anchor_hand_local) * DISPLACEMENT_AMP)


func _record_hand_sample(world_pos: Vector3, t: float) -> void:
	_vel_samples.append({"t": t, "pos": world_pos})
	while _vel_samples.size() > 1 and (t - float(_vel_samples[0]["t"])) > FLICK_WINDOW_SEC:
		_vel_samples.remove_at(0)


func compute_flick_velocity() -> Vector3:
	if _vel_samples.size() < 2:
		return Vector3.ZERO
	var oldest: Dictionary = _vel_samples[0]
	var newest: Dictionary = _vel_samples[_vel_samples.size() - 1]
	var dt := float(newest["t"]) - float(oldest["t"])
	if dt < 0.01:
		return Vector3.ZERO
	return ((newest["pos"] as Vector3) - (oldest["pos"] as Vector3)) / dt


func _get_hand_local() -> Vector3:
	if xr_origin != null and left_ctrl != null:
		return xr_origin.to_local(left_ctrl.global_position)
	return left_ctrl.position if left_ctrl != null else Vector3.ZERO


func _get_blended_aim() -> Vector3:
	var head_f := (-xr_cam.global_basis.z).normalized() if xr_cam != null else jedi.get_facing_direction()
	var hand_f := (-left_ctrl.global_basis.z).normalized() if left_ctrl != null else head_f
	var blended := head_f * 0.6 + hand_f * 0.4
	return blended.normalized() if blended.length_squared() > 0.0001 else head_f


func _update_halo(target: Node3D, locked: bool) -> void:
	if _halo_mesh == null:
		return
	if target == null or not is_instance_valid(target) or not target.is_inside_tree():
		_halo_mesh.visible = false
		return
	_halo_mesh.visible = true
	var c := target as CharacterBase
	var center := c.get_chest_position() if c != null else target.global_position
	_halo_mesh.global_position = center
	if xr_cam != null and xr_cam.is_inside_tree():
		var to_cam := xr_cam.global_position - center
		if to_cam.length_squared() > 0.0001:
			var up := Vector3.UP if absf(to_cam.normalized().dot(Vector3.UP)) < 0.95 else Vector3.FORWARD
			_halo_mesh.look_at(xr_cam.global_position, up)
			_halo_mesh.rotate_object_local(Vector3.RIGHT, PI * 0.5)
	var pulse := 1.0 + sin(_halo_time * (9.0 if locked else 4.5)) * (0.08 if locked else 0.05)
	_halo_mesh.scale = Vector3.ONE * pulse
	if _halo_mat != null:
		_halo_mat.albedo_color = Color(0.18, 0.96, 1.0, 0.92) if locked else Color(0.28, 0.80, 1.0, 0.58)
