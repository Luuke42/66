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


func update_arms(xr_cam: XRCamera3D, left_hand: Node3D, right_hand: Node3D) -> void:
	if not _built or xr_cam == null or not xr_cam.is_inside_tree():
		return
	var head_pos := xr_cam.global_position
	var cam_fwd := -xr_cam.global_basis.z
	cam_fwd.y = 0.0
	var torso_fwd := cam_fwd.normalized() if cam_fwd.length_squared() > 0.001 else Vector3.FORWARD
	var torso_right := torso_fwd.cross(Vector3.UP).normalized()
	var chest_top := head_pos - Vector3.UP * SHOULDER_DROP_Y - torso_fwd * SHOULDER_BACK_Z

	if left_hand != null and is_instance_valid(left_hand) and left_hand.is_inside_tree():
		var sh_l := chest_top - torso_right * SHOULDER_HALF_WIDTH
		var wr_l := left_hand.global_position + left_hand.global_basis.z * WRIST_BACK_OFFSET
		var pole_l := (-torso_right * 0.65 - Vector3.UP * 0.72 - torso_fwd * 0.35).normalized()
		_last_left_elbow = _apply_arm_chain(_left_shoulder_cap, _left_upper, _left_elbow, _left_lower, sh_l, wr_l, pole_l)

	if right_hand != null and is_instance_valid(right_hand) and right_hand.is_inside_tree():
		var sh_r := chest_top + torso_right * SHOULDER_HALF_WIDTH
		var wr_r := right_hand.global_position + right_hand.global_basis.z * WRIST_BACK_OFFSET
		var pole_r := (torso_right * 0.65 - Vector3.UP * 0.72 - torso_fwd * 0.35).normalized()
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
	seg.scale = Vector3(1.0, 1.0, clampf(dist / maxf(base_len, 0.05), 0.55, 1.35))


func get_last_elbows() -> Array[Vector3]:
	return [_last_left_elbow, _last_right_elbow]
