class_name VRTelekinesisHandler
extends Node3D
## Synapse-style Jedi Off-Hand VR Telekinesis handler (v1.8.0).
##
## - Eye-level Gaze (60%) + Off-Hand Aim (40%) targeting up to 18 m with sticky hysteresis,
##   lock-on micro-haptic tick, and dynamic no_depth_test cyan halo ring.
## - Origin-local anchor keeps grabbed targets locked while walking & snap-turning;
##   distance-scaled amplification (2.5x..6.5x) makes distant pulls & slams effortless.
## - Weighted peak-velocity 95 ms wrist-flick buffer (ignoring final 18 ms release tail)
##   + subtle 14 deg enemy/wall slam aim-assist.
## - Seamless Force Pull (Off-Hand X/A) -> 1.35 m VR Hold -> Trigger throw OR Grip telekinesis takeover.
## - Translucent cyan Force tether ribbon, rising Push-charge haptics, continuous drag haptics,
##   and dedicated Force hand poses on VRHandVisual.

const TARGET_RANGE := 18.0
const TARGET_MIN_DOT := 0.50
const HYSTERESIS_TIME := 0.16
const HYSTERESIS_DOT_BONUS := 0.08
const GRIP_THRESHOLD := 0.65
const TRIGGER_THRESHOLD := 0.55
const DISPLACEMENT_AMP := 3.2
const FLICK_WINDOW_SEC := 0.12
const FLICK_PEAK_WINDOW_SEC := 0.095
const FLICK_RELEASE_TAIL_SEC := 0.018
const FLICK_MIN_SPEED := 1.45
const FLICK_LAUNCH_SCALE := 3.8
const FLICK_MAX_LAUNCH_SPEED := 22.0
const THROW_ASSIST_DEG := 14.0
const THROW_ASSIST_BLEND := 0.28
const POMMEL_EXCLUSION_PAD := 0.05

var jedi: JediController = null
var force: ForceSystem = null
var left_ctrl: XRController3D = null
var left_grip_ctrl: XRController3D = null
var hand_side: String = "left"
var hand_vis: VRHandVisual = null
var xr_cam: XRCamera3D = null
var xr_origin: XROrigin3D = null
var saber_handler: VRLightsaberHandler = null

var highlighted_target: Node3D = null
var _prev_highlighted: Node3D = null
var _lock_keep_timer: float = 0.0
var _halo_mesh: MeshInstance3D = null
var _halo_mat: StandardMaterial3D = null
var _tether_mesh: MeshInstance3D = null
var _tether_mat: StandardMaterial3D = null
var _halo_time: float = 0.0

var _grip_held_prev: bool = false
var _trigger_held_prev: bool = false
var _anchor_hand_local: Vector3 = Vector3.ZERO
var _anchor_target_world: Vector3 = Vector3.ZERO
var _anchor_target_local: Vector3 = Vector3.ZERO
var _anchor_has_origin_local: bool = false
var _anchor_amp: float = DISPLACEMENT_AMP
var _vel_samples: Array[Dictionary] = [] # {"t": float, "pos": Vector3}
var _sample_clock: float = 0.0
var _charge_haptic_cd: float = 0.0
var _drag_haptic_cd: float = 0.0


func setup(jedi_node: JediController, left_c: XRController3D, cam: XRCamera3D, origin: XROrigin3D, grip_c: XRController3D = null, side: String = "left", vis: VRHandVisual = null) -> void:
	jedi = jedi_node
	force = jedi_node.force if jedi_node != null else null
	left_ctrl = left_c
	left_grip_ctrl = grip_c if grip_c != null else left_c
	hand_side = side
	hand_vis = vis
	xr_cam = cam
	xr_origin = origin
	_build_halo()
	_build_tether()
	if left_ctrl != null and not left_ctrl.button_pressed.is_connected(_on_left_button_pressed):
		left_ctrl.button_pressed.connect(_on_left_button_pressed)


func teardown() -> void:
	if left_ctrl != null and is_instance_valid(left_ctrl) and left_ctrl.button_pressed.is_connected(_on_left_button_pressed):
		left_ctrl.button_pressed.disconnect(_on_left_button_pressed)
	if _halo_mesh != null and is_instance_valid(_halo_mesh):
		_halo_mesh.visible = false
	if _tether_mesh != null and is_instance_valid(_tether_mesh):
		_tether_mesh.visible = false
	if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
		hand_vis.call("set_force_pose", "none")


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
	_halo_mat.no_depth_test = true
	_halo_mat.albedo_color = Color(0.24, 0.88, 1.0, 0.72)
	_halo_mesh.material_override = _halo_mat
	_halo_mesh.visible = false
	add_child(_halo_mesh)


func _build_tether() -> void:
	if _tether_mesh != null:
		return
	_tether_mesh = MeshInstance3D.new()
	_tether_mesh.name = "SynapseForceTether"
	_tether_mesh.top_level = true
	_tether_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var cyl := CylinderMesh.new()
	cyl.top_radius = 0.012
	cyl.bottom_radius = 0.005
	cyl.height = 1.0
	cyl.radial_segments = 12
	_tether_mesh.mesh = cyl
	_tether_mat = StandardMaterial3D.new()
	_tether_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_tether_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_tether_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_tether_mat.albedo_color = Color(0.28, 0.84, 1.0, 0.36)
	_tether_mesh.material_override = _tether_mat
	_tether_mesh.visible = false
	add_child(_tether_mesh)


func _input_blocked() -> bool:
	return (get_tree() != null and get_tree().paused) or (bool(GameConfig.get("gameplay_input_blocked")) if "gameplay_input_blocked" in GameConfig else false)


func _on_left_button_pressed(btn_name: String) -> void:
	if btn_name != "ax_button" or _input_blocked():
		return
	if jedi == null or jedi.is_dead or force == null:
		return
	var aim := _get_blended_aim()
	var pulled := force.pull_execute(aim)
	if pulled != null:
		XRManager.trigger_haptic(hand_side, 0.58, 0.14, 150.0)


func _is_near_pommel_or_two_handed() -> bool:
	if saber_handler != null and saber_handler.is_two_handed:
		return true
	var probe_ctrl := left_grip_ctrl if left_grip_ctrl != null else left_ctrl
	if jedi != null and jedi.lightsaber != null and probe_ctrl != null and is_instance_valid(jedi.lightsaber):
		var pommel_pos := jedi.lightsaber.global_position - jedi.lightsaber.global_basis.y * 0.12
		if probe_ctrl.global_position.distance_to(pommel_pos) <= VRLightsaberHandler.TWO_HAND_GRAB_RADIUS + POMMEL_EXCLUSION_PAD:
			return true
	return false


func _select_target_with_hysteresis(aim: Vector3) -> Node3D:
	var eye_origin := xr_cam.global_position if (xr_cam != null and xr_cam.is_inside_tree()) else Vector3.INF
	var fresh := force.find_target(aim, TARGET_RANGE, TARGET_MIN_DOT, true, true, eye_origin)
	if fresh != null:
		if fresh == highlighted_target:
			_lock_keep_timer = HYSTERESIS_TIME
		elif highlighted_target != null and is_instance_valid(highlighted_target) and _lock_keep_timer > 0.0:
			var prev_pt := (highlighted_target as CharacterBase).get_chest_position() if highlighted_target is CharacterBase else highlighted_target.global_position
			var orig := eye_origin if eye_origin.is_finite() else jedi.get_chest_position()
			var to_prev := prev_pt - orig
			var d_prev := to_prev.length()
			if d_prev > 0.1 and d_prev <= TARGET_RANGE and (to_prev / d_prev).dot(aim) >= (TARGET_MIN_DOT - HYSTERESIS_DOT_BONUS):
				return highlighted_target
		else:
			_lock_keep_timer = HYSTERESIS_TIME
		return fresh
	if highlighted_target != null and is_instance_valid(highlighted_target) and _lock_keep_timer > 0.0:
		var prev_pt2 := (highlighted_target as CharacterBase).get_chest_position() if highlighted_target is CharacterBase else highlighted_target.global_position
		var orig2 := eye_origin if eye_origin.is_finite() else jedi.get_chest_position()
		var to_prev2 := prev_pt2 - orig2
		var d_prev2 := to_prev2.length()
		if d_prev2 > 0.1 and d_prev2 <= TARGET_RANGE and (to_prev2 / d_prev2).dot(aim) >= (TARGET_MIN_DOT - HYSTERESIS_DOT_BONUS):
			return highlighted_target
	return null


func _physics_process(delta: float) -> void:
	if jedi == null or not is_instance_valid(jedi) or jedi.is_dead or force == null or left_ctrl == null or _input_blocked():
		if _halo_mesh != null:
			_halo_mesh.visible = false
		if _tether_mesh != null:
			_tether_mesh.visible = false
		if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
			hand_vis.call("set_force_pose", "none")
		return

	_halo_time += delta
	_sample_clock += delta
	_lock_keep_timer = maxf(0.0, _lock_keep_timer - delta)
	_charge_haptic_cd = maxf(0.0, _charge_haptic_cd - delta)
	_drag_haptic_cd = maxf(0.0, _drag_haptic_cd - delta)
	_record_hand_sample(_get_hand_local(), _sample_clock)

	var grip_now: bool = (left_ctrl.get_float("grip") if left_ctrl.has_method("get_float") else 0.0) >= GRIP_THRESHOLD
	var trig_now: bool = (left_ctrl.get_float("trigger") if left_ctrl.has_method("get_float") else 0.0) >= TRIGGER_THRESHOLD
	var aim := _get_blended_aim()

	if force.is_holding() and not force.is_grabbing():
		var held := force.get_held_trooper()
		_update_halo(held, true)
		_update_tether(held, true)
		if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
			hand_vis.call("set_force_pose", "force_grip")
		if trig_now and not _trigger_held_prev:
			if force.hold_throw(aim) != null:
				XRManager.trigger_haptic(hand_side, 0.88, 0.14, 180.0)
		elif grip_now and not _grip_held_prev and held != null and not _is_near_pommel_or_two_handed():
			force.release_hold(Vector3.ZERO)
			if begin_vr_grab(held, _get_hand_local(), aim):
				XRManager.trigger_haptic(hand_side, 0.62, 0.10, 120.0)
	elif not force.is_grabbing():
		_update_tether(null, false)
		highlighted_target = _select_target_with_hysteresis(aim)
		if highlighted_target != _prev_highlighted:
			if highlighted_target != null:
				XRManager.trigger_haptic(hand_side, 0.14, 0.02, 180.0)
			_prev_highlighted = highlighted_target
		_update_halo(highlighted_target, false)
		if grip_now and not _grip_held_prev and highlighted_target != null and not _is_near_pommel_or_two_handed():
			if begin_vr_grab(highlighted_target, _get_hand_local(), aim):
				XRManager.trigger_haptic(hand_side, 0.62, 0.10, 120.0)
		if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
			if force.is_push_charging:
				hand_vis.call("set_force_pose", "force_push_charge")
			else:
				hand_vis.call("set_force_pose", "none")
	else:
		var gt := force.grabbed_target
		_update_halo(gt, true)
		_update_tether(gt, true)
		if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
			hand_vis.call("set_force_pose", "force_grip")
		var ob := xr_origin.global_basis if xr_origin != null else Basis.IDENTITY
		var anchor_w := xr_origin.to_global(_anchor_target_local) if (_anchor_has_origin_local and xr_origin != null and xr_origin.is_inside_tree()) else _anchor_target_world
		var new_target_world := compute_amplified_target(anchor_w, _anchor_hand_local, _get_hand_local(), ob, _anchor_amp)
		force.set_vr_grab_world_target(new_target_world)
		if _drag_haptic_cd <= 0.0 and gt != null and is_instance_valid(gt):
			var spd := (gt as CharacterBase).velocity.length() if gt is CharacterBase else ((gt as RigidBody3D).linear_velocity.length() if gt is RigidBody3D else 0.0)
			var drag_amp := clampf(0.06 + spd * 0.02, 0.06, 0.26)
			XRManager.trigger_haptic(hand_side, drag_amp, 0.05, 85.0)
			_drag_haptic_cd = 0.08
		if trig_now and not _trigger_held_prev:
			if force.grab_throw(aim) != null:
				XRManager.trigger_haptic(hand_side, 0.90, 0.16, 180.0)
		elif not grip_now and _grip_held_prev:
			var flick_vel_local := compute_flick_velocity()
			var flick_vel := ob * flick_vel_local
			var launch_vel := (flick_vel * FLICK_LAUNCH_SCALE).limit_length(FLICK_MAX_LAUNCH_SPEED) if flick_vel.length() >= FLICK_MIN_SPEED else Vector3.ZERO
			if launch_vel.length() > 1.0:
				var gt_pos := gt.global_position if (gt != null and is_instance_valid(gt)) else jedi.get_chest_position()
				launch_vel = _apply_throw_aim_assist(gt_pos, launch_vel)
				var cost := ForceSystem.GRAB_THROW_COST * clampf(launch_vel.length() / ForceSystem.GRAB_THROW_SPEED, 0.2, 1.0)
				if force.has_energy(cost):
					force.force_energy = maxf(0.0, force.force_energy - cost)
					force.energy_changed.emit(force.force_energy, ForceSystem.MAX_ENERGY)
				else:
					launch_vel = launch_vel.limit_length(6.0)
			force.grab_release_with_velocity(launch_vel)
			if launch_vel.length() > 1.0:
				XRManager.trigger_haptic(hand_side, 0.72, 0.12, 160.0)

	# Empty-hand Force Push charge & palm release
	if not force.is_grabbing() and not force.is_holding():
		if trig_now and not _trigger_held_prev:
			force.push_begin()
		elif trig_now and force.is_push_charging:
			force.push_charge(delta)
			if _charge_haptic_cd <= 0.0:
				var ratio := force.get_push_charge_progress()
				XRManager.trigger_haptic(hand_side, lerpf(0.08, 0.38, ratio), 0.06, lerpf(90.0, 210.0, ratio))
				_charge_haptic_cd = 0.10
		elif not trig_now and _trigger_held_prev and force.is_push_charging:
			var palm_dir := (-left_ctrl.global_basis.z).normalized()
			var used := force.push_release(palm_dir, left_ctrl.global_position)
			if used > 0.0:
				XRManager.trigger_haptic(hand_side, 0.55 + 0.35 * used, 0.14, 140.0)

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
	var dist := jedi.get_chest_position().distance_to(grabbed.global_position) if (jedi != null and jedi.is_inside_tree()) else 4.0
	_anchor_amp = compute_distance_amplification(dist)
	if xr_origin != null and xr_origin.is_inside_tree():
		_anchor_target_local = xr_origin.to_local(_anchor_target_world)
		_anchor_has_origin_local = true
	else:
		_anchor_has_origin_local = false
	force.set_vr_grab_world_target(_anchor_target_world)
	return true


## Distance-scaled telekinetic displacement amplification (2.5x up close .. 6.5x across the hall).
static func compute_distance_amplification(dist: float) -> float:
	return clampf(2.5 + maxf(dist, 0.0) * 0.25, 2.5, 6.5)


## Amplifies 3D hand displacement in XR origin space (default 3.2x preserves Suite [14]).
static func compute_amplified_target(anchor_target_world: Vector3, anchor_hand_local: Vector3, current_hand_local: Vector3, origin_basis: Basis = Basis.IDENTITY, amp_scale: float = DISPLACEMENT_AMP) -> Vector3:
	return anchor_target_world + origin_basis * ((current_hand_local - anchor_hand_local) * amp_scale)


func _apply_throw_aim_assist(origin_pos: Vector3, launch_vel: Vector3) -> Vector3:
	var spd := launch_vel.length()
	if spd < 0.5 or not is_inside_tree():
		return launch_vel
	var base_dir := launch_vel / spd
	var cos_cone := cos(deg_to_rad(THROW_ASSIST_DEG))
	var best_dir := Vector3.ZERO
	var best_dot := cos_cone
	var tree := get_tree()
	if tree != null:
		for n in tree.get_nodes_in_group("trooper"):
			var c := n as CharacterBase
			if c == null or c.is_dead or c == force.grabbed_target:
				continue
			var to := c.get_chest_position() - origin_pos
			var d := to.length()
			if d < 1.5 or d > 28.0:
				continue
			var nd := to / d
			var dt := nd.dot(base_dir)
			if dt > best_dot:
				best_dot = dt
				best_dir = nd
	if best_dir != Vector3.ZERO:
		return base_dir.lerp(best_dir, THROW_ASSIST_BLEND).normalized() * spd
	return launch_vel


func _record_hand_sample(local_pos: Vector3, t: float) -> void:
	_vel_samples.append({"t": t, "pos": local_pos})
	while _vel_samples.size() > 1 and (t - float(_vel_samples[0]["t"])) > FLICK_WINDOW_SEC:
		_vel_samples.remove_at(0)


func compute_flick_velocity() -> Vector3:
	if _vel_samples.size() < 2:
		return Vector3.ZERO
	var latest_t := float(_vel_samples[_vel_samples.size() - 1]["t"])
	var best_vel := Vector3.ZERO
	var best_spd := 0.0
	if _vel_samples.size() >= 3:
		for i in range(1, _vel_samples.size()):
			var a: Dictionary = _vel_samples[i - 1]
			var b: Dictionary = _vel_samples[i]
			var ta := float(a["t"])
			var tb := float(b["t"])
			var age := latest_t - tb
			if age > FLICK_PEAK_WINDOW_SEC or age < FLICK_RELEASE_TAIL_SEC:
				continue
			var dt := tb - ta
			if dt < 0.005:
				continue
			var v := ((b["pos"] as Vector3) - (a["pos"] as Vector3)) / dt
			var sp := v.length()
			if sp > best_spd:
				best_spd = sp
				best_vel = v
		if best_spd > 0.01:
			return best_vel
	var oldest: Dictionary = _vel_samples[0]
	var newest: Dictionary = _vel_samples[_vel_samples.size() - 1]
	var full_dt := float(newest["t"]) - float(oldest["t"])
	if full_dt < 0.01:
		return Vector3.ZERO
	return ((newest["pos"] as Vector3) - (oldest["pos"] as Vector3)) / full_dt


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
	var base_rad := 1.12 if c != null else 0.78
	_halo_mesh.global_position = center
	if xr_cam != null and xr_cam.is_inside_tree():
		var to_cam := xr_cam.global_position - center
		if to_cam.length_squared() > 0.0001:
			var up := Vector3.UP if absf(to_cam.normalized().dot(Vector3.UP)) < 0.95 else Vector3.FORWARD
			_halo_mesh.look_at(xr_cam.global_position, up)
			_halo_mesh.rotate_object_local(Vector3.RIGHT, PI * 0.5)
	var pulse := 1.0 + sin(_halo_time * (9.0 if locked else 4.5)) * (0.08 if locked else 0.05)
	_halo_mesh.scale = Vector3.ONE * (base_rad * pulse)
	if _halo_mat != null:
		_halo_mat.albedo_color = Color(0.18, 0.96, 1.0, 0.92) if locked else Color(0.28, 0.80, 1.0, 0.58)


func _update_tether(target: Node3D, active: bool) -> void:
	if _tether_mesh == null:
		return
	if not active or target == null or not is_instance_valid(target) or not target.is_inside_tree() or left_ctrl == null or not left_ctrl.is_inside_tree():
		_tether_mesh.visible = false
		return
	var a := left_ctrl.global_position
	var b := (target as CharacterBase).get_chest_position() if target is CharacterBase else target.global_position
	var seg := b - a
	var d := seg.length()
	if d < 0.15:
		_tether_mesh.visible = false
		return
	_tether_mesh.visible = true
	_tether_mesh.global_position = a.lerp(b, 0.5)
	var dir := seg / d
	var ref := Vector3.UP if absf(dir.dot(Vector3.UP)) < 0.92 else Vector3.RIGHT
	var x := dir.cross(ref).normalized()
	var z := x.cross(dir).normalized()
	_tether_mesh.global_basis = Basis(x, dir * d, z)
	if _tether_mat != null:
		_tether_mat.albedo_color = Color(0.26, 0.88, 1.0, 0.30 + 0.12 * sin(_halo_time * 12.0))
