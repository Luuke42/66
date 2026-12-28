class_name RagdollSystem
extends Node
## Runtime Jolt Physics humanoid ragdoll controller (11-limb PhysicalBoneSimulator3D).
##
## Features:
## - Builds exact bone-aligned CapsuleShape3D limbs directly from Skeleton3D rest poses
##   (supports both Order66Rig HeadTop_End and clone_501st Head_end).
## - Uses Godot 4.8 Generic 6DOF angular limits (degrees) with 16% joint clearance so
##   Jolt never fires penetration pops.
## - Layer 16 (ragdoll) collides with World (1) + PhysicsProps (4) only while active;
##   collision is fully disabled while living/animated (zero overhead on living actors).
## - Keeps RobeClothModifier positioned last on Skeleton3D so Jedi robes keep draping
##   dynamically over fallen and tumbling Jedi.
## - Smoothly transitions from thrown-alive ragdoll -> dead ragdoll (zero pop) AND
##   supports slerped pose recovery back into standing/get-up animation on survival.

const LAYER_WORLD := 1
const LAYER_PROP := 4
const LAYER_RAGDOLL := 16
const RAGDOLL_COLLISION_MASK := LAYER_WORLD | LAYER_PROP

const MAX_LAUNCH_SPEED := 32.0
const CAPSULE_LENGTH_SCALE := 0.84
const DEFAULT_LINEAR_DAMP := 0.25
const DEFAULT_ANGULAR_DAMP := 1.8
const DEFAULT_FRICTION := 0.80
const DEFAULT_BOUNCE := 0.08
const MAX_ACTIVE_RAGDOLLS_PC := 6
const MAX_ACTIVE_RAGDOLLS_MOBILE := 3

static var _active_ragdolls: Array[RagdollSystem] = []

## 11-limb canonical rig chain for Order66Rig / clone_501st.
const LIMB_SPECS := [
	{
		"bone": "Hips", "child": ["Spine1", "Spine"], "mass": 18.0, "radius": 0.13,
		"is_root": true,
	},
	{
		"bone": "Spine2", "child": ["Neck"], "mass": 22.0, "radius": 0.14,
		"x": [-28.0, 32.0], "y": [-25.0, 25.0], "z": [-22.0, 22.0],
	},
	{
		"bone": "Head", "child": ["HeadTop_End", "Head_end"], "mass": 5.5, "radius": 0.105,
		"x": [-35.0, 38.0], "y": [-40.0, 40.0], "z": [-22.0, 22.0],
	},
	{
		"bone": "LeftArm", "child": ["LeftForeArm"], "mass": 3.5, "radius": 0.06,
		"x": [-75.0, 85.0], "y": [-55.0, 55.0], "z": [-45.0, 45.0],
	},
	{
		"bone": "LeftForeArm", "child": ["LeftHand"], "mass": 2.5, "radius": 0.05,
		"x": [-115.0, 8.0], "y": [-15.0, 15.0], "z": [-25.0, 25.0],
	},
	{
		"bone": "RightArm", "child": ["RightForeArm"], "mass": 3.5, "radius": 0.06,
		"x": [-75.0, 85.0], "y": [-55.0, 55.0], "z": [-45.0, 45.0],
	},
	{
		"bone": "RightForeArm", "child": ["RightHand"], "mass": 2.5, "radius": 0.05,
		"x": [-115.0, 8.0], "y": [-15.0, 15.0], "z": [-25.0, 25.0],
	},
	{
		"bone": "LeftUpLeg", "child": ["LeftLeg"], "mass": 9.5, "radius": 0.085,
		"x": [-80.0, 40.0], "y": [-30.0, 35.0], "z": [-28.0, 28.0],
	},
	{
		"bone": "LeftLeg", "child": ["LeftFoot"], "mass": 6.5, "radius": 0.065,
		"x": [-8.0, 120.0], "y": [-12.0, 12.0], "z": [-12.0, 12.0],
	},
	{
		"bone": "RightUpLeg", "child": ["RightLeg"], "mass": 9.5, "radius": 0.085,
		"x": [-80.0, 40.0], "y": [-35.0, 30.0], "z": [-28.0, 28.0],
	},
	{
		"bone": "RightLeg", "child": ["RightFoot"], "mass": 6.5, "radius": 0.065,
		"x": [-8.0, 120.0], "y": [-12.0, 12.0], "z": [-12.0, 12.0],
	},
]


## Smoothly slerps bone poses from a snapshotted fallen ragdoll pose into live animation.
class RecoverBlendModifier extends SkeletonModifier3D:
	var _blending: bool = false
	var _elapsed: float = 0.0
	var _duration: float = 0.35
	var _start_rots: Array[Quaternion] = []
	var _hips_idx: int = -1
	var _start_hips_pos: Vector3 = Vector3.ZERO

	func begin_blend(start_rots: Array[Quaternion], hips_idx: int, start_hips_pos: Vector3, duration: float) -> void:
		_start_rots = start_rots
		_hips_idx = hips_idx
		_start_hips_pos = start_hips_pos
		_duration = maxf(duration, 0.05)
		_elapsed = 0.0
		_blending = true
		active = true
		influence = 1.0

	func cancel() -> void:
		_blending = false
		active = false

	func _process_modification_with_delta(delta: float) -> void:
		if not _blending:
			return
		var skel := get_skeleton()
		if skel == null:
			_blending = false
			active = false
			return
		_elapsed += maxf(delta, 0.0)
		var t := clampf(_elapsed / _duration, 0.0, 1.0)
		var smooth := t * t * (3.0 - 2.0 * t)
		var count := mini(skel.get_bone_count(), _start_rots.size())
		for i in count:
			var target_rot := skel.get_bone_pose_rotation(i)
			skel.set_bone_pose_rotation(i, _start_rots[i].slerp(target_rot, smooth))
		if _hips_idx >= 0 and _hips_idx < count:
			var target_pos := skel.get_bone_pose_position(_hips_idx)
			skel.set_bone_pose_position(_hips_idx, _start_hips_pos.lerp(target_pos, smooth))
		if t >= 1.0:
			_blending = false
			active = false


var is_permanent_dead: bool = false

var _skeleton: Skeleton3D = null
var _owner_char: Node3D = null
var _simulator: PhysicalBoneSimulator3D = null
var _recover_mod: RecoverBlendModifier = null
var _bones: Array[PhysicalBone3D] = []
var _hips_pb: PhysicalBone3D = null
var _spine_pb: PhysicalBone3D = null
var _hips_idx: int = -1
var _active: bool = false
var _cached_posed_rots: Array[Quaternion] = []
var _cached_hips_pos: Vector3 = Vector3.ZERO
var _has_posed_cache: bool = false
var _bound_limb_specs: Array[Dictionary] = []


## Caches limb bone indices without spawning Jolt PhysicalBone3D nodes until start_ragdoll().
func bind_skeleton(skel: Skeleton3D, owner_char: Node3D = null) -> bool:
	_clear_simulator()
	_skeleton = skel
	_owner_char = owner_char
	_active = false
	is_permanent_dead = false
	_bound_limb_specs.clear()
	if _skeleton == null:
		return false

	_hips_idx = _skeleton.find_bone("Hips")
	if _hips_idx < 0:
		return false

	for spec in LIMB_SPECS:
		var bone_name := str(spec["bone"])
		var b_idx := _skeleton.find_bone(bone_name)
		if b_idx < 0:
			continue
		var child_idx := _find_first_bone(spec["child"])
		_bound_limb_specs.append({
			"spec": spec,
			"b_idx": b_idx,
			"child_idx": child_idx,
		})
	return _bound_limb_specs.size() >= 6


func _ensure_simulator_built() -> bool:
	if _simulator != null and is_instance_valid(_simulator) and not _bones.is_empty():
		return true
	if _skeleton == null or not is_instance_valid(_skeleton) or _bound_limb_specs.is_empty():
		return false

	_simulator = PhysicalBoneSimulator3D.new()
	_simulator.name = "RagdollSimulator"
	_simulator.active = false
	_simulator.influence = 1.0
	_skeleton.add_child(_simulator)

	_recover_mod = RecoverBlendModifier.new()
	_recover_mod.name = "RagdollRecoverBlend"
	_recover_mod.active = false
	_skeleton.add_child(_recover_mod)

	_ensure_modifier_order()

	for entry in _bound_limb_specs:
		var spec: Dictionary = entry["spec"]
		var bone_name := str(spec["bone"])
		var pb := _build_limb(int(entry["b_idx"]), int(entry["child_idx"]), spec)
		if pb == null:
			continue
		_simulator.add_child(pb)
		_bones.append(pb)
		if bone_name == "Hips":
			_hips_pb = pb
		elif bone_name == "Spine2":
			_spine_pb = pb

	if _skeleton != null and not _skeleton.skeleton_updated.is_connected(_on_skeleton_updated):
		_skeleton.skeleton_updated.connect(_on_skeleton_updated)
	_set_bones_collision(false)
	_simulator.active = false
	return _bones.size() >= 6


## P0-11: Cache posed bone rotations post-modifier in skeleton_updated (Godot 4.3+ pre-modifier fix).
func _on_skeleton_updated() -> void:
	if not _active or _skeleton == null or not is_instance_valid(_skeleton):
		return
	var bcount := _skeleton.get_bone_count()
	if _cached_posed_rots.size() != bcount:
		_cached_posed_rots.resize(bcount)
	for i in bcount:
		_cached_posed_rots[i] = _skeleton.get_bone_pose_rotation(i)
	if _hips_idx >= 0 and _hips_idx < bcount:
		_cached_hips_pos = _skeleton.get_bone_pose_position(_hips_idx)
	_has_posed_cache = true


func is_face_down() -> bool:
	if _hips_pb != null and is_instance_valid(_hips_pb):
		return (-_hips_pb.global_basis.z).y < 0.0
	return false


func _exit_tree() -> void:
	cleanup()


## Safely stops Jolt simulation and tears down PhysicalBone3D nodes before freeing the character.
func cleanup() -> void:
	_active_ragdolls.erase(self)
	_active = false
	is_permanent_dead = false
	_has_posed_cache = false
	_set_bones_collision(false)
	if _recover_mod != null and is_instance_valid(_recover_mod):
		_recover_mod.cancel()
	if _simulator != null and is_instance_valid(_simulator):
		_simulator.physical_bones_stop_simulation()
		_simulator.active = false
	_clear_simulator()


func _clear_simulator() -> void:
	_active_ragdolls.erase(self)
	if _skeleton != null and is_instance_valid(_skeleton) and _skeleton.skeleton_updated.is_connected(_on_skeleton_updated):
		_skeleton.skeleton_updated.disconnect(_on_skeleton_updated)
	_has_posed_cache = false
	for pb in _bones:
		if pb != null and is_instance_valid(pb):
			pb.collision_layer = 0
			pb.collision_mask = 0
	_bones.clear()
	_hips_pb = null
	_spine_pb = null
	if _recover_mod != null and is_instance_valid(_recover_mod):
		if _recover_mod.get_parent() != null:
			_recover_mod.get_parent().remove_child(_recover_mod)
		_recover_mod.queue_free()
	_recover_mod = null
	if _simulator != null and is_instance_valid(_simulator):
		_simulator.physical_bones_stop_simulation()
		_simulator.active = false
		if _simulator.get_parent() != null:
			_simulator.get_parent().remove_child(_simulator)
		_simulator.queue_free()
	_simulator = null


func _ensure_modifier_order() -> void:
	if _skeleton == null:
		return
	# Order: PhysicalBoneSimulator3D -> RagdollRecoverBlend -> RobeClothModifier (last).
	if _simulator != null and _simulator.get_parent() == _skeleton:
		_skeleton.move_child(_simulator, 0)
	if _recover_mod != null and _recover_mod.get_parent() == _skeleton:
		_skeleton.move_child(_recover_mod, 1)
	for child in _skeleton.get_children():
		if child is RobeClothModifier:
			_skeleton.move_child(child, _skeleton.get_child_count() - 1)


func _find_first_bone(candidates: Array) -> int:
	if _skeleton == null:
		return -1
	for c in candidates:
		var idx := _skeleton.find_bone(str(c))
		if idx >= 0:
			return idx
	return -1


func _build_limb(b_idx: int, child_idx: int, spec: Dictionary) -> PhysicalBone3D:
	var bone_name := str(spec["bone"])
	var radius := float(spec["radius"])
	var mass_val := float(spec["mass"])
	var is_root := bool(spec.get("is_root", false))

	var bone_rest := _skeleton.get_bone_global_rest(b_idx)
	var child_local := Vector3(0.0, 0.24, 0.0)
	if child_idx >= 0:
		var child_rest := _skeleton.get_bone_global_rest(child_idx)
		child_local = bone_rest.affine_inverse() * child_rest.origin
	if child_local.length() < 0.05:
		child_local = Vector3(0.0, 0.24, 0.0)

	var seg_len := child_local.length()
	var seg_dir := child_local.normalized()
	var capsule_basis := _basis_align_y(seg_dir)
	var body_center := seg_dir * (seg_len * 0.5)
	var body_xf := Transform3D(capsule_basis, body_center)

	var pb := PhysicalBone3D.new()
	pb.name = "PB_%s" % bone_name
	pb.bone_name = bone_name
	pb.mass = mass_val
	pb.friction = DEFAULT_FRICTION
	pb.bounce = DEFAULT_BOUNCE
	pb.linear_damp = DEFAULT_LINEAR_DAMP
	pb.angular_damp = DEFAULT_ANGULAR_DAMP
	pb.can_sleep = true
	pb.collision_layer = 0
	pb.collision_mask = 0
	pb.body_offset = body_xf
	pb.joint_offset = body_xf.affine_inverse()

	var cap := CapsuleShape3D.new()
	cap.radius = radius
	cap.height = maxf(seg_len * CAPSULE_LENGTH_SCALE, radius * 2.08)
	var col := CollisionShape3D.new()
	col.name = "CollisionShape3D"
	col.shape = cap
	pb.add_child(col)

	if is_root:
		pb.joint_type = PhysicalBone3D.JOINT_TYPE_NONE
	else:
		pb.joint_type = PhysicalBone3D.JOINT_TYPE_6DOF
		# Godot 4.8 PhysicalBone3D 6DOF angular limits are in degrees (-180..180).
		for axis in ["x", "y", "z"]:
			var lim: Array = spec[axis]
			pb.set("joint_constraints/%s/angular_limit_enabled" % axis, true)
			pb.set("joint_constraints/%s/angular_limit_lower" % axis, float(lim[0]))
			pb.set("joint_constraints/%s/angular_limit_upper" % axis, float(lim[1]))

	return pb


static func _basis_align_y(dir: Vector3) -> Basis:
	var y_axis := dir.normalized()
	var ref := Vector3.FORWARD if absf(y_axis.dot(Vector3.FORWARD)) < 0.92 else Vector3.RIGHT
	var x_axis := ref.cross(y_axis).normalized()
	var z_axis := x_axis.cross(y_axis).normalized()
	return Basis(x_axis, y_axis, z_axis).orthonormalized()


func _set_bones_collision(enabled: bool) -> void:
	var layer := LAYER_RAGDOLL if enabled else 0
	var mask := RAGDOLL_COLLISION_MASK if enabled else 0
	for pb in _bones:
		if pb != null and is_instance_valid(pb):
			pb.collision_layer = layer
			pb.collision_mask = mask


# ==============================================================================
# RUNTIME CONTROL
# ==============================================================================

## Starts physics simulation on all 11 limbs (or seamlessly upgrades an active thrown ragdoll to dead).
func start_ragdoll(initial_vel: Vector3, hit_pos: Vector3 = Vector3.ZERO, hit_impulse: Vector3 = Vector3.ZERO, permanent_dead: bool = false, initial_ang_vel: Vector3 = Vector3.ZERO) -> bool:
	if not is_inside_tree():
		return false
	if not _ensure_simulator_built():
		return false
	if _simulator == null or _skeleton == null or _bones.is_empty() or not _simulator.is_inside_tree():
		return false

	if _active:
		is_permanent_dead = is_permanent_dead or permanent_dead
		if hit_impulse.length_squared() > 0.01:
			apply_ragdoll_impulse(hit_impulse, hit_pos)
		return true

	if _recover_mod != null:
		_recover_mod.cancel()

	# Prune stale refs and enforce active Jolt ragdoll budget by sleeping oldest dead corpses.
	for i in range(_active_ragdolls.size() - 1, -1, -1):
		if _active_ragdolls[i] == null or not is_instance_valid(_active_ragdolls[i]):
			_active_ragdolls.remove_at(i)
	var cap := MAX_ACTIVE_RAGDOLLS_MOBILE if XRManager.is_quest_standalone() else MAX_ACTIVE_RAGDOLLS_PC
	while _active_ragdolls.size() >= cap:
		var evicted := false
		for i in _active_ragdolls.size():
			var old := _active_ragdolls[i]
			if old != self and is_instance_valid(old) and old.is_permanent_dead:
				old._sleep_bodies()
				_active_ragdolls.remove_at(i)
				evicted = true
				break
		if not evicted:
			break
	if not _active_ragdolls.has(self):
		_active_ragdolls.append(self)

	_ensure_modifier_order()
	is_permanent_dead = permanent_dead
	_active = true
	_set_bones_collision(true)

	# Pause CharacterBase animation player & AnimationTree so they stop writing over the physics pose.
	if _owner_char != null:
		var at = _owner_char.get("anim_tree")
		if at is AnimationTree and is_instance_valid(at):
			(at as AnimationTree).active = false
		var ap = _owner_char.get("anim_player")
		if ap is AnimationPlayer and is_instance_valid(ap):
			(ap as AnimationPlayer).pause()

	_simulator.active = true
	_simulator.physical_bones_start_simulation()

	var base_vel := initial_vel.limit_length(MAX_LAUNCH_SPEED)
	var base_ang := initial_ang_vel.limit_length(8.5)
	var hips_pos := _hips_pb.global_position if (_hips_pb != null and is_instance_valid(_hips_pb)) else (_owner_char.global_position + Vector3.UP * 0.95 if _owner_char != null else Vector3.ZERO)
	for pb in _bones:
		if pb != null and is_instance_valid(pb):
			var rid := pb.get_rid()
			if rid.is_valid():
				# P1-31: Give each limb coherent rigid-body launch velocity v + omega x (p - hips) to stop joint stretching.
				var v_i := (base_vel + base_ang.cross(pb.global_position - hips_pos)).limit_length(MAX_LAUNCH_SPEED + 6.0)
				PhysicsServer3D.body_set_state(rid, PhysicsServer3D.BODY_STATE_SLEEPING, false)
				PhysicsServer3D.body_set_state(rid, PhysicsServer3D.BODY_STATE_LINEAR_VELOCITY, v_i)
				PhysicsServer3D.body_set_state(rid, PhysicsServer3D.BODY_STATE_ANGULAR_VELOCITY, base_ang)

	# Apply localized hit impulse + natural rotational tumble torque.
	var impulse := hit_impulse
	if impulse.length_squared() < 0.01 and base_vel.length_squared() > 1.0:
		impulse = base_vel * 0.25
	if impulse.length_squared() > 0.01:
		apply_ragdoll_impulse(impulse, hit_pos)
	elif permanent_dead:
		# Subtle limp slump impulse when killed in place with zero knockback.
		var fwd := -_owner_char.global_basis.z if _owner_char != null else Vector3.FORWARD
		apply_ragdoll_impulse(-fwd * 32.0 + Vector3.UP * 8.0, hit_pos)

	return true


## Applies a directional impulse to the limb closest to `hit_pos` plus a natural tumble torque.
func apply_ragdoll_impulse(world_impulse: Vector3, hit_pos: Vector3 = Vector3.ZERO) -> void:
	if not _active or _bones.is_empty():
		return
	var clamped := world_impulse.limit_length(650.0)
	var target_pb: PhysicalBone3D = _spine_pb if _spine_pb != null else _hips_pb
	if hit_pos.length_squared() > 0.001:
		var best_dist := INF
		for pb in _bones:
			if pb == null or not is_instance_valid(pb):
				continue
			var d := pb.global_position.distance_squared_to(hit_pos)
			if d < best_dist:
				best_dist = d
				target_pb = pb
	if target_pb != null and is_instance_valid(target_pb):
		var rid := target_pb.get_rid()
		if rid.is_valid():
			PhysicsServer3D.body_set_state(rid, PhysicsServer3D.BODY_STATE_SLEEPING, false)
			PhysicsServer3D.body_apply_central_impulse(rid, clamped)
			var dir := clamped.normalized()
			var tumble_axis := Vector3.UP.cross(dir)
			if tumble_axis.length_squared() > 0.01:
				var cur_ang: Vector3 = PhysicsServer3D.body_get_state(rid, PhysicsServer3D.BODY_STATE_ANGULAR_VELOCITY)
				var add_ang := tumble_axis.normalized() * clampf(clamped.length() * 0.028, 0.8, 5.2)
				PhysicsServer3D.body_set_state(rid, PhysicsServer3D.BODY_STATE_ANGULAR_VELOCITY, cur_ang + add_ang)


## Exits a non-lethal thrown ragdoll and smoothly slerps back into the living animation pose.
func stop_ragdoll_with_blend(blend_sec: float = 0.35) -> void:
	if not _active or _simulator == null or _skeleton == null:
		return
	var start_rots: Array[Quaternion] = []
	var bcount := _skeleton.get_bone_count()
	var start_hips := Vector3.ZERO
	if _has_posed_cache and _cached_posed_rots.size() == bcount:
		start_rots = _cached_posed_rots.duplicate()
		start_hips = _cached_hips_pos
	else:
		start_rots.resize(bcount)
		for i in bcount:
			start_rots[i] = _skeleton.get_bone_pose_rotation(i)
		start_hips = _skeleton.get_bone_pose_position(_hips_idx) if _hips_idx >= 0 else Vector3.ZERO
	_has_posed_cache = false

	_simulator.physical_bones_stop_simulation()
	_simulator.active = false
	_set_bones_collision(false)
	_active = false
	is_permanent_dead = false
	_active_ragdolls.erase(self)

	if _owner_char != null:
		var resumed_tree := false
		var at = _owner_char.get("anim_tree")
		if at is AnimationTree and is_instance_valid(at):
			(at as AnimationTree).active = true
			resumed_tree = true
		var ap = _owner_char.get("anim_player")
		if not resumed_tree and ap is AnimationPlayer and is_instance_valid(ap):
			var player := ap as AnimationPlayer
			if player.assigned_animation != "":
				player.play()

	if _recover_mod != null:
		_recover_mod.begin_blend(start_rots, _hips_idx, start_hips, blend_sec)


func _sleep_bodies() -> void:
	for pb in _bones:
		if pb != null and is_instance_valid(pb):
			var rid := pb.get_rid()
			if rid.is_valid():
				PhysicsServer3D.body_set_state(rid, PhysicsServer3D.BODY_STATE_SLEEPING, true)


func is_active() -> bool:
	return _active


func get_bone_count() -> int:
	return _bones.size() if not _bones.is_empty() else _bound_limb_specs.size()


func get_hips_world_position() -> Vector3:
	if _hips_pb != null and is_instance_valid(_hips_pb) and _hips_pb.is_inside_tree():
		return _hips_pb.global_position
	if _owner_char != null and is_instance_valid(_owner_char):
		return _owner_char.global_position + Vector3.UP * 0.95
	return Vector3.ZERO


func get_hips_linear_velocity() -> Vector3:
	if _hips_pb != null and is_instance_valid(_hips_pb):
		var rid := _hips_pb.get_rid()
		if rid.is_valid():
			var v: Variant = PhysicsServer3D.body_get_state(rid, PhysicsServer3D.BODY_STATE_LINEAR_VELOCITY)
			if v is Vector3:
				return v as Vector3
	return Vector3.ZERO


func is_settled(speed_thresh: float = 1.1) -> bool:
	return get_hips_linear_velocity().length() < speed_thresh
