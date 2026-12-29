class_name ForceTetherArc
extends Node3D
## Elastic camera-facing cubic Bezier Force tether ribbon connecting the Jedi's palm
## to a telekinetically grabbed or Force-held target (flatscreen & VR stereo-safe).
##
## - 18-segment camera-facing ImmediateMesh triangle strip using the main camera position
##   so both VR eyes agree without billboard divergence.
## - Velocity-lagged elastic cubic Bezier control points create whip-lag during rapid swings
##   and snap razor-taut during Force Pull or Telekinetic Crush.
## - PC tier renders an additional thin helical braided energy filament; Quest 3 / Mobile
##   stays single-ribbon for draw-call efficiency.
## - Uses canonical `res://assets/shaders/force_tether_ribbon.gdshader` with an automatic
##   unshaded additive StandardMaterial3D fallback when the shader is not yet present.

const SEGMENT_COUNT := 18
const TETHER_SHADER_PATH := "res://assets/shaders/force_tether_ribbon.gdshader"

const BASE_WIDTH_START := 0.022
const BASE_WIDTH_MID := 0.052
const BASE_WIDTH_END := 0.032

var _active: bool = false
var _built: bool = false
var _time: float = 0.0
var _lagged_vel: Vector3 = Vector3.ZERO
var _mid_lag_offset: Vector3 = Vector3.ZERO
var _is_mobile: bool = false

var _main_imm: ImmediateMesh = null
var _main_mesh: MeshInstance3D = null
var _main_shader_mat: ShaderMaterial = null
var _main_fallback_mat: StandardMaterial3D = null

var _braid_imm: ImmediateMesh = null
var _braid_mesh: MeshInstance3D = null
var _braid_shader_mat: ShaderMaterial = null
var _braid_fallback_mat: StandardMaterial3D = null


func _ready() -> void:
	name = "ForceTetherArc"
	top_level = true
	_ensure_built()


func _ensure_built() -> void:
	if _built:
		return
	_built = true
	_is_mobile = _detect_mobile_tier()
	if DisplayServer.get_name() == "headless":
		return

	var shader: Shader = null
	if ResourceLoader.exists(TETHER_SHADER_PATH):
		shader = load(TETHER_SHADER_PATH) as Shader

	_main_imm = ImmediateMesh.new()
	_main_mesh = MeshInstance3D.new()
	_main_mesh.name = "ForceTetherMainRibbon"
	_main_mesh.mesh = _main_imm
	_main_mesh.top_level = true
	_main_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if shader != null:
		_main_shader_mat = ShaderMaterial.new()
		_main_shader_mat.shader = shader
		_main_shader_mat.set_shader_parameter("tether_color", Color(0.28, 0.88, 1.0, 1.0))
		_main_shader_mat.set_shader_parameter("tension", 0.25)
		_main_shader_mat.set_shader_parameter("crush_amount", 0.0)
		_main_shader_mat.set_shader_parameter("intensity", 1.15)
		_main_shader_mat.set_shader_parameter("scroll_speed", 3.2)
		_main_mesh.material_override = _main_shader_mat
	else:
		_main_fallback_mat = _build_fallback_material(0.78)
		_main_mesh.material_override = _main_fallback_mat
	_main_mesh.visible = false
	add_child(_main_mesh)

	if not _is_mobile:
		_braid_imm = ImmediateMesh.new()
		_braid_mesh = MeshInstance3D.new()
		_braid_mesh.name = "ForceTetherBraidRibbon"
		_braid_mesh.mesh = _braid_imm
		_braid_mesh.top_level = true
		_braid_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		if shader != null:
			_braid_shader_mat = ShaderMaterial.new()
			_braid_shader_mat.shader = shader
			_braid_shader_mat.set_shader_parameter("tether_color", Color(0.62, 0.94, 1.0, 1.0))
			_braid_shader_mat.set_shader_parameter("tension", 0.35)
			_braid_shader_mat.set_shader_parameter("crush_amount", 0.0)
			_braid_shader_mat.set_shader_parameter("intensity", 0.85)
			_braid_shader_mat.set_shader_parameter("scroll_speed", 4.6)
			_braid_mesh.material_override = _braid_shader_mat
		else:
			_braid_fallback_mat = _build_fallback_material(0.48)
			_braid_mesh.material_override = _braid_fallback_mat
		_braid_mesh.visible = false
		add_child(_braid_mesh)


func _build_fallback_material(alpha_val: float) -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	mat.vertex_color_use_as_albedo = true
	mat.albedo_color = Color(1.0, 1.0, 1.0, alpha_val)
	return mat


func _detect_mobile_tier() -> bool:
	if OS.has_feature("android") or OS.has_feature("mobile"):
		return true
	var gcfg := get_node_or_null("/root/GameConfig")
	if gcfg != null and gcfg.has_method("is_mobile_renderer") and bool(gcfg.call("is_mobile_renderer")):
		return true
	var xrm := get_node_or_null("/root/XRManager")
	if xrm != null and xrm.has_method("is_quest_standalone") and bool(xrm.call("is_quest_standalone")):
		return true
	return false


func set_active(active: bool) -> void:
	_active = active
	if not active:
		_lagged_vel = Vector3.ZERO
		_mid_lag_offset = Vector3.ZERO
		if _main_mesh != null and is_instance_valid(_main_mesh):
			_main_mesh.visible = false
		if _braid_mesh != null and is_instance_valid(_braid_mesh):
			_braid_mesh.visible = false


func is_active() -> bool:
	return _active


## Updates the 18-segment cubic Bezier tether ribbon between `start_pos` (palm) and `end_pos` (target).
## `flow_sign` (+1 forward from palm to target, -1 reverse during Force Pull) and `palm_forward` are optional.
func update_tether(
	start_pos: Vector3,
	end_pos: Vector3,
	target_vel: Vector3,
	tension: float,
	crush_progress: float,
	tint: Color,
	delta: float,
	flow_sign: float = 1.0,
	palm_forward: Vector3 = Vector3.ZERO
) -> void:
	_ensure_built()
	if not _active:
		set_active(true)
	var dt := maxf(delta, 0.001)
	_time += dt

	var span := end_pos - start_pos
	var dist := span.length()
	if dist < 0.14 or not is_inside_tree():
		if _main_mesh != null and is_instance_valid(_main_mesh):
			_main_mesh.visible = false
		if _braid_mesh != null and is_instance_valid(_braid_mesh):
			_braid_mesh.visible = false
		return

	if DisplayServer.get_name() == "headless" or _main_imm == null or _main_mesh == null:
		return

	var t_clamped := clampf(tension, 0.0, 1.0)
	var crush := clampf(crush_progress, 0.0, 1.0)
	var dir := span / dist

	# Elastic midpoint velocity lag: fast swings bend the tether smoothly, crush/high tension pulls it taut.
	var lag_rate := lerpf(9.5, 18.0, maxf(t_clamped, crush))
	_lagged_vel = _lagged_vel.lerp(target_vel.limit_length(16.0), 1.0 - exp(-lag_rate * dt))
	var desired_lag := -_lagged_vel * lerpf(0.15, 0.04, maxf(t_clamped, crush))
	_mid_lag_offset = _mid_lag_offset.lerp(desired_lag, 1.0 - exp(-12.0 * dt))

	var fwd_p1 := dir
	if palm_forward.length_squared() > 0.001:
		var pf := palm_forward.normalized()
		if pf.dot(dir) > 0.15:
			fwd_p1 = pf.lerp(dir, lerpf(0.35, 0.85, maxf(t_clamped, crush))).normalized()

	var p0 := start_pos
	var p3 := end_pos
	var p1_len := clampf(dist * 0.30, 0.30, 2.2)
	var p1 := p0 + fwd_p1 * p1_len
	var arch_lift := lerpf(0.26, 0.03, maxf(t_clamped, crush)) * clampf(dist / 5.0, 0.25, 1.25)
	var p2 := p3 - dir * clampf(dist * 0.26, 0.25, 1.9) + _mid_lag_offset + Vector3.UP * arch_lift

	var cam_pos := _resolve_camera_position(start_pos, end_pos)
	var eff_tint := tint
	if crush > 0.01:
		var hot_tint := Color(1.0, 0.86, 0.72, tint.a)
		eff_tint = tint.lerp(hot_tint, crush * 0.55)

	var scroll_spd := lerpf(2.8, 7.2, maxf(t_clamped, crush)) * (1.0 if flow_sign >= 0.0 else -1.0)
	var intensity := lerpf(0.95, 1.85, maxf(t_clamped * 0.75, crush))

	if _main_shader_mat != null:
		_main_shader_mat.set_shader_parameter("tether_color", eff_tint)
		_main_shader_mat.set_shader_parameter("tension", t_clamped)
		_main_shader_mat.set_shader_parameter("crush_amount", crush)
		_main_shader_mat.set_shader_parameter("intensity", intensity)
		_main_shader_mat.set_shader_parameter("scroll_speed", scroll_spd)
	elif _main_fallback_mat != null:
		_main_fallback_mat.albedo_color = Color(1.0, 1.0, 1.0, lerpf(0.55, 0.92, maxf(t_clamped, crush)))

	var base_points: PackedVector3Array = PackedVector3Array()
	base_points.resize(SEGMENT_COUNT + 1)
	for i in range(SEGMENT_COUNT + 1):
		var u := float(i) / float(SEGMENT_COUNT)
		var pt := _eval_cubic_bezier(p0, p1, p2, p3, u)
		if crush > 0.05:
			var env := sin(u * PI)
			var vib_amp := (0.012 + 0.032 * crush) * env
			var ref_up := Vector3.UP if absf(dir.dot(Vector3.UP)) < 0.92 else Vector3.RIGHT
			var perp_a := dir.cross(ref_up).normalized()
			var perp_b := dir.cross(perp_a).normalized()
			pt += perp_a * sin(_time * 46.0 + u * 22.0) * vib_amp
			pt += perp_b * cos(_time * 53.0 - u * 19.0) * vib_amp
		base_points[i] = pt

	_rebuild_ribbon(_main_imm, base_points, cam_pos, t_clamped, crush, eff_tint, 1.0)
	_main_mesh.visible = true

	if _braid_imm != null and _braid_mesh != null:
		if _braid_shader_mat != null:
			_braid_shader_mat.set_shader_parameter("tether_color", eff_tint.lightened(0.24))
			_braid_shader_mat.set_shader_parameter("tension", t_clamped)
			_braid_shader_mat.set_shader_parameter("crush_amount", crush)
			_braid_shader_mat.set_shader_parameter("intensity", intensity * 0.80)
			_braid_shader_mat.set_shader_parameter("scroll_speed", scroll_spd * 1.38)
		elif _braid_fallback_mat != null:
			_braid_fallback_mat.albedo_color = Color(1.0, 1.0, 1.0, lerpf(0.32, 0.62, maxf(t_clamped, crush)))

		var braid_points: PackedVector3Array = PackedVector3Array()
		braid_points.resize(SEGMENT_COUNT + 1)
		var ref_axis := Vector3.UP if absf(dir.dot(Vector3.UP)) < 0.92 else Vector3.RIGHT
		var bx := dir.cross(ref_axis).normalized()
		var by := dir.cross(bx).normalized()
		var helix_rad := lerpf(0.055, 0.022, maxf(t_clamped * 0.7, crush))
		var helix_turns := lerpf(2.2, 4.4, crush)
		var helix_phase := _time * (5.5 + 7.5 * crush) * (1.0 if flow_sign >= 0.0 else -1.0)
		for i in range(SEGMENT_COUNT + 1):
			var u := float(i) / float(SEGMENT_COUNT)
			var env := sin(u * PI)
			var ang := u * TAU * helix_turns - helix_phase
			braid_points[i] = base_points[i] + (bx * cos(ang) + by * sin(ang)) * (helix_rad * env)
		_rebuild_ribbon(_braid_imm, braid_points, cam_pos, t_clamped, crush, eff_tint.lightened(0.18), 0.45)
		_braid_mesh.visible = true


func _rebuild_ribbon(
	imm: ImmediateMesh,
	points: PackedVector3Array,
	cam_pos: Vector3,
	tension: float,
	crush: float,
	tint: Color,
	width_mult: float
) -> void:
	var n := points.size()
	if n < 2:
		return
	imm.clear_surfaces()
	imm.surface_begin(Mesh.PRIMITIVE_TRIANGLE_STRIP)
	var energy_w := lerpf(0.92, 1.38, maxf(tension * 0.65, crush))
	for i in n:
		var u := float(i) / float(n - 1)
		var p := points[i]
		var tangent := points[mini(i + 1, n - 1)] - points[maxi(i - 1, 0)]
		if tangent.length_squared() < 0.00001:
			tangent = Vector3.FORWARD
		else:
			tangent = tangent.normalized()
		var to_cam := cam_pos - p
		if to_cam.length_squared() < 0.00001:
			to_cam = Vector3.UP
		else:
			to_cam = to_cam.normalized()
		var side := tangent.cross(to_cam)
		if side.length_squared() < 0.00001:
			side = tangent.cross(Vector3.UP)
			if side.length_squared() < 0.00001:
				side = Vector3.RIGHT
		side = side.normalized()

		# Dynamic taper: slim at palm, fuller mid-stream, converging tightly onto target.
		var w_end := lerpf(BASE_WIDTH_START, BASE_WIDTH_END, u)
		var mid_bulge := sin(u * PI)
		var half_w := lerpf(w_end, BASE_WIDTH_MID, mid_bulge * 0.78) * energy_w * width_mult

		# Smooth endpoint fade & pulsing energy sheen (works identically in shader & fallback material).
		var end_fade := smoothstep(0.0, 0.09, u) * smoothstep(1.0, 0.88, u)
		var pulse := 0.84 + 0.16 * sin(u * 14.0 - _time * 10.0)
		var alpha := clampf(end_fade * pulse * tint.a, 0.0, 1.0)
		var vc := Color(tint.r, tint.g, tint.b, alpha)

		imm.surface_set_color(vc)
		imm.surface_set_uv(Vector2(u, 0.0))
		imm.surface_add_vertex(p - side * half_w)

		imm.surface_set_color(vc)
		imm.surface_set_uv(Vector2(u, 1.0))
		imm.surface_add_vertex(p + side * half_w)
	imm.surface_end()


func _resolve_camera_position(start_pos: Vector3, end_pos: Vector3) -> Vector3:
	var vp := get_viewport()
	if vp != null:
		var cam := vp.get_camera_3d()
		if cam != null and cam.is_inside_tree():
			return cam.global_position
	return start_pos.lerp(end_pos, 0.5) + Vector3.UP * 2.0


static func _eval_cubic_bezier(p0: Vector3, p1: Vector3, p2: Vector3, p3: Vector3, t: float) -> Vector3:
	var inv := 1.0 - t
	var inv2 := inv * inv
	var t2 := t * t
	return p0 * (inv2 * inv) + p1 * (3.0 * inv2 * t) + p2 * (3.0 * inv * t2) + p3 * (t2 * t)
