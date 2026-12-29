class_name ForcePushChargeAura
extends Node3D
## Self-updating inward-gathering palm aura shown while charging a Force Push (flatscreen & VR).
##
## Features:
## - Inward-converging GPUParticles3D Force motes pulled toward the palm with orbital swirl
##   (14 mobile / 28 PC, fixed at init to avoid Vulkan SSBO reallocations).
## - Dual phase-staggered collapsing kinetic shock rings streaming continuously inward.
## - Contracting palm energy gather lens (PC-only camera-billboarded QuadMesh optical air-refraction
##   lens when `force_refract_distortion.gdshader` is available, zero-copy 24x16 SphereMesh additive
##   fallback on Quest 3 / mobile).
## - Full-charge compression snap ring flare + pulsing cyan-to-incandescent palm light.

const SPARK_SHADER_PATH := "res://assets/shaders/soft_spark_particle.gdshader"
const RING_SHADER_PATH := "res://assets/shaders/force_distortion.gdshader"
const REFRACT_SHADER_PATH := "res://assets/shaders/force_refract_distortion.gdshader"

const COLOR_CYAN_LOW := Color(0.32, 0.80, 1.0, 1.0)
const COLOR_CYAN_HOT := Color(0.84, 0.96, 1.0, 1.0)

var _charge_ratio: float = 0.0
var _time: float = 0.0
var _is_mobile: bool = false
var _full_charge_snapped: bool = false
var _snap_timer: float = 0.0

var _orb: MeshInstance3D = null
var _orb_shader_mat: ShaderMaterial = null
var _orb_fallback_mat: StandardMaterial3D = null
var _ring: MeshInstance3D = null
var _ring_mat: ShaderMaterial = null
var _ring_inner: MeshInstance3D = null
var _ring_inner_mat: ShaderMaterial = null
var _snap_ring: MeshInstance3D = null
var _snap_ring_mat: ShaderMaterial = null
var _gather_shell: MeshInstance3D = null
var _gather_shell_shader_mat: ShaderMaterial = null
var _gather_shell_fallback_mat: StandardMaterial3D = null
var _gather_shell_is_refract: bool = false
var _gather_motes: GPUParticles3D = null
var _gather_motes_mat: ParticleProcessMaterial = null
var _light: OmniLight3D = null


func _ready() -> void:
	name = "ForcePushChargeAura"
	_is_mobile = _detect_mobile_tier()

	_orb = MeshInstance3D.new()
	_orb.name = "ChargeOrb"
	_orb.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var oq := QuadMesh.new()
	oq.size = Vector2(1.0, 1.0)
	if ResourceLoader.exists(SPARK_SHADER_PATH):
		_orb_shader_mat = ShaderMaterial.new()
		_orb_shader_mat.shader = load(SPARK_SHADER_PATH)
		_orb_shader_mat.set_shader_parameter("core_intensity", 5.8)
		_orb_shader_mat.set_shader_parameter("halo_softness", 2.9)
		_orb_shader_mat.set_shader_parameter("tint_color", COLOR_CYAN_LOW)
		oq.material = _orb_shader_mat
	else:
		_orb_fallback_mat = StandardMaterial3D.new()
		_orb_fallback_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_orb_fallback_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		_orb_fallback_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		_orb_fallback_mat.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
		_orb_fallback_mat.albedo_color = Color(0.55, 0.90, 1.0, 0.9)
		oq.material = _orb_fallback_mat
	_orb.mesh = oq
	_orb.scale = Vector3.ONE * 0.14
	add_child(_orb)

	if DisplayServer.get_name() != "headless":
		_build_visual_layers()

	_light = OmniLight3D.new()
	_light.name = "ChargeLight"
	_light.light_color = Color(0.48, 0.86, 1.0)
	_light.light_energy = 0.7
	_light.omni_range = 2.8
	_light.omni_attenuation = 1.35
	_light.shadow_enabled = false
	add_child(_light)


func _detect_mobile_tier() -> bool:
	if OS.has_feature("android") or OS.has_feature("mobile"):
		return true
	var gcfg := get_node_or_null("/root/GameConfig")
	if gcfg != null and gcfg.has_method("is_mobile_renderer") and gcfg.call("is_mobile_renderer") == true:
		return true
	var xrm := get_node_or_null("/root/XRManager")
	if xrm != null and xrm.has_method("is_quest_standalone") and xrm.call("is_quest_standalone") == true:
		return true
	return false


func _build_visual_layers() -> void:
	# Dual phase-staggered inward-collapsing kinetic rings.
	if ResourceLoader.exists(RING_SHADER_PATH):
		var ring_shader := load(RING_SHADER_PATH) as Shader
		if ring_shader != null:
			_ring = _create_ring_quad("ChargeRingOuter", ring_shader)
			_ring_mat = _ring.material_override as ShaderMaterial
			add_child(_ring)

			_ring_inner = _create_ring_quad("ChargeRingInner", ring_shader)
			_ring_inner_mat = _ring_inner.material_override as ShaderMaterial
			add_child(_ring_inner)

			_snap_ring = _create_ring_quad("ChargeFullSnapRing", ring_shader)
			_snap_ring_mat = _snap_ring.material_override as ShaderMaterial
			_snap_ring.visible = false
			add_child(_snap_ring)

	# Contracting palm energy gather shell (PC camera-billboarded QuadMesh refractive lens or mobile 24x16 SphereMesh fallback).
	_gather_shell = MeshInstance3D.new()
	_gather_shell.name = "ChargeGatherShell"
	_gather_shell.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if not _is_mobile and ResourceLoader.exists(REFRACT_SHADER_PATH):
		var rsh := load(REFRACT_SHADER_PATH) as Shader
		if rsh != null:
			var rquad := QuadMesh.new()
			rquad.size = Vector2(1.0, 1.0)
			_gather_shell.mesh = rquad
			_gather_shell_shader_mat = ShaderMaterial.new()
			_gather_shell_shader_mat.shader = rsh
			_gather_shell_shader_mat.set_shader_parameter("strength", 0.65)
			_gather_shell_shader_mat.set_shader_parameter("fade", 0.55)
			_gather_shell_shader_mat.set_shader_parameter("tint_color", COLOR_CYAN_LOW)
			_gather_shell.material_override = _gather_shell_shader_mat
			_gather_shell_is_refract = true
	if _gather_shell.material_override == null:
		var sphere := SphereMesh.new()
		sphere.radius = 0.5
		sphere.height = 1.0
		sphere.radial_segments = 24
		sphere.rings = 16
		_gather_shell.mesh = sphere
		_gather_shell_fallback_mat = StandardMaterial3D.new()
		_gather_shell_fallback_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_gather_shell_fallback_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		_gather_shell_fallback_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		_gather_shell_fallback_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
		_gather_shell_fallback_mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
		_gather_shell_fallback_mat.albedo_color = Color(0.36, 0.84, 1.0, 0.16)
		_gather_shell.material_override = _gather_shell_fallback_mat
	_gather_shell.scale = Vector3(0.24, 0.24, 1.0) if _gather_shell_is_refract else Vector3.ONE * 0.24
	add_child(_gather_shell)

	# Inward-streaming Force motes pulled toward the palm with orbital swirl.
	_gather_motes = GPUParticles3D.new()
	_gather_motes.name = "ForceGatherMotes"
	_gather_motes.amount = 14 if _is_mobile else 28
	_gather_motes.lifetime = 0.55
	_gather_motes.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var pm := ParticleProcessMaterial.new()
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	pm.emission_sphere_radius = 0.62
	pm.direction = Vector3(0.0, 0.0, 0.0)
	pm.spread = 180.0
	pm.initial_velocity_min = 0.08
	pm.initial_velocity_max = 0.28
	pm.gravity = Vector3.ZERO
	pm.radial_accel_min = -7.8
	pm.radial_accel_max = -4.6
	pm.orbit_velocity_min = 1.4
	pm.orbit_velocity_max = 2.8
	pm.damping_min = 0.6
	pm.damping_max = 1.4
	pm.scale_min = 0.04
	pm.scale_max = 0.10
	var grad := Gradient.new()
	grad.set_color(0, Color(0.32, 0.78, 1.0, 0.0))
	grad.add_point(0.28, Color(0.46, 0.88, 1.0, 0.92))
	grad.add_point(0.75, Color(0.84, 0.96, 1.0, 0.95))
	grad.set_color(grad.get_point_count() - 1, Color(1.0, 1.0, 1.0, 0.0))
	var grad_tex := GradientTexture1D.new()
	grad_tex.gradient = grad
	pm.color_ramp = grad_tex
	_gather_motes_mat = pm
	_gather_motes.process_material = pm

	var mquad := QuadMesh.new()
	mquad.size = Vector2(0.11, 0.11)
	if ResourceLoader.exists(SPARK_SHADER_PATH):
		var msm := ShaderMaterial.new()
		msm.shader = load(SPARK_SHADER_PATH)
		msm.set_shader_parameter("core_intensity", 5.2)
		msm.set_shader_parameter("halo_softness", 2.5)
		mquad.material = msm
	else:
		var mstd := StandardMaterial3D.new()
		mstd.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		mstd.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		mstd.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		mstd.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
		mstd.vertex_color_use_as_albedo = true
		mstd.albedo_color = Color(0.55, 0.92, 1.0, 0.9)
		mquad.material = mstd
	_gather_motes.draw_pass_1 = mquad
	add_child(_gather_motes)


func _create_ring_quad(node_name: String, shader: Shader) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.name = node_name
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var rq := QuadMesh.new()
	rq.size = Vector2(1.0, 1.0)
	mi.mesh = rq
	var mat := ShaderMaterial.new()
	mat.shader = shader
	mat.set_shader_parameter("tint_color", COLOR_CYAN_LOW)
	mat.set_shader_parameter("strength", 1.1)
	mat.set_shader_parameter("fade", 0.55)
	mi.material_override = mat
	mi.scale = Vector3.ONE * 0.45
	return mi


func set_charge(ratio: float) -> void:
	_charge_ratio = clampf(ratio, 0.0, 1.0)
	if _charge_ratio >= 0.96 and not _full_charge_snapped:
		_full_charge_snapped = true
		_snap_timer = 0.24
	elif _charge_ratio < 0.70:
		_full_charge_snapped = false


func _process(delta: float) -> void:
	_time += delta
	var c := _charge_ratio
	var col := COLOR_CYAN_LOW.lerp(COLOR_CYAN_HOT, c * 0.75)
	var pulse := 1.0 + sin(_time * (8.0 + 18.0 * c)) * (0.07 + 0.10 * c)

	if _orb != null and is_instance_valid(_orb):
		var snap_boost := 1.0 + (sin((_snap_timer / 0.24) * PI) * 0.35 if _snap_timer > 0.0 else 0.0)
		var s := lerpf(0.14, 0.42, c) * pulse * snap_boost
		_orb.scale = Vector3.ONE * s
		if _orb_shader_mat != null:
			_orb_shader_mat.set_shader_parameter("tint_color", col)
			_orb_shader_mat.set_shader_parameter("core_intensity", lerpf(4.6, 8.2, c))
		elif _orb_fallback_mat != null:
			_orb_fallback_mat.albedo_color = Color(col.r, col.g, col.b, lerpf(0.75, 0.98, c))

	var vp := get_viewport()
	var cam := vp.get_camera_3d() if vp != null else null
	var has_cam := cam != null and cam.is_inside_tree()

	var speed := 1.65 + 2.35 * c
	var cycle_a := fmod(_time * speed, 1.0)
	var cycle_b := fmod(cycle_a + 0.5, 1.0)
	_update_inward_ring(_ring, _ring_mat, cycle_a, c, col, cam, has_cam)
	_update_inward_ring(_ring_inner, _ring_inner_mat, cycle_b, c, col.lightened(0.14), cam, has_cam)

	if _snap_timer > 0.0:
		_snap_timer = maxf(0.0, _snap_timer - delta)
		if _snap_ring != null and is_instance_valid(_snap_ring):
			_snap_ring.visible = _snap_timer > 0.0
			if _snap_ring.visible:
				if has_cam:
					_billboard_to_cam(_snap_ring, cam)
				var u := 1.0 - (_snap_timer / 0.24)
				var ss := lerpf(0.95, 0.14, u * u)
				_snap_ring.scale = Vector3(ss, ss, 1.0)
				if _snap_ring_mat != null:
					_snap_ring_mat.set_shader_parameter("tint_color", COLOR_CYAN_HOT)
					_snap_ring_mat.set_shader_parameter("strength", 2.2)
					_snap_ring_mat.set_shader_parameter("fade", sin(u * PI))
	elif _snap_ring != null and is_instance_valid(_snap_ring) and _snap_ring.visible:
		_snap_ring.visible = false

	if _gather_shell != null and is_instance_valid(_gather_shell):
		# Alternating inward contraction wave layered over rising compression shell size.
		var wave := lerpf(1.18, 0.72, cycle_a)
		if _gather_shell_is_refract:
			if has_cam:
				_billboard_to_cam(_gather_shell, cam)
			var qs := lerpf(0.24, 0.58, c) * pulse
			_gather_shell.scale = Vector3(qs, qs, 1.0)
		else:
			var base_s := lerpf(0.28, 0.16, c) * wave
			_gather_shell.scale = Vector3.ONE * (base_s * pulse)
			_gather_shell.rotate_y(delta * (2.2 + 5.0 * c))
		if _gather_shell_shader_mat != null:
			_gather_shell_shader_mat.set_shader_parameter("strength", lerpf(0.55, 1.55, c))
			_gather_shell_shader_mat.set_shader_parameter("fade", lerpf(0.45, 0.92, c))
			_gather_shell_shader_mat.set_shader_parameter("tint_color", col)
		elif _gather_shell_fallback_mat != null:
			var a := lerpf(0.12, 0.34, c) * (0.7 + 0.3 * sin(cycle_a * PI))
			_gather_shell_fallback_mat.albedo_color = Color(col.r, col.g, col.b, a)

	if _gather_motes_mat != null:
		_gather_motes_mat.emission_sphere_radius = lerpf(0.68, 0.42, c)
		_gather_motes_mat.radial_accel_min = lerpf(-6.0, -13.5, c)
		_gather_motes_mat.radial_accel_max = lerpf(-3.6, -8.5, c)
		_gather_motes_mat.orbit_velocity_min = lerpf(1.2, 2.8, c)
		_gather_motes_mat.orbit_velocity_max = lerpf(2.4, 5.4, c)

	if _light != null and is_instance_valid(_light):
		var snap_light := 1.4 if _snap_timer > 0.0 else 0.0
		_light.light_color = col
		_light.light_energy = (lerpf(0.65, 3.4, c) + snap_light) * pulse
		_light.omni_range = lerpf(2.6, 5.8, c)


func _update_inward_ring(
	ring_node: MeshInstance3D,
	ring_mat: ShaderMaterial,
	cycle: float,
	charge: float,
	col: Color,
	cam: Camera3D,
	has_cam: bool
) -> void:
	if ring_node == null or not is_instance_valid(ring_node):
		return
	if has_cam:
		_billboard_to_cam(ring_node, cam)
	# Ease-in inward collapse so energy visibly accelerates INTO the palm.
	var eased := cycle * cycle
	var rs := lerpf(0.82, 0.12, eased) * lerpf(0.68, 1.24, charge)
	ring_node.scale = Vector3(rs, rs, 1.0)
	if ring_mat != null:
		ring_mat.set_shader_parameter("tint_color", col)
		ring_mat.set_shader_parameter("strength", lerpf(0.80, 1.85, charge))
		ring_mat.set_shader_parameter("fade", sin(cycle * PI) * lerpf(0.42, 0.94, charge))


func _billboard_to_cam(node: Node3D, cam: Camera3D) -> void:
	var to_cam := cam.global_position - node.global_position
	if to_cam.length_squared() > 0.0001:
		var up := Vector3.UP if absf(to_cam.normalized().dot(Vector3.UP)) < 0.96 else Vector3.RIGHT
		node.look_at(cam.global_position, up)
