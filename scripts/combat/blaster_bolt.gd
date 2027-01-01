class_name BlasterBolt
extends Area3D
## DC-15S / DC-17 blaster bolt: bright blue HDR core, ionized slipstream wake trail,
## swept raycast movement (never tunnels), Division near-miss suppression + supersonic whiz,
## Precision Evade clean pass-through, typed impact language, and Jedi deflection.
##
## Collision layer 4 (bit value 8), mask 1|2|4.
## Before damaging a Jedi, calls `jedi.try_deflect_bolt(self)`:
## - "perfect": reflects straight back at the shooter's chest, 58 m/s, 120 dmg (lethal counter-shot).
## - "block":   reflects into a safe 25..55 deg off-angle cone away from the shooter (never straight back).
## - "none":    normal damage.

signal bolt_hit(collider: Node, hit_position: Vector3)
signal bolt_hit_typed(collider: Node, hit_position: Vector3, hit_kind: String)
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
const PERFECT_BOLT_COLOR := Color(1.0, 0.86, 0.42)
const BOLT_SHADER_PATH := "res://assets/shaders/lightsaber_blade.gdshader"
const MAX_PASS_THROUGH := 4
const LIGHT_RANGE_PC := 7.6
const LIGHT_RANGE_MOBILE := 6.0
const LIGHT_ENERGY_PC := 4.6
const LIGHT_ENERGY_MOBILE := 3.4
const LIGHT_ATTENUATION := 2.0
const LIGHT_SPECULAR := 0.12
const LIGHT_VOLUMETRIC_FOG_ENERGY := 0.90
const MAX_ACTIVE_LIGHTS_PC := 18
const MAX_ACTIVE_LIGHTS_MOBILE := 4

## Division 2 near-miss suppression & supersonic whiz-by parameters.
const SUPPRESSION_RADIUS := 2.1
const SUPPRESSION_AMOUNT := 18.0
const WHIZ_RADIUS := 2.5
const WHIZ_MIN_TRAVEL_DIST := 1.6
const WHIZ_COOLDOWN_MSEC := 115
## Moving Doppler whiz: a per-bolt AudioStreamPlayer3D is only armed once the bolt is within 14 m of
## the listener on a near-miss trajectory (zero overhead for the other 32-actor bolts) and fires
## WHIZ_LEAD_SEC before closest approach so the whoosh peak lands as it passes the head.
const WHIZ_ARM_DISTANCE := 14.0
const WHIZ_LEAD_SEC := 0.085
const WORLD_IMPACT_AUDIO_COOLDOWN_MSEC := 45
const ARMOR_BREAK_AUDIO_COOLDOWN_MSEC := 55

## Ionized slipstream wake trail constants (trailing +Z behind bolt core).
const WAKE_BASE_LEN := 1.5
const WAKE_BOOST_SCALE := 1.45
const WAKE_MIN_TRAVEL_VISIBLE := 0.08

static var _active_lit_bolts: Array = []
static var prop_shield_blocks_total: int = 0
static var _last_whiz_msec: int = 0
static var _whiz_rr: int = 0
static var _last_world_impact_msec: int = 0
static var _world_impact_rr: int = 0
static var _last_armor_break_msec: int = 0
static var _cached_wake_mesh: ArrayMesh = null
static var _cached_wake_mat_blue: StandardMaterial3D = null
static var _cached_wake_mat_golden: StandardMaterial3D = null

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
var is_overcharged: bool = false
var is_remote_visual: bool = false

var _age: float = 0.0
var _alive: bool = true
var _exclude: Array[RID] = []
var _ignored_rids: Array[RID] = []
var _passed_ids: PackedInt64Array = PackedInt64Array()
var _suppressed_ids: PackedInt64Array = PackedInt64Array()
var _passed_through_last_hit: bool = false
var _whiz_played: bool = false
var _whiz_player: AudioStreamPlayer3D = null
var _whiz_self_checked: bool = false
var _rng := RandomNumberGenerator.new()
var _ray_query: PhysicsRayQueryParameters3D = null
var _supp_ray_query: PhysicsRayQueryParameters3D = null
var _core_material: Material
var _glow_material: Material
var _wake_material: StandardMaterial3D = null
var _light: OmniLight3D
var _visual: Node3D
var _core_mesh_node: MeshInstance3D = null
var _halo_mesh_node: MeshInstance3D = null
var _wake_mesh_node: MeshInstance3D = null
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
	_ensure_ray_queries()
	_ensure_collision_shape()
	_build_visuals()
	if direction.length_squared() < 0.0001:
		direction = -global_basis.z
	direction = direction.normalized()
	_acquire_light_slot()
	_orient()


func _exit_tree() -> void:
	_stop_moving_whiz()
	_release_light_slot()
	_exclude.clear()
	_ignored_rids.clear()
	_passed_ids.clear()
	_suppressed_ids.clear()
	_ray_query = null
	_supp_ray_query = null


## Factory: creates, parents, and launches a bolt.
static func create(parent: Node, origin: Vector3, dir: Vector3, shooter_node: Node3D, team_name: String = "trooper") -> BlasterBolt:
	var bolt := BlasterBolt.new()
	parent.add_child(bolt)
	bolt.launch(origin, dir, shooter_node, team_name)
	return bolt


func set_overcharged(enabled: bool) -> void:
	is_overcharged = enabled
	_refresh_wake_material()
	_update_visual_muzzle_clamp()


func launch(origin: Vector3, dir: Vector3, shooter_node: Node3D, team_name: String = "trooper") -> void:
	if is_inside_tree():
		global_position = origin
	else:
		position = origin
	var valid_shooter_node: Node3D = shooter_node if is_instance_valid(shooter_node) else null
	direction = dir.normalized() if dir.length_squared() > 0.0001 else Vector3.FORWARD
	shooter = valid_shooter_node
	original_shooter = valid_shooter_node
	deflected_by = null
	team = team_name
	was_deflected = false
	is_perfect_deflect = false
	speed = DEFAULT_SPEED if speed <= 0.0 else speed
	_age = 0.0
	_traveled_dist = 0.0
	_alive = true
	_whiz_played = false
	_whiz_self_checked = false
	_stop_moving_whiz()
	_passed_through_last_hit = false
	_exclude.clear()
	_ignored_rids.clear()
	_passed_ids.clear()
	_suppressed_ids.clear()
	_has_shooter_origin = false
	_ensure_ray_queries()
	if valid_shooter_node != null:
		if valid_shooter_node is CollisionObject3D:
			_exclude.append((valid_shooter_node as CollisionObject3D).get_rid())
		if valid_shooter_node.has_method("get_aim_origin"):
			_shooter_chest_origin = valid_shooter_node.call("get_aim_origin") as Vector3
			_has_shooter_origin = true
		else:
			_shooter_chest_origin = valid_shooter_node.global_position + Vector3.UP * 1.32
			_has_shooter_origin = true
	_acquire_light_slot()
	_refresh_wake_material()
	_orient()
	_update_visual_muzzle_clamp()
	# Muzzle directivity hint: the shooter's shot SFX (played right after the bolt spawns) gets a real
	# emission cone from this origin + direction inside AudioManager.
	if AudioManager != null and AudioManager.has_method("register_muzzle_hint"):
		AudioManager.register_muzzle_hint(origin, direction)
	# World-wall muzzle occlusion guard: never let a bolt materialize on the far side of a wall.
	if not is_remote_visual and _has_shooter_origin and is_inside_tree():
		var w := get_world_3d()
		if w != null and w.direct_space_state != null and _shooter_chest_origin.distance_squared_to(origin) > 0.0025:
			_ray_query.from = _shooter_chest_origin
			_ray_query.to = origin
			_ray_query.collision_mask = WORLD_WALL_MASK
			_ray_query.exclude = _exclude
			_ray_query.collide_with_areas = false
			_ray_query.collide_with_bodies = true
			_ray_query.hit_from_inside = true
			_ray_query.hit_back_faces = true
			var whit: Dictionary = w.direct_space_state.intersect_ray(_ray_query)
			if not whit.is_empty():
				var wcol_raw: Variant = whit.get("collider", null)
				var wcol: Object = wcol_raw as Object if is_instance_valid(wcol_raw) else null
				_handle_hit(wcol, whit["position"], whit["normal"])
				return
	if AudioManager.has_method("report_noise"):
		AudioManager.report_noise(origin, 35.0, team_name)


# ==============================================================================
# MOVEMENT (SWEPT RAYCAST + NEAR-MISS SUPPRESSION)
# ==============================================================================

func _physics_process(delta: float) -> void:
	if not _alive:
		return
	_age += delta
	if _age >= lifetime:
		_expire()
		return
	if _light != null and is_instance_valid(_light) and _has_light_slot and _light.visible:
		_light.light_energy = _base_light_energy * (0.94 + 0.06 * sin(_age * 78.0 + _flicker_phase))
	_tick_moving_whiz()
	var from: Vector3 = global_position
	var to: Vector3 = from + direction * speed * delta
	# P0-5: Swept segment-to-segment test against active VR blades BEFORE world/character raycasts.
	if _try_vr_blade_intercept(from, to):
		return
	var world := get_world_3d()
	if world == null or world.direct_space_state == null:
		_check_near_miss_suppression_and_whiz(from, to, null, null)
		global_position = to
		_traveled_dist += from.distance_to(to)
		_update_visual_muzzle_clamp()
		return
	var space := world.direct_space_state
	_ensure_ray_queries()
	var exclude: Array[RID] = _exclude.duplicate()
	for irid in _ignored_rids:
		if not exclude.has(irid):
			exclude.append(irid)
	var self_rid: RID = get_rid()
	if not exclude.has(self_rid):
		exclude.append(self_rid)
	var hit_empty: bool = false
	for attempt in MAX_PASS_THROUGH:
		_ray_query.from = from
		_ray_query.to = to
		_ray_query.collision_mask = HIT_MASK
		_ray_query.exclude = exclude
		_ray_query.collide_with_areas = false
		_ray_query.collide_with_bodies = true
		_ray_query.hit_from_inside = true
		_ray_query.hit_back_faces = true
		var hit: Dictionary = space.intersect_ray(_ray_query)
		if hit.is_empty():
			hit_empty = true
			break
		var col_v: Variant = hit.get("collider", null)
		var col: Object = col_v as Object if (col_v != null and is_instance_valid(col_v)) else null
		var hit_rid: RID = hit["rid"]
		if _should_pass_through(col):
			if not exclude.has(hit_rid):
				exclude.append(hit_rid)
			continue
		var hit_pos: Vector3 = hit["position"]
		var hit_nrm: Vector3 = hit["normal"]
		var direct_char: CharacterBase = col as CharacterBase
		# Run near-miss suppression & whiz BEFORE _handle_hit() (using pre-deflection team)
		# so deflected/ricocheted bolts NEVER backwards-suppress friendly units on the incoming ray!
		_check_near_miss_suppression_and_whiz(from, hit_pos, space, direct_char)
		_passed_through_last_hit = false
		_handle_hit(col, hit_pos, hit_nrm)
		if _passed_through_last_hit and _alive:
			if not exclude.has(hit_rid):
				exclude.append(hit_rid)
			continue
		return
	if not hit_empty:
		# Exhausted all MAX_PASS_THROUGH hits (e.g., dense squad formation): perform a final
		# WORLD_WALL_MASK raycast so bolts can NEVER tunnel through solid walls or cover!
		_ray_query.from = from
		_ray_query.to = to
		_ray_query.collision_mask = WORLD_WALL_MASK
		_ray_query.exclude = exclude
		_ray_query.collide_with_areas = false
		_ray_query.collide_with_bodies = true
		_ray_query.hit_from_inside = true
		_ray_query.hit_back_faces = true
		var wall_hit: Dictionary = space.intersect_ray(_ray_query)
		if not wall_hit.is_empty():
			var w_col_v: Variant = wall_hit.get("collider", null)
			var w_col: Object = w_col_v as Object if (w_col_v != null and is_instance_valid(w_col_v)) else null
			var w_pos: Vector3 = wall_hit["position"]
			var w_nrm: Vector3 = wall_hit["normal"]
			_check_near_miss_suppression_and_whiz(from, w_pos, space, null)
			_handle_hit(w_col, w_pos, w_nrm)
			return
	_check_near_miss_suppression_and_whiz(from, to, space, null)
	global_position = to
	_traveled_dist += from.distance_to(to)
	_update_visual_muzzle_clamp()


## Division 2 near-miss suppression pressure (the supersonic whiz-by is now a moving Doppler emitter,
## see `_tick_moving_whiz()`).
func _check_near_miss_suppression_and_whiz(
	seg_from: Vector3,
	seg_to: Vector3,
	space: PhysicsDirectSpaceState3D,
	direct_hit_char: CharacterBase
) -> void:
	if not is_inside_tree():
		return
	var seg: Vector3 = seg_to - seg_from
	var seg_len_sq: float = seg.length_squared()
	if seg_len_sq < 0.00001:
		return
	var seg_len: float = sqrt(seg_len_sq)

	# Authoritative near-miss suppression sweep against opposing living characters (at most once per bolt/target).
	if is_remote_visual:
		return
	var tree := get_tree()
	if tree == null:
		return
	var groups: PackedStringArray
	if team == "trooper":
		groups = PackedStringArray(["jedi"])
	elif team == "jedi":
		groups = PackedStringArray(["trooper"])
	else:
		groups = PackedStringArray(["jedi", "trooper"])
	var radius_sq: float = SUPPRESSION_RADIUS * SUPPRESSION_RADIUS
	var broad_r: float = SUPPRESSION_RADIUS + seg_len + 0.65
	var broad_r_sq: float = broad_r * broad_r
	for grp in groups:
		for raw_n: Variant in tree.get_nodes_in_group(grp):
			if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
				continue
			var target := raw_n as CharacterBase
			if target.is_dead or target.team == team:
				continue
			if target == direct_hit_char:
				continue
			var tid: int = target.get_instance_id()
			if _suppressed_ids.has(tid) or _passed_ids.has(tid):
				continue
			var chest_pos: Vector3 = target.get_chest_position()
			if chest_pos.distance_squared_to(seg_to) > broad_r_sq:
				continue
			var t_c: float = clampf((chest_pos - seg_from).dot(seg) / seg_len_sq, 0.0, 1.0)
			var closest_c: Vector3 = seg_from + seg * t_c
			var d_sq: float = closest_c.distance_squared_to(chest_pos)
			var head_y: float = HEAD_HEIGHT_CROUCH if target.is_crouching else HEAD_HEIGHT_STAND
			var head_pos: Vector3 = target.global_position + Vector3(0.0, head_y, 0.0)
			var t_h: float = clampf((head_pos - seg_from).dot(seg) / seg_len_sq, 0.0, 1.0)
			var closest_h: Vector3 = seg_from + seg * t_h
			var d_head_sq: float = closest_h.distance_squared_to(head_pos)
			var closest_pt: Vector3 = closest_c
			var check_pt: Vector3 = chest_pos
			if d_head_sq < d_sq:
				d_sq = d_head_sq
				closest_pt = closest_h
				check_pt = head_pos
			if d_sq > radius_sq:
				continue
			# Quick room-wall occlusion check (slightly above head crest so low cover still permits overhead suppression).
			if space != null and _supp_ray_query != null and closest_pt.distance_squared_to(check_pt) > 0.04:
				_supp_ray_query.from = closest_pt
				_supp_ray_query.to = check_pt + Vector3(0.0, 0.35, 0.0)
				_supp_ray_query.collision_mask = WORLD_WALL_MASK
				_supp_ray_query.exclude = _exclude
				_supp_ray_query.collide_with_areas = false
				_supp_ray_query.collide_with_bodies = true
				_supp_ray_query.hit_from_inside = false
				if not space.intersect_ray(_supp_ray_query).is_empty():
					continue
			_suppressed_ids.append(tid)
			if target.has_method("apply_suppression"):
				target.call("apply_suppression", SUPPRESSION_AMOUNT, seg_from)


func _try_vr_blade_intercept(from: Vector3, to: Vector3) -> bool:
	if not is_inside_tree() or team == "jedi" or was_deflected:
		return false
	for raw_blade: Variant in get_tree().get_nodes_in_group("vr_blades"):
		if not is_instance_valid(raw_blade) or not (raw_blade is Node):
			continue
		var blade_node := raw_blade as Node
		if not blade_node.has_method("get_vr_blade_sweep"):
			continue
		var sweep: Dictionary = blade_node.call("get_vr_blade_sweep")
		if not bool(sweep.get("ignited", false)):
			continue
		var owner_jedi: Variant = sweep.get("jedi", null)
		if is_instance_valid(owner_jedi) and is_instance_valid(shooter) and owner_jedi == shooter:
			continue
		var radius: float = float(sweep.get("radius", 0.22))
		var cur_base: Vector3 = sweep.get("base", Vector3.ZERO)
		var cur_tip: Vector3 = sweep.get("tip", Vector3.ZERO)
		var prev_base: Vector3 = sweep.get("prev_base", cur_base)
		var prev_tip: Vector3 = sweep.get("prev_tip", cur_tip)
		var best_d: float = 1e9
		var best_pt: Vector3 = cur_base
		# 5-sample swept blade ribbon across the physics tick (zero fast-swing tunneling!)
		for step_i in 5:
			var frac: float = float(step_i) * 0.25
			var sb: Vector3 = prev_base.lerp(cur_base, frac)
			var st: Vector3 = prev_tip.lerp(cur_tip, frac)
			var pts: Array[Vector3] = Lightsaber.closest_points_segments(from, to, sb, st)
			var d: float = pts[0].distance_to(pts[1])
			if d < best_d:
				best_d = d
				best_pt = pts[1]
		# Forgiving 90 ms reflex blade-trail grace check so quick wrist flicks catch bolts reliably
		var trail: Variant = sweep.get("recent_sweeps", null)
		if best_d > radius and trail is Array:
			var trail_r: float = radius * 0.90
			for entry in (trail as Array):
				if typeof(entry) != TYPE_DICTIONARY:
					continue
				var tb: Vector3 = entry.get("base", cur_base)
				var tt: Vector3 = entry.get("tip", cur_tip)
				var pts_t: Array[Vector3] = Lightsaber.closest_points_segments(from, to, tb, tt)
				var d_t: float = pts_t[0].distance_to(pts_t[1])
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
	for raw_blade: Variant in get_tree().get_nodes_in_group("vr_blades"):
		if not is_instance_valid(raw_blade) or not (raw_blade is Node):
			continue
		var blade_node := raw_blade as Node
		if not blade_node.has_method("get_vr_blade_sweep"):
			continue
		var sweep: Dictionary = blade_node.call("get_vr_blade_sweep")
		var sw_jedi: Variant = sweep.get("jedi", null)
		if not bool(sweep.get("ignited", false)) or not is_instance_valid(sw_jedi) or sw_jedi != target_jedi:
			continue
		var guard_r: float = float(sweep.get("body_guard_radius", 0.42))
		var cur_b: Vector3 = sweep.get("base", Vector3.ZERO)
		var cur_t: Vector3 = sweep.get("tip", Vector3.ZERO)
		var pts: Array[Vector3] = Lightsaber.closest_points_segments(hit_pos - direction * 0.18, hit_pos + direction * 0.18, cur_b, cur_t)
		if pts[0].distance_to(pts[1]) <= guard_r:
			var res: String = str(blade_node.call("on_swept_bolt_hit", self, pts[1]))
			if res == "perfect" or res == "block":
				return true
	return false


func _should_pass_through(col: Object) -> bool:
	if not is_instance_valid(col):
		return false
	var c: CharacterBase = col as CharacterBase if col is CharacterBase else null
	if c != null:
		if c.is_dead or c.team == team:
			return true
		if _passed_ids.has(c.get_instance_id()):
			return true
	return false


func _is_character_invulnerable(c: CharacterBase) -> bool:
	if c == null or not is_instance_valid(c):
		return false
	if c.invulnerable_timer > 0.0:
		return true
	if c.has_method("is_invulnerable") and bool(c.call("is_invulnerable")):
		return true
	return false


func _register_pass_through(c: CharacterBase) -> void:
	var cid: int = c.get_instance_id()
	if not _passed_ids.has(cid):
		_passed_ids.append(cid)
	var crid: RID = c.get_rid()
	if not _ignored_rids.has(crid):
		_ignored_rids.append(crid)
	if not _exclude.has(crid):
		_exclude.append(crid)
	_passed_through_last_hit = true


func _is_headshot_hit(target: CharacterBase, hit_pos: Vector3) -> bool:
	if target == null or not is_instance_valid(target):
		return false
	if target.skeleton != null and is_instance_valid(target.skeleton) and target.skeleton.is_inside_tree():
		var head_idx: int = target.skeleton.find_bone("Head")
		if head_idx >= 0:
			var head_world: Vector3 = (target.skeleton.global_transform * target.skeleton.get_bone_global_pose(head_idx)).origin
			var head_center: Vector3 = head_world + Vector3(0.0, 0.07, 0.0)
			if hit_pos.distance_to(head_center) <= HEAD_BONE_RADIUS or hit_pos.y >= head_world.y - 0.03:
				return true
			return false
	var thresh: float = HEAD_HEIGHT_CROUCH if target.is_crouching else HEAD_HEIGHT_STAND
	return hit_pos.y >= target.global_position.y + thresh


func _handle_hit(col: Object, pos: Vector3, normal: Vector3) -> void:
	var valid_col: Object = col if is_instance_valid(col) else null
	var hit_nrm: Vector3 = normal.normalized() if normal.length_squared() > 0.0001 else -direction
	if is_remote_visual:
		var remote_char: CharacterBase = valid_col as CharacterBase if (valid_col != null and valid_col is CharacterBase) else null
		if remote_char != null:
			if _passed_ids.has(remote_char.get_instance_id()) or _is_character_invulnerable(remote_char):
				if remote_char.is_player_controlled and remote_char.is_locally_simulated() and remote_char.has_method("try_trigger_precision_evade"):
					remote_char.call("try_trigger_precision_evade", global_position, self)
				_register_pass_through(remote_char)
				return
		VfxManager.spawn_spark_burst(pos + hit_nrm * 0.02, bolt_color.lerp(Color(1.0, 0.82, 0.45), 0.35), 8, hit_nrm, 42.0)
		VfxManager.spawn_impact_flash(pos + hit_nrm * 0.18, bolt_color.lerp(Color(1.0, 0.82, 0.5), 0.35), 5.6, 7.0, 0.14)
		if remote_char == null:
			_play_world_impact_audio(pos, valid_col)
			if VfxManager.has_method("spawn_blaster_scorch_mark"):
				var p_remote: PhysicsProp = valid_col as PhysicsProp if (valid_col != null and valid_col is PhysicsProp) else null
				VfxManager.call("spawn_blaster_scorch_mark", pos, hit_nrm, 0.22, p_remote if p_remote != null else null)
		var remote_col_node: Node = valid_col as Node if (valid_col != null and valid_col is Node) else null
		bolt_hit_typed.emit(remote_col_node, pos, "remote")
		bolt_hit.emit(remote_col_node, pos)
		_expire()
		return

	var c: CharacterBase = valid_col as CharacterBase if (valid_col != null and valid_col is CharacterBase) else null
	if c != null:
		# Final wall-occlusion safety check so bolts grazing doorway jambs/thin walls never hurt characters behind walls.
		var w := get_world_3d()
		if w != null and w.direct_space_state != null:
			var check_from: Vector3 = global_position
			if check_from.distance_squared_to(pos) > 0.0025:
				_ensure_ray_queries()
				_ray_query.from = check_from
				_ray_query.to = pos
				_ray_query.collision_mask = WORLD_WALL_MASK
				_ray_query.exclude = _exclude
				_ray_query.collide_with_areas = false
				_ray_query.collide_with_bodies = true
				_ray_query.hit_from_inside = true
				_ray_query.hit_back_faces = true
				var wall_hit: Dictionary = w.direct_space_state.intersect_ray(_ray_query)
				if not wall_hit.is_empty():
					var wpos: Vector3 = wall_hit["position"]
					if check_from.distance_squared_to(wpos) < check_from.distance_squared_to(pos) - 0.002:
						var wcol_raw: Variant = wall_hit.get("collider", null)
						var wcol_obj: Object = wcol_raw as Object if is_instance_valid(wcol_raw) else null
						_handle_hit(wcol_obj, wpos, wall_hit["normal"])
						return

		# P0 Precision Evade & Dodge i-Frame Clean Pass-Through:
		# BEFORE sparks, deflects, damage, hitmarkers, or expiring, let bolts fly cleanly through dodging characters!
		if _passed_ids.has(c.get_instance_id()):
			_passed_through_last_hit = true
			return
		var invuln_now: bool = _is_character_invulnerable(c)
		var evaded: bool = invuln_now
		if invuln_now:
			if c.has_method("try_trigger_precision_evade"):
				c.call("try_trigger_precision_evade", global_position, self)
		elif c.has_method("try_trigger_precision_evade"):
			if bool(c.call("try_trigger_precision_evade", global_position, self)):
				evaded = true
		if evaded:
			_register_pass_through(c)
			return

		var valid_shooter: Node = shooter if (shooter != null and is_instance_valid(shooter)) else null
		var triggered_guard_break: bool = false
		if c.is_in_group("jedi") and team != "jedi":
			if _try_vr_body_proximity_guard(c, pos):
				return
			global_position = pos - direction * 0.05
			var was_defending_pre: bool = c.is_defending
			var was_gb_pre: bool = bool(c.get("is_guard_broken")) if ("is_guard_broken" in c) else false
			var res: String = c.try_deflect_bolt(self)
			if res == "perfect":
				var src_shooter: Node = original_shooter if is_instance_valid(original_shooter) else valid_shooter
				TrooperAI.notify_perfect_deflect(pos, src_shooter)
				deflect(compute_perfect_return_dir(pos, c), c, true)
				return
			if res == "block":
				_notify_shooter_hit(valid_shooter, false, false, pos, "guard_block", true)
				deflect(compute_block_deflect_dir(pos), c, false)
				return
			if res == "guard_break":
				triggered_guard_break = true
			elif res == "none" and was_defending_pre:
				var is_gb_now: bool = bool(c.get("is_guard_broken")) if ("is_guard_broken" in c) else false
				if (is_gb_now and not was_gb_pre) or (not c.is_defending and c.stun_timer > 0.0):
					triggered_guard_break = true

		var is_headshot: bool = (not was_deflected) and _is_headshot_hit(c, pos)
		var final_dmg: float = damage * (HEADSHOT_MULTIPLIER if is_headshot else 1.0)
		var was_alive: bool = not c.is_dead
		var kb: Vector3 = direction * (6.0 if final_dmg >= 50.0 else (2.4 if is_headshot else 1.6))
		c.set_pending_damage_kind("deflect" if was_deflected else ("headshot" if is_headshot else "blaster"))
		c.apply_damage(final_dmg, valid_shooter, pos, kb)
		var is_kill: bool = was_alive and is_instance_valid(c) and c.is_dead
		var hit_kind: String = _resolve_character_hit_kind(c, is_headshot, triggered_guard_break) if is_instance_valid(c) else "flesh"
		_notify_shooter_hit(valid_shooter, is_headshot, is_kill, pos, hit_kind, false)
		_spawn_typed_character_impact_fx(pos, hit_nrm, hit_kind)
		var emit_c: Node = c if is_instance_valid(c) else null
		bolt_hit_typed.emit(emit_c, pos, hit_kind)
		bolt_hit.emit(emit_c, pos)
		_expire()
		return

	var prop: PhysicsProp = valid_col as PhysicsProp if (valid_col != null and valid_col is PhysicsProp) else null
	if prop != null:
		# v1.31.0 I4: Telekinetic Force-Grab Prop Shield! A Jedi holding a PhysicsProp in front of them
		# cleanly blocks & ricochets incoming enemy blaster fire off the suspended shield object!
		if prop.is_force_grabbed and prop.force_holder != null and is_instance_valid(prop.force_holder):
			var holder_team: String = str(prop.force_holder.get("team"))
			if holder_team != team and not was_deflected:
				prop_shield_blocks_total += 1
				prop.apply_impulse(direction * 0.45, pos - prop.global_position)
				var ricochet_dir: Vector3 = (direction.bounce(hit_nrm) + Vector3(0.0, 0.16, 0.0)).normalized()
				VfxManager.spawn_force_ring(pos + hit_nrm * 0.06, hit_nrm, 1.35)
				VfxManager.spawn_spark_burst(pos + hit_nrm * 0.03, Color(0.45, 0.88, 1.0), 14, hit_nrm, 58.0)
				deflect(ricochet_dir, prop.force_holder, false)
				return
		prop.apply_impulse(direction * 1.6, pos - prop.global_position)
		if was_deflected and prop.has_method("take_deflected_bolt_hit"):
			var safe_def: Node3D = deflected_by if (deflected_by != null and is_instance_valid(deflected_by)) else null
			prop.call("take_deflected_bolt_hit", damage, is_perfect_deflect, safe_def, pos, direction)
		elif prop.has_method("take_prop_damage"):
			prop.call("take_prop_damage", damage, pos, direction * 4.5 + Vector3.UP * 1.4)
		var safe_prop: PhysicsProp = prop if is_instance_valid(prop) else null
		var prop_surface: String = _classify_world_surface(pos, safe_prop)
		var prop_spark_col: Color = Color(0.84, 0.94, 1.0) if prop_surface == "metal" else Color(1.0, 0.82, 0.5)
		VfxManager.spawn_spark_burst(pos + hit_nrm * 0.02, prop_spark_col, 9, hit_nrm, 48.0)
		VfxManager.spawn_impact_flash(pos + hit_nrm * 0.18, bolt_color.lerp(prop_spark_col, 0.40), 6.2, 7.5, 0.15)
		_play_world_impact_audio(pos, safe_prop)
		if VfxManager.has_method("spawn_blaster_scorch_mark"):
			VfxManager.call("spawn_blaster_scorch_mark", pos, hit_nrm, 0.22, safe_prop)
		bolt_hit_typed.emit(safe_prop, pos, prop_surface)
		bolt_hit.emit(safe_prop, pos)
		_expire()
		return

	if valid_col != null and valid_col.has_meta("temple_holocron_shrine"):
		var tsys_raw: Variant = valid_col.get_meta("temple_holocron_shrine")
		var sid: String = str(valid_col.get_meta("shrine_id", ""))
		if is_instance_valid(tsys_raw) and tsys_raw is Node and (tsys_raw as Node).has_method("apply_shrine_damage"):
			var vs: Node = shooter if (shooter != null and is_instance_valid(shooter)) else null
			(tsys_raw as Node).call("apply_shrine_damage", sid, damage, pos, vs)
	if valid_col != null and valid_col.has_meta("temple_blast_door"):
		var bdoor_raw: Variant = valid_col.get_meta("temple_blast_door")
		if is_instance_valid(bdoor_raw) and bdoor_raw is Node and (bdoor_raw as Node).has_method("apply_blaster_hit"):
			(bdoor_raw as Node).call("apply_blaster_hit", damage, pos)
	if pos.x > 123.0 and absf(pos.z) < 25.5 and pos.y > 0.2 and pos.y < 18.0:
		# M4 Hangar atmospheric containment force-field impact ripple!
		VfxManager.spawn_force_ring(pos, Vector3.LEFT, 2.2)
		VfxManager.spawn_impact_flash(pos, Color(0.24, 0.86, 1.0), 6.2, 5.5, 0.18)
	var world_surface: String = _classify_world_surface(pos, valid_col)
	var world_spark_col: Color = Color(0.84, 0.94, 1.0) if world_surface == "metal" else Color(1.0, 0.78, 0.45)
	VfxManager.spawn_spark_burst(pos + hit_nrm * 0.02, world_spark_col, 9, hit_nrm, 50.0)
	VfxManager.spawn_impact_flash(pos + hit_nrm * 0.18, bolt_color.lerp(world_spark_col, 0.42), 6.2, 7.5, 0.15)
	_play_world_impact_audio(pos, valid_col)
	if VfxManager.has_method("spawn_blaster_scorch_mark"):
		VfxManager.call("spawn_blaster_scorch_mark", pos, hit_nrm, 0.22, null)
	var world_col_node: Node = valid_col as Node if (valid_col != null and valid_col is Node) else null
	bolt_hit_typed.emit(world_col_node, pos, world_surface)
	bolt_hit.emit(world_col_node, pos)
	_expire()


func _resolve_character_hit_kind(c: CharacterBase, is_headshot: bool, triggered_guard_break: bool) -> String:
	if triggered_guard_break:
		return "guard_break"
	var raw_kind: String = ""
	if "last_hit_kind" in c:
		var k_val: Variant = c.get("last_hit_kind")
		if k_val != null:
			raw_kind = str(k_val)
	if raw_kind == "armor_break":
		return "armor_break"
	if is_headshot:
		return "headshot"
	if raw_kind == "armor" or raw_kind == "flesh" or raw_kind == "guard_break":
		return raw_kind
	if c.is_in_group("trooper"):
		if "armor" in c:
			var rem_armor: float = float(c.get("armor"))
			return "armor" if rem_armor > 0.0 else "flesh"
		return "armor"
	return "flesh"


func _notify_shooter_hit(valid_shooter: Node, is_headshot: bool, is_kill: bool, pos: Vector3, hit_kind: String, typed_only: bool) -> void:
	if valid_shooter == null or not is_instance_valid(valid_shooter):
		return
	if "last_confirmed_hit_kind" in valid_shooter:
		valid_shooter.set("last_confirmed_hit_kind", hit_kind)
	if valid_shooter.has_method("notify_hit_feedback"):
		valid_shooter.call("notify_hit_feedback", hit_kind, is_headshot, is_kill, pos)
		return
	if valid_shooter.has_method("notify_hit_confirmed"):
		if valid_shooter.get_method_argument_count(&"notify_hit_confirmed") >= 4:
			valid_shooter.call("notify_hit_confirmed", is_headshot, is_kill, pos, hit_kind)
		elif not typed_only:
			valid_shooter.call("notify_hit_confirmed", is_headshot, is_kill, pos)


func _spawn_typed_character_impact_fx(pos: Vector3, hit_nrm: Vector3, hit_kind: String) -> void:
	match hit_kind:
		"guard_break":
			# Canonical guard-break burst & 3D SFX are fired by CharacterBase.apply_posture_damage().
			VfxManager.spawn_spark_burst(pos, Color(1.0, 0.72, 0.22), 14, hit_nrm, 58.0)
			VfxManager.spawn_impact_flash(pos + hit_nrm * 0.18, Color(1.0, 0.74, 0.24), 8.2, 8.5, 0.20)
		"armor_break":
			# Canonical armor-break burst & 3D SFX are fired by CharacterBase._apply_damage_local().
			VfxManager.spawn_spark_burst(pos, Color(0.84, 0.96, 1.0), 12, hit_nrm, 52.0)
			VfxManager.spawn_impact_flash(pos + hit_nrm * 0.18, Color(0.82, 0.96, 1.0), 8.4, 8.5, 0.19)
		"headshot":
			VfxManager.spawn_spark_burst(pos, Color(1.0, 0.90, 0.42), 14, hit_nrm, 46.0)
			VfxManager.spawn_impact_flash(pos + hit_nrm * 0.18, Color(1.0, 0.88, 0.38), 7.8, 7.8, 0.16)
		"armor":
			VfxManager.spawn_spark_burst(pos, Color(0.76, 0.92, 1.0), 10, hit_nrm, 42.0)
			VfxManager.spawn_impact_flash(pos + hit_nrm * 0.18, Color(0.68, 0.88, 1.0), 6.4, 7.2, 0.14)
		_:
			# Unarmored flesh / Jedi robes
			var flesh_col: Color = Color(1.0, 0.70, 0.34)
			VfxManager.spawn_spark_burst(pos, flesh_col, 8, hit_nrm, 38.0)
			VfxManager.spawn_impact_flash(pos + hit_nrm * 0.18, bolt_color.lerp(flesh_col, 0.48), 6.0, 7.0, 0.14)


func _classify_world_surface(pos: Vector3, col: Object) -> String:
	if col != null and is_instance_valid(col):
		if col is PhysicsProp:
			var prop: PhysicsProp = col as PhysicsProp
			var pid: String = prop.prop_id.to_lower()
			if prop.is_explosive or pid.contains("metal") or pid.contains("crate") or pid.contains("console") or pid.contains("droid"):
				return "metal"
		if col is Node:
			var cname: String = String((col as Node).name).to_lower()
			if cname.contains("metal") or cname.contains("door") or cname.contains("hull") or cname.contains("grate") or cname.contains("hangar"):
				return "metal"
	if AudioManager.has_method("detect_floor_surface"):
		var surf: String = str(AudioManager.call("detect_floor_surface", pos))
		if surf == "metal":
			return "metal"
	return "stone"


func _play_world_impact_audio(pos: Vector3, col: Object) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var now_ms: int = Time.get_ticks_msec()
	if now_ms - _last_world_impact_msec < WORLD_IMPACT_AUDIO_COOLDOWN_MSEC:
		return
	_last_world_impact_msec = now_ms
	var sfx_key: String = "bolt_impact_stone_1" if (_world_impact_rr % 2) == 0 else "bolt_impact_stone_2"
	_world_impact_rr += 1
	var surface: String = _classify_world_surface(pos, col)
	var pitch_scale: float = 1.10 if surface == "metal" else 0.96
	AudioManager.play_3d(sfx_key, pos, -6.0, 0.06, pitch_scale)


# ==============================================================================
# DEFLECTION
# ==============================================================================

## Direction from `from_pos` to an AI-chosen redirect flanker (when present) or straight back to the shooter's chest.
func compute_perfect_return_dir(from_pos: Vector3, deflector: CharacterBase = null) -> Vector3:
	if deflector != null and is_instance_valid(deflector) and deflector.has_method("get_ai_deflect_redirect_target"):
		var redir_v: Variant = deflector.call("get_ai_deflect_redirect_target", self)
		if is_instance_valid(redir_v) and redir_v is Node3D and (redir_v as Node3D).is_inside_tree():
			var redir_char: CharacterBase = redir_v as CharacterBase if redir_v is CharacterBase else null
			if redir_char == null or not redir_char.is_dead:
				var aim_r: Vector3 = redir_char.get_chest_position() if redir_char != null else ((redir_v as Node3D).global_position + SHOOTER_CHEST_OFFSET)
				var dr: Vector3 = aim_r - from_pos
				if dr.length_squared() > 0.0001:
					return dr.normalized()
	var target: Node3D = original_shooter if is_instance_valid(original_shooter) else (shooter if is_instance_valid(shooter) else null)
	var target_char: CharacterBase = target as CharacterBase if (target != null and target is CharacterBase) else null
	var target_alive: bool = target != null and target.is_inside_tree() and (target_char == null or not target_char.is_dead)
	if target_alive and ("is_destroyed" in target) and bool(target.get("is_destroyed")):
		target_alive = false
	if target_alive:
		var aim: Vector3 = (target.call("get_aim_origin") as Vector3) if target.has_method("get_aim_origin") else (target_char.get_chest_position() if target_char != null else (target.global_position + SHOOTER_CHEST_OFFSET))
		var d: Vector3 = aim - from_pos
		if d.length_squared() > 0.0001:
			return d.normalized()
	# P2-9: Original shooter is dead — retarget a living hostile inside a 25 deg cone around -direction.
	var base_dir: Vector3 = -direction.normalized() if direction.length_squared() > 0.0001 else Vector3.FORWARD
	if is_inside_tree():
		var cos_cone: float = cos(deg_to_rad(25.0))
		var best_dir: Vector3 = Vector3.ZERO
		var best_dot: float = cos_cone
		for raw_n: Variant in get_tree().get_nodes_in_group("trooper"):
			if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
				continue
			var c := raw_n as CharacterBase
			if c.is_dead or c.team == "jedi":
				continue
			var to: Vector3 = c.get_chest_position() - from_pos
			var lsq: float = to.length_squared()
			if lsq < 0.25 or lsq > 4900.0:
				continue
			var nd: Vector3 = to / sqrt(lsq)
			var dt: float = nd.dot(base_dir)
			if dt > best_dot:
				best_dot = dt
				best_dir = nd
		for raw_rem: Variant in get_tree().get_nodes_in_group("dojo_remote"):
			if not is_instance_valid(raw_rem) or not (raw_rem is Node3D):
				continue
			var rem := raw_rem as Node3D
			if ("is_destroyed" in rem) and bool(rem.get("is_destroyed")):
				continue
			var to_r: Vector3 = rem.global_position - from_pos
			var lsq_r: float = to_r.length_squared()
			if lsq_r < 0.25 or lsq_r > 4900.0:
				continue
			var nd_r: Vector3 = to_r / sqrt(lsq_r)
			var dt_r: float = nd_r.dot(base_dir)
			if dt_r > best_dot:
				best_dot = dt_r
				best_dir = nd_r
		if best_dir != Vector3.ZERO:
			return best_dir
	return base_dir


## Safe held-block deflection: rotated 25..55 deg away from the shooter line (never straight back).
func compute_block_deflect_dir(from_pos: Vector3) -> Vector3:
	var to_shooter: Vector3 = compute_perfect_return_dir(from_pos)
	var axis: Vector3 = Vector3.UP if absf(to_shooter.dot(Vector3.UP)) < 0.9 else Vector3.RIGHT
	var side: float = 1.0 if _rng.randf() < 0.5 else -1.0
	var angle: float = deg_to_rad(_rng.randf_range(BLOCK_DEFLECT_MIN_DEG, BLOCK_DEFLECT_MAX_DEG))
	var d: Vector3 = to_shooter.rotated(axis, side * angle)
	var tilt_axis: Vector3 = d.cross(Vector3.UP)
	if tilt_axis.length_squared() > 0.0001:
		d = d.rotated(tilt_axis.normalized(), _rng.randf_range(-0.06, 0.2))
	d = d.normalized()
	if rad_to_deg(d.angle_to(to_shooter)) < BLOCK_DEFLECT_MIN_DEG:
		d = to_shooter.rotated(axis, side * deg_to_rad(40.0)).normalized()
	return d


## Redirects the bolt. Perfect deflects become lethal Jedi counter-shots with golden parry feedback.
func deflect(new_dir: Vector3, deflector: Node3D, perfect: bool) -> void:
	var safe_deflector: Node3D = deflector if is_instance_valid(deflector) else null
	direction = new_dir.normalized() if new_dir.length_squared() > 0.0001 else -direction
	if not is_instance_valid(original_shooter):
		original_shooter = shooter if is_instance_valid(shooter) else null
	was_deflected = true
	is_perfect_deflect = perfect
	deflected_by = safe_deflector
	team = "jedi"
	shooter = safe_deflector
	_exclude.clear()
	_ignored_rids.clear()
	_passed_ids.clear()
	_suppressed_ids.clear()
	_whiz_played = false
	_whiz_self_checked = false
	_stop_moving_whiz()
	_passed_through_last_hit = false
	if safe_deflector != null and safe_deflector is CollisionObject3D:
		_exclude.append((safe_deflector as CollisionObject3D).get_rid())
	_age = 0.0
	_traveled_dist = 0.22
	if is_inside_tree():
		global_position += direction * 0.22
	var pos: Vector3 = global_position if is_inside_tree() else position
	var saber_tint: Color = bolt_color
	if safe_deflector != null and "lightsaber" in safe_deflector:
		var ls_v: Variant = safe_deflector.get("lightsaber")
		if is_instance_valid(ls_v) and ls_v is Node and "blade_color" in ls_v:
			var bc_v: Variant = (ls_v as Node).get("blade_color")
			if bc_v is Color:
				saber_tint = bc_v as Color
	if perfect:
		speed = PERFECT_SPEED
		damage = PERFECT_DAMAGE
		AudioManager.play_3d("blaster_deflect_perfect", pos, -0.5)
		if AudioManager.has_method("get_stream") and AudioManager.get_stream("saber_parry_golden") != null:
			AudioManager.play_3d("saber_parry_golden", pos, -1.5, 0.03)
		if VfxManager.has_method("spawn_blaster_deflect_burst"):
			VfxManager.call("spawn_blaster_deflect_burst", pos, direction, saber_tint, true)
		else:
			if VfxManager.has_method("spawn_parry_golden_burst"):
				VfxManager.call("spawn_parry_golden_burst", pos, direction)
			VfxManager.spawn_spark_burst(pos, Color(1.0, 0.84, 0.30), 16, direction, 38.0)
			VfxManager.spawn_impact_flash(pos, Color(1.0, 0.84, 0.32), 8.5, 9.2, 0.19)
		_set_color(PERFECT_BOLT_COLOR, 1.30)
	else:
		AudioManager.play_3d("blaster_deflect", pos, -1.2)
		if VfxManager.has_method("spawn_blaster_deflect_burst"):
			VfxManager.call("spawn_blaster_deflect_burst", pos, direction, saber_tint, false)
		else:
			VfxManager.spawn_spark_burst(pos, Color(0.55, 0.90, 1.0), 14, direction, 44.0)
			VfxManager.spawn_impact_flash(pos, Color(0.75, 0.90, 1.0), 5.8, 6.8, 0.14)
	_refresh_wake_material()
	_orient()
	_update_visual_muzzle_clamp()
	bolt_deflected.emit(safe_deflector, perfect)
	if not is_remote_visual and NetworkManager.is_online and multiplayer.is_server() and is_inside_tree():
		var lvl := get_tree().get_first_node_in_group("temple_level")
		if lvl != null and is_instance_valid(lvl) and lvl.has_method("broadcast_deflected_bolt") and safe_deflector != null:
			lvl.call("broadcast_deflected_bolt", pos, direction, String(safe_deflector.name), perfect)


# ==============================================================================
# VISUALS & IONIZED SLIPSTREAM WAKE TRAIL
# ==============================================================================

func _ensure_ray_queries() -> void:
	if _ray_query == null:
		_ray_query = PhysicsRayQueryParameters3D.new()
		_ray_query.collide_with_areas = false
		_ray_query.collide_with_bodies = true
		_ray_query.hit_from_inside = true
		_ray_query.hit_back_faces = true
	if _supp_ray_query == null:
		_supp_ray_query = PhysicsRayQueryParameters3D.new()
		_supp_ray_query.collide_with_areas = false
		_supp_ray_query.collide_with_bodies = true
		_supp_ray_query.hit_from_inside = false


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
		_ensure_wake_ribbon(_visual)
		return
	# Scene-authored bolt meshes (scenes/combat/blaster_bolt.tscn): keep them, cache references,
	# bind per-instance materials so _set_color() transforms deflected bolts cleanly, and add light + wake.
	for child in get_children():
		if child is MeshInstance3D:
			var mi := child as MeshInstance3D
			var cname: String = String(mi.name).to_lower()
			if cname.contains("core") or _core_mesh_node == null:
				_core_mesh_node = mi
				if mi.mesh is CapsuleMesh:
					_core_base_len = maxf((mi.mesh as CapsuleMesh).height, 0.2)
			elif cname.contains("halo") or cname.contains("glow") or _halo_mesh_node == null:
				_halo_mesh_node = mi
				if mi.mesh is CapsuleMesh:
					_halo_base_len = maxf((mi.mesh as CapsuleMesh).height, 0.2)
	if _core_mesh_node != null:
		if _core_material == null:
			var cm_src: Material = _core_mesh_node.get_active_material(0)
			if cm_src != null:
				_core_material = cm_src.duplicate()
				_core_mesh_node.material_override = _core_material
		if _halo_mesh_node != null and _glow_material == null:
			var hm_src: Material = _halo_mesh_node.get_active_material(0)
			if hm_src != null:
				_glow_material = hm_src.duplicate()
				_halo_mesh_node.material_override = _glow_material
		_ensure_wake_ribbon(self)
		_light = OmniLight3D.new()
		_light.name = "BoltLight"
		_configure_bolt_light()
		add_child(_light)
		_refresh_wake_material()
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
		cm.set_shader_parameter("core_intensity", 3.8)
		cm.set_shader_parameter("edge_intensity", 2.0)
		cm.set_shader_parameter("flicker_amount", 0.04)
		_core_material = cm
		var gm := ShaderMaterial.new()
		gm.shader = shader
		gm.set_shader_parameter("core_intensity", 1.1)
		gm.set_shader_parameter("edge_intensity", 1.6)
		gm.set_shader_parameter("ignition", 0.45)
		gm.render_priority = -1
		_glow_material = gm
	else:
		var cs := StandardMaterial3D.new()
		cs.albedo_color = Color(0.85, 0.93, 1.0)
		cs.emission_enabled = true
		cs.emission_energy_multiplier = 4.2
		_core_material = cs
		var gs := StandardMaterial3D.new()
		gs.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		gs.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		gs.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		_glow_material = gs
	core.material_override = _core_material
	glow.material_override = _glow_material

	_ensure_wake_ribbon(_visual)
	_light = OmniLight3D.new()
	_light.name = "BoltLight"
	_configure_bolt_light()
	_visual.add_child(_light)
	_set_color(bolt_color, 1.0)
	_refresh_wake_material()
	_update_visual_muzzle_clamp()


## Builds a shared 3-vane crossed tapered slipstream ArrayMesh (z = 0.0 .. WAKE_BASE_LEN) with
## soft longitudinal & transverse vertex-color feathering (zero per-bolt geometry allocation).
static func _get_shared_wake_mesh() -> ArrayMesh:
	if _cached_wake_mesh != null:
		return _cached_wake_mesh
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var z_stops: PackedFloat32Array = PackedFloat32Array([0.0, 0.18, 0.56, 1.0])
	var half_widths: PackedFloat32Array = PackedFloat32Array([0.036, 0.052, 0.028, 0.004])
	var center_alphas: PackedFloat32Array = PackedFloat32Array([0.82, 0.56, 0.22, 0.0])
	var vane_angles: PackedFloat32Array = PackedFloat32Array([0.0, PI / 3.0, (2.0 * PI) / 3.0])
	for angle in vane_angles:
		var side := Vector3(cos(angle), sin(angle), 0.0)
		for seg_i in range(z_stops.size() - 1):
			var z0: float = z_stops[seg_i] * WAKE_BASE_LEN
			var z1: float = z_stops[seg_i + 1] * WAKE_BASE_LEN
			var w0: float = half_widths[seg_i]
			var w1: float = half_widths[seg_i + 1]
			var a0: float = center_alphas[seg_i]
			var a1: float = center_alphas[seg_i + 1]
			var c0 := Vector3(0.0, 0.0, z0)
			var c1 := Vector3(0.0, 0.0, z1)
			var l0 := -side * w0 + c0
			var l1 := -side * w1 + c1
			var r0 := side * w0 + c0
			var r1 := side * w1 + c1
			var col_c0 := Color(1.0, 1.0, 1.0, a0)
			var col_c1 := Color(0.88, 0.94, 1.0, a1)
			var col_e0 := Color(0.60, 0.78, 1.0, 0.0)
			var col_e1 := Color(0.45, 0.65, 1.0, 0.0)
			# Left half of vane (centerline -> outer feathered edge)
			st.set_color(col_c0)
			st.add_vertex(c0)
			st.set_color(col_e0)
			st.add_vertex(l0)
			st.set_color(col_e1)
			st.add_vertex(l1)
			st.set_color(col_c0)
			st.add_vertex(c0)
			st.set_color(col_e1)
			st.add_vertex(l1)
			st.set_color(col_c1)
			st.add_vertex(c1)
			# Right half of vane (centerline -> outer feathered edge)
			st.set_color(col_c0)
			st.add_vertex(c0)
			st.set_color(col_c1)
			st.add_vertex(c1)
			st.set_color(col_e1)
			st.add_vertex(r1)
			st.set_color(col_c0)
			st.add_vertex(c0)
			st.set_color(col_e1)
			st.add_vertex(r1)
			st.set_color(col_e0)
			st.add_vertex(r0)
	_cached_wake_mesh = st.commit()
	return _cached_wake_mesh


static func _make_wake_material(tint: Color) -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	mat.vertex_color_use_as_albedo = true
	mat.albedo_color = tint
	mat.render_priority = -2
	return mat


func _ensure_wake_ribbon(parent_node: Node3D) -> void:
	if _wake_mesh_node != null and is_instance_valid(_wake_mesh_node):
		return
	var wake := MeshInstance3D.new()
	wake.name = "SlipstreamWake"
	wake.mesh = _get_shared_wake_mesh()
	wake.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	wake.visible = false
	parent_node.add_child(wake)
	_wake_mesh_node = wake


func _refresh_wake_material() -> void:
	if _wake_mesh_node == null or not is_instance_valid(_wake_mesh_node):
		return
	var boosted: bool = is_perfect_deflect or is_overcharged
	if boosted:
		if _cached_wake_mat_golden == null:
			_cached_wake_mat_golden = _make_wake_material(Color(1.0, 0.80, 0.30, 0.78))
		_wake_mesh_node.material_override = _cached_wake_mat_golden
	elif bolt_color.is_equal_approx(BOLT_COLOR):
		if _cached_wake_mat_blue == null:
			_cached_wake_mat_blue = _make_wake_material(Color(0.36, 0.72, 1.0, 0.56))
		_wake_mesh_node.material_override = _cached_wake_mat_blue
	else:
		if _wake_material == null:
			_wake_material = _make_wake_material(Color(bolt_color.r, bolt_color.g, bolt_color.b, 0.62))
		else:
			_wake_material.albedo_color = Color(bolt_color.r, bolt_color.g, bolt_color.b, 0.62)
		_wake_mesh_node.material_override = _wake_material


## Keeps the bolt core, halo, and slipstream wake strictly IN FRONT of the exact muzzle origin
## (ZERO backwards bleed inside the blaster barrel or FPV camera!). On Frame 0, a crisp 0.16 m spear
## emerges from exact muzzle Z=0; as the leading tip flies forward (-Z), core + halo + wake grow cleanly.
func _update_visual_muzzle_clamp() -> void:
	# Bolt travels along local -Z. The blaster muzzle sits at local +Z = _traveled_dist.
	# At _traveled_dist == 0 (spawn frame): put tip at -0.16 m, tail at EXACT 0.000 m (muzzle tip!).
	# Once _traveled_dist >= base_len: tip is at 0.0 m (physics head), tail trails cleanly at +base_len.
	if _core_mesh_node != null and is_instance_valid(_core_mesh_node):
		var c_len: float = clampf(maxf(_traveled_dist, 0.16), 0.16, _core_base_len)
		var c_head_z: float = -0.16 if _traveled_dist < 0.16 else 0.0
		var c_center_z: float = c_head_z + c_len * 0.5
		_core_mesh_node.position = Vector3(0.0, 0.0, c_center_z)
		_core_mesh_node.scale = Vector3(1.0, c_len / _core_base_len, 1.0)
	if _halo_mesh_node != null and is_instance_valid(_halo_mesh_node):
		var h_len: float = clampf(maxf(_traveled_dist + 0.06, 0.22), 0.22, _halo_base_len)
		var h_head_z: float = -0.20 if _traveled_dist < 0.16 else -0.04
		var h_center_z: float = h_head_z + h_len * 0.5
		_halo_mesh_node.position = Vector3(0.0, 0.0, h_center_z)
		_halo_mesh_node.scale = Vector3(1.0, h_len / _halo_base_len, 1.0)
	if _wake_mesh_node != null and is_instance_valid(_wake_mesh_node):
		if _traveled_dist < WAKE_MIN_TRAVEL_VISIBLE:
			_wake_mesh_node.visible = false
		else:
			var boosted: bool = is_perfect_deflect or is_overcharged
			var max_wake_len: float = WAKE_BASE_LEN * (WAKE_BOOST_SCALE if boosted else 1.0)
			# Wake starts at local Z = 0.0 and extends along +Z for w_len <= _traveled_dist (never behind muzzle!).
			var w_len: float = clampf(_traveled_dist, 0.0, max_wake_len)
			var w_rad_scale: float = 1.18 if boosted else 1.0
			_wake_mesh_node.visible = true
			_wake_mesh_node.position = Vector3.ZERO
			_wake_mesh_node.scale = Vector3(w_rad_scale, w_rad_scale, w_len / WAKE_BASE_LEN)
	if _light != null and is_instance_valid(_light):
		var l_z: float = -0.08 if _traveled_dist < 0.16 else minf(_traveled_dist, _core_base_len) * 0.45
		_light.position = Vector3(0.0, 0.0, l_z)


func _is_mobile_light_budget() -> bool:
	return XRManager.is_vr_active() or RenderingServer.get_current_rendering_method() == "mobile"


func _configure_bolt_light() -> void:
	if _light == null:
		return
	var is_mobile: bool = _is_mobile_light_budget()
	_light.shadow_enabled = false
	_light.omni_range = LIGHT_RANGE_MOBILE if is_mobile else LIGHT_RANGE_PC
	_base_light_energy = LIGHT_ENERGY_MOBILE if is_mobile else LIGHT_ENERGY_PC
	_light.light_energy = _base_light_energy
	_light.omni_attenuation = LIGHT_ATTENUATION
	_light.light_specular = LIGHT_SPECULAR
	_light.light_volumetric_fog_energy = LIGHT_VOLUMETRIC_FOG_ENERGY
	_light.light_color = bolt_color
	_flicker_phase = _rng.randf_range(0.0, TAU)


func _acquire_light_slot() -> void:
	if _light == null or not is_instance_valid(_light):
		return
	var i: int = _active_lit_bolts.size() - 1
	while i >= 0:
		var raw_other: Variant = _active_lit_bolts[i]
		if not is_instance_valid(raw_other) or not (raw_other is BlasterBolt):
			_active_lit_bolts.remove_at(i)
		else:
			var other := raw_other as BlasterBolt
			if not other._alive or other.is_queued_for_deletion():
				_active_lit_bolts.remove_at(i)
		i -= 1
	if _active_lit_bolts.has(self):
		_has_light_slot = true
		_light.visible = true
		return
	var cap: int = MAX_ACTIVE_LIGHTS_MOBILE if _is_mobile_light_budget() else MAX_ACTIVE_LIGHTS_PC
	while _active_lit_bolts.size() >= cap:
		var evict_idx: int = 0
		var cam: Camera3D = get_viewport().get_camera_3d() if is_inside_tree() and get_viewport() != null else null
		if cam != null and is_instance_valid(cam):
			var cam_pos: Vector3 = cam.global_position
			var worst_dist_sq: float = -1.0
			for j in _active_lit_bolts.size():
				var raw_cand: Variant = _active_lit_bolts[j]
				if not is_instance_valid(raw_cand) or not (raw_cand is BlasterBolt):
					evict_idx = j
					break
				var cand := raw_cand as BlasterBolt
				var dsq: float = cand.global_position.distance_squared_to(cam_pos)
				if dsq > worst_dist_sq:
					worst_dist_sq = dsq
					evict_idx = j
		var raw_evicted: Variant = _active_lit_bolts[evict_idx]
		_active_lit_bolts.remove_at(evict_idx)
		if is_instance_valid(raw_evicted) and raw_evicted is BlasterBolt:
			var evicted := raw_evicted as BlasterBolt
			evicted._has_light_slot = false
			if evicted._light != null and is_instance_valid(evicted._light):
				evicted._light.visible = false
	_active_lit_bolts.append(self)
	_has_light_slot = true
	_light.visible = true


func _release_light_slot() -> void:
	var idx: int = _active_lit_bolts.find(self)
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
		cs.albedo_color = color.lerp(Color(1.0, 1.0, 1.0), 0.72)
		cs.emission = color.lerp(Color(1.0, 1.0, 1.0), 0.35)
		cs.emission_energy_multiplier = 4.2 * energy_scale
	var gs := _glow_material as StandardMaterial3D
	if gs != null:
		gs.albedo_color = Color(color.r, color.g, color.b, 0.28)
		gs.emission = color
		gs.emission_energy_multiplier = 1.85 * energy_scale
	if _light != null:
		var is_mobile: bool = _is_mobile_light_budget()
		var base_range: float = LIGHT_RANGE_MOBILE if is_mobile else LIGHT_RANGE_PC
		_base_light_energy = (LIGHT_ENERGY_MOBILE if is_mobile else LIGHT_ENERGY_PC) * energy_scale
		_light.light_color = color
		_light.light_energy = _base_light_energy
		_light.omni_range = base_range * (1.15 if energy_scale > 1.1 else 1.0)
	_refresh_wake_material()


func _orient() -> void:
	if direction.length_squared() < 0.0001:
		return
	var up: Vector3 = Vector3.UP if absf(direction.normalized().dot(Vector3.UP)) < 0.98 else Vector3.RIGHT
	var b: Basis = Basis.looking_at(direction, up)
	if is_inside_tree():
		global_basis = b
	else:
		basis = b


func _expire() -> void:
	if not _alive:
		return
	_alive = false
	_stop_moving_whiz()
	_release_light_slot()
	_exclude.clear()
	_ignored_rids.clear()
	_passed_ids.clear()
	_suppressed_ids.clear()
	set_physics_process(false)
	queue_free()


# ==============================================================================
# MOVING DOPPLER WHIZ-BY (v2.2.0)
# ==============================================================================

## Predictive near-miss whiz: arms a child AudioStreamPlayer3D (DOPPLER_TRACKING_PHYSICS_STEP) only when
## the bolt is within WHIZ_ARM_DISTANCE of the listener on a <= WHIZ_RADIUS trajectory, then fires it
## WHIZ_LEAD_SEC before closest approach so the emitter physically flies past the listener's head.
func _tick_moving_whiz() -> void:
	if _whiz_played or DisplayServer.get_name() == "headless" or not is_inside_tree():
		return
	if not _whiz_self_checked:
		_whiz_self_checked = true
		if shooter != null and is_instance_valid(shooter) and shooter is CharacterBase:
			var sc: CharacterBase = shooter as CharacterBase
			if sc.is_player_controlled and sc.is_locally_simulated():
				_whiz_played = true
				return
	var vp := get_viewport()
	var cam: Camera3D = vp.get_camera_3d() if vp != null else null
	if cam == null or not is_instance_valid(cam) or not cam.is_inside_tree():
		return
	var rel: Vector3 = cam.global_position - global_position
	if rel.length_squared() > WHIZ_ARM_DISTANCE * WHIZ_ARM_DISTANCE:
		return
	var along: float = rel.dot(direction)
	if along < -0.25:
		# Already past the listener without a near miss: never whiz for this flight leg.
		_whiz_played = true
		_stop_moving_whiz()
		return
	var perp: float = (rel - direction * along).length()
	if perp > WHIZ_RADIUS or (_traveled_dist + maxf(along, 0.0)) < WHIZ_MIN_TRAVEL_DIST:
		return
	if _whiz_player == null or not is_instance_valid(_whiz_player):
		_arm_moving_whiz()
		if _whiz_player == null:
			_whiz_played = true
			return
	if along / maxf(speed, 1.0) > WHIZ_LEAD_SEC:
		return
	_whiz_played = true
	var now_ms: int = Time.get_ticks_msec()
	if now_ms - _last_whiz_msec < WHIZ_COOLDOWN_MSEC:
		_stop_moving_whiz()
		return
	_last_whiz_msec = now_ms
	_whiz_rr += 1
	var prox_t: float = 1.0 - clampf(perp / WHIZ_RADIUS, 0.0, 1.0)
	var occ_db: float = 0.0
	var whiz_cut: float = 9000.0
	if AudioManager != null:
		if AudioManager.has_method("compute_occlusion"):
			var occ: Dictionary = AudioManager.compute_occlusion(cam.global_position, global_position, 3)
			occ_db = float(occ.get("db", 0.0))
			if float(occ.get("ratio", 0.0)) > 0.0:
				whiz_cut = minf(whiz_cut, float(occ.get("cutoff_hz", whiz_cut)))
		if AudioManager.has_method("apply_rear_head_cutoff_for_pos"):
			whiz_cut = float(AudioManager.apply_rear_head_cutoff_for_pos(whiz_cut, global_position))
	_whiz_player.volume_db = lerpf(-8.5, -2.0, prox_t) + occ_db
	_whiz_player.attenuation_filter_cutoff_hz = whiz_cut
	_whiz_player.pitch_scale = randf_range(0.96, 1.04)
	_whiz_player.play()


func _arm_moving_whiz() -> void:
	if AudioManager == null or not AudioManager.has_method("get_oneshot_stream"):
		return
	var st: AudioStream = AudioManager.get_oneshot_stream("blaster_whiz_near")
	if st == null:
		return
	var p := AudioStreamPlayer3D.new()
	p.name = "MovingWhiz"
	p.stream = st
	p.bus = "SFX_Direct"
	p.unit_size = 3.0
	p.max_distance = WHIZ_ARM_DISTANCE + 6.0
	p.attenuation_filter_cutoff_hz = 9000.0
	p.area_mask = 0
	p.doppler_tracking = AudioStreamPlayer3D.DOPPLER_TRACKING_PHYSICS_STEP
	add_child(p)
	_whiz_player = p


func _stop_moving_whiz() -> void:
	if _whiz_player != null and is_instance_valid(_whiz_player):
		_whiz_player.stop()
		_whiz_player.queue_free()
	_whiz_player = null
