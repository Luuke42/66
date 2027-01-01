class_name VRSpatialUI
extends Node3D
## Projects a 2D Control UI scene onto a wall-safe curved 3D VR panel with stabilized dual controller lasers.
##
## v2.0.0 AAA VR UI upgrades:
## - `viewport.gui_embed_subwindows = true` so all OptionButton dropdowns render cleanly inside the 3D panel!
## - Smooth right/left thumbstick Y scrolling (`MOUSE_BUTTON_WHEEL_UP` / `MOUSE_BUTTON_WHEEL_DOWN`) for lists.
## - Adaptive one-euro / exponential cursor smoothing + 0.22 trigger-onset click-freeze jitter deadzone.
## - Off-edge HSlider drag continuation while trigger is held + hover haptic micro-ticks.
## - Wall-safe placement raycast + 24-segment curved cylindrical panel & matching beveled metallic frame.

const VIEWPORT_SIZE := Vector2i(1280, 720)
const PANEL_WIDTH := 2.2
const PANEL_HEIGHT := 1.2375 # 16:9
const PANEL_DISTANCE := 2.4
const MIN_PANEL_DISTANCE := 1.15
const WALL_CLEARANCE_M := 0.35
const PANEL_CURVE_RADIUS := 3.4
const PANEL_CURVE_SEGMENTS := 24
const MISS_LASER_LENGTH := 2.8

const SCROLL_STICK_DEADZONE := 0.28
const SCROLL_EVENTS_PER_SEC := 14.0
const CLICK_FREEZE_TRIGGER_THRESH := 0.22
const CLICK_FREEZE_DURATION_SEC := 0.065
const CLICK_FREEZE_MAX_DRIFT_UV := 0.035
const CURSOR_MIN_CUTOFF_HZ := 4.5
const CURSOR_BETA := 28.0
const CTRL_SWITCH_HYSTERESIS_SEC := 0.18

var viewport: SubViewport = null
var screen_mesh: MeshInstance3D = null
var _frame_mesh: MeshInstance3D = null
var _laser_line: MeshInstance3D = null
var _laser_mat: StandardMaterial3D = null
var _hit_dot: MeshInstance3D = null
var _hit_dot_mat: StandardMaterial3D = null
var _right_ctrl: XRController3D = null
var _left_ctrl: XRController3D = null
var _active_ctrl: XRController3D = null
var _ctrl_switch_cd: float = 0.0
var _last_uv: Vector2 = Vector2(VIEWPORT_SIZE.x * 0.5, VIEWPORT_SIZE.y * 0.5)
var _smoothed_norm_uv: Vector2 = Vector2(0.5, 0.5)
var _has_smoothed_uv: bool = false
var _click_freeze_uv: Vector2 = Vector2(0.5, 0.5)
var _click_freeze_timer: float = 0.0
var _prev_trig_val: float = 0.0
var _scroll_accum: float = 0.0
var _last_hovered_ctrl_id: int = 0
var _trigger_down: bool = false
var _hosted_control: Control = null
var _placed_cam: Node3D = null
var _awaiting_hmd_height: bool = false


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	_build_panel()
	_build_laser()
	if XRManager != null and XRManager.has_signal("recenter_requested") and not XRManager.recenter_requested.is_connected(_on_recenter_requested):
		XRManager.recenter_requested.connect(_on_recenter_requested)


func _exit_tree() -> void:
	if XRManager != null and XRManager.has_signal("recenter_requested") and XRManager.recenter_requested.is_connected(_on_recenter_requested):
		XRManager.recenter_requested.disconnect(_on_recenter_requested)


func _on_recenter_requested() -> void:
	if not visible or not is_inside_tree():
		return
	var target_cam: Node3D = _placed_cam if (_placed_cam != null and is_instance_valid(_placed_cam) and _placed_cam.is_inside_tree()) else null
	if target_cam == null and XRManager != null and "_xr_camera" in XRManager:
		var xc: Variant = XRManager.get("_xr_camera")
		if is_instance_valid(xc) and xc is Node3D and (xc as Node3D).is_inside_tree():
			target_cam = xc as Node3D
	if target_cam != null:
		place_in_front_of(target_cam)


func host_control(ctrl: Control) -> void:
	if not is_instance_valid(viewport):
		_build_panel()
	if _hosted_control != null and is_instance_valid(_hosted_control):
		if _hosted_control.get_parent() == viewport:
			viewport.remove_child(_hosted_control)
	_hosted_control = ctrl if is_instance_valid(ctrl) else null
	if is_instance_valid(ctrl):
		if ctrl.get_parent() != null:
			ctrl.get_parent().remove_child(ctrl)
		viewport.add_child(ctrl)
		ctrl.set_anchors_preset(Control.PRESET_FULL_RECT)
		ctrl.size = Vector2(VIEWPORT_SIZE.x, VIEWPORT_SIZE.y)


func set_controllers(left_c: XRController3D, right_c: XRController3D) -> void:
	_left_ctrl = left_c
	_right_ctrl = right_c


## Pure testable helper: clamps spatial menu distance cleanly in front of walls/pillars.
static func compute_wall_safe_distance(
	default_dist: float,
	hit_dist: float,
	clearance: float = WALL_CLEARANCE_M,
	min_dist: float = MIN_PANEL_DISTANCE
) -> float:
	if hit_dist <= 0.0 or is_inf(hit_dist):
		return default_dist
	return clampf(minf(default_dist, hit_dist - clearance), min_dist, default_dist)


## Pure testable helper: translates thumbstick Y axis into Godot scroll wheel button index (or 0 inside deadzone).
static func compute_scroll_wheel_button(stick_y: float, deadzone: float = SCROLL_STICK_DEADZONE) -> int:
	if stick_y >= deadzone:
		return MOUSE_BUTTON_WHEEL_UP
	if stick_y <= -deadzone:
		return MOUSE_BUTTON_WHEEL_DOWN
	return 0


## Pure testable helper: adaptive one-euro-style exponential UV smoothing with click-onset jitter stabilization.
static func smooth_cursor_uv(
	prev_uv: Vector2,
	raw_uv: Vector2,
	delta: float,
	trigger_val: float = 0.0,
	jitter_deadzone: float = 0.0022
) -> Vector2:
	var dt: float = maxf(delta, 0.001)
	var dist: float = raw_uv.distance_to(prev_uv)
	if dist <= jitter_deadzone * (1.8 if trigger_val >= CLICK_FREEZE_TRIGGER_THRESH else 1.0):
		return prev_uv
	var speed: float = dist / dt
	var cutoff: float = CURSOR_MIN_CUTOFF_HZ + CURSOR_BETA * speed
	if trigger_val >= CLICK_FREEZE_TRIGGER_THRESH and speed < 0.35:
		cutoff *= 0.45
	var tau: float = 1.0 / (TAU * maxf(cutoff, 0.5))
	var alpha: float = clampf(dt / (dt + tau), 0.0, 1.0)
	return prev_uv.lerp(raw_uv, alpha)


func place_in_front_of(cam: Node3D) -> void:
	if cam == null or not is_instance_valid(cam) or not cam.is_inside_tree():
		_placed_cam = null
		_awaiting_hmd_height = false
		position = Vector3(0.0, 1.55, -PANEL_DISTANCE)
		scale = Vector3.ONE
		return
	_placed_cam = cam
	var cam_origin: Vector3 = cam.global_position
	# On frame 0 before OpenXR updates XRCamera3D pose, elevate origin to standing eye height (+1.55 m)
	# and automatically reposition once OpenXR reports a non-zero HMD pose!
	if cam is XRCamera3D and cam.position.length_squared() < 0.0001:
		cam_origin += Vector3(0.0, 1.55, 0.0)
		_awaiting_hmd_height = true
	else:
		_awaiting_hmd_height = false
	var fwd: Vector3 = -cam.global_basis.z
	fwd.y = 0.0
	if fwd.length_squared() < 0.0001:
		fwd = Vector3.FORWARD
	fwd = fwd.normalized()

	# Wall-safe placement: raycast center + +-18 deg fan on World layer (1) so curved panel edges never clip into pillars!
	var safe_dist: float = PANEL_DISTANCE
	var world := cam.get_world_3d()
	if world != null and world.direct_space_state != null:
		var space := world.direct_space_state
		var min_hit_d: float = INF
		var probe_max: float = PANEL_DISTANCE + WALL_CLEARANCE_M + 0.15
		for ang_deg: float in [0.0, -18.0, 18.0]:
			var probe_dir: Vector3 = fwd.rotated(Vector3.UP, deg_to_rad(ang_deg))
			var rq := PhysicsRayQueryParameters3D.create(cam_origin, cam_origin + probe_dir * probe_max, 1)
			rq.collide_with_areas = false
			var hit: Dictionary = space.intersect_ray(rq)
			if not hit.is_empty():
				var hp: Vector3 = hit["position"] as Vector3
				var proj_d: float = (hp - cam_origin).dot(fwd)
				if proj_d > 0.20 and proj_d < min_hit_d:
					min_hit_d = proj_d
		if min_hit_d < INF:
			safe_dist = compute_wall_safe_distance(PANEL_DISTANCE, min_hit_d, WALL_CLEARANCE_M, MIN_PANEL_DISTANCE)

	var scale_f: float = clampf(safe_dist / PANEL_DISTANCE, 0.58, 1.0)
	scale = Vector3.ONE * scale_f
	global_position = cam_origin + fwd * safe_dist
	look_at(cam_origin, Vector3.UP)
	rotate_object_local(Vector3.UP, PI)


func _build_panel() -> void:
	if viewport != null:
		return
	viewport = SubViewport.new()
	viewport.name = "SpatialUIViewport"
	viewport.size = VIEWPORT_SIZE
	viewport.transparent_bg = true
	# CRITICAL P1 FIX: Embed Godot 4 subwindows (OptionButton dropdown popups!) inside the 3D SubViewport!
	viewport.gui_embed_subwindows = true
	viewport.handle_input_locally = true
	viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS if visible else SubViewport.UPDATE_DISABLED
	add_child(viewport)

	# Curved beveled metallic slate frame backing the cylindrical UI screen (>= 24 segments)
	_frame_mesh = MeshInstance3D.new()
	_frame_mesh.name = "SpatialUIFrame"
	_frame_mesh.mesh = _build_curved_frame_mesh(PANEL_WIDTH + 0.08, PANEL_HEIGHT + 0.08, 0.024, PANEL_CURVE_RADIUS + 0.018, PANEL_CURVE_SEGMENTS)
	_frame_mesh.position = Vector3(0.0, 0.0, -0.018)
	_frame_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var fmat := StandardMaterial3D.new()
	fmat.albedo_color = Color(0.048, 0.068, 0.108, 0.96)
	fmat.roughness = 0.28
	fmat.metallic = 0.82
	_frame_mesh.material_override = fmat
	add_child(_frame_mesh)

	screen_mesh = MeshInstance3D.new()
	screen_mesh.name = "SpatialUIScreen"
	screen_mesh.mesh = _build_curved_screen_mesh(PANEL_WIDTH, PANEL_HEIGHT, PANEL_CURVE_RADIUS, PANEL_CURVE_SEGMENTS)
	screen_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	mat.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS_ANISOTROPIC
	mat.albedo_texture = viewport.get_texture()
	screen_mesh.material_override = mat
	add_child(screen_mesh)


static func _build_curved_screen_mesh(width: float, height: float, radius: float, segs: int) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var half_h: float = height * 0.5
	var total_ang: float = width / maxf(radius, 0.5)
	for i in segs + 1:
		var u: float = float(i) / float(segs)
		var theta: float = (u - 0.5) * total_ang
		var x: float = sin(theta) * radius
		var z: float = radius * (1.0 - cos(theta))
		var nrm: Vector3 = Vector3(-sin(theta), 0.0, cos(theta)).normalized()
		st.set_normal(nrm)
		st.set_uv(Vector2(u, 0.0))
		st.add_vertex(Vector3(x, half_h, z))
		st.set_normal(nrm)
		st.set_uv(Vector2(u, 1.0))
		st.add_vertex(Vector3(x, -half_h, z))
	for i in segs:
		var a: int = i * 2
		var b: int = a + 1
		var c: int = a + 2
		var d: int = a + 3
		st.add_index(a)
		st.add_index(c)
		st.add_index(b)
		st.add_index(b)
		st.add_index(c)
		st.add_index(d)
	return st.commit()


static func _build_curved_frame_mesh(width: float, height: float, depth: float, radius: float, segs: int) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var half_h: float = height * 0.5
	var bevel_h: float = 0.012
	var total_ang: float = width / maxf(radius, 0.5)
	var r_back: float = radius + depth
	# Front face, back face, top/bottom beveled flanges, and left/right edge caps
	for i in segs:
		var u0: float = float(i) / float(segs)
		var u1: float = float(i + 1) / float(segs)
		var t0: float = (u0 - 0.5) * total_ang
		var t1: float = (u1 - 0.5) * total_ang
		var f0_top := Vector3(sin(t0) * radius, half_h - bevel_h, radius * (1.0 - cos(t0)))
		var f1_top := Vector3(sin(t1) * radius, half_h - bevel_h, radius * (1.0 - cos(t1)))
		var f0_bot := Vector3(sin(t0) * radius, -(half_h - bevel_h), radius * (1.0 - cos(t0)))
		var f1_bot := Vector3(sin(t1) * radius, -(half_h - bevel_h), radius * (1.0 - cos(t1)))
		var b0_top := Vector3(sin(t0) * r_back, half_h, radius * (1.0 - cos(t0)) - depth)
		var b1_top := Vector3(sin(t1) * r_back, half_h, radius * (1.0 - cos(t1)) - depth)
		var b0_bot := Vector3(sin(t0) * r_back, -half_h, radius * (1.0 - cos(t0)) - depth)
		var b1_bot := Vector3(sin(t1) * r_back, -half_h, radius * (1.0 - cos(t1)) - depth)
		_add_quad(st, f0_top, f1_top, f1_bot, f0_bot)
		_add_quad(st, b1_top, b0_top, b0_bot, b1_bot)
		_add_quad(st, b0_top, b1_top, f1_top, f0_top)
		_add_quad(st, f0_bot, f1_bot, b1_bot, b0_bot)
		if i == 0:
			_add_quad(st, b0_top, f0_top, f0_bot, b0_bot)
		if i == segs - 1:
			_add_quad(st, f1_top, b1_top, b1_bot, f1_bot)
	st.generate_normals()
	return st.commit()


static func _add_quad(st: SurfaceTool, v0: Vector3, v1: Vector3, v2: Vector3, v3: Vector3) -> void:
	st.add_vertex(v0)
	st.add_vertex(v1)
	st.add_vertex(v2)
	st.add_vertex(v0)
	st.add_vertex(v2)
	st.add_vertex(v3)


func _build_laser() -> void:
	_laser_line = MeshInstance3D.new()
	_laser_line.name = "PointerLaser"
	_laser_line.top_level = true
	_laser_line.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var cyl := CylinderMesh.new()
	cyl.top_radius = 0.0022
	cyl.bottom_radius = 0.0022
	cyl.height = 1.0
	cyl.radial_segments = 24
	_laser_line.mesh = cyl
	_laser_mat = StandardMaterial3D.new()
	_laser_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_laser_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_laser_mat.albedo_color = Color(0.32, 0.85, 1.0, 0.78)
	_laser_line.material_override = _laser_mat
	_laser_line.visible = false
	add_child(_laser_line)

	_hit_dot = MeshInstance3D.new()
	_hit_dot.name = "PointerDot"
	_hit_dot.top_level = true
	_hit_dot.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var sm := SphereMesh.new()
	sm.radius = 0.013
	sm.height = 0.026
	sm.radial_segments = 24
	sm.rings = 12
	_hit_dot.mesh = sm
	_hit_dot_mat = StandardMaterial3D.new()
	_hit_dot_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_hit_dot_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_hit_dot_mat.albedo_color = Color(0.55, 0.94, 1.0, 0.95)
	_hit_dot.material_override = _hit_dot_mat
	_hit_dot.visible = false
	add_child(_hit_dot)


## Analytical ray intersection with the curved cylindrical spatial screen (falls back cleanly to plane).
func _intersect_curved_panel(origin: Vector3, dir: Vector3) -> Dictionary:
	if not is_instance_valid(screen_mesh) or not screen_mesh.is_inside_tree():
		return {"hit": false}
	var inv_xf: Transform3D = screen_mesh.global_transform.affine_inverse()
	var ro: Vector3 = inv_xf * origin
	var rd: Vector3 = (inv_xf.basis * dir)
	if rd.length_squared() < 0.000001:
		return {"hit": false}
	rd = rd.normalized()
	var r: float = PANEL_CURVE_RADIUS
	var oc_x: float = ro.x
	var oc_z: float = ro.z - r
	var a: float = rd.x * rd.x + rd.z * rd.z
	var t_local: float = -1.0
	if a > 0.00001:
		var b: float = 2.0 * (oc_x * rd.x + oc_z * rd.z)
		var c: float = oc_x * oc_x + oc_z * oc_z - r * r
		var disc: float = b * b - 4.0 * a * c
		if disc >= 0.0:
			var sq: float = sqrt(disc)
			var t_far: float = (-b + sq) / (2.0 * a)
			var t_near: float = (-b - sq) / (2.0 * a)
			# Concave inner surface sits at lh.z < r; reject back-face hits (rd.dot(local_n) >= 0.0)!
			for cand_t: float in [t_far, t_near]:
				if cand_t > 0.05 and cand_t <= 10.0:
					var cand_lh: Vector3 = ro + rd * cand_t
					if cand_lh.z < r:
						var cand_theta: float = atan2(cand_lh.x, maxf(r - cand_lh.z, 0.001))
						var cand_n: Vector3 = Vector3(-sin(cand_theta), 0.0, cos(cand_theta)).normalized()
						if rd.dot(cand_n) < 0.0:
							t_local = cand_t
							break
	if t_local <= 0.05 and absf(rd.z) > 0.001 and rd.z < 0.0:
		t_local = -ro.z / rd.z
	if t_local <= 0.05 or t_local > 10.0:
		return {"hit": false}
	var lh: Vector3 = ro + rd * t_local
	var total_ang: float = PANEL_WIDTH / r
	var theta: float = atan2(lh.x, maxf(r - lh.z, 0.001))
	var local_n: Vector3 = Vector3(-sin(theta), 0.0, cos(theta)).normalized()
	if rd.dot(local_n) >= 0.0:
		return {"hit": false}
	var u: float = 0.5 + (theta / total_ang)
	var v: float = 0.5 - (lh.y / PANEL_HEIGHT)
	var inside: bool = u >= 0.0 and u <= 1.0 and v >= 0.0 and v <= 1.0
	var world_hit: Vector3 = screen_mesh.to_global(lh)
	var world_n: Vector3 = (screen_mesh.global_basis * local_n).normalized()
	var world_t: float = origin.distance_to(world_hit)
	return {
		"hit": true,
		"inside": inside,
		"u": u,
		"v": v,
		"t": world_t,
		"world_hit": world_hit,
		"world_normal": world_n,
	}


func _choose_pointer_controller(delta: float) -> XRController3D:
	_ctrl_switch_cd = maxf(0.0, _ctrl_switch_cd - delta)
	var prefer_left := GameConfig != null and GameConfig.has_method("is_left_handed") and bool(GameConfig.call("is_left_handed"))
	var dom_ctrl: XRController3D = _left_ctrl if prefer_left else _right_ctrl
	var off_ctrl: XRController3D = _right_ctrl if prefer_left else _left_ctrl
	var candidates: Array[XRController3D] = []
	if dom_ctrl != null and is_instance_valid(dom_ctrl) and dom_ctrl.is_inside_tree():
		candidates.append(dom_ctrl)
	if off_ctrl != null and is_instance_valid(off_ctrl) and off_ctrl.is_inside_tree():
		candidates.append(off_ctrl)
	if candidates.is_empty():
		return null
	if candidates.size() == 1:
		return candidates[0]
	if _trigger_down and _active_ctrl != null and is_instance_valid(_active_ctrl) and candidates.has(_active_ctrl):
		return _active_ctrl
	for c in candidates:
		var tv: float = c.get_float("trigger") if c.has_method("get_float") else 0.0
		if tv >= 0.55:
			if c != _active_ctrl:
				_ctrl_switch_cd = CTRL_SWITCH_HYSTERESIS_SEC
			return c
	if _ctrl_switch_cd > 0.0 and _active_ctrl != null and is_instance_valid(_active_ctrl) and candidates.has(_active_ctrl):
		return _active_ctrl
	var best_ctrl: XRController3D = null
	var best_score: float = INF
	for c in candidates:
		var hit_d: Dictionary = _intersect_curved_panel(c.global_position, (-c.global_basis.z).normalized())
		if hit_d.get("hit", false) != true:
			continue
		var u: float = float(hit_d["u"])
		var v: float = float(hit_d["v"])
		var inside: bool = hit_d.get("inside", false) == true
		var score: float = Vector2(u - 0.5, v - 0.5).length() + (0.0 if inside else 10.0)
		if c == _active_ctrl:
			score -= 0.14
		elif c == dom_ctrl:
			score -= 0.05
		if score < best_score:
			best_score = score
			best_ctrl = c
	if best_ctrl != null:
		if not is_instance_valid(_active_ctrl) or best_ctrl != _active_ctrl:
			_ctrl_switch_cd = CTRL_SWITCH_HYSTERESIS_SEC
		return best_ctrl
	return _active_ctrl if (is_instance_valid(_active_ctrl) and candidates.has(_active_ctrl)) else candidates[0]


func _process(delta: float) -> void:
	if is_instance_valid(viewport):
		var want_mode: SubViewport.UpdateMode = SubViewport.UPDATE_ALWAYS if visible else SubViewport.UPDATE_DISABLED
		if viewport.render_target_update_mode != want_mode:
			viewport.render_target_update_mode = want_mode
	if not visible or not is_instance_valid(screen_mesh) or not is_inside_tree():
		_release_trigger_if_held()
		_prev_trig_val = 0.0
		_last_hovered_ctrl_id = 0
		if viewport != null and is_instance_valid(viewport) and viewport.has_method("get_embedded_subwindows"):
			for sw: Variant in viewport.get_embedded_subwindows():
				if is_instance_valid(sw) and sw.has_method("hide") and sw.visible:
					sw.hide()
		if is_instance_valid(_laser_line):
			_laser_line.visible = false
		if is_instance_valid(_hit_dot):
			_hit_dot.visible = false
		_has_smoothed_uv = false
		_click_freeze_timer = 0.0
		_scroll_accum = 0.0
		return
	if _awaiting_hmd_height and _placed_cam != null and is_instance_valid(_placed_cam) and _placed_cam.is_inside_tree():
		if _placed_cam.position.length_squared() >= 0.0001:
			_awaiting_hmd_height = false
			place_in_front_of(_placed_cam)
	var safe_dt: float = clampf(delta, 0.001, 0.05)
	var ctrl: XRController3D = _choose_pointer_controller(safe_dt)
	if ctrl != _active_ctrl:
		_has_smoothed_uv = false
		_click_freeze_timer = 0.0
	_active_ctrl = ctrl
	if ctrl == null or not is_instance_valid(ctrl) or not ctrl.is_inside_tree():
		_release_trigger_if_held()
		return

	var trig: float = ctrl.get_float("trigger") if ctrl.has_method("get_float") else 0.0
	var want_down: bool = trig >= 0.65 if not _trigger_down else trig > 0.45

	var origin: Vector3 = ctrl.global_position
	var dir: Vector3 = (-ctrl.global_basis.z).normalized()
	var isect: Dictionary = _intersect_curved_panel(origin, dir)
	var has_hit: bool = bool(isect.get("hit", false))
	var inside: bool = bool(isect.get("inside", false))
	var t: float = MISS_LASER_LENGTH
	var hit: Vector3 = origin + dir * t
	var hit_n: Vector3 = screen_mesh.global_basis.z.normalized()
	var u: float = 0.5
	var v: float = 0.5
	if has_hit:
		u = float(isect["u"])
		v = float(isect["v"])
		hit_n = isect["world_normal"] as Vector3
		var raw_t: float = float(isect["t"])
		if inside:
			t = raw_t
			hit = isect["world_hit"] as Vector3
		else:
			t = minf(raw_t, MISS_LASER_LENGTH)
			hit = origin + dir * t

	if is_instance_valid(_laser_line):
		_laser_line.visible = true
		_laser_line.global_position = origin.lerp(hit, 0.5)
		var ref: Vector3 = Vector3.UP if absf(dir.dot(Vector3.UP)) < 0.92 else Vector3.RIGHT
		var x: Vector3 = dir.cross(ref).normalized()
		var z: Vector3 = x.cross(dir).normalized()
		# Encode laser length directly in Y basis vector so scale is not reset.
		_laser_line.global_basis = Basis(x, dir * t, z)

	var active_drag_outside: bool = _trigger_down and has_hit and not inside
	var show_dot: bool = inside or active_drag_outside
	if is_instance_valid(_hit_dot):
		_hit_dot.visible = show_dot
		if _hit_dot_mat != null:
			_hit_dot_mat.albedo_color = Color(1.0, 0.92, 0.52, 1.0) if _trigger_down else Color(0.55, 0.94, 1.0, 0.95)
		_hit_dot.scale = Vector3.ONE * (1.28 if _trigger_down else 1.0)

	if inside or active_drag_outside:
		var clamped_raw := Vector2(clampf(u, 0.0, 1.0), clampf(v, 0.0, 1.0))
		# Trigger-onset click-freeze deadzone (0.22): locks cursor micro-jitter while squeezing trigger!
		if not _trigger_down and trig >= CLICK_FREEZE_TRIGGER_THRESH and _prev_trig_val < CLICK_FREEZE_TRIGGER_THRESH and _has_smoothed_uv:
			_click_freeze_uv = _smoothed_norm_uv
			_click_freeze_timer = CLICK_FREEZE_DURATION_SEC
		if _click_freeze_timer > 0.0:
			_click_freeze_timer = maxf(0.0, _click_freeze_timer - safe_dt)
		var final_uv: Vector2
		if not _has_smoothed_uv:
			_smoothed_norm_uv = clamped_raw
			_has_smoothed_uv = true
			final_uv = clamped_raw
		elif _click_freeze_timer > 0.0 and not _trigger_down and clamped_raw.distance_to(_click_freeze_uv) <= CLICK_FREEZE_MAX_DRIFT_UV:
			final_uv = _click_freeze_uv
		else:
			_smoothed_norm_uv = smooth_cursor_uv(_smoothed_norm_uv, clamped_raw, safe_dt, trig)
			final_uv = _smoothed_norm_uv

		if is_instance_valid(_hit_dot):
			if inside:
				_hit_dot.global_position = hit + hit_n * 0.006
			else:
				# Clamp hit dot onto the curved screen edge during off-edge slider drags
				var theta_c: float = (final_uv.x - 0.5) * (PANEL_WIDTH / PANEL_CURVE_RADIUS)
				var loc_c := Vector3(sin(theta_c) * PANEL_CURVE_RADIUS, (0.5 - final_uv.y) * PANEL_HEIGHT, PANEL_CURVE_RADIUS * (1.0 - cos(theta_c)))
				_hit_dot.global_position = screen_mesh.to_global(loc_c) + hit_n * 0.006

		var vp_pos := Vector2(final_uv.x * VIEWPORT_SIZE.x, final_uv.y * VIEWPORT_SIZE.y)
		_inject_pointer(vp_pos, want_down, ctrl)
		if inside:
			_tick_thumbstick_scroll(safe_dt, vp_pos, ctrl)
	elif not want_down and _trigger_down:
		_send_trigger_event(false, _last_uv, ctrl)
	_prev_trig_val = trig


func _tick_thumbstick_scroll(delta: float, vp_pos: Vector2, active_ctrl: XRController3D) -> void:
	if not is_instance_valid(viewport) or not is_instance_valid(active_ctrl):
		return
	var sy: float = active_ctrl.get_vector2("primary").y if active_ctrl.has_method("get_vector2") else 0.0
	if absf(sy) < SCROLL_STICK_DEADZONE:
		var other: XRController3D = _left_ctrl if active_ctrl == _right_ctrl else _right_ctrl
		if other != null and is_instance_valid(other) and other.is_inside_tree() and other.has_method("get_vector2"):
			var sy2: float = other.get_vector2("primary").y
			if absf(sy2) >= SCROLL_STICK_DEADZONE:
				sy = sy2
	var wheel_btn: int = compute_scroll_wheel_button(sy, SCROLL_STICK_DEADZONE)
	if wheel_btn == 0:
		_scroll_accum = 0.0
		return
	var strength: float = clampf((absf(sy) - SCROLL_STICK_DEADZONE) / (1.0 - SCROLL_STICK_DEADZONE), 0.15, 1.0)
	_scroll_accum += strength * SCROLL_EVENTS_PER_SEC * delta
	while _scroll_accum >= 1.0:
		_scroll_accum -= 1.0
		var ev_down := InputEventMouseButton.new()
		ev_down.button_index = wheel_btn as MouseButton
		ev_down.pressed = true
		ev_down.factor = 1.0
		ev_down.position = vp_pos
		ev_down.global_position = vp_pos
		viewport.push_input(ev_down)
		var ev_up := InputEventMouseButton.new()
		ev_up.button_index = wheel_btn as MouseButton
		ev_up.pressed = false
		ev_up.factor = 1.0
		ev_up.position = vp_pos
		ev_up.global_position = vp_pos
		viewport.push_input(ev_up)


func _release_trigger_if_held() -> void:
	if _trigger_down:
		_send_trigger_event(false, _last_uv, null)


func _send_trigger_event(down: bool, vp_pos: Vector2, ctrl: XRController3D) -> void:
	_trigger_down = down
	if not is_instance_valid(viewport):
		return
	var btn := InputEventMouseButton.new()
	btn.button_index = MOUSE_BUTTON_LEFT
	btn.pressed = down
	btn.button_mask = MOUSE_BUTTON_MASK_LEFT if down else 0
	btn.position = vp_pos
	btn.global_position = vp_pos
	viewport.push_input(btn)
	if down and is_instance_valid(ctrl):
		XRManager.trigger_haptic("right" if ctrl == _right_ctrl else "left", 0.25, 0.04, 150.0)


func _inject_pointer(vp_pos: Vector2, want_down: bool, ctrl: XRController3D) -> void:
	if not is_instance_valid(viewport):
		return
	var motion := InputEventMouseMotion.new()
	motion.position = vp_pos
	motion.global_position = vp_pos
	motion.relative = vp_pos - _last_uv
	motion.button_mask = MOUSE_BUTTON_MASK_LEFT if _trigger_down else 0
	_last_uv = vp_pos
	viewport.push_input(motion)
	# Subtle crisp haptic micro-tick when laser crosses onto a new interactive Control!
	if not _trigger_down and is_instance_valid(ctrl) and viewport.has_method("gui_get_hovered_control"):
		var hov_v: Variant = viewport.call("gui_get_hovered_control")
		var hov_valid: bool = is_instance_valid(hov_v)
		var hov_id: int = hov_v.get_instance_id() if (hov_valid and hov_v is Control) else 0
		if hov_id != _last_hovered_ctrl_id:
			_last_hovered_ctrl_id = hov_id
			if hov_valid and (hov_v is BaseButton or hov_v is Slider):
				XRManager.trigger_haptic("right" if ctrl == _right_ctrl else "left", 0.08, 0.015, 140.0)
	if want_down != _trigger_down:
		_send_trigger_event(want_down, vp_pos, ctrl)
