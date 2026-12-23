extends Node
## Lightweight pooled spark, blaster impact, Force shockwave, and fire emitter VFX factory.

var _force_shader: Shader
var _fire_shader: Shader
var _smoke_shader: Shader
var _spark_shader: Shader


func _ready() -> void:
	if ResourceLoader.exists("res://assets/shaders/force_distortion.gdshader"):
		_force_shader = load("res://assets/shaders/force_distortion.gdshader")
	if ResourceLoader.exists("res://assets/shaders/fire_embers.gdshader"):
		_fire_shader = load("res://assets/shaders/fire_embers.gdshader")
	if ResourceLoader.exists("res://assets/shaders/volumetric_smoke_particle.gdshader"):
		_smoke_shader = load("res://assets/shaders/volumetric_smoke_particle.gdshader")
	if ResourceLoader.exists("res://assets/shaders/soft_spark_particle.gdshader"):
		_spark_shader = load("res://assets/shaders/soft_spark_particle.gdshader")


func spawn_spark_burst(pos: Vector3, color: Color = Color(1.0, 0.85, 0.4), count: int = 12) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var parent := get_tree().current_scene
	if parent == null:
		return
	var p := GPUParticles3D.new()
	p.one_shot = true
	p.explosiveness = 0.92
	p.amount = count
	p.lifetime = 0.34
	var pm := ParticleProcessMaterial.new()
	pm.direction = Vector3(0, 1, 0)
	pm.spread = 82.0
	pm.initial_velocity_min = 3.0
	pm.initial_velocity_max = 7.2
	pm.gravity = Vector3(0, -13.0, 0)
	pm.damping_min = 2.0
	pm.damping_max = 4.5
	pm.scale_min = 0.08
	pm.scale_max = 0.19
	var grad := Gradient.new()
	grad.set_color(0, Color(color.r, color.g, color.b, 1.0))
	grad.set_color(1, Color(color.r * 0.65, color.g * 0.45, color.b * 0.35, 0.0))
	var gtex := GradientTexture1D.new()
	gtex.gradient = grad
	pm.color_ramp = gtex
	p.process_material = pm
	var quad := QuadMesh.new()
	quad.size = Vector2(0.14, 0.14)
	if _spark_shader != null:
		var sm := ShaderMaterial.new()
		sm.shader = _spark_shader
		sm.set_shader_parameter("core_intensity", 6.2)
		sm.set_shader_parameter("halo_softness", 2.8)
		quad.material = sm
	else:
		var mat := StandardMaterial3D.new()
		mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		mat.albedo_color = color
		mat.emission_enabled = true
		mat.emission = color
		mat.emission_energy_multiplier = 4.5
		quad.material = mat
	p.draw_pass_1 = quad
	parent.add_child(p)
	p.global_position = pos
	p.emitting = true
	var t := get_tree().create_timer(0.65)
	t.timeout.connect(func():
		if is_instance_valid(p):
			p.queue_free()
	)


func spawn_force_ring(pos: Vector3, dir: Vector3, max_radius: float = 4.5) -> void:
	if DisplayServer.get_name() == "headless" or _force_shader == null:
		return
	var parent := get_tree().current_scene
	if parent == null:
		return
	var mi := MeshInstance3D.new()
	var quad := QuadMesh.new()
	quad.size = Vector2(1.0, 1.0)
	mi.mesh = quad
	var mat := ShaderMaterial.new()
	mat.shader = _force_shader
	mat.set_shader_parameter("strength", 1.3)
	mat.set_shader_parameter("fade", 1.0)
	mi.material_override = mat
	parent.add_child(mi)
	mi.global_position = pos + dir.normalized() * 0.8
	var safe_dir := dir.normalized()
	if abs(safe_dir.y) < 0.99:
		mi.look_at(mi.global_position + safe_dir, Vector3.UP)
	var tw := parent.create_tween()
	tw.set_parallel(true)
	tw.tween_property(mi, "scale", Vector3(max_radius, max_radius, 1.0), 0.36)
	tw.tween_property(mi, "global_position", pos + safe_dir * 7.5, 0.36)
	tw.tween_method(func(v: float): mat.set_shader_parameter("fade", v), 1.0, 0.0, 0.36)
	tw.chain().tween_callback(mi.queue_free)


func create_force_grip_aura() -> ForceGripAura:
	return ForceGripAura.new()


func create_fire_node(pos: Vector3, scale_factor: float = 1.0, cast_light: bool = true) -> Node3D:
	var root := Node3D.new()
	root.position = pos
	# Layered turbulent FBM flame cards with varied height/speed & controlled AgX peak intensity.
	var card_specs := [
		{"w": 1.45, "h": 2.05, "y": 0.92, "spd": 2.15, "int": 2.15, "yaw": 0.0},
		{"w": 1.15, "h": 1.72, "y": 0.78, "spd": 2.65, "int": 1.95, "yaw": 58.0},
	]
	for spec in card_specs:
		var mi := MeshInstance3D.new()
		var quad := QuadMesh.new()
		quad.size = Vector2(float(spec["w"]) * scale_factor, float(spec["h"]) * scale_factor)
		mi.mesh = quad
		mi.position = Vector3(0.0, float(spec["y"]) * scale_factor, 0.0)
		mi.rotation_degrees = Vector3(0.0, float(spec["yaw"]), 0.0)
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		if _fire_shader != null:
			var sm := ShaderMaterial.new()
			sm.shader = _fire_shader
			sm.set_shader_parameter("speed", float(spec["spd"]))
			sm.set_shader_parameter("intensity", float(spec["int"]))
			mi.material_override = sm
		root.add_child(mi)

	# Rising incandescent ember particles (soft feathered radial billboards)
	var embers := GPUParticles3D.new()
	embers.name = "FireEmbers"
	embers.amount = 28
	embers.lifetime = 2.1
	embers.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var pm := ParticleProcessMaterial.new()
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	pm.emission_sphere_radius = 0.48 * scale_factor
	pm.direction = Vector3(0, 1, 0)
	pm.spread = 24.0
	pm.initial_velocity_min = 0.9
	pm.initial_velocity_max = 2.4
	pm.gravity = Vector3(0, 0.45, 0)
	pm.turbulence_enabled = true
	pm.turbulence_noise_strength = 1.4
	pm.turbulence_noise_scale = 2.2
	pm.scale_min = 0.05
	pm.scale_max = 0.13
	var eg := Gradient.new()
	eg.set_color(0, Color(1.0, 0.78, 0.34, 0.0))
	eg.add_point(0.18, Color(1.0, 0.62, 0.18, 1.0))
	eg.set_color(eg.get_point_count() - 1, Color(0.95, 0.25, 0.04, 0.0))
	var eg_tex := GradientTexture1D.new()
	eg_tex.gradient = eg
	pm.color_ramp = eg_tex
	embers.process_material = pm
	var eq := QuadMesh.new()
	eq.size = Vector2(0.085, 0.085)
	if _spark_shader != null:
		var esm := ShaderMaterial.new()
		esm.shader = _spark_shader
		esm.set_shader_parameter("core_intensity", 5.2)
		esm.set_shader_parameter("halo_softness", 2.5)
		eq.material = esm
	else:
		var dmat := StandardMaterial3D.new()
		dmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		dmat.albedo_color = Color(1.0, 0.65, 0.2)
		dmat.emission_enabled = true
		dmat.emission = Color(1.0, 0.5, 0.12)
		dmat.emission_energy_multiplier = 4.0
		eq.material = dmat
	embers.draw_pass_1 = eq
	root.add_child(embers)

	# Billowing dark volumetric smoke plume catching warm fire underglow near the base
	if _smoke_shader != null:
		var smoke := GPUParticles3D.new()
		smoke.name = "FireSmoke"
		smoke.amount = 18
		smoke.lifetime = 3.6
		smoke.position = Vector3(0.0, 0.85 * scale_factor, 0.0)
		smoke.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var spm := ParticleProcessMaterial.new()
		spm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
		spm.emission_sphere_radius = 0.36 * scale_factor
		spm.direction = Vector3(0.10, 1.0, 0.04)
		spm.spread = 18.0
		spm.initial_velocity_min = 0.95
		spm.initial_velocity_max = 1.65
		spm.gravity = Vector3(0.15, 0.22, 0.05)
		spm.angular_velocity_min = -18.0
		spm.angular_velocity_max = 18.0
		spm.scale_min = 1.0 * scale_factor
		spm.scale_max = 2.4 * scale_factor
		var sc := Curve.new()
		sc.add_point(Vector2(0.0, 0.45))
		sc.add_point(Vector2(0.45, 0.95))
		sc.add_point(Vector2(1.0, 1.45))
		var sc_tex := CurveTexture.new()
		sc_tex.curve = sc
		spm.scale_curve = sc_tex
		var sg := Gradient.new()
		sg.set_color(0, Color(0.95, 0.42, 0.12, 0.0))
		sg.add_point(0.18, Color(0.85, 0.36, 0.12, 0.62))
		sg.add_point(0.55, Color(0.28, 0.24, 0.24, 0.48))
		sg.set_color(sg.get_point_count() - 1, Color(0.16, 0.18, 0.22, 0.0))
		var sg_tex := GradientTexture1D.new()
		sg_tex.gradient = sg
		spm.color_ramp = sg_tex
		smoke.process_material = spm
		var sq := QuadMesh.new()
		sq.size = Vector2(1.35, 1.35)
		var ssm := ShaderMaterial.new()
		ssm.shader = _smoke_shader
		ssm.set_shader_parameter("opacity", 0.46)
		ssm.set_shader_parameter("underglow_strength", 0.85)
		sq.material = ssm
		smoke.draw_pass_1 = sq
		root.add_child(smoke)

	if cast_light:
		var light := OmniLight3D.new()
		light.name = "FireLight"
		light.light_color = Color(1.0, 0.46, 0.14)
		light.light_energy = 2.5 * scale_factor
		light.light_specular = 0.55
		light.light_volumetric_fog_energy = 1.6
		light.omni_range = 12.0 * scale_factor
		light.omni_attenuation = 1.35
		light.shadow_enabled = false # Keep dynamic shadow budget lean for GTX 1650
		light.position = Vector3(0.0, 1.25 * scale_factor, 0.0)
		root.add_child(light)
	return root
