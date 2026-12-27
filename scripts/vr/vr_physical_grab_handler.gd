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
const GRIP_ON_THRESH := 0.65
const GRIP_OFF_THRESH := 0.35
const THROW_PEAK_WINDOW_SEC := 0.095
const THROW_TAIL_SEC := 0.016
const THROW_VELOCITY_SCALE := 1.45
const THROW_MAX_SPEED := 19.5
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

var hovered_target: Node3D = null
var held_target: Node3D = null
var _held_is_enemy: bool = false
var _held_local_offset: Vector3 = Vector3.ZERO
var _prev_hovered: Node3D = null
var _grip_prev: bool = false
var _vel_samples: Array[Dictionary] = []
var _clock: float = 0.0
var _slam_cd: float = 0.0
var _hand_world_pos_override: Vector3 = Vector3.ZERO
var _use_hand_override: bool = false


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
	_grip_prev = false
	_vel_samples.clear()
	_slam_cd = 0.0


func teardown() -> void:
	if held_target != null and is_instance_valid(held_target):
		_release_held(Vector3.ZERO)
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


func _is_blocked_by_other_vraf() -> bool:
	if saber_handler != null and is_instance_valid(saber_handler) and bool(saber_handler.get("is_two_handed")):
		return true
	if blaster_vraf_handler != null and is_instance_valid(blaster_vraf_handler) and blaster_vraf_handler.has_method("is_holding_detonator") and bool(blaster_vraf_handler.call("is_holding_detonator")):
		return true
	if actor != null and actor.is_in_group("trooper") and actor.has_method("is_vr_two_handed") and bool(actor.call("is_vr_two_handed")):
		return true
	return false


func _is_grip_down(left_c: XRController3D, right_c: XRController3D) -> bool:
	var thresh := GRIP_OFF_THRESH if is_holding() else GRIP_ON_THRESH
	if GameConfig != null and GameConfig.has_method("is_vr_action_down"):
		return bool(GameConfig.call("is_vr_action_down", "vr_physical_grab", left_c, right_c, dom_hand_name, thresh))
	return hand_ctrl != null and (hand_ctrl.get_float("grip") if hand_ctrl.has_method("get_float") else 0.0) >= thresh


func step_grab(delta: float, left_c: XRController3D, right_c: XRController3D) -> void:
	_clock += delta
	_slam_cd = maxf(0.0, _slam_cd - delta)
	if actor == null or not is_instance_valid(actor) or actor.is_dead or hand_ctrl == null:
		if is_holding():
			_release_held(Vector3.ZERO)
		return
	if (get_tree() != null and get_tree().paused) or GameConfig.gameplay_input_blocked:
		return

	var hand_pos := _get_hand_world_pos()
	var hand_loc := xr_origin.to_local(hand_pos) if (xr_origin != null and xr_origin.is_inside_tree()) else hand_pos
	_vel_samples.append({"t": _clock, "pos": hand_loc})
	while _vel_samples.size() > 2 and (_clock - float(_vel_samples[0]["t"])) > 0.14:
		_vel_samples.remove_at(0)

	var grip_down := _is_grip_down(left_c, right_c)

	if is_holding():
		if not grip_down or _is_target_invalid(held_target):
			var throw_v := _compute_peak_throw_velocity()
			_release_held(throw_v)
		else:
			_tick_held_target(delta, hand_pos)
	else:
		if _is_blocked_by_other_vraf():
			hovered_target = null
			_prev_hovered = null
			_grip_prev = grip_down
			return
		hovered_target = _find_touch_candidate(hand_pos)
		if hovered_target != _prev_hovered:
			if hovered_target != null:
				XRManager.trigger_haptic(hand_side, 0.11, 0.02, 180.0)
			_prev_hovered = hovered_target
		if grip_down and not _grip_prev and hovered_target != null:
			_begin_grab(hovered_target, hand_pos)
	_grip_prev = grip_down


func _is_target_invalid(t: Node3D) -> bool:
	if t == null or not is_instance_valid(t) or not t.is_inside_tree():
		return true
	if t is CharacterBase and (t as CharacterBase).is_dead:
		return true
	return false


func _find_touch_candidate(hand_pos: Vector3) -> Node3D:
	if not is_inside_tree():
		return null
	var tree := get_tree()
	if tree == null:
		return null
	var best: Node3D = null
	var best_d := 999.0

	# 1. Close-quarters enemy grapple candidate (chest/neck/shoulders within 36 cm)
	for n in tree.get_nodes_in_group("character"):
		var c := n as CharacterBase
		if c == null or c == actor or c.is_dead or c.team == actor.team:
			continue
		if c.is_force_grabbed or c.is_force_held:
			continue
		var grab_pt := c.get_chest_position() + Vector3.UP * 0.14
		var d := hand_pos.distance_to(grab_pt)
		if d <= ENEMY_GRAB_RADIUS and d < best_d:
			best_d = d
			best = c

	# 2. Direct touch PhysicsProp candidate (crates, benches, busts, drums within 28 cm)
	for n2 in tree.get_nodes_in_group("physics_prop"):
		var p := n2 as PhysicsProp
		if p == null or not p.is_force_throwable or p.is_force_grabbed:
			continue
		var d2 := hand_pos.distance_to(p.global_position)
		if d2 <= PROP_GRAB_RADIUS and d2 < best_d:
			best_d = d2
			best = p

	return best


func _begin_grab(target: Node3D, hand_pos: Vector3) -> void:
	if target == null or not is_instance_valid(target):
		return
	held_target = target
	_held_is_enemy = target is CharacterBase
	var hb := _get_hand_world_basis()
	if _held_is_enemy:
		var enemy := target as CharacterBase
		# Pure physical grapple — ZERO Force energy spent!
		enemy.enter_force_grab(actor)
		if enemy.has_method("request_network_force_grab"):
			enemy.call("request_network_force_grab", actor)
		_held_local_offset = Vector3(0.0, -0.16, -0.22)
		AudioManager.play_3d("melee_bash", hand_pos, -6.5)
	elif target is PhysicsProp:
		var prop := target as PhysicsProp
		prop.enter_force_grab(actor)
		var rel_w := prop.global_position - hand_pos
		_held_local_offset = (hb.inverse() * rel_w).limit_length(0.22)
		AudioManager.play_3d("weapon_swap", hand_pos, -6.0)
	if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
		hand_vis.call("set_force_pose", "physical_grab")
	XRManager.trigger_haptic(hand_side, 0.42, 0.06, 175.0)


func _tick_held_target(_delta: float, hand_pos: Vector3) -> void:
	if not is_holding():
		return
	var hb := _get_hand_world_basis()
	var desired_pos := hand_pos + hb * _held_local_offset
	if _held_is_enemy:
		var enemy := held_target as CharacterBase
		# Anchor enemy chest/collar right at our gripping hand!
		var body_target := desired_pos - Vector3.UP * 1.12
		enemy.set_force_target_position(body_target)
		if enemy.has_method("request_network_force_target"):
			enemy.call("request_network_force_target", body_target)
		# Physical wall-slam check: slamming a grappled Clone into a Temple wall/pillar deals heavy damage!
		if _slam_cd <= 0.0:
			var vel := _compute_peak_throw_velocity()
			if vel.length() >= WALL_SLAM_SPEED:
				var world := get_world_3d()
				if world != null and world.direct_space_state != null:
					var rq := PhysicsRayQueryParameters3D.create(enemy.get_chest_position(), enemy.get_chest_position() + vel.normalized() * 0.55, 1)
					rq.exclude = [actor.get_rid(), enemy.get_rid()]
					var hit := world.direct_space_state.intersect_ray(rq)
					if not hit.is_empty():
						_slam_cd = WALL_SLAM_COOLDOWN
						var hp: Vector3 = hit["position"]
						enemy.set_pending_damage_kind("force")
						enemy.apply_damage(WALL_SLAM_DAMAGE, actor, hp, vel.normalized() * 4.5)
						VfxManager.spawn_spark_burst(hp, Color(1.0, 0.78, 0.45), 14, hit["normal"], 48.0)
						AudioManager.play_3d("melee_bash", hp, -1.5)
						XRManager.trigger_haptic(hand_side, 0.78, 0.09, 145.0)
	elif held_target is PhysicsProp:
		var prop := held_target as PhysicsProp
		prop.set_force_target_position(desired_pos)


func _release_held(throw_vel: Vector3) -> void:
	var t := held_target
	var was_enemy := _held_is_enemy
	held_target = null
	_held_is_enemy = false
	if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
		hand_vis.call("set_force_pose", "none")
	if t == null or not is_instance_valid(t):
		return
	var launch := throw_vel * THROW_VELOCITY_SCALE if throw_vel.length() >= 1.1 else Vector3.ZERO
	if launch.length() > 0.1:
		launch = (launch + Vector3.UP * 1.1).limit_length(THROW_MAX_SPEED)
	if was_enemy and t is CharacterBase:
		var enemy := t as CharacterBase
		enemy.exit_force_grab(launch)
		if enemy.has_method("request_network_force_release"):
			enemy.call("request_network_force_release", launch, false)
	elif t is PhysicsProp:
		(t as PhysicsProp).exit_force_grab(launch)
	if launch.length() >= 3.0:
		AudioManager.play_3d("melee_bash", _get_hand_world_pos(), -5.0)
		XRManager.trigger_haptic(hand_side, 0.48, 0.065, 165.0)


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
	var ob := xr_origin.global_basis if (xr_origin != null and xr_origin.is_inside_tree()) else Basis.IDENTITY
	return ob * best_v
