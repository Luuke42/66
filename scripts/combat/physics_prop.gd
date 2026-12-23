class_name PhysicsProp
extends RigidBody3D
## Interactive Temple prop (crates, benches, debris, holo-pedestals).
##
## - Collision layer 3 (bit value 4), mask 1|2|4. Groups: "physics_prop", "cover_surface".
## - Valid cover / vault / climb surface for troopers and a Force Grab / Push / Pull target for Jedi.
## - After being Force-thrown or pushed, impacts faster than 7 m/s deal velocity-scaled damage
##   `clampf((speed - 5.0) * 16.0, 25.0, 160.0)` to enemy CharacterBase targets (+ spark burst).
## Mesh and CollisionShape3D children are authored in the prop scene; this script adds behaviour only.

signal prop_impact(target: Node, damage: float)
signal force_grab_changed(grabbed: bool)

const LAYER_PROP := 4
const PROP_COLLISION_MASK := 1 | 2 | 4
const IMPACT_MIN_SPEED := 7.0
const IMPACT_BASE_SPEED := 5.0
const IMPACT_DAMAGE_PER_MPS := 16.0
const IMPACT_MIN_DAMAGE := 25.0
const IMPACT_MAX_DAMAGE := 160.0
const THROWN_DURATION := 3.0
const FORCE_SPRING_GAIN := 7.5
const FORCE_MAX_SPEED := 18.0
const FORCE_RESPONSE := 10.0

@export var prop_id: String = ""
@export var cover_height: float = 1.0
@export var is_force_throwable: bool = true

var is_force_grabbed: bool = false
var thrower: Node = null
var force_holder: Node3D = null
var force_target_position: Vector3 = Vector3.ZERO

var _thrown_timer: float = 0.0
var _has_force_target: bool = false
var _saved_gravity_scale: float = 1.0
var _saved_angular_damp: float = 0.0
var _last_speed: float = 0.0
var _last_velocity: Vector3 = Vector3.ZERO
var _hit_bodies: Dictionary = {}
var _hit_cooldowns: Dictionary = {}
var _tumble: Vector3 = Vector3.ZERO


func _ready() -> void:
	collision_layer = LAYER_PROP
	collision_mask = PROP_COLLISION_MASK
	add_to_group("physics_prop")
	add_to_group("cover_surface")
	contact_monitor = true
	max_contacts_reported = maxi(max_contacts_reported, 6)
	continuous_cd = true
	if not body_entered.is_connected(_on_body_entered):
		body_entered.connect(_on_body_entered)


func _physics_process(delta: float) -> void:
	if _thrown_timer > 0.0:
		_thrown_timer = maxf(0.0, _thrown_timer - delta)
		if _thrown_timer <= 0.0:
			_hit_bodies.clear()
	if not _hit_cooldowns.is_empty():
		var expired: Array = []
		for k in _hit_cooldowns.keys():
			var rem := float(_hit_cooldowns[k]) - delta
			if rem <= 0.0:
				expired.append(k)
			else:
				_hit_cooldowns[k] = rem
		for ek in expired:
			_hit_cooldowns.erase(ek)
			_hit_bodies.erase(ek)
	if is_force_grabbed and force_holder != null and not is_instance_valid(force_holder):
		exit_force_grab(Vector3.ZERO)


func _integrate_forces(state: PhysicsDirectBodyState3D) -> void:
	if is_force_grabbed:
		var mass_scale := clampf(sqrt(20.0 / maxf(mass, 0.5)), 0.35, 1.2)
		var response := 1.0 - exp(-FORCE_RESPONSE * mass_scale * state.step)
		if _has_force_target:
			var desired := ((force_target_position - state.transform.origin) * (FORCE_SPRING_GAIN * mass_scale)).limit_length(FORCE_MAX_SPEED)
			state.linear_velocity = state.linear_velocity.lerp(desired, response)
		else:
			state.linear_velocity = state.linear_velocity.lerp(Vector3.ZERO, response)
		state.angular_velocity = state.angular_velocity.lerp(_tumble, 1.0 - exp(-3.0 * state.step))
	var v := state.linear_velocity
	if _thrown_timer > 0.0 or is_force_grabbed:
		var impact_speed := maxf(_last_speed, v.length())
		var impact_vel := _last_velocity if _last_speed >= v.length() else v
		if impact_speed > IMPACT_MIN_SPEED:
			for i in state.get_contact_count():
				var obj := state.get_contact_collider_object(i)
				_try_impact(obj, state.get_contact_collider_position(i), impact_speed, impact_vel)
	_last_velocity = v
	_last_speed = v.length()


func _on_body_entered(body: Node) -> void:
	if _thrown_timer <= 0.0 and not is_force_grabbed:
		return
	var b3 := body as Node3D
	var pos := global_position
	if b3 != null:
		pos = b3.global_position + Vector3.UP * 1.0
	var v := linear_velocity
	var impact_speed := maxf(_last_speed, v.length())
	_try_impact(body, pos, impact_speed, _last_velocity if _last_speed >= v.length() else v)


func _try_impact(obj: Object, pos: Vector3, impact_speed: float, impact_vel: Vector3) -> void:
	if impact_speed <= IMPACT_MIN_SPEED:
		return
	var c := obj as CharacterBase
	var attacker := force_holder if (is_force_grabbed and force_holder != null) else thrower
	if c == null or c.is_dead or c == attacker:
		return
	var thrower_char := attacker as CharacterBase
	if thrower_char != null and thrower_char.team == c.team:
		return
	var id := c.get_instance_id()
	if _hit_bodies.has(id):
		return
	_hit_bodies[id] = true
	if is_force_grabbed:
		_hit_cooldowns[id] = 0.4
	var dmg := clampf((impact_speed - IMPACT_BASE_SPEED) * IMPACT_DAMAGE_PER_MPS, IMPACT_MIN_DAMAGE, IMPACT_MAX_DAMAGE)
	var dir := impact_vel.normalized() if impact_vel.length_squared() > 0.0001 else Vector3.ZERO
	var kb := dir * minf(impact_speed * 0.6, 12.0) + Vector3.UP * 2.0
	c.set_pending_damage_kind("force")
	c.apply_damage(dmg, attacker, pos, kb)
	VfxManager.spawn_spark_burst(pos, Color(1.0, 0.8, 0.45), 16, -dir if dir.length_squared() > 0.01 else Vector3.UP, 45.0)
	AudioManager.play_3d("melee_bash", pos, -2.0)
	prop_impact.emit(c, dmg)


# ==============================================================================
# FORCE INTERACTION
# ==============================================================================

func enter_force_grab(grabber: Node3D) -> void:
	if not is_force_throwable:
		return
	if not is_force_grabbed:
		_saved_gravity_scale = gravity_scale
		_saved_angular_damp = angular_damp
	is_force_grabbed = true
	force_holder = grabber
	thrower = grabber
	_has_force_target = false
	_hit_bodies.clear()
	freeze = false
	sleeping = false
	gravity_scale = 0.0
	angular_damp = 2.0
	_tumble = Vector3(randf_range(-0.6, 0.6), randf_range(-0.9, 0.9), randf_range(-0.6, 0.6))
	linear_velocity = linear_velocity * 0.3 + Vector3.UP * 2.0
	force_grab_changed.emit(true)


func exit_force_grab(throw_vel: Vector3 = Vector3.ZERO) -> void:
	if is_force_grabbed:
		gravity_scale = _saved_gravity_scale
		angular_damp = _saved_angular_damp
	is_force_grabbed = false
	force_holder = null
	_has_force_target = false
	sleeping = false
	if throw_vel.length() > 0.1:
		linear_velocity = throw_vel
		angular_velocity = Vector3(randf_range(-4.0, 4.0), randf_range(-3.0, 3.0), randf_range(-4.0, 4.0))
		_begin_thrown(throw_vel)
	force_grab_changed.emit(false)


## Spring-damper goal while Force-grabbed (set every frame by ForceSystem).
func set_force_target_position(pos: Vector3) -> void:
	force_target_position = pos
	_has_force_target = true


## Force Push / Pull launch.
func apply_force_push(vel: Vector3, source: Node = null) -> void:
	if not is_force_throwable:
		return
	if is_force_grabbed:
		exit_force_grab(Vector3.ZERO)
	thrower = source
	freeze = false
	sleeping = false
	linear_velocity = vel
	angular_velocity = Vector3(randf_range(-5.0, 5.0), randf_range(-3.0, 3.0), randf_range(-5.0, 5.0))
	_begin_thrown(vel)


func _begin_thrown(vel: Vector3) -> void:
	_thrown_timer = THROWN_DURATION
	_hit_bodies.clear()
	_last_velocity = vel
	_last_speed = vel.length()


func is_thrown() -> bool:
	return _thrown_timer > 0.0


func get_cover_height() -> float:
	return cover_height
