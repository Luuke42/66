class_name VRPlayerRig
extends Node3D
## Complete OpenXR player rig for Order 66: Fall of the Temple (v1.3.0).
##
## Owns XROrigin3D -> XRCamera3D (+ comfort vignette), LeftController, RightController,
## sculpted VRHandVisual gauntlets, VRLightsaberHandler + VRTelekinesisHandler (Jedi),
## VRWallCoverHandler (Clone Trooper), and smooth crouch/standing height transition.

const COMFORT_VIGNETTE_SHADER := """
shader_type spatial;
render_mode unshaded, depth_test_disabled, cull_front, blend_mix;
uniform float amount : hint_range(0.0, 1.0) = 0.0;
void fragment() {
	vec2 d = UV - vec2(0.5);
	float r = length(d) * 2.0;
	float edge = smoothstep(0.45, 0.98, r);
	ALBEDO = vec3(0.0);
	ALPHA = edge * amount * 0.85;
}
"""

const SMOOTH_TURN_SPEED_DEG := 110.0
const SNAP_COOLDOWN := 0.28
const CROUCH_EYE_DROP := -0.48

var xr_origin: XROrigin3D = null
var xr_camera: XRCamera3D = null
var left_ctrl: XRController3D = null
var right_ctrl: XRController3D = null
var left_hand_vis: VRHandVisual = null
var right_hand_vis: VRHandVisual = null
var right_weapon_mount: Node3D = null
var left_weapon_mount: Node3D = null

var saber_handler: VRLightsaberHandler = null
var tk_handler: VRTelekinesisHandler = null
var wall_cover_handler: VRWallCoverHandler = null

var bound_character: CharacterBase = null
var _snap_cd: float = 0.0
var _yaw_offset: float = 0.0
var _cur_eye_drop: float = 0.0
var _vignette_mat: ShaderMaterial = null
var _rig_built: bool = false


func _ready() -> void:
	_build_rig()


func _exit_tree() -> void:
	unbind()
	if xr_origin != null:
		XRManager.clear_rig_nodes(xr_origin)


func _build_rig() -> void:
	if _rig_built:
		return
	_rig_built = true
	top_level = true

	xr_origin = XROrigin3D.new()
	xr_origin.name = "XROrigin3D"
	add_child(xr_origin)

	xr_camera = XRCamera3D.new()
	xr_camera.name = "XRCamera3D"
	xr_camera.near = 0.05
	xr_camera.far = 900.0
	xr_origin.add_child(xr_camera)

	# Subtle comfort vignette sphere around head
	var vig := MeshInstance3D.new()
	vig.name = "ComfortVignette"
	var sm := SphereMesh.new()
	sm.radius = 0.28
	sm.height = 0.56
	sm.radial_segments = 24
	sm.rings = 12
	vig.mesh = sm
	vig.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var sh := Shader.new()
	sh.code = COMFORT_VIGNETTE_SHADER
	_vignette_mat = ShaderMaterial.new()
	_vignette_mat.shader = sh
	_vignette_mat.set_shader_parameter("amount", 0.0)
	vig.material_override = _vignette_mat
	xr_camera.add_child(vig)

	left_ctrl = XRController3D.new()
	left_ctrl.name = "LeftController"
	left_ctrl.tracker = &"left_hand"
	left_ctrl.pose = &"aim"
	xr_origin.add_child(left_ctrl)

	right_ctrl = XRController3D.new()
	right_ctrl.name = "RightController"
	right_ctrl.tracker = &"right_hand"
	right_ctrl.pose = &"aim"
	xr_origin.add_child(right_ctrl)

	left_hand_vis = VRHandVisual.new()
	left_hand_vis.name = "LeftHandVisual"
	left_hand_vis.configure("left", "jedi")
	left_ctrl.add_child(left_hand_vis)

	right_hand_vis = VRHandVisual.new()
	right_hand_vis.name = "RightHandVisual"
	right_hand_vis.configure("right", "jedi")
	right_ctrl.add_child(right_hand_vis)

	right_weapon_mount = Node3D.new()
	right_weapon_mount.name = "RightWeaponMount"
	right_weapon_mount.add_to_group("fpv_visible")
	right_ctrl.add_child(right_weapon_mount)

	left_weapon_mount = Node3D.new()
	left_weapon_mount.name = "LeftWeaponMount"
	left_weapon_mount.add_to_group("fpv_visible")
	left_ctrl.add_child(left_weapon_mount)

	left_ctrl.button_pressed.connect(_on_left_ctrl_btn)
	right_ctrl.button_pressed.connect(_on_right_ctrl_btn)

	XRManager.register_rig_nodes(xr_origin, xr_camera, left_ctrl, right_ctrl)


func get_right_weapon_mount() -> Node3D:
	_build_rig()
	return right_weapon_mount


func get_left_controller() -> XRController3D:
	_build_rig()
	return left_ctrl


func get_right_controller() -> XRController3D:
	_build_rig()
	return right_ctrl


func bind_to_character(actor: CharacterBase) -> void:
	_build_rig()
	unbind()
	bound_character = actor
	if actor == null:
		return
	var team_style := "jedi" if actor.team == "jedi" else "trooper"
	left_hand_vis.configure("left", team_style)
	right_hand_vis.configure("right", team_style)
	_yaw_offset = actor.global_rotation.y if actor.is_inside_tree() else actor.rotation.y
	_sync_origin_transform(0.0, true)

	if actor is JediController:
		var jc := actor as JediController
		jc.set_vr_rig(self)
		saber_handler = VRLightsaberHandler.new()
		saber_handler.name = "VRLightsaberHandler"
		add_child(saber_handler)
		saber_handler.setup(jc, right_ctrl, left_ctrl, right_weapon_mount)
		tk_handler = VRTelekinesisHandler.new()
		tk_handler.name = "VRTelekinesisHandler"
		add_child(tk_handler)
		tk_handler.setup(jc, left_ctrl, xr_camera, xr_origin)
	elif actor is TrooperController:
		var tc := actor as TrooperController
		tc.set_vr_rig(self)
		wall_cover_handler = VRWallCoverHandler.new()
		wall_cover_handler.name = "VRWallCoverHandler"
		add_child(wall_cover_handler)
		wall_cover_handler.setup(tc, left_ctrl, xr_camera)


func unbind() -> void:
	if saber_handler != null and is_instance_valid(saber_handler):
		saber_handler.teardown()
		saber_handler.queue_free()
	saber_handler = null
	if tk_handler != null and is_instance_valid(tk_handler):
		tk_handler.teardown()
		tk_handler.queue_free()
	tk_handler = null
	if wall_cover_handler != null and is_instance_valid(wall_cover_handler):
		wall_cover_handler.teardown()
		wall_cover_handler.queue_free()
	wall_cover_handler = null
	if bound_character != null and is_instance_valid(bound_character):
		if bound_character.has_method("set_vr_rig"):
			bound_character.call("set_vr_rig", null)
	bound_character = null


func get_move_input_world() -> Vector3:
	if left_ctrl == null:
		return Vector3.ZERO
	var stick := left_ctrl.get_vector2("primary")
	if stick.length_squared() < 0.01:
		return Vector3.ZERO
	var fwd := -xr_camera.global_basis.z if xr_camera != null else Vector3.FORWARD
	fwd.y = 0.0
	fwd = fwd.normalized() if fwd.length_squared() > 0.0001 else Vector3.FORWARD
	var right := fwd.cross(Vector3.UP).normalized()
	return (right * stick.x + fwd * stick.y).limit_length(1.0)


func is_right_trigger_pressed() -> bool:
	return right_ctrl != null and right_ctrl.get_float("trigger") >= 0.55


func _on_left_ctrl_btn(btn_name: String) -> void:
	if btn_name == "by_button" or btn_name == "menu_button":
		var pm := get_tree().get_first_node_in_group("pause_menu")
		if pm != null and pm.has_method("toggle_pause"):
			pm.call("toggle_pause")
	elif btn_name == "primary_click" and bound_character != null:
		bound_character.is_sprinting = not bound_character.is_sprinting


func _on_right_ctrl_btn(btn_name: String) -> void:
	if bound_character == null or bound_character.is_dead:
		return
	if btn_name == "by_button":
		if bound_character is JediController:
			(bound_character as JediController).vr_trigger_jump()
		elif bound_character is TrooperController:
			(bound_character as TrooperController).vr_trigger_hop()
	elif btn_name == "ax_button" and bound_character is TrooperController:
		(bound_character as TrooperController).toggle_flashlight()


func _physics_process(delta: float) -> void:
	if bound_character == null or not is_instance_valid(bound_character):
		return
	_snap_cd = maxf(0.0, _snap_cd - delta)
	var turn_vec := right_ctrl.get_vector2("primary") if right_ctrl != null else Vector2.ZERO
	var turning := false
	if GameConfig.vr_turn_mode == "smooth":
		if absf(turn_vec.x) > 0.15:
			_yaw_offset -= deg_to_rad(SMOOTH_TURN_SPEED_DEG) * turn_vec.x * delta
			turning = true
	else:
		if absf(turn_vec.x) > 0.70 and _snap_cd <= 0.0:
			_yaw_offset -= deg_to_rad(GameConfig.vr_snap_angle_deg) * signf(turn_vec.x)
			_snap_cd = SNAP_COOLDOWN
			turning = true

	var moving := get_move_input_world().length() > 0.25
	var want_vig := (0.42 if turning else 0.22) if (GameConfig.vr_comfort_vignette and (moving or turning)) else 0.0
	var cur_vig := lerpf(XRManager.get_vignette_amount(), want_vig, 1.0 - exp(-10.0 * delta))
	XRManager.set_vignette_amount(cur_vig)
	if _vignette_mat != null:
		_vignette_mat.set_shader_parameter("amount", cur_vig)

	_sync_origin_transform(delta, false)
	_update_hands_and_hud()


func _sync_origin_transform(delta: float, snap: bool) -> void:
	if bound_character == null or not is_instance_valid(bound_character) or not bound_character.is_inside_tree():
		return
	var target_drop := 0.0
	if bound_character is TrooperController and (bound_character as TrooperController).is_vr_wall_crouched():
		target_drop = CROUCH_EYE_DROP
	elif bound_character.is_crouching:
		target_drop = CROUCH_EYE_DROP
	_cur_eye_drop = target_drop if snap else lerpf(_cur_eye_drop, target_drop, 1.0 - exp(-14.0 * delta))
	global_position = bound_character.global_position + Vector3(0.0, GameConfig.vr_height_offset + _cur_eye_drop, 0.0)
	global_rotation = Vector3(0.0, _yaw_offset, 0.0)


func _update_hands_and_hud() -> void:
	if bound_character == null or left_ctrl == null or right_ctrl == null:
		return
	var lg := left_ctrl.get_float("grip")
	var lt := left_ctrl.get_float("trigger")
	var rg := right_ctrl.get_float("grip")
	var rt := right_ctrl.get_float("trigger")
	var is_jedi := bound_character is JediController
	left_hand_vis.set_grip_pose(lg, lt, false)
	right_hand_vis.set_grip_pose(rg, rt, true)

	var hp_ratio := bound_character.health / maxf(1.0, bound_character.max_health)
	var frc_ratio := 1.0
	if is_jedi and (bound_character as JediController).force != null:
		var fs := (bound_character as JediController).force
		frc_ratio = fs.force_energy / maxf(1.0, fs.max_force_energy)
	var cov_on := wall_cover_handler != null and wall_cover_handler.is_anchored()
	var fl_on := (bound_character as TrooperController).flashlight_on if bound_character is TrooperController else false
	left_hand_vis.update_wrist_hud(hp_ratio, frc_ratio, is_jedi, cov_on, fl_on)
