class_name ForceSystem
extends Node
## Jedi Force powers (child of JediController, node name "ForceSystem").
##
## - Energy 0..100, regenerates 18/s (0.75 s delay after spending, paused while defending/grabbing/charging).
## - Held L2 block drains 10 Force/bolt (Guard Break when depleted); timed Perfect Deflect costs 0.
## - Kills refill energy immediately (+25 saber, +20 deflect, +15 Force) and clear regen delay.
## - L1 Force Grab: nearest Trooper / PhysicsProp in a 16 m forward cone (dot > 0.55). Suspended with a
##   spring-damper; Left Stick = lateral (X) + depth (forward/back), Right Stick = height (Y) + lateral.
##   Releasing L1 while holding a movement direction flings the target violently in that direction (30 m/s);
##   R2 while grabbing launches the target at 30 m/s along the aim (10 Force).
## - R2 Force Push: hold up to 1.2 s (charge 0.25..1.0); expanding funnel (10.5..17 m range,
##   1.05 m near radius widening at 28..38 deg half-angle) with distance + rim falloff; also scatters
##   incoming enemy blaster bolts. Costs 18..38 Force.
## - R1 Force Pull: nearest Trooper / prop in a 16 m cone (15 Force). Troopers within 3.2 m (or once pulled inside 3.2 m)
##   enter a 2.5 s Close Force Hold floating 1.85 m in front of the Jedi (stab with Square/Triangle, throw with R2).
##
## Stick vectors follow Godot convention (up = -Y), e.g. Input.get_vector(left, right, up, down).

signal energy_changed(current: float, maximum: float)
signal kill_refill_granted(amount: float, kind: String)
signal guard_broken()
signal grab_started(target: Node3D)
signal grab_ended(target: Node3D, thrown: bool)
signal push_released(charge: float, affected: Array)
signal pull_executed(target: Node3D, into_hold: bool)
signal hold_started(target: Node3D)
signal hold_ended(target: Node3D)

const MAX_ENERGY := 100.0
const REGEN_PER_SEC := 18.0
const REGEN_DELAY := 0.75

const BLOCK_BOLT_COST := 10.0
const PERFECT_DEFLECT_COST := 0.0
const GUARD_BREAK_STUN := 0.35

const KILL_REFILL_SABER := 25.0
const KILL_REFILL_DEFLECT := 20.0
const KILL_REFILL_FORCE := 15.0

const GRAB_RANGE := 16.0
const GRAB_MIN_DOT := 0.55
const GRAB_COST := 14.0
const GRAB_DRAIN_PER_SEC := 7.0
const GRAB_THROW_COST := 10.0
const GRAB_THROW_SPEED := 30.0
const GRAB_STEER_SPEED := 5.0
const GRAB_HEIGHT_SPEED := 3.2
const GRAB_DEPTH_MIN := 2.2
const GRAB_DEPTH_MAX := 12.0
const GRAB_LATERAL_MAX := 6.0
const GRAB_HEIGHT_MIN := 1.05
const GRAB_HEIGHT_MAX := 6.0
const GRAB_INITIAL_LIFT := 1.0
const GRAB_BREAK_DISTANCE := 22.0

const PUSH_MAX_CHARGE_TIME := 1.2
const PUSH_MIN_CHARGE := 0.25
const PUSH_MIN_RANGE := 10.5
const PUSH_RANGE := 17.0
const PUSH_FUNNEL_NEAR_RADIUS := 1.05
const PUSH_FUNNEL_HALF_ANGLE_MIN_DEG := 28.0
const PUSH_HALF_ANGLE_DEG := 38.0
const PUSH_POINT_BLANK_DIST := 2.0
const PUSH_FAR_FALLOFF := 0.24
const PUSH_RIM_MIN_FALLOFF := 0.68
const PUSH_BASE_SPEED := 14.0
const PUSH_CHARGE_SPEED := 24.0
const PUSH_BASE_COST := 18.0
const PUSH_CHARGE_COST := 20.0

const PULL_RANGE := 16.0
const PULL_COST := 15.0
const PULL_TIMEOUT := 1.4

const HOLD_RANGE := 3.2
const HOLD_DURATION := 2.5
const HOLD_DISTANCE := 1.85
const VR_HOLD_DISTANCE := 1.35
const HOLD_LIFT := 0.45
const HOLD_THROW_SPEED := 28.0

const LOS_MASK := 1

var jedi: CharacterBase
var force_energy: float = MAX_ENERGY
var max_force_energy: float = MAX_ENERGY
var grabbed_target: Node3D = null
var held_trooper: CharacterBase = null
var hold_timer: float = 0.0
var is_hold_pulling: bool = false
var is_push_charging: bool = false
var push_charge_time: float = 0.0

var _regen_block: float = 0.0
var _kill_refill_flash: float = 0.0
var _grab_depth: float = 4.0
var _grab_lateral: float = 0.0
var _grab_height: float = 1.6
var _grab_forward: Vector3 = Vector3.FORWARD
var _grab_right: Vector3 = Vector3.RIGHT
var _grab_prev_pos: Vector3 = Vector3.ZERO
var _grab_carried_vel: Vector3 = Vector3.ZERO
var _vr_world_target_active: bool = false
var _vr_world_target: Vector3 = Vector3.ZERO
var _prop_aura: ForceGripAura = null
var _charge_vfx: Node3D = null
var _grab_loop_player: AudioStreamPlayer3D = null
var _pull_timer: float = 0.0


func _ready() -> void:
	jedi = get_parent() as CharacterBase


func _exit_tree() -> void:
	_stop_push_charge_vfx()
	_stop_grab_loop_audio()


func _physics_process(delta: float) -> void:
	if jedi == null or not is_instance_valid(jedi):
		return
	if jedi.is_dead:
		cancel_all()
		return
	if jedi.is_in_hitstop():
		return
	if _kill_refill_flash > 0.0:
		_kill_refill_flash = maxf(0.0, _kill_refill_flash - delta)
	_update_regen(delta)
	_update_grab(delta)
	_update_hold(delta)


# ==============================================================================
# ENERGY
# ==============================================================================

func _get_last_stand_regen_mult() -> float:
	if MatchManager == null or not MatchManager.has_method("get_jedi_last_stand_tier"):
		return 1.0
	var tier := int(MatchManager.call("get_jedi_last_stand_tier"))
	if tier >= 2:
		return 1.45
	if tier == 1:
		return 1.25
	return 1.0


func _get_last_stand_delay_mult() -> float:
	if MatchManager == null or not MatchManager.has_method("get_jedi_last_stand_tier"):
		return 1.0
	var tier := int(MatchManager.call("get_jedi_last_stand_tier"))
	if tier >= 2:
		return 0.55
	if tier == 1:
		return 0.70
	return 1.0


func _update_regen(delta: float) -> void:
	if _regen_block > 0.0:
		_regen_block -= delta
		return
	if jedi.is_defending or grabbed_target != null or held_trooper != null or is_push_charging:
		return
	if force_energy < MAX_ENERGY:
		force_energy = minf(MAX_ENERGY, force_energy + REGEN_PER_SEC * _get_last_stand_regen_mult() * delta)
		energy_changed.emit(force_energy, MAX_ENERGY)


func _spend(amount: float) -> void:
	force_energy = maxf(0.0, force_energy - amount)
	_regen_block = REGEN_DELAY * _get_last_stand_delay_mult()
	energy_changed.emit(force_energy, MAX_ENERGY)


func consume_block_bolt() -> bool:
	if force_energy < BLOCK_BOLT_COST:
		force_energy = 0.0
		_regen_block = REGEN_DELAY * _get_last_stand_delay_mult()
		energy_changed.emit(force_energy, MAX_ENERGY)
		guard_broken.emit()
		return false
	_spend(BLOCK_BOLT_COST)
	return true


func grant_kill_refill(kind: String = "saber") -> float:
	var amount := KILL_REFILL_SABER
	match kind:
		"deflect":
			amount = KILL_REFILL_DEFLECT
		"force":
			amount = KILL_REFILL_FORCE
		_:
			amount = KILL_REFILL_SABER
	_regen_block = 0.0
	_kill_refill_flash = 0.55
	force_energy = minf(MAX_ENERGY, force_energy + amount)
	energy_changed.emit(force_energy, MAX_ENERGY)
	kill_refill_granted.emit(amount, kind)
	return amount


func get_refill_flash_ratio() -> float:
	return clampf(_kill_refill_flash / 0.55, 0.0, 1.0)


func has_energy(amount: float) -> bool:
	return force_energy >= amount


## Public energy spend helper (used by Saber Throw, VR Force Repulse, etc.).
func spend(amount: float) -> bool:
	if force_energy < amount:
		return false
	_spend(amount)
	return true


func restore_energy(amount: float = MAX_ENERGY) -> void:
	force_energy = clampf(force_energy + amount, 0.0, MAX_ENERGY)
	energy_changed.emit(force_energy, MAX_ENERGY)


# ==============================================================================
# TARGETING
# ==============================================================================

## Nearest valid Trooper / PhysicsProp inside `max_range` whose direction from the Jedi chest has
## dot(aim) > `min_dot`, with a clear line of sight through world geometry.
func find_target(aim_dir: Vector3, max_range: float = GRAB_RANGE, min_dot: float = GRAB_MIN_DOT, include_troopers: bool = true, include_props: bool = true, custom_origin: Vector3 = Vector3.INF) -> Node3D:
	if jedi == null or not jedi.is_inside_tree():
		return null
	var aim := _resolve_aim(aim_dir)
	var origin := custom_origin if custom_origin.is_finite() else jedi.get_chest_position()
	var best: Node3D = null
	var best_score := INF
	for n in _candidates(include_troopers, include_props):
		var node := n as Node3D
		var p := _target_point(node)
		var to := p - origin
		var d := to.length()
		if d > max_range or d < 0.05:
			continue
		var dot := (to / d).dot(aim)
		if dot <= min_dot:
			continue
		if not _has_line_of_sight(origin, p, node):
			continue
		var score := d * (1.0 + (1.0 - dot) * 2.5)
		if node is ThermalDetonator:
			score *= 0.68 # Prioritize catching live incoming enemy grenades cleanly!
		elif node is PhysicsProp:
			score *= 1.15
		if score < best_score:
			best_score = score
			best = node
	return best


func _candidates(include_troopers: bool, include_props: bool) -> Array:
	var out: Array = []
	var tree := jedi.get_tree()
	if include_troopers:
		for n in tree.get_nodes_in_group("trooper"):
			var c := n as CharacterBase
			if c == null or c == jedi or c.is_dead or c.team == jedi.team:
				continue
			if (c.is_force_grabbed or c.is_force_held) and c.force_holder != jedi:
				continue
			out.append(c)
	if include_props:
		for n in tree.get_nodes_in_group("physics_prop"):
			var p := n as PhysicsProp
			if p == null or not p.is_force_throwable or p.is_force_grabbed:
				continue
			out.append(p)
		# v1.31.0 I3: Airborne enemy Thermal Detonators can be Force-Grabbed / Caught in mid-air!
		for dn in tree.get_nodes_in_group("thermal_detonators"):
			var det := dn as ThermalDetonator
			if det == null or not is_instance_valid(det) or det.is_force_grabbed or det.team == jedi.team:
				continue
			out.append(det)
	return out


func _target_point(node: Node3D) -> Vector3:
	var c := node as CharacterBase
	if c != null:
		return c.get_chest_position()
	return node.global_position


func _has_line_of_sight(from: Vector3, to: Vector3, target: Node3D) -> bool:
	var world := jedi.get_world_3d()
	if world == null or world.direct_space_state == null:
		return true
	var exclude: Array[RID] = [jedi.get_rid()]
	var q := PhysicsRayQueryParameters3D.create(from, to, LOS_MASK, exclude)
	var hit := world.direct_space_state.intersect_ray(q)
	return hit.is_empty() or hit.get("collider", null) == target


func _resolve_aim(aim_dir: Vector3) -> Vector3:
	if aim_dir.length_squared() > 0.0001:
		return aim_dir.normalized()
	return jedi.get_aim_direction()


func _flat(v: Vector3) -> Vector3:
	var f := Vector3(v.x, 0.0, v.z)
	return f.normalized() if f.length_squared() > 0.0001 else Vector3.FORWARD


# ==============================================================================
# L2 FORCE GRAB
# ==============================================================================

func grab_begin(aim_dir: Vector3 = Vector3.ZERO) -> Node3D:
	if jedi == null or jedi.is_dead or grabbed_target != null or held_trooper != null:
		return null
	if force_energy < GRAB_COST:
		return null
	var target := find_target(aim_dir, GRAB_RANGE, GRAB_MIN_DOT)
	if target == null:
		return null
	return grab_begin_target(target, aim_dir)


## Begins a Force Grab on an already-selected target (used by Synapse VR targeting & grab_begin).
func grab_begin_target(target: Node3D, aim_dir: Vector3 = Vector3.ZERO) -> Node3D:
	if jedi == null or jedi.is_dead or grabbed_target != null or held_trooper != null:
		return null
	if target == null or not is_instance_valid(target):
		return null
	if force_energy < GRAB_COST:
		return null
	_spend(GRAB_COST)
	grabbed_target = target
	_vr_world_target_active = false
	target.call("enter_force_grab", jedi)
	if not NetworkManager.is_authority() and jedi.is_locally_simulated() and target is CharacterBase:
		(target as CharacterBase).request_network_force_grab(jedi, false)
	var aim := _resolve_aim(aim_dir)
	_grab_forward = _flat(aim)
	_grab_right = _grab_forward.cross(Vector3.UP).normalized()
	var rel := target.global_position - jedi.global_position
	_grab_depth = clampf(rel.dot(_grab_forward), GRAB_DEPTH_MIN, GRAB_DEPTH_MAX)
	_grab_lateral = clampf(rel.dot(_grab_right), -GRAB_LATERAL_MAX, GRAB_LATERAL_MAX)
	_grab_height = clampf(rel.y + GRAB_INITIAL_LIFT, GRAB_HEIGHT_MIN + 0.5, GRAB_HEIGHT_MAX)
	_grab_prev_pos = target.global_position
	_grab_carried_vel = Vector3.ZERO
	if target is PhysicsProp:
		if _prop_aura != null and is_instance_valid(_prop_aura):
			_prop_aura.scatter_and_free(Vector3.ZERO)
		_prop_aura = VfxManager.create_force_grip_aura()
		if _prop_aura != null:
			target.add_child(_prop_aura)
	var chest := jedi.get_chest_position()
	_start_grab_loop_audio(target)
	VfxManager.spawn_force_ring(chest, _target_point(target) - chest, 1.6)
	grab_started.emit(target)
	return target


func _start_grab_loop_audio(target: Node3D) -> void:
	_stop_grab_loop_audio()
	if target == null or not is_instance_valid(target):
		return
	if AudioManager.has_method("create_looping_player_3d"):
		_grab_loop_player = AudioManager.call("create_looping_player_3d", "force_grab_loop", target, -4.0, 5.0, 32.0) as AudioStreamPlayer3D
		if _grab_loop_player != null:
			_grab_loop_player.play()


func _stop_grab_loop_audio() -> void:
	if _grab_loop_player != null and is_instance_valid(_grab_loop_player):
		_grab_loop_player.stop()
		_grab_loop_player.queue_free()
	_grab_loop_player = null


## Steers the grabbed target. Left Stick: X = lateral, Y = depth. Right Stick: Y = height, X = lateral.
func grab_update(left_stick: Vector2, right_stick: Vector2, cam_basis: Basis, dt: float) -> void:
	if grabbed_target == null:
		return
	_grab_forward = _flat(-cam_basis.z)
	_grab_right = _flat(cam_basis.x)
	var lateral_input := clampf(left_stick.x + right_stick.x, -1.0, 1.0)
	_grab_lateral = clampf(_grab_lateral + lateral_input * GRAB_STEER_SPEED * dt, -GRAB_LATERAL_MAX, GRAB_LATERAL_MAX)
	_grab_depth = clampf(_grab_depth - left_stick.y * GRAB_STEER_SPEED * dt, GRAB_DEPTH_MIN, GRAB_DEPTH_MAX)
	_grab_height = clampf(_grab_height - right_stick.y * GRAB_HEIGHT_SPEED * dt, GRAB_HEIGHT_MIN, GRAB_HEIGHT_MAX)


func get_grab_target_position() -> Vector3:
	if _vr_world_target_active:
		return _vr_world_target
	return jedi.global_position + _grab_forward * _grab_depth + _grab_right * _grab_lateral + Vector3.UP * _grab_height


func set_vr_grab_world_target(world_pos: Vector3) -> void:
	if jedi == null or not is_instance_valid(jedi):
		return
	var origin := jedi.get_chest_position()
	var offset := (world_pos - origin).limit_length(GRAB_BREAK_DISTANCE - 1.0)
	var clamped := origin + offset
	clamped.y = maxf(0.25, clamped.y)
	_vr_world_target = clamped
	_vr_world_target_active = true


func _update_grab(delta: float) -> void:
	if grabbed_target == null:
		return
	if not is_instance_valid(grabbed_target):
		_cleanup_grab_state(Vector3.ZERO)
		grabbed_target = null
		grab_ended.emit(null, false)
		return
	var c := grabbed_target as CharacterBase
	if c != null and (c.is_dead or not c.is_force_grabbed):
		var lost := grabbed_target
		_cleanup_grab_state(Vector3.ZERO)
		grabbed_target = null
		grab_ended.emit(lost, false)
		return
	var p := grabbed_target as PhysicsProp
	if p != null and not p.is_force_grabbed:
		var lost_prop := grabbed_target
		_cleanup_grab_state(Vector3.ZERO)
		grabbed_target = null
		grab_ended.emit(lost_prop, false)
		return
	var td_g := grabbed_target as ThermalDetonator
	if td_g != null and not td_g.is_force_grabbed:
		var lost_td := grabbed_target
		_cleanup_grab_state(Vector3.ZERO)
		grabbed_target = null
		grab_ended.emit(lost_td, false)
		return
	if grabbed_target.global_position.distance_to(jedi.global_position) > GRAB_BREAK_DISTANCE:
		grab_release(Vector3.ZERO)
		return
	force_energy = maxf(0.0, force_energy - GRAB_DRAIN_PER_SEC * delta)
	energy_changed.emit(force_energy, MAX_ENERGY)
	if force_energy <= 0.0:
		grab_release(Vector3.ZERO)
		return
	var cur_pos := grabbed_target.global_position
	var raw_v := (cur_pos - _grab_prev_pos) / maxf(delta, 0.001)
	_grab_carried_vel = _grab_carried_vel.lerp(raw_v, 1.0 - exp(-10.0 * delta))
	_grab_prev_pos = cur_pos
	if _prop_aura != null and is_instance_valid(_prop_aura):
		_prop_aura.set_kinetic_intensity(_grab_carried_vel.length(), 1.5)
	var goal_pos := get_grab_target_position()
	grabbed_target.call("set_force_target_position", goal_pos)
	if not NetworkManager.is_authority() and jedi.is_locally_simulated() and grabbed_target is CharacterBase:
		(grabbed_target as CharacterBase).request_network_force_target(goal_pos, delta)


func _cleanup_grab_state(throw_vel: Vector3) -> void:
	_stop_grab_loop_audio()
	if _prop_aura != null and is_instance_valid(_prop_aura):
		_prop_aura.scatter_and_free(throw_vel)
	_prop_aura = null
	_grab_carried_vel = Vector3.ZERO
	_vr_world_target_active = false


func grab_release(throw_vel: Vector3 = Vector3.ZERO, inherit_momentum: bool = false) -> Node3D:
	var target := grabbed_target
	grabbed_target = null
	if inherit_momentum and throw_vel.length_squared() < 0.01 and _grab_carried_vel.length() > 2.2:
		throw_vel = (_grab_carried_vel * 1.45).limit_length(GRAB_THROW_SPEED)
	_cleanup_grab_state(throw_vel)
	if target != null and is_instance_valid(target):
		target.call("exit_force_grab", throw_vel)
		if not NetworkManager.is_authority() and jedi.is_locally_simulated() and target is CharacterBase:
			(target as CharacterBase).request_network_force_release(throw_vel, false)
	_regen_block = REGEN_DELAY
	grab_ended.emit(target, throw_vel.length() > 0.1)
	return target


func grab_release_with_velocity(vel: Vector3) -> Node3D:
	if grabbed_target != null and vel.length() > 6.0:
		AudioManager.play_3d("force_push_release", grabbed_target.global_position, -2.5)
		RobeClothModifier.broadcast_force_gust(jedi.get_tree(), jedi.get_chest_position(), vel.normalized(), 12.0, 12.0)
		if AudioManager.has_method("report_noise"):
			AudioManager.report_noise(jedi.get_chest_position(), 24.0, "jedi")
	return grab_release(vel, false)


## R2 while grabbing: violent launch along the aim.
func grab_throw(aim_dir: Vector3 = Vector3.ZERO) -> Node3D:
	if grabbed_target == null:
		return null
	if not has_energy(GRAB_THROW_COST):
		return grab_release(Vector3.ZERO, false)
	_spend(GRAB_THROW_COST)
	var aim := _resolve_aim(aim_dir)
	var lift := Vector3.UP * 1.5 if aim.y > -0.35 else Vector3.ZERO
	var vel := aim * GRAB_THROW_SPEED + lift
	AudioManager.play_3d("force_push_release", grabbed_target.global_position, -2.0)
	RobeClothModifier.broadcast_force_gust(jedi.get_tree(), jedi.get_chest_position(), aim, 12.0, 12.0)
	if AudioManager.has_method("report_noise"):
		AudioManager.report_noise(jedi.get_chest_position(), 28.0, "jedi")
	return grab_release(vel)


func is_grabbing() -> bool:
	return grabbed_target != null and is_instance_valid(grabbed_target)


# ==============================================================================
# R2 FORCE PUSH
# ==============================================================================

static func _push_charge_alpha(charge: float) -> float:
	return clampf((charge - PUSH_MIN_CHARGE) / maxf(1.0 - PUSH_MIN_CHARGE, 0.001), 0.0, 1.0)


static func get_push_effective_range(charge: float) -> float:
	return lerpf(PUSH_MIN_RANGE, PUSH_RANGE, _push_charge_alpha(charge))


static func get_push_funnel_half_angle_deg(charge: float) -> float:
	return lerpf(PUSH_FUNNEL_HALF_ANGLE_MIN_DEG, PUSH_HALF_ANGLE_DEG, _push_charge_alpha(charge))


static func get_push_funnel_radius(z_along: float, charge: float) -> float:
	return PUSH_FUNNEL_NEAR_RADIUS + maxf(z_along, 0.0) * tan(deg_to_rad(get_push_funnel_half_angle_deg(charge)))


static func evaluate_push_funnel(origin: Vector3, aim_dir: Vector3, target_pos: Vector3, charge: float) -> Dictionary:
	var aim := aim_dir.normalized() if aim_dir.length_squared() > 0.0001 else Vector3.FORWARD
	var to := target_pos - origin
	var d := to.length()
	var z_along := to.dot(aim)
	var radial_dist := (to - aim * z_along).length()
	var eff_range := get_push_effective_range(charge)
	var funnel_r := get_push_funnel_radius(z_along, charge)
	var inside := (z_along >= -0.35) and (z_along <= eff_range) and (d <= eff_range * 1.12) and (radial_dist <= funnel_r)
	var t_dist := clampf(maxf(d - PUSH_POINT_BLANK_DIST, 0.0) / maxf(eff_range - PUSH_POINT_BLANK_DIST, 1.0), 0.0, 1.0)
	var dist_falloff := lerpf(1.0, PUSH_FAR_FALLOFF, pow(t_dist, 1.15))
	var radial_ratio := clampf(radial_dist / maxf(funnel_r, 0.01), 0.0, 1.0)
	var rim_falloff := lerpf(1.0, PUSH_RIM_MIN_FALLOFF, radial_ratio * radial_ratio)
	var strength := dist_falloff * rim_falloff if inside else 0.0
	return {
		"inside": inside,
		"dist": d,
		"z_along": z_along,
		"radial_dist": radial_dist,
		"funnel_radius": funnel_r,
		"effective_range": eff_range,
		"dist_falloff": dist_falloff,
		"rim_falloff": rim_falloff,
		"strength": strength,
	}


func push_begin() -> bool:
	if jedi == null or jedi.is_dead or grabbed_target != null:
		return false
	if force_energy < PUSH_BASE_COST:
		return false
	is_push_charging = true
	push_charge_time = 0.0
	_start_push_charge_vfx()
	AudioManager.play_3d("force_push_charge", jedi.global_position, -4.0)
	return true


## Accumulates charge (max 1.2 s). Returns the current 0.25..1.0 power scalar.
func push_charge(dt: float) -> float:
	if not is_push_charging:
		if not push_begin():
			return 0.0
	push_charge_time = minf(push_charge_time + dt, PUSH_MAX_CHARGE_TIME)
	if _charge_vfx != null and is_instance_valid(_charge_vfx) and _charge_vfx.has_method("set_charge"):
		_charge_vfx.call("set_charge", get_push_charge_progress())
	return get_push_charge()


func _start_push_charge_vfx() -> void:
	_stop_push_charge_vfx()
	if DisplayServer.get_name() == "headless" or jedi == null or not is_instance_valid(jedi):
		return
	if not VfxManager.has_method("create_force_charge_aura"):
		return
	var aura := VfxManager.call("create_force_charge_aura") as Node3D
	if aura == null:
		return
	var parent_node: Node3D = null
	var local_offset := Vector3.ZERO
	var vr_rig_v: Variant = jedi.get("vr_rig")
	if vr_rig_v is Node3D and is_instance_valid(vr_rig_v) and XRManager.is_vr_active():
		var lc_v: Variant = (vr_rig_v as Node3D).get("left_ctrl")
		if lc_v is Node3D and is_instance_valid(lc_v):
			parent_node = lc_v as Node3D
			local_offset = Vector3(0.0, 0.0, -0.06)
	if parent_node == null:
		var app_v: Variant = jedi.get("appearance")
		if app_v is Node and is_instance_valid(app_v) and (app_v as Node).has_method("get_left_hand_attachment"):
			var lh := (app_v as Node).call("get_left_hand_attachment") as Node3D
			if lh != null and is_instance_valid(lh):
				parent_node = lh
				local_offset = Vector3(0.04, 0.08, 0.04)
	if parent_node == null:
		parent_node = jedi
		local_offset = Vector3(0.0, 1.22, -0.45)
	parent_node.add_child(aura)
	aura.position = local_offset
	if aura.has_method("set_charge"):
		aura.call("set_charge", 0.0)
	_charge_vfx = aura


func _stop_push_charge_vfx() -> void:
	if _charge_vfx != null and is_instance_valid(_charge_vfx):
		_charge_vfx.queue_free()
	_charge_vfx = null


func get_push_charge() -> float:
	return lerpf(PUSH_MIN_CHARGE, 1.0, clampf(push_charge_time / PUSH_MAX_CHARGE_TIME, 0.0, 1.0))


## 0..1 charge progress for the HUD.
func get_push_charge_progress() -> float:
	if not is_push_charging:
		return 0.0
	return clampf(push_charge_time / PUSH_MAX_CHARGE_TIME, 0.0, 1.0)


## HUD alias of get_push_charge_progress().
func get_push_charge_ratio() -> float:
	return get_push_charge_progress()


## Releases the funnel Force Push. Returns the charge scalar used (0.0 if it fizzled for lack of energy).
func push_release(aim_dir: Vector3 = Vector3.ZERO, custom_origin: Vector3 = Vector3.INF) -> float:
	_stop_push_charge_vfx()
	if jedi == null or jedi.is_dead:
		is_push_charging = false
		return 0.0
	var charge := get_push_charge() if is_push_charging else PUSH_MIN_CHARGE
	is_push_charging = false
	push_charge_time = 0.0
	if force_energy < PUSH_BASE_COST:
		return 0.0
	var cost := PUSH_BASE_COST + PUSH_CHARGE_COST * charge
	if force_energy < cost:
		charge = clampf((force_energy - PUSH_BASE_COST) / PUSH_CHARGE_COST, PUSH_MIN_CHARGE, charge)
		cost = minf(force_energy, PUSH_BASE_COST + PUSH_CHARGE_COST * charge)
	_spend(cost)

	var aim := _resolve_aim(aim_dir)
	var origin := custom_origin if custom_origin.is_finite() else jedi.get_chest_position()
	var eff_range := get_push_effective_range(charge)
	var half_angle := get_push_funnel_half_angle_deg(charge)
	var affected: Array = []
	for n in _candidates(true, true):
		var node := n as Node3D
		var p := _target_point(node)
		var eval := evaluate_push_funnel(origin, aim, p, charge)
		if not bool(eval["inside"]):
			continue
		if not _has_line_of_sight(origin, p, node):
			continue
		var strength := float(eval["strength"])
		var mag := (PUSH_BASE_SPEED + PUSH_CHARGE_SPEED * charge) * strength
		var to := p - origin
		var dir := to.normalized() if to.length_squared() > 0.09 else aim
		var push_dir := aim.lerp(dir, 0.42).normalized()
		push_dir.y = maxf(push_dir.y, 0.0)
		push_dir = push_dir.normalized()
		var lift := (2.6 + 4.2 * charge) * lerpf(0.32, 1.0, strength)
		var vel := push_dir * mag + Vector3.UP * lift
		if node == held_trooper:
			release_hold(vel)
		else:
			var c := node as CharacterBase
			if c != null:
				c.apply_force_impulse(vel, jedi)
				if not NetworkManager.is_authority() and jedi.is_locally_simulated():
					c.request_network_force_impulse(vel, jedi)
			else:
				var p_prop := node as PhysicsProp
				if p_prop != null:
					if p_prop.has_meta("temple_astromech"):
						var dr: Variant = p_prop.get_meta("temple_astromech")
						if dr != null and is_instance_valid(dr) and dr.has_method("on_force_pushed"):
							dr.call("on_force_pushed", vel, jedi)
					if p_prop.has_meta("ambient_star_wars_droid"):
						var swdr: Variant = p_prop.get_meta("ambient_star_wars_droid")
						if swdr != null and is_instance_valid(swdr) and swdr.has_method("on_force_pushed"):
							swdr.call("on_force_pushed", vel, jedi)
					if charge >= 0.72 and p_prop.has_method("take_prop_damage") and p_prop.destructible:
						p_prop.call("take_prop_damage", 48.0 * charge, p_prop.global_position, vel * 0.55)
					if is_instance_valid(p_prop) and not p_prop.is_shattered:
						p_prop.apply_force_push(vel, jedi)
		affected.append(node)

	# Scatter enemy blaster bolts caught inside the funnel shockwave.
	if jedi.is_inside_tree():
		for b in jedi.get_tree().get_nodes_in_group("blaster_bolts"):
			var bolt := b as BlasterBolt
			if bolt == null or not is_instance_valid(bolt) or bolt.team == jedi.team or bolt.is_remote_visual:
				continue
			var b_eval := evaluate_push_funnel(origin, aim, bolt.global_position, charge)
			if not bool(b_eval["inside"]):
				continue
			var b_to := bolt.global_position - origin
			var b_dir := b_to.normalized() if b_to.length_squared() > 0.04 else aim
			var scatter_dir := aim.lerp(b_dir, 0.45).normalized()
			bolt.deflect(scatter_dir, jedi, false)
		# Classic Battlefront II / Star Wars counterplay: Force Push enemy Thermal Detonators straight back!
		for td in jedi.get_tree().get_nodes_in_group("thermal_detonators"):
			var det := td as Node3D
			if det == null or not is_instance_valid(det) or not det.has_method("apply_force_push_deflect"):
				continue
			if str(det.get("team")) == jedi.team:
				continue
			var d_eval := evaluate_push_funnel(origin, aim, det.global_position, charge)
			if not bool(d_eval["inside"]):
				continue
			var d_dir := (det.global_position - origin).normalized() if det.global_position.distance_squared_to(origin) > 0.04 else aim
			var fling_dir := aim.lerp(d_dir, 0.25).normalized()
			det.call("apply_force_push_deflect", fling_dir * (19.0 + 9.0 * charge) + Vector3.UP * 2.6, jedi)
			affected.append(det)
		# v1.28.0 M3: Force Push snaps hanging Temple chandeliers & blasts closed security blast doors!
		for ch in jedi.get_tree().get_nodes_in_group("temple_chandelier"):
			var ch_node := ch as Node3D
			if ch_node == null or not is_instance_valid(ch_node) or not ch_node.has_method("is_hanging") or not bool(ch_node.call("is_hanging")):
				continue
			var ch_eval := evaluate_push_funnel(origin, aim, ch_node.global_position, charge)
			if bool(ch_eval["inside"]):
				ch_node.call("trigger_drop", jedi)
				affected.append(ch_node)
		for bd in jedi.get_tree().get_nodes_in_group("temple_blast_door"):
			var bd_node := bd as Node3D
			if bd_node == null or not is_instance_valid(bd_node) or not bd_node.has_method("apply_saber_cut"):
				continue
			if bd_node.global_position.distance_to(origin) <= 7.8:
				var bd_eval := evaluate_push_funnel(origin, aim, bd_node.global_position + Vector3.UP * 1.8, charge)
				if bool(bd_eval["inside"]):
					bd_node.call("apply_saber_cut", 55.0 + 45.0 * charge, bd_node.global_position + Vector3.UP * 1.8, jedi)
					affected.append(bd_node)
		# v1.30.0 W2: Force Push spins Map Room Star-Map galaxy & recalibrates High Council Recall Beacon!
		for lm in jedi.get_tree().get_nodes_in_group("temple_holo_landmark"):
			var lm_node := lm as Node3D
			if lm_node == null or not is_instance_valid(lm_node) or not lm_node.has_method("trigger_force_spin"):
				continue
			var lm_eval := evaluate_push_funnel(origin, aim, lm_node.global_position + Vector3.UP * 1.6, charge)
			if bool(lm_eval["inside"]):
				lm_node.call("trigger_force_spin", 0.75 + 0.9 * charge, jedi)
				affected.append(lm_node)
		# v1.31.0 I3: Elemental Chain Reaction — Force Push sweeping across Temple flames launches a scorching fire wave cone!
		var fire_ignited := false
		for fn in jedi.get_tree().get_nodes_in_group("temple_fire"):
			var fnode := fn as Node3D
			if fnode == null or not is_instance_valid(fnode):
				continue
			var feval := evaluate_push_funnel(origin, aim, fnode.global_position + Vector3.UP * 0.6, charge)
			if bool(feval["inside"]):
				fire_ignited = true
				var fire_origin := fnode.global_position
				if VfxManager.has_method("spawn_fire_gust_wave"):
					VfxManager.call("spawn_fire_gust_wave", fire_origin, aim, eff_range)
				for cn in jedi.get_tree().get_nodes_in_group("character"):
					var tc := cn as CharacterBase
					if tc == null or tc == jedi or tc.is_dead or tc.team == jedi.team:
						continue
					var f_hit := evaluate_push_funnel(fire_origin, aim, tc.get_chest_position(), maxf(charge, 0.55))
					if bool(f_hit["inside"]):
						var scorch_dmg := (26.0 + 24.0 * charge) * float(f_hit["strength"])
						tc.set_pending_damage_kind("force")
						tc.apply_damage(scorch_dmg, jedi, tc.get_chest_position(), aim * (8.5 + 6.0 * charge) + Vector3.UP * 2.4)
				break
		if fire_ignited:
			AudioManager.play_3d("force_slam_boom", origin + aim * 2.0, -3.5, 0.05, 1.15)
		# v1.31.0 I1: Archive Holobook Cassette Swarms & Breakable Marble Rubble Chunks on Force Push!
		var lvl_env := jedi.get_tree().get_first_node_in_group("temple_level")
		if lvl_env != null and lvl_env.has_method("on_force_push_environment"):
			lvl_env.call("on_force_push_environment", origin, aim, eff_range, charge, jedi)

	VfxManager.spawn_force_push_funnel(origin, aim, eff_range, half_angle, charge)
	AudioManager.play_3d("force_push_release", origin, -0.5)
	if AudioManager.has_method("report_noise"):
		AudioManager.report_noise(origin, 42.0, "jedi")
	RobeClothModifier.broadcast_force_gust(jedi.get_tree(), origin, aim, 16.0 + 22.0 * charge, eff_range + 4.0)
	if jedi.has_method("broadcast_force_push_vfx"):
		jedi.call("broadcast_force_push_vfx", origin, aim, eff_range, half_angle, charge)
	if jedi.camera_rig != null:
		jedi.camera_rig.add_shake(0.2 + 0.35 * charge)
	if jedi.is_player_controlled and jedi.is_inside_tree():
		var lvl_fx := jedi.get_tree().get_first_node_in_group("temple_level")
		if lvl_fx != null:
			var hud_fx := lvl_fx.get_node_or_null("HUD")
			if hud_fx != null and hud_fx.has_method("trigger_combat_fx_pulse"):
				hud_fx.call("trigger_combat_fx_pulse", clampf(0.32 + 0.42 * charge, 0.32, 0.78), Color(0.34, 0.78, 1.0, 1.0), 0.36)
	push_released.emit(charge, affected)
	return charge


func cancel_push() -> void:
	is_push_charging = false
	push_charge_time = 0.0
	_stop_push_charge_vfx()


## 360-degree omnidirectional Force Repulse (used by VR dual-hand outward gesture).
func trigger_force_repulse(origin: Vector3, radius: float = 6.2, force_cost: float = 40.0) -> Array:
	if jedi == null or jedi.is_dead or not spend(force_cost):
		return []
	var affected: Array = []
	var r2 := radius * radius
	for n in _candidates(true, true):
		var node := n as Node3D
		var p := _target_point(node)
		var diff := p - origin
		if diff.length_squared() > r2 or diff.length_squared() < 0.01:
			continue
		if not _has_line_of_sight(origin, p, node):
			continue
		var d := diff.length()
		var falloff := clampf(1.0 - (d / radius) * 0.45, 0.45, 1.0)
		var away := Vector3(diff.x, 0.0, diff.z).normalized()
		if away.length_squared() < 0.001:
			away = Vector3.FORWARD
		var vel := away * (16.5 * falloff) + Vector3.UP * (5.8 * falloff)
		var c := node as CharacterBase
		if c != null:
			c.apply_force_impulse(vel, jedi)
			affected.append(c)
		else:
			var prop := node as PhysicsProp
			if prop != null:
				if prop.has_method("take_prop_damage") and prop.destructible:
					prop.call("take_prop_damage", 95.0 * falloff, p, vel * 0.5)
				if is_instance_valid(prop) and not prop.is_shattered:
					prop.apply_force_push(vel, jedi)
				affected.append(prop)
	VfxManager.spawn_force_ring(origin, Vector3.UP, radius * 1.1)
	VfxManager.spawn_impact_flash(origin, Color(0.45, 0.85, 1.0), 6.0, 7.5, 0.22)
	AudioManager.play_3d("force_slam_boom", origin, 0.0, 0.05)
	if AudioManager.has_method("report_noise"):
		AudioManager.report_noise(origin, 45.0, "jedi")
	return affected


# ==============================================================================
# R1 FORCE PULL -> CLOSE FORCE HOLD
# ==============================================================================

func pull_execute(aim_dir: Vector3 = Vector3.ZERO) -> Node3D:
	if jedi == null or jedi.is_dead or held_trooper != null or grabbed_target != null:
		return null
	if force_energy < PULL_COST:
		return null
	var target := find_target(aim_dir, PULL_RANGE, GRAB_MIN_DOT)
	if target == null:
		# v1.28.0 M3: If aiming up toward a hanging Temple Chandelier, Force-Pull snaps its chain!
		var ch_target := _find_chandelier_target(aim_dir)
		if ch_target != null:
			_spend(PULL_COST)
			var c_pos := ch_target.global_position
			AudioManager.play_3d("force_pull", c_pos, -1.5)
			VfxManager.spawn_force_ring(c_pos, Vector3.DOWN, 2.2)
			ch_target.call("trigger_drop", jedi)
			pull_executed.emit(ch_target, false)
			return ch_target
		return null
	_spend(PULL_COST)
	var chest := jedi.get_chest_position()
	var tp := _target_point(target)
	AudioManager.play_3d("force_pull", tp, -2.0)
	VfxManager.spawn_force_ring(tp, chest - tp, 1.4)
	RobeClothModifier.broadcast_force_gust(jedi.get_tree(), tp, (chest - tp).normalized(), 10.0, 12.0)
	var c := target as CharacterBase
	if c != null:
		held_trooper = c
		c.enter_force_hold(jedi)
		if not NetworkManager.is_authority() and jedi.is_locally_simulated():
			c.request_network_force_grab(jedi, true)
		var flat_d := Vector2(c.global_position.x - jedi.global_position.x, c.global_position.z - jedi.global_position.z).length()
		if flat_d <= HOLD_RANGE:
			_start_hold_window()
		else:
			is_hold_pulling = true
			_pull_timer = PULL_TIMEOUT
		c.set_force_target_position(_hold_point())
		pull_executed.emit(c, true)
		return c
	var det_pull := target as ThermalDetonator
	if det_pull != null:
		# v1.31.0 I3: Force Pull catches airborne enemy Thermal Detonator smoothly into Telekinetic Grip!
		grabbed_target = det_pull
		_vr_world_target_active = false
		det_pull.enter_force_grab(jedi)
		var aim_p := _resolve_aim(aim_dir)
		_grab_forward = _flat(aim_p)
		_grab_right = _grab_forward.cross(Vector3.UP).normalized()
		_grab_depth = 2.6
		_grab_lateral = 0.0
		_grab_height = 1.45
		_grab_prev_pos = det_pull.global_position
		_grab_carried_vel = Vector3.ZERO
		det_pull.set_force_target_position(get_grab_target_position())
		pull_executed.emit(det_pull, false)
		grab_started.emit(det_pull)
		return det_pull
	var prop := target as PhysicsProp
	if prop != null:
		var to_j := chest - prop.global_position
		var vel := to_j.normalized() * clampf(to_j.length() * 1.8, 8.0, 18.0) + Vector3.UP * 2.5
		prop.apply_force_push(vel, jedi)
		pull_executed.emit(prop, false)
	return target


func _start_hold_window() -> void:
	is_hold_pulling = false
	hold_timer = HOLD_DURATION
	hold_started.emit(held_trooper)


func _find_chandelier_target(aim_dir: Vector3) -> Node3D:
	if jedi == null or not jedi.is_inside_tree():
		return null
	var origin := jedi.get_chest_position()
	var dir := _resolve_aim(aim_dir)
	var best: Node3D = null
	var best_score := 0.70
	for n in jedi.get_tree().get_nodes_in_group("temple_chandelier"):
		var ch := n as Node3D
		if ch == null or not is_instance_valid(ch) or not ch.has_method("is_hanging") or not bool(ch.call("is_hanging")):
			continue
		var diff := ch.global_position - origin
		var d := diff.length()
		if d > 22.0 or d < 1.0:
			continue
		var dot := (diff / d).dot(dir)
		if dot > best_score:
			best_score = dot
			best = ch
	return best


func _hold_point() -> Vector3:
	var fwd := jedi.get_facing_direction()
	var dist := HOLD_DISTANCE
	if jedi.get("vr_rig") != null and XRManager.is_vr_active():
		var hfwd: Vector3 = XRManager.get_head_forward()
		hfwd.y = 0.0
		if hfwd.length_squared() > 0.0001:
			fwd = hfwd.normalized()
		dist = VR_HOLD_DISTANCE
	return jedi.global_position + fwd * dist + Vector3.UP * HOLD_LIFT


func _update_hold(delta: float) -> void:
	if held_trooper == null:
		return
	if not is_instance_valid(held_trooper) or held_trooper.is_dead or not held_trooper.is_force_held:
		var lost: CharacterBase = held_trooper if is_instance_valid(held_trooper) else null
		held_trooper = null
		is_hold_pulling = false
		hold_timer = 0.0
		hold_ended.emit(lost)
		return
	var hpt := _hold_point()
	held_trooper.set_force_target_position(hpt)
	if not NetworkManager.is_authority() and jedi.is_locally_simulated():
		held_trooper.request_network_force_target(hpt, delta)
	if is_hold_pulling:
		_pull_timer -= delta
		var flat_d := Vector2(held_trooper.global_position.x - jedi.global_position.x, held_trooper.global_position.z - jedi.global_position.z).length()
		if flat_d <= HOLD_RANGE:
			_start_hold_window()
		elif _pull_timer <= 0.0:
			release_hold(Vector3.ZERO)
	else:
		hold_timer -= delta
		if hold_timer <= 0.0:
			release_hold(Vector3.ZERO)


func release_hold(throw_vel: Vector3 = Vector3.ZERO) -> CharacterBase:
	var t := held_trooper
	held_trooper = null
	is_hold_pulling = false
	hold_timer = 0.0
	if t != null and is_instance_valid(t) and t.is_force_held:
		t.exit_force_hold(throw_vel)
		if not NetworkManager.is_authority() and jedi.is_locally_simulated():
			t.request_network_force_release(throw_vel, true)
	hold_ended.emit(t)
	return t


## R2 during Close Force Hold: hurl the trooper across the hall.
func hold_throw(aim_dir: Vector3 = Vector3.ZERO) -> CharacterBase:
	if held_trooper == null:
		return null
	var aim := _resolve_aim(aim_dir)
	var lift := Vector3.UP * 2.0 if aim.y > -0.35 else Vector3.ZERO
	var vel := aim * HOLD_THROW_SPEED + lift
	AudioManager.play_3d("force_push_release", held_trooper.global_position, -2.0)
	RobeClothModifier.broadcast_force_gust(jedi.get_tree(), jedi.get_chest_position(), aim, 12.0, 12.0)
	return release_hold(vel)


func is_holding() -> bool:
	return held_trooper != null and is_instance_valid(held_trooper)


## True once the pulled trooper floats inside the 3.2 m hold range (stab / throw window open).
func can_stab() -> bool:
	return is_holding() and not is_hold_pulling


func get_held_trooper() -> CharacterBase:
	return held_trooper if is_holding() else null


# ==============================================================================
# MISC
# ==============================================================================

func cancel_all() -> void:
	if grabbed_target != null:
		grab_release(Vector3.ZERO)
	if held_trooper != null:
		release_hold(Vector3.ZERO)
	cancel_push()


func get_hud_state() -> Dictionary:
	return {
		"force_energy": force_energy,
		"max_force_energy": MAX_ENERGY,
		"push_charge": get_push_charge_progress(),
		"force_grabbing": is_grabbing(),
		"force_holding": is_holding(),
		"force_hold_time_left": hold_timer if can_stab() else 0.0,
		"force_low": force_energy < MAX_ENERGY * 0.20,
		"force_refill_flash": get_refill_flash_ratio(),
	}
