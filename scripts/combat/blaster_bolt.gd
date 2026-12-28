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
const WORLD_WALL_MASK := 1
const DEFAULT_SPEED := 46.0
const DEFAULT_DAMAGE := 16.0
const HEADSHOT_MULTIPLIER := 1.8
const HEAD_HEIGHT_STAND := 1.48
const HEAD_HEIGHT_CROUCH := 0.92
const HEAD_BONE_RADIUS := 0.24
const DEFAULT_LIFETIME := 3.0
const PERFECT_SPEED := 58.0
const PERFECT_DAMAGE := 120.0
const BLOCK_DEFLECT_MIN_DEG := 25.0
const BLOCK_DEFLECT_MAX_DEG := 55.0
const SHOOTER_CHEST_OFFSET := Vector3(0.0, 1.25, 0.0)
const BOLT_COLOR := Color(0.32, 0.6, 1.0)
const BOLT_SHADER_PATH := "res://assets/shaders/lightsaber_blade.gdshader"
const MAX_PASS_THROUGH := 4
const LIGHT_RANGE_PC := 9.5
const LIGHT_RANGE_MOBILE := 7.2
const LIGHT_ENERGY_PC := 5.6
const LIGHT_ENERGY_MOBILE := 4.4
const LIGHT_ATTENUATION := 1.25
const MAX_ACTIVE_LIGHTS_PC := 18
const MAX_ACTIVE_LIGHTS_MOBILE := 4

static var _active_lit_bolts: Array[BlasterBolt] = []
static var prop_shield_blocks_total: int = 0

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
var is_remote_visual: bool = false

var _age: float = 0.0
var _alive: bool = true
var _exclude: Array[RID] = []
var _rng := RandomNumberGenerator.new()
var _core_material: Material
var _glow_material: Material
var _light: OmniLight3D
var _visual: Node3D
var _core_mesh_node: MeshInstance3D = null
var _halo_mesh_node: MeshInstance3D = null
var _core_base_len: float = 0.88
var _halo_base_len: float = 1.02
var _traveled_dist: float = 0.0
var _base_light_energy: float = LIGHT_ENERGY_PC
var _flicker_phase: float = 0.0
var _shooter_chest_origin: Vector3 = Vector3.ZERO
var _has_shooter_origin: bool = false
var _has_light_slot: bool = true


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
	_acquire_light_slot()
	_orient()


func _exit_tree() -> void:
	_release_light_slot()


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
	_traveled_dist = 0.0
	_alive = true
	_exclude.clear()
	_has_shooter_origin = false
	var body := shooter_node as CollisionObject3D
	if body != null:
		_exclude.append(body.get_rid())
	if shooter_node != null and is_instance_valid(shooter_node):
		if shooter_node.has_method("get_aim_origin"):
			_shooter_chest_origin = shooter_node.call("get_aim_origin") as Vector3
			_has_shooter_origin = true
		elif shooter_node is Node3D:
			_shooter_chest_origin = (shooter_node as Node3D).global_position + Vector3.UP * 1.32
			_has_shooter_origin = true
	_acquire_light_slot()
	_orient()
	_update_visual_muzzle_clamp()
	# World-wall muzzle occlusion guard: never let a bolt materialize on the far side of a wall.
	if not is_remote_visual and _has_shooter_origin and is_inside_tree():
		var w := get_world_3d()
		if w != null and w.direct_space_state != null and _shooter_chest_origin.distance_squared_to(origin) > 0.0025:
			var wq := PhysicsRayQueryParameters3D.create(_shooter_chest_origin, origin, WORLD_WALL_MASK, _exclude)
			wq.collide_with_areas = false
			wq.collide_with_bodies = true
			wq.hit_from_inside = true
			wq.hit_back_faces = true
			var whit := w.direct_space_state.intersect_ray(wq)
			if not whit.is_empty():
				_handle_hit(whit.get("collider", null), whit["position"], whit["normal"])
				return
	if AudioManager.has_method("report_noise"):
		AudioManager.report_noise(origin, 35.0, team_name)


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
	if _light != null and _has_light_slot and _light.visible:
		_light.light_energy = _base_light_energy * (0.90 + 0.14 * sin(_age * 78.0 + _flicker_phase))
	var from := global_position
	var to := from + direction * speed * delta
	# P0-5: Swept segment-to-segment test against active VR blades BEFORE world/character raycasts.
	if _try_vr_blade_intercept(from, to):
		return
	var world := get_world_3d()
	if world == null or world.direct_space_state == null:
		global_position = to
		_traveled_dist += from.distance_to(to)
		_update_visual_muzzle_clamp()
		return
	var space := world.direct_space_state
	var exclude: Array[RID] = _exclude.duplicate()
	exclude.append(get_rid())
	for attempt in MAX_PASS_THROUGH:
		var q := PhysicsRayQueryParameters3D.create(from, to, HIT_MASK, exclude)
		q.collide_with_areas = false
		q.collide_with_bodies = true
		q.hit_from_inside = true
		q.hit_back_faces = true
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
	_traveled_dist += from.distance_to(to)
	_update_visual_muzzle_clamp()


func _try_vr_blade_intercept(from: Vector3, to: Vector3) -> bool:
	if not is_inside_tree() or team == "jedi" or was_deflected:
		return false
	for blade_node in get_tree().get_nodes_in_group("vr_blades"):
		if blade_node == null or not is_instance_valid(blade_node) or not blade_node.has_method("get_vr_blade_sweep"):
			continue
		var sweep: Dictionary = blade_node.call("get_vr_blade_sweep")
		if not bool(sweep.get("ignited", false)):
			continue
		var owner_jedi = sweep.get("jedi", null)
		if owner_jedi != null and is_instance_valid(owner_jedi) and owner_jedi == shooter:
			continue
		var radius := float(sweep.get("radius", 0.22))
		var cur_base: Vector3 = sweep.get("base", Vector3.ZERO)
		var cur_tip: Vector3 = sweep.get("tip", Vector3.ZERO)
		var prev_base: Vector3 = sweep.get("prev_base", cur_base)
		var prev_tip: Vector3 = sweep.get("prev_tip", cur_tip)
		var best_d := 1e9
		var best_pt := cur_base
		# 5-sample swept blade ribbon across the physics tick (zero fast-swing tunneling!)
		for step_i in 5:
			var frac := float(step_i) * 0.25
			var sb := prev_base.lerp(cur_base, frac)
			var st := prev_tip.lerp(cur_tip, frac)
			var pts := Lightsaber.closest_points_segments(from, to, sb, st)
			var d := pts[0].distance_to(pts[1])
			if d < best_d:
				best_d = d
				best_pt = pts[1]
		# Forgiving 90 ms reflex blade-trail grace check so quick wrist flicks catch bolts reliably
		var trail: Variant = sweep.get("recent_sweeps", null)
		if best_d > radius and trail is Array:
			var trail_r := radius * 0.90
			for entry in (trail as Array):
				if typeof(entry) != TYPE_DICTIONARY:
					continue
				var tb: Vector3 = entry.get("base", cur_base)
				var tt: Vector3 = entry.get("tip", cur_tip)
				var pts_t := Lightsaber.closest_points_segments(from, to, tb, tt)
				var d_t := pts_t[0].distance_to(pts_t[1])
				if d_t < best_d and d_t <= trail_r:
					best_d = d_t
					best_pt = pts_t[1]
		if best_d <= radius:
			var res: String = str(blade_node.call("on_swept_bolt_hit", self, best_pt))
			if res == "perfect" or res == "block":
				return true
	return false


func _try_vr_body_proximity_guard(target_jedi: CharacterBase, hit_pos: Vector3) -> bool:
	if not is_inside_tree() or target_jedi == null or not is_instance_valid(target_jedi) or was_deflected or team == "jedi":
		return false
	for blade_node in get_tree().get_nodes_in_group("vr_blades"):
		if blade_node == null or not is_instance_valid(blade_node) or not blade_node.has_method("get_vr_blade_sweep"):
			continue
		var sweep: Dictionary = blade_node.call("get_vr_blade_sweep")
		if not bool(sweep.get("ignited", false)) or sweep.get("jedi", null) != target_jedi:
			continue
		var guard_r := float(sweep.get("body_guard_radius", 0.42))
		var cur_b: Vector3 = sweep.get("base", Vector3.ZERO)
		var cur_t: Vector3 = sweep.get("tip", Vector3.ZERO)
		var pts := Lightsaber.closest_points_segments(hit_pos - direction * 0.18, hit_pos + direction * 0.18, cur_b, cur_t)
		if pts[0].distance_to(pts[1]) <= guard_r:
			var res: String = str(blade_node.call("on_swept_bolt_hit", self, pts[1]))
			if res == "perfect" or res == "block":
				return true
	return false


func _should_pass_through(col: Object) -> bool:
	var c := col as CharacterBase
	if c != null:
		return c.is_dead or c.team == team
	return false


func _is_headshot_hit(target: CharacterBase, hit_pos: Vector3) -> bool:
	if target == null or not is_instance_valid(target):
		return false
	if target.skeleton != null and is_instance_valid(target.skeleton) and target.skeleton.is_inside_tree():
		var head_idx := target.skeleton.find_bone("Head")
		if head_idx >= 0:
			var head_world := (target.skeleton.global_transform * target.skeleton.get_bone_global_pose(head_idx)).origin
			var head_center := head_world + Vector3(0.0, 0.07, 0.0)
			if hit_pos.distance_to(head_center) <= HEAD_BONE_RADIUS or hit_pos.y >= head_world.y - 0.03:
				return true
			return false
	var thresh := HEAD_HEIGHT_CROUCH if target.is_crouching else HEAD_HEIGHT_STAND
	return hit_pos.y >= target.global_position.y + thresh


func _handle_hit(col: Object, pos: Vector3, normal: Vector3) -> void:
	if is_remote_visual:
		VfxManager.spawn_spark_burst(pos + normal * 0.02, bolt_color.lerp(Color(1.0, 0.82, 0.45), 0.35), 8)
		VfxManager.spawn_impact_flash(pos + normal * 0.18, bolt_color.lerp(Color(1.0, 0.82, 0.5), 0.35), 5.6, 7.0, 0.14)
		if not (col is CharacterBase) and VfxManager.has_method("spawn_blaster_scorch_mark"):
			var p_remote := col as PhysicsProp
			VfxManager.call("spawn_blaster_scorch_mark", pos, normal, 0.22, p_remote if p_remote != null else null)
		bolt_hit.emit(col as Node, pos)
		_expire()
		return
	var c := col as CharacterBase
	if c != null:
		# Final wall-occlusion safety check so bolts grazing doorway jambs/thin walls never hurt characters behind walls.
		var w := get_world_3d()
		if w != null and w.direct_space_state != null:
			var check_from := global_position
			if check_from.distance_squared_to(pos) > 0.0025:
				var wall_q := PhysicsRayQueryParameters3D.create(check_from, pos, WORLD_WALL_MASK, _exclude)
				wall_q.collide_with_areas = false
				wall_q.collide_with_bodies = true
				wall_q.hit_from_inside = true
				wall_q.hit_back_faces = true
				var wall_hit := w.direct_space_state.intersect_ray(wall_q)
				if not wall_hit.is_empty():
					var wpos: Vector3 = wall_hit["position"]
					if check_from.distance_squared_to(wpos) < check_from.distance_squared_to(pos) - 0.002:
						_handle_hit(wall_hit.get("collider", null), wpos, wall_hit["normal"])
						return
		if c.is_in_group("jedi") and team != "jedi":
			if _try_vr_body_proximity_guard(c, pos):
				return
			global_position = pos - direction * 0.05
			var res := c.try_deflect_bolt(self)
			if res == "perfect":
				var src_shooter: Node = original_shooter if (original_shooter != null and is_instance_valid(original_shooter)) else shooter
				TrooperAI.notify_perfect_deflect(pos, src_shooter)
				deflect(compute_perfect_return_dir(pos, c), c, true)
				return
			if res == "block":
				deflect(compute_block_deflect_dir(pos), c, false)
				return
		var is_headshot := (not was_deflected) and _is_headshot_hit(c, pos)
		var final_dmg := damage * (HEADSHOT_MULTIPLIER if is_headshot else 1.0)
		var was_alive := not c.is_dead
		var kb := direction * (6.0 if final_dmg >= 50.0 else (2.4 if is_headshot else 1.6))
		c.set_pending_damage_kind("deflect" if was_deflected else ("headshot" if is_headshot else "blaster"))
		var valid_shooter: Node = shooter if (shooter != null and is_instance_valid(shooter)) else null
		c.apply_damage(final_dmg, valid_shooter, pos, kb)
		var is_kill := was_alive and c.is_dead
		if valid_shooter != null and valid_shooter.has_method("notify_hit_confirmed"):
			valid_shooter.call("notify_hit_confirmed", is_headshot, is_kill, pos)
		var spark_col := Color(1.0, 0.84, 0.34) if is_headshot else bolt_color.lerp(Color(1, 1, 1), 0.35)
		VfxManager.spawn_spark_burst(pos, spark_col, 13 if is_headshot else 8)
		VfxManager.spawn_impact_flash(pos + normal * 0.18, spark_col, 7.6 if is_headshot else 6.2, 7.5, 0.15)
		bolt_hit.emit(c, pos)
		_expire()
		return
	var prop := col as PhysicsProp
	if prop != null:
		# v1.31.0 I4: Telekinetic Force-Grab Prop Shield! A Jedi holding a PhysicsProp in front of them
		# cleanly blocks & ricochets incoming enemy blaster fire off the suspended shield object!
		if prop.is_force_grabbed and prop.force_holder != null and is_instance_valid(prop.force_holder):
			var holder_team := str(prop.force_holder.get("team"))
			if holder_team != team and not was_deflected:
				prop_shield_blocks_total += 1
				prop.apply_impulse(direction * 0.45, pos - prop.global_position)
				var n_ref := normal.normalized() if normal.length_squared() > 0.001 else -direction
				var ricochet_dir := (direction.bounce(n_ref) + Vector3(0.0, 0.16, 0.0)).normalized()
				VfxManager.spawn_force_ring(pos + n_ref * 0.06, n_ref, 1.35)
				VfxManager.spawn_spark_burst(pos + n_ref * 0.03, Color(0.45, 0.88, 1.0), 14, n_ref, 58.0)
				deflect(ricochet_dir, prop.force_holder, false)
				return
		prop.apply_impulse(direction * 1.6, pos - prop.global_position)
		if prop.has_method("take_prop_damage"):
			prop.call("take_prop_damage", damage, pos, direction * 4.5 + Vector3.UP * 1.4)
		VfxManager.spawn_spark_burst(pos, Color(1.0, 0.82, 0.5), 8)
		VfxManager.spawn_impact_flash(pos + normal * 0.18, bolt_color.lerp(Color(1.0, 0.82, 0.5), 0.35), 6.2, 7.5, 0.15)
		if VfxManager.has_method("spawn_blaster_scorch_mark"):
			VfxManager.call("spawn_blaster_scorch_mark", pos, normal, 0.22, prop)
		bolt_hit.emit(prop, pos)
		_expire()
		return
	if col != null and col.has_meta("temple_holocron_shrine"):
		var tsys := col.get_meta("temple_holocron_shrine") as Node
		var sid := str(col.get_meta("shrine_id", ""))
		if tsys != null and is_instance_valid(tsys) and tsys.has_method("apply_shrine_damage"):
			var vs: Node = shooter if (shooter != null and is_instance_valid(shooter)) else null
			tsys.call("apply_shrine_damage", sid, damage, pos, vs)
	if col != null and col.has_meta("temple_blast_door"):
		var bdoor := col.get_meta("temple_blast_door") as Node
		if bdoor != null and is_instance_valid(bdoor) and bdoor.has_method("apply_blaster_hit"):
			bdoor.call("apply_blaster_hit", damage, pos)
	if pos.x > 123.0 and absf(pos.z) < 25.5 and pos.y > 0.2 and pos.y < 18.0:
		# M4 Hangar atmospheric containment force-field impact ripple!
		VfxManager.spawn_force_ring(pos, Vector3.LEFT, 2.2)
		VfxManager.spawn_impact_flash(pos, Color(0.24, 0.86, 1.0), 6.2, 5.5, 0.18)
	VfxManager.spawn_spark_burst(pos + normal * 0.02, Color(1.0, 0.78, 0.45), 9)
	VfxManager.spawn_impact_flash(pos + normal * 0.18, bolt_color.lerp(Color(1.0, 0.82, 0.5), 0.35), 6.2, 7.5, 0.15)
	if VfxManager.has_method("spawn_blaster_scorch_mark"):
		VfxManager.call("spawn_blaster_scorch_mark", pos, normal, 0.22, null)
	bolt_hit.emit(col as Node, pos)
	_expire()


# ==============================================================================
# DEFLECTION
# ==============================================================================

## Direction from `from_pos` to an AI-chosen redirect flanker (when present) or straight back to the shooter's chest.
func compute_perfect_return_dir(from_pos: Vector3, deflector: CharacterBase = null) -> Vector3:
	if deflector != null and is_instance_valid(deflector) and deflector.has_method("get_ai_deflect_redirect_target"):
		var redir_v: Variant = deflector.call("get_ai_deflect_redirect_target", self)
		if redir_v is Node3D and is_instance_valid(redir_v) and (redir_v as Node3D).is_inside_tree():
			var redir_char := redir_v as CharacterBase
			if redir_char == null or not redir_char.is_dead:
				var aim_r := redir_char.get_chest_position() if redir_char != null else ((redir_v as Node3D).global_position + SHOOTER_CHEST_OFFSET)
				var dr := aim_r - from_pos
				if dr.length_squared() > 0.0001:
					return dr.normalized()
	var target := original_shooter if original_shooter != null and is_instance_valid(original_shooter) else shooter
	var target_char := target as CharacterBase
	var target_alive := target != null and is_instance_valid(target) and target.is_inside_tree() and (target_char == null or not target_char.is_dead)
	if target_alive:
		var aim := target.global_position + SHOOTER_CHEST_OFFSET
		var d := aim - from_pos
		if d.length_squared() > 0.0001:
			return d.normalized()
	# P2-9: Original shooter is dead — retarget a living hostile inside a 25 deg cone around -direction.
	var base_dir := -direction.normalized() if direction.length_squared() > 0.0001 else Vector3.FORWARD
	if is_inside_tree():
		var cos_cone := cos(deg_to_rad(25.0))
		var best_dir := Vector3.ZERO
		var best_dot := cos_cone
		for n in get_tree().get_nodes_in_group("trooper"):
			var c := n as CharacterBase
			if c == null or c.is_dead or c.team == "jedi":
				continue
			var to := (c.get_chest_position() - from_pos)
			var lsq := to.length_squared()
			if lsq < 0.25 or lsq > 4900.0:
				continue
			var nd := to / sqrt(lsq)
			var dt := nd.dot(base_dir)
			if dt > best_dot:
				best_dot = dt
				best_dir = nd
		if best_dir != Vector3.ZERO:
			return best_dir
	return base_dir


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
	_traveled_dist = 0.22
	if is_inside_tree():
		global_position += direction * 0.22
	var pos := global_position if is_inside_tree() else position
	if perfect:
		speed = PERFECT_SPEED
		damage = PERFECT_DAMAGE
		AudioManager.play_3d("blaster_deflect_perfect", pos, -1.0)
		VfxManager.spawn_spark_burst(pos, Color(1.0, 0.82, 0.3), 16)
		VfxManager.spawn_spark_burst(pos, Color(0.4, 0.95, 1.0), 12)
		VfxManager.spawn_impact_flash(pos, Color(0.55, 0.92, 1.0), 8.0, 9.0, 0.18)
		_set_color(Color(0.55, 0.85, 1.0), 1.35)
	else:
		AudioManager.play_3d("blaster_deflect", pos, -2.0)
		VfxManager.spawn_spark_burst(pos, Color(1.0, 0.86, 0.5), 10)
		VfxManager.spawn_impact_flash(pos, Color(0.75, 0.90, 1.0), 5.5, 6.8, 0.13)
	_orient()
	_update_visual_muzzle_clamp()
	bolt_deflected.emit(deflector, perfect)
	if not is_remote_visual and NetworkManager.is_online and multiplayer.is_server() and is_inside_tree():
		var lvl := get_tree().get_first_node_in_group("temple_level")
		if lvl != null and lvl.has_method("broadcast_deflected_bolt") and deflector != null:
			lvl.call("broadcast_deflected_bolt", pos, direction, String(deflector.name), perfect)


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
	# Scene-authored bolt meshes (scenes/combat/blaster_bolt.tscn): keep them, cache references & add the glow light.
	for child in get_children():
		if child is MeshInstance3D:
			var mi := child as MeshInstance3D
			var cname := String(mi.name).to_lower()
			if cname.contains("core") or _core_mesh_node == null:
				_core_mesh_node = mi
				if mi.mesh is CapsuleMesh:
					_core_base_len = maxf((mi.mesh as CapsuleMesh).height, 0.2)
			elif cname.contains("halo") or cname.contains("glow") or _halo_mesh_node == null:
				_halo_mesh_node = mi
				if mi.mesh is CapsuleMesh:
					_halo_base_len = maxf((mi.mesh as CapsuleMesh).height, 0.2)
	if _core_mesh_node != null:
		_light = OmniLight3D.new()
		_light.name = "BoltLight"
		_configure_bolt_light()
		add_child(_light)
		_update_visual_muzzle_clamp()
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
	_core_mesh_node = core
	_core_base_len = 0.82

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
	_halo_mesh_node = glow
	_halo_base_len = 0.98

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
	_configure_bolt_light()
	_visual.add_child(_light)
	_set_color(bolt_color, 1.0)
	_update_visual_muzzle_clamp()


## Keeps the bolt visual strictly IN FRONT of the exact muzzle origin (ZERO backwards bleed inside
## the blaster barrel or FPV camera!). On Frame 0, a crisp 0.16 m spear emerges from exact muzzle Z=0;
## as the leading tip flies forward (-Z), the bolt grows cleanly to full length trailing behind the tip.
func _update_visual_muzzle_clamp() -> void:
	# Bolt travels along local -Z.
	# At _traveled_dist == 0 (spawn frame): put tip at -0.16 m, tail at EXACT 0.000 m (muzzle tip!).
	# Once _traveled_dist >= base_len: tip is at 0.0 m (physics head), tail trails cleanly at +base_len.
	if _core_mesh_node != null and is_instance_valid(_core_mesh_node):
		var c_len := clampf(maxf(_traveled_dist, 0.16), 0.16, _core_base_len)
		var c_head_z := -0.16 if _traveled_dist < 0.16 else 0.0
		var c_center_z := c_head_z + c_len * 0.5
		_core_mesh_node.position = Vector3(0.0, 0.0, c_center_z)
		_core_mesh_node.scale = Vector3(1.0, c_len / _core_base_len, 1.0)
	if _halo_mesh_node != null and is_instance_valid(_halo_mesh_node):
		var h_len := clampf(maxf(_traveled_dist + 0.06, 0.22), 0.22, _halo_base_len)
		var h_head_z := -0.20 if _traveled_dist < 0.16 else -0.04
		var h_center_z := h_head_z + h_len * 0.5
		_halo_mesh_node.position = Vector3(0.0, 0.0, h_center_z)
		_halo_mesh_node.scale = Vector3(1.0, h_len / _halo_base_len, 1.0)
	if _light != null and is_instance_valid(_light):
		var l_z := -0.08 if _traveled_dist < 0.16 else minf(_traveled_dist, _core_base_len) * 0.45
		_light.position = Vector3(0.0, 0.0, l_z)


func _is_mobile_light_budget() -> bool:
	return XRManager.is_vr_active() or RenderingServer.get_current_rendering_method() == "mobile"


func _configure_bolt_light() -> void:
	if _light == null:
		return
	var is_mobile := _is_mobile_light_budget()
	_light.shadow_enabled = false
	_light.omni_range = LIGHT_RANGE_MOBILE if is_mobile else LIGHT_RANGE_PC
	_base_light_energy = LIGHT_ENERGY_MOBILE if is_mobile else LIGHT_ENERGY_PC
	_light.light_energy = _base_light_energy
	_light.omni_attenuation = LIGHT_ATTENUATION
	_light.light_specular = 1.0
	_light.light_volumetric_fog_energy = 2.6
	_light.light_color = bolt_color
	_flicker_phase = _rng.randf_range(0.0, TAU)


func _acquire_light_slot() -> void:
	if _light == null:
		return
	var i := _active_lit_bolts.size() - 1
	while i >= 0:
		var other := _active_lit_bolts[i]
		if other == null or not is_instance_valid(other) or not other._alive or other.is_queued_for_deletion():
			_active_lit_bolts.remove_at(i)
		i -= 1
	if _active_lit_bolts.has(self):
		_has_light_slot = true
		_light.visible = true
		return
	var cap := MAX_ACTIVE_LIGHTS_MOBILE if _is_mobile_light_budget() else MAX_ACTIVE_LIGHTS_PC
	while _active_lit_bolts.size() >= cap:
		var evict_idx := 0
		var cam: Camera3D = get_viewport().get_camera_3d() if is_inside_tree() and get_viewport() != null else null
		if cam != null:
			var cam_pos := cam.global_position
			var worst_dist_sq := -1.0
			for j in _active_lit_bolts.size():
				var cand := _active_lit_bolts[j]
				if cand == null or not is_instance_valid(cand):
					evict_idx = j
					break
				var dsq := cand.global_position.distance_squared_to(cam_pos)
				if dsq > worst_dist_sq:
					worst_dist_sq = dsq
					evict_idx = j
		var evicted := _active_lit_bolts[evict_idx]
		_active_lit_bolts.remove_at(evict_idx)
		if evicted != null and is_instance_valid(evicted):
			evicted._has_light_slot = false
			if evicted._light != null and is_instance_valid(evicted._light):
				evicted._light.visible = false
	_active_lit_bolts.append(self)
	_has_light_slot = true
	_light.visible = true


func _release_light_slot() -> void:
	var idx := _active_lit_bolts.find(self)
	if idx >= 0:
		_active_lit_bolts.remove_at(idx)
	_has_light_slot = false
	if _light != null and is_instance_valid(_light):
		_light.visible = false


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
		var is_mobile := _is_mobile_light_budget()
		var base_range := LIGHT_RANGE_MOBILE if is_mobile else LIGHT_RANGE_PC
		_base_light_energy = (LIGHT_ENERGY_MOBILE if is_mobile else LIGHT_ENERGY_PC) * energy_scale
		_light.light_color = color
		_light.light_energy = _base_light_energy
		_light.omni_range = base_range * (1.15 if energy_scale > 1.1 else 1.0)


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
	_release_light_slot()
	set_physics_process(false)
	queue_free()
