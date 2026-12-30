class_name ClimbVaultSystem
extends Node
## Context-sensitive vault / climb (mantle) system for 501st Clone Troopers & Jedi.
##
## Probes the obstacle directly in front of the character (1.25 m, mask World|PhysicsProp):
##   - "vault": obstacle top 0.55 m .. 1.44 m (matching CoverSystem low-cover ceiling) AND
##              >= 0.75 m free landing room behind it. Dynamic speed/depth-scaled kinematic arc
##              that preserves horizontal sprint exit momentum.
##   - "climb": obstacle top 1.44 m .. 2.35 m (or deep vault-height ledges) with a walkable top
##              (normal.y > 0.75) and >= 1.6 m headroom.
##   - Airborne ledge-mantle (`allow_airborne = true`): lets Force-Jumping / Wall-Running Jedi
##              smoothly mantle Temple balconies (Y = 4.6 m) and Venator catwalks (Y = 5.4 m,
##              including 1.05 m railings!).
##   - "none":  nothing usable. try_start() performs a modest tactical hop when grounded.

signal action_started(action_type: String, info: Dictionary)
signal action_finished(action_type: String)

const COLLISION_MASK := 1 | 4
const PROBE_DISTANCE := 1.25
const AIRBORNE_PROBE_DISTANCE := 1.42
const VAULT_MIN_HEIGHT := 0.55
const VAULT_MIN_HEIGHT_AIRBORNE := 0.25
const VAULT_MAX_HEIGHT := 1.44
const AIRBORNE_RAIL_VAULT_MAX_HEIGHT := 2.45
const CLIMB_MAX_HEIGHT := 2.35
const AIRBORNE_CLIMB_MAX_HEIGHT := 2.65
const VAULT_LANDING_ROOM := 0.75
const VAULT_MAX_DEPTH := 1.35
const VAULT_MAX_DROP := 1.2
const VAULT_ARC_CLEARANCE := 0.95
const CLIMB_MIN_NORMAL_Y := 0.75
const CLIMB_HEADROOM := 1.6
const VAULT_DURATION := 0.42
const CLIMB_DURATION := 0.68
const HOP_VELOCITY := 2.85
const VAULT_EXIT_SPEED := 3.4
const VAULT_MAX_EXIT_SPEED := 6.8
const CLIMB_EXIT_SPEED := 1.8
const CLIMB_MAX_EXIT_SPEED := 4.6
const BODY_RADIUS := 0.32
const OBSTACLE_RIP_SPEED := 2.5
const WALL_PROBE_HEIGHTS: Array[float] = [0.22, 0.5, 0.82]
const AIRBORNE_WALL_PROBE_HEIGHTS: Array[float] = [0.22, 0.55, 0.92, 1.28, 1.60]
const DUST_COLOR := Color(0.62, 0.56, 0.48)

var _active: bool = false
var _action: String = "none"
var _t: float = 0.0
var _elapsed: float = 0.0
var _duration: float = 0.5
var _exit_speed: float = VAULT_EXIT_SPEED
var _forward: Vector3 = Vector3.FORWARD
var _p_start: Vector3 = Vector3.ZERO
var _p_mid: Vector3 = Vector3.ZERO
var _p_end: Vector3 = Vector3.ZERO
var _info: Dictionary = {}
var _exclude: Array[RID] = []
var _body: CharacterBody3D = null
var _obstacle_collider: Variant = null

# Cached physics query objects (zero per-frame heap allocations)
var _ray_query: PhysicsRayQueryParameters3D = null
var _capsule_shape: CapsuleShape3D = null
var _capsule_query: PhysicsShapeQueryParameters3D = null


func is_active() -> bool:
	return _active


func get_action_type() -> String:
	return _action if _active else "none"


## Normalized 0..1 progress of the current vault/climb.
func get_progress() -> float:
	return clampf(_t, 0.0, 1.0) if _active else 0.0


func get_duration() -> float:
	return _duration


func get_exit_speed() -> float:
	return _exit_speed


func cancel(body: CharacterBody3D = null) -> void:
	if not _active:
		return
	# Anti-trap safety: even if caller omits `body`, fall back to the cached active body
	# so collision restoration never leaves a character embedded inside an obstacle.
	var target_body: CharacterBody3D = body if (body != null and is_instance_valid(body)) else (_body if (_body != null and is_instance_valid(_body)) else null)
	if target_body != null and target_body.is_inside_tree():
		var space: PhysicsDirectSpaceState3D = target_body.get_world_3d().direct_space_state
		if space != null:
			_exclude = [target_body.get_rid()]
			if _capsule_blocked(space, target_body.global_position, 1.75):
				target_body.global_position = _find_safe_eject_pos(space, target_body.global_position)
	var finished: String = _action
	_active = false
	_action = "none"
	_elapsed = 0.0
	_body = null
	_obstacle_collider = null
	action_finished.emit(finished)


## Starts a vault/climb when possible; otherwise hops (if allow_hop and grounded).
## Set `allow_airborne = true` for airborne Jedi ledge-mantles (balconies & railed catwalks).
## Returns "vault", "climb" or "none".
func try_start(body: CharacterBody3D, forward: Vector3, allow_hop: bool = true, allow_airborne: bool = false) -> String:
	if not is_instance_valid(body) or _active:
		return "none"
	if not allow_airborne and not body.is_on_floor():
		return "none"
	var info: Dictionary = probe(body, forward, allow_airborne)
	var action_type: String = str(info.get("type", "none"))
	if action_type == "vault" or action_type == "climb":
		_begin(body, info)
		return action_type
	if allow_hop and body.is_on_floor():
		body.velocity.y = HOP_VELOCITY
	return "none"


## Non-destructive analysis of the obstacle in front of body.
## Set `allow_airborne = true` to detect mid-air ledge-mantles and railed catwalks.
## Returns {"type", "height", "top_y", "wall_dist", "wall_normal", "forward", "start", "mid", "end", "collider", "airborne"}.
func probe(body: CharacterBody3D, forward: Vector3, allow_airborne: bool = false) -> Dictionary:
	var none: Dictionary = {"type": "none", "height": 0.0}
	if not is_instance_valid(body) or not body.is_inside_tree():
		return none
	var grounded: bool = body.is_on_floor()
	if not allow_airborne and not grounded:
		return none
	var f: Vector3 = Vector3(forward.x, 0.0, forward.z)
	if f.length_squared() < 0.0001:
		f = -body.global_transform.basis.z
		f.y = 0.0
	if f.length_squared() < 0.0001:
		return none
	f = f.normalized()
	var space: PhysicsDirectSpaceState3D = body.get_world_3d().direct_space_state
	if space == null:
		return none
	_exclude = [body.get_rid()]
	var origin: Vector3 = body.global_position
	var probe_dist: float = AIRBORNE_PROBE_DISTANCE if (allow_airborne and not grounded) else PROBE_DISTANCE
	var heights: Array[float] = AIRBORNE_WALL_PROBE_HEIGHTS if (allow_airborne and not grounded) else WALL_PROBE_HEIGHTS

	# 1) Find the obstacle face, recording closest wall normal & collider for oblique crossing.
	var wall_dist: float = INF
	var closest_hit_pos: Vector3 = Vector3.ZERO
	var wall_normal: Vector3 = Vector3.ZERO
	var wall_collider: Variant = null
	for h in heights:
		var from: Vector3 = origin + Vector3.UP * h
		var hit: Dictionary = _ray(space, from, from + f * probe_dist)
		if hit.is_empty():
			continue
		var hn: Vector3 = hit["normal"]
		if absf(hn.y) > 0.6:
			continue
		var hp: Vector3 = hit["position"]
		var d: float = _flat_len(hp - origin)
		if d < wall_dist:
			wall_dist = d
			closest_hit_pos = hp
			wall_normal = Vector3(hn.x, 0.0, hn.z).normalized()
			wall_collider = hit.get("collider", null)
	if wall_dist == INF:
		return none
	if _is_obstacle_displaced(wall_collider):
		return none

	# Align crossing axis perpendicular to the obstacle face on oblique approaches so barricades
	# never falsely fail VAULT_MAX_DEPTH due to diagonal traversal length.
	var cross_dir: Vector3 = f
	if wall_normal.length_squared() > 0.01 and f.dot(-wall_normal) >= 0.62:
		cross_dir = -wall_normal
		var perp_d: float = Vector3(closest_hit_pos.x - origin.x, 0.0, closest_hit_pos.z - origin.z).dot(cross_dir)
		wall_dist = clampf(perp_d, 0.15, probe_dist)

	# Reject grounded staircases directly ahead: if a 0.65 m ray travels >= 0.28 m further back than 0.36 m, it is stairs.
	if grounded:
		var stair_lo: Dictionary = _ray(space, origin + Vector3.UP * 0.36, origin + Vector3.UP * 0.36 + cross_dir * (probe_dist + 0.3))
		var stair_hi: Dictionary = _ray(space, origin + Vector3.UP * 0.65, origin + Vector3.UP * 0.65 + cross_dir * (probe_dist + 0.3))
		if not stair_lo.is_empty():
			var d_lo: float = _flat_len((stair_lo["position"] as Vector3) - origin)
			var d_hi: float = INF if stair_hi.is_empty() else _flat_len((stair_hi["position"] as Vector3) - origin)
			if d_hi >= d_lo + 0.28:
				return none

	# 2) Measure the obstacle top just behind the face (probing both thin rails at +0.06 m
	#    and full ledges at +0.20 m so thin Venator railings & gunship panels are never skipped).
	var airborne_now: bool = allow_airborne and not grounded
	var max_climb_h: float = AIRBORNE_CLIMB_MAX_HEIGHT if airborne_now else CLIMB_MAX_HEIGHT
	var top_close: Dictionary = _find_top(space, origin + cross_dir * (wall_dist + 0.06), origin.y, max_climb_h)
	var top_far: Dictionary = _find_top(space, origin + cross_dir * (wall_dist + 0.20), origin.y, max_climb_h)
	var top: Dictionary = top_far
	if not top_close.is_empty():
		if top.is_empty() or float((top_close["position"] as Vector3).y) > float((top["position"] as Vector3).y) + 0.05:
			top = top_close
	if top.is_empty():
		return none
	var top_y: float = float((top["position"] as Vector3).y)
	var height: float = top_y - origin.y
	var min_h: float = VAULT_MIN_HEIGHT_AIRBORNE if airborne_now else VAULT_MIN_HEIGHT
	if height < min_h or height > max_climb_h:
		return none
	if grounded and body.get_floor_normal().y < 0.96 and height < 0.90:
		return none

	# The face must actually end at top_y (rejects tall walls whose down-ray started inside geometry).
	var over_from: Vector3 = origin + Vector3.UP * (height + 0.14)
	var over_hit: Dictionary = _ray(space, over_from, over_from + cross_dir * (wall_dist + 0.35))
	if not over_hit.is_empty() and _flat_len((over_hit["position"] as Vector3) - origin) < wall_dist + 0.24:
		return none

	var base: Dictionary = {
		"height": height,
		"top_y": top_y,
		"wall_dist": wall_dist,
		"wall_normal": wall_normal,
		"forward": cross_dir,
		"start": origin,
		"collider": wall_collider,
		"airborne": airborne_now,
	}

	# Grounded vaults up to VAULT_MAX_HEIGHT (1.44 m); airborne Jedi can also vault over
	# Venator catwalk railings (up to 2.15 m above airborne feet) onto the deck behind them.
	var max_vault_h: float = AIRBORNE_RAIL_VAULT_MAX_HEIGHT if airborne_now else VAULT_MAX_HEIGHT
	if height <= max_vault_h:
		var vault: Dictionary = _evaluate_vault(space, origin, cross_dir, wall_dist, top_y, airborne_now)
		if not vault.is_empty():
			base.merge(vault, true)
			base["type"] = "vault"
			return base

	var climb: Dictionary = _evaluate_climb(space, origin, cross_dir, wall_dist, top_y, top["normal"] as Vector3, airborne_now)
	if not climb.is_empty():
		base.merge(climb, true)
		base["type"] = "climb"
		return base
	return none


## Advances the kinematic arc. Returns true while animating.
func step(body: CharacterBody3D, dt: float) -> bool:
	if not _active:
		return false
	if body == null or not is_instance_valid(body) or not body.is_inside_tree():
		cancel()
		return false

	_elapsed += dt
	var space: PhysicsDirectSpaceState3D = body.get_world_3d().direct_space_state

	# Mid-vault disappeared/Force-ripped obstacle guard: release cleanly instead of floating or trapping!
	if typeof(_obstacle_collider) != TYPE_NIL and _t < 0.78 and _is_obstacle_displaced(_obstacle_collider):
		var finished_rip: String = _action
		if space != null:
			_exclude = [body.get_rid()]
			if _capsule_blocked(space, body.global_position, 1.70):
				body.global_position = _find_safe_eject_pos(space, body.global_position)
		body.velocity = _forward * maxf(_exit_speed * 0.8, 2.6) + Vector3.UP * maxf(body.velocity.y, 0.4)
		_active = false
		_action = "none"
		_elapsed = 0.0
		_body = null
		_obstacle_collider = null
		action_finished.emit(finished_rip)
		return false

	var prev: Vector3 = body.global_position
	_t += dt / maxf(_duration, 0.05)
	var t: float = clampf(_t, 0.0, 1.0)
	var pos: Vector3 = _evaluate(t)
	body.global_position = pos
	if dt > 0.0:
		body.velocity = (pos - prev) / dt

	if _t >= 1.0 or _elapsed > _duration + 0.35:
		var finished: String = _action
		# Final anti-trap verification in case a prop slid into the landing spot mid-vault.
		if space != null:
			_exclude = [body.get_rid()]
			if _capsule_blocked(space, pos, 1.65):
				pos = _find_safe_eject_pos(space, pos)
				body.global_position = pos
		body.velocity = _forward * _exit_speed
		_active = false
		_action = "none"
		_elapsed = 0.0
		_body = null
		_obstacle_collider = null
		if finished == "vault":
			_dust(pos)
		action_finished.emit(finished)
		return false
	return true


# -----------------------------------------------------------------------------
# Evaluation
# -----------------------------------------------------------------------------

func _evaluate_vault(space: PhysicsDirectSpaceState3D, origin: Vector3, f: Vector3, wall_dist: float, top_y: float, airborne: bool = false) -> Dictionary:
	# Arc clearance above the obstacle.
	var top_point: Vector3 = origin + f * (wall_dist + 0.2)
	top_point.y = top_y + 0.03
	var arc_clear: float = 0.78 if airborne else VAULT_ARC_CLEARANCE
	if not _ray(space, top_point, top_point + Vector3.UP * arc_clear).is_empty():
		return {}

	# Walk across the top until the floor drops away (far edge of crate/barricade/rail).
	var far_d: float = -1.0
	var landing_y: float = origin.y
	var d: float = wall_dist + 0.22
	var max_drop: float = 1.65 if airborne else VAULT_MAX_DROP
	while d <= wall_dist + VAULT_MAX_DEPTH + 0.001:
		var sample: Vector3 = origin + f * d
		var from: Vector3 = Vector3(sample.x, top_y + 0.3, sample.z)
		var down: Dictionary = _ray(space, from, Vector3(sample.x, origin.y - max_drop - 0.4, sample.z), false)
		if down.is_empty():
			return {} # Sheer drop behind the obstacle: unsafe vault.
		var hy: float = float((down["position"] as Vector3).y)
		if hy < top_y - 0.28:
			# On airborne railed catwalks, require walkable landing deck normal.
			if airborne and (down["normal"] as Vector3).y < CLIMB_MIN_NORMAL_Y:
				return {}
			far_d = d
			landing_y = hy
			break
		d += 0.15
	if far_d < 0.0:
		return {} # Too deep to clear: let the climb/mantle evaluation decide.
	if landing_y < origin.y - max_drop:
		return {}
	# On airborne rail vaults (e.g. Venator 1.05 m catwalk rail), require deck behind rail to be near/above feet.
	if airborne and top_y - origin.y > VAULT_MAX_HEIGHT:
		if landing_y < origin.y - 0.45 or top_y - landing_y > 1.35:
			return {}

	# >= 0.75 m clear landing room at floor level behind the obstacle.
	var room_from: Vector3 = origin + f * (far_d + 0.02)
	room_from.y = landing_y + 0.35
	if not _ray(space, room_from, room_from + f * VAULT_LANDING_ROOM).is_empty():
		return {}
	var landing: Vector3 = origin + f * (far_d + 0.42)
	landing.y = landing_y
	if _capsule_blocked(space, landing, 1.7):
		return {}
	var mid: Vector3 = origin + f * ((wall_dist + far_d) * 0.5)
	mid.y = top_y + 0.12
	return {"mid": mid, "end": landing, "landing_y": landing_y, "depth": maxf(far_d - wall_dist, 0.15)}


func _evaluate_climb(space: PhysicsDirectSpaceState3D, origin: Vector3, f: Vector3, wall_dist: float, top_y: float, top_normal: Vector3, airborne: bool = false) -> Dictionary:
	var landing: Vector3 = origin + f * (wall_dist + 0.45)
	var down_bottom: float = top_y - (1.35 if airborne else 0.32)
	var down: Dictionary = _ray(space, Vector3(landing.x, top_y + 0.5, landing.z), Vector3(landing.x, down_bottom, landing.z), false)
	if down.is_empty():
		return {}
	if (down["normal"] as Vector3).y <= CLIMB_MIN_NORMAL_Y:
		return {}
	var land_y: float = float((down["position"] as Vector3).y)
	var is_railed_deck: bool = false
	if absf(land_y - top_y) > 0.22:
		# Support mantling over a balcony/catwalk railing (0.22..1.25 m above the walkable deck behind it).
		if airborne and top_y > land_y and (top_y - land_y) <= 1.28 and land_y >= origin.y - 0.45:
			is_railed_deck = true
		else:
			return {}
	elif top_normal.y <= CLIMB_MIN_NORMAL_Y:
		return {}
	landing.y = land_y

	# Headroom on top of the obstacle/deck.
	if not _ray(space, landing + Vector3.UP * 0.05, landing + Vector3.UP * CLIMB_HEADROOM).is_empty():
		return {}
	if _capsule_blocked(space, landing, CLIMB_HEADROOM):
		return {}

	# Clearance over rail top when mantling a railed catwalk.
	var apex_y: float = top_y if is_railed_deck else land_y
	if is_railed_deck:
		var rail_pt: Vector3 = origin + f * (wall_dist + 0.14)
		rail_pt.y = top_y + 0.05
		if not _ray(space, rail_pt, rail_pt + Vector3.UP * 0.78).is_empty():
			return {}

	# Rise path while hugging the face.
	var hang: Vector3 = origin + f * maxf(wall_dist - 0.36, 0.0)
	var rise_from: Vector3 = Vector3(hang.x, origin.y + 1.65, hang.z)
	var rise_to: Vector3 = Vector3(hang.x, apex_y + 1.55, hang.z)
	if rise_to.y > rise_from.y and not _ray(space, rise_from, rise_to).is_empty():
		return {}
	var mid: Vector3 = Vector3(hang.x, apex_y + (0.12 if is_railed_deck else 0.04), hang.z)
	return {"mid": mid, "end": landing, "landing_y": land_y, "depth": 0.0, "railed": is_railed_deck}


func _find_top(space: PhysicsDirectSpaceState3D, at: Vector3, floor_y: float, max_h: float = CLIMB_MAX_HEIGHT) -> Dictionary:
	var start_y: float = floor_y + max_h + 0.35
	var hit: Dictionary = {}
	for _i in 3:
		hit = _ray(space, Vector3(at.x, start_y, at.z), Vector3(at.x, floor_y + 0.1, at.z), false)
		if hit.is_empty():
			return {}
		var hy: float = float((hit["position"] as Vector3).y)
		if hy - floor_y <= max_h:
			return hit
		start_y = hy - 0.05 # Skip an overhang/ceiling slab and look below it.
	return {}


func _begin(body: CharacterBody3D, info: Dictionary) -> void:
	if not is_instance_valid(body):
		return
	_info = info.duplicate()
	_body = body
	_obstacle_collider = info.get("collider", null)
	_action = str(info["type"])
	_forward = (info["forward"] as Vector3).normalized()
	_p_start = body.global_position
	_p_mid = info["mid"]
	_p_end = info["end"]

	# Capture pre-vault horizontal momentum BEFORE zeroing velocity for the kinematic arc!
	var entry_hvel: Vector3 = Vector3(body.velocity.x, 0.0, body.velocity.z)
	var entry_speed: float = entry_hvel.length()
	var entry_fwd_speed: float = maxf(0.0, entry_hvel.dot(_forward))
	var carry_speed: float = maxf(entry_speed, entry_fwd_speed)

	if _action == "vault":
		var depth: float = clampf(float(info.get("depth", 0.6)), 0.20, VAULT_MAX_DEPTH)
		var speed_k: float = clampf((carry_speed - 2.0) / 4.2, 0.0, 1.0)
		var depth_k: float = clampf((depth - 0.35) / 1.0, 0.0, 1.0)
		_duration = clampf(lerpf(0.44, 0.32, speed_k) + depth_k * 0.05, 0.30, 0.48)
		_exit_speed = maxf(VAULT_EXIT_SPEED, clampf(carry_speed, VAULT_EXIT_SPEED, VAULT_MAX_EXIT_SPEED))
	else:
		var h_climb: float = clampf(float(info.get("height", 1.6)), 0.4, CLIMB_MAX_HEIGHT)
		var airborne_mantle: bool = bool(info.get("airborne", false))
		if airborne_mantle:
			_duration = clampf(lerpf(0.32, 0.46, clampf(h_climb / CLIMB_MAX_HEIGHT, 0.0, 1.0)), 0.30, 0.48)
			_exit_speed = clampf(maxf(CLIMB_EXIT_SPEED, carry_speed * 0.85), CLIMB_EXIT_SPEED, CLIMB_MAX_EXIT_SPEED)
		else:
			_duration = clampf(lerpf(0.48, CLIMB_DURATION, clampf((h_climb - 0.8) / 1.55, 0.0, 1.0)), 0.46, CLIMB_DURATION)
			_exit_speed = clampf(maxf(CLIMB_EXIT_SPEED, carry_speed * 0.65), CLIMB_EXIT_SPEED, CLIMB_MAX_EXIT_SPEED)

	_info["duration"] = _duration
	_info["exit_speed"] = _exit_speed
	_t = 0.0
	_elapsed = 0.0
	_active = true
	body.velocity = Vector3.ZERO
	_dust(_p_start + _forward * float(info.get("wall_dist", 0.5)))
	_play_vault_sfx(_p_start + Vector3.UP)
	action_started.emit(_action, _info)


func _evaluate(t: float) -> Vector3:
	if _action == "vault":
		# Quadratic Bezier forced through the apex at t = 0.5, with slight ease-in-out.
		var s: float = t * t * (3.0 - 2.0 * t) * 0.35 + t * 0.65
		var ctrl: Vector3 = _p_mid * 2.0 - (_p_start + _p_end) * 0.5
		var a: Vector3 = _p_start.lerp(ctrl, s)
		var b: Vector3 = ctrl.lerp(_p_end, s)
		return a.lerp(b, s)
	# Climb: hug + rise (0..0.55), then roll forward onto the top (0.55..1).
	if t < 0.55:
		var k: float = t / 0.55
		var horiz: Vector3 = _p_start.lerp(_p_mid, clampf(k * 1.8, 0.0, 1.0))
		var rise: float = 1.0 - pow(1.0 - k, 2.2)
		return Vector3(horiz.x, lerpf(_p_start.y, _p_mid.y, rise), horiz.z)
	var k2: float = (t - 0.55) / 0.45
	var e: float = k2 * k2 * (3.0 - 2.0 * k2)
	var p: Vector3 = _p_mid.lerp(_p_end, e)
	p.y = lerpf(_p_mid.y, _p_end.y, e) + sin(k2 * PI) * 0.06
	return p


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------

func _is_obstacle_displaced(col: Variant) -> bool:
	if typeof(col) == TYPE_NIL:
		return false
	if not is_instance_valid(col):
		return true
	var obj: Object = col as Object
	if obj == null:
		return false
	if ("is_force_grabbed" in obj and obj.get("is_force_grabbed") == true) \
		or ("is_shattered" in obj and obj.get("is_shattered") == true) \
		or ("is_exploded" in obj and obj.get("is_exploded") == true):
		return true
	if obj is RigidBody3D:
		var rb: RigidBody3D = obj as RigidBody3D
		if rb.linear_velocity.length_squared() > OBSTACLE_RIP_SPEED * OBSTACLE_RIP_SPEED:
			return true
	return false


func _find_safe_eject_pos(space: PhysicsDirectSpaceState3D, current_pos: Vector3) -> Vector3:
	var right: Vector3 = Vector3.UP.cross(_forward).normalized()
	var candidates: Array[Vector3] = [
		_p_end,
		_p_start,
		_p_mid + Vector3.UP * 0.16,
		current_pos + Vector3.UP * 0.45,
		_p_end + _forward * 0.45,
		_p_start - _forward * 0.45,
		current_pos + right * 0.50,
		current_pos - right * 0.50,
	]
	for cand in candidates:
		if not _capsule_blocked(space, cand, 1.70):
			return cand
	return _p_start + Vector3.UP * 0.35


func _capsule_blocked(space: PhysicsDirectSpaceState3D, feet: Vector3, height: float) -> bool:
	if _capsule_shape == null:
		_capsule_shape = CapsuleShape3D.new()
		_capsule_shape.radius = BODY_RADIUS
	if _capsule_query == null:
		_capsule_query = PhysicsShapeQueryParameters3D.new()
		_capsule_query.shape = _capsule_shape
		_capsule_query.collision_mask = COLLISION_MASK
		_capsule_query.margin = 0.01
	_capsule_shape.height = maxf(height, BODY_RADIUS * 2.0 + 0.02)
	_capsule_query.transform = Transform3D(Basis.IDENTITY, feet + Vector3.UP * (_capsule_shape.height * 0.5 + 0.04))
	_capsule_query.exclude = _exclude
	return not space.intersect_shape(_capsule_query, 1).is_empty()


func _ray(space: PhysicsDirectSpaceState3D, from: Vector3, to: Vector3, back_faces: bool = true) -> Dictionary:
	if _ray_query == null:
		_ray_query = PhysicsRayQueryParameters3D.new()
		_ray_query.collision_mask = COLLISION_MASK
		_ray_query.collide_with_areas = false
		_ray_query.collide_with_bodies = true
	_ray_query.from = from
	_ray_query.to = to
	_ray_query.exclude = _exclude
	_ray_query.hit_back_faces = back_faces
	return space.intersect_ray(_ray_query)


func _play_vault_sfx(world_pos: Vector3) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var am: Node = get_node_or_null("/root/AudioManager")
	if am != null and am.has_method("play_3d"):
		am.call("play_3d", "vault_climb", world_pos, -3.0)


func _dust(pos: Vector3) -> void:
	var vm: Node = get_node_or_null("/root/VfxManager")
	if vm != null and vm.has_method("spawn_spark_burst"):
		vm.call("spawn_spark_burst", pos + Vector3.UP * 0.1, DUST_COLOR, 10)


static func _flat_len(v: Vector3) -> float:
	return Vector2(v.x, v.z).length()
