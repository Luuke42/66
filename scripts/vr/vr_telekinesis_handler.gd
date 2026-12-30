class_name VRTelekinesisHandler
extends Node3D
## Synapse-style Jedi Off-Hand VR Telekinesis handler (v2.0.0).
##
## - Dynamic Gaze + Arm-Raise weighted dual-cone magnetism (0.85 gaze when relaxed -> 0.65 hand
##   when raised aiming) with optional OpenXR eye-gaze blend, LOS/alive-validated hysteresis,
##   "force_tk_lock" cue, 35 ms haptic lock tick, and WYSIWYG Force Pull lock.
## - Analog Trigger-Squeeze Telekinetic Crush: short tap (< 0.16 s) executes crisp magnetic
##   whip-throw; holding trigger >= 0.16 s ramps Telekinetic Crush via ForceSystem with deep
##   sub-bass pulsing haptics (45..95 Hz), sub-bass audio pressure, and clenched "force_crush" pose.
## - Diegetic Fresnel edge-rim TK highlight (VfxManager.set_tk_highlight + tk_rim_highlight shader
##   fallback; never a fixed giant donut on small detonators) + elastic curved ForceTetherArc
##   Bezier ribbon streaming from the inner palm socket.
## - OpenXR pose-based wrist-flick angular leverage (cross(ang, palm_fwd * 0.42)) + ballistic
##   gravity-compensated 16 deg multi-target & wall/floor slam magnetism.

const TARGET_RANGE := 18.0
const TARGET_MIN_DOT := 0.56
const HYSTERESIS_TIME := 0.16
const HYSTERESIS_DOT_BONUS := 0.08
const GRIP_THRESHOLD := 0.65
const TRIGGER_THRESHOLD := 0.55
const DISPLACEMENT_AMP := 3.2
const FLICK_WINDOW_SEC := 0.12
const FLICK_PEAK_WINDOW_SEC := 0.095
const FLICK_RELEASE_TAIL_SEC := 0.018
const FLICK_MIN_SPEED := 1.25
const FLICK_LAUNCH_SCALE := 2.85
const FLICK_MAX_LAUNCH_SPEED := 21.0
const WRIST_LEVER_ARM_M := 0.42
const THROW_ASSIST_DEG := 16.0
const THROW_ASSIST_BLEND := 0.48
const POMMEL_EXCLUSION_PAD := 0.05
const PALM_THRUST_MIN_SPEED := 1.45
const PALM_THRUST_MIN_CHARGE_SEC := 0.08
const PULL_YANK_MIN_SPEED := 1.65
const PULL_YANK_WINDOW_SEC := 0.30
const PULL_YANK_MIN_DIST := 3.2
const WRIST_SPIN_GAIN := 1.45
const WRIST_SPIN_MIN_RAD_S := 1.6
const REPULSE_MIN_OUTWARD_SPEED := 1.55
const REPULSE_COOLDOWN_SEC := 2.4
const REPULSE_RADIUS := 6.2
const REPULSE_FORCE_COST := 40.0

const CRUSH_TAP_MAX_SEC := 0.16
const CRUSH_TRIGGER_ENGAGE := 0.22
const CRUSH_FORCE_DRAIN_PER_SEC := 22.0
const CRUSH_FINISH_COST := 18.0

const FORCE_TETHER_ARC_PATH := "res://scripts/vfx/force_tether_arc.gd"
const TK_RIM_SHADER_PATH := "res://assets/shaders/tk_rim_highlight.gdshader"
const TETHER_SHADER_PATH := "res://assets/shaders/force_tether_ribbon.gdshader"

var jedi: JediController = null
var force: ForceSystem = null
var left_ctrl: XRController3D = null
var left_grip_ctrl: XRController3D = null
var hand_side: String = "left"
var hand_vis: VRHandVisual = null
var xr_cam: XRCamera3D = null
var xr_origin: XROrigin3D = null
var saber_handler: VRLightsaberHandler = null
var physical_grab_handler: VRPhysicalGrabHandler = null
var _all_left_ctrl: XRController3D = null
var _all_right_ctrl: XRController3D = null
var _dom_side: String = "right"

var highlighted_target: Node3D = null
var _prev_highlighted: Node3D = null
var _lock_keep_timer: float = 0.0
var _halo_mesh: MeshInstance3D = null
var _halo_mat: StandardMaterial3D = null
var _tether_arc: Node3D = null
var _tether_mesh: MeshInstance3D = null
var _tether_imm: ImmediateMesh = null
var _tether_shader_mat: ShaderMaterial = null
var _tether_mat: StandardMaterial3D = null
var _halo_time: float = 0.0

# Highlight tracking (VfxManager + fallback Fresnel rim overlay cleanup)
var _vfx_hl_target: Node3D = null
var _vfx_hl_state: String = ""
var _vfx_hl_crush: float = -1.0
var _fallback_rim_shader: Shader = null
var _fallback_rim_mat: ShaderMaterial = null
var _fallback_rim_target: Node3D = null
var _fallback_rim_meshes: Array = []

var _grip_held_prev: bool = false
var _trigger_held_prev: bool = false
var _anchor_hand_local: Vector3 = Vector3.ZERO
var _anchor_target_world: Vector3 = Vector3.ZERO
var _anchor_target_local: Vector3 = Vector3.ZERO
var _anchor_has_origin_local: bool = false
var _anchor_amp: float = DISPLACEMENT_AMP
var _vel_samples: Array[Dictionary] = [] # {"t", "pos", "pose_lin", "pose_ang", "palm_fwd", "has_pose"}
var _sample_clock: float = 0.0
var _charge_haptic_cd: float = 0.0
var _drag_haptic_cd: float = 0.0
var _push_thrust_fired: bool = false
var _grab_elapsed: float = 0.0
var _grab_yank_eligible: bool = false
var _prev_hand_basis: Basis = Basis.IDENTITY
var _has_prev_hand_basis: bool = false
var _spin_rpc_cd: float = 0.0
var _repulse_cd: float = 0.0
var _prev_dom_ctrl_local: Vector3 = Vector3.ZERO
var _has_prev_dom_ctrl: bool = false

# Analog Trigger-Squeeze Telekinetic Crush state
var _crush_progress: float = 0.0
var _crush_active: bool = false
var _trig_grab_pressed: bool = false
var _trig_hold_sec: float = 0.0
var _crush_pulse_cd: float = 0.0
var _crush_creak_stage: int = 0
var _crush_loop_player: AudioStreamPlayer3D = null


func setup(jedi_node: JediController, left_c: XRController3D, cam: XRCamera3D, origin: XROrigin3D, grip_c: XRController3D = null, side: String = "left", vis: VRHandVisual = null, dom_aim_c: XRController3D = null) -> void:
	jedi = jedi_node
	force = jedi_node.force if is_instance_valid(jedi_node) else null
	left_ctrl = left_c
	left_grip_ctrl = grip_c if is_instance_valid(grip_c) else left_c
	hand_side = side
	_dom_side = "right" if side == "left" else "left"
	_all_left_ctrl = left_c if side == "left" else dom_aim_c
	_all_right_ctrl = dom_aim_c if side == "left" else left_c
	hand_vis = vis
	xr_cam = cam
	xr_origin = origin
	_reset_crush_state()
	_build_halo()
	_build_tether()
	if is_instance_valid(left_ctrl) and not left_ctrl.button_pressed.is_connected(_on_left_button_pressed):
		left_ctrl.button_pressed.connect(_on_left_button_pressed)
	if is_instance_valid(dom_aim_c) and not dom_aim_c.button_pressed.is_connected(_on_dom_button_pressed):
		dom_aim_c.button_pressed.connect(_on_dom_button_pressed)


func teardown() -> void:
	_reset_crush_state()
	_clear_all_highlights()
	if left_ctrl != null and is_instance_valid(left_ctrl) and left_ctrl.button_pressed.is_connected(_on_left_button_pressed):
		left_ctrl.button_pressed.disconnect(_on_left_button_pressed)
	var dom_c: XRController3D = _all_right_ctrl if _dom_side == "right" else _all_left_ctrl
	if dom_c != null and is_instance_valid(dom_c) and dom_c.button_pressed.is_connected(_on_dom_button_pressed):
		dom_c.button_pressed.disconnect(_on_dom_button_pressed)
	if _halo_mesh != null and is_instance_valid(_halo_mesh):
		_halo_mesh.visible = false
	if _tether_arc != null and is_instance_valid(_tether_arc) and _tether_arc.has_method("set_active"):
		_tether_arc.call("set_active", false)
	if _tether_mesh != null and is_instance_valid(_tether_mesh):
		_tether_mesh.visible = false
	if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
		hand_vis.call("set_force_pose", "none")


func get_crush_progress() -> float:
	return _crush_progress


func is_crushing() -> bool:
	return _crush_active


func _build_halo() -> void:
	if DisplayServer.get_name() == "headless":
		return
	if _fallback_rim_shader == null and ResourceLoader.exists(TK_RIM_SHADER_PATH):
		_fallback_rim_shader = load(TK_RIM_SHADER_PATH) as Shader
	if _fallback_rim_shader != null and _fallback_rim_mat == null:
		_fallback_rim_mat = ShaderMaterial.new()
		_fallback_rim_mat.shader = _fallback_rim_shader
		_fallback_rim_mat.set_shader_parameter("rim_color", Color(0.24, 0.88, 1.0, 1.0))
		_fallback_rim_mat.set_shader_parameter("rim_power", 2.5)
		_fallback_rim_mat.set_shader_parameter("rim_strength", 0.95)
		_fallback_rim_mat.set_shader_parameter("pulse_speed", 3.2)
		_fallback_rim_mat.set_shader_parameter("crush_amount", 0.0)

	# Lightweight AABB-fitted ring kept ONLY as graceful fallback if VfxManager.set_tk_highlight
	# and tk_rim_highlight.gdshader are both unavailable.
	if _halo_mesh != null:
		return
	_halo_mesh = MeshInstance3D.new()
	_halo_mesh.name = "SynapseTargetHaloFallback"
	_halo_mesh.top_level = true
	_halo_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var torus := TorusMesh.new()
	torus.inner_radius = 0.465
	torus.outer_radius = 0.498
	torus.rings = 32
	torus.ring_segments = 16
	_halo_mesh.mesh = torus
	_halo_mat = StandardMaterial3D.new()
	_halo_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_halo_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_halo_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_halo_mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	_halo_mat.albedo_color = Color(0.24, 0.88, 1.0, 0.62)
	_halo_mesh.material_override = _halo_mat
	_halo_mesh.visible = false
	add_child(_halo_mesh)


func _build_tether() -> void:
	if DisplayServer.get_name() == "headless":
		return
	# Primary AAA elastic cubic Bezier palm tether (ForceTetherArc)
	if _tether_arc == null and ResourceLoader.exists(FORCE_TETHER_ARC_PATH):
		var arc_scr := load(FORCE_TETHER_ARC_PATH) as Script
		if arc_scr != null:
			var inst: Variant = arc_scr.new()
			if is_instance_valid(inst) and inst is Node3D:
				_tether_arc = inst as Node3D
				_tether_arc.name = "SynapseForceTetherArc"
				add_child(_tether_arc)
				if _tether_arc.has_method("set_active"):
					_tether_arc.call("set_active", false)
				# Zero-mesh hidden sentinel tells ForceSystem._vr_handler_owns_legacy_tether()
				# that VRTelekinesisHandler owns the palm-socket ForceTetherArc (prevents double ribbons!).
				if _tether_mesh == null:
					_tether_mesh = MeshInstance3D.new()
					_tether_mesh.name = "VRTetherOwnershipSentinel"
					_tether_mesh.visible = false
					add_child(_tether_mesh)
				return

	# Built-in 24-segment curved Bezier ImmediateMesh fallback (never a straight cylinder!)
	if _tether_mesh != null:
		return
	_tether_imm = ImmediateMesh.new()
	_tether_mesh = MeshInstance3D.new()
	_tether_mesh.name = "SynapseForceTetherBezier"
	_tether_mesh.mesh = _tether_imm
	_tether_mesh.top_level = true
	_tether_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if ResourceLoader.exists(TETHER_SHADER_PATH):
		var tsh := load(TETHER_SHADER_PATH) as Shader
		if tsh != null:
			_tether_shader_mat = ShaderMaterial.new()
			_tether_shader_mat.shader = tsh
			_tether_shader_mat.set_shader_parameter("tether_color", Color(0.28, 0.88, 1.0, 1.0))
			_tether_shader_mat.set_shader_parameter("tension", 0.3)
			_tether_shader_mat.set_shader_parameter("crush_amount", 0.0)
			_tether_shader_mat.set_shader_parameter("intensity", 1.35)
			_tether_shader_mat.set_shader_parameter("scroll_speed", 3.5)
			_tether_mesh.material_override = _tether_shader_mat
	if _tether_shader_mat == null:
		_tether_mat = StandardMaterial3D.new()
		_tether_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_tether_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		_tether_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		_tether_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
		_tether_mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
		_tether_mat.albedo_color = Color(0.28, 0.88, 1.0, 0.48)
		_tether_mesh.material_override = _tether_mat
	_tether_mesh.visible = false
	add_child(_tether_mesh)


func _input_blocked() -> bool:
	return (get_tree() != null and get_tree().paused) or (GameConfig.get("gameplay_input_blocked") == true if "gameplay_input_blocked" in GameConfig else false)


func _on_left_button_pressed(btn_name: String) -> void:
	_handle_pull_button(hand_side, btn_name)


func _on_dom_button_pressed(btn_name: String) -> void:
	_handle_pull_button(_dom_side, btn_name)


func _handle_pull_button(side: String, btn_name: String) -> void:
	if _input_blocked() or not is_instance_valid(jedi) or jedi.is_dead or not is_instance_valid(force):
		return
	if not GameConfig.matches_vr_button("vr_force_pull", side, btn_name, _dom_side):
		return
	var eye_origin: Vector3 = _get_eye_origin()
	var aim: Vector3 = _get_blended_aim()
	# WYSIWYG Pull Lock: pull the exact target currently highlighted in front of the player!
	var pull_target: Node3D = highlighted_target if _is_valid_tk_target(highlighted_target, eye_origin) else _select_vr_target_now()
	var pulled: Node3D = null
	if is_instance_valid(pull_target):
		if force.has_method("pull_execute_target"):
			var pulled_raw: Variant = force.call("pull_execute_target", pull_target, aim)
			pulled = pulled_raw as Node3D if is_instance_valid(pulled_raw) else null
		else:
			var chest: Vector3 = jedi.get_chest_position()
			var t_pt: Vector3 = _get_target_center(pull_target)
			var exact_dir: Vector3 = (t_pt - chest).normalized() if t_pt.distance_squared_to(chest) > 0.01 else aim
			pulled = force.pull_execute(exact_dir)
	else:
		pulled = force.pull_execute(aim)
	if is_instance_valid(pulled):
		_trigger_sub_bass_haptic(hand_side, 0.58, 0.14, 72.0)


func _is_near_pommel_or_two_handed() -> bool:
	if is_instance_valid(saber_handler) and saber_handler.is_two_handed:
		return true
	var probe_ctrl: XRController3D = left_grip_ctrl if is_instance_valid(left_grip_ctrl) else left_ctrl
	if is_instance_valid(jedi) and is_instance_valid(jedi.lightsaber) and is_instance_valid(probe_ctrl):
		var pommel_pos: Vector3 = jedi.lightsaber.global_position - jedi.lightsaber.global_basis.y * 0.12
		if probe_ctrl.global_position.distance_to(pommel_pos) <= VRLightsaberHandler.TWO_HAND_GRAB_RADIUS + POMMEL_EXCLUSION_PAD:
			return true
	return false


func _get_eye_origin() -> Vector3:
	if xr_cam != null and is_instance_valid(xr_cam) and xr_cam.is_inside_tree():
		return xr_cam.global_position
	if jedi != null and is_instance_valid(jedi):
		return jedi.get_chest_position() + Vector3.UP * 0.38
	return Vector3.ZERO


func _get_gaze_dir() -> Vector3:
	var head_f: Vector3 = (-xr_cam.global_basis.z).normalized() if (is_instance_valid(xr_cam) and xr_cam.is_inside_tree()) else (jedi.get_facing_direction() if is_instance_valid(jedi) else Vector3.FORWARD)
	# Optional OpenXR eye-gaze tracker blend (75% eye gaze + 25% head forward) when supported by HMD
	var eye_tracker: XRPositionalTracker = XRServer.get_tracker(&"/user/eyes_ext") as XRPositionalTracker
	if eye_tracker != null:
		var eye_pose: XRPose = eye_tracker.get_pose(&"default")
		if eye_pose != null and eye_pose.has_tracking_data and is_instance_valid(xr_origin) and xr_origin.is_inside_tree():
			var eye_f: Vector3 = (xr_origin.global_basis * (-eye_pose.transform.basis.z)).normalized()
			if eye_f.length_squared() > 0.01 and eye_f.dot(head_f) > 0.25:
				return (eye_f * 0.75 + head_f * 0.25).normalized()
	return head_f


func _get_palm_world_pos() -> Vector3:
	if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.is_inside_tree() and hand_vis.has_method("get_palm_socket_world_pos"):
		return hand_vis.call("get_palm_socket_world_pos") as Vector3
	if left_ctrl != null and is_instance_valid(left_ctrl) and left_ctrl.is_inside_tree():
		return left_ctrl.global_position
	return jedi.get_chest_position() if is_instance_valid(jedi) else Vector3.ZERO


func _get_palm_forward_world() -> Vector3:
	if left_ctrl != null and is_instance_valid(left_ctrl) and left_ctrl.is_inside_tree():
		return (-left_ctrl.global_basis.z).normalized()
	if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.is_inside_tree() and hand_vis.has_method("get_palm_forward_world"):
		return hand_vis.call("get_palm_forward_world") as Vector3
	return _get_gaze_dir()


## Computes dynamic Synapse hand_weight: relaxed arm -> gaze dominates 0.85 (hand_weight = 0.15);
## raised & extended aiming palm -> hand leads 0.65 (hand_weight = 0.65).
static func compute_dynamic_hand_weight(eye_pos: Vector3, hand_pos: Vector3, gaze_dir: Vector3, hand_dir: Vector3) -> float:
	var hand_rel_y: float = hand_pos.y - (eye_pos.y - 0.52)
	var horiz_ext: float = Vector2(hand_pos.x - eye_pos.x, hand_pos.z - eye_pos.z).length()
	var raise_t: float = clampf(hand_rel_y / 0.22, 0.0, 1.0)
	var reach_t: float = clampf((horiz_ext - 0.26) / 0.20, 0.0, 1.0)
	var engage: float = clampf(maxf(raise_t, reach_t * 0.88), 0.0, 1.0)
	var align_bonus: float = clampf(gaze_dir.dot(hand_dir), 0.0, 1.0) * 0.08
	return clampf(lerpf(0.15, 0.65, engage) + align_bonus * engage, 0.15, 0.65)


func _get_target_center(target: Node3D) -> Vector3:
	if not is_instance_valid(target):
		return Vector3.ZERO
	if target is CharacterBase:
		return (target as CharacterBase).get_chest_position()
	return target.global_position


func _has_los(from_pos: Vector3, target: Node3D) -> bool:
	if target == null or not is_instance_valid(target) or not target.is_inside_tree():
		return false
	if is_instance_valid(force) and force.has_method("has_line_of_sight_to"):
		return force.call("has_line_of_sight_to", from_pos, target) == true
	var world := get_world_3d()
	if world == null or world.direct_space_state == null:
		return true
	var excl: Array[RID] = []
	if is_instance_valid(jedi):
		excl.append(jedi.get_rid())
	var q := PhysicsRayQueryParameters3D.create(from_pos, _get_target_center(target), ForceSystem.LOS_MASK, excl)
	q.collide_with_areas = false
	var hit: Dictionary = world.direct_space_state.intersect_ray(q)
	if hit.is_empty():
		return true
	var hit_col: Variant = hit.get("collider", null)
	return is_instance_valid(hit_col) and hit_col == target


func _is_valid_tk_target(target: Node3D, eye_origin: Vector3) -> bool:
	if target == null or not is_instance_valid(target) or not target.is_inside_tree():
		return false
	var jedi_valid: bool = is_instance_valid(jedi)
	if target is CharacterBase:
		var c := target as CharacterBase
		if c == jedi or c.is_dead or (jedi_valid and c.team == jedi.team):
			return false
		if (c.is_force_grabbed or c.is_force_held) and c.force_holder != jedi:
			return false
	elif target is PhysicsProp:
		var p := target as PhysicsProp
		if not p.is_force_throwable or p.is_shattered or (p.is_force_grabbed and p.force_holder != jedi):
			return false
	elif target is ThermalDetonator:
		var d := target as ThermalDetonator
		if d.is_force_grabbed and d.force_holder != jedi:
			return false
	var dist: float = eye_origin.distance_to(_get_target_center(target))
	if dist < 0.1 or dist > TARGET_RANGE:
		return false
	return _has_los(eye_origin, target)


func _find_vr_target_fallback(eye_origin: Vector3, gaze_dir: Vector3, hand_origin: Vector3, hand_dir: Vector3, hand_weight: float, max_range: float) -> Node3D:
	if not is_instance_valid(jedi) or not is_inside_tree():
		return null
	var tree := get_tree()
	if tree == null:
		return null
	var candidates: Array = []
	for raw_n: Variant in tree.get_nodes_in_group("trooper"):
		if not is_instance_valid(raw_n):
			continue
		var c := raw_n as CharacterBase
		if c == null or c == jedi or c.is_dead or c.team == jedi.team:
			continue
		if (c.is_force_grabbed or c.is_force_held) and c.force_holder != jedi:
			continue
		candidates.append(c)
	for raw_pn: Variant in tree.get_nodes_in_group("physics_prop"):
		if not is_instance_valid(raw_pn):
			continue
		var p := raw_pn as PhysicsProp
		if p == null or not p.is_force_throwable or p.is_force_grabbed or p.is_shattered:
			continue
		candidates.append(p)
	for raw_dn: Variant in tree.get_nodes_in_group("thermal_detonators"):
		if not is_instance_valid(raw_dn):
			continue
		var det := raw_dn as ThermalDetonator
		if det == null or det.is_force_grabbed or det.team == jedi.team:
			continue
		candidates.append(det)

	var best: Node3D = null
	var best_score: float = INF
	for raw_cand: Variant in candidates:
		if not is_instance_valid(raw_cand):
			continue
		var node := raw_cand as Node3D
		if node == null:
			continue
		var p_pos: Vector3 = _get_target_center(node)
		var to_eye: Vector3 = p_pos - eye_origin
		var d: float = to_eye.length()
		if d < 0.12 or d > max_range:
			continue
		var dir_eye: Vector3 = to_eye / d
		var to_hand: Vector3 = p_pos - hand_origin
		var dh: float = to_hand.length()
		var dir_hand: Vector3 = (to_hand / dh) if dh > 0.05 else dir_eye
		var dot_g: float = dir_eye.dot(gaze_dir)
		var dot_h: float = dir_hand.dot(hand_dir)
		if maxf(dot_g, dot_h) < TARGET_MIN_DOT:
			continue
		if not _has_los(eye_origin, node):
			continue
		var eff_dot: float = lerpf(dot_g, maxf(dot_h, dot_g * 0.85), hand_weight)
		var score: float = ((1.0 - eff_dot) * 16.0) + (d * 0.10)
		if node is ThermalDetonator:
			score *= 0.55
		elif node is PhysicsProp:
			var pp := node as PhysicsProp
			if pp.is_explosive:
				score *= 0.76
			elif pp.is_debris_chunk:
				score *= 1.22
			else:
				score *= 1.05
		elif node is CharacterBase:
			score *= 0.90
		if score < best_score:
			best_score = score
			best = node
	return best


func _select_vr_target_now() -> Node3D:
	if not is_instance_valid(force) or not is_instance_valid(jedi):
		return null
	var eye_origin: Vector3 = _get_eye_origin()
	var gaze_dir: Vector3 = _get_gaze_dir()
	var hand_origin: Vector3 = _get_palm_world_pos()
	var hand_dir: Vector3 = _get_palm_forward_world()
	var hw: float = compute_dynamic_hand_weight(eye_origin, hand_origin, gaze_dir, hand_dir)
	if force.has_method("find_vr_target"):
		var found_raw: Variant = force.call("find_vr_target", eye_origin, gaze_dir, hand_origin, hand_dir, hw, TARGET_RANGE)
		return found_raw as Node3D if is_instance_valid(found_raw) else null
	var dual: Node3D = _find_vr_target_fallback(eye_origin, gaze_dir, hand_origin, hand_dir, hw, TARGET_RANGE)
	if is_instance_valid(dual):
		return dual
	var aim: Vector3 = gaze_dir.lerp(hand_dir, hw).normalized()
	return force.find_target(aim, TARGET_RANGE, TARGET_MIN_DOT, true, true, eye_origin)


func _select_target_with_hysteresis(aim: Vector3) -> Node3D:
	var eye_origin: Vector3 = _get_eye_origin()
	var fresh: Node3D = _select_vr_target_now()
	var prev_valid: bool = _lock_keep_timer > 0.0 and _is_valid_tk_target(highlighted_target, eye_origin)
	if is_instance_valid(fresh):
		if is_instance_valid(highlighted_target) and fresh == highlighted_target:
			_lock_keep_timer = HYSTERESIS_TIME
		elif prev_valid:
			var prev_pt: Vector3 = _get_target_center(highlighted_target)
			var to_prev: Vector3 = prev_pt - eye_origin
			var d_prev: float = to_prev.length()
			if d_prev > 0.1 and d_prev <= TARGET_RANGE and (to_prev / d_prev).dot(aim) >= (TARGET_MIN_DOT - HYSTERESIS_DOT_BONUS):
				return highlighted_target
			_lock_keep_timer = HYSTERESIS_TIME
		else:
			_lock_keep_timer = HYSTERESIS_TIME
		return fresh
	if prev_valid:
		var prev_pt2: Vector3 = _get_target_center(highlighted_target)
		var to_prev2: Vector3 = prev_pt2 - eye_origin
		var d_prev2: float = to_prev2.length()
		if d_prev2 > 0.1 and d_prev2 <= TARGET_RANGE and (to_prev2 / d_prev2).dot(aim) >= (TARGET_MIN_DOT - HYSTERESIS_DOT_BONUS):
			return highlighted_target
	return null


func _physics_process(delta: float) -> void:
	if not is_instance_valid(jedi) or jedi.is_dead or not is_instance_valid(force) or not is_instance_valid(left_ctrl) or _input_blocked():
		_reset_crush_state()
		_clear_all_highlights()
		_update_tether(null, false, delta)
		if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
			hand_vis.call("set_force_pose", "none")
		return

	_halo_time += delta
	_sample_clock += delta
	_lock_keep_timer = maxf(0.0, _lock_keep_timer - delta)
	_charge_haptic_cd = maxf(0.0, _charge_haptic_cd - delta)
	_drag_haptic_cd = maxf(0.0, _drag_haptic_cd - delta)
	_crush_pulse_cd = maxf(0.0, _crush_pulse_cd - delta)
	_spin_rpc_cd = maxf(0.0, _spin_rpc_cd - delta)
	_repulse_cd = maxf(0.0, _repulse_cd - delta)

	_record_hand_sample(_get_hand_local(), _sample_clock)
	var ob_now: Basis = xr_origin.global_basis if (is_instance_valid(xr_origin) and xr_origin.is_inside_tree()) else Basis.IDENTITY
	var cur_hand_vel_world: Vector3 = ob_now * _compute_instant_hand_velocity()
	var dom_vel_world: Vector3 = Vector3.ZERO
	var dom_c_live: XRController3D = _all_right_ctrl if _dom_side == "right" else _all_left_ctrl
	if dom_c_live != null and is_instance_valid(dom_c_live) and dom_c_live.is_inside_tree():
		var dom_loc: Vector3 = xr_origin.to_local(dom_c_live.global_position) if (is_instance_valid(xr_origin) and xr_origin.is_inside_tree()) else dom_c_live.position
		if _has_prev_dom_ctrl and delta > 0.0001:
			dom_vel_world = ob_now * ((dom_loc - _prev_dom_ctrl_local) / delta)
		_prev_dom_ctrl_local = dom_loc
		_has_prev_dom_ctrl = true
	var cur_hand_ang_vel: Vector3 = Vector3.ZERO
	if left_ctrl.is_inside_tree():
		var cur_b: Basis = left_ctrl.global_basis.orthonormalized()
		if _has_prev_hand_basis and delta > 0.0001:
			var dq: Quaternion = (cur_b * _prev_hand_basis.transposed()).orthonormalized().get_rotation_quaternion()
			var ang: float = dq.get_angle()
			if ang > PI:
				ang -= TAU
			var axis: Vector3 = dq.get_axis()
			if axis.length_squared() > 0.0001 and absf(ang) > 0.0005:
				cur_hand_ang_vel = axis.normalized() * (ang / delta)
		_prev_hand_basis = cur_b
		_has_prev_hand_basis = true

	var grip_now: bool = GameConfig.is_vr_action_down("vr_force_grab", _all_left_ctrl, _all_right_ctrl, _dom_side, GRIP_THRESHOLD)
	var trig_val: float = GameConfig.get_vr_action_analog("vr_force_push", _all_left_ctrl, _all_right_ctrl, _dom_side)
	var crush_val: float = GameConfig.get_vr_action_analog("vr_force_crush", _all_left_ctrl, _all_right_ctrl, _dom_side)
	var trig_now: bool = trig_val >= TRIGGER_THRESHOLD
	var eye_origin: Vector3 = _get_eye_origin()
	var gaze_dir: Vector3 = _get_gaze_dir()
	var aim: Vector3 = _get_blended_aim()

	# Only suppress ranged TK when physically holding something OR direct physical touch target is within 40 deg of gaze!
	var direct_phys_active: bool = false
	if physical_grab_handler != null and is_instance_valid(physical_grab_handler):
		if physical_grab_handler.is_holding():
			direct_phys_active = true
		elif physical_grab_handler.has_touch_target():
			if physical_grab_handler.has_method("is_hovered_within_gaze"):
				direct_phys_active = physical_grab_handler.call("is_hovered_within_gaze", eye_origin, gaze_dir, 40.0) == true
			else:
				direct_phys_active = true

	if direct_phys_active and not force.is_grabbing():
		_reset_crush_state()
		_update_halo(null, false)
		_update_tether(null, false, delta)
		_grip_held_prev = grip_now
		_trigger_held_prev = trig_now
		return

	if force.is_holding() and not force.is_grabbing():
		_reset_crush_state()
		var held: CharacterBase = force.get_held_trooper()
		_update_halo(held, true)
		_update_tether(held, true, delta, -1.0 if force.is_hold_pulling else 1.0)
		if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
			hand_vis.call("set_force_pose", "force_grip")
		if trig_now and not _trigger_held_prev:
			if held != null and is_instance_valid(held):
				# ForceSystem.hold_throw() owns ballistic magnetism, vertical lift & "force_whip_throw" SFX!
				var fs_owns_mag: bool = force.has_method("compute_magnetic_throw_velocity")
				var thrown_dir: Vector3 = aim
				if not fs_owns_mag:
					var base_hold_vel: Vector3 = aim * ForceSystem.HOLD_THROW_SPEED + (Vector3.UP * 2.0 if aim.y > -0.35 else Vector3.ZERO)
					var mag_vel: Vector3 = _compute_magnetic_throw(held.global_position, base_hold_vel, held)
					thrown_dir = mag_vel.normalized() if mag_vel.length_squared() > 0.01 else aim
				if force.hold_throw(thrown_dir) != null:
					if not fs_owns_mag:
						_play_whip_throw_sfx(held.global_position)
					_trigger_sub_bass_haptic(hand_side, 0.88, 0.14, 64.0)
		elif grip_now and not _grip_held_prev and is_instance_valid(held) and not _is_near_pommel_or_two_handed():
			force.release_hold(Vector3.ZERO)
			if begin_vr_grab(held, _get_hand_local(), aim):
				_trigger_sub_bass_haptic(hand_side, 0.62, 0.10, 58.0)
	elif not force.is_grabbing():
		_reset_crush_state()
		_update_tether(null, false, delta)
		highlighted_target = _select_target_with_hysteresis(aim)
		var prev_hl_ref: Node3D = _prev_highlighted if is_instance_valid(_prev_highlighted) else null
		if highlighted_target != prev_hl_ref:
			if is_instance_valid(highlighted_target):
				_on_target_hover_locked(highlighted_target)
			_prev_highlighted = highlighted_target
		_update_halo(highlighted_target, false)
		if grip_now and not _grip_held_prev and is_instance_valid(highlighted_target) and not _is_near_pommel_or_two_handed():
			if begin_vr_grab(highlighted_target, _get_hand_local(), aim):
				_trigger_sub_bass_haptic(hand_side, 0.62, 0.10, 55.0)
		if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
			if force.is_push_charging:
				hand_vis.call("set_force_pose", "force_push_charge")
			else:
				hand_vis.call("set_force_pose", "none")
	else:
		var gt_raw: Variant = force.grabbed_target
		var gt: Node3D = gt_raw as Node3D if is_instance_valid(gt_raw) else null
		_grab_elapsed += delta
		# VRAF Physical Backward-Yank Force Pull: yanking sharply toward chest right after grabbing
		# a distant Trooper rips them straight into VR Close Force Hold (1.35 m in front of your eyes!).
		if _grab_yank_eligible and _grab_elapsed <= PULL_YANK_WINDOW_SEC and is_instance_valid(gt) and gt is CharacterBase:
			var head_p: Vector3 = eye_origin
			var to_head: Vector3 = head_p - left_ctrl.global_position
			var to_head_dir: Vector3 = to_head.normalized() if to_head.length_squared() > 0.001 else -aim
			var target_dist: float = head_p.distance_to(gt.global_position)
			if evaluate_pull_yank(cur_hand_vel_world, to_head_dir, target_dist):
				_grab_yank_eligible = false
				_reset_crush_state()
				force.grab_release(Vector3.ZERO, false)
				var pulled_yank: Node3D = null
				if force.has_method("pull_execute_target"):
					var pulled_yank_raw: Variant = force.call("pull_execute_target", gt, aim)
					pulled_yank = pulled_yank_raw as Node3D if is_instance_valid(pulled_yank_raw) else null
				else:
					pulled_yank = force.pull_execute((gt.global_position - jedi.get_chest_position()).normalized())
				if is_instance_valid(pulled_yank):
					_trigger_sub_bass_haptic(hand_side, 0.72, 0.14, 66.0)
				_grip_held_prev = grip_now
				_trigger_held_prev = trig_now
				return

		var ob: Basis = xr_origin.global_basis if (is_instance_valid(xr_origin) and xr_origin.is_inside_tree()) else Basis.IDENTITY
		var anchor_w: Vector3 = xr_origin.to_global(_anchor_target_local) if (_anchor_has_origin_local and is_instance_valid(xr_origin) and xr_origin.is_inside_tree()) else _anchor_target_world
		var new_target_world: Vector3 = compute_amplified_target(anchor_w, _anchor_hand_local, _get_hand_local(), ob, _anchor_amp)
		force.set_vr_grab_world_target(new_target_world)

		# VRAF Physical Wrist-Twist Force Spin
		if is_instance_valid(gt) and gt is CharacterBase and cur_hand_ang_vel.length() >= WRIST_SPIN_MIN_RAD_S:
			var spin_imp: Vector3 = (cur_hand_ang_vel * WRIST_SPIN_GAIN * delta * 6.0).limit_length(5.5)
			(gt as CharacterBase).add_force_spin_impulse(spin_imp)
			if _spin_rpc_cd <= 0.0 and not NetworkManager.is_authority() and jedi.is_locally_simulated():
				_spin_rpc_cd = 0.08
				(gt as CharacterBase).request_network_force_spin(spin_imp)

		# Analog Trigger-Squeeze Telekinetic Crush (live vr_force_crush binding!) vs. < 0.16 s crisp whip-throw!
		var threw_on_tap: bool = _step_trigger_crush_or_throw(gt, trig_val, aim, delta, crush_val)
		if threw_on_tap or not force.is_grabbing():
			_reset_crush_state()
			_update_halo(null, false)
			_update_tether(null, false, delta)
			_grip_held_prev = grip_now
			_trigger_held_prev = trig_now
			return

		_update_halo(gt, true)
		_update_tether(gt, true, delta, 1.0)
		if hand_vis != null and is_instance_valid(hand_vis) and hand_vis.has_method("set_force_pose"):
			if _crush_active or _crush_progress > 0.04:
				hand_vis.call("set_force_pose", "force_crush")
				if hand_vis.has_method("set_crush_amount"):
					hand_vis.call("set_crush_amount", maxf(_crush_progress, maxf(crush_val, trig_val) * 0.55))
			else:
				hand_vis.call("set_force_pose", "force_grip")

		# Mass- and strain-scaled continuous sub-bass TK drag haptics (paused during active crush pulsing)
		if not _crush_active and _drag_haptic_cd <= 0.0 and gt != null and is_instance_valid(gt):
			var spd: float = (gt as CharacterBase).velocity.length() if gt is CharacterBase else ((gt as RigidBody3D).linear_velocity.length() if gt is RigidBody3D else 0.0)
			var mass_kg: float = 85.0 if gt is CharacterBase else (float((gt as RigidBody3D).mass) if gt is RigidBody3D else 8.0)
			var mass_t: float = clampf((mass_kg - 8.0) / 80.0, 0.0, 1.0)
			var strain_d: float = gt.global_position.distance_to(new_target_world)
			var strain_t: float = clampf(strain_d / 3.2, 0.0, 1.0)
			var drag_amp: float = clampf(0.06 + mass_t * 0.12 + strain_t * 0.14 + spd * 0.015, 0.06, 0.36)
			var drag_freq: float = lerpf(78.0, 48.0, mass_t * 0.7 + strain_t * 0.3)
			XRManager.trigger_haptic(hand_side, drag_amp, 0.055, drag_freq)
			_drag_haptic_cd = 0.08

		# Grip release -> Pose-based wrist-flick throw routed through ForceSystem ballistic magnetism (single-sourced!)
		if not grip_now and _grip_held_prev:
			_reset_crush_state()
			var flick_vel_local: Vector3 = compute_flick_velocity()
			var flick_vel: Vector3 = ob * flick_vel_local
			var launch_vel: Vector3 = (flick_vel * FLICK_LAUNCH_SCALE).limit_length(FLICK_MAX_LAUNCH_SPEED) if flick_vel.length() >= FLICK_MIN_SPEED else Vector3.ZERO
			# Blend 25% of target's carried momentum when aligned with flick direction
			if launch_vel.length() > 1.0 and force.has_method("get_grab_carried_velocity"):
				var carried: Vector3 = force.call("get_grab_carried_velocity") as Vector3
				if carried.length() > 1.0 and carried.normalized().dot(launch_vel.normalized()) > 0.35:
					launch_vel = (launch_vel + carried * 0.25).limit_length(FLICK_MAX_LAUNCH_SPEED)
			var fs_owns_mag2: bool = force.has_method("compute_magnetic_throw_velocity")
			if launch_vel.length() > 1.0:
				if not fs_owns_mag2:
					var gt_pos: Vector3 = _get_target_center(gt) if (gt != null and is_instance_valid(gt)) else jedi.get_chest_position()
					launch_vel = _compute_magnetic_throw(gt_pos, launch_vel, gt)
				var cost: float = ForceSystem.GRAB_THROW_COST * clampf(launch_vel.length() / ForceSystem.GRAB_THROW_SPEED, 0.2, 1.0)
				if force.has_energy(cost):
					force.force_energy = maxf(0.0, force.force_energy - cost)
					force.energy_changed.emit(force.force_energy, ForceSystem.MAX_ENERGY)
				else:
					launch_vel = launch_vel.limit_length(6.0)
			force.grab_release_with_velocity(launch_vel)
			if launch_vel.length() > 1.0:
				if not fs_owns_mag2 or launch_vel.length() <= 6.0:
					_play_whip_throw_sfx(_get_palm_world_pos())
				_trigger_sub_bass_haptic(hand_side, 0.78, 0.13, 62.0)

	# Dual-Hand 360-degree Force Repulse: hold BOTH triggers and thrust both hands sharply outward!
	var dom_trig_now: bool = dom_c_live != null and is_instance_valid(dom_c_live) and float(dom_c_live.get_float("trigger")) >= TRIGGER_THRESHOLD
	if _repulse_cd <= 0.0 and trig_now and dom_trig_now and not force.is_grabbing():
		var head_r: Vector3 = xr_cam.global_basis.x if (is_instance_valid(xr_cam) and xr_cam.is_inside_tree()) else jedi.global_basis.x
		var left_v: Vector3 = cur_hand_vel_world if hand_side == "left" else dom_vel_world
		var right_v: Vector3 = dom_vel_world if hand_side == "left" else cur_hand_vel_world
		if evaluate_dual_hand_repulse(left_v, right_v, head_r):
			if try_dual_hand_repulse():
				_push_thrust_fired = true
				force.cancel_push()
				_grip_held_prev = grip_now
				_trigger_held_prev = trig_now
				return

	# Empty-hand VRAF Force Push: charge swirling aura on palm -> unleash on PHYSICAL PALM THRUST or Trigger release!
	if not force.is_grabbing() and not force.is_holding():
		if not trig_now:
			_push_thrust_fired = false
		if trig_now and not _trigger_held_prev:
			_push_thrust_fired = false
			force.push_begin()
		elif trig_now and force.is_push_charging and not _push_thrust_fired:
			var charge_mult: float = 1.0
			# Dual-hand Force Push surge when dominant hand joins beside palm (with saber retracted/holstered)
			if is_instance_valid(saber_handler) and is_instance_valid(saber_handler.right_ctrl) and is_instance_valid(jedi.lightsaber) and not jedi.lightsaber.is_ignited:
				if saber_handler.right_ctrl.global_position.distance_to(left_ctrl.global_position) <= 0.45:
					charge_mult = 1.45
			force.push_charge(delta * charge_mult)
			var palm_dir_live: Vector3 = _get_palm_forward_world()
			if evaluate_palm_thrust_push(cur_hand_vel_world, palm_dir_live, force.push_charge_time):
				_push_thrust_fired = true
				var used_thrust: float = force.push_release(palm_dir_live, _get_palm_world_pos())
				if used_thrust > 0.0:
					_trigger_sub_bass_haptic(hand_side, clampf(0.62 + 0.35 * used_thrust, 0.62, 1.0), 0.16, 56.0)
					if charge_mult > 1.1 and saber_handler != null:
						_trigger_sub_bass_haptic(saber_handler.hand_side, clampf(0.50 + 0.30 * used_thrust, 0.50, 0.92), 0.14, 56.0)
			elif _charge_haptic_cd <= 0.0:
				var ratio: float = force.get_push_charge_progress()
				# Smooth deep sub-bass heartbeat crescendo (42 -> 78 Hz)
				XRManager.trigger_haptic(hand_side, lerpf(0.08, 0.42, ratio), 0.065, lerpf(42.0, 78.0, ratio))
				_charge_haptic_cd = 0.095
		elif not trig_now and _trigger_held_prev and force.is_push_charging and not _push_thrust_fired:
			var palm_dir: Vector3 = _get_palm_forward_world()
			var used: float = force.push_release(palm_dir, _get_palm_world_pos())
			if used > 0.0:
				_trigger_sub_bass_haptic(hand_side, 0.55 + 0.35 * used, 0.15, 58.0)

	_grip_held_prev = grip_now
	_trigger_held_prev = trig_now


# ==============================================================================
# ANALOG TRIGGER-SQUEEZE TELEKINETIC CRUSH
# ==============================================================================

func _execute_vr_grab_throw(gt: Node3D, aim: Vector3) -> bool:
	if gt == null or not is_instance_valid(gt) or force == null:
		return false
	# ForceSystem.grab_throw() owns ballistic magnetism, vertical lift & "force_whip_throw" SFX!
	var fs_owns_mag: bool = force.has_method("compute_magnetic_throw_velocity")
	var throw_dir: Vector3 = aim
	if not fs_owns_mag:
		var base_vel: Vector3 = aim * ForceSystem.GRAB_THROW_SPEED + (Vector3.UP * 1.5 if aim.y > -0.35 else Vector3.ZERO)
		var mag_vel: Vector3 = _compute_magnetic_throw(_get_target_center(gt), base_vel, gt)
		throw_dir = mag_vel.normalized() if mag_vel.length_squared() > 0.01 else aim
	if force.grab_throw(throw_dir) != null:
		if not fs_owns_mag:
			_play_whip_throw_sfx(_get_target_center(gt))
		_trigger_sub_bass_haptic(hand_side, 0.90, 0.15, 60.0)
		return true
	return false


func _step_trigger_crush_or_throw(gt: Node3D, trig_val: float, aim: Vector3, delta: float, crush_val: float = -1.0) -> bool:
	var has_crush_arg: bool = crush_val >= 0.0
	var crush_b: Dictionary = GameConfig.get_vr_binding("vr_force_crush")
	var push_b: Dictionary = GameConfig.get_vr_binding("vr_force_push")
	var crush_distinct: bool = has_crush_arg and (str(crush_b.get("hand", "")) != str(push_b.get("hand", "")) or str(crush_b.get("input", "")) != str(push_b.get("input", "")))

	if crush_distinct:
		# Rebound dedicated vr_force_crush input: hold crushes immediately; vr_force_push throws cleanly!
		if trig_val >= TRIGGER_THRESHOLD and not _trigger_held_prev and crush_val < CRUSH_TRIGGER_ENGAGE and gt != null and is_instance_valid(gt):
			if _execute_vr_grab_throw(gt, aim):
				return true
		if crush_val >= CRUSH_TRIGGER_ENGAGE:
			_crush_active = true
			_tick_telekinetic_crush(gt, crush_val, delta)
			return not force.is_grabbing()
	else:
		var eff_val: float = maxf(trig_val, crush_val) if has_crush_arg else trig_val
		if eff_val >= CRUSH_TRIGGER_ENGAGE:
			if not _trig_grab_pressed:
				_trig_grab_pressed = true
				_trig_hold_sec = 0.0
			_trig_hold_sec += delta
			if _trig_hold_sec >= CRUSH_TAP_MAX_SEC:
				_crush_active = true
				_tick_telekinetic_crush(gt, eff_val, delta)
				return not force.is_grabbing()
			return false

		# Trigger released while grabbing: short tap (< 0.16 s) executes crisp magnetic whip-throw!
		if _trig_grab_pressed:
			var was_quick_tap: bool = _trig_hold_sec < CRUSH_TAP_MAX_SEC and _crush_progress < 0.25
			_trig_grab_pressed = false
			_trig_hold_sec = 0.0
			_crush_active = false
			if was_quick_tap and gt != null and is_instance_valid(gt):
				if _execute_vr_grab_throw(gt, aim):
					return true

	# Decay crush smoothly when trigger/crush input is released (do NOT spawn duplicate audio when delegated to ForceSystem!)
	_crush_active = false
	if _crush_progress > 0.0:
		var delegated_decay: bool = force.has_method("grab_crush_update")
		if delegated_decay:
			var dec_v: Variant = force.call("grab_crush_update", false, delta)
			if typeof(dec_v) == TYPE_FLOAT or typeof(dec_v) == TYPE_INT:
				_crush_progress = clampf(float(dec_v), 0.0, 1.0)
			else:
				_crush_progress = maxf(0.0, _crush_progress - delta * 2.6)
			_stop_crush_loop_audio()
		else:
			_crush_progress = maxf(0.0, _crush_progress - delta * 2.6)
			_update_crush_audio(gt, _crush_progress)
		if _crush_progress <= 0.01:
			_stop_crush_loop_audio()
			_crush_creak_stage = 0
	return false


func _tick_telekinetic_crush(gt: Node3D, trig_val: float, delta: float) -> void:
	if gt == null or not is_instance_valid(gt):
		return
	var prev_prog: float = _crush_progress
	var completed: bool = false
	var delegated_to_force: bool = force.has_method("grab_crush_update")

	if delegated_to_force:
		# Delegate authoritative Force drain, crush audio, and completion payoff to ForceSystem.grab_crush_update()
		var res_v: Variant = force.call("grab_crush_update", true, delta)
		if typeof(res_v) == TYPE_FLOAT or typeof(res_v) == TYPE_INT:
			_crush_progress = clampf(float(res_v), 0.0, 1.0)
			if _crush_progress >= 0.999 and (not force.is_grabbing() or not is_instance_valid(gt)):
				completed = true
		elif typeof(res_v) == TYPE_BOOL and res_v == true:
			_crush_progress = 1.0
			completed = true
		elif "crush_progress" in force:
			_crush_progress = clampf(float(force.get("crush_progress")), 0.0, 1.0)
		elif force.has_method("get_crush_progress"):
			_crush_progress = clampf(float(force.call("get_crush_progress")), 0.0, 1.0)
		else:
			var rate_b: float = 1.35 if (is_instance_valid(gt) and (gt is PhysicsProp or gt is ThermalDetonator)) else 0.88
			_crush_progress = clampf(_crush_progress + delta * lerpf(0.65, 1.85, trig_val) * rate_b, 0.0, 1.0)
		if not completed and not force.is_grabbing() and prev_prog > 0.65:
			completed = true
	else:
		# Full self-contained fallback if ForceSystem lacks grab_crush_update
		var drain: float = CRUSH_FORCE_DRAIN_PER_SEC * delta
		if force.force_energy <= 0.5:
			_crush_active = false
			return
		force.force_energy = maxf(0.0, force.force_energy - drain)
		force.energy_changed.emit(force.force_energy, ForceSystem.MAX_ENERGY)
		var rate: float = 1.35 if (is_instance_valid(gt) and (gt is PhysicsProp or gt is ThermalDetonator)) else 0.88
		_crush_progress = clampf(_crush_progress + delta * lerpf(0.65, 1.85, trig_val) * rate, 0.0, 1.0)
		if is_instance_valid(gt) and gt is CharacterBase and NetworkManager.is_authority():
			var ec := gt as CharacterBase
			if ec.has_method("apply_force_crush_tick"):
				ec.call("apply_force_crush_tick", jedi, _crush_progress, delta)
			else:
				ec.set_pending_damage_kind("force")
				ec.apply_damage(22.0 * delta, jedi, ec.get_chest_position(), Vector3.ZERO)
		if _crush_progress >= 1.0:
			completed = true
			_execute_local_crush_payoff(gt)

	# Drive ForceGripAura compression if not already delegated
	if not delegated_to_force and is_instance_valid(gt):
		_drive_aura_crush_ratio(gt, _crush_progress)

	# Progressive pulsing sub-bass haptics (45..95 Hz, amp 0.25..0.92, interval 0.18s -> 0.045s)
	if _crush_pulse_cd <= 0.0 and not completed:
		var pulse_interval: float = lerpf(0.18, 0.045, _crush_progress)
		var pulse_amp: float = lerpf(0.25, 0.92, _crush_progress)
		var pulse_freq: float = lerpf(45.0, 95.0, _crush_progress)
		XRManager.trigger_haptic(hand_side, pulse_amp, minf(pulse_interval * 0.72, 0.06), pulse_freq)
		_crush_pulse_cd = pulse_interval

	if not delegated_to_force:
		_update_crush_audio(gt, _crush_progress)
		if is_instance_valid(gt):
			if _crush_creak_stage < 1 and _crush_progress >= 0.35:
				_crush_creak_stage = 1
				AudioManager.play_3d("armor_impact", _get_target_center(gt), -8.0, 0.05, 0.72)
			elif _crush_creak_stage < 2 and _crush_progress >= 0.72:
				_crush_creak_stage = 2
				AudioManager.play_3d("armor_impact", _get_target_center(gt), -6.0, 0.05, 0.66)

	if completed:
		var fx_pos: Vector3 = _get_target_center(gt) if is_instance_valid(gt) else _get_palm_world_pos()
		_trigger_crush_completion_feedback(fx_pos, not delegated_to_force)
		_reset_crush_state()


func _execute_local_crush_payoff(gt: Node3D) -> void:
	if gt == null or not is_instance_valid(gt):
		return
	var pos: Vector3 = _get_target_center(gt)
	if force.has_energy(CRUSH_FINISH_COST):
		force.force_energy = maxf(0.0, force.force_energy - CRUSH_FINISH_COST)
		force.energy_changed.emit(force.force_energy, ForceSystem.MAX_ENERGY)
	if not NetworkManager.is_authority():
		# Non-host client: release violently downward via authoritative release path
		force.grab_release(Vector3.DOWN * 6.5, false)
		return
	if gt is ThermalDetonator:
		var det := gt as ThermalDetonator
		force.grab_release(Vector3.ZERO, false)
		if is_instance_valid(det) and det.has_method("detonate"):
			det.call("detonate")
	elif gt is PhysicsProp:
		var prop := gt as PhysicsProp
		force.grab_release(Vector3.ZERO, false)
		if is_instance_valid(prop):
			if prop.is_explosive and not prop.is_exploded:
				prop.detonate_power_cell(pos, jedi)
			elif prop.destructible and not prop.is_shattered:
				prop.shatter_prop(pos, Vector3.ZERO)
				_apply_crush_shrapnel_splash(pos)
	elif gt is CharacterBase:
		var enemy := gt as CharacterBase
		enemy.set_pending_damage_kind("force")
		enemy.apply_damage(55.0, jedi, pos, Vector3.DOWN * 5.5)
		force.grab_release(Vector3.DOWN * 5.5, false)


func _apply_crush_shrapnel_splash(origin: Vector3) -> void:
	if not is_inside_tree() or not is_instance_valid(jedi):
		return
	var tree := get_tree()
	if tree == null:
		return
	var r2: float = 4.2 * 4.2
	for raw_n: Variant in tree.get_nodes_in_group("character"):
		if not is_instance_valid(raw_n):
			continue
		var c := raw_n as CharacterBase
		if c == null or c == jedi or c.is_dead or c.team == jedi.team:
			continue
		var diff: Vector3 = c.get_chest_position() - origin
		var d2: float = diff.length_squared()
		if d2 > r2:
			continue
		var falloff: float = clampf(1.0 - sqrt(d2) / 4.2, 0.35, 1.0)
		var away: Vector3 = diff.normalized() if d2 > 0.01 else Vector3.UP
		c.set_pending_damage_kind("force")
		c.apply_damage(45.0 * falloff, jedi, c.get_chest_position(), away * (7.5 * falloff) + Vector3.UP * 2.5)


func _drive_aura_crush_ratio(gt: Node3D, ratio: float) -> void:
	if not is_instance_valid(gt):
		return
	var is_exp: bool = (gt is PhysicsProp and (gt as PhysicsProp).is_explosive) or (gt is ThermalDetonator)
	if is_instance_valid(force) and "_prop_aura" in force:
		var pa: Variant = force.get("_prop_aura")
		if is_instance_valid(pa) and pa is Node:
			var pan := pa as Node
			if pan.has_method("set_crush_progress"):
				pan.call("set_crush_progress", ratio, is_exp)
			elif pan.has_method("set_crush_ratio"):
				pan.call("set_crush_ratio", ratio, is_exp)
	if gt is CharacterBase and "_force_aura" in gt:
		var ca: Variant = gt.get("_force_aura")
		if is_instance_valid(ca) and ca is Node:
			var can := ca as Node
			if can.has_method("set_crush_progress"):
				can.call("set_crush_progress", ratio, false)
			elif can.has_method("set_crush_ratio"):
				can.call("set_crush_ratio", ratio, false)


func _update_crush_audio(gt: Node3D, progress: float) -> void:
	if DisplayServer.get_name() == "headless":
		return
	# Pitch-shift ForceSystem's grab loop DOWN (pure sub-bass pressure, never shrill!)
	if is_instance_valid(force) and "_grab_loop_player" in force:
		var glp: Variant = force.get("_grab_loop_player")
		if is_instance_valid(glp) and glp is AudioStreamPlayer3D:
			var asp := glp as AudioStreamPlayer3D
			asp.pitch_scale = lerpf(1.0, 0.58, progress)
			asp.volume_db = lerpf(-4.0, 1.5, progress)
	# Layer dedicated "force_crush_build_loop" when wired in AudioManager
	if progress > 0.05 and is_instance_valid(gt):
		if not is_instance_valid(_crush_loop_player):
			if AudioManager.has_method("get_stream") and AudioManager.call("get_stream", "force_crush_build_loop") != null and AudioManager.has_method("create_looping_player_3d"):
				var clp_raw: Variant = AudioManager.call("create_looping_player_3d", "force_crush_build_loop", gt, -8.0, 5.0, 28.0)
				_crush_loop_player = clp_raw as AudioStreamPlayer3D if is_instance_valid(clp_raw) else null
				if _crush_loop_player != null:
					_crush_loop_player.play()
		if is_instance_valid(_crush_loop_player):
			_crush_loop_player.pitch_scale = lerpf(0.96, 0.62, progress)
			_crush_loop_player.volume_db = lerpf(-8.0, 0.5, progress)
	else:
		_stop_crush_loop_audio()


func _stop_crush_loop_audio() -> void:
	if _crush_loop_player != null and is_instance_valid(_crush_loop_player):
		_crush_loop_player.stop()
		_crush_loop_player.queue_free()
	_crush_loop_player = null


func _trigger_crush_completion_feedback(pos: Vector3, play_audio: bool = true) -> void:
	if play_audio and DisplayServer.get_name() != "headless":
		AudioManager.play_3d("force_slam_boom", pos, -1.0, 0.04, 0.72)
	if VfxManager.has_method("spawn_surface_shockwave"):
		VfxManager.call("spawn_surface_shockwave", pos, Vector3.UP, 2.8, Color(0.75, 0.90, 1.0))
	if XRManager.has_method("play_haptic_pattern"):
		XRManager.call("play_haptic_pattern", hand_side, [
			{"amp_start": 1.0, "amp_end": 0.45, "freq_start": 76.0, "freq_end": 48.0, "duration": 0.18},
		])
	else:
		XRManager.trigger_haptic(hand_side, 1.0, 0.18, 68.0)


func _reset_crush_state() -> void:
	_crush_progress = 0.0
	_crush_active = false
	_trig_grab_pressed = false
	_trig_hold_sec = 0.0
	_crush_pulse_cd = 0.0
	_crush_creak_stage = 0
	_stop_crush_loop_audio()
	if is_instance_valid(force) and "_grab_loop_player" in force:
		var glp: Variant = force.get("_grab_loop_player")
		if is_instance_valid(glp) and glp is AudioStreamPlayer3D:
			(glp as AudioStreamPlayer3D).pitch_scale = 1.0
			(glp as AudioStreamPlayer3D).volume_db = -4.0


# ==============================================================================
# SUB-BASS HAPTICS & AUDIO HELPERS
# ==============================================================================

func _trigger_sub_bass_haptic(side: String, amp: float, duration: float, freq_hz: float = 65.0) -> void:
	var low_freq: float = clampf(freq_hz, 42.0, 95.0)
	if XRManager.has_method("play_haptic_pattern"):
		XRManager.call("play_haptic_pattern", side, [
			{"amp_start": amp, "amp_end": amp * 0.35, "freq_start": low_freq, "freq_end": maxf(42.0, low_freq - 14.0), "duration": duration},
		])
	else:
		XRManager.trigger_haptic(side, amp, duration, low_freq)


func _on_target_hover_locked(target: Node3D) -> void:
	# Subtle crisp 35 ms haptic lock tick + canonical "force_tk_lock" cue
	XRManager.trigger_haptic(hand_side, 0.15, 0.035, 78.0)
	if is_instance_valid(target) and DisplayServer.get_name() != "headless" and AudioManager.has_method("get_stream") and AudioManager.call("get_stream", "force_tk_lock") != null:
		AudioManager.play_3d("force_tk_lock", _get_target_center(target), -10.5, 0.04, 0.96)


func _play_whip_throw_sfx(pos: Vector3) -> void:
	if DisplayServer.get_name() == "headless":
		return
	if AudioManager.has_method("get_stream") and AudioManager.call("get_stream", "force_whip_throw") != null:
		AudioManager.play_3d("force_whip_throw", pos, -2.5, 0.05, 0.95)
	else:
		AudioManager.play_3d("force_push_release", pos, -3.0, 0.05, 0.84)


# ==============================================================================
# GRAB ENTRY, AMPLIFICATION & GESTURE EVALUATORS (SUITE [14] COMPATIBLE)
# ==============================================================================

## Starts a Synapse telekinesis grab on `target` (testable headless).
func begin_vr_grab(target: Node3D, hand_local: Vector3, aim_dir: Vector3) -> bool:
	if not is_instance_valid(force) or not is_instance_valid(target):
		return false
	var grabbed: Node3D = force.grab_begin_target(target, aim_dir)
	if not is_instance_valid(grabbed):
		return false
	_reset_crush_state()
	_anchor_hand_local = hand_local
	_anchor_target_world = grabbed.global_position + Vector3.UP * ForceSystem.GRAB_INITIAL_LIFT
	_grab_elapsed = 0.0
	var dist: float = jedi.get_chest_position().distance_to(grabbed.global_position) if (is_instance_valid(jedi) and jedi.is_inside_tree()) else 4.0
	_grab_yank_eligible = (grabbed is CharacterBase) and dist > PULL_YANK_MIN_DIST
	_anchor_amp = compute_distance_amplification(dist)
	if is_instance_valid(xr_origin) and xr_origin.is_inside_tree():
		_anchor_target_local = xr_origin.to_local(_anchor_target_world)
		_anchor_has_origin_local = true
	else:
		_anchor_has_origin_local = false
	force.set_vr_grab_world_target(_anchor_target_world)
	return true


## Distance-scaled telekinetic displacement amplification (2.5x up close .. 6.5x across the hall).
static func compute_distance_amplification(dist: float) -> float:
	return clampf(2.5 + maxf(dist, 0.0) * 0.25, 2.5, 6.5)


## Amplifies 3D hand displacement in XR origin space (default 3.2x preserves Suite [14]).
static func compute_amplified_target(anchor_target_world: Vector3, anchor_hand_local: Vector3, current_hand_local: Vector3, origin_basis: Basis = Basis.IDENTITY, amp_scale: float = DISPLACEMENT_AMP) -> Vector3:
	return anchor_target_world + origin_basis * ((current_hand_local - anchor_hand_local) * amp_scale)


## True when the Jedi physically thrusts their charging Force palm forward along palm_forward_world.
static func evaluate_palm_thrust_push(hand_vel_world: Vector3, palm_forward_world: Vector3, charge_time: float) -> bool:
	if charge_time < PALM_THRUST_MIN_CHARGE_SEC:
		return false
	var fwd: Vector3 = palm_forward_world.normalized() if palm_forward_world.length_squared() > 0.0001 else Vector3.FORWARD
	return hand_vel_world.dot(fwd) >= PALM_THRUST_MIN_SPEED


## True when the Jedi physically yanks their Force hand sharply back toward their chest to Force-Pull.
static func evaluate_pull_yank(hand_vel_world: Vector3, hand_to_head_dir: Vector3, target_dist: float) -> bool:
	if target_dist <= PULL_YANK_MIN_DIST:
		return false
	var to_h: Vector3 = hand_to_head_dir.normalized() if hand_to_head_dir.length_squared() > 0.0001 else Vector3.BACK
	return hand_vel_world.dot(to_h) >= PULL_YANK_MIN_SPEED


func _compute_instant_hand_velocity() -> Vector3:
	if _vel_samples.size() < 2:
		return Vector3.ZERO
	var b: Dictionary = _vel_samples[_vel_samples.size() - 1]
	var a: Dictionary = _vel_samples[maxi(0, _vel_samples.size() - 3)]
	var dt: float = float(b["t"]) - float(a["t"])
	if dt < 0.005:
		return Vector3.ZERO
	return ((b["pos"] as Vector3) - (a["pos"] as Vector3)) / dt


## True when BOTH hands thrust outward away from the Jedi's torso at >= 1.55 m/s simultaneously.
static func evaluate_dual_hand_repulse(left_vel_world: Vector3, right_vel_world: Vector3, head_right_world: Vector3) -> bool:
	var r: Vector3 = Vector3(head_right_world.x, 0.0, head_right_world.z)
	r = r.normalized() if r.length_squared() > 0.0001 else Vector3.RIGHT
	return left_vel_world.dot(-r) >= REPULSE_MIN_OUTWARD_SPEED and right_vel_world.dot(r) >= REPULSE_MIN_OUTWARD_SPEED


## Unleashes a 360-degree omnidirectional Force Repulse centered on the VR Jedi.
func try_dual_hand_repulse() -> bool:
	if not is_instance_valid(jedi) or not is_instance_valid(force) or _repulse_cd > 0.0:
		return false
	if not force.has_energy(REPULSE_FORCE_COST):
		return false
	var energy_before: float = force.force_energy
	var origin: Vector3 = jedi.get_chest_position()
	var affected: Array = force.trigger_force_repulse(origin, REPULSE_RADIUS, REPULSE_FORCE_COST)
	if not affected.is_empty() or force.force_energy < energy_before - 0.5:
		_repulse_cd = REPULSE_COOLDOWN_SEC
		_trigger_sub_bass_haptic("left", 1.0, 0.18, 52.0)
		_trigger_sub_bass_haptic("right", 1.0, 0.18, 52.0)
		return true
	return false


# ==============================================================================
# BALLISTIC MAGNETISM & POSE-BASED WRIST-FLICK ANGULAR LEVERAGE
# ==============================================================================

func _compute_magnetic_throw(origin_pos: Vector3, launch_vel: Vector3, thrown_target: Node3D = null) -> Vector3:
	if force != null and force.has_method("compute_magnetic_throw_velocity"):
		var mag_v: Variant = force.call("compute_magnetic_throw_velocity", thrown_target, origin_pos, launch_vel)
		if mag_v is Vector3 and (mag_v as Vector3).length_squared() > 0.01:
			return mag_v as Vector3
	return _apply_throw_aim_assist(origin_pos, launch_vel)


## Public wrapper for 16-degree cone-assisted VR Force Throw ballistic magnetism (explosives, troopers, walls, floor).
func apply_throw_aim_assist(origin_pos: Vector3, launch_vel: Vector3) -> Vector3:
	return _apply_throw_aim_assist(origin_pos, launch_vel)


func _apply_throw_aim_assist(origin_pos: Vector3, launch_vel: Vector3) -> Vector3:
	var spd: float = launch_vel.length()
	if spd < 0.5 or not is_inside_tree():
		return launch_vel
	var base_dir: Vector3 = launch_vel / spd
	var cos_cone: float = cos(deg_to_rad(THROW_ASSIST_DEG))
	var best_dir: Vector3 = Vector3.ZERO
	var best_dot: float = cos_cone
	var best_priority_score: float = -INF
	var tree := get_tree()

	if tree != null:
		# 1. Explosive PhysicsProps (chain-detonation setup near Troopers!)
		for raw_pn: Variant in tree.get_nodes_in_group("physics_prop"):
			if not is_instance_valid(raw_pn):
				continue
			var pp := raw_pn as PhysicsProp
			if pp == null or not pp.is_explosive or pp.is_exploded or pp.is_shattered:
				continue
			if is_instance_valid(force) and pp == force.grabbed_target:
				continue
			var to_p: Vector3 = pp.global_position - origin_pos
			var dp: float = to_p.length()
			if dp < 1.5 or dp > 28.0:
				continue
			var nd_p: Vector3 = to_p / dp
			var dot_p: float = nd_p.dot(base_dir)
			if dot_p > cos_cone:
				var p_score: float = dot_p + 0.05
				if p_score > best_priority_score:
					best_priority_score = p_score
					best_dot = dot_p
					var t_fl: float = clampf(dp / maxf(spd, 6.0), 0.05, 0.95)
					var lead_p: Vector3 = pp.global_position + Vector3.UP * (0.5 * 9.81 * t_fl * t_fl * 0.72)
					best_dir = (lead_p - origin_pos).normalized()

		# 2. Living enemy Troopers (preferring clustered squads for domino bowling + ballistic gravity lead!)
		for raw_n: Variant in tree.get_nodes_in_group("trooper"):
			if not is_instance_valid(raw_n):
				continue
			var c := raw_n as CharacterBase
			if c == null or c.is_dead or (is_instance_valid(force) and c == force.grabbed_target):
				continue
			var tgt_pos: Vector3 = c.get_chest_position()
			var to: Vector3 = tgt_pos - origin_pos
			var d: float = to.length()
			if d < 1.5 or d > 28.0:
				continue
			var nd: Vector3 = to / d
			var dt: float = nd.dot(base_dir)
			if dt > cos_cone:
				var t_score: float = dt
				if t_score > best_priority_score:
					best_priority_score = t_score
					best_dot = dt
					var t_flight: float = clampf(d / maxf(spd, 6.0), 0.05, 0.95)
					var aim_target: Vector3 = tgt_pos + Vector3.UP * (0.5 * 9.81 * t_flight * t_flight * 0.72)
					best_dir = (aim_target - origin_pos).normalized()

	# 3. Wall-slam & Floor-slam magnetism fallback: evaluate ALL probes & choose closest highest-alignment normal!
	if best_dir == Vector3.ZERO:
		var world := get_world_3d()
		if world != null and world.direct_space_state != null:
			var excl: Array[RID] = []
			if is_instance_valid(jedi):
				excl.append(jedi.get_rid())
			if is_instance_valid(force) and is_instance_valid(force.grabbed_target) and force.grabbed_target is CollisionObject3D:
				excl.append((force.grabbed_target as CollisionObject3D).get_rid())
			var best_wall_score: float = -INF
			for ang_deg: float in [-12.0, -6.0, 0.0, 6.0, 12.0]:
				var probe_dir: Vector3 = base_dir.rotated(Vector3.UP, deg_to_rad(ang_deg)).normalized()
				var q := PhysicsRayQueryParameters3D.create(origin_pos, origin_pos + probe_dir * 16.0, 1, excl)
				q.collide_with_areas = false
				var wh: Dictionary = world.direct_space_state.intersect_ray(q)
				if not wh.is_empty():
					var wn: Vector3 = wh.get("normal", Vector3.UP)
					var wp: Vector3 = wh.get("position", origin_pos)
					var hit_align: float = probe_dir.dot(-wn)
					if absf(wn.y) < 0.45 and hit_align > 0.55:
						var wdist: float = origin_pos.distance_to(wp)
						var w_score: float = hit_align * 2.0 - (wdist * 0.06) - absf(ang_deg) * 0.02
						if w_score > best_wall_score:
							best_wall_score = w_score
							best_dot = maxf(cos_cone, probe_dir.dot(base_dir))
							best_dir = probe_dir
			# Downward flick floor-slam probe
			if best_dir == Vector3.ZERO and base_dir.y < -0.45:
				var fq := PhysicsRayQueryParameters3D.create(origin_pos, origin_pos + base_dir * 14.0, 1, excl)
				fq.collide_with_areas = false
				var fh: Dictionary = world.direct_space_state.intersect_ray(fq)
				if not fh.is_empty():
					var fn: Vector3 = fh.get("normal", Vector3.UP)
					if fn.y >= 0.65:
						best_dot = 1.0
						best_dir = base_dir

	if best_dir != Vector3.ZERO:
		var align_t: float = clampf((best_dot - cos_cone) / maxf(1.0 - cos_cone, 0.001), 0.0, 1.0)
		var blend: float = lerpf(THROW_ASSIST_BLEND, 0.86, align_t)
		return base_dir.lerp(best_dir, blend).normalized() * spd
	return launch_vel


func _record_hand_sample(local_pos: Vector3, t: float) -> void:
	var has_pose: bool = false
	var pose_lin: Vector3 = Vector3.ZERO
	var pose_ang: Vector3 = Vector3.ZERO
	var palm_fwd_local: Vector3 = Vector3.FORWARD
	if left_ctrl != null and is_instance_valid(left_ctrl):
		if left_ctrl.is_inside_tree():
			if is_instance_valid(xr_origin) and xr_origin.is_inside_tree():
				palm_fwd_local = (xr_origin.global_basis.inverse() * (-left_ctrl.global_basis.z)).normalized()
			else:
				palm_fwd_local = (-left_ctrl.basis.z).normalized()
		if left_ctrl.has_method("get_pose"):
			var pose: XRPose = left_ctrl.get_pose()
			if pose != null and pose.has_tracking_data:
				if pose.linear_velocity.length_squared() > 0.0001 or pose.angular_velocity.length_squared() > 0.0001:
					pose_lin = pose.linear_velocity
					pose_ang = pose.angular_velocity
					has_pose = true
	_vel_samples.append({
		"t": t,
		"pos": local_pos,
		"pose_lin": pose_lin,
		"pose_ang": pose_ang,
		"palm_fwd": palm_fwd_local,
		"has_pose": has_pose,
	})
	while _vel_samples.size() > 1 and (t - float(_vel_samples[0]["t"])) > FLICK_WINDOW_SEC:
		_vel_samples.remove_at(0)


func compute_flick_velocity() -> Vector3:
	if _vel_samples.size() < 2:
		return Vector3.ZERO
	var latest_t: float = float(_vel_samples[_vel_samples.size() - 1]["t"])
	var best_vel: Vector3 = Vector3.ZERO
	var best_spd: float = 0.0
	var weighted_sum: Vector3 = Vector3.ZERO
	var weight_total: float = 0.0

	if _vel_samples.size() >= 3:
		for i in range(1, _vel_samples.size()):
			var a: Dictionary = _vel_samples[i - 1]
			var b: Dictionary = _vel_samples[i]
			var ta: float = float(a["t"])
			var tb: float = float(b["t"])
			var age: float = latest_t - tb
			if age > FLICK_PEAK_WINDOW_SEC or age < FLICK_RELEASE_TAIL_SEC:
				continue
			var dt: float = tb - ta
			if dt < 0.005:
				continue
			var fd_vel: Vector3 = ((b["pos"] as Vector3) - (a["pos"] as Vector3)) / dt
			var sample_vel: Vector3 = fd_vel
			if b.get("has_pose", false) == true:
				var p_lin: Vector3 = b.get("pose_lin", Vector3.ZERO) as Vector3
				var p_ang: Vector3 = b.get("pose_ang", Vector3.ZERO) as Vector3
				var p_fwd: Vector3 = b.get("palm_fwd", Vector3.FORWARD) as Vector3
				# Crisp wrist snaps add true angular lever velocity cross(ang, palm_fwd * 0.42)!
				var wrist_lever: Vector3 = p_ang.cross(p_fwd * WRIST_LEVER_ARM_M)
				var base_lin: Vector3 = p_lin.lerp(fd_vel, 0.35) if p_lin.length_squared() > 0.0025 else fd_vel
				sample_vel = base_lin + wrist_lever
			var sp: float = sample_vel.length()
			if sp > 0.01:
				var w: float = sp * sp
				weighted_sum += sample_vel * w
				weight_total += w
				if sp > best_spd:
					best_spd = sp
					best_vel = sample_vel
		if weight_total > 0.0001 and best_spd > 0.01:
			var smooth_vel: Vector3 = weighted_sum / weight_total
			# Blend smoothed window with peak to preserve crisp snap velocity while eliminating 1-frame jitter
			return smooth_vel.lerp(best_vel, 0.55)

	var oldest: Dictionary = _vel_samples[0]
	var newest: Dictionary = _vel_samples[_vel_samples.size() - 1]
	var full_dt: float = float(newest["t"]) - float(oldest["t"])
	if full_dt < 0.01:
		return Vector3.ZERO
	var fallback_v: Vector3 = ((newest["pos"] as Vector3) - (oldest["pos"] as Vector3)) / full_dt
	if newest.get("has_pose", false) == true:
		var p_ang2: Vector3 = newest.get("pose_ang", Vector3.ZERO) as Vector3
		var p_fwd2: Vector3 = newest.get("palm_fwd", Vector3.FORWARD) as Vector3
		fallback_v += p_ang2.cross(p_fwd2 * WRIST_LEVER_ARM_M)
	return fallback_v


func _get_hand_local() -> Vector3:
	if is_instance_valid(xr_origin) and is_instance_valid(left_ctrl):
		return xr_origin.to_local(left_ctrl.global_position)
	return left_ctrl.position if is_instance_valid(left_ctrl) else Vector3.ZERO


func _get_blended_aim() -> Vector3:
	var eye_origin: Vector3 = _get_eye_origin()
	var gaze_f: Vector3 = _get_gaze_dir()
	var hand_f: Vector3 = _get_palm_forward_world()
	var hand_origin: Vector3 = _get_palm_world_pos()
	var hw: float = compute_dynamic_hand_weight(eye_origin, hand_origin, gaze_f, hand_f)
	var blended: Vector3 = gaze_f * (1.0 - hw) + hand_f * hw
	return blended.normalized() if blended.length_squared() > 0.0001 else gaze_f


# ==============================================================================
# DIEGETIC FRESNEL TK HIGHLIGHT & ELASTIC BEZIER PALM TETHER
# ==============================================================================

func _clear_all_highlights() -> void:
	if _vfx_hl_target != null and is_instance_valid(_vfx_hl_target) and VfxManager.has_method("set_tk_highlight"):
		VfxManager.call("set_tk_highlight", _vfx_hl_target, "none", 0.0)
	_vfx_hl_target = null
	_vfx_hl_state = ""
	_vfx_hl_crush = -1.0
	_clear_fallback_rim()
	if _halo_mesh != null and is_instance_valid(_halo_mesh):
		_halo_mesh.visible = false


func _clear_fallback_rim() -> void:
	for raw_mi: Variant in _fallback_rim_meshes:
		if not is_instance_valid(raw_mi):
			continue
		var mi := raw_mi as MeshInstance3D
		if mi != null and mi.material_overlay == _fallback_rim_mat:
			mi.material_overlay = null
	_fallback_rim_meshes.clear()
	_fallback_rim_target = null


func _apply_fallback_rim(target: Node3D, state: String, crush_ratio: float) -> void:
	if _fallback_rim_mat == null or DisplayServer.get_name() == "headless" or not is_instance_valid(target):
		return
	var prev_rim_t: Node3D = _fallback_rim_target if is_instance_valid(_fallback_rim_target) else null
	if target != prev_rim_t:
		_clear_fallback_rim()
		_fallback_rim_target = target
		for raw_child: Variant in target.find_children("*", "MeshInstance3D", true, false):
			if not is_instance_valid(raw_child):
				continue
			var mi := raw_child as MeshInstance3D
			if mi == null or mi.is_in_group("fpv_visible"):
				continue
			# Never overwrite a foreign material_overlay (e.g. VfxManager scan reveal)
			if mi.material_overlay != null:
				continue
			mi.material_overlay = _fallback_rim_mat
			_fallback_rim_meshes.append(mi)

	var is_exp: bool = (target is PhysicsProp and (target as PhysicsProp).is_explosive) or (target is ThermalDetonator)
	var low_energy: bool = is_instance_valid(force) and not force.has_energy(ForceSystem.GRAB_COST) and state == "hover"
	var col: Color = Color(0.24, 0.88, 1.0, 1.0)
	var strength: float = 0.72
	if low_energy:
		col = Color(0.42, 0.52, 0.60, 0.65)
		strength = 0.32
	elif is_exp:
		col = Color(1.0, 0.56, 0.16, 1.0)
		strength = 1.15 if state != "hover" else 0.88
	elif state == "grab" or state == "crush":
		col = Color(0.42, 0.94, 1.0, 1.0)
		strength = 1.32
	_fallback_rim_mat.set_shader_parameter("rim_color", col)
	_fallback_rim_mat.set_shader_parameter("rim_strength", strength)
	_fallback_rim_mat.set_shader_parameter("pulse_speed", 6.5 if state == "crush" else (4.2 if state == "grab" else 2.6))
	_fallback_rim_mat.set_shader_parameter("crush_amount", clampf(crush_ratio, 0.0, 1.0))


func _compute_target_fit_radius(target: Node3D) -> float:
	if not is_instance_valid(target):
		return 0.28
	if target is ThermalDetonator:
		return 0.09
	if target is CharacterBase:
		return 0.56
	var max_axis: float = 0.0
	for raw_child: Variant in target.find_children("*", "MeshInstance3D", true, false):
		if not is_instance_valid(raw_child):
			continue
		var mi := raw_child as MeshInstance3D
		if mi != null and mi.mesh != null and not mi.is_in_group("fpv_visible"):
			var sz: float = mi.get_aabb().get_longest_axis_size() * mi.scale.length() * 0.577
			max_axis = maxf(max_axis, sz)
	if max_axis > 0.02:
		return clampf(max_axis * 0.55, 0.09, 0.68)
	return 0.28


func _update_halo(target: Node3D, locked: bool) -> void:
	if target == null or not is_instance_valid(target) or not target.is_inside_tree():
		_clear_all_highlights()
		return

	var state: String = "crush" if (locked and (_crush_active or _crush_progress > 0.05)) else ("grab" if locked else "hover")
	var crush_amt: float = _crush_progress if locked else 0.0

	# 1. Preferred path: VfxManager.set_tk_highlight (Wave B canonical Fresnel silhouette highlight)
	if VfxManager.has_method("set_tk_highlight"):
		if _vfx_hl_target != target and _vfx_hl_target != null and is_instance_valid(_vfx_hl_target):
			VfxManager.call("set_tk_highlight", _vfx_hl_target, "none", 0.0)
		if _vfx_hl_target != target or _vfx_hl_state != state or absf(_vfx_hl_crush - crush_amt) > 0.02:
			VfxManager.call("set_tk_highlight", target, state, crush_amt)
			_vfx_hl_target = target
			_vfx_hl_state = state
			_vfx_hl_crush = crush_amt
		_clear_fallback_rim()
		if is_instance_valid(_halo_mesh):
			_halo_mesh.visible = false
		return

	# 2. Direct Fresnel tk_rim_highlight.gdshader fallback (Wave A shader already present!)
	if _fallback_rim_mat != null and DisplayServer.get_name() != "headless":
		_apply_fallback_rim(target, state, crush_amt)
		if is_instance_valid(_halo_mesh):
			_halo_mesh.visible = false
		return

	# 3. Last-resort lightweight AABB-fitted ring fallback (never a giant 0.78 m donut on 5 cm detonators!)
	if not is_instance_valid(_halo_mesh):
		return
	_halo_mesh.visible = true
	var center: Vector3 = _get_target_center(target)
	var base_rad: float = _compute_target_fit_radius(target)
	_halo_mesh.global_position = center
	if is_instance_valid(xr_cam) and xr_cam.is_inside_tree():
		var to_cam: Vector3 = xr_cam.global_position - center
		if to_cam.length_squared() > 0.0001:
			var up: Vector3 = Vector3.UP if absf(to_cam.normalized().dot(Vector3.UP)) < 0.95 else Vector3.FORWARD
			_halo_mesh.look_at(xr_cam.global_position, up)
			_halo_mesh.rotate_object_local(Vector3.RIGHT, PI * 0.5)
	var pulse: float = 1.0 + sin(_halo_time * (14.0 if state == "crush" else (9.0 if locked else 4.5))) * (0.08 if locked else 0.04)
	_halo_mesh.scale = Vector3.ONE * (base_rad * pulse * (1.0 - crush_amt * 0.28))
	if _halo_mat != null:
		var is_exp: bool = (target is PhysicsProp and (target as PhysicsProp).is_explosive) or (target is ThermalDetonator)
		if state == "crush":
			_halo_mat.albedo_color = Color(1.0, 0.62, 0.22, 0.94)
		elif is_exp:
			_halo_mat.albedo_color = Color(1.0, 0.56, 0.16, 0.85 if locked else 0.62)
		else:
			_halo_mat.albedo_color = Color(0.18, 0.96, 1.0, 0.88) if locked else Color(0.28, 0.80, 1.0, 0.52)


func _update_tether(target: Node3D, active: bool, delta: float = 0.016, flow_sign: float = 1.0) -> void:
	if not active or not is_instance_valid(target) or not target.is_inside_tree() or not is_instance_valid(left_ctrl) or not left_ctrl.is_inside_tree():
		if is_instance_valid(_tether_arc) and _tether_arc.has_method("set_active"):
			_tether_arc.call("set_active", false)
		if is_instance_valid(_tether_mesh):
			_tether_mesh.visible = false
		return

	var a: Vector3 = _get_palm_world_pos()
	var b: Vector3 = _get_target_center(target)
	var palm_fwd: Vector3 = _get_palm_forward_world()
	var target_vel: Vector3 = Vector3.ZERO
	if target is CharacterBase:
		target_vel = (target as CharacterBase).velocity
	elif target is RigidBody3D:
		target_vel = (target as RigidBody3D).linear_velocity
	elif target is ThermalDetonator:
		target_vel = (target as ThermalDetonator).velocity

	var goal_p: Vector3 = force.get_grab_target_position() if (force != null and force.is_grabbing()) else b
	var strain: float = clampf(b.distance_to(goal_p) / 3.0 + target_vel.length() * 0.04, 0.18, 1.0)
	var is_exp: bool = (target is PhysicsProp and (target as PhysicsProp).is_explosive) or (target is ThermalDetonator)
	var tint: Color = Color(1.0, 0.58, 0.18, 0.95) if is_exp else Color(0.28, 0.88, 1.0, 0.95)
	if force != null and force.force_energy < ForceSystem.MAX_ENERGY * 0.20:
		tint.a = 0.45 + 0.35 * absf(sin(_halo_time * 18.0))

	if _tether_arc != null and is_instance_valid(_tether_arc) and _tether_arc.has_method("update_tether"):
		_tether_arc.call("update_tether", a, b, target_vel, strain, _crush_progress, tint, delta, flow_sign, palm_fwd)
		return

	# Built-in 24-segment curved Bezier ImmediateMesh fallback
	if not is_instance_valid(_tether_mesh) or _tether_imm == null:
		return
	var span: Vector3 = b - a
	var dist: float = span.length()
	if dist < 0.15:
		_tether_mesh.visible = false
		return
	var dir: Vector3 = span / dist
	var p0: Vector3 = a
	var p3: Vector3 = b
	var p1: Vector3 = p0 + palm_fwd * clampf(dist * 0.30, 0.25, 2.2)
	var p2: Vector3 = p3 - target_vel.limit_length(14.0) * 0.12 + Vector3.UP * lerpf(0.24, 0.04, maxf(strain, _crush_progress))
	var cam_pos: Vector3 = xr_cam.global_position if (is_instance_valid(xr_cam) and xr_cam.is_inside_tree()) else a.lerp(b, 0.5) + Vector3.UP * 1.5

	if _tether_shader_mat != null:
		_tether_shader_mat.set_shader_parameter("tether_color", tint)
		_tether_shader_mat.set_shader_parameter("tension", strain)
		_tether_shader_mat.set_shader_parameter("crush_amount", _crush_progress)
		_tether_shader_mat.set_shader_parameter("intensity", lerpf(1.1, 2.1, maxf(strain * 0.6, _crush_progress)))
		_tether_shader_mat.set_shader_parameter("scroll_speed", lerpf(3.0, 7.0, maxf(strain, _crush_progress)) * flow_sign)
	elif _tether_mat != null:
		var c_col: Color = tint.lerp(Color(1.0, 0.58, 0.20, 0.92), _crush_progress * 0.75)
		c_col.a = 0.38 + 0.16 * sin(_halo_time * 12.0) + _crush_progress * 0.35
		_tether_mat.albedo_color = c_col

	const SEGS := 24
	_tether_imm.clear_surfaces()
	_tether_imm.surface_begin(Mesh.PRIMITIVE_TRIANGLE_STRIP)
	var prev_pt: Vector3 = p0
	for i in range(SEGS + 1):
		var u: float = float(i) / float(SEGS)
		var inv: float = 1.0 - u
		var pt: Vector3 = p0 * (inv * inv * inv) + p1 * (3.0 * inv * inv * u) + p2 * (3.0 * inv * u * u) + p3 * (u * u * u)
		var tan_v: Vector3 = (pt - prev_pt) if i > 0 else (p1 - p0)
		if tan_v.length_squared() < 0.00001:
			tan_v = dir
		else:
			tan_v = tan_v.normalized()
		var to_c: Vector3 = (cam_pos - pt).normalized() if cam_pos.distance_squared_to(pt) > 0.0001 else Vector3.UP
		var side: Vector3 = tan_v.cross(to_c)
		if side.length_squared() < 0.00001:
			side = Vector3.RIGHT
		else:
			side = side.normalized()
		var half_w: float = lerpf(0.022, 0.056, u) * (0.75 + 0.35 * sin(u * PI))
		_tether_imm.surface_set_color(tint)
		_tether_imm.surface_set_uv(Vector2(u, 0.0))
		_tether_imm.surface_add_vertex(pt - side * half_w)
		_tether_imm.surface_set_color(tint)
		_tether_imm.surface_set_uv(Vector2(u, 1.0))
		_tether_imm.surface_add_vertex(pt + side * half_w)
		prev_pt = pt
	_tether_imm.surface_end()
	_tether_mesh.visible = true
