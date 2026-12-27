class_name VRAvatarIKModifier
extends SkeletonModifier3D
## Upper-body analytical 2-bone IK + HMD head-tracking modifier for remote VR players (v1.23.0).
##
## Attached to a remote VR player's 3rd-person Skeleton3D on Non-VR Desktop & other VR peers
## so everyone sees the VR player's actual head tilt, lightsaber guard/slashes, Force hand
## reaches, blaster aiming, and Thermal Detonator throws in real time!

const SMOOTH_RATE := 18.0
const MAX_HEAD_YAW_DEG := 68.0
const MAX_HEAD_PITCH_DEG := 52.0
const MAX_HEAD_ROLL_DEG := 28.0

var owner_char: Node3D = null
var vr_active: bool = false
var is_left_handed: bool = false
var blend_weight: float = 0.0

var _target_head_rot: Quaternion = Quaternion.IDENTITY
var _target_dom_pos: Vector3 = Vector3(0.24, 1.24, -0.34)
var _target_dom_rot: Quaternion = Quaternion.IDENTITY
var _target_off_pos: Vector3 = Vector3(-0.24, 1.22, -0.34)
var _target_off_rot: Quaternion = Quaternion.IDENTITY

var _cur_head_rot: Quaternion = Quaternion.IDENTITY
var _cur_dom_pos: Vector3 = Vector3(0.24, 1.24, -0.34)
var _cur_dom_rot: Quaternion = Quaternion.IDENTITY
var _cur_off_pos: Vector3 = Vector3(-0.24, 1.22, -0.34)
var _cur_off_rot: Quaternion = Quaternion.IDENTITY
var _has_sample: bool = false

var _cached_skel_id: int = 0
var _head_idx: int = -1
var _spine2_idx: int = -1
var _r_arm_idx: int = -1
var _r_fore_idx: int = -1
var _r_hand_idx: int = -1
var _l_arm_idx: int = -1
var _l_fore_idx: int = -1
var _l_hand_idx: int = -1


func set_vr_targets(
	head_rot: Quaternion,
	dom_pos: Vector3,
	dom_rot: Quaternion,
	off_pos: Vector3,
	off_rot: Quaternion,
	left_handed: bool = false,
	snap: bool = false
) -> void:
	vr_active = true
	is_left_handed = left_handed
	_target_head_rot = head_rot.normalized() if head_rot.length_squared() > 0.0001 else Quaternion.IDENTITY
	_target_dom_pos = dom_pos
	_target_dom_rot = dom_rot.normalized() if dom_rot.length_squared() > 0.0001 else Quaternion.IDENTITY
	_target_off_pos = off_pos
	_target_off_rot = off_rot.normalized() if off_rot.length_squared() > 0.0001 else Quaternion.IDENTITY
	if not _has_sample or snap:
		_cur_head_rot = _target_head_rot
		_cur_dom_pos = _target_dom_pos
		_cur_dom_rot = _target_dom_rot
		_cur_off_pos = _target_off_pos
		_cur_off_rot = _target_off_rot
		_has_sample = true
		if snap:
			blend_weight = 1.0


func clear_vr_active() -> void:
	vr_active = false


func get_smoothed_dom_world_transform() -> Transform3D:
	if owner_char == null or not is_instance_valid(owner_char) or not owner_char.is_inside_tree():
		return Transform3D(Basis(_cur_dom_rot), _cur_dom_pos)
	return owner_char.global_transform * Transform3D(Basis(_cur_dom_rot), _cur_dom_pos)


func get_smoothed_off_world_transform() -> Transform3D:
	if owner_char == null or not is_instance_valid(owner_char) or not owner_char.is_inside_tree():
		return Transform3D(Basis(_cur_off_rot), _cur_off_pos)
	return owner_char.global_transform * Transform3D(Basis(_cur_off_rot), _cur_off_pos)


func _cache_bones(skel: Skeleton3D) -> void:
	var sid := skel.get_instance_id()
	if sid == _cached_skel_id:
		return
	_cached_skel_id = sid
	_head_idx = skel.find_bone("Head")
	_spine2_idx = skel.find_bone("Spine2")
	_r_arm_idx = skel.find_bone("RightArm")
	_r_fore_idx = skel.find_bone("RightForeArm")
	_r_hand_idx = skel.find_bone("RightHand")
	_l_arm_idx = skel.find_bone("LeftArm")
	_l_fore_idx = skel.find_bone("LeftForeArm")
	_l_hand_idx = skel.find_bone("LeftHand")


func _process_modification_with_delta(delta: float) -> void:
	var dt := maxf(delta, 0.001)
	var alive_ok := owner_char != null and is_instance_valid(owner_char) and not bool(owner_char.get("is_dead")) and not (owner_char.has_method("is_ragdoll_active") and bool(owner_char.call("is_ragdoll_active"))) and not bool(owner_char.get("is_force_grabbed")) and not bool(owner_char.get("is_force_held"))
	var want := 1.0 if (vr_active and _has_sample and alive_ok) else 0.0
	blend_weight = move_toward(blend_weight, want, dt * 8.0)
	if blend_weight <= 0.001:
		return
	var skel := get_skeleton()
	if skel == null or not skel.is_inside_tree() or not owner_char.is_inside_tree():
		return
	_cache_bones(skel)

	var sm := 1.0 - exp(-SMOOTH_RATE * dt)
	_cur_head_rot = _cur_head_rot.slerp(_target_head_rot, sm).normalized()
	_cur_dom_pos = _cur_dom_pos.lerp(_target_dom_pos, sm)
	_cur_dom_rot = _cur_dom_rot.slerp(_target_dom_rot, sm).normalized()
	_cur_off_pos = _cur_off_pos.lerp(_target_off_pos, sm)
	_cur_off_rot = _cur_off_rot.slerp(_target_off_rot, sm).normalized()

	var char_to_skel := skel.global_transform.affine_inverse() * owner_char.global_transform
	var r_char_pos := _cur_off_pos if is_left_handed else _cur_dom_pos
	var l_char_pos := _cur_dom_pos if is_left_handed else _cur_off_pos

	var r_skel_pos := char_to_skel * r_char_pos
	var l_skel_pos := char_to_skel * l_char_pos

	# Solve analytical 2-bone IK for Right & Left arms (Mixamo/glTF rig: -X = character right, +X = character left, +Z = forward)
	_solve_two_bone_arm(skel, _r_arm_idx, _r_fore_idx, _r_hand_idx, r_skel_pos, Vector3(-0.82, -0.50, -0.28).normalized(), blend_weight)
	_solve_two_bone_arm(skel, _l_arm_idx, _l_fore_idx, _l_hand_idx, l_skel_pos, Vector3(0.82, -0.50, -0.28).normalized(), blend_weight)

	# Drive Head orientation cleanly toward the VR player's HMD pitch/yaw/roll (anatomically clamped)
	if _head_idx >= 0:
		var eul := _cur_head_rot.get_euler()
		var pitch := clampf(eul.x, -deg_to_rad(MAX_HEAD_PITCH_DEG), deg_to_rad(MAX_HEAD_PITCH_DEG))
		var yaw := clampf(eul.y, -deg_to_rad(MAX_HEAD_YAW_DEG), deg_to_rad(MAX_HEAD_YAW_DEG))
		var roll := clampf(eul.z, -deg_to_rad(MAX_HEAD_ROLL_DEG), deg_to_rad(MAX_HEAD_ROLL_DEG))
		# VisualRoot is rotated PI around Y vs CharacterBody3D, so negate pitch/roll cleanly into Mixamo head frame
		var head_delta := Quaternion.from_euler(Vector3(-pitch, yaw, -roll))
		var rest_q := skel.get_bone_rest(_head_idx).basis.get_rotation_quaternion()
		var cur_q := skel.get_bone_pose_rotation(_head_idx)
		skel.set_bone_pose_rotation(_head_idx, cur_q.slerp((rest_q * head_delta).normalized(), blend_weight * 0.85))
		skel.force_update_bone_child_transform(_head_idx)


static func _solve_two_bone_arm(
	skel: Skeleton3D,
	arm_idx: int,
	fore_idx: int,
	hand_idx: int,
	target_skel_pos: Vector3,
	pole_dir_skel: Vector3,
	weight: float
) -> void:
	if arm_idx < 0 or fore_idx < 0 or hand_idx < 0 or weight <= 0.001:
		return
	var s_pos := skel.get_bone_global_pose(arm_idx).origin
	var e_pos := skel.get_bone_global_pose(fore_idx).origin
	var h_pos := skel.get_bone_global_pose(hand_idx).origin
	var l1 := s_pos.distance_to(e_pos)
	var l2 := e_pos.distance_to(h_pos)
	if l1 < 0.05 or l2 < 0.05:
		return

	var to_tgt := target_skel_pos - s_pos
	var d := to_tgt.length()
	var max_r := (l1 + l2) * 0.992
	var min_r := absf(l1 - l2) + 0.03
	if d < 0.001:
		return
	var clamped_tgt := target_skel_pos
	if d > max_r:
		clamped_tgt = s_pos + to_tgt * (max_r / d)
		to_tgt = clamped_tgt - s_pos
		d = max_r
	elif d < min_r:
		clamped_tgt = s_pos + to_tgt * (min_r / d)
		to_tgt = clamped_tgt - s_pos
		d = min_r

	var axis := to_tgt / d
	var cos_a := clampf((l1 * l1 + d * d - l2 * l2) / (2.0 * l1 * d), -0.999, 0.999)
	var sin_a := sqrt(maxf(0.0, 1.0 - cos_a * cos_a))
	var bend_n := pole_dir_skel - axis * pole_dir_skel.dot(axis)
	if bend_n.length_squared() < 0.0001:
		bend_n = Vector3.DOWN - axis * Vector3.DOWN.dot(axis)
	if bend_n.length_squared() < 0.0001:
		bend_n = Vector3.RIGHT
	bend_n = bend_n.normalized()

	var solved_e := s_pos + axis * (l1 * cos_a) + bend_n * (l1 * sin_a)
	var upper_dir := (solved_e - s_pos).normalized()
	var lower_dir := (clamped_tgt - solved_e).normalized()
	_align_bone_to_child(skel, arm_idx, fore_idx, upper_dir, weight)
	_align_bone_to_child(skel, fore_idx, hand_idx, lower_dir, weight)


static func _align_bone_to_child(
	skel: Skeleton3D,
	bone_idx: int,
	child_idx: int,
	target_dir: Vector3,
	weight: float
) -> void:
	if bone_idx < 0 or child_idx < 0 or weight <= 0.001:
		return
	var parent_idx := skel.get_bone_parent(bone_idx)
	if parent_idx < 0:
		return
	var bone_g := skel.get_bone_global_pose(bone_idx)
	var child_g := skel.get_bone_global_pose(child_idx)
	var span := child_g.origin - bone_g.origin
	if span.length_squared() < 0.00001:
		return
	var cur_dir := span.normalized()
	var d_dot := cur_dir.dot(target_dir)
	if d_dot > 0.9999:
		return
	var dq: Quaternion
	if d_dot < -0.9995:
		var perp := Vector3.UP.cross(cur_dir)
		if perp.length_squared() < 0.0001:
			perp = Vector3.RIGHT.cross(cur_dir)
		dq = Quaternion(perp.normalized(), PI)
	else:
		dq = Quaternion(cur_dir, target_dir)
	var cur_g := bone_g.basis.orthonormalized()
	var target_g := (Basis(dq) * cur_g).orthonormalized()
	var p_b := skel.get_bone_global_pose(parent_idx).basis.orthonormalized()
	var target_local_q := (p_b.transposed() * target_g).orthonormalized().get_rotation_quaternion()
	var cur_local_q := skel.get_bone_pose_rotation(bone_idx)
	skel.set_bone_pose_rotation(bone_idx, cur_local_q.slerp(target_local_q, weight))
	skel.force_update_bone_child_transform(bone_idx)
