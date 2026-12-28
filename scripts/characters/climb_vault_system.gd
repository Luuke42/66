class_name ClimbVaultSystem
extends Node
## Context-sensitive vault / climb (mantle) system for 501st Clone Troopers.
##
## Probes the obstacle directly in front of the trooper (1.25 m, mask World|PhysicsProp):
##   - "vault": obstacle top 0.40 m .. 1.32 m AND >= 0.75 m free landing room at floor level
##              behind it. Kinematic arc over the obstacle in 0.42 s (trooper_vault_low).
##   - "climb": obstacle top 1.32 m .. 2.35 m (e.g. 2 m republic_crate_tall, balcony step)
##              AND a walkable top (normal.y > 0.75) with >= 1.6 m headroom. Kinematic mantle
##              up onto the surface in 0.68 s (trooper_climb_high).
##              Vault-height obstacles that are too deep to clear (low platforms/ledges) also
##              mantle via "climb" when their top is walkable.
##   - "none":  nothing usable. try_start() performs a modest tactical hop (4.2 m/s) when grounded.

signal action_started(action_type: String, info: Dictionary)
signal action_finished(action_type: String)

const COLLISION_MASK := 1 | 4
const PROBE_DISTANCE := 1.25
const VAULT_MIN_HEIGHT := 0.55
const VAULT_MAX_HEIGHT := 1.32
const CLIMB_MAX_HEIGHT := 2.35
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
const CLIMB_EXIT_SPEED := 0.6
const BODY_RADIUS := 0.32
const WALL_PROBE_HEIGHTS: Array[float] = [0.22, 0.5, 0.82]
const DUST_COLOR := Color(0.62, 0.56, 0.48)

var _active: bool = false
var _action: String = "none"
var _t: float = 0.0
var _duration: float = 0.5
var _forward: Vector3 = Vector3.FORWARD
var _p_start: Vector3
var _p_mid: Vector3
var _p_end: Vector3
var _info: Dictionary = {}
var _exclude: Array[RID] = []


func is_active() -> bool:
	return _active


func get_action_type() -> String:
	return _action if _active else "none"


## Normalized 0..1 progress of the current vault/climb.
func get_progress() -> float:
	return clampf(_t, 0.0, 1.0) if _active else 0.0


func get_duration() -> float:
	return _duration


func cancel(body: CharacterBody3D = null) -> void:
	if not _active:
		return
	# P1-31: Before restoring collision, ensure body isn't trapped inside the obstacle.
	if body != null and is_instance_valid(body) and body.is_inside_tree():
		var space := body.get_world_3d().direct_space_state
		if space != null:
			_exclude = [body.get_rid()]
			if _capsule_blocked(space, body.global_position, 1.75):
				if not _capsule_blocked(space, _p_end, 1.75):
					body.global_position = _p_end
				elif not _capsule_blocked(space, _p_start, 1.75):
					body.global_position = _p_start
	var finished := _action
	_active = false
	_action = "none"
	action_finished.emit(finished)


## Starts a vault/climb when possible; otherwise hops (if allow_hop and grounded).
## Returns "vault", "climb" or "none".
func try_start(body: CharacterBody3D, forward: Vector3, allow_hop: bool = true) -> String:
	if body == null or _active:
		return "none"
	if not body.is_on_floor():
		return "none"
	var info := probe(body, forward)
	var type: String = info.get("type", "none")
	if type == "vault" or type == "climb":
		_begin(body, info)
		return type
	if allow_hop:
		body.velocity.y = HOP_VELOCITY
	return "none"


## Non-destructive analysis of the obstacle in front of body.
## Returns {"type", "height", "top_y", "wall_dist", "forward", "start", "mid", "end"}.
func probe(body: CharacterBody3D, forward: Vector3) -> Dictionary:
	var none := {"type": "none", "height": 0.0}
	if body == null or not body.is_inside_tree():
		return none
	var f := Vector3(forward.x, 0.0, forward.z)
	if f.length_squared() < 0.0001:
		f = -body.global_transform.basis.z
		f.y = 0.0
	if f.length_squared() < 0.0001:
		return none
	f = f.normalized()
	var space := body.get_world_3d().direct_space_state
	_exclude = [body.get_rid()]
	var origin := body.global_position

	# 1) Find the obstacle face.
	var wall_dist := INF
	for h in WALL_PROBE_HEIGHTS:
		var from := origin + Vector3.UP * h
		var hit := _ray(space, from, from + f * PROBE_DISTANCE)
		if hit.is_empty() or absf((hit["normal"] as Vector3).y) > 0.6:
			continue
		var d := _flat_len((hit["position"] as Vector3) - origin)
		wall_dist = minf(wall_dist, d)
	if wall_dist == INF:
		return none

	# Reject staircases directly ahead: if a 0.65m ray travels >= 0.28m further back than a 0.36m ray, it is a stair flight.
	var stair_lo := _ray(space, origin + Vector3.UP * 0.36, origin + Vector3.UP * 0.36 + f * (PROBE_DISTANCE + 0.3))
	var stair_hi := _ray(space, origin + Vector3.UP * 0.65, origin + Vector3.UP * 0.65 + f * (PROBE_DISTANCE + 0.3))
	if not stair_lo.is_empty():
		var d_lo := _flat_len((stair_lo["position"] as Vector3) - origin)
		var d_hi := INF if stair_hi.is_empty() else _flat_len((stair_hi["position"] as Vector3) - origin)
		if d_hi >= d_lo + 0.28:
			return none

	# 2) Measure the obstacle top just behind the face.
	var top := _find_top(space, origin + f * (wall_dist + 0.2), origin.y)
	if top.is_empty():
		return none
	var top_y: float = top["position"].y
	var height := top_y - origin.y
	if height < VAULT_MIN_HEIGHT or height > CLIMB_MAX_HEIGHT:
		return none
	if body.is_on_floor() and body.get_floor_normal().y < 0.96 and height < 0.90:
		return none
	# The face must actually end at top_y (rejects walls whose down-ray started inside geometry).
	var over_from := origin + Vector3.UP * (height + 0.12)
	var over_hit := _ray(space, over_from, over_from + f * (wall_dist + 0.35))
	if not over_hit.is_empty() and _flat_len((over_hit["position"] as Vector3) - origin) < wall_dist + 0.25:
		return none

	var base := {"height": height, "top_y": top_y, "wall_dist": wall_dist, "forward": f, "start": origin}
	if height <= VAULT_MAX_HEIGHT:
		var vault := _evaluate_vault(space, origin, f, wall_dist, top_y)
		if not vault.is_empty():
			base.merge(vault, true)
			base["type"] = "vault"
			return base
	var climb := _evaluate_climb(space, origin, f, wall_dist, top_y, top["normal"])
	if not climb.is_empty():
		base.merge(climb, true)
		base["type"] = "climb"
		return base
	return none


## Advances the kinematic arc. Returns true while animating.
func step(body: CharacterBody3D, dt: float) -> bool:
	if not _active:
		return false
	if body == null or not is_instance_valid(body):
		cancel()
		return false
	var prev := body.global_position
	_t += dt / _duration
	var t := clampf(_t, 0.0, 1.0)
	var pos := _evaluate(t)
	body.global_position = pos
	if dt > 0.0:
		body.velocity = (pos - prev) / dt
	if _t >= 1.0:
		var finished := _action
		body.velocity = _forward * (VAULT_EXIT_SPEED if finished == "vault" else CLIMB_EXIT_SPEED)
		_active = false
		_action = "none"
		if finished == "vault":
			_dust(pos)
		action_finished.emit(finished)
		return false
	return true


# -----------------------------------------------------------------------------
# Evaluation
# -----------------------------------------------------------------------------

func _evaluate_vault(space: PhysicsDirectSpaceState3D, origin: Vector3, f: Vector3, wall_dist: float, top_y: float) -> Dictionary:
	# Arc clearance above the obstacle.
	var top_point := origin + f * (wall_dist + 0.2)
	top_point.y = top_y + 0.03
	if not _ray(space, top_point, top_point + Vector3.UP * VAULT_ARC_CLEARANCE).is_empty():
		return {}
	# Walk across the top until the floor drops away (far edge).
	var far_d := -1.0
	var landing_y := origin.y
	var d := wall_dist + 0.3
	while d <= wall_dist + VAULT_MAX_DEPTH + 0.001:
		var sample := origin + f * d
		var from := Vector3(sample.x, top_y + 0.3, sample.z)
		var down := _ray(space, from, Vector3(sample.x, origin.y - VAULT_MAX_DROP - 0.4, sample.z), false)
		if down.is_empty():
			return {} # Sheer drop behind the obstacle: unsafe vault.
		var hy: float = down["position"].y
		if hy < top_y - 0.3:
			far_d = d
			landing_y = hy
			break
		d += 0.15
	if far_d < 0.0:
		return {} # Too deep to clear: let the climb/mantle evaluation decide.
	if landing_y < origin.y - VAULT_MAX_DROP:
		return {}
	# >= 0.75 m clear landing room at floor level behind the obstacle.
	var room_from := origin + f * (far_d - 0.1)
	room_from.y = landing_y + 0.35
	if not _ray(space, room_from, room_from + f * (VAULT_LANDING_ROOM + 0.1)).is_empty():
		return {}
	var landing := origin + f * (far_d + 0.42)
	landing.y = landing_y
	if _capsule_blocked(space, landing, 1.7):
		return {}
	var mid := origin + f * ((wall_dist + far_d) * 0.5)
	mid.y = top_y + 0.1
	return {"mid": mid, "end": landing, "landing_y": landing_y, "depth": far_d - wall_dist}


func _evaluate_climb(space: PhysicsDirectSpaceState3D, origin: Vector3, f: Vector3, wall_dist: float, top_y: float, top_normal: Vector3) -> Dictionary:
	if top_normal.y <= CLIMB_MIN_NORMAL_Y:
		return {}
	var landing := origin + f * (wall_dist + 0.45)
	var down := _ray(space, Vector3(landing.x, top_y + 0.5, landing.z), Vector3(landing.x, top_y - 0.3, landing.z), false)
	if down.is_empty():
		return {}
	if (down["normal"] as Vector3).y <= CLIMB_MIN_NORMAL_Y:
		return {}
	var land_y: float = down["position"].y
	if absf(land_y - top_y) > 0.2:
		return {}
	landing.y = land_y
	# Headroom on top of the obstacle.
	if not _ray(space, landing + Vector3.UP * 0.05, landing + Vector3.UP * CLIMB_HEADROOM).is_empty():
		return {}
	if _capsule_blocked(space, landing, CLIMB_HEADROOM):
		return {}
	# Rise path while hugging the face.
	var hang := origin + f * maxf(wall_dist - 0.36, 0.0)
	var rise_from := Vector3(hang.x, origin.y + 1.7, hang.z)
	var rise_to := Vector3(hang.x, land_y + 1.65, hang.z)
	if rise_to.y > rise_from.y and not _ray(space, rise_from, rise_to).is_empty():
		return {}
	var mid := Vector3(hang.x, land_y + 0.04, hang.z)
	return {"mid": mid, "end": landing, "landing_y": land_y, "depth": 0.0}


func _find_top(space: PhysicsDirectSpaceState3D, at: Vector3, floor_y: float) -> Dictionary:
	var start_y := floor_y + CLIMB_MAX_HEIGHT + 0.35
	var hit := {}
	for i in 3:
		hit = _ray(space, Vector3(at.x, start_y, at.z), Vector3(at.x, floor_y + 0.1, at.z), false)
		if hit.is_empty():
			return {}
		var hy: float = hit["position"].y
		if hy - floor_y <= CLIMB_MAX_HEIGHT:
			return hit
		start_y = hy - 0.05 # Skip an overhang/ceiling slab and look below it.
	return {}


func _begin(body: CharacterBody3D, info: Dictionary) -> void:
	_info = info
	_action = str(info["type"])
	_forward = info["forward"]
	_p_start = body.global_position
	_p_mid = info["mid"]
	_p_end = info["end"]
	_duration = VAULT_DURATION if _action == "vault" else CLIMB_DURATION
	_t = 0.0
	_active = true
	body.velocity = Vector3.ZERO
	_dust(_p_start + _forward * float(info.get("wall_dist", 0.5)))
	AudioManager.play_3d("vault_climb", _p_start + Vector3.UP, -3.0)
	action_started.emit(_action, info)


func _evaluate(t: float) -> Vector3:
	if _action == "vault":
		# Quadratic Bezier forced through the apex at t = 0.5, with slight ease-in-out.
		var s := t * t * (3.0 - 2.0 * t) * 0.35 + t * 0.65
		var ctrl := _p_mid * 2.0 - (_p_start + _p_end) * 0.5
		var a := _p_start.lerp(ctrl, s)
		var b := ctrl.lerp(_p_end, s)
		return a.lerp(b, s)
	# Climb: hug + rise (0..0.55), then roll forward onto the top (0.55..1).
	if t < 0.55:
		var k := t / 0.55
		var horiz := _p_start.lerp(_p_mid, clampf(k * 1.8, 0.0, 1.0))
		var rise := 1.0 - pow(1.0 - k, 2.2)
		return Vector3(horiz.x, lerpf(_p_start.y, _p_mid.y, rise), horiz.z)
	var k2 := (t - 0.55) / 0.45
	var e := k2 * k2 * (3.0 - 2.0 * k2)
	var p := _p_mid.lerp(_p_end, e)
	p.y = lerpf(_p_mid.y, _p_end.y, e) + sin(k2 * PI) * 0.06
	return p


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------

func _capsule_blocked(space: PhysicsDirectSpaceState3D, feet: Vector3, height: float) -> bool:
	var shape := CapsuleShape3D.new()
	shape.radius = BODY_RADIUS
	shape.height = maxf(height, BODY_RADIUS * 2.0 + 0.01)
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = shape
	q.transform = Transform3D(Basis.IDENTITY, feet + Vector3.UP * (shape.height * 0.5 + 0.04))
	q.collision_mask = COLLISION_MASK
	q.exclude = _exclude
	q.margin = 0.01
	return not space.intersect_shape(q, 1).is_empty()


func _ray(space: PhysicsDirectSpaceState3D, from: Vector3, to: Vector3, back_faces: bool = true) -> Dictionary:
	var q := PhysicsRayQueryParameters3D.create(from, to, COLLISION_MASK, _exclude)
	q.collide_with_areas = false
	q.hit_back_faces = back_faces
	return space.intersect_ray(q)


func _dust(pos: Vector3) -> void:
	VfxManager.spawn_spark_burst(pos + Vector3.UP * 0.1, DUST_COLOR, 10)


static func _flat_len(v: Vector3) -> float:
	return Vector2(v.x, v.z).length()
