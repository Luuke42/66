class_name TempleHoloLandmark
extends Node3D
## Interactive Episode III Jedi Temple Holographic Landmark (v1.30.0 W2).
##
## Supports two hero Temple landmarks:
## 1) "starmap"       — Map Room Rotating Holographic Galaxy Star-Map Pedestal:
##                      * Force Push/Pull accelerates galaxy orbital spin with luminous surge.
##                      * Lightsaber slashes trigger electromagnetic scanline glitch + sparks.
## 2) "recall_beacon" — High Council Episode III Temple Recall Beacon Terminal:
##                      * Interactive (E / Interact or Force impulse) toggles signal between
##                        Crimson-Red ("Return to Temple" 501st Trap) and Sapphire-Blue
##                        ("Stay Away — Order 66 Warning").

signal starmap_spun(boost: float, actor: Node)
signal starmap_glitched(actor: Node)
signal beacon_recalibrated_changed(is_warning_blue: bool, actor: Node)

const STARMAP_GLB := "res://assets/environment/props/temple_holo_starmap.glb"
const BEACON_GLB := "res://assets/environment/props/temple_recall_beacon.glb"
const HOLO_SHADER_PATH := "res://assets/shaders/temple_hologram.gdshader"

const COL_HOLO_BLUE := Color(0.20, 0.78, 1.0, 1.0)
const COL_CORE_BLUE := Color(0.84, 0.96, 1.0, 1.0)
const COL_HOLO_RED := Color(1.0, 0.20, 0.14, 1.0)
const COL_CORE_RED := Color(1.0, 0.72, 0.56, 1.0)

@export var landmark_kind: String = "starmap"
@export var start_warning_blue: bool = false

var beacon_warning_blue: bool = false
var _spin_boost: float = 0.0
var _glitch_timer: float = 0.0
var _holo_mats: Array[ShaderMaterial] = []
var _core_nodes: Array = []
var _ring_inner: Node3D = null
var _ring_outer: Node3D = null
var _holo_light: OmniLight3D = null
var _time: float = 0.0
var _toggle_cooldown: float = 0.0
var _base_spin_speed: float = 0.28


func _ready() -> void:
	add_to_group("temple_holo_landmark")
	if landmark_kind == "recall_beacon":
		add_to_group("temple_recall_beacon")
		beacon_warning_blue = start_warning_blue
	else:
		add_to_group("temple_starmap")
		beacon_warning_blue = true
	_build_landmark()
	_sync_holo_visuals()


func _build_landmark() -> void:
	var glb_path := BEACON_GLB if landmark_kind == "recall_beacon" else STARMAP_GLB
	var visual := Node3D.new()
	visual.name = "LandmarkVisual"
	add_child(visual)

	if ResourceLoader.exists(glb_path):
		var packed := load(glb_path) as PackedScene
		if packed != null:
			var inst := packed.instantiate() as Node3D
			if inst != null:
				visual.add_child(inst)
				_bind_hologram_nodes(inst)

	# Solid pedestal cover collider so players/troopers never clip through the marble dais
	var body := StaticBody3D.new()
	body.name = "PedestalCollider"
	body.collision_layer = 1
	body.collision_mask = 0
	body.set_meta("temple_holo_landmark", self)
	body.add_to_group("cover_surface")
	var cs := CollisionShape3D.new()
	var cyl := CylinderShape3D.new()
	cyl.radius = 0.92 if landmark_kind == "recall_beacon" else 1.08
	cyl.height = 1.25
	cs.shape = cyl
	cs.position = Vector3(0.0, 0.625, 0.0)
	body.add_child(cs)
	add_child(body)

	# Subtle shadowless local hologram bounce light
	if DisplayServer.get_name() != "headless":
		_holo_light = OmniLight3D.new()
		_holo_light.name = "HoloLandmarkLight"
		_holo_light.position = Vector3(0.0, 1.88, 0.0)
		_holo_light.light_energy = 2.6
		_holo_light.omni_range = 11.5
		_holo_light.omni_attenuation = 1.25
		_holo_light.shadow_enabled = false
		add_child(_holo_light)


func _bind_hologram_nodes(root: Node) -> void:
	var holo_sh: Shader = load(HOLO_SHADER_PATH) as Shader if ResourceLoader.exists(HOLO_SHADER_PATH) else null
	for raw_child: Variant in root.find_children("*", "MeshInstance3D", true, false):
		if not is_instance_valid(raw_child):
			continue
		var mi := raw_child as MeshInstance3D
		if mi == null:
			continue
		var low := mi.name.to_lower()
		var is_holo := low.contains("holo") or low.contains("spiral") or low.contains("ring")
		if not is_holo:
			continue
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		if low.contains("ringinner"):
			_ring_inner = mi
		elif low.contains("ringouter") or low.contains("holorings"):
			_ring_outer = mi
		else:
			_core_nodes.append(mi)
		if holo_sh != null and mi.mesh != null:
			var sm := ShaderMaterial.new()
			sm.shader = holo_sh
			sm.set_shader_parameter("emission_boost", 3.4 if low.contains("core") or low.contains("spiral") else 2.6)
			sm.set_shader_parameter("scanline_density", 62.0)
			sm.set_shader_parameter("scanline_speed", 2.8)
			sm.set_shader_parameter("opacity", 0.78)
			mi.material_override = sm
			_holo_mats.append(sm)


func _process(delta: float) -> void:
	_time += delta
	_toggle_cooldown = maxf(0.0, _toggle_cooldown - delta)
	_spin_boost = maxf(0.0, _spin_boost - delta * 1.45)
	_glitch_timer = maxf(0.0, _glitch_timer - delta)

	var spin_spd := _base_spin_speed + _spin_boost
	for raw_cn: Variant in _core_nodes:
		if not is_instance_valid(raw_cn):
			continue
		var cn := raw_cn as Node3D
		if cn != null:
			cn.rotate_y(spin_spd * delta)
	if _ring_inner != null and is_instance_valid(_ring_inner):
		_ring_inner.rotate_y(-spin_spd * 0.78 * delta)
		_ring_inner.rotate_z(sin(_time * 0.55) * 0.10 * delta)
	if _ring_outer != null and is_instance_valid(_ring_outer):
		_ring_outer.rotate_y(spin_spd * 0.52 * delta)
		_ring_outer.rotate_x(cos(_time * 0.42) * 0.08 * delta)

	var glitch_k := clampf(_glitch_timer / 0.95, 0.0, 1.0)
	var boost_k := clampf(_spin_boost / 5.0, 0.0, 1.0)
	for sm in _holo_mats:
		sm.set_shader_parameter("glitch_intensity", glitch_k)
		sm.set_shader_parameter("spin_boost", boost_k)

	if _holo_light != null and is_instance_valid(_holo_light):
		var flicker := 1.0 + 0.08 * sin(_time * 5.2)
		if glitch_k > 0.05:
			flicker *= 0.45 + 0.95 * absf(sin(_time * 42.0))
		_holo_light.light_energy = (2.6 + boost_k * 1.6) * flicker


func _sync_holo_visuals() -> void:
	var main_col := COL_HOLO_BLUE if (landmark_kind != "recall_beacon" or beacon_warning_blue) else COL_HOLO_RED
	var core_col := COL_CORE_BLUE if (landmark_kind != "recall_beacon" or beacon_warning_blue) else COL_CORE_RED
	for sm in _holo_mats:
		sm.set_shader_parameter("holo_color", main_col)
		sm.set_shader_parameter("core_color", core_col)
	if _holo_light != null and is_instance_valid(_holo_light):
		_holo_light.light_color = main_col


## Called by Force Push/Pull near the landmark: accelerates galaxy rotation OR recalibrates the Recall Beacon.
func trigger_force_spin(impulse: float = 1.0, actor: Node = null) -> void:
	if landmark_kind == "recall_beacon":
		toggle_beacon_signal(actor)
		return
	var add_boost := clampf(absf(impulse), 0.35, 2.0) * 4.6
	_spin_boost = minf(9.0, _spin_boost + add_boost)
	if DisplayServer.get_name() != "headless":
		VfxManager.spawn_spark_burst(global_position + Vector3(0.0, 1.85, 0.0), COL_HOLO_BLUE, 10, Vector3.UP, 75.0)
		AudioManager.play_3d("force_pull", global_position + Vector3(0.0, 1.8, 0.0), -11.0, 0.08, 1.38)
	starmap_spun.emit(_spin_boost, actor)


## Called when a lightsaber blade slices across the hologram projection: causes glitch distortion + sparks.
func trigger_saber_glitch(hit_pos: Vector3 = Vector3.ZERO, actor: Node = null) -> void:
	_glitch_timer = 0.95
	_spin_boost = minf(9.0, _spin_boost + 1.8)
	var fx_pos := hit_pos if hit_pos.length_squared() > 0.01 else (global_position + Vector3(0.0, 1.85, 0.0))
	if DisplayServer.get_name() != "headless":
		var col := COL_HOLO_BLUE if (landmark_kind != "recall_beacon" or beacon_warning_blue) else COL_HOLO_RED
		VfxManager.spawn_spark_burst(fx_pos, col.lerp(Color(1.0, 0.92, 0.62), 0.45), 14, Vector3.UP, 68.0)
		AudioManager.play_3d("saber_clash", fx_pos, -10.5, 0.10, 1.42)
	starmap_glitched.emit(actor)


## Interactive Episode III Recall Beacon recalibration toggle: Red ("Return to Temple") <-> Blue ("Stay Away").
func toggle_beacon_signal(actor: Node = null) -> bool:
	if landmark_kind != "recall_beacon" or _toggle_cooldown > 0.0:
		return false
	_toggle_cooldown = 0.45
	beacon_warning_blue = not beacon_warning_blue
	_glitch_timer = 0.42
	_spin_boost = 3.2
	_sync_holo_visuals()
	var fx_pos := global_position + Vector3(0.0, 1.85, 0.0)
	if DisplayServer.get_name() != "headless":
		var col := COL_HOLO_BLUE if beacon_warning_blue else COL_HOLO_RED
		VfxManager.spawn_spark_burst(fx_pos, col, 16, Vector3.UP, 72.0)
		VfxManager.spawn_impact_flash(fx_pos, col, 4.8, 7.5, 0.22)
		AudioManager.play_3d("force_push_charge", fx_pos, -7.5, 0.04, 1.24 if beacon_warning_blue else 0.88)
	beacon_recalibrated_changed.emit(beacon_warning_blue, actor)
	return true


func get_spin_speed() -> float:
	return _base_spin_speed + _spin_boost


func is_glitching() -> bool:
	return _glitch_timer > 0.01


func is_beacon_warning_blue() -> bool:
	return beacon_warning_blue
