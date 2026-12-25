extends Node
## Lightweight pooled spark, blaster impact, Force shockwave, and fire emitter VFX factory (v1.4.0).

const SPARK_POOL_SIZE := 16
const FLASH_POOL_SIZE := 8
const FLASH_POOL_SIZE_MOBILE := 3

var _force_shader: Shader
var _force_funnel_shader: Shader
var _force_funnel_mesh: ArrayMesh
var _fire_shader: Shader
var _fire_softdepth_shader: Shader
var _ember_bed_shader: Shader
var _heat_shimmer_shader: Shader
var _ember_bed_mesh: ArrayMesh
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
	if ResourceLoader.exists("res://assets/shaders/force_funnel_wave.gdshader"):
		_force_funnel_shader = load("res://assets/shaders/force_funnel_wave.gdshader")
	if ResourceLoader.exists("res://assets/shaders/fire_embers.gdshader"):
		_fire_shader = load("res://assets/shaders/fire_embers.gdshader")
	if ResourceLoader.exists("res://assets/shaders/fire_embers_softdepth.gdshader"):
		_fire_softdepth_shader = load("res://assets/shaders/fire_embers_softdepth.gdshader")
	if ResourceLoader.exists("res://assets/shaders/fire_ember_bed.gdshader"):
		_ember_bed_shader = load("res://assets/shaders/fire_ember_bed.gdshader")
	if ResourceLoader.exists("res://assets/shaders/fire_heat_shimmer.gdshader"):
		_heat_shimmer_shader = load("res://assets/shaders/fire_heat_shimmer.gdshader")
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
		# Fixed GPU particle buffer size — NEVER mutate p.amount at runtime (reallocating Vulkan SSBO mid-frame can crash on drivers!).
		p.amount = 14
		p.lifetime = 0.32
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
		pm.color = Color(1.0, 0.85, 0.4, 1.0)
		var grad := Gradient.new()
		grad.set_color(0, Color(1.0, 1.0, 1.0, 1.0))
		grad.set_color(1, Color(0.65, 0.55, 0.45, 0.0))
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
	if parent == null or not parent.is_inside_tree():
		return
	_ensure_spark_pool(parent)
	if _spark_pool.is_empty():
		return
	var p: GPUParticles3D = _spark_pool[_spark_idx]
	_spark_idx = (_spark_idx + 1) % _spark_pool.size()
	if not is_instance_valid(p) or not p.is_inside_tree():
		return
	var pm := p.process_material as ParticleProcessMaterial
	if pm != null:
		var dir := direction.normalized() if direction.length_squared() > 0.0001 else Vector3.UP
		pm.direction = dir
		pm.spread = clampf(spread_deg, 10.0, 120.0)
		# Tint via scalar ParticleProcessMaterial.color (pure GPU uniform, zero GradientTexture1D re-upload or SSBO resize!).
		pm.color = Color(color.r, color.g, color.b, 1.0)
	p.amount_ratio = clampf(float(count) / 14.0, 0.25, 1.0)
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
	var pool_n := FLASH_POOL_SIZE_MOBILE if (OS.has_feature("android") or OS.has_feature("mobile")) else FLASH_POOL_SIZE
	for i in pool_n:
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


func _align_node_to_dir(node: Node3D, origin: Vector3, dir: Vector3) -> void:
	var safe_dir := dir.normalized() if dir.length_squared() > 0.0001 else Vector3.FORWARD
	var up := Vector3.UP if absf(safe_dir.dot(Vector3.UP)) < 0.96 else Vector3.RIGHT
	node.global_position = origin
	node.look_at(origin + safe_dir * 2.0, up)


func _get_or_build_force_funnel_mesh() -> ArrayMesh:
	if _force_funnel_mesh != null:
		return _force_funnel_mesh
	const SEGS := 40
	const RINGS := 18
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for iy in RINGS + 1:
		var u := float(iy) / float(RINGS)
		for ix in SEGS + 1:
			var ang := TAU * float(ix) / float(SEGS)
			st.set_uv(Vector2(float(ix) / float(SEGS), u))
			st.set_normal(Vector3(cos(ang), sin(ang), 0.0))
			st.add_vertex(Vector3(cos(ang), sin(ang), -u))
	var stride := SEGS + 1
	for iy in RINGS:
		for ix in SEGS:
			var a := iy * stride + ix
			var b := a + 1
			var c := (iy + 1) * stride + ix
			var d := c + 1
			st.add_index(a)
			st.add_index(b)
			st.add_index(c)
			st.add_index(b)
			st.add_index(d)
			st.add_index(c)
	var mesh := st.commit()
	mesh.custom_aabb = AABB(Vector3(-14.5, -14.5, -19.0), Vector3(29.0, 29.0, 20.0))
	_force_funnel_mesh = mesh
	return _force_funnel_mesh


func create_force_charge_aura() -> Node3D:
	return ForcePushChargeAura.new()


func spawn_force_push_funnel(origin: Vector3, dir: Vector3, push_range: float = 14.0, half_angle_deg: float = 34.0, charge: float = 0.6) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var parent := get_tree().current_scene
	if parent == null:
		return
	var is_mobile := OS.has_feature("android") or OS.has_feature("mobile")
	var safe_dir := dir.normalized() if dir.length_squared() > 0.0001 else Vector3.FORWARD
	var c := clampf(charge, 0.0, 1.0)
	var visual_len := clampf(push_range * 0.88, 7.5, 15.5)
	var near_r := 0.72
	var far_r := near_r + visual_len * tan(deg_to_rad(clampf(half_angle_deg, 18.0, 52.0))) * 0.72
	var floor_y := origin.y - 1.24

	var container := Node3D.new()
	container.name = "ForcePushFunnelVFX"
	parent.add_child(container)
	_align_node_to_dir(container, origin + safe_dir * 0.45, safe_dir)

	# Layer 1: Outer 3D expanding funnel shockwave shell
	if _force_funnel_shader != null:
		var funnel_mesh := _get_or_build_force_funnel_mesh()
		var outer_mi := MeshInstance3D.new()
		outer_mi.name = "OuterFunnelShell"
		outer_mi.mesh = funnel_mesh
		outer_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var outer_mat := ShaderMaterial.new()
		outer_mat.shader = _force_funnel_shader
		outer_mat.set_shader_parameter("tint_core", Color(0.62, 0.92, 1.0, 1.0))
		outer_mat.set_shader_parameter("tint_rim", Color(0.14, 0.56, 1.0, 1.0))
		outer_mat.set_shader_parameter("near_radius", near_r)
		outer_mat.set_shader_parameter("far_radius", far_r)
		outer_mat.set_shader_parameter("funnel_length", visual_len)
		outer_mat.set_shader_parameter("flare_power", 0.94)
		outer_mat.set_shader_parameter("wave_progress", 0.0)
		outer_mat.set_shader_parameter("fade", 1.0)
		outer_mat.set_shader_parameter("intensity", 0.78 + 0.46 * c)
		outer_mat.set_shader_parameter("bulge_amp", 0.18 + 0.14 * c)
		outer_mat.set_shader_parameter("floor_y", floor_y)
		outer_mi.material_override = outer_mat
		container.add_child(outer_mi)

		var shell_dur := 0.42 + 0.08 * c
		var tw_outer := container.create_tween()
		tw_outer.set_parallel(true)
		tw_outer.tween_method(func(v: float): outer_mat.set_shader_parameter("wave_progress", v), 0.0, 1.18, shell_dur).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
		tw_outer.tween_method(func(v: float): outer_mat.set_shader_parameter("fade", v), 1.0, 0.0, maxf(shell_dur - 0.10, 0.24)).set_delay(0.14).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)

		# Layer 2: PC-only inner hot kinetic core funnel
		if not is_mobile:
			var inner_mi := MeshInstance3D.new()
			inner_mi.name = "InnerFunnelCore"
			inner_mi.mesh = funnel_mesh
			inner_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			var inner_mat := ShaderMaterial.new()
			inner_mat.shader = _force_funnel_shader
			inner_mat.set_shader_parameter("tint_core", Color(0.84, 0.96, 1.0, 1.0))
			inner_mat.set_shader_parameter("tint_rim", Color(0.24, 0.72, 1.0, 1.0))
			inner_mat.set_shader_parameter("near_radius", 0.36)
			inner_mat.set_shader_parameter("far_radius", far_r * 0.50)
			inner_mat.set_shader_parameter("funnel_length", visual_len * 0.74)
			inner_mat.set_shader_parameter("flare_power", 0.90)
			inner_mat.set_shader_parameter("wave_progress", 0.0)
			inner_mat.set_shader_parameter("fade", 1.0)
			inner_mat.set_shader_parameter("intensity", 0.65 + 0.38 * c)
			inner_mat.set_shader_parameter("bulge_amp", 0.14 + 0.10 * c)
			inner_mat.set_shader_parameter("floor_y", floor_y)
			inner_mi.material_override = inner_mat
			container.add_child(inner_mi)

			var tw_inner := container.create_tween()
			tw_inner.set_parallel(true)
			tw_inner.tween_method(func(v: float): inner_mat.set_shader_parameter("wave_progress", v), 0.0, 1.22, 0.32).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
			tw_inner.tween_method(func(v: float): inner_mat.set_shader_parameter("fade", v), 1.0, 0.0, 0.28).set_delay(0.08).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)

	# Layer 3: Staggered expanding Mach shock rings sweeping down inside the funnel
	if _force_shader != null:
		var ring_count := 2 if is_mobile else 3
		for i in ring_count:
			var rmi := MeshInstance3D.new()
			rmi.name = "MachShockRing_%d" % i
			var rq := QuadMesh.new()
			rq.size = Vector2(1.0, 1.0)
			rmi.mesh = rq
			rmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			var rmat := ShaderMaterial.new()
			rmat.shader = _force_shader
			rmat.set_shader_parameter("tint_color", Color(0.42, 0.84, 1.0, 1.0) if i == 0 else Color(0.20, 0.64, 1.0, 1.0))
			rmat.set_shader_parameter("strength", (0.72 - 0.12 * float(i)) * (0.85 + 0.30 * c))
			rmat.set_shader_parameter("fade", 1.0 if i == 0 else 0.0)
			rmat.set_shader_parameter("floor_y", floor_y)
			rmi.material_override = rmat
			rmi.position = Vector3(0.0, 0.0, -0.25)
			var start_scale := near_r * 1.9
			rmi.scale = Vector3(start_scale, start_scale, 1.0)
			container.add_child(rmi)

			var delay := float(i) * 0.06
			var r_dur := 0.38 + 0.04 * c
			var u_end := 0.86 - 0.15 * float(i)
			var end_z := -(visual_len * u_end)
			var end_r := lerpf(near_r, far_r, u_end)
			var end_scale := end_r * 2.15
			var tw_r := container.create_tween()
			if delay > 0.0:
				tw_r.tween_interval(delay)
				tw_r.tween_callback(func(): rmat.set_shader_parameter("fade", 1.0))
			tw_r.set_parallel(true)
			tw_r.tween_property(rmi, "scale", Vector3(end_scale, end_scale, 1.0), r_dur).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
			tw_r.tween_property(rmi, "position:z", end_z, r_dur).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
			tw_r.tween_method(func(v: float): rmat.set_shader_parameter("fade", v), 1.0, 0.0, r_dur).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)

	# Layer 4: Cone air-streak motes & PC shock dust particles
	var motes := GPUParticles3D.new()
	motes.name = "FunnelAirStreaks"
	motes.one_shot = true
	motes.explosiveness = 0.95
	motes.amount = 16 if is_mobile else 38
	motes.lifetime = 0.48
	motes.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var mpm := ParticleProcessMaterial.new()
	mpm.direction = Vector3(0.0, 0.0, -1.0)
	mpm.spread = clampf(half_angle_deg * 0.86, 18.0, 42.0)
	mpm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	mpm.emission_sphere_radius = 0.38
	mpm.initial_velocity_min = 11.0 + 4.0 * c
	mpm.initial_velocity_max = 24.0 + 10.0 * c
	mpm.damping_min = 14.0
	mpm.damping_max = 22.0
	mpm.gravity = Vector3.ZERO
	mpm.turbulence_enabled = true
	mpm.turbulence_noise_strength = 1.6
	mpm.turbulence_noise_scale = 2.4
	mpm.scale_min = 0.08
	mpm.scale_max = 0.24
	var mg := Gradient.new()
	mg.set_color(0, Color(0.92, 0.98, 1.0, 1.0))
	mg.add_point(0.35, Color(0.45, 0.86, 1.0, 0.85))
	mg.set_color(mg.get_point_count() - 1, Color(0.22, 0.60, 1.0, 0.0))
	var mg_tex := GradientTexture1D.new()
	mg_tex.gradient = mg
	mpm.color_ramp = mg_tex
	motes.process_material = mpm
	var mq := QuadMesh.new()
	mq.size = Vector2(0.22, 0.22)
	if _spark_shader != null:
		var msm := ShaderMaterial.new()
		msm.shader = _spark_shader
		msm.set_shader_parameter("core_intensity", 5.4)
		msm.set_shader_parameter("halo_softness", 2.5)
		mq.material = msm
	else:
		var mm := StandardMaterial3D.new()
		mm.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		mm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		mm.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		mm.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
		mm.albedo_color = Color(0.55, 0.90, 1.0, 0.9)
		mq.material = mm
	motes.draw_pass_1 = mq
	container.add_child(motes)
	motes.emitting = true

	if not is_mobile and _smoke_shader != null:
		var dust := GPUParticles3D.new()
		dust.name = "FunnelShockDust"
		dust.one_shot = true
		dust.explosiveness = 0.92
		dust.amount = 12
		dust.lifetime = 0.56
		dust.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var dpm := ParticleProcessMaterial.new()
		dpm.direction = Vector3(0.0, 0.0, -1.0)
		dpm.spread = clampf(half_angle_deg * 0.78, 16.0, 38.0)
		dpm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
		dpm.emission_sphere_radius = 0.55
		dpm.initial_velocity_min = 9.0 + 3.0 * c
		dpm.initial_velocity_max = 18.0 + 6.0 * c
		dpm.damping_min = 12.0
		dpm.damping_max = 18.0
		dpm.gravity = Vector3(0.0, 0.3, 0.0)
		dpm.scale_min = 0.8
		dpm.scale_max = 2.0
		var dg := Gradient.new()
		dg.set_color(0, Color(0.68, 0.84, 0.98, 0.0))
		dg.add_point(0.20, Color(0.62, 0.78, 0.92, 0.45))
		dg.set_color(dg.get_point_count() - 1, Color(0.45, 0.58, 0.72, 0.0))
		var dg_tex := GradientTexture1D.new()
		dg_tex.gradient = dg
		dpm.color_ramp = dg_tex
		dust.process_material = dpm
		var dq := QuadMesh.new()
		dq.size = Vector2(1.2, 1.2)
		var dsm := ShaderMaterial.new()
		dsm.shader = _smoke_shader
		dsm.set_shader_parameter("opacity", 0.22)
		dsm.set_shader_parameter("underglow_strength", 0.45)
		dq.material = dsm
		dust.draw_pass_1 = dq
		container.add_child(dust)
		dust.emitting = true

	# Layer 5: Dual cyan kinetic light flashes (palm + delayed downrange wave)
	spawn_impact_flash(origin + safe_dir * 0.75, Color(0.55, 0.88, 1.0), 6.0 + 5.0 * c, 10.0 + 5.0 * c, 0.24 + 0.08 * c)
	var downrange_pos := origin + safe_dir * (visual_len * 0.44)
	var flash_energy := 3.6 + 3.2 * c
	var flash_range := 11.0 + 4.0 * c
	get_tree().create_timer(0.11).timeout.connect(func():
		if is_inside_tree():
			spawn_impact_flash(downrange_pos, Color(0.38, 0.78, 1.0), flash_energy, flash_range, 0.22)
	)

	var tw_life := container.create_tween()
	tw_life.tween_interval(0.72)
	tw_life.tween_callback(container.queue_free)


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
	var safe_dir := dir.normalized() if dir.length_squared() > 0.0001 else Vector3.FORWARD
	_align_node_to_dir(mi, pos + safe_dir * 0.8, safe_dir)
	var tw := parent.create_tween()
	tw.set_parallel(true)
	tw.tween_property(mi, "scale", Vector3(max_radius, max_radius, 1.0), 0.36)
	tw.tween_property(mi, "global_position", pos + safe_dir * 7.5, 0.36)
	tw.tween_method(func(v: float): mat.set_shader_parameter("fade", v), 1.0, 0.0, 0.36)
	tw.chain().tween_callback(mi.queue_free)


func create_force_grip_aura() -> ForceGripAura:
	return ForceGripAura.new()


func _is_mobile_perf_tier() -> bool:
	if OS.has_feature("android") or OS.has_feature("mobile"):
		return true
	var gcfg := get_node_or_null("/root/GameConfig")
	if gcfg != null and gcfg.has_method("is_mobile_renderer") and bool(gcfg.call("is_mobile_renderer")):
		return true
	var xrm := get_node_or_null("/root/XRManager")
	if xrm != null and xrm.has_method("is_quest_standalone") and bool(xrm.call("is_quest_standalone")):
		return true
	return false


func _get_or_build_ember_bed_mesh() -> ArrayMesh:
	if _ember_bed_mesh != null:
		return _ember_bed_mesh
	# Cached 24-segment low domed circular skirt (R=1.0, center y=0.11, outer rim y=0.015)
	const SEGS := 24
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var rings: Array[Vector2] = [
		Vector2(0.00, 0.110),
		Vector2(0.45, 0.088),
		Vector2(0.78, 0.052),
		Vector2(1.00, 0.015),
	]
	# Vertex 0: center apex
	st.set_uv(Vector2(0.5, 0.5))
	st.set_normal(Vector3.UP)
	st.add_vertex(Vector3(0.0, rings[0].y, 0.0))
	for r_idx in range(1, rings.size()):
		var rad: float = rings[r_idx].x
		var yv: float = rings[r_idx].y
		for s in SEGS:
			var ang: float = TAU * float(s) / float(SEGS)
			var cx: float = cos(ang) * rad
			var cz: float = sin(ang) * rad
			st.set_uv(Vector2(0.5 + 0.5 * cx, 0.5 + 0.5 * cz))
			st.set_normal(Vector3(cx * 0.25, 1.0, cz * 0.25).normalized())
			st.add_vertex(Vector3(cx, yv, cz))
	# Inner fan around center apex
	for s in SEGS:
		var sn := (s + 1) % SEGS
		st.add_index(0)
		st.add_index(1 + sn)
		st.add_index(1 + s)
	# Concentric quad strips out to rim
	for r_idx in range(1, rings.size() - 1):
		var base0 := 1 + (r_idx - 1) * SEGS
		var base1 := 1 + r_idx * SEGS
		for s in SEGS:
			var sn := (s + 1) % SEGS
			st.add_index(base0 + s)
			st.add_index(base0 + sn)
			st.add_index(base1 + s)
			st.add_index(base0 + sn)
			st.add_index(base1 + sn)
			st.add_index(base1 + s)
	var mesh := st.commit()
	mesh.custom_aabb = AABB(Vector3(-1.1, 0.0, -1.1), Vector3(2.2, 0.25, 2.2))
	_ember_bed_mesh = mesh
	return _ember_bed_mesh


## Order 66 (v1.10.0) 5-Layer Organic Real-Time Fire Cluster Factory.
## Backward-compatible with 3-arg callers (pos, scale_factor, cast_light) and supports both
## Vector2 wind_dir (Spec 5.1) and bool is_exterior (true -> storm wind, false -> interior draft).
func create_fire_node(
	pos: Vector3,
	scale_factor: float = 1.0,
	cast_light: bool = true,
	enable_smoke: bool = true,
	radius: float = 1.0,
	wind_dir: Variant = Vector2(0.18, 0.08)
) -> Node3D:
	var root := Node3D.new()
	root.position = pos
	var s := maxf(scale_factor, 0.25)
	var is_mobile := _is_mobile_perf_tier()
	var r_mult := 1.0
	if radius > 0.0:
		r_mult = clampf(radius / 2.2, 0.65, 2.25) if radius > 2.5 else clampf(radius, 0.65, 1.85)
	var wind := Vector2(0.18, 0.08)
	if wind_dir is Vector2:
		wind = wind_dir
	elif wind_dir is bool:
		wind = Vector2(0.42, 0.18) if bool(wind_dir) else Vector2(0.14, 0.06)

	# Deterministic per-instance phase seed derived from world position (no two fires animate in sync!)
	var phase_seed := fmod(absf(pos.x * 13.37 + pos.z * 29.71 + pos.y * 7.13), 100.0)

	# Layer 1: Grounded Domed Molten Ember Bed (EmberBedMesh)
	var bed := MeshInstance3D.new()
	bed.name = "EmberBedMesh"
	bed.mesh = _get_or_build_ember_bed_mesh()
	bed.scale = Vector3(0.78 * s * r_mult, s, 0.78 * s * r_mult)
	bed.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if _ember_bed_shader != null:
		var bsm := ShaderMaterial.new()
		bsm.shader = _ember_bed_shader
		bsm.set_shader_parameter("intensity", 2.6)
		bsm.set_shader_parameter("seed_offset", phase_seed)
		bsm.set_shader_parameter("fbm_octaves", 2 if is_mobile else 3)
		bed.material_override = bsm
	root.add_child(bed)

	# Layer 2: Multi-Tongue Flame Cluster (3 varied-height angled/offset cards on PC; 2 depth-copy-free cards on Quest 3)
	var flame_shader := _fire_shader if (is_mobile or _fire_softdepth_shader == null) else _fire_softdepth_shader
	var use_softdepth := (not is_mobile) and (_fire_softdepth_shader != null)
	var tongue_specs: Array[Dictionary] = [
		{
			"name": "FlameCore",
			"size": Vector2(1.34 * s, 2.22 * s),
			"pos": Vector3(0.0, 0.94 * s, 0.0),
			"tilt": 0.0,
			"intensity": 1.95,
			"speed": 2.35,
			"width": 1.00,
			"seed": phase_seed,
		},
		{
			"name": "FlameSideA",
			"size": Vector2(1.04 * s, 1.62 * s),
			"pos": Vector3(-0.34 * s, 0.66 * s, 0.22 * s),
			"tilt": -0.19,
			"intensity": 1.65,
			"speed": 2.65,
			"width": 1.12,
			"seed": phase_seed + 19.3,
		},
	]
	if not is_mobile:
		tongue_specs.append({
			"name": "FlameSideB",
			"size": Vector2(0.94 * s, 1.30 * s),
			"pos": Vector3(0.36 * s, 0.52 * s, -0.24 * s),
			"tilt": 0.23,
			"intensity": 1.50,
			"speed": 2.95,
			"width": 1.18,
			"seed": phase_seed + 41.7,
		})

	for tspec in tongue_specs:
		var mi := MeshInstance3D.new()
		mi.name = str(tspec["name"])
		var quad := QuadMesh.new()
		quad.size = tspec["size"]
		mi.mesh = quad
		mi.position = tspec["pos"]
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		if flame_shader != null:
			var sm := ShaderMaterial.new()
			sm.shader = flame_shader
			sm.set_shader_parameter("speed", float(tspec["speed"]))
			sm.set_shader_parameter("intensity", float(tspec["intensity"]))
			sm.set_shader_parameter("seed_offset", float(tspec["seed"]))
			sm.set_shader_parameter("fbm_octaves", 3 if is_mobile else 5)
			sm.set_shader_parameter("billboard_tilt", float(tspec["tilt"]))
			sm.set_shader_parameter("wind_lean", wind)
			sm.set_shader_parameter("tongue_width", float(tspec["width"]))
			sm.set_shader_parameter("flicker_amp", 0.14)
			if use_softdepth:
				sm.set_shader_parameter("soft_fade_distance", 0.35)
			mi.material_override = sm
		root.add_child(mi)

	# Layer 4: Helical Swirling Spark Embers (FireEmbers)
	var embers := GPUParticles3D.new()
	embers.name = "FireEmbers"
	embers.amount = 12 if is_mobile else 30
	embers.lifetime = 1.8 if is_mobile else 2.2
	embers.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var pm := ParticleProcessMaterial.new()
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	pm.emission_sphere_radius = 0.52 * s * r_mult
	pm.direction = Vector3(wind.x * 1.1, 1.0, wind.y * 1.1).normalized()
	pm.spread = 26.0
	pm.initial_velocity_min = 1.0
	pm.initial_velocity_max = 2.6
	pm.orbit_velocity_min = -0.55
	pm.orbit_velocity_max = 0.55
	pm.gravity = Vector3(wind.x * 0.9, 0.50, wind.y * 0.9)
	pm.turbulence_enabled = true
	pm.turbulence_noise_strength = 1.9
	pm.turbulence_noise_scale = 2.4
	pm.scale_min = 0.05
	pm.scale_max = 0.12
	var esc := Curve.new()
	esc.add_point(Vector2(0.0, 0.45))
	esc.add_point(Vector2(0.25, 1.0))
	esc.add_point(Vector2(1.0, 0.05))
	var esc_tex := CurveTexture.new()
	esc_tex.curve = esc
	pm.scale_curve = esc_tex
	var eg := Gradient.new()
	eg.set_color(0, Color(1.0, 0.84, 0.38, 0.0))
	eg.add_point(0.16, Color(1.0, 0.64, 0.18, 1.0))
	eg.set_color(eg.get_point_count() - 1, Color(0.95, 0.22, 0.03, 0.0))
	var eg_tex := GradientTexture1D.new()
	eg_tex.gradient = eg
	pm.color_ramp = eg_tex
	embers.process_material = pm
	var eq := QuadMesh.new()
	eq.size = Vector2(0.08, 0.08)
	if _spark_shader != null:
		var esm := ShaderMaterial.new()
		esm.shader = _spark_shader
		esm.set_shader_parameter("core_intensity", 5.4)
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

	# Layer 3: Episode III Dark Oil-Soot Smoke Plume (FireSmoke, gated by enable_smoke)
	if enable_smoke and _smoke_shader != null:
		var smoke := GPUParticles3D.new()
		smoke.name = "FireSmoke"
		smoke.amount = 7 if is_mobile else 18
		smoke.lifetime = 3.2 if is_mobile else 3.8
		smoke.position = Vector3(0.0, 1.05 * s, 0.0)
		smoke.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var spm := ParticleProcessMaterial.new()
		spm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
		spm.emission_sphere_radius = 0.38 * s * r_mult
		spm.direction = Vector3(wind.x * 1.4, 1.0, wind.y * 1.4).normalized()
		spm.spread = 18.0
		spm.initial_velocity_min = 0.95
		spm.initial_velocity_max = 1.70
		spm.gravity = Vector3(wind.x * 1.15, 0.24, wind.y * 1.15)
		spm.angular_velocity_min = -20.0
		spm.angular_velocity_max = 20.0
		var mobile_sc := 0.85 if is_mobile else 1.0
		spm.scale_min = 1.05 * s * mobile_sc
		spm.scale_max = 2.45 * s * mobile_sc
		var sc := Curve.new()
		sc.add_point(Vector2(0.0, 0.42))
		sc.add_point(Vector2(0.42, 0.96))
		sc.add_point(Vector2(1.0, 1.52))
		var sc_tex := CurveTexture.new()
		sc_tex.curve = sc
		spm.scale_curve = sc_tex
		# High-contrast Episode III burning-Temple dark oil-soot ramp (Spec Section 5.4)
		var sg := Gradient.new()
		sg.set_color(0, Color(0.85, 0.30, 0.06, 0.00))
		sg.add_point(0.14, Color(0.55, 0.22, 0.07, 0.52))
		sg.add_point(0.38, Color(0.08, 0.075, 0.082, 0.64))
		sg.add_point(0.78, Color(0.055, 0.058, 0.068, 0.36))
		sg.set_color(sg.get_point_count() - 1, Color(0.04, 0.045, 0.055, 0.00))
		var sg_tex := GradientTexture1D.new()
		sg_tex.gradient = sg
		spm.color_ramp = sg_tex
		smoke.process_material = spm
		var sq := QuadMesh.new()
		sq.size = Vector2(1.45, 1.45)
		var ssm := ShaderMaterial.new()
		ssm.shader = _smoke_shader
		ssm.set_shader_parameter("opacity", 0.56)
		ssm.set_shader_parameter("underglow_strength", 0.65)
		ssm.set_shader_parameter("smoke_dark_color", Color(0.045, 0.048, 0.058, 1.0))
		ssm.set_shader_parameter("fbm_octaves", 2 if is_mobile else 4)
		sq.material = ssm
		smoke.draw_pass_1 = sq
		root.add_child(smoke)

	# Layer 5: PC-Only Subtle Heat-Shimmer Refraction Card (STRICTLY GATED OFF ON QUEST 3 / MOBILE!)
	if not is_mobile and _heat_shimmer_shader != null:
		var shimmer := MeshInstance3D.new()
		shimmer.name = "HeatShimmer"
		var hq := QuadMesh.new()
		hq.size = Vector2(1.75 * s, 2.55 * s)
		shimmer.mesh = hq
		shimmer.position = Vector3(0.0, 1.35 * s, 0.0)
		shimmer.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var hsm := ShaderMaterial.new()
		hsm.shader = _heat_shimmer_shader
		hsm.set_shader_parameter("shimmer_strength", 0.0085)
		hsm.set_shader_parameter("speed", 2.6)
		hsm.set_shader_parameter("seed_offset", phase_seed)
		hsm.set_shader_parameter("wind_lean", wind)
		shimmer.material_override = hsm
		root.add_child(shimmer)

	if cast_light:
		var light := OmniLight3D.new()
		light.name = "FireLight"
		light.light_color = Color(1.0, 0.44, 0.12)
		light.light_energy = 2.5 * s
		light.light_specular = 0.55
		light.light_volumetric_fog_energy = 1.6
		light.omni_range = 12.0 * s
		light.omni_attenuation = 1.35
		light.shadow_enabled = false # Keep dynamic shadow budget lean for GTX 1650
		light.position = Vector3(0.0, 1.25 * s, 0.0)
		root.add_child(light)
	return root
