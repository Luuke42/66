class_name TempleChandelier
extends Node3D
## Interactive Force-Pullable Hanging Temple Luminaire (v1.28.0 M3).
##
## Mounted high above Grand Hall, East Training, and West Sanctum combat zones.
## Jedi can Force-Pull, Force-Push, or Lightsaber-Throw the suspension chains to snap
## the massive bronze ring chandelier crashing onto 501st Clone Trooper squads below!

signal chandelier_dropped(origin: Vector3, attacker: Node)
signal chandelier_crashed(impact_pos: Vector3, hit_count: int)

const GLB_PATH := "res://assets/environment/props/temple_chandelier.glb"
const FALL_GRAVITY := 16.5
const CRASH_RADIUS := 5.6
const CRASH_DAMAGE := 125.0

enum State { HANGING, FALLING, CRASHED }

@export var floor_y: float = 0.0
@export var light_energy: float = 2.4

var state: State = State.HANGING
var _attacker: Node = null
var _fall_vel: float = 0.0
var _tilt_vel: Vector3 = Vector3.ZERO
var _visual: Node3D = null
var _lamp: OmniLight3D = null
var _rest_y: float = 7.6
var _sway_time: float = 0.0
var _sway_seed: float = 0.0


func _ready() -> void:
	add_to_group("temple_chandelier")
	add_to_group("force_pull_hazard")
	_rest_y = global_position.y
	_sway_seed = fmod(absf(float(get_instance_id()) * 0.371), TAU)
	_build_visual()


func _build_visual() -> void:
	_visual = Node3D.new()
	_visual.name = "ChandelierVisual"
	add_child(_visual)
	if ResourceLoader.exists(GLB_PATH):
		var packed := load(GLB_PATH) as PackedScene
		if packed != null:
			var inst := packed.instantiate() as Node3D
			if inst != null:
				_visual.add_child(inst)
	if DisplayServer.get_name() != "headless":
		_lamp = OmniLight3D.new()
		_lamp.name = "ChandelierLamp"
		_lamp.position = Vector3(0.0, -0.45, 0.0)
		_lamp.light_color = Color(1.0, 0.78, 0.44)
		_lamp.light_energy = light_energy
		_lamp.omni_range = 15.0
		_lamp.shadow_enabled = false
		_visual.add_child(_lamp)


func is_hanging() -> bool:
	return state == State.HANGING


func is_crashed() -> bool:
	return state == State.CRASHED


func get_state_name() -> String:
	match state:
		State.HANGING: return "hanging"
		State.FALLING: return "falling"
		_: return "crashed"


## Snaps the bronze suspension chains and drops the chandelier into the arena below.
func trigger_drop(attacker: Node = null) -> bool:
	if state != State.HANGING:
		return false
	state = State.FALLING
	_attacker = attacker if is_instance_valid(attacker) else null
	_fall_vel = -1.8
	_tilt_vel = Vector3(randf_range(-0.9, 0.9), randf_range(-1.4, 1.4), randf_range(-0.9, 0.9))
	var snap_pos := global_position + Vector3.UP * 2.6
	VfxManager.spawn_spark_burst(snap_pos, Color(1.0, 0.82, 0.42), 20, Vector3.DOWN, 52.0)
	AudioManager.play_3d("prop_shatter", snap_pos, -1.0, 0.06)
	chandelier_dropped.emit(global_position, attacker)
	return true


func _physics_process(delta: float) -> void:
	if state == State.HANGING:
		_sway_time += delta
		if is_instance_valid(_visual):
			_visual.rotation.z = sin(_sway_time * 0.85 + _sway_seed) * 0.014
			_visual.rotation.x = cos(_sway_time * 0.62 + _sway_seed) * 0.010
		return
	if state == State.FALLING:
		_fall_vel -= FALL_GRAVITY * delta
		global_position.y += _fall_vel * delta
		if is_instance_valid(_visual):
			_visual.rotation += _tilt_vel * delta
		if global_position.y <= floor_y + 0.52:
			global_position.y = floor_y + 0.52
			_detonate_crash()


func _detonate_crash() -> void:
	state = State.CRASHED
	if is_instance_valid(_visual):
		_visual.rotation = Vector3(deg_to_rad(11.0), _visual.rotation.y, deg_to_rad(-8.0))
	if is_instance_valid(_lamp):
		_lamp.light_energy = light_energy * 0.22
		_lamp.light_color = Color(1.0, 0.48, 0.16)
	var impact_pos := Vector3(global_position.x, floor_y + 0.25, global_position.z)
	AudioManager.play_3d("force_slam_boom", impact_pos, -0.5, 0.05)
	if AudioManager.has_method("report_noise"):
		AudioManager.report_noise(impact_pos, 48.0, "neutral")
	VfxManager.spawn_force_ring(impact_pos, Vector3.UP, CRASH_RADIUS * 1.05)
	VfxManager.spawn_impact_flash(impact_pos + Vector3.UP * 0.35, Color(1.0, 0.72, 0.30), 8.5, 8.2, 0.28)
	VfxManager.spawn_spark_burst(impact_pos + Vector3.UP * 0.25, Color(1.0, 0.78, 0.36), 30, Vector3.UP, 76.0)
	if is_inside_tree():
		RobeClothModifier.broadcast_force_gust(get_tree(), impact_pos, Vector3.UP, 20.0, CRASH_RADIUS + 4.0)

	# Add a solid cover collider for the fallen bronze wreckage
	var wreck_col := StaticBody3D.new()
	wreck_col.name = "FallenChandelierCollider"
	wreck_col.collision_layer = 1
	wreck_col.collision_mask = 0
	wreck_col.add_to_group("cover_surface")
	var cs := CollisionShape3D.new()
	var cyl := CylinderShape3D.new()
	cyl.radius = 1.65
	cyl.height = 0.75
	cs.shape = cyl
	wreck_col.add_child(cs)
	add_child(wreck_col)

	var hits := 0
	if is_inside_tree():
		var r2 := CRASH_RADIUS * CRASH_RADIUS
		var attacker_valid: Node = _attacker if is_instance_valid(_attacker) else null
		var attacker_char: CharacterBase = attacker_valid as CharacterBase if attacker_valid != null else null
		for raw_n: Variant in get_tree().get_nodes_in_group("character"):
			if not is_instance_valid(raw_n):
				continue
			var c := raw_n as CharacterBase
			if c == null or c.is_dead:
				continue
			if attacker_char != null and c == attacker_char:
				continue
			var diff := c.global_position - impact_pos
			var flat_d2 := diff.x * diff.x + diff.z * diff.z
			if flat_d2 > r2 or absf(diff.y) > 3.2:
				continue
			var d := sqrt(flat_d2)
			var falloff := clampf(1.0 - (d / CRASH_RADIUS) * 0.55, 0.45, 1.0)
			var away := Vector3(diff.x, 0.0, diff.z).normalized() if d > 0.05 else Vector3.FORWARD
			var launch := away * (10.5 * falloff) + Vector3.UP * (5.2 * falloff)
			c.set_pending_damage_kind("force")
			c.set_pending_hit_context("heavy", away)
			c.apply_damage(CRASH_DAMAGE * falloff, attacker_valid, c.get_chest_position(), launch)
			if is_instance_valid(c) and not c.is_dead and c.has_method("launch_as_thrown"):
				c.launch_as_thrown(launch, attacker_valid)
			hits += 1
	chandelier_crashed.emit(impact_pos, hits)
