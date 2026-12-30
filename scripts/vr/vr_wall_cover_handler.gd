class_name VRWallCoverHandler
extends Node3D
## Synapse-style wall/cover grab crouch handler for 501st Clone Troopers in VR (v1.3.0).
##
## - Continuously probes world walls & cover props within 0.24 m of Left Controller.
## - Shows a subtle cyan-blue diegetic Anchor Ring on reachable cover surfaces.
## - Holding Left Grip (>= 0.65) anchors hand to wall/crate/pillar & auto-crouches Trooper
##   (capsule 1.15 m, smooth -0.48 m eye drop) so you peek/lean around cover and shoot one-handed.
## - Pulling Left Hand downward (vel.y < -1.1 m/s) while pushing Left Stick forward over low cover
##   (0.55..1.35 m) triggers mantle/vault.

const PROBE_RADIUS := 0.24
const OVERLAP_SPHERE_RADIUS := 0.16
const PROBE_MASK := 1 | 4 # World geometry + PhysicsProp cover
const GRIP_THRESHOLD := 0.65
const GRIP_RELEASE_THRESHOLD := 0.35
const TETHER_MAX_DIST := 0.75
const MANTLE_DOWN_VEL := -1.1
const MANTLE_PULL_DOWN_VEL := -0.95
const MANTLE_PULL_TOWARD_VEL := 0.35
const MANTLE_MIN_HEIGHT := 0.55
const MANTLE_MAX_HEIGHT := 1.35
const PALM_SURFACE_OFFSET := 0.048
const PEEK_MAX_LEAN_M := 0.38
const PROP_COVER_BREAK_SPEED := 2.5

var trooper: TrooperController = null
var left_ctrl: XRController3D = null
var _loco_ctrl: XRController3D = null
var xr_cam: XRCamera3D = null
var xr_origin: XROrigin3D = null
var hand_vis: VRHandVisual = null
var physical_grab_handler: Node = null

var _anchored: bool = false
var _anchor_pos: Vector3 = Vector3.ZERO
var _anchor_normal: Vector3 = Vector3.BACK
var _anchor_cover_height: float = 1.0
var _anchor_collider: Node3D = null
var _anchor_local_pos: Vector3 = Vector3.ZERO
var _anchor_local_normal: Vector3 = Vector3.BACK
var _anchor_fingers_hint: Vector3 = Vector3.UP
var _anchor_entry_trooper_pos: Vector3 = Vector3.ZERO
var _peek_lean_offset: Vector3 = Vector3.ZERO
var _dynamic_crouch_drop: float = -0.48
var _tether_tension: float = 0.0
var _tension_haptic_cd: float = 0.0
var _vault_abort_cd: float = 0.0
var _probe_hit: Dictionary = {}
var _prev_hand_local: Vector3 = Vector3.ZERO
var _has_prev_hand: bool = false
var _grip_held_prev: bool = false
var off_hand_side: String = "left"
var _resolved_hand_pos: Vector3 = Vector3.ZERO
var _use_resolved_hand_pos: bool = false

var _probe_sphere: SphereShape3D = null
var _probe_shape_q: PhysicsShapeQueryParameters3D = null
var _vault_clear_sphere: SphereShape3D = null
var _vault_clear_q: PhysicsShapeQueryParameters3D = null
var _ring_mesh: MeshInstance3D = null
var _ring_mat: StandardMaterial3D = null


func setup(
	trooper_node: TrooperController,
	left_c: XRController3D,
	cam: XRCamera3D,
	origin: XROrigin3D = null,
	hand_name: String = "left",
	vis: VRHandVisual = null,
	loco_ctrl: XRController3D = null
) -> void:
	trooper = trooper_node
	left_ctrl = left_c
	_loco_ctrl = loco_ctrl if loco_ctrl != null else left_c
	xr_cam = cam
	xr_origin = origin
	off_hand_side = hand_name
	hand_vis = vis
	_has_prev_hand = false
	_grip_held_prev = false
	_use_resolved_hand_pos = false
	_peek_lean_offset = Vector3.ZERO
	_dynamic_crouch_drop = -0.48
	_tether_tension = 0.0
	_tension_haptic_cd = 0.0
	_vault_abort_cd = 0.0
	_init_shape_queries()
	_build_anchor_ring()


func _init_shape_queries() -> void:
	if _probe_sphere == null:
		_probe_sphere = SphereShape3D.new()
		_probe_sphere.radius = OVERLAP_SPHERE_RADIUS
	if _probe_shape_q == null:
		_probe_shape_q = PhysicsShapeQueryParameters3D.new()
		_probe_shape_q.shape = _probe_sphere
		_probe_shape_q.collision_mask = PROBE_MASK
		_probe_shape_q.collide_with_areas = false
	if _vault_clear_sphere == null:
		_vault_clear_sphere = SphereShape3D.new()
		_vault_clear_sphere.radius = 0.25
	if _vault_clear_q == null:
		_vault_clear_q = PhysicsShapeQueryParameters3D.new()
		_vault_clear_q.shape = _vault_clear_sphere
		_vault_clear_q.collision_mask = 1
		_vault_clear_q.collide_with_areas = false


func set_resolved_hand_pos(pos: Vector3) -> void:
	_resolved_hand_pos = pos
	_use_resolved_hand_pos = true


func _get_hand_world_pos() -> Vector3:
	if _use_resolved_hand_pos:
		return _resolved_hand_pos
	return left_ctrl.global_position if (left_ctrl != null and is_instance_valid(left_ctrl)) else Vector3.ZERO


func get_peek_lean_offset() -> Vector3:
	return _peek_lean_offset if _anchored else Vector3.ZERO


func get_dynamic_crouch_drop() -> float:
	return _dynamic_crouch_drop if _anchored else 0.0


func get_tether_tension() -> float:
	return _tether_tension if _anchored else 0.0


func teardown() -> void:
	if _anchored:
		release_anchor()
	if _ring_mesh != null and is_instance_valid(_ring_mesh):
		_ring_mesh.visible = false


func is_anchored() -> bool:
	return _anchored


func get_anchor_position() -> Vector3:
	return _anchor_pos


func get_anchor_world_transform() -> Transform3D:
	var n: Vector3 = _anchor_normal.normalized() if _anchor_normal.length_squared() > 0.0001 else Vector3.BACK
	# Orient palm flat onto surface normal with outward offset so fingers never clip into cover.
	# VRHandVisual local frame: +X = left palm / right dorsal, -Z = fingers forward, +Y = thumb.
	var palm_in_sign: float = 1.0 if off_hand_side == "left" else -1.0
	var x_axis: Vector3 = (-n * palm_in_sign).normalized()
	var f_hint: Vector3 = _anchor_fingers_hint
	if absf(n.y) > 0.72 and left_ctrl != null and is_instance_valid(left_ctrl) and left_ctrl.is_inside_tree():
		var ctrl_fwd: Vector3 = -left_ctrl.global_basis.z
		ctrl_fwd.y = 0.0
		if ctrl_fwd.length_squared() > 0.001:
			f_hint = ctrl_fwd.normalized()
	var f_tan: Vector3 = f_hint - n * f_hint.dot(n)
	if f_tan.length_squared() < 0.001:
		var fallback_ref: Vector3 = Vector3.UP if absf(n.dot(Vector3.UP)) < 0.92 else Vector3.FORWARD
		f_tan = fallback_ref - n * fallback_ref.dot(n)
	var fingers_dir: Vector3 = f_tan.normalized()
	var z_axis: Vector3 = -fingers_dir
	var y_axis: Vector3 = z_axis.cross(x_axis)
	if y_axis.length_squared() < 0.0001:
		y_axis = Vector3.UP
	else:
		y_axis = y_axis.normalized()
	z_axis = x_axis.cross(y_axis).normalized()
	return Transform3D(Basis(x_axis, y_axis, z_axis).orthonormalized(), _anchor_pos + n * PALM_SURFACE_OFFSET)


func _build_anchor_ring() -> void:
	if _ring_mesh != null or DisplayServer.get_name() == "headless":
		return
	_ring_mesh = MeshInstance3D.new()
	_ring_mesh.name = "CoverAnchorRing"
	_ring_mesh.top_level = true
	_ring_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var torus := TorusMesh.new()
	torus.inner_radius = 0.052
	torus.outer_radius = 0.068
	torus.rings = 32
	torus.ring_segments = 16
	_ring_mesh.mesh = torus
	_ring_mat = StandardMaterial3D.new()
	_ring_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_ring_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_ring_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_ring_mat.albedo_color = Color(0.28, 0.78, 1.0, 0.72)
	_ring_mesh.material_override = _ring_mat
	_ring_mesh.visible = false
	add_child(_ring_mesh)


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


func _is_blocked_by_physical_grab() -> bool:
	var pg := _find_physical_grab_handler()
	if pg != null and pg.has_method("is_holding") and pg.call("is_holding") == true:
		return true
	return false


func _physics_process(delta: float) -> void:
	_tension_haptic_cd = maxf(0.0, _tension_haptic_cd - delta)
	_vault_abort_cd = maxf(0.0, _vault_abort_cd - delta)
	var blocked: bool = GameConfig.get("gameplay_input_blocked") == true if "gameplay_input_blocked" in GameConfig else false
	if not is_instance_valid(trooper) or trooper.is_dead or not is_instance_valid(left_ctrl) or blocked:
		if _anchored:
			release_anchor()
		if is_instance_valid(_ring_mesh):
			_ring_mesh.visible = false
		return

	var hand_pos: Vector3 = _get_hand_world_pos()
	var raw_hand_pos: Vector3 = left_ctrl.global_position
	# Origin-local hand velocity rotated by xr_origin.global_basis prevents crouch eye-drop from triggering auto-mantle.
	var hand_local: Vector3 = xr_origin.to_local(raw_hand_pos) if (is_instance_valid(xr_origin) and xr_origin.is_inside_tree()) else left_ctrl.position
	var ob: Basis = xr_origin.global_basis if (is_instance_valid(xr_origin) and xr_origin.is_inside_tree()) else Basis.IDENTITY
	var hand_vel: Vector3 = ob * ((hand_local - _prev_hand_local) / maxf(delta, 0.001)) if _has_prev_hand else Vector3.ZERO
	_prev_hand_local = hand_local
	_has_prev_hand = true

	var grip_val: float = float(left_ctrl.get_float("grip")) if left_ctrl.has_method("get_float") else 0.0
	var grip_thresh: float = GRIP_RELEASE_THRESHOLD if _anchored else GRIP_THRESHOLD
	var grip_now: bool = grip_val >= grip_thresh
	var grip_just_pressed: bool = grip_now and not _grip_held_prev
	_grip_held_prev = grip_now
	var loco_c: XRController3D = _loco_ctrl if is_instance_valid(_loco_ctrl) else left_ctrl
	var stick_y: float = loco_c.get_vector2("primary").y if (is_instance_valid(loco_c) and loco_c.has_method("get_vector2")) else 0.0

	if trooper.is_vr_two_handed() or _is_blocked_by_physical_grab():
		if _anchored:
			release_anchor()
		if is_instance_valid(_ring_mesh):
			_ring_mesh.visible = false
		return

	if not _anchored:
		_probe_hit = _probe_surface(hand_pos)
		if not _probe_hit.is_empty():
			var hp: Vector3 = _probe_hit["position"]
			var hn: Vector3 = _probe_hit["normal"]
			var col_raw: Variant = _probe_hit.get("collider", null)
			var col_valid: bool = is_instance_valid(col_raw)
			# Yield light throwable / explosive / debris props to VRPhysicalGrabHandler so players can grab & throw them!
			var yield_to_grab: bool = false
			if col_valid and col_raw is PhysicsProp:
				var pp := col_raw as PhysicsProp
				if pp.is_debris_chunk or pp.is_explosive or (pp.mass < 35.0 and pp.cover_height < 0.85):
					yield_to_grab = true
			if yield_to_grab:
				if is_instance_valid(_ring_mesh):
					_ring_mesh.visible = false
			else:
				_show_ring(hp + hn * 0.015, hn, false)
				if grip_just_pressed:
					var h_est: float = _probe_cover_height(hp, hn)
					var col_node: Node3D = col_raw as Node3D if col_valid else null
					_bind_anchor_collider(col_node, hp, hn)
					try_anchor_surface(hp, hn, h_est)
		else:
			if is_instance_valid(_ring_mesh):
				_ring_mesh.visible = false
	else:
		# Track movable PhysicsProp cover in collider-local space (release if shattered/force-grabbed/fast)
		if not _update_movable_anchor():
			release_anchor()
			return
		_show_ring(_anchor_pos + _anchor_normal * 0.015, _anchor_normal, true)
		if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
			hand_vis.call("set_force_pose", "cover_brace")
		var diff: Vector3 = raw_hand_pos - _anchor_pos
		var horiz_dist: float = Vector2(diff.x, diff.z).length()
		var vert_ok: bool = absf(diff.y) <= (TETHER_MAX_DIST + 0.50)
		_tether_tension = clampf((horiz_dist - 0.35) / maxf(TETHER_MAX_DIST - 0.35, 0.05), 0.0, 1.0)
		if _tether_tension > 0.42 and _tension_haptic_cd <= 0.0:
			_tension_haptic_cd = lerpf(0.18, 0.07, _tether_tension)
			XRManager.trigger_haptic(off_hand_side, lerpf(0.08, 0.24, _tether_tension), 0.022, 68.0)
		if not grip_now or horiz_dist > TETHER_MAX_DIST or not vert_ok:
			release_anchor()
			return
		# Synapse smooth pull-peek lateral body lean & dynamic eye crouch height
		_update_pull_peek_lean(diff, delta)
		# Low-cover pull-down mantle/vault gesture (physical pull-down+toward body OR stick+pull-down)
		if _anchor_cover_height >= MANTLE_MIN_HEIGHT and _anchor_cover_height <= MANTLE_MAX_HEIGHT and _vault_abort_cd <= 0.0:
			var legacy_mantle: bool = hand_vel.y < MANTLE_DOWN_VEL and stick_y > 0.4
			var phys_mantle: bool = hand_vel.y < MANTLE_PULL_DOWN_VEL and hand_vel.dot(_anchor_normal) > MANTLE_PULL_TOWARD_VEL
			if legacy_mantle or phys_mantle:
				var pos: Vector3 = _anchor_pos
				var nrm: Vector3 = _anchor_normal
				var cov_h: float = _anchor_cover_height
				if _validate_vault_clearance(pos, nrm, cov_h):
					release_anchor()
					trooper.trigger_vr_mantle_vault(pos, nrm)
					AudioManager.play_3d("vault_climb", pos, -4.5)
					XRManager.trigger_haptic(off_hand_side, 0.56, 0.08, 85.0)
				else:
					_vault_abort_cd = 0.35
					XRManager.trigger_haptic(off_hand_side, 0.25, 0.04, 65.0)


func _bind_anchor_collider(col_node: Node3D, world_pos: Vector3, world_normal: Vector3) -> void:
	_anchor_collider = col_node
	if col_node != null and is_instance_valid(col_node) and col_node.is_inside_tree():
		_anchor_local_pos = col_node.to_local(world_pos)
		_anchor_local_normal = (col_node.global_basis.inverse() * world_normal).normalized()
	else:
		_anchor_collider = null


func _update_movable_anchor() -> bool:
	if _anchor_collider == null:
		return true
	if not is_instance_valid(_anchor_collider) or not _anchor_collider.is_inside_tree():
		return false
	if _anchor_collider is PhysicsProp:
		var pp := _anchor_collider as PhysicsProp
		if pp.is_shattered or pp.is_force_grabbed or pp.linear_velocity.length() > PROP_COVER_BREAK_SPEED:
			return false
	_anchor_pos = _anchor_collider.to_global(_anchor_local_pos)
	_anchor_normal = (_anchor_collider.global_basis * _anchor_local_normal).normalized()
	return true


func _update_pull_peek_lean(hand_diff: Vector3, delta: float) -> void:
	var n: Vector3 = _anchor_normal.normalized() if _anchor_normal.length_squared() > 0.0001 else Vector3.BACK
	var wall_right: Vector3 = Vector3.UP.cross(n)
	if wall_right.length_squared() < 0.0001:
		wall_right = Vector3.RIGHT
	else:
		wall_right = wall_right.normalized()
	# Vertical hand pull maps smoothly into dynamic crouch/pop-up depth (-0.52 m .. 0.0 m)
	var target_drop: float = clampf((hand_diff.y * 1.15) - 0.34, -0.52, 0.0)
	_dynamic_crouch_drop = lerpf(_dynamic_crouch_drop, target_drop, 1.0 - exp(-12.0 * delta))
	# Lateral pull/push off the wall anchor shifts the Trooper gently sideways for smooth corner peeking!
	var lat_pull: float = -hand_diff.dot(wall_right)
	var desired_lat: float = clampf(lat_pull * 0.72, -PEEK_MAX_LEAN_M, PEEK_MAX_LEAN_M) if absf(lat_pull) > 0.06 else 0.0
	var desired_offset: Vector3 = wall_right * desired_lat
	var k: float = 1.0 - exp(-9.0 * delta)
	var next_offset: Vector3 = _peek_lean_offset.lerp(desired_offset, k)
	var step_delta: Vector3 = next_offset - _peek_lean_offset
	step_delta.y = 0.0
	if trooper != null and is_instance_valid(trooper) and trooper.is_on_floor() and step_delta.length_squared() > 0.000004:
		var from_entry: Vector3 = (trooper.global_position + step_delta) - _anchor_entry_trooper_pos
		from_entry.y = 0.0
		if from_entry.length() <= PEEK_MAX_LEAN_M + 0.14:
			var col := trooper.move_and_collide(step_delta)
			if col == null:
				_peek_lean_offset = next_offset
			else:
				_peek_lean_offset += step_delta - col.get_remainder()
	else:
		_peek_lean_offset = next_offset


## Validates vault apex & landing head+chest clearance before launching a Trooper over cover.
func _validate_vault_clearance(anchor_pos: Vector3, anchor_normal: Vector3, cover_height: float) -> bool:
	var world := get_world_3d()
	if world == null or world.direct_space_state == null or not is_instance_valid(trooper):
		return true
	_init_shape_queries()
	var space := world.direct_space_state
	var n: Vector3 = anchor_normal.normalized() if anchor_normal.length_squared() > 0.0001 else Vector3.BACK
	var fwd: Vector3 = Vector3(-n.x, 0.0, -n.z)
	if fwd.length_squared() < 0.0001:
		return false
	fwd = fwd.normalized()
	var excl: Array[RID] = [trooper.get_rid()]
	var base_y: float = trooper.global_position.y
	var apex_y: float = base_y + clampf(cover_height, MANTLE_MIN_HEIGHT, MANTLE_MAX_HEIGHT) + 0.25

	# 1. Apex chest + head clearance above the ledge
	_vault_clear_q.exclude = excl
	var apex_xy: Vector3 = Vector3(anchor_pos.x, 0.0, anchor_pos.z) + fwd * 0.34
	for h_off in [0.45, 0.98]:
		_vault_clear_q.transform = Transform3D(Basis.IDENTITY, Vector3(apex_xy.x, apex_y + float(h_off), apex_xy.z))
		if not space.intersect_shape(_vault_clear_q, 1).is_empty():
			return false

	# 2. Landing zone floor + chest/head clearance on the far side of cover
	var land_xy: Vector3 = Vector3(anchor_pos.x, 0.0, anchor_pos.z) + fwd * 0.82
	var floor_q := PhysicsRayQueryParameters3D.create(
		Vector3(land_xy.x, apex_y + 0.45, land_xy.z),
		Vector3(land_xy.x, base_y - 2.2, land_xy.z),
		PROBE_MASK,
		excl
	)
	floor_q.collide_with_areas = false
	var f_hit: Dictionary = space.intersect_ray(floor_q)
	if f_hit.is_empty():
		return false
	var land_pos: Vector3 = f_hit["position"]
	var land_n: Vector3 = f_hit.get("normal", Vector3.UP)
	if land_n.y < 0.60:
		return false
	for lh_off in [0.55, 1.38]:
		_vault_clear_q.transform = Transform3D(Basis.IDENTITY, land_pos + Vector3.UP * float(lh_off))
		if not space.intersect_shape(_vault_clear_q, 1).is_empty():
			return false
	return true


## Public anchor entry point (used live & by Suite [14] headless tests).
func try_anchor_surface(world_pos: Vector3, normal: Vector3, cover_height: float) -> bool:
	if not is_instance_valid(trooper):
		return false
	var was_anchored: bool = _anchored
	_anchored = true
	_anchor_pos = world_pos
	_anchor_normal = normal.normalized() if normal.length_squared() > 0.0001 else Vector3.BACK
	_anchor_cover_height = cover_height
	_anchor_entry_trooper_pos = trooper.global_position if trooper.is_inside_tree() else Vector3.ZERO
	_peek_lean_offset = Vector3.ZERO
	_dynamic_crouch_drop = -0.48
	_tether_tension = 0.0
	if left_ctrl != null and is_instance_valid(left_ctrl) and left_ctrl.is_inside_tree():
		var ctrl_fwd: Vector3 = -left_ctrl.global_basis.z
		_anchor_fingers_hint = Vector3.UP if absf(_anchor_normal.y) <= 0.72 else ctrl_fwd
	else:
		_anchor_fingers_hint = Vector3.UP
	trooper.set_vr_wall_crouch(true, _anchor_normal)
	if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
		hand_vis.call("set_force_pose", "cover_brace")
	if not was_anchored:
		_play_brace_feedback(world_pos)
	return true


func _play_brace_feedback(world_pos: Vector3) -> void:
	if DisplayServer.get_name() != "headless":
		if AudioManager.has_method("get_stream") and AudioManager.call("get_stream", "cover_snap_armor") != null:
			AudioManager.play_3d("cover_snap_armor", world_pos, -6.5, 0.05, 0.96)
		else:
			AudioManager.play_3d("armor_impact", world_pos, -11.5, 0.06, 0.86)
	if XRManager.has_method("play_haptic_pattern"):
		XRManager.call("play_haptic_pattern", off_hand_side, [
			{"amp_start": 0.52, "amp_end": 0.22, "freq_start": 78.0, "freq_end": 58.0, "duration": 0.055},
		])
	else:
		XRManager.trigger_haptic(off_hand_side, 0.48, 0.06, 82.0)


func release_anchor() -> void:
	_anchored = false
	_anchor_collider = null
	_peek_lean_offset = Vector3.ZERO
	_dynamic_crouch_drop = 0.0
	_tether_tension = 0.0
	if trooper != null and is_instance_valid(trooper):
		trooper.set_vr_wall_crouch(false)
	if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
		hand_vis.call("set_force_pose", "none")


func _probe_cover_height(hp: Vector3, hn: Vector3) -> float:
	var fallback := maxf(0.6, hp.y - trooper.global_position.y) if is_instance_valid(trooper) else 1.0
	var world := get_world_3d()
	if world == null or world.direct_space_state == null or not is_instance_valid(trooper):
		return fallback
	var n := hn.normalized() if hn.length_squared() > 0.0001 else Vector3.BACK
	var top_start := Vector3(hp.x - n.x * 0.25, trooper.global_position.y + 2.4, hp.z - n.z * 0.25)
	var top_end := Vector3(top_start.x, trooper.global_position.y - 0.1, top_start.z)
	var q := PhysicsRayQueryParameters3D.create(top_start, top_end, PROBE_MASK, [trooper.get_rid()])
	var hit := world.direct_space_state.intersect_ray(q)
	if hit.is_empty():
		return 2.4 # High wall / obstructed top -> disallow vault-into-wall
	var top_pos: Vector3 = hit["position"]
	return maxf(0.0, top_pos.y - trooper.global_position.y)


func _probe_surface(hand_pos: Vector3) -> Dictionary:
	var world := get_world_3d()
	if world == null or world.direct_space_state == null:
		return {}
	_init_shape_queries()
	var space := world.direct_space_state
	var exclude: Array[RID] = []
	if is_instance_valid(trooper):
		exclude.append(trooper.get_rid())

	# 1. Sphere rest-info probe catches walls/pillars even when VRPhysicalHandCollider presses palm flush!
	_probe_shape_q.exclude = exclude
	_probe_shape_q.transform = Transform3D(Basis.IDENTITY, hand_pos)
	var rest: Dictionary = space.get_rest_info(_probe_shape_q)
	if not rest.is_empty():
		var rn: Vector3 = rest.get("normal", Vector3.ZERO)
		var rp: Vector3 = rest.get("point", hand_pos)
		if rn.length_squared() > 0.0001:
			var cid: int = int(rest.get("collider_id", 0))
			var col_raw: Variant = instance_from_id(cid) if cid != 0 else null
			var col_obj: Object = col_raw as Object if is_instance_valid(col_raw) else null
			return {"position": rp, "normal": rn.normalized(), "collider": col_obj}

	# 2. Multi-direction proximity raycasts (with hit_from_inside = true) for 24 cm reach anticipation
	if not is_instance_valid(left_ctrl):
		return {}
	var fwd: Vector3 = (-left_ctrl.global_basis.z).normalized()
	var dirs: Array[Vector3] = [fwd, Vector3.RIGHT, Vector3.LEFT, Vector3.FORWARD, Vector3.BACK, Vector3.DOWN * 0.6 + fwd * 0.4]
	var best_hit: Dictionary = {}
	var best_d: float = PROBE_RADIUS + 0.01
	for d in dirs:
		var q := PhysicsRayQueryParameters3D.create(hand_pos, hand_pos + d.normalized() * PROBE_RADIUS, PROBE_MASK, exclude)
		q.collide_with_areas = false
		q.hit_from_inside = true
		var h: Dictionary = space.intersect_ray(q)
		if not h.is_empty():
			var hp: Vector3 = h["position"]
			var hn: Vector3 = h.get("normal", Vector3.UP)
			if hn.length_squared() < 0.0001:
				continue
			var dist: float = hand_pos.distance_to(hp)
			if dist < best_d:
				best_d = dist
				best_hit = h
	return best_hit


func _show_ring(pos: Vector3, normal: Vector3, locked: bool) -> void:
	if not is_instance_valid(_ring_mesh):
		return
	_ring_mesh.visible = true
	_ring_mesh.global_position = pos
	var n := normal.normalized() if normal.length_squared() > 0.0001 else Vector3.UP
	var ref := Vector3.UP if absf(n.dot(Vector3.UP)) < 0.92 else Vector3.RIGHT
	var x := ref.cross(n).normalized()
	var z := x.cross(n).normalized()
	_ring_mesh.global_basis = Basis(x, n, z)
	if _ring_mat != null:
		_ring_mat.albedo_color = Color(0.20, 0.94, 1.0, 0.95) if locked else Color(0.45, 0.78, 1.0, 0.56)
