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
const GHOST_SHOW_DIST := 0.14
const CONTACT_HAPTIC_CD := 0.22

var hand_side: String = "right"
var is_touching_surface: bool = false
var last_contact_normal: Vector3 = Vector3.UP
var penetration_dist: float = 0.0

var _resolved_pos: Vector3 = Vector3.ZERO
var _resolved_basis: Basis = Basis.IDENTITY
var _has_state: bool = false
var _was_touching: bool = false
var _haptic_cd: float = 0.0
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
	_has_state = true
	is_touching_surface = false
	penetration_dist = 0.0
	if _ghost_mesh != null:
		_ghost_mesh.visible = false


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
	sph.radial_segments = 16
	sph.rings = 10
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
	collision_enabled: bool = true
) -> Transform3D:
	_haptic_cd = maxf(0.0, _haptic_cd - maxf(delta, 0.0))
	var target_pos := desired_xf.origin
	var target_basis := desired_xf.basis.orthonormalized()

	if not collision_enabled or space == null or _query == null:
		_resolved_pos = target_pos
		_resolved_basis = target_basis
		_has_state = true
		is_touching_surface = false
		penetration_dist = 0.0
		if _ghost_mesh != null:
			_ghost_mesh.visible = false
		return Transform3D(_resolved_basis, _resolved_pos)

	if not _has_state or _resolved_pos.distance_to(target_pos) > MAX_SNAP_SEPARATION:
		# Snap cleanly on initial frame or if the user reaches far past a pillar corner (> 48 cm)
		_resolved_pos = target_pos
		_resolved_basis = target_basis
		_has_state = true
		_depenetrate_once(space, exclude_rids)
	else:
		_query.exclude = exclude_rids
		var cur := _resolved_pos
		var rem := target_pos - cur
		var hit_any := false
		var hit_norm := Vector3.UP

		for _iter in MAX_SLIDE_ITERS:
			if rem.length_squared() < 0.00000025:
				break
			_query.transform = Transform3D(Basis.IDENTITY, cur)
			_query.motion = rem
			var cast_res := space.cast_motion(_query)
			if cast_res.size() < 2:
				cur += rem
				break
			var safe_f := clampf(float(cast_res[0]), 0.0, 1.0)
			var unsafe_f := clampf(float(cast_res[1]), 0.0, 1.0)
			if safe_f >= 0.9999:
				cur += rem
				break
			hit_any = true
			cur += rem * maxf(0.0, safe_f - 0.002)
			# Query rest normal right at unsafe contact point for smooth wall sliding
			_query.transform = Transform3D(Basis.IDENTITY, _resolved_pos + (target_pos - _resolved_pos) * unsafe_f)
			_query.motion = Vector3.ZERO
			var rest := space.get_rest_info(_query)
			if not rest.is_empty():
				var n: Vector3 = rest.get("normal", Vector3.UP)
				if n.length_squared() > 0.0001:
					hit_norm = n.normalized()
					cur += hit_norm * 0.0025
					rem = compute_wall_slide_delta(rem * (1.0 - safe_f), hit_norm)
					continue
			break

		_resolved_pos = cur
		_resolved_basis = target_basis
		# Extra safety depenetration in case a moving prop pushed into our resting hand
		var dep_hit := _depenetrate_once(space, exclude_rids)
		is_touching_surface = hit_any or dep_hit
		if hit_any:
			last_contact_normal = hit_norm

	penetration_dist = _resolved_pos.distance_to(target_pos)
	if is_touching_surface and not _was_touching and _haptic_cd <= 0.0:
		_haptic_cd = CONTACT_HAPTIC_CD
		XRManager.trigger_haptic(hand_side, 0.14, 0.024, 150.0)
	_was_touching = is_touching_surface

	if _ghost_mesh != null and _ghost_mat != null:
		if penetration_dist >= GHOST_SHOW_DIST:
			var a := clampf((penetration_dist - GHOST_SHOW_DIST) / 0.22, 0.0, 0.42)
			_ghost_mesh.global_position = target_pos
			_ghost_mat.albedo_color = Color(0.28, 0.84, 1.0, a)
			_ghost_mesh.visible = true
		else:
			_ghost_mesh.visible = false

	return Transform3D(_resolved_basis, _resolved_pos)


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
