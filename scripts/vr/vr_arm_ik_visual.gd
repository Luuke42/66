class_name VRArmIKVisual
extends Node3D
## Analytical 2-Bone Connected VR Upper-Arm / Shoulder IK Visual (v1.26.0).
##
## Replaces floating VR wrists/forearms with connected sculpted shoulders, biceps, elbows and
## sleeves/armor shells anchored cleanly to HMD-derived shoulder joints:
##   - Jedi mode: layered inner tunic sleeve + tinted outer robe upper-arm drape & shoulder mantle.
##   - Trooper mode: sculpted Phase II plastoid curved shoulder pauldron + bicep armor shell +
##     matte ribbed black undersuit elbow joint tinted to the player's Clone Legion profile.

const UPPER_ARM_LEN := 0.295
const LOWER_ARM_LEN := 0.265
const SHOULDER_HALF_WIDTH := 0.195
const SHOULDER_DROP_Y := 0.225
const SHOULDER_BACK_Z := 0.045
const WRIST_BACK_OFFSET := 0.055
const TORSO_DEADZONE_DEG := 35.0
const TORSO_DEADZONE_RAD := deg_to_rad(35.0)
const TORSO_FOLLOW_RATE := 8.5
const TORSO_HAND_WEIGHT := 0.45
const MAX_SHOULDER_PROTRACTION_M := 0.04
const MAX_LIMB_STRETCH := 1.04
const ELBOW_SPRING_OMEGA := 22.0
const ELBOW_SPRING_ZETA := 1.0

var _team_style: String = "jedi"
var _wear_robe: bool = true
var _built: bool = false

var _left_root: Node3D
var _right_root: Node3D
var _left_shoulder_cap: MeshInstance3D
var _right_shoulder_cap: MeshInstance3D
var _left_upper: Node3D
var _right_upper: Node3D
var _left_elbow: MeshInstance3D
var _right_elbow: MeshInstance3D
var _left_lower: Node3D
var _right_lower: Node3D

var _mat_primary: StandardMaterial3D
var _mat_secondary: StandardMaterial3D
var _mat_undersuit: StandardMaterial3D
var _last_left_elbow: Vector3 = Vector3.ZERO
var _last_right_elbow: Vector3 = Vector3.ZERO
var _last_left_shoulder: Vector3 = Vector3.ZERO
var _last_right_shoulder: Vector3 = Vector3.ZERO
var _torso_yaw: float = 0.0
var _has_torso_yaw: bool = false
var _left_pole_pos: Vector3 = Vector3(-0.65, -0.72, -0.35).normalized()
var _left_pole_vel: Vector3 = Vector3.ZERO
var _has_left_pole: bool = false
var _right_pole_pos: Vector3 = Vector3(0.65, -0.72, -0.35).normalized()
var _right_pole_vel: Vector3 = Vector3.ZERO
var _has_right_pole: bool = false


func _ready() -> void:
	_build()


func _build() -> void:
	if _built:
		return
	_built = true
	top_level = true
	add_to_group("fpv_visible")

	_mat_primary = StandardMaterial3D.new()
	_mat_primary.albedo_color = Color(0.42, 0.28, 0.16)
	_mat_primary.roughness = 0.86
	_mat_primary.metallic = 0.02

	_mat_secondary = StandardMaterial3D.new()
	_mat_secondary.albedo_color = Color(0.82, 0.75, 0.63)
	_mat_secondary.roughness = 0.88
	_mat_secondary.metallic = 0.02

	_mat_undersuit = StandardMaterial3D.new()
	_mat_undersuit.albedo_color = Color(0.055, 0.058, 0.064)
	_mat_undersuit.roughness = 0.72
	_mat_undersuit.metallic = 0.08

	_left_root = _build_arm_side("LeftArmIK", -1.0)
	_right_root = _build_arm_side("RightArmIK", 1.0)
	add_child(_left_root)
	add_child(_right_root)


func _build_arm_side(side_name: String, side_sign: float) -> Node3D:
	var root := Node3D.new()
	root.name = side_name

	# Contoured shoulder cap / pauldron shell (24-seg smooth dome/capsule, never bare box)
	var sh_cap := MeshInstance3D.new()
	sh_cap.name = "ShoulderCap"
	var sh_sph := SphereMesh.new()
	sh_sph.radius = 0.072
	sh_sph.height = 0.125
	sh_sph.radial_segments = 24
	sh_sph.rings = 14
	sh_cap.mesh = sh_sph
	sh_cap.scale = Vector3(1.12, 0.92, 1.04)
	sh_cap.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	sh_cap.material_override = _mat_primary
	root.add_child(sh_cap)

	# Upper arm (Shoulder -> Elbow along -Z local axis)
	var upper := Node3D.new()
	upper.name = "UpperArm"
	var u_inner := MeshInstance3D.new()
	u_inner.name = "UpperUndersuit"
	var u_cyl := CylinderMesh.new()
	u_cyl.top_radius = 0.044
	u_cyl.bottom_radius = 0.054
	u_cyl.height = UPPER_ARM_LEN
	u_cyl.radial_segments = 24
	u_inner.mesh = u_cyl
	u_inner.rotation.x = PI * 0.5
	u_inner.position.z = -UPPER_ARM_LEN * 0.5
	u_inner.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	u_inner.material_override = _mat_undersuit
	upper.add_child(u_inner)

	# Sculpted outer sleeve / Phase II bicep plastoid armor cuff
	var u_shell := MeshInstance3D.new()
	u_shell.name = "UpperShell"
	var sh_cyl := CylinderMesh.new()
	sh_cyl.top_radius = 0.052
	sh_cyl.bottom_radius = 0.062
	sh_cyl.height = UPPER_ARM_LEN * 0.72
	sh_cyl.radial_segments = 24
	u_shell.mesh = sh_cyl
	u_shell.rotation.x = PI * 0.5
	u_shell.position.z = -UPPER_ARM_LEN * 0.46
	u_shell.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	u_shell.material_override = _mat_primary
	upper.add_child(u_shell)
	root.add_child(upper)

	# Anatomical elbow joint cap
	var elbow := MeshInstance3D.new()
	elbow.name = "ElbowJoint"
	var el_sph := SphereMesh.new()
	el_sph.radius = 0.046
	el_sph.height = 0.092
	el_sph.radial_segments = 24
	el_sph.rings = 12
	elbow.mesh = el_sph
	elbow.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	elbow.material_override = _mat_undersuit
	root.add_child(elbow)

	# Lower forearm sleeve / cuff flowing seamlessly into VRHandVisual wrist
	var lower := Node3D.new()
	lower.name = "LowerArm"
	var l_mesh := MeshInstance3D.new()
	l_mesh.name = "LowerSleeve"
	var l_cyl := CylinderMesh.new()
	l_cyl.top_radius = 0.036
	l_cyl.bottom_radius = 0.046
	l_cyl.height = LOWER_ARM_LEN
	l_cyl.radial_segments = 24
	l_mesh.mesh = l_cyl
	l_mesh.rotation.x = PI * 0.5
	l_mesh.position.z = -LOWER_ARM_LEN * 0.5
	l_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	l_mesh.material_override = _mat_secondary
	lower.add_child(l_mesh)

	# Sculpted forearm cuff / Jedi tunic wrap trim
	var l_cuff := MeshInstance3D.new()
	l_cuff.name = "ForearmCuff"
	var c_cyl := CylinderMesh.new()
	c_cyl.top_radius = 0.043
	c_cyl.bottom_radius = 0.050
	c_cyl.height = LOWER_ARM_LEN * 0.58
	c_cyl.radial_segments = 24
	l_cuff.mesh = c_cyl
	l_cuff.rotation.x = PI * 0.5
	l_cuff.position.z = -LOWER_ARM_LEN * 0.52
	l_cuff.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	l_cuff.material_override = _mat_primary
	lower.add_child(l_cuff)
	root.add_child(lower)

	if side_sign < 0.0:
		_left_shoulder_cap = sh_cap
		_left_upper = upper
		_left_elbow = elbow
		_left_lower = lower
	else:
		_right_shoulder_cap = sh_cap
		_right_upper = upper
		_right_elbow = elbow
		_right_lower = lower
	return root


func configure(team_style: String, wear_robe: bool = true, robe_color: Color = Color(0.42, 0.28, 0.16), clone_profile: Dictionary = {}) -> void:
	_build()
	_team_style = team_style
	_wear_robe = wear_robe
	if team_style == "trooper":
		var col_id := str(clone_profile.get("torso_color", "501st"))
		var leg_entry: Dictionary = GameConfig.get_clone_legion_color_entry(col_id) if GameConfig.has_method("get_clone_legion_color_entry") else {}
		var leg_col: Color = leg_entry.get("color", Color(0.14, 0.34, 0.68))
		if col_id == "shiny":
			leg_col = Color(0.90, 0.91, 0.92)
		# Glossy Phase II plastoid shoulder pauldron (Legion color) + white forearm plastoid + dark undersuit
		_mat_primary.albedo_color = leg_col
		_mat_primary.roughness = 0.24
		_mat_primary.metallic = 0.06
		_mat_primary.clearcoat_enabled = true
		_mat_primary.clearcoat = 0.55
		_mat_primary.clearcoat_roughness = 0.16
		_mat_secondary.albedo_color = Color(0.90, 0.91, 0.92)
		_mat_secondary.roughness = 0.26
		_mat_secondary.metallic = 0.05
		_mat_secondary.clearcoat_enabled = true
		_mat_secondary.clearcoat = 0.50
		_mat_undersuit.albedo_color = Color(0.05, 0.052, 0.058)
		_mat_undersuit.roughness = 0.72
	else:
		var tunic_idx := clampi(int(GameConfig.player_jedi_profile.get("tunic_tint_index", 0)), 0, GameConfig.TUNIC_TINTS.size() - 1)
		var tunic_col: Color = GameConfig.TUNIC_TINTS[tunic_idx]
		_mat_primary.albedo_color = robe_color if wear_robe else tunic_col
		_mat_primary.roughness = 0.88
		_mat_primary.metallic = 0.02
		_mat_primary.clearcoat_enabled = false
		_mat_secondary.albedo_color = tunic_col
		_mat_secondary.roughness = 0.86
		_mat_secondary.metallic = 0.02
		_mat_secondary.clearcoat_enabled = false
		_mat_undersuit.albedo_color = tunic_col.darkened(0.32)
		_mat_undersuit.roughness = 0.88


## Analytical Law-of-Cosines 2-bone elbow solver (pure static helper, unit-testable headless).
static func solve_two_bone_elbow(shoulder: Vector3, wrist: Vector3, l1: float, l2: float, pole_hint: Vector3) -> Vector3:
	var to_w := wrist - shoulder
	var raw_d := to_w.length()
	var max_r := (l1 + l2) * 0.995
	var min_r := absf(l1 - l2) + 0.03
	var d := clampf(raw_d, min_r, max_r)
	var axis := to_w / raw_d if raw_d > 0.0005 else Vector3.FORWARD
	var cos_a := clampf((l1 * l1 + d * d - l2 * l2) / maxf(2.0 * l1 * d, 0.0005), -1.0, 1.0)
	var along := l1 * cos_a
	var perp_len := sqrt(maxf(0.0, l1 * l1 - along * along))
	var bend_dir := pole_hint - axis * pole_hint.dot(axis)
	if bend_dir.length_squared() < 0.0001:
		bend_dir = Vector3.DOWN - axis * Vector3.DOWN.dot(axis)
	if bend_dir.length_squared() < 0.0001:
		bend_dir = Vector3.RIGHT
	bend_dir = bend_dir.normalized()
	return shoulder + axis * along + bend_dir * perp_len


## Smart torso yaw target: +/-35 deg head deadzone + weighted hand-centroid lead.
static func compute_desired_torso_yaw(
	current_torso_yaw: float,
	head_yaw: float,
	has_hand_yaw: bool,
	hand_yaw: float
) -> float:
	var head_diff := angle_difference(current_torso_yaw, head_yaw)
	var target_yaw := current_torso_yaw
	if absf(head_diff) > TORSO_DEADZONE_RAD:
		var excess := head_diff - signf(head_diff) * TORSO_DEADZONE_RAD
		target_yaw = wrapf(current_torso_yaw + excess, -PI, PI)
	if has_hand_yaw:
		var hand_vs_head := angle_difference(head_yaw, hand_yaw)
		if absf(hand_vs_head) < deg_to_rad(125.0):
			var blended_body_yaw := wrapf(head_yaw + hand_vs_head * TORSO_HAND_WEIGHT, -PI, PI)
			var hand_diff := angle_difference(current_torso_yaw, hand_yaw)
			var body_diff := angle_difference(target_yaw, blended_body_yaw)
			var hand_lead_k := clampf(absf(hand_diff) / maxf(TORSO_DEADZONE_RAD, 0.001), 0.0, 1.0)
			target_yaw = wrapf(target_yaw + body_diff * hand_lead_k, -PI, PI)
			var post_head_diff := angle_difference(target_yaw, head_yaw)
			if absf(post_head_diff) > TORSO_DEADZONE_RAD:
				target_yaw = wrapf(head_yaw - signf(post_head_diff) * TORSO_DEADZONE_RAD, -PI, PI)
	return target_yaw


## Derives anatomical elbow pole dynamically from wrist/forearm orientation (pronation/supination).
static func compute_wrist_elbow_pole(
	torso_right: Vector3,
	torso_fwd: Vector3,
	hand_basis: Basis,
	side_sign: float
) -> Vector3:
	var base_pole := (torso_right * (0.62 * side_sign) - Vector3.UP * 0.74 - torso_fwd * 0.34).normalized()
	var b := hand_basis.orthonormalized()
	# VRHandVisual frame: +Y = thumb/radial, -Y = pinky/ulnar, +X * side_sign = outward dorsal
	var wrist_hint := (-b.y * 0.60 + b.x * (0.40 * side_sign))
	if wrist_hint.length_squared() > 0.0001:
		wrist_hint = wrist_hint.normalized()
	else:
		wrist_hint = base_pole
	var blended := base_pole * 0.58 + wrist_hint * 0.42
	if blended.length_squared() < 0.0004:
		return base_pole
	return blended.normalized()


## Closed-form critically damped spring step (zeta = 1.0): zero overshoot, unconditionally stable.
static func step_critically_damped_spring_vec3(
	current: Vector3,
	velocity: Vector3,
	target: Vector3,
	omega: float,
	dt: float
) -> Dictionary:
	if dt <= 0.00001:
		return {"pos": current, "vel": velocity}
	var e := exp(-omega * dt)
	var diff := current - target
	var temp := (velocity + diff * omega) * dt
	var new_pos := target + (diff + temp) * e
	var new_vel := (velocity - temp * omega) * e
	return {"pos": new_pos, "vel": new_vel}


## Anatomical clavicle/scapula protraction: slides shoulder toward wrist up to 4 cm (0.04 m)
## near/beyond full reach instead of stretching the forearm unnaturally.
static func compute_protracted_shoulder(
	base_shoulder: Vector3,
	wrist: Vector3,
	max_arm_len: float = UPPER_ARM_LEN + LOWER_ARM_LEN,
	max_protraction: float = MAX_SHOULDER_PROTRACTION_M
) -> Vector3:
	var to_w := wrist - base_shoulder
	var dist := to_w.length()
	if dist <= 0.001:
		return base_shoulder
	var start_reach := max_arm_len * 0.90
	if dist <= start_reach:
		return base_shoulder
	var excess := dist - start_reach
	var span := max_arm_len * 0.10 + max_protraction
	var frac := clampf(excess / maxf(span, 0.001), 0.0, 1.0)
	var smooth_f := frac * frac * (3.0 - 2.0 * frac)
	var shift := minf(max_protraction * smooth_f, maxf(0.0, dist - 0.05))
	return base_shoulder + (to_w / dist) * shift


func reset_ik_state() -> void:
	_has_torso_yaw = false
	_has_left_pole = false
	_has_right_pole = false
	_left_pole_vel = Vector3.ZERO
	_right_pole_vel = Vector3.ZERO


func update_arms(xr_cam: Node3D, left_hand: Node3D, right_hand: Node3D, delta: float = 0.016) -> void:
	if not _built or xr_cam == null or not xr_cam.is_inside_tree():
		return
	var safe_dt := clampf(delta, 0.001, 0.05)
	var head_pos := xr_cam.global_position
	var cam_fwd := -xr_cam.global_basis.z
	cam_fwd.y = 0.0
	var head_fwd := cam_fwd.normalized() if cam_fwd.length_squared() > 0.001 else Vector3.FORWARD
	var head_yaw := atan2(-head_fwd.x, -head_fwd.z)

	var left_ok := left_hand != null and is_instance_valid(left_hand) and left_hand.is_inside_tree()
	var right_ok := right_hand != null and is_instance_valid(right_hand) and right_hand.is_inside_tree()
	var has_hand_yaw := false
	var hand_yaw := head_yaw
	if left_ok or right_ok:
		var hand_centroid := (left_hand.global_position + right_hand.global_position) * 0.5 if (left_ok and right_ok) else (left_hand.global_position if left_ok else right_hand.global_position)
		var hand_flat := Vector3(hand_centroid.x - head_pos.x, 0.0, hand_centroid.z - head_pos.z)
		if hand_flat.length() > 0.12:
			has_hand_yaw = true
			hand_yaw = atan2(-hand_flat.x, -hand_flat.z)

	if not _has_torso_yaw:
		_torso_yaw = head_yaw
		_has_torso_yaw = true
	else:
		var desired_torso_yaw := compute_desired_torso_yaw(_torso_yaw, head_yaw, has_hand_yaw, hand_yaw)
		var diff := angle_difference(_torso_yaw, desired_torso_yaw)
		var follow_k := 1.0 - exp(-TORSO_FOLLOW_RATE * safe_dt)
		_torso_yaw = wrapf(_torso_yaw + diff * follow_k, -PI, PI)

	var torso_fwd := Vector3(-sin(_torso_yaw), 0.0, -cos(_torso_yaw)).normalized()
	var torso_right := torso_fwd.cross(Vector3.UP).normalized()
	var chest_top := head_pos - Vector3.UP * SHOULDER_DROP_Y - torso_fwd * SHOULDER_BACK_Z

	if left_ok:
		var base_sh_l := chest_top - torso_right * SHOULDER_HALF_WIDTH
		var wr_l := left_hand.global_position + left_hand.global_basis.z * WRIST_BACK_OFFSET
		var sh_l := compute_protracted_shoulder(base_sh_l, wr_l)
		var tgt_pole_l := compute_wrist_elbow_pole(torso_right, torso_fwd, left_hand.global_basis, -1.0)
		if not _has_left_pole:
			_left_pole_pos = tgt_pole_l
			_left_pole_vel = Vector3.ZERO
			_has_left_pole = true
		else:
			var sp_l := step_critically_damped_spring_vec3(_left_pole_pos, _left_pole_vel, tgt_pole_l, ELBOW_SPRING_OMEGA, safe_dt)
			_left_pole_pos = sp_l["pos"] as Vector3
			_left_pole_vel = sp_l["vel"] as Vector3
		var pole_l := _left_pole_pos.normalized() if _left_pole_pos.length_squared() > 0.0004 else tgt_pole_l
		_last_left_shoulder = sh_l
		_last_left_elbow = _apply_arm_chain(_left_shoulder_cap, _left_upper, _left_elbow, _left_lower, sh_l, wr_l, pole_l)

	if right_ok:
		var base_sh_r := chest_top + torso_right * SHOULDER_HALF_WIDTH
		var wr_r := right_hand.global_position + right_hand.global_basis.z * WRIST_BACK_OFFSET
		var sh_r := compute_protracted_shoulder(base_sh_r, wr_r)
		var tgt_pole_r := compute_wrist_elbow_pole(torso_right, torso_fwd, right_hand.global_basis, 1.0)
		if not _has_right_pole:
			_right_pole_pos = tgt_pole_r
			_right_pole_vel = Vector3.ZERO
			_has_right_pole = true
		else:
			var sp_r := step_critically_damped_spring_vec3(_right_pole_pos, _right_pole_vel, tgt_pole_r, ELBOW_SPRING_OMEGA, safe_dt)
			_right_pole_pos = sp_r["pos"] as Vector3
			_right_pole_vel = sp_r["vel"] as Vector3
		var pole_r := _right_pole_pos.normalized() if _right_pole_pos.length_squared() > 0.0004 else tgt_pole_r
		_last_right_shoulder = sh_r
		_last_right_elbow = _apply_arm_chain(_right_shoulder_cap, _right_upper, _right_elbow, _right_lower, sh_r, wr_r, pole_r)


func _apply_arm_chain(sh_cap: MeshInstance3D, upper: Node3D, elbow_mi: MeshInstance3D, lower: Node3D, shoulder: Vector3, wrist: Vector3, pole: Vector3) -> Vector3:
	var elbow := solve_two_bone_elbow(shoulder, wrist, UPPER_ARM_LEN, LOWER_ARM_LEN, pole)
	sh_cap.global_position = shoulder
	elbow_mi.global_position = elbow
	_aim_segment(upper, shoulder, elbow, UPPER_ARM_LEN)
	_aim_segment(lower, elbow, wrist, LOWER_ARM_LEN)
	return elbow


func _aim_segment(seg: Node3D, start_pos: Vector3, end_pos: Vector3, base_len: float) -> void:
	seg.global_position = start_pos
	var diff := end_pos - start_pos
	var dist := diff.length()
	if dist < 0.002:
		return
	var dir := diff / dist
	var up_ref := Vector3.UP if absf(dir.dot(Vector3.UP)) < 0.94 else Vector3.FORWARD
	seg.global_basis = Basis.looking_at(dir, up_ref)
	seg.scale = Vector3(1.0, 1.0, clampf(dist / maxf(base_len, 0.05), 0.55, MAX_LIMB_STRETCH))


func get_torso_yaw() -> float:
	return _torso_yaw


func get_last_elbows() -> Array[Vector3]:
	return [_last_left_elbow, _last_right_elbow]


func get_last_shoulders() -> Array[Vector3]:
	return [_last_left_shoulder, _last_right_shoulder]


func get_last_poles() -> Array[Vector3]:
	return [_left_pole_pos.normalized() if _left_pole_pos.length_squared() > 0.0004 else Vector3.DOWN, _right_pole_pos.normalized() if _right_pole_pos.length_squared() > 0.0004 else Vector3.DOWN]


func get_segment_scales() -> Dictionary:
	return {
		"left_upper": _left_upper.scale.z if _left_upper != null else 1.0,
		"left_lower": _left_lower.scale.z if _left_lower != null else 1.0,
		"right_upper": _right_upper.scale.z if _right_upper != null else 1.0,
		"right_lower": _right_lower.scale.z if _right_lower != null else 1.0,
	}
