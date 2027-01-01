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
signal prop_shattered(origin: Vector3, debris: Array)

const LAYER_PROP := 4
const PROP_COLLISION_MASK := 1 | 2 | 4
const IMPACT_MIN_SPEED := 7.0
const IMPACT_BASE_SPEED := 5.0
const IMPACT_DAMAGE_PER_MPS := 16.0
const IMPACT_MIN_DAMAGE := 25.0
const IMPACT_MAX_DAMAGE := 160.0
const PRIMED_DETONATE_SPEED := 3.5
const CRUSH_PRIME_THRESHOLD := 0.55
const CRUSH_SHRAPNEL_DAMAGE := 36.0
const CRUSH_SHRAPNEL_RADIUS := 4.5
const THROWN_DURATION := 3.0
const FORCE_SPRING_GAIN := 7.5
const FORCE_MAX_SPEED := 18.0
const FORCE_RESPONSE := 10.0
const SHATTER_WALL_SPEED := 10.5
const MAX_ACTIVE_DEBRIS_PC := 24
const MAX_ACTIVE_DEBRIS_MOBILE := 10
const DEBRIS_LIFETIME_SEC := 9.5

static var _active_debris_chunks: Array = []

@export var prop_id: String = ""
@export var cover_height: float = 1.0
@export var is_force_throwable: bool = true
@export var destructible: bool = true
@export var prop_max_hp: float = 65.0
@export var is_debris_chunk: bool = false
@export var is_explosive: bool = false
@export var explosion_radius: float = 6.2
@export var explosion_damage: float = 135.0

var prop_hp: float = 65.0
var is_shattered: bool = false
var is_exploded: bool = false
var is_primed_bomb: bool = false
var crush_progress: float = 0.0
var _debris_age: float = 0.0

var is_force_grabbed: bool = false
var thrower: Node = null
var force_holder: Node3D = null
var force_target_position: Vector3 = Vector3.ZERO

var _thrown_timer: float = 0.0
var _thrown_elapsed: float = 0.0
var _has_force_target: bool = false
var _saved_gravity_scale: float = 1.0
var _saved_angular_damp: float = 0.0
var _last_speed: float = 0.0
var _last_velocity: Vector3 = Vector3.ZERO
var _hit_bodies: Dictionary = {}
var _hit_cooldowns: Dictionary = {}
var _tumble: Vector3 = Vector3.ZERO

var _curve_target: Node3D = null
var _curve_strength: float = 0.0
var _curve_timer: float = 0.0

var _hazard_light: OmniLight3D = null
var _hazard_pulse_t: float = 0.0
var _hazard_emissive_mats: Array[BaseMaterial3D] = []
var _hazard_visuals_ready: bool = false
var _crush_fx_light: OmniLight3D = null
var _crush_spark_cd: float = 0.0
var _crush_jitter_t: float = 0.0
var _primed_cue_played: bool = false
var _visual_anchor_cached: Node3D = null
var _visual_anchor_base_pos: Vector3 = Vector3.ZERO
var _visual_anchor_captured: bool = false


func _ready() -> void:
	prop_hp = prop_max_hp
	collision_layer = LAYER_PROP
	collision_mask = PROP_COLLISION_MASK
	add_to_group("physics_prop")
	if not is_debris_chunk:
		add_to_group("cover_surface")
	else:
		add_to_group("debris_chunk")
	contact_monitor = true
	max_contacts_reported = maxi(max_contacts_reported, 6)
	continuous_cd = true
	if not body_entered.is_connected(_on_body_entered):
		body_entered.connect(_on_body_entered)
	if is_explosive and DisplayServer.get_name() != "headless":
		call_deferred("_ensure_explosive_hazard_visuals")


static func _valid_node(n: Variant) -> Node:
	if n != null and is_instance_valid(n) and n is Node:
		return n as Node
	return null


func _is_mp_online() -> bool:
	if NetworkManager == null:
		return false
	if NetworkManager.has_method("is_multiplayer"):
		return NetworkManager.call("is_multiplayer") == true
	return NetworkManager.is_online == true


func _physics_process(delta: float) -> void:
	if thrower != null and not is_instance_valid(thrower):
		thrower = null
	if _thrown_timer > 0.0:
		_thrown_timer = maxf(0.0, _thrown_timer - delta)
		_thrown_elapsed += delta
		if _thrown_timer <= 0.0:
			_hit_bodies.clear()
			_curve_target = null
			_curve_timer = 0.0
			if not is_force_grabbed:
				thrower = null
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
	if is_explosive and not is_exploded and not is_shattered and DisplayServer.get_name() != "headless":
		if not _hazard_visuals_ready:
			_ensure_explosive_hazard_visuals()
		_tick_explosive_hazard_visuals(delta)
	if not is_force_grabbed and crush_progress > 0.0:
		crush_progress = maxf(0.0, crush_progress - delta * 2.5)
		_update_crush_visuals(delta)
	if is_debris_chunk and not is_force_grabbed and _thrown_timer <= 0.0:
		_debris_age += delta
		if _debris_age >= DEBRIS_LIFETIME_SEC:
			_active_debris_chunks.erase(self)
			queue_free()


func _integrate_forces(state: PhysicsDirectBodyState3D) -> void:
	if is_force_grabbed:
		var mass_scale := clampf(sqrt(20.0 / maxf(mass, 0.5)), 0.35, 1.2)
		if prop_id == "clone_field_barricade":
			mass_scale = maxf(mass_scale, 0.85)
		var response := 1.0 - exp(-FORCE_RESPONSE * mass_scale * state.step)
		if _has_force_target:
			var desired := ((force_target_position - state.transform.origin) * (FORCE_SPRING_GAIN * mass_scale)).limit_length(FORCE_MAX_SPEED)
			state.linear_velocity = state.linear_velocity.lerp(desired, response)
		else:
			state.linear_velocity = state.linear_velocity.lerp(Vector3.ZERO, response)
		state.angular_velocity = state.angular_velocity.lerp(_tumble, 1.0 - exp(-3.0 * state.step))
	elif _thrown_timer > 0.0 and _curve_timer > 0.0 and _curve_target != null:
		_apply_curve_assist_steer(state)
	var v := state.linear_velocity
	var cur_speed := v.length()
	var impact_speed := maxf(_last_speed, cur_speed)
	var impact_vel := _last_velocity if _last_speed >= cur_speed else v
	if _thrown_timer > 0.0 or is_force_grabbed:
		if is_explosive and is_primed_bomb and not is_force_grabbed and not is_exploded and impact_speed >= PRIMED_DETONATE_SPEED:
			var safe_thrower: Node = _valid_node(thrower)
			for i in state.get_contact_count():
				var c_obj_raw: Variant = state.get_contact_collider_object(i)
				if _thrown_elapsed < 0.08 and safe_thrower != null and is_instance_valid(c_obj_raw) and c_obj_raw == safe_thrower:
					continue
				call_deferred("detonate_power_cell", state.get_contact_collider_position(i), safe_thrower)
				break
		if impact_speed > IMPACT_MIN_SPEED:
			for i in state.get_contact_count():
				var obj_raw: Variant = state.get_contact_collider_object(i)
				if is_instance_valid(obj_raw):
					_try_impact(obj_raw as Object, state.get_contact_collider_position(i), impact_speed, impact_vel)
	elif is_explosive and not is_exploded and not is_shattered:
		for i in state.get_contact_count():
			var striker_raw: Variant = state.get_contact_collider_object(i)
			if is_instance_valid(striker_raw) and _check_stationary_explosive_strike(striker_raw as Object, v):
				break
	_last_velocity = v
	_last_speed = cur_speed


func _apply_curve_assist_steer(state: PhysicsDirectBodyState3D) -> void:
	_curve_timer = maxf(0.0, _curve_timer - state.step)
	if not is_instance_valid(_curve_target) or not _curve_target.is_inside_tree():
		_curve_target = null
		_curve_timer = 0.0
		return
	var target_char := _curve_target as CharacterBase
	if target_char != null and target_char.is_dead:
		_curve_target = null
		_curve_timer = 0.0
		return
	var target_prop := _curve_target as PhysicsProp
	if target_prop != null and (target_prop.is_shattered or target_prop.is_exploded):
		_curve_target = null
		_curve_timer = 0.0
		return
	var v := state.linear_velocity
	var spd := v.length()
	if spd < 4.0:
		return
	var target_pos := target_char.get_chest_position() if target_char != null else _curve_target.global_position
	var to_t := target_pos - state.transform.origin
	var dist := to_t.length()
	if dist < 0.55 or dist > 32.0:
		return
	var cur_dir := v / spd
	var raw_dir := to_t / dist
	if raw_dir.dot(cur_dir) < 0.32:
		return
	var t_rem := clampf(dist / spd, 0.0, 0.45)
	var grav_comp := 0.5 * 9.8 * maxf(gravity_scale, 0.0) * t_rem * t_rem * 0.65
	var aim_pos := target_pos + Vector3.UP * minf(grav_comp, 2.2)
	var goal_dir := (aim_pos - state.transform.origin).normalized()
	var turn_rate := lerpf(2.8, 7.2, _curve_strength)
	var blend := 1.0 - exp(-turn_rate * state.step)
	var steered_dir := cur_dir.lerp(goal_dir, blend).normalized()
	state.linear_velocity = steered_dir * spd


## Enables gentle mid-flight homing steer toward `target_node` after a magnetic Force whip-throw.
func set_curve_assist(target_node: Node3D, strength: float = 0.55, duration: float = 0.30) -> void:
	_curve_target = target_node if is_instance_valid(target_node) else null
	_curve_strength = clampf(strength, 0.0, 1.0)
	_curve_timer = maxf(0.0, duration)


func _on_body_entered(body: Node) -> void:
	if is_exploded or is_shattered:
		return
	var body_valid := is_instance_valid(body)
	var v := linear_velocity
	var impact_speed := maxf(_last_speed, v.length())
	if is_explosive and is_primed_bomb and not is_force_grabbed:
		var safe_thrower: Node = _valid_node(thrower)
		if not (_thrown_elapsed < 0.08 and safe_thrower != null and body_valid and body == safe_thrower) and impact_speed >= PRIMED_DETONATE_SPEED:
			call_deferred("detonate_power_cell", global_position, safe_thrower)
			return
	if _thrown_timer <= 0.0 and not is_force_grabbed:
		if is_explosive and body_valid:
			_check_stationary_explosive_strike(body, v)
		return
	var b3: Node3D = body as Node3D if (body_valid and body is Node3D) else null
	var pos := global_position
	if b3 != null:
		pos = b3.global_position + Vector3.UP * 1.0
	if body_valid:
		_try_impact(body, pos, impact_speed, _last_velocity if _last_speed >= v.length() else v)
	if destructible and not is_debris_chunk and not is_shattered and _thrown_timer > 0.0:
		var break_speed := (PRIMED_DETONATE_SPEED if is_primed_bomb else 8.5) if is_explosive else SHATTER_WALL_SPEED
		if impact_speed >= break_speed:
			call_deferred("take_prop_damage", prop_max_hp, global_position, _last_velocity * 0.45)


func _check_stationary_explosive_strike(striker: Object, self_vel: Vector3) -> bool:
	if not is_explosive or is_exploded or is_shattered or striker == null or not is_instance_valid(striker) or striker == self:
		return false
	var striker_vel := Vector3.ZERO
	var attacker: Node = null
	var valid_striker := false
	if striker is PhysicsProp:
		var sp := striker as PhysicsProp
		var sp_vel := sp._last_velocity if sp._last_speed > sp.linear_velocity.length() else sp.linear_velocity
		striker_vel = sp_vel
		var sp_holder: Node = _valid_node(sp.force_holder)
		attacker = sp_holder if (sp.is_force_grabbed and sp_holder != null) else _valid_node(sp.thrower)
		valid_striker = sp.is_thrown() or sp.is_force_grabbed or sp_vel.length() >= IMPACT_MIN_SPEED
	elif striker is CharacterBase:
		var sc := striker as CharacterBase
		striker_vel = sc.velocity
		var sc_holder: Node = _valid_node(sc.force_holder)
		attacker = sc_holder if (sc.is_force_grabbed and sc_holder != null) else _valid_node(sc.thrower)
		valid_striker = sc.is_thrown() or sc.is_ragdoll_active() or sc.is_force_grabbed or attacker != null
	elif striker is RigidBody3D:
		var rb := striker as RigidBody3D
		striker_vel = rb.linear_velocity
		var owner_char := _find_owning_character(rb)
		if owner_char != null:
			var oc_holder: Node = _valid_node(owner_char.force_holder)
			attacker = oc_holder if (owner_char.is_force_grabbed and oc_holder != null) else _valid_node(owner_char.thrower)
			valid_striker = true
		elif striker_vel.length() >= IMPACT_MIN_SPEED:
			valid_striker = true
	if not valid_striker:
		return false
	var rel_speed := (striker_vel - self_vel).length()
	if rel_speed < IMPACT_MIN_SPEED:
		return false
	if attacker != null:
		thrower = attacker
	call_deferred("detonate_power_cell", global_position, _valid_node(thrower))
	return true


func _find_owning_character(node: Node) -> CharacterBase:
	var cur: Node = node
	var depth := 0
	while cur != null and is_instance_valid(cur) and depth < 10:
		if cur is CharacterBase:
			return cur as CharacterBase
		cur = cur.get_parent()
		depth += 1
	return null


func _try_impact(obj: Object, pos: Vector3, impact_speed: float, impact_vel: Vector3) -> void:
	if impact_speed <= IMPACT_MIN_SPEED or obj == null or not is_instance_valid(obj):
		return
	var valid_holder: Node = _valid_node(force_holder)
	var attacker: Node = valid_holder if (is_force_grabbed and valid_holder != null) else _valid_node(thrower)
	# Chain-detonate stationary or moving explosive power cells struck at >= 7.0 m/s!
	if obj is PhysicsProp:
		var other_prop := obj as PhysicsProp
		if other_prop != self and other_prop.is_explosive and not other_prop.is_exploded and not other_prop.is_shattered:
			other_prop.thrower = attacker
			other_prop.call_deferred("detonate_power_cell", pos, attacker)
		return
	var c := obj as CharacterBase
	if c == null or c.is_dead or (attacker != null and c == attacker):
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
# FORCE INTERACTION, TELEKINETIC CRUSH & COVER-RIPPING
# ==============================================================================

func enter_force_grab(grabber: Node3D) -> void:
	if not is_force_throwable:
		return
	var safe_grabber: Node3D = _valid_node(grabber) as Node3D
	if not is_force_grabbed:
		_saved_gravity_scale = gravity_scale
		_saved_angular_damp = angular_damp
	is_force_grabbed = true
	force_holder = safe_grabber
	thrower = safe_grabber
	_thrown_timer = 0.0
	_thrown_elapsed = 0.0
	_curve_target = null
	_curve_timer = 0.0
	_curve_strength = 0.0
	crush_progress = 0.0
	_has_force_target = false
	_hit_bodies.clear()
	freeze = false
	sleeping = false
	gravity_scale = 0.0
	angular_damp = 2.0
	_tumble = Vector3(randf_range(-0.6, 0.6), randf_range(-0.9, 0.9), randf_range(-0.6, 0.6))
	linear_velocity = linear_velocity * 0.3 + Vector3.UP * 2.0
	if is_in_group("cover_surface"):
		var rip_dir := (safe_grabber.global_position - global_position) if safe_grabber != null else Vector3.UP
		notify_cover_ripped(safe_grabber, rip_dir)
	force_grab_changed.emit(true)


func exit_force_grab(throw_vel: Vector3 = Vector3.ZERO) -> void:
	if is_force_grabbed:
		gravity_scale = _saved_gravity_scale
		angular_damp = _saved_angular_damp
	is_force_grabbed = false
	force_holder = null
	_has_force_target = false
	sleeping = false
	_reset_visual_jitter()
	if _crush_fx_light != null and is_instance_valid(_crush_fx_light):
		_crush_fx_light.visible = false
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
	var safe_src: Node = _valid_node(source)
	thrower = safe_src
	freeze = false
	sleeping = false
	linear_velocity = vel
	angular_velocity = Vector3(randf_range(-5.0, 5.0), randf_range(-3.0, 3.0), randf_range(-5.0, 5.0))
	_begin_thrown(vel)
	if is_in_group("cover_surface"):
		notify_cover_ripped(safe_src as Node3D, vel)


## Kinetic knockover triggered when a thrown/ragdolling trooper crashes into this prop.
## Tips the object realistically with mass-scaled linear momentum + toppling torque, wakes sleeping
## bodies, rips cover from hiding troopers, and triggers droid reactions.
func knock_over_by_impact(impact_vel: Vector3, hit_pos: Vector3, source: Node = null) -> bool:
	if is_shattered or is_exploded or not is_force_throwable:
		return false
	if is_force_grabbed:
		exit_force_grab(Vector3.ZERO)
	var spd := impact_vel.length()
	if spd < 1.5:
		return false
	var dir := impact_vel / spd
	var horiz_dir := Vector3(dir.x, 0.0, dir.z)
	if horiz_dir.length_squared() < 0.0004:
		var from_hit := global_position - hit_pos
		from_hit.y = 0.0
		horiz_dir = from_hit.normalized() if from_hit.length_squared() > 0.0004 else Vector3.FORWARD
	else:
		horiz_dir = horiz_dir.normalized()

	var safe_src: Node = _valid_node(source)
	if safe_src != null:
		thrower = safe_src
	freeze = false
	sleeping = false
	var mass_factor := clampf(sqrt(22.0 / maxf(mass, 1.0)), 0.45, 1.15)
	var push_spd := clampf(spd * 0.56 * mass_factor, 4.0, 12.5)
	var up_lift := clampf(1.8 + spd * 0.12, 1.8, 3.4) * clampf(mass_factor, 0.65, 1.1)
	var out_vel := horiz_dir * push_spd + Vector3.UP * up_lift
	var topple_axis := Vector3.UP.cross(horiz_dir)
	var topple_dir := topple_axis.normalized() if topple_axis.length_squared() > 0.001 else Vector3.RIGHT
	var spin_mag := clampf(3.8 + spd * 0.28, 3.8, 8.2) * clampf(mass_factor, 0.60, 1.15)
	var out_ang := topple_dir * spin_mag + Vector3(0.0, randf_range(-2.2, 2.2), 0.0)

	linear_velocity = linear_velocity * 0.25 + out_vel
	angular_velocity = angular_velocity * 0.25 + out_ang
	_thrown_timer = maxf(_thrown_timer, 1.8)
	_thrown_elapsed = 0.0
	_hit_bodies.clear()
	_last_velocity = linear_velocity
	_last_speed = linear_velocity.length()

	if has_meta("temple_astromech"):
		var dr: Variant = get_meta("temple_astromech")
		if is_instance_valid(dr) and dr.has_method("on_force_pushed"):
			dr.call("on_force_pushed", out_vel, safe_src)
	if has_meta("ambient_star_wars_droid"):
		var swdr: Variant = get_meta("ambient_star_wars_droid")
		if is_instance_valid(swdr) and swdr.has_method("on_force_pushed"):
			swdr.call("on_force_pushed", out_vel, safe_src)
	if is_in_group("cover_surface"):
		notify_cover_ripped(safe_src as Node3D, out_vel)
	VfxManager.spawn_spark_burst(hit_pos, Color(0.95, 0.85, 0.58), 10, -horiz_dir, 52.0)
	AudioManager.play_3d("melee_bash", global_position, -4.5, 0.08, clampf(1.08 - mass * 0.004, 0.72, 1.12))
	if _is_mp_online() and NetworkManager.has_method("broadcast_prop_telekinesis_state"):
		if NetworkManager.is_authority():
			NetworkManager.broadcast_prop_telekinesis_state(self, "push", safe_src as Node3D, global_position, out_vel, global_rotation, crush_progress)
	return true


## Telekinetic Crush progress driver (0..1):
## - Explosive power cells prime at >= 0.55 (touch-detonate >= 3.5 m/s) and airburst at >= 0.99.
## - Destructible crates implode via shatter_prop() at >= 0.99 dealing radial shrapnel damage (36 dmg, 4.5 m).
## Returns true when the prop detonated or imploded this tick.
func apply_crush_progress(progress: float, crusher: Node3D, dt: float) -> bool:
	if is_shattered or is_exploded:
		return true
	var safe_crusher: Node3D = _valid_node(crusher) as Node3D
	crush_progress = clampf(progress, 0.0, 1.0)
	if safe_crusher != null:
		thrower = safe_crusher
	_update_crush_visuals(dt)

	if is_explosive:
		if crush_progress >= CRUSH_PRIME_THRESHOLD and not is_primed_bomb:
			is_primed_bomb = true
			if not _primed_cue_played:
				_primed_cue_played = true
				AudioManager.play_3d("force_slam_boom", global_position, -7.5, 0.05, 0.72)
				VfxManager.spawn_spark_burst(global_position + Vector3.UP * 0.45, Color(1.0, 0.58, 0.16), 14, Vector3.UP, 82.0)
		if crush_progress >= 0.99:
			detonate_power_cell(global_position, safe_crusher)
			return true
	elif destructible and not is_debris_chunk:
		if crush_progress >= 0.99:
			_apply_crush_shrapnel_burst(safe_crusher)
			shatter_prop(global_position, Vector3.UP * 11.0)
			return true
	return false


## Compatibility alias for apply_crush_progress().
func set_crush_prime(ratio: float, primer: Node3D) -> bool:
	return apply_crush_progress(ratio, primer, 0.016)


func _apply_crush_shrapnel_burst(crusher: Node3D) -> void:
	if not is_inside_tree():
		return
	var safe_crusher: Node3D = _valid_node(crusher) as Node3D
	var origin := global_position
	var crusher_team: String = str(safe_crusher.get("team")) if (safe_crusher != null and "team" in safe_crusher) else "jedi"
	var r2 := CRUSH_SHRAPNEL_RADIUS * CRUSH_SHRAPNEL_RADIUS
	VfxManager.spawn_impact_flash(origin + Vector3.UP * 0.35, Color(0.65, 0.90, 1.0), 7.5, 7.0, 0.22)
	VfxManager.spawn_spark_burst(origin + Vector3.UP * 0.35, Color(1.0, 0.80, 0.42), 28, Vector3.UP, 88.0)
	if VfxManager.has_method("spawn_surface_shockwave"):
		VfxManager.call("spawn_surface_shockwave", origin + Vector3.UP * 0.15, Vector3.UP, CRUSH_SHRAPNEL_RADIUS * 0.85, Color(0.58, 0.88, 1.0))
	for raw_n: Variant in get_tree().get_nodes_in_group("character"):
		if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
			continue
		var c := raw_n as CharacterBase
		if c.is_dead or (safe_crusher != null and c == safe_crusher):
			continue
		if c.team == crusher_team:
			continue
		var diff := c.get_chest_position() - origin
		var d2 := diff.length_squared()
		if d2 > r2:
			continue
		var d := sqrt(d2)
		var falloff := clampf(1.0 - (d / CRUSH_SHRAPNEL_RADIUS) * 0.45, 0.55, 1.0)
		var flat := Vector3(diff.x, 0.0, diff.z)
		var away := flat.normalized() if flat.length_squared() > 0.0001 else Vector3.FORWARD
		var kb := away * (9.5 * falloff) + Vector3.UP * (3.2 * falloff)
		c.set_pending_damage_kind("force")
		c.apply_damage(CRUSH_SHRAPNEL_DAMAGE * falloff, safe_crusher, c.get_chest_position(), kb)
		if c.has_method("apply_stagger"):
			c.call("apply_stagger", 2, 0.85, away)


## Notifies any enemy troopers taking cover behind this prop that their cover has been ripped/destroyed.
## Returns an Array of newly exposed troopers.
func notify_cover_ripped(ripper: Node3D, rip_dir: Vector3 = Vector3.ZERO) -> Array:
	var exposed: Array = []
	if not is_inside_tree() or not is_in_group("cover_surface"):
		return exposed
	var safe_ripper: Node3D = _valid_node(ripper) as Node3D
	var ripper_team: String = str(safe_ripper.get("team")) if (safe_ripper != null and "team" in safe_ripper) else "jedi"
	var safe_rip := rip_dir.normalized() if rip_dir.length_squared() > 0.001 else (
		(safe_ripper.global_position - global_position).normalized() if safe_ripper != null else Vector3.UP
	)
	var origin := global_position
	var to_ripper_flat := Vector3.ZERO
	if safe_ripper != null:
		var tr_v := safe_ripper.global_position - origin
		tr_v.y = 0.0
		if tr_v.length_squared() > 0.001:
			to_ripper_flat = tr_v.normalized()

	for raw_n: Variant in get_tree().get_nodes_in_group("trooper"):
		if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
			continue
		var t := raw_n as CharacterBase
		if t.is_dead:
			continue
		if t.team == ripper_team or t.is_force_grabbed or t.is_force_held:
			continue
		var cs_v: Variant = t.get("cover_system")
		var cs: Object = (cs_v as Object) if is_instance_valid(cs_v) else null
		var in_cov: bool = cs != null and cs.get("in_cover") == true
		var cov_col: Variant = cs.get("cover_collider") if in_cov else null
		var same_collider: bool = in_cov and is_instance_valid(cov_col) and (cov_col == self)
		var dist := t.global_position.distance_to(origin)
		var behind_cover := false
		if dist <= 1.85 and to_ripper_flat.length_squared() > 0.001:
			var prop_to_t := t.global_position - origin
			prop_to_t.y = 0.0
			if prop_to_t.length_squared() > 0.001:
				behind_cover = prop_to_t.normalized().dot(-to_ripper_flat) > 0.15
		if not same_collider and not (in_cov and dist <= 2.1) and not behind_cover:
			continue

		if in_cov and cs != null and cs.has_method("exit_cover"):
			cs.call("exit_cover", "cover_ripped")
		var away := t.global_position - origin
		away.y = 0.0
		away = away.normalized() if away.length_squared() > 0.001 else -safe_rip
		if t.has_method("ai_panic_stumble"):
			t.call("ai_panic_stumble", away)
		else:
			t.stun_timer = maxf(t.stun_timer, 1.05)
			t.velocity = away * 3.0 + Vector3.UP * 1.15
		if t.has_method("apply_stagger"):
			t.call("apply_stagger", 2, 1.05, away)
		var ai_node: Node = t.get_node_or_null("TrooperAI")
		if ai_node != null and is_instance_valid(ai_node) and ai_node.has_method("on_cover_lost"):
			ai_node.call("on_cover_lost", "cover_ripped")
		VfxManager.spawn_spark_burst(t.get_chest_position(), Color(0.56, 0.86, 1.0), 10, away, 55.0)
		AudioManager.play_3d("clone_pain", t.get_chest_position(), -3.0, 0.08)
		exposed.append(t)

	if not exposed.is_empty():
		AudioManager.play_3d("force_pull", origin, -2.5, 0.05, 0.74)
		if VfxManager.has_method("spawn_surface_shockwave"):
			VfxManager.call("spawn_surface_shockwave", origin + Vector3.UP * 0.35, Vector3.UP, 2.4, Color(0.42, 0.84, 1.0))
		if _is_mp_online() and NetworkManager.has_method("broadcast_prop_telekinesis_state"):
			if NetworkManager.is_authority() or (is_instance_valid(safe_ripper) and safe_ripper is CharacterBase and (safe_ripper as CharacterBase).is_locally_simulated()):
				NetworkManager.broadcast_prop_telekinesis_state(self, "cover_rip", safe_ripper if is_instance_valid(safe_ripper) else null, origin, safe_rip, global_rotation, crush_progress)
	return exposed


func _ensure_explosive_hazard_visuals() -> void:
	if _hazard_visuals_ready or DisplayServer.get_name() == "headless" or not is_inside_tree():
		return
	_hazard_visuals_ready = true
	if _hazard_light == null or not is_instance_valid(_hazard_light):
		_hazard_light = OmniLight3D.new()
		_hazard_light.name = "HazardCellLight"
		_hazard_light.light_color = Color(1.0, 0.48, 0.14)
		_hazard_light.light_energy = 0.95
		_hazard_light.omni_range = 3.2
		_hazard_light.omni_attenuation = 1.35
		_hazard_light.shadow_enabled = false
		_hazard_light.position = Vector3(0.0, 0.68, 0.0)
		add_child(_hazard_light)
	_hazard_emissive_mats.clear()
	for raw_child: Variant in find_children("*", "MeshInstance3D", true, false):
		if not is_instance_valid(raw_child) or not (raw_child is MeshInstance3D):
			continue
		var mi := raw_child as MeshInstance3D
		if mi.mesh == null:
			continue
		var surf_cnt := mi.mesh.get_surface_count()
		for si in surf_cnt:
			var base_m := mi.get_active_material(si) as BaseMaterial3D
			if base_m == null:
				continue
			var dup_m := base_m.duplicate() as BaseMaterial3D
			if dup_m == null:
				continue
			dup_m.emission_enabled = true
			if dup_m.emission.get_luminance() < 0.05:
				dup_m.emission = Color(1.0, 0.44, 0.10)
			dup_m.emission_energy_multiplier = maxf(dup_m.emission_energy_multiplier, 0.34)
			mi.set_surface_override_material(si, dup_m)
			_hazard_emissive_mats.append(dup_m)


func _tick_explosive_hazard_visuals(delta: float) -> void:
	_hazard_pulse_t += delta
	var primed_mult := 1.0 if not is_primed_bomb else 2.2
	var freq := lerpf(2.2, 11.5, maxf(crush_progress, 0.65 if is_primed_bomb else 0.0))
	var wave := 0.5 + 0.5 * sin(_hazard_pulse_t * TAU * freq)
	if _hazard_light != null and is_instance_valid(_hazard_light):
		var near_cam := true
		var vp := get_viewport()
		var cam := vp.get_camera_3d() if vp != null else null
		if cam != null and is_instance_valid(cam) and cam.is_inside_tree():
			var max_light_d := 20.0 if GameConfig.is_mobile_renderer() else 28.0
			near_cam = cam.global_position.distance_squared_to(global_position) <= max_light_d * max_light_d
		_hazard_light.visible = near_cam or is_primed_bomb or crush_progress > 0.05
		if _hazard_light.visible:
			var base_e := lerpf(0.62, 1.32, wave) * primed_mult + crush_progress * 2.4
			_hazard_light.light_energy = clampf(base_e, 0.4, 4.6)
			_hazard_light.omni_range = lerpf(3.1, 5.2, maxf(crush_progress, 0.5 if is_primed_bomb else 0.0))
			_hazard_light.light_color = Color(1.0, 0.48, 0.14).lerp(Color(1.0, 0.90, 0.68), maxf(crush_progress * 0.85, 0.35 if is_primed_bomb else 0.0))
	if not _hazard_emissive_mats.is_empty():
		var e_mult := lerpf(0.28, 0.62, wave)
		if is_primed_bomb or crush_progress > 0.05:
			e_mult = lerpf(0.95, 3.2, maxf(crush_progress, 0.55 if is_primed_bomb else 0.0)) * (0.75 + 0.25 * wave)
		var e_col := Color(1.0, 0.44, 0.10).lerp(Color(1.0, 0.88, 0.64), crush_progress * 0.75)
		for m in _hazard_emissive_mats:
			if is_instance_valid(m):
				m.emission = e_col
				m.emission_energy_multiplier = e_mult


func _update_crush_visuals(dt: float) -> void:
	_crush_jitter_t += dt
	var anchor := _get_visual_anchor()
	if anchor != null and is_instance_valid(anchor):
		if crush_progress > 0.04:
			var amp := clampf(crush_progress * crush_progress * 0.034, 0.0, 0.035)
			var j_off := Vector3(
				sin(_crush_jitter_t * 68.0) * amp,
				cos(_crush_jitter_t * 79.0) * amp * 0.75,
				sin(_crush_jitter_t * 59.0 + 1.3) * amp
			)
			anchor.position = _visual_anchor_base_pos + j_off
		else:
			anchor.position = _visual_anchor_base_pos

	if DisplayServer.get_name() == "headless":
		return
	if not is_explosive:
		if crush_progress > 0.04:
			if _crush_fx_light == null or not is_instance_valid(_crush_fx_light):
				_crush_fx_light = OmniLight3D.new()
				_crush_fx_light.name = "CrushStressLight"
				_crush_fx_light.shadow_enabled = false
				_crush_fx_light.omni_range = 3.2
				_crush_fx_light.position = Vector3(0.0, 0.5, 0.0)
				add_child(_crush_fx_light)
			_crush_fx_light.visible = true
			var pulse := 0.85 + 0.15 * sin(_crush_jitter_t * 34.0)
			_crush_fx_light.light_color = Color(0.45, 0.85, 1.0).lerp(Color(1.0, 0.64, 0.32), crush_progress)
			_crush_fx_light.light_energy = lerpf(0.4, 2.8, crush_progress) * pulse
		elif _crush_fx_light != null and is_instance_valid(_crush_fx_light):
			_crush_fx_light.visible = false

	if crush_progress > 0.25 and is_inside_tree():
		_crush_spark_cd -= dt
		if _crush_spark_cd <= 0.0:
			_crush_spark_cd = lerpf(0.22, 0.075, crush_progress)
			var scol := Color(1.0, 0.58, 0.16) if is_explosive else Color(0.88, 0.82, 0.65)
			VfxManager.spawn_spark_burst(global_position + Vector3.UP * 0.45, scol, 8, Vector3.UP, 75.0)


func _get_visual_anchor() -> Node3D:
	if _visual_anchor_cached != null and is_instance_valid(_visual_anchor_cached):
		return _visual_anchor_cached
	var va_raw: Node = get_node_or_null("VisualAnchor")
	var va: Node3D = va_raw as Node3D if (is_instance_valid(va_raw) and va_raw is Node3D) else null
	if va == null:
		for raw_ch: Variant in get_children():
			if is_instance_valid(raw_ch) and raw_ch is MeshInstance3D:
				va = raw_ch as Node3D
				break
	if va != null:
		_visual_anchor_cached = va
		if not _visual_anchor_captured:
			_visual_anchor_base_pos = va.position
			_visual_anchor_captured = true
	return _visual_anchor_cached


func _reset_visual_jitter() -> void:
	if _visual_anchor_captured and _visual_anchor_cached != null and is_instance_valid(_visual_anchor_cached):
		_visual_anchor_cached.position = _visual_anchor_base_pos


func _begin_thrown(vel: Vector3) -> void:
	_thrown_timer = THROWN_DURATION
	_thrown_elapsed = 0.0
	_hit_bodies.clear()
	_last_velocity = vel
	_last_speed = vel.length()


func is_thrown() -> bool:
	return _thrown_timer > 0.0


func get_cover_height() -> float:
	return cover_height


# ==============================================================================
# DESTRUCTIBLE TEMPLE PROPS & FORCE-GRABBABLE JOLT DEBRIS (v1.26.0)
# ==============================================================================

func take_prop_damage(amount: float, hit_pos: Vector3 = Vector3.ZERO, impulse: Vector3 = Vector3.ZERO) -> bool:
	if not destructible or is_debris_chunk or is_shattered or amount <= 0.0:
		return false
	prop_hp -= amount
	if prop_hp > 0.0:
		if impulse.length_squared() > 0.01:
			apply_central_impulse(impulse * 0.35)
		return false
	if is_explosive and not is_exploded:
		detonate_power_cell(hit_pos if hit_pos != Vector3.ZERO else global_position, _valid_node(thrower))
		return true
	shatter_prop(hit_pos if hit_pos != Vector3.ZERO else global_position, impulse)
	return true


## Violent plasma-cell detonation (M3 Interactive Hazard) with chain reactions & Jolt ragdoll launch.
func detonate_power_cell(impact_pos: Vector3 = Vector3.ZERO, attacker: Node = null) -> void:
	if is_exploded or is_shattered:
		return
	is_exploded = true
	var eff_attacker: Node = _valid_node(attacker)
	if eff_attacker == null:
		eff_attacker = _valid_node(thrower)
	thrower = eff_attacker
	var primed_boost := 1.25 if is_primed_bomb else 1.0
	var eff_radius := explosion_radius * primed_boost
	var eff_damage := explosion_damage * primed_boost
	var origin := global_position if is_inside_tree() else position
	var fx_pos := impact_pos if impact_pos != Vector3.ZERO else origin
	if _is_mp_online() and NetworkManager.has_method("broadcast_prop_telekinesis_state") and is_inside_tree():
		if NetworkManager.is_authority() or (is_instance_valid(eff_attacker) and eff_attacker is CharacterBase and (eff_attacker as CharacterBase).is_locally_simulated()):
			NetworkManager.broadcast_prop_telekinesis_state(self, "explode", eff_attacker, fx_pos, linear_velocity, global_rotation, crush_progress)
	AudioManager.play_3d("thermal_detonator_explode", fx_pos, -0.5, 0.06)
	if AudioManager.has_method("report_noise"):
		AudioManager.report_noise(fx_pos, 55.0, "neutral")
	VfxManager.spawn_impact_flash(fx_pos + Vector3.UP * 0.45, Color(1.0, 0.56, 0.14), 10.5 * primed_boost, 9.5 * primed_boost, 0.32)
	VfxManager.spawn_spark_burst(fx_pos + Vector3.UP * 0.35, Color(1.0, 0.58, 0.18), 34, Vector3.UP, 88.0)
	if VfxManager.has_method("spawn_surface_shockwave"):
		VfxManager.call("spawn_surface_shockwave", fx_pos + Vector3.UP * 0.12, Vector3.UP, eff_radius * 0.94, Color(1.0, 0.56, 0.16))
	else:
		VfxManager.spawn_force_ring(fx_pos + Vector3.UP * 0.20, Vector3.UP, eff_radius * 0.92)
	if is_inside_tree():
		RobeClothModifier.broadcast_force_gust(get_tree(), fx_pos, Vector3.UP, 24.0 * primed_boost, eff_radius + 5.0)
		var r2 := eff_radius * eff_radius
		for raw_n: Variant in get_tree().get_nodes_in_group("character"):
			if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
				continue
			var c := raw_n as CharacterBase
			if c.is_dead:
				continue
			var diff := c.global_position - origin
			var d2 := diff.length_squared()
			if d2 > r2:
				continue
			var d := sqrt(d2)
			var falloff := clampf(1.0 - (d / eff_radius) * 0.65, 0.35, 1.0)
			var flat := Vector3(diff.x, 0.0, diff.z)
			var away := flat.normalized() if flat.length_squared() > 0.0001 else Vector3.FORWARD
			var launch := away * (12.5 * falloff * primed_boost) + Vector3.UP * (6.0 * falloff)
			c.set_pending_damage_kind("explosion")
			c.set_pending_hit_context("heavy", away)
			c.apply_damage(eff_damage * falloff, eff_attacker, c.get_chest_position(), launch)
			if is_instance_valid(c) and not c.is_dead and (launch.length() < CharacterBase.KNOCKBACK_BALLISTIC_SPEED or not c.is_thrown()):
				c.apply_force_impulse(launch, eff_attacker)
		# Chain-react into nearby props & adjacent explosive power cells (staggered 0.14s cascade!)
		for raw_pn: Variant in get_tree().get_nodes_in_group("physics_prop"):
			if not is_instance_valid(raw_pn) or not (raw_pn is PhysicsProp):
				continue
			var other := raw_pn as PhysicsProp
			if other == self or other.is_shattered or other.is_debris_chunk:
				continue
			var odiff := other.global_position - origin
			if odiff.length_squared() > r2:
				continue
			var odir := (odiff.normalized() + Vector3.UP * 0.45).normalized()
			if other.is_explosive and not other.is_exploded:
				other.thrower = eff_attacker
				var other_id := other.get_instance_id()
				var att_id := eff_attacker.get_instance_id() if is_instance_valid(eff_attacker) else 0
				var chain_timer := get_tree().create_timer(0.14)
				chain_timer.timeout.connect(func() -> void:
					var o_obj := instance_from_id(other_id)
					if o_obj != null and is_instance_valid(o_obj) and o_obj is PhysicsProp:
						var o_prop := o_obj as PhysicsProp
						if o_prop.is_inside_tree() and not o_prop.is_exploded:
							var a_obj := instance_from_id(att_id) if att_id != 0 else null
							o_prop.detonate_power_cell(o_prop.global_position, PhysicsProp._valid_node(a_obj))
				)
			else:
				other.thrower = eff_attacker
				other.take_prop_damage(95.0, other.global_position, odir * 14.0)
	shatter_prop(fx_pos, Vector3.UP * 10.0)


func shatter_prop(impact_pos: Vector3 = Vector3.ZERO, impulse: Vector3 = Vector3.ZERO) -> Array:
	if is_shattered or is_debris_chunk:
		return []
	var valid_thrower: Node = _valid_node(thrower)
	if is_in_group("cover_surface"):
		notify_cover_ripped(valid_thrower as Node3D, impulse)
	is_shattered = true
	if VfxManager.has_method("set_tk_highlight"):
		VfxManager.call("set_tk_highlight", self, "none", 0.0)
	var origin := global_position if is_inside_tree() else position
	var fx_pos := impact_pos if impact_pos != Vector3.ZERO else origin
	if not is_exploded and _is_mp_online() and NetworkManager.has_method("broadcast_prop_telekinesis_state") and is_inside_tree():
		if NetworkManager.is_authority() or (is_instance_valid(valid_thrower) and valid_thrower is CharacterBase and (valid_thrower as CharacterBase).is_locally_simulated()):
			NetworkManager.broadcast_prop_telekinesis_state(self, "shatter", valid_thrower if is_instance_valid(valid_thrower) else null, fx_pos, impulse, global_rotation, crush_progress)
	var chunk_mat := _sample_prop_material()
	var chunk_count := 4 if GameConfig.is_mobile_renderer() else 6
	var debris_cap := MAX_ACTIVE_DEBRIS_MOBILE if GameConfig.is_mobile_renderer() else MAX_ACTIVE_DEBRIS_PC
	var spawned: Array = []
	var parent_node := get_parent()
	if parent_node != null and is_inside_tree():
		_prune_debris_list()
		for i in chunk_count:
			while _active_debris_chunks.size() >= debris_cap:
				var raw_oldest: Variant = _active_debris_chunks.pop_front()
				if is_instance_valid(raw_oldest) and raw_oldest is Node:
					(raw_oldest as Node).queue_free()
			var chunk := _build_debris_chunk(i, chunk_count, origin, impulse, chunk_mat)
			parent_node.add_child(chunk)
			_active_debris_chunks.append(chunk)
			spawned.append(chunk)
	AudioManager.play_3d("prop_shatter", fx_pos, -1.5, 0.08)
	VfxManager.spawn_spark_burst(fx_pos, Color(0.86, 0.78, 0.64), 14, Vector3.UP, 58.0)
	prop_shattered.emit(origin, spawned)
	if is_force_grabbed:
		exit_force_grab(Vector3.ZERO)
	queue_free()
	return spawned


static func get_active_debris_count() -> int:
	_prune_debris_list()
	return _active_debris_chunks.size()


static func _prune_debris_list() -> void:
	var i := _active_debris_chunks.size() - 1
	while i >= 0:
		if not is_instance_valid(_active_debris_chunks[i]):
			_active_debris_chunks.remove_at(i)
		i -= 1


func _sample_prop_material() -> StandardMaterial3D:
	var fallback := StandardMaterial3D.new()
	fallback.albedo_color = Color(0.36, 0.34, 0.31)
	fallback.metallic = 0.25
	fallback.roughness = 0.62
	for raw_child: Variant in find_children("*", "MeshInstance3D", true, false):
		if not is_instance_valid(raw_child) or not (raw_child is MeshInstance3D):
			continue
		var mi := raw_child as MeshInstance3D
		if mi.mesh == null:
			continue
		var m := mi.get_active_material(0) as BaseMaterial3D
		if m != null:
			fallback.albedo_color = m.albedo_color.darkened(0.14)
			fallback.metallic = m.metallic
			fallback.roughness = clampf(m.roughness + 0.08, 0.25, 0.92)
			return fallback
	return fallback


static var _debris_mesh_cache: Array[ArrayMesh] = []


static func _get_faceted_shard_mesh(variant_idx: int) -> ArrayMesh:
	if _debris_mesh_cache.is_empty():
		# Build 4 irregular beveled/chipped durasteel & stone fracture shards (never bare primitive boxes).
		var seeds := [1337, 4219, 7841, 9523]
		for s_val in seeds:
			var rng := RandomNumberGenerator.new()
			rng.seed = int(s_val)
			var st := SurfaceTool.new()
			st.begin(Mesh.PRIMITIVE_TRIANGLES)
			var sx := rng.randf_range(0.11, 0.18)
			var sy := rng.randf_range(0.06, 0.12)
			var sz := rng.randf_range(0.10, 0.17)
			# 10-vertex beveled double-frustum fracture chunk (chipped upper/lower facets + chamfered waist)
			var top_c := Vector3(rng.randf_range(-0.02, 0.02), sy * 1.15, rng.randf_range(-0.02, 0.02))
			var bot_c := Vector3(rng.randf_range(-0.02, 0.02), -sy * 1.05, rng.randf_range(-0.02, 0.02))
			var ring_hi: Array[Vector3] = []
			var ring_lo: Array[Vector3] = []
			var sides := 6
			for k in sides:
				var a := TAU * float(k) / float(sides) + rng.randf_range(-0.22, 0.22)
				var r_hi := rng.randf_range(0.68, 0.96)
				var r_lo := rng.randf_range(0.76, 1.05)
				ring_hi.append(Vector3(cos(a) * sx * r_hi, sy * rng.randf_range(0.35, 0.65), sin(a) * sz * r_hi))
				ring_lo.append(Vector3(cos(a + 0.18) * sx * r_lo, -sy * rng.randf_range(0.35, 0.62), sin(a + 0.18) * sz * r_lo))
			for k in sides:
				var kn := (k + 1) % sides
				# Upper chamfered cap
				st.set_uv(Vector2(0.5, 0.5)); st.add_vertex(top_c)
				st.set_uv(Vector2(1.0, 0.0)); st.add_vertex(ring_hi[kn])
				st.set_uv(Vector2(0.0, 0.0)); st.add_vertex(ring_hi[k])
				# Fractured side belt (2 triangles)
				st.set_uv(Vector2(0.0, 1.0)); st.add_vertex(ring_hi[k])
				st.set_uv(Vector2(1.0, 1.0)); st.add_vertex(ring_hi[kn])
				st.set_uv(Vector2(1.0, 0.0)); st.add_vertex(ring_lo[kn])
				st.set_uv(Vector2(0.0, 1.0)); st.add_vertex(ring_hi[k])
				st.set_uv(Vector2(1.0, 0.0)); st.add_vertex(ring_lo[kn])
				st.set_uv(Vector2(0.0, 0.0)); st.add_vertex(ring_lo[k])
				# Lower chamfered base
				st.set_uv(Vector2(0.5, 0.5)); st.add_vertex(bot_c)
				st.set_uv(Vector2(0.0, 0.0)); st.add_vertex(ring_lo[k])
				st.set_uv(Vector2(1.0, 0.0)); st.add_vertex(ring_lo[kn])
			st.generate_normals()
			_debris_mesh_cache.append(st.commit())
	return _debris_mesh_cache[abs(variant_idx) % _debris_mesh_cache.size()]


func _build_debris_chunk(idx: int, total: int, origin: Vector3, impulse: Vector3, mat: Material) -> PhysicsProp:
	var chunk := PhysicsProp.new()
	chunk.name = "DebrisChunk_%d_%d" % [get_instance_id(), idx]
	chunk.prop_id = "%s_debris" % prop_id
	chunk.is_debris_chunk = true
	chunk.destructible = false
	chunk.is_force_throwable = true
	chunk.mass = 4.5
	chunk.cover_height = 0.25
	var ang := (TAU * float(idx) / float(maxi(total, 1))) + randf_range(-0.35, 0.35)
	var radial := Vector3(cos(ang), 0.0, sin(ang))
	var scale_v := Vector3(randf_range(0.85, 1.35), randf_range(0.85, 1.25), randf_range(0.85, 1.35))
	var col := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(0.28, 0.18, 0.26) * scale_v
	col.shape = box
	chunk.add_child(col)
	var mi := MeshInstance3D.new()
	mi.mesh = _get_faceted_shard_mesh(idx)
	mi.scale = scale_v
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	chunk.add_child(mi)
	chunk.position = origin + radial * randf_range(0.16, 0.42) + Vector3.UP * randf_range(0.12, 0.55)
	chunk.rotation = Vector3(randf_range(-PI, PI), randf_range(-PI, PI), randf_range(-PI, PI))
	var base_vel := impulse * 0.42 if impulse.length_squared() > 0.25 else Vector3.ZERO
	chunk.linear_velocity = base_vel + radial * randf_range(2.6, 5.8) + Vector3.UP * randf_range(2.2, 5.0)
	chunk.angular_velocity = Vector3(randf_range(-8.0, 8.0), randf_range(-8.0, 8.0), randf_range(-8.0, 8.0))
	return chunk
