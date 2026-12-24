class_name ForcePushChargeAura
extends Node3D
## Self-updating palm gather glow shown while charging a Force Push (flatscreen & VR).

const SPARK_SHADER_PATH := "res://assets/shaders/soft_spark_particle.gdshader"
const RING_SHADER_PATH := "res://assets/shaders/force_distortion.gdshader"

var _charge_ratio: float = 0.0
var _time: float = 0.0
var _orb: MeshInstance3D = null
var _ring: MeshInstance3D = null
var _ring_mat: ShaderMaterial = null
var _light: OmniLight3D = null


func _ready() -> void:
	name = "ForcePushChargeAura"
	_orb = MeshInstance3D.new()
	_orb.name = "ChargeOrb"
	_orb.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var oq := QuadMesh.new()
	oq.size = Vector2(1.0, 1.0)
	if ResourceLoader.exists(SPARK_SHADER_PATH):
		var sm := ShaderMaterial.new()
		sm.shader = load(SPARK_SHADER_PATH)
		sm.set_shader_parameter("core_intensity", 5.8)
		sm.set_shader_parameter("halo_softness", 2.9)
		oq.material = sm
	else:
		var m := StandardMaterial3D.new()
		m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		m.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		m.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
		m.albedo_color = Color(0.55, 0.90, 1.0, 0.9)
		oq.material = m
	_orb.mesh = oq
	_orb.scale = Vector3.ONE * 0.14
	add_child(_orb)

	if ResourceLoader.exists(RING_SHADER_PATH):
		_ring = MeshInstance3D.new()
		_ring.name = "ChargeRing"
		_ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var rq := QuadMesh.new()
		rq.size = Vector2(1.0, 1.0)
		_ring.mesh = rq
		_ring_mat = ShaderMaterial.new()
		_ring_mat.shader = load(RING_SHADER_PATH)
		_ring_mat.set_shader_parameter("tint_color", Color(0.42, 0.86, 1.0, 1.0))
		_ring_mat.set_shader_parameter("strength", 1.1)
		_ring_mat.set_shader_parameter("fade", 0.55)
		_ring.material_override = _ring_mat
		_ring.scale = Vector3.ONE * 0.45
		add_child(_ring)

	_light = OmniLight3D.new()
	_light.name = "ChargeLight"
	_light.light_color = Color(0.48, 0.86, 1.0)
	_light.light_energy = 0.7
	_light.omni_range = 2.8
	_light.omni_attenuation = 1.35
	_light.shadow_enabled = false
	add_child(_light)


func set_charge(ratio: float) -> void:
	_charge_ratio = clampf(ratio, 0.0, 1.0)


func _process(delta: float) -> void:
	_time += delta
	var pulse := 1.0 + sin(_time * (8.0 + 14.0 * _charge_ratio)) * (0.08 + 0.09 * _charge_ratio)
	if _orb != null and is_instance_valid(_orb):
		var s := lerpf(0.14, 0.44, _charge_ratio) * pulse
		_orb.scale = Vector3.ONE * s
	if _ring != null and is_instance_valid(_ring):
		var vp := get_viewport()
		var cam := vp.get_camera_3d() if vp != null else null
		if cam != null and cam.is_inside_tree():
			var to_cam := cam.global_position - global_position
			if to_cam.length_squared() > 0.0001:
				var up := Vector3.UP if absf(to_cam.normalized().dot(Vector3.UP)) < 0.96 else Vector3.RIGHT
				_ring.look_at(cam.global_position, up)
		var cycle := fmod(_time * (1.5 + 1.8 * _charge_ratio), 1.0)
		var rs := lerpf(0.72, 0.16, cycle) * lerpf(0.65, 1.18, _charge_ratio)
		_ring.scale = Vector3(rs, rs, 1.0)
		if _ring_mat != null:
			_ring_mat.set_shader_parameter("strength", lerpf(0.75, 1.65, _charge_ratio))
			_ring_mat.set_shader_parameter("fade", sin(cycle * PI) * lerpf(0.45, 0.92, _charge_ratio))
	if _light != null and is_instance_valid(_light):
		_light.light_energy = lerpf(0.6, 3.2, _charge_ratio) * pulse
		_light.omni_range = lerpf(2.6, 5.6, _charge_ratio)
