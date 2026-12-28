class_name Lightsaber
extends Node3D
## Lightsaber: hilt GLB + HDR plasma blade + flickering dynamic light + ribbon slash trail + swept hit detection.
##
## Local space: hilt axis along +Y, emitter toward +Y. Mounted by JediController on the right-hand
## BoneAttachment3D using JediAppearance.get_right_hand_grip_transform().
##
## Damage rules (100 HP Clone Trooper):
## - Light attack (Square):   34 dmg -> 3 hits to kill.
## - Heavy attack (Triangle): 120 dmg -> 1 hit to kill.
## - Force-hold saber stab:   120 dmg -> 1 hit to kill.

signal hit_landed(target: Node, damage: float, lethal: bool)
signal ignition_changed(ignited: bool)
signal saber_returned()
signal clash_lockup_started(pos: Vector3)

const BLADE_SHADER_PATH := "res://assets/shaders/lightsaber_blade.gdshader"
const DARKSABER_SHADER_PATH := "res://assets/shaders/lightsaber_darksaber.gdshader"
const TRAIL_SHADER_PATH := "res://assets/shaders/lightsaber_trail.gdshader"
const SABER_PARTS_DIR := "res://assets/weapons/saber_parts"
const QUILLON_LENGTH := 0.165
const QUILLON_CORE_RADIUS := 0.0062
const QUILLON_AURA_RADIUS := 0.020
const QUILLON_GLOW_RADIUS := 0.044
const BLADE_LENGTH := 1.02
const LIGHT_DAMAGE := 34.0
const HEAVY_DAMAGE := 120.0
const STAB_DAMAGE := 120.0
const LETHAL_HITSTOP := 0.040
const LIGHT_HITSTOP := 0.040
const HEAVY_HITSTOP := 0.040
const CLASH_HITSTOP := 0.040
const HIT_MASK := 2 | 4
const WORLD_MASK := 1
const SCORCH_MASK := 1 | 4
const TRAIL_MAX_SAMPLES := 22
const TRAIL_FADE_TIME := 0.165
const TRAIL_CATMULL_SUBDIV := 5
const DEFAULT_EMITTER_HEIGHT := 0.14
const IGNITE_TIME := 0.2
const RETRACT_TIME := 0.24
const ARC_RAY_COUNT := 5
const CLASH_DISTANCE := 0.14
const CLASH_COOLDOWN := 0.28
const CLASH_LOCKUP_SEC := 0.42
const SCORCH_STEP_DIST := 0.068
const THROW_DAMAGE := 65.0
const THROW_SPIN_RAD_S := 28.0
const THROW_HIT_RADIUS := 1.15
const THROW_DEFAULT_SPEED := 18.5
const THROW_RETURN_SPEED := 22.0
const THROW_DEFAULT_RANGE := 18.0

@export var hilt_scene_path: String = ""
@export var blade_color: Color = Color(0.18, 0.56, 1.0)
@export var blade_length: float = BLADE_LENGTH
@export var core_radius: float = 0.0092
@export var aura_radius: float = 0.0255
@export var glow_radius: float = 0.058
@export var light_range: float = 10.5
@export var light_energy: float = 3.8
@export var hit_radius: float = 0.09
@export var start_ignited: bool = false
## Enables museum-grade Hero Macro LOD showcase polish (ultra-smooth 48-seg blades + clearcoat/anisotropy metallic PBR).
@export var hero_detail_mode: bool = false
## Forgiving frontal arc check during swings (Ghost of Tsushima style), complements the swept blade test
## so strikes connect even when animation blade paths are imprecise. Set range <= 0 to disable.
@export var swing_assist_range: float = 1.9
@export var swing_assist_half_angle_deg: float = 75.0

## The CharacterBase that swings this saber (set by JediController).
var wielder: Node3D
var is_ignited: bool = false
var vr_physical_mode: bool = false

var hilt_root: Node3D
var blade_pivot: Node3D
var blade_core: MeshInstance3D
var blade_aura: MeshInstance3D
var blade_glow: MeshInstance3D
var emitter_flare: MeshInstance3D
var blade_sparks: GPUParticles3D
var blade_light: OmniLight3D
var face_rim_light: OmniLight3D
var trail_instance: MeshInstance3D

var _trail_mesh: ImmediateMesh
var _trail_material: Material
var _core_material: Material
var _aura_material: Material
var _glow_material: Material
var _flare_material: StandardMaterial3D
var _blade_sparks_mat: ParticleProcessMaterial
var _ignition: float = 0.0
var _ignite_tween: Tween
var _emitter_height: float = DEFAULT_EMITTER_HEIGHT
var _loaded_hilt_path: String = "__none__"
var _modular_signature: String = ""
var _using_modular_hilt: bool = false
var _blade_color_id: String = "blue"
var _acoustic_profile: Dictionary = {}
var _blade_style: String = "standard"
var _quillon_pivots: Array[Node3D] = []
var _active_saber_parts: Dictionary = {}
static var _saber_detail_tex_cache: Dictionary = {}
static var _saber_pbr_mat_cache: Dictionary = {}
static var _tapered_blade_mesh_cache: Dictionary = {}
static var _darksaber_blade_mesh_cache: Dictionary = {}
static var _emitter_flare_tex: ImageTexture = null
var _swing_active: bool = false
var _swing_damage: float = LIGHT_DAMAGE
var _swing_kind: String = "light"
var _swing_knockback: float = 3.0
var _hit_this_swing: Dictionary = {}
var _has_prev_sample: bool = false
var _prev_base: Vector3 = Vector3.ZERO
var _prev_tip: Vector3 = Vector3.ZERO
var _vr_hit_cooldowns: Dictionary = {}
var _trail_bases: Array[Vector3] = []
var _trail_tips: Array[Vector3] = []
var _trail_fade: float = 0.0
var _flicker_time: float = 0.0
var _hum_player: AudioStreamPlayer3D
var _hum_overtone_player: AudioStreamPlayer3D
var _unstable_crackle_player: AudioStreamPlayer3D
var _tip_speed: float = 0.0
var _hum_speed_smooth: float = 0.0
var _external_vr_speed: float = -1.0
var _vr_swing_vel: Vector3 = Vector3.ZERO
var _built: bool = false
var _scrape_player: AudioStreamPlayer3D = null
var _scraping_wall: bool = false
var _scrape_contact_t: float = 0.0
var _scrape_haptic_cd: float = 0.0
var _wall_melt_drag_speed: float = 0.0
var _last_wall_hit_pos: Vector3 = Vector3.ZERO
var _has_last_wall_hit: bool = false
var _has_last_scorch: bool = false
var _last_scorch_pos: Vector3 = Vector3.ZERO
var _last_scorch_normal: Vector3 = Vector3.UP
var _burn_sizzle_cd: float = 0.0
var _clash_cooldown: float = 0.0
var _clash_lockup_t: float = 0.0
var _clash_lockup_pos: Vector3 = Vector3.ZERO
var _clash_lockup_other: Lightsaber = null
var _clash_spark_accum: float = 0.0
var _thrown_active: bool = false
var _thrown_returning: bool = false
var _thrown_origin: Vector3 = Vector3.ZERO
var _thrown_dir: Vector3 = Vector3.FORWARD
var _thrown_speed: float = THROW_DEFAULT_SPEED
var _thrown_max_range: float = THROW_DEFAULT_RANGE
var _thrown_traveled: float = 0.0
var _thrown_spin_angle: float = 0.0
var _thrown_elapsed: float = 0.0
var _thrown_saved_local_xf: Transform3D = Transform3D.IDENTITY
var _thrown_hit_ids: Dictionary = {}
var _throw_loop_player: AudioStreamPlayer3D = null
var _emissive_boost_timer: float = 0.0
var _trail_times: Array[float] = []
var _trail_clock: float = 0.0
var _blade_clip_scale: float = 1.0
var _sweep_shape: CapsuleShape3D = null
var _sweep_params: PhysicsShapeQueryParameters3D = null
var _ray_query: PhysicsRayQueryParameters3D = null
var _los_query: PhysicsRayQueryParameters3D = null
var _wall_query: PhysicsRayQueryParameters3D = null
var _base_core_intensity: float = 2.65
var _base_edge_intensity: float = 1.55
var _base_glow_edge: float = 1.28
var _low_stamina_flicker: float = 0.0
var _water_steam_cd: float = 0.0


func _ready() -> void:
	_build()
	add_to_group("lightsabers")
	if start_ignited:
		ignite(true)


func _build() -> void:
	if _built:
		return
	_built = true
	hilt_root = Node3D.new()
	hilt_root.name = "Hilt"
	add_child(hilt_root)
	blade_pivot = Node3D.new()
	blade_pivot.name = "BladePivot"
	add_child(blade_pivot)
	_build_blade()
	_build_light()
	_build_trail()
	_build_hum()
	_build_scrape_audio()
	_build_cached_queries()
	_load_hilt(hilt_scene_path)
	_set_ignition(0.0)


func _build_cached_queries() -> void:
	_sweep_shape = CapsuleShape3D.new()
	_sweep_shape.radius = hit_radius
	_sweep_shape.height = maxf(blade_length, hit_radius * 2.0 + 0.01)
	_sweep_params = PhysicsShapeQueryParameters3D.new()
	_sweep_params.shape = _sweep_shape
	_sweep_params.collision_mask = HIT_MASK
	_sweep_params.collide_with_areas = false
	_ray_query = PhysicsRayQueryParameters3D.new()
	_ray_query.collision_mask = HIT_MASK
	_ray_query.hit_from_inside = true
	_ray_query.collide_with_areas = false
	_los_query = PhysicsRayQueryParameters3D.new()
	_los_query.collision_mask = WORLD_MASK
	_los_query.collide_with_areas = false
	_wall_query = PhysicsRayQueryParameters3D.new()
	_wall_query.collision_mask = SCORCH_MASK
	_wall_query.collide_with_areas = false


func _build_scrape_audio() -> void:
	if DisplayServer.get_name() == "headless":
		return
	if AudioManager.has_method("create_looping_player_3d"):
		_scrape_player = AudioManager.call("create_looping_player_3d", "saber_scrape_loop", self, -10.0, 4.5, 32.0) as AudioStreamPlayer3D


## Builds a film-accurate Episode III tapered ogive lightsaber blade mesh (Y in [0.0..length]):
## slightly thicker plasma choke at the emitter mouth, sleek shaft taper, and pointed parabolic tip.
static func _build_tapered_blade_mesh(radius: float, length: float, radial_segs: int = 32, rings: int = 26) -> ArrayMesh:
	var key := "%.4f|%.4f|%d|%d" % [radius, length, radial_segs, rings]
	if _tapered_blade_mesh_cache.has(key):
		return _tapered_blade_mesh_cache[key] as ArrayMesh
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for ir in rings + 1:
		var v := float(ir) / float(rings)
		var y := v * length
		var r_profile: float
		if v < 0.04:
			# Smooth rounded emitter choke entry
			var k := v / 0.04
			r_profile = radius * lerpf(0.62, 1.15, sqrt(k))
		elif v < 0.87:
			# Subtle film-accurate shaft taper (1.15x at emitter -> 0.84x before tip)
			var k := (v - 0.04) / 0.83
			r_profile = radius * lerpf(1.15, 0.84, k)
		else:
			# Refined pointed parabolic/ogive lightsaber tip (Revenge of the Sith / Jedi: Survivor)
			var k := clampf((v - 0.87) / 0.13, 0.0, 1.0)
			r_profile = radius * 0.84 * pow(maxf(1.0 - k * k, 0.0), 0.72)
		var dr_dy := 0.0
		if v >= 0.87:
			dr_dy = -0.58 * clampf((v - 0.87) / 0.13, 0.0, 1.0)
		for ix in radial_segs + 1:
			var u := float(ix) / float(radial_segs)
			var ang := TAU * u
			var cx := cos(ang)
			var sz := sin(ang)
			var nrm := Vector3(cx, -dr_dy, sz).normalized()
			if ir == rings:
				nrm = Vector3.UP
			st.set_uv(Vector2(u, v))
			st.set_normal(nrm)
			st.add_vertex(Vector3(cx * r_profile, y, sz * r_profile))
	var stride := radial_segs + 1
	for ir in rings:
		for ix in radial_segs:
			var a := ir * stride + ix
			var b := a + 1
			var c := (ir + 1) * stride + ix
			var d := c + 1
			st.add_index(a)
			st.add_index(c)
			st.add_index(b)
			st.add_index(b)
			st.add_index(c)
			st.add_index(d)
	var mesh := st.commit()
	_tapered_blade_mesh_cache[key] = mesh
	return mesh


## Builds the iconic flat angular Mandalorian Darksaber katana / tanto-tip sword blade mesh (Y in [0..length]):
## thin X thickness, wide Z chord with sharp spine (-Z) & swept katana cutting edge (+Z) tapering to a razor tanto tip.
static func _build_darksaber_blade_mesh(thickness: float, width: float, length: float, rings: int = 28) -> ArrayMesh:
	var key := "ds|%.4f|%.4f|%.4f|%d" % [thickness, width, length, rings]
	if _darksaber_blade_mesh_cache.has(key):
		return _darksaber_blade_mesh_cache[key] as ArrayMesh
	const SEGS := 16
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for ir in rings + 1:
		var v := float(ir) / float(rings)
		var y := v * length
		var w_scale: float
		var t_scale: float
		var z_shift: float = 0.0
		if v < 0.03:
			var k := v / 0.03
			w_scale = lerpf(0.76, 1.0, sqrt(k))
			t_scale = lerpf(0.80, 1.0, sqrt(k))
		elif v < 0.78:
			var k := (v - 0.03) / 0.75
			w_scale = lerpf(1.0, 0.84, k)
			t_scale = lerpf(1.0, 0.88, k)
		else:
			# Iconic sharp angled tanto / katana tip sweeping back toward the -Z spine!
			var k := clampf((v - 0.78) / 0.22, 0.0, 1.0)
			w_scale = 0.84 * maxf(1.0 - pow(k, 1.15), 0.0)
			t_scale = 0.88 * maxf(1.0 - pow(k, 1.25), 0.0)
			z_shift = -width * 0.42 * k
		var half_x := thickness * 0.5 * t_scale
		var half_z := width * 0.5 * w_scale
		for ix in SEGS + 1:
			var u := float(ix) / float(SEGS)
			var ang := TAU * u
			# Diamond-lenticular flat katana cross-section: sharp edges at Z=±half_z (u=0, 0.5, 1.0), sleek flat bevels on ±X!
			var cz := cos(ang)
			var sx := sin(ang)
			var pz := signf(cz) * pow(absf(cz), 0.82) * half_z + z_shift
			var px := signf(sx) * pow(absf(sx), 1.35) * half_x
			var nrm := Vector3(sx / maxf(half_x, 0.001), 0.0, cz / maxf(half_z, 0.001)).normalized()
			if ir == rings:
				nrm = Vector3.UP
			st.set_uv(Vector2(u, v))
			st.set_normal(nrm)
			st.add_vertex(Vector3(px, y, pz))
	var stride := SEGS + 1
	for ir in rings:
		for ix in SEGS:
			var a := ir * stride + ix
			var b := a + 1
			var c := (ir + 1) * stride + ix
			var d := c + 1
			st.add_index(a)
			st.add_index(c)
			st.add_index(b)
			st.add_index(b)
			st.add_index(c)
			st.add_index(d)
	var mesh := st.commit()
	_darksaber_blade_mesh_cache[key] = mesh
	return mesh


static func _get_emitter_flare_texture() -> ImageTexture:
	if _emitter_flare_tex != null:
		return _emitter_flare_tex
	const SZ := 64
	var img := Image.create(SZ, SZ, false, Image.FORMAT_RGBA8)
	var ctr := Vector2(SZ * 0.5, SZ * 0.5)
	var max_r := SZ * 0.48
	for y in SZ:
		for x in SZ:
			var d := (Vector2(x + 0.5, y + 0.5) - ctr) / max_r
			var r := d.length()
			# Soft radial plasma bloom + subtle horizontal anamorphic star glint at the emitter mouth
			var core := pow(clampf(1.0 - r * 1.65, 0.0, 1.0), 2.2)
			var halo := pow(clampf(1.0 - r, 0.0, 1.0), 2.8) * 0.72
			var streak := exp(-absf(d.y) * 9.5) * exp(-absf(d.x) * 2.1) * 0.42
			var v := clampf(core + halo + streak, 0.0, 1.0)
			img.set_pixel(x, y, Color(1.0, 1.0, 1.0, v))
	_emitter_flare_tex = ImageTexture.create_from_image(img)
	return _emitter_flare_tex


func _build_blade() -> void:
	var shader: Shader = null
	if ResourceLoader.exists(BLADE_SHADER_PATH):
		shader = load(BLADE_SHADER_PATH) as Shader

	var rad_segs := 48 if hero_detail_mode else 32
	var body_rings := 34 if hero_detail_mode else 26
	var glow_rings := 30 if hero_detail_mode else 22

	# Layer 0: Razor-white incandescent inner core (tapered ogive silhouette)
	blade_core = MeshInstance3D.new()
	blade_core.name = "BladeCore"
	blade_core.mesh = _build_tapered_blade_mesh(core_radius, blade_length, rad_segs, body_rings)
	blade_core.position = Vector3.ZERO
	blade_core.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	blade_pivot.add_child(blade_core)

	# Layer 1: Vivid deeply-saturated mid plasma sheath hugging the white core
	blade_aura = MeshInstance3D.new()
	blade_aura.name = "BladeAura"
	blade_aura.mesh = _build_tapered_blade_mesh(aura_radius, blade_length + 0.014, rad_segs, body_rings)
	blade_aura.position = Vector3(0.0, -0.004, 0.0)
	blade_aura.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	blade_pivot.add_child(blade_aura)

	# Layer 2: Wide feathered exponential-Fresnel optical bloom corona (zero hard edge)
	blade_glow = MeshInstance3D.new()
	blade_glow.name = "BladeGlow"
	blade_glow.mesh = _build_tapered_blade_mesh(glow_radius, blade_length + 0.036, rad_segs, glow_rings)
	blade_glow.position = Vector3(0.0, -0.012, 0.0)
	blade_glow.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	blade_pivot.add_child(blade_glow)

	# Layer 3: Intense emitter-mouth plasma exit flare (anamorphic radial bloom right at choke)
	emitter_flare = MeshInstance3D.new()
	emitter_flare.name = "EmitterFlare"
	var fq := QuadMesh.new()
	fq.size = Vector2(0.145, 0.115)
	emitter_flare.mesh = fq
	emitter_flare.position = Vector3(0.0, 0.018, 0.0)
	emitter_flare.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_flare_material = StandardMaterial3D.new()
	_flare_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_flare_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_flare_material.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_flare_material.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	_flare_material.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	_flare_material.albedo_texture = _get_emitter_flare_texture()
	_flare_material.albedo_color = Color(1.0, 1.0, 1.0, 0.92)
	emitter_flare.material_override = _flare_material
	blade_pivot.add_child(emitter_flare)

	# Unstable cracked-kyber drifting plasma micro-sparks along the blade shaft (active only on unstable blades)
	if DisplayServer.get_name() != "headless":
		blade_sparks = GPUParticles3D.new()
		blade_sparks.name = "BladeSparks"
		blade_sparks.amount = 14
		blade_sparks.lifetime = 0.24
		blade_sparks.local_coords = false
		blade_sparks.emitting = false
		blade_sparks.position = Vector3(0.0, blade_length * 0.45, 0.0)
		blade_sparks.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_blade_sparks_mat = ParticleProcessMaterial.new()
		_blade_sparks_mat.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
		_blade_sparks_mat.emission_box_extents = Vector3(0.016, blade_length * 0.44, 0.016)
		_blade_sparks_mat.direction = Vector3(0.0, 1.0, 0.0)
		_blade_sparks_mat.spread = 110.0
		_blade_sparks_mat.initial_velocity_min = 0.45
		_blade_sparks_mat.initial_velocity_max = 1.65
		_blade_sparks_mat.gravity = Vector3(0.0, -3.5, 0.0)
		_blade_sparks_mat.scale_min = 0.018
		_blade_sparks_mat.scale_max = 0.042
		blade_sparks.process_material = _blade_sparks_mat
		var sq := QuadMesh.new()
		sq.size = Vector2(0.032, 0.032)
		var sm := StandardMaterial3D.new()
		sm.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		sm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		sm.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		sm.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
		sm.vertex_color_use_as_albedo = true
		sm.albedo_texture = _get_emitter_flare_texture()
		sq.material = sm
		blade_sparks.draw_pass_1 = sq
		blade_pivot.add_child(blade_sparks)

	if shader != null:
		var core_mat := ShaderMaterial.new()
		core_mat.shader = shader
		core_mat.set_shader_parameter("layer_mode", 0)
		core_mat.set_shader_parameter("core_intensity", _base_core_intensity)
		core_mat.set_shader_parameter("edge_intensity", _base_edge_intensity)
		core_mat.set_shader_parameter("flicker_amount", 0.045)
		core_mat.render_priority = 2
		_core_material = core_mat

		var aura_mat := ShaderMaterial.new()
		aura_mat.shader = shader
		aura_mat.set_shader_parameter("layer_mode", 1)
		aura_mat.set_shader_parameter("core_intensity", 0.0)
		aura_mat.set_shader_parameter("edge_intensity", _base_edge_intensity)
		aura_mat.set_shader_parameter("flicker_amount", 0.075)
		aura_mat.render_priority = 1
		_aura_material = aura_mat

		var glow_mat := ShaderMaterial.new()
		glow_mat.shader = shader
		glow_mat.set_shader_parameter("layer_mode", 2)
		glow_mat.set_shader_parameter("core_intensity", 0.0)
		glow_mat.set_shader_parameter("edge_intensity", _base_glow_edge)
		glow_mat.set_shader_parameter("flicker_amount", 0.10)
		glow_mat.render_priority = 0
		_glow_material = glow_mat
	else:
		var core_std := StandardMaterial3D.new()
		core_std.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		core_std.albedo_color = Color(1, 1, 1)
		_core_material = core_std
		var aura_std := StandardMaterial3D.new()
		aura_std.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		aura_std.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		aura_std.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		_aura_material = aura_std
		var glow_std := StandardMaterial3D.new()
		glow_std.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		glow_std.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		glow_std.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		_glow_material = glow_std
	blade_core.material_override = _core_material
	blade_aura.material_override = _aura_material
	blade_glow.material_override = _glow_material
	_apply_blade_color()


func _build_light() -> void:
	blade_light = OmniLight3D.new()
	blade_light.name = "BladeLight"
	blade_light.shadow_enabled = false
	blade_light.omni_range = light_range
	blade_light.omni_attenuation = 1.25
	blade_light.light_energy = 0.0
	blade_light.light_specular = 0.85
	blade_light.light_volumetric_fog_energy = 2.8
	blade_light.position = Vector3(0.0, blade_length * 0.5, 0.0)
	blade_pivot.add_child(blade_light)
	# v1.31.0 P4: Near-field face/eye & Clone visor plasma rim-light (shadowless, soft falloff so faces glow cinematically without HDR blowout!)
	face_rim_light = OmniLight3D.new()
	face_rim_light.name = "BladeFaceRimLight"
	face_rim_light.shadow_enabled = false
	face_rim_light.omni_range = 1.75
	face_rim_light.omni_attenuation = 0.85
	face_rim_light.light_energy = 0.0
	face_rim_light.light_specular = 0.90
	face_rim_light.position = Vector3(0.0, 0.42, 0.0)
	blade_pivot.add_child(face_rim_light)


func _build_trail() -> void:
	_trail_mesh = ImmediateMesh.new()
	trail_instance = MeshInstance3D.new()
	trail_instance.name = "SlashTrail"
	trail_instance.mesh = _trail_mesh
	trail_instance.top_level = true
	trail_instance.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if ResourceLoader.exists(TRAIL_SHADER_PATH):
		var tsm := ShaderMaterial.new()
		tsm.shader = load(TRAIL_SHADER_PATH) as Shader
		tsm.set_shader_parameter("blade_color", blade_color)
		tsm.set_shader_parameter("intensity", 4.2)
		tsm.set_shader_parameter("unstable_amount", 0.0)
		tsm.render_priority = 1
		_trail_material = tsm
	else:
		var tstd := StandardMaterial3D.new()
		tstd.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		tstd.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		tstd.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		tstd.cull_mode = BaseMaterial3D.CULL_DISABLED
		tstd.vertex_color_use_as_albedo = true
		tstd.no_depth_test = false
		_trail_material = tstd
	trail_instance.material_override = _trail_material
	add_child(trail_instance)
	_apply_blade_color()


func _make_looped_wav(sfx_name: String) -> AudioStreamWAV:
	var src := AudioManager.get_stream(sfx_name)
	var wav := src as AudioStreamWAV
	if wav == null:
		return null
	var looped := wav.duplicate() as AudioStreamWAV
	var bytes_per_sample := 2 if looped.format == AudioStreamWAV.FORMAT_16_BITS else 1
	var channels := 2 if looped.stereo else 1
	var frames := looped.data.size() / maxi(1, bytes_per_sample * channels)
	if frames <= 0:
		return null
	looped.loop_mode = AudioStreamWAV.LOOP_FORWARD
	looped.loop_begin = 0
	looped.loop_end = frames
	return looped


func _build_hum() -> void:
	if DisplayServer.get_name() == "headless":
		return
	var looped := _make_looped_wav("saber_hum")
	if looped == null:
		return
	_hum_player = AudioStreamPlayer3D.new()
	_hum_player.name = "Hum"
	_hum_player.stream = looped
	_hum_player.volume_db = -14.0
	_hum_player.unit_size = 4.2
	_hum_player.max_distance = 28.0
	_hum_player.bus = "SFX_Direct"
	_hum_player.area_mask = 0
	_hum_player.position = Vector3(0.0, 0.5, 0.0)
	add_child(_hum_player)

	# Secondary harmonic crystal overtone player (gives each Kyber crystal distinct spectral character!)
	_hum_overtone_player = AudioStreamPlayer3D.new()
	_hum_overtone_player.name = "HumCrystalOvertone"
	_hum_overtone_player.volume_db = -24.0
	_hum_overtone_player.unit_size = 3.8
	_hum_overtone_player.max_distance = 22.0
	_hum_overtone_player.bus = "SFX_Direct"
	_hum_overtone_player.area_mask = 0
	_hum_overtone_player.position = Vector3(0.0, 0.5, 0.0)
	add_child(_hum_overtone_player)

	# Kylo Ren cracked-kyber unstable crackling loop (active when blade_style == "unstable")
	var unst_wav := _make_looped_wav("saber_hum_unstable")
	if unst_wav != null:
		_unstable_crackle_player = AudioStreamPlayer3D.new()
		_unstable_crackle_player.name = "HumUnstableCrackle"
		_unstable_crackle_player.stream = unst_wav
		_unstable_crackle_player.volume_db = -12.5
		_unstable_crackle_player.unit_size = 4.2
		_unstable_crackle_player.max_distance = 26.0
		_unstable_crackle_player.bus = "SFX_Direct"
		_unstable_crackle_player.area_mask = 0
		_unstable_crackle_player.position = Vector3(0.0, 0.5, 0.0)
		add_child(_unstable_crackle_player)

	_apply_crystal_acoustics()


# ==============================================================================
# CONFIGURATION
# ==============================================================================

func configure(new_hilt_path: String, color: Color) -> void:
	_build()
	set_hilt(new_hilt_path)
	set_blade_color(color)


func set_blade_color(color: Color) -> void:
	blade_color = color
	_blade_color_id = _infer_blade_color_id(color)
	_acoustic_profile = GameConfig.get_kyber_acoustic_profile(_blade_color_id)
	_apply_blade_color()
	_apply_crystal_acoustics()


func set_blade_color_id(color_id: String) -> void:
	_blade_color_id = color_id.strip_edges().to_lower()
	blade_color = GameConfig.get_blade_color(_blade_color_id)
	_acoustic_profile = GameConfig.get_kyber_acoustic_profile(_blade_color_id)
	_apply_blade_color()
	_apply_crystal_acoustics()


func _infer_blade_color_id(color: Color) -> String:
	var best_id := "blue"
	var best_d := INF
	for entry in GameConfig.BLADE_COLOR_WEIGHTS:
		var ec: Color = entry["color"]
		var d := Vector3(color.r - ec.r, color.g - ec.g, color.b - ec.b).length_squared()
		if d < best_d:
			best_d = d
			best_id = str(entry["id"])
	return best_id


func get_blade_color_id() -> String:
	return _blade_color_id


func get_crystal_acoustic_profile() -> Dictionary:
	if _acoustic_profile.is_empty():
		_acoustic_profile = GameConfig.get_kyber_acoustic_profile(_blade_color_id)
	return _acoustic_profile.duplicate()


func get_swing_pitch() -> float:
	var base_p := float(_acoustic_profile.get("swing_pitch", 1.0))
	if _blade_style == "darksaber":
		base_p *= 0.84
	elif _blade_style == "unstable":
		base_p *= 0.94
	elif _blade_style == "high_republic":
		base_p *= 1.04
	return base_p


func _apply_crystal_acoustics() -> void:
	if _acoustic_profile.is_empty():
		_acoustic_profile = GameConfig.get_kyber_acoustic_profile(_blade_color_id)
	if _hum_overtone_player != null and is_instance_valid(_hum_overtone_player):
		var ov_name := str(_acoustic_profile.get("overtone_sfx", "saber_hum_bright"))
		var ov_wav := _make_looped_wav(ov_name)
		if ov_wav != null:
			var was_playing := _hum_overtone_player.playing
			_hum_overtone_player.stream = ov_wav
			_hum_overtone_player.volume_db = float(_acoustic_profile.get("overtone_db", -22.0))
			_hum_overtone_player.pitch_scale = float(_acoustic_profile.get("overtone_pitch", 1.0))
			if (was_playing or is_ignited) and _hum_overtone_player.is_inside_tree():
				_hum_overtone_player.play()
	if _unstable_crackle_player != null and is_instance_valid(_unstable_crackle_player):
		var want_crackle := is_ignited and (_blade_style == "unstable" or _blade_style == "darksaber")
		if want_crackle and _unstable_crackle_player.is_inside_tree() and not _unstable_crackle_player.playing:
			_unstable_crackle_player.pitch_scale = float(_acoustic_profile.get("hum_pitch", 1.0)) * (0.85 if _blade_style == "darksaber" else 1.0)
			_unstable_crackle_player.play()
		elif not want_crackle and _unstable_crackle_player.playing:
			_unstable_crackle_player.stop()


## Applies full Jedi profile (modular Fallen Order 4-part saber + materials + wear + blade style + crossguard quillons,
## falling back cleanly to legacy single-GLB hilt if modular part GLBs are absent).
func apply_profile(profile: Dictionary) -> void:
	_build()
	var san: Dictionary = GameConfig.sanitize_jedi_profile(profile)
	set_blade_color_id(str(san.get("blade_color", "blue")))
	set_blade_style(str(san.get("blade_style", "standard")))
	if _has_modular_parts_on_disk(san):
		set_modular_saber(san)
	else:
		_using_modular_hilt = false
		_modular_signature = ""
		_clear_quillons()
		set_hilt(str(san.get("hilt", "guardian")))


## Toggles Hero Macro LOD / Showcase quality and cleanly rebuilds blade geometry + metallic PBR materials.
func set_hero_detail_mode(enabled: bool) -> void:
	hero_detail_mode = enabled
	_modular_signature = ""
	if not _built:
		return
	set_blade_style(_blade_style)
	if _using_modular_hilt and hilt_root != null and is_instance_valid(hilt_root) and not _active_saber_parts.is_empty():
		var pmat_e: Dictionary = GameConfig.find_entry(GameConfig.SABER_METAL_CATALOG, str(_active_saber_parts.get("primary_mat", "alloy_chrome")))
		var smat_e: Dictionary = GameConfig.find_entry(GameConfig.SABER_METAL_CATALOG, str(_active_saber_parts.get("secondary_mat", "bronzed_copper")))
		var gmat_e: Dictionary = GameConfig.find_entry(GameConfig.SABER_GRIP_CATALOG, str(_active_saber_parts.get("grip_mat", "matte_rubber")))
		var wear_e: Dictionary = GameConfig.find_entry(GameConfig.SABER_WEAR_CATALOG, str(_active_saber_parts.get("wear", "well_kept")))
		var mat_primary := _build_saber_pbr_material(pmat_e, wear_e)
		var mat_secondary := _build_saber_pbr_material(smat_e, wear_e)
		var mat_grip := _build_saber_pbr_material(gmat_e, wear_e)
		var accent_e := smat_e.duplicate()
		accent_e["color"] = (smat_e["color"] as Color).lerp(Color(0.95, 0.78, 0.34), 0.35)
		var mat_accent := _build_saber_pbr_material(accent_e, wear_e)
		_apply_modular_saber_materials(hilt_root, mat_primary, mat_secondary, mat_grip, mat_accent)


func set_blade_style(style_id: String) -> void:
	_blade_style = style_id if style_id in ["standard", "unstable", "high_republic", "darksaber"] else "standard"
	var is_ds := _blade_style == "darksaber"
	var unstable_amt := 1.0 if (_blade_style == "unstable" or is_ds) else 0.0
	var hr_boost := 1.0 if _blade_style == "high_republic" else 0.0
	var target_shader_path := DARKSABER_SHADER_PATH if is_ds else BLADE_SHADER_PATH
	var target_shader: Shader = load(target_shader_path) as Shader if ResourceLoader.exists(target_shader_path) else null

	var rad_segs := 48 if hero_detail_mode else 32
	var body_rings := 34 if hero_detail_mode else 26
	var glow_rings := 30 if hero_detail_mode else 22
	var ds_rings := 36 if hero_detail_mode else 28
	var ds_glow_rings := 32 if hero_detail_mode else 24

	# Swap blade geometry seamlessly between Episode III tapered cylindrical plasma & Mandalorian flat katana blade!
	if blade_core != null and is_instance_valid(blade_core):
		blade_core.mesh = _build_darksaber_blade_mesh(0.0062, 0.036, blade_length + 0.02, ds_rings) if is_ds else _build_tapered_blade_mesh(core_radius, blade_length, rad_segs, body_rings)
	if blade_aura != null and is_instance_valid(blade_aura):
		blade_aura.mesh = _build_darksaber_blade_mesh(0.0155, 0.050, blade_length + 0.035, ds_rings) if is_ds else _build_tapered_blade_mesh(aura_radius, blade_length + 0.014, rad_segs, body_rings)
	if blade_glow != null and is_instance_valid(blade_glow):
		blade_glow.mesh = _build_darksaber_blade_mesh(0.0360, 0.078, blade_length + 0.055, ds_glow_rings) if is_ds else _build_tapered_blade_mesh(glow_radius, blade_length + 0.036, rad_segs, glow_rings)

	var core_sm := _core_material as ShaderMaterial
	if core_sm != null:
		if target_shader != null and core_sm.shader != target_shader:
			core_sm.shader = target_shader
		core_sm.render_priority = 4 if is_ds else 2
		core_sm.set_shader_parameter("core_intensity", 3.85 if is_ds else _base_core_intensity)
		core_sm.set_shader_parameter("edge_intensity", 2.65 if is_ds else _base_edge_intensity)
		core_sm.set_shader_parameter("unstable_amount", unstable_amt)
		core_sm.set_shader_parameter("high_rep_boost", hr_boost)
		core_sm.set_shader_parameter("flicker_amount", 0.14 if (_blade_style == "unstable" or is_ds) else 0.045)
	var aura_sm := _aura_material as ShaderMaterial
	if aura_sm != null:
		if target_shader != null and aura_sm.shader != target_shader:
			aura_sm.shader = target_shader
		aura_sm.render_priority = 1
		aura_sm.set_shader_parameter("edge_intensity", 2.55 if is_ds else _base_edge_intensity)
		aura_sm.set_shader_parameter("unstable_amount", unstable_amt)
		aura_sm.set_shader_parameter("high_rep_boost", hr_boost)
		aura_sm.set_shader_parameter("flicker_amount", 0.17 if (_blade_style == "unstable" or is_ds) else 0.075)
	var glow_sm := _glow_material as ShaderMaterial
	if glow_sm != null:
		if target_shader != null and glow_sm.shader != target_shader:
			glow_sm.shader = target_shader
		glow_sm.render_priority = 0
		glow_sm.set_shader_parameter("edge_intensity", 1.75 if is_ds else _base_glow_edge)
		glow_sm.set_shader_parameter("unstable_amount", unstable_amt)
		glow_sm.set_shader_parameter("high_rep_boost", hr_boost)
		glow_sm.set_shader_parameter("flicker_amount", 0.21 if (_blade_style == "unstable" or is_ds) else 0.10)
	var trail_sm := _trail_material as ShaderMaterial
	if trail_sm != null:
		trail_sm.set_shader_parameter("unstable_amount", unstable_amt)
	if blade_sparks != null and is_instance_valid(blade_sparks):
		blade_sparks.emitting = is_ignited and (_blade_style == "unstable" or is_ds)
	_apply_blade_color()
	_apply_crystal_acoustics()


func _has_modular_parts_on_disk(san: Dictionary) -> bool:
	var em_path := str(GameConfig.find_entry(GameConfig.SABER_EMITTER_CATALOG, str(san.get("saber_emitter", "anakin_graflex"))).get("path", ""))
	var sw_path := str(GameConfig.find_entry(GameConfig.SABER_SWITCH_CATALOG, str(san.get("saber_switch", "graflex_clamp"))).get("path", ""))
	var sl_path := str(GameConfig.find_entry(GameConfig.SABER_SLEEVE_CATALOG, str(san.get("saber_sleeve", "t_track_grips"))).get("path", ""))
	var pm_path := str(GameConfig.find_entry(GameConfig.SABER_POMMEL_CATALOG, str(san.get("saber_pommel", "graflex_dring"))).get("path", ""))
	return (
		not em_path.is_empty() and ResourceLoader.exists(em_path)
		and not sw_path.is_empty() and ResourceLoader.exists(sw_path)
		and not sl_path.is_empty() and ResourceLoader.exists(sl_path)
		and not pm_path.is_empty() and ResourceLoader.exists(pm_path)
	)


func set_modular_saber(profile: Dictionary) -> void:
	_build()
	var san: Dictionary = GameConfig.sanitize_jedi_profile(profile)
	var em_id := str(san["saber_emitter"])
	var sw_id := str(san["saber_switch"])
	var sl_id := str(san["saber_sleeve"])
	var pm_id := str(san["saber_pommel"])
	var pmat_id := str(san["saber_primary_mat"])
	var smat_id := str(san["saber_secondary_mat"])
	var gmat_id := str(san["saber_grip_mat"])
	var wear_id := str(san["saber_wear"])
	var sig := "%s|%s|%s|%s|%s|%s|%s|%s" % [em_id, sw_id, sl_id, pm_id, pmat_id, smat_id, gmat_id, wear_id]
	if _using_modular_hilt and sig == _modular_signature:
		return

	_using_modular_hilt = true
	_modular_signature = sig
	_loaded_hilt_path = "__modular__"
	_clear_quillons()
	for child in hilt_root.get_children():
		hilt_root.remove_child(child)
		child.queue_free()
	hilt_root.transform = Transform3D.IDENTITY
	_active_saber_parts = {
		"emitter": em_id, "switch": sw_id, "sleeve": sl_id, "pommel": pm_id,
		"primary_mat": pmat_id, "secondary_mat": smat_id, "grip_mat": gmat_id, "wear": wear_id,
	}

	var part_specs := [
		{"slot": "Pommel",  "entry": GameConfig.find_entry(GameConfig.SABER_POMMEL_CATALOG, pm_id)},
		{"slot": "Sleeve",  "entry": GameConfig.find_entry(GameConfig.SABER_SLEEVE_CATALOG, sl_id)},
		{"slot": "Switch",  "entry": GameConfig.find_entry(GameConfig.SABER_SWITCH_CATALOG, sw_id)},
		{"slot": "Emitter", "entry": GameConfig.find_entry(GameConfig.SABER_EMITTER_CATALOG, em_id)},
	]
	var emitter_inst: Node3D = null
	for spec in part_specs:
		var path := str((spec["entry"] as Dictionary).get("path", ""))
		if path.is_empty() or not ResourceLoader.exists(path):
			continue
		var scene := load(path) as PackedScene
		if scene == null:
			continue
		var inst := scene.instantiate() as Node3D
		if inst == null:
			continue
		inst.name = "Modular_%s" % str(spec["slot"])
		hilt_root.add_child(inst)
		if str(spec["slot"]) == "Emitter":
			emitter_inst = inst

	# Apply Fallen Order PBR materials + wear dynamically onto semantic slots
	var pmat_e: Dictionary = GameConfig.find_entry(GameConfig.SABER_METAL_CATALOG, pmat_id)
	var smat_e: Dictionary = GameConfig.find_entry(GameConfig.SABER_METAL_CATALOG, smat_id)
	var gmat_e: Dictionary = GameConfig.find_entry(GameConfig.SABER_GRIP_CATALOG, gmat_id)
	var wear_e: Dictionary = GameConfig.find_entry(GameConfig.SABER_WEAR_CATALOG, wear_id)
	var mat_primary := _build_saber_pbr_material(pmat_e, wear_e)
	var mat_secondary := _build_saber_pbr_material(smat_e, wear_e)
	var mat_grip := _build_saber_pbr_material(gmat_e, wear_e)
	var accent_e := smat_e.duplicate()
	accent_e["color"] = (smat_e["color"] as Color).lerp(Color(0.95, 0.78, 0.34), 0.35)
	var mat_accent := _build_saber_pbr_material(accent_e, wear_e)
	_apply_modular_saber_materials(hilt_root, mat_primary, mat_secondary, mat_grip, mat_accent)

	# Align BladePivot onto Emitter's BladeOrigin (or Emitter fallback) and spawn Kylo Crossguard Quillons!
	_emitter_height = DEFAULT_EMITTER_HEIGHT
	if emitter_inst != null:
		var origin_node := emitter_inst.find_child("BladeOrigin", true, false) as Node3D
		if origin_node == null:
			origin_node = emitter_inst.find_child("Emitter", true, false) as Node3D
		if origin_node != null:
			var local_pos := _relative_transform(hilt_root, origin_node).origin
			_emitter_height = local_pos.y
			if blade_pivot != null:
				blade_pivot.position = local_pos
		else:
			_place_blade_pivot()
		for qname in ["QuillonLeft", "QuillonRight"]:
			var qnode := emitter_inst.find_child(qname, true, false) as Node3D
			if qnode != null:
				_spawn_quillon_blade(qname, _relative_transform(hilt_root, qnode))
	else:
		_place_blade_pivot()

	_set_ignition(_ignition)


func _load_saber_detail_tex(filename: String) -> Texture2D:
	if _saber_detail_tex_cache.has(filename):
		return _saber_detail_tex_cache[filename] as Texture2D
	var path := "%s/%s" % [SABER_PARTS_DIR, filename]
	var tex: Texture2D = null
	if ResourceLoader.exists(path):
		tex = load(path) as Texture2D
	_saber_detail_tex_cache[filename] = tex
	return tex


func _build_saber_pbr_material(mat_entry: Dictionary, wear_entry: Dictionary) -> StandardMaterial3D:
	var cache_key := "%s|%s|%s|%d" % [
		str(mat_entry.get("id", "")),
		str(wear_entry.get("id", "")),
		(mat_entry.get("color", Color.WHITE) as Color).to_html(),
		1 if hero_detail_mode else 0
	]
	if _saber_pbr_mat_cache.has(cache_key):
		return _saber_pbr_mat_cache[cache_key] as StandardMaterial3D
	var m := StandardMaterial3D.new()
	var base_col: Color = mat_entry.get("color", Color(0.75, 0.77, 0.80))
	var dark_mul := float(wear_entry.get("dark_mul", 1.0))
	var rough_add := float(wear_entry.get("rough_add", 0.0))
	var metal_mul := float(wear_entry.get("metal_mul", 1.0))
	var norm_depth := float(wear_entry.get("normal_depth", 0.65))
	m.albedo_color = Color(
		clampf(base_col.r * dark_mul, 0.02, 1.0),
		clampf(base_col.g * dark_mul, 0.02, 1.0),
		clampf(base_col.b * dark_mul, 0.02, 1.0),
		1.0
	)
	m.metallic = clampf(float(mat_entry.get("metallic", 0.90)) * metal_mul, 0.0, 1.0)
	if hero_detail_mode:
		m.metallic_specular = 0.88 if m.metallic >= 0.40 else 0.34
		if m.metallic >= 0.40:
			m.clearcoat_enabled = true
			m.clearcoat = 0.42
			m.clearcoat_roughness = 0.14
	else:
		m.metallic_specular = 0.72 if m.metallic >= 0.40 else 0.26
	m.roughness = clampf(float(mat_entry.get("roughness", 0.24)) + rough_add, 0.06, 0.95)
	var detail_kind := str(mat_entry.get("detail", "brushed"))
	var nrm_file := ""
	var rgh_file := ""
	var rgh_mean := 1.0
	match detail_kind:
		"brushed":
			nrm_file = "tex_metal_brushed_normal.png"
			rgh_file = "tex_metal_brushed_roughness.png"
			rgh_mean = 0.288
		"leather":
			nrm_file = "tex_leather_stitched_normal.png"
			rgh_file = "tex_leather_stitched_roughness.png"
			rgh_mean = 0.528
		"cloth":
			nrm_file = "tex_cloth_woven_normal.png"
			rgh_file = "tex_cloth_woven_roughness.png"
			rgh_mean = 0.873
		"wood":
			nrm_file = "tex_wood_brylark_normal.png"
			rgh_file = "tex_wood_brylark_roughness.png"
			rgh_mean = 0.444
	if hero_detail_mode and detail_kind == "brushed":
		m.anisotropy_enabled = true
		m.anisotropy = 0.48
	if not nrm_file.is_empty():
		var ntex := _load_saber_detail_tex(nrm_file)
		if ntex != null:
			m.normal_enabled = true
			m.normal_texture = ntex
			# Keep machined brushed metal grain silky and refined instead of noisy cast-iron bump
			if hero_detail_mode:
				m.normal_scale = norm_depth * (0.22 if detail_kind == "brushed" else 0.85)
				m.uv1_scale = Vector3(3.0, 3.0, 3.0)
			else:
				m.normal_scale = norm_depth * (0.28 if detail_kind == "brushed" else 0.85)
				m.uv1_scale = Vector3(2.0, 2.0, 2.0) if detail_kind == "brushed" else Vector3(3.0, 3.0, 3.0)
	# Godot multiplies roughness * roughness_texture.r; compensate by map mean when target roughness fits <= rgh_mean.
	if not rgh_file.is_empty() and m.roughness <= rgh_mean * 1.02:
		var rtex := _load_saber_detail_tex(rgh_file)
		if rtex != null:
			m.roughness_texture = rtex
			m.roughness_texture_channel = BaseMaterial3D.TEXTURE_CHANNEL_RED
			m.roughness = clampf(m.roughness / maxf(rgh_mean, 0.05), 0.12, 1.0)
	_saber_pbr_mat_cache[cache_key] = m
	return m


func _apply_modular_saber_materials(node: Node, mat_primary: Material, mat_secondary: Material, mat_grip: Material, mat_accent: Material) -> void:
	if node is MeshInstance3D:
		var mi := node as MeshInstance3D
		# Disable cascaded shadow casting on 2.5cm hilt greebles (~60k tris saved/frame across 4 Jedi!).
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		if mi.mesh != null:
			for s in mi.mesh.get_surface_count():
				var src_mat := mi.mesh.surface_get_material(s)
				var rname := src_mat.resource_name.to_lower() if src_mat != null else ""
				var sname := (mi.mesh as ArrayMesh).surface_get_name(s).to_lower() if mi.mesh is ArrayMesh else ""
				var mname := "%s %s" % [rname, sname]
				# Keep red braided Kylo power cable & glowing emitter/switch LEDs intact!
				if mname.contains("wire") or mname.contains("emissive") or mname.contains("led") or mname.contains("glow") or mname.contains("crystal"):
					continue
				if mname.contains("grip") or mname.contains("cloth") or mname.contains("leather") or mname.contains("rubber"):
					mi.set_surface_override_material(s, mat_grip)
				elif mname.contains("secondary"):
					mi.set_surface_override_material(s, mat_secondary)
				elif mname.contains("accent") or mname.contains("gold") or mname.contains("brass") or mname.contains("copper"):
					mi.set_surface_override_material(s, mat_accent)
				else:
					mi.set_surface_override_material(s, mat_primary)
	for child in node.get_children():
		_apply_modular_saber_materials(child, mat_primary, mat_secondary, mat_grip, mat_accent)


func _clear_quillons() -> void:
	for q in _quillon_pivots:
		if is_instance_valid(q):
			if q.get_parent() != null:
				q.get_parent().remove_child(q)
			q.queue_free()
	_quillon_pivots.clear()


func _spawn_quillon_blade(qname: String, local_xf: Transform3D) -> void:
	var qp := Node3D.new()
	qp.name = "QuillonBlade_%s" % qname
	qp.transform = local_xf
	add_child(qp)

	var q_segs := 32 if hero_detail_mode else 24
	var q_rings := 18 if hero_detail_mode else 14
	var q_glow_rings := 16 if hero_detail_mode else 12

	var q_core := MeshInstance3D.new()
	q_core.name = "QuillonCore"
	q_core.mesh = _build_tapered_blade_mesh(QUILLON_CORE_RADIUS, QUILLON_LENGTH, q_segs, q_rings)
	q_core.position = Vector3.ZERO
	q_core.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	q_core.material_override = _core_material
	qp.add_child(q_core)

	var q_aura := MeshInstance3D.new()
	q_aura.name = "QuillonAura"
	q_aura.mesh = _build_tapered_blade_mesh(QUILLON_AURA_RADIUS, QUILLON_LENGTH + 0.008, q_segs, q_rings)
	q_aura.position = Vector3(0.0, -0.002, 0.0)
	q_aura.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	q_aura.material_override = _aura_material
	qp.add_child(q_aura)

	var q_glow := MeshInstance3D.new()
	q_glow.name = "QuillonGlow"
	q_glow.mesh = _build_tapered_blade_mesh(QUILLON_GLOW_RADIUS, QUILLON_LENGTH + 0.018, q_segs, q_glow_rings)
	q_glow.position = Vector3(0.0, -0.006, 0.0)
	q_glow.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	q_glow.material_override = _glow_material
	qp.add_child(q_glow)

	_quillon_pivots.append(qp)


func _get_vr_dom_hand() -> String:
	var wc := wielder as CharacterBase
	if wc != null:
		var rig: Variant = wc.get("vr_rig")
		if rig != null and is_instance_valid(rig) and rig.has_method("get_dominant_hand_name"):
			return str(rig.call("get_dominant_hand_name"))
	return "left" if GameConfig.vr_dominant_hand == "left" else "right"


func _get_vr_off_hand() -> String:
	return "right" if _get_vr_dom_hand() == "left" else "left"


func _is_vr_two_handing() -> bool:
	var wc := wielder as CharacterBase
	if wc != null:
		var rig: Variant = wc.get("vr_rig")
		if rig != null and is_instance_valid(rig) and rig.has_method("is_two_handing"):
			return bool(rig.call("is_two_handing"))
	return false


func get_saber_summary() -> Dictionary:
	return {
		"modular": _using_modular_hilt,
		"parts": _active_saber_parts.duplicate(),
		"quillon_count": _quillon_pivots.size(),
		"has_crossguard": _quillon_pivots.size() > 0,
		"blade_style": _blade_style,
		"blade_color_id": _blade_color_id,
		"blade_layers": 3,
		"emitter_height": _emitter_height,
		"hero_detail_mode": hero_detail_mode,
	}


## Accepts a hilt GLB path (res://...) or a GameConfig.HILT_CATALOG id ("guardian", "sentinel", ...).
func set_hilt(path_or_id: String) -> void:
	_using_modular_hilt = false
	_modular_signature = ""
	_clear_quillons()
	var path := path_or_id
	if path != "" and not path.begins_with("res://"):
		var entry: Dictionary = GameConfig.find_entry(GameConfig.HILT_CATALOG, path)
		path = str(entry.get("path", ""))
	hilt_scene_path = path
	if _built:
		_load_hilt(path)


func _apply_blade_color() -> void:
	var core_sm := _core_material as ShaderMaterial
	if core_sm != null:
		core_sm.set_shader_parameter("blade_color", blade_color)
	var aura_sm := _aura_material as ShaderMaterial
	if aura_sm != null:
		aura_sm.set_shader_parameter("blade_color", blade_color)
	var aura_std := _aura_material as StandardMaterial3D
	if aura_std != null:
		aura_std.albedo_color = Color(blade_color.r * 3.2, blade_color.g * 3.2, blade_color.b * 3.2, 0.72)
	var glow_sm := _glow_material as ShaderMaterial
	if glow_sm != null:
		glow_sm.set_shader_parameter("blade_color", blade_color)
	var glow_std := _glow_material as StandardMaterial3D
	if glow_std != null:
		glow_std.albedo_color = Color(blade_color.r * 2.4, blade_color.g * 2.4, blade_color.b * 2.4, 0.42)
	if _flare_material != null:
		var fc := blade_color.lerp(Color(1.0, 1.0, 1.0), 0.16)
		_flare_material.albedo_color = Color(fc.r * 1.65, fc.g * 1.65, fc.b * 1.65, 0.86)
	if _blade_sparks_mat != null:
		_blade_sparks_mat.color = blade_color.lerp(Color(1.0, 0.94, 0.84), 0.38)
	if blade_light != null:
		blade_light.light_color = blade_color.lerp(Color(1, 1, 1), 0.14)
	var trail_sm := _trail_material as ShaderMaterial
	if trail_sm != null:
		trail_sm.set_shader_parameter("blade_color", blade_color)
	var trail_std := _trail_material as StandardMaterial3D
	if trail_std != null:
		trail_std.albedo_color = Color(blade_color.r * 2.6 + 0.4, blade_color.g * 2.6 + 0.4, blade_color.b * 2.6 + 0.4, 1.0)


func _load_hilt(path: String) -> void:
	if path == _loaded_hilt_path:
		return
	_loaded_hilt_path = path
	for child in hilt_root.get_children():
		hilt_root.remove_child(child)
		child.queue_free()
	hilt_root.transform = Transform3D.IDENTITY
	_emitter_height = DEFAULT_EMITTER_HEIGHT
	if path.is_empty() or not ResourceLoader.exists(path):
		_place_blade_pivot()
		return
	var scene := load(path) as PackedScene
	if scene == null:
		_place_blade_pivot()
		return
	var inst := scene.instantiate() as Node3D
	if inst == null:
		_place_blade_pivot()
		return
	inst.name = "HiltModel"
	hilt_root.add_child(inst)
	# Asset convention (weapons_manifest.json): grip-center origin, emitter along +Y, exported "Emitter" node.
	var emitter := inst.find_child("Emitter", true, false) as Node3D
	if emitter != null:
		var emitter_local := _relative_transform(hilt_root, emitter).origin
		_emitter_height = emitter_local.y
		if blade_pivot != null:
			blade_pivot.position = emitter_local
		return
	var aabb := _estimate_aabb(inst, Transform3D.IDENTITY)
	if aabb.size.length() > 0.001:
		# Align the hilt's longest axis with +Y, then center it on the grip point.
		var align := Basis.IDENTITY
		var size := aabb.size
		if size.x > size.y and size.x >= size.z:
			align = Basis(Vector3.BACK, PI * 0.5)
		elif size.z > size.y and size.z > size.x:
			align = Basis(Vector3.RIGHT, -PI * 0.5)
		var aligned := Transform3D(align, Vector3.ZERO) * aabb
		var center := aligned.get_center()
		hilt_root.transform = Transform3D(align, -center)
		_emitter_height = aligned.size.y * 0.5
	_place_blade_pivot()


func _place_blade_pivot() -> void:
	if blade_pivot != null:
		blade_pivot.position = Vector3(0.0, _emitter_height, 0.0)


func get_emitter_height() -> float:
	return _emitter_height


# ==============================================================================
# IGNITION
# ==============================================================================

func ignite(instant: bool = false) -> void:
	_build()
	if is_ignited and _ignition >= 0.999:
		return
	is_ignited = true
	_run_ignition_tween(1.0, IGNITE_TIME, instant)
	var ign_pitch := float(_acoustic_profile.get("ignite_pitch", 1.0))
	if _blade_style == "unstable":
		ign_pitch *= 0.93
	elif _blade_style == "darksaber":
		ign_pitch *= 0.84
	if not instant:
		AudioManager.play_3d("saber_ignite", _safe_global_position(), -4.0, 0.03, ign_pitch)
		# v1.31.0 P4: Crisp emitter plasma ignition spark burst!
		if is_inside_tree():
			var em_pos := get_blade_base()
			var em_dir := blade_pivot.global_basis.y.normalized() if (blade_pivot != null and blade_pivot.is_inside_tree()) else Vector3.UP
			VfxManager.spawn_spark_burst(em_pos, blade_color.lerp(Color(1.0, 0.96, 0.88), 0.55), 10, em_dir, 48.0)
	if _hum_player != null and _hum_player.is_inside_tree() and not _hum_player.playing:
		_hum_player.pitch_scale = float(_acoustic_profile.get("hum_pitch", 1.0))
		_hum_player.play()
	if _hum_overtone_player != null and _hum_overtone_player.is_inside_tree() and _hum_overtone_player.stream != null and not _hum_overtone_player.playing:
		_hum_overtone_player.play()
	var is_crackling := (_blade_style == "unstable" or _blade_style == "darksaber")
	if _unstable_crackle_player != null and _unstable_crackle_player.is_inside_tree() and is_crackling and not _unstable_crackle_player.playing:
		_unstable_crackle_player.pitch_scale = float(_acoustic_profile.get("hum_pitch", 1.0)) * (0.86 if _blade_style == "darksaber" else 1.0)
		_unstable_crackle_player.play()
	if blade_sparks != null and is_instance_valid(blade_sparks):
		blade_sparks.emitting = is_crackling
	ignition_changed.emit(true)


func retract(instant: bool = false) -> void:
	if not is_ignited and _ignition <= 0.001:
		return
	is_ignited = false
	end_swing()
	_run_ignition_tween(0.0, RETRACT_TIME, instant)
	var ret_pitch := float(_acoustic_profile.get("retract_pitch", 1.0))
	if not instant:
		AudioManager.play_3d("saber_retract", _safe_global_position(), -4.0, 0.03, ret_pitch)
	if _hum_player != null:
		_hum_player.stop()
	if _hum_overtone_player != null:
		_hum_overtone_player.stop()
	if _unstable_crackle_player != null:
		_unstable_crackle_player.stop()
	if blade_sparks != null and is_instance_valid(blade_sparks):
		blade_sparks.emitting = false
	_set_wall_scrape(false, Vector3.ZERO, Vector3.UP)
	_has_last_scorch = false
	_blade_clip_scale = 1.0
	ignition_changed.emit(false)


func toggle_ignition() -> void:
	if is_ignited:
		retract()
	else:
		ignite()


func _run_ignition_tween(target: float, duration: float, instant: bool) -> void:
	if _ignite_tween != null and _ignite_tween.is_valid():
		_ignite_tween.kill()
	if instant or not is_inside_tree():
		_set_ignition(target)
		return
	_ignite_tween = create_tween()
	_ignite_tween.tween_method(_set_ignition, _ignition, target, duration).set_trans(Tween.TRANS_CUBIC).set_ease(Tween.EASE_OUT)


func _set_ignition(v: float) -> void:
	_ignition = clampf(v, 0.0, 1.0)
	if blade_pivot != null:
		blade_pivot.scale = Vector3(1.0, maxf(_ignition * _blade_clip_scale, 0.001), 1.0)
		blade_pivot.visible = _ignition > 0.001
	# Kylo Ren TFA iconic staggered quillon side-vent ignition (ignites shortly after main plasma beam!)
	var q_ign := clampf((_ignition - 0.22) / 0.78, 0.0, 1.0)
	for qp in _quillon_pivots:
		if is_instance_valid(qp):
			qp.scale = Vector3(1.0, maxf(q_ign, 0.001), 1.0)
			qp.visible = q_ign > 0.001
	var core_sm := _core_material as ShaderMaterial
	if core_sm != null:
		core_sm.set_shader_parameter("ignition", _ignition)
	var aura_sm := _aura_material as ShaderMaterial
	if aura_sm != null:
		aura_sm.set_shader_parameter("ignition", _ignition)
	var glow_sm := _glow_material as ShaderMaterial
	if glow_sm != null:
		glow_sm.set_shader_parameter("ignition", _ignition * 0.85)
	if emitter_flare != null and is_instance_valid(emitter_flare):
		var is_ds := (_blade_style == "darksaber")
		emitter_flare.visible = (_ignition > 0.05) and not is_ds
		emitter_flare.scale = Vector3.ONE * lerpf(0.4, 1.0, _ignition)
	if blade_light != null:
		blade_light.light_energy = light_energy * _ignition
	if face_rim_light != null:
		face_rim_light.light_color = blade_color.lerp(Color(1.0, 1.0, 1.0), 0.05)
		face_rim_light.light_energy = 0.28 * _ignition


## v1.31.0 P4: Feeds low-stamina / critical-HP instability ratio (0..1) to drive subtle plasma flicker.
func set_low_stamina_flicker(ratio: float) -> void:
	_low_stamina_flicker = clampf(ratio, 0.0, 1.0)


func get_low_stamina_flicker() -> float:
	return _low_stamina_flicker


func get_face_rim_light() -> OmniLight3D:
	return face_rim_light


## External smoothed rig-space tip speed (provided by VRLightsaberHandler so running/turning doesn't bend hum pitch).
func set_vr_tip_speed(spd: float) -> void:
	_external_vr_speed = maxf(0.0, spd)
	_tip_speed = _external_vr_speed


func set_vr_swing_velocity(vel: Vector3) -> void:
	_vr_swing_vel = vel


func get_unclipped_blade_tip() -> Vector3:
	if blade_pivot == null or not blade_pivot.is_inside_tree():
		return _safe_global_position() + Vector3.UP * (_emitter_height + blade_length)
	return blade_pivot.global_position + blade_pivot.global_basis.y.normalized() * blade_length


func _trigger_vr_emissive_boost() -> void:
	_emissive_boost_timer = 0.055
	var core_sm := _core_material as ShaderMaterial
	if core_sm != null:
		core_sm.set_shader_parameter("core_intensity", _base_core_intensity * 1.5)
		core_sm.set_shader_parameter("edge_intensity", _base_edge_intensity * 1.5)
	var aura_sm := _aura_material as ShaderMaterial
	if aura_sm != null:
		aura_sm.set_shader_parameter("edge_intensity", _base_edge_intensity * 1.5)
	var glow_sm := _glow_material as ShaderMaterial
	if glow_sm != null:
		glow_sm.set_shader_parameter("edge_intensity", _base_glow_edge * 1.5)


# ==============================================================================
# SWINGS & HIT DETECTION
# ==============================================================================

## Opens a damage window. Each target can be hit once per swing.
func begin_swing(damage: float, kind: String = "light", knockback: float = 3.0) -> void:
	_swing_active = true
	_swing_damage = damage
	_swing_kind = kind
	_swing_knockback = knockback
	_hit_this_swing.clear()
	_has_prev_sample = false
	_trail_bases.clear()
	_trail_tips.clear()
	_trail_times.clear()
	_trail_fade = 1.0


func end_swing() -> void:
	_swing_active = false


## VR physical velocity-driven swing updater: keeps swing active continuously without clearing hit cooldowns every frame.
func vr_update_swing(active: bool, damage: float, kind: String = "light", knockback: float = 3.2) -> void:
	if not active:
		end_swing()
		return
	if not _swing_active:
		_swing_active = true
		_hit_this_swing.clear()
		_trail_fade = 1.0
	_swing_damage = damage
	_swing_kind = kind
	_swing_knockback = knockback


func get_prev_blade_base() -> Vector3:
	return _prev_base if _has_prev_sample else get_blade_base()


func get_prev_blade_tip() -> Vector3:
	return _prev_tip if _has_prev_sample else get_blade_tip()


func is_swinging() -> bool:
	return _swing_active


func get_blade_base() -> Vector3:
	if blade_pivot == null or not blade_pivot.is_inside_tree():
		return _safe_global_position()
	return blade_pivot.global_position


func get_blade_tip() -> Vector3:
	if blade_pivot == null or not blade_pivot.is_inside_tree():
		return _safe_global_position() + Vector3.UP * (_emitter_height + blade_length)
	return blade_pivot.global_transform * Vector3(0.0, blade_length, 0.0)


func _process(delta: float) -> void:
	if not _built or not is_inside_tree():
		return
	_trail_clock += delta
	if _emissive_boost_timer > 0.0:
		_emissive_boost_timer = maxf(0.0, _emissive_boost_timer - delta)
		if _emissive_boost_timer <= 0.0:
			var core_sm := _core_material as ShaderMaterial
			if core_sm != null:
				core_sm.set_shader_parameter("core_intensity", _base_core_intensity)
				core_sm.set_shader_parameter("edge_intensity", _base_edge_intensity)
			var aura_sm := _aura_material as ShaderMaterial
			if aura_sm != null:
				aura_sm.set_shader_parameter("edge_intensity", _base_edge_intensity)
			var glow_sm := _glow_material as ShaderMaterial
			if glow_sm != null:
				glow_sm.set_shader_parameter("edge_intensity", _base_glow_edge)
	_rebuild_trail_mesh()


func _physics_process(delta: float) -> void:
	if not _built or not is_inside_tree():
		return
	_update_flicker(delta)
	if _clash_cooldown > 0.0:
		_clash_cooldown = maxf(0.0, _clash_cooldown - delta)
	if _clash_lockup_t > 0.0:
		_tick_clash_lockup(delta)
	if _thrown_active:
		_tick_thrown_flight(delta)
		return
	if _scrape_haptic_cd > 0.0:
		_scrape_haptic_cd = maxf(0.0, _scrape_haptic_cd - delta)
	if _burn_sizzle_cd > 0.0:
		_burn_sizzle_cd = maxf(0.0, _burn_sizzle_cd - delta)
	if _water_steam_cd > 0.0:
		_water_steam_cd = maxf(0.0, _water_steam_cd - delta)
	if not _vr_hit_cooldowns.is_empty():
		var expired: Array = []
		for k in _vr_hit_cooldowns.keys():
			var rem := float(_vr_hit_cooldowns[k]) - delta
			if rem <= 0.0:
				expired.append(k)
			else:
				_vr_hit_cooldowns[k] = rem
		for ek in expired:
			_vr_hit_cooldowns.erase(ek)
			_hit_this_swing.erase(ek)
	var base := get_blade_base()
	var full_tip := get_unclipped_blade_tip()
	var tip := full_tip
	if is_ignited:
		tip = _check_wall_scrape(base, full_tip, delta)
		_check_saber_clash(base, tip)
		_check_water_steam_plunge(base, tip)
	else:
		_set_wall_scrape(false, Vector3.ZERO, Vector3.UP)
		_blade_clip_scale = 1.0
	if _external_vr_speed < 0.0 and _has_prev_sample and delta > 0.0:
		_tip_speed = tip.distance_to(_prev_tip) / delta
	if _swing_active and is_ignited:
		_sweep_hits(base, tip)
		_sweep_assist(base, tip)
	_sample_trail(base, tip, delta)
	_prev_base = base
	_prev_tip = tip
	_has_prev_sample = true


func _check_wall_scrape(base: Vector3, full_tip: Vector3, delta: float) -> Vector3:
	if _wall_query == null or base.distance_squared_to(full_tip) < 0.0001:
		return full_tip
	var world := get_world_3d()
	if world == null or world.direct_space_state == null:
		return full_tip
	_wall_query.from = base
	_wall_query.to = full_tip
	var excl: Array[RID] = []
	var wb := wielder as CollisionObject3D
	if wb != null:
		excl.append(wb.get_rid())
	_wall_query.exclude = excl
	var hit := world.direct_space_state.intersect_ray(_wall_query)
	if hit.is_empty():
		_set_wall_scrape(false, Vector3.ZERO, Vector3.UP)
		_has_last_scorch = false
		_has_last_wall_hit = false
		_wall_melt_drag_speed = 0.0
		_blade_clip_scale = lerpf(_blade_clip_scale, 1.0, 1.0 - exp(-22.0 * delta))
		if blade_pivot != null:
			blade_pivot.scale.y = maxf(_ignition * _blade_clip_scale, 0.001)
		return full_tip
	var pos: Vector3 = hit.get("position", full_tip)
	var nrm: Vector3 = hit.get("normal", Vector3.UP)
	var hit_col: Object = hit.get("collider", null)
	if _has_last_wall_hit and delta > 0.0001:
		_wall_melt_drag_speed = lerpf(_wall_melt_drag_speed, pos.distance_to(_last_wall_hit_pos) / delta, 0.35)
	else:
		_wall_melt_drag_speed = 0.0
	_last_wall_hit_pos = pos
	_has_last_wall_hit = true
	var hit_dist := base.distance_to(pos)
	_blade_clip_scale = clampf(hit_dist / maxf(blade_length, 0.01), 0.15, 1.0)
	if blade_pivot != null:
		blade_pivot.scale.y = maxf(_ignition * _blade_clip_scale, 0.001)
	_set_wall_scrape(true, pos, nrm, delta)
	_stamp_world_scorch_trail(pos, nrm, hit_col as Node3D)
	if vr_physical_mode and _scrape_haptic_cd <= 0.0 and XRManager.is_vr_active():
		_scrape_haptic_cd = 0.048
		# Proportional physical drag resistance haptics while melting through Temple stone/metal!
		var drag_amp := clampf(0.28 + _wall_melt_drag_speed * 0.14, 0.28, 0.92)
		var drag_freq := clampf(122.0 + _wall_melt_drag_speed * 22.0, 122.0, 205.0)
		var dom_h := _get_vr_dom_hand()
		XRManager.trigger_haptic(dom_h, drag_amp, 0.05, drag_freq)
		if _is_vr_two_handing():
			XRManager.trigger_haptic(_get_vr_off_hand(), drag_amp * 0.72, 0.05, drag_freq)
	return pos


func is_wall_melting() -> bool:
	return _scraping_wall


func get_wall_melt_drag() -> float:
	return _wall_melt_drag_speed if _scraping_wall else 0.0


func _stamp_world_scorch_trail(pos: Vector3, nrm: Vector3, hit_body: Node3D) -> void:
	if not VfxManager.has_method("spawn_saber_scorch_mark"):
		return
	var attach_prop: Node3D = hit_body if (hit_body is RigidBody3D) else null
	if not _has_last_scorch or _last_scorch_normal.dot(nrm) < 0.70 or pos.distance_to(_last_scorch_pos) > 0.95:
		var blade_tan := (get_unclipped_blade_tip() - get_blade_base())
		VfxManager.spawn_saber_scorch_mark(pos, nrm, blade_tan, 0.22, 0.135, blade_color, 3.8, 12.5, attach_prop)
		VfxManager.spawn_impact_flash(pos + nrm * 0.08, Color(1.0, 0.56, 0.18), 2.8, 3.6, 0.12)
		if _burn_sizzle_cd <= 0.0:
			_burn_sizzle_cd = 0.22
			AudioManager.play_3d("saber_burn_sizzle", pos, -4.5, 0.08)
		_last_scorch_pos = pos
		_last_scorch_normal = nrm
		_has_last_scorch = true
		return
	var seg_vec := pos - _last_scorch_pos
	var seg_len := seg_vec.length()
	if seg_len < SCORCH_STEP_DIST:
		return
	var mid := (_last_scorch_pos + pos) * 0.5
	var stamp_len := clampf(seg_len * 1.75, 0.18, 0.62)
	VfxManager.spawn_saber_scorch_mark(mid, nrm, seg_vec, stamp_len, 0.128, blade_color, 3.8, 12.5, attach_prop)
	if _burn_sizzle_cd <= 0.0:
		_burn_sizzle_cd = 0.18
		AudioManager.play_3d("saber_burn_sizzle", pos, -5.5, 0.10)
	# v1.31.0 I1: Live molten plasma slag sparks streaming off walls, pillars & doors as the blade cuts!
	if seg_len >= SCORCH_STEP_DIST * 0.85:
		VfxManager.spawn_spark_burst(pos + nrm * 0.02, Color(1.0, 0.68, 0.24).lerp(blade_color, 0.25), 7, nrm, 54.0)
	_last_scorch_pos = pos
	_last_scorch_normal = nrm


## v1.31.0 I3: Dipping an ignited lightsaber into animated sanctuary fountain water erupts concealing steam!
func _check_water_steam_plunge(base: Vector3, tip: Vector3) -> void:
	if _water_steam_cd > 0.0 or not is_inside_tree():
		return
	var sample_pt := tip if tip.y <= base.y else base
	if sample_pt.y > 0.38 or sample_pt.y < -0.15:
		return
	var surf := str(AudioManager.call("detect_floor_surface", sample_pt)) if AudioManager.has_method("detect_floor_surface") else ""
	if surf != "water":
		return
	_water_steam_cd = 0.34
	var water_pt := Vector3(sample_pt.x, 0.25, sample_pt.z)
	AudioManager.play_3d("saber_burn_sizzle", water_pt, -2.5, 0.08)
	if VfxManager.has_method("spawn_steam_cloud"):
		VfxManager.call("spawn_steam_cloud", water_pt, 1.35)
	if VfxManager.has_method("spawn_water_ripple"):
		VfxManager.call("spawn_water_ripple", water_pt, 1.25)
	var lvl := get_tree().current_scene
	if lvl != null and lvl.has_method("register_water_ripple_impact"):
		lvl.call("register_water_ripple_impact", water_pt, 1.25)


func _set_wall_scrape(active: bool, pos: Vector3, nrm: Vector3, delta: float = 0.016) -> void:
	if active:
		_scrape_contact_t += delta
		# Require sustained 60 ms contact before starting scrape audio so quick swings passing pillars/floors never blip.
		if not _scraping_wall and _scrape_contact_t >= 0.06:
			_scraping_wall = true
			if _scrape_player != null and _scrape_player.is_inside_tree():
				_scrape_player.global_position = pos
				_scrape_player.play()
		elif _scraping_wall and _scrape_player != null and _scrape_player.is_inside_tree():
			_scrape_player.global_position = pos
		if randf() < 0.55:
			VfxManager.spawn_spark_burst(pos + nrm * 0.02, Color(1.0, 0.62, 0.22), 5, nrm, 42.0)
	else:
		_scrape_contact_t = 0.0
		if _scraping_wall:
			_scraping_wall = false
			if _scrape_player != null:
				_scrape_player.stop()


func _check_saber_clash(base: Vector3, tip: Vector3) -> void:
	if _clash_cooldown > 0.0 or not is_inside_tree():
		return
	var wc := wielder as CharacterBase
	if wc == null or wc.is_dead:
		return
	for n in get_tree().get_nodes_in_group("lightsabers"):
		var other := n as Lightsaber
		if other == null or other == self or not other.is_ignited or other._clash_cooldown > 0.0:
			continue
		var oc := other.wielder as CharacterBase
		if oc == null or oc == wc or oc.is_dead or oc.team == wc.team:
			continue
		var pts := Lightsaber.closest_points_segments(base, tip, other.get_blade_base(), other.get_blade_tip())
		var pa: Vector3 = pts[0]
		var pb: Vector3 = pts[1]
		if pa.distance_to(pb) > CLASH_DISTANCE:
			continue
		# Only clash when at least one blade is swinging or defending actively
		if not (_swing_active or other._swing_active or wc.is_defending or oc.is_defending or vr_physical_mode):
			continue
		_clash_cooldown = CLASH_COOLDOWN + CLASH_LOCKUP_SEC
		other._clash_cooldown = CLASH_COOLDOWN + CLASH_LOCKUP_SEC
		var mid := (pa + pb) * 0.5
		VfxManager.spawn_spark_burst(mid, Color(1.0, 0.92, 0.55), 22, Vector3.UP, 68.0)
		VfxManager.spawn_impact_flash(mid, Color(1.0, 0.94, 0.72), 5.2, 5.5, 0.18)
		var clash_sfx := AudioManager.pick_saber_clash_sfx() if AudioManager.has_method("pick_saber_clash_sfx") else "saber_hit"
		AudioManager.play_3d(clash_sfx, mid, -1.0, 0.08)
		if AudioManager.has_method("report_noise"):
			AudioManager.report_noise(mid, 32.0, wc.team)
		_begin_clash_lockup(mid, other)
		other._begin_clash_lockup(mid, self)
		clash_lockup_started.emit(mid)
		var push_dir := (wc.global_position - oc.global_position)
		push_dir.y = 0.0
		push_dir = push_dir.normalized() if push_dir.length_squared() > 0.0001 else Vector3.BACK
		wc.velocity += push_dir * 2.8
		oc.velocity -= push_dir * 2.8
		if XRManager.is_vr_active():
			if vr_physical_mode:
				XRManager.trigger_haptic(_get_vr_dom_hand(), 0.9, 0.08, 190.0)
				if _is_vr_two_handing():
					XRManager.trigger_haptic(_get_vr_off_hand(), 0.65, 0.08, 185.0)
				_trigger_vr_emissive_boost()
			if other.vr_physical_mode:
				XRManager.trigger_haptic(other._get_vr_dom_hand(), 0.9, 0.08, 190.0)
				if other._is_vr_two_handing():
					XRManager.trigger_haptic(other._get_vr_off_hand(), 0.65, 0.08, 185.0)
				other._trigger_vr_emissive_boost()
		else:
			wc.trigger_hitstop(CLASH_HITSTOP)
			oc.trigger_hitstop(CLASH_HITSTOP)
			if wc.camera_rig != null:
				wc.camera_rig.add_shake(0.32)
			if oc.camera_rig != null:
				oc.camera_rig.add_shake(0.32)
		break


func _sweep_hits(base: Vector3, tip: Vector3) -> void:
	var world := get_world_3d()
	if world == null:
		return
	var space := world.direct_space_state
	if space == null:
		return
	var exclude: Array[RID] = []
	var wielder_body := wielder as CollisionObject3D
	if wielder_body != null:
		exclude.append(wielder_body.get_rid())
	var prev_base := _prev_base if _has_prev_sample else base
	var prev_tip := _prev_tip if _has_prev_sample else tip
	# Arc rays: sweep sample points along the blade from last frame to this frame.
	for i in ARC_RAY_COUNT:
		var t := float(i) / float(ARC_RAY_COUNT - 1)
		var a := prev_base.lerp(prev_tip, t)
		var b := base.lerp(tip, t)
		if a.distance_squared_to(b) > 0.000001:
			_ray_hit(space, a, b, exclude)
	# Blade line ray.
	_ray_hit(space, base, tip, exclude)
	# Reuse cached capsule shape + query params (zero per-tick allocations).
	if _sweep_shape == null or _sweep_params == null:
		_build_cached_queries()
	_sweep_shape.radius = hit_radius
	_sweep_shape.height = maxf(base.distance_to(tip), hit_radius * 2.0 + 0.01)
	_sweep_params.transform = Transform3D(_basis_from_y(tip - base), (base + tip) * 0.5)
	_sweep_params.exclude = exclude
	for r in space.intersect_shape(_sweep_params, 8):
		var rd: Dictionary = r
		var col: Object = rd.get("collider", null)
		var col3 := col as Node3D
		var pos := (base + tip) * 0.5
		if col3 != null:
			var center_pt := col3.global_position + (Vector3.UP * 1.1 if col is CharacterBase else Vector3.ZERO)
			pos = _closest_point_on_segment(center_pt, base, tip)
		_process_hit(col, pos)


func _sweep_assist(base: Vector3, tip: Vector3) -> void:
	if vr_physical_mode or swing_assist_range <= 0.0:
		return
	var wc := wielder as CharacterBase
	if wc == null or not wc.is_inside_tree() or wc.is_dead:
		return
	var world := wc.get_world_3d()
	var space := world.direct_space_state if world != null else null
	var origin := wc.global_position
	var eye := origin + Vector3.UP * 1.25
	var fwd := wc.get_facing_direction()
	var fwd_ang := atan2(fwd.x, fwd.z)
	var cos_half := cos(deg_to_rad(swing_assist_half_angle_deg))
	# Swept blade-tip bearing window (prev -> current +/- 15 deg) prevents premature hits.
	var has_swept := _has_prev_sample
	var prev_rel := _prev_tip - origin
	var cur_rel := tip - origin
	var prev_ang := atan2(prev_rel.x, prev_rel.z)
	var cur_ang := atan2(cur_rel.x, cur_rel.z)
	var sweep_pad := deg_to_rad(15.0)
	var arc_delta := wrapf(cur_ang - prev_ang, -PI, PI)
	for n in wc.get_tree().get_nodes_in_group("character"):
		var c := n as CharacterBase
		if c == null or c == wc or c.is_dead or c.team == wc.team:
			continue
		var id := c.get_instance_id()
		if _hit_this_swing.has(id):
			continue
		if absf(c.global_position.y - origin.y) > 1.6:
			continue
		var to := c.global_position - origin
		to.y = 0.0
		var d := to.length()
		if d > swing_assist_range + CharacterBase.CAPSULE_RADIUS:
			continue
		if d > 0.05 and (to / d).dot(fwd) < cos_half:
			continue
		if has_swept and d > 0.65:
			var tgt_ang := atan2(to.x, to.z)
			var rel_to_prev := wrapf(tgt_ang - prev_ang, -PI, PI)
			var lo := minf(0.0, arc_delta) - sweep_pad
			var hi := maxf(0.0, arc_delta) + sweep_pad
			# If blade hasn't swept over target yet and target isn't right in front of blade axis, wait.
			if rel_to_prev < lo or rel_to_prev > hi:
				var tip_dot := (to / d).dot(Vector3(cur_rel.x, 0.0, cur_rel.z).normalized()) if (cur_rel.x * cur_rel.x + cur_rel.z * cur_rel.z) > 0.01 else cos(tgt_ang - fwd_ang)
				if tip_dot < 0.88:
					continue
		# Require clear world LOS on layer 1 (never strike through pillars or walls).
		if space != null and _los_query != null:
			_los_query.from = eye
			_los_query.to = c.get_chest_position()
			var los_hit := space.intersect_ray(_los_query)
			if not los_hit.is_empty():
				continue
		_hit_this_swing[id] = true
		strike_target(c, _swing_damage, _closest_point_on_segment(c.get_chest_position(), base, tip), _swing_kind, _swing_knockback)


func _ray_hit(space: PhysicsDirectSpaceState3D, from: Vector3, to: Vector3, exclude: Array[RID]) -> void:
	if _ray_query == null:
		_build_cached_queries()
	_ray_query.from = from
	_ray_query.to = to
	_ray_query.exclude = exclude
	var hit := space.intersect_ray(_ray_query)
	if hit.is_empty():
		return
	_process_hit(hit.get("collider", null), hit.get("position", to))


func _process_hit(collider: Object, point: Vector3) -> void:
	if collider == null or collider == wielder:
		return
	var id := collider.get_instance_id()
	if _hit_this_swing.has(id):
		return
	var target := collider as CharacterBase
	if target != null:
		if target.is_dead:
			return
		var wc := wielder as CharacterBase
		if wc != null and wc.team == target.team:
			return
		_hit_this_swing[id] = true
		if vr_physical_mode:
			_vr_hit_cooldowns[id] = 0.26
		strike_target(target, _swing_damage, point, _swing_kind, _swing_knockback)
		return
	var prop := collider as PhysicsProp
	if prop != null:
		_hit_this_swing[id] = true
		var push_dir := (prop.global_position - _safe_global_position())
		push_dir.y = 0.0
		push_dir = push_dir.normalized() if push_dir.length_squared() > 0.0001 else Vector3.FORWARD
		prop.apply_impulse(push_dir * prop.mass * 2.5 + Vector3.UP * prop.mass * 1.2, point - prop.global_position)
		if prop.has_method("take_prop_damage"):
			prop.call("take_prop_damage", maxf(_swing_damage, 45.0), point, push_dir * 7.5 + Vector3.UP * 2.5)
		VfxManager.spawn_spark_burst(point, blade_color.lerp(Color(1.0, 0.8, 0.4), 0.5), 10, -push_dir, 38.0)
		AudioManager.play_3d("saber_hit", point, -6.0)
		if vr_physical_mode and XRManager.is_vr_active():
			XRManager.trigger_haptic(_get_vr_dom_hand(), 0.35, 0.04, 160.0)
			_trigger_vr_emissive_boost()
		return
	# v1.28.0 M3: Jedi Lightsaber melt-breaches closed Temple Security Blast Doors!
	if collider != null and collider.has_meta("temple_blast_door"):
		_hit_this_swing[id] = true
		var bdoor := collider.get_meta("temple_blast_door") as Node
		if bdoor != null and is_instance_valid(bdoor) and bdoor.has_method("apply_saber_cut"):
			bdoor.call("apply_saber_cut", maxf(_swing_damage, 45.0), point, wielder)
		if vr_physical_mode and XRManager.is_vr_active():
			XRManager.trigger_haptic(_get_vr_dom_hand(), 0.55, 0.06, 180.0)
			_trigger_vr_emissive_boost()
		return
	# v1.30.0 W2: Lightsaber slashes trigger electromagnetic scanline glitch & sparks on Holo Landmarks!
	if collider != null and collider.has_meta("temple_holo_landmark"):
		_hit_this_swing[id] = true
		var hlm := collider.get_meta("temple_holo_landmark") as Node
		if hlm != null and is_instance_valid(hlm) and hlm.has_method("trigger_saber_glitch"):
			hlm.call("trigger_saber_glitch", point, wielder)
		if vr_physical_mode and XRManager.is_vr_active():
			XRManager.trigger_haptic(_get_vr_dom_hand(), 0.48, 0.05, 195.0)
			_trigger_vr_emissive_boost()
		return


## Applies saber damage directly (used by swings and by the Force-hold stab). Returns true on a lethal strike.
func strike_target(target: CharacterBase, damage: float, hit_pos: Vector3 = Vector3.ZERO, kind: String = "light", knockback: float = 3.0) -> bool:
	if target == null or not is_instance_valid(target) or target.is_dead:
		return false
	var pos := hit_pos
	if pos == Vector3.ZERO:
		pos = target.global_position + Vector3.UP * 1.15
	var slash_vec := Vector3.ZERO
	if vr_physical_mode and _vr_swing_vel.length_squared() > 0.16:
		slash_vec = _vr_swing_vel
	elif _has_prev_sample:
		var cur_tip_s := get_blade_tip()
		if cur_tip_s.distance_squared_to(_prev_tip) > 0.0025:
			slash_vec = cur_tip_s - _prev_tip
	var from := wielder.global_position if wielder != null and is_instance_valid(wielder) else _safe_global_position()
	var away_dir := target.global_position - from
	away_dir.y = 0.0
	away_dir = away_dir.normalized() if away_dir.length_squared() > 0.0001 else Vector3.ZERO
	var flat_slash := Vector3(slash_vec.x, 0.0, slash_vec.z)
	if flat_slash.length_squared() > 0.0001:
		flat_slash = flat_slash.normalized()
	var kb_dir := away_dir
	if vr_physical_mode and flat_slash.length_squared() > 0.01:
		kb_dir = (away_dir * 0.45 + flat_slash * 0.55).normalized()
	elif flat_slash.length_squared() > 0.01:
		kb_dir = (away_dir * 0.74 + flat_slash * 0.26).normalized()
	var kb_lift := 2.2 if kind == "heavy" else (0.9 if kind == "combo_finisher" else (0.35 if kind == "light" else 0.0))
	var full_kb := kb_dir * knockback + Vector3.UP * kb_lift
	var was_alive := not target.is_dead
	target.set_pending_damage_kind("saber")
	target.set_pending_hit_context(kind, slash_vec)
	target.apply_damage(damage, wielder, pos, full_kb)
	var lethal := was_alive and target.is_dead
	# v1.24.0 Exact-Plane Lightsaber Dismemberment along real VR or Non-VR slash plane (toggleable in Settings)
	if lethal and kind != "stab" and GameConfig.dismemberment_enabled:
		var d_scr := load("res://scripts/combat/dismemberment_system.gd") as Script
		if d_scr != null:
			var cut_norm: Vector3 = d_scr.call("compute_slash_plane", get_blade_base(), get_blade_tip(), slash_vec, kind) as Vector3
			d_scr.call("try_dismember", target, pos, cut_norm, slash_vec, blade_color, false)
	# Stamp a glowing molten lightsaber slash scar directly onto the Clone's live armor bone!
	if VfxManager.has_method("spawn_armor_scorch_mark"):
		VfxManager.spawn_armor_scorch_mark(target, pos, blade_color, slash_vec, kind)
	if VfxManager.has_method("spawn_saber_impact_burst"):
		VfxManager.spawn_saber_impact_burst(pos, blade_color, slash_vec, kb_dir, kind, lethal)
	else:
		VfxManager.spawn_impact_flash(pos, Color(1.0, 0.62, 0.20).lerp(blade_color, 0.35), 4.6 if lethal else 3.2, 4.8, 0.14)
		VfxManager.spawn_spark_burst(pos, blade_color.lerp(Color(1.0, 0.92, 0.7), 0.45), 18 if lethal else 12, -kb_dir if kb_dir.length_squared() > 0.01 else Vector3.UP, 42.0)
	AudioManager.play_3d("saber_hit", pos, -0.5 if lethal else -2.2, 0.06, get_swing_pitch())
	AudioManager.play_3d("saber_burn_sizzle", pos, -4.8, 0.08)
	if AudioManager.has_method("report_noise"):
		var wteam := (wielder as CharacterBase).team if wielder is CharacterBase else "jedi"
		AudioManager.report_noise(pos, 28.0 if lethal else 22.0, wteam)
	var wc := wielder as CharacterBase
	var is_vr := vr_physical_mode or (wc != null and wc.get("vr_rig") != null and XRManager.is_vr_active())
	var target_stop := 0.055 if (kind == "heavy" or kind == "combo_finisher" or kind == "stab") else 0.042
	var shudder_axis := slash_vec if slash_vec.length_squared() > 0.001 else kb_dir
	if is_vr and XRManager.is_vr_active():
		# Never freeze VR player rig: give crisp dual-stage haptics + blade pulse, AND freeze/shudder the struck target!
		var amp := 1.0 if lethal else (0.85 if kind != "light" else 0.68)
		var dur := 0.08 if lethal else (0.06 if kind != "light" else 0.048)
		XRManager.trigger_haptic(_get_vr_dom_hand(), amp, dur, 190.0)
		if _is_vr_two_handing():
			XRManager.trigger_haptic(_get_vr_off_hand(), amp * 0.75, dur, 175.0)
		_trigger_vr_emissive_boost()
		if not lethal and is_instance_valid(target):
			target.trigger_hitstop(target_stop, shudder_axis)
	else:
		var stop_sec := LETHAL_HITSTOP if lethal else (HEAVY_HITSTOP if kind == "heavy" or kind == "stab" or kind == "combo_finisher" else LIGHT_HITSTOP)
		if wc != null:
			wc.trigger_hitstop(stop_sec)
			if wc.camera_rig != null:
				var shake := (0.55 if kind != "light" else 0.36) if lethal else (0.34 if kind != "light" else 0.18)
				wc.camera_rig.add_shake(shake)
				if wc.camera_rig.has_method("add_fov_punch"):
					wc.camera_rig.call("add_fov_punch", -2.8 if lethal else (-2.2 if kind != "light" else -1.2))
		if not lethal and is_instance_valid(target):
			target.trigger_hitstop(target_stop, shudder_axis)
	hit_landed.emit(target, damage, lethal)
	return lethal


# ==============================================================================
# DYNAMIC SABER CLASH LOCKUP & BOOMERANG LIGHTSABER THROW (v1.26.0)
# ==============================================================================

func _begin_clash_lockup(mid_pos: Vector3, other_saber: Lightsaber) -> void:
	_clash_lockup_t = CLASH_LOCKUP_SEC
	_clash_lockup_pos = mid_pos
	_clash_lockup_other = other_saber
	_clash_spark_accum = 0.0
	_trigger_vr_emissive_boost()
	if _scrape_player != null and _scrape_player.is_inside_tree():
		_scrape_player.global_position = mid_pos
		if not _scrape_player.playing:
			_scrape_player.play()
	# v1.30.0 G4/A4: Golden-white Cinema Combat FX pulse on dramatic lightsaber clash lockup!
	if is_inside_tree() and wielder is CharacterBase and (wielder as CharacterBase).is_player_controlled:
		var lvl_cl := get_tree().get_first_node_in_group("temple_level")
		if lvl_cl != null:
			var hud_cl := lvl_cl.get_node_or_null("HUD")
			if hud_cl != null and hud_cl.has_method("trigger_combat_fx_pulse"):
				hud_cl.call("trigger_combat_fx_pulse", 0.72, Color(1.0, 0.86, 0.42, 1.0), CLASH_LOCKUP_SEC)


func is_in_clash_lockup() -> bool:
	return _clash_lockup_t > 0.0


func get_clash_lockup_ratio() -> float:
	return clampf(_clash_lockup_t / maxf(CLASH_LOCKUP_SEC, 0.01), 0.0, 1.0)


func trigger_clash_lockup_for_test(duration: float = CLASH_LOCKUP_SEC) -> void:
	_clash_lockup_t = clampf(duration, 0.05, 2.0)
	_clash_lockup_pos = get_blade_base().lerp(get_blade_tip(), 0.55)


func _tick_clash_lockup(delta: float) -> void:
	_clash_lockup_t = maxf(0.0, _clash_lockup_t - delta)
	_clash_spark_accum += delta
	if _clash_lockup_other != null and is_instance_valid(_clash_lockup_other):
		_clash_lockup_pos = (get_blade_base().lerp(get_blade_tip(), 0.55) + _clash_lockup_other.get_blade_base().lerp(_clash_lockup_other.get_blade_tip(), 0.55)) * 0.5
	if _scrape_player != null and _scrape_player.is_inside_tree():
		_scrape_player.global_position = _clash_lockup_pos
	if _clash_spark_accum >= 0.065:
		_clash_spark_accum = 0.0
		VfxManager.spawn_spark_burst(_clash_lockup_pos, Color(1.0, 0.90, 0.52), 8, Vector3.UP, 58.0)
		if vr_physical_mode and XRManager.is_vr_active():
			XRManager.trigger_haptic(_get_vr_dom_hand(), 0.58, 0.05, 165.0)
	if _clash_lockup_t <= 0.0:
		_clash_lockup_other = null
		if not _scraping_wall and _scrape_player != null:
			_scrape_player.stop()
		# Crisp clash-break spark flare & pushback impulse
		VfxManager.spawn_spark_burst(_clash_lockup_pos, Color(1.0, 0.95, 0.65), 14, Vector3.UP, 64.0)
		var wc := wielder as CharacterBase
		if wc != null and is_instance_valid(wc) and not wc.is_dead:
			var back := -wc.get_facing_direction()
			wc.velocity += back * 2.4


func is_thrown() -> bool:
	return _thrown_active


func is_throw_returning() -> bool:
	return _thrown_active and _thrown_returning


## Detaches the ignited blade into a spinning boomerang trajectory that slices enemies
## outbound & on return, rebounds cleanly off walls, and snaps back to the wielder's palm.
func launch_throw(origin_world: Vector3, aim_dir: Vector3, max_range: float = THROW_DEFAULT_RANGE, speed: float = THROW_DEFAULT_SPEED) -> bool:
	if _thrown_active or not is_inside_tree():
		return false
	if not is_ignited:
		ignite(true)
	end_swing()
	_thrown_saved_local_xf = transform
	_thrown_active = true
	_thrown_returning = false
	_thrown_origin = origin_world
	_thrown_dir = aim_dir.normalized() if aim_dir.length_squared() > 0.0001 else Vector3.FORWARD
	_thrown_speed = clampf(speed, 10.0, 32.0)
	_thrown_max_range = clampf(max_range, 5.0, 26.0)
	_thrown_traveled = 0.0
	_thrown_spin_angle = 0.0
	_thrown_elapsed = 0.0
	_thrown_hit_ids.clear()
	_has_prev_sample = false
	_trail_bases.clear()
	_trail_tips.clear()
	_trail_times.clear()
	_trail_fade = 1.0
	top_level = true
	global_position = origin_world
	if _throw_loop_player == null and AudioManager.has_method("create_looping_player_3d"):
		_throw_loop_player = AudioManager.create_looping_player_3d("saber_throw_loop", self, -3.5, 8.0, 42.0)
	if _throw_loop_player != null and _throw_loop_player.is_inside_tree():
		_throw_loop_player.play()
	AudioManager.play_3d("saber_swing_heavy", origin_world, -2.5, 0.06, get_swing_pitch() * 1.12)
	return true


## Immediately forces an airborne thrown saber to reverse and return to the wielder's hand.
func recall_throw() -> void:
	if _thrown_active and not _thrown_returning:
		_thrown_returning = true
		_thrown_hit_ids.clear()


func cancel_throw_immediate() -> void:
	if not _thrown_active:
		return
	_finish_throw(true)


func _tick_thrown_flight(delta: float) -> void:
	_thrown_elapsed += delta
	var wc := wielder as CharacterBase
	if wc == null or not is_instance_valid(wc) or wc.is_dead or _thrown_elapsed > 4.0:
		_finish_throw(true)
		return
	var hand_pos := _get_throw_return_target()
	var prev_pos := global_position
	if not _thrown_returning:
		var step := _thrown_speed * delta
		var next_pos := prev_pos + _thrown_dir * step
		# Check solid world rebound along flight path
		var world := get_world_3d()
		if world != null and world.direct_space_state != null:
			var wq := PhysicsRayQueryParameters3D.create(prev_pos, next_pos + _thrown_dir * 0.45, WORLD_MASK, [wc.get_rid()])
			wq.collide_with_areas = false
			var hit := world.direct_space_state.intersect_ray(wq)
			if not hit.is_empty():
				var hp: Vector3 = hit["position"]
				var hn: Vector3 = hit["normal"]
				global_position = hp + hn * 0.28
				VfxManager.spawn_spark_burst(hp, Color(1.0, 0.85, 0.45), 14, hn, 55.0)
				_stamp_world_scorch_trail(hp, hn, hit.get("collider", null) as Node3D)
				AudioManager.play_3d("saber_hit", hp, -3.5, 0.08)
				_thrown_returning = true
				_thrown_hit_ids.clear()
			else:
				global_position = next_pos
				_thrown_traveled += step
				if _thrown_traveled >= _thrown_max_range:
					_thrown_returning = true
					_thrown_hit_ids.clear()
		else:
			global_position = next_pos
			_thrown_traveled += step
			if _thrown_traveled >= _thrown_max_range:
				_thrown_returning = true
				_thrown_hit_ids.clear()
	else:
		var to_hand := hand_pos - prev_pos
		var dist := to_hand.length()
		var step := THROW_RETURN_SPEED * delta
		if dist <= maxf(step + 0.35, 0.65):
			_finish_throw(false)
			return
		global_position = prev_pos + (to_hand / dist) * step

	# Spin rapidly in a horizontal plasma disc plane perpendicular to UP
	_thrown_spin_angle += THROW_SPIN_RAD_S * delta
	var flat_spin := Basis(Vector3.UP, _thrown_spin_angle) * Basis(Vector3.RIGHT, PI * 0.5)
	global_basis = flat_spin.orthonormalized()

	# Slice enemy characters & destructible props within the spinning blade radius
	_check_thrown_hits(wc)

	var base := get_blade_base()
	var tip := get_blade_tip()
	_sample_trail(base, tip, delta)
	_prev_base = base
	_prev_tip = tip
	_has_prev_sample = true


func _check_thrown_hits(wc: CharacterBase) -> void:
	if not is_inside_tree():
		return
	var r2 := (THROW_HIT_RADIUS + CharacterBase.CAPSULE_RADIUS) * (THROW_HIT_RADIUS + CharacterBase.CAPSULE_RADIUS)
	var center := global_position
	for n in get_tree().get_nodes_in_group("character"):
		var c := n as CharacterBase
		if c == null or c == wc or c.is_dead or c.team == wc.team:
			continue
		var cid := c.get_instance_id()
		if _thrown_hit_ids.has(cid):
			continue
		var chest := c.get_chest_position()
		if chest.distance_squared_to(center) <= r2:
			_thrown_hit_ids[cid] = true
			strike_target(c, THROW_DAMAGE, chest, "heavy", 5.2)
	for pn in get_tree().get_nodes_in_group("physics_prop"):
		var prop := pn as PhysicsProp
		if prop == null or not is_instance_valid(prop):
			continue
		var pid := prop.get_instance_id()
		if _thrown_hit_ids.has(pid):
			continue
		if prop.global_position.distance_squared_to(center) <= r2:
			_thrown_hit_ids[pid] = true
			var push := (prop.global_position - center).normalized()
			if prop.has_method("take_prop_damage"):
				prop.call("take_prop_damage", THROW_DAMAGE, prop.global_position, push * 9.0 + Vector3.UP * 3.0)
			else:
				prop.apply_impulse(push * prop.mass * 4.0 + Vector3.UP * prop.mass * 1.5)
	# v1.28.0 M3: Thrown spinning lightsaber slices hanging Temple chandeliers & cuts closed blast doors!
	for ch in get_tree().get_nodes_in_group("temple_chandelier"):
		var ch_node := ch as Node3D
		if ch_node == null or not is_instance_valid(ch_node) or not ch_node.has_method("is_hanging") or not bool(ch_node.call("is_hanging")):
			continue
		if ch_node.global_position.distance_squared_to(center) <= 12.25:
			ch_node.call("trigger_drop", wielder)
	for bd in get_tree().get_nodes_in_group("temple_blast_door"):
		var bd_node := bd as Node3D
		if bd_node == null or not is_instance_valid(bd_node) or not bd_node.has_method("apply_saber_cut"):
			continue
		var bid := bd_node.get_instance_id()
		if not _thrown_hit_ids.has(bid) and (bd_node.global_position + Vector3.UP * 1.8).distance_squared_to(center) <= 6.25:
			_thrown_hit_ids[bid] = true
			bd_node.call("apply_saber_cut", THROW_DAMAGE, center, wielder)
	for lm in get_tree().get_nodes_in_group("temple_holo_landmark"):
		var lm_node := lm as Node3D
		if lm_node == null or not is_instance_valid(lm_node) or not lm_node.has_method("trigger_saber_glitch"):
			continue
		var lid := lm_node.get_instance_id()
		if not _thrown_hit_ids.has(lid) and (lm_node.global_position + Vector3.UP * 1.6).distance_squared_to(center) <= 5.25:
			_thrown_hit_ids[lid] = true
			lm_node.call("trigger_saber_glitch", center, wielder)


func _get_throw_return_target() -> Vector3:
	var par := get_parent() as Node3D
	if par != null and is_instance_valid(par) and par.is_inside_tree():
		return par.global_position
	if wielder != null and is_instance_valid(wielder):
		return wielder.global_position + Vector3.UP * 1.25
	return _thrown_origin


func _finish_throw(silent: bool) -> void:
	_thrown_active = false
	_thrown_returning = false
	_thrown_hit_ids.clear()
	if _throw_loop_player != null and is_instance_valid(_throw_loop_player):
		_throw_loop_player.stop()
	top_level = false
	transform = _thrown_saved_local_xf
	_has_prev_sample = false
	if not silent:
		AudioManager.play_3d("saber_swing_light", _safe_global_position(), -4.5, 0.05, get_swing_pitch() * 1.18)
		if vr_physical_mode and XRManager.is_vr_active():
			XRManager.trigger_haptic(_get_vr_dom_hand(), 0.55, 0.06, 175.0)
	saber_returned.emit()


# ==============================================================================
# TRAIL & FLICKER
# ==============================================================================

func _sample_trail(base: Vector3, tip: Vector3, _delta: float) -> void:
	var fast_flourish := (not vr_physical_mode and _tip_speed >= 4.2)
	var trail_active := (_swing_active or fast_flourish or (vr_physical_mode and _tip_speed >= 1.2)) and is_ignited
	if trail_active:
		_trail_fade = 1.0 if _swing_active else clampf(_tip_speed / 5.5, 0.22, 0.85)
		_trail_bases.append(base)
		_trail_tips.append(tip)
		_trail_times.append(_trail_clock)
		while _trail_bases.size() > TRAIL_MAX_SAMPLES:
			_trail_bases.remove_at(0)
			_trail_tips.remove_at(0)
			_trail_times.remove_at(0)
	while not _trail_times.is_empty() and (_trail_clock - _trail_times[0]) > TRAIL_FADE_TIME:
		_trail_bases.remove_at(0)
		_trail_tips.remove_at(0)
		_trail_times.remove_at(0)
	if not trail_active and _trail_times.is_empty():
		_trail_fade = 0.0


func _catmull_rom(p0: Vector3, p1: Vector3, p2: Vector3, p3: Vector3, t: float) -> Vector3:
	var t2 := t * t
	var t3 := t2 * t
	return 0.5 * (
		(p1 * 2.0) +
		(-p0 + p2) * t +
		(p0 * 2.0 - p1 * 5.0 + p2 * 4.0 - p3) * t2 +
		(-p0 + p1 * 3.0 - p2 * 3.0 + p3) * t3
	)


func _rebuild_trail_mesh() -> void:
	if _trail_mesh == null:
		return
	_trail_mesh.clear_surfaces()
	var bases := _trail_bases
	var tips := _trail_tips
	var times := _trail_times
	var n := bases.size()
	if n == 0 or not is_ignited:
		return
	var use_live := _swing_active or (not vr_physical_mode and _tip_speed >= 4.2) or (vr_physical_mode and _tip_speed >= 1.2)
	var total := n + (1 if use_live else 0)
	if total < 2:
		return
	var alpha_scale := 1.0 if _swing_active else clampf(_tip_speed / 5.5, 0.24, 0.85)
	var pts_b: Array[Vector3] = []
	var pts_t: Array[Vector3] = []
	var pts_age: Array[float] = []
	for i in n:
		pts_b.append(bases[i].lerp(tips[i], 0.08))
		pts_t.append(tips[i])
		pts_age.append(_trail_clock - times[i])
	if use_live:
		var lb := get_blade_base()
		var lt := get_blade_tip()
		pts_b.append(lb.lerp(lt, 0.08))
		pts_t.append(lt)
		pts_age.append(0.0)
	var cnt := pts_t.size()
	_trail_mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLE_STRIP)
	for i in range(cnt - 1):
		var i0 := maxi(i - 1, 0)
		var i1 := i
		var i2 := i + 1
		var i3 := mini(i + 2, cnt - 1)
		var steps := TRAIL_CATMULL_SUBDIV
		for s in steps:
			var t := float(s) / float(steps)
			var age := lerpf(pts_age[i1], pts_age[i2], t)
			var life := clampf(1.0 - age / TRAIL_FADE_TIME, 0.0, 1.0)
			var a := life * life * 0.92 * alpha_scale
			var vb := _catmull_rom(pts_b[i0], pts_b[i1], pts_b[i2], pts_b[i3], t)
			var vt := _catmull_rom(pts_t[i0], pts_t[i1], pts_t[i2], pts_t[i3], t)
			_trail_mesh.surface_set_uv(Vector2(life, 0.0))
			_trail_mesh.surface_set_color(Color(1.0, 1.0, 1.0, a * 0.65))
			_trail_mesh.surface_add_vertex(vb)
			_trail_mesh.surface_set_uv(Vector2(life, 1.0))
			_trail_mesh.surface_set_color(Color(1.0, 1.0, 1.0, a))
			_trail_mesh.surface_add_vertex(vt)
	var last_life := clampf(1.0 - pts_age[cnt - 1] / TRAIL_FADE_TIME, 0.0, 1.0)
	var la := last_life * last_life * 0.92 * alpha_scale
	_trail_mesh.surface_set_uv(Vector2(last_life, 0.0))
	_trail_mesh.surface_set_color(Color(1.0, 1.0, 1.0, la * 0.65))
	_trail_mesh.surface_add_vertex(pts_b[cnt - 1])
	_trail_mesh.surface_set_uv(Vector2(last_life, 1.0))
	_trail_mesh.surface_set_color(Color(1.0, 1.0, 1.0, la))
	_trail_mesh.surface_add_vertex(pts_t[cnt - 1])
	_trail_mesh.surface_end()


func _update_flicker(delta: float) -> void:
	_flicker_time += delta
	if blade_light != null and _ignition > 0.0:
		var unstable_mul := (3.0 if _blade_style == "unstable" else 1.0) + _low_stamina_flicker * 2.4
		var f := 1.0 + (sin(_flicker_time * 31.0) * 0.035 + sin(_flicker_time * 57.3 + 1.3) * 0.025) * unstable_mul
		if _low_stamina_flicker > 0.35 and sin(_flicker_time * 83.0) > 0.86:
			f *= lerpf(1.0, 0.58, _low_stamina_flicker)
		blade_light.light_energy = light_energy * _ignition * f
		if face_rim_light != null:
			face_rim_light.light_color = blade_color.lerp(Color(1.0, 1.0, 1.0), 0.05)
			face_rim_light.light_energy = 0.28 * _ignition * f
	if emitter_flare != null and is_instance_valid(emitter_flare) and emitter_flare.visible:
		var ef := 1.0 + sin(_flicker_time * 43.0) * (0.18 if _blade_style == "unstable" else 0.06)
		emitter_flare.scale = Vector3.ONE * lerpf(0.4, 1.0, _ignition) * ef
	var base_hum_pitch := float(_acoustic_profile.get("hum_pitch", 1.0))
	if _blade_style == "darksaber":
		base_hum_pitch *= 0.84
	elif _blade_style == "unstable":
		base_hum_pitch *= 0.94
	elif _blade_style == "high_republic":
		base_hum_pitch *= 1.03
	if _hum_player != null and _hum_player.playing:
		# Smooth tip speed so 1-frame animation transitions never cause sudden pitch chirps/blips.
		_hum_speed_smooth = lerpf(_hum_speed_smooth, minf(_tip_speed, 12.0), 1.0 - exp(-9.0 * delta))
		var doppler := clampf(_hum_speed_smooth / 55.0, 0.0, 0.16)
		_hum_player.pitch_scale = base_hum_pitch * (1.0 + doppler)
		_hum_player.volume_db = -15.0 + clampf(_hum_speed_smooth / 8.0, 0.0, 4.5)
		if _hum_overtone_player != null and _hum_overtone_player.playing:
			var ov_pitch := float(_acoustic_profile.get("overtone_pitch", 1.0))
			_hum_overtone_player.pitch_scale = ov_pitch * (1.0 + doppler * 0.85)
		if _unstable_crackle_player != null and _unstable_crackle_player.playing:
			_unstable_crackle_player.pitch_scale = base_hum_pitch * (1.0 + doppler * 1.15)


# ==============================================================================
# HELPERS
# ==============================================================================

func _safe_global_position() -> Vector3:
	return global_position if is_inside_tree() else position


func _basis_from_y(dir: Vector3) -> Basis:
	var y := dir.normalized() if dir.length_squared() > 0.000001 else Vector3.UP
	var ref := Vector3.FORWARD if absf(y.dot(Vector3.FORWARD)) < 0.95 else Vector3.RIGHT
	var x := y.cross(ref).normalized()
	var z := x.cross(y).normalized()
	return Basis(x, y, z)


func _closest_point_on_segment(p: Vector3, a: Vector3, b: Vector3) -> Vector3:
	var ab := b - a
	var len_sq := ab.length_squared()
	if len_sq < 0.000001:
		return a
	var t := clampf((p - a).dot(ab) / len_sq, 0.0, 1.0)
	return a + ab * t


## Closest points [pt_on_a, pt_on_b] between two 3D line segments (shared by saber clash & swept VR bolt deflection).
static func closest_points_segments(p1: Vector3, q1: Vector3, p2: Vector3, q2: Vector3) -> Array[Vector3]:
	var d1 := q1 - p1
	var d2 := q2 - p2
	var r := p1 - p2
	var a := d1.dot(d1)
	var e := d2.dot(d2)
	var f := d2.dot(r)
	var s := 0.0
	var t := 0.0
	if a <= 0.000001 and e <= 0.000001:
		return [p1, p2]
	if a <= 0.000001:
		t = clampf(f / e, 0.0, 1.0)
	else:
		var c := d1.dot(r)
		if e <= 0.000001:
			s = clampf(-c / a, 0.0, 1.0)
		else:
			var b := d1.dot(d2)
			var denom := a * e - b * b
			if denom != 0.0:
				s = clampf((b * f - c * e) / denom, 0.0, 1.0)
			else:
				s = 0.0
			t = (b * s + f) / e
			if t < 0.0:
				t = 0.0
				s = clampf(-c / a, 0.0, 1.0)
			elif t > 1.0:
				t = 1.0
				s = clampf((b - c) / a, 0.0, 1.0)
	return [p1 + d1 * s, p2 + d2 * t]


func _relative_transform(ancestor: Node, node: Node) -> Transform3D:
	var xf := Transform3D.IDENTITY
	var n: Node = node
	while n != null and n != ancestor:
		var n3 := n as Node3D
		if n3 != null:
			xf = n3.transform * xf
		n = n.get_parent()
	return xf


func _estimate_aabb(node: Node, xf: Transform3D) -> AABB:
	var result := AABB()
	var has := false
	var mi := node as MeshInstance3D
	if mi != null and mi.mesh != null:
		result = xf * mi.mesh.get_aabb()
		has = true
	for child in node.get_children():
		var c3 := child as Node3D
		var child_xf := xf * c3.transform if c3 != null else xf
		var sub := _estimate_aabb(child, child_xf)
		if sub.size.length() > 0.0:
			result = sub if not has else result.merge(sub)
			has = true
	return result
