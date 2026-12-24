class_name VRSpatialUI
extends Node3D
## Projects a 2D Control UI scene onto a floating 3D VR panel with dual controller laser pointers.

const VIEWPORT_SIZE := Vector2i(1280, 720)
const PANEL_WIDTH := 2.2
const PANEL_HEIGHT := 1.2375 # 16:9
const PANEL_DISTANCE := 2.4
const MISS_LASER_LENGTH := 2.8

var viewport: SubViewport = null
var screen_mesh: MeshInstance3D = null
var _laser_line: MeshInstance3D = null
var _hit_dot: MeshInstance3D = null
var _right_ctrl: XRController3D = null
var _left_ctrl: XRController3D = null
var _active_ctrl: XRController3D = null
var _last_uv: Vector2 = Vector2(VIEWPORT_SIZE.x * 0.5, VIEWPORT_SIZE.y * 0.5)
var _trigger_down: bool = false
var _hosted_control: Control = null


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	_build_panel()
	_build_laser()


func host_control(ctrl: Control) -> void:
	if viewport == null:
		_build_panel()
	if _hosted_control != null and is_instance_valid(_hosted_control):
		if _hosted_control.get_parent() == viewport:
			viewport.remove_child(_hosted_control)
	_hosted_control = ctrl
	if ctrl != null:
		if ctrl.get_parent() != null:
			ctrl.get_parent().remove_child(ctrl)
		viewport.add_child(ctrl)
		ctrl.set_anchors_preset(Control.PRESET_FULL_RECT)
		ctrl.size = Vector2(VIEWPORT_SIZE.x, VIEWPORT_SIZE.y)


func set_controllers(left_c: XRController3D, right_c: XRController3D) -> void:
	_left_ctrl = left_c
	_right_ctrl = right_c


func place_in_front_of(cam: Node3D) -> void:
	if cam == null or not cam.is_inside_tree():
		position = Vector3(0.0, 1.55, -PANEL_DISTANCE)
		return
	var fwd := -cam.global_basis.z
	fwd.y = 0.0
	if fwd.length_squared() < 0.0001:
		fwd = Vector3.FORWARD
	fwd = fwd.normalized()
	global_position = cam.global_position + fwd * PANEL_DISTANCE
	look_at(cam.global_position, Vector3.UP)
	rotate_object_local(Vector3.UP, PI)


func _build_panel() -> void:
	if viewport != null:
		return
	viewport = SubViewport.new()
	viewport.name = "SpatialUIViewport"
	viewport.size = VIEWPORT_SIZE
	viewport.transparent_bg = true
	viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS if visible else SubViewport.UPDATE_DISABLED
	add_child(viewport)

	# Beveled metallic slate frame behind the screen
	var frame := MeshInstance3D.new()
	frame.name = "SpatialUIFrame"
	frame.mesh = VRHandVisual._make_rounded_housing_mesh(Vector3(PANEL_WIDTH + 0.08, PANEL_HEIGHT + 0.08, 0.028), 0.010)
	frame.position = Vector3(0.0, 0.0, -0.022)
	var fmat := StandardMaterial3D.new()
	fmat.albedo_color = Color(0.05, 0.07, 0.11, 0.94)
	fmat.roughness = 0.30
	fmat.metallic = 0.78
	frame.material_override = fmat
	add_child(frame)

	screen_mesh = MeshInstance3D.new()
	screen_mesh.name = "SpatialUIScreen"
	var qm := QuadMesh.new()
	qm.size = Vector2(PANEL_WIDTH, PANEL_HEIGHT)
	screen_mesh.mesh = qm
	screen_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	mat.albedo_texture = viewport.get_texture()
	screen_mesh.material_override = mat
	add_child(screen_mesh)


func _build_laser() -> void:
	_laser_line = MeshInstance3D.new()
	_laser_line.name = "PointerLaser"
	_laser_line.top_level = true
	_laser_line.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var cyl := CylinderMesh.new()
	cyl.top_radius = 0.0025
	cyl.bottom_radius = 0.0025
	cyl.height = 1.0
	cyl.radial_segments = 12
	_laser_line.mesh = cyl
	var lm := StandardMaterial3D.new()
	lm.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	lm.albedo_color = Color(0.32, 0.85, 1.0, 0.85)
	_laser_line.material_override = lm
	_laser_line.visible = false
	add_child(_laser_line)

	_hit_dot = MeshInstance3D.new()
	_hit_dot.name = "PointerDot"
	_hit_dot.top_level = true
	_hit_dot.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var sm := SphereMesh.new()
	sm.radius = 0.014
	sm.height = 0.028
	sm.radial_segments = 16
	sm.rings = 8
	_hit_dot.mesh = sm
	_hit_dot.material_override = lm
	_hit_dot.visible = false
	add_child(_hit_dot)


func _choose_pointer_controller() -> XRController3D:
	var candidates: Array[XRController3D] = []
	if _right_ctrl != null and is_instance_valid(_right_ctrl) and _right_ctrl.is_inside_tree():
		candidates.append(_right_ctrl)
	if _left_ctrl != null and is_instance_valid(_left_ctrl) and _left_ctrl.is_inside_tree():
		candidates.append(_left_ctrl)
	if candidates.is_empty():
		return null
	if candidates.size() == 1:
		return candidates[0]
	if _trigger_down and _active_ctrl != null and is_instance_valid(_active_ctrl) and candidates.has(_active_ctrl):
		return _active_ctrl
	for c in candidates:
		var tv: float = c.get_float("trigger") if c.has_method("get_float") else 0.0
		if tv >= 0.55:
			return c
	var best_ctrl: XRController3D = null
	var best_score := INF
	var plane_n := screen_mesh.global_basis.z.normalized()
	for c in candidates:
		var origin := c.global_position
		var dir := (-c.global_basis.z).normalized()
		var denom := dir.dot(plane_n)
		if absf(denom) < 0.001:
			continue
		var t := (screen_mesh.global_position - origin).dot(plane_n) / denom
		if t <= 0.05 or t > 8.0:
			continue
		var lh := screen_mesh.to_local(origin + dir * t)
		var u := (lh.x / PANEL_WIDTH) + 0.5
		var v := 0.5 - (lh.y / PANEL_HEIGHT)
		var inside := u >= 0.0 and u <= 1.0 and v >= 0.0 and v <= 1.0
		var score := Vector2(u - 0.5, v - 0.5).length() + (0.0 if inside else 10.0)
		if score < best_score:
			best_score = score
			best_ctrl = c
	if best_ctrl != null:
		return best_ctrl
	return _active_ctrl if (_active_ctrl != null and candidates.has(_active_ctrl)) else candidates[0]


func _process(_delta: float) -> void:
	if viewport != null:
		var want_mode := SubViewport.UPDATE_ALWAYS if visible else SubViewport.UPDATE_DISABLED
		if viewport.render_target_update_mode != want_mode:
			viewport.render_target_update_mode = want_mode
	if not visible or screen_mesh == null or not is_inside_tree():
		if _laser_line != null:
			_laser_line.visible = false
		if _hit_dot != null:
			_hit_dot.visible = false
		return
	var ctrl := _choose_pointer_controller()
	_active_ctrl = ctrl
	if ctrl == null or not is_instance_valid(ctrl) or not ctrl.is_inside_tree():
		_release_trigger_if_held()
		return

	var trig: float = ctrl.get_float("trigger") if ctrl.has_method("get_float") else 0.0
	var want_down := trig >= 0.65 if not _trigger_down else trig > 0.45

	var origin := ctrl.global_position
	var dir := (-ctrl.global_basis.z).normalized()
	var plane_n := screen_mesh.global_basis.z.normalized()
	var denom := dir.dot(plane_n)
	var t := MISS_LASER_LENGTH
	var hit := origin + dir * t
	var inside := false
	var u := 0.5
	var v := 0.5
	if absf(denom) >= 0.001:
		var raw_t := (screen_mesh.global_position - origin).dot(plane_n) / denom
		if raw_t > 0.05 and raw_t <= 8.0:
			var cand_hit := origin + dir * raw_t
			var local_hit := screen_mesh.to_local(cand_hit)
			u = (local_hit.x / PANEL_WIDTH) + 0.5
			v = 0.5 - (local_hit.y / PANEL_HEIGHT)
			inside = u >= 0.0 and u <= 1.0 and v >= 0.0 and v <= 1.0
			if inside:
				t = raw_t
				hit = cand_hit
			else:
				t = minf(raw_t, MISS_LASER_LENGTH)
				hit = origin + dir * t

	_laser_line.visible = true
	_laser_line.global_position = origin.lerp(hit, 0.5)
	var ref := Vector3.UP if absf(dir.dot(Vector3.UP)) < 0.92 else Vector3.RIGHT
	var x := dir.cross(ref).normalized()
	var z := x.cross(dir).normalized()
	# P1-27: Encode laser length directly in Y basis vector so scale is not reset.
	_laser_line.global_basis = Basis(x, dir * t, z)
	_hit_dot.visible = inside
	if inside:
		_hit_dot.global_position = hit + plane_n * 0.006
		_inject_pointer(Vector2(u * VIEWPORT_SIZE.x, v * VIEWPORT_SIZE.y), want_down, ctrl)
	elif not want_down and _trigger_down:
		_send_trigger_event(false, _last_uv, ctrl)


func _release_trigger_if_held() -> void:
	if _trigger_down:
		_send_trigger_event(false, _last_uv, null)


func _send_trigger_event(down: bool, vp_pos: Vector2, ctrl: XRController3D) -> void:
	_trigger_down = down
	if viewport == null:
		return
	var btn := InputEventMouseButton.new()
	btn.button_index = MOUSE_BUTTON_LEFT
	btn.pressed = down
	btn.button_mask = MOUSE_BUTTON_MASK_LEFT if down else 0
	btn.position = vp_pos
	btn.global_position = vp_pos
	viewport.push_input(btn)
	if down and ctrl != null:
		XRManager.trigger_haptic("right" if ctrl == _right_ctrl else "left", 0.25, 0.04)


func _inject_pointer(vp_pos: Vector2, want_down: bool, ctrl: XRController3D) -> void:
	if viewport == null:
		return
	var motion := InputEventMouseMotion.new()
	motion.position = vp_pos
	motion.global_position = vp_pos
	motion.relative = vp_pos - _last_uv
	motion.button_mask = MOUSE_BUTTON_MASK_LEFT if _trigger_down else 0
	_last_uv = vp_pos
	viewport.push_input(motion)
	if want_down != _trigger_down:
		_send_trigger_event(want_down, vp_pos, ctrl)
