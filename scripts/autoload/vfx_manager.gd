extends Node
## Lightweight pooled spark, blaster impact, Force shockwave, and fire emitter VFX factory.

var _force_shader: Shader
var _fire_shader: Shader


func _ready() -> void:
	if ResourceLoader.exists("res://assets/shaders/force_distortion.gdshader"):
		_force_shader = load("res://assets/shaders/force_distortion.gdshader")
	if ResourceLoader.exists("res://assets/shaders/fire_embers.gdshader"):
		_fire_shader = load("res://assets/shaders/fire_embers.gdshader")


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
	p.lifetime = 0.28
	var pm := ParticleProcessMaterial.new()
	pm.direction = Vector3(0, 1, 0)
	pm.spread = 80.0
	pm.initial_velocity_min = 2.8
	pm.initial_velocity_max = 6.5
	pm.gravity = Vector3(0, -14.0, 0)
	pm.scale_min = 0.04
	pm.scale_max = 0.09
	pm.color = color
	p.process_material = pm
	var mesh := BoxMesh.new()
	mesh.size = Vector3(0.03, 0.03, 0.16)
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = color
	mat.emission_enabled = true
	mat.emission = color
	mat.emission_energy_multiplier = 4.5
	mesh.material = mat
	p.draw_pass_1 = mesh
	parent.add_child(p)
	p.global_position = pos
	p.emitting = true
	var t := get_tree().create_timer(0.6)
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


func create_fire_node(pos: Vector3, scale_factor: float = 1.0, cast_light: bool = true) -> Node3D:
	var root := Node3D.new()
	root.position = pos
	# Twin crossed volumetric-style fire shader quads
	for i in 2:
		var mi := MeshInstance3D.new()
		var quad := QuadMesh.new()
		quad.size = Vector2(1.5 * scale_factor, 2.2 * scale_factor)
		mi.mesh = quad
		mi.position = Vector3(0.0, 0.95 * scale_factor, 0.0)
		if _fire_shader != null:
			var sm := ShaderMaterial.new()
			sm.shader = _fire_shader
			sm.set_shader_parameter("speed", 2.2 + i * 0.45)
			sm.set_shader_parameter("intensity", 2.8)
			mi.material_override = sm
		root.add_child(mi)
	# Rising embers particle plume
	var embers := GPUParticles3D.new()
	embers.amount = 20
	embers.lifetime = 1.8
	var pm := ParticleProcessMaterial.new()
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	pm.emission_sphere_radius = 0.45 * scale_factor
	pm.direction = Vector3(0, 1, 0)
	pm.spread = 22.0
	pm.initial_velocity_min = 1.0
	pm.initial_velocity_max = 2.6
	pm.gravity = Vector3(0, 0.4, 0)
	pm.color = Color(1.0, 0.52, 0.12)
	embers.process_material = pm
	var dot := BoxMesh.new()
	dot.size = Vector3(0.04, 0.04, 0.04)
	var dmat := StandardMaterial3D.new()
	dmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	dmat.albedo_color = Color(1.0, 0.65, 0.2)
	dmat.emission_enabled = true
	dmat.emission = Color(1.0, 0.5, 0.12)
	dmat.emission_energy_multiplier = 4.0
	dot.material = dmat
	embers.draw_pass_1 = dot
	root.add_child(embers)
	if cast_light:
		var light := OmniLight3D.new()
		light.light_color = Color(1.0, 0.52, 0.18)
		light.light_energy = 3.2 * scale_factor
		light.omni_range = 11.5 * scale_factor
		light.shadow_enabled = false # Keep dynamic shadow budget lean for GTX 1650
		light.position = Vector3(0.0, 1.3 * scale_factor, 0.0)
		root.add_child(light)
	return root
