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
const PROBE_MASK := 1 | 4 # World geometry + PhysicsProp cover
const GRIP_THRESHOLD := 0.65
const TETHER_MAX_DIST := 0.75
const MANTLE_DOWN_VEL := -1.1
const MANTLE_MIN_HEIGHT := 0.55
const MANTLE_MAX_HEIGHT := 1.35

var trooper: TrooperController = null
var left_ctrl: XRController3D = null
var xr_cam: XRCamera3D = null
var xr_origin: XROrigin3D = null

var _anchored: bool = false
var _anchor_pos: Vector3 = Vector3.ZERO
var _anchor_normal: Vector3 = Vector3.BACK
var _anchor_cover_height: float = 1.0
var _probe_hit: Dictionary = {}
var _prev_hand_local: Vector3 = Vector3.ZERO
var _has_prev_hand: bool = false
var _grip_held_prev: bool = false
var off_hand_side: String = "left"

var _ring_mesh: MeshInstance3D = null
var _ring_mat: StandardMaterial3D = null


func setup(trooper_node: TrooperController, left_c: XRController3D, cam: XRCamera3D, origin: XROrigin3D = null, hand_name: String = "left") -> void:
	trooper = trooper_node
	left_ctrl = left_c
	xr_cam = cam
	xr_origin = origin
	off_hand_side = hand_name
	_has_prev_hand = false
	_grip_held_prev = false
	_build_anchor_ring()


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
	var n := _anchor_normal.normalized() if _anchor_normal.length_squared() > 0.0001 else Vector3.BACK
	var ref := Vector3.UP if absf(n.dot(Vector3.UP)) < 0.92 else Vector3.RIGHT
	var x := ref.cross(n).normalized()
	var z := x.cross(n).normalized()
	return Transform3D(Basis(x, z, n), _anchor_pos)


func _build_anchor_ring() -> void:
	if _ring_mesh != null:
		return
	_ring_mesh = MeshInstance3D.new()
	_ring_mesh.name = "CoverAnchorRing"
	_ring_mesh.top_level = true
	_ring_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var torus := TorusMesh.new()
	torus.inner_radius = 0.055
	torus.outer_radius = 0.072
	torus.rings = 28
	torus.ring_segments = 10
	_ring_mesh.mesh = torus
	_ring_mat = StandardMaterial3D.new()
	_ring_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_ring_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_ring_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_ring_mat.albedo_color = Color(0.28, 0.78, 1.0, 0.72)
	_ring_mesh.material_override = _ring_mat
	_ring_mesh.visible = false
	add_child(_ring_mesh)


func _physics_process(delta: float) -> void:
	var blocked := bool(GameConfig.get("gameplay_input_blocked")) if "gameplay_input_blocked" in GameConfig else false
	if trooper == null or not is_instance_valid(trooper) or trooper.is_dead or left_ctrl == null or blocked:
		if _anchored:
			release_anchor()
		if _ring_mesh != null:
			_ring_mesh.visible = false
		return

	var hand_pos := left_ctrl.global_position
	# P1-25: Origin-local hand velocity rotated by xr_origin.global_basis prevents crouch eye-drop from triggering auto-mantle.
	var hand_local := xr_origin.to_local(hand_pos) if xr_origin != null else left_ctrl.position
	var ob := xr_origin.global_basis if xr_origin != null else Basis.IDENTITY
	var hand_vel := ob * ((hand_local - _prev_hand_local) / maxf(delta, 0.001)) if _has_prev_hand else Vector3.ZERO
	_prev_hand_local = hand_local
	_has_prev_hand = true

	var grip_now: bool = (left_ctrl.get_float("grip") if left_ctrl.has_method("get_float") else 0.0) >= GRIP_THRESHOLD
	var grip_just_pressed := grip_now and not _grip_held_prev
	_grip_held_prev = grip_now
	var stick_y: float = left_ctrl.get_vector2("primary").y if left_ctrl.has_method("get_vector2") else 0.0

	if trooper.is_vr_two_handed():
		if _anchored:
			release_anchor()
		if _ring_mesh != null:
			_ring_mesh.visible = false
		return

	if not _anchored:
		_probe_hit = _probe_surface(hand_pos)
		if not _probe_hit.is_empty():
			var hp: Vector3 = _probe_hit["position"]
			var hn: Vector3 = _probe_hit["normal"]
			_show_ring(hp + hn * 0.015, hn, false)
			if grip_just_pressed:
				var h_est := _probe_cover_height(hp, hn)
				try_anchor_surface(hp, hn, h_est)
				XRManager.trigger_haptic(off_hand_side, 0.45, 0.06, 150.0)
		else:
			if _ring_mesh != null:
				_ring_mesh.visible = false
	else:
		_show_ring(_anchor_pos + _anchor_normal * 0.015, _anchor_normal, true)
		var diff := hand_pos - _anchor_pos
		var horiz_dist := Vector2(diff.x, diff.z).length()
		var vert_ok := absf(diff.y) <= (TETHER_MAX_DIST + 0.50)
		if not grip_now or horiz_dist > TETHER_MAX_DIST or not vert_ok:
			release_anchor()
			return
		# Low-cover pull-down mantle/vault gesture
		if _anchor_cover_height >= MANTLE_MIN_HEIGHT and _anchor_cover_height <= MANTLE_MAX_HEIGHT:
			if hand_vel.y < MANTLE_DOWN_VEL and stick_y > 0.4:
				var pos := _anchor_pos
				var nrm := _anchor_normal
				release_anchor()
				trooper.trigger_vr_mantle_vault(pos, nrm)


## Public anchor entry point (used live & by Suite [14] headless tests).
func try_anchor_surface(world_pos: Vector3, normal: Vector3, cover_height: float) -> bool:
	if trooper == null:
		return false
	_anchored = true
	_anchor_pos = world_pos
	_anchor_normal = normal.normalized() if normal.length_squared() > 0.0001 else Vector3.BACK
	_anchor_cover_height = cover_height
	trooper.set_vr_wall_crouch(true, _anchor_normal)
	return true


func release_anchor() -> void:
	_anchored = false
	if trooper != null and is_instance_valid(trooper):
		trooper.set_vr_wall_crouch(false)


func _probe_cover_height(hp: Vector3, hn: Vector3) -> float:
	var fallback := maxf(0.6, hp.y - trooper.global_position.y) if trooper != null else 1.0
	var world := get_world_3d()
	if world == null or world.direct_space_state == null or trooper == null:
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
	var space := world.direct_space_state
	var exclude: Array[RID] = []
	if trooper != null:
		exclude.append(trooper.get_rid())
	var fwd := (-left_ctrl.global_basis.z).normalized()
	var dirs: Array[Vector3] = [fwd, Vector3.RIGHT, Vector3.LEFT, Vector3.FORWARD, Vector3.BACK, Vector3.DOWN * 0.6 + fwd * 0.4]
	var best_hit: Dictionary = {}
	var best_d := PROBE_RADIUS + 0.01
	for d in dirs:
		var q := PhysicsRayQueryParameters3D.create(hand_pos, hand_pos + d.normalized() * PROBE_RADIUS, PROBE_MASK, exclude)
		var h := space.intersect_ray(q)
		if not h.is_empty():
			var hp: Vector3 = h["position"]
			var dist := hand_pos.distance_to(hp)
			if dist < best_d:
				best_d = dist
				best_hit = h
	return best_hit


func _show_ring(pos: Vector3, normal: Vector3, locked: bool) -> void:
	if _ring_mesh == null:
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
