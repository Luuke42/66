class_name CoverSystem
extends Node
## The Division 2-style tactical cover controller for 501st Clone Troopers.
##
## Features:
## - Surface-normal-aligned high vs low classification with 3-depth stepped height probing
##   so low crates near Temple walls never misclassify as standing high cover, plus live
##   hysteresis low <-> high transitions when sliding across stepped cover.
## - World-space lateral shimmy & pull-away detach (with full backward compatibility for
##   TrooperAI cover-local Vector2 input).
## - Smooth 90-degree corner rounding around both outer convex pillars/crates AND inner
##   concave wall corners (velocity-driven through Jolt Physics move_and_slide).
## - High-cover edge validation (zero mid-wall ghost-slide), look-biased pillar lean, and
##   auto-shoulder preference tracking (`preferred_shoulder_side`).
## - Immediate Force-rip / displaced-prop detach checked before the raycast grace timer.
## - Cover-to-Cover tactical acquisition (`probe_cover_to_cover`, 2.8..15.5 m with 6-ray
##   floor-hit radial sweep), obstacle-aware spline pathing, and crouched sprint + slide-in.

signal cover_entered(info: Dictionary)
signal cover_exited(reason: String)
signal peek_changed(peek_state: String)
signal cover_type_changed(new_type: String)
signal cover_dash_started(dest_info: Dictionary, path: PackedVector3Array)
signal cover_dash_finished(completed: bool, reason: String)
signal corner_round_started(side: float, is_inner: bool)
signal corner_round_finished(new_normal: Vector3)

const COLLISION_MASK := 1 | 4
const PROBE_RADIUS := 2.4
const PROBE_DIRECTIONS := 8
const KNEE_HEIGHT := 0.54
const WAIST_HEIGHT := 0.85
const HEAD_HEIGHT := 1.52
const LOW_COVER_MIN := 0.55
const LOW_COVER_MAX := 1.44
const LOW_TO_HIGH_HEIGHT := 1.46
const HIGH_TO_LOW_HEIGHT := 1.32
const HEIGHT_RECHECK_INTERVAL := 0.08
const HEAD_PROBE_OUTSET := 0.30
const HEAD_PROBE_REACH := 0.42
const HEAD_SAME_COLLIDER_MAX_DEPTH := 0.35
const HEAD_OTHER_COLLIDER_MAX_DEPTH := 0.12
const HEIGHT_PROBE_DEPTHS: Array[float] = [0.04, 0.12, 0.24]
const SURFACE_OFFSET := 0.42
const SHIMMY_SPEED := 2.15
const SHIMMY_ACCEL := 10.5
const SNAP_GAIN := 7.5
const SNAP_MAX_SPEED := 4.2
const EDGE_LOOKAHEAD := 0.34
const EDGE_SCAN_MAX := 1.05
const EDGE_SCAN_STEP := 0.12
const PEEK_EDGE_MARGIN := 0.34
const DETACH_BACK_INPUT := 0.75
const DETACH_BACK_TIME := 0.2
const MAX_NORMAL_Y := 0.55
const LOST_COVER_GRACE := 0.18
const APPROACH_SPEED := 5.4
const APPROACH_ACCEL := 26.0
const CORNER_HOLD_TIME := 0.22
const CORNER_ROUND_DURATION := 0.32
const CORNER_INNER_DURATION := 0.22
const CORNER_MAX_SPEED := 6.2
const PROP_RIP_SPEED := 2.2
const C2C_MIN_DIST := 2.8
const C2C_MAX_DIST := 15.5
const C2C_FLOOR_SWEEP_RADIUS := 1.6
const C2C_MAX_HEIGHT_DELTA := 1.85
const C2C_SPEED := 6.6
const C2C_SLIDE_DIST := 1.4
const C2C_ARRIVE_DIST := 0.24
const C2C_STUCK_TIME := 0.35
const C2C_STUCK_MIN_PROGRESS := 0.15
const BODY_RADIUS := 0.32

var in_cover: bool = false
var cover_type: String = "none"
## Point on the cover surface at the trooper's floor height.
var cover_point: Vector3 = Vector3.ZERO
## Horizontal surface normal pointing out of the obstacle toward the trooper.
var cover_normal: Vector3 = Vector3.FORWARD
## Horizontal tangent: the trooper's right-hand side while facing the cover surface.
var cover_tangent: Vector3 = Vector3.RIGHT
var cover_height: float = 0.0
var cover_collider: Variant = null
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
## Preferred camera shoulder (-1.0 left, +1.0 right) driven by corner edge & peek side.
var preferred_shoulder_side: float = 1.0
## True while smoothly wrapping around a 90-degree outer convex or inner concave corner.
var is_rounding_corner: bool = false
## True while sliding/approaching into a newly acquired cover anchor.
var is_approaching_cover: bool = false
## True while executing a Division-style Cover-to-Cover tactical sprint/slide dash.
var is_c2c_dashing: bool = false
var c2c_path: PackedVector3Array = PackedVector3Array()
var c2c_dest_info: Dictionary = {}

var _back_timer: float = 0.0
var _lost_timer: float = 0.0
var _height_recheck_timer: float = 0.0
var _lean_side: float = 0.0
## Un-leaned position along the cover; probes run from here while stepping out of high cover.
var _anchor: Vector3 = Vector3.ZERO
var _returning_from_lean: bool = false
var _approaching: bool = false
var _approach_timer: float = 0.0
var _cur_approach_vel: Vector3 = Vector3.ZERO
var _cur_lateral_vel: Vector3 = Vector3.ZERO
var _lean_smooth: Vector3 = Vector3.ZERO
var _manual_shoulder_override: bool = false
var _exclude: Array[RID] = []

# Corner-rounding state
var _corner_push_timer: float = 0.0
var _corner_push_side: float = 0.0
var _corner_round_t: float = 0.0
var _corner_round_dur: float = CORNER_ROUND_DURATION
var _corner_round_side: float = 1.0
var _corner_round_is_inner: bool = false
var _corner_p0: Vector3 = Vector3.ZERO
var _corner_p1: Vector3 = Vector3.ZERO
var _corner_p2: Vector3 = Vector3.ZERO
var _corner_start_normal: Vector3 = Vector3.FORWARD
var _corner_end_normal: Vector3 = Vector3.FORWARD
var _corner_end_point: Vector3 = Vector3.ZERO
var _corner_end_type: String = "low"
var _corner_end_height: float = 1.0
var _corner_end_collider: Variant = null

# Cover-to-Cover dash state
var _c2c_wp_idx: int = 0
var _c2c_stuck_timer: float = 0.0
var _c2c_stuck_ref: Vector3 = Vector3.ZERO
var _c2c_cur_vel: Vector3 = Vector3.ZERO

# Cached physics queries (zero per-frame heap allocations across 28 AI + player)
var _ray_query: PhysicsRayQueryParameters3D = null
var _capsule_shape: CapsuleShape3D = null
var _capsule_query: PhysicsShapeQueryParameters3D = null


# -----------------------------------------------------------------------------
# Detection
# -----------------------------------------------------------------------------

## Scans radial directions (forward aim direction first) for usable cover within 2.4 m.
## Returns {"type", "point", "normal", "tangent", "height", "distance", "collider", "direction"}.
func probe_cover(body: CharacterBody3D, forward: Vector3) -> Dictionary:
	var result: Dictionary = _empty_info()
	if not is_instance_valid(body) or not body.is_inside_tree():
		return result
	var space: PhysicsDirectSpaceState3D = body.get_world_3d().direct_space_state
	if space == null:
		return result
	_exclude = [body.get_rid()]
	var fwd: Vector3 = _flat(forward)
	if fwd == Vector3.ZERO:
		fwd = _flat(-body.global_transform.basis.z)
	if fwd == Vector3.ZERO:
		fwd = Vector3.FORWARD
	var origin: Vector3 = body.global_position
	var best_score: float = INF
	# Preference order: forward, +/-22.5, +/-45, +/-90, +/-135, back for crisp pillar/prop acquisition.
	var offsets: Array[float] = [0.0, 22.5, -22.5, 45.0, -45.0, 90.0, -90.0, 135.0, -135.0, 180.0]
	for i in offsets.size():
		var dir: Vector3 = fwd.rotated(Vector3.UP, deg_to_rad(offsets[i])).normalized()
		var candidate: Dictionary = _probe_direction(space, origin, dir)
		if str(candidate["type"]) == "none":
			continue
		# Distance cost with a strong bias toward the aim direction.
		var alignment: float = dir.dot(fwd)
		var score: float = float(candidate["distance"]) - alignment * 1.15
		if str(candidate["type"]) == "high":
			score -= 0.05
		if score < best_score:
			best_score = score
			result = candidate
	return result


## Division-style Cover-to-Cover tactical acquisition along the camera look ray (min_dist..max_dist).
## Supports direct wall/prop hits AND generous 6-ray 1.6 m radial sweeps around floor hits.
## Returns {"valid", "pos", "point", "normal", "tangent", "cover_type", "type",
##          "height", "collider", "dist", "distance", "stand_pos", "direction"}.
func probe_cover_to_cover(body: CharacterBody3D, cam_origin: Vector3, cam_dir: Vector3, min_dist: float = C2C_MIN_DIST, max_dist: float = C2C_MAX_DIST) -> Dictionary:
	var invalid: Dictionary = _empty_c2c_info()
	if not is_instance_valid(body) or not body.is_inside_tree():
		return invalid
	if cam_dir.length_squared() < 0.0001:
		return invalid
	var space: PhysicsDirectSpaceState3D = body.get_world_3d().direct_space_state
	if space == null:
		return invalid
	_exclude = [body.get_rid()]
	var dir: Vector3 = cam_dir.normalized()
	var body_pos: Vector3 = body.global_position
	# Skip hits behind the trooper when cam_origin is an over-shoulder TPV camera.
	var body_center: Vector3 = body_pos + Vector3.UP * 1.15
	var start_skip: float = maxf(0.0, dir.dot(body_center - cam_origin) - 0.35)
	var ray_from: Vector3 = cam_origin + dir * start_skip
	var ray_to: Vector3 = ray_from + dir * (max_dist + 3.0)
	var hit: Dictionary = _ray(space, ray_from, ray_to)
	if hit.is_empty():
		return invalid

	var hit_pos: Vector3 = hit["position"]
	var hit_n: Vector3 = hit["normal"]
	var hit_col: Variant = hit.get("collider", null)

	# Case 1: Direct wall / cover surface hit.
	if absf(hit_n.y) <= MAX_NORMAL_Y:
		var wall_cand: Dictionary = _validate_c2c_candidate(space, body_pos, hit_pos, hit_n, hit_col, min_dist, max_dist)
		if bool(wall_cand["valid"]):
			return wall_cand
		return invalid

	# Case 2: Floor hit -> 6-ray 1.6 m radial sweep around the floor impact point.
	if hit_n.y > 0.7:
		var flat_cam: Vector3 = _flat(dir)
		if flat_cam == Vector3.ZERO:
			flat_cam = _flat(-body.global_transform.basis.z)
		if flat_cam == Vector3.ZERO:
			flat_cam = Vector3.FORWARD
		var best: Dictionary = invalid
		var best_score: float = INF
		var angles: Array[float] = [0.0, 60.0, -60.0, 120.0, -120.0, 180.0]
		for ang in angles:
			var sweep_dir: Vector3 = flat_cam.rotated(Vector3.UP, deg_to_rad(ang)).normalized()
			var sweep_hit: Dictionary = _ray(
				space,
				hit_pos + Vector3.UP * WAIST_HEIGHT,
				hit_pos + Vector3.UP * WAIST_HEIGHT + sweep_dir * C2C_FLOOR_SWEEP_RADIUS
			)
			if sweep_hit.is_empty():
				sweep_hit = _ray(
					space,
					hit_pos + Vector3.UP * KNEE_HEIGHT,
					hit_pos + Vector3.UP * KNEE_HEIGHT + sweep_dir * C2C_FLOOR_SWEEP_RADIUS
				)
			if sweep_hit.is_empty():
				continue
			var sn: Vector3 = sweep_hit["normal"]
			if absf(sn.y) > MAX_NORMAL_Y:
				continue
			var sp: Vector3 = sweep_hit["position"]
			var sc: Variant = sweep_hit.get("collider", null)
			var cand: Dictionary = _validate_c2c_candidate(space, body_pos, sp, sn, sc, min_dist, max_dist)
			if not bool(cand["valid"]):
				continue
			var stand_p: Vector3 = cand["stand_pos"]
			var floor_d: float = _flat_dist(hit_pos, sp)
			var face_align: float = (cand["normal"] as Vector3).dot(-flat_cam)
			var dist_bias: float = _flat_dist(body_pos, stand_p) * 0.04
			var score: float = floor_d - face_align * 0.45 + dist_bias
			if score < best_score:
				best_score = score
				best = cand
		return best

	return invalid


## Computes a smooth obstacle-aware Cover-to-Cover path (NavigationServer3D with Bezier fallback).
func compute_c2c_path(body: CharacterBody3D, dest_info: Dictionary) -> PackedVector3Array:
	var out := PackedVector3Array()
	if not is_instance_valid(body) or not body.is_inside_tree() or dest_info.is_empty():
		return out
	if not bool(dest_info.get("valid", str(dest_info.get("type", "none")) != "none")):
		return out
	var start: Vector3 = body.global_position
	var dest_normal: Vector3 = _flat(dest_info.get("normal", Vector3.FORWARD) as Vector3)
	if dest_normal == Vector3.ZERO:
		dest_normal = Vector3.FORWARD
	var dest_pt: Vector3 = dest_info.get("pos", dest_info.get("point", Vector3.ZERO)) as Vector3
	var dest_stand: Vector3 = dest_info.get("stand_pos", dest_pt + dest_normal * SURFACE_OFFSET) as Vector3
	var direct_dist: float = start.distance_to(dest_stand)
	if direct_dist < 0.25:
		out.append(start)
		out.append(dest_stand)
		return out

	# 1) Try NavigationServer3D obstacle-aware path when a nav map is active.
	var world: World3D = body.get_world_3d()
	if world != null:
		var nav_map: RID = world.navigation_map
		if nav_map.is_valid() and NavigationServer3D.map_get_iteration_id(nav_map) > 0:
			var nav_path: PackedVector3Array = NavigationServer3D.map_get_path(nav_map, start, dest_stand, true)
			if nav_path.size() >= 2:
				var path_len: float = _polyline_length(nav_path)
				var end_err: float = _flat_dist(nav_path[nav_path.size() - 1], dest_stand)
				if path_len <= maxf(direct_dist * 2.15, direct_dist + 4.0) and end_err <= 1.25:
					var adjusted: PackedVector3Array = nav_path.duplicate()
					adjusted[0] = start
					adjusted[adjusted.size() - 1] = dest_stand
					return _resample_polyline(adjusted, 0.45)

	# 2) Fallback: smooth quadratic Bezier curving out of current cover and testing lateral clearance.
	var space: PhysicsDirectSpaceState3D = world.direct_space_state if world != null else null
	_exclude = [body.get_rid()]
	var chord: Vector3 = dest_stand - start
	var chord_flat: Vector3 = _flat(chord)
	if chord_flat == Vector3.ZERO:
		chord_flat = dest_normal
	var side_vec: Vector3 = Vector3.UP.cross(chord_flat).normalized()
	var mid: Vector3 = (start + dest_stand) * 0.5
	var ctrl: Vector3 = mid
	if in_cover:
		ctrl += cover_normal * 0.75
	else:
		ctrl += dest_normal * 0.45

	if space != null:
		var mid_hit: Dictionary = _ray(space, start + Vector3.UP * WAIST_HEIGHT, dest_stand + Vector3.UP * WAIST_HEIGHT)
		if not mid_hit.is_empty():
			var hit_d: float = _flat_dist(start, mid_hit["position"] as Vector3)
			if hit_d < direct_dist - 0.55:
				# Test +/- 1.2 m lateral clearance to curve smoothly around intervening crates/pillars.
				var best_ctrl: Vector3 = ctrl
				for lat_sign in [1.0, -1.0]:
					var cand_ctrl: Vector3 = mid + side_vec * (1.25 * lat_sign)
					var leg_a: Dictionary = _ray(space, start + Vector3.UP * WAIST_HEIGHT, cand_ctrl + Vector3.UP * WAIST_HEIGHT)
					var leg_b: Dictionary = _ray(space, cand_ctrl + Vector3.UP * WAIST_HEIGHT, dest_stand + Vector3.UP * WAIST_HEIGHT)
					if leg_a.is_empty() and leg_b.is_empty():
						best_ctrl = cand_ctrl
						break
				ctrl = best_ctrl

	var segs: int = clampi(int(ceilf(direct_dist / 0.55)), 6, 18)
	for i in range(segs + 1):
		var t: float = float(i) / float(segs)
		var q0: Vector3 = start.lerp(ctrl, t)
		var q1: Vector3 = ctrl.lerp(dest_stand, t)
		out.append(q0.lerp(q1, t))
	return out


func _probe_direction(space: PhysicsDirectSpaceState3D, origin: Vector3, dir: Vector3) -> Dictionary:
	var info: Dictionary = _empty_info()
	var hit: Dictionary = _ray(space, origin + Vector3.UP * WAIST_HEIGHT, origin + Vector3.UP * WAIST_HEIGHT + dir * PROBE_RADIUS)
	if hit.is_empty():
		# Catch short crates/benches/railings between 0.55 m and 0.85 m.
		hit = _ray(space, origin + Vector3.UP * KNEE_HEIGHT, origin + Vector3.UP * KNEE_HEIGHT + dir * PROBE_RADIUS)
	if hit.is_empty():
		return info
	var n: Vector3 = hit["normal"]
	if absf(n.y) > MAX_NORMAL_Y:
		return info
	var normal: Vector3 = _flat(n)
	if normal == Vector3.ZERO:
		return info
	var collider: Variant = hit.get("collider", null)
	if _is_collider_ripped(collider):
		return info
	var hit_pos: Vector3 = hit["position"]
	var dist: float = _flat_dist(hit_pos, origin)
	var head_blocked: bool = _is_head_blocked(space, hit_pos, normal, origin.y, collider)
	var height: float = _measure_height(space, hit_pos, normal, origin.y, head_blocked)
	var ctype: String = _classify_cover(height, head_blocked)
	if ctype == "none":
		return info
	if ctype == "high":
		if not head_blocked:
			height = maxf(height, LOW_COVER_MAX + 0.01)
		elif height < LOW_COVER_MAX:
			height = HEAD_HEIGHT
	var pt: Vector3 = Vector3(hit_pos.x, origin.y, hit_pos.z)
	info["type"] = ctype
	info["cover_type"] = ctype
	info["point"] = pt
	info["pos"] = pt
	info["normal"] = normal
	info["tangent"] = Vector3.UP.cross(normal).normalized()
	info["height"] = height
	info["distance"] = dist
	info["dist"] = dist
	info["stand_pos"] = pt + normal * SURFACE_OFFSET
	info["collider"] = collider
	info["direction"] = dir
	info["valid"] = true
	return info


func _validate_c2c_candidate(
	space: PhysicsDirectSpaceState3D,
	body_pos: Vector3,
	hit_pos: Vector3,
	hit_n: Vector3,
	collider: Variant,
	min_dist: float,
	max_dist: float
) -> Dictionary:
	var invalid: Dictionary = _empty_c2c_info()
	if absf(hit_n.y) > MAX_NORMAL_Y:
		return invalid
	var normal: Vector3 = _flat(hit_n)
	if normal == Vector3.ZERO:
		return invalid
	if _is_collider_ripped(collider):
		return invalid

	# Resolve true walkable floor beneath the destination standing anchor (with ceiling-overhang skip loop).
	var stand_probe_xz: Vector3 = Vector3(hit_pos.x, 0.0, hit_pos.z) + normal * SURFACE_OFFSET
	var floor_to_y: float = minf(hit_pos.y - 2.2, body_pos.y - C2C_MAX_HEIGHT_DELTA - 0.6)
	var cur_from_y: float = hit_pos.y + 0.55
	var floor_hit: Dictionary = {}
	for _fi in 4:
		if cur_from_y <= floor_to_y + 0.05:
			break
		var cand_floor: Dictionary = _ray(
			space,
			Vector3(stand_probe_xz.x, cur_from_y, stand_probe_xz.z),
			Vector3(stand_probe_xz.x, floor_to_y, stand_probe_xz.z),
			false,
			true
		)
		if cand_floor.is_empty():
			break
		var fn: Vector3 = cand_floor["normal"] as Vector3
		if fn.length_squared() < 0.01:
			# Ray origin began inside an overhanging ceiling/balcony slab: step down and retry.
			cur_from_y -= 0.32
			continue
		var fy: float = float((cand_floor["position"] as Vector3).y)
		if fy > hit_pos.y + 0.05:
			# Hit an overhang / lintel above the aimed cover point: skip below it.
			cur_from_y = fy - 0.08
			continue
		floor_hit = cand_floor
		break
	if floor_hit.is_empty():
		return invalid
	if (floor_hit["normal"] as Vector3).y < 0.7:
		return invalid
	var floor_y: float = float((floor_hit["position"] as Vector3).y)
	if absf(floor_y - body_pos.y) > C2C_MAX_HEIGHT_DELTA:
		return invalid

	# Confirm a genuine solid face exists at waist or knee height above floor_y.
	var face_origin: Vector3 = Vector3(stand_probe_xz.x, floor_y, stand_probe_xz.z)
	var face_hit: Dictionary = _ray(
		space,
		face_origin + Vector3.UP * WAIST_HEIGHT,
		face_origin + Vector3.UP * WAIST_HEIGHT - normal * (SURFACE_OFFSET + 0.45)
	)
	if face_hit.is_empty():
		face_hit = _ray(
			space,
			face_origin + Vector3.UP * KNEE_HEIGHT,
			face_origin + Vector3.UP * KNEE_HEIGHT - normal * (SURFACE_OFFSET + 0.45)
		)
	if face_hit.is_empty():
		return invalid
	var fn_raw: Vector3 = face_hit["normal"]
	if absf(fn_raw.y) > MAX_NORMAL_Y:
		return invalid
	var face_normal: Vector3 = _flat(fn_raw)
	if face_normal == Vector3.ZERO:
		return invalid
	var face_pos: Vector3 = face_hit["position"]
	var face_col: Variant = face_hit.get("collider", null)
	if _is_collider_ripped(face_col):
		return invalid

	var cover_pt: Vector3 = Vector3(face_pos.x, floor_y, face_pos.z)
	var stand_pos: Vector3 = cover_pt + face_normal * SURFACE_OFFSET
	var dist: float = body_pos.distance_to(stand_pos)
	if dist < min_dist or dist > max_dist:
		return invalid

	# Reject same-cover micro-jumps within 1.8 m.
	if in_cover and face_col != null and is_instance_valid(face_col) and cover_collider != null and is_instance_valid(cover_collider) and face_col == cover_collider:
		if _flat_dist(cover_pt, cover_point) < 1.8:
			return invalid

	var head_blocked: bool = _is_head_blocked(space, face_pos, face_normal, floor_y, face_col)
	var height: float = _measure_height(space, face_pos, face_normal, floor_y, head_blocked)
	var ctype: String = _classify_cover(height, head_blocked)
	if ctype == "none":
		return invalid
	if ctype == "high":
		if not head_blocked:
			height = maxf(height, LOW_COVER_MAX + 0.01)
		elif height < LOW_COVER_MAX:
			height = HEAD_HEIGHT

	# Verify unobstructed standing/crouching capsule clearance at destination.
	var cap_h: float = 1.18 if ctype == "low" else 1.66
	if _capsule_blocked(space, stand_pos, cap_h):
		return invalid

	var tangent: Vector3 = Vector3.UP.cross(face_normal).normalized()
	return {
		"valid": true,
		"pos": cover_pt,
		"point": cover_pt,
		"normal": face_normal,
		"tangent": tangent,
		"cover_type": ctype,
		"type": ctype,
		"height": height,
		"collider": face_col,
		"dist": dist,
		"distance": dist,
		"stand_pos": stand_pos,
		"direction": -face_normal,
	}


## Surface-normal-aligned head probe at HEAD_HEIGHT (1.52 m):
## Starts 0.30 m in front of hit_pos along +normal and probes along -normal.
## Low crates near Temple walls never falsely read as high cover because distant walls
## beyond the probe depth (> 0.12 m for another collider, > 0.35 m for same collider) are ignored.
func _is_head_blocked(space: PhysicsDirectSpaceState3D, hit_pos: Vector3, normal: Vector3, floor_y: float, waist_collider: Variant) -> bool:
	var face_at_head: Vector3 = Vector3(hit_pos.x, floor_y + HEAD_HEIGHT, hit_pos.z)
	var head_from: Vector3 = face_at_head + normal * HEAD_PROBE_OUTSET
	var max_reach: float = maxf(HEAD_PROBE_REACH, HEAD_PROBE_OUTSET + HEAD_SAME_COLLIDER_MAX_DEPTH)
	var head_to: Vector3 = head_from - normal * max_reach
	var head_hit: Dictionary = _ray(space, head_from, head_to)
	if head_hit.is_empty():
		return false
	var head_pos: Vector3 = head_hit["position"]
	var head_col: Variant = head_hit.get("collider", null)
	# Positive depth_behind means head hit is behind hit_pos along -normal.
	var diff_xz: Vector3 = Vector3(hit_pos.x - head_pos.x, 0.0, hit_pos.z - head_pos.z)
	var depth_behind: float = diff_xz.dot(normal)
	if waist_collider != null and is_instance_valid(waist_collider) and head_col != null and is_instance_valid(head_col) and head_col == waist_collider:
		return depth_behind <= HEAD_SAME_COLLIDER_MAX_DEPTH
	return depth_behind <= HEAD_OTHER_COLLIDER_MAX_DEPTH


## 3-depth stepped down-probe (0.04 m, 0.12 m, 0.24 m behind hit_pos) with a 2-iteration
## ceiling-overhang skip loop so thin barricades, beveled panels, and stepped crates measure cleanly.
func _measure_height(space: PhysicsDirectSpaceState3D, hit_pos: Vector3, normal: Vector3, floor_y: float, head_blocked: bool = true) -> float:
	var probe_top_y: float = floor_y + 2.05
	var probe_bot_y: float = floor_y + 0.05
	var best_h: float = -1.0
	var started_inside: bool = false

	for depth in HEIGHT_PROBE_DEPTHS:
		var inside: Vector3 = hit_pos - normal * depth
		var cur_top: float = probe_top_y
		for _iter in 2:
			var down: Dictionary = _ray(
				space,
				Vector3(inside.x, cur_top, inside.z),
				Vector3(inside.x, probe_bot_y, inside.z),
				false,
				true
			)
			if down.is_empty():
				break
			var dn: Vector3 = down["normal"]
			if dn.length_squared() < 0.01:
				# Ray origin began inside solid geometry (tall wall or solid pillar).
				started_inside = true
				break
			var hy: float = float((down["position"] as Vector3).y)
			var rel_h: float = hy - floor_y
			if rel_h > 1.92:
				# Ceiling slab / balcony soffit overhang: skip below it and probe again.
				cur_top = hy - 0.06
				continue
			if rel_h > best_h:
				best_h = rel_h
			break

	if best_h >= 0.0:
		if started_inside and head_blocked:
			return maxf(best_h, 2.05)
		return best_h
	if started_inside or head_blocked:
		return 2.05
	# Very thin low barricade (< 0.04 m thick) with clear head: probe 0.015 m behind face.
	var thin_pt: Vector3 = hit_pos - normal * 0.015
	var thin_down: Dictionary = _ray(
		space,
		Vector3(thin_pt.x, probe_top_y, thin_pt.z),
		Vector3(thin_pt.x, probe_bot_y, thin_pt.z),
		false,
		true
	)
	if not thin_down.is_empty() and (thin_down["normal"] as Vector3).length_squared() >= 0.01:
		return float((thin_down["position"] as Vector3).y) - floor_y
	return clampf(hit_pos.y - floor_y + 0.12, LOW_COVER_MIN, LOW_COVER_MAX - 0.08)


func _classify_cover(height: float, head_blocked: bool) -> String:
	if head_blocked or height > LOW_COVER_MAX:
		return "high"
	if height >= LOW_COVER_MIN:
		return "low"
	return "none"


# -----------------------------------------------------------------------------
# Lock / unlock / Cover-to-Cover entry
# -----------------------------------------------------------------------------

func enter_cover(info: Dictionary) -> bool:
	var ctype: String = str(info.get("type", info.get("cover_type", "none")))
	if info.is_empty() or ctype == "none":
		return false
	return _lock_to_info(info, true)


## Locks into cover directly from a `probe_cover_to_cover` or `probe_cover` info dictionary.
## When `instant_lock` is true and the body is already within slide-in range, snaps cleanly
## without running a long approach phase.
func enter_cover_from_info(body: CharacterBody3D, info: Dictionary, instant_lock: bool = true) -> bool:
	if info.is_empty():
		return false
	if info.has("valid") and not bool(info["valid"]):
		return false
	var ctype: String = str(info.get("cover_type", info.get("type", "none")))
	if ctype == "none":
		return false
	var pt: Vector3 = info.get("pos", info.get("point", Vector3.ZERO)) as Vector3
	var n: Vector3 = _flat(info.get("normal", Vector3.FORWARD) as Vector3)
	if n == Vector3.ZERO:
		return false
	var stand_pos: Vector3 = info.get("stand_pos", pt + n * SURFACE_OFFSET) as Vector3
	var need_approach: bool = not instant_lock
	if body != null and is_instance_valid(body):
		var rem: float = _flat_dist(body.global_position, stand_pos)
		if instant_lock:
			need_approach = rem > 0.42
		else:
			need_approach = rem > 0.18
	var ok: bool = _lock_to_info(info, need_approach)
	if ok and body != null and is_instance_valid(body) and not need_approach:
		_anchor = body.global_position
		_play_cover_snap_sfx(body.global_position)
	return ok


## Begins a Division-style Cover-to-Cover crouched tactical sprint into `dest_info`.
func start_cover_to_cover(body: CharacterBody3D, dest_info: Dictionary) -> bool:
	if not is_instance_valid(body) or not body.is_inside_tree() or dest_info.is_empty():
		return false
	if not bool(dest_info.get("valid", str(dest_info.get("type", "none")) != "none")):
		return false
	if _is_collider_ripped(dest_info.get("collider", null)):
		return false
	var path: PackedVector3Array = compute_c2c_path(body, dest_info)
	if path.size() < 2:
		return false
	in_cover = true
	is_c2c_dashing = true
	is_approaching_cover = true
	_approaching = true
	is_rounding_corner = false
	_corner_push_timer = 0.0
	_set_peek("none")
	peek_blend = 0.0
	_back_timer = 0.0
	_lost_timer = 0.0
	_cur_lateral_vel = Vector3.ZERO
	_lean_smooth = Vector3.ZERO
	c2c_path = path
	c2c_dest_info = dest_info.duplicate()
	_c2c_wp_idx = 1
	_c2c_stuck_timer = 0.0
	_c2c_stuck_ref = body.global_position
	_c2c_cur_vel = Vector3(body.velocity.x, 0.0, body.velocity.z)
	cover_dash_started.emit(c2c_dest_info, c2c_path)
	return true


func cancel_cover_to_cover(reason: String = "cancelled") -> void:
	if not is_c2c_dashing:
		return
	is_c2c_dashing = false
	is_approaching_cover = false
	_approaching = false
	c2c_path = PackedVector3Array()
	c2c_dest_info = {}
	_c2c_wp_idx = 0
	cover_dash_finished.emit(false, reason)
	exit_cover(reason)


func _lock_to_info(info: Dictionary, with_approach: bool) -> bool:
	var ctype: String = str(info.get("type", info.get("cover_type", "none")))
	if ctype == "none":
		return false
	var pt: Vector3 = info.get("point", info.get("pos", Vector3.ZERO)) as Vector3
	var n: Vector3 = _flat(info.get("normal", Vector3.FORWARD) as Vector3)
	if n == Vector3.ZERO:
		return false
	in_cover = true
	is_c2c_dashing = false
	c2c_path = PackedVector3Array()
	c2c_dest_info = {}
	cover_type = ctype
	cover_point = pt
	cover_normal = n
	cover_tangent = Vector3.UP.cross(cover_normal).normalized()
	cover_height = float(info.get("height", 1.0))
	cover_collider = info.get("collider", null)
	_corner_end_collider = null
	_manual_shoulder_override = false
	_anchor = cover_point + cover_normal * SURFACE_OFFSET
	_returning_from_lean = false
	_approaching = with_approach
	is_approaching_cover = with_approach
	_approach_timer = 0.0
	_cur_approach_vel = Vector3.ZERO
	is_rounding_corner = false
	_corner_push_timer = 0.0
	_height_recheck_timer = 0.0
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
	if is_c2c_dashing:
		is_c2c_dashing = false
		c2c_path = PackedVector3Array()
		c2c_dest_info = {}
		cover_dash_finished.emit(false, reason)
	if not in_cover:
		return
	in_cover = false
	cover_type = "none"
	cover_collider = null
	_corner_end_collider = null
	_manual_shoulder_override = false
	_approaching = false
	is_approaching_cover = false
	is_rounding_corner = false
	_corner_push_timer = 0.0
	_set_peek("none")
	peek_blend = 0.0
	_back_timer = 0.0
	_lost_timer = 0.0
	at_left_edge = false
	at_right_edge = false
	left_edge_distance = INF
	right_edge_distance = INF
	cover_exited.emit(reason)


func is_in_cover() -> bool:
	return in_cover


func get_cover_type() -> String:
	return cover_type


func is_peeking() -> bool:
	return peek_state != "none"


func set_preferred_shoulder_side(side: float) -> void:
	var s: float = 1.0 if side >= 0.0 else -1.0
	preferred_shoulder_side = s
	last_lateral_sign = s
	if peek_state == "left_peek" or peek_state == "right_peek":
		var want_edge_d: float = right_edge_distance if s > 0.0 else left_edge_distance
		if want_edge_d <= EDGE_SCAN_MAX:
			_lean_side = s
			_set_peek("right_peek" if s > 0.0 else "left_peek")
	_manual_shoulder_override = true


func get_approach_remaining_dist(body: CharacterBody3D = null) -> float:
	if not in_cover:
		return 0.0
	if is_c2c_dashing and not c2c_dest_info.is_empty():
		var dest_stand: Vector3 = c2c_dest_info.get("stand_pos", cover_point + cover_normal * SURFACE_OFFSET) as Vector3
		return _flat_dist(body.global_position, dest_stand) if is_instance_valid(body) else 0.0
	if not is_approaching_cover or not is_instance_valid(body):
		return 0.0
	var goal: Vector3 = cover_point + cover_normal * SURFACE_OFFSET
	return _flat_dist(body.global_position, goal)


# -----------------------------------------------------------------------------
# Per-frame update
# -----------------------------------------------------------------------------

## move_input: x = right (+), y = back (+) as produced by Input.get_vector(left, right, forward, back).
## view_forward (optional): camera forward, used to map screen-right onto the cover tangent.
## move_world (optional): world-space movement intent so looking parallel down a wall never breaks
##                        W-shimmy or pull-away detach (backward compatible with AI Vector2 callers).
## Returns {"active", "detach", "approaching", "rounding_corner", "c2c_dashing", "velocity", "type",
##          "peek", "peek_blend", "stance", "face_dir", "lateral", "at_left_edge", "at_right_edge",
##          "normal", "tangent", "lean_offset", "height", "preferred_shoulder_side"}.
func update_cover(body: CharacterBody3D, move_input: Vector2, is_aiming: bool, dt: float, view_forward: Vector3 = Vector3.ZERO, move_world: Vector3 = Vector3.ZERO) -> Dictionary:
	if not in_cover or not is_instance_valid(body) or not body.is_inside_tree():
		return {"active": false, "detach": false, "velocity": Vector3.ZERO}
	var space: PhysicsDirectSpaceState3D = body.get_world_3d().direct_space_state
	if space == null:
		return {"active": false, "detach": false, "velocity": Vector3.ZERO}
	_exclude = [body.get_rid()]

	# -1) Cover-to-Cover tactical dash takes priority until destination arrival or cancel.
	if is_c2c_dashing:
		return _tick_c2c_dash(body, move_input, move_world, dt)

	# 0a) IMMEDIATE Force-Rip / Displaced-Prop check BEFORE grace timer or approach!
	if _is_collider_ripped(cover_collider):
		exit_cover("cover_ripped")
		return {"active": false, "detach": true, "velocity": Vector3.ZERO}

	# 0b) Smooth slide/approach into cover (up to 2.4 m away) before the surface lock engages.
	if _approaching:
		is_approaching_cover = true
		_approach_timer += dt
		var goal: Vector3 = cover_point + cover_normal * SURFACE_OFFSET
		var to_goal: Vector3 = goal - body.global_position
		to_goal.y = 0.0
		var rem_dist: float = to_goal.length()
		if rem_dist <= 0.16 or _approach_timer > 1.15:
			_approaching = false
			is_approaching_cover = false
			_cur_approach_vel = Vector3.ZERO
			_anchor = body.global_position
			if rem_dist > 0.95:
				exit_cover("blocked_approach")
				return {"active": false, "detach": true, "velocity": Vector3.ZERO}
			_play_cover_snap_sfx(body.global_position)
		else:
			var move_dir: Vector3 = to_goal / rem_dist
			var target_spd: float = minf(APPROACH_SPEED, maxf(1.8, rem_dist * 11.5))
			var desired_vel: Vector3 = move_dir * target_spd
			_cur_approach_vel = _cur_approach_vel.move_toward(desired_vel, APPROACH_ACCEL * dt)
			var face_dir: Vector3 = move_dir if rem_dist > 0.85 else (-cover_normal)
			var sliding_in: bool = rem_dist <= 1.05
			var proj_lat: float = clampf(move_dir.dot(cover_tangent), -1.0, 1.0)
			return {
				"active": true,
				"detach": false,
				"approaching": true,
				"approach_dist": rem_dist,
				"approach_speed": _cur_approach_vel.length(),
				"approach_dir": move_dir,
				"sliding_in": sliding_in,
				"rounding_corner": false,
				"c2c_dashing": false,
				"velocity": _cur_approach_vel,
				"type": cover_type,
				"peek": "none",
				"peek_blend": 0.0,
				"stance": "crouch" if (cover_type == "low" or sliding_in) else "stand",
				"face_dir": face_dir,
				"lateral": proj_lat if absf(proj_lat) > 0.25 else (last_lateral_sign * 0.5),
				"at_left_edge": false,
				"at_right_edge": false,
				"normal": cover_normal,
				"tangent": cover_tangent,
				"lean_offset": Vector3.ZERO,
				"height": cover_height,
				"preferred_shoulder_side": preferred_shoulder_side,
			}

	is_approaching_cover = false

	# 0c) Active 90-degree corner rounding arc (outer convex or inner concave).
	if is_rounding_corner:
		return _tick_corner_round(body, dt)

	var leaning: bool = peek_state == "left_peek" or peek_state == "right_peek"
	if leaning:
		_returning_from_lean = true
	elif _returning_from_lean:
		var back_v: Vector3 = body.global_position - _anchor
		back_v.y = 0.0
		if back_v.length() < 0.1:
			_returning_from_lean = false
	if not leaning and not _returning_from_lean:
		_anchor = body.global_position
	var pos: Vector3 = Vector3(_anchor.x, body.global_position.y, _anchor.z)

	# 1) Map movement input cleanly in world space (fixes camera-parallel W-shimmy & pull-away detach).
	var vf: Vector3 = _flat(view_forward)
	var side_sign: float = 1.0
	var view_right: Vector3 = cover_tangent
	if vf != Vector3.ZERO:
		view_right = vf.cross(Vector3.UP).normalized()
		side_sign = 1.0 if view_right.dot(cover_tangent) >= 0.0 else -1.0

	var world_intent: Vector3 = Vector3(move_world.x, 0.0, move_world.z)
	var lateral: float = 0.0
	var back_pull: float = 0.0
	if world_intent.length_squared() > 0.0004:
		var wi: Vector3 = world_intent.limit_length(1.0)
		lateral = clampf(wi.dot(cover_tangent), -1.0, 1.0)
		back_pull = wi.dot(cover_normal)
	elif move_input.length_squared() > 0.0004 and vf != Vector3.ZERO:
		# Reconstruct world intent for callers that haven't passed move_world yet.
		# Works identically for AI (where view_forward == -cover_normal and move_input is cover-local)
		# and desktop players (where move_input is camera-relative Input.get_vector).
		var recon: Vector3 = (view_right * move_input.x - vf * move_input.y).limit_length(1.0)
		lateral = clampf(recon.dot(cover_tangent), -1.0, 1.0)
		back_pull = recon.dot(cover_normal)
	else:
		lateral = clampf(move_input.x * side_sign, -1.0, 1.0)
		back_pull = move_input.y

	# Detach by pulling away from the cover normal for 0.20 s (camera-angle independent).
	if back_pull > DETACH_BACK_INPUT and absf(lateral) < 0.6:
		_back_timer += dt
		if _back_timer >= DETACH_BACK_TIME:
			exit_cover("pull_back")
			return {"active": false, "detach": true, "velocity": Vector3.ZERO}
	else:
		_back_timer = 0.0

	# 2) Re-acquire the surface under the trooper (handles curved walls and adjacent props).
	var probe_h: float = KNEE_HEIGHT if cover_type == "low" else WAIST_HEIGHT
	var surface: Dictionary = _surface_at(space, pos, probe_h)
	if surface.is_empty() and probe_h != KNEE_HEIGHT:
		# Catch transitions where high cover steps down into low cover right beside it.
		surface = _surface_at(space, pos, KNEE_HEIGHT)
	if surface.is_empty():
		_lost_timer += dt
		if _lost_timer > LOST_COVER_GRACE:
			exit_cover("lost_surface")
			return {"active": false, "detach": true, "velocity": Vector3.ZERO}
	else:
		_lost_timer = 0.0
		var new_col: Variant = surface.get("collider", null)
		if _is_collider_ripped(new_col):
			exit_cover("cover_ripped")
			return {"active": false, "detach": true, "velocity": Vector3.ZERO}
		cover_collider = new_col
		var n: Vector3 = _flat(surface["normal"] as Vector3)
		if n != Vector3.ZERO:
			cover_normal = cover_normal.slerp(n, 1.0 - exp(-10.0 * dt)).normalized()
			cover_tangent = Vector3.UP.cross(cover_normal).normalized()
		var sp: Vector3 = surface["position"]
		cover_point = Vector3(sp.x, pos.y, sp.z)

		# Live high <-> low cover re-evaluation as the trooper slides across stepped cover.
		if peek_state == "none":
			_height_recheck_timer += dt
			if _height_recheck_timer >= HEIGHT_RECHECK_INTERVAL:
				_height_recheck_timer = 0.0
				var head_blocked: bool = _is_head_blocked(space, sp, cover_normal, pos.y, cover_collider)
				var h: float = _measure_height(space, sp, cover_normal, pos.y, head_blocked)
				if not head_blocked and h < LOW_COVER_MIN - 0.08:
					exit_cover("cover_too_low")
					return {"active": false, "detach": true, "velocity": Vector3.ZERO}
				cover_height = h
				if cover_type == "low" and (head_blocked or h >= LOW_TO_HIGH_HEIGHT):
					cover_type = "high"
					cover_type_changed.emit("high")
				elif cover_type == "high" and not head_blocked and h <= HIGH_TO_LOW_HEIGHT and h >= LOW_COVER_MIN - 0.04:
					cover_type = "low"
					cover_type_changed.emit("low")

	# 3) Edge scan on both sides.
	var edge_probe_h: float = KNEE_HEIGHT if cover_type == "low" else WAIST_HEIGHT
	right_edge_distance = _edge_distance(space, pos, 1.0, edge_probe_h)
	left_edge_distance = _edge_distance(space, pos, -1.0, edge_probe_h)
	at_right_edge = right_edge_distance <= EDGE_LOOKAHEAD
	at_left_edge = left_edge_distance <= EDGE_LOOKAHEAD

	if absf(lateral) < 0.15:
		lateral = 0.0
	if lateral != 0.0:
		last_lateral_sign = signf(lateral)

	# 4) Peek handling (zero mid-wall ghost-slide, look-biased pillar lean).
	var prev_peek: String = peek_state
	var desired_peek: String = "none"
	if is_aiming:
		if cover_type == "low":
			desired_peek = "top_peek"
		else:
			desired_peek = _choose_lean_side(vf, side_sign)
	_set_peek(desired_peek)
	peek_blend = move_toward(peek_blend, 1.0 if peek_state != "none" else 0.0, dt * 7.5)

	# Clear manual L3 shoulder override only when the player moves laterally along cover or changes peek state.
	var moved_laterally: bool = (lateral > 0.0 and not at_right_edge) or (lateral < 0.0 and not at_left_edge)
	if peek_state != prev_peek or (peek_state == "none" and moved_laterally):
		_manual_shoulder_override = false

	# Auto-shoulder preference tracking: left edge/peek -> left shoulder, right -> right shoulder.
	if not _manual_shoulder_override:
		if peek_state == "left_peek":
			preferred_shoulder_side = -1.0 * side_sign
		elif peek_state == "right_peek":
			preferred_shoulder_side = 1.0 * side_sign
		elif at_left_edge and not at_right_edge:
			preferred_shoulder_side = -1.0 * side_sign
		elif at_right_edge and not at_left_edge:
			preferred_shoulder_side = 1.0 * side_sign
		elif lateral != 0.0:
			preferred_shoulder_side = signf(lateral) * side_sign

	# 5) 90-degree corner rounding checks (outer convex pillars/crates + inner concave corners).
	if peek_state == "none":
		var pushing_right_edge: bool = lateral > 0.65 and at_right_edge
		var pushing_left_edge: bool = lateral < -0.65 and at_left_edge
		if pushing_right_edge or pushing_left_edge:
			var push_side: float = 1.0 if pushing_right_edge else -1.0
			if _corner_push_side != push_side:
				_corner_push_side = push_side
				_corner_push_timer = 0.0
			_corner_push_timer += dt
			if _corner_push_timer >= CORNER_HOLD_TIME:
				_corner_push_timer = 0.0
				if _try_start_outer_corner_round(space, body, pos, push_side):
					return _tick_corner_round(body, dt)
		else:
			_corner_push_timer = 0.0
			_corner_push_side = 0.0

		# Inner concave corner check when shimmying freely toward an intersecting perpendicular wall.
		if absf(lateral) > 0.35:
			var move_side: float = signf(lateral)
			var edge_blocked: bool = (move_side > 0.0 and at_right_edge) or (move_side < 0.0 and at_left_edge)
			if not edge_blocked:
				if _try_start_inner_corner_round(space, body, pos, move_side, edge_probe_h):
					return _tick_corner_round(body, dt)
	else:
		_corner_push_timer = 0.0
		_corner_push_side = 0.0

	# 6) Weighted Division 2 lateral shimmy (disabled while popped out), stopping cleanly at corners.
	var desired_lat_vel: Vector3 = Vector3.ZERO
	if peek_state == "none" and lateral != 0.0:
		var blocked: bool = (lateral > 0.0 and at_right_edge) or (lateral < 0.0 and at_left_edge)
		if not blocked:
			desired_lat_vel = cover_tangent * lateral * SHIMMY_SPEED
		else:
			lateral = 0.0
	_cur_lateral_vel = _cur_lateral_vel.move_toward(desired_lat_vel, SHIMMY_ACCEL * dt)
	var lateral_vel: Vector3 = _cur_lateral_vel

	# 7) Weighted snap toward surface (+ clearance-validated lean step-out for high cover peeks).
	var target: Vector3 = cover_point + cover_normal * SURFACE_OFFSET
	var desired_lean: Vector3 = Vector3.ZERO
	if peek_state == "left_peek" or peek_state == "right_peek":
		var edge_d: float = right_edge_distance if _lean_side > 0.0 else left_edge_distance
		if edge_d <= EDGE_SCAN_MAX + 0.18:
			var step_out: float = clampf(edge_d + PEEK_EDGE_MARGIN, 0.22, EDGE_SCAN_MAX + PEEK_EDGE_MARGIN)
			step_out = _clamp_lean_clearance(space, pos, _lean_side, step_out)
			desired_lean = cover_tangent * _lean_side * step_out * peek_blend
	_lean_smooth = _lean_smooth.lerp(desired_lean, 1.0 - exp(-7.5 * dt))
	var lean_offset: Vector3 = _lean_smooth
	target += lean_offset
	var delta_to_target: Vector3 = target - body.global_position
	delta_to_target.y = 0.0
	var snap_vel: Vector3 = delta_to_target * SNAP_GAIN
	if snap_vel.length() > SNAP_MAX_SPEED:
		snap_vel = snap_vel.normalized() * SNAP_MAX_SPEED
	# Do not let snap fight the shimmy along the tangent.
	if lateral_vel.length_squared() > 0.01:
		snap_vel -= cover_tangent * snap_vel.dot(cover_tangent)

	var stance: String = "stand"
	if cover_type == "low" and peek_state != "top_peek":
		stance = "crouch"

	return {
		"active": true,
		"detach": false,
		"approaching": false,
		"rounding_corner": false,
		"c2c_dashing": false,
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
		"preferred_shoulder_side": preferred_shoulder_side,
	}


## Returns true when the trooper is protected against an attacker standing at from_pos.
func is_protected_from(from_pos: Vector3) -> bool:
	if not in_cover or is_c2c_dashing or peek_state != "none":
		return false
	var to_attacker: Vector3 = _flat(from_pos - cover_point)
	return to_attacker != Vector3.ZERO and to_attacker.normalized().dot(-cover_normal) > 0.25


# -----------------------------------------------------------------------------
# Corner Rounding (Outer Convex + Inner Concave)
# -----------------------------------------------------------------------------

func _try_start_outer_corner_round(space: PhysicsDirectSpaceState3D, body: CharacterBody3D, pos: Vector3, side: float) -> bool:
	var edge_d: float = right_edge_distance if side > 0.0 else left_edge_distance
	if edge_d > EDGE_LOOKAHEAD + 0.16:
		return false
	var side_dir: Vector3 = cover_tangent * side
	var corner_edge: Vector3 = cover_point + side_dir * (edge_d + 0.06)
	var apex_pos: Vector3 = corner_edge + side_dir * SURFACE_OFFSET + cover_normal * SURFACE_OFFSET
	apex_pos.y = pos.y

	# Confirm clear path laterally to the outer corner apex.
	if not _ray(space, pos + Vector3.UP * WAIST_HEIGHT, apex_pos + Vector3.UP * WAIST_HEIGHT).is_empty():
		return false

	# Probe inward around the 90-degree corner at two depths (handles sharp crates and beveled pillars).
	var wrap_hit: Dictionary = {}
	for depth_back in [SURFACE_OFFSET + 0.34, SURFACE_OFFSET + 0.58]:
		var probe_from: Vector3 = apex_pos - cover_normal * depth_back
		var hit_w: Dictionary = _ray(
			space,
			probe_from + Vector3.UP * WAIST_HEIGHT,
			probe_from + Vector3.UP * WAIST_HEIGHT - side_dir * 0.95
		)
		if hit_w.is_empty():
			hit_w = _ray(
				space,
				probe_from + Vector3.UP * KNEE_HEIGHT,
				probe_from + Vector3.UP * KNEE_HEIGHT - side_dir * 0.95
			)
		if not hit_w.is_empty():
			wrap_hit = hit_w
			break
	if wrap_hit.is_empty():
		return false

	var wn_raw: Vector3 = wrap_hit["normal"]
	if absf(wn_raw.y) > MAX_NORMAL_Y:
		return false
	var new_n: Vector3 = _flat(wn_raw)
	if new_n == Vector3.ZERO:
		return false
	if absf(new_n.dot(cover_normal)) >= 0.65:
		return false
	if new_n.dot(side_dir) < 0.30:
		return false

	var new_col: Variant = wrap_hit.get("collider", null)
	if _is_collider_ripped(new_col):
		return false

	var wp: Vector3 = wrap_hit["position"]
	var raw_stand: Vector3 = Vector3(wp.x, pos.y, wp.z) + new_n * SURFACE_OFFSET
	var floor_hit: Dictionary = _ray(
		space,
		raw_stand + Vector3.UP * 0.65,
		raw_stand - Vector3.UP * 0.85,
		false
	)
	if floor_hit.is_empty() or (floor_hit["normal"] as Vector3).y < 0.7:
		return false
	var floor_y: float = float((floor_hit["position"] as Vector3).y)
	if absf(floor_y - pos.y) > 0.45:
		return false

	var new_pt: Vector3 = Vector3(wp.x, floor_y, wp.z)
	var new_stand: Vector3 = new_pt + new_n * SURFACE_OFFSET
	var head_blocked: bool = _is_head_blocked(space, wp, new_n, floor_y, new_col)
	var new_h: float = _measure_height(space, wp, new_n, floor_y, head_blocked)
	var new_type: String = _classify_cover(new_h, head_blocked)
	if new_type == "none":
		return false
	if _capsule_blocked(space, new_stand, 1.18 if new_type == "low" else 1.66):
		return false

	is_rounding_corner = true
	_corner_round_t = 0.0
	_corner_round_side = side
	_corner_round_is_inner = false
	_corner_p0 = body.global_position
	_corner_p1 = Vector3(apex_pos.x, lerpf(pos.y, floor_y, 0.5), apex_pos.z)
	_corner_p2 = new_stand
	var arc_len: float = _flat_dist(_corner_p0, _corner_p1) + _flat_dist(_corner_p1, _corner_p2)
	_corner_round_dur = maxf(CORNER_ROUND_DURATION, arc_len / CORNER_MAX_SPEED)
	_corner_start_normal = cover_normal
	_corner_end_normal = new_n
	_corner_end_point = new_pt
	_corner_end_type = new_type
	_corner_end_height = new_h
	_corner_end_collider = new_col
	_cur_lateral_vel = Vector3.ZERO
	corner_round_started.emit(side, false)
	return true


func _try_start_inner_corner_round(space: PhysicsDirectSpaceState3D, body: CharacterBody3D, pos: Vector3, side: float, probe_h: float) -> bool:
	var side_dir: Vector3 = cover_tangent * side
	var lat_hit: Dictionary = _ray(
		space,
		pos + Vector3.UP * probe_h,
		pos + Vector3.UP * probe_h + side_dir * (SURFACE_OFFSET + 0.24)
	)
	if lat_hit.is_empty():
		return false
	var ln_raw: Vector3 = lat_hit["normal"]
	if absf(ln_raw.y) > MAX_NORMAL_Y:
		return false
	var new_n: Vector3 = _flat(ln_raw)
	if new_n == Vector3.ZERO:
		return false
	# Perpendicular inward-facing wall facing against our shimmy direction.
	if new_n.dot(-side_dir) <= 0.55 or absf(new_n.dot(cover_normal)) >= 0.65:
		return false
	var new_col: Variant = lat_hit.get("collider", null)
	if _is_collider_ripped(new_col):
		return false

	var lp: Vector3 = lat_hit["position"]
	var new_pt: Vector3 = Vector3(lp.x, pos.y, lp.z)
	var new_stand: Vector3 = new_pt + new_n * SURFACE_OFFSET + cover_normal * 0.10
	new_stand.y = pos.y
	var head_blocked: bool = _is_head_blocked(space, lp, new_n, pos.y, new_col)
	var new_h: float = _measure_height(space, lp, new_n, pos.y, head_blocked)
	var new_type: String = _classify_cover(new_h, head_blocked)
	if new_type == "none":
		return false
	if _capsule_blocked(space, new_stand, 1.18 if new_type == "low" else 1.66):
		return false

	is_rounding_corner = true
	_corner_round_t = 0.0
	_corner_round_side = side
	_corner_round_is_inner = true
	_corner_p0 = body.global_position
	_corner_p1 = (body.global_position + new_stand) * 0.5 + (cover_normal + new_n).normalized() * 0.08
	_corner_p2 = new_stand
	var inner_arc_len: float = _flat_dist(_corner_p0, _corner_p1) + _flat_dist(_corner_p1, _corner_p2)
	_corner_round_dur = maxf(CORNER_INNER_DURATION, inner_arc_len / CORNER_MAX_SPEED)
	_corner_start_normal = cover_normal
	_corner_end_normal = new_n
	_corner_end_point = new_pt
	_corner_end_type = new_type
	_corner_end_height = new_h
	_corner_end_collider = new_col
	_cur_lateral_vel = Vector3.ZERO
	corner_round_started.emit(side, true)
	return true


func _tick_corner_round(body: CharacterBody3D, dt: float) -> Dictionary:
	if _is_collider_ripped(cover_collider) or _is_collider_ripped(_corner_end_collider):
		is_rounding_corner = false
		exit_cover("cover_ripped")
		return {"active": false, "detach": true, "velocity": Vector3.ZERO}

	_corner_round_t += dt / maxf(_corner_round_dur, 0.08)
	var s: float = clampf(_corner_round_t, 0.0, 1.0)
	var e: float = s * s * (3.0 - 2.0 * s)
	var q0: Vector3 = _corner_p0.lerp(_corner_p1, e)
	var q1: Vector3 = _corner_p1.lerp(_corner_p2, e)
	var target_pos: Vector3 = q0.lerp(q1, e)

	cover_normal = _corner_start_normal.slerp(_corner_end_normal, e).normalized()
	cover_tangent = Vector3.UP.cross(cover_normal).normalized()
	cover_point = Vector3(target_pos.x, body.global_position.y, target_pos.z) - cover_normal * SURFACE_OFFSET

	var delta_p: Vector3 = target_pos - body.global_position
	delta_p.y = 0.0
	var vel: Vector3 = (delta_p / maxf(dt, 0.008)).limit_length(CORNER_MAX_SPEED)

	var dist_to_end: float = _flat_dist(body.global_position, _corner_p2)
	var done_now: bool = false
	if _corner_round_t >= 1.0:
		if dist_to_end <= 0.28:
			done_now = true
		elif _corner_round_t < 1.45:
			var catchup: Vector3 = _corner_p2 - body.global_position
			catchup.y = 0.0
			vel = (catchup / maxf(dt, 0.008)).limit_length(CORNER_MAX_SPEED)
		else:
			is_rounding_corner = false
			_corner_end_collider = null
			exit_cover("blocked_corner")
			return {"active": false, "detach": true, "velocity": Vector3.ZERO}
	if done_now:
		is_rounding_corner = false
		cover_normal = _corner_end_normal
		cover_tangent = Vector3.UP.cross(cover_normal).normalized()
		cover_point = _corner_end_point
		cover_collider = _corner_end_collider
		_corner_end_collider = null
		cover_height = _corner_end_height
		_anchor = body.global_position
		if _corner_end_type != cover_type and _corner_end_type != "none":
			cover_type = _corner_end_type
			cover_type_changed.emit(cover_type)
		corner_round_finished.emit(cover_normal)

	return {
		"active": true,
		"detach": false,
		"approaching": false,
		"rounding_corner": not done_now,
		"c2c_dashing": false,
		"velocity": vel,
		"type": cover_type,
		"peek": "none",
		"peek_blend": 0.0,
		"stance": "crouch" if cover_type == "low" else "stand",
		"face_dir": -cover_normal,
		"lateral": _corner_round_side,
		"at_left_edge": false,
		"at_right_edge": false,
		"normal": cover_normal,
		"tangent": cover_tangent,
		"lean_offset": Vector3.ZERO,
		"height": cover_height,
		"preferred_shoulder_side": preferred_shoulder_side,
	}


# -----------------------------------------------------------------------------
# Cover-to-Cover Dash Execution
# -----------------------------------------------------------------------------

func _tick_c2c_dash(body: CharacterBody3D, move_input: Vector2, move_world: Vector3, dt: float) -> Dictionary:
	var dest_col: Variant = c2c_dest_info.get("collider", null)
	if _is_collider_ripped(dest_col):
		cancel_cover_to_cover("dest_ripped")
		return {"active": false, "detach": true, "velocity": Vector3.ZERO}

	# Allow clean back-pull cancel mid-dash.
	var dest_stand: Vector3 = c2c_dest_info.get("stand_pos", Vector3.ZERO) as Vector3
	var to_dest: Vector3 = dest_stand - body.global_position
	var y_delta: float = absf(to_dest.y)
	to_dest.y = 0.0
	var rem_total: float = to_dest.length()
	var travel_dir: Vector3 = to_dest.normalized() if rem_total > 0.01 else -cover_normal
	var cancel_pull: bool = false
	if move_world.length_squared() > 0.25:
		cancel_pull = Vector3(move_world.x, 0.0, move_world.z).normalized().dot(travel_dir) < -0.78
	elif move_input.y > 0.85:
		cancel_pull = true
	if cancel_pull:
		cancel_cover_to_cover("pull_back")
		return {"active": false, "detach": true, "velocity": Vector3.ZERO}

	# Stuck-abort guard so geometry traps never freeze a dash (snap-lock if already close & same floor).
	var snap_lock_on_stuck: bool = false
	_c2c_stuck_timer += dt
	if _c2c_stuck_timer >= C2C_STUCK_TIME:
		var prog: float = _flat_dist(body.global_position, _c2c_stuck_ref)
		_c2c_stuck_timer = 0.0
		_c2c_stuck_ref = body.global_position
		if prog < C2C_STUCK_MIN_PROGRESS:
			if rem_total <= 0.95 and y_delta <= 0.65:
				snap_lock_on_stuck = true
			else:
				cancel_cover_to_cover("stuck")
				return {"active": false, "detach": true, "velocity": Vector3.ZERO}

	# Advance along spline waypoints.
	while _c2c_wp_idx < c2c_path.size() - 1:
		var wp_cur: Vector3 = c2c_path[_c2c_wp_idx]
		if _flat_dist(body.global_position, wp_cur) <= 0.48 and absf(wp_cur.y - body.global_position.y) <= 0.95:
			_c2c_wp_idx += 1
		else:
			break

	if (rem_total <= C2C_ARRIVE_DIST and y_delta <= 0.65) or snap_lock_on_stuck:
		var finished_info: Dictionary = c2c_dest_info.duplicate()
		is_c2c_dashing = false
		is_approaching_cover = false
		_approaching = false
		c2c_path = PackedVector3Array()
		c2c_dest_info = {}
		_lock_to_info(finished_info, false)
		_anchor = body.global_position
		_play_cover_snap_sfx(body.global_position)
		cover_dash_finished.emit(true, "arrived")
		return {
			"active": true,
			"detach": false,
			"approaching": false,
			"rounding_corner": false,
			"c2c_dashing": false,
			"c2c_sliding": false,
			"velocity": Vector3.ZERO,
			"type": cover_type,
			"peek": "none",
			"peek_blend": 0.0,
			"stance": "crouch" if cover_type == "low" else "stand",
			"face_dir": -cover_normal,
			"lateral": 0.0,
			"at_left_edge": false,
			"at_right_edge": false,
			"normal": cover_normal,
			"tangent": cover_tangent,
			"lean_offset": Vector3.ZERO,
			"height": cover_height,
			"preferred_shoulder_side": preferred_shoulder_side,
		}

	var wp: Vector3 = c2c_path[_c2c_wp_idx] if _c2c_wp_idx < c2c_path.size() else dest_stand
	var seg_vec: Vector3 = wp - body.global_position
	seg_vec.y = 0.0
	var move_dir: Vector3 = seg_vec.normalized() if seg_vec.length_squared() > 0.0004 else travel_dir
	var sliding_in: bool = rem_total <= C2C_SLIDE_DIST
	var target_spd: float = C2C_SPEED
	if sliding_in:
		var k: float = clampf(rem_total / C2C_SLIDE_DIST, 0.28, 1.0)
		target_spd = lerpf(3.2, C2C_SPEED, k)
	_c2c_cur_vel = _c2c_cur_vel.move_toward(move_dir * target_spd, APPROACH_ACCEL * dt)
	var dest_normal: Vector3 = _flat(c2c_dest_info.get("normal", cover_normal) as Vector3)
	var face_dir: Vector3 = move_dir if rem_total > 0.85 else (-dest_normal)

	return {
		"active": true,
		"detach": false,
		"approaching": true,
		"approach_dist": rem_total,
		"approach_speed": _c2c_cur_vel.length(),
		"approach_dir": move_dir,
		"sliding_in": sliding_in,
		"rounding_corner": false,
		"c2c_dashing": true,
		"c2c_sliding": sliding_in,
		"velocity": _c2c_cur_vel,
		"type": str(c2c_dest_info.get("cover_type", "low")),
		"peek": "none",
		"peek_blend": 0.0,
		"stance": "crouch",
		"face_dir": face_dir,
		"lateral": 0.0,
		"at_left_edge": false,
		"at_right_edge": false,
		"normal": dest_normal,
		"tangent": Vector3.UP.cross(dest_normal).normalized(),
		"lean_offset": Vector3.ZERO,
		"height": float(c2c_dest_info.get("height", 1.0)),
		"preferred_shoulder_side": preferred_shoulder_side,
	}


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------

func _choose_lean_side(view_forward: Vector3 = Vector3.ZERO, side_sign: float = 1.0) -> String:
	var right_ok: bool = right_edge_distance <= EDGE_SCAN_MAX
	var left_ok: bool = left_edge_distance <= EDGE_SCAN_MAX
	# Require at least one valid edge within EDGE_SCAN_MAX before permitting high-cover side peek.
	if not right_ok and not left_ok:
		return "none"
	if _lean_side != 0.0 and peek_state != "none":
		var cur_d: float = right_edge_distance if _lean_side > 0.0 else left_edge_distance
		if cur_d <= EDGE_SCAN_MAX + 0.18:
			return "right_peek" if _lean_side > 0.0 else "left_peek"
	if right_ok and left_ok:
		# Pillars & narrow crates: bias toward camera look direction, then closer edge, then current shoulder.
		var look_dot: float = view_forward.dot(cover_tangent) if view_forward != Vector3.ZERO else 0.0
		if absf(look_dot) > 0.16:
			_lean_side = 1.0 if look_dot > 0.0 else -1.0
		elif absf(right_edge_distance - left_edge_distance) >= 0.18:
			_lean_side = 1.0 if right_edge_distance < left_edge_distance else -1.0
		else:
			var shoulder_on_tangent: float = preferred_shoulder_side * side_sign
			_lean_side = 1.0 if shoulder_on_tangent >= 0.0 else -1.0
	elif right_ok:
		_lean_side = 1.0
	else:
		_lean_side = -1.0
	return "right_peek" if _lean_side > 0.0 else "left_peek"


func _clamp_lean_clearance(space: PhysicsDirectSpaceState3D, pos: Vector3, side: float, desired_step: float) -> float:
	var step_out: float = desired_step
	var dir: Vector3 = cover_tangent * side
	# 1) Lateral wall clearance check so peeking never clips into an intersecting wall.
	var lat_hit: Dictionary = _ray(
		space,
		pos + Vector3.UP * WAIST_HEIGHT,
		pos + Vector3.UP * WAIST_HEIGHT + dir * (step_out + 0.25)
	)
	if not lat_hit.is_empty():
		var hit_d: float = _flat_dist(pos, lat_hit["position"] as Vector3)
		step_out = minf(step_out, maxf(0.0, hit_d - 0.34))
	# 2) Floor safety check so leaning out near a balcony drop doesn't push off into thin air.
	if step_out > 0.12:
		var dest: Vector3 = pos + dir * step_out
		var floor_hit: Dictionary = _ray(space, dest + Vector3.UP * 0.5, dest - Vector3.UP * 0.85, false)
		if floor_hit.is_empty() or (floor_hit["normal"] as Vector3).y < 0.65:
			step_out *= 0.35
	return step_out


func _set_peek(state: String) -> void:
	if state == peek_state:
		return
	peek_state = state
	if state == "none":
		_lean_side = 0.0
	peek_changed.emit(state)


func _is_collider_ripped(col: Variant) -> bool:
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
		if rb.linear_velocity.length_squared() > PROP_RIP_SPEED * PROP_RIP_SPEED:
			return true
	return false


func _surface_at(space: PhysicsDirectSpaceState3D, pos: Vector3, height: float) -> Dictionary:
	var from: Vector3 = pos + Vector3.UP * height + cover_normal * 0.05
	var hit: Dictionary = _ray(space, from, from - cover_normal * (SURFACE_OFFSET + 0.95))
	if hit.is_empty():
		return {}
	if absf((hit["normal"] as Vector3).y) > MAX_NORMAL_Y:
		return {}
	return hit


## Distance to the cover corner along +/- tangent (INF if no corner within EDGE_SCAN_MAX).
func _edge_distance(space: PhysicsDirectSpaceState3D, pos: Vector3, side: float, height: float) -> float:
	var d: float = EDGE_SCAN_STEP
	while d <= EDGE_SCAN_MAX + 0.001:
		var sample: Vector3 = pos + cover_tangent * side * d
		var from: Vector3 = sample + Vector3.UP * height + cover_normal * 0.05
		var hit: Dictionary = _ray(space, from, from - cover_normal * (SURFACE_OFFSET + 0.75))
		if hit.is_empty() or absf((hit["normal"] as Vector3).y) > MAX_NORMAL_Y:
			return maxf(d - EDGE_SCAN_STEP, 0.0)
		d += EDGE_SCAN_STEP
	return INF


func _play_cover_snap_sfx(world_pos: Vector3) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var am: Node = get_node_or_null("/root/AudioManager")
	if am == null or not am.has_method("play_3d"):
		return
	if am.has_method("get_stream") and am.call("get_stream", "cover_snap_armor") != null:
		am.call("play_3d", "cover_snap_armor", world_pos + Vector3.UP * 0.8, -6.5, 0.06, 1.0)
	else:
		# Low, muffled mechanical/plastoid fallback before Wave B1 wires cover_snap_armor.
		am.call("play_3d", "armor_impact", world_pos + Vector3.UP * 0.8, -11.5, 0.05, 0.68)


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


func _ray(space: PhysicsDirectSpaceState3D, from: Vector3, to: Vector3, back_faces: bool = true, hit_inside: bool = false) -> Dictionary:
	if _ray_query == null:
		_ray_query = PhysicsRayQueryParameters3D.new()
		_ray_query.collision_mask = COLLISION_MASK
		_ray_query.collide_with_areas = false
		_ray_query.collide_with_bodies = true
	_ray_query.from = from
	_ray_query.to = to
	_ray_query.exclude = _exclude
	_ray_query.hit_back_faces = back_faces
	_ray_query.hit_from_inside = hit_inside
	return space.intersect_ray(_ray_query)


static func _polyline_length(pts: PackedVector3Array) -> float:
	var total: float = 0.0
	for i in range(1, pts.size()):
		total += pts[i - 1].distance_to(pts[i])
	return total


static func _resample_polyline(pts: PackedVector3Array, step_len: float) -> PackedVector3Array:
	var out := PackedVector3Array()
	if pts.size() < 2:
		return pts
	out.append(pts[0])
	var accum: float = 0.0
	for i in range(1, pts.size()):
		var a: Vector3 = pts[i - 1]
		var b: Vector3 = pts[i]
		var seg_len: float = a.distance_to(b)
		if seg_len < 0.001:
			continue
		var dir: Vector3 = (b - a) / seg_len
		var pos: float = step_len - accum
		while pos <= seg_len:
			out.append(a + dir * pos)
			pos += step_len
		accum = seg_len - (pos - step_len)
	if out[out.size() - 1].distance_squared_to(pts[pts.size() - 1]) > 0.01:
		out.append(pts[pts.size() - 1])
	return out


static func _flat_dist(a: Vector3, b: Vector3) -> float:
	return Vector2(a.x - b.x, a.z - b.z).length()


static func _flat(v: Vector3) -> Vector3:
	var f: Vector3 = Vector3(v.x, 0.0, v.z)
	if f.length_squared() < 0.000001:
		return Vector3.ZERO
	return f.normalized()


static func _empty_info() -> Dictionary:
	return {
		"valid": false,
		"type": "none",
		"cover_type": "none",
		"point": Vector3.ZERO,
		"pos": Vector3.ZERO,
		"normal": Vector3.ZERO,
		"tangent": Vector3.ZERO,
		"height": 0.0,
		"distance": INF,
		"dist": INF,
		"stand_pos": Vector3.ZERO,
		"collider": null,
		"direction": Vector3.ZERO,
	}


static func _empty_c2c_info() -> Dictionary:
	return _empty_info()
