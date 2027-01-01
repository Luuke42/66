class_name VRPlayerRig
extends Node3D
## Complete OpenXR player rig for Order 66: Fall of the Temple (v1.8.0).
##
## Owns XROrigin3D -> XRCamera3D (+ view-angle comfort vignette, wall-clip & ragdoll fade),
## separate "aim" XRController3D pair (UI laser / telekinesis) and "grip" XRController3D pair
## (sculpted VRHandVisual gauntlets & weapons), VRLightsaberHandler + VRTelekinesisHandler (Jedi),
## VRWallCoverHandler (Clone Trooper), dominant-hand routing, off-hand visual locking,
## wall-slide + stair step-up room-scale follow, and internal character interpolation.

const COMFORT_VIGNETTE_SHADER := """
shader_type spatial;
render_mode unshaded, depth_test_disabled, cull_front, blend_mix;
uniform float amount : hint_range(0.0, 1.0) = 0.0;
uniform float blink : hint_range(0.0, 1.0) = 0.0;
uniform vec2 hit_dir_view = vec2(0.0, 1.0);
uniform float hit_alpha : hint_range(0.0, 1.0) = 0.0;
void fragment() {
	vec3 vdir = normalize(VIEW);
	float ang = acos(clamp(vdir.z, -1.0, 1.0));
	float inner = mix(radians(70.0), radians(30.0), amount);
	float edge = smoothstep(inner, inner + radians(20.0), ang);
	float vig_a = clamp(max(edge * amount * 0.88, blink), 0.0, 1.0);
	// Subtle pure-graphic 3D peripheral crimson hit rim (ZERO text, ZERO 2D HUD clutter!)
	vec2 periph = vec2(vdir.x, -vdir.y);
	float plen = length(periph);
	vec2 pdir = plen > 0.001 ? (periph / plen) : vec2(0.0, 1.0);
	float align = smoothstep(0.15, 0.92, dot(pdir, normalize(hit_dir_view)));
	float rim_band = smoothstep(radians(42.0), radians(68.0), ang);
	float h_a = clamp(rim_band * align * hit_alpha * 0.72, 0.0, 0.75);
	float out_a = clamp(max(vig_a, h_a), 0.0, 1.0);
	vec3 hit_col = vec3(0.92, 0.10, 0.08);
	float hit_mix = h_a / max(vig_a + h_a, 0.0001);
	ALBEDO = mix(vec3(0.0), hit_col, hit_mix * (1.0 - blink));
	ALPHA = out_a;
}
"""

const SMOOTH_TURN_SPEED_DEG := 110.0
const SNAP_COOLDOWN := 0.24
const SNAP_REARM_THRESH := 0.25
const SNAP_BLINK_SEC := 0.08
const CROUCH_EYE_DROP := -0.48
const REAL_CROUCH_HEIGHT_M := 1.25
const SEATED_EYE_BOOST_M := 0.38
const SEATED_REAL_CROUCH_HEIGHT_M := 0.92
const STAIR_STEP_HEIGHT := 0.28
const HEAD_WALL_RADIUS := 0.14

const TELEPORT_MAX_RANGE := 8.5
const TELEPORT_ARC_STEPS := 24
const TELEPORT_STEP_DT := 0.055
const TELEPORT_LAUNCH_SPEED := 10.5
const TELEPORT_GRAVITY := 11.5
const TELEPORT_MIN_NORMAL_Y := 0.72
const TELEPORT_MAX_CLIMB_M := 3.2
const TELEPORT_HEADROOM_M := 1.75
const TELEPORT_WALL_CLEAR_M := 0.32
const TELEPORT_COOLDOWN := 0.22
const TELEPORT_BLINK_SEC := 0.11
const TELEPORT_AIM_THRESH := 0.55
const TELEPORT_RELEASE_THRESH := 0.28
const DODGE_REPULSE_GRACE_SEC := 0.042
const TWO_HAND_SNAP_BLEND_SEC := 0.08

var xr_origin: XROrigin3D = null
var xr_camera: XRCamera3D = null
var left_ctrl: XRController3D = null
var right_ctrl: XRController3D = null
var left_grip_ctrl: XRController3D = null
var right_grip_ctrl: XRController3D = null
var left_hand_vis: VRHandVisual = null
var right_hand_vis: VRHandVisual = null
var arm_ik_vis: VRArmIKVisual = null
var right_weapon_mount: Node3D = null
var left_weapon_mount: Node3D = null

var saber_handler: VRLightsaberHandler = null
var tk_handler: VRTelekinesisHandler = null
var wall_cover_handler: VRWallCoverHandler = null
var blaster_vraf_handler: VRBlasterVRAFHandler = null
var physical_grab_handler: VRPhysicalGrabHandler = null
var dom_physical_grab_handler: VRPhysicalGrabHandler = null
var left_hand_collider: VRPhysicalHandCollider = null
var right_hand_collider: VRPhysicalHandCollider = null
var _resolved_left_hand_xf: Transform3D = Transform3D.IDENTITY
var _resolved_right_hand_xf: Transform3D = Transform3D.IDENTITY
var _left_col_local_offset: Vector3 = Vector3.ZERO
var _right_col_local_offset: Vector3 = Vector3.ZERO
var _has_resolved_hands: bool = false

var bound_character: CharacterBase = null
var _snap_cd: float = 0.0
var _snap_armed: bool = true
var _blink_timer: float = 0.0
var _wall_fade: float = 0.0
var _yaw_offset: float = 0.0
var _is_smooth_turning: bool = false
var _cur_eye_drop: float = 0.0
var _hit_rim_alpha: float = 0.0
var _hit_rim_dir_view: Vector2 = Vector2(0.0, 1.0)
var _wrist_hud_vis_smooth: float = 1.0
var _prev_cam_local_xz: Vector2 = Vector2.ZERO
var _has_prev_cam_xz: bool = false
var _prev_char_pos: Vector3 = Vector3.ZERO
var _cur_char_pos: Vector3 = Vector3.ZERO
var _has_char_pos: bool = false
var _vignette_mesh: MeshInstance3D = null
var _vignette_mat: ShaderMaterial = null
var _rig_built: bool = false
var _last_dom_hand: String = "right"
var _head_query: PhysicsShapeQueryParameters3D = null
var _head_sphere: SphereShape3D = null
var _dom_trigger_prev: bool = false
var _dodge_pending: bool = false
var _dodge_pending_timer: float = 0.0
var _teleport_aiming: bool = false
var _teleport_valid: bool = false
var _teleport_prev_valid: bool = false
var _teleport_target: Vector3 = Vector3.ZERO
var _teleport_normal: Vector3 = Vector3.UP
var _teleport_cd: float = 0.0
var _teleport_arc_mesh: MeshInstance3D = null
var _teleport_arc_imm: ImmediateMesh = null
var _teleport_arc_mat: StandardMaterial3D = null
var _teleport_ring: MeshInstance3D = null
var _teleport_ring_mat: StandardMaterial3D = null
var _teleport_pulse_t: float = 0.0
var _two_hand_snap_blend: float = 0.0
var _two_hand_last_pommel_xf: Transform3D = Transform3D.IDENTITY
var _has_two_hand_pommel_xf: bool = false


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	_build_rig()
	if not XRManager.recenter_requested.is_connected(_on_recenter_requested):
		XRManager.recenter_requested.connect(_on_recenter_requested)


func _exit_tree() -> void:
	if XRManager.recenter_requested.is_connected(_on_recenter_requested):
		XRManager.recenter_requested.disconnect(_on_recenter_requested)
	unbind()
	if left_hand_collider != null and is_instance_valid(left_hand_collider):
		left_hand_collider.teardown()
	if right_hand_collider != null and is_instance_valid(right_hand_collider):
		right_hand_collider.teardown()
	if is_instance_valid(xr_origin):
		XRManager.clear_rig_nodes(xr_origin)


func _build_rig() -> void:
	if _rig_built:
		return
	_rig_built = true
	top_level = true

	xr_origin = XROrigin3D.new()
	xr_origin.name = "XROrigin3D"
	add_child(xr_origin)

	xr_camera = XRCamera3D.new()
	xr_camera.name = "XRCamera3D"
	# 3 cm near plane guarantees zero near-plane slicing during 12-25 cm close-up VR weapon/hilt inspection!
	xr_camera.near = 0.03
	xr_camera.far = 1400.0
	xr_origin.add_child(xr_camera)
	if XRManager.is_vr_active():
		xr_camera.make_current()

	# Comfort vignette / blink / wall-clip fade sphere around head
	_vignette_mesh = MeshInstance3D.new()
	_vignette_mesh.name = "ComfortVignette"
	var sm := SphereMesh.new()
	sm.radius = 0.28
	sm.height = 0.56
	sm.radial_segments = 24
	sm.rings = 12
	_vignette_mesh.mesh = sm
	_vignette_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var sh := Shader.new()
	sh.code = COMFORT_VIGNETTE_SHADER
	_vignette_mat = ShaderMaterial.new()
	_vignette_mat.shader = sh
	_vignette_mat.render_priority = 127
	_vignette_mat.set_shader_parameter("amount", 0.0)
	_vignette_mat.set_shader_parameter("blink", 0.0)
	_vignette_mat.set_shader_parameter("hit_dir_view", Vector2(0.0, 1.0))
	_vignette_mat.set_shader_parameter("hit_alpha", 0.0)
	_vignette_mesh.material_override = _vignette_mat
	_vignette_mesh.visible = false
	xr_camera.add_child(_vignette_mesh)

	left_ctrl = XRController3D.new()
	left_ctrl.name = "LeftController"
	left_ctrl.tracker = &"left_hand"
	left_ctrl.pose = &"aim"
	xr_origin.add_child(left_ctrl)

	right_ctrl = XRController3D.new()
	right_ctrl.name = "RightController"
	right_ctrl.tracker = &"right_hand"
	right_ctrl.pose = &"aim"
	xr_origin.add_child(right_ctrl)

	left_grip_ctrl = XRController3D.new()
	left_grip_ctrl.name = "LeftGripController"
	left_grip_ctrl.tracker = &"left_hand"
	left_grip_ctrl.pose = &"grip"
	xr_origin.add_child(left_grip_ctrl)

	right_grip_ctrl = XRController3D.new()
	right_grip_ctrl.name = "RightGripController"
	right_grip_ctrl.tracker = &"right_hand"
	right_grip_ctrl.pose = &"grip"
	xr_origin.add_child(right_grip_ctrl)

	left_hand_vis = VRHandVisual.new()
	left_hand_vis.name = "LeftHandVisual"
	left_hand_vis.configure("left", "jedi")
	left_grip_ctrl.add_child(left_hand_vis)

	right_hand_vis = VRHandVisual.new()
	right_hand_vis.name = "RightHandVisual"
	right_hand_vis.configure("right", "jedi")
	right_grip_ctrl.add_child(right_hand_vis)

	arm_ik_vis = VRArmIKVisual.new()
	arm_ik_vis.name = "VRArmIKVisual"
	arm_ik_vis.visible = false
	add_child(arm_ik_vis)

	right_weapon_mount = Node3D.new()
	right_weapon_mount.name = "RightWeaponMount"
	right_weapon_mount.add_to_group("fpv_visible")
	right_grip_ctrl.add_child(right_weapon_mount)

	left_weapon_mount = Node3D.new()
	left_weapon_mount.name = "LeftWeaponMount"
	left_weapon_mount.add_to_group("fpv_visible")
	left_grip_ctrl.add_child(left_weapon_mount)

	left_hand_collider = VRPhysicalHandCollider.new()
	left_hand_collider.name = "LeftHandCollider"
	add_child(left_hand_collider)
	left_hand_collider.setup("left")

	right_hand_collider = VRPhysicalHandCollider.new()
	right_hand_collider.name = "RightHandCollider"
	add_child(right_hand_collider)
	right_hand_collider.setup("right")

	_head_sphere = SphereShape3D.new()
	_head_sphere.radius = HEAD_WALL_RADIUS
	_head_query = PhysicsShapeQueryParameters3D.new()
	_head_query.shape = _head_sphere
	_head_query.collision_mask = 1
	_head_query.collide_with_areas = false

	left_ctrl.button_pressed.connect(_on_left_ctrl_btn)
	right_ctrl.button_pressed.connect(_on_right_ctrl_btn)

	_build_teleport_visuals()

	XRManager.register_rig_nodes(xr_origin, xr_camera, left_ctrl, right_ctrl)


func _build_teleport_visuals() -> void:
	_teleport_arc_imm = ImmediateMesh.new()
	_teleport_arc_mesh = MeshInstance3D.new()
	_teleport_arc_mesh.name = "VRTeleportArc"
	_teleport_arc_mesh.mesh = _teleport_arc_imm
	_teleport_arc_mesh.top_level = true
	_teleport_arc_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_teleport_arc_mat = StandardMaterial3D.new()
	_teleport_arc_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_teleport_arc_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_teleport_arc_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_teleport_arc_mat.albedo_color = Color(0.28, 0.86, 1.0, 0.88)
	_teleport_arc_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	_teleport_arc_mesh.material_override = _teleport_arc_mat
	_teleport_arc_mesh.visible = false
	add_child(_teleport_arc_mesh)

	_teleport_ring = MeshInstance3D.new()
	_teleport_ring.name = "VRTeleportRing"
	_teleport_ring.top_level = true
	_teleport_ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var torus := TorusMesh.new()
	torus.inner_radius = 0.24
	torus.outer_radius = 0.34
	torus.rings = 24
	torus.ring_segments = 12
	_teleport_ring.mesh = torus
	_teleport_ring_mat = StandardMaterial3D.new()
	_teleport_ring_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_teleport_ring_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_teleport_ring_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_teleport_ring_mat.albedo_color = Color(0.32, 0.90, 1.0, 0.90)
	_teleport_ring.material_override = _teleport_ring_mat
	_teleport_ring.visible = false
	add_child(_teleport_ring)


## Pure testable VR parabolic teleport arc solver: traces a curved arc against World|Prop geometry,
## validates walkable floor normal, climb cap, vertical headroom, and lateral wall clearance.
static func compute_teleport_arc(
	origin: Vector3,
	forward: Vector3,
	space: PhysicsDirectSpaceState3D,
	exclude_rids: Array[RID] = [],
	max_range: float = TELEPORT_MAX_RANGE
) -> Dictionary:
	var dir := forward.normalized() if forward.length_squared() > 0.0001 else Vector3.FORWARD
	var points := PackedVector3Array()
	points.append(origin)
	if space == null:
		return {"valid": false, "target_pos": origin, "normal": Vector3.UP, "points": points}
	var pos := origin
	var vel := dir * TELEPORT_LAUNCH_SPEED
	var hit_pos := origin
	var hit_normal := Vector3.UP
	var found_hit := false
	for _i in TELEPORT_ARC_STEPS:
		var next_pos := pos + vel * TELEPORT_STEP_DT + Vector3.DOWN * (0.5 * TELEPORT_GRAVITY * TELEPORT_STEP_DT * TELEPORT_STEP_DT)
		var q := PhysicsRayQueryParameters3D.create(pos, next_pos, 1 | 4, exclude_rids)
		q.collide_with_areas = false
		var hit := space.intersect_ray(q)
		if not hit.is_empty():
			hit_pos = hit["position"] as Vector3
			hit_normal = hit["normal"] as Vector3
			points.append(hit_pos)
			found_hit = true
			break
		points.append(next_pos)
		pos = next_pos
		vel.y -= TELEPORT_GRAVITY * TELEPORT_STEP_DT
		var flat_d := Vector2(pos.x - origin.x, pos.z - origin.z).length()
		if flat_d > max_range + 2.5 or pos.y < origin.y - 12.0:
			break
	if not found_hit:
		return {"valid": false, "target_pos": points[points.size() - 1], "normal": Vector3.UP, "points": points}
	var flat_dist := Vector2(hit_pos.x - origin.x, hit_pos.z - origin.z).length()
	var climb_h := hit_pos.y - (origin.y - 1.15)
	var valid := hit_normal.y >= TELEPORT_MIN_NORMAL_Y and flat_dist <= max_range and climb_h <= TELEPORT_MAX_CLIMB_M
	if valid:
		# Verify standing headroom above landing spot.
		var hq := PhysicsRayQueryParameters3D.create(hit_pos + Vector3.UP * 0.12, hit_pos + Vector3.UP * TELEPORT_HEADROOM_M, 1 | 4, exclude_rids)
		hq.collide_with_areas = false
		if not space.intersect_ray(hq).is_empty():
			valid = false
	if valid:
		# Nudge away from tight adjacent walls if a landing point sits right on an edge.
		var adj_pos := hit_pos
		for card in [Vector3.RIGHT, Vector3.LEFT, Vector3.FORWARD, Vector3.BACK]:
			var wq := PhysicsRayQueryParameters3D.create(adj_pos + Vector3.UP * 0.85, adj_pos + Vector3.UP * 0.85 + card * TELEPORT_WALL_CLEAR_M, 1, exclude_rids)
			wq.collide_with_areas = false
			var whit := space.intersect_ray(wq)
			if not whit.is_empty():
				var wn := whit["normal"] as Vector3
				wn.y = 0.0
				if wn.length_squared() > 0.01:
					var wp := whit["position"] as Vector3
					var d_wall := Vector2(wp.x - adj_pos.x, wp.z - adj_pos.z).length()
					var push := TELEPORT_WALL_CLEAR_M - d_wall
					if push > 0.0:
						adj_pos += wn.normalized() * push
		hit_pos = adj_pos
	return {"valid": valid, "target_pos": hit_pos, "normal": hit_normal, "points": points}


## Executes an instant comfort-blink VR teleport to `target_world_pos` without smooth-motion drift.
func execute_vr_teleport(target_world_pos: Vector3) -> bool:
	if bound_character == null or not is_instance_valid(bound_character) or bound_character.is_dead:
		return false
	if bound_character.is_force_grabbed or bound_character.is_force_held or bound_character.is_thrown():
		return false
	# Account for TRUE world HMD horizontal offset (including room-scale walking + snap-turn origin shifts!)
	# so the player's actual viewpoint always lands dead-center on the teleport ring.
	var dest: Vector3 = target_world_pos
	if is_instance_valid(xr_camera) and xr_camera.is_inside_tree():
		var cam_world_off: Vector3 = xr_camera.global_position - global_position
		cam_world_off.y = 0.0
		dest -= cam_world_off
	bound_character.global_position = dest
	bound_character.velocity = Vector3.ZERO
	_prev_char_pos = dest
	_cur_char_pos = dest
	_has_char_pos = true
	_blink_timer = TELEPORT_BLINK_SEC
	_teleport_cd = TELEPORT_COOLDOWN
	_sync_origin_transform(0.0, true)
	_reset_rig_physics_interpolation()
	if is_instance_valid(left_hand_collider) and is_instance_valid(left_grip_ctrl) and left_grip_ctrl.is_inside_tree():
		left_hand_collider.reset_to(left_grip_ctrl.global_transform)
	if is_instance_valid(right_hand_collider) and is_instance_valid(right_grip_ctrl) and right_grip_ctrl.is_inside_tree():
		right_hand_collider.reset_to(right_grip_ctrl.global_transform)
	var hand_name: String = get_move_hand_name() if GameConfig.vr_locomotion_mode == "teleport" else get_turn_hand_name()
	XRManager.trigger_haptic(hand_name, 0.42, 0.05, 185.0)
	AudioManager.play_3d("dodge_roll", target_world_pos + Vector3.UP * 0.4, -12.0, 0.08)
	return true


func _hide_teleport_visuals() -> void:
	_teleport_aiming = false
	_teleport_valid = false
	_teleport_prev_valid = false
	if is_instance_valid(_teleport_arc_mesh):
		_teleport_arc_mesh.visible = false
	if is_instance_valid(_teleport_ring):
		_teleport_ring.visible = false


func _update_teleport_visuals(points: PackedVector3Array, valid: bool, target_pos: Vector3, normal: Vector3, delta: float) -> void:
	_teleport_pulse_t += delta
	var col := Color(0.28, 0.88, 1.0, 0.88) if valid else Color(0.95, 0.24, 0.18, 0.65)
	if _teleport_arc_mat != null:
		_teleport_arc_mat.albedo_color = col
	if _teleport_ring_mat != null:
		_teleport_ring_mat.albedo_color = Color(col.r, col.g, col.b, 0.72 + 0.22 * sin(_teleport_pulse_t * 6.5))
	if _teleport_arc_imm != null and is_instance_valid(_teleport_arc_mesh) and points.size() >= 2:
		_teleport_arc_imm.clear_surfaces()
		_teleport_arc_imm.surface_begin(Mesh.PRIMITIVE_TRIANGLE_STRIP)
		var width := 0.018 if valid else 0.012
		var cam_pos := xr_camera.global_position if (is_instance_valid(xr_camera) and xr_camera.is_inside_tree()) else points[0]
		for i in points.size():
			var p := points[i]
			var tangent := (points[mini(i + 1, points.size() - 1)] - points[maxi(i - 1, 0)])
			if tangent.length_squared() < 0.0001:
				tangent = Vector3.FORWARD
			var to_cam := (cam_pos - p).normalized()
			var side := tangent.normalized().cross(to_cam)
			if side.length_squared() < 0.0001:
				side = Vector3.RIGHT
			else:
				side = side.normalized()
			_teleport_arc_imm.surface_add_vertex(p - side * width)
			_teleport_arc_imm.surface_add_vertex(p + side * width)
		_teleport_arc_imm.surface_end()
		_teleport_arc_mesh.visible = true
	if is_instance_valid(_teleport_ring):
		_teleport_ring.visible = points.size() >= 2
		var up_n := normal.normalized() if normal.length_squared() > 0.01 else Vector3.UP
		var ref_fwd := Vector3.FORWARD if absf(up_n.dot(Vector3.FORWARD)) < 0.95 else Vector3.RIGHT
		var rx := up_n.cross(ref_fwd).normalized()
		var rz := rx.cross(up_n).normalized()
		_teleport_ring.global_transform = Transform3D(Basis(rx, up_n, rz), target_pos + up_n * 0.03)
		var s := (1.0 + 0.06 * sin(_teleport_pulse_t * 6.5)) if valid else 0.72
		_teleport_ring.scale = Vector3(s, 1.0, s)


func _tick_vr_teleport(delta: float, space_phys: PhysicsDirectSpaceState3D, excl_rids: Array[RID]) -> void:
	_teleport_cd = maxf(0.0, _teleport_cd - delta)
	var mode := GameConfig.vr_locomotion_mode
	if (mode != "teleport" and mode != "hybrid") or not is_instance_valid(bound_character) or bound_character.is_dead:
		if _teleport_aiming:
			_hide_teleport_visuals()
		return
	var use_move_stick := (mode == "teleport")
	var aim_ctrl := get_move_controller() if use_move_stick else get_turn_controller()
	var aim_hand_name := get_move_hand_name() if use_move_stick else get_turn_hand_name()
	if not is_instance_valid(aim_ctrl) or not aim_ctrl.is_inside_tree():
		if _teleport_aiming:
			_hide_teleport_visuals()
		return
	var stick := aim_ctrl.get_vector2("primary")
	# In hybrid mode (turn stick), require clear forward push without strong left/right turn intent.
	var want_aim := stick.y >= TELEPORT_AIM_THRESH and (use_move_stick or absf(stick.x) < 0.45)
	var released := _teleport_aiming and stick.y < TELEPORT_RELEASE_THRESH
	if want_aim and _teleport_cd <= 0.0:
		_teleport_aiming = true
		var origin := aim_ctrl.global_position
		var fwd := (-aim_ctrl.global_basis.z).normalized()
		var arc := compute_teleport_arc(origin, fwd, space_phys, excl_rids, TELEPORT_MAX_RANGE)
		_teleport_valid = bool(arc["valid"])
		_teleport_target = arc["target_pos"] as Vector3
		_teleport_normal = arc["normal"] as Vector3
		if _teleport_valid != _teleport_prev_valid:
			_teleport_prev_valid = _teleport_valid
			XRManager.trigger_haptic(aim_hand_name, 0.18 if _teleport_valid else 0.08, 0.025, 160.0)
		_update_teleport_visuals(arc["points"] as PackedVector3Array, _teleport_valid, _teleport_target, _teleport_normal, delta)
	elif released:
		var did_valid := _teleport_valid
		var dest := _teleport_target
		_hide_teleport_visuals()
		if did_valid:
			execute_vr_teleport(dest)
	elif not want_aim and _teleport_aiming:
		_hide_teleport_visuals()


func _on_recenter_requested() -> void:
	_has_prev_cam_xz = false
	if is_instance_valid(xr_origin):
		xr_origin.position.x = 0.0
		xr_origin.position.z = 0.0
	_reset_rig_physics_interpolation()


func _reset_rig_physics_interpolation() -> void:
	reset_physics_interpolation()
	if is_instance_valid(xr_origin):
		xr_origin.reset_physics_interpolation()
	if bound_character != null and is_instance_valid(bound_character):
		bound_character.reset_physics_interpolation()
	if arm_ik_vis != null and is_instance_valid(arm_ik_vis):
		arm_ik_vis.reset_physics_interpolation()


func get_two_hand_snap_blend() -> float:
	return _two_hand_snap_blend


static func blend_two_hand_pommel_transform(free_xf: Transform3D, pommel_xf: Transform3D, blend_t: float) -> Transform3D:
	var t := clampf(blend_t, 0.0, 1.0)
	var ease_w := t * t * (3.0 - 2.0 * t)
	var q_free := free_xf.basis.orthonormalized().get_rotation_quaternion()
	var q_pommel := pommel_xf.basis.orthonormalized().get_rotation_quaternion()
	return Transform3D(Basis(q_free.slerp(q_pommel, ease_w).normalized()), free_xf.origin.lerp(pommel_xf.origin, ease_w))


static func quantize_analog_byte(val: float) -> int:
	return clampi(int(round(clampf(val, 0.0, 1.0) * 255.0)), 0, 255)


func get_dominant_hand_name() -> String:
	return "left" if GameConfig.is_left_handed() else "right"


func get_off_hand_name() -> String:
	return "right" if get_dominant_hand_name() == "left" else "left"


func get_move_hand_name() -> String:
	return "right" if GameConfig.vr_swap_sticks else "left"


func get_turn_hand_name() -> String:
	return "left" if GameConfig.vr_swap_sticks else "right"


func get_move_controller() -> XRController3D:
	_build_rig()
	return right_ctrl if GameConfig.vr_swap_sticks else left_ctrl


func get_turn_controller() -> XRController3D:
	_build_rig()
	return left_ctrl if GameConfig.vr_swap_sticks else right_ctrl


func get_wrist_hud_hand_visual() -> VRHandVisual:
	return get_off_hand_visual()


func get_dominant_controller() -> XRController3D:
	_build_rig()
	return left_ctrl if get_dominant_hand_name() == "left" else right_ctrl


func get_off_controller() -> XRController3D:
	_build_rig()
	return right_ctrl if get_dominant_hand_name() == "left" else left_ctrl


func get_dominant_grip_controller() -> XRController3D:
	_build_rig()
	return left_grip_ctrl if get_dominant_hand_name() == "left" else right_grip_ctrl


func get_off_grip_controller() -> XRController3D:
	_build_rig()
	return right_grip_ctrl if get_dominant_hand_name() == "left" else left_grip_ctrl


func get_dominant_hand_visual() -> VRHandVisual:
	_build_rig()
	return left_hand_vis if get_dominant_hand_name() == "left" else right_hand_vis


func get_off_hand_visual() -> VRHandVisual:
	_build_rig()
	return right_hand_vis if get_dominant_hand_name() == "left" else left_hand_vis


func get_right_weapon_mount() -> Node3D:
	_build_rig()
	return left_weapon_mount if get_dominant_hand_name() == "left" else right_weapon_mount


func get_left_controller() -> XRController3D:
	_build_rig()
	return left_ctrl


func get_right_controller() -> XRController3D:
	_build_rig()
	return right_ctrl


func get_arm_ik_visual() -> VRArmIKVisual:
	_build_rig()
	return arm_ik_vis


func get_dom_physical_grab_handler() -> VRPhysicalGrabHandler:
	return dom_physical_grab_handler


func get_hit_rim_alpha() -> float:
	return _hit_rim_alpha


func get_wrist_hud_visibility() -> float:
	return _wrist_hud_vis_smooth


func is_vr_jump_held() -> bool:
	return GameConfig.is_vr_action_down("vr_jump", left_ctrl, right_ctrl, get_dominant_hand_name(), 0.55)


func is_two_handing() -> bool:
	if saber_handler != null and is_instance_valid(saber_handler) and saber_handler.is_two_handed:
		return true
	if is_instance_valid(bound_character) and bound_character is TrooperController:
		return (bound_character as TrooperController).is_vr_two_handed()
	return false


func is_off_hand_busy() -> bool:
	if physical_grab_handler != null and is_instance_valid(physical_grab_handler) and physical_grab_handler.is_holding():
		return true
	if blaster_vraf_handler != null and is_instance_valid(blaster_vraf_handler) and blaster_vraf_handler.is_holding_detonator():
		return true
	return false


func get_resolved_hand_transform(side: String) -> Transform3D:
	if _has_resolved_hands and GameConfig.vr_hand_collision_enabled and XRManager.is_vr_active():
		if side == "left" and left_hand_collider != null and is_instance_valid(left_hand_collider):
			return left_hand_collider.get_resolved_hand_transform("left")
		if side == "right" and right_hand_collider != null and is_instance_valid(right_hand_collider):
			return right_hand_collider.get_resolved_hand_transform("right")
	var ctrl: XRController3D = left_grip_ctrl if side == "left" else right_grip_ctrl
	if ctrl != null and is_instance_valid(ctrl) and ctrl.is_inside_tree():
		return ctrl.global_transform
	return Transform3D.IDENTITY


func get_resolved_dominant_hand_transform() -> Transform3D:
	return get_resolved_hand_transform(get_dominant_hand_name())


func get_resolved_off_hand_transform() -> Transform3D:
	return get_resolved_hand_transform(get_off_hand_name())


func get_resolved_dominant_hand_pos() -> Vector3:
	return get_resolved_dominant_hand_transform().origin


func get_resolved_off_hand_pos() -> Vector3:
	return get_resolved_off_hand_transform().origin


func bind_to_character(actor: CharacterBase) -> void:
	_build_rig()
	unbind()
	bound_character = actor
	if not is_instance_valid(actor):
		bound_character = null
		return
	if XRManager.is_vr_active() and is_instance_valid(xr_camera):
		xr_camera.make_current()
	_last_dom_hand = get_dominant_hand_name()
	var team_style := "jedi" if actor.team == "jedi" else "trooper"
	var robed := false
	var robe_tint := Color(0.42, 0.28, 0.16, 1.0)
	var skin_id := "standard_501st"
	if actor is JediController:
		var app: Variant = (actor as JediController).appearance
		if is_instance_valid(app):
			if app.has_method("is_wearing_outer_robe"):
				robed = bool(app.call("is_wearing_outer_robe"))
			if "robe_color" in app:
				robe_tint = app.get("robe_color")
			elif (actor as JediController).jedi_profile.has("robe_tint_index"):
				var ti := clampi(int((actor as JediController).jedi_profile["robe_tint_index"]), 0, GameConfig.ROBE_TINTS.size() - 1)
				robe_tint = GameConfig.ROBE_TINTS[ti]
	elif actor is TrooperController:
		skin_id = str((actor as TrooperController).trooper_skin_id)
	left_hand_vis.configure("left", team_style, robed)
	right_hand_vis.configure("right", team_style, robed)
	left_hand_vis.apply_appearance_tint(robe_tint, skin_id)
	right_hand_vis.apply_appearance_tint(robe_tint, skin_id)
	if actor is TrooperController:
		var tc_tint := actor as TrooperController
		CloneAppearance.tint_fpv_gauntlets(left_hand_vis, tc_tint.clone_profile)
		CloneAppearance.tint_fpv_gauntlets(right_hand_vis, tc_tint.clone_profile)
	if arm_ik_vis != null and is_instance_valid(arm_ik_vis):
		var cprof := (actor as TrooperController).clone_profile if actor is TrooperController else {}
		arm_ik_vis.configure(team_style, robed, robe_tint, cprof)
		arm_ik_vis.reset_ik_state()
		arm_ik_vis.visible = true
	_yaw_offset = actor.global_rotation.y if actor.is_inside_tree() else actor.rotation.y
	_has_prev_cam_xz = false
	_dom_trigger_prev = false
	_dodge_pending = false
	_dodge_pending_timer = 0.0
	_left_col_local_offset = Vector3.ZERO
	_right_col_local_offset = Vector3.ZERO
	_two_hand_snap_blend = 0.0
	_has_two_hand_pommel_xf = false
	_is_smooth_turning = false
	_hit_rim_alpha = 0.0
	_wrist_hud_vis_smooth = 1.0
	if xr_origin != null:
		xr_origin.position.x = 0.0
		xr_origin.position.z = 0.0
	if actor.is_inside_tree():
		_prev_char_pos = actor.global_position
		_cur_char_pos = actor.global_position
		_has_char_pos = true
	else:
		_has_char_pos = false
	_sync_origin_transform(0.0, true)
	_reset_rig_physics_interpolation()

	var dom_name: String = get_dominant_hand_name()
	var off_name: String = get_off_hand_name()
	var dom_grip: XRController3D = get_dominant_grip_controller()
	var off_grip: XRController3D = get_off_grip_controller()
	var dom_aim: XRController3D = get_dominant_controller()
	var off_aim: XRController3D = get_off_controller()
	var dom_vis: VRHandVisual = get_dominant_hand_visual()
	var off_vis: VRHandVisual = get_off_hand_visual()
	var dom_mount: Node3D = get_right_weapon_mount()
	var dom_col: VRPhysicalHandCollider = left_hand_collider if dom_name == "left" else right_hand_collider
	var off_col: VRPhysicalHandCollider = right_hand_collider if dom_name == "left" else left_hand_collider

	# Dedicated Off-Hand Gauntlet Diegetic HUD (left glove for right-handed, right glove for left-handed!)
	if off_vis != null and off_vis.has_method("set_wrist_hud_enabled"):
		off_vis.set_wrist_hud_enabled(true)
	if dom_vis != null and dom_vis.has_method("set_wrist_hud_enabled"):
		dom_vis.set_wrist_hud_enabled(false)

	if actor.has_signal("damage_taken_from") and not actor.damage_taken_from.is_connected(_on_bound_character_damaged):
		actor.damage_taken_from.connect(_on_bound_character_damaged)

	physical_grab_handler = VRPhysicalGrabHandler.new()
	physical_grab_handler.name = "VRPhysicalGrabHandler"
	add_child(physical_grab_handler)
	physical_grab_handler.setup(actor, off_grip, xr_origin, off_vis, off_name, dom_name)

	if actor is JediController:
		var jc := actor as JediController
		jc.set_vr_rig(self)
		saber_handler = VRLightsaberHandler.new()
		saber_handler.name = "VRLightsaberHandler"
		add_child(saber_handler)
		saber_handler.setup(jc, dom_grip, off_grip, dom_mount, xr_origin, dom_name, off_vis, xr_camera)
		saber_handler.physical_grab_handler = physical_grab_handler
		saber_handler.set_hand_colliders(dom_col, off_col)
		physical_grab_handler.saber_handler = saber_handler
		# Secondary dominant-hand physical grab handler activates automatically when saber is holstered!
		dom_physical_grab_handler = VRPhysicalGrabHandler.new()
		dom_physical_grab_handler.name = "VRDomPhysicalGrabHandler"
		add_child(dom_physical_grab_handler)
		dom_physical_grab_handler.setup(actor, dom_grip, xr_origin, dom_vis, dom_name, dom_name)
		dom_physical_grab_handler.saber_handler = saber_handler
		saber_handler.dom_physical_grab_handler = dom_physical_grab_handler
		tk_handler = VRTelekinesisHandler.new()
		tk_handler.name = "VRTelekinesisHandler"
		tk_handler.saber_handler = saber_handler
		tk_handler.physical_grab_handler = physical_grab_handler
		add_child(tk_handler)
		tk_handler.setup(jc, off_aim, xr_camera, xr_origin, off_grip, off_name, off_vis, dom_aim)
	elif actor is TrooperController:
		var tc := actor as TrooperController
		tc.set_vr_rig(self)
		wall_cover_handler = VRWallCoverHandler.new()
		wall_cover_handler.name = "VRWallCoverHandler"
		add_child(wall_cover_handler)
		wall_cover_handler.setup(tc, off_grip, xr_camera, xr_origin, off_name, off_vis, get_move_controller())
		wall_cover_handler.physical_grab_handler = physical_grab_handler
		physical_grab_handler.wall_cover_handler = wall_cover_handler
		blaster_vraf_handler = VRBlasterVRAFHandler.new()
		blaster_vraf_handler.name = "VRBlasterVRAFHandler"
		add_child(blaster_vraf_handler)
		blaster_vraf_handler.setup(tc, dom_grip, off_grip, off_aim, xr_camera, xr_origin, dom_name, off_vis)
		physical_grab_handler.blaster_vraf_handler = blaster_vraf_handler

	_has_resolved_hands = false
	if left_hand_collider != null and left_grip_ctrl != null and left_grip_ctrl.is_inside_tree():
		left_hand_collider.reset_to(left_grip_ctrl.global_transform)
	if right_hand_collider != null and right_grip_ctrl != null and right_grip_ctrl.is_inside_tree():
		right_hand_collider.reset_to(right_grip_ctrl.global_transform)


func unbind() -> void:
	if left_hand_vis != null and is_instance_valid(left_hand_vis):
		left_hand_vis.transform = Transform3D.IDENTITY
		left_hand_vis.set_force_pose("none")
	if right_hand_vis != null and is_instance_valid(right_hand_vis):
		right_hand_vis.transform = Transform3D.IDENTITY
		right_hand_vis.set_force_pose("none")
	if arm_ik_vis != null and is_instance_valid(arm_ik_vis):
		arm_ik_vis.visible = false
	if saber_handler != null and is_instance_valid(saber_handler):
		saber_handler.teardown()
		saber_handler.queue_free()
	saber_handler = null
	if tk_handler != null and is_instance_valid(tk_handler):
		tk_handler.teardown()
		tk_handler.queue_free()
	tk_handler = null
	if wall_cover_handler != null and is_instance_valid(wall_cover_handler):
		wall_cover_handler.teardown()
		wall_cover_handler.queue_free()
	wall_cover_handler = null
	if blaster_vraf_handler != null and is_instance_valid(blaster_vraf_handler):
		blaster_vraf_handler.teardown()
		blaster_vraf_handler.queue_free()
	blaster_vraf_handler = null
	if physical_grab_handler != null and is_instance_valid(physical_grab_handler):
		physical_grab_handler.teardown()
		physical_grab_handler.queue_free()
	physical_grab_handler = null
	if dom_physical_grab_handler != null and is_instance_valid(dom_physical_grab_handler):
		dom_physical_grab_handler.teardown()
		dom_physical_grab_handler.queue_free()
	dom_physical_grab_handler = null
	if right_weapon_mount != null and is_instance_valid(right_weapon_mount):
		right_weapon_mount.transform = Transform3D.IDENTITY
	if left_weapon_mount != null and is_instance_valid(left_weapon_mount):
		left_weapon_mount.transform = Transform3D.IDENTITY
	_has_resolved_hands = false
	_left_col_local_offset = Vector3.ZERO
	_right_col_local_offset = Vector3.ZERO
	_two_hand_snap_blend = 0.0
	_has_two_hand_pommel_xf = false
	_dodge_pending = false
	_dodge_pending_timer = 0.0
	_hit_rim_alpha = 0.0
	_is_smooth_turning = false
	_reset_rig_physics_interpolation()
	if bound_character != null and is_instance_valid(bound_character):
		if bound_character.has_signal("damage_taken_from") and bound_character.damage_taken_from.is_connected(_on_bound_character_damaged):
			bound_character.damage_taken_from.disconnect(_on_bound_character_damaged)
		if bound_character.has_method("set_vr_rig"):
			bound_character.call("set_vr_rig", null)
	bound_character = null
	_has_char_pos = false
	_hide_teleport_visuals()


func _on_bound_character_damaged(source_pos: Vector3, amount: float) -> void:
	if bound_character == null or not is_instance_valid(bound_character) or amount <= 0.5:
		return
	var sev: float = clampf(amount / 42.0, 0.22, 1.0)
	_hit_rim_alpha = clampf(maxf(_hit_rim_alpha, 0.30 + sev * 0.48), 0.0, 0.85)
	var right_dot: float = 0.0
	if is_instance_valid(xr_camera) and xr_camera.is_inside_tree():
		var local_src: Vector3 = xr_camera.global_transform.affine_inverse() * source_pos
		var planar := Vector2(local_src.x, -local_src.z)
		if planar.length_squared() > 0.0001:
			_hit_rim_dir_view = planar.normalized()
			right_dot = _hit_rim_dir_view.x
	var left_amp: float = clampf((0.28 + sev * 0.58) * clampf(0.58 - right_dot * 0.42, 0.18, 1.0), 0.12, 0.92)
	var right_amp: float = clampf((0.28 + sev * 0.58) * clampf(0.58 + right_dot * 0.42, 0.18, 1.0), 0.12, 0.92)
	var dur: float = lerpf(0.055, 0.12, sev)
	XRManager.trigger_haptic("left", left_amp, dur, 74.0)
	XRManager.trigger_haptic("right", right_amp, dur, 74.0)


func get_move_input_world() -> Vector3:
	if GameConfig.vr_locomotion_mode == "teleport":
		return Vector3.ZERO
	var move_ctrl := get_move_controller()
	if not is_instance_valid(move_ctrl):
		return Vector3.ZERO
	var stick: Vector2 = move_ctrl.get_vector2("primary")
	if stick.length_squared() < 0.01:
		return Vector3.ZERO
	var use_hand_orient: bool = ("vr_move_orientation" in GameConfig) and str(GameConfig.get("vr_move_orientation")) == "off_controller"
	var orient_node: Node3D = get_off_controller() if use_hand_orient else xr_camera
	if not is_instance_valid(orient_node) or not orient_node.is_inside_tree():
		orient_node = xr_camera
	var fwd: Vector3 = -orient_node.global_basis.z if (is_instance_valid(orient_node) and orient_node.is_inside_tree()) else Vector3.FORWARD
	fwd.y = 0.0
	fwd = fwd.normalized() if fwd.length_squared() > 0.0001 else Vector3.FORWARD
	var right: Vector3 = fwd.cross(Vector3.UP).normalized()
	return (right * stick.x + fwd * stick.y).limit_length(1.0)


func is_right_trigger_pressed() -> bool:
	return GameConfig.is_vr_action_down("vr_blaster_fire", left_ctrl, right_ctrl, get_dominant_hand_name(), 0.55)


func _on_left_ctrl_btn(btn_name: String) -> void:
	_handle_ctrl_btn("left", btn_name)


func _on_right_ctrl_btn(btn_name: String) -> void:
	_handle_ctrl_btn("right", btn_name)


func _handle_ctrl_btn(side: String, btn_name: String) -> void:
	var dom := get_dominant_hand_name()
	if btn_name == "menu_button" or GameConfig.matches_vr_button("vr_pause_menu", side, btn_name, dom):
		var pm := get_tree().get_first_node_in_group("pause_menu")
		if is_instance_valid(pm) and pm.has_method("toggle_pause"):
			pm.call("toggle_pause")
		return
	if _input_blocked() or not is_instance_valid(bound_character) or bound_character.is_dead:
		return
	if GameConfig.matches_vr_button("vr_sprint_toggle", side, btn_name, dom):
		bound_character.is_sprinting = not bound_character.is_sprinting
		return
	if GameConfig.matches_vr_button("vr_crouch_toggle", side, btn_name, dom) and bound_character is TrooperController:
		(bound_character as TrooperController).vr_toggle_crouch()
		return
	if bound_character is TrooperController:
		var tc_b := bound_character as TrooperController
		if GameConfig.matches_vr_button("vr_blaster_swap", side, btn_name, dom):
			tc_b.toggle_weapon()
			XRManager.trigger_haptic(dom, 0.35, 0.06, 175.0)
			return
		if GameConfig.matches_vr_button("vr_flashlight", side, btn_name, dom):
			tc_b.toggle_flashlight()
			return
		var is_jump_btn: bool = GameConfig.matches_vr_button("vr_jump", side, btn_name, dom)
		# Prioritize explicit cover-mantle ahead of vr_blaster_cool so Troopers can ALWAYS vault out of cover!
		if is_jump_btn and wall_cover_handler != null and is_instance_valid(wall_cover_handler) and wall_cover_handler.is_anchored():
			var a_pos: Vector3 = wall_cover_handler.get_anchor_position()
			var a_nrm: Vector3 = wall_cover_handler._anchor_normal
			var cov_h: float = wall_cover_handler._anchor_cover_height
			if cov_h >= VRWallCoverHandler.MANTLE_MIN_HEIGHT and cov_h <= VRWallCoverHandler.MANTLE_MAX_HEIGHT and wall_cover_handler._validate_vault_clearance(a_pos, a_nrm, cov_h):
				wall_cover_handler.release_anchor()
				tc_b.trigger_vr_mantle_vault(a_pos, a_nrm)
				AudioManager.play_3d("vault_climb", a_pos, -4.5)
				XRManager.trigger_haptic(get_off_hand_name(), 0.52, 0.075, 85.0)
				return
		if GameConfig.matches_vr_button("vr_blaster_cool", side, btn_name, dom):
			var hst_btn: Dictionary = tc_b.get_weapon_heat_state()
			var is_ov_now: bool = hst_btn.get("overheated", false) == true
			var is_cool_failed: bool = hst_btn.get("cool_failed", false) == true
			# Only allow by_button (or jump-shared) cooling when genuinely overheated (never at heat >= 0.15!)
			var restrict_to_ov: bool = (btn_name == "by_button") or is_jump_btn
			var can_cool: bool = (is_ov_now and not is_cool_failed) if restrict_to_ov else (is_ov_now or float(hst_btn.get("heat", 0.0)) >= 0.15)
			if can_cool:
				var cool_res: String = str(tc_b.call("try_cooling_flush"))
				if blaster_vraf_handler != null and is_instance_valid(blaster_vraf_handler) and cool_res != "none":
					blaster_vraf_handler._trigger_cool_haptics(cool_res, false)
				elif cool_res == "gold":
					XRManager.trigger_haptic(dom, 0.72, 0.055, 155.0)
				elif cool_res == "blue":
					XRManager.trigger_haptic(dom, 0.54, 0.048, 140.0)
				elif cool_res == "fail":
					XRManager.trigger_haptic(dom, 0.66, 0.11, 72.0)
				if cool_res != "none":
					return
		if is_jump_btn:
			tc_b.vr_trigger_hop()
			return
	elif bound_character is JediController:
		if GameConfig.matches_vr_button("vr_jump", side, btn_name, dom):
			(bound_character as JediController).vr_trigger_jump()
			return


func _input_blocked() -> bool:
	return GameConfig.get("gameplay_input_blocked") == true if "gameplay_input_blocked" in GameConfig else false


func _process(delta: float) -> void:
	if bound_character == null or not is_instance_valid(bound_character):
		return
	if get_dominant_hand_name() != _last_dom_hand:
		bind_to_character(bound_character)
		return
	if wall_cover_handler != null and is_instance_valid(wall_cover_handler):
		wall_cover_handler._loco_ctrl = get_move_controller()
	var safe_dt: float = clampf(delta, 0.0, 0.05)
	if _blink_timer > 0.0:
		_blink_timer = maxf(0.0, _blink_timer - safe_dt)
	if _hit_rim_alpha > 0.0:
		_hit_rim_alpha = maxf(0.0, _hit_rim_alpha - safe_dt * 1.9)
	# Frame-rate smooth turning (delta-clamped, zero physics-tick judder!) — suppressed during Hybrid teleport aim.
	_is_smooth_turning = false
	if not get_tree().paused and not _input_blocked() and not _teleport_aiming and GameConfig.vr_turn_mode == "smooth":
		var turn_ctrl := get_turn_controller()
		if is_instance_valid(turn_ctrl) and turn_ctrl.is_inside_tree():
			var turn_vec: Vector2 = turn_ctrl.get_vector2("primary")
			var ax: float = absf(turn_vec.x)
			if ax > 0.15:
				var curved: float = signf(turn_vec.x) * pow(clampf((ax - 0.15) / 0.85, 0.0, 1.0), 1.25)
				var yaw_delta: float = -deg_to_rad(SMOOTH_TURN_SPEED_DEG) * curved * safe_dt
				_pivot_yaw_around_camera(yaw_delta)
				_is_smooth_turning = true
	var blink_v: float = clampf(_blink_timer / SNAP_BLINK_SEC, 0.0, 1.0)
	_sync_origin_transform(safe_dt, false)
	_update_vignette_visibility(blink_v)
	_update_hands_and_hud(safe_dt)


func _update_vignette_visibility(blink_v: float) -> void:
	var vig_amt: float = maxf(XRManager.get_vignette_amount(), _wall_fade)
	var total: float = vig_amt + blink_v + _wall_fade + _hit_rim_alpha
	if _vignette_mat != null:
		_vignette_mat.set_shader_parameter("amount", vig_amt)
		_vignette_mat.set_shader_parameter("blink", maxf(blink_v, _wall_fade * 0.85))
		_vignette_mat.set_shader_parameter("hit_dir_view", _hit_rim_dir_view)
		_vignette_mat.set_shader_parameter("hit_alpha", _hit_rim_alpha)
	if is_instance_valid(_vignette_mesh):
		_vignette_mesh.visible = total > 0.001


func _physics_process(delta: float) -> void:
	if bound_character == null or not is_instance_valid(bound_character):
		return
	if bound_character.is_inside_tree():
		var bp := bound_character.global_position
		var jumped := _has_char_pos and bp.distance_squared_to(_cur_char_pos) > 4.0
		if not _has_char_pos or jumped:
			_prev_char_pos = bp
			_cur_char_pos = bp
			_has_char_pos = true
			if jumped:
				_reset_rig_physics_interpolation()
		else:
			_prev_char_pos = _cur_char_pos
			_cur_char_pos = bp

	if get_tree().paused or _input_blocked():
		_dom_trigger_prev = false
		_dodge_pending = false
		_dodge_pending_timer = 0.0
		_hide_teleport_visuals()
		return

	# Dominant trigger (or rebound VR Dodge input) on Jedi -> Force Dash / Dodge.
	# Cleanly gated with a brief ~42 ms simultaneous-squeeze window & off-hand trigger < 0.15 check
	# so Dual-Hand Force Repulse, Saber Throw (dom grip), and holstered Dom Grab NEVER misfire Dodge!
	var dom_name_now: String = get_dominant_hand_name()
	var trig_now: bool = GameConfig.is_vr_action_down("vr_jedi_dodge", left_ctrl, right_ctrl, dom_name_now, 0.55)
	var saber_throw_or_grip: bool = saber_handler != null and is_instance_valid(saber_handler) and saber_handler.is_dominant_grip_held()
	var off_push_val: float = GameConfig.get_vr_action_analog("vr_force_push", left_ctrl, right_ctrl, dom_name_now)
	var off_c_live: XRController3D = get_off_controller()
	var raw_off_trig: float = float(off_c_live.get_float("trigger")) if (off_c_live != null and is_instance_valid(off_c_live) and off_c_live.has_method("get_float")) else 0.0
	var off_force_trig: bool = maxf(off_push_val, raw_off_trig) >= 0.15
	var dom_phys_holding: bool = dom_physical_grab_handler != null and is_instance_valid(dom_physical_grab_handler) and dom_physical_grab_handler.is_holding()
	var dodge_gated: bool = saber_throw_or_grip or off_force_trig or dom_phys_holding
	if trig_now and not _dom_trigger_prev and not dodge_gated and bound_character is JediController and not bound_character.is_dead:
		_dodge_pending = true
		_dodge_pending_timer = DODGE_REPULSE_GRACE_SEC
	if _dodge_pending:
		if dodge_gated or not (bound_character is JediController) or bound_character.is_dead:
			_dodge_pending = false
			_dodge_pending_timer = 0.0
		else:
			_dodge_pending_timer -= delta
			if _dodge_pending_timer <= 0.0 or not trig_now:
				_dodge_pending = false
				_dodge_pending_timer = 0.0
				(bound_character as JediController).vr_trigger_dodge(get_move_input_world())
	_dom_trigger_prev = trig_now

	# Step swept physical VR hand collision (with shoulder clearance anti-tunneling!)
	var world_phys := get_world_3d()
	var space_phys := world_phys.direct_space_state if world_phys != null else null
	var excl_rids: Array[RID] = [bound_character.get_rid()]
	if physical_grab_handler != null and is_instance_valid(physical_grab_handler):
		var held_rid := physical_grab_handler.get_held_prop_rid()
		if held_rid.is_valid():
			excl_rids.append(held_rid)
	if dom_physical_grab_handler != null and is_instance_valid(dom_physical_grab_handler):
		var dom_held_rid := dom_physical_grab_handler.get_held_prop_rid()
		if dom_held_rid.is_valid():
			excl_rids.append(dom_held_rid)
	var col_on: bool = GameConfig.vr_hand_collision_enabled and XRManager.is_vr_active()
	var sh_left: Vector3 = _estimate_shoulder_world_pos("left")
	var sh_right: Vector3 = _estimate_shoulder_world_pos("right")
	if is_instance_valid(left_hand_collider) and is_instance_valid(left_grip_ctrl) and left_grip_ctrl.is_inside_tree():
		_resolved_left_hand_xf = left_hand_collider.step_hand(left_grip_ctrl.global_transform, space_phys, excl_rids, delta, col_on, sh_left)
		_has_resolved_hands = true
	if is_instance_valid(right_hand_collider) and is_instance_valid(right_grip_ctrl) and right_grip_ctrl.is_inside_tree():
		_resolved_right_hand_xf = right_hand_collider.step_hand(right_grip_ctrl.global_transform, space_phys, excl_rids, delta, col_on, sh_right)
		_has_resolved_hands = true
	var off_res_pos: Vector3 = _resolved_right_hand_xf.origin if dom_name_now == "left" else _resolved_left_hand_xf.origin
	var dom_res_pos: Vector3 = _resolved_left_hand_xf.origin if dom_name_now == "left" else _resolved_right_hand_xf.origin
	if physical_grab_handler != null and is_instance_valid(physical_grab_handler):
		if _has_resolved_hands:
			physical_grab_handler.set_resolved_hand_pos(off_res_pos)
		physical_grab_handler.step_grab(delta, left_ctrl, right_ctrl)
	if dom_physical_grab_handler != null and is_instance_valid(dom_physical_grab_handler):
		if _has_resolved_hands:
			dom_physical_grab_handler.set_resolved_hand_pos(dom_res_pos)
		dom_physical_grab_handler.step_grab(delta, left_ctrl, right_ctrl)
	if wall_cover_handler != null and is_instance_valid(wall_cover_handler) and _has_resolved_hands:
		wall_cover_handler.set_resolved_hand_pos(off_res_pos)
	if blaster_vraf_handler != null and is_instance_valid(blaster_vraf_handler) and _has_resolved_hands:
		blaster_vraf_handler.set_resolved_off_hand_pos(off_res_pos)

	_tick_vr_teleport(delta, space_phys, excl_rids)

	_snap_cd = maxf(0.0, _snap_cd - delta)
	var snap_turn_ctrl := get_turn_controller()
	var turn_vec: Vector2 = snap_turn_ctrl.get_vector2("primary") if is_instance_valid(snap_turn_ctrl) else Vector2.ZERO
	var turning: bool = _is_smooth_turning
	if GameConfig.vr_turn_mode != "smooth" and not _teleport_aiming:
		if absf(turn_vec.x) < SNAP_REARM_THRESH:
			_snap_armed = true
		elif _snap_armed and absf(turn_vec.x) > 0.70 and _snap_cd <= 0.0:
			var snap_delta: float = -deg_to_rad(GameConfig.vr_snap_angle_deg) * signf(turn_vec.x)
			_pivot_yaw_around_camera(snap_delta)
			_reset_rig_physics_interpolation()
			_snap_cd = SNAP_COOLDOWN
			_snap_armed = false
			_blink_timer = SNAP_BLINK_SEC
			turning = true

	# Room-scale follow with wall-slide remainder + stair step-up check.
	if is_instance_valid(xr_camera) and is_instance_valid(xr_origin) and not bound_character.is_dead:
		var cam_loc := xr_camera.position
		var cam_xz := Vector2(cam_loc.x, cam_loc.z)
		if _has_prev_cam_xz:
			var d_loc := cam_xz - _prev_cam_local_xz
			if d_loc.length_squared() > 0.00001 and d_loc.length() < 0.8:
				var world_d := xr_origin.global_basis * Vector3(d_loc.x, 0.0, d_loc.y)
				world_d.y = 0.0
				var before_pos := bound_character.global_position
				var col := bound_character.move_and_collide(world_d)
				if col != null:
					var rem := col.get_remainder()
					rem.y = 0.0
					if rem.length_squared() > 0.00001:
						var slide := rem.slide(col.get_normal())
						slide.y = 0.0
						if slide.length_squared() > 0.00001:
							var col2 := bound_character.move_and_collide(slide)
							if col2 != null and absf(col2.get_normal().y) < 0.35:
								_try_stair_step_up(rem)
				var actual_world := bound_character.global_position - before_pos
				actual_world.y = 0.0
				var actual_local := xr_origin.global_basis.inverse() * actual_world
				xr_origin.position -= Vector3(actual_local.x, 0.0, actual_local.z)
				cam_xz = Vector2(xr_camera.position.x, xr_camera.position.z)
		_prev_cam_local_xz = cam_xz
		_has_prev_cam_xz = true

	# Head-in-wall sphere check (with gentle push-out) & Trooper ragdoll comfort fade
	var want_wall: float = 0.0
	if is_instance_valid(xr_camera) and xr_camera.is_inside_tree() and _head_query != null:
		var world := get_world_3d()
		if world != null and world.direct_space_state != null:
			_head_query.transform = Transform3D(Basis.IDENTITY, xr_camera.global_position)
			_head_query.exclude = [bound_character.get_rid()]
			var head_rest: Dictionary = world.direct_space_state.get_rest_info(_head_query)
			if not head_rest.is_empty():
				want_wall = 0.92
				var hn: Vector3 = head_rest.get("normal", Vector3.ZERO)
				hn.y = 0.0
				if hn.length_squared() > 0.001 and not bound_character.is_dead:
					bound_character.move_and_collide(hn.normalized() * minf(0.06, 2.2 * delta))
	if bound_character is TrooperController and bound_character.is_ragdoll_active():
		want_wall = maxf(want_wall, 0.72)
	_wall_fade = lerpf(_wall_fade, want_wall, 1.0 - exp(-18.0 * delta))

	# Dynamic comfort vignette driven by locomotion, turning, AND high-G launches (Force Jump, Wall-Run,
	# Force Dash/Strike, Force Slam, Trooper Roll/Slide, or involuntary Force Grab/Throw)!
	var moving: bool = get_move_input_world().length() > 0.25
	var vig_mul: float = GameConfig.get_vr_vignette_multiplier()
	var base_vig: float = (0.42 if turning else 0.22) if (moving or turning) else 0.0
	var vel_now: Vector3 = bound_character.velocity
	var h_spd: float = Vector2(vel_now.x, vel_now.z).length()
	var v_spd: float = absf(vel_now.y)
	var high_g_vig: float = 0.0
	if h_spd > 8.2:
		high_g_vig = maxf(high_g_vig, clampf((h_spd - 8.2) / 9.5, 0.0, 1.0) * 0.56)
	if v_spd > 6.0:
		high_g_vig = maxf(high_g_vig, clampf((v_spd - 6.0) / 10.0, 0.0, 1.0) * 0.52)
	if bound_character.is_force_grabbed or bound_character.is_force_held or bound_character.is_thrown():
		high_g_vig = maxf(high_g_vig, 0.68)
	elif bound_character is JediController:
		var j_state: int = int((bound_character as JediController).state)
		# DODGE (6), FORCE_SLAM (7), WALL_RUN (10), DASH_STRIKE (12)
		if j_state == JediController.JediState.DODGE or j_state == JediController.JediState.FORCE_SLAM or j_state == 10 or j_state == 12:
			high_g_vig = maxf(high_g_vig, 0.48)
	elif bound_character is TrooperController:
		var tc_v := bound_character as TrooperController
		if tc_v.is_rolling or ("_is_sliding" in tc_v and bool(tc_v.get("_is_sliding"))):
			high_g_vig = maxf(high_g_vig, 0.46)
	base_vig = maxf(base_vig, high_g_vig)
	var want_vig: float = clampf(base_vig * vig_mul, 0.0, 0.92)
	var cur_vig: float = lerpf(XRManager.get_vignette_amount(), want_vig, 1.0 - exp(-10.0 * delta))
	XRManager.set_vignette_amount(cur_vig)


func _estimate_shoulder_world_pos(side: String) -> Vector3:
	if not is_instance_valid(xr_camera) or not xr_camera.is_inside_tree():
		return Vector3.INF
	var side_sign: float = -1.0 if side == "left" else 1.0
	var cam_fwd: Vector3 = -xr_camera.global_basis.z
	cam_fwd.y = 0.0
	cam_fwd = cam_fwd.normalized() if cam_fwd.length_squared() > 0.0001 else Vector3.FORWARD
	var cam_right: Vector3 = cam_fwd.cross(Vector3.UP).normalized()
	return xr_camera.global_position + Vector3(0.0, -0.22, 0.0) + cam_right * (0.195 * side_sign) - cam_fwd * 0.045


func _try_stair_step_up(horiz_motion: Vector3) -> void:
	if not is_instance_valid(bound_character) or horiz_motion.length_squared() < 0.00001:
		return
	var saved := bound_character.global_position
	var up_hit := bound_character.move_and_collide(Vector3.UP * STAIR_STEP_HEIGHT)
	if up_hit != null:
		bound_character.global_position = saved
		return
	bound_character.move_and_collide(horiz_motion)
	var down_hit := bound_character.move_and_collide(Vector3.DOWN * STAIR_STEP_HEIGHT)
	if down_hit == null or down_hit.get_normal().y < 0.6:
		bound_character.global_position = saved


func _pivot_yaw_around_camera(delta_yaw: float) -> void:
	var old_cam_xz: Vector3 = Vector3.ZERO
	if is_instance_valid(xr_camera) and xr_camera.is_inside_tree():
		old_cam_xz = xr_camera.global_position
		old_cam_xz.y = 0.0
	_yaw_offset += delta_yaw
	global_rotation = Vector3(0.0, _yaw_offset, 0.0)
	if is_instance_valid(xr_camera) and xr_camera.is_inside_tree() and is_instance_valid(xr_origin):
		var new_cam_xz: Vector3 = xr_camera.global_position
		new_cam_xz.y = 0.0
		var shift: Vector3 = old_cam_xz - new_cam_xz
		shift.y = 0.0
		xr_origin.global_position += shift
		# Keep the physics capsule coupled beneath the real HMD head if origin drift accumulates over turns.
		if bound_character != null and is_instance_valid(bound_character) and not bound_character.is_dead:
			var drift: Vector3 = xr_camera.global_position - bound_character.global_position
			drift.y = 0.0
			if drift.length() > 0.14:
				var before_p: Vector3 = bound_character.global_position
				bound_character.move_and_collide(drift.limit_length(0.25))
				var moved: Vector3 = bound_character.global_position - before_p
				moved.y = 0.0
				if moved.length_squared() > 0.00001:
					var moved_loc: Vector3 = xr_origin.global_basis.inverse() * moved
					xr_origin.position -= Vector3(moved_loc.x, 0.0, moved_loc.z)
					_prev_char_pos += moved
					_cur_char_pos += moved


func _sync_origin_transform(delta: float, snap: bool) -> void:
	if bound_character == null or not is_instance_valid(bound_character) or not bound_character.is_inside_tree():
		return
	var target_drop: float = 0.0
	var crouch_thresh: float = SEATED_REAL_CROUCH_HEIGHT_M if GameConfig.vr_seated_mode else REAL_CROUCH_HEIGHT_M
	var physically_crouched: bool = xr_camera != null and xr_camera.position.y < crouch_thresh
	if not physically_crouched:
		if wall_cover_handler != null and is_instance_valid(wall_cover_handler) and wall_cover_handler.is_anchored():
			target_drop = wall_cover_handler.get_dynamic_crouch_drop()
		elif bound_character is TrooperController and (bound_character as TrooperController).is_vr_wall_crouched():
			target_drop = CROUCH_EYE_DROP
		elif bound_character.is_crouching:
			target_drop = CROUCH_EYE_DROP
	_cur_eye_drop = target_drop if snap else lerpf(_cur_eye_drop, target_drop, 1.0 - exp(-14.0 * delta))
	var frac: float = Engine.get_physics_interpolation_fraction()
	var char_pos: Vector3 = _prev_char_pos.lerp(_cur_char_pos, frac) if _has_char_pos else bound_character.global_position
	var seated_boost: float = SEATED_EYE_BOOST_M if GameConfig.vr_seated_mode else 0.0
	global_position = char_pos + Vector3(0.0, GameConfig.vr_height_offset + seated_boost + _cur_eye_drop, 0.0)
	global_rotation = Vector3(0.0, _yaw_offset, 0.0)


func _update_hands_and_hud(delta: float = 0.016) -> void:
	if not is_instance_valid(bound_character) or not is_instance_valid(left_ctrl) or not is_instance_valid(right_ctrl):
		return
	var dom_name: String = get_dominant_hand_name()
	var lg: float = left_ctrl.get_float("grip")
	var lt: float = left_ctrl.get_float("trigger")
	var rg: float = right_ctrl.get_float("grip")
	var rt: float = right_ctrl.get_float("trigger")
	var is_jedi: bool = bound_character is JediController
	var dom_vis: VRHandVisual = get_dominant_hand_visual()
	var off_vis: VRHandVisual = get_off_hand_visual()
	var holding_saber: bool = is_jedi and (not is_instance_valid(saber_handler) or not saber_handler.is_holstered)
	var holding_det: bool = blaster_vraf_handler != null and is_instance_valid(blaster_vraf_handler) and blaster_vraf_handler.is_holding_detonator()
	var phys_holding: bool = physical_grab_handler != null and is_instance_valid(physical_grab_handler) and physical_grab_handler.is_holding()
	var dom_phys_holding: bool = dom_physical_grab_handler != null and is_instance_valid(dom_physical_grab_handler) and dom_physical_grab_handler.is_holding()
	var two_hand_saber: bool = saber_handler != null and is_instance_valid(saber_handler) and saber_handler.is_two_handed and is_instance_valid(saber_handler.saber)
	var two_hand_blaster: bool = bound_character is TrooperController and (bound_character as TrooperController).is_vr_two_handed()

	# Dominant hand pose: persistent tightly wrapped saber grip, blaster grip, or holstered Synapse physical grab!
	if is_instance_valid(dom_vis):
		if dom_phys_holding:
			dom_vis.set_fpv_pose_mode("none")
			dom_vis.set_force_pose("physical_grab")
		elif holding_saber:
			dom_vis.set_fpv_pose_mode("none")
			dom_vis.set_force_pose("saber_grip")
		elif not is_jedi:
			dom_vis.set_force_pose("none")
			dom_vis.set_fpv_pose_mode("pistol_grip")
		else:
			dom_vis.set_fpv_pose_mode("none")
			if not (dom_physical_grab_handler != null and is_instance_valid(dom_physical_grab_handler) and dom_physical_grab_handler.has_touch_target()):
				dom_vis.set_force_pose("none")

	# Off-hand pose priority: 2H Saber Pommel -> Direct Physical Grab -> Thermal Detonator -> Blaster Forend -> Telekinesis/Free
	if is_instance_valid(off_vis):
		if two_hand_saber:
			off_vis.set_fpv_pose_mode("none")
			off_vis.set_force_pose("saber_two_hand_off")
		elif phys_holding:
			off_vis.set_fpv_pose_mode("none")
			off_vis.set_force_pose("physical_grab")
		elif holding_det:
			off_vis.set_fpv_pose_mode("none")
			off_vis.set_force_pose("grenade_hold")
		elif two_hand_blaster:
			off_vis.set_force_pose("none")
			off_vis.set_fpv_pose_mode("forend_cradle")
		else:
			off_vis.set_fpv_pose_mode("none")

	if is_instance_valid(left_hand_vis):
		left_hand_vis.set_grip_pose(lg, lt, (dom_name == "left" and (holding_saber or not is_jedi)))
	if is_instance_valid(right_hand_vis):
		right_hand_vis.set_grip_pose(rg, rt, (dom_name == "right" and (holding_saber or not is_jedi)))

	# Apply IDENTICAL swept physical wall/prop collision offsets to BOTH hand_vis AND weapon_mount
	# (VRPlayerRig is sole writer!) so palm and hilt/blaster stay 100% rigidly coupled against walls!
	var col_active: bool = _has_resolved_hands and GameConfig.vr_hand_collision_enabled and XRManager.is_vr_active()
	var smooth_k: float = 1.0 - exp(-28.0 * maxf(delta, 0.004))
	if col_active:
		var l_blocked: bool = is_instance_valid(left_hand_collider) and (left_hand_collider.is_touching_surface or left_hand_collider.penetration_dist > 0.002)
		var r_blocked: bool = is_instance_valid(right_hand_collider) and (right_hand_collider.is_touching_surface or right_hand_collider.penetration_dist > 0.002)
		if l_blocked and is_instance_valid(left_grip_ctrl) and left_grip_ctrl.is_inside_tree():
			var left_res_xf: Transform3D = left_hand_collider.get_resolved_hand_transform("left")
			_left_col_local_offset = left_grip_ctrl.to_local(left_res_xf.origin)
		else:
			_left_col_local_offset = _left_col_local_offset.lerp(Vector3.ZERO, smooth_k)
			if _left_col_local_offset.length_squared() < 0.000001:
				_left_col_local_offset = Vector3.ZERO
		if is_instance_valid(left_hand_vis):
			left_hand_vis.transform = Transform3D(Basis.IDENTITY, _left_col_local_offset)
		if left_weapon_mount != null and is_instance_valid(left_weapon_mount):
			left_weapon_mount.position = _left_col_local_offset

		if r_blocked and is_instance_valid(right_grip_ctrl) and right_grip_ctrl.is_inside_tree():
			var right_res_xf: Transform3D = right_hand_collider.get_resolved_hand_transform("right")
			_right_col_local_offset = right_grip_ctrl.to_local(right_res_xf.origin)
		else:
			_right_col_local_offset = _right_col_local_offset.lerp(Vector3.ZERO, smooth_k)
			if _right_col_local_offset.length_squared() < 0.000001:
				_right_col_local_offset = Vector3.ZERO
		if is_instance_valid(right_hand_vis):
			right_hand_vis.transform = Transform3D(Basis.IDENTITY, _right_col_local_offset)
		if right_weapon_mount != null and is_instance_valid(right_weapon_mount):
			right_weapon_mount.position = _right_col_local_offset
	else:
		_left_col_local_offset = Vector3.ZERO
		_right_col_local_offset = Vector3.ZERO
		if is_instance_valid(left_hand_vis):
			left_hand_vis.transform = Transform3D.IDENTITY
		if is_instance_valid(right_hand_vis):
			right_hand_vis.transform = Transform3D.IDENTITY
		if left_weapon_mount != null and is_instance_valid(left_weapon_mount):
			left_weapon_mount.position = Vector3.ZERO
		if right_weapon_mount != null and is_instance_valid(right_weapon_mount):
			right_weapon_mount.position = Vector3.ZERO

	# Visual off-hand smooth blend onto 2-handed saber pommel over TWO_HAND_SNAP_BLEND_SEC (0.08 s),
	# DC-15S forend, or cover wall anchor.
	var safe_hand_dt: float = clampf(delta, 0.0, 0.05)
	var blend_step: float = safe_hand_dt / maxf(TWO_HAND_SNAP_BLEND_SEC, 0.005)
	if is_instance_valid(off_vis):
		var free_off_xf: Transform3D = off_vis.global_transform if off_vis.is_inside_tree() else off_vis.transform
		if holding_det:
			_two_hand_snap_blend = 0.0
			_has_two_hand_pommel_xf = false
			if not col_active:
				off_vis.transform = Transform3D.IDENTITY
		elif two_hand_saber:
			_two_hand_snap_blend = move_toward(_two_hand_snap_blend, 1.0, blend_step)
			var pommel_xf: Transform3D = saber_handler.get_two_hand_off_palm_transform()
			_two_hand_last_pommel_xf = pommel_xf
			_has_two_hand_pommel_xf = true
			if off_vis.is_inside_tree():
				off_vis.global_transform = blend_two_hand_pommel_transform(free_off_xf, pommel_xf, _two_hand_snap_blend)
			else:
				off_vis.transform = blend_two_hand_pommel_transform(free_off_xf, pommel_xf, _two_hand_snap_blend)
		elif two_hand_blaster:
			_two_hand_snap_blend = 0.0
			_has_two_hand_pommel_xf = false
			var forend_pos: Vector3 = (bound_character as TrooperController).get_dc15s_forend_world_pos()
			if col_active:
				var off_col_now: VRPhysicalHandCollider = right_hand_collider if dom_name == "left" else left_hand_collider
				var world_2h := get_world_3d()
				var dom_ref_p: Vector3 = get_resolved_hand_transform(dom_name).origin
				if world_2h != null and world_2h.direct_space_state != null and dom_ref_p.distance_squared_to(forend_pos) > 0.0004:
					var fq := PhysicsRayQueryParameters3D.create(dom_ref_p, forend_pos, 1, [bound_character.get_rid()])
					fq.collide_with_areas = false
					var fhit: Dictionary = world_2h.direct_space_state.intersect_ray(fq)
					if not fhit.is_empty():
						var hp: Vector3 = fhit["position"] as Vector3
						var hn: Vector3 = fhit.get("normal", Vector3.UP) as Vector3
						if hn.length_squared() > 0.0001:
							forend_pos = hp + hn.normalized() * VRPhysicalHandCollider.HAND_RADIUS
				if is_instance_valid(off_col_now) and (off_col_now.is_touching_surface or off_col_now.penetration_dist > 0.002):
					var off_safe: Vector3 = off_col_now.get_resolved_hand_transform(get_off_hand_name()).origin
					var wall_n: Vector3 = off_col_now.last_contact_normal
					if wall_n.length_squared() > 0.001:
						var wn: Vector3 = wall_n.normalized()
						var into_wall: float = (forend_pos - off_safe).dot(wn)
						if into_wall < 0.0:
							forend_pos -= wn * into_wall
			off_vis.global_position = forend_pos
		elif wall_cover_handler != null and is_instance_valid(wall_cover_handler) and wall_cover_handler.is_anchored():
			_two_hand_snap_blend = 0.0
			_has_two_hand_pommel_xf = false
			off_vis.global_transform = wall_cover_handler.get_anchor_world_transform()
		else:
			if _two_hand_snap_blend > 0.0:
				_two_hand_snap_blend = move_toward(_two_hand_snap_blend, 0.0, blend_step)
				if _two_hand_snap_blend > 0.001 and _has_two_hand_pommel_xf:
					if saber_handler != null and is_instance_valid(saber_handler) and is_instance_valid(saber_handler.saber):
						_two_hand_last_pommel_xf = saber_handler.get_two_hand_off_palm_transform()
					if off_vis.is_inside_tree():
						off_vis.global_transform = blend_two_hand_pommel_transform(free_off_xf, _two_hand_last_pommel_xf, _two_hand_snap_blend)
					else:
						off_vis.transform = blend_two_hand_pommel_transform(free_off_xf, _two_hand_last_pommel_xf, _two_hand_snap_blend)
				else:
					_two_hand_snap_blend = 0.0
					_has_two_hand_pommel_xf = false
					if not col_active:
						off_vis.transform = Transform3D.IDENTITY
			elif not col_active:
				off_vis.transform = Transform3D.IDENTITY

	# During 2H lightsaber combat, smoothly align dominant wrist orientation to the hilt axis so palm never twists off!
	if _two_hand_snap_blend > 0.001 and is_instance_valid(dom_vis) and dom_vis.is_inside_tree() and saber_handler != null and is_instance_valid(saber_handler) and is_instance_valid(saber_handler.weapon_mount) and saber_handler.weapon_mount.is_inside_tree():
		var inv_pitch: Basis = saber_handler._default_mount_xf.basis.inverse()
		var target_dom_q: Quaternion = (saber_handler.weapon_mount.global_basis * inv_pitch).orthonormalized().get_rotation_quaternion()
		var cur_dom_q: Quaternion = dom_vis.global_basis.orthonormalized().get_rotation_quaternion()
		var dom_w: float = _two_hand_snap_blend * _two_hand_snap_blend * (3.0 - 2.0 * _two_hand_snap_blend)
		dom_vis.global_basis = Basis(cur_dom_q.slerp(target_dom_q, dom_w).normalized())

	if arm_ik_vis != null and is_instance_valid(arm_ik_vis) and arm_ik_vis.visible:
		arm_ik_vis.update_arms(xr_camera, left_hand_vis, right_hand_vis, delta)

	# Update pure-graphic Left Gauntlet HUD for BOTH Jedi & Troopers + ergonomic HMD gaze brightening!
	var hp_ratio: float = bound_character.health / maxf(1.0, bound_character.max_health)
	var frc_ratio: float = 1.0
	var push_charge: float = 0.0
	var posture_ratio: float = 1.0
	var guard_broken: bool = false
	if is_jedi:
		var jc_hud := bound_character as JediController
		if is_instance_valid(jc_hud.force):
			var fs: ForceSystem = jc_hud.force
			frc_ratio = fs.force_energy / maxf(1.0, fs.max_force_energy)
			if fs.is_push_charging:
				push_charge = fs.get_push_charge_progress()
		if "posture" in jc_hud and "max_posture" in jc_hud:
			posture_ratio = clampf(float(jc_hud.get("posture")) / maxf(1.0, float(jc_hud.get("max_posture"))), 0.0, 1.0)
		if "is_guard_broken" in jc_hud:
			guard_broken = bool(jc_hud.get("is_guard_broken"))
	var cov_on: bool = is_instance_valid(wall_cover_handler) and wall_cover_handler.is_anchored()
	var fl_on: bool = (bound_character as TrooperController).flashlight_on if bound_character is TrooperController else false
	var g_ready: bool = true
	var s_ready: bool = true
	var g_ratio: float = 1.0
	var s_ratio: float = 1.0
	var armor_ratio: float = 0.0
	var armor_plates: int = 3
	var radar_vec: Vector3 = Vector3.ZERO
	if bound_character is TrooperController:
		var tc_hud := bound_character as TrooperController
		var tact: Dictionary = tc_hud.get_tactical_state()
		g_ratio = clampf(float(tact.get("grenade_ready_ratio", 1.0)), 0.0, 1.0)
		s_ratio = clampf(float(tact.get("scan_ready_ratio", 1.0)), 0.0, 1.0)
		g_ready = g_ratio >= 0.999
		s_ready = s_ratio >= 0.999
		if "armor" in tc_hud and "max_armor" in tc_hud:
			var max_a: float = float(tc_hud.get("max_armor"))
			if max_a > 0.01:
				armor_ratio = clampf(float(tc_hud.get("armor")) / max_a, 0.0, 1.0)
		radar_vec = _compute_vr_trooper_jedi_radar()
	var match_jedi_alive: int = -1
	var match_trooper_prog: float = -1.0
	var dojo_stage_num: int = 0
	var dojo_rem_num: int = 0
	if GameConfig.is_dojo_mode() and is_inside_tree():
		var dlvl := get_tree().get_first_node_in_group("dojo_level")
		if is_instance_valid(dlvl) and dlvl.has_method("dojo_get_status"):
			var dst: Dictionary = dlvl.call("dojo_get_status") as Dictionary
			dojo_stage_num = int(dst.get("stage", 1))
			dojo_rem_num = int(dst.get("remaining_enemies", 0))
	elif MatchManager != null and MatchManager.match_active:
		match_jedi_alive = MatchManager.jedi_alive
		match_trooper_prog = clampf(float(MatchManager.trooper_kills) / maxf(1.0, float(MatchManager.kill_target)), 0.0, 1.0)
	var hud_vis: VRHandVisual = off_vis
	if is_instance_valid(hud_vis):
		hud_vis.update_wrist_hud(
			hp_ratio, frc_ratio, is_jedi, cov_on, fl_on, g_ready, s_ready,
			push_charge, match_jedi_alive, match_trooper_prog,
			posture_ratio, guard_broken, armor_ratio, armor_plates, radar_vec,
			g_ratio, s_ratio, dojo_stage_num, dojo_rem_num
		)
		var target_alpha: float = 1.0
		if XRManager.is_vr_active() and is_instance_valid(xr_camera) and xr_camera.is_inside_tree() and hud_vis.is_inside_tree():
			var wxf: Transform3D = hud_vis.get_wrist_hud_world_transform()
			var to_w: Vector3 = wxf.origin - xr_camera.global_position
			var dist_w: float = to_w.length()
			if dist_w > 0.02:
				var to_w_n: Vector3 = to_w / dist_w
				var look_dot: float = (-xr_camera.global_basis.z).dot(to_w_n)
				var face_dot: float = wxf.basis.z.normalized().dot(-to_w_n)
				var gaze_k: float = smoothstep(0.42, 0.80, look_dot) * smoothstep(0.10, 0.62, face_dot) * (1.0 - smoothstep(0.55, 1.15, dist_w))
				# Always legible on off-hand gauntlet (0.46 idle -> 1.00 full holographic focus on glance!)
				target_alpha = lerpf(0.46, 1.0, clampf(gaze_k, 0.0, 1.0))
		_wrist_hud_vis_smooth = lerpf(_wrist_hud_vis_smooth, target_alpha, 1.0 - exp(-12.0 * maxf(delta, 0.004)))
		hud_vis.set_wrist_hud_visibility(_wrist_hud_vis_smooth)


func _compute_vr_trooper_jedi_radar() -> Vector3:
	if not is_inside_tree() or not is_instance_valid(bound_character):
		return Vector3.ZERO
	var ppos: Vector3 = bound_character.global_position
	var fwd_xz := Vector3(-xr_camera.global_basis.z.x, 0.0, -xr_camera.global_basis.z.z) if (is_instance_valid(xr_camera) and xr_camera.is_inside_tree()) else Vector3(-bound_character.global_basis.z.x, 0.0, -bound_character.global_basis.z.z)
	fwd_xz = fwd_xz.normalized() if fwd_xz.length_squared() > 0.0001 else Vector3.FORWARD
	var right_xz := Vector3(-fwd_xz.z, 0.0, fwd_xz.x)
	var tl := 0.0
	var tc := 0.0
	var tr := 0.0
	for raw_j: Variant in get_tree().get_nodes_in_group("jedi"):
		if not is_instance_valid(raw_j) or not (raw_j is Node3D):
			continue
		var foe := raw_j as Node3D
		if foe == bound_character or ("is_dead" in foe and bool(foe.get("is_dead"))):
			continue
		var flat := Vector3(foe.global_position.x - ppos.x, 0.0, foe.global_position.z - ppos.z)
		var dist := flat.length()
		if dist > 28.0:
			continue
		var strength := clampf(1.0 - (dist - 3.5) / 24.5, 0.25, 1.0)
		if dist < 0.05:
			tc = maxf(tc, 1.0)
			continue
		var nd := flat / dist
		var f_dot := nd.dot(fwd_xz)
		var r_dot := nd.dot(right_xz)
		if f_dot >= 0.60 and absf(r_dot) < 0.55:
			tc = maxf(tc, strength)
		elif r_dot < 0.0:
			tl = maxf(tl, strength)
		else:
			tr = maxf(tr, strength)
	return Vector3(tl, tc, tr)


## Packs compact character-local VR head & hand transforms + quantized grip/trigger bytes
## for 20 Hz Cross-Play Avatar IK replication (100% backward-compatible with legacy packets).
func get_vr_pose_packet(actor: CharacterBase) -> Dictionary:
	if actor == null or not is_instance_valid(actor) or not actor.is_inside_tree():
		return {}
	var char_inv := actor.global_transform.affine_inverse()
	var dom_c := get_dominant_grip_controller()
	var off_c := get_off_grip_controller()
	var head_pos := Vector3(0.0, CharacterBase.EYE_HEIGHT, 0.0)
	var head_rot := Quaternion.IDENTITY
	if is_instance_valid(xr_camera) and xr_camera.is_inside_tree():
		var hxf := char_inv * xr_camera.global_transform
		head_pos = hxf.origin
		head_rot = hxf.basis.orthonormalized().get_rotation_quaternion()
	var dom_pos := Vector3(0.24, 1.24, -0.34)
	var dom_rot := Quaternion.IDENTITY
	if is_instance_valid(dom_c) and dom_c.is_inside_tree():
		var dxf := char_inv * dom_c.global_transform
		dom_pos = dxf.origin
		dom_rot = dxf.basis.orthonormalized().get_rotation_quaternion()
	var off_pos := Vector3(-0.24, 1.22, -0.34)
	var off_rot := Quaternion.IDENTITY
	if is_instance_valid(off_c) and off_c.is_inside_tree():
		var oxf := char_inv * off_c.global_transform
		off_pos = oxf.origin
		off_rot = oxf.basis.orthonormalized().get_rotation_quaternion()
	var is_left_dom := get_dominant_hand_name() == "left"
	var two_hand_now := is_two_handing()
	var vr_flags := 0
	if is_left_dom:
		vr_flags |= 1
	if two_hand_now:
		vr_flags |= 2
	if tk_handler != null and is_instance_valid(tk_handler) and actor is JediController:
		var fs := (actor as JediController).force
		if is_instance_valid(fs) and (fs.is_grabbing() or fs.is_push_charging or fs.is_holding()):
			vr_flags |= 4
	if blaster_vraf_handler != null and is_instance_valid(blaster_vraf_handler) and blaster_vraf_handler.is_holding_detonator():
		vr_flags |= 8
	if saber_handler != null and is_instance_valid(saber_handler) and saber_handler.is_holstered:
		vr_flags |= 16
	var l_grip_val: float = left_ctrl.get_float("grip") if is_instance_valid(left_ctrl) else 0.0
	var l_trig_val: float = left_ctrl.get_float("trigger") if is_instance_valid(left_ctrl) else 0.0
	var r_grip_val: float = right_ctrl.get_float("grip") if is_instance_valid(right_ctrl) else 0.0
	var r_trig_val: float = right_ctrl.get_float("trigger") if is_instance_valid(right_ctrl) else 0.0
	var l_pos := dom_pos if is_left_dom else off_pos
	var l_rot := dom_rot if is_left_dom else off_rot
	var r_pos := off_pos if is_left_dom else dom_pos
	var r_rot := off_rot if is_left_dom else dom_rot
	return {
		"head_pos": head_pos,
		"head_rot": head_rot,
		"dom_pos": dom_pos,
		"dom_rot": dom_rot,
		"off_pos": off_pos,
		"off_rot": off_rot,
		"l_pos": l_pos,
		"l_rot": l_rot,
		"r_pos": r_pos,
		"r_rot": r_rot,
		"two_hand": two_hand_now,
		"vr_flags": vr_flags,
		"l_grip_q": quantize_analog_byte(l_grip_val),
		"l_trig_q": quantize_analog_byte(l_trig_val),
		"r_grip_q": quantize_analog_byte(r_grip_val),
		"r_trig_q": quantize_analog_byte(r_trig_val),
		"timestamp": Time.get_ticks_msec() * 0.001,
	}
