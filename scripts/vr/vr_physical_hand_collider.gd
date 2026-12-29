class_name VRPhysicalHandCollider
extends Node3D
## Swept physical VR hand collision solver for Order 66: Fall of the Temple (v1.24.0).
##
## Stops visible VR hands cleanly on Temple walls, pillars, consoles, and PhysicsProps
## (zero wall/object clipping!), glides smoothly along surface tangents, triggers subtle
## contact micro-haptics, and fades in a discreet holographic ghost palm marker only when
## the player's real tracked controller penetrates > 14 cm into solid geometry.

const HAND_RADIUS := 0.052
const COLLISION_MASK := 1 | 4 # World (1) + PhysicsProps (4)
const MAX_SLIDE_ITERS := 3
const MAX_SNAP_SEPARATION := 0.48
const MAX_HARD_RESET_SEPARATION := 1.35
const GHOST_SHOW_DIST := 0.14
const CONTACT_HAPTIC_CD := 0.18
const SCRAPE_HAPTIC_CD := 0.11

var hand_side: String = "right"
var is_touching_surface: bool = false
var last_contact_normal: Vector3 = Vector3.UP
var penetration_dist: float = 0.0
var resolved_pos: Vector3 = Vector3.ZERO
var resolved_basis: Basis = Basis.IDENTITY

var _resolved_pos: Vector3 = Vector3.ZERO
var _resolved_basis: Basis = Basis.IDENTITY
var _has_state: bool = false
var _was_touching: bool = false
var _haptic_cd: float = 0.0
var _scrape_haptic_cd: float = 0.0
var _sphere_shape: SphereShape3D = null
var _query: PhysicsShapeQueryParameters3D = null
var _ghost_mesh: MeshInstance3D = null
var _ghost_mat: StandardMaterial3D = null


func setup(side: String) -> void:
	hand_side = side if side in ["left", "right"] else "right"
	_has_state = false
	_was_touching = false
	is_touching_surface = false
	penetration_dist = 0.0
	_sphere_shape = SphereShape3D.new()
	_sphere_shape.radius = HAND_RADIUS
	_query = PhysicsShapeQueryParameters3D.new()
	_query.shape = _sphere_shape
	_query.collision_mask = COLLISION_MASK
	_query.collide_with_areas = false
	_build_ghost_marker()


func reset_to(world_xf: Transform3D) -> void:
	_resolved_pos = world_xf.origin
	_resolved_basis = world_xf.basis.orthonormalized()
	resolved_pos = _resolved_pos
	resolved_basis = _resolved_basis
	_has_state = true
	is_touching_surface = false
	penetration_dist = 0.0
	if _ghost_mesh != null:
		_ghost_mesh.visible = false


## Returns the current collision-safe hand transform (side arg accepted for Wave B4 rig convenience).
func get_resolved_hand_transform(_side: String = "") -> Transform3D:
	return Transform3D(_resolved_basis, _resolved_pos)


func get_resolved_transform() -> Transform3D:
	return Transform3D(_resolved_basis, _resolved_pos)


func get_resolved_position() -> Vector3:
	return _resolved_pos


func get_contact_offset(raw_hand_pos: Vector3) -> Vector3:
	if not _has_state:
		return Vector3.ZERO
	return _resolved_pos - raw_hand_pos


func teardown() -> void:
	if _ghost_mesh != null and is_instance_valid(_ghost_mesh):
		_ghost_mesh.visible = false
		_ghost_mesh.queue_free()
	_ghost_mesh = null
	_ghost_mat = null
	_has_state = false


func _build_ghost_marker() -> void:
	if _ghost_mesh != null:
		return
	_ghost_mesh = MeshInstance3D.new()
	_ghost_mesh.name = "GhostHandIndicator_%s" % hand_side
	_ghost_mesh.top_level = true
	_ghost_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var sph := SphereMesh.new()
	sph.radius = 0.036
	sph.height = 0.072
	sph.radial_segments = 24
	sph.rings = 14
	_ghost_mesh.mesh = sph
	_ghost_mat = StandardMaterial3D.new()
	_ghost_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_ghost_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_ghost_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_ghost_mat.no_depth_test = true
	_ghost_mat.albedo_color = Color(0.28, 0.84, 1.0, 0.0)
	_ghost_mesh.material_override = _ghost_mat
	_ghost_mesh.visible = false
	_ghost_mesh.add_to_group("fpv_visible")
	add_child(_ghost_mesh)


## Pure testable helper: projects desired delta onto a blocking surface normal.
static func compute_wall_slide_delta(remaining_delta: Vector3, surface_normal: Vector3) -> Vector3:
	var n := surface_normal.normalized() if surface_normal.length_squared() > 0.0001 else Vector3.UP
	var into := remaining_delta.dot(n)
	if into < 0.0:
		return remaining_delta - n * into
	return remaining_delta


## Resolves collision-safe world transform for this VR hand against walls & props.
func step_hand(
	desired_xf: Transform3D,
	space: PhysicsDirectSpaceState3D,
	exclude_rids: Array[RID],
	delta: float,
	collision_enabled: bool = true,
	shoulder_pos: Vector3 = Vector3.INF
) -> Transform3D:
	var dt: float = maxf(delta, 0.0)
	_haptic_cd = maxf(0.0, _haptic_cd - dt)
	_scrape_haptic_cd = maxf(0.0, _scrape_haptic_cd - dt)
	var target_pos: Vector3 = desired_xf.origin
	var target_basis: Basis = desired_xf.basis.orthonormalized()

	if not collision_enabled or space == null or _query == null:
		_resolved_pos = target_pos
		_resolved_basis = target_basis
		resolved_pos = _resolved_pos
		resolved_basis = _resolved_basis
		_has_state = true
		is_touching_surface = false
		penetration_dist = 0.0
		if _ghost_mesh != null:
			_ghost_mesh.visible = false
		return Transform3D(_resolved_basis, _resolved_pos)

	var prev_pos: Vector3 = _resolved_pos
	var sep_dist: float = _resolved_pos.distance_to(target_pos) if _has_state else 0.0
	var should_snap: bool = not _has_state
	if not should_snap and sep_dist > MAX_HARD_RESET_SEPARATION:
		# Teleport / respawn / tracking discontinuity (> 1.35 m)
		should_snap = true
	elif not should_snap and sep_dist > MAX_SNAP_SEPARATION:
		# Never tunnel through thin walls/pillars! Only snap across > 48 cm if completely unobstructed.
		var clear_from_hand: bool = _is_segment_clear(space, _resolved_pos, target_pos, exclude_rids)
		var clear_from_shoulder: bool = true
		if shoulder_pos.is_finite():
			clear_from_shoulder = _is_segment_clear(space, shoulder_pos, target_pos, exclude_rids)
		should_snap = clear_from_hand and clear_from_shoulder

	if should_snap:
		_resolved_pos = target_pos
		_resolved_basis = target_basis
		_has_state = true
		var snap_dep: bool = _depenetrate_once(space, exclude_rids)
		is_touching_surface = snap_dep
	else:
		_query.exclude = exclude_rids
		var cur: Vector3 = _resolved_pos
		var rem: Vector3 = target_pos - cur
		var hit_any: bool = false
		var hit_norm: Vector3 = last_contact_normal
		var contact_normals: Array[Vector3] = []

		for _iter in MAX_SLIDE_ITERS:
			if rem.length_squared() < 0.00000025:
				break
			var step_start: Vector3 = cur
			_query.transform = Transform3D(Basis.IDENTITY, step_start)
			_query.motion = rem
			var cast_res: PackedFloat32Array = space.cast_motion(_query)
			if cast_res.size() < 2:
				cur += rem
				break
			var safe_f: float = clampf(float(cast_res[0]), 0.0, 1.0)
			var unsafe_f: float = clampf(float(cast_res[1]), 0.0, 1.0)
			if safe_f >= 0.9999:
				cur += rem
				break
			hit_any = true
			cur = step_start + rem * maxf(0.0, safe_f - 0.002)
			# Query rest normal right at this iteration's unsafe contact point (fixes multi-iteration corner slides!).
			_query.transform = Transform3D(Basis.IDENTITY, step_start + rem * unsafe_f)
			_query.motion = Vector3.ZERO
			var rest: Dictionary = space.get_rest_info(_query)
			if rest.is_empty():
				_query.transform = Transform3D(Basis.IDENTITY, step_start + rem * clampf(unsafe_f + 0.015, 0.0, 1.0))
				rest = space.get_rest_info(_query)
			if not rest.is_empty():
				var n: Vector3 = rest.get("normal", Vector3.UP)
				if n.length_squared() > 0.0001:
					hit_norm = n.normalized()
					cur += hit_norm * 0.0025
					var leftover: Vector3 = rem * (1.0 - safe_f)
					# Smooth surface friction when pressing firmly into a wall/pillar
					if contact_normals.is_empty() and sep_dist > 0.10:
						var friction_scale: float = lerpf(0.96, 0.72, clampf((sep_dist - 0.10) / 0.45, 0.0, 1.0))
						leftover *= friction_scale
					var slide_rem: Vector3 = compute_wall_slide_delta(leftover, hit_norm)
					# Multi-plane corner crease projection: prevent oscillating between 2+ walls/floors
					for prev_n in contact_normals:
						if slide_rem.dot(prev_n) < -0.0001:
							var crease: Vector3 = prev_n.cross(hit_norm)
							if crease.length_squared() > 0.0004:
								var c_dir: Vector3 = crease.normalized()
								slide_rem = c_dir * slide_rem.dot(c_dir)
							else:
								slide_rem = Vector3.ZERO
					contact_normals.append(hit_norm)
					rem = slide_rem
					continue
			break

		_resolved_pos = cur
		_resolved_basis = target_basis
		# Extra safety depenetration in case a moving prop pushed into our resting hand
		var dep_hit: bool = _depenetrate_once(space, exclude_rids)
		is_touching_surface = hit_any or dep_hit
		if hit_any:
			last_contact_normal = hit_norm

	resolved_pos = _resolved_pos
	resolved_basis = _resolved_basis
	penetration_dist = _resolved_pos.distance_to(target_pos)

	if is_touching_surface and not _was_touching and _haptic_cd <= 0.0:
		_haptic_cd = CONTACT_HAPTIC_CD
		var approach_spd: float = (target_pos - prev_pos).length() / maxf(dt, 0.008)
		var bump_amp: float = clampf(0.11 + approach_spd * 0.035, 0.11, 0.34)
		XRManager.trigger_haptic(hand_side, bump_amp, 0.026, 95.0)
	elif is_touching_surface and penetration_dist > 0.06 and _scrape_haptic_cd <= 0.0:
		var slide_spd: float = (_resolved_pos - prev_pos).length() / maxf(dt, 0.008)
		if slide_spd > 0.35:
			_scrape_haptic_cd = SCRAPE_HAPTIC_CD
			var scrape_amp: float = clampf(0.05 + slide_spd * 0.025, 0.05, 0.16)
			XRManager.trigger_haptic(hand_side, scrape_amp, 0.020, 72.0)
	_was_touching = is_touching_surface

	if _ghost_mesh != null and _ghost_mat != null:
		if penetration_dist >= GHOST_SHOW_DIST:
			var a: float = clampf((penetration_dist - GHOST_SHOW_DIST) / 0.22, 0.0, 0.42)
			_ghost_mesh.global_position = target_pos
			_ghost_mat.albedo_color = Color(0.28, 0.84, 1.0, a)
			_ghost_mesh.visible = true
		else:
			_ghost_mesh.visible = false

	return Transform3D(_resolved_basis, _resolved_pos)


func _is_segment_clear(space: PhysicsDirectSpaceState3D, from_pos: Vector3, to_pos: Vector3, exclude_rids: Array[RID]) -> bool:
	if from_pos.distance_squared_to(to_pos) < 0.0004:
		return true
	var rq := PhysicsRayQueryParameters3D.create(from_pos, to_pos, COLLISION_MASK, exclude_rids)
	rq.collide_with_areas = false
	rq.collide_with_bodies = true
	rq.hit_from_inside = true
	return space.intersect_ray(rq).is_empty()


func _depenetrate_once(space: PhysicsDirectSpaceState3D, exclude_rids: Array[RID]) -> bool:
	if _query == null or space == null:
		return false
	_query.exclude = exclude_rids
	_query.transform = Transform3D(Basis.IDENTITY, _resolved_pos)
	_query.motion = Vector3.ZERO
	var rest := space.get_rest_info(_query)
	if rest.is_empty():
		return false
	var n: Vector3 = rest.get("normal", Vector3.ZERO)
	var pt: Vector3 = rest.get("point", _resolved_pos)
	if n.length_squared() > 0.0001:
		var nn := n.normalized()
		var sep := (_resolved_pos - pt).dot(nn)
		var push := maxf(0.0, HAND_RADIUS - sep) + 0.003
		_resolved_pos += nn * minf(push, HAND_RADIUS * 1.4)
		last_contact_normal = nn
		return true
	return false
