extends Node
## Lightweight pooled spark, blaster impact, Force shockwave, and fire emitter VFX factory (v1.4.0).

const SPARK_POOL_SIZE := 16
const FLASH_POOL_SIZE := 8
const FLASH_POOL_SIZE_MOBILE := 3
const SCORCH_POOL_SIZE := 84
const SCORCH_POOL_SIZE_MOBILE := 36
const BLASTER_SCORCH_POOL_SIZE := 72
const BLASTER_SCORCH_POOL_SIZE_MOBILE := 30
const MAX_ARMOR_SCORCHES_PER_ACTOR := 6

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
var _scorch_shader: Shader
var _blaster_scorch_shader: Shader
var _scan_reveal_shader: Shader
var _scorch_quad_mesh: QuadMesh
var _armor_scorch_mesh: ArrayMesh
var _scorch_pool: Array[Dictionary] = []
var _scorch_idx: int = 0
var _scorch_parent: Node = null
var _blaster_scorch_pool: Array[Dictionary] = []
var _blaster_scorch_idx: int = 0
var _blaster_scorch_parent: Node = null
var _total_blaster_scorches_spawned: int = 0
var _scan_reveals: Array[Dictionary] = []
var _armor_scorches: Array[Dictionary] = []
var _actor_armor_scorches: Dictionary = {}
var _total_world_scorches_spawned: int = 0
var _total_armor_scorches_spawned: int = 0
var _total_water_ripples_spawned: int = 0
var _total_water_splashes_spawned: int = 0
var _total_steam_clouds_spawned: int = 0
var _total_fire_gusts_spawned: int = 0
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
	if ResourceLoader.exists("res://assets/shaders/saber_scorch_mark.gdshader"):
		_scorch_shader = load("res://assets/shaders/saber_scorch_mark.gdshader")
	if ResourceLoader.exists("res://assets/shaders/blaster_scorch_mark.gdshader"):
		_blaster_scorch_shader = load("res://assets/shaders/blaster_scorch_mark.gdshader")
	if ResourceLoader.exists("res://assets/shaders/scan_reveal_outline.gdshader"):
		_scan_reveal_shader = load("res://assets/shaders/scan_reveal_outline.gdshader")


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
		parent = get_tree().root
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


## Multi-layer visceral lightsaber strike impact burst:
## 1) High-velocity white-gold plasma spark arc sprayed along the real 3D slash vector,
## 2) Blade-tinted deflection shower away from the struck armor surface,
## 3) Hot incandescent impact flash illuminating the plastoid breastplate & helmet visor,
## 4) Charred plastoid armor shards + brief rising cauterize smoke wisp (Vulkan/Quest-3 safe).
func spawn_saber_impact_burst(
	pos: Vector3,
	blade_color: Color,
	slash_dir: Vector3 = Vector3.ZERO,
	kb_dir: Vector3 = Vector3.ZERO,
	kind: String = "light",
	lethal: bool = false
) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var parent := get_tree().current_scene
	if parent == null or not parent.is_inside_tree():
		parent = get_tree().root
	if parent == null or not parent.is_inside_tree():
		return
	var is_mobile := OS.has_feature("android") or OS.has_feature("mobile")
	var is_heavy := lethal or kind in ["heavy", "combo_finisher", "stab"]

	# 1. Directional plasma spark spray following the exact blade slash direction!
	var arc_dir := slash_dir.normalized() if slash_dir.length_squared() > 0.001 else (kb_dir.normalized() if kb_dir.length_squared() > 0.001 else Vector3.UP)
	var arc_bias := (arc_dir * 0.82 + Vector3.UP * 0.28).normalized()
	spawn_spark_burst(pos, Color(1.0, 0.90, 0.56).lerp(blade_color, 0.22), 14 if is_heavy else 12, arc_bias, 26.0)

	# 2. Blade-tinted ricochet burst outward from armor impact normal
	var back_dir := (-kb_dir.normalized() + Vector3.UP * 0.42).normalized() if kb_dir.length_squared() > 0.001 else Vector3.UP
	spawn_spark_burst(pos, blade_color.lerp(Color(1.0, 0.72, 0.26), 0.48), 14 if lethal else 10, back_dir, 46.0)

	# 3. Blazing contact light bounce across the white plastoid armor & helmet visor
	var flash_col := Color(1.0, 0.68, 0.24).lerp(blade_color, 0.34)
	spawn_impact_flash(pos, flash_col, 7.2 if lethal else (5.8 if is_heavy else 4.2), 6.2 if is_heavy else 5.0, 0.17 if is_heavy else 0.13)

	# 4. Charred plastoid armor shards & cauterized scorch smoke puff (lightweight CPU burst, zero SSBO resize!)
	var burst_root := Node3D.new()
	burst_root.name = "SaberArmorImpactBurst"
	parent.add_child(burst_root)
	burst_root.global_position = pos

	var shards := CPUParticles3D.new()
	shards.one_shot = true
	shards.explosiveness = 0.96
	shards.amount = (4 if is_mobile else 7) if is_heavy else (3 if is_mobile else 5)
	shards.lifetime = 0.44 if is_heavy else 0.34
	shards.local_coords = false
	shards.direction = (arc_dir * 0.65 + back_dir * 0.35 + Vector3.UP * 0.35).normalized()
	shards.spread = 38.0
	shards.initial_velocity_min = 3.2 if is_heavy else 2.2
	shards.initial_velocity_max = 7.2 if is_heavy else 4.8
	shards.gravity = Vector3(0.0, -14.5, 0.0)
	shards.angular_velocity_min = -420.0
	shards.angular_velocity_max = 420.0
	shards.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var shard_mesh := BoxMesh.new()
	shard_mesh.size = Vector3(0.022, 0.009, 0.032)
	var shard_mat := StandardMaterial3D.new()
	shard_mat.albedo_color = Color(0.18, 0.16, 0.15)
	shard_mat.roughness = 0.48
	shard_mat.emission_enabled = true
	shard_mat.emission = Color(1.0, 0.42, 0.08)
	shard_mat.emission_energy_multiplier = 2.6
	shard_mesh.material = shard_mat
	shards.mesh = shard_mesh
	shards.emitting = true
	burst_root.add_child(shards)

	if not is_mobile:
		var smoke := CPUParticles3D.new()
		smoke.one_shot = true
		smoke.explosiveness = 0.82
		smoke.amount = 6 if is_heavy else 4
		smoke.lifetime = 0.65
		smoke.local_coords = false
		smoke.direction = (Vector3.UP * 0.8 + arc_dir * 0.3).normalized()
		smoke.spread = 34.0
		smoke.initial_velocity_min = 0.45
		smoke.initial_velocity_max = 1.25
		smoke.gravity = Vector3(0.0, 0.85, 0.0)
		smoke.damping_min = 1.6
		smoke.damping_max = 2.6
		smoke.scale_amount_min = 0.12
		smoke.scale_amount_max = 0.28
		smoke.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var sm_quad := QuadMesh.new()
		sm_quad.size = Vector2(0.28, 0.28)
		var sm_mat := StandardMaterial3D.new()
		sm_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		sm_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		sm_mat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
		sm_mat.vertex_color_use_as_albedo = true
		sm_mat.albedo_color = Color(0.22, 0.19, 0.18, 0.48)
		sm_quad.material = sm_mat
		smoke.mesh = sm_quad
		var sgrad := Gradient.new()
		sgrad.set_color(0, Color(0.85, 0.52, 0.28, 0.48))
		sgrad.add_point(0.28, Color(0.22, 0.20, 0.21, 0.36))
		sgrad.set_color(sgrad.get_point_count() - 1, Color(0.12, 0.12, 0.14, 0.0))
		smoke.color_ramp = sgrad
		smoke.emitting = true
		burst_root.add_child(smoke)

	var tree := get_tree()
	if tree != null:
		tree.create_timer(0.85, false).timeout.connect(func():
			if is_instance_valid(burst_root):
				burst_root.queue_free()
		)


## Lightweight marble floor scuff dust kicked up when a trooper skids backward from a heavy blow.
func spawn_stagger_dust(pos: Vector3, slide_dir: Vector3 = Vector3.ZERO) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var parent := get_tree().current_scene
	if parent == null or not parent.is_inside_tree():
		return
	var dust := CPUParticles3D.new()
	dust.name = "StaggerBootDust"
	dust.one_shot = true
	dust.explosiveness = 0.85
	dust.amount = 4 if (OS.has_feature("android") or OS.has_feature("mobile")) else 6
	dust.lifetime = 0.45
	dust.local_coords = false
	var sd := slide_dir.normalized() if slide_dir.length_squared() > 0.001 else Vector3.UP
	dust.direction = (sd * 0.45 + Vector3.UP * 0.85).normalized()
	dust.spread = 48.0
	dust.initial_velocity_min = 0.5
	dust.initial_velocity_max = 1.6
	dust.gravity = Vector3(0.0, -1.2, 0.0)
	dust.scale_amount_min = 0.14
	dust.scale_amount_max = 0.32
	dust.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var qm := QuadMesh.new()
	qm.size = Vector2(0.26, 0.26)
	var dmat := StandardMaterial3D.new()
	dmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	dmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	dmat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	dmat.vertex_color_use_as_albedo = true
	dmat.albedo_color = Color(0.68, 0.64, 0.58, 0.38)
	qm.material = dmat
	dust.mesh = qm
	var dg := Gradient.new()
	dg.set_color(0, Color(0.76, 0.72, 0.66, 0.42))
	dg.set_color(1, Color(0.55, 0.52, 0.48, 0.0))
	dust.color_ramp = dg
	parent.add_child(dust)
	dust.global_position = pos + Vector3.UP * 0.06
	dust.emitting = true
	var tree := get_tree()
	if tree != null:
		tree.create_timer(0.65, false).timeout.connect(func():
			if is_instance_valid(dust):
				dust.queue_free()
		)


func _process(delta: float) -> void:
	for entry in _flash_pool:
		var timer := float(entry.get("timer", 0.0))
		if timer <= 0.0:
			continue
		var raw_light: Variant = entry.get("light", null)
		if not is_instance_valid(raw_light):
			entry["timer"] = 0.0
			continue
		var light := raw_light as OmniLight3D
		if light == null:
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
	_tick_saber_scorch_marks(delta)
	_tick_blaster_scorch_marks(delta)
	_tick_scan_reveals(delta)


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


# ==============================================================================
# GLOWING LIGHTSABER SCORCH MARKS (ENVIRONMENT SURFACES & CLONE TROOPER ARMOR)
# ==============================================================================

func _get_or_build_scorch_quad_mesh() -> QuadMesh:
	if _scorch_quad_mesh != null:
		return _scorch_quad_mesh
	_scorch_quad_mesh = QuadMesh.new()
	_scorch_quad_mesh.size = Vector2(1.0, 1.0)
	return _scorch_quad_mesh


## Subtly curved conformal strip mesh (local +Z outward normal, X width [-0.5..0.5], Y length [-0.5..0.5])
## so glowing lightsaber cuts hug curved Clone Trooper plastoid chestplates, pauldrons, and limbs cleanly.
func _get_or_build_armor_scorch_mesh() -> ArrayMesh:
	if _armor_scorch_mesh != null:
		return _armor_scorch_mesh
	const SUB_U := 4
	const SUB_V := 8
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for iv in SUB_V + 1:
		var v := float(iv) / float(SUB_V)
		var y := v - 0.5
		# Gentle conformal cylindrical wrap so cut ends hug the chestplate/limb cleanly without dipping inside plastoid!
		var z_long := -0.024 * (y * 2.0) * (y * 2.0)
		for iu in SUB_U + 1:
			var u := float(iu) / float(SUB_U)
			var x := u - 0.5
			var z_lat := -0.016 * (x * 2.0) * (x * 2.0)
			var nrm := Vector3(x * 0.16, y * 0.18, 1.0).normalized()
			st.set_uv(Vector2(u, v))
			st.set_normal(nrm)
			st.add_vertex(Vector3(x, y, z_long + z_lat))
	var stride := SUB_U + 1
	for iv in SUB_V:
		for iu in SUB_U:
			var a := iv * stride + iu
			var b := a + 1
			var c := (iv + 1) * stride + iu
			var d := c + 1
			st.add_index(a)
			st.add_index(b)
			st.add_index(c)
			st.add_index(b)
			st.add_index(d)
			st.add_index(c)
	_armor_scorch_mesh = st.commit()
	return _armor_scorch_mesh


func _make_scorch_material(blade_color: Color, glow_duration: float, total_lifetime: float, bias: float = 0.0045) -> Material:
	if _scorch_shader != null:
		var sm := ShaderMaterial.new()
		sm.shader = _scorch_shader
		sm.set_shader_parameter("blade_color", blade_color)
		sm.set_shader_parameter("burn_age", 0.0)
		sm.set_shader_parameter("glow_duration", glow_duration)
		sm.set_shader_parameter("total_lifetime", total_lifetime)
		sm.set_shader_parameter("seed", randf_range(0.5, 97.5))
		sm.set_shader_parameter("surface_bias", bias)
		sm.render_priority = 2
		return sm
	var fb := StandardMaterial3D.new()
	fb.albedo_color = Color(0.04, 0.035, 0.035, 0.9)
	fb.emission_enabled = true
	fb.emission = Color(1.0, 0.45, 0.08)
	fb.emission_energy_multiplier = 4.0
	fb.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	fb.cull_mode = BaseMaterial3D.CULL_DISABLED
	return fb


func _ensure_scorch_pool(parent: Node) -> void:
	if _scorch_parent == parent and not _scorch_pool.is_empty():
		var first_raw: Variant = _scorch_pool[0].get("mesh", null)
		if is_instance_valid(first_raw):
			return
	for entry in _scorch_pool:
		var old_raw: Variant = entry.get("mesh", null)
		if is_instance_valid(old_raw):
			(old_raw as Node).queue_free()
	_scorch_pool.clear()
	_scorch_parent = parent
	_scorch_idx = 0
	var pool_n := SCORCH_POOL_SIZE_MOBILE if (OS.has_feature("android") or OS.has_feature("mobile")) else SCORCH_POOL_SIZE
	var qm := _get_or_build_scorch_quad_mesh()
	for i in pool_n:
		var mi := MeshInstance3D.new()
		mi.name = "PooledSaberScorch_%d" % i
		mi.mesh = qm
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var mat := _make_scorch_material(Color(0.18, 0.56, 1.0), 3.4, 11.0, 0.0055)
		mi.material_override = mat
		mi.visible = false
		parent.add_child(mi)
		_scorch_pool.append({
			"mesh": mi,
			"mat": mat,
			"active": false,
			"age": 0.0,
			"lifetime": 11.0,
			"glow_duration": 3.4,
		})


## Stamps a glowing, physically cooling molten lightsaber scorch mark onto world geometry or physics props.
func spawn_saber_scorch_mark(
	world_pos: Vector3,
	surface_normal: Vector3,
	tangent_dir: Vector3 = Vector3.ZERO,
	length_m: float = 0.24,
	width_m: float = 0.095,
	blade_color: Color = Color(0.18, 0.56, 1.0),
	glow_duration: float = 3.5,
	total_lifetime: float = 11.5,
	attach_parent: Node3D = null
) -> MeshInstance3D:
	var scene_root := get_tree().current_scene
	if scene_root == null or not scene_root.is_inside_tree():
		scene_root = get_tree().root
	if scene_root == null:
		return null
	_ensure_scorch_pool(scene_root)
	if _scorch_pool.is_empty():
		return null

	var entry: Dictionary = _scorch_pool[_scorch_idx]
	_scorch_idx = (_scorch_idx + 1) % _scorch_pool.size()
	var raw_mi: Variant = entry.get("mesh", null)
	var mi: MeshInstance3D = (raw_mi as MeshInstance3D) if is_instance_valid(raw_mi) else null
	if mi == null:
		mi = MeshInstance3D.new()
		mi.name = "PooledSaberScorch_Rebuilt"
		mi.mesh = _get_or_build_scorch_quad_mesh()
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var new_mat := _make_scorch_material(blade_color, glow_duration, total_lifetime, 0.0055)
		mi.material_override = new_mat
		scene_root.add_child(mi)
		entry["mesh"] = mi
		entry["mat"] = new_mat

	var target_parent: Node = attach_parent if (attach_parent != null and is_instance_valid(attach_parent) and attach_parent.is_inside_tree()) else _scorch_parent
	if target_parent == null or not is_instance_valid(target_parent):
		return null
	if mi.get_parent() != target_parent:
		if mi.get_parent() != null:
			mi.get_parent().remove_child(mi)
		target_parent.add_child(mi)

	var nrm := surface_normal.normalized() if surface_normal.length_squared() > 0.0001 else Vector3.UP
	var tan_proj := tangent_dir - nrm * tangent_dir.dot(nrm)
	if tan_proj.length_squared() < 0.0001:
		var ref := Vector3.UP if absf(nrm.dot(Vector3.UP)) < 0.92 else Vector3.RIGHT
		tan_proj = ref - nrm * ref.dot(nrm)
	var axis_y := tan_proj.normalized()
	var axis_x := axis_y.cross(nrm).normalized()
	var orient := Basis(axis_x, axis_y, nrm).orthonormalized()
	var safe_w := clampf(width_m, 0.045, 0.28)
	var safe_l := clampf(length_m, 0.09, 0.85)
	var world_xf := Transform3D(orient.scaled_local(Vector3(safe_w, safe_l, 1.0)), world_pos + nrm * 0.006)
	if target_parent is Node3D and target_parent != _scorch_parent:
		mi.transform = (target_parent as Node3D).global_transform.affine_inverse() * world_xf
	else:
		mi.global_transform = world_xf

	var sm := entry.get("mat", null) as ShaderMaterial
	if sm != null:
		sm.set_shader_parameter("blade_color", blade_color)
		sm.set_shader_parameter("burn_age", 0.0)
		sm.set_shader_parameter("glow_duration", glow_duration)
		sm.set_shader_parameter("total_lifetime", total_lifetime)
		sm.set_shader_parameter("seed", randf_range(0.5, 97.5))
	entry["active"] = true
	entry["age"] = 0.0
	entry["lifetime"] = total_lifetime
	entry["glow_duration"] = glow_duration
	mi.visible = true
	_total_world_scorches_spawned += 1
	return mi


## Attaches a conformal glowing molten lightsaber slash mark directly onto the closest Skeleton3D armor bone
## of a Clone Trooper (moves seamlessly with animations, hit-reacts, Force throws, AND Jolt Physics ragdolls!).
func spawn_armor_scorch_mark(
	target: Node3D,
	world_hit_pos: Vector3,
	blade_color: Color = Color(0.18, 0.56, 1.0),
	slash_dir: Vector3 = Vector3.ZERO,
	kind: String = "light"
) -> MeshInstance3D:
	if target == null or not is_instance_valid(target) or not target.is_inside_tree():
		return null

	var skel: Skeleton3D = target.get("skeleton") as Skeleton3D if "skeleton" in target else null
	if skel == null:
		skel = target.find_child("Skeleton3D", true, false) as Skeleton3D

	const ARMOR_BONES := [
		{"name": "Spine2",       "r": 0.160, "offset_y": 0.00, "fwd": 0.064, "bias": 0.0},
		{"name": "Spine1",       "r": 0.152, "offset_y": 0.01, "fwd": 0.058, "bias": 0.02},
		{"name": "Spine",        "r": 0.145, "offset_y": 0.01, "fwd": 0.050, "bias": 0.04},
		{"name": "LeftArm",      "r": 0.086, "offset_y": 0.0,  "fwd": 0.0,   "bias": 0.16},
		{"name": "RightArm",     "r": 0.086, "offset_y": 0.0,  "fwd": 0.0,   "bias": 0.16},
		{"name": "LeftForeArm",  "r": 0.070, "offset_y": 0.0,  "fwd": 0.0,   "bias": 0.18},
		{"name": "RightForeArm", "r": 0.070, "offset_y": 0.0,  "fwd": 0.0,   "bias": 0.18},
		{"name": "LeftUpLeg",    "r": 0.106, "offset_y": 0.0,  "fwd": 0.0,   "bias": 0.09},
		{"name": "RightUpLeg",   "r": 0.106, "offset_y": 0.0,  "fwd": 0.0,   "bias": 0.09},
		{"name": "LeftLeg",      "r": 0.080, "offset_y": 0.0,  "fwd": 0.0,   "bias": 0.11},
		{"name": "RightLeg",     "r": 0.080, "offset_y": 0.0,  "fwd": 0.0,   "bias": 0.11},
		{"name": "Head",         "r": 0.136, "offset_y": 0.05, "fwd": 0.015, "bias": 0.13},
	]

	var chosen_bone := ""
	var chosen_idx := -1
	var chosen_radius := 0.172
	var chosen_world_center := target.global_position + Vector3(0.0, 1.24, 0.0)
	var attach_parent: Node3D = target

	if skel != null and is_instance_valid(skel) and skel.is_inside_tree():
		var best_score := INF
		var skel_xf := skel.global_transform
		var body_fwd := -target.global_basis.z
		body_fwd.y = 0.0
		body_fwd = body_fwd.normalized() if body_fwd.length_squared() > 0.0001 else Vector3.FORWARD
		for spec in ARMOR_BONES:
			var bname: String = spec["name"]
			var bi := skel.find_bone(bname)
			if bi < 0:
				continue
			var b_pose := skel_xf * skel.get_bone_global_pose(bi)
			# Offset Spine bones forward from the anatomical spine into the true ribcage center so front breastplate & backplate sit flush!
			var b_center := b_pose.origin + b_pose.basis.y * float(spec["offset_y"]) + body_fwd * float(spec["fwd"])
			var score := b_center.distance_to(world_hit_pos) + float(spec["bias"])
			if score < best_score:
				best_score = score
				chosen_bone = bname
				chosen_idx = bi
				chosen_radius = float(spec["r"])
				chosen_world_center = b_center
		if chosen_idx >= 0:
			var att_name := "SaberBurnAttach_%s" % chosen_bone
			var att := skel.get_node_or_null(att_name) as BoneAttachment3D
			if att == null:
				att = BoneAttachment3D.new()
				att.name = att_name
				att.bone_name = chosen_bone
				skel.add_child(att)
			attach_parent = att

	# Enforce per-actor scar cap (recycles oldest scar cleanly when testing endlessly in Debug Hangar!)
	var actor_id := target.get_instance_id()
	var actor_list: Array = _actor_armor_scorches.get(actor_id, [])
	var cleaned: Array = []
	for item in actor_list:
		var raw_old: Variant = item.get("mesh", null)
		if is_instance_valid(raw_old):
			var m_old := raw_old as MeshInstance3D
			if m_old != null and not m_old.is_queued_for_deletion():
				cleaned.append(item)
	while cleaned.size() >= MAX_ARMOR_SCORCHES_PER_ACTOR:
		var oldest: Dictionary = cleaned.pop_front()
		var raw_del: Variant = oldest.get("mesh", null)
		if is_instance_valid(raw_del):
			var old_mesh := raw_del as MeshInstance3D
			if old_mesh != null:
				if old_mesh.get_parent() != null:
					old_mesh.get_parent().remove_child(old_mesh)
				old_mesh.queue_free()
		_armor_scorches.erase(oldest)

	# Outward radial surface normal from bone center toward hit point (keeps slash strictly flush on outer armor shell!)
	var out_vec := world_hit_pos - chosen_world_center
	if out_vec.length_squared() < 0.0004:
		out_vec = -target.global_basis.z
	var out_nrm := out_vec.normalized()
	# On torso bones, project cleanly onto the curved breastplate/backplate outer shell with generous forward clearance
	if chosen_bone in ["Spine2", "Spine1", "Spine"]:
		out_nrm = Vector3(out_nrm.x, clampf(out_nrm.y, -0.18, 0.18), out_nrm.z).normalized()
	var surface_pos := chosen_world_center + out_nrm * chosen_radius

	# Orient slash along actual swing vector projected onto the armor tangent plane
	var cut_dir := slash_dir
	if cut_dir.length_squared() < 0.001:
		var right_v := target.global_basis.x
		match kind:
			"heavy":
				cut_dir = (Vector3.DOWN * 0.85 + right_v * 0.52).normalized()
			"stab":
				cut_dir = (Vector3.UP * 0.7 + right_v * 0.3).normalized()
			_:
				var sign_x := 1.0 if (cleaned.size() % 2 == 0) else -1.0
				cut_dir = (right_v * sign_x * 0.78 + Vector3.UP * 0.62).normalized()
	var tan_cut := cut_dir - out_nrm * cut_dir.dot(out_nrm)
	if tan_cut.length_squared() < 0.0004:
		tan_cut = Vector3.UP.cross(out_nrm)
		if tan_cut.length_squared() < 0.0004:
			tan_cut = Vector3.RIGHT
	var axis_y := tan_cut.normalized()
	var axis_x := axis_y.cross(out_nrm).normalized()
	var orient := Basis(axis_x, axis_y, out_nrm).orthonormalized()

	var is_torso := chosen_bone in ["Spine2", "Spine1", "Spine", ""]
	var cut_len := 0.24 if (kind == "heavy" and is_torso) else (0.12 if kind == "stab" else (0.20 if is_torso else 0.15))
	var cut_w := 0.068 if kind == "stab" else (0.064 if kind == "heavy" else 0.052)
	var glow_dur := 3.8 if kind != "light" else 3.2
	var total_life := 14.0

	var world_xf := Transform3D(orient.scaled_local(Vector3(cut_w, cut_len, 1.0)), surface_pos)
	var parent_xf := attach_parent.global_transform
	if attach_parent is BoneAttachment3D and skel != null and chosen_idx >= 0:
		parent_xf = skel.global_transform * skel.get_bone_global_pose(chosen_idx)

	var mi := MeshInstance3D.new()
	mi.name = "ArmorSaberScorch_%d" % _total_armor_scorches_spawned
	mi.mesh = _get_or_build_armor_scorch_mesh()
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var mat := _make_scorch_material(blade_color, glow_dur, total_life, 0.008)
	mi.material_override = mat
	attach_parent.add_child(mi)
	mi.transform = parent_xf.affine_inverse() * world_xf

	var rec := {
		"mesh": mi,
		"mat": mat,
		"actor_id": actor_id,
		"bone": chosen_bone,
		"age": 0.0,
		"glow_duration": glow_dur,
		"lifetime": total_life,
	}
	cleaned.append(rec)
	_actor_armor_scorches[actor_id] = cleaned
	_armor_scorches.append(rec)
	_total_armor_scorches_spawned += 1
	return mi


func _tick_saber_scorch_marks(delta: float) -> void:
	for entry in _scorch_pool:
		if not bool(entry.get("active", false)):
			continue
		var raw_mi: Variant = entry.get("mesh", null)
		if not is_instance_valid(raw_mi):
			entry["active"] = false
			continue
		var mi := raw_mi as MeshInstance3D
		if mi == null or mi.is_queued_for_deletion():
			entry["active"] = false
			continue
		var age := float(entry["age"]) + delta
		entry["age"] = age
		if age >= float(entry["lifetime"]):
			entry["active"] = false
			mi.visible = false
			if is_instance_valid(_scorch_parent) and mi.get_parent() != _scorch_parent:
				if mi.get_parent() != null:
					mi.get_parent().remove_child(mi)
				_scorch_parent.add_child(mi)
		else:
			var sm := entry.get("mat", null) as ShaderMaterial
			if sm != null:
				sm.set_shader_parameter("burn_age", age)

	var i := _armor_scorches.size() - 1
	while i >= 0:
		var rec: Dictionary = _armor_scorches[i]
		var raw_mi: Variant = rec.get("mesh", null)
		if not is_instance_valid(raw_mi):
			_armor_scorches.remove_at(i)
			i -= 1
			continue
		var mi := raw_mi as MeshInstance3D
		if mi == null or mi.is_queued_for_deletion():
			_armor_scorches.remove_at(i)
			i -= 1
			continue
		var age := float(rec["age"]) + delta
		rec["age"] = age
		if age >= float(rec["lifetime"]):
			if mi.get_parent() != null:
				mi.get_parent().remove_child(mi)
			mi.queue_free()
			_armor_scorches.remove_at(i)
			var aid := int(rec["actor_id"])
			if _actor_armor_scorches.has(aid):
				var arr: Array = _actor_armor_scorches[aid]
				arr.erase(rec)
				if arr.is_empty():
					_actor_armor_scorches.erase(aid)
		else:
			var sm := rec.get("mat", null) as ShaderMaterial
			if sm != null:
				sm.set_shader_parameter("burn_age", age)
		i -= 1


func get_active_scorch_counts() -> Dictionary:
	var active_world := 0
	for entry in _scorch_pool:
		if bool(entry.get("active", false)):
			active_world += 1
	var active_armor := 0
	for rec in _armor_scorches:
		if is_instance_valid(rec.get("mesh", null)):
			active_armor += 1
	return {
		"active_world": active_world,
		"active_armor": active_armor,
		"total_world": _total_world_scorches_spawned,
		"total_armor": _total_armor_scorches_spawned,
		"active_blaster": get_active_blaster_scorch_count(),
		"total_blaster": _total_blaster_scorches_spawned,
	}


# ==============================================================================
# BATTLEFRONT II (2017) BLASTER SCORCHES, THERMAL DETONATOR BLAST & SCAN REVEAL
# ==============================================================================

func _make_blaster_scorch_material(diameter_m: float) -> Material:
	var glow_dur := 2.8 if diameter_m >= 0.8 else 1.85
	var total_life := 18.0 if diameter_m >= 0.8 else 14.0
	if _blaster_scorch_shader != null:
		var sm := ShaderMaterial.new()
		sm.shader = _blaster_scorch_shader
		sm.set_shader_parameter("bolt_color", Color(1.0, 0.48, 0.14) if diameter_m >= 0.8 else Color(0.32, 0.72, 1.0))
		sm.set_shader_parameter("burn_age", 0.0)
		sm.set_shader_parameter("glow_duration", glow_dur)
		sm.set_shader_parameter("total_lifetime", total_life)
		sm.set_shader_parameter("seed", randf_range(0.5, 97.5))
		sm.set_shader_parameter("surface_bias", 0.006)
		sm.render_priority = 2
		return sm
	var fb := StandardMaterial3D.new()
	fb.albedo_color = Color(0.03, 0.03, 0.03, 0.88)
	fb.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	fb.cull_mode = BaseMaterial3D.CULL_DISABLED
	return fb


func _ensure_blaster_scorch_pool(parent: Node) -> void:
	if _blaster_scorch_parent == parent and not _blaster_scorch_pool.is_empty():
		var first_raw: Variant = _blaster_scorch_pool[0].get("mesh", null)
		if is_instance_valid(first_raw):
			return
	for entry in _blaster_scorch_pool:
		var old_raw: Variant = entry.get("mesh", null)
		if is_instance_valid(old_raw):
			(old_raw as Node).queue_free()
	_blaster_scorch_pool.clear()
	_blaster_scorch_parent = parent
	_blaster_scorch_idx = 0
	var pool_n := BLASTER_SCORCH_POOL_SIZE_MOBILE if (OS.has_feature("android") or OS.has_feature("mobile")) else BLASTER_SCORCH_POOL_SIZE
	var qm := _get_or_build_scorch_quad_mesh()
	for i in pool_n:
		var mi := MeshInstance3D.new()
		mi.name = "PooledBlasterScorch_%d" % i
		mi.mesh = qm
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var mat := _make_blaster_scorch_material(0.22)
		mi.material_override = mat
		mi.visible = false
		parent.add_child(mi)
		_blaster_scorch_pool.append({
			"mesh": mi,
			"mat": mat,
			"active": false,
			"age": 0.0,
			"lifetime": 14.0,
		})


## Stamps a pooled circular carbonized blaster impact / thermal blast crater onto walls, floors, or props.
func spawn_blaster_scorch_mark(
	world_pos: Vector3,
	surface_normal: Vector3,
	diameter_m: float = 0.22,
	attach_parent: Node3D = null
) -> MeshInstance3D:
	var scene_root := get_tree().current_scene
	if scene_root == null or not scene_root.is_inside_tree():
		scene_root = get_tree().root
	if scene_root == null:
		return null
	_ensure_blaster_scorch_pool(scene_root)
	if _blaster_scorch_pool.is_empty():
		return null

	var entry: Dictionary = _blaster_scorch_pool[_blaster_scorch_idx]
	_blaster_scorch_idx = (_blaster_scorch_idx + 1) % _blaster_scorch_pool.size()
	var raw_mi: Variant = entry.get("mesh", null)
	var mi: MeshInstance3D = (raw_mi as MeshInstance3D) if is_instance_valid(raw_mi) else null
	if mi == null:
		mi = MeshInstance3D.new()
		mi.name = "PooledBlasterScorch_Rebuilt"
		mi.mesh = _get_or_build_scorch_quad_mesh()
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var new_mat := _make_blaster_scorch_material(diameter_m)
		mi.material_override = new_mat
		scene_root.add_child(mi)
		entry["mesh"] = mi
		entry["mat"] = new_mat

	var target_parent: Node = attach_parent if (attach_parent != null and is_instance_valid(attach_parent) and attach_parent.is_inside_tree()) else _blaster_scorch_parent
	if target_parent == null or not is_instance_valid(target_parent):
		return null
	if mi.get_parent() != target_parent:
		if mi.get_parent() != null:
			mi.get_parent().remove_child(mi)
		target_parent.add_child(mi)

	var nrm := surface_normal.normalized() if surface_normal.length_squared() > 0.0001 else Vector3.UP
	var ref := Vector3.UP if absf(nrm.dot(Vector3.UP)) < 0.92 else Vector3.RIGHT
	var axis_x := ref.cross(nrm).normalized()
	var axis_y := nrm.cross(axis_x).normalized()
	var spin := Basis(nrm, randf() * TAU)
	var orient := (spin * Basis(axis_x, axis_y, nrm)).orthonormalized()
	var safe_d := clampf(diameter_m, 0.12, 2.2)
	var world_xf := Transform3D(orient.scaled_local(Vector3(safe_d, safe_d, 1.0)), world_pos + nrm * 0.007)
	if target_parent is Node3D and target_parent != _blaster_scorch_parent:
		mi.transform = (target_parent as Node3D).global_transform.affine_inverse() * world_xf
	else:
		mi.global_transform = world_xf

	var is_blast := safe_d >= 0.8
	var glow_dur := 2.9 if is_blast else 1.85
	var total_life := 18.0 if is_blast else 14.0
	var sm := entry.get("mat", null) as ShaderMaterial
	if sm != null:
		sm.set_shader_parameter("bolt_color", Color(1.0, 0.46, 0.12) if is_blast else Color(0.32, 0.72, 1.0))
		sm.set_shader_parameter("burn_age", 0.0)
		sm.set_shader_parameter("glow_duration", glow_dur)
		sm.set_shader_parameter("total_lifetime", total_life)
		sm.set_shader_parameter("seed", randf_range(0.5, 97.5))
	entry["active"] = true
	entry["age"] = 0.0
	entry["lifetime"] = total_life
	mi.visible = true
	_total_blaster_scorches_spawned += 1
	return mi


func _tick_blaster_scorch_marks(delta: float) -> void:
	for entry in _blaster_scorch_pool:
		if not bool(entry.get("active", false)):
			continue
		var raw_mi: Variant = entry.get("mesh", null)
		if not is_instance_valid(raw_mi):
			entry["active"] = false
			continue
		var mi := raw_mi as MeshInstance3D
		if mi == null or mi.is_queued_for_deletion():
			entry["active"] = false
			continue
		var age := float(entry["age"]) + delta
		entry["age"] = age
		if age >= float(entry["lifetime"]):
			entry["active"] = false
			mi.visible = false
			if is_instance_valid(_blaster_scorch_parent) and mi.get_parent() != _blaster_scorch_parent:
				if mi.get_parent() != null:
					mi.get_parent().remove_child(mi)
				_blaster_scorch_parent.add_child(mi)
		else:
			var sm := entry.get("mat", null) as ShaderMaterial
			if sm != null:
				sm.set_shader_parameter("burn_age", age)


func get_active_blaster_scorch_count() -> int:
	var n := 0
	for entry in _blaster_scorch_pool:
		if bool(entry.get("active", false)):
			n += 1
	return n


## Multi-layer Battlefront II Thermal Detonator plasma concussion detonation VFX.
func spawn_thermal_detonator_blast(pos: Vector3, radius: float = 6.2) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var parent := get_tree().current_scene
	if parent == null or not parent.is_inside_tree():
		parent = get_tree().root
	if parent == null or not parent.is_inside_tree():
		return
	spawn_impact_flash(pos + Vector3.UP * 0.45, Color(1.0, 0.54, 0.16), 14.0, maxf(radius * 2.8, 16.0), 0.36)
	spawn_spark_burst(pos + Vector3.UP * 0.2, Color(1.0, 0.72, 0.28), 14, Vector3.UP, 115.0)
	spawn_force_ring(pos + Vector3.UP * 0.35, Vector3.UP, radius * 1.15)

	var root := Node3D.new()
	root.name = "ThermalDetonatorBlastVFX"
	parent.add_child(root)
	root.global_position = pos + Vector3.UP * 0.25

	# Glowing plasma fireball shell expanding rapidly then collapsing into ember smoke
	var core_mi := MeshInstance3D.new()
	var sph := SphereMesh.new()
	sph.radius = 0.5
	sph.height = 1.0
	sph.radial_segments = 24
	sph.rings = 14
	core_mi.mesh = sph
	core_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var cmat := StandardMaterial3D.new()
	cmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	cmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	cmat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	cmat.albedo_color = Color(1.0, 0.62, 0.20, 0.92)
	cmat.emission_enabled = true
	cmat.emission = Color(1.0, 0.46, 0.12)
	cmat.emission_energy_multiplier = 7.5
	core_mi.material_override = cmat
	core_mi.scale = Vector3.ONE * 0.35
	root.add_child(core_mi)

	# Expanding horizontal plasma shock ring
	var ring_mi := MeshInstance3D.new()
	var torus := TorusMesh.new()
	torus.inner_radius = 0.76
	torus.outer_radius = 1.0
	torus.rings = 28
	torus.ring_segments = 12
	ring_mi.mesh = torus
	ring_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var rmat := StandardMaterial3D.new()
	rmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	rmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	rmat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	rmat.albedo_color = Color(0.52, 0.86, 1.0, 0.85)
	rmat.emission_enabled = true
	rmat.emission = Color(0.45, 0.82, 1.0)
	rmat.emission_energy_multiplier = 5.5
	ring_mi.material_override = rmat
	ring_mi.scale = Vector3(0.4, 0.25, 0.4)
	root.add_child(ring_mi)

	var tw := root.create_tween()
	tw.set_parallel(true)
	tw.tween_property(core_mi, "scale", Vector3.ONE * (radius * 0.78), 0.28).set_trans(Tween.TRANS_EXPO).set_ease(Tween.EASE_OUT)
	tw.tween_property(cmat, "albedo_color:a", 0.0, 0.38).set_delay(0.06).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	tw.tween_property(ring_mi, "scale", Vector3(radius * 1.08, 0.18, radius * 1.08), 0.42).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
	tw.tween_property(rmat, "albedo_color:a", 0.0, 0.42).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	tw.chain().tween_callback(root.queue_free)


## Battlefront II expanding cyan holographic recon scan sphere / floor wave.
func spawn_scan_pulse_ring(origin: Vector3, max_radius: float = 28.0) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var parent := get_tree().current_scene
	if parent == null or not parent.is_inside_tree():
		parent = get_tree().root
	if parent == null or not parent.is_inside_tree():
		return
	spawn_impact_flash(origin + Vector3.UP * 0.5, Color(0.22, 0.82, 1.0), 5.5, 10.0, 0.28)
	var root := Node3D.new()
	root.name = "ScanPulseWaveVFX"
	parent.add_child(root)
	root.global_position = origin

	var ring_mi := MeshInstance3D.new()
	var torus := TorusMesh.new()
	torus.inner_radius = 0.94
	torus.outer_radius = 1.0
	torus.rings = 48
	torus.ring_segments = 8
	ring_mi.mesh = torus
	ring_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var rmat := StandardMaterial3D.new()
	rmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	rmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	rmat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	rmat.albedo_color = Color(0.20, 0.86, 1.0, 0.88)
	rmat.emission_enabled = true
	rmat.emission = Color(0.22, 0.88, 1.0)
	rmat.emission_energy_multiplier = 4.6
	ring_mi.material_override = rmat
	ring_mi.scale = Vector3(0.6, 0.35, 0.6)
	root.add_child(ring_mi)

	var dome_mi := MeshInstance3D.new()
	var sph := SphereMesh.new()
	sph.radius = 1.0
	sph.height = 2.0
	sph.radial_segments = 32
	sph.rings = 16
	dome_mi.mesh = sph
	dome_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var dmat := StandardMaterial3D.new()
	dmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	dmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	dmat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	dmat.cull_mode = BaseMaterial3D.CULL_DISABLED
	dmat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	dmat.albedo_color = Color(0.14, 0.72, 1.0, 0.16)
	dome_mi.material_override = dmat
	dome_mi.scale = Vector3.ONE * 0.6
	root.add_child(dome_mi)

	var tw := root.create_tween()
	tw.set_parallel(true)
	tw.tween_property(ring_mi, "scale", Vector3(max_radius, 0.25, max_radius), 1.15).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
	tw.tween_property(rmat, "albedo_color:a", 0.0, 1.15).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	tw.tween_property(dome_mi, "scale", Vector3.ONE * max_radius, 1.15).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
	tw.tween_property(dmat, "albedo_color:a", 0.0, 0.95).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	tw.chain().tween_callback(root.queue_free)


## Highlights a scanned enemy (e.g. stealth Jedi) through walls for `duration` seconds using material_overlay.
func apply_scan_reveal(target: Node3D, duration: float = 3.5) -> void:
	if target == null or not is_instance_valid(target):
		return
	var tid := target.get_instance_id()
	for rec in _scan_reveals:
		if int(rec.get("id", 0)) == tid:
			rec["remaining"] = maxf(float(rec["remaining"]), duration)
			rec["duration"] = maxf(float(rec["duration"]), duration)
			return
	var overlay_mat: Material = null
	if _scan_reveal_shader != null:
		var sm := ShaderMaterial.new()
		sm.shader = _scan_reveal_shader
		sm.set_shader_parameter("reveal_color", Color(1.0, 0.16, 0.12, 1.0))
		sm.set_shader_parameter("reveal_strength", 1.0)
		overlay_mat = sm
	var meshes: Array[MeshInstance3D] = []
	if overlay_mat != null and DisplayServer.get_name() != "headless":
		for child in target.find_children("*", "MeshInstance3D", true, false):
			var mi := child as MeshInstance3D
			if mi == null or mi.is_in_group("fpv_visible"):
				continue
			if mi.material_overlay == null:
				mi.material_overlay = overlay_mat
				meshes.append(mi)
	_scan_reveals.append({
		"id": tid,
		"target": target,
		"meshes": meshes,
		"mat": overlay_mat,
		"remaining": duration,
		"duration": duration,
	})


func is_actor_scan_revealed(target: Node) -> bool:
	if target == null or not is_instance_valid(target):
		return false
	var tid := target.get_instance_id()
	for rec in _scan_reveals:
		if int(rec.get("id", 0)) == tid and float(rec.get("remaining", 0.0)) > 0.0:
			return true
	return false


func _tick_scan_reveals(delta: float) -> void:
	var i := _scan_reveals.size() - 1
	while i >= 0:
		var rec: Dictionary = _scan_reveals[i]
		var rem := float(rec["remaining"]) - delta
		rec["remaining"] = rem
		var raw_t: Variant = rec.get("target", null)
		var dead: bool = (not is_instance_valid(raw_t)) or (raw_t is Object and ("is_dead" in (raw_t as Object)) and bool((raw_t as Object).get("is_dead")))
		if rem <= 0.0 or dead:
			var ov_mat: Material = rec.get("mat", null) as Material
			var meshes: Array = rec.get("meshes", [])
			for raw_m in meshes:
				if is_instance_valid(raw_m):
					var mi := raw_m as MeshInstance3D
					if mi != null and mi.material_overlay == ov_mat:
						mi.material_overlay = null
			_scan_reveals.remove_at(i)
		else:
			var sm := rec.get("mat", null) as ShaderMaterial
			if sm != null:
				var fade := clampf(rem / 0.65, 0.0, 1.0)
				sm.set_shader_parameter("reveal_strength", fade)
		i -= 1


## Spawns an expanding 3D concentric sanctuary fountain water ripple ring (v1.30.0 W3).
func spawn_water_ripple(pos: Vector3, max_radius: float = 1.85, strength: float = 1.0) -> void:
	_total_water_ripples_spawned += 1
	if DisplayServer.get_name() == "headless":
		return
	var parent := get_tree().current_scene
	if parent == null or not parent.is_inside_tree():
		return
	var root := Node3D.new()
	root.name = "WaterRippleRing"
	parent.add_child(root)
	root.global_position = Vector3(pos.x, pos.y + 0.025, pos.z)

	var ring_mi := MeshInstance3D.new()
	var torus := TorusMesh.new()
	torus.inner_radius = 0.86
	torus.outer_radius = 1.0
	torus.rings = 28
	torus.ring_segments = 8
	ring_mi.mesh = torus
	ring_mi.scale = Vector3(0.22, 0.06, 0.22)
	ring_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	mat.albedo_color = Color(0.54, 0.92, 1.0, clampf(0.56 * strength, 0.15, 0.72))
	ring_mi.material_override = mat
	root.add_child(ring_mi)

	var r_end := clampf(max_radius, 0.65, 3.6)
	var tw := root.create_tween()
	tw.set_parallel(true)
	tw.tween_property(ring_mi, "scale", Vector3(r_end, 0.02, r_end), 0.95).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
	tw.tween_property(mat, "albedo_color:a", 0.0, 0.95).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	tw.chain().tween_callback(root.queue_free)


## Spawns a crisp aqua water splash droplet burst + expanding concentric ripple (v1.30.0 W3).
func spawn_water_splash(pos: Vector3, intensity: float = 1.0) -> void:
	_total_water_splashes_spawned += 1
	spawn_water_ripple(pos, lerpf(1.25, 2.35, clampf(intensity, 0.2, 1.5) / 1.5), clampf(intensity, 0.4, 1.2))
	if DisplayServer.get_name() == "headless":
		return
	var parent := get_tree().current_scene
	if parent == null or not parent.is_inside_tree():
		return
	var is_mobile := OS.has_feature("android") or OS.has_feature("mobile")
	var drops := CPUParticles3D.new()
	drops.name = "WaterFootstepSplash"
	drops.one_shot = true
	drops.explosiveness = 0.92
	drops.amount = (5 if is_mobile else 10)
	drops.lifetime = 0.42
	drops.local_coords = false
	drops.direction = Vector3.UP
	drops.spread = 54.0
	drops.initial_velocity_min = 1.1 * clampf(intensity, 0.5, 1.6)
	drops.initial_velocity_max = 2.6 * clampf(intensity, 0.5, 1.6)
	drops.gravity = Vector3(0.0, -11.5, 0.0)
	drops.scale_amount_min = 0.06
	drops.scale_amount_max = 0.14
	drops.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var qm := QuadMesh.new()
	qm.size = Vector2(0.12, 0.12)
	var dmat := StandardMaterial3D.new()
	dmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	dmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	dmat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	dmat.vertex_color_use_as_albedo = true
	dmat.albedo_color = Color(0.62, 0.94, 1.0, 0.72)
	qm.material = dmat
	drops.mesh = qm
	var dg := Gradient.new()
	dg.set_color(0, Color(0.76, 0.96, 1.0, 0.78))
	dg.set_color(1, Color(0.42, 0.84, 1.0, 0.0))
	drops.color_ramp = dg
	parent.add_child(drops)
	drops.global_position = Vector3(pos.x, pos.y + 0.08, pos.z)
	drops.emitting = true
	var tree := get_tree()
	if tree != null:
		tree.create_timer(0.62, false).timeout.connect(func():
			if is_instance_valid(drops):
				drops.queue_free()
		)


func get_water_vfx_counts() -> Dictionary:
	return {
		"ripples": _total_water_ripples_spawned,
		"splashes": _total_water_splashes_spawned,
	}


## v1.31.0 I3: Concealing 5 s billowing steam cloud when an ignited lightsaber dips into sanctuary fountain water!
func spawn_steam_cloud(pos: Vector3, scale_mult: float = 1.0, duration: float = 5.0) -> Node3D:
	_total_steam_clouds_spawned += 1
	var parent: Node = null
	if is_inside_tree():
		parent = get_tree().current_scene
		if parent == null:
			parent = get_tree().get_first_node_in_group("temple_level")
		if parent == null:
			parent = get_tree().root
	if parent == null or not parent.is_inside_tree():
		return null
	var root := Node3D.new()
	root.name = "SaberWaterSteamCloud_%d" % _total_steam_clouds_spawned
	root.add_to_group("steam_concealment")
	root.set_meta("radius", 3.4 * maxf(scale_mult, 0.5))
	parent.add_child(root)
	root.global_position = pos

	if DisplayServer.get_name() != "headless":
		var is_mobile := _is_mobile_perf_tier()
		var steam := CPUParticles3D.new()
		steam.name = "SteamMistPlume"
		steam.one_shot = false
		steam.amount = 14 if is_mobile else 28
		steam.lifetime = 1.65
		steam.local_coords = false
		steam.emission_shape = CPUParticles3D.EMISSION_SHAPE_SPHERE
		steam.emission_sphere_radius = 0.65 * scale_mult
		steam.direction = Vector3.UP
		steam.spread = 48.0
		steam.initial_velocity_min = 0.85
		steam.initial_velocity_max = 2.15
		steam.gravity = Vector3(0.0, 0.45, 0.0)
		steam.damping_min = 0.9
		steam.damping_max = 1.8
		steam.scale_amount_min = 0.95 * scale_mult
		steam.scale_amount_max = 2.25 * scale_mult
		steam.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var qm := QuadMesh.new()
		qm.size = Vector2(1.15, 1.15)
		if _smoke_shader != null:
			var sm := ShaderMaterial.new()
			sm.shader = _smoke_shader
			sm.set_shader_parameter("opacity", 0.48)
			sm.set_shader_parameter("underglow_strength", 0.14)
			sm.set_shader_parameter("smoke_dark_color", Color(0.86, 0.94, 1.0, 1.0))
			qm.material = sm
		else:
			var mat := StandardMaterial3D.new()
			mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
			mat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
			mat.vertex_color_use_as_albedo = true
			mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
			mat.albedo_color = Color(0.86, 0.93, 0.98, 0.45)
			qm.material = mat
		steam.mesh = qm
		var g := Gradient.new()
		g.set_color(0, Color(0.92, 0.97, 1.0, 0.0))
		g.add_point(0.22, Color(0.88, 0.95, 1.0, 0.52))
		g.add_point(0.75, Color(0.82, 0.90, 0.96, 0.30))
		g.set_color(g.get_point_count() - 1, Color(0.78, 0.86, 0.94, 0.0))
		steam.color_ramp = g
		steam.emitting = true
		root.add_child(steam)
		var tree_v := get_tree()
		if tree_v != null:
			tree_v.create_timer(maxf(duration - 1.2, 0.8), false).timeout.connect(func():
				if is_instance_valid(steam):
					steam.emitting = false
			)

	var tree := get_tree()
	if tree != null:
		tree.create_timer(duration + 0.5, false).timeout.connect(func():
			if is_instance_valid(root):
				root.queue_free()
		)
	return root


## v1.31.0 I3: Scorching elemental ember & fire wave cone launched when Force Push sweeps across Temple flames!
func spawn_fire_gust_wave(origin: Vector3, dir: Vector3, range_m: float = 12.0) -> void:
	_total_fire_gusts_spawned += 1
	if DisplayServer.get_name() == "headless":
		return
	var parent: Node = null
	if is_inside_tree():
		parent = get_tree().current_scene
		if parent == null:
			parent = get_tree().get_first_node_in_group("temple_level")
		if parent == null:
			parent = get_tree().root
	if parent == null or not parent.is_inside_tree():
		return
	var safe_dir := dir.normalized() if dir.length_squared() > 0.0001 else Vector3.FORWARD
	spawn_impact_flash(origin + safe_dir * 1.2 + Vector3.UP * 0.5, Color(1.0, 0.52, 0.14), 8.2, 13.0, 0.34)
	spawn_spark_burst(origin + Vector3.UP * 0.4, Color(1.0, 0.58, 0.16), 14, safe_dir, 34.0)
	var container := Node3D.new()
	container.name = "ForceFireGustWave_%d" % _total_fire_gusts_spawned
	parent.add_child(container)
	_align_node_to_dir(container, origin + Vector3.UP * 0.45, safe_dir)

	var flames := CPUParticles3D.new()
	flames.one_shot = true
	flames.explosiveness = 0.88
	flames.amount = 14 if _is_mobile_perf_tier() else 30
	flames.lifetime = 0.68
	flames.local_coords = false
	flames.direction = Vector3(0.0, 0.12, -1.0).normalized()
	flames.spread = 28.0
	flames.initial_velocity_min = clampf(range_m * 0.9, 9.0, 16.0)
	flames.initial_velocity_max = clampf(range_m * 1.65, 14.0, 26.0)
	flames.damping_min = 6.5
	flames.damping_max = 11.0
	flames.gravity = Vector3(0.0, 1.4, 0.0)
	flames.scale_amount_min = 0.35
	flames.scale_amount_max = 0.95
	flames.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var qm := QuadMesh.new()
	qm.size = Vector2(0.55, 0.55)
	var fmat := StandardMaterial3D.new()
	fmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	fmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	fmat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	fmat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	fmat.vertex_color_use_as_albedo = true
	fmat.albedo_color = Color(1.0, 0.56, 0.14, 0.92)
	qm.material = fmat
	flames.mesh = qm
	var fg := Gradient.new()
	fg.set_color(0, Color(1.0, 0.88, 0.42, 0.95))
	fg.add_point(0.35, Color(1.0, 0.44, 0.10, 0.82))
	fg.set_color(fg.get_point_count() - 1, Color(0.65, 0.12, 0.04, 0.0))
	flames.color_ramp = fg
	flames.emitting = true
	container.add_child(flames)

	var tree := get_tree()
	if tree != null:
		tree.create_timer(0.95, false).timeout.connect(func():
			if is_instance_valid(container):
				container.queue_free()
		)


func get_v1310_vfx_counts() -> Dictionary:
	return {
		"steam_clouds": _total_steam_clouds_spawned,
		"fire_gusts": _total_fire_gusts_spawned,
	}
