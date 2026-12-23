class_name BlasterBolt
extends Area3D
## DC-15S blaster bolt: bright blue HDR core, swept raycast movement (never tunnels), Jedi deflection.
##
## Collision layer 4 (bit value 8), mask 1|2|4.
## Before damaging a Jedi, calls `jedi.try_deflect_bolt(self)`:
## - "perfect": reflects straight back at the shooter's chest, 58 m/s, 120 dmg (lethal counter-shot).
## - "block":   reflects into a safe 25..55 deg off-angle cone away from the shooter (never straight back).
## - "none":    normal damage.

signal bolt_hit(collider: Node, hit_position: Vector3)
signal bolt_deflected(deflector: Node3D, perfect: bool)

const LAYER_PROJECTILE := 8
const HIT_MASK := 1 | 2 | 4
const DEFAULT_SPEED := 46.0
const DEFAULT_DAMAGE := 16.0
const DEFAULT_LIFETIME := 3.0
const PERFECT_SPEED := 58.0
const PERFECT_DAMAGE := 120.0
const BLOCK_DEFLECT_MIN_DEG := 25.0
const BLOCK_DEFLECT_MAX_DEG := 55.0
const SHOOTER_CHEST_OFFSET := Vector3(0.0, 1.25, 0.0)
const BOLT_COLOR := Color(0.32, 0.6, 1.0)
const BOLT_SHADER_PATH := "res://assets/shaders/lightsaber_blade.gdshader"
const MAX_PASS_THROUGH := 4

@export var speed: float = DEFAULT_SPEED
@export var damage: float = DEFAULT_DAMAGE
@export var lifetime: float = DEFAULT_LIFETIME
@export var bolt_color: Color = BOLT_COLOR

var direction: Vector3 = Vector3.FORWARD
var shooter: Node3D
var original_shooter: Node3D
var deflected_by: Node3D
var team: String = "trooper"
var was_deflected: bool = false
var is_perfect_deflect: bool = false

var _age: float = 0.0
var _alive: bool = true
var _exclude: Array[RID] = []
var _rng := RandomNumberGenerator.new()
var _core_material: Material
var _glow_material: Material
var _light: OmniLight3D
var _visual: Node3D


func _ready() -> void:
	collision_layer = LAYER_PROJECTILE
	collision_mask = HIT_MASK
	monitoring = false
	monitorable = true
	add_to_group("projectiles")
	add_to_group("blaster_bolts")
	_rng.randomize()
	_ensure_collision_shape()
	_build_visuals()
	if direction.length_squared() < 0.0001:
		direction = -global_basis.z
	direction = direction.normalized()
	_orient()


## Factory: creates, parents, and launches a bolt.
static func create(parent: Node, origin: Vector3, dir: Vector3, shooter_node: Node3D, team_name: String = "trooper") -> BlasterBolt:
	var bolt := BlasterBolt.new()
	parent.add_child(bolt)
	bolt.launch(origin, dir, shooter_node, team_name)
	return bolt


func launch(origin: Vector3, dir: Vector3, shooter_node: Node3D, team_name: String = "trooper") -> void:
	if is_inside_tree():
		global_position = origin
	else:
		position = origin
	direction = dir.normalized() if dir.length_squared() > 0.0001 else Vector3.FORWARD
	shooter = shooter_node
	original_shooter = shooter_node
	deflected_by = null
	team = team_name
	was_deflected = false
	is_perfect_deflect = false
	speed = DEFAULT_SPEED if speed <= 0.0 else speed
	_age = 0.0
	_alive = true
	_exclude.clear()
	var body := shooter_node as CollisionObject3D
	if body != null:
		_exclude.append(body.get_rid())
	_orient()


# ==============================================================================
# MOVEMENT (SWEPT RAYCAST)
# ==============================================================================

func _physics_process(delta: float) -> void:
	if not _alive:
		return
	_age += delta
	if _age >= lifetime:
		_expire()
		return
	var from := global_position
	var to := from + direction * speed * delta
	var world := get_world_3d()
	if world == null or world.direct_space_state == null:
		global_position = to
		return
	var space := world.direct_space_state
	var exclude: Array[RID] = _exclude.duplicate()
	exclude.append(get_rid())
	for attempt in MAX_PASS_THROUGH:
		var q := PhysicsRayQueryParameters3D.create(from, to, HIT_MASK, exclude)
		q.collide_with_areas = false
		q.collide_with_bodies = true
		var hit := space.intersect_ray(q)
		if hit.is_empty():
			break
		var col: Object = hit.get("collider", null)
		if _should_pass_through(col):
			exclude.append(hit["rid"])
			continue
		_handle_hit(col, hit["position"], hit["normal"])
		return
	global_position = to


func _should_pass_through(col: Object) -> bool:
	var c := col as CharacterBase
	if c != null:
		return c.is_dead or c.team == team
	return false


func _handle_hit(col: Object, pos: Vector3, normal: Vector3) -> void:
	var c := col as CharacterBase
	if c != null:
		if c.is_in_group("jedi") and team != "jedi":
			global_position = pos - direction * 0.05
			var res := c.try_deflect_bolt(self)
			if res == "perfect":
				deflect(compute_perfect_return_dir(pos), c, true)
				return
			if res == "block":
				deflect(compute_block_deflect_dir(pos), c, false)
				return
		var kb := direction * (6.0 if damage >= 50.0 else 1.6)
		c.set_pending_damage_kind("deflect" if was_deflected else "blaster")
		c.apply_damage(damage, shooter, pos, kb)
		VfxManager.spawn_spark_burst(pos, bolt_color.lerp(Color(1, 1, 1), 0.35), 8)
		bolt_hit.emit(c, pos)
		_expire()
		return
	var prop := col as PhysicsProp
	if prop != null:
		prop.apply_impulse(direction * 1.6, pos - prop.global_position)
		VfxManager.spawn_spark_burst(pos, Color(1.0, 0.82, 0.5), 8)
		bolt_hit.emit(prop, pos)
		_expire()
		return
	VfxManager.spawn_spark_burst(pos + normal * 0.02, Color(1.0, 0.78, 0.45), 9)
	bolt_hit.emit(col as Node, pos)
	_expire()


# ==============================================================================
# DEFLECTION
# ==============================================================================

## Direction from `from_pos` straight back to the original shooter's chest.
func compute_perfect_return_dir(from_pos: Vector3) -> Vector3:
	var target := original_shooter if original_shooter != null and is_instance_valid(original_shooter) else shooter
	if target != null and is_instance_valid(target) and target.is_inside_tree():
		var aim := target.global_position + SHOOTER_CHEST_OFFSET
		var d := aim - from_pos
		if d.length_squared() > 0.0001:
			return d.normalized()
	return -direction


## Safe held-block deflection: rotated 25..55 deg away from the shooter line (never straight back).
func compute_block_deflect_dir(from_pos: Vector3) -> Vector3:
	var to_shooter := compute_perfect_return_dir(from_pos)
	var axis := Vector3.UP if absf(to_shooter.dot(Vector3.UP)) < 0.9 else Vector3.RIGHT
	var side := 1.0 if _rng.randf() < 0.5 else -1.0
	var angle := deg_to_rad(_rng.randf_range(BLOCK_DEFLECT_MIN_DEG, BLOCK_DEFLECT_MAX_DEG))
	var d := to_shooter.rotated(axis, side * angle)
	var tilt_axis := d.cross(Vector3.UP)
	if tilt_axis.length_squared() > 0.0001:
		d = d.rotated(tilt_axis.normalized(), _rng.randf_range(-0.06, 0.2))
	d = d.normalized()
	if rad_to_deg(d.angle_to(to_shooter)) < BLOCK_DEFLECT_MIN_DEG:
		d = to_shooter.rotated(axis, side * deg_to_rad(40.0)).normalized()
	return d


## Redirects the bolt. Perfect deflects become lethal Jedi counter-shots.
func deflect(new_dir: Vector3, deflector: Node3D, perfect: bool) -> void:
	direction = new_dir.normalized() if new_dir.length_squared() > 0.0001 else -direction
	if original_shooter == null:
		original_shooter = shooter
	was_deflected = true
	is_perfect_deflect = perfect
	deflected_by = deflector
	team = "jedi"
	shooter = deflector
	_exclude.clear()
	var body := deflector as CollisionObject3D
	if body != null:
		_exclude.append(body.get_rid())
	_age = 0.0
	if is_inside_tree():
		global_position += direction * 0.3
	var pos := global_position if is_inside_tree() else position
	if perfect:
		speed = PERFECT_SPEED
		damage = PERFECT_DAMAGE
		AudioManager.play_3d("blaster_deflect_perfect", pos, -1.0)
		VfxManager.spawn_spark_burst(pos, Color(1.0, 0.82, 0.3), 16)
		VfxManager.spawn_spark_burst(pos, Color(0.4, 0.95, 1.0), 12)
		_set_color(Color(0.55, 0.85, 1.0), 1.35)
	else:
		AudioManager.play_3d("blaster_deflect", pos, -2.0)
		VfxManager.spawn_spark_burst(pos, Color(1.0, 0.86, 0.5), 10)
	_orient()
	bolt_deflected.emit(deflector, perfect)


# ==============================================================================
# VISUALS
# ==============================================================================

func _ensure_collision_shape() -> void:
	for child in get_children():
		if child is CollisionShape3D:
			return
	var cs := CollisionShape3D.new()
	cs.name = "CollisionShape3D"
	var cap := CapsuleShape3D.new()
	cap.radius = 0.04
	cap.height = 0.5
	cs.shape = cap
	cs.rotation = Vector3(PI * 0.5, 0.0, 0.0)
	add_child(cs)


func _build_visuals() -> void:
	_visual = get_node_or_null("Visual") as Node3D
	if _visual != null:
		return
	# Scene-authored bolt meshes (scenes/combat/blaster_bolt.tscn): keep them, only add the glow light.
	for child in get_children():
		if child is MeshInstance3D:
			_light = OmniLight3D.new()
			_light.name = "BoltLight"
			_light.shadow_enabled = false
			_light.omni_range = 3.2
			_light.light_energy = 1.5
			_light.light_specular = 0.65
			_light.light_volumetric_fog_energy = 1.6
			_light.light_color = bolt_color
			add_child(_light)
			return
	_visual = Node3D.new()
	_visual.name = "Visual"
	add_child(_visual)
	var shader: Shader = null
	if ResourceLoader.exists(BOLT_SHADER_PATH):
		shader = load(BOLT_SHADER_PATH) as Shader

	var core := MeshInstance3D.new()
	core.name = "Core"
	var core_mesh := CapsuleMesh.new()
	core_mesh.radius = 0.011
	core_mesh.height = 0.82
	core_mesh.radial_segments = 24
	core_mesh.rings = 6
	core.mesh = core_mesh
	core.rotation = Vector3(PI * 0.5, 0.0, 0.0)
	core.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_visual.add_child(core)

	var glow := MeshInstance3D.new()
	glow.name = "Glow"
	var glow_mesh := CapsuleMesh.new()
	glow_mesh.radius = 0.027
	glow_mesh.height = 0.98
	glow_mesh.radial_segments = 24
	glow_mesh.rings = 6
	glow.mesh = glow_mesh
	glow.rotation = Vector3(PI * 0.5, 0.0, 0.0)
	glow.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_visual.add_child(glow)

	if shader != null:
		var cm := ShaderMaterial.new()
		cm.shader = shader
		cm.set_shader_parameter("core_intensity", 8.5)
		cm.set_shader_parameter("edge_intensity", 4.4)
		cm.set_shader_parameter("flicker_amount", 0.04)
		_core_material = cm
		var gm := ShaderMaterial.new()
		gm.shader = shader
		gm.set_shader_parameter("core_intensity", 1.8)
		gm.set_shader_parameter("edge_intensity", 3.2)
		gm.set_shader_parameter("ignition", 0.5)
		gm.render_priority = -1
		_glow_material = gm
	else:
		var cs := StandardMaterial3D.new()
		cs.albedo_color = Color(0.85, 0.93, 1.0)
		cs.emission_enabled = true
		cs.emission_energy_multiplier = 9.0
		_core_material = cs
		var gs := StandardMaterial3D.new()
		gs.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		gs.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		gs.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		_glow_material = gs
	core.material_override = _core_material
	glow.material_override = _glow_material

	_light = OmniLight3D.new()
	_light.name = "BoltLight"
	_light.shadow_enabled = false
	_light.omni_range = 3.2
	_light.light_energy = 1.5
	_light.light_specular = 0.65
	_light.light_volumetric_fog_energy = 1.6
	_visual.add_child(_light)
	_set_color(bolt_color, 1.0)


func _set_color(color: Color, energy_scale: float) -> void:
	bolt_color = color
	var cm := _core_material as ShaderMaterial
	if cm != null:
		cm.set_shader_parameter("blade_color", color)
	var gm := _glow_material as ShaderMaterial
	if gm != null:
		gm.set_shader_parameter("blade_color", color)
	var cs := _core_material as StandardMaterial3D
	if cs != null:
		cs.emission = color.lerp(Color(1, 1, 1), 0.35)
	var gs := _glow_material as StandardMaterial3D
	if gs != null:
		gs.albedo_color = Color(color.r * 2.5, color.g * 2.5, color.b * 2.5, 0.45)
	if _light != null:
		_light.light_color = color
		_light.light_energy = 1.4 * energy_scale


func _orient() -> void:
	if direction.length_squared() < 0.0001:
		return
	var up := Vector3.UP if absf(direction.normalized().dot(Vector3.UP)) < 0.98 else Vector3.RIGHT
	var b := Basis.looking_at(direction, up)
	if is_inside_tree():
		global_basis = b
	else:
		basis = b


func _expire() -> void:
	if not _alive:
		return
	_alive = false
	set_physics_process(false)
	queue_free()
