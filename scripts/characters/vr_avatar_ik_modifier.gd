class_name VRAvatarIKModifier
extends SkeletonModifier3D
## Upper-body analytical 2-bone IK + 100 ms Hermite/Slerp snapshot buffer + anatomical
## Spine2/Neck/Head split, wrist-derived elbow poles, post-IK hand rotations, 2H pommel IK,
## and quantized remote finger curl for Cross-Play VR avatars (v2.2.0).
##
## Attached to a remote VR player's 3rd-person Skeleton3D on Non-VR Desktop & other VR peers
## so everyone sees natural torso twist, crisp lightsaber/rifle aim, two-handed pommel grips,
## and responsive remote hand articulation in real time.

const SMOOTH_RATE := 18.0
const INTERP_DELAY_SEC := 0.100
const MAX_SNAPSHOTS := 12
const MAX_EXTRAPOLATION_SEC := 0.08
const MAX_HERMITE_SPEED_MPS := 12.0
const MAX_EXTRAP_SPEED_MPS := 6.0
const MAX_HEAD_YAW_DEG := 68.0
const MAX_HEAD_PITCH_DEG := 52.0
const MAX_HEAD_ROLL_DEG := 28.0
const HEAD_YAW_SPINE2_SHARE := 0.30
const HEAD_YAW_HEAD_SHARE := 0.70
const NECK_PITCH_SHARE := 0.30
const TWO_HAND_POMMEL_OFFSET_M := 0.14
const DEFAULT_HEAD_POS := Vector3(0.0, 1.62, 0.0)
const POLE_SMOOTH_RATE := 18.0
const FINGER_NAMES := ["Thumb", "Index", "Middle", "Ring", "Pinky"]

var owner_char: Node3D = null
var vr_active: bool = false
var is_left_handed: bool = false
var is_two_handing: bool = false
var blend_weight: float = 0.0

var _target_head_pos: Vector3 = DEFAULT_HEAD_POS
var _target_head_rot: Quaternion = Quaternion.IDENTITY
var _target_dom_pos: Vector3 = Vector3(0.24, 1.24, -0.34)
var _target_dom_rot: Quaternion = Quaternion.IDENTITY
var _target_off_pos: Vector3 = Vector3(-0.24, 1.22, -0.34)
var _target_off_rot: Quaternion = Quaternion.IDENTITY

var _cur_head_pos: Vector3 = DEFAULT_HEAD_POS
var _cur_head_rot: Quaternion = Quaternion.IDENTITY
var _cur_dom_pos: Vector3 = Vector3(0.24, 1.24, -0.34)
var _cur_dom_rot: Quaternion = Quaternion.IDENTITY
var _cur_off_pos: Vector3 = Vector3(-0.24, 1.22, -0.34)
var _cur_off_rot: Quaternion = Quaternion.IDENTITY

var _cur_l_grip: float = 0.0
var _cur_l_trig: float = 0.0
var _cur_r_grip: float = 0.0
var _cur_r_trig: float = 0.0
var _has_finger_curl: bool = false
var _has_sample: bool = false

# Timestamped ring/snapshot buffer for 100 ms jitter-free Hermite + Slerp interpolation.
var _snapshots: Array[Dictionary] = []
var _sim_clock: float = 0.0

# Smoothed wrist-derived elbow poles in skeleton space
var _cur_r_pole: Vector3 = Vector3(-0.78, -0.54, -0.30).normalized()
var _cur_l_pole: Vector3 = Vector3(0.78, -0.54, -0.30).normalized()
var _has_poles: bool = false

# Diagnostics / unit-test inspection state
var _applied_spine2_yaw: float = 0.0
var _applied_head_yaw: float = 0.0
var _applied_neck_pitch: float = 0.0
var _resolved_dom_ik_pos: Vector3 = Vector3(0.24, 1.24, -0.34)
var _resolved_off_ik_pos: Vector3 = Vector3(-0.24, 1.22, -0.34)
var _resolved_r_hand_rot_applied: bool = false
var _resolved_l_hand_rot_applied: bool = false

var _cached_skel_id: int = 0
var _head_idx: int = -1
var _neck_idx: int = -1
var _spine2_idx: int = -1
var _r_arm_idx: int = -1
var _r_fore_idx: int = -1
var _r_hand_idx: int = -1
var _l_arm_idx: int = -1
var _l_fore_idx: int = -1
var _l_hand_idx: int = -1
var _r_finger_bones: Array[Dictionary] = []
var _l_finger_bones: Array[Dictionary] = []


## Backward-compatible positional setter (preserves 7-arg CharacterBase RPC signature)
## plus optional extended fields (two_hand, head_pos, quantized grip/trigger bytes, timestamp).
func set_vr_targets(
	head_rot: Quaternion,
	dom_pos: Vector3,
	dom_rot: Quaternion,
	off_pos: Vector3,
	off_rot: Quaternion,
	left_handed: bool = false,
	snap: bool = false,
	two_hand: Variant = null,
	head_pos: Vector3 = DEFAULT_HEAD_POS,
	l_grip_q: int = -1,
	l_trig_q: int = -1,
	r_grip_q: int = -1,
	r_trig_q: int = -1,
	timestamp_sec: float = -1.0
) -> void:
	var eff_two_hand: bool = false
	if two_hand != null:
		eff_two_hand = bool(two_hand)
	elif owner_char != null and is_instance_valid(owner_char):
		if owner_char.has_method("is_remote_vr_two_handed"):
			eff_two_hand = bool(owner_char.call("is_remote_vr_two_handed"))
		elif "_vr_remote_flags" in owner_char:
			eff_two_hand = (int(owner_char.get("_vr_remote_flags")) & 2) != 0
	var pkt: Dictionary = {
		"head_pos": head_pos,
		"head_rot": head_rot,
		"dom_pos": dom_pos,
		"dom_rot": dom_rot,
		"off_pos": off_pos,
		"off_rot": off_rot,
		"left_handed": left_handed,
		"two_hand": eff_two_hand,
	}
	if l_grip_q >= 0:
		pkt["l_grip_q"] = l_grip_q
	if l_trig_q >= 0:
		pkt["l_trig_q"] = l_trig_q
	if r_grip_q >= 0:
		pkt["r_grip_q"] = r_grip_q
	if r_trig_q >= 0:
		pkt["r_trig_q"] = r_trig_q
	push_vr_pose_packet(pkt, timestamp_sec, snap)


## Alias for push_vr_pose_packet for convenient dict-based callers & tests.
func set_vr_pose_packet(pkt: Dictionary, timestamp_sec: float = -1.0, snap: bool = false) -> void:
	push_vr_pose_packet(pkt, timestamp_sec, snap)


## Pushes a compact VR pose dictionary into the 100 ms timestamped snapshot buffer.
## 100% backward-compatible with legacy/partial packets missing head_pos, two_hand, or grip/trig bytes.
func push_vr_pose_packet(pkt: Dictionary, timestamp_sec: float = -1.0, snap: bool = false) -> void:
	if pkt.is_empty():
		return
	vr_active = true
	var vr_flags := int(pkt.get("vr_flags", 0))
	var left_handed := bool(pkt.get("left_handed", (vr_flags & 1) != 0))
	var two_hand := bool(pkt.get("two_hand", (vr_flags & 2) != 0))
	if not pkt.has("two_hand") and not pkt.has("vr_flags") and owner_char != null and is_instance_valid(owner_char):
		if owner_char.has_method("is_remote_vr_two_handed"):
			two_hand = bool(owner_char.call("is_remote_vr_two_handed"))

	var head_pos: Vector3 = pkt.get("head_pos", _target_head_pos if _has_sample else DEFAULT_HEAD_POS) as Vector3
	var head_rot: Quaternion = _extract_quat(pkt, "head_rot", "head_basis", _target_head_rot if _has_sample else Quaternion.IDENTITY)

	var dom_pos: Vector3 = _target_dom_pos
	var dom_rot: Quaternion = _target_dom_rot
	var off_pos: Vector3 = _target_off_pos
	var off_rot: Quaternion = _target_off_rot
	if pkt.has("dom_pos") or pkt.has("off_pos"):
		if pkt.has("dom_pos"):
			dom_pos = pkt["dom_pos"] as Vector3
		if pkt.has("dom_rot"):
			dom_rot = _safe_quat(pkt["dom_rot"] as Quaternion)
		if pkt.has("off_pos"):
			off_pos = pkt["off_pos"] as Vector3
		if pkt.has("off_rot"):
			off_rot = _safe_quat(pkt["off_rot"] as Quaternion)
	elif pkt.has("l_pos") or pkt.has("r_pos"):
		var lp: Vector3 = pkt.get("l_pos", dom_pos if left_handed else off_pos) as Vector3
		var lr: Quaternion = _safe_quat(pkt.get("l_rot", dom_rot if left_handed else off_rot) as Quaternion)
		var rp: Vector3 = pkt.get("r_pos", off_pos if left_handed else dom_pos) as Vector3
		var rr: Quaternion = _safe_quat(pkt.get("r_rot", off_rot if left_handed else dom_rot) as Quaternion)
		dom_pos = lp if left_handed else rp
		dom_rot = lr if left_handed else rr
		off_pos = rp if left_handed else lp
		off_rot = rr if left_handed else lr

	var has_q := pkt.has("l_grip_q") or pkt.has("l_trig_q") or pkt.has("r_grip_q") or pkt.has("r_trig_q")
	var l_grip := _decode_byte_or(pkt, "l_grip_q", _cur_l_grip)
	var l_trig := _decode_byte_or(pkt, "l_trig_q", _cur_l_trig)
	var r_grip := _decode_byte_or(pkt, "r_grip_q", _cur_r_grip)
	var r_trig := _decode_byte_or(pkt, "r_trig_q", _cur_r_trig)
	if has_q:
		_has_finger_curl = true

	var snap_t: float
	if timestamp_sec >= 0.0:
		snap_t = timestamp_sec
	elif pkt.has("timestamp"):
		snap_t = float(pkt["timestamp"])
	else:
		snap_t = _sim_clock

	if not _has_sample or snap:
		_sim_clock = snap_t
	else:
		_sim_clock = maxf(_sim_clock, snap_t)

	is_left_handed = left_handed
	is_two_handing = two_hand
	_target_head_pos = head_pos
	_target_head_rot = head_rot
	_target_dom_pos = dom_pos
	_target_dom_rot = dom_rot
	_target_off_pos = off_pos
	_target_off_rot = off_rot

	var entry: Dictionary = {
		"t": snap_t,
		"head_pos": head_pos,
		"head_rot": head_rot,
		"dom_pos": dom_pos,
		"dom_rot": dom_rot,
		"off_pos": off_pos,
		"off_rot": off_rot,
		"left_handed": left_handed,
		"two_hand": two_hand,
		"l_grip": l_grip,
		"l_trig": l_trig,
		"r_grip": r_grip,
		"r_trig": r_trig,
	}

	if not _has_sample or snap:
		_snapshots.clear()
		_snapshots.append(entry)
		_apply_sampled_state(entry)
		_has_sample = true
		if snap:
			blend_weight = 1.0
		return

	if not _snapshots.is_empty():
		var last_t := float(_snapshots[_snapshots.size() - 1]["t"])
		if snap_t < last_t - 0.0001:
			return # Drop stale out-of-order packet
		if absf(snap_t - last_t) <= 0.0001:
			_snapshots[_snapshots.size() - 1] = entry
			return
	_snapshots.append(entry)
	while _snapshots.size() > MAX_SNAPSHOTS:
		_snapshots.pop_front()


func clear_vr_active() -> void:
	vr_active = false
	_snapshots.clear()


func get_snapshot_count() -> int:
	return _snapshots.size()


func get_smoothed_head_local_pos() -> Vector3:
	return _cur_head_pos


func get_smoothed_head_world_pos() -> Vector3:
	if owner_char == null or not is_instance_valid(owner_char) or not owner_char.is_inside_tree():
		return _cur_head_pos
	return owner_char.global_transform * _cur_head_pos


func get_smoothed_head_rot() -> Quaternion:
	return _cur_head_rot


func get_smoothed_dom_world_transform() -> Transform3D:
	if owner_char == null or not is_instance_valid(owner_char) or not owner_char.is_inside_tree():
		return Transform3D(Basis(_cur_dom_rot), _cur_dom_pos)
	return owner_char.global_transform * Transform3D(Basis(_cur_dom_rot), _cur_dom_pos)


func get_smoothed_off_world_transform() -> Transform3D:
	if owner_char == null or not is_instance_valid(owner_char) or not owner_char.is_inside_tree():
		return Transform3D(Basis(_cur_off_rot), _cur_off_pos)
	return owner_char.global_transform * Transform3D(Basis(_cur_off_rot), _cur_off_pos)


func get_head_yaw_split() -> Dictionary:
	return {
		"spine2_yaw": _applied_spine2_yaw,
		"head_yaw": _applied_head_yaw,
		"neck_pitch": _applied_neck_pitch,
		"spine2_share": HEAD_YAW_SPINE2_SHARE,
		"head_share": HEAD_YAW_HEAD_SHARE,
	}


func get_resolved_hand_targets() -> Dictionary:
	return {
		"dom_pos": _resolved_dom_ik_pos,
		"off_pos": _resolved_off_ik_pos,
		"two_hand": is_two_handing,
		"r_hand_rot_applied": _resolved_r_hand_rot_applied,
		"l_hand_rot_applied": _resolved_l_hand_rot_applied,
	}


func get_remote_finger_curls() -> Dictionary:
	return {
		"l_grip": _cur_l_grip,
		"l_trig": _cur_l_trig,
		"r_grip": _cur_r_grip,
		"r_trig": _cur_r_trig,
		"active": _has_finger_curl,
	}


func get_last_elbow_poles() -> Dictionary:
	return {
		"right": _cur_r_pole,
		"left": _cur_l_pole,
	}


## Evaluates the timestamped snapshot buffer at `sample_time` using Cubic Hermite position
## interpolation, Quaternion Slerp rotations, and clamped extrapolation (<= MAX_EXTRAPOLATION_SEC).
func sample_buffered_pose(sample_time: float) -> Dictionary:
	var n := _snapshots.size()
	if n == 0:
		return {}
	if n == 1:
		return _snapshots[0].duplicate()
	var t_first := float(_snapshots[0]["t"])
	var t_last := float(_snapshots[n - 1]["t"])
	if sample_time <= t_first:
		return _snapshots[0].duplicate()
	if sample_time >= t_last:
		var last := _snapshots[n - 1]
		var prev := _snapshots[n - 2]
		var seg_dt := maxf(float(last["t"]) - float(prev["t"]), 0.001)
		var extrap_dt := clampf(sample_time - t_last, 0.0, MAX_EXTRAPOLATION_SEC)
		var v_head := ((last["head_pos"] as Vector3) - (prev["head_pos"] as Vector3)) / seg_dt
		var v_dom := ((last["dom_pos"] as Vector3) - (prev["dom_pos"] as Vector3)) / seg_dt
		var v_off := ((last["off_pos"] as Vector3) - (prev["off_pos"] as Vector3)) / seg_dt
		var out := last.duplicate()
		out["t"] = t_last + extrap_dt
		out["head_pos"] = (last["head_pos"] as Vector3) + v_head.limit_length(MAX_EXTRAP_SPEED_MPS) * extrap_dt
		out["dom_pos"] = (last["dom_pos"] as Vector3) + v_dom.limit_length(MAX_EXTRAP_SPEED_MPS) * extrap_dt
		out["off_pos"] = (last["off_pos"] as Vector3) + v_off.limit_length(MAX_EXTRAP_SPEED_MPS) * extrap_dt
		return out

	# Locate bracket [i1, i2] such that t1 <= sample_time <= t2
	var i1 := 0
	for i in range(n - 1):
		if float(_snapshots[i + 1]["t"]) >= sample_time:
			i1 = i
			break
	var i2 := i1 + 1
	var s1 := _snapshots[i1]
	var s2 := _snapshots[i2]
	var t1 := float(s1["t"])
	var t2 := float(s2["t"])
	var dt_seg := maxf(t2 - t1, 0.0001)
	var u := clampf((sample_time - t1) / dt_seg, 0.0, 1.0)
	var s0: Dictionary = _snapshots[i1 - 1] if i1 > 0 else {}
	var s3: Dictionary = _snapshots[i2 + 1] if i2 + 1 < n else {}

	return {
		"t": sample_time,
		"head_pos": _hermite_snapshot_vec3(s0, s1, s2, s3, "head_pos", u, dt_seg),
		"head_rot": (s1["head_rot"] as Quaternion).slerp(s2["head_rot"] as Quaternion, u).normalized(),
		"dom_pos": _hermite_snapshot_vec3(s0, s1, s2, s3, "dom_pos", u, dt_seg),
		"dom_rot": (s1["dom_rot"] as Quaternion).slerp(s2["dom_rot"] as Quaternion, u).normalized(),
		"off_pos": _hermite_snapshot_vec3(s0, s1, s2, s3, "off_pos", u, dt_seg),
		"off_rot": (s1["off_rot"] as Quaternion).slerp(s2["off_rot"] as Quaternion, u).normalized(),
		"left_handed": bool(s2["left_handed"]),
		"two_hand": bool(s2["two_hand"]),
		"l_grip": lerpf(float(s1["l_grip"]), float(s2["l_grip"]), u),
		"l_trig": lerpf(float(s1["l_trig"]), float(s2["l_trig"]), u),
		"r_grip": lerpf(float(s1["r_grip"]), float(s2["r_grip"]), u),
		"r_trig": lerpf(float(s1["r_trig"]), float(s2["r_trig"]), u),
	}


## Advances the snapshot buffer clock by `delta` and updates smoothed pose fields (callable in tests).
func advance_interpolation(delta: float) -> void:
	var dt := maxf(delta, 0.0)
	_sim_clock += dt
	if _snapshots.is_empty():
		return
	var render_t := _sim_clock - INTERP_DELAY_SEC
	var sampled := sample_buffered_pose(render_t)
	if not sampled.is_empty():
		_apply_sampled_state(sampled)


## Computes the saber pommel IK offset for the off-hand during two-handed saber combat.
static func compute_two_hand_pommel_pos(dom_pos: Vector3, dom_rot: Quaternion) -> Vector3:
	var saber_axis := Basis(_safe_quat(dom_rot)).orthonormalized().y
	return dom_pos - saber_axis * TWO_HAND_POMMEL_OFFSET_M


## Dynamic wrist-derived anatomical elbow pole in Mixamo skeleton space (-X = right, +X = left, +Z = forward).
static func compute_avatar_elbow_pole(hand_skel_basis: Basis, is_right_arm: bool) -> Vector3:
	var side_sign := 1.0 if is_right_arm else -1.0
	var base_pole := Vector3(-0.78 * side_sign, -0.54, -0.30).normalized()
	var b := hand_skel_basis.orthonormalized()
	# VRHandVisual frame transformed into skeleton space: -Y = ulnar/pinky, +X * side_sign = outward dorsal
	var wrist_hint := (-b.y * 0.60 + b.x * (0.40 * side_sign))
	if wrist_hint.length_squared() > 0.0001:
		wrist_hint = wrist_hint.normalized()
	else:
		wrist_hint = base_pole
	var blended := base_pole * 0.58 + wrist_hint * 0.42
	if blended.length_squared() < 0.0004:
		return base_pole
	return blended.normalized()


func _apply_sampled_state(sampled: Dictionary) -> void:
	_cur_head_pos = sampled["head_pos"] as Vector3
	_cur_head_rot = _safe_quat(sampled["head_rot"] as Quaternion)
	_cur_dom_pos = sampled["dom_pos"] as Vector3
	_cur_dom_rot = _safe_quat(sampled["dom_rot"] as Quaternion)
	_cur_off_pos = sampled["off_pos"] as Vector3
	_cur_off_rot = _safe_quat(sampled["off_rot"] as Quaternion)
	is_left_handed = bool(sampled["left_handed"])
	is_two_handing = bool(sampled["two_hand"])
	_cur_l_grip = clampf(float(sampled["l_grip"]), 0.0, 1.0)
	_cur_l_trig = clampf(float(sampled["l_trig"]), 0.0, 1.0)
	_cur_r_grip = clampf(float(sampled["r_grip"]), 0.0, 1.0)
	_cur_r_trig = clampf(float(sampled["r_trig"]), 0.0, 1.0)


func _cache_bones(skel: Skeleton3D) -> void:
	var sid := skel.get_instance_id()
	if sid == _cached_skel_id:
		return
	_cached_skel_id = sid
	_head_idx = skel.find_bone("Head")
	_neck_idx = skel.find_bone("Neck")
	_spine2_idx = skel.find_bone("Spine2")
	_r_arm_idx = skel.find_bone("RightArm")
	_r_fore_idx = skel.find_bone("RightForeArm")
	_r_hand_idx = skel.find_bone("RightHand")
	_l_arm_idx = skel.find_bone("LeftArm")
	_l_fore_idx = skel.find_bone("LeftForeArm")
	_l_hand_idx = skel.find_bone("LeftHand")
	_r_finger_bones = _cache_side_finger_bones(skel, true, _r_hand_idx)
	_l_finger_bones = _cache_side_finger_bones(skel, false, _l_hand_idx)


static func _cache_side_finger_bones(skel: Skeleton3D, is_right: bool, hand_idx: int) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	if hand_idx < 0:
		return out
	var side_cap := "Right" if is_right else "Left"
	var hand_grest := skel.get_bone_global_rest(hand_idx).basis.orthonormalized()
	var palm_dir := hand_grest.z.normalized() # Mixamo +Z_hand points out of palm for both hands
	var across_dir := (-hand_grest.x if is_right else hand_grest.x).normalized()
	for fn in FINGER_NAMES:
		for phalanx in [1, 2, 3]:
			var b_idx := skel.find_bone("%sHand%s%d" % [side_cap, fn, phalanx])
			var c_idx := skel.find_bone("%sHand%s%d" % [side_cap, fn, phalanx + 1])
			if b_idx < 0 or c_idx < 0:
				continue
			var b_grest := skel.get_bone_global_rest(b_idx)
			var c_grest := skel.get_bone_global_rest(c_idx)
			var span := c_grest.origin - b_grest.origin
			if span.length_squared() < 0.00001:
				continue
			var bone_dir := span.normalized()
			var curl_target := (palm_dir * 0.72 + across_dir * 0.68).normalized() if fn == "Thumb" else palm_dir
			var world_axis := bone_dir.cross(curl_target)
			if world_axis.length_squared() < 0.0001:
				world_axis = hand_grest.x
			else:
				world_axis = world_axis.normalized()
			var local_axis := (b_grest.basis.inverse() * world_axis).normalized()
			out.append({
				"idx": b_idx,
				"finger": fn,
				"phalanx": phalanx,
				"rest_q": skel.get_bone_rest(b_idx).basis.get_rotation_quaternion(),
				"local_axis": local_axis,
			})
	return out


func _is_two_hand_saber_active() -> bool:
	if not is_two_handing:
		return false
	if owner_char != null and is_instance_valid(owner_char):
		var team_v: Variant = owner_char.get("team")
		if team_v is String and String(team_v) == "trooper":
			return false
		if owner_char.has_method("is_remote_vr_saber_holstered") and bool(owner_char.call("is_remote_vr_saber_holstered")):
			return false
	return true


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

	advance_interpolation(dt)

	# 1. Anatomical Head Yaw Split (30% Spine2 + 70% Head) + subtle Neck pitch distribution!
	#    Applied BEFORE arm IK so shoulders naturally turn with Spine2 before solving elbow/wrist targets.
	var eul := _cur_head_rot.get_euler()
	var pitch := clampf(eul.x, -deg_to_rad(MAX_HEAD_PITCH_DEG), deg_to_rad(MAX_HEAD_PITCH_DEG))
	var yaw := clampf(eul.y, -deg_to_rad(MAX_HEAD_YAW_DEG), deg_to_rad(MAX_HEAD_YAW_DEG))
	var roll := clampf(eul.z, -deg_to_rad(MAX_HEAD_ROLL_DEG), deg_to_rad(MAX_HEAD_ROLL_DEG))
	# VisualRoot is rotated PI around Y vs CharacterBody3D: +yaw stays +Y, pitch/roll negate into skeleton frame.
	var spine2_yaw := yaw * HEAD_YAW_SPINE2_SHARE * blend_weight
	var head_yaw := yaw * HEAD_YAW_HEAD_SHARE * blend_weight
	var neck_pitch := (-pitch * NECK_PITCH_SHARE * blend_weight) if _neck_idx >= 0 else 0.0
	var head_pitch := -pitch * ((1.0 - NECK_PITCH_SHARE) if _neck_idx >= 0 else 1.0) * blend_weight
	var head_roll := -roll * blend_weight
	_applied_spine2_yaw = spine2_yaw
	_applied_head_yaw = head_yaw
	_applied_neck_pitch = neck_pitch

	# Subtle upper-body lean from room-scale HMD head_pos offset (0 when at default head_pos)
	var lean_pitch := clampf(-(_cur_head_pos.z - DEFAULT_HEAD_POS.z) * 0.45, -0.20, 0.20) * blend_weight
	var lean_roll := clampf(-(_cur_head_pos.x - DEFAULT_HEAD_POS.x) * 0.45, -0.18, 0.18) * blend_weight
	if _spine2_idx >= 0 and (absf(spine2_yaw) > 0.0005 or absf(lean_pitch) > 0.0005 or absf(lean_roll) > 0.0005):
		_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(lean_pitch, spine2_yaw, lean_roll)))
	if _neck_idx >= 0 and absf(neck_pitch) > 0.0005:
		_apply_skel_space_delta_rot(skel, _neck_idx, _euler_to_quat(Vector3(neck_pitch, 0.0, 0.0)))
	if _head_idx >= 0:
		_apply_skel_space_delta_rot(skel, _head_idx, _euler_to_quat(Vector3(head_pitch, head_yaw, head_roll)))

	# 2. Resolve Dominant & Off-Hand IK Targets (with 2H Saber Pommel IK lock when two_hand is active!)
	var eff_dom_pos := _cur_dom_pos
	var eff_dom_rot := _cur_dom_rot
	var eff_off_pos := _cur_off_pos
	var eff_off_rot := _cur_off_rot
	if _is_two_hand_saber_active():
		eff_off_pos = compute_two_hand_pommel_pos(eff_dom_pos, eff_dom_rot)
		eff_off_rot = eff_dom_rot
	_resolved_dom_ik_pos = eff_dom_pos
	_resolved_off_ik_pos = eff_off_pos

	var char_to_skel := skel.global_transform.affine_inverse() * owner_char.global_transform
	var char_to_skel_basis := char_to_skel.basis.orthonormalized()
	var r_char_pos := eff_off_pos if is_left_handed else eff_dom_pos
	var r_char_rot := eff_off_rot if is_left_handed else eff_dom_rot
	var l_char_pos := eff_dom_pos if is_left_handed else eff_off_pos
	var l_char_rot := eff_dom_rot if is_left_handed else eff_off_rot

	var r_skel_pos := char_to_skel * r_char_pos
	var l_skel_pos := char_to_skel * l_char_pos
	var r_skel_basis := (char_to_skel_basis * Basis(r_char_rot)).orthonormalized()
	var l_skel_basis := (char_to_skel_basis * Basis(l_char_rot)).orthonormalized()

	# 3. Dynamic Wrist-Derived Elbow Poles (smoothly damped to eliminate elbow flips/jitter)
	var tgt_r_pole := compute_avatar_elbow_pole(r_skel_basis, true)
	var tgt_l_pole := compute_avatar_elbow_pole(l_skel_basis, false)
	if not _has_poles:
		_cur_r_pole = tgt_r_pole
		_cur_l_pole = tgt_l_pole
		_has_poles = true
	else:
		var pk := 1.0 - exp(-POLE_SMOOTH_RATE * dt)
		var nr := _cur_r_pole.lerp(tgt_r_pole, pk)
		var nl := _cur_l_pole.lerp(tgt_l_pole, pk)
		_cur_r_pole = nr.normalized() if nr.length_squared() > 0.0004 else tgt_r_pole
		_cur_l_pole = nl.normalized() if nl.length_squared() > 0.0004 else tgt_l_pole

	# 4. Solve Analytical 2-Bone Arm IK for Right & Left Arms
	_solve_two_bone_arm(skel, _r_arm_idx, _r_fore_idx, _r_hand_idx, r_skel_pos, _cur_r_pole, blend_weight)
	_solve_two_bone_arm(skel, _l_arm_idx, _l_fore_idx, _l_hand_idx, l_skel_pos, _cur_l_pole, blend_weight)

	# 5. Apply Interpolated Hand Bone Rotations Explicitly Post-Arm-Solve!
	_resolved_r_hand_rot_applied = _apply_hand_rotation(skel, _r_hand_idx, r_skel_basis, true, blend_weight)
	_resolved_l_hand_rot_applied = _apply_hand_rotation(skel, _l_hand_idx, l_skel_basis, false, blend_weight)

	# 6. Apply Quantized Remote Finger Curl onto Avatar Hand Phalanges (when finger bones & grip bytes exist)
	if _has_finger_curl:
		_apply_remote_finger_curls(skel, _r_finger_bones, _cur_r_grip, _cur_r_trig, blend_weight)
		_apply_remote_finger_curls(skel, _l_finger_bones, _cur_l_grip, _cur_l_trig, blend_weight)


static func _apply_hand_rotation(
	skel: Skeleton3D,
	hand_idx: int,
	hand_skel_basis: Basis,
	is_right_hand: bool,
	weight: float
) -> bool:
	if hand_idx < 0 or weight <= 0.001:
		return false
	var parent_idx := skel.get_bone_parent(hand_idx)
	if parent_idx < 0:
		return false
	var vb := hand_skel_basis.orthonormalized()
	# Mixamo hand rest axes verified from Jedi/Trooper GLBs:
	# RightHand: +X = thumb, +Y = fingers (-vb.z), +Z = palm (-vb.x)
	# LeftHand:  +X = pinky (-vb.y), +Y = fingers (-vb.z), +Z = palm (+vb.x)
	var target_g: Basis = Basis(vb.y, -vb.z, -vb.x).orthonormalized() if is_right_hand else Basis(-vb.y, -vb.z, vb.x).orthonormalized()
	var p_b := skel.get_bone_global_pose(parent_idx).basis.orthonormalized()
	var target_local_q := (p_b.transposed() * target_g).orthonormalized().get_rotation_quaternion()
	var cur_local_q := skel.get_bone_pose_rotation(hand_idx)
	skel.set_bone_pose_rotation(hand_idx, cur_local_q.slerp(target_local_q, weight).normalized())
	skel.force_update_bone_child_transform(hand_idx)
	return true


static func _apply_remote_finger_curls(
	skel: Skeleton3D,
	finger_bones: Array[Dictionary],
	grip: float,
	trig: float,
	weight: float
) -> void:
	if finger_bones.is_empty() or weight <= 0.001:
		return
	var g := clampf(grip, 0.0, 1.0)
	var tr := clampf(trig, 0.0, 1.0)
	for entry in finger_bones:
		var fn := str(entry["finger"])
		var ph := int(entry["phalanx"])
		var ang := 0.0
		if fn == "Thumb":
			var base_t := 0.52 if ph == 1 else (0.48 if ph == 2 else 0.34)
			ang = base_t * lerpf(0.10, 1.0, g)
		elif fn == "Index":
			var base_i := 0.90 if ph == 1 else (1.10 if ph == 2 else 0.78)
			ang = base_i * lerpf(0.08, 1.0, tr)
		else:
			var base_g := 0.96 if ph == 1 else (1.16 if ph == 2 else 0.82)
			ang = base_g * lerpf(0.08, 1.0, g)
		var b_idx := int(entry["idx"])
		var rest_q: Quaternion = entry["rest_q"]
		var local_axis: Vector3 = entry["local_axis"]
		var target_q := (rest_q * Quaternion(local_axis, ang)).normalized()
		var cur_q := skel.get_bone_pose_rotation(b_idx)
		skel.set_bone_pose_rotation(b_idx, cur_q.slerp(target_q, weight).normalized())


static func _hermite_snapshot_vec3(
	s0: Dictionary,
	s1: Dictionary,
	s2: Dictionary,
	s3: Dictionary,
	key: String,
	u: float,
	dt_seg: float
) -> Vector3:
	var p1: Vector3 = s1[key] as Vector3
	var p2: Vector3 = s2[key] as Vector3
	var t1 := float(s1["t"])
	var t2 := float(s2["t"])
	var v1: Vector3
	if not s0.is_empty():
		var p0: Vector3 = s0[key] as Vector3
		var t0 := float(s0["t"])
		v1 = (p2 - p0) / maxf(t2 - t0, 0.0001)
	else:
		v1 = (p2 - p1) / dt_seg
	var v2: Vector3
	if not s3.is_empty():
		var p3: Vector3 = s3[key] as Vector3
		var t3 := float(s3["t"])
		v2 = (p3 - p1) / maxf(t3 - t1, 0.0001)
	else:
		v2 = (p2 - p1) / dt_seg
	var m1 := v1.limit_length(MAX_HERMITE_SPEED_MPS) * dt_seg
	var m2 := v2.limit_length(MAX_HERMITE_SPEED_MPS) * dt_seg
	var u2 := u * u
	var u3 := u2 * u
	var h00 := 2.0 * u3 - 3.0 * u2 + 1.0
	var h10 := u3 - 2.0 * u2 + u
	var h01 := -2.0 * u3 + 3.0 * u2
	var h11 := u3 - u2
	return p1 * h00 + m1 * h10 + p2 * h01 + m2 * h11


static func _safe_quat(q: Quaternion) -> Quaternion:
	return q.normalized() if q.length_squared() > 0.0001 else Quaternion.IDENTITY


static func _extract_quat(pkt: Dictionary, quat_key: String, basis_key: String, fallback: Quaternion) -> Quaternion:
	if pkt.has(quat_key) and pkt[quat_key] is Quaternion:
		return _safe_quat(pkt[quat_key] as Quaternion)
	if pkt.has(basis_key) and pkt[basis_key] is Basis:
		return (pkt[basis_key] as Basis).orthonormalized().get_rotation_quaternion()
	return _safe_quat(fallback)


static func _decode_byte_or(pkt: Dictionary, key: String, fallback: float) -> float:
	if not pkt.has(key):
		return fallback
	return clampf(float(int(pkt[key])) / 255.0, 0.0, 1.0)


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
