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

const BLADE_SHADER_PATH := "res://assets/shaders/lightsaber_blade.gdshader"
const SABER_PARTS_DIR := "res://assets/weapons/saber_parts"
const QUILLON_LENGTH := 0.155
const QUILLON_CORE_RADIUS := 0.0078
const QUILLON_GLOW_RADIUS := 0.024
const BLADE_LENGTH := 1.02
const LIGHT_DAMAGE := 34.0
const HEAVY_DAMAGE := 120.0
const STAB_DAMAGE := 120.0
const LETHAL_HITSTOP := 0.09
const LIGHT_HITSTOP := 0.035
const HEAVY_HITSTOP := 0.07
const CLASH_HITSTOP := 0.06
const HIT_MASK := 2 | 4
const WORLD_MASK := 1
const TRAIL_MAX_SAMPLES := 18
const TRAIL_FADE_TIME := 0.12
const TRAIL_CATMULL_SUBDIV := 4
const DEFAULT_EMITTER_HEIGHT := 0.14
const IGNITE_TIME := 0.2
const RETRACT_TIME := 0.24
const ARC_RAY_COUNT := 5
const CLASH_DISTANCE := 0.14
const CLASH_COOLDOWN := 0.28

@export var hilt_scene_path: String = ""
@export var blade_color: Color = Color(0.18, 0.56, 1.0)
@export var blade_length: float = BLADE_LENGTH
@export var core_radius: float = 0.011
@export var glow_radius: float = 0.036
@export var light_range: float = 9.5
@export var light_energy: float = 3.4
@export var hit_radius: float = 0.09
@export var start_ignited: bool = false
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
var blade_glow: MeshInstance3D
var blade_light: OmniLight3D
var trail_instance: MeshInstance3D

var _trail_mesh: ImmediateMesh
var _trail_material: StandardMaterial3D
var _core_material: Material
var _glow_material: Material
var _ignition: float = 0.0
var _ignite_tween: Tween
var _emitter_height: float = DEFAULT_EMITTER_HEIGHT
var _loaded_hilt_path: String = "__none__"
var _modular_signature: String = ""
var _using_modular_hilt: bool = false
var _blade_style: String = "standard"
var _quillon_pivots: Array[Node3D] = []
var _active_saber_parts: Dictionary = {}
static var _saber_detail_tex_cache: Dictionary = {}
static var _saber_pbr_mat_cache: Dictionary = {}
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
var _tip_speed: float = 0.0
var _hum_speed_smooth: float = 0.0
var _external_vr_speed: float = -1.0
var _vr_swing_vel: Vector3 = Vector3.ZERO
var _built: bool = false
var _scrape_player: AudioStreamPlayer3D = null
var _scraping_wall: bool = false
var _scrape_contact_t: float = 0.0
var _scrape_haptic_cd: float = 0.0
var _clash_cooldown: float = 0.0
var _emissive_boost_timer: float = 0.0
var _trail_times: Array[float] = []
var _trail_clock: float = 0.0
var _blade_clip_scale: float = 1.0
var _sweep_shape: CapsuleShape3D = null
var _sweep_params: PhysicsShapeQueryParameters3D = null
var _ray_query: PhysicsRayQueryParameters3D = null
var _los_query: PhysicsRayQueryParameters3D = null
var _wall_query: PhysicsRayQueryParameters3D = null
var _base_core_intensity: float = 9.0
var _base_edge_intensity: float = 5.2
var _base_glow_edge: float = 4.4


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
	_wall_query.collision_mask = WORLD_MASK
	_wall_query.collide_with_areas = false


func _build_scrape_audio() -> void:
	if DisplayServer.get_name() == "headless":
		return
	if AudioManager.has_method("create_looping_player_3d"):
		_scrape_player = AudioManager.call("create_looping_player_3d", "saber_scrape_loop", self, -10.0, 4.5, 32.0) as AudioStreamPlayer3D


func _build_blade() -> void:
	var shader: Shader = null
	if ResourceLoader.exists(BLADE_SHADER_PATH):
		shader = load(BLADE_SHADER_PATH) as Shader
	blade_core = MeshInstance3D.new()
	blade_core.name = "BladeCore"
	var core_mesh := CapsuleMesh.new()
	core_mesh.radius = core_radius
	core_mesh.height = blade_length
	core_mesh.radial_segments = 32
	core_mesh.rings = 10
	blade_core.mesh = core_mesh
	blade_core.position = Vector3(0.0, blade_length * 0.5, 0.0)
	blade_core.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	blade_pivot.add_child(blade_core)

	blade_glow = MeshInstance3D.new()
	blade_glow.name = "BladeGlow"
	var glow_mesh := CapsuleMesh.new()
	glow_mesh.radius = glow_radius
	glow_mesh.height = blade_length + glow_radius
	glow_mesh.radial_segments = 32
	glow_mesh.rings = 10
	blade_glow.mesh = glow_mesh
	blade_glow.position = Vector3(0.0, blade_length * 0.5, 0.0)
	blade_glow.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	blade_pivot.add_child(blade_glow)

	if shader != null:
		var core_mat := ShaderMaterial.new()
		core_mat.shader = shader
		core_mat.set_shader_parameter("core_intensity", 9.0)
		core_mat.set_shader_parameter("edge_intensity", 5.2)
		core_mat.set_shader_parameter("flicker_amount", 0.05)
		_core_material = core_mat
		var glow_mat := ShaderMaterial.new()
		glow_mat.shader = shader
		glow_mat.set_shader_parameter("core_intensity", 0.0)
		glow_mat.set_shader_parameter("edge_intensity", 4.4)
		glow_mat.set_shader_parameter("flicker_amount", 0.09)
		glow_mat.render_priority = -1
		_glow_material = glow_mat
	else:
		var core_std := StandardMaterial3D.new()
		core_std.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		core_std.albedo_color = Color(1, 1, 1)
		_core_material = core_std
		var glow_std := StandardMaterial3D.new()
		glow_std.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		glow_std.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		glow_std.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		_glow_material = glow_std
	blade_core.material_override = _core_material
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


func _build_trail() -> void:
	_trail_mesh = ImmediateMesh.new()
	trail_instance = MeshInstance3D.new()
	trail_instance.name = "SlashTrail"
	trail_instance.mesh = _trail_mesh
	trail_instance.top_level = true
	trail_instance.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_trail_material = StandardMaterial3D.new()
	_trail_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_trail_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_trail_material.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_trail_material.cull_mode = BaseMaterial3D.CULL_DISABLED
	_trail_material.vertex_color_use_as_albedo = true
	_trail_material.no_depth_test = false
	trail_instance.material_override = _trail_material
	add_child(trail_instance)
	_apply_blade_color()


func _build_hum() -> void:
	if DisplayServer.get_name() == "headless":
		return
	var src := AudioManager.get_stream("saber_hum")
	var wav := src as AudioStreamWAV
	if wav == null:
		return
	var looped := wav.duplicate() as AudioStreamWAV
	var bytes_per_sample := 2 if looped.format == AudioStreamWAV.FORMAT_16_BITS else 1
	var channels := 2 if looped.stereo else 1
	var frames := looped.data.size() / maxi(1, bytes_per_sample * channels)
	if frames <= 0:
		return
	looped.loop_mode = AudioStreamWAV.LOOP_FORWARD
	looped.loop_begin = 0
	looped.loop_end = frames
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


# ==============================================================================
# CONFIGURATION
# ==============================================================================

func configure(new_hilt_path: String, color: Color) -> void:
	_build()
	set_hilt(new_hilt_path)
	set_blade_color(color)


func set_blade_color(color: Color) -> void:
	blade_color = color
	_apply_blade_color()


func set_blade_color_id(color_id: String) -> void:
	set_blade_color(GameConfig.get_blade_color(color_id))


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


func set_blade_style(style_id: String) -> void:
	_blade_style = style_id if style_id in ["standard", "unstable", "high_republic"] else "standard"
	var unstable_amt := 1.0 if _blade_style == "unstable" else 0.0
	var hr_boost := 1.0 if _blade_style == "high_republic" else 0.0
	var core_sm := _core_material as ShaderMaterial
	if core_sm != null:
		core_sm.set_shader_parameter("unstable_amount", unstable_amt)
		core_sm.set_shader_parameter("high_rep_boost", hr_boost)
		core_sm.set_shader_parameter("flicker_amount", 0.14 if _blade_style == "unstable" else 0.05)
	var glow_sm := _glow_material as ShaderMaterial
	if glow_sm != null:
		glow_sm.set_shader_parameter("unstable_amount", unstable_amt)
		glow_sm.set_shader_parameter("high_rep_boost", hr_boost)
		glow_sm.set_shader_parameter("flicker_amount", 0.19 if _blade_style == "unstable" else 0.09)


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
	var cache_key := "%s|%s|%s" % [str(mat_entry.get("id", "")), str(wear_entry.get("id", "")), (mat_entry.get("color", Color.WHITE) as Color).to_html()]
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
	if not nrm_file.is_empty():
		var ntex := _load_saber_detail_tex(nrm_file)
		if ntex != null:
			m.normal_enabled = true
			m.normal_texture = ntex
			m.normal_scale = norm_depth
			m.uv1_scale = Vector3(3.0, 3.0, 3.0)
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

	var q_core := MeshInstance3D.new()
	q_core.name = "QuillonCore"
	var cmesh := CapsuleMesh.new()
	cmesh.radius = QUILLON_CORE_RADIUS
	cmesh.height = QUILLON_LENGTH
	cmesh.radial_segments = 24
	cmesh.rings = 8
	q_core.mesh = cmesh
	q_core.position = Vector3(0.0, QUILLON_LENGTH * 0.5, 0.0)
	q_core.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	q_core.material_override = _core_material
	qp.add_child(q_core)

	var q_glow := MeshInstance3D.new()
	q_glow.name = "QuillonGlow"
	var gmesh := CapsuleMesh.new()
	gmesh.radius = QUILLON_GLOW_RADIUS
	gmesh.height = QUILLON_LENGTH + QUILLON_GLOW_RADIUS * 0.8
	gmesh.radial_segments = 24
	gmesh.rings = 8
	q_glow.mesh = gmesh
	q_glow.position = Vector3(0.0, QUILLON_LENGTH * 0.5, 0.0)
	q_glow.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	q_glow.material_override = _glow_material
	qp.add_child(q_glow)

	_quillon_pivots.append(qp)


func get_saber_summary() -> Dictionary:
	return {
		"modular": _using_modular_hilt,
		"parts": _active_saber_parts.duplicate(),
		"quillon_count": _quillon_pivots.size(),
		"has_crossguard": _quillon_pivots.size() > 0,
		"blade_style": _blade_style,
		"emitter_height": _emitter_height,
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
	var glow_sm := _glow_material as ShaderMaterial
	if glow_sm != null:
		glow_sm.set_shader_parameter("blade_color", blade_color)
	var glow_std := _glow_material as StandardMaterial3D
	if glow_std != null:
		glow_std.albedo_color = Color(blade_color.r * 3.0, blade_color.g * 3.0, blade_color.b * 3.0, 0.5)
	if blade_light != null:
		blade_light.light_color = blade_color.lerp(Color(1, 1, 1), 0.15)
	if _trail_material != null:
		_trail_material.albedo_color = Color(blade_color.r * 2.6 + 0.4, blade_color.g * 2.6 + 0.4, blade_color.b * 2.6 + 0.4, 1.0)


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
	if not instant:
		AudioManager.play_3d("saber_ignite", _safe_global_position(), -4.0)
	if _hum_player != null and _hum_player.is_inside_tree() and not _hum_player.playing:
		_hum_player.play()
	ignition_changed.emit(true)


func retract(instant: bool = false) -> void:
	if not is_ignited and _ignition <= 0.001:
		return
	is_ignited = false
	end_swing()
	_run_ignition_tween(0.0, RETRACT_TIME, instant)
	if not instant:
		AudioManager.play_3d("saber_retract", _safe_global_position(), -4.0)
	if _hum_player != null:
		_hum_player.stop()
	_set_wall_scrape(false, Vector3.ZERO, Vector3.UP)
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
	var glow_sm := _glow_material as ShaderMaterial
	if glow_sm != null:
		glow_sm.set_shader_parameter("ignition", _ignition * 0.55)
	if blade_light != null:
		blade_light.light_energy = light_energy * _ignition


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
	if _scrape_haptic_cd > 0.0:
		_scrape_haptic_cd = maxf(0.0, _scrape_haptic_cd - delta)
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
		_blade_clip_scale = lerpf(_blade_clip_scale, 1.0, 1.0 - exp(-22.0 * delta))
		if blade_pivot != null:
			blade_pivot.scale.y = maxf(_ignition * _blade_clip_scale, 0.001)
		return full_tip
	var pos: Vector3 = hit.get("position", full_tip)
	var nrm: Vector3 = hit.get("normal", Vector3.UP)
	var hit_dist := base.distance_to(pos)
	_blade_clip_scale = clampf(hit_dist / maxf(blade_length, 0.01), 0.15, 1.0)
	if blade_pivot != null:
		blade_pivot.scale.y = maxf(_ignition * _blade_clip_scale, 0.001)
	_set_wall_scrape(true, pos, nrm, delta)
	if vr_physical_mode and _scrape_haptic_cd <= 0.0 and XRManager.is_vr_active():
		_scrape_haptic_cd = 0.06
		XRManager.trigger_haptic("right", 0.3, 0.05, 140.0)
	return pos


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
		_clash_cooldown = CLASH_COOLDOWN
		other._clash_cooldown = CLASH_COOLDOWN
		var mid := (pa + pb) * 0.5
		VfxManager.spawn_spark_burst(mid, Color(1.0, 0.92, 0.55), 22, Vector3.UP, 68.0)
		var clash_sfx := AudioManager.pick_saber_clash_sfx() if AudioManager.has_method("pick_saber_clash_sfx") else "saber_hit"
		AudioManager.play_3d(clash_sfx, mid, 1.5, 0.08)
		if AudioManager.has_method("report_noise"):
			AudioManager.report_noise(mid, 32.0, wc.team)
		var push_dir := (wc.global_position - oc.global_position)
		push_dir.y = 0.0
		push_dir = push_dir.normalized() if push_dir.length_squared() > 0.0001 else Vector3.BACK
		wc.velocity += push_dir * 2.8
		oc.velocity -= push_dir * 2.8
		if XRManager.is_vr_active():
			if vr_physical_mode:
				XRManager.trigger_haptic("right", 0.9, 0.08, 190.0)
				_trigger_vr_emissive_boost()
			if other.vr_physical_mode:
				XRManager.trigger_haptic("right", 0.9, 0.08, 190.0)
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
		VfxManager.spawn_spark_burst(point, blade_color.lerp(Color(1.0, 0.8, 0.4), 0.5), 10, -push_dir, 38.0)
		AudioManager.play_3d("saber_hit", point, -6.0)
		if vr_physical_mode and XRManager.is_vr_active():
			XRManager.trigger_haptic("right", 0.35, 0.04, 160.0)
			_trigger_vr_emissive_boost()


## Applies saber damage directly (used by swings and by the Force-hold stab). Returns true on a lethal strike.
func strike_target(target: CharacterBase, damage: float, hit_pos: Vector3 = Vector3.ZERO, kind: String = "light", knockback: float = 3.0) -> bool:
	if target == null or not is_instance_valid(target) or target.is_dead:
		return false
	var pos := hit_pos
	if pos == Vector3.ZERO:
		pos = target.global_position + Vector3.UP * 1.15
	var from := wielder.global_position if wielder != null and is_instance_valid(wielder) else _safe_global_position()
	var kb_dir := target.global_position - from
	if vr_physical_mode and _vr_swing_vel.length_squared() > 0.25:
		kb_dir = _vr_swing_vel
	kb_dir.y = 0.0
	kb_dir = kb_dir.normalized() if kb_dir.length_squared() > 0.0001 else Vector3.ZERO
	var was_alive := not target.is_dead
	target.set_pending_damage_kind("saber")
	target.apply_damage(damage, wielder, pos, kb_dir * knockback)
	var lethal := was_alive and target.is_dead
	VfxManager.spawn_spark_burst(pos, blade_color.lerp(Color(1.0, 0.92, 0.7), 0.45), 18 if lethal else 12, -kb_dir if kb_dir.length_squared() > 0.01 else Vector3.UP, 42.0)
	AudioManager.play_3d("saber_hit", pos, -1.0 if lethal else -3.0)
	if AudioManager.has_method("report_noise"):
		var wteam := (wielder as CharacterBase).team if wielder is CharacterBase else "jedi"
		AudioManager.report_noise(pos, 28.0 if lethal else 22.0, wteam)
	var wc := wielder as CharacterBase
	var is_vr := vr_physical_mode or (wc != null and wc.get("vr_rig") != null and XRManager.is_vr_active())
	if is_vr and XRManager.is_vr_active():
		# Never freeze VR rig with hit-stop: use crisp haptics + 1-frame blade emissive pulse instead.
		var amp := 0.9 if lethal else 0.6
		var dur := 0.07 if lethal else 0.045
		XRManager.trigger_haptic("right", amp, dur, 180.0)
		var vr_rig = wc.get("vr_rig") if wc != null else null
		if vr_rig != null and vr_rig.has_method("is_two_handing") and bool(vr_rig.call("is_two_handing")):
			XRManager.trigger_haptic("left", amp * 0.7, dur, 180.0)
		_trigger_vr_emissive_boost()
	else:
		var stop_sec := LETHAL_HITSTOP if lethal else (HEAVY_HITSTOP if kind == "heavy" or kind == "stab" else LIGHT_HITSTOP)
		if wc != null:
			wc.trigger_hitstop(stop_sec)
			if wc.camera_rig != null:
				var shake := (0.48 if kind != "light" else 0.30) if lethal else (0.28 if kind != "light" else 0.12)
				wc.camera_rig.add_shake(shake)
				if (lethal or kind != "light") and wc.camera_rig.has_method("add_fov_punch"):
					wc.camera_rig.call("add_fov_punch", -2.2 if lethal else -1.6)
		if not lethal and is_instance_valid(target):
			target.trigger_hitstop(stop_sec)
	hit_landed.emit(target, damage, lethal)
	return lethal


# ==============================================================================
# TRAIL & FLICKER
# ==============================================================================

func _sample_trail(base: Vector3, tip: Vector3, _delta: float) -> void:
	var trail_active := (_swing_active or (vr_physical_mode and _tip_speed >= 1.2)) and is_ignited
	if trail_active:
		_trail_fade = 1.0 if _swing_active else clampf(_tip_speed / 4.0, 0.25, 1.0)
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
	var use_live := _swing_active or (vr_physical_mode and _tip_speed >= 1.2)
	var total := n + (1 if use_live else 0)
	if total < 2:
		return
	var alpha_scale := clampf(_tip_speed / 4.0, 0.25, 1.0) if (vr_physical_mode and not _swing_active) else 1.0
	var pts_b: Array[Vector3] = []
	var pts_t: Array[Vector3] = []
	var pts_age: Array[float] = []
	for i in n:
		pts_b.append(bases[i].lerp(tips[i], 0.18))
		pts_t.append(tips[i])
		pts_age.append(_trail_clock - times[i])
	if use_live:
		var lb := get_blade_base()
		var lt := get_blade_tip()
		pts_b.append(lb.lerp(lt, 0.18))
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
			var a := life * life * 0.88 * alpha_scale
			var vb := _catmull_rom(pts_b[i0], pts_b[i1], pts_b[i2], pts_b[i3], t)
			var vt := _catmull_rom(pts_t[i0], pts_t[i1], pts_t[i2], pts_t[i3], t)
			_trail_mesh.surface_set_color(Color(1.0, 1.0, 1.0, a * 0.55))
			_trail_mesh.surface_add_vertex(vb)
			_trail_mesh.surface_set_color(Color(1.0, 1.0, 1.0, a))
			_trail_mesh.surface_add_vertex(vt)
	var last_life := clampf(1.0 - pts_age[cnt - 1] / TRAIL_FADE_TIME, 0.0, 1.0)
	var la := last_life * last_life * 0.88 * alpha_scale
	_trail_mesh.surface_set_color(Color(1.0, 1.0, 1.0, la * 0.55))
	_trail_mesh.surface_add_vertex(pts_b[cnt - 1])
	_trail_mesh.surface_set_color(Color(1.0, 1.0, 1.0, la))
	_trail_mesh.surface_add_vertex(pts_t[cnt - 1])
	_trail_mesh.surface_end()


func _update_flicker(delta: float) -> void:
	_flicker_time += delta
	if blade_light != null and _ignition > 0.0:
		var unstable_mul := 2.8 if _blade_style == "unstable" else 1.0
		var f := 1.0 + (sin(_flicker_time * 31.0) * 0.035 + sin(_flicker_time * 57.3 + 1.3) * 0.025) * unstable_mul
		blade_light.light_energy = light_energy * _ignition * f
	if _hum_player != null and _hum_player.playing:
		# Smooth tip speed so 1-frame animation transitions never cause sudden pitch chirps/blips.
		_hum_speed_smooth = lerpf(_hum_speed_smooth, minf(_tip_speed, 12.0), 1.0 - exp(-9.0 * delta))
		_hum_player.pitch_scale = 1.0 + clampf(_hum_speed_smooth / 55.0, 0.0, 0.16)
		_hum_player.volume_db = -15.0 + clampf(_hum_speed_smooth / 8.0, 0.0, 4.5)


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
