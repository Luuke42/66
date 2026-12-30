class_name VRPhysicalGrabHandler
extends Node3D
## Direct physical hand-grabbing of PhysicsProps & close-quarters enemies (0 Force cost!) (v1.24.0).
##
## Works for BOTH Jedi and Clone Troopers in VR:
## - Reach directly onto any nearby PhysicsProp (crate, bench, bust, pillar drum) within 28 cm
##   and squeeze Grip -> carry it 1:1 in your hand and physically hurl it with arm velocity!
## - Reach directly onto a close enemy's collar/chest/shoulders within 36 cm and squeeze Grip
##   -> physically grapple them by hand (NO Force drained!), slam them into walls for impact
##   damage, stab/slice them with your other hand, or hurl them physically!
## - Takes clean priority over ranged Force Telekinesis when a target is directly in hand reach.

const PROP_GRAB_RADIUS := 0.28
const ENEMY_GRAB_RADIUS := 0.36
const SURFACE_OVERLAP_RADIUS := 0.14
const SURFACE_OVERLAP_MASK := 2 | 4 # Characters (2) + PhysicsProps (4)
const RAGDOLL_OVERLAP_MASK := 16 # Active PhysicalBone3D ragdolls (16)
const GRIP_ON_THRESH := 0.65
const GRIP_OFF_THRESH := 0.35
const THROW_PEAK_WINDOW_SEC := 0.095
const THROW_TAIL_SEC := 0.016
const THROW_VELOCITY_SCALE := 1.45
const THROW_MAX_SPEED := 19.5
const THROW_AIM_ASSIST_DEG := 12.0
const WALL_SLAM_SPEED := 3.4
const WALL_SLAM_DAMAGE := 38.0
const WALL_SLAM_COOLDOWN := 0.55

var actor: CharacterBase = null
var hand_ctrl: XRController3D = null
var xr_origin: XROrigin3D = null
var hand_vis: VRHandVisual = null
var hand_side: String = "left"
var dom_hand_name: String = "right"
var saber_handler: Node = null
var blaster_vraf_handler: Node = null
var wall_cover_handler: Node = null

var hovered_target: Node3D = null
var held_target: Node3D = null
var _held_is_enemy: bool = false
var _held_local_offset: Vector3 = Vector3.ZERO
var _held_local_basis: Basis = Basis.IDENTITY
var _prev_hovered: Node3D = null
var _grip_prev: bool = false
var _vel_samples: Array[Dictionary] = []
var _clock: float = 0.0
var _slam_cd: float = 0.0
var _prop_bash_cd: float = 0.0
var _prop_net_target_cd: float = 0.0
var _hand_world_pos_override: Vector3 = Vector3.ZERO
var _use_hand_override: bool = false
var _applied_ready_pose: bool = false
var _probe_sphere: SphereShape3D = null
var _probe_query: PhysicsShapeQueryParameters3D = null


func setup(
	owner_actor: CharacterBase,
	ctrl: XRController3D,
	origin: XROrigin3D,
	vis: VRHandVisual,
	side: String = "left",
	dom_side: String = "right"
) -> void:
	actor = owner_actor
	hand_ctrl = ctrl
	xr_origin = origin
	hand_vis = vis
	hand_side = side if side in ["left", "right"] else "left"
	dom_hand_name = dom_side if dom_side in ["left", "right"] else "right"
	hovered_target = null
	_prev_hovered = null
	held_target = null
	_held_is_enemy = false
	_held_local_offset = Vector3.ZERO
	_held_local_basis = Basis.IDENTITY
	_grip_prev = false
	_vel_samples.clear()
	_slam_cd = 0.0
	_prop_bash_cd = 0.0
	_prop_net_target_cd = 0.0
	_applied_ready_pose = false
	_ensure_probe_query()


func _ensure_probe_query() -> void:
	if _probe_sphere == null:
		_probe_sphere = SphereShape3D.new()
		_probe_sphere.radius = SURFACE_OVERLAP_RADIUS
	if _probe_query == null:
		_probe_query = PhysicsShapeQueryParameters3D.new()
		_probe_query.shape = _probe_sphere
		_probe_query.collision_mask = SURFACE_OVERLAP_MASK | RAGDOLL_OVERLAP_MASK
		_probe_query.collide_with_areas = false


func teardown() -> void:
	if held_target != null and is_instance_valid(held_target):
		_release_held(Vector3.ZERO)
	if _applied_ready_pose and hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
		hand_vis.call("set_force_pose", "none")
	_applied_ready_pose = false
	held_target = null
	hovered_target = null
	_prev_hovered = null
	_vel_samples.clear()


func set_resolved_hand_pos(pos: Vector3) -> void:
	_hand_world_pos_override = pos
	_use_hand_override = true


func is_holding() -> bool:
	return held_target != null and is_instance_valid(held_target)


func has_touch_target() -> bool:
	return is_holding() or (hovered_target != null and is_instance_valid(hovered_target))


func get_held_target() -> Node3D:
	return held_target if is_holding() else null


func get_hovered_target() -> Node3D:
	return hovered_target if (hovered_target != null and is_instance_valid(hovered_target)) else null


## True when the hovered direct-grab target sits within `max_angle_deg` of the player's gaze cone,
## preventing waist-level floor debris from hijacking long-range Jedi telekinesis.
func is_hovered_within_gaze(eye_pos: Vector3, gaze_dir: Vector3, max_angle_deg: float = 40.0) -> bool:
	if is_holding():
		return true
	if hovered_target == null or not is_instance_valid(hovered_target) or not hovered_target.is_inside_tree():
		return false
	var t_pos: Vector3 = _get_target_center(hovered_target)
	var to_t: Vector3 = t_pos - eye_pos
	if to_t.length_squared() < 0.0025:
		return true
	var g: Vector3 = gaze_dir.normalized() if gaze_dir.length_squared() > 0.0001 else Vector3.FORWARD
	return to_t.normalized().dot(g) >= cos(deg_to_rad(max_angle_deg))


func _get_target_center(t: Node3D) -> Vector3:
	if not is_instance_valid(t):
		return Vector3.ZERO
	if t is CharacterBase:
		var c := t as CharacterBase
		if c.is_ragdoll_active() and is_instance_valid(c.ragdoll_system) and c.ragdoll_system.has_method("get_hips_world_position"):
			return c.ragdoll_system.get_hips_world_position()
		return c.get_chest_position()
	return t.global_position


func get_held_prop_rid() -> RID:
	if is_holding() and held_target is CollisionObject3D:
		return (held_target as CollisionObject3D).get_rid()
	return RID()


## Pure testable helper: checks direct physical reach for a prop or close enemy.
static func can_direct_grab_target(hand_pos: Vector3, target_pos: Vector3, is_enemy: bool) -> bool:
	var r := ENEMY_GRAB_RADIUS if is_enemy else PROP_GRAB_RADIUS
	return hand_pos.distance_to(target_pos) <= r


func _get_hand_world_pos() -> Vector3:
	if _use_hand_override:
		return _hand_world_pos_override
	return hand_ctrl.global_position if (hand_ctrl != null and is_instance_valid(hand_ctrl)) else Vector3.ZERO


func _get_hand_world_basis() -> Basis:
	return hand_ctrl.global_basis.orthonormalized() if (hand_ctrl != null and is_instance_valid(hand_ctrl)) else Basis.IDENTITY


func _find_wall_cover_handler() -> Node:
	if wall_cover_handler != null and is_instance_valid(wall_cover_handler):
		return wall_cover_handler
	var p := get_parent()
	if p != null:
		var cand := p.get_node_or_null("VRWallCoverHandler")
		if cand != null:
			wall_cover_handler = cand
			return cand
	return null


## True when this hand is currently wielding an active weapon, holding a detonator, or channeling Force.
func _is_blocked_by_weapon() -> bool:
	var actor_valid: bool = is_instance_valid(actor)
	if hand_side == dom_hand_name and actor_valid:
		if actor is JediController:
			if saber_handler == null or not is_instance_valid(saber_handler) or saber_handler.get("is_holstered") != true:
				return true
		elif actor is TrooperController:
			return true
	if saber_handler != null and is_instance_valid(saber_handler) and saber_handler.get("is_two_handed") == true:
		return true
	if blaster_vraf_handler != null and is_instance_valid(blaster_vraf_handler) and blaster_vraf_handler.has_method("is_holding_detonator") and blaster_vraf_handler.call("is_holding_detonator") == true:
		return true
	if actor_valid and actor.is_in_group("trooper") and actor.has_method("is_vr_two_handed") and actor.call("is_vr_two_handed") == true:
		return true
	if actor_valid and actor is JediController and hand_side != dom_hand_name:
		var fs: Variant = (actor as JediController).get("force")
		if fs != null and is_instance_valid(fs):
			if (fs.has_method("is_grabbing") and fs.call("is_grabbing") == true) or (fs.has_method("is_holding") and fs.call("is_holding") == true) or fs.get("is_push_charging") == true:
				return true
	return false


func _is_blocked_by_other_vraf() -> bool:
	if _is_blocked_by_weapon():
		return true
	var wc := _find_wall_cover_handler()
	if wc != null and wc.has_method("is_anchored") and wc.call("is_anchored") == true:
		return true
	return false


func _is_grip_down(left_c: XRController3D, right_c: XRController3D) -> bool:
	var thresh: float = GRIP_OFF_THRESH if is_holding() else GRIP_ON_THRESH
	if hand_side == dom_hand_name:
		var dom_c: XRController3D = left_c if hand_side == "left" else right_c
		if dom_c == null:
			dom_c = hand_ctrl
		return dom_c != null and is_instance_valid(dom_c) and (float(dom_c.get_float("grip")) if dom_c.has_method("get_float") else 0.0) >= thresh
	if GameConfig != null and GameConfig.has_method("is_vr_action_down"):
		return GameConfig.call("is_vr_action_down", "vr_physical_grab", left_c, right_c, dom_hand_name, thresh) == true
	return hand_ctrl != null and is_instance_valid(hand_ctrl) and (float(hand_ctrl.get_float("grip")) if hand_ctrl.has_method("get_float") else 0.0) >= thresh


func step_grab(delta: float, left_c: XRController3D, right_c: XRController3D) -> void:
	_clock += delta
	_slam_cd = maxf(0.0, _slam_cd - delta)
	_prop_bash_cd = maxf(0.0, _prop_bash_cd - delta)
	if not is_instance_valid(actor) or actor.is_dead or not is_instance_valid(hand_ctrl):
		if is_holding():
			_release_held(Vector3.ZERO)
		return
	if (get_tree() != null and get_tree().paused) or GameConfig.gameplay_input_blocked:
		return

	var hand_pos: Vector3 = _get_hand_world_pos()
	var hand_loc: Vector3 = xr_origin.to_local(hand_pos) if (is_instance_valid(xr_origin) and xr_origin.is_inside_tree()) else hand_pos
	_vel_samples.append({"t": _clock, "pos": hand_loc})
	while _vel_samples.size() > 2 and (_clock - float(_vel_samples[0]["t"])) > 0.14:
		_vel_samples.remove_at(0)

	var grip_down: bool = _is_grip_down(left_c, right_c)

	if is_holding():
		if not grip_down or _is_target_invalid(held_target) or _is_blocked_by_weapon():
			var throw_v: Vector3 = _compute_peak_throw_velocity()
			_release_held(throw_v)
		else:
			_tick_held_target(delta, hand_pos)
	else:
		if _is_blocked_by_other_vraf():
			if _applied_ready_pose and hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
				hand_vis.call("set_force_pose", "none")
			_applied_ready_pose = false
			hovered_target = null
			_prev_hovered = null
			_grip_prev = grip_down
			return
		hovered_target = _find_touch_candidate(hand_pos)
		var prev_hov_ref: Node3D = _prev_hovered if is_instance_valid(_prev_hovered) else null
		if hovered_target != prev_hov_ref:
			if is_instance_valid(hovered_target):
				XRManager.trigger_haptic(hand_side, 0.12, 0.022, 105.0)
			_prev_hovered = hovered_target
		if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
			if hovered_target != null:
				hand_vis.call("set_force_pose", "physical_ready")
				_applied_ready_pose = true
			elif _applied_ready_pose:
				hand_vis.call("set_force_pose", "none")
				_applied_ready_pose = false
		if grip_down and not _grip_prev and hovered_target != null:
			_applied_ready_pose = false
			_begin_grab(hovered_target, hand_pos)
	_grip_prev = grip_down


func _is_target_invalid(t: Node3D) -> bool:
	if t == null or not is_instance_valid(t) or not t.is_inside_tree():
		return true
	if t is CharacterBase and (t as CharacterBase).is_dead:
		return true
	if t is PhysicsProp and (t as PhysicsProp).is_shattered:
		return true
	return false


func _resolve_character_from_collider(col: Object) -> CharacterBase:
	if not is_instance_valid(col):
		return null
	if col is CharacterBase:
		return col as CharacterBase
	if col is Node:
		var cur: Node = col as Node
		var depth: int = 0
		while is_instance_valid(cur) and depth < 8:
			if cur is CharacterBase:
				return cur as CharacterBase
			cur = cur.get_parent()
			depth += 1
	return null


func _is_valid_enemy_grapple_target(c: CharacterBase) -> bool:
	if not is_instance_valid(c) or not is_instance_valid(actor) or c == actor or c.is_dead or c.team == actor.team:
		return false
	if c.is_force_grabbed or c.is_force_held:
		return false
	return true


func _is_valid_prop_grab_target(p: PhysicsProp) -> bool:
	if not is_instance_valid(p) or not p.is_force_throwable or p.is_force_grabbed or p.is_shattered:
		return false
	# Resolve Trooper wall-cover vs physical-grab conflict: heavy cover props stay anchored for VRWallCoverHandler.
	if is_instance_valid(actor) and actor.is_in_group("trooper") and _find_wall_cover_handler() != null:
		if not p.is_debris_chunk and not p.is_explosive and (p.mass >= 35.0 or p.cover_height >= 0.85):
			return false
	return true


func _find_touch_candidate(hand_pos: Vector3) -> Node3D:
	if not is_inside_tree():
		return null
	var tree := get_tree()
	if tree == null:
		return null
	var best: Node3D = null
	var best_score: float = 999.0

	# 1. Surface-contact sphere overlap (radius 0.14 m, mask 2|4|16) around hand palm:
	# reliably grabs crate/bench surfaces even when VRPhysicalHandCollider stops the palm outside the collider!
	var world := get_world_3d()
	if world != null and world.direct_space_state != null:
		_ensure_probe_query()
		_probe_query.collision_mask = SURFACE_OVERLAP_MASK | RAGDOLL_OVERLAP_MASK
		_probe_query.exclude = [actor.get_rid()] if is_instance_valid(actor) else []
		_probe_query.transform = Transform3D(Basis.IDENTITY, hand_pos)
		var hits: Array[Dictionary] = world.direct_space_state.intersect_shape(_probe_query, 12)
		for h in hits:
			var col_v: Variant = h.get("collider", null)
			if not is_instance_valid(col_v) or not (col_v is Object):
				continue
			var col_obj: Object = col_v as Object
			if col_obj is PhysicsProp:
				var prop := col_obj as PhysicsProp
				if not _is_valid_prop_grab_target(prop):
					continue
				# Surface overlap already proves direct touch; prefer smaller/closer center props cleanly.
				var prop_score: float = 0.08 + hand_pos.distance_to(prop.global_position) * 0.12
				if prop_score < best_score:
					best_score = prop_score
					best = prop
			else:
				var enemy := _resolve_character_from_collider(col_obj)
				if enemy != null and _is_valid_enemy_grapple_target(enemy):
					var e_pt: Vector3 = _get_target_center(enemy)
					var e_score: float = hand_pos.distance_to(e_pt) * 0.18
					if e_score < best_score:
						best_score = e_score
						best = enemy

	# 2. Close-quarters enemy collar/shoulders & downed ragdoll hips reach check
	for raw_n: Variant in tree.get_nodes_in_group("character"):
		if not is_instance_valid(raw_n):
			continue
		var c := raw_n as CharacterBase
		if not _is_valid_enemy_grapple_target(c):
			continue
		var is_rag: bool = c.is_ragdoll_active()
		var grab_pt: Vector3 = _get_target_center(c) + (Vector3.ZERO if is_rag else Vector3.UP * 0.14)
		var reach: float = (ENEMY_GRAB_RADIUS + 0.14) if is_rag else ENEMY_GRAB_RADIUS
		var d: float = hand_pos.distance_to(grab_pt)
		if d <= reach and d < best_score:
			best_score = d
			best = c

	return best


func _method_accepts_arg_count(obj: Object, method_name: String, needed: int) -> bool:
	if obj == null or not is_instance_valid(obj) or not obj.has_method(method_name):
		return false
	for m in obj.get_method_list():
		if str(m.get("name", "")) == method_name:
			var args_v: Variant = m.get("args", [])
			if args_v is Array:
				return (args_v as Array).size() >= needed
	return false


func _can_broadcast_prop_net() -> bool:
	if NetworkManager == null or not NetworkManager.is_online:
		return false
	if not NetworkManager.has_method("broadcast_prop_telekinesis_state"):
		return false
	if actor == null or not is_instance_valid(actor) or not actor.is_locally_simulated():
		return false
	return true


func _strip_rogue_force_aura(enemy: CharacterBase) -> void:
	if enemy == null or not is_instance_valid(enemy):
		return
	if "_force_aura" in enemy:
		var aura_v: Variant = enemy.get("_force_aura")
		if is_instance_valid(aura_v) and aura_v is Node:
			(aura_v as Node).queue_free()
		enemy.set("_force_aura", null)
	if "_force_ang_vel" in enemy:
		enemy.set("_force_ang_vel", Vector3.ZERO)


func _begin_grab(target: Node3D, hand_pos: Vector3) -> void:
	if target == null or not is_instance_valid(target):
		return
	held_target = target
	_held_is_enemy = target is CharacterBase
	var hb: Basis = _get_hand_world_basis()
	if _held_is_enemy:
		var enemy := target as CharacterBase
		# Capture ragdoll hips BEFORE entering grapple/grab so CharacterBase._enter_force_suspension()
		# still sees is_ragdoll_active() == true and cleanly stops the ragdoll + restores collision layers!
		var was_ragdoll: bool = false
		var rag_hips_w: Vector3 = enemy.global_position
		if enemy.is_ragdoll_active() and enemy.ragdoll_system != null and is_instance_valid(enemy.ragdoll_system):
			was_ragdoll = true
			rag_hips_w = enemy.ragdoll_system.get_hips_world_position() if enemy.ragdoll_system.has_method("get_hips_world_position") else enemy.global_position
		# Pure physical grapple — ZERO Force energy spent & ZERO glowing Jedi ForceGripAura!
		if enemy.has_method("enter_physical_grapple"):
			enemy.call("enter_physical_grapple", actor)
		else:
			enemy.enter_force_grab(actor)
			_strip_rogue_force_aura(enemy)
		if was_ragdoll:
			if enemy.is_ragdoll_active() and enemy.ragdoll_system != null and is_instance_valid(enemy.ragdoll_system):
				enemy.ragdoll_system.stop_ragdoll_with_blend(0.14)
			enemy.global_position = rag_hips_w - Vector3.UP * 0.90
		# Guarantee lifted enemies are NEVER left intangible (collision_layer == 0 / mask == 0)!
		if was_ragdoll or enemy.collision_layer == 0 or enemy.collision_mask == 0:
			enemy.collision_layer = CharacterBase.LAYER_CHARACTER
			enemy.collision_mask = CharacterBase.CHARACTER_COLLISION_MASK
		if enemy.has_method("request_network_force_grab"):
			if _method_accepts_arg_count(enemy, "request_network_force_grab", 3):
				enemy.call("request_network_force_grab", actor, false, true)
			else:
				enemy.call("request_network_force_grab", actor, false)
		_held_local_offset = Vector3(0.0, -0.16, -0.22)
		_held_local_basis = Basis.IDENTITY
		AudioManager.play_3d("melee_bash", hand_pos, -6.5)
	elif target is PhysicsProp:
		var prop := target as PhysicsProp
		if prop.has_method("enter_physical_grab"):
			prop.call("enter_physical_grab", actor)
		else:
			prop.enter_force_grab(actor)
			if "_tumble" in prop:
				prop.set("_tumble", Vector3.ZERO)
			prop.angular_velocity = Vector3.ZERO
		_prop_net_target_cd = 0.0
		if _can_broadcast_prop_net():
			NetworkManager.broadcast_prop_telekinesis_state(prop, "grab", actor, prop.global_position, Vector3.ZERO, prop.global_rotation, 0.0, {"physical": true})
		var rel_w: Vector3 = prop.global_position - hand_pos
		_held_local_offset = (hb.inverse() * rel_w).limit_length(0.45)
		_held_local_basis = (hb.inverse() * prop.global_basis.orthonormalized()).orthonormalized()
		AudioManager.play_3d("weapon_swap", hand_pos, -6.0)
	if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
		hand_vis.call("set_force_pose", "physical_grab")
	XRManager.trigger_haptic(hand_side, 0.42, 0.06, 115.0)


func _tick_held_target(delta: float, hand_pos: Vector3) -> void:
	if not is_holding():
		return
	var hb: Basis = _get_hand_world_basis()
	var desired_pos: Vector3 = hand_pos + hb * _held_local_offset
	if _held_is_enemy and held_target is CharacterBase:
		var enemy := held_target as CharacterBase
		# Keep zero-G Force spin, rogue Jedi ForceGripAura, and duplicate Force-suspension wall-slam suppressed
		if "_force_aura" in enemy and enemy.get("_force_aura") != null:
			_strip_rogue_force_aura(enemy)
		if not enemy.has_method("enter_physical_grapple"):
			if "_force_ang_vel" in enemy:
				enemy.set("_force_ang_vel", Vector3.ZERO)
			if "_impact_cooldown" in enemy:
				enemy.set("_impact_cooldown", maxf(float(enemy.get("_impact_cooldown")), 0.20))
		# Anchor enemy chest/collar right at our gripping hand!
		var body_target: Vector3 = desired_pos - Vector3.UP * 1.12
		enemy.set_force_target_position(body_target)
		if enemy.has_method("request_network_force_target"):
			enemy.call("request_network_force_target", body_target, delta)
		# Physical wall-slam check (slide collisions OR directional wall ray at >= WALL_SLAM_SPEED)
		if _slam_cd <= 0.0:
			var vel: Vector3 = _compute_peak_throw_velocity()
			var slammed: bool = false
			var slam_pos: Vector3 = Vector3.ZERO
			var slam_nrm: Vector3 = Vector3.UP
			var slam_spd: float = vel.length()
			if slam_spd >= WALL_SLAM_SPEED:
				for i in enemy.get_slide_collision_count():
					var col := enemy.get_slide_collision(i)
					if col == null:
						continue
					var col_obj: Variant = col.get_collider()
					if is_instance_valid(col_obj) and col_obj == actor:
						continue
					var cn: Vector3 = col.get_normal()
					if vel.dot(-cn) >= WALL_SLAM_SPEED * 0.65:
						slammed = true
						slam_pos = col.get_position()
						slam_nrm = cn
						break
				if not slammed:
					var world := get_world_3d()
					if world != null and world.direct_space_state != null:
						var rq := PhysicsRayQueryParameters3D.create(enemy.get_chest_position(), enemy.get_chest_position() + vel.normalized() * 0.62, 1)
						rq.exclude = [actor.get_rid(), enemy.get_rid()]
						var hit: Dictionary = world.direct_space_state.intersect_ray(rq)
						if not hit.is_empty():
							slammed = true
							slam_pos = hit["position"]
							slam_nrm = hit.get("normal", Vector3.UP)
			if slammed:
				_slam_cd = WALL_SLAM_COOLDOWN
				if "_impact_cooldown" in enemy:
					enemy.set("_impact_cooldown", maxf(float(enemy.get("_impact_cooldown")), WALL_SLAM_COOLDOWN))
				enemy.set_pending_damage_kind("force")
				enemy.apply_damage(WALL_SLAM_DAMAGE, actor, slam_pos, vel.normalized() * 4.5)
				if enemy.has_method("apply_stagger"):
					enemy.call("apply_stagger", 2, 0.75, -slam_nrm)
				if VfxManager.has_method("spawn_wall_splat_burst"):
					VfxManager.call("spawn_wall_splat_burst", slam_pos, slam_nrm, maxf(slam_spd * 2.2, 10.0))
				else:
					VfxManager.spawn_spark_burst(slam_pos, Color(1.0, 0.78, 0.45), 14, slam_nrm, 48.0)
				if AudioManager.has_method("get_stream") and AudioManager.call("get_stream", "force_wall_splat") != null:
					AudioManager.play_3d("force_wall_splat", slam_pos, -2.0)
				else:
					AudioManager.play_3d("melee_bash", slam_pos, -1.5)
				XRManager.trigger_haptic(hand_side, 0.82, 0.10, 82.0)
	elif held_target is PhysicsProp:
		var prop := held_target as PhysicsProp
		var desired_basis: Basis = (hb * _held_local_basis).orthonormalized()
		if prop.has_method("set_physical_grab_transform"):
			prop.call("set_physical_grab_transform", desired_pos, desired_basis)
		else:
			prop.set_force_target_position(desired_pos)
			if "_tumble" in prop:
				prop.set("_tumble", Vector3.ZERO)
			# Crisp 1:1 relative wrist-rotation PD tracking (zero awkward snap-spin or zero-G tumble!)
			var cur_b: Basis = prop.global_basis.orthonormalized()
			var q_err: Quaternion = (desired_basis * cur_b.inverse()).orthonormalized().get_rotation_quaternion()
			if q_err.w < 0.0:
				q_err = -q_err
			var ang: float = q_err.get_angle()
			var ax: Vector3 = q_err.get_axis()
			if ang > 0.004 and ax.length_squared() > 0.0001:
				var ang_gain: float = clampf(16.0 * sqrt(20.0 / maxf(prop.mass, 1.0)), 8.0, 22.0)
				prop.angular_velocity = (ax.normalized() * (ang * ang_gain)).limit_length(18.0)
			else:
				prop.angular_velocity = prop.angular_velocity.lerp(Vector3.ZERO, minf(1.0, delta * 18.0))
		if _can_broadcast_prop_net():
			_prop_net_target_cd -= delta
			if _prop_net_target_cd <= 0.0:
				_prop_net_target_cd = 0.10
				NetworkManager.broadcast_prop_telekinesis_state(prop, "hold_target", actor, desired_pos, prop.linear_velocity, desired_basis.get_euler(), 0.0, {"physical": true})
		# Tactile melee bash haptic when smashing a held crate into a close enemy!
		if _prop_bash_cd <= 0.0 and prop.linear_velocity.length() >= 3.2 and is_inside_tree():
			var tree := get_tree()
			if tree != null:
				for raw_n: Variant in tree.get_nodes_in_group("character"):
					if not is_instance_valid(raw_n):
						continue
					var ec := raw_n as CharacterBase
					if ec == null or ec == actor or ec.is_dead or (is_instance_valid(actor) and ec.team == actor.team):
						continue
					if prop.global_position.distance_to(ec.get_chest_position()) <= 0.85:
						_prop_bash_cd = 0.40
						XRManager.trigger_haptic(hand_side, 0.65, 0.075, 90.0)
						break


func _apply_gentle_throw_assist(origin_pos: Vector3, launch_vel: Vector3, thrown_node: Node3D) -> Vector3:
	var spd: float = launch_vel.length()
	if spd < 2.2 or not is_inside_tree():
		return launch_vel
	var tree := get_tree()
	if tree == null:
		return launch_vel
	var base_dir: Vector3 = launch_vel / spd
	var cos_cone: float = cos(deg_to_rad(THROW_AIM_ASSIST_DEG))
	var best_dir: Vector3 = Vector3.ZERO
	var best_dot: float = cos_cone
	for raw_n: Variant in tree.get_nodes_in_group("character"):
		if not is_instance_valid(raw_n):
			continue
		var c := raw_n as CharacterBase
		if c == null or c == actor or c == thrown_node or c.is_dead or (is_instance_valid(actor) and c.team == actor.team):
			continue
		var to: Vector3 = c.get_chest_position() - origin_pos
		var d: float = to.length()
		if d < 1.2 or d > 18.0:
			continue
		var nd: Vector3 = to / d
		var dt: float = nd.dot(base_dir)
		if dt > best_dot:
			best_dot = dt
			var t_flight: float = clampf(d / maxf(spd, 6.0), 0.05, 0.75)
			var lead_pt: Vector3 = c.get_chest_position() + Vector3.UP * (0.5 * 9.81 * t_flight * t_flight * 0.55)
			best_dir = (lead_pt - origin_pos).normalized()
	if best_dir != Vector3.ZERO:
		return base_dir.lerp(best_dir, 0.42).normalized() * spd
	return launch_vel


func _release_held(throw_vel: Vector3) -> void:
	var t: Node3D = held_target
	var was_enemy: bool = _held_is_enemy
	held_target = null
	_held_is_enemy = false
	_held_local_basis = Basis.IDENTITY
	if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
		hand_vis.call("set_force_pose", "none")
	if t == null or not is_instance_valid(t):
		return
	var launch: Vector3 = throw_vel * THROW_VELOCITY_SCALE if throw_vel.length() >= 1.1 else Vector3.ZERO
	if launch.length() > 0.1:
		launch = (launch + Vector3.UP * 1.1).limit_length(THROW_MAX_SPEED)
		launch = _apply_gentle_throw_assist(t.global_position, launch, t)
	if was_enemy and t is CharacterBase:
		var enemy := t as CharacterBase
		enemy.exit_force_grab(launch)
		if enemy.has_method("request_network_force_release"):
			enemy.call("request_network_force_release", launch, false)
	elif t is PhysicsProp:
		var prop := t as PhysicsProp
		prop.exit_force_grab(launch)
		if _can_broadcast_prop_net():
			var op_name: String = "throw" if launch.length() > 0.1 else "release"
			NetworkManager.broadcast_prop_telekinesis_state(prop, op_name, actor, prop.global_position, launch, prop.global_rotation, 0.0, {"physical": true})
	if launch.length() >= 3.0:
		AudioManager.play_3d("melee_bash", _get_hand_world_pos(), -5.0)
		XRManager.trigger_haptic(hand_side, 0.48, 0.065, 95.0)


func _compute_peak_throw_velocity() -> Vector3:
	if _vel_samples.size() < 2:
		return Vector3.ZERO
	var t_now := float(_vel_samples[_vel_samples.size() - 1]["t"])
	var t_hi := t_now - THROW_TAIL_SEC
	var t_lo := t_hi - THROW_PEAK_WINDOW_SEC
	var best_v := Vector3.ZERO
	var best_len_sq := 0.0
	for i in range(1, _vel_samples.size()):
		var t1 := float(_vel_samples[i]["t"])
		var t0 := float(_vel_samples[i - 1]["t"])
		if t1 < t_lo or t0 > t_hi:
			continue
		var dt := t1 - t0
		if dt < 0.002:
			continue
		var v := ((_vel_samples[i]["pos"] as Vector3) - (_vel_samples[i - 1]["pos"] as Vector3)) / dt
		var lsq := v.length_squared()
		if lsq > best_len_sq:
			best_len_sq = lsq
			best_v = v
	var ob := xr_origin.global_basis if (is_instance_valid(xr_origin) and xr_origin.is_inside_tree()) else Basis.IDENTITY
	return ob * best_v
