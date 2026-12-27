class_name CharacterIKModifier
extends SkeletonModifier3D
## Triple-A Procedural Character IK SkeletonModifier3D (v1.26.0).
##
## Runs cleanly between RagdollRecoverBlend and HitReactionModifier/PistolStanceModifier/RobeClothModifier:
##   1. Analytical 2-Bone Foot-IK on stairs, slopes and rubble (pelvis drop + Law-of-Cosines thigh/knee
##      bend + floor-normal ankle tilt, active when grounded and LOD tier == 0).
##   2. Procedural Look-At across Spine2 / Neck / Head tracking combat targets or camera look point
##      (clamped +/-52 deg yaw, +/-28 deg pitch, zero owl-neck twist behind back).
##   3. Upper-Body Aim Pitch (+/-32 deg for Troopers tracking vertical threats) & Athletic Turn/Strafe Lean
##      (+/-10 deg banking on rapid direction changes and sprints).

const FOOT_RAY_UP := 0.46
const FOOT_RAY_DOWN := 0.42
const FOOT_SOLE_HEIGHT := 0.085
const MAX_HIPS_DROP := 0.28
const MAX_FOOT_LIFT := 0.30
const MAX_ANKLE_TILT_RAD := 0.42 # ~24 deg

const MAX_LOOK_YAW_RAD := 0.907   # 52 deg
const MAX_LOOK_PITCH_RAD := 0.488 # 28 deg
const MAX_AIM_PITCH_RAD := 0.558  # 32 deg
const MAX_LEAN_ROLL_RAD := 0.175  # 10 deg
const MAX_LEAN_PITCH_RAD := 0.122 # 7 deg

@export var foot_ik_enabled: bool = true
@export var look_at_enabled: bool = true
@export var lean_enabled: bool = true

var owner_body: CharacterBody3D = null
var lod_tier: int = 0

var _has_look_target: bool = false
var _look_target_world: Vector3 = Vector3.ZERO
var _target_aim_pitch: float = 0.0
var _target_lean_roll: float = 0.0
var _target_lean_pitch: float = 0.0
var _is_grounded: bool = true
var _suppressed: bool = false

# Smoothed runtime state
var _cur_look_yaw: float = 0.0
var _cur_look_pitch: float = 0.0
var _cur_aim_pitch: float = 0.0
var _cur_lean_roll: float = 0.0
var _cur_lean_pitch: float = 0.0
var _cur_hips_drop: float = 0.0
var _cur_foot_l_y: float = 0.0
var _cur_foot_r_y: float = 0.0
var _cur_foot_l_normal: Vector3 = Vector3.UP
var _cur_foot_r_normal: Vector3 = Vector3.UP
var _foot_ray_accum: float = 0.0

var _cached_skel_id: int = 0
var _hips_idx: int = -1
var _spine_idx: int = -1
var _spine1_idx: int = -1
var _spine2_idx: int = -1
var _neck_idx: int = -1
var _head_idx: int = -1
var _l_upleg_idx: int = -1
var _l_leg_idx: int = -1
var _l_foot_idx: int = -1
var _r_upleg_idx: int = -1
var _r_leg_idx: int = -1
var _r_foot_idx: int = -1
var _l_thigh_len: float = 0.42
var _l_shin_len: float = 0.42
var _r_thigh_len: float = 0.42
var _r_shin_len: float = 0.42


func setup(body: CharacterBody3D) -> void:
	owner_body = body


func update_ik_inputs(
	look_target_world: Vector3,
	has_look_target: bool,
	aim_pitch_rad: float,
	lean_roll_rad: float,
	lean_pitch_rad: float,
	grounded: bool,
	suppressed: bool = false,
	p_lod_tier: int = 0
) -> void:
	_look_target_world = look_target_world
	_has_look_target = has_look_target
	_target_aim_pitch = clampf(aim_pitch_rad, -MAX_AIM_PITCH_RAD, MAX_AIM_PITCH_RAD)
	_target_lean_roll = clampf(lean_roll_rad, -MAX_LEAN_ROLL_RAD, MAX_LEAN_ROLL_RAD)
	_target_lean_pitch = clampf(lean_pitch_rad, -MAX_LEAN_PITCH_RAD, MAX_LEAN_PITCH_RAD)
	_is_grounded = grounded
	_suppressed = suppressed
	lod_tier = p_lod_tier


func get_hips_ik_offset() -> float:
	return _cur_hips_drop


func get_last_foot_offsets() -> Vector2:
	return Vector2(_cur_foot_l_y, _cur_foot_r_y)


func get_look_angles_deg() -> Vector2:
	return Vector2(rad_to_deg(_cur_look_yaw), rad_to_deg(_cur_look_pitch))


func get_lean_deg() -> Vector2:
	return Vector2(rad_to_deg(_cur_lean_roll), rad_to_deg(_cur_lean_pitch))


func get_aim_pitch_deg() -> float:
	return rad_to_deg(_cur_aim_pitch)


func _cache_bones(skel: Skeleton3D) -> void:
	var sid := skel.get_instance_id()
	if sid == _cached_skel_id:
		return
	_cached_skel_id = sid
	_hips_idx = skel.find_bone("Hips")
	_spine_idx = skel.find_bone("Spine")
	_spine1_idx = skel.find_bone("Spine1")
	_spine2_idx = skel.find_bone("Spine2")
	_neck_idx = skel.find_bone("Neck")
	_head_idx = skel.find_bone("Head")
	_l_upleg_idx = skel.find_bone("LeftUpLeg")
	_l_leg_idx = skel.find_bone("LeftLeg")
	_l_foot_idx = skel.find_bone("LeftFoot")
	_r_upleg_idx = skel.find_bone("RightUpLeg")
	_r_leg_idx = skel.find_bone("RightLeg")
	_r_foot_idx = skel.find_bone("RightFoot")
	if _l_upleg_idx >= 0 and _l_leg_idx >= 0 and _l_foot_idx >= 0:
		var lu := skel.get_bone_global_rest(_l_upleg_idx).origin
		var ll := skel.get_bone_global_rest(_l_leg_idx).origin
		var lf := skel.get_bone_global_rest(_l_foot_idx).origin
		_l_thigh_len = maxf(lu.distance_to(ll), 0.25)
		_l_shin_len = maxf(ll.distance_to(lf), 0.25)
	if _r_upleg_idx >= 0 and _r_leg_idx >= 0 and _r_foot_idx >= 0:
		var ru := skel.get_bone_global_rest(_r_upleg_idx).origin
		var rl := skel.get_bone_global_rest(_r_leg_idx).origin
		var rf := skel.get_bone_global_rest(_r_foot_idx).origin
		_r_thigh_len = maxf(ru.distance_to(rl), 0.25)
		_r_shin_len = maxf(rl.distance_to(rf), 0.25)


func _process_modification_with_delta(delta: float) -> void:
	var skel := get_skeleton()
	if skel == null:
		return
	_cache_bones(skel)
	var dt := clampf(delta, 0.0, 0.05)
	var k_fast := 1.0 - exp(-13.0 * dt) if dt > 0.0 else 1.0
	var k_med := 1.0 - exp(-9.5 * dt) if dt > 0.0 else 1.0

	var desired_yaw := 0.0
	var desired_pitch := 0.0
	if not _suppressed and look_at_enabled and _has_look_target and _head_idx >= 0:
		var head_world := skel.global_transform * skel.get_bone_global_pose(_head_idx).origin
		var to_t_world := _look_target_world - head_world
		if to_t_world.length_squared() > 0.04:
			var skel_inv_basis := skel.global_basis.orthonormalized().transposed()
			var local_dir := (skel_inv_basis * to_t_world).normalized()
			# Canonical skeleton space: +X = Left, +Y = Up, +Z = Forward.
			if local_dir.z > -0.15:
				var front_fade := clampf((local_dir.z + 0.15) / 0.45, 0.0, 1.0)
				desired_yaw = clampf(atan2(local_dir.x, maxf(local_dir.z, 0.12)), -MAX_LOOK_YAW_RAD, MAX_LOOK_YAW_RAD) * front_fade
				# +X pitch tilts head DOWN in canonical space (+Z -> -Y), so negate local_dir.y.
				desired_pitch = clampf(asin(clampf(-local_dir.y, -0.75, 0.75)), -MAX_LOOK_PITCH_RAD, MAX_LOOK_PITCH_RAD) * front_fade

	var desired_aim := 0.0 if _suppressed else _target_aim_pitch
	var desired_roll := 0.0 if (_suppressed or not lean_enabled) else _target_lean_roll
	var desired_lpitch := 0.0 if (_suppressed or not lean_enabled) else _target_lean_pitch

	_cur_look_yaw = lerpf(_cur_look_yaw, desired_yaw, k_med)
	_cur_look_pitch = lerpf(_cur_look_pitch, desired_pitch, k_med)
	_cur_aim_pitch = lerpf(_cur_aim_pitch, desired_aim, k_fast)
	_cur_lean_roll = lerpf(_cur_lean_roll, desired_roll, k_med)
	_cur_lean_pitch = lerpf(_cur_lean_pitch, desired_lpitch, k_med)

	# 1. Analytical 2-Bone Foot-IK (stairs, slopes, rubble)
	var foot_active := foot_ik_enabled and not _suppressed and _is_grounded and lod_tier == 0 and owner_body != null and is_instance_valid(owner_body)
	var target_l_y := 0.0
	var target_r_y := 0.0
	var target_l_n := Vector3.UP
	var target_r_n := Vector3.UP
	if foot_active and _l_foot_idx >= 0 and _r_foot_idx >= 0:
		var world := skel.get_world_3d()
		if world != null and world.direct_space_state != null:
			var l_res := _probe_foot_ground(skel, world.direct_space_state, _l_foot_idx)
			var r_res := _probe_foot_ground(skel, world.direct_space_state, _r_foot_idx)
			target_l_y = float(l_res["offset_y"])
			target_r_y = float(r_res["offset_y"])
			target_l_n = l_res["normal"] as Vector3
			target_r_n = r_res["normal"] as Vector3

	_cur_foot_l_y = lerpf(_cur_foot_l_y, target_l_y, k_fast)
	_cur_foot_r_y = lerpf(_cur_foot_r_y, target_r_y, k_fast)
	_cur_foot_l_normal = _cur_foot_l_normal.lerp(target_l_n, k_med).normalized()
	_cur_foot_r_normal = _cur_foot_r_normal.lerp(target_r_n, k_med).normalized()

	var target_hips_drop := clampf(minf(minf(_cur_foot_l_y, _cur_foot_r_y), 0.0), -MAX_HIPS_DROP, 0.0)
	_cur_hips_drop = lerpf(_cur_hips_drop, target_hips_drop, k_fast)

	# Apply Hips vertical settle for Foot-IK
	if absf(_cur_hips_drop) > 0.002 and _hips_idx >= 0:
		var h_pos := skel.get_bone_pose_position(_hips_idx)
		var skel_off := Vector3(0.0, _cur_hips_drop, 0.0)
		var hips_parent := skel.get_bone_parent(_hips_idx)
		var local_off := skel_off
		if hips_parent >= 0:
			local_off = skel.get_bone_global_pose(hips_parent).basis.orthonormalized().transposed() * skel_off
		skel.set_bone_pose_position(_hips_idx, h_pos + local_off)
		skel.force_update_bone_child_transform(_hips_idx)

	# Apply 2-bone analytical knee bend for any foot elevated above hips drop
	var lift_l := clampf(_cur_foot_l_y - _cur_hips_drop, 0.0, MAX_FOOT_LIFT)
	var lift_r := clampf(_cur_foot_r_y - _cur_hips_drop, 0.0, MAX_FOOT_LIFT)
	if lift_l > 0.008 and _l_upleg_idx >= 0 and _l_leg_idx >= 0:
		_apply_two_bone_leg_lift(skel, _l_upleg_idx, _l_leg_idx, _l_foot_idx, _l_thigh_len, _l_shin_len, lift_l, _cur_foot_l_normal)
	elif foot_active and _l_foot_idx >= 0 and _cur_foot_l_normal.dot(Vector3.UP) < 0.996:
		_apply_ankle_slope_tilt(skel, _l_foot_idx, _cur_foot_l_normal)

	if lift_r > 0.008 and _r_upleg_idx >= 0 and _r_leg_idx >= 0:
		_apply_two_bone_leg_lift(skel, _r_upleg_idx, _r_leg_idx, _r_foot_idx, _r_thigh_len, _r_shin_len, lift_r, _cur_foot_r_normal)
	elif foot_active and _r_foot_idx >= 0 and _cur_foot_r_normal.dot(Vector3.UP) < 0.996:
		_apply_ankle_slope_tilt(skel, _r_foot_idx, _cur_foot_r_normal)

	# 2. Athletic turn/strafe lean (Spine + Spine1) & vertical upper-body aim pitch (Spine1 + Spine2)
	if absf(_cur_lean_roll) > 0.002 or absf(_cur_lean_pitch) > 0.002:
		if _spine_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine_idx, _euler_to_quat(Vector3(_cur_lean_pitch * 0.45, 0.0, _cur_lean_roll * 0.45)))
		if _spine1_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(_cur_lean_pitch * 0.55, 0.0, _cur_lean_roll * 0.55)))

	if absf(_cur_aim_pitch) > 0.003:
		if _spine1_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(_cur_aim_pitch * 0.35, 0.0, 0.0)))
		if _spine2_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(_cur_aim_pitch * 0.65, 0.0, 0.0)))

	# 3. Procedural Look-At (Spine2 20% + Neck 32% + Head 48%)
	if absf(_cur_look_yaw) > 0.003 or absf(_cur_look_pitch) > 0.003:
		if _spine2_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(_cur_look_pitch * 0.18, _cur_look_yaw * 0.20, 0.0)))
		if _neck_idx >= 0:
			_apply_skel_space_delta_rot(skel, _neck_idx, _euler_to_quat(Vector3(_cur_look_pitch * 0.32, _cur_look_yaw * 0.32, 0.0)))
		if _head_idx >= 0:
			_apply_skel_space_delta_rot(skel, _head_idx, _euler_to_quat(Vector3(_cur_look_pitch * 0.50, _cur_look_yaw * 0.48, 0.0)))


func _probe_foot_ground(skel: Skeleton3D, space: PhysicsDirectSpaceState3D, foot_idx: int) -> Dictionary:
	var foot_world := skel.global_transform * skel.get_bone_global_pose(foot_idx).origin
	var body_y := owner_body.global_position.y
	# Only adjust feet that are near planted ground height (don't yank mid-stride swing foot down).
	var foot_height_above_body := foot_world.y - body_y
	if foot_height_above_body > 0.34:
		return {"offset_y": 0.0, "normal": Vector3.UP}
	var from := Vector3(foot_world.x, body_y + FOOT_RAY_UP, foot_world.z)
	var to := Vector3(foot_world.x, body_y - FOOT_RAY_DOWN, foot_world.z)
	var q := PhysicsRayQueryParameters3D.create(from, to, 1, [owner_body.get_rid()])
	q.collide_with_areas = false
	var hit := space.intersect_ray(q)
	if hit.is_empty():
		return {"offset_y": 0.0, "normal": Vector3.UP}
	var hit_pos: Vector3 = hit["position"]
	var hit_n: Vector3 = (hit["normal"] as Vector3).normalized()
	if hit_n.y < 0.58:
		return {"offset_y": 0.0, "normal": Vector3.UP}
	var delta_y := clampf(hit_pos.y - body_y, -MAX_HIPS_DROP, MAX_FOOT_LIFT)
	return {"offset_y": delta_y, "normal": hit_n}


func _apply_two_bone_leg_lift(
	skel: Skeleton3D,
	upleg_idx: int,
	leg_idx: int,
	foot_idx: int,
	l1: float,
	l2: float,
	lift_y: float,
	floor_normal: Vector3
) -> void:
	# Law-of-Cosines exact 2-bone knee shortening for raising the foot by `lift_y` meters.
	var max_reach := (l1 + l2) * 0.992
	var target_dist := clampf(max_reach - lift_y, absf(l1 - l2) + 0.06, max_reach)
	var cos_hip := clampf((l1 * l1 + target_dist * target_dist - l2 * l2) / maxf(2.0 * l1 * target_dist, 0.001), -1.0, 1.0)
	var cos_knee := clampf((l1 * l1 + l2 * l2 - target_dist * target_dist) / maxf(2.0 * l1 * l2, 0.001), -1.0, 1.0)
	var hip_bend := clampf(acos(cos_hip), 0.0, 0.95)
	var knee_bend := clampf(PI - acos(cos_knee), 0.0, 1.55)
	# Canonical Skeleton3D space: -X rotates downward thigh forward (+Z); +X bends shin backward (-Z).
	_apply_skel_space_delta_rot(skel, upleg_idx, _euler_to_quat(Vector3(-hip_bend, 0.0, 0.0)))
	_apply_skel_space_delta_rot(skel, leg_idx, _euler_to_quat(Vector3(knee_bend, 0.0, 0.0)))
	if foot_idx >= 0:
		# Counter-pitch foot level + match surface slope normal.
		_apply_skel_space_delta_rot(skel, foot_idx, _euler_to_quat(Vector3(-(knee_bend - hip_bend) * 0.72, 0.0, 0.0)))
		_apply_ankle_slope_tilt(skel, foot_idx, floor_normal)


func _apply_ankle_slope_tilt(skel: Skeleton3D, foot_idx: int, floor_normal: Vector3) -> void:
	var skel_inv_basis := skel.global_basis.orthonormalized().transposed()
	var n_loc := (skel_inv_basis * floor_normal).normalized()
	var pitch := clampf(atan2(n_loc.z, maxf(n_loc.y, 0.25)), -MAX_ANKLE_TILT_RAD, MAX_ANKLE_TILT_RAD)
	var roll := clampf(-atan2(n_loc.x, maxf(n_loc.y, 0.25)), -MAX_ANKLE_TILT_RAD, MAX_ANKLE_TILT_RAD)
	if absf(pitch) > 0.01 or absf(roll) > 0.01:
		_apply_skel_space_delta_rot(skel, foot_idx, _euler_to_quat(Vector3(pitch, 0.0, roll)))


static func _euler_to_quat(e: Vector3) -> Quaternion:
	var qy := Quaternion(Vector3.UP, e.y)
	var qx := Quaternion(Vector3.RIGHT, e.x)
	var qz := Quaternion(Vector3.BACK, e.z)
	return (qy * qx * qz).normalized()


static func _apply_skel_space_delta_rot(skel: Skeleton3D, bone_idx: int, skel_delta_q: Quaternion) -> void:
	if bone_idx < 0:
		return
	var parent_idx := skel.get_bone_parent(bone_idx)
	if parent_idx < 0:
		var cur_root := skel.get_bone_pose_rotation(bone_idx)
		skel.set_bone_pose_rotation(bone_idx, (skel_delta_q * cur_root).normalized())
		skel.force_update_bone_child_transform(bone_idx)
		return
	var p_b := skel.get_bone_global_pose(parent_idx).basis.orthonormalized()
	var cur_g := skel.get_bone_global_pose(bone_idx).basis.orthonormalized()
	var new_g := (Basis(skel_delta_q) * cur_g).orthonormalized()
	var new_local_q := (p_b.transposed() * new_g).orthonormalized().get_rotation_quaternion()
	skel.set_bone_pose_rotation(bone_idx, new_local_q)
	skel.force_update_bone_child_transform(bone_idx)
