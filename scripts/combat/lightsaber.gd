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
const BLADE_LENGTH := 1.02
const LIGHT_DAMAGE := 34.0
const HEAVY_DAMAGE := 120.0
const STAB_DAMAGE := 120.0
const LETHAL_HITSTOP := 0.045
const HIT_MASK := 2 | 4
const TRAIL_MAX_SAMPLES := 14
const TRAIL_FADE_TIME := 0.14
const DEFAULT_EMITTER_HEIGHT := 0.14
const IGNITE_TIME := 0.2
const RETRACT_TIME := 0.24
const ARC_RAY_COUNT := 5

@export var hilt_scene_path: String = ""
@export var blade_color: Color = Color(0.18, 0.56, 1.0)
@export var blade_length: float = BLADE_LENGTH
@export var core_radius: float = 0.011
@export var glow_radius: float = 0.036
@export var light_range: float = 6.5
@export var light_energy: float = 2.4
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
var _built: bool = false


func _ready() -> void:
	_build()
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
	_load_hilt(hilt_scene_path)
	_set_ignition(0.0)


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
	blade_light.omni_attenuation = 1.4
	blade_light.light_energy = 0.0
	blade_light.light_specular = 0.85
	blade_light.light_volumetric_fog_energy = 2.2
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
	_hum_player.volume_db = -15.0
	_hum_player.unit_size = 5.0
	_hum_player.max_distance = 38.0
	_hum_player.bus = "SFX_Cathedral_Hall"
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


## Applies "hilt" and "blade_color" from a Jedi profile dictionary.
func apply_profile(profile: Dictionary) -> void:
	_build()
	set_hilt(str(profile.get("hilt", "guardian")))
	set_blade_color_id(str(profile.get("blade_color", "blue")))


## Accepts a hilt GLB path (res://...) or a GameConfig.HILT_CATALOG id ("guardian", "sentinel", ...).
func set_hilt(path_or_id: String) -> void:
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
		blade_pivot.scale = Vector3(1.0, maxf(_ignition, 0.001), 1.0)
		blade_pivot.visible = _ignition > 0.001
	var core_sm := _core_material as ShaderMaterial
	if core_sm != null:
		core_sm.set_shader_parameter("ignition", _ignition)
	var glow_sm := _glow_material as ShaderMaterial
	if glow_sm != null:
		glow_sm.set_shader_parameter("ignition", _ignition * 0.55)
	if blade_light != null:
		blade_light.light_energy = light_energy * _ignition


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


func _physics_process(delta: float) -> void:
	if not _built or not is_inside_tree():
		return
	_update_flicker(delta)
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
	var tip := get_blade_tip()
	if _has_prev_sample and delta > 0.0:
		_tip_speed = tip.distance_to(_prev_tip) / delta
	if _swing_active and is_ignited:
		_sweep_hits(base, tip)
		_sweep_assist()
	_update_trail(base, tip, delta)
	_prev_base = base
	_prev_tip = tip
	_has_prev_sample = true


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
	# Capsule overlap along the current blade (catches targets the blade starts inside of).
	var shape := CapsuleShape3D.new()
	shape.radius = hit_radius
	shape.height = maxf(blade_length, hit_radius * 2.0 + 0.01)
	var params := PhysicsShapeQueryParameters3D.new()
	params.shape = shape
	params.transform = Transform3D(_basis_from_y(tip - base), (base + tip) * 0.5)
	params.collision_mask = HIT_MASK
	params.exclude = exclude
	params.collide_with_areas = false
	for r in space.intersect_shape(params, 8):
		var rd: Dictionary = r
		var col: Object = rd.get("collider", null)
		var col3 := col as Node3D
		var pos := (base + tip) * 0.5
		if col3 != null:
			pos = _closest_point_on_segment(col3.global_position + Vector3.UP * 1.1, base, tip)
		_process_hit(col, pos)


func _sweep_assist() -> void:
	if vr_physical_mode or swing_assist_range <= 0.0:
		return
	var wc := wielder as CharacterBase
	if wc == null or not wc.is_inside_tree() or wc.is_dead:
		return
	var origin := wc.global_position
	var fwd := wc.get_facing_direction()
	var cos_half := cos(deg_to_rad(swing_assist_half_angle_deg))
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
		_hit_this_swing[id] = true
		strike_target(c, _swing_damage, _closest_point_on_segment(c.get_chest_position(), get_blade_base(), get_blade_tip()), _swing_kind, _swing_knockback)


func _ray_hit(space: PhysicsDirectSpaceState3D, from: Vector3, to: Vector3, exclude: Array[RID]) -> void:
	var q := PhysicsRayQueryParameters3D.create(from, to, HIT_MASK, exclude)
	q.hit_from_inside = true
	q.collide_with_areas = false
	var hit := space.intersect_ray(q)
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
		VfxManager.spawn_spark_burst(point, blade_color.lerp(Color(1.0, 0.8, 0.4), 0.5), 10)
		AudioManager.play_3d("saber_hit", point, -6.0)


## Applies saber damage directly (used by swings and by the Force-hold stab). Returns true on a lethal strike.
func strike_target(target: CharacterBase, damage: float, hit_pos: Vector3 = Vector3.ZERO, kind: String = "light", knockback: float = 3.0) -> bool:
	if target == null or not is_instance_valid(target) or target.is_dead:
		return false
	var pos := hit_pos
	if pos == Vector3.ZERO:
		pos = target.global_position + Vector3.UP * 1.15
	var from := wielder.global_position if wielder != null and is_instance_valid(wielder) else _safe_global_position()
	var kb_dir := target.global_position - from
	kb_dir.y = 0.0
	kb_dir = kb_dir.normalized() if kb_dir.length_squared() > 0.0001 else Vector3.ZERO
	var was_alive := not target.is_dead
	target.apply_damage(damage, wielder, pos, kb_dir * knockback)
	var lethal := was_alive and target.is_dead
	VfxManager.spawn_spark_burst(pos, blade_color.lerp(Color(1.0, 0.92, 0.7), 0.45), 18 if lethal else 12)
	AudioManager.play_3d("saber_hit", pos, -1.0 if lethal else -3.0)
	if lethal:
		var wc := wielder as CharacterBase
		if wc != null:
			wc.trigger_hitstop(LETHAL_HITSTOP)
			if wc.camera_rig != null:
				wc.camera_rig.add_shake(0.32 if kind == "light" else 0.5)
	hit_landed.emit(target, damage, lethal)
	return lethal


# ==============================================================================
# TRAIL & FLICKER
# ==============================================================================

func _update_trail(base: Vector3, tip: Vector3, delta: float) -> void:
	if _trail_mesh == null:
		return
	if _swing_active and is_ignited:
		_trail_fade = 1.0
		_trail_bases.append(base)
		_trail_tips.append(tip)
		while _trail_bases.size() > TRAIL_MAX_SAMPLES:
			_trail_bases.remove_at(0)
			_trail_tips.remove_at(0)
	elif _trail_fade > 0.0:
		_trail_fade = maxf(0.0, _trail_fade - delta / TRAIL_FADE_TIME)
		if not _trail_bases.is_empty():
			_trail_bases.remove_at(0)
			_trail_tips.remove_at(0)
	_trail_mesh.clear_surfaces()
	var count := _trail_bases.size()
	if count < 2 or _trail_fade <= 0.0:
		if _trail_fade <= 0.0:
			_trail_bases.clear()
			_trail_tips.clear()
		return
	_trail_mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLE_STRIP)
	for i in count:
		var age := float(i) / float(count - 1)
		var a := age * age * 0.85 * _trail_fade
		_trail_mesh.surface_set_color(Color(1.0, 1.0, 1.0, a * 0.55))
		_trail_mesh.surface_add_vertex(_trail_bases[i].lerp(_trail_tips[i], 0.18))
		_trail_mesh.surface_set_color(Color(1.0, 1.0, 1.0, a))
		_trail_mesh.surface_add_vertex(_trail_tips[i])
	_trail_mesh.surface_end()


func _update_flicker(delta: float) -> void:
	_flicker_time += delta
	if blade_light != null and _ignition > 0.0:
		var f := 1.0 + sin(_flicker_time * 31.0) * 0.035 + sin(_flicker_time * 57.3 + 1.3) * 0.025
		blade_light.light_energy = light_energy * _ignition * f
	if _hum_player != null and _hum_player.playing:
		_hum_player.pitch_scale = 1.0 + clampf(_tip_speed / 30.0, 0.0, 0.35)
		_hum_player.volume_db = -15.0 + clampf(_tip_speed / 6.0, 0.0, 6.0)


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
