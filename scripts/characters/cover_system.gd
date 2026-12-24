class_name CoverSystem
extends Node
## The Division-style cover controller for 501st Clone Troopers.
##
## Detection uses multi-height PhysicsDirectSpaceState3D raycasts against World (layer 1)
## and PhysicsProp (layer 3) geometry:
##   - "low"  cover: obstacle top between 0.60 m and 1.40 m (waist blocked, head clear).
##   - "high" cover: obstacle top above 1.40 m (waist AND head blocked).
##   - "none": nothing usable within 2.4 m.
##
## While locked to cover the system keeps the trooper glued 0.42 m off the surface,
## lets him shimmy laterally along the cover tangent at 2.6 m/s, refuses to walk him past
## the cover corner, and produces pop-up (low) or edge-lean (high) peeks while aiming.

signal cover_entered(info: Dictionary)
signal cover_exited(reason: String)
signal peek_changed(peek_state: String)

const COLLISION_MASK := 1 | 4
const PROBE_RADIUS := 2.4
const PROBE_DIRECTIONS := 8
const KNEE_HEIGHT := 0.62
const WAIST_HEIGHT := 0.85
const HEAD_HEIGHT := 1.55
const LOW_COVER_MIN := 0.60
const LOW_COVER_MAX := 1.40
const SURFACE_OFFSET := 0.42
const SHIMMY_SPEED := 2.15
const SHIMMY_ACCEL := 10.5
const SNAP_GAIN := 7.5
const SNAP_MAX_SPEED := 4.2
const EDGE_LOOKAHEAD := 0.34
const EDGE_SCAN_MAX := 1.1
const EDGE_SCAN_STEP := 0.12
const PEEK_EDGE_MARGIN := 0.38
const DETACH_BACK_INPUT := 0.75
const DETACH_BACK_TIME := 0.2
const MAX_NORMAL_Y := 0.55
const LOST_COVER_GRACE := 0.18
const APPROACH_SPEED := 5.4

var in_cover: bool = false
var cover_type: String = "none"
## Point on the cover surface at the trooper's floor height.
var cover_point: Vector3 = Vector3.ZERO
## Horizontal surface normal pointing out of the obstacle toward the trooper.
var cover_normal: Vector3 = Vector3.FORWARD
## Horizontal tangent: the trooper's right-hand side while facing the cover surface.
var cover_tangent: Vector3 = Vector3.RIGHT
var cover_height: float = 0.0
var cover_collider: Object = null
## "none", "top_peek", "left_peek", "right_peek".
var peek_state: String = "none"
## 0..1 smoothed peek amount, useful for animation/camera blending.
var peek_blend: float = 0.0
var at_left_edge: bool = false
var at_right_edge: bool = false
var left_edge_distance: float = INF
var right_edge_distance: float = INF
## Last lateral shimmy direction (-1 left, +1 right). Used to pick the lean side.
var last_lateral_sign: float = 1.0

var _back_timer: float = 0.0
var _lost_timer: float = 0.0
var _lean_side: float = 0.0
## Un-leaned position along the cover; probes run from here while stepping out of high cover.
var _anchor: Vector3 = Vector3.ZERO
var _returning_from_lean: bool = false
var _approaching: bool = false
var _approach_timer: float = 0.0
var _cur_lateral_vel: Vector3 = Vector3.ZERO
var _lean_smooth: Vector3 = Vector3.ZERO
var _exclude: Array[RID] = []


# -----------------------------------------------------------------------------
# Detection
# -----------------------------------------------------------------------------

## Scans 8 radial directions (forward aim direction first) for usable cover within 2.4 m.
## Returns {"type", "point", "normal", "tangent", "height", "distance", "collider", "direction"}.
func probe_cover(body: CharacterBody3D, forward: Vector3) -> Dictionary:
	var result := _empty_info()
	if body == null or not body.is_inside_tree():
		return result
	var space := body.get_world_3d().direct_space_state
	_exclude = [body.get_rid()]
	var fwd := _flat(forward)
	if fwd == Vector3.ZERO:
		fwd = _flat(-body.global_transform.basis.z)
	if fwd == Vector3.ZERO:
		fwd = Vector3.FORWARD
	var origin := body.global_position
	var best_score := INF
	# Preference order: forward, +/-22.5, +/-45, +/-90, +/-135, back for crisp pillar/prop acquisition.
	var offsets: Array[float] = [0.0, 22.5, -22.5, 45.0, -45.0, 90.0, -90.0, 135.0, -135.0, 180.0]
	for i in offsets.size():
		var dir := fwd.rotated(Vector3.UP, deg_to_rad(offsets[i])).normalized()
		var candidate := _probe_direction(space, origin, dir)
		if candidate["type"] == "none":
			continue
		# Distance cost with a strong bias toward the aim direction.
		var alignment := dir.dot(fwd)
		var score: float = float(candidate["distance"]) - alignment * 1.15
		if candidate["type"] == "high":
			score -= 0.05
		if score < best_score:
			best_score = score
			result = candidate
	return result


func _probe_direction(space: PhysicsDirectSpaceState3D, origin: Vector3, dir: Vector3) -> Dictionary:
	var info := _empty_info()
	var hit := _ray(space, origin + Vector3.UP * WAIST_HEIGHT, origin + Vector3.UP * WAIST_HEIGHT + dir * PROBE_RADIUS)
	if hit.is_empty():
		# Catch short crates/railings between 0.60 m and 0.85 m.
		hit = _ray(space, origin + Vector3.UP * KNEE_HEIGHT, origin + Vector3.UP * KNEE_HEIGHT + dir * PROBE_RADIUS)
	if hit.is_empty():
		return info
	var n: Vector3 = hit["normal"]
	if absf(n.y) > MAX_NORMAL_Y:
		return info
	var normal := _flat(n)
	if normal == Vector3.ZERO:
		return info
	var hit_pos: Vector3 = hit["position"]
	var dist := _flat(hit_pos - origin).length()
	# Head-height probe along the same bearing, slightly past the surface.
	var head_from := origin + Vector3.UP * HEAD_HEIGHT
	var head_hit := _ray(space, head_from, head_from + dir * (dist + 0.4))
	var head_blocked := not head_hit.is_empty()
	var height := _measure_height(space, hit_pos, normal, origin.y)
	var type := "none"
	if head_blocked or height > LOW_COVER_MAX:
		type = "high"
		if not head_blocked:
			height = maxf(height, LOW_COVER_MAX + 0.01)
		elif height < LOW_COVER_MAX:
			height = HEAD_HEIGHT
	elif height >= LOW_COVER_MIN:
		type = "low"
	if type == "none":
		return info
	info["type"] = type
	info["point"] = Vector3(hit_pos.x, origin.y, hit_pos.z)
	info["normal"] = normal
	info["tangent"] = Vector3.UP.cross(normal).normalized()
	info["height"] = height
	info["distance"] = dist
	info["collider"] = hit.get("collider")
	info["direction"] = dir
	return info


## Down-ray just behind the struck face to measure obstacle height above the floor.
func _measure_height(space: PhysicsDirectSpaceState3D, hit_pos: Vector3, normal: Vector3, floor_y: float) -> float:
	var inside := hit_pos - normal * 0.12
	var top := Vector3(inside.x, floor_y + LOW_COVER_MAX + 0.45, inside.z)
	var bottom := Vector3(inside.x, floor_y + 0.05, inside.z)
	var down := _ray(space, top, bottom, false)
	if down.is_empty():
		# Ray started inside a tall solid: treat as taller than the probe window.
		return LOW_COVER_MAX + 0.45
	return float(down["position"].y) - floor_y


# -----------------------------------------------------------------------------
# Lock / unlock
# -----------------------------------------------------------------------------

func enter_cover(info: Dictionary) -> bool:
	if info.is_empty() or str(info.get("type", "none")) == "none":
		return false
	in_cover = true
	cover_type = str(info["type"])
	cover_point = info["point"]
	cover_normal = (info["normal"] as Vector3).normalized()
	cover_tangent = Vector3.UP.cross(cover_normal).normalized()
	cover_height = float(info.get("height", 1.0))
	cover_collider = info.get("collider")
	_anchor = cover_point + cover_normal * SURFACE_OFFSET
	_returning_from_lean = false
	_approaching = true
	_approach_timer = 0.0
	peek_state = "none"
	peek_blend = 0.0
	_back_timer = 0.0
	_lost_timer = 0.0
	_lean_side = 0.0
	_cur_lateral_vel = Vector3.ZERO
	_lean_smooth = Vector3.ZERO
	cover_entered.emit(info)
	return true


func exit_cover(reason: String = "manual") -> void:
	if not in_cover:
		return
	in_cover = false
	cover_type = "none"
	cover_collider = null
	_set_peek("none")
	peek_blend = 0.0
	_back_timer = 0.0
	at_left_edge = false
	at_right_edge = false
	cover_exited.emit(reason)


func is_in_cover() -> bool:
	return in_cover


func get_cover_type() -> String:
	return cover_type


func is_peeking() -> bool:
	return peek_state != "none"


# -----------------------------------------------------------------------------
# Per-frame update
# -----------------------------------------------------------------------------

## move_input: x = right (+), y = back (+) as produced by Input.get_vector(left, right, forward, back).
## view_forward (optional): camera forward, used to map screen-right onto the cover tangent.
## Returns {"active", "detach", "velocity", "type", "peek", "peek_blend", "stance", "face_dir",
##          "lateral", "at_left_edge", "at_right_edge", "normal", "tangent", "lean_offset"}.
func update_cover(body: CharacterBody3D, move_input: Vector2, is_aiming: bool, dt: float, view_forward: Vector3 = Vector3.ZERO) -> Dictionary:
	if not in_cover or body == null or not body.is_inside_tree():
		return {"active": false, "detach": false, "velocity": Vector3.ZERO}
	var space := body.get_world_3d().direct_space_state
	_exclude = [body.get_rid()]

	# 0) Slide into cover (up to 2.4 m away) before the surface lock engages.
	if _approaching:
		_approach_timer += dt
		var goal := cover_point + cover_normal * SURFACE_OFFSET
		var to_goal := goal - body.global_position
		to_goal.y = 0.0
		if to_goal.length() <= 0.16 or _approach_timer > 1.15:
			_approaching = false
			_anchor = body.global_position
			if to_goal.length() > 0.95:
				exit_cover("blocked_approach")
				return {"active": false, "detach": true, "velocity": Vector3.ZERO}
		else:
			var approach_vel := to_goal.normalized() * minf(APPROACH_SPEED, to_goal.length() * 14.0)
			return {
				"active": true, "detach": false, "approaching": true,
				"velocity": approach_vel, "type": cover_type, "peek": "none", "peek_blend": 0.0,
				"stance": "crouch" if cover_type == "low" else "stand",
				"face_dir": -cover_normal, "lateral": 0.0,
				"at_left_edge": false, "at_right_edge": false,
				"normal": cover_normal, "tangent": cover_tangent,
				"lean_offset": Vector3.ZERO, "height": cover_height,
			}

	var leaning := peek_state == "left_peek" or peek_state == "right_peek"
	if leaning:
		_returning_from_lean = true
	elif _returning_from_lean:
		var back := body.global_position - _anchor
		back.y = 0.0
		if back.length() < 0.1:
			_returning_from_lean = false
	if not leaning and not _returning_from_lean:
		_anchor = body.global_position
	var pos := Vector3(_anchor.x, body.global_position.y, _anchor.z)

	# 1) Detach by pulling straight back for 0.2 s.
	if move_input.y > DETACH_BACK_INPUT and absf(move_input.x) < 0.6:
		_back_timer += dt
		if _back_timer >= DETACH_BACK_TIME:
			exit_cover("pull_back")
			return {"active": false, "detach": true, "velocity": Vector3.ZERO}
	else:
		_back_timer = 0.0

	# 2) Re-acquire the surface under the trooper (handles moving props and curved walls).
	var probe_h := KNEE_HEIGHT if cover_type == "low" else WAIST_HEIGHT
	var surface := _surface_at(space, pos, probe_h)
	if surface.is_empty():
		_lost_timer += dt
		if _lost_timer > LOST_COVER_GRACE:
			exit_cover("lost_surface")
			return {"active": false, "detach": true, "velocity": Vector3.ZERO}
	else:
		_lost_timer = 0.0
		var n := _flat(surface["normal"])
		if n != Vector3.ZERO:
			cover_normal = cover_normal.slerp(n, 1.0 - exp(-10.0 * dt)).normalized()
			cover_tangent = Vector3.UP.cross(cover_normal).normalized()
		var sp: Vector3 = surface["position"]
		cover_point = Vector3(sp.x, pos.y, sp.z)
		# A prop shoved below low-cover height (or knocked over) no longer protects.
		if cover_type == "low":
			var h := _measure_height(space, sp, cover_normal, pos.y)
			if h < LOW_COVER_MIN - 0.08:
				exit_cover("cover_too_low")
				return {"active": false, "detach": true, "velocity": Vector3.ZERO}
			cover_height = h

	# 3) Edge scan on both sides.
	right_edge_distance = _edge_distance(space, pos, 1.0, probe_h)
	left_edge_distance = _edge_distance(space, pos, -1.0, probe_h)
	at_right_edge = right_edge_distance <= EDGE_LOOKAHEAD
	at_left_edge = left_edge_distance <= EDGE_LOOKAHEAD

	# 4) Map the input onto the cover tangent.
	var side_sign := 1.0
	var vf := _flat(view_forward)
	if vf != Vector3.ZERO:
		var view_right := vf.cross(Vector3.UP).normalized()
		side_sign = 1.0 if view_right.dot(cover_tangent) >= 0.0 else -1.0
	var lateral := clampf(move_input.x * side_sign, -1.0, 1.0)
	if absf(lateral) < 0.15:
		lateral = 0.0
	if lateral != 0.0:
		last_lateral_sign = signf(lateral)

	# 5) Peek handling.
	var desired_peek := "none"
	if is_aiming:
		if cover_type == "low":
			desired_peek = "top_peek"
		else:
			desired_peek = _choose_lean_side()
	_set_peek(desired_peek)
	peek_blend = move_toward(peek_blend, 1.0 if peek_state != "none" else 0.0, dt * 7.5)

	# 6) Weighted Division 2 lateral shimmy (disabled while popped out), stopping cleanly at the corner.
	var desired_lat_vel := Vector3.ZERO
	if peek_state == "none" and lateral != 0.0:
		var blocked := (lateral > 0.0 and at_right_edge) or (lateral < 0.0 and at_left_edge)
		if not blocked:
			desired_lat_vel = cover_tangent * lateral * SHIMMY_SPEED
		else:
			lateral = 0.0
	_cur_lateral_vel = _cur_lateral_vel.move_toward(desired_lat_vel, SHIMMY_ACCEL * dt)
	var lateral_vel := _cur_lateral_vel

	# 7) Weighted snap toward surface (+ damped lean step-out for high cover peeks).
	var target := cover_point + cover_normal * SURFACE_OFFSET
	var desired_lean := Vector3.ZERO
	if peek_state == "left_peek" or peek_state == "right_peek":
		var edge_d := right_edge_distance if _lean_side > 0.0 else left_edge_distance
		var step_out := clampf(edge_d + PEEK_EDGE_MARGIN, 0.25, EDGE_SCAN_MAX + PEEK_EDGE_MARGIN)
		desired_lean = cover_tangent * _lean_side * step_out * peek_blend
	_lean_smooth = _lean_smooth.lerp(desired_lean, 1.0 - exp(-7.5 * dt))
	var lean_offset := _lean_smooth
	target += lean_offset
	var delta_to_target := target - body.global_position
	delta_to_target.y = 0.0
	var snap_vel := delta_to_target * SNAP_GAIN
	if snap_vel.length() > SNAP_MAX_SPEED:
		snap_vel = snap_vel.normalized() * SNAP_MAX_SPEED
	# Do not let snap fight the shimmy along the tangent.
	if lateral_vel.length_squared() > 0.01:
		snap_vel -= cover_tangent * snap_vel.dot(cover_tangent)

	var stance := "stand"
	if cover_type == "low" and peek_state != "top_peek":
		stance = "crouch"

	return {
		"active": true,
		"detach": false,
		"approaching": false,
		"velocity": lateral_vel + snap_vel,
		"type": cover_type,
		"peek": peek_state,
		"peek_blend": peek_blend,
		"stance": stance,
		"face_dir": -cover_normal,
		"lateral": lateral,
		"at_left_edge": at_left_edge,
		"at_right_edge": at_right_edge,
		"normal": cover_normal,
		"tangent": cover_tangent,
		"lean_offset": lean_offset,
		"height": cover_height,
	}


## Returns true when the trooper is protected against an attacker standing at from_pos.
func is_protected_from(from_pos: Vector3) -> bool:
	if not in_cover or peek_state != "none":
		return false
	var to_attacker := _flat(from_pos - cover_point)
	return to_attacker != Vector3.ZERO and to_attacker.normalized().dot(-cover_normal) > 0.25


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------

func _choose_lean_side() -> String:
	var right_ok := right_edge_distance <= EDGE_SCAN_MAX
	var left_ok := left_edge_distance <= EDGE_SCAN_MAX
	if _lean_side != 0.0 and peek_state != "none":
		pass # Keep the current side while already leaning.
	elif right_ok and left_ok:
		if absf(right_edge_distance - left_edge_distance) < 0.15:
			_lean_side = last_lateral_sign
		else:
			_lean_side = 1.0 if right_edge_distance < left_edge_distance else -1.0
	elif right_ok:
		_lean_side = 1.0
	elif left_ok:
		_lean_side = -1.0
	else:
		# Middle of a long wall: blind-side lean toward the last shimmy direction.
		_lean_side = last_lateral_sign
	return "right_peek" if _lean_side > 0.0 else "left_peek"


func _set_peek(state: String) -> void:
	if state == peek_state:
		return
	peek_state = state
	if state == "none":
		_lean_side = 0.0
	peek_changed.emit(state)


func _surface_at(space: PhysicsDirectSpaceState3D, pos: Vector3, height: float) -> Dictionary:
	var from := pos + Vector3.UP * height + cover_normal * 0.05
	var hit := _ray(space, from, from - cover_normal * (SURFACE_OFFSET + 0.95))
	if hit.is_empty():
		return {}
	if absf((hit["normal"] as Vector3).y) > MAX_NORMAL_Y:
		return {}
	return hit


## Distance to the cover corner along +/- tangent (INF if no corner within EDGE_SCAN_MAX).
func _edge_distance(space: PhysicsDirectSpaceState3D, pos: Vector3, side: float, height: float) -> float:
	var d := EDGE_SCAN_STEP
	while d <= EDGE_SCAN_MAX + 0.001:
		var sample := pos + cover_tangent * side * d
		var from := sample + Vector3.UP * height + cover_normal * 0.05
		var hit := _ray(space, from, from - cover_normal * (SURFACE_OFFSET + 0.75))
		if hit.is_empty() or absf((hit["normal"] as Vector3).y) > MAX_NORMAL_Y:
			return maxf(d - EDGE_SCAN_STEP, 0.0)
		d += EDGE_SCAN_STEP
	return INF


func _ray(space: PhysicsDirectSpaceState3D, from: Vector3, to: Vector3, back_faces: bool = true) -> Dictionary:
	var q := PhysicsRayQueryParameters3D.create(from, to, COLLISION_MASK, _exclude)
	q.collide_with_areas = false
	q.collide_with_bodies = true
	q.hit_back_faces = back_faces
	return space.intersect_ray(q)


static func _flat(v: Vector3) -> Vector3:
	var f := Vector3(v.x, 0.0, v.z)
	if f.length_squared() < 0.000001:
		return Vector3.ZERO
	return f.normalized()


static func _empty_info() -> Dictionary:
	return {
		"type": "none",
		"point": Vector3.ZERO,
		"normal": Vector3.ZERO,
		"tangent": Vector3.ZERO,
		"height": 0.0,
		"distance": INF,
		"collider": null,
		"direction": Vector3.ZERO,
	}
