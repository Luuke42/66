class_name ForceGripAura
extends Node3D
## Telekinetic debris, swirling Temple dust, Force wisps, and cyan underglow surrounding
## a Force-gripped character or physics prop.
##
## Features:
## - 12 faceted 3D Temple stone/plaster debris shards orbiting in inclined 3D ellipses.
##   Always created (including headless mode) so unit tests verify shard count/lifecycle.
## - When running with a renderer (non-headless):
##   - ForceWisps (GPUParticles3D, pale cyan-blue glowing wisps with orbit + turbulence)
##   - ForceDust (GPUParticles3D, lifted Temple dust/ash swirling around the victim)
##   - ForceAuraLight (OmniLight3D, shadowless cyan telekinetic glow)
## - `set_kinetic_intensity(linear_speed, spin_speed)` speeds up the orbiting debris and glow
##   when swinging or recoil-spinning the victim.
## - `scatter_and_free(throw_vel)` detaches safely to `current_scene`, disables particle emission,
##   flings shards ballistically under gravity while shrinking them over 0.85 s, then frees itself.

const SHARD_COUNT := 12
const SCATTER_DURATION := 0.85
const SCATTER_GRAVITY := -14.0

const WISP_SHADER_PATH := "res://assets/shaders/soft_spark_particle.gdshader"
const SMOKE_SHADER_PATH := "res://assets/shaders/volumetric_smoke_particle.gdshader"
const CRUSH_SHELL_SHADER_PATH := "res://assets/shaders/force_crush_shell.gdshader"
const DEBRIS_GLB_PATH := "res://assets/environment/props/temple_debris_chunks.glb"

const COLOR_CYAN_BASE := Color(0.45, 0.78, 1.0, 1.0)
const COLOR_CRUSH_TENSION := Color(0.96, 0.38, 0.56, 1.0)
const COLOR_CRUSH_EXPLOSIVE := Color(1.0, 0.52, 0.14, 1.0)
const COLOR_CRUSH_HOT := Color(1.0, 0.92, 0.78, 1.0)

static var _debris_meshes_cache: Array[Mesh] = []
static var _debris_loaded: bool = false

var _shards: Array[Dictionary] = []
var _wisps: GPUParticles3D = null
var _wisps_mat: ParticleProcessMaterial = null
var _dust: GPUParticles3D = null
var _light: OmniLight3D = null
var _crush_shell: MeshInstance3D = null
var _crush_shell_shader_mat: ShaderMaterial = null
var _crush_shell_fallback_mat: StandardMaterial3D = null
var _orbit_mult: float = 1.0
var _target_orbit_mult: float = 1.0
var _target_light_energy: float = 1.45
var _crush_progress: float = 0.0
var _target_crush_progress: float = 0.0
var _crush_is_explosive: bool = false
var _radius_scale: float = 1.0
var _crush_spark_timer: float = 0.0
var _time: float = 0.0
var _scattering: bool = false
var _scatter_elapsed: float = 0.0
var _rng := RandomNumberGenerator.new()


func _ready() -> void:
	name = "ForceGripAura"
	_rng.randomize()
	_build_debris_shards()
	if DisplayServer.get_name() != "headless":
		_build_particles_and_light()


static func _load_sculpted_debris_meshes() -> Array[Mesh]:
	if _debris_loaded:
		return _debris_meshes_cache
	_debris_loaded = true
	if ResourceLoader.exists(DEBRIS_GLB_PATH):
		var scene := load(DEBRIS_GLB_PATH) as PackedScene
		if scene != null:
			var inst := scene.instantiate()
			if inst != null:
				for raw_n: Variant in inst.find_children("*", "MeshInstance3D", true, false):
					if not is_instance_valid(raw_n) or not (raw_n is MeshInstance3D):
						continue
					var mi := raw_n as MeshInstance3D
					if mi.mesh != null:
						_debris_meshes_cache.append(mi.mesh)
				inst.free()
	return _debris_meshes_cache


func _build_debris_shards() -> void:
	var sculpted := _load_sculpted_debris_meshes()
	if sculpted.is_empty():
		push_warning("ForceGripAura: sculpted %s not found; using fallback stone shard geometry." % DEBRIS_GLB_PATH)
	var fallback_stone: StandardMaterial3D = null
	if sculpted.is_empty():
		fallback_stone = StandardMaterial3D.new()
		fallback_stone.albedo_color = Color(0.50, 0.45, 0.39)
		fallback_stone.roughness = 0.84
		fallback_stone.metallic = 0.04

	for i in SHARD_COUNT:
		var mi := MeshInstance3D.new()
		mi.name = "DebrisShard_%02d" % i
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		if not sculpted.is_empty():
			mi.mesh = sculpted[i % sculpted.size()]
		else:
			mi.mesh = _build_fractured_shard_mesh(i)
			mi.material_override = fallback_stone
		add_child(mi)

		var axis := Vector3(
			_rng.randf_range(-1.0, 1.0),
			_rng.randf_range(-1.0, 1.0),
			_rng.randf_range(-1.0, 1.0)
		)
		if axis.length_squared() < 0.01:
			axis = Vector3.UP
		var entry := {
			"node": mi,
			"radius": _rng.randf_range(0.55, 1.35),
			"angle": (TAU * float(i) / float(SHARD_COUNT)) + _rng.randf_range(-0.22, 0.22),
			"angular_speed": _rng.randf_range(1.4, 3.2) * (1.0 if i % 3 != 0 else -1.0),
			"y_offset": _rng.randf_range(-0.55, 0.75),
			"bob_amp": _rng.randf_range(0.06, 0.18),
			"bob_freq": _rng.randf_range(1.2, 2.8),
			"bob_phase": _rng.randf_range(0.0, TAU),
			"tilt": _rng.randf_range(-0.38, 0.38),
			"tumble_axis": axis.normalized(),
			"tumble_speed": _rng.randf_range(1.2, 4.4),
			"base_scale": Vector3.ONE * _rng.randf_range(0.75, 1.15),
			"vel": Vector3.ZERO,
		}
		mi.scale = entry["base_scale"]
		mi.position = _compute_orbit_pos(entry, 0.0)
		_shards.append(entry)


func _build_fractured_shard_mesh(seed_i: int) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var lrng := RandomNumberGenerator.new()
	lrng.seed = 4201 + seed_i * 73
	var r := lrng.randf_range(0.04, 0.075)
	var sx := lrng.randf_range(0.85, 1.35)
	var sy := lrng.randf_range(0.55, 1.05)
	var sz := lrng.randf_range(0.75, 1.25)
	var top := Vector3(lrng.randf_range(-0.015, 0.015), r * sy, lrng.randf_range(-0.015, 0.015))
	var bot := Vector3(lrng.randf_range(-0.015, 0.015), -r * sy, lrng.randf_range(-0.015, 0.015))
	var ring: Array[Vector3] = []
	for k in 6:
		var ang := TAU * float(k) / 6.0 + lrng.randf_range(-0.22, 0.22)
		var rad := r * lrng.randf_range(0.75, 1.28)
		ring.append(Vector3(cos(ang) * rad * sx, lrng.randf_range(-r * 0.35, r * 0.35) * sy, sin(ang) * rad * sz))
	for k in 6:
		var a := ring[k]
		var b := ring[(k + 1) % 6]
		st.add_vertex(top)
		st.add_vertex(b)
		st.add_vertex(a)
		st.add_vertex(bot)
		st.add_vertex(a)
		st.add_vertex(b)
	st.generate_normals()
	return st.commit()


func _build_particles_and_light() -> void:
	# Pale cyan-blue Force wisps orbiting the victim.
	_wisps = GPUParticles3D.new()
	_wisps.name = "ForceWisps"
	_wisps.amount = 36
	_wisps.lifetime = 1.4
	_wisps.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var wpm := ParticleProcessMaterial.new()
	wpm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	wpm.emission_sphere_radius = 0.85
	wpm.direction = Vector3(0.0, 1.0, 0.0)
	wpm.spread = 180.0
	wpm.initial_velocity_min = 0.18
	wpm.initial_velocity_max = 0.75
	wpm.orbit_velocity_min = 0.6
	wpm.orbit_velocity_max = 1.8
	wpm.gravity = Vector3(0.0, 0.65, 0.0)
	wpm.turbulence_enabled = true
	wpm.turbulence_noise_strength = 1.35
	wpm.turbulence_noise_scale = 1.8
	wpm.scale_min = 0.06
	wpm.scale_max = 0.16
	var wg := Gradient.new()
	wg.set_color(0, Color(0.55, 0.86, 1.0, 0.0))
	wg.add_point(0.22, Color(0.45, 0.82, 1.0, 0.9))
	wg.set_color(wg.get_point_count() - 1, Color(0.28, 0.65, 1.0, 0.0))
	var wg_tex := GradientTexture1D.new()
	wg_tex.gradient = wg
	wpm.color_ramp = wg_tex
	_wisps_mat = wpm
	_wisps.process_material = wpm
	var wquad := QuadMesh.new()
	wquad.size = Vector2(0.16, 0.16)
	if ResourceLoader.exists(WISP_SHADER_PATH):
		var wsm := ShaderMaterial.new()
		wsm.shader = load(WISP_SHADER_PATH)
		wsm.set_shader_parameter("core_intensity", 3.8)
		wsm.set_shader_parameter("halo_softness", 2.6)
		wquad.material = wsm
	else:
		var wm := StandardMaterial3D.new()
		wm.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		wm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		wm.albedo_color = Color(0.48, 0.82, 1.0, 0.85)
		wm.emission_enabled = true
		wm.emission = Color(0.45, 0.78, 1.0)
		wm.emission_energy_multiplier = 3.2
		wm.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
		wquad.material = wm
	_wisps.draw_pass_1 = wquad
	add_child(_wisps)

	# Lifted Temple dust/ash swirling around the suspended target.
	_dust = GPUParticles3D.new()
	_dust.name = "ForceDust"
	_dust.amount = 22
	_dust.lifetime = 1.8
	_dust.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var dpm := ParticleProcessMaterial.new()
	dpm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	dpm.emission_sphere_radius = 1.05
	dpm.direction = Vector3(0.0, 1.0, 0.0)
	dpm.spread = 140.0
	dpm.initial_velocity_min = 0.25
	dpm.initial_velocity_max = 0.85
	dpm.orbit_velocity_min = 0.35
	dpm.orbit_velocity_max = 1.15
	dpm.gravity = Vector3(0.0, 0.32, 0.0)
	dpm.angular_velocity_min = -45.0
	dpm.angular_velocity_max = 45.0
	dpm.scale_min = 0.45
	dpm.scale_max = 1.05
	var dg := Gradient.new()
	dg.set_color(0, Color(0.62, 0.58, 0.54, 0.0))
	dg.add_point(0.25, Color(0.60, 0.56, 0.52, 0.36))
	dg.set_color(dg.get_point_count() - 1, Color(0.46, 0.44, 0.44, 0.0))
	var dg_tex := GradientTexture1D.new()
	dg_tex.gradient = dg
	dpm.color_ramp = dg_tex
	_dust.process_material = dpm
	var dquad := QuadMesh.new()
	dquad.size = Vector2(0.85, 0.85)
	if ResourceLoader.exists(SMOKE_SHADER_PATH):
		var dsm := ShaderMaterial.new()
		dsm.shader = load(SMOKE_SHADER_PATH)
		dsm.set_shader_parameter("opacity", 0.24)
		dsm.set_shader_parameter("underglow_strength", 0.15)
		dquad.material = dsm
	else:
		var dm := StandardMaterial3D.new()
		dm.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		dm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		dm.albedo_color = Color(0.58, 0.55, 0.52, 0.22)
		dm.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
		dquad.material = dm
	_dust.draw_pass_1 = dquad
	add_child(_dust)

	# Shadowless telekinetic cyan glow illuminating orbiting debris and armor.
	_light = OmniLight3D.new()
	_light.name = "ForceAuraLight"
	_light.light_color = Color(0.45, 0.78, 1.0)
	_light.light_energy = 1.45
	_light.omni_range = 4.2
	_light.omni_attenuation = 1.25
	_light.shadow_enabled = false
	add_child(_light)

	# Inward-compressing Force Crush energy shell (revealed during Telekinetic Crush).
	_crush_shell = MeshInstance3D.new()
	_crush_shell.name = "ForceCrushShell"
	_crush_shell.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var sphere := SphereMesh.new()
	sphere.radius = 0.92
	sphere.height = 1.84
	sphere.radial_segments = 24
	sphere.rings = 16
	_crush_shell.mesh = sphere
	if ResourceLoader.exists(CRUSH_SHELL_SHADER_PATH):
		var csh := load(CRUSH_SHELL_SHADER_PATH) as Shader
		if csh != null:
			_crush_shell_shader_mat = ShaderMaterial.new()
			_crush_shell_shader_mat.shader = csh
			_crush_shell_shader_mat.set_shader_parameter("crush_progress", 0.0)
			_crush_shell_shader_mat.set_shader_parameter("core_color", COLOR_CYAN_BASE)
			_crush_shell_shader_mat.set_shader_parameter("hot_color", COLOR_CRUSH_HOT)
			_crush_shell.material_override = _crush_shell_shader_mat
	if _crush_shell.material_override == null:
		_crush_shell_fallback_mat = StandardMaterial3D.new()
		_crush_shell_fallback_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_crush_shell_fallback_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		_crush_shell_fallback_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		_crush_shell_fallback_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
		_crush_shell_fallback_mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
		_crush_shell_fallback_mat.albedo_color = Color(0.55, 0.85, 1.0, 0.0)
		_crush_shell.material_override = _crush_shell_fallback_mat
	_crush_shell.visible = false
	add_child(_crush_shell)


func _compute_orbit_pos(entry: Dictionary, t: float) -> Vector3:
	var comp := lerpf(1.0, 0.34, _crush_progress) * _radius_scale
	var r := float(entry["radius"]) * comp
	var ang := float(entry["angle"])
	var y_off := float(entry["y_offset"]) * lerpf(1.0, 0.48, _crush_progress) * _radius_scale
	var bob := sin(t * float(entry["bob_freq"]) + float(entry["bob_phase"])) * float(entry["bob_amp"]) * lerpf(1.0, 0.45, _crush_progress)
	var tilt := float(entry["tilt"])
	var jitter := 0.0
	if _crush_progress > 0.12:
		jitter = sin(t * 48.0 + ang * 7.0) * (0.045 * _crush_progress)
	var x := cos(ang) * (r + jitter)
	var z := sin(ang) * (r - jitter)
	var y := y_off + bob + sin(ang) * r * sin(tilt) * 0.45
	return Vector3(x, y, z)


func _process(delta: float) -> void:
	_time += delta
	if _scattering:
		_scatter_elapsed += delta
		var k := clampf(1.0 - (_scatter_elapsed / SCATTER_DURATION), 0.0, 1.0)
		for entry in _shards:
			var raw_mi: Variant = entry.get("node", null)
			if not is_instance_valid(raw_mi) or not (raw_mi is MeshInstance3D):
				continue
			var mi := raw_mi as MeshInstance3D
			var v: Vector3 = entry["vel"]
			v.y += SCATTER_GRAVITY * delta
			entry["vel"] = v
			mi.position += v * delta
			mi.rotate(entry["tumble_axis"], float(entry["tumble_speed"]) * 1.9 * delta)
			mi.scale = (entry["base_scale"] as Vector3) * k
		if _light != null and is_instance_valid(_light):
			_light.light_energy = lerpf(_light.light_energy, 0.0, minf(1.0, delta * 6.5))
		if _scatter_elapsed >= SCATTER_DURATION:
			queue_free()
		return

	_orbit_mult = lerpf(_orbit_mult, _target_orbit_mult, minf(1.0, delta * 8.0))
	_crush_progress = lerpf(_crush_progress, _target_crush_progress, minf(1.0, delta * 12.0))
	var eff_orbit := clampf(_orbit_mult * lerpf(1.0, 3.6, _crush_progress), 1.0, 4.6)

	var tension_col := COLOR_CRUSH_EXPLOSIVE if _crush_is_explosive else COLOR_CRUSH_TENSION
	var cur_col := COLOR_CYAN_BASE
	if _crush_progress > 0.01:
		var mid_t := clampf(_crush_progress * 1.35, 0.0, 1.0)
		var hot_t := clampf((_crush_progress - 0.52) / 0.48, 0.0, 1.0)
		cur_col = COLOR_CYAN_BASE.lerp(tension_col, mid_t).lerp(COLOR_CRUSH_HOT, hot_t * 0.72)

	if _light != null and is_instance_valid(_light):
		var pulse := 1.0 + sin(_time * lerpf(6.0, 28.0, _crush_progress)) * (0.04 + 0.16 * _crush_progress)
		var goal_energy := (_target_light_energy + 2.4 * _crush_progress) * pulse
		_light.light_energy = lerpf(_light.light_energy, goal_energy, minf(1.0, delta * 10.0))
		_light.light_color = _light.light_color.lerp(cur_col, minf(1.0, delta * 10.0))
		_light.omni_range = lerpf(4.2, 5.4, _crush_progress) * maxf(0.6, _radius_scale)

	if _wisps_mat != null:
		_wisps_mat.emission_sphere_radius = maxf(0.18, 0.85 * _radius_scale * lerpf(1.0, 0.40, _crush_progress))
		_wisps_mat.orbit_velocity_min = lerpf(0.6, 2.4, _crush_progress)
		_wisps_mat.orbit_velocity_max = lerpf(1.8, 5.2, _crush_progress)
		_wisps_mat.radial_accel_min = lerpf(0.0, -5.8, _crush_progress)
		_wisps_mat.radial_accel_max = lerpf(0.0, -2.4, _crush_progress)

	if _crush_shell != null and is_instance_valid(_crush_shell):
		var show_shell := _crush_progress > 0.02
		_crush_shell.visible = show_shell
		if show_shell:
			var shudder := 1.0 + sin(_time * 44.0) * (0.045 * _crush_progress)
			var shell_s := lerpf(1.22, 0.54, _crush_progress) * _radius_scale * shudder
			_crush_shell.scale = Vector3.ONE * shell_s
			_crush_shell.rotate_y(delta * lerpf(1.4, 6.2, _crush_progress))
			if _crush_shell_shader_mat != null:
				_crush_shell_shader_mat.set_shader_parameter("crush_progress", _crush_progress)
				_crush_shell_shader_mat.set_shader_parameter("core_color", cur_col)
				_crush_shell_shader_mat.set_shader_parameter("hot_color", COLOR_CRUSH_HOT)
			elif _crush_shell_fallback_mat != null:
				var fa := clampf(lerpf(0.06, 0.44, _crush_progress) * (0.85 + 0.15 * sin(_time * 30.0)), 0.0, 0.52)
				_crush_shell_fallback_mat.albedo_color = Color(cur_col.r, cur_col.g, cur_col.b, fa)

	if _crush_progress > 0.18 and DisplayServer.get_name() != "headless" and is_inside_tree():
		_crush_spark_timer -= delta
		if _crush_spark_timer <= 0.0:
			_crush_spark_timer = lerpf(0.20, 0.065, _crush_progress)
			var spark_col := COLOR_CRUSH_EXPLOSIVE.lerp(COLOR_CRUSH_HOT, _crush_progress * 0.5) if _crush_is_explosive else Color(0.84, 0.90, 1.0).lerp(COLOR_CRUSH_TENSION, _crush_progress * 0.65)
			var vfx := get_node_or_null("/root/VfxManager")
			if vfx != null and vfx.has_method("spawn_spark_burst"):
				vfx.call("spawn_spark_burst", global_position, spark_col, 7, Vector3.UP, 80.0)

	for entry in _shards:
		var raw_mi: Variant = entry.get("node", null)
		if not is_instance_valid(raw_mi) or not (raw_mi is MeshInstance3D):
			continue
		var mi := raw_mi as MeshInstance3D
		entry["angle"] = float(entry["angle"]) + float(entry["angular_speed"]) * eff_orbit * delta
		mi.position = _compute_orbit_pos(entry, _time)
		mi.rotate(entry["tumble_axis"], float(entry["tumble_speed"]) * eff_orbit * delta)


## Adjusts orbital debris velocity and cyan glow energy based on victim motion and spin.
func set_kinetic_intensity(linear_speed: float, spin_speed: float) -> void:
	var combined := clampf((linear_speed * 0.14) + (spin_speed * 0.22), 0.0, 2.2)
	_target_orbit_mult = clampf(1.0 + combined, 1.0, 3.2)
	_target_light_energy = clampf(1.3 + combined * 0.5, 1.3, 2.4)


## Compresses the aura inward and shifts tint from Force-cyan toward incandescent white-amber/crimson tension.
func set_crush_progress(progress: float, is_explosive: bool = false) -> void:
	_target_crush_progress = clampf(progress, 0.0, 1.0)
	_crush_is_explosive = is_explosive
	if _target_crush_progress <= 0.001:
		_crush_spark_timer = 0.0


## Compatibility alias for set_crush_progress().
func set_crush_ratio(ratio: float, is_explosive: bool = false) -> void:
	set_crush_progress(ratio, is_explosive)


## Scales the orbital radius and compression shell to fit smaller props or caught detonators.
func set_target_radius_scale(r_scale: float) -> void:
	_radius_scale = clampf(r_scale, 0.25, 1.6)


func get_shard_count() -> int:
	return _shards.size()


## Releases the aura from its host, stops particle emission, flings shards outward under
## gravity while shrinking them over SCATTER_DURATION seconds, and frees the node.
func scatter_and_free(throw_vel: Vector3 = Vector3.ZERO) -> void:
	if _scattering:
		return
	_scattering = true
	_scatter_elapsed = 0.0

	if is_inside_tree():
		var saved_pos := global_position
		var scene_root: Node = get_tree().current_scene
		if scene_root != null and is_instance_valid(scene_root) and get_parent() != scene_root:
			if get_parent() != null:
				get_parent().remove_child(self)
			scene_root.add_child(self)
			global_position = saved_pos

	if _wisps != null and is_instance_valid(_wisps):
		_wisps.emitting = false
	if _dust != null and is_instance_valid(_dust):
		_dust.emitting = false
	if _crush_shell != null and is_instance_valid(_crush_shell):
		_crush_shell.visible = false

	var burst_mult := 1.0 + _crush_progress * 0.9
	for entry in _shards:
		var raw_mi: Variant = entry.get("node", null)
		if not is_instance_valid(raw_mi) or not (raw_mi is MeshInstance3D):
			continue
		var mi := raw_mi as MeshInstance3D
		var outward := mi.position
		if outward.length_squared() < 0.001:
			outward = Vector3(_rng.randf_range(-1.0, 1.0), 0.2, _rng.randf_range(-1.0, 1.0))
		outward = outward.normalized()
		entry["vel"] = throw_vel * 0.42 + outward * (_rng.randf_range(1.5, 4.2) * burst_mult) + Vector3.UP * _rng.randf_range(0.6, 2.2)
