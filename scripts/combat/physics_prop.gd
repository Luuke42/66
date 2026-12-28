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
const THROWN_DURATION := 3.0
const FORCE_SPRING_GAIN := 7.5
const FORCE_MAX_SPEED := 18.0
const FORCE_RESPONSE := 10.0
const SHATTER_WALL_SPEED := 10.5
const MAX_ACTIVE_DEBRIS_PC := 24
const MAX_ACTIVE_DEBRIS_MOBILE := 10
const DEBRIS_LIFETIME_SEC := 9.5

static var _active_debris_chunks: Array[PhysicsProp] = []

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
var _debris_age: float = 0.0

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
	if is_debris_chunk and not is_force_grabbed and _thrown_timer <= 0.0:
		_debris_age += delta
		if _debris_age >= DEBRIS_LIFETIME_SEC:
			_active_debris_chunks.erase(self)
			queue_free()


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
	if destructible and not is_debris_chunk and not is_shattered and _thrown_timer > 0.0 and impact_speed >= (8.5 if is_explosive else SHATTER_WALL_SPEED):
		call_deferred("take_prop_damage", prop_max_hp, global_position, _last_velocity * 0.45)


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
		detonate_power_cell(hit_pos if hit_pos != Vector3.ZERO else global_position, thrower)
		return true
	shatter_prop(hit_pos if hit_pos != Vector3.ZERO else global_position, impulse)
	return true


## Violent plasma-cell detonation (M3 Interactive Hazard) with chain reactions & Jolt ragdoll launch.
func detonate_power_cell(impact_pos: Vector3 = Vector3.ZERO, attacker: Node = null) -> void:
	if is_exploded or is_shattered:
		return
	is_exploded = true
	var origin := global_position if is_inside_tree() else position
	var fx_pos := impact_pos if impact_pos != Vector3.ZERO else origin
	AudioManager.play_3d("thermal_detonator_explode", fx_pos, -0.5, 0.06)
	if AudioManager.has_method("report_noise"):
		AudioManager.report_noise(fx_pos, 55.0, "neutral")
	VfxManager.spawn_impact_flash(fx_pos + Vector3.UP * 0.45, Color(1.0, 0.56, 0.14), 10.5, 9.5, 0.32)
	VfxManager.spawn_spark_burst(fx_pos + Vector3.UP * 0.35, Color(1.0, 0.58, 0.18), 34, Vector3.UP, 88.0)
	VfxManager.spawn_force_ring(fx_pos + Vector3.UP * 0.20, Vector3.UP, explosion_radius * 0.92)
	if is_inside_tree():
		RobeClothModifier.broadcast_force_gust(get_tree(), fx_pos, Vector3.UP, 24.0, explosion_radius + 5.0)
		var r2 := explosion_radius * explosion_radius
		for n in get_tree().get_nodes_in_group("character"):
			var c := n as CharacterBase
			if c == null or c.is_dead:
				continue
			var diff := c.global_position - origin
			var d2 := diff.length_squared()
			if d2 > r2:
				continue
			var d := sqrt(d2)
			var falloff := clampf(1.0 - (d / explosion_radius) * 0.65, 0.35, 1.0)
			var flat := Vector3(diff.x, 0.0, diff.z)
			var away := flat.normalized() if flat.length_squared() > 0.0001 else Vector3.FORWARD
			var launch := away * (12.5 * falloff) + Vector3.UP * (6.0 * falloff)
			c.set_pending_damage_kind("explosion")
			c.set_pending_hit_context("heavy", away)
			c.apply_damage(explosion_damage * falloff, attacker, c.get_chest_position(), launch)
			if not c.is_dead and c.has_method("launch_as_thrown"):
				c.launch_as_thrown(launch, attacker)
		# Chain-react into nearby props & adjacent explosive power cells (staggered 0.14s cascade!)
		for pn in get_tree().get_nodes_in_group("physics_prop"):
			var other := pn as PhysicsProp
			if other == null or other == self or not is_instance_valid(other) or other.is_shattered or other.is_debris_chunk:
				continue
			var odiff := other.global_position - origin
			if odiff.length_squared() > r2:
				continue
			var odir := (odiff.normalized() + Vector3.UP * 0.45).normalized()
			if other.is_explosive and not other.is_exploded:
				var chain_timer := get_tree().create_timer(0.14)
				chain_timer.timeout.connect(func() -> void:
					if is_instance_valid(other) and not other.is_exploded:
						other.detonate_power_cell(other.global_position, attacker)
				)
			else:
				other.take_prop_damage(95.0, other.global_position, odir * 14.0)
	shatter_prop(fx_pos, Vector3.UP * 10.0)


func shatter_prop(impact_pos: Vector3 = Vector3.ZERO, impulse: Vector3 = Vector3.ZERO) -> Array:
	if is_shattered or is_debris_chunk:
		return []
	is_shattered = true
	var origin := global_position if is_inside_tree() else position
	var fx_pos := impact_pos if impact_pos != Vector3.ZERO else origin
	var chunk_mat := _sample_prop_material()
	var chunk_count := 4 if GameConfig.is_mobile_renderer() else 6
	var debris_cap := MAX_ACTIVE_DEBRIS_MOBILE if GameConfig.is_mobile_renderer() else MAX_ACTIVE_DEBRIS_PC
	var spawned: Array = []
	var parent_node := get_parent()
	if parent_node != null and is_inside_tree():
		_prune_debris_list()
		for i in chunk_count:
			while _active_debris_chunks.size() >= debris_cap:
				var oldest := _active_debris_chunks.pop_front() as PhysicsProp
				if oldest != null and is_instance_valid(oldest):
					oldest.queue_free()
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
	for child in find_children("*", "MeshInstance3D", true, false):
		var mi := child as MeshInstance3D
		if mi == null or mi.mesh == null:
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
