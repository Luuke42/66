extends Node
## Lightweight pooled spark, blaster impact, Force shockwave, and fire emitter VFX factory (v1.4.0).

const SPARK_POOL_SIZE := 16
const FLASH_POOL_SIZE := 8

var _force_shader: Shader
var _fire_shader: Shader
var _smoke_shader: Shader
var _spark_shader: Shader
var _spark_pool: Array[GPUParticles3D] = []
var _spark_idx: int = 0
var _spark_parent: Node = null
var _flash_pool: Array[Dictionary] = []
var _flash_idx: int = 0
var _flash_parent: Node = null


func _ready() -> void:
	if ResourceLoader.exists("res://assets/shaders/force_distortion.gdshader"):
		_force_shader = load("res://assets/shaders/force_distortion.gdshader")
	if ResourceLoader.exists("res://assets/shaders/fire_embers.gdshader"):
		_fire_shader = load("res://assets/shaders/fire_embers.gdshader")
	if ResourceLoader.exists("res://assets/shaders/volumetric_smoke_particle.gdshader"):
		_smoke_shader = load("res://assets/shaders/volumetric_smoke_particle.gdshader")
	if ResourceLoader.exists("res://assets/shaders/soft_spark_particle.gdshader"):
		_spark_shader = load("res://assets/shaders/soft_spark_particle.gdshader")


func _ensure_spark_pool(parent: Node) -> void:
	if _spark_parent == parent and not _spark_pool.is_empty() and is_instance_valid(_spark_pool[0]):
		return
	for old in _spark_pool:
		if is_instance_valid(old):
			old.queue_free()
	_spark_pool.clear()
	_spark_parent = parent
	_spark_idx = 0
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
		mat.albedo_color = Color(1.0, 0.85, 0.4)
		mat.emission_enabled = true
		mat.emission = Color(1.0, 0.85, 0.4)
		mat.emission_energy_multiplier = 4.5
		quad.material = mat
	for i in SPARK_POOL_SIZE:
		var p := GPUParticles3D.new()
		p.name = "PooledSparkBurst_%d" % i
		p.one_shot = true
		p.emitting = false
		p.explosiveness = 0.92
		p.amount = 18
		p.lifetime = 0.34
		p.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var pm := ParticleProcessMaterial.new()
		pm.direction = Vector3(0, 1, 0)
		pm.spread = 35.0
		pm.initial_velocity_min = 3.2
		pm.initial_velocity_max = 7.4
		pm.gravity = Vector3(0, -13.0, 0)
		pm.damping_min = 2.0
		pm.damping_max = 4.5
		pm.scale_min = 0.08
		pm.scale_max = 0.19
		var grad := Gradient.new()
		grad.set_color(0, Color(1.0, 0.85, 0.4, 1.0))
		grad.set_color(1, Color(0.65, 0.40, 0.20, 0.0))
		var gtex := GradientTexture1D.new()
		gtex.gradient = grad
		pm.color_ramp = gtex
		p.process_material = pm
		p.draw_pass_1 = quad
		parent.add_child(p)
		_spark_pool.append(p)


func spawn_spark_burst(pos: Vector3, color: Color = Color(1.0, 0.85, 0.4), count: int = 12, direction: Vector3 = Vector3.UP, spread_deg: float = 35.0) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var parent := get_tree().current_scene
	if parent == null:
		return
	_ensure_spark_pool(parent)
	if _spark_pool.is_empty():
		return
	var p: GPUParticles3D = _spark_pool[_spark_idx]
	_spark_idx = (_spark_idx + 1) % _spark_pool.size()
	if not is_instance_valid(p):
		return
	var pm := p.process_material as ParticleProcessMaterial
	if pm != null:
		var dir := direction.normalized() if direction.length_squared() > 0.0001 else Vector3.UP
		pm.direction = dir
		pm.spread = clampf(spread_deg, 10.0, 120.0)
		var gtex := pm.color_ramp as GradientTexture1D
		if gtex != null and gtex.gradient != null:
			gtex.gradient.set_color(0, Color(color.r, color.g, color.b, 1.0))
			gtex.gradient.set_color(1, Color(color.r * 0.65, color.g * 0.45, color.b * 0.35, 0.0))
	p.amount = clampi(count, 4, 32)
	p.global_position = pos
	p.restart()
	p.emitting = true


func _process(delta: float) -> void:
	for entry in _flash_pool:
		var timer := float(entry.get("timer", 0.0))
		if timer <= 0.0:
			continue
		var light := entry.get("light", null) as OmniLight3D
		if light == null or not is_instance_valid(light):
			entry["timer"] = 0.0
			continue
		timer -= delta
		entry["timer"] = maxf(timer, 0.0)
		if timer <= 0.0:
			light.light_energy = 0.0
			light.visible = false
		else:
			var dur := maxf(float(entry.get("duration", 0.16)), 0.04)
			var k := clampf(timer / dur, 0.0, 1.0)
			light.light_energy = float(entry.get("peak_energy", 6.5)) * k * k


func _ensure_flash_pool(parent: Node) -> void:
	if _flash_parent == parent and not _flash_pool.is_empty():
		var first_l := _flash_pool[0].get("light", null) as OmniLight3D
		if first_l != null and is_instance_valid(first_l):
			return
	for entry in _flash_pool:
		var old_l := entry.get("light", null) as OmniLight3D
		if old_l != null and is_instance_valid(old_l):
			old_l.queue_free()
	_flash_pool.clear()
	_flash_parent = parent
	_flash_idx = 0
	for i in FLASH_POOL_SIZE:
		var light := OmniLight3D.new()
		light.name = "PooledImpactFlash_%d" % i
		light.shadow_enabled = false
		light.omni_attenuation = 1.3
		light.light_specular = 1.0
		light.light_volumetric_fog_energy = 2.2
		light.light_energy = 0.0
		light.omni_range = 7.5
		light.visible = false
		parent.add_child(light)
		_flash_pool.append({
			"light": light,
			"timer": 0.0,
			"duration": 0.16,
			"peak_energy": 6.5,
		})


func spawn_impact_flash(pos: Vector3, color: Color = Color(0.45, 0.78, 1.0), energy: float = 6.5, light_range: float = 7.5, duration: float = 0.16) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var parent := get_tree().current_scene
	if parent == null:
		return
	_ensure_flash_pool(parent)
	if _flash_pool.is_empty():
		return
	var entry: Dictionary = _flash_pool[_flash_idx]
	_flash_idx = (_flash_idx + 1) % _flash_pool.size()
	var light := entry.get("light", null) as OmniLight3D
	if light == null or not is_instance_valid(light):
		return
	var dur := maxf(duration, 0.04)
	light.global_position = pos
	light.light_color = color
	light.omni_range = light_range
	light.light_energy = energy
	light.visible = true
	entry["timer"] = dur
	entry["duration"] = dur
	entry["peak_energy"] = energy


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
	var is_mobile := OS.has_feature("android") or OS.has_feature("mobile")
	# Single crisp Y-billboard flame card (dropped overlapping duplicate card that doubled overdraw for zero gain).
	var mi := MeshInstance3D.new()
	var quad := QuadMesh.new()
	quad.size = Vector2(1.48 * scale_factor, 2.08 * scale_factor)
	mi.mesh = quad
	mi.position = Vector3(0.0, 0.94 * scale_factor, 0.0)
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if _fire_shader != null:
		var sm := ShaderMaterial.new()
		sm.shader = _fire_shader
		sm.set_shader_parameter("speed", 2.25)
		sm.set_shader_parameter("intensity", 2.35)
		mi.material_override = sm
	root.add_child(mi)

	# Rising incandescent ember particles (soft feathered radial billboards)
	var embers := GPUParticles3D.new()
	embers.name = "FireEmbers"
	embers.amount = 14 if is_mobile else 28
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
		smoke.amount = 8 if is_mobile else 18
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
