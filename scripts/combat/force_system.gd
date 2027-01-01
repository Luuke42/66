class_name ForceSystem
extends Node
## Jedi Force powers (child of JediController, node name "ForceSystem").
##
## - Energy 0..100, regenerates 18/s (0.75 s delay after spending, paused while grabbing/charging/holding).
## - Guard / Posture decoupling: delegates block cost to CharacterBase posture when available so
##   defending no longer drains offensive Force energy; falls back cleanly to Force energy otherwise.
## - Kills refill energy immediately (+25 saber, +20 deflect, +15 Force) and clear regen delay.
## - Synapse-grade Live Magnetic Targeting: parallax-free angular-dominant scoring with priority
##   multipliers, 0.16 s sticky hysteresis, dual-cone VR gaze+hand targeting, and diegetic Fresnel highlight.
## - Telekinetic Crush / Force Choke Squeeze: progressive 0..1 squeeze priming/airbursting explosive
##   power cells, imploding destructible crates into shrapnel, and crushing grabbed/held Troopers.
## - Unified Ballistic Whip-Throw Magnetism: 16 deg cone target/cluster/explosive/wall lock with
##   gravity-arc compensation and mid-flight curve assist on PhysicsProps.
## - Curved Elastic Force Tether Ribbon (ForceTetherArc) bridging hand palm to grabbed/held target.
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
signal hover_target_changed(prev: Node3D, current: Node3D)
signal crush_state_changed(target: Node3D, progress: float, active: bool)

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
const GRAB_THROW_SPEED := 21.5
const GRAB_STEER_SPEED := 5.0
const GRAB_HEIGHT_SPEED := 3.2
const GRAB_DEPTH_MIN := 2.2
const GRAB_DEPTH_MAX := 12.0
const GRAB_LATERAL_MAX := 6.0
const GRAB_HEIGHT_MIN := 1.05
const GRAB_HEIGHT_MAX := 6.0
const GRAB_INITIAL_LIFT := 1.0
const GRAB_BREAK_DISTANCE := 22.0

const CRUSH_DRAIN_PER_SEC := 16.0
const CRUSH_PROP_DURATION := 0.68
const CRUSH_TROOPER_DURATION := 1.15
const CRUSH_DECAY_PER_SEC := 1.8

const HOVER_STICKY_TIME := 0.16
const HOVER_DOT_FORGIVENESS := 0.07
const GRENADE_REFLEX_RANGE := 9.0
const GRENADE_REFLEX_MIN_DOT := 0.20
const GRENADE_SPHERE_AUTO_CATCH := 4.5

const THROW_MAGNET_CONE_DEG := 16.0
const THROW_MAGNET_MIN_RANGE := 3.0
const THROW_MAGNET_MAX_RANGE := 28.0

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
const PUSH_BASE_SPEED := 11.5
const PUSH_CHARGE_SPEED := 18.0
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
const HOLD_THROW_SPEED := 20.0

const LOS_MASK := 1
## Zero infrasound pitch-downs on any Force audio layer.
const FORCE_MIN_PITCH := 0.85
const FORCE_TETHER_ARC_SCRIPT := preload("res://scripts/vfx/force_tether_arc.gd")

var jedi: CharacterBase
var force_energy: float = MAX_ENERGY
var max_force_energy: float = MAX_ENERGY
var grabbed_target: Node3D = null
var held_trooper: CharacterBase = null
var hold_timer: float = 0.0
var is_hold_pulling: bool = false
var is_push_charging: bool = false
var push_charge_time: float = 0.0

var hover_target: Node3D = null
var _hover_sticky_t: float = 0.0
var _hover_poll_accum: float = 0.0

var is_crushing: bool = false
var crush_progress: float = 0.0
var _crush_audio_pl: AudioStreamPlayer3D = null
var _crush_creak_stage: int = 0
var _crush_haptic_cd: float = 0.0
var _crush_updated_this_tick: bool = false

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
var _push_charge_loop_pl: AudioStreamPlayer3D = null
var _push_charge_loop_dedicated: bool = false
var _push_threshold_pulsed: bool = false
var _push_full_pulsed: bool = false
var _push_preview_accum: float = 0.0
var _push_preview_targets: Array = []
var _tether_arc: Node3D = null
var _pull_timer: float = 0.0
var _last_magnet_frame: int = -1
var _last_magnet_target_id: int = 0
var _prop_net_target_cd: float = 0.0
var _prop_net_crush_cd: float = 0.0


func _valid_node3d(n: Variant) -> Node3D:
	if n != null and is_instance_valid(n) and n is Node3D:
		return n as Node3D
	return null


func _valid_char(n: Variant) -> CharacterBase:
	if n != null and is_instance_valid(n) and n is CharacterBase:
		return n as CharacterBase
	return null


func _is_mp_online() -> bool:
	if NetworkManager == null:
		return false
	if NetworkManager.has_method("is_multiplayer"):
		return NetworkManager.call("is_multiplayer") == true
	return NetworkManager.is_online == true


func _broadcast_prop_tk(prop: PhysicsProp, op: String, pos: Vector3 = Vector3.ZERO, vel: Vector3 = Vector3.ZERO, crush_val: float = 0.0) -> void:
	if prop == null or not is_instance_valid(prop) or not prop.is_inside_tree():
		return
	if not _is_mp_online() or not NetworkManager.has_method("broadcast_prop_telekinesis_state"):
		return
	var valid_jedi: CharacterBase = _valid_char(jedi)
	if valid_jedi == null:
		return
	if not NetworkManager.is_authority() and not valid_jedi.is_locally_simulated():
		return
	var eff_pos: Vector3 = pos if pos != Vector3.ZERO else prop.global_position
	NetworkManager.broadcast_prop_telekinesis_state(prop, op, valid_jedi, eff_pos, vel, prop.global_rotation, crush_val)


func _ready() -> void:
	var par: Node = get_parent()
	jedi = par as CharacterBase if (is_instance_valid(par) and par is CharacterBase) else null


func _exit_tree() -> void:
	_clear_hover_target()
	_clear_push_preview_highlights()
	_stop_push_charge_vfx()
	_stop_push_charge_loop_audio()
	_stop_grab_loop_audio()
	_stop_crush_audio()
	_destroy_tether_arc()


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
	if not _crush_updated_this_tick and (is_crushing or crush_progress > 0.0):
		if is_grabbing() or is_holding():
			grab_crush_update(false, delta)
		else:
			_reset_crush_state(null)
	_crush_updated_this_tick = false
	_update_flatscreen_hover_poll(delta)
	_update_tether_arc(delta)


# ==============================================================================
# ENERGY & POSTURE / GUARD DECOUPLING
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
	var posture_decoupled := jedi != null and is_instance_valid(jedi) and jedi.has_method("apply_posture_damage")
	if (jedi.is_defending and not posture_decoupled) or grabbed_target != null or held_trooper != null or is_push_charging:
		return
	if force_energy < MAX_ENERGY:
		force_energy = minf(MAX_ENERGY, force_energy + REGEN_PER_SEC * _get_last_stand_regen_mult() * delta)
		energy_changed.emit(force_energy, MAX_ENERGY)


func _spend(amount: float) -> void:
	force_energy = maxf(0.0, force_energy - amount)
	_regen_block = REGEN_DELAY * _get_last_stand_delay_mult()
	energy_changed.emit(force_energy, MAX_ENERGY)


## Consumes guard posture on CharacterBase when available (keeping offensive Force energy intact!),
## falling back cleanly to Force energy guard consumption when posture is not yet wired.
## Returns true if the guard held, false if guard broke.
func consume_posture_or_guard(cost: float, attacker: Node = null, hit_pos: Vector3 = Vector3.ZERO) -> bool:
	var safe_attacker: Node = attacker if is_instance_valid(attacker) else null
	if jedi != null and is_instance_valid(jedi) and jedi.has_method("apply_posture_damage"):
		var res: Variant = jedi.call("apply_posture_damage", cost, safe_attacker, hit_pos)
		var broke := false
		if "is_guard_broken" in jedi:
			broke = jedi.get("is_guard_broken") == true
		elif "posture" in jedi:
			broke = float(jedi.get("posture")) <= 0.0
		elif res is bool:
			broke = not bool(res)
		if broke:
			guard_broken.emit()
			return false
		return true
	if force_energy < cost:
		force_energy = 0.0
		_regen_block = REGEN_DELAY * _get_last_stand_delay_mult()
		energy_changed.emit(force_energy, MAX_ENERGY)
		guard_broken.emit()
		return false
	_spend(cost)
	return true


## Returns normalized 0..1 guard posture ratio (falls back to Force energy ratio if posture absent).
func get_posture_ratio() -> float:
	if jedi != null and is_instance_valid(jedi) and ("posture" in jedi) and ("max_posture" in jedi):
		var mp := float(jedi.get("max_posture"))
		if mp > 0.001:
			return clampf(float(jedi.get("posture")) / mp, 0.0, 1.0)
	return clampf(force_energy / maxf(max_force_energy, 1.0), 0.0, 1.0)


## Backward-compatible guard cost forwarding wrapper.
func consume_block_energy(cost: float = BLOCK_BOLT_COST, attacker: Node = null, hit_pos: Vector3 = Vector3.ZERO) -> bool:
	return consume_posture_or_guard(cost, attacker, hit_pos)


func consume_block_bolt() -> bool:
	return consume_posture_or_guard(BLOCK_BOLT_COST)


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
# SYNAPSE MAGNETIC TARGETING & LIVE HOVER HIGHLIGHT
# ==============================================================================

## Parallax-free angular-dominant Telekinesis target acquisition with tactical priority
## multipliers and 0.16 s sticky hysteresis.
func get_best_telekinesis_target(
	aim_dir: Vector3 = Vector3.ZERO,
	max_range: float = GRAB_RANGE,
	min_dot: float = GRAB_MIN_DOT,
	custom_origin: Vector3 = Vector3.INF,
	include_troopers: bool = true,
	include_props: bool = true
) -> Node3D:
	if jedi == null or not is_instance_valid(jedi) or not jedi.is_inside_tree():
		return null
	var aim := _resolve_aim(aim_dir)
	var origin := _resolve_targeting_origin(aim, custom_origin)
	var chest := jedi.get_chest_position()
	var best: Node3D = null
	var best_score := INF
	var cur_hover: Node3D = _valid_node3d(hover_target)
	for raw_n: Variant in _candidates(include_troopers, include_props):
		if not is_instance_valid(raw_n) or not (raw_n is Node3D):
			continue
		var node := raw_n as Node3D
		var p := _target_point(node)
		var to := p - origin
		var d := to.length()
		var is_det := node is ThermalDetonator
		var chest_d := p.distance_to(chest)
		var reflex_sphere := is_det and chest_d <= GRENADE_SPHERE_AUTO_CATCH
		if not reflex_sphere and (d > max_range or d < 0.05):
			continue
		var dir_to := to / maxf(d, 0.001)
		var dot := dir_to.dot(aim)
		var req_dot := min_dot
		if is_det:
			if reflex_sphere:
				req_dot = -0.25
			elif d <= GRENADE_REFLEX_RANGE:
				req_dot = minf(req_dot, GRENADE_REFLEX_MIN_DOT)
		var is_sticky := (cur_hover != null and node == cur_hover and _hover_sticky_t > 0.0)
		if is_sticky:
			req_dot -= HOVER_DOT_FORGIVENESS
		if dot <= req_dot:
			continue
		if not _has_line_of_sight(origin, p, node):
			continue
		var eff_d := minf(d, chest_d) if reflex_sphere else d
		var score := (1.0 - clampf(dot, -1.0, 1.0)) * 28.0 + eff_d * 0.42
		score *= _target_priority_multiplier(node)
		if is_sticky:
			score *= 0.86
		if score < best_score:
			best_score = score
			best = node
	return best


## Dual-cone dynamic VR gaze + off-hand magnetism scoring.
func find_vr_target(
	eye_origin: Vector3,
	gaze_dir: Vector3,
	hand_origin: Vector3,
	hand_dir: Vector3,
	hand_weight: float = 0.40,
	max_range: float = GRAB_RANGE
) -> Node3D:
	if jedi == null or not is_instance_valid(jedi) or not jedi.is_inside_tree():
		return null
	var g_dir := gaze_dir.normalized() if gaze_dir.length_squared() > 0.0001 else jedi.get_aim_direction()
	var h_dir := hand_dir.normalized() if hand_dir.length_squared() > 0.0001 else g_dir
	var hw := clampf(hand_weight, 0.0, 1.0)
	var gw := 1.0 - hw
	var best: Node3D = null
	var best_score := INF
	var cur_hover: Node3D = _valid_node3d(hover_target)
	for raw_n: Variant in _candidates(true, true):
		if not is_instance_valid(raw_n) or not (raw_n is Node3D):
			continue
		var node := raw_n as Node3D
		var p := _target_point(node)
		var to_eye := p - eye_origin
		var d_eye := to_eye.length()
		var to_hand := p - hand_origin
		var d_hand := to_hand.length()
		var is_det := node is ThermalDetonator
		var reflex_sphere := is_det and minf(d_eye, d_hand) <= GRENADE_SPHERE_AUTO_CATCH
		if not reflex_sphere and (d_eye > max_range or d_eye < 0.08):
			continue
		var dot_g := (to_eye / maxf(d_eye, 0.001)).dot(g_dir)
		var dot_h := (to_hand / maxf(d_hand, 0.001)).dot(h_dir)
		var blended_dot := dot_g * gw + dot_h * hw
		var eff_dot := lerpf(blended_dot, maxf(dot_g, dot_h), 0.25)
		var req_dot := 0.50
		if is_det:
			if reflex_sphere:
				req_dot = -0.25
			elif d_eye <= GRENADE_REFLEX_RANGE:
				req_dot = GRENADE_REFLEX_MIN_DOT
		var is_sticky := (cur_hover != null and node == cur_hover and _hover_sticky_t > 0.0)
		if is_sticky:
			req_dot -= HOVER_DOT_FORGIVENESS
		if eff_dot <= req_dot:
			continue
		if not _has_line_of_sight(eye_origin, p, node) and not _has_line_of_sight(hand_origin, p, node):
			continue
		var score := (1.0 - clampf(eff_dot, -1.0, 1.0)) * 28.0 + d_eye * 0.40
		score *= _target_priority_multiplier(node)
		if is_sticky:
			score *= 0.86
		if score < best_score:
			best_score = score
			best = node
	return best


## Updates live pre-grab hover lock, drives diegetic Fresnel highlight & soft sub-bass lock tick.
func update_hover_target(aim_dir: Vector3, custom_origin: Vector3 = Vector3.INF, dt: float = 0.016) -> Node3D:
	var valid_jedi: CharacterBase = _valid_char(jedi)
	if valid_jedi == null or valid_jedi.is_dead or is_grabbing() or is_holding() or is_push_charging:
		_clear_hover_target()
		return null
	if hover_target != null and not is_instance_valid(hover_target):
		hover_target = null
		_hover_sticky_t = 0.0
		hover_target_changed.emit(null, null)
	_hover_sticky_t = maxf(0.0, _hover_sticky_t - dt)
	var cand: Node3D = get_best_telekinesis_target(aim_dir, GRAB_RANGE, GRAB_MIN_DOT, custom_origin)
	var cur_hover: Node3D = _valid_node3d(hover_target)
	if cand == null and cur_hover != null and _hover_sticky_t > 0.0:
		if _is_hover_target_still_valid(cur_hover, aim_dir, custom_origin):
			cand = cur_hover
	if cand != cur_hover:
		if cur_hover != null:
			_set_target_highlight(cur_hover, "none", 0.0)
		hover_target = cand
		_hover_sticky_t = HOVER_STICKY_TIME if cand != null else 0.0
		if cand != null and is_instance_valid(cand):
			_set_target_highlight(cand, _resolve_hover_highlight_state(cand), 0.0)
			_play_force_sfx("force_tk_lock", "force_pull", _target_point(cand), -16.0, 0.04, 0.90)
		hover_target_changed.emit(cur_hover, cand)
	elif cur_hover != null:
		_hover_sticky_t = HOVER_STICKY_TIME
		_set_target_highlight(cur_hover, _resolve_hover_highlight_state(cur_hover), 0.0)
	return _valid_node3d(hover_target)


func _update_flatscreen_hover_poll(delta: float) -> void:
	var valid_jedi: CharacterBase = _valid_char(jedi)
	if valid_jedi == null:
		return
	if not valid_jedi.is_player_controlled or not valid_jedi.is_locally_simulated():
		return
	var vr_rig_v: Variant = valid_jedi.get("vr_rig") if ("vr_rig" in valid_jedi) else null
	if XRManager.is_vr_active() or (vr_rig_v != null and is_instance_valid(vr_rig_v)):
		_hover_poll_accum = 0.0
		return
	if ("jedi_ai_override" in valid_jedi) and valid_jedi.get("jedi_ai_override") == true:
		if hover_target != null:
			_clear_hover_target()
		_hover_poll_accum = 0.0
		return
	if is_grabbing() or is_holding() or is_push_charging:
		if hover_target != null:
			_clear_hover_target()
		_hover_poll_accum = 0.0
		return
	if ("state" in valid_jedi) and int(valid_jedi.get("state")) != 0:
		if hover_target != null:
			_clear_hover_target()
		_hover_poll_accum = 0.0
		return
	# JediController runs its own camera-ray _tick_local_tk_hover() every 50 ms; avoid double-polling so sticky hysteresis stays full 0.16 s.
	if valid_jedi.has_method("_tick_local_tk_hover"):
		_hover_poll_accum = 0.0
		return
	_hover_poll_accum += delta
	if _hover_poll_accum >= 0.05:
		var step_dt := _hover_poll_accum
		_hover_poll_accum = 0.0
		update_hover_target(Vector3.ZERO, Vector3.INF, step_dt)


func _clear_hover_target() -> void:
	if hover_target == null:
		_hover_sticky_t = 0.0
		return
	var prev: Node3D = _valid_node3d(hover_target)
	hover_target = null
	_hover_sticky_t = 0.0
	if prev != null:
		_set_target_highlight(prev, "none", 0.0)
	hover_target_changed.emit(prev, null)


func _is_hover_target_still_valid(target: Node3D, aim_dir: Vector3, custom_origin: Vector3) -> bool:
	if jedi == null or not is_instance_valid(jedi) or target == null or not is_instance_valid(target) or not target.is_inside_tree():
		return false
	if target is CharacterBase:
		var c := target as CharacterBase
		if c.is_dead or c.is_force_grabbed or c.is_force_held:
			return false
	elif target is PhysicsProp:
		var p := target as PhysicsProp
		if p.is_shattered or p.is_exploded or p.is_force_grabbed:
			return false
	elif target is ThermalDetonator:
		var det := target as ThermalDetonator
		if det.is_force_grabbed or det.team == jedi.team:
			return false
	var aim := _resolve_aim(aim_dir)
	var origin := _resolve_targeting_origin(aim, custom_origin)
	var tp := _target_point(target)
	var to := tp - origin
	var d := to.length()
	if d > GRAB_RANGE * 1.08 or d < 0.05:
		return false
	var dot := (to / d).dot(aim)
	return dot > (GRAB_MIN_DOT - HOVER_DOT_FORGIVENESS) and _has_line_of_sight(origin, tp, target)


func _resolve_targeting_origin(aim: Vector3, custom_origin: Vector3) -> Vector3:
	if custom_origin.is_finite():
		return custom_origin
	var chest := jedi.get_chest_position()
	if jedi.is_player_controlled and not XRManager.is_vr_active():
		var rig := jedi.camera_rig
		if rig != null and is_instance_valid(rig) and rig.has_method("get_camera_position"):
			var cam_pos_v: Variant = rig.call("get_camera_position")
			if cam_pos_v is Vector3:
				var cam_pos := cam_pos_v as Vector3
				var proj := maxf(0.0, (chest - cam_pos).dot(aim))
				return cam_pos + aim * proj
	return chest


func _target_priority_multiplier(node: Node3D) -> float:
	if not is_instance_valid(node):
		return 1.0
	if node is ThermalDetonator:
		return 0.45
	if node is PhysicsProp:
		var p := node as PhysicsProp
		if p.is_explosive:
			return 0.62
		if p.is_debris_chunk:
			return 2.40
		if p.is_thrown() and (not is_instance_valid(p.thrower) or p.thrower != jedi):
			return 0.55
		if _is_cover_prop_occupied(p):
			return 0.78
		return 1.12
	return 1.0


func _is_cover_prop_occupied(prop: PhysicsProp) -> bool:
	if prop == null or not is_instance_valid(prop) or not prop.is_in_group("cover_surface") or jedi == null or not is_instance_valid(jedi) or not jedi.is_inside_tree():
		return false
	var prop_pos := prop.global_position
	for raw_n: Variant in jedi.get_tree().get_nodes_in_group("trooper"):
		if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
			continue
		var t := raw_n as CharacterBase
		if t.is_dead or t.team == jedi.team:
			continue
		var cs_v: Variant = t.get("cover_system")
		var cs: Object = (cs_v as Object) if is_instance_valid(cs_v) else null
		if cs != null and cs.get("in_cover") == true:
			var cov_col: Variant = cs.get("cover_collider")
			if (is_instance_valid(cov_col) and cov_col == prop) or t.global_position.distance_squared_to(prop_pos) <= 4.41:
				return true
	return false


func _resolve_hover_highlight_state(target: Node3D) -> String:
	if not is_instance_valid(target):
		return "none"
	if target is ThermalDetonator:
		return "explosive"
	if force_energy < GRAB_COST:
		return "low_energy"
	if target is PhysicsProp and (target as PhysicsProp).is_explosive:
		return "explosive"
	return "hover"


func _set_target_highlight(target: Node3D, state: String, crush_ratio: float = 0.0) -> void:
	if target == null or not is_instance_valid(target):
		return
	if VfxManager != null and VfxManager.has_method("set_tk_highlight"):
		VfxManager.call("set_tk_highlight", target, state, crush_ratio)


## Backward-compatible targeting entry point delegating to get_best_telekinesis_target().
func find_target(aim_dir: Vector3, max_range: float = GRAB_RANGE, min_dot: float = GRAB_MIN_DOT, include_troopers: bool = true, include_props: bool = true, custom_origin: Vector3 = Vector3.INF) -> Node3D:
	return get_best_telekinesis_target(aim_dir, max_range, min_dot, custom_origin, include_troopers, include_props)


func _candidates(include_troopers: bool, include_props: bool) -> Array:
	var out: Array = []
	if jedi == null or not is_instance_valid(jedi) or not jedi.is_inside_tree():
		return out
	var tree := jedi.get_tree()
	if include_troopers:
		for raw_n: Variant in tree.get_nodes_in_group("trooper"):
			if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
				continue
			var c := raw_n as CharacterBase
			if c == jedi or c.is_dead or c.team == jedi.team:
				continue
			if (c.is_force_grabbed or c.is_force_held) and (not is_instance_valid(c.force_holder) or c.force_holder != jedi):
				continue
			out.append(c)
	if include_props:
		for raw_n: Variant in tree.get_nodes_in_group("physics_prop"):
			if not is_instance_valid(raw_n) or not (raw_n is PhysicsProp):
				continue
			var p := raw_n as PhysicsProp
			if not p.is_force_throwable or p.is_force_grabbed or p.is_shattered or p.is_exploded:
				continue
			out.append(p)
		# Airborne enemy Thermal Detonators can be Force-Grabbed / Caught in mid-air!
		for raw_dn: Variant in tree.get_nodes_in_group("thermal_detonators"):
			if not is_instance_valid(raw_dn) or not (raw_dn is ThermalDetonator):
				continue
			var det := raw_dn as ThermalDetonator
			if det.is_force_grabbed or det.team == jedi.team:
				continue
			out.append(det)
	return out


func _target_point(node: Node3D) -> Vector3:
	if not is_instance_valid(node):
		return Vector3.ZERO
	var c: CharacterBase = node as CharacterBase if node is CharacterBase else null
	if c != null:
		return c.get_chest_position()
	return node.global_position


func has_line_of_sight_to(from_pos: Vector3, target: Node3D) -> bool:
	if target == null or not is_instance_valid(target) or jedi == null or not is_instance_valid(jedi) or not jedi.is_inside_tree():
		return false
	return _has_line_of_sight(from_pos, _target_point(target), target)


func _has_line_of_sight(from: Vector3, to: Vector3, target: Node3D) -> bool:
	if not is_instance_valid(jedi) or not is_instance_valid(target):
		return false
	var world := jedi.get_world_3d()
	if world == null or world.direct_space_state == null:
		return true
	var exclude: Array[RID] = [jedi.get_rid()]
	var q := PhysicsRayQueryParameters3D.create(from, to, LOS_MASK, exclude)
	var hit := world.direct_space_state.intersect_ray(q)
	if hit.is_empty():
		return true
	var hit_col: Variant = hit.get("collider", null)
	if is_instance_valid(hit_col) and hit_col == target:
		return true
	# 2-point LOS fallback for Troopers partially sheltered behind low cover (probe head at +1.55 m).
	var c: CharacterBase = target as CharacterBase if target is CharacterBase else null
	if c != null:
		var head_pt := c.global_position + Vector3.UP * 1.55
		if head_pt.distance_squared_to(to) > 0.04:
			var qh := PhysicsRayQueryParameters3D.create(from, head_pt, LOS_MASK, exclude)
			var h_hit := world.direct_space_state.intersect_ray(qh)
			if h_hit.is_empty():
				return true
			var h_col: Variant = h_hit.get("collider", null)
			if is_instance_valid(h_col) and h_col == target:
				return true
	return false


func _resolve_aim(aim_dir: Vector3) -> Vector3:
	if aim_dir.length_squared() > 0.0001:
		return aim_dir.normalized()
	return jedi.get_aim_direction()


func _flat(v: Vector3) -> Vector3:
	var f := Vector3(v.x, 0.0, v.z)
	return f.normalized() if f.length_squared() > 0.0001 else Vector3.FORWARD


func _play_force_sfx(primary_key: String, fallback_key: String, world_pos: Vector3, volume_db: float = -2.0, pitch_var: float = 0.05, pitch_scale: float = 1.0) -> void:
	if AudioManager == null:
		return
	var key := primary_key
	if AudioManager.has_method("get_stream") and AudioManager.call("get_stream", primary_key) == null:
		key = fallback_key
	_play_force_layer(key, world_pos, volume_db, pitch_var, pitch_scale)


## Zero infrasound: every Force-related pitch scale is clamped to >= 0.85.
func _force_pitch(p: float) -> float:
	return maxf(p, FORCE_MIN_PITCH)


func _is_local_force_user() -> bool:
	var j: CharacterBase = _valid_char(jedi)
	return j != null and j.is_player_controlled and j.is_locally_simulated()


## Force power one-shot: local player = 3D world presence + 2D mono sub layer on SFX_Force_Sub
## (drives the sidechain ducking); everyone else = plain 3D impact.
func _play_force_layer(key: String, world_pos: Vector3, volume_db: float, pitch_var: float, pitch_scale: float) -> void:
	if AudioManager == null:
		return
	var p := _force_pitch(pitch_scale)
	if AudioManager.has_method("play_force_layered"):
		AudioManager.play_force_layered(key, world_pos, volume_db, pitch_var, p, _is_local_force_user())
	else:
		AudioManager.play_3d(key, world_pos, volume_db, pitch_var, p)


# ==============================================================================
# VR HAND HELPERS (HONORS LEFT- & RIGHT-HANDED DOMINANT HAND)
# ==============================================================================

func _get_vr_off_hand_name() -> String:
	if jedi != null and is_instance_valid(jedi):
		var vr_rig_v: Variant = jedi.get("vr_rig")
		if is_instance_valid(vr_rig_v) and vr_rig_v is Node and (vr_rig_v as Node).has_method("get_off_hand_name"):
			return str((vr_rig_v as Node).call("get_off_hand_name"))
	if GameConfig != null and str(GameConfig.get("vr_dominant_hand")) == "left":
		return "right"
	return "left"


func _get_vr_tk_handler() -> Node:
	var valid_jedi: CharacterBase = _valid_char(jedi)
	if valid_jedi == null:
		return null
	var vr_rig_v: Variant = valid_jedi.get("vr_rig") if ("vr_rig" in valid_jedi) else null
	if not is_instance_valid(vr_rig_v) or not (vr_rig_v is Node):
		return null
	var tk_v: Variant = (vr_rig_v as Node).get("tk_handler")
	if is_instance_valid(tk_v) and tk_v is Node:
		return tk_v as Node
	return null


func _vr_handler_owns_crush_haptics() -> bool:
	return _get_vr_tk_handler() != null


func _is_target_highlighted_by_vr_tk(node: Node3D) -> bool:
	if node == null or not is_instance_valid(node):
		return false
	var tk_h: Node = _get_vr_tk_handler()
	if tk_h == null:
		return false
	var hl_v: Variant = tk_h.get("highlighted_target")
	if is_instance_valid(hl_v) and hl_v is Node3D and (hl_v as Node3D) == node:
		return true
	var vfx_hl_v: Variant = tk_h.get("_vfx_hl_target")
	if is_instance_valid(vfx_hl_v) and vfx_hl_v is Node3D and (vfx_hl_v as Node3D) == node:
		return true
	return false


func _get_vr_off_controller() -> Node3D:
	if jedi == null or not is_instance_valid(jedi) or not XRManager.is_vr_active():
		return null
	var vr_rig_v: Variant = jedi.get("vr_rig")
	if not is_instance_valid(vr_rig_v) or not (vr_rig_v is Node3D):
		return null
	var rig := vr_rig_v as Node3D
	if rig.has_method("get_off_controller"):
		var off_c_v: Variant = rig.call("get_off_controller")
		if is_instance_valid(off_c_v) and off_c_v is Node3D:
			return off_c_v as Node3D
	var off_side := _get_vr_off_hand_name()
	var prop_name := "right_ctrl" if off_side == "right" else "left_ctrl"
	var ctrl_v: Variant = rig.get(prop_name)
	if is_instance_valid(ctrl_v) and ctrl_v is Node3D:
		return ctrl_v as Node3D
	return null


# ==============================================================================
# L1 / OFF-HAND FORCE GRAB & TELEKINETIC CRUSH
# ==============================================================================

func grab_begin(aim_dir: Vector3 = Vector3.ZERO) -> Node3D:
	if jedi == null or not is_instance_valid(jedi) or jedi.is_dead or grabbed_target != null or held_trooper != null:
		return null
	# 100% WYSIWYG Force Grip: prefer the currently outlined hover_target when valid so you ALWAYS lift what is outlined!
	var target: Node3D = null
	var cur_hover: Node3D = _valid_node3d(hover_target)
	if cur_hover != null and _is_hover_target_still_valid(cur_hover, aim_dir, Vector3.INF):
		target = cur_hover
	if target == null:
		target = get_best_telekinesis_target(aim_dir, GRAB_RANGE, GRAB_MIN_DOT)
	if target == null or not is_instance_valid(target):
		return null
	if not (target is ThermalDetonator) and force_energy < GRAB_COST:
		return null
	return grab_begin_target(target, aim_dir)


## Begins a Force Grab on an already-selected target (used by Synapse VR targeting & grab_begin).
func grab_begin_target(target: Node3D, aim_dir: Vector3 = Vector3.ZERO) -> Node3D:
	if jedi == null or not is_instance_valid(jedi) or jedi.is_dead or grabbed_target != null or held_trooper != null:
		return null
	if target == null or not is_instance_valid(target):
		return null
	var is_reflex_det := target is ThermalDetonator
	if not is_reflex_det and force_energy < GRAB_COST:
		return null
	if not is_reflex_det:
		_spend(GRAB_COST)
	_clear_hover_target()
	grabbed_target = target
	_vr_world_target_active = false
	_reset_crush_state(null)
	target.call("enter_force_grab", jedi)
	if not is_instance_valid(target):
		grabbed_target = null
		return null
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
	if target is PhysicsProp or target is ThermalDetonator:
		_attach_prop_aura(target, 0.38 if is_reflex_det else 0.68)
	if target is PhysicsProp:
		_prop_net_target_cd = 0.0
		_prop_net_crush_cd = 0.0
		_broadcast_prop_tk(target as PhysicsProp, "grab", target.global_position)
	_set_target_highlight(target, "locked", 0.0)
	var chest := jedi.get_chest_position()
	_start_grab_loop_audio(target)
	VfxManager.spawn_force_ring(chest, _target_point(target) - chest, 1.6)
	grab_started.emit(target)
	return target


func _attach_prop_aura(target: Node3D, radius_scale: float) -> void:
	if _prop_aura != null and is_instance_valid(_prop_aura):
		_prop_aura.scatter_and_free(Vector3.ZERO)
	_prop_aura = VfxManager.create_force_grip_aura()
	if _prop_aura != null:
		if _prop_aura.has_method("set_target_radius_scale"):
			_prop_aura.call("set_target_radius_scale", radius_scale)
		target.add_child(_prop_aura)


func _start_grab_loop_audio(target: Node3D) -> void:
	_stop_grab_loop_audio()
	if target == null or not is_instance_valid(target):
		return
	if AudioManager.has_method("create_looping_player_3d"):
		var pl_v: Variant = AudioManager.call("create_looping_player_3d", "force_grab_loop", target, -4.0, 5.0, 32.0)
		_grab_loop_player = pl_v as AudioStreamPlayer3D if (is_instance_valid(pl_v) and pl_v is AudioStreamPlayer3D) else null
		if _grab_loop_player != null:
			if AudioManager.has_method("register_spatial_loop"):
				AudioManager.register_spatial_loop(_grab_loop_player, true)
			_grab_loop_player.play()


func _stop_grab_loop_audio() -> void:
	if _grab_loop_player != null and is_instance_valid(_grab_loop_player):
		_grab_loop_player.stop()
		if AudioManager != null and AudioManager.has_method("unregister_spatial_loop"):
			AudioManager.unregister_spatial_loop(_grab_loop_player)
		_grab_loop_player.queue_free()
	_grab_loop_player = null


func _start_crush_audio(target: Node3D) -> void:
	if _crush_audio_pl != null and is_instance_valid(_crush_audio_pl):
		if not _crush_audio_pl.playing:
			_crush_audio_pl.play()
		return
	if target == null or not is_instance_valid(target):
		return
	if AudioManager.has_method("create_looping_player_3d"):
		var pl_v: Variant = AudioManager.call("create_looping_player_3d", "force_crush_build_loop", target, -9.0, 5.0, 30.0)
		var pl: AudioStreamPlayer3D = pl_v as AudioStreamPlayer3D if (is_instance_valid(pl_v) and pl_v is AudioStreamPlayer3D) else null
		if pl != null:
			_crush_audio_pl = pl
			if AudioManager.has_method("register_spatial_loop"):
				AudioManager.register_spatial_loop(_crush_audio_pl, true)
			_crush_audio_pl.pitch_scale = 1.0
			_crush_audio_pl.volume_db = -18.0
			_crush_audio_pl.play()


## Force Crush escalation: crossfade the grab tension loop OUT while the crush build loop swells IN
## (volume/intensity layers only, pitch stays within 0.92..1.0 - never the old 0.58 pitch-down).
func _apply_crush_audio_crossfade(progress: float) -> void:
	var p := clampf(progress, 0.0, 1.0)
	var xin := sin(p * PI * 0.5)
	var xout := cos(p * PI * 0.5)
	var has_occ := AudioManager != null and AudioManager.has_method("get_spatial_loop_occlusion_db")
	if _grab_loop_player != null and is_instance_valid(_grab_loop_player):
		var g_occ := AudioManager.get_spatial_loop_occlusion_db(_grab_loop_player) if has_occ else 0.0
		_grab_loop_player.pitch_scale = _force_pitch(lerpf(1.0, 0.94, p))
		_grab_loop_player.volume_db = -4.0 + linear_to_db(maxf(0.18, xout)) + g_occ
	if _crush_audio_pl != null and is_instance_valid(_crush_audio_pl):
		var c_occ := AudioManager.get_spatial_loop_occlusion_db(_crush_audio_pl) if has_occ else 0.0
		_crush_audio_pl.pitch_scale = _force_pitch(lerpf(1.0, 0.92, p))
		_crush_audio_pl.volume_db = -1.5 + linear_to_db(maxf(0.08, xin)) + c_occ


func _stop_crush_audio() -> void:
	if _crush_audio_pl != null and is_instance_valid(_crush_audio_pl):
		_crush_audio_pl.stop()
		if AudioManager != null and AudioManager.has_method("unregister_spatial_loop"):
			AudioManager.unregister_spatial_loop(_crush_audio_pl)
		_crush_audio_pl.queue_free()
	_crush_audio_pl = null


func _reset_crush_state(prev_target: Node3D) -> void:
	var was_active := is_crushing or crush_progress > 0.001
	is_crushing = false
	crush_progress = 0.0
	_crush_creak_stage = 0
	_crush_haptic_cd = 0.0
	_stop_crush_audio()
	if _grab_loop_player != null and is_instance_valid(_grab_loop_player):
		var g_occ := AudioManager.get_spatial_loop_occlusion_db(_grab_loop_player) if (AudioManager != null and AudioManager.has_method("get_spatial_loop_occlusion_db")) else 0.0
		_grab_loop_player.pitch_scale = 1.0
		_grab_loop_player.volume_db = -4.0 + g_occ
	if _prop_aura != null and is_instance_valid(_prop_aura) and _prop_aura.has_method("set_crush_progress"):
		_prop_aura.call("set_crush_progress", 0.0, false)
	if prev_target != null and is_instance_valid(prev_target):
		_drive_target_aura_crush(prev_target, 0.0, false)
		if was_active:
			crush_state_changed.emit(prev_target, 0.0, false)
	elif was_active:
		crush_state_changed.emit(null, 0.0, false)


## Telekinetic Crush / Force Choke Squeeze update for grabbed PhysicsProps, ThermalDetonators,
## or grabbed/held Troopers. Returns current crush progress in [0..1].
func grab_crush_update(squeezing: bool, dt: float) -> float:
	_crush_updated_this_tick = true
	var valid_jedi: CharacterBase = _valid_char(jedi)
	var target: Node3D = _valid_node3d(grabbed_target) if is_grabbing() else (_valid_node3d(held_trooper) if is_holding() else null)
	if target == null or valid_jedi == null or valid_jedi.is_dead:
		if is_crushing or crush_progress > 0.0:
			_reset_crush_state(null)
		return 0.0

	var want_squeeze := squeezing and force_energy > 0.5
	var prev_active := is_crushing
	var prev_progress := crush_progress
	var prop := target as PhysicsProp
	var c := target as CharacterBase
	var det := target as ThermalDetonator
	var is_exp := (prop != null and prop.is_explosive) or (det != null)
	var ramp_dur := CRUSH_TROOPER_DURATION if c != null else CRUSH_PROP_DURATION

	if want_squeeze:
		is_crushing = true
		force_energy = maxf(0.0, force_energy - CRUSH_DRAIN_PER_SEC * dt)
		_regen_block = REGEN_DELAY * _get_last_stand_delay_mult()
		energy_changed.emit(force_energy, MAX_ENERGY)
		crush_progress = clampf(crush_progress + dt / maxf(ramp_dur, 0.1), 0.0, 1.0)
		_start_crush_audio(target)
		_apply_crush_audio_crossfade(crush_progress)
		if crush_progress >= 0.35 and _crush_creak_stage < 1:
			_crush_creak_stage = 1
			AudioManager.play_3d("armor_impact", _target_point(target), -3.5, 0.05, _force_pitch(0.92))
		elif crush_progress >= 0.70 and _crush_creak_stage < 2:
			_crush_creak_stage = 2
			AudioManager.play_3d("armor_impact", _target_point(target), -2.0, 0.05, _force_pitch(0.87))
		if XRManager.is_vr_active() and valid_jedi.is_player_controlled and not _vr_handler_owns_crush_haptics():
			_crush_haptic_cd -= dt
			if _crush_haptic_cd <= 0.0:
				_crush_haptic_cd = 0.08
				XRManager.trigger_haptic(_get_vr_off_hand_name(), lerpf(0.18, 0.76, crush_progress), 0.06, lerpf(50.0, 90.0, crush_progress))
	else:
		is_crushing = false
		crush_progress = maxf(0.0, crush_progress - CRUSH_DECAY_PER_SEC * dt)
		_apply_crush_audio_crossfade(crush_progress)
		if crush_progress <= 0.02:
			_crush_creak_stage = 0
			_stop_crush_audio()

	_drive_target_aura_crush(target, crush_progress, is_exp)
	_set_target_highlight(target, "crush" if (is_crushing or crush_progress > 0.04) else "locked", crush_progress)

	if prop != null:
		var prop_pos := prop.global_position
		var destroyed := prop.apply_crush_progress(crush_progress, valid_jedi, dt)
		if destroyed:
			_play_force_layer("force_slam_boom", prop_pos, -1.0, 0.05, 0.88)
			if XRManager.is_vr_active() and valid_jedi.is_player_controlled and not _vr_handler_owns_crush_haptics():
				XRManager.trigger_haptic(_get_vr_off_hand_name(), 0.95, 0.14, 72.0)
			var valid_prop: Node3D = _valid_node3d(prop)
			if is_grabbing() or grabbed_target != null:
				grab_release(Vector3.ZERO, false)
			_reset_crush_state(valid_prop)
			return 1.0
		_prop_net_crush_cd -= dt
		if _prop_net_crush_cd <= 0.0 and (is_crushing or absf(crush_progress - prev_progress) > 0.02) and is_instance_valid(prop):
			_prop_net_crush_cd = 0.08
			_broadcast_prop_tk(prop, "crush", prop.global_position, Vector3.ZERO, crush_progress)
	elif det != null:
		if want_squeeze and crush_progress >= 0.99:
			var det_pos := det.global_position
			det.set("thrower", valid_jedi)
			_play_force_layer("force_slam_boom", det_pos, -1.5, 0.05, 0.88)
			if det.has_method("detonate"):
				det.call("detonate")
			var valid_det: Node3D = _valid_node3d(det)
			if is_grabbing() or grabbed_target != null:
				grab_release(Vector3.ZERO, false)
			_reset_crush_state(valid_det)
			return 1.0
	elif c != null:
		var was_grabbed_c: bool = (_valid_node3d(grabbed_target) == c)
		var was_held_c: bool = (_valid_char(held_trooper) == c)
		if c.has_method("apply_force_crush_tick"):
			c.call("apply_force_crush_tick", valid_jedi, crush_progress, dt)
		else:
			_fallback_trooper_crush_tick(c, crush_progress, dt, want_squeeze)
		var valid_c: CharacterBase = _valid_char(c)
		var completed_crush: bool = (want_squeeze and crush_progress >= 0.99)
		if completed_crush or valid_c == null or valid_c.is_dead:
			var slam_vel: Vector3 = Vector3.DOWN * 4.5 if (valid_c != null and not valid_c.is_dead) else Vector3.ZERO
			if completed_crush and valid_c != null and not valid_c.is_dead and XRManager.is_vr_active() and valid_jedi.is_player_controlled and not _vr_handler_owns_crush_haptics():
				XRManager.trigger_haptic(_get_vr_off_hand_name(), 0.95, 0.14, 72.0)
			if was_grabbed_c and (is_grabbing() or grabbed_target != null):
				grab_release(slam_vel, false)
			elif was_held_c and (is_holding() or held_trooper != null):
				release_hold(slam_vel)
			_reset_crush_state(valid_c)
			return 1.0

	if is_crushing != prev_active or absf(crush_progress - prev_progress) > 0.001:
		crush_state_changed.emit(_valid_node3d(target), crush_progress, is_crushing)
	return crush_progress


func _drive_target_aura_crush(target: Node3D, progress: float, is_exp: bool) -> void:
	if _prop_aura != null and is_instance_valid(_prop_aura) and _prop_aura.has_method("set_crush_progress"):
		_prop_aura.call("set_crush_progress", progress, is_exp)
	if is_instance_valid(target) and target is CharacterBase:
		var aura_v: Variant = target.get("_force_aura")
		if is_instance_valid(aura_v) and aura_v is Node and (aura_v as Node).has_method("set_crush_progress"):
			(aura_v as Node).call("set_crush_progress", progress, false)


func _fallback_trooper_crush_tick(c: CharacterBase, progress: float, dt: float, squeezing: bool) -> void:
	if not squeezing or c == null or not is_instance_valid(c) or c.is_dead or not is_instance_valid(jedi):
		return
	if "_ai_want_fire" in c:
		c.set("_ai_want_fire", false)
	if "_want_fire" in c:
		c.set("_want_fire", false)
	if progress >= 0.50 and ("armor_cracked" in c) and c.get("armor_cracked") != true:
		c.set("armor_cracked", true)
		_play_force_sfx("armor_plate_break", "armor_impact", c.get_chest_position(), -1.5, 0.06, 0.88)
		AudioManager.play_3d("clone_pain", c.get_chest_position(), -2.0, 0.08)
		if VfxManager.has_method("spawn_armor_break_burst"):
			VfxManager.call("spawn_armor_break_burst", c.get_chest_position(), Vector3.UP, Vector3.ZERO)
		else:
			VfxManager.spawn_spark_burst(c.get_chest_position(), Color(0.92, 0.94, 1.0), 16, Vector3.UP, 75.0)
	if progress >= 0.99:
		c.set_pending_damage_kind("force")
		c.apply_damage(85.0, jedi, c.get_chest_position(), Vector3.DOWN * 5.0)
		_play_force_layer("force_slam_boom", c.get_chest_position(), -1.0, 0.05, 0.88)
		if XRManager.is_vr_active() and jedi.is_player_controlled and not _vr_handler_owns_crush_haptics():
			XRManager.trigger_haptic(_get_vr_off_hand_name(), 0.95, 0.14, 72.0)
		if c == grabbed_target:
			grab_release(Vector3.DOWN * 4.5, false)
		elif c == held_trooper:
			release_hold(Vector3.DOWN * 4.5)
	elif progress > 0.12 and NetworkManager.is_authority():
		c.set_pending_damage_kind("force")
		c.apply_damage(38.0 * dt, jedi, c.get_chest_position(), Vector3.ZERO)


## Steers the grabbed target. Left Stick: X = lateral, Y = depth. Right Stick: Y = height, X = lateral.
func grab_update(left_stick: Vector2, right_stick: Vector2, cam_basis: Basis, dt: float) -> void:
	if not is_instance_valid(grabbed_target):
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
	if not is_instance_valid(jedi):
		return Vector3.ZERO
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
		_cleanup_grab_state(Vector3.ZERO, null)
		grabbed_target = null
		grab_ended.emit(null, false)
		return
	var c := grabbed_target as CharacterBase
	if c != null and (c.is_dead or not c.is_force_grabbed):
		var lost := grabbed_target
		_cleanup_grab_state(Vector3.ZERO, lost)
		grabbed_target = null
		grab_ended.emit(lost, false)
		return
	var p := grabbed_target as PhysicsProp
	if p != null and (not p.is_force_grabbed or p.is_shattered or p.is_exploded):
		var lost_prop := grabbed_target
		_cleanup_grab_state(Vector3.ZERO, lost_prop)
		grabbed_target = null
		grab_ended.emit(lost_prop, false)
		return
	var td_g := grabbed_target as ThermalDetonator
	if td_g != null and not td_g.is_force_grabbed:
		var lost_td := grabbed_target
		_cleanup_grab_state(Vector3.ZERO, lost_td)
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
	if _grab_loop_player != null and is_instance_valid(_grab_loop_player) and not is_crushing and crush_progress <= 0.001:
		var g_occ := AudioManager.get_spatial_loop_occlusion_db(_grab_loop_player) if (AudioManager != null and AudioManager.has_method("get_spatial_loop_occlusion_db")) else 0.0
		_grab_loop_player.volume_db = -4.0 + g_occ
	var goal_pos := get_grab_target_position()
	grabbed_target.call("set_force_target_position", goal_pos)
	if not is_instance_valid(grabbed_target):
		return
	if not NetworkManager.is_authority() and jedi.is_locally_simulated() and grabbed_target is CharacterBase:
		(grabbed_target as CharacterBase).request_network_force_target(goal_pos, delta)
	elif grabbed_target is PhysicsProp:
		_prop_net_target_cd -= delta
		if _prop_net_target_cd <= 0.0:
			_prop_net_target_cd = 0.08
			_broadcast_prop_tk(grabbed_target as PhysicsProp, "hold_target", goal_pos, Vector3.ZERO, crush_progress)


func _cleanup_grab_state(throw_vel: Vector3, released_target: Node3D = null) -> void:
	_stop_grab_loop_audio()
	_reset_crush_state(released_target)
	if released_target != null and is_instance_valid(released_target):
		_set_target_highlight(released_target, "none", 0.0)
	if _prop_aura != null and is_instance_valid(_prop_aura):
		_prop_aura.scatter_and_free(throw_vel)
	_prop_aura = null
	_grab_carried_vel = Vector3.ZERO
	_vr_world_target_active = false
	_hide_tether_arc()


# ==============================================================================
# UNIFIED BALLISTIC WHIP-THROW MAGNETISM
# ==============================================================================

## Computes a gravity-compensated, alignment-scaled magnetic throw velocity inside a 16 deg cone
## (3.0..28.0 m), preserving throw magnitude and arming curve assist on PhysicsProps.
## Supports both `(thrown_node: Node3D, origin: Vector3, raw_vel: Vector3)` and
## VRTelekinesisHandler's `(origin: Vector3, raw_vel: Vector3, thrown_node: Node3D)` call order.
func compute_magnetic_throw_velocity(arg1: Variant, arg2: Variant, arg3: Variant = null) -> Vector3:
	var thrown_node: Node3D = null
	var origin: Vector3 = Vector3.ZERO
	var raw_vel: Vector3 = Vector3.ZERO
	if arg1 is Vector3:
		origin = arg1 as Vector3
		raw_vel = arg2 as Vector3 if arg2 is Vector3 else Vector3.ZERO
		thrown_node = _valid_node3d(arg3)
	else:
		thrown_node = _valid_node3d(arg1)
		origin = arg2 as Vector3 if arg2 is Vector3 else Vector3.ZERO
		raw_vel = arg3 as Vector3 if arg3 is Vector3 else Vector3.ZERO
	if thrown_node != null:
		_last_magnet_frame = Engine.get_physics_frames()
		_last_magnet_target_id = thrown_node.get_instance_id()
	var speed := raw_vel.length()
	if speed < 1.5 or jedi == null or not is_instance_valid(jedi) or not jedi.is_inside_tree():
		return raw_vel
	var base_dir := raw_vel / speed
	var cos_cone := cos(deg_to_rad(THROW_MAGNET_CONE_DEG))
	var thrown_prop: PhysicsProp = thrown_node as PhysicsProp if (thrown_node != null and thrown_node is PhysicsProp) else null
	var is_explosive_payload := (thrown_node != null and thrown_node is ThermalDetonator) or (thrown_prop != null and thrown_prop.is_explosive)

	var best_target: Node3D = null
	var best_point := Vector3.ZERO
	var best_dist := 0.0
	var best_dot := cos_cone
	var best_score := INF
	var tree := jedi.get_tree()

	# Gather living enemy troopers once so explosive payloads can score squad clusters cleanly.
	var enemy_troopers: Array = []
	for raw_n: Variant in tree.get_nodes_in_group("trooper"):
		if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
			continue
		var c := raw_n as CharacterBase
		if c.is_dead or c == jedi or c == thrown_node or c.team == jedi.team:
			continue
		enemy_troopers.append(c)

	for raw_c: Variant in enemy_troopers:
		if not is_instance_valid(raw_c) or not (raw_c is CharacterBase):
			continue
		var c := raw_c as CharacterBase
		var tp := c.get_chest_position()
		var to := tp - origin
		var d := to.length()
		if d < THROW_MAGNET_MIN_RANGE or d > THROW_MAGNET_MAX_RANGE:
			continue
		var dir_to := to / d
		var dot := dir_to.dot(base_dir)
		if dot < cos_cone:
			continue
		if not _has_line_of_sight(origin, tp, c):
			continue
		var weight := 0.92
		if is_explosive_payload:
			var neighbors := 0
			for raw_other: Variant in enemy_troopers:
				if not is_instance_valid(raw_other) or not (raw_other is CharacterBase):
					continue
				var other := raw_other as CharacterBase
				if other != c and other.global_position.distance_squared_to(c.global_position) <= 25.0:
					neighbors += 1
			weight = 0.64 / (1.0 + 0.32 * float(neighbors))
		var score := ((1.0 - dot) * 32.0 + d * 0.14) * weight
		if score < best_score:
			best_score = score
			best_target = c
			best_point = tp
			best_dist = d
			best_dot = dot

	# Explosive power cells: top chain-reaction priority when hurling a Trooper or crate!
	for raw_pn: Variant in tree.get_nodes_in_group("physics_prop"):
		if not is_instance_valid(raw_pn) or not (raw_pn is PhysicsProp):
			continue
		var p := raw_pn as PhysicsProp
		if p == thrown_node or not p.is_explosive or p.is_exploded or p.is_shattered:
			continue
		var pp := p.global_position + Vector3.UP * 0.45
		var to := pp - origin
		var d := to.length()
		if d < THROW_MAGNET_MIN_RANGE or d > THROW_MAGNET_MAX_RANGE:
			continue
		var dot := (to / d).dot(base_dir)
		if dot < cos_cone:
			continue
		if not _has_line_of_sight(origin, pp, p):
			continue
		var weight := 0.84 if is_explosive_payload else 0.60
		var score := ((1.0 - dot) * 32.0 + d * 0.14) * weight
		if score < best_score:
			best_score = score
			best_target = p
			best_point = pp
			best_dist = d
			best_dot = dot

	# Hanging Temple Chandeliers / overhead traps fallback inside the cone.
	if best_target == null:
		for raw_chn: Variant in tree.get_nodes_in_group("temple_chandelier"):
			if not is_instance_valid(raw_chn) or not (raw_chn is Node3D):
				continue
			var ch := raw_chn as Node3D
			if not ch.has_method("is_hanging") or not bool(ch.call("is_hanging")):
				continue
			var cp := ch.global_position
			var to := cp - origin
			var d := to.length()
			if d < THROW_MAGNET_MIN_RANGE or d > THROW_MAGNET_MAX_RANGE:
				continue
			var dot := (to / d).dot(base_dir)
			if dot < cos_cone:
				continue
			var score := ((1.0 - dot) * 32.0 + d * 0.14) * 1.15
			if score < best_score:
				best_score = score
				best_target = ch
				best_point = cp
				best_dist = d
				best_dot = dot

	# Solid wall/pillar slam fallback when hurling a Trooper or crate without a live enemy in cone.
	var has_wall_point := false
	if best_target == null and not is_explosive_payload:
		var world := jedi.get_world_3d()
		if world != null and world.direct_space_state != null:
			var excl: Array[RID] = [jedi.get_rid()]
			for ang_deg in [-10.0, 10.0, -5.0, 5.0]:
				var probe_dir := base_dir.rotated(Vector3.UP, deg_to_rad(ang_deg)).normalized()
				var q := PhysicsRayQueryParameters3D.create(origin, origin + probe_dir * 18.0, LOS_MASK, excl)
				q.collide_with_areas = false
				var wh := world.direct_space_state.intersect_ray(q)
				if not wh.is_empty():
					var wn: Vector3 = wh.get("normal", Vector3.UP)
					if absf(wn.y) < 0.45:
						var wp: Vector3 = wh.get("position", origin + probe_dir * 10.0)
						var wd := origin.distance_to(wp)
						if wd >= THROW_MAGNET_MIN_RANGE:
							best_point = wp
							best_dist = wd
							best_dot = probe_dir.dot(base_dir)
							has_wall_point = true
							break

	if best_target == null and not has_wall_point:
		return raw_vel

	# Ballistic gravity-arc compensation preserving throw speed magnitude.
	var g := 9.8
	if thrown_node is ThermalDetonator:
		g = ThermalDetonator.GRAVITY
	elif thrown_prop != null:
		var g_scale := thrown_prop._saved_gravity_scale if thrown_prop.is_force_grabbed else thrown_prop.gravity_scale
		g = 9.8 * maxf(g_scale, 0.0)
	var t_flight := clampf(best_dist / maxf(speed, 1.0), 0.05, 1.15)
	var drop_comp := clampf(0.5 * g * t_flight * t_flight, 0.0, 5.2)
	var aim_pt := best_point + Vector3.UP * drop_comp
	var desired_vec := aim_pt - origin
	if desired_vec.length_squared() < 0.0001:
		return raw_vel
	var desired_dir := desired_vec.normalized()
	var align_t := clampf((best_dot - cos_cone) / maxf(1.0 - cos_cone, 0.001), 0.0, 1.0)
	var blend := lerpf(0.72, 0.86, align_t)
	var final_dir := base_dir.lerp(desired_dir, blend).normalized()
	if thrown_prop != null and best_target != null and is_instance_valid(best_target):
		thrown_prop.set_curve_assist(best_target, 0.55, 0.30)
	return final_dir * speed


func grab_release(throw_vel: Vector3 = Vector3.ZERO, inherit_momentum: bool = false) -> Node3D:
	var target: Node3D = _valid_node3d(grabbed_target)
	grabbed_target = null
	var valid_jedi: CharacterBase = _valid_char(jedi)
	var was_momentum_fling := false
	if inherit_momentum and throw_vel.length_squared() < 0.01 and _grab_carried_vel.length() > 2.2:
		throw_vel = (_grab_carried_vel * 1.15).limit_length(GRAB_THROW_SPEED)
		was_momentum_fling = true
	if was_momentum_fling and target != null:
		throw_vel = compute_magnetic_throw_velocity(target, _target_point(target), throw_vel)
		if throw_vel.length() > 6.0:
			_play_force_sfx("force_whip_throw", "force_push_release", target.global_position, -2.5, 0.05, 0.86)
	_cleanup_grab_state(throw_vel, target)
	if target != null and is_instance_valid(target):
		target.call("exit_force_grab", throw_vel)
		if is_instance_valid(target):
			if valid_jedi != null and not NetworkManager.is_authority() and valid_jedi.is_locally_simulated() and target is CharacterBase:
				(target as CharacterBase).request_network_force_release(throw_vel, false)
			if target is PhysicsProp:
				var prop_op: String = "throw" if throw_vel.length() > 0.1 else "release"
				_broadcast_prop_tk(target as PhysicsProp, prop_op, target.global_position, throw_vel)
	_regen_block = REGEN_DELAY
	grab_ended.emit(target, throw_vel.length() > 0.1)
	return target


func grab_release_with_velocity(vel: Vector3, skip_magnetism: bool = false) -> Node3D:
	var target: Node3D = _valid_node3d(grabbed_target)
	var valid_jedi: CharacterBase = _valid_char(jedi)
	if target == null:
		if grabbed_target != null:
			return grab_release(Vector3.ZERO, false)
		return null
	var already_mag: bool = skip_magnetism or (_last_magnet_frame == Engine.get_physics_frames() and _last_magnet_target_id == target.get_instance_id())
	var final_vel := vel
	if not already_mag and vel.length() > 1.5:
		final_vel = compute_magnetic_throw_velocity(target, _target_point(target), vel)
	if final_vel.length() > 6.0:
		if not already_mag:
			_play_force_sfx("force_whip_throw", "force_push_release", target.global_position, -2.0, 0.05, 0.86)
		if valid_jedi != null and valid_jedi.is_inside_tree():
			RobeClothModifier.broadcast_force_gust(valid_jedi.get_tree(), valid_jedi.get_chest_position(), final_vel.normalized(), 12.0, 12.0)
			if AudioManager.has_method("report_noise"):
				AudioManager.report_noise(valid_jedi.get_chest_position(), 24.0, "jedi")
	return grab_release(final_vel, false)


## R2 while grabbing: violent ballistic whip-throw along the aim with Synapse trajectory magnetism.
func grab_throw(aim_dir: Vector3 = Vector3.ZERO, skip_magnetism: bool = false) -> Node3D:
	var target: Node3D = _valid_node3d(grabbed_target)
	var valid_jedi: CharacterBase = _valid_char(jedi)
	if target == null or valid_jedi == null:
		if grabbed_target != null:
			grab_release(Vector3.ZERO, false)
		return null
	if not has_energy(GRAB_THROW_COST):
		return grab_release(Vector3.ZERO, false)
	_spend(GRAB_THROW_COST)
	var aim := _resolve_aim(aim_dir)
	var already_mag: bool = skip_magnetism or (_last_magnet_frame == Engine.get_physics_frames() and _last_magnet_target_id == target.get_instance_id())
	var vel: Vector3
	if already_mag:
		vel = aim * GRAB_THROW_SPEED
	else:
		var lift := Vector3.UP * 1.5 if aim.y > -0.35 else Vector3.ZERO
		var raw_vel := aim * GRAB_THROW_SPEED + lift
		vel = compute_magnetic_throw_velocity(target, _target_point(target), raw_vel)
	if not already_mag:
		_play_force_sfx("force_whip_throw", "force_push_release", target.global_position, -1.5, 0.05, 0.86)
	if valid_jedi.is_inside_tree():
		RobeClothModifier.broadcast_force_gust(valid_jedi.get_tree(), valid_jedi.get_chest_position(), vel.normalized(), 12.0, 12.0)
		if AudioManager.has_method("report_noise"):
			AudioManager.report_noise(valid_jedi.get_chest_position(), 28.0, "jedi")
	return grab_release(vel)


func get_grab_carried_velocity() -> Vector3:
	return _grab_carried_vel


func get_crush_progress() -> float:
	return crush_progress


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
	if jedi == null or not is_instance_valid(jedi) or jedi.is_dead or grabbed_target != null:
		return false
	if force_energy < PUSH_BASE_COST:
		return false
	_clear_hover_target()
	is_push_charging = true
	push_charge_time = 0.0
	_push_threshold_pulsed = false
	_push_full_pulsed = false
	_push_preview_accum = 0.0
	_start_push_charge_vfx()
	_start_push_charge_loop_audio()
	_play_force_layer("force_push_charge", jedi.global_position, -4.0, 0.04, 0.92)
	return true


## Accumulates charge (max 1.2 s). Returns the current 0.25..1.0 power scalar.
func push_charge(dt: float) -> float:
	if jedi == null or not is_instance_valid(jedi):
		return 0.0
	if not is_push_charging:
		if not push_begin():
			return 0.0
	push_charge_time = minf(push_charge_time + dt, PUSH_MAX_CHARGE_TIME)
	var prog := get_push_charge_progress()
	var charge := get_push_charge()
	if _charge_vfx != null and is_instance_valid(_charge_vfx) and _charge_vfx.has_method("set_charge"):
		_charge_vfx.call("set_charge", prog)
	if _push_charge_loop_pl != null and is_instance_valid(_push_charge_loop_pl):
		# Rising tension (never an infrasound pitch-down): 0.96 -> 1.04 on the dedicated charge loop.
		if _push_charge_loop_dedicated:
			_push_charge_loop_pl.pitch_scale = lerpf(0.96, 1.04, prog)
		else:
			_push_charge_loop_pl.pitch_scale = _force_pitch(lerpf(0.96, 0.88, prog))
		var p_occ := AudioManager.get_spatial_loop_occlusion_db(_push_charge_loop_pl) if (AudioManager != null and AudioManager.has_method("get_spatial_loop_occlusion_db")) else 0.0
		_push_charge_loop_pl.volume_db = lerpf(-10.0, -3.5, prog) + p_occ
	if charge >= 0.72 and not _push_threshold_pulsed:
		_push_threshold_pulsed = true
		_play_force_layer("force_slam_boom", jedi.get_chest_position(), -9.5, 0.04, 0.90)
		if XRManager.is_vr_active() and jedi.is_player_controlled:
			XRManager.trigger_haptic(_get_vr_off_hand_name(), 0.42, 0.06, 95.0)
	if prog >= 0.98 and not _push_full_pulsed:
		_push_full_pulsed = true
		_play_force_layer("force_slam_boom", jedi.get_chest_position(), -6.5, 0.04, 0.86)
		if XRManager.is_vr_active() and jedi.is_player_controlled:
			XRManager.trigger_haptic(_get_vr_off_hand_name(), 0.68, 0.08, 115.0)
	if jedi.is_player_controlled and jedi.is_locally_simulated():
		_push_preview_accum += dt
		if _push_preview_accum >= 0.067:
			_push_preview_accum = 0.0
			_update_push_funnel_preview(charge)
	return charge


func _update_push_funnel_preview(charge: float) -> void:
	var valid_jedi: CharacterBase = _valid_char(jedi)
	if valid_jedi == null or not valid_jedi.is_inside_tree():
		return
	if VfxManager == null or not VfxManager.has_method("set_tk_highlight"):
		return
	var origin := valid_jedi.get_chest_position()
	var aim := valid_jedi.get_aim_direction()
	var tk_h: Node = _get_vr_tk_handler()
	if XRManager.is_vr_active() or tk_h != null:
		var off_ctrl := _get_vr_off_controller()
		if off_ctrl != null and is_instance_valid(off_ctrl) and off_ctrl.is_inside_tree():
			origin = off_ctrl.global_position
			aim = (-off_ctrl.global_basis.z).normalized()
		elif tk_h != null and tk_h.has_method("_get_palm_world_pos") and tk_h.has_method("_get_palm_forward_world"):
			var ppos_v: Variant = tk_h.call("_get_palm_world_pos")
			var pfwd_v: Variant = tk_h.call("_get_palm_forward_world")
			if ppos_v is Vector3:
				origin = ppos_v as Vector3
			if pfwd_v is Vector3 and (pfwd_v as Vector3).length_squared() > 0.0001:
				aim = (pfwd_v as Vector3).normalized()
	var next_list: Array = []
	for raw_n: Variant in _candidates(true, true):
		if not is_instance_valid(raw_n) or not (raw_n is Node3D):
			continue
		var node := raw_n as Node3D
		var p := _target_point(node)
		var eval := evaluate_push_funnel(origin, aim, p, charge)
		if bool(eval["inside"]) and _has_line_of_sight(origin, p, node):
			next_list.append(node)
	for raw_prev: Variant in _push_preview_targets:
		if not is_instance_valid(raw_prev) or not (raw_prev is Node3D):
			continue
		var prev := raw_prev as Node3D
		if not next_list.has(prev) and not _is_target_highlighted_by_vr_tk(prev):
			_set_target_highlight(prev, "none", 0.0)
	for raw_cur: Variant in next_list:
		if not is_instance_valid(raw_cur) or not (raw_cur is Node3D):
			continue
		var cur := raw_cur as Node3D
		var st := "explosive" if ((cur is ThermalDetonator) or (cur is PhysicsProp and (cur as PhysicsProp).is_explosive)) else "hover"
		_set_target_highlight(cur, st, charge * 0.35)
	_push_preview_targets = next_list


func _clear_push_preview_highlights() -> void:
	for raw_prev: Variant in _push_preview_targets:
		if not is_instance_valid(raw_prev) or not (raw_prev is Node3D):
			continue
		var prev := raw_prev as Node3D
		if not _is_target_highlighted_by_vr_tk(prev):
			_set_target_highlight(prev, "none", 0.0)
	_push_preview_targets.clear()


func _start_push_charge_loop_audio() -> void:
	_stop_push_charge_loop_audio()
	if jedi == null or not is_instance_valid(jedi):
		return
	if AudioManager.has_method("create_looping_player_3d"):
		# Dedicated Force Push charge loop (Phase 1B); AudioManager falls back to force_grab_loop if missing.
		_push_charge_loop_dedicated = AudioManager.has_method("has_sfx") and AudioManager.has_sfx("force_push_charge_loop")
		var pl_v: Variant = AudioManager.call("create_looping_player_3d", "force_push_charge_loop", jedi, -10.0, 5.0, 26.0)
		_push_charge_loop_pl = pl_v as AudioStreamPlayer3D if (is_instance_valid(pl_v) and pl_v is AudioStreamPlayer3D) else null
		if _push_charge_loop_pl != null:
			if AudioManager.has_method("register_spatial_loop"):
				AudioManager.register_spatial_loop(_push_charge_loop_pl, true)
			_push_charge_loop_pl.pitch_scale = 0.96
			_push_charge_loop_pl.play()


func _stop_push_charge_loop_audio() -> void:
	if _push_charge_loop_pl != null and is_instance_valid(_push_charge_loop_pl):
		_push_charge_loop_pl.stop()
		if AudioManager != null and AudioManager.has_method("unregister_spatial_loop"):
			AudioManager.unregister_spatial_loop(_push_charge_loop_pl)
		_push_charge_loop_pl.queue_free()
	_push_charge_loop_pl = null


func _start_push_charge_vfx() -> void:
	_stop_push_charge_vfx()
	if DisplayServer.get_name() == "headless" or jedi == null or not is_instance_valid(jedi):
		return
	if not VfxManager.has_method("create_force_charge_aura"):
		return
	var aura_v: Variant = VfxManager.call("create_force_charge_aura")
	var aura: Node3D = aura_v as Node3D if (is_instance_valid(aura_v) and aura_v is Node3D) else null
	if aura == null:
		return
	var parent_node: Node3D = null
	var local_offset := Vector3.ZERO
	var off_ctrl := _get_vr_off_controller()
	if off_ctrl != null and is_instance_valid(off_ctrl):
		parent_node = off_ctrl
		local_offset = Vector3(0.0, 0.0, -0.06)
	if parent_node == null:
		var app_v: Variant = jedi.get("appearance")
		if is_instance_valid(app_v) and app_v is Node and (app_v as Node).has_method("get_left_hand_attachment"):
			var lh_v: Variant = (app_v as Node).call("get_left_hand_attachment")
			if is_instance_valid(lh_v) and lh_v is Node3D:
				parent_node = lh_v as Node3D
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
	_clear_push_preview_highlights()
	_stop_push_charge_vfx()
	_stop_push_charge_loop_audio()
	if jedi == null or not is_instance_valid(jedi) or jedi.is_dead:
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
	for raw_n: Variant in _candidates(true, true):
		if not is_instance_valid(raw_n) or not (raw_n is Node3D):
			continue
		var node := raw_n as Node3D
		# ThermalDetonators are handled & deflected in the dedicated detonators pass below (no double-append!).
		if node is ThermalDetonator:
			continue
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
		if is_instance_valid(held_trooper) and node == held_trooper:
			release_hold(vel)
		else:
			var c: CharacterBase = node as CharacterBase if node is CharacterBase else null
			if c != null:
				c.apply_force_impulse(vel, jedi)
				if not NetworkManager.is_authority() and jedi.is_locally_simulated():
					c.request_network_force_impulse(vel, jedi)
			else:
				var p_prop: PhysicsProp = node as PhysicsProp if node is PhysicsProp else null
				if p_prop != null:
					if p_prop.has_meta("temple_astromech"):
						var dr: Variant = p_prop.get_meta("temple_astromech")
						if dr != null and is_instance_valid(dr) and dr.has_method("on_force_pushed"):
							dr.call("on_force_pushed", vel, jedi)
					if p_prop.has_meta("ambient_star_wars_droid"):
						var swdr: Variant = p_prop.get_meta("ambient_star_wars_droid")
						if swdr != null and is_instance_valid(swdr) and swdr.has_method("on_force_pushed"):
							swdr.call("on_force_pushed", vel, jedi)
					# Credit jedi as thrower BEFORE shatter/explosion damage so explosive kills grant KILL_REFILL_FORCE!
					p_prop.thrower = jedi
					if charge >= 0.72 and p_prop.has_method("take_prop_damage") and p_prop.destructible:
						p_prop.call("take_prop_damage", 76.0 * charge, p_prop.global_position, vel * 0.55)
					if is_instance_valid(p_prop) and not p_prop.is_shattered:
						p_prop.apply_force_push(vel, jedi)
						_broadcast_prop_tk(p_prop, "push", p_prop.global_position, vel)
		affected.append(node)

	# Scatter enemy blaster bolts caught inside the funnel shockwave.
	if jedi.is_inside_tree():
		for raw_b: Variant in jedi.get_tree().get_nodes_in_group("blaster_bolts"):
			if not is_instance_valid(raw_b) or not (raw_b is BlasterBolt):
				continue
			var bolt := raw_b as BlasterBolt
			if bolt.team == jedi.team or bolt.is_remote_visual:
				continue
			var b_eval := evaluate_push_funnel(origin, aim, bolt.global_position, charge)
			if not bool(b_eval["inside"]):
				continue
			var b_to := bolt.global_position - origin
			var b_dir := b_to.normalized() if b_to.length_squared() > 0.04 else aim
			var scatter_dir := aim.lerp(b_dir, 0.45).normalized()
			bolt.deflect(scatter_dir, jedi, false)
		# Classic Battlefront II / Star Wars counterplay: Force Push enemy Thermal Detonators straight back!
		for raw_td: Variant in jedi.get_tree().get_nodes_in_group("thermal_detonators"):
			if not is_instance_valid(raw_td) or not (raw_td is Node3D):
				continue
			var det := raw_td as Node3D
			if not det.has_method("apply_force_push_deflect"):
				continue
			if str(det.get("team")) == jedi.team:
				continue
			var d_eval := evaluate_push_funnel(origin, aim, det.global_position, charge)
			if not bool(d_eval["inside"]):
				continue
			var d_dir := (det.global_position - origin).normalized() if det.global_position.distance_squared_to(origin) > 0.04 else aim
			var fling_dir := aim.lerp(d_dir, 0.25).normalized()
			var raw_det_vel := fling_dir * (19.0 + 9.0 * charge) + Vector3.UP * 2.6
			var mag_det_vel := compute_magnetic_throw_velocity(det, det.global_position, raw_det_vel)
			det.call("apply_force_push_deflect", mag_det_vel, jedi)
			affected.append(det)
		# Force Push snaps hanging Temple chandeliers & blasts closed security blast doors!
		for raw_ch: Variant in jedi.get_tree().get_nodes_in_group("temple_chandelier"):
			if not is_instance_valid(raw_ch) or not (raw_ch is Node3D):
				continue
			var ch_node := raw_ch as Node3D
			if not ch_node.has_method("is_hanging") or not bool(ch_node.call("is_hanging")):
				continue
			var ch_eval := evaluate_push_funnel(origin, aim, ch_node.global_position, charge)
			if bool(ch_eval["inside"]):
				ch_node.call("trigger_drop", jedi)
				affected.append(ch_node)
		for raw_bd: Variant in jedi.get_tree().get_nodes_in_group("temple_blast_door"):
			if not is_instance_valid(raw_bd) or not (raw_bd is Node3D):
				continue
			var bd_node := raw_bd as Node3D
			if not bd_node.has_method("apply_saber_cut"):
				continue
			if bd_node.global_position.distance_to(origin) <= 7.8:
				var bd_eval := evaluate_push_funnel(origin, aim, bd_node.global_position + Vector3.UP * 1.8, charge)
				if bool(bd_eval["inside"]):
					bd_node.call("apply_saber_cut", 55.0 + 45.0 * charge, bd_node.global_position + Vector3.UP * 1.8, jedi)
					affected.append(bd_node)
		# Force Push spins Map Room Star-Map galaxy & recalibrates High Council Recall Beacon!
		for raw_lm: Variant in jedi.get_tree().get_nodes_in_group("temple_holo_landmark"):
			if not is_instance_valid(raw_lm) or not (raw_lm is Node3D):
				continue
			var lm_node := raw_lm as Node3D
			if not lm_node.has_method("trigger_force_spin"):
				continue
			var lm_eval := evaluate_push_funnel(origin, aim, lm_node.global_position + Vector3.UP * 1.6, charge)
			if bool(lm_eval["inside"]):
				lm_node.call("trigger_force_spin", 0.75 + 0.9 * charge, jedi)
				affected.append(lm_node)
		# Elemental Chain Reaction — Force Push sweeping across Temple flames launches a scorching fire wave cone!
		var fire_ignited := false
		for raw_fn: Variant in jedi.get_tree().get_nodes_in_group("temple_fire"):
			if not is_instance_valid(raw_fn) or not (raw_fn is Node3D):
				continue
			var fnode := raw_fn as Node3D
			var feval := evaluate_push_funnel(origin, aim, fnode.global_position + Vector3.UP * 0.6, charge)
			if bool(feval["inside"]):
				fire_ignited = true
				var fire_origin := fnode.global_position
				if VfxManager.has_method("spawn_fire_gust_wave"):
					VfxManager.call("spawn_fire_gust_wave", fire_origin, aim, eff_range)
				for raw_cn: Variant in jedi.get_tree().get_nodes_in_group("character"):
					if not is_instance_valid(raw_cn) or not (raw_cn is CharacterBase):
						continue
					var tc := raw_cn as CharacterBase
					if tc == jedi or tc.is_dead or tc.team == jedi.team:
						continue
					var f_hit := evaluate_push_funnel(fire_origin, aim, tc.get_chest_position(), maxf(charge, 0.55))
					if bool(f_hit["inside"]):
						var scorch_dmg := (26.0 + 24.0 * charge) * float(f_hit["strength"])
						tc.set_pending_damage_kind("force")
						tc.apply_damage(scorch_dmg, jedi, tc.get_chest_position(), aim * (8.5 + 6.0 * charge) + Vector3.UP * 2.4)
				break
		if fire_ignited:
			_play_force_layer("force_slam_boom", origin + aim * 2.0, -3.5, 0.05, 0.86)
		# Archive Holobook Cassette Swarms & Breakable Marble Rubble Chunks on Force Push!
		var lvl_env := jedi.get_tree().get_first_node_in_group("temple_level")
		if lvl_env != null and is_instance_valid(lvl_env) and lvl_env.has_method("on_force_push_environment"):
			lvl_env.call("on_force_push_environment", origin, aim, eff_range, charge, jedi)

	var alpha := _push_charge_alpha(charge)
	VfxManager.spawn_force_push_funnel(origin, aim, eff_range, half_angle, charge)
	_play_force_layer("force_push_release", origin, -0.5, 0.04, lerpf(0.98, 0.86, alpha))
	if charge >= 0.72 or affected.size() >= 2:
		_play_force_layer("force_slam_boom", origin, -2.5, 0.04, 0.88)
	if AudioManager.has_method("report_noise"):
		AudioManager.report_noise(origin, 42.0, "jedi")
	RobeClothModifier.broadcast_force_gust(jedi.get_tree(), origin, aim, 16.0 + 22.0 * charge, eff_range + 4.0)
	if jedi.has_method("broadcast_force_push_vfx"):
		jedi.call("broadcast_force_push_vfx", origin, aim, eff_range, half_angle, charge)
	if jedi.camera_rig != null and is_instance_valid(jedi.camera_rig) and not XRManager.is_vr_active():
		jedi.camera_rig.add_shake(0.2 + 0.35 * charge)
		if jedi.camera_rig.has_method("add_fov_punch"):
			jedi.camera_rig.call("add_fov_punch", 1.8 + 3.0 * charge)
		if (charge >= 0.95 or affected.size() >= 2) and jedi.has_method("trigger_hitstop"):
			jedi.call("trigger_hitstop", 0.035)
	if jedi.is_player_controlled and not XRManager.is_vr_active() and jedi.is_inside_tree():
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
	_push_threshold_pulsed = false
	_push_full_pulsed = false
	_clear_push_preview_highlights()
	_stop_push_charge_vfx()
	_stop_push_charge_loop_audio()


## 360-degree omnidirectional Force Repulse (used by VR dual-hand outward gesture).
func trigger_force_repulse(origin: Vector3, radius: float = 6.2, force_cost: float = 40.0) -> Array:
	if jedi == null or not is_instance_valid(jedi) or jedi.is_dead or not spend(force_cost):
		return []
	var affected: Array = []
	var r2 := radius * radius
	for raw_n: Variant in _candidates(true, true):
		if not is_instance_valid(raw_n) or not (raw_n is Node3D):
			continue
		var node := raw_n as Node3D
		if node is ThermalDetonator:
			continue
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
		var c: CharacterBase = node as CharacterBase if node is CharacterBase else null
		if c != null:
			c.apply_force_impulse(vel, jedi)
			affected.append(c)
		else:
			var prop: PhysicsProp = node as PhysicsProp if node is PhysicsProp else null
			if prop != null:
				prop.thrower = jedi
				if prop.has_method("take_prop_damage") and prop.destructible:
					prop.call("take_prop_damage", 95.0 * falloff, p, vel * 0.5)
				if is_instance_valid(prop) and not prop.is_shattered:
					prop.apply_force_push(vel, jedi)
					_broadcast_prop_tk(prop, "push", prop.global_position, vel)
				affected.append(prop)
	if _is_mp_online() and NetworkManager.has_method("broadcast_combat_event"):
		var valid_j: CharacterBase = _valid_char(jedi)
		if valid_j != null and (NetworkManager.is_authority() or valid_j.is_locally_simulated()):
			NetworkManager.broadcast_combat_event("force_repulse", valid_j, null, origin, Vector3.UP, radius, {"radius": radius})
	if VfxManager.has_method("spawn_surface_shockwave"):
		VfxManager.call("spawn_surface_shockwave", origin, Vector3.UP, radius * 1.1, Color(0.45, 0.85, 1.0))
	else:
		VfxManager.spawn_force_ring(origin, Vector3.UP, radius * 1.1)
	VfxManager.spawn_impact_flash(origin, Color(0.45, 0.85, 1.0), 6.0, 7.5, 0.22)
	_play_force_layer("force_slam_boom", origin, 0.0, 0.05, 0.88)
	if AudioManager.has_method("report_noise"):
		AudioManager.report_noise(origin, 45.0, "jedi")
	return affected


# ==============================================================================
# R1 FORCE PULL -> CLOSE FORCE HOLD
# ==============================================================================

func pull_execute(aim_dir: Vector3 = Vector3.ZERO, grip_props: bool = false) -> Node3D:
	if jedi == null or not is_instance_valid(jedi) or jedi.is_dead or held_trooper != null or grabbed_target != null:
		return null
	var aim := _resolve_aim(aim_dir)
	# When aiming distinctly upward (> +18 deg pitch), check hanging chandeliers / crane payloads first!
	if aim.y > 0.31:
		var ch_high := _find_chandelier_target(aim_dir)
		if ch_high != null and force_energy >= PULL_COST:
			_spend(PULL_COST)
			var c_pos_h := ch_high.global_position
			_play_force_layer("force_pull", c_pos_h, -1.5, 0.05, 0.88)
			VfxManager.spawn_force_ring(c_pos_h, Vector3.DOWN, 2.2)
			ch_high.call("trigger_drop", jedi)
			pull_executed.emit(ch_high, false)
			return ch_high
	var target := get_best_telekinesis_target(aim_dir, PULL_RANGE, GRAB_MIN_DOT)
	if target == null:
		if force_energy < PULL_COST:
			return null
		var ch_target := _find_chandelier_target(aim_dir)
		if ch_target != null:
			_spend(PULL_COST)
			var c_pos := ch_target.global_position
			_play_force_layer("force_pull", c_pos, -1.5, 0.05, 0.88)
			VfxManager.spawn_force_ring(c_pos, Vector3.DOWN, 2.2)
			ch_target.call("trigger_drop", jedi)
			pull_executed.emit(ch_target, false)
			return ch_target
		return null
	return pull_execute_target(target, aim_dir, grip_props)


## Executes Force Pull on a pre-selected target (used by WYSIWYG VR Pull Lock & pull_execute).
func pull_execute_target(target: Node3D, aim_dir: Vector3 = Vector3.ZERO, grip_props: bool = false) -> Node3D:
	if jedi == null or not is_instance_valid(jedi) or jedi.is_dead or held_trooper != null or grabbed_target != null:
		return null
	if target == null or not is_instance_valid(target):
		return null
	var aim := _resolve_aim(aim_dir)
	var is_reflex_det := target is ThermalDetonator
	if not is_reflex_det and force_energy < PULL_COST:
		return null
	if not is_reflex_det:
		_spend(PULL_COST)
	_clear_hover_target()
	var chest := jedi.get_chest_position()
	var tp := _target_point(target)
	_play_force_layer("force_pull", tp, -2.0, 0.05, 0.88)
	VfxManager.spawn_force_ring(tp, chest - tp, 1.4)
	RobeClothModifier.broadcast_force_gust(jedi.get_tree(), tp, (chest - tp).normalized(), 10.0, 12.0)
	var c := target as CharacterBase
	if c != null:
		held_trooper = c
		_reset_crush_state(null)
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
		_set_target_highlight(c, "locked", 0.0)
		pull_executed.emit(c, true)
		return c
	var det_pull := target as ThermalDetonator
	if det_pull != null:
		# Force Pull catches airborne enemy Thermal Detonator smoothly into Telekinetic Grip!
		grabbed_target = det_pull
		_vr_world_target_active = false
		_reset_crush_state(null)
		det_pull.enter_force_grab(jedi)
		_grab_forward = _flat(aim)
		_grab_right = _grab_forward.cross(Vector3.UP).normalized()
		_grab_depth = 2.6
		_grab_lateral = 0.0
		_grab_height = 1.45
		_grab_prev_pos = det_pull.global_position
		_grab_carried_vel = Vector3.ZERO
		det_pull.set_force_target_position(get_grab_target_position())
		_attach_prop_aura(det_pull, 0.38)
		_start_grab_loop_audio(det_pull)
		_set_target_highlight(det_pull, "locked", 0.0)
		pull_executed.emit(det_pull, false)
		grab_started.emit(det_pull)
		return det_pull
	var prop := target as PhysicsProp
	if prop != null:
		if grip_props:
			grabbed_target = prop
			_vr_world_target_active = false
			_reset_crush_state(null)
			prop.enter_force_grab(jedi)
			_grab_forward = _flat(aim)
			_grab_right = _grab_forward.cross(Vector3.UP).normalized()
			_grab_depth = 2.8
			_grab_lateral = 0.0
			_grab_height = 1.5
			_grab_prev_pos = prop.global_position
			_grab_carried_vel = Vector3.ZERO
			prop.set_force_target_position(get_grab_target_position())
			_attach_prop_aura(prop, 0.68)
			_start_grab_loop_audio(prop)
			_prop_net_target_cd = 0.0
			_prop_net_crush_cd = 0.0
			_broadcast_prop_tk(prop, "grab", prop.global_position)
			_set_target_highlight(prop, "locked", 0.0)
			pull_executed.emit(prop, false)
			grab_started.emit(prop)
			return prop
		var to_j := chest - prop.global_position
		var vel := to_j.normalized() * clampf(to_j.length() * 1.55, 7.0, 14.5) + Vector3.UP * 2.2
		prop.apply_force_push(vel, jedi)
		_broadcast_prop_tk(prop, "push", prop.global_position, vel)
		pull_executed.emit(prop, false)
	return target


func _start_hold_window() -> void:
	is_hold_pulling = false
	hold_timer = HOLD_DURATION
	hold_started.emit(_valid_char(held_trooper))


func _find_chandelier_target(aim_dir: Vector3) -> Node3D:
	if jedi == null or not is_instance_valid(jedi) or not jedi.is_inside_tree():
		return null
	var origin := jedi.get_chest_position()
	var dir := _resolve_aim(aim_dir)
	var best: Node3D = null
	var best_score := 0.70
	for raw_n: Variant in jedi.get_tree().get_nodes_in_group("temple_chandelier"):
		if not is_instance_valid(raw_n) or not (raw_n is Node3D):
			continue
		var ch := raw_n as Node3D
		if not ch.has_method("is_hanging") or not bool(ch.call("is_hanging")):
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
	if not is_instance_valid(jedi):
		return Vector3.ZERO
	var fwd := jedi.get_facing_direction()
	var dist := HOLD_DISTANCE
	var vr_rig_v: Variant = jedi.get("vr_rig")
	if is_instance_valid(vr_rig_v) and XRManager.is_vr_active():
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
		_reset_crush_state(lost)
		if lost != null:
			_set_target_highlight(lost, "none", 0.0)
		_hide_tether_arc()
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
	var t: CharacterBase = _valid_char(held_trooper)
	held_trooper = null
	is_hold_pulling = false
	hold_timer = 0.0
	_reset_crush_state(t)
	_hide_tether_arc()
	var valid_jedi: CharacterBase = _valid_char(jedi)
	if t != null:
		_set_target_highlight(t, "none", 0.0)
		if t.is_force_held:
			t.exit_force_hold(throw_vel)
			if valid_jedi != null and not NetworkManager.is_authority() and valid_jedi.is_locally_simulated():
				t.request_network_force_release(throw_vel, true)
	hold_ended.emit(t)
	return t


## R2 during Close Force Hold: hurl the trooper across the hall with Synapse trajectory magnetism.
func hold_throw(aim_dir: Vector3 = Vector3.ZERO, skip_magnetism: bool = false) -> CharacterBase:
	var t: CharacterBase = _valid_char(held_trooper)
	var valid_jedi: CharacterBase = _valid_char(jedi)
	if t == null or valid_jedi == null:
		if held_trooper != null:
			release_hold(Vector3.ZERO)
		return null
	var aim := _resolve_aim(aim_dir)
	var already_mag: bool = skip_magnetism or (_last_magnet_frame == Engine.get_physics_frames() and _last_magnet_target_id == t.get_instance_id())
	var vel: Vector3
	if already_mag:
		vel = aim * HOLD_THROW_SPEED
	else:
		var lift := Vector3.UP * 2.0 if aim.y > -0.35 else Vector3.ZERO
		var raw_vel := aim * HOLD_THROW_SPEED + lift
		vel = compute_magnetic_throw_velocity(t, _target_point(t), raw_vel)
	if not already_mag:
		_play_force_sfx("force_whip_throw", "force_push_release", t.global_position, -1.5, 0.05, 0.86)
	if valid_jedi.is_inside_tree():
		RobeClothModifier.broadcast_force_gust(valid_jedi.get_tree(), valid_jedi.get_chest_position(), vel.normalized(), 12.0, 12.0)
	return release_hold(vel)


func is_holding() -> bool:
	return held_trooper != null and is_instance_valid(held_trooper)


## True once the pulled trooper floats inside the 3.2 m hold range (stab / throw window open).
func can_stab() -> bool:
	return is_holding() and not is_hold_pulling


func get_held_trooper() -> CharacterBase:
	return held_trooper if is_holding() else null


# ==============================================================================
# CURVED ELASTIC FORCE TETHER ARC (FLATSCREEN & SHARED VR)
# ==============================================================================

func _vr_handler_owns_tether() -> bool:
	var tk_h: Node = _get_vr_tk_handler()
	if tk_h == null:
		return false
	var arc_v: Variant = tk_h.get("_tether_arc")
	if is_instance_valid(arc_v) and arc_v is Node3D:
		return true
	var legacy_v: Variant = tk_h.get("_tether_mesh")
	return is_instance_valid(legacy_v) and legacy_v is MeshInstance3D


func _ensure_tether_arc() -> Node3D:
	if _tether_arc != null and is_instance_valid(_tether_arc):
		return _tether_arc
	if DisplayServer.get_name() == "headless" or jedi == null or not is_instance_valid(jedi) or not jedi.is_inside_tree():
		return null
	_tether_arc = FORCE_TETHER_ARC_SCRIPT.new() as Node3D
	if _tether_arc != null:
		add_child(_tether_arc)
	return _tether_arc


func _hide_tether_arc() -> void:
	if _tether_arc != null and is_instance_valid(_tether_arc) and _tether_arc.has_method("set_active"):
		_tether_arc.call("set_active", false)


func _destroy_tether_arc() -> void:
	if _tether_arc != null and is_instance_valid(_tether_arc):
		_tether_arc.queue_free()
	_tether_arc = null


func _resolve_tether_palm_origin() -> Dictionary:
	var off_ctrl := _get_vr_off_controller()
	if off_ctrl != null and is_instance_valid(off_ctrl) and off_ctrl.is_inside_tree():
		return {
			"pos": off_ctrl.global_position,
			"fwd": (-off_ctrl.global_basis.z).normalized(),
		}
	var use_right_palm := jedi != null and is_instance_valid(jedi) and jedi.has_method("is_desktop_left_handed") and bool(jedi.call("is_desktop_left_handed"))
	var app_v: Variant = jedi.get("appearance")
	var hand_getter := "get_right_hand_attachment" if use_right_palm else "get_left_hand_attachment"
	if is_instance_valid(app_v) and app_v is Node and (app_v as Node).has_method(hand_getter):
		var lh_v: Variant = (app_v as Node).call(hand_getter)
		if is_instance_valid(lh_v) and lh_v is Node3D:
			var lh := lh_v as Node3D
			if lh.is_inside_tree():
				return {
					"pos": lh.global_position,
					"fwd": jedi.get_aim_direction(),
				}
	var fwd := jedi.get_facing_direction()
	var right := fwd.cross(Vector3.UP).normalized()
	return {
		"pos": jedi.get_chest_position() + fwd * 0.42 + right * (0.24 if use_right_palm else -0.24),
		"fwd": jedi.get_aim_direction(),
	}


func _update_tether_arc(delta: float) -> void:
	if DisplayServer.get_name() == "headless" or jedi == null or not is_instance_valid(jedi) or not jedi.is_inside_tree():
		return
	var target: Node3D = grabbed_target if is_grabbing() else (held_trooper if is_holding() else null)
	if target == null or not is_instance_valid(target) or not target.is_inside_tree() or _vr_handler_owns_tether():
		_hide_tether_arc()
		return
	var arc := _ensure_tether_arc()
	if arc == null:
		return
	var palm := _resolve_tether_palm_origin()
	var start_pos: Vector3 = palm["pos"]
	var palm_fwd: Vector3 = palm["fwd"]
	var end_pos := _target_point(target)
	var target_vel := _grab_carried_vel
	if target is CharacterBase:
		target_vel = (target as CharacterBase).velocity
	elif target is RigidBody3D:
		target_vel = (target as RigidBody3D).linear_velocity
	var dist := start_pos.distance_to(end_pos)
	var tension := clampf(target_vel.length() / 12.0 + clampf((dist - 2.5) / 14.0, 0.0, 0.45), 0.12, 1.0)
	var flow_sign := 1.0
	if is_hold_pulling:
		tension = maxf(tension, 0.85)
		flow_sign = -1.0
	tension = maxf(tension, crush_progress)

	var is_exp := (target is ThermalDetonator) or (target is PhysicsProp and (target as PhysicsProp).is_explosive)
	var tint := Color(1.0, 0.60, 0.20, 0.92) if is_exp else Color(0.28, 0.90, 1.0, 0.90)
	if crush_progress > 0.02:
		var crush_col := Color(1.0, 0.88, 0.65, 1.0) if is_exp else Color(0.95, 0.42, 0.78, 0.98)
		tint = tint.lerp(crush_col, crush_progress)
	if force_energy < MAX_ENERGY * 0.20:
		var flicker := 0.42 + 0.30 * sin(float(Time.get_ticks_msec()) * 0.035)
		tint.a *= clampf(flicker, 0.25, 0.85)

	if arc.has_method("update_tether"):
		arc.call("update_tether", start_pos, end_pos, target_vel, tension, crush_progress, tint, delta, flow_sign, palm_fwd)


# ==============================================================================
# MISC
# ==============================================================================

func cancel_all() -> void:
	_clear_hover_target()
	if grabbed_target != null:
		grab_release(Vector3.ZERO)
	if held_trooper != null:
		release_hold(Vector3.ZERO)
	cancel_push()
	_hide_tether_arc()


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
		"crush_progress": crush_progress,
		"is_crushing": is_crushing,
		"posture_ratio": get_posture_ratio(),
		"has_hover_target": hover_target != null and is_instance_valid(hover_target),
	}
