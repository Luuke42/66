class_name VRHandVisual
extends Node3D
## Film-reference rigged VR hand & forearm gauntlet (501st Phase II Clone Trooper & Jedi Knight).
##
## Loads the real 22-bone Blender-extracted GLBs from res://assets/characters/vr_hands/
## and drives Skeleton3D finger phalanx rotations directly for authentic grip wrapping.
## Left hand includes a sleek flush inner-wrist micro-HUD displaying ONLY vital meters
## (Health + Force Energy for Jedi; Health + Cover Anchor / Flashlight LED for Troopers).
## Zero trick names, banners, or combo overlays anywhere.

const FINGER_NAMES := ["Thumb", "Index", "Middle", "Ring", "Pinky"]
const FINGER_POSE_LERP_RATE := 15.0

@export var hand_side: String = "right" # "left" or "right"
@export var team_style: String = "jedi" # "jedi" or "trooper"
@export var robed_sleeve: bool = false
@export var show_wrist_hud: bool = true
@export var tight_fpv_grip: bool = false
@export var desktop_fpv_arms: bool = false

var _visual_root: Node3D = null
var _skeleton: Skeleton3D = null
var _finger_bones: Array[Dictionary] = []
var _grip_curl: float = 0.25
var _trigger_curl: float = 0.15
var _weapon_grip_mode: bool = false
var _force_pose_mode: String = "none"
var _fpv_pose_mode: String = "none" # "none", "pistol_grip", "forend_cradle", "vent_open"
var _crush_amount: float = 0.0
var _crush_tremble_t: float = 0.0
var _finger_dirty: bool = false
var _finger_pose_initialized: bool = false
var _robe_tint: Color = Color(1.0, 1.0, 1.0, 1.0)
var _clone_skin_id: String = "standard_501st"
var _last_hud_key: String = ""

var _wrist_hud_root: Node3D = null
var _wrist_viewport: SubViewport = null
var _wrist_canvas: Control = null
var _wrist_screen_mesh: MeshInstance3D = null
var _wrist_screen_mat: StandardMaterial3D = null
var _wrist_hud_alpha: float = 1.0
var _force_show_wrist_hud: bool = false
var _hp_bar: ColorRect = null
var _force_bar: ColorRect = null
var _force_row: Control = null
var _trooper_row: Control = null
var _cover_led: ColorRect = null
var _flash_led: ColorRect = null

static var _scene_cache: Dictionary = {}
static var _housing_mat: StandardMaterial3D = null


func _ready() -> void:
	add_to_group("fpv_visible")
	_rebuild()


func _process(delta: float) -> void:
	if _force_pose_mode == "force_crush" and _crush_amount > 0.02 and is_instance_valid(_skeleton):
		_crush_tremble_t += delta
		_finger_dirty = true
	if _finger_dirty and is_instance_valid(_skeleton):
		step_finger_smoothing(delta)


func configure(side: String, style: String, robed: bool = false) -> void:
	if hand_side == side and team_style == style and robed_sleeve == robed and is_instance_valid(_visual_root):
		return
	hand_side = side
	team_style = style
	robed_sleeve = robed
	if is_node_ready():
		_rebuild()


func set_grip_pose(grip: float, trigger: float, holding_weapon: bool = false, snap: bool = false) -> void:
	var ng := clampf(grip, 0.0, 1.0)
	var nt := clampf(trigger, 0.0, 1.0)
	var changed := absf(ng - _grip_curl) > 0.0005 or absf(nt - _trigger_curl) > 0.0005 or _weapon_grip_mode != holding_weapon
	_grip_curl = ng
	_trigger_curl = nt
	_weapon_grip_mode = holding_weapon
	if changed or snap or not _finger_pose_initialized:
		_update_finger_targets(snap or _should_snap_hidden_setup())


func set_force_pose(mode: String, crush_amount: float = -1.0, snap: bool = false) -> void:
	var norm_mode := _normalize_force_pose_mode(mode)
	var changed: bool = _force_pose_mode != norm_mode
	_force_pose_mode = norm_mode
	if crush_amount >= 0.0:
		var clamped_c: float = clampf(crush_amount, 0.0, 1.0)
		if absf(clamped_c - _crush_amount) > 0.004:
			_crush_amount = clamped_c
			changed = true
	elif norm_mode != "force_crush" and _crush_amount > 0.0:
		_crush_amount = 0.0
		changed = true
	if changed or snap or not _finger_pose_initialized:
		_update_finger_targets(snap or _should_snap_hidden_setup())


func set_crush_amount(amount: float) -> void:
	var clamped_c: float = clampf(amount, 0.0, 1.0)
	if absf(clamped_c - _crush_amount) > 0.004:
		_crush_amount = clamped_c
		if _force_pose_mode == "force_crush":
			_update_finger_targets(false)


func get_palm_socket_world_pos() -> Vector3:
	var side_sign: float = 1.0 if hand_side == "left" else -1.0
	var local_palm: Vector3 = Vector3(0.024 * side_sign, -0.004, -0.048)
	if is_inside_tree():
		return to_global(local_palm)
	return position + local_palm


func get_palm_forward_world() -> Vector3:
	if is_inside_tree():
		return (-global_basis.z).normalized()
	return Vector3.FORWARD


func get_palm_normal_world() -> Vector3:
	var side_sign: float = 1.0 if hand_side == "left" else -1.0
	if is_inside_tree():
		return (global_basis.x * side_sign).normalized()
	return Vector3(side_sign, 0.0, 0.0)


func get_wrist_hud_world_transform() -> Transform3D:
	if _wrist_hud_root != null and is_instance_valid(_wrist_hud_root) and _wrist_hud_root.is_inside_tree():
		return _wrist_hud_root.global_transform
	return global_transform if is_inside_tree() else Transform3D.IDENTITY


func set_wrist_hud_enabled(enabled: bool) -> void:
	_force_show_wrist_hud = enabled
	show_wrist_hud = enabled
	if enabled:
		if not is_instance_valid(_wrist_hud_root) and is_instance_valid(_visual_root):
			_build_wrist_hud()
		if is_instance_valid(_wrist_hud_root):
			_wrist_hud_root.visible = true
	else:
		if is_instance_valid(_wrist_hud_root):
			_wrist_hud_root.visible = false


## Smooth wrist-gaze auto-fade (0.0 = hidden, 1.0 = full holographic clarity) with zero redraw cost.
func set_wrist_hud_visibility(alpha: float) -> void:
	var clamped_a: float = clampf(alpha, 0.0, 1.0)
	_wrist_hud_alpha = clamped_a
	if _wrist_screen_mat != null:
		_wrist_screen_mat.albedo_color = Color(1.0, 1.0, 1.0, clamped_a)
	if _wrist_screen_mesh != null and is_instance_valid(_wrist_screen_mesh):
		_wrist_screen_mesh.visible = clamped_a > 0.015


func get_wrist_hud_visibility() -> float:
	return _wrist_hud_alpha


func set_fpv_pose_mode(mode: String, snap: bool = false) -> void:
	var norm_mode := _normalize_fpv_pose_mode(mode)
	if _fpv_pose_mode == norm_mode and not snap and _finger_pose_initialized:
		return
	_fpv_pose_mode = norm_mode
	_update_finger_targets(snap or _should_snap_hidden_setup())


func snap_finger_pose() -> void:
	_update_finger_targets(true)


func get_finger_smooth_state() -> Dictionary:
	var cur_angles: Dictionary = {}
	var tgt_angles: Dictionary = {}
	var cur_spreads: Dictionary = {}
	var tgt_spreads: Dictionary = {}
	for entry in _finger_bones:
		var key := "%s%d" % [str(entry["finger"]), int(entry["phalanx"])]
		cur_angles[key] = float(entry.get("cur_ang", 0.0))
		tgt_angles[key] = float(entry.get("target_ang", 0.0))
		cur_spreads[key] = float(entry.get("cur_spread", 0.0))
		tgt_spreads[key] = float(entry.get("target_spread", 0.0))
	return {
		"lerp_rate": FINGER_POSE_LERP_RATE,
		"is_settling": _finger_dirty,
		"force_pose_mode": _force_pose_mode,
		"fpv_pose_mode": _fpv_pose_mode,
		"cur_angles": cur_angles,
		"target_angles": tgt_angles,
		"cur_spreads": cur_spreads,
		"target_spreads": tgt_spreads,
	}


func _should_snap_hidden_setup() -> bool:
	return is_inside_tree() and not is_visible_in_tree()


static func _normalize_force_pose_mode(mode: String) -> String:
	var low := mode.strip_edges().to_lower()
	match low:
		"open":
			return "open"
		"fist":
			return "fist"
		"grip_saber":
			return "saber_grip"
		"grip_rifle":
			return "grip_rifle"
		"force_push":
			return "force_push_charge"
		"force_pull":
			return "force_grip"
		"point":
			return "point"
		_:
			return mode


static func _normalize_fpv_pose_mode(mode: String) -> String:
	var low := mode.strip_edges().to_lower()
	if low == "grip_rifle":
		return "pistol_grip"
	return mode


func apply_appearance_tint(robe_tint: Color, clone_skin_id: String = "standard_501st") -> void:
	_robe_tint = robe_tint
	_clone_skin_id = clone_skin_id
	if not is_instance_valid(_visual_root):
		return
	for raw_n: Variant in _visual_root.find_children("*", "MeshInstance3D", true, false):
		if not is_instance_valid(raw_n):
			continue
		var mi := raw_n as MeshInstance3D
		if mi == null or mi.mesh == null or String(mi.name).begins_with("WristHUD") or String(mi.name) == "Housing":
			continue
		for s in mi.mesh.get_surface_count():
			var base := mi.get_surface_override_material(s) as StandardMaterial3D
			if base == null:
				base = mi.mesh.surface_get_material(s) as StandardMaterial3D
			if base == null:
				continue
			var mname := (String(mi.name) + " " + base.resource_name).to_lower()
			if team_style == "jedi" and robed_sleeve and (mname.contains("robe") or mname.contains("cloak") or mname.contains("sleeve")):
				var dup := base.duplicate() as StandardMaterial3D
				dup.albedo_color = Color(_robe_tint.r, _robe_tint.g, _robe_tint.b, 1.0)
				mi.set_surface_override_material(s, dup)
			elif team_style == "trooper" and (mname.contains("armor") or mname.contains("plastoid") or mname.contains("white") or mname.contains("gauntlet")):
				var dup2 := base.duplicate() as StandardMaterial3D
				var c := dup2.albedo_color
				if c.get_luminance() > 0.84:
					var scale_l := 0.84 / maxf(c.get_luminance(), 0.001)
					dup2.albedo_color = Color(c.r * scale_l, c.g * scale_l, c.b * scale_l, c.a)
				dup2.roughness = maxf(dup2.roughness, 0.42)
				mi.set_surface_override_material(s, dup2)


func update_wrist_hud(
	hp_ratio: float,
	force_ratio: float,
	is_jedi: bool,
	cover_anchored: bool = false,
	flashlight_on: bool = false,
	grenade_ready: bool = true,
	scan_ready: bool = true,
	push_charge: float = 0.0,
	match_jedi_alive: int = -1,
	match_trooper_progress: float = -1.0,
	posture_ratio: float = 1.0,
	guard_broken: bool = false,
	armor_ratio: float = 0.0,
	armor_plates: int = 0,
	radar_sectors: Vector3 = Vector3.ZERO,
	grenade_ratio: float = -1.0,
	scan_ratio: float = -1.0,
	dojo_stage: int = 0,
	dojo_remaining: int = 0
) -> void:
	if not is_instance_valid(_wrist_hud_root):
		return
	var hp: float = clampf(hp_ratio, 0.0, 1.0)
	var fr: float = clampf(force_ratio, 0.0, 1.0)
	var pc: float = clampf(push_charge, 0.0, 1.0)
	var mtp: float = clampf(match_trooper_progress, -1.0, 1.0)
	var pr: float = clampf(posture_ratio, 0.0, 1.0)
	var ar: float = clampf(armor_ratio, 0.0, 1.0)
	var gr: float = clampf(grenade_ratio, 0.0, 1.0) if grenade_ratio >= 0.0 else (1.0 if grenade_ready else 0.0)
	var sr: float = clampf(scan_ratio, 0.0, 1.0) if scan_ratio >= 0.0 else (1.0 if scan_ready else 0.0)
	var rl: float = clampf(radar_sectors.x, 0.0, 1.0)
	var rc: float = clampf(radar_sectors.y, 0.0, 1.0)
	var rr: float = clampf(radar_sectors.z, 0.0, 1.0)
	var hud_key: String = "%d|%d|%d|%d|%d|%d|%d|%d|%d|%d|%d|%d|%d|%d|%d|%d|%d|%d|%d" % [
		int(round(hp * 100.0)), int(round(fr * 100.0)), int(is_jedi),
		int(cover_anchored), int(flashlight_on), int(round(gr * 20.0)), int(round(sr * 20.0)),
		int(round(pc * 50.0)), match_jedi_alive, int(round(mtp * 50.0)),
		int(round(pr * 50.0)), int(guard_broken), int(round(ar * 50.0)), armor_plates,
		int(round(rl * 12.0)), int(round(rc * 12.0)), int(round(rr * 12.0)),
		dojo_stage, dojo_remaining
	]
	if hud_key == _last_hud_key:
		return
	_last_hud_key = hud_key
	if _wrist_canvas != null and is_instance_valid(_wrist_canvas):
		_wrist_canvas.set("hp_ratio", hp)
		_wrist_canvas.set("force_ratio", fr)
		_wrist_canvas.set("is_jedi", is_jedi)
		_wrist_canvas.set("cover_anchored", cover_anchored)
		_wrist_canvas.set("flashlight_on", flashlight_on)
		_wrist_canvas.set("grenade_ready", grenade_ready)
		_wrist_canvas.set("scan_ready", scan_ready)
		_wrist_canvas.set("grenade_ratio", gr)
		_wrist_canvas.set("scan_ratio", sr)
		_wrist_canvas.set("push_charge", pc)
		_wrist_canvas.set("posture_ratio", pr)
		_wrist_canvas.set("guard_broken", guard_broken)
		_wrist_canvas.set("armor_ratio", ar)
		_wrist_canvas.set("armor_plates", armor_plates)
		_wrist_canvas.set("radar_sectors", Vector3(rl, rc, rr))
		_wrist_canvas.set("match_jedi_alive", match_jedi_alive)
		_wrist_canvas.set("match_trooper_progress", mtp)
		_wrist_canvas.set("dojo_stage", dojo_stage)
		_wrist_canvas.set("dojo_remaining", dojo_remaining)
		_wrist_canvas.queue_redraw()
	if is_instance_valid(_wrist_viewport):
		_wrist_viewport.render_target_update_mode = SubViewport.UPDATE_ONCE


func get_wrist_hud_label_count() -> int:
	if _wrist_hud_root == null or not is_instance_valid(_wrist_hud_root):
		return 0
	return _wrist_hud_root.find_children("*", "Label", true, false).size()


func get_wrist_viewport_size() -> Vector2i:
	return _wrist_viewport.size if (_wrist_viewport != null and is_instance_valid(_wrist_viewport)) else Vector2i.ZERO


func _rebuild() -> void:
	if _visual_root != null and is_instance_valid(_visual_root):
		remove_child(_visual_root)
		_visual_root.queue_free()
	_skeleton = null
	_finger_bones.clear()
	_wrist_hud_root = null
	_wrist_viewport = null
	_wrist_screen_mesh = null
	_wrist_screen_mat = null

	_visual_root = Node3D.new()
	_visual_root.name = "GauntletRoot"
	_visual_root.add_to_group("fpv_visible")
	add_child(_visual_root)

	var side_short := "l" if hand_side == "left" else "r"
	var style_key := "trooper" if team_style == "trooper" else "jedi"
	var glb_path := "res://assets/characters/vr_hands/vr_hand_%s_%s.glb" % [style_key, side_short]
	if style_key == "jedi" and robed_sleeve:
		var robed_path := "res://assets/characters/vr_hands/vr_hand_jedi_robed_%s.glb" % side_short
		if ResourceLoader.exists(robed_path) or FileAccess.file_exists(robed_path):
			glb_path = robed_path
	var model := _instantiate_hand_glb(glb_path)
	if model != null:
		model.name = "HandModel"
		_mark_fpv_recursive(model)
		_visual_root.add_child(model)
		_skeleton = _find_skeleton(model)
		_cache_finger_bones()
	else:
		push_error("VRHandVisual: missing rigged hand asset %s" % glb_path)

	if (hand_side == "left" or _force_show_wrist_hud) and show_wrist_hud:
		_build_wrist_hud()

	apply_appearance_tint(_robe_tint, _clone_skin_id)
	_finger_pose_initialized = false
	_update_finger_targets(true)
	_apply_fpv_arm_visibility()


func set_desktop_fpv_arms(enabled: bool) -> void:
	desktop_fpv_arms = enabled
	_apply_fpv_arm_visibility()


func has_sculpted_fpv_arms() -> bool:
	if not is_instance_valid(_visual_root):
		return false
	for raw_n: Variant in _visual_root.find_children("*", "MeshInstance3D", true, false):
		if is_instance_valid(raw_n) and String((raw_n as Node).name).begins_with("FPV_"):
			return true
	return false


func _apply_fpv_arm_visibility() -> void:
	if not is_instance_valid(_visual_root):
		return
	var has_sculpted := false
	for raw_n: Variant in _visual_root.find_children("*", "MeshInstance3D", true, false):
		if not is_instance_valid(raw_n):
			continue
		var mi := raw_n as MeshInstance3D
		if mi == null:
			continue
		var nm := String(mi.name)
		if nm.begins_with("FPV_"):
			has_sculpted = true
			mi.visible = desktop_fpv_arms
	if has_sculpted:
		for raw_n2: Variant in _visual_root.find_children("*", "MeshInstance3D", true, false):
			if not is_instance_valid(raw_n2):
				continue
			var mi2 := raw_n2 as MeshInstance3D
			if mi2 != null and String(mi2.name).to_lower().contains("fadecuff"):
				mi2.visible = not desktop_fpv_arms


static func _instantiate_hand_glb(glb_path: String) -> Node3D:
	if ResourceLoader.exists(glb_path):
		var ps := load(glb_path) as PackedScene
		if ps != null:
			return ps.instantiate() as Node3D
	if not FileAccess.file_exists(glb_path):
		return null
	if _scene_cache.has(glb_path):
		return (_scene_cache[glb_path] as PackedScene).instantiate() as Node3D
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	if doc.append_from_file(ProjectSettings.globalize_path(glb_path), state) != OK:
		return null
	var root := doc.generate_scene(state) as Node3D
	if root == null:
		return null
	_set_owner_recursive(root, root)
	var packed := PackedScene.new()
	if packed.pack(root) == OK:
		_scene_cache[glb_path] = packed
		root.free()
		return packed.instantiate() as Node3D
	return root


static func _set_owner_recursive(node: Node, owner_root: Node) -> void:
	for child in node.get_children():
		child.owner = owner_root
		_set_owner_recursive(child, owner_root)


static func _mark_fpv_recursive(node: Node) -> void:
	node.add_to_group("fpv_visible")
	for child in node.get_children():
		_mark_fpv_recursive(child)


static func _find_skeleton(node: Node) -> Skeleton3D:
	if not is_instance_valid(node):
		return null
	if node is Skeleton3D:
		return node as Skeleton3D
	for raw_child: Variant in node.get_children():
		if not is_instance_valid(raw_child) or not (raw_child is Node):
			continue
		var found := _find_skeleton(raw_child as Node)
		if found != null:
			return found
	return null


func _cache_finger_bones() -> void:
	_finger_bones.clear()
	if not is_instance_valid(_skeleton):
		return
	var side_cap := "Left" if hand_side == "left" else "Right"
	var mirror := -1.0 if hand_side == "left" else 1.0
	var palm_in := Vector3(1.0, 0.0, 0.0) if hand_side == "left" else Vector3(-1.0, 0.0, 0.0)

	for fn in FINGER_NAMES:
		for phalanx in [1, 2, 3]:
			var bname := "%sHand%s%d" % [side_cap, fn, phalanx]
			var cname := "%sHand%s%d" % [side_cap, fn, phalanx + 1]
			var b_idx := _skeleton.find_bone(bname)
			var c_idx := _skeleton.find_bone(cname)
			if b_idx < 0 or c_idx < 0:
				continue
			var b_grest := _skeleton.get_bone_global_rest(b_idx)
			var c_grest := _skeleton.get_bone_global_rest(c_idx)
			var bone_dir := (c_grest.origin - b_grest.origin).normalized()
			if bone_dir.length_squared() < 0.0001:
				continue
			var world_axis: Vector3
			var saber_axis: Vector3
			if fn == "Thumb":
				# Real-world rifle/pistol thumb kinematics (mirrored cleanly for Left hand):
				if phalanx == 1:
					world_axis = Vector3(-0.72, 0.69 * mirror, 0.0).normalized()
					# Martial lightsaber grip thumb wrap: CMC hugs hilt side & rolls smoothly over upper index knuckle!
					saber_axis = Vector3(-0.88, 0.28 * mirror, -0.38 * mirror).normalized()
				elif phalanx == 2:
					world_axis = Vector3(-0.55, -0.83 * mirror, 0.0).normalized()
					# MCP wraps cleanly around the cylindrical hilt front (-Z) toward the opposing fingers!
					saber_axis = Vector3(-0.42, -0.88 * mirror, -0.22 * mirror).normalized()
				else:
					world_axis = Vector3(-0.85, -0.52 * mirror, 0.0).normalized()
					saber_axis = Vector3(-0.46, -0.86 * mirror, -0.22 * mirror).normalized()
			else:
				world_axis = bone_dir.cross(palm_in)
				if world_axis.length_squared() < 0.0001:
					world_axis = Vector3.UP * mirror
				else:
					world_axis = world_axis.normalized()
				saber_axis = world_axis
			var local_axis := (b_grest.basis.inverse() * world_axis).normalized()
			var local_saber_axis := (b_grest.basis.inverse() * saber_axis).normalized()
			var spread_world := palm_in if fn != "Thumb" else Vector3.UP * mirror
			var local_spread_axis := (b_grest.basis.inverse() * spread_world).normalized()
			_finger_bones.append({
				"idx": b_idx,
				"finger": fn,
				"phalanx": phalanx,
				"rest_q": _skeleton.get_bone_rest(b_idx).basis.get_rotation_quaternion(),
				"local_axis": local_axis,
				"saber_axis": local_saber_axis,
				"local_spread_axis": local_spread_axis,
				"cur_ang": 0.0,
				"target_ang": 0.0,
				"cur_spread": 0.0,
				"target_spread": 0.0,
				"cur_axis_blend": 0.0,
				"target_axis_blend": 0.0,
			})


func _compute_bone_target_pose(entry: Dictionary, is_trooper: bool, mirror: float) -> Dictionary:
	var fn := str(entry["finger"])
	var ph := int(entry["phalanx"])
	var ang := 0.0
	var spread := 0.0
	var eff_force := _force_pose_mode
	var eff_fpv := _fpv_pose_mode
	if eff_force == "grip_rifle":
		eff_force = "none"
		eff_fpv = "pistol_grip"

	if eff_force == "open":
		if fn == "Thumb":
			ang = 0.06 if ph == 1 else (0.05 if ph == 2 else 0.03)
		else:
			ang = 0.04 if ph == 1 else (0.05 if ph == 2 else 0.03)
		if ph == 1:
			spread = _finger_splay_angle(fn, mirror, 1.0)
	elif eff_force == "force_push_charge":
		var splay := 0.06 if fn == "Thumb" else 0.08
		ang = splay * (0.6 if ph == 1 else (0.8 if ph == 2 else 0.5))
		if ph == 1:
			spread = _finger_splay_angle(fn, mirror, 1.15)
	elif eff_force == "force_grip":
		var claw: float = 0.48 if fn == "Thumb" else (0.62 if ph == 1 else (0.82 if ph == 2 else 0.65))
		ang = claw * lerpf(0.75, 1.0, _grip_curl)
		if ph == 1:
			spread = _finger_splay_angle(fn, mirror, 0.45)
	elif eff_force == "force_crush":
		var c_amt: float = clampf(maxf(_crush_amount, _trigger_curl * 0.65), 0.0, 1.0)
		if fn == "Thumb":
			var open_t: float = 0.42 if ph == 1 else (0.46 if ph == 2 else 0.30)
			var fist_t: float = 0.96 if ph == 1 else (0.86 if ph == 2 else 0.66)
			ang = lerpf(open_t, fist_t, c_amt)
		else:
			var open_f: float = 0.56 if ph == 1 else (0.74 if ph == 2 else 0.54)
			var fist_f: float = 1.32 if ph == 1 else (1.52 if ph == 2 else 1.12)
			ang = lerpf(open_f, fist_f, c_amt)
	elif eff_force == "cover_brace":
		if fn == "Thumb":
			ang = 0.12 if ph == 1 else (0.08 if ph == 2 else 0.05)
		else:
			ang = 0.04 if ph == 1 else (0.06 if ph == 2 else 0.04)
		if ph == 1:
			spread = _finger_splay_angle(fn, mirror, 0.70)
	elif eff_force == "physical_ready":
		if fn == "Thumb":
			ang = 0.30 if ph == 1 else (0.26 if ph == 2 else 0.18)
		else:
			ang = 0.42 if ph == 1 else (0.52 if ph == 2 else 0.36)
		if ph == 1:
			spread = _finger_splay_angle(fn, mirror, 0.35)
	elif eff_force == "grenade_hold":
		if fn == "Thumb":
			ang = 0.26 if ph == 1 else (0.34 if ph == 2 else 0.22)
		else:
			ang = 0.62 if ph == 1 else (0.74 if ph == 2 else 0.52)
	elif eff_force == "point":
		if fn == "Thumb":
			ang = 0.52 if ph == 1 else (0.44 if ph == 2 else 0.28)
		elif fn == "Index":
			ang = 0.04 if ph == 1 else (0.05 if ph == 2 else 0.03)
		else:
			ang = 1.06 if ph == 1 else (1.28 if ph == 2 else 0.86)
	elif eff_force == "physical_grab" or eff_force == "fist":
		if fn == "Thumb":
			ang = 0.78 if ph == 1 else (0.64 if ph == 2 else 0.42)
		else:
			ang = 1.04 if ph == 1 else (1.28 if ph == 2 else 0.86)
	elif eff_force == "saber_grip" or eff_force == "saber_two_hand_off":
		var squeeze := lerpf(0.95, 1.04, _grip_curl)
		if fn == "Thumb":
			var t1 := 0.28 if eff_force == "saber_grip" else 0.26
			var t2 := 0.56 if eff_force == "saber_grip" else 0.52
			var t3 := 0.44 if eff_force == "saber_grip" else 0.40
			ang = (t1 if ph == 1 else (t2 if ph == 2 else t3)) * squeeze
		elif fn == "Index":
			ang = (1.06 if ph == 1 else (1.28 if ph == 2 else 0.86)) * squeeze
		elif fn == "Middle":
			ang = (1.10 if ph == 1 else (1.32 if ph == 2 else 0.88)) * squeeze
		elif fn == "Ring":
			ang = (1.14 if ph == 1 else (1.34 if ph == 2 else 0.90)) * squeeze
		else: # Pinky
			ang = (1.18 if ph == 1 else (1.36 if ph == 2 else 0.92)) * squeeze
	elif eff_fpv == "pistol_grip":
		if fn == "Thumb":
			ang = (0.82 if ph == 1 else (0.56 if ph == 2 else 0.14)) * lerpf(0.90, 1.0, _grip_curl)
		elif fn == "Index":
			var trig_t := clampf(_trigger_curl, 0.0, 1.0)
			var a1 := lerpf(-0.04, 0.14, trig_t)
			var a2 := lerpf(0.14, 1.10, trig_t)
			var a3 := lerpf(0.16, 0.90, trig_t)
			ang = a1 if ph == 1 else (a2 if ph == 2 else a3)
		elif fn == "Middle":
			ang = (0.94 if ph == 1 else (1.24 if ph == 2 else 0.72)) * lerpf(0.88, 1.0, _grip_curl)
		elif fn == "Ring":
			ang = (0.98 if ph == 1 else (1.26 if ph == 2 else 0.74)) * lerpf(0.88, 1.0, _grip_curl)
		else: # Pinky
			ang = (1.02 if ph == 1 else (1.28 if ph == 2 else 0.76)) * lerpf(0.88, 1.0, _grip_curl)
	elif eff_fpv == "forend_cradle":
		if fn == "Thumb":
			ang = 0.22 if ph == 1 else (0.18 if ph == 2 else 0.14)
		elif fn == "Index":
			ang = (0.64 if ph == 1 else (0.76 if ph == 2 else 0.50)) * lerpf(0.80, 1.0, _grip_curl)
		elif fn == "Middle":
			ang = (0.70 if ph == 1 else (0.82 if ph == 2 else 0.54)) * lerpf(0.80, 1.0, _grip_curl)
		elif fn == "Ring":
			ang = (0.74 if ph == 1 else (0.86 if ph == 2 else 0.58)) * lerpf(0.80, 1.0, _grip_curl)
		else: # Pinky
			ang = (0.78 if ph == 1 else (0.88 if ph == 2 else 0.60)) * lerpf(0.80, 1.0, _grip_curl)
	elif eff_fpv == "vent_open":
		var vc := lerpf(0.22, 0.60, _grip_curl)
		if fn == "Thumb":
			ang = (0.20 if ph == 1 else (0.22 if ph == 2 else 0.16)) * vc
		else:
			ang = (0.55 if ph == 1 else (0.68 if ph == 2 else 0.48)) * vc
	elif fn == "Thumb":
		var tc := clampf(lerpf(0.55 if _weapon_grip_mode else 0.14, 1.0, _grip_curl), 0.10, 1.0)
		var t_base := 0.34 if ph == 1 else (0.38 if ph == 2 else 0.24)
		ang = t_base * tc
	elif fn == "Index":
		var idx_floor := (0.36 if is_trooper else 0.82) if _weapon_grip_mode else 0.14
		var ic := clampf(lerpf(idx_floor, 0.92, _trigger_curl), 0.10, 0.95)
		var i_base := 0.82 if ph == 1 else (1.02 if ph == 2 else 0.72)
		ang = i_base * ic
	else:
		var g_floor := 0.80 if _weapon_grip_mode else 0.14
		var gc := clampf(lerpf(g_floor, 0.96, _grip_curl), 0.10, 0.98)
		var g_base := 0.88 if ph == 1 else (1.06 if ph == 2 else 0.76)
		ang = g_base * gc

	var use_saber_ax := (eff_force == "saber_grip" or eff_force == "saber_two_hand_off") and fn == "Thumb"
	return {
		"ang": ang,
		"spread": spread,
		"axis_blend": 1.0 if use_saber_ax else 0.0,
	}


static func _finger_splay_angle(fn: String, mirror: float, scale_k: float) -> float:
	match fn:
		"Index":
			return -0.075 * mirror * scale_k
		"Ring":
			return 0.065 * mirror * scale_k
		"Pinky":
			return 0.13 * mirror * scale_k
		_:
			return 0.0


func _update_finger_targets(snap: bool) -> void:
	if not is_instance_valid(_skeleton) or _finger_bones.is_empty():
		return
	var is_trooper := team_style == "trooper"
	var mirror := -1.0 if hand_side == "left" else 1.0
	for entry in _finger_bones:
		var tgt := _compute_bone_target_pose(entry, is_trooper, mirror)
		entry["target_ang"] = float(tgt["ang"])
		entry["target_spread"] = float(tgt["spread"])
		entry["target_axis_blend"] = float(tgt["axis_blend"])
		if snap or not _finger_pose_initialized:
			entry["cur_ang"] = entry["target_ang"]
			entry["cur_spread"] = entry["target_spread"]
			entry["cur_axis_blend"] = entry["target_axis_blend"]
	_finger_pose_initialized = true
	if snap:
		_finger_dirty = (_force_pose_mode == "force_crush" and _crush_amount > 0.02)
		_write_finger_poses_to_skeleton()
	else:
		_finger_dirty = true


## Advances smooth exponential finger curl/spread/thumb blending (1.0 - exp(-FINGER_POSE_LERP_RATE * delta)).
func step_finger_smoothing(delta: float) -> void:
	if not is_instance_valid(_skeleton) or _finger_bones.is_empty():
		return
	var dt := clampf(delta, 0.0, 0.1)
	if dt <= 0.00001:
		return
	var alpha := 1.0 - exp(-FINGER_POSE_LERP_RATE * dt)
	var still_moving := (_force_pose_mode == "force_crush" and _crush_amount > 0.02)
	for entry in _finger_bones:
		var cur_a := float(entry["cur_ang"])
		var tgt_a := float(entry["target_ang"])
		var next_a := lerpf(cur_a, tgt_a, alpha)
		if absf(tgt_a - next_a) < 0.0004:
			next_a = tgt_a
		else:
			still_moving = true
		entry["cur_ang"] = next_a

		var cur_s := float(entry["cur_spread"])
		var tgt_s := float(entry["target_spread"])
		var next_s := lerpf(cur_s, tgt_s, alpha)
		if absf(tgt_s - next_s) < 0.0004:
			next_s = tgt_s
		else:
			still_moving = true
		entry["cur_spread"] = next_s

		var cur_b := float(entry["cur_axis_blend"])
		var tgt_b := float(entry["target_axis_blend"])
		var next_b := lerpf(cur_b, tgt_b, alpha)
		if absf(tgt_b - next_b) < 0.001:
			next_b = tgt_b
		else:
			still_moving = true
		entry["cur_axis_blend"] = next_b

	_finger_dirty = still_moving
	_write_finger_poses_to_skeleton()


func _write_finger_poses_to_skeleton() -> void:
	if not is_instance_valid(_skeleton) or _finger_bones.is_empty():
		return
	var is_crush := _force_pose_mode == "force_crush"
	var c_amt := clampf(maxf(_crush_amount, _trigger_curl * 0.65), 0.0, 1.0) if is_crush else 0.0
	for entry in _finger_bones:
		var fn := str(entry["finger"])
		var ph := int(entry["phalanx"])
		var ang := float(entry["cur_ang"])
		if is_crush and c_amt > 0.02:
			var f_phase: float = 0.0
			match fn:
				"Thumb": f_phase = 0.4
				"Index": f_phase = 1.1
				"Middle": f_phase = 2.0
				"Ring": f_phase = 2.9
				_: f_phase = 3.7
			var tremble := sin(_crush_tremble_t * (38.0 + f_phase * 3.5) + f_phase + float(ph) * 0.8) * 0.052 * c_amt
			ang += tremble * (0.75 if fn == "Thumb" else 1.0)
		var rest_q: Quaternion = entry["rest_q"]
		var axis_blend := clampf(float(entry["cur_axis_blend"]), 0.0, 1.0)
		var base_ax: Vector3 = entry["local_axis"]
		var saber_ax: Vector3 = entry["saber_axis"]
		var blended_ax := base_ax.lerp(saber_ax, axis_blend)
		var local_axis := blended_ax.normalized() if blended_ax.length_squared() > 0.0001 else base_ax
		var q_rot := Quaternion(local_axis, ang)
		var spread := float(entry["cur_spread"])
		if absf(spread) > 0.0004:
			var spread_ax: Vector3 = entry["local_spread_axis"]
			q_rot = (Quaternion(spread_ax, spread) * q_rot).normalized()
		_skeleton.set_bone_pose_rotation(int(entry["idx"]), (rest_q * q_rot).normalized())


func _apply_finger_curls() -> void:
	_update_finger_targets(_should_snap_hidden_setup())


# ------------------------------------------------------------------------------
# Pure-Graphic Holographic Inner-Wrist Micro-HUD (512x224, ZERO text labels!)
# ------------------------------------------------------------------------------

class _WristHudCanvas extends Control:
	var hp_ratio: float = 1.0
	var force_ratio: float = 1.0
	var posture_ratio: float = 1.0
	var guard_broken: bool = false
	var armor_ratio: float = 0.0
	var armor_plates: int = 0
	var radar_sectors: Vector3 = Vector3.ZERO
	var is_jedi: bool = true
	var cover_anchored: bool = false
	var flashlight_on: bool = false
	var grenade_ready: bool = true
	var scan_ready: bool = true
	var grenade_ratio: float = 1.0
	var scan_ratio: float = 1.0
	var push_charge: float = 0.0
	var match_jedi_alive: int = -1
	var match_trooper_progress: float = -1.0
	var dojo_stage: int = 0
	var dojo_remaining: int = 0

	func _draw_radar_wedge(origin: Vector2, r_in: float, r_out: float, a0_deg: float, a1_deg: float, intensity: float) -> void:
		var segs := 10
		var a0 := deg_to_rad(a0_deg)
		var a1 := deg_to_rad(a1_deg)
		var pts := PackedVector2Array()
		pts.resize((segs + 1) * 2)
		var outer := PackedVector2Array()
		outer.resize(segs + 1)
		for i in segs + 1:
			var ang := lerpf(a0, a1, float(i) / float(segs))
			var dir := Vector2(cos(ang), sin(ang))
			outer[i] = origin + dir * r_out
			pts[i] = outer[i]
		for i in segs + 1:
			var ang := lerpf(a0, a1, float(segs - i) / float(segs))
			pts[segs + 1 + i] = origin + Vector2(cos(ang), sin(ang)) * r_in
		draw_colored_polygon(pts, Color(0.08, 0.12, 0.20, 0.65))
		if intensity > 0.02:
			var v := clampf(intensity, 0.0, 1.0)
			draw_colored_polygon(pts, Color(0.98, 0.16, 0.18, lerpf(0.28, 0.88, v)))
			draw_polyline(outer, Color(1.0, 0.42, 0.34, lerpf(0.45, 1.0, v)), 3.0, true)
		else:
			draw_polyline(outer, Color(0.32, 0.72, 0.96, 0.35), 1.8, true)

	func _draw() -> void:
		var w := size.x
		var h := size.y
		# Recessed holographic obsidian gauntlet plate with chamfered Jedi Gold / 501st Cyan rim
		var bg_sb := StyleBoxFlat.new()
		bg_sb.bg_color = Color(0.014, 0.024, 0.046, 0.92)
		bg_sb.border_color = Color(0.92, 0.76, 0.38, 0.84) if is_jedi else Color(0.24, 0.76, 1.0, 0.84)
		bg_sb.set_border_width_all(3)
		bg_sb.set_corner_radius_all(14)
		draw_style_box(bg_sb, Rect2(4, 4, w - 8, h - 8))

		# Subtle Star Wars holographic scanlines
		for sy in range(18, int(h) - 16, 12):
			draw_line(Vector2(14, sy), Vector2(w - 14, sy), Color(0.24, 0.74, 1.0, 0.06), 1.0)

		var pad_x := 26.0
		var bar_w := w - pad_x * 2.0
		var track_sb := StyleBoxFlat.new()
		track_sb.bg_color = Color(0.08, 0.12, 0.18, 0.92)
		track_sb.set_corner_radius_all(7)

		# Row 1: Pure-graphic Health bar (Green -> Amber -> Crimson, ZERO text!)
		var hp_rect := Rect2(pad_x, 22.0, bar_w, 40.0)
		draw_style_box(track_sb, hp_rect)
		var hp_col := Color(0.20, 0.92, 0.44, 0.96)
		if hp_ratio <= 0.25:
			hp_col = Color(0.98, 0.22, 0.18, 0.98)
		elif hp_ratio <= 0.55:
			hp_col = Color(0.98, 0.74, 0.16, 0.96)
		var hp_fill_w := maxf(0.0, (bar_w - 6.0) * clampf(hp_ratio, 0.0, 1.0))
		if hp_fill_w > 2.0:
			var fill_sb := StyleBoxFlat.new()
			fill_sb.bg_color = hp_col
			fill_sb.set_corner_radius_all(5)
			draw_style_box(fill_sb, Rect2(hp_rect.position.x + 3.0, hp_rect.position.y + 3.0, hp_fill_w, hp_rect.size.y - 6.0))
			draw_line(
				Vector2(hp_rect.position.x + 8.0, hp_rect.position.y + 6.5),
				Vector2(hp_rect.position.x + 3.0 + hp_fill_w - 5.0, hp_rect.position.y + 6.5),
				Color(1.0, 1.0, 1.0, 0.34), 2.2
			)
		for q: float in [0.25, 0.50, 0.75]:
			var tx: float = hp_rect.position.x + bar_w * q
			draw_line(Vector2(tx, hp_rect.position.y + 4.0), Vector2(tx, hp_rect.position.y + hp_rect.size.y - 4.0), Color(0.02, 0.04, 0.07, 0.55), 2.0)

		if is_jedi:
			# Row 2A: Guard Posture Bar (Luminous Gold -> Amber -> Crimson on Guard Break!)
			var p_rect := Rect2(pad_x, 76.0, bar_w, 26.0)
			draw_style_box(track_sb, p_rect)
			var p_col := Color(1.0, 0.22, 0.16, 0.98) if guard_broken else (Color(0.98, 0.82, 0.28, 0.96) if posture_ratio > 0.30 else Color(1.0, 0.48, 0.16, 0.96))
			var p_fill_w := maxf(0.0, (bar_w - 6.0) * clampf(posture_ratio, 0.0, 1.0))
			if p_fill_w > 2.0:
				var p_sb := StyleBoxFlat.new()
				p_sb.bg_color = p_col
				p_sb.set_corner_radius_all(4)
				draw_style_box(p_sb, Rect2(p_rect.position.x + 3.0, p_rect.position.y + 3.0, p_fill_w, p_rect.size.y - 6.0))

			# Row 3A: Force Energy Bar (Radiant Force Cyan-Blue) + Push Charge sliver
			var f_rect := Rect2(pad_x, 118.0, bar_w, 38.0)
			draw_style_box(track_sb, f_rect)
			var f_col := Color(0.18, 0.78, 1.0, 0.96) if force_ratio > 0.2 else Color(0.96, 0.42, 0.18, 0.96)
			var f_fill_w := maxf(0.0, (bar_w - 6.0) * clampf(force_ratio, 0.0, 1.0))
			if f_fill_w > 2.0:
				var f_sb := StyleBoxFlat.new()
				f_sb.bg_color = f_col
				f_sb.set_corner_radius_all(5)
				draw_style_box(f_sb, Rect2(f_rect.position.x + 3.0, f_rect.position.y + 3.0, f_fill_w, f_rect.size.y - 6.0))
				draw_line(
					Vector2(f_rect.position.x + 8.0, f_rect.position.y + 6.5),
					Vector2(f_rect.position.x + 3.0 + f_fill_w - 5.0, f_rect.position.y + 6.5),
					Color(0.85, 0.97, 1.0, 0.38), 2.2
				)
			if push_charge > 0.01:
				var pc_w: float = maxf(2.0, bar_w * clampf(push_charge, 0.0, 1.0))
				draw_rect(Rect2(pad_x, 166.0, pc_w, 9.0), Color(0.58, 0.95, 1.0, 0.95))
		else:
			# Row 2B: 3-Plate Phase II Plastoid Armor Strip
			var plate_cnt := maxi(3, armor_plates)
			var gap := 8.0
			var pw := (bar_w - gap * float(plate_cnt - 1)) / float(plate_cnt)
			var filled_total := clampf(armor_ratio, 0.0, 1.0) * float(plate_cnt)
			for pi in plate_cnt:
				var px_a := pad_x + float(pi) * (pw + gap)
				var prect := Rect2(px_a, 74.0, pw, 22.0)
				draw_style_box(track_sb, prect)
				var p_frac := clampf(filled_total - float(pi), 0.0, 1.0)
				if p_frac > 0.02:
					var asb := StyleBoxFlat.new()
					asb.bg_color = Color(0.56, 0.88, 1.0, 0.96)
					asb.set_corner_radius_all(4)
					draw_style_box(asb, Rect2(prect.position.x + 2.0, prect.position.y + 2.0, maxf(2.0, (pw - 4.0) * p_frac), prect.size.y - 4.0))

			# Row 3B: Tactical Icons (Left) + 3-Quadrant Jedi Proximity Radar (Right)
			var cy := 152.0
			var dim := Color(0.18, 0.24, 0.32, 0.75)
			var xs: Array[float] = [pad_x + 34.0, pad_x + 110.0, pad_x + 188.0, pad_x + 266.0]

			# Icon 1: Cover Anchor Shield
			var c_col := Color(0.24, 0.90, 1.0, 1.0) if cover_anchored else dim
			var p1 := Vector2(xs[0], cy)
			draw_polyline(PackedVector2Array([p1 + Vector2(-18, -12), p1 + Vector2(0, -20), p1 + Vector2(18, -12), p1 + Vector2(14, 9), p1 + Vector2(0, 20), p1 + Vector2(-14, 9), p1 + Vector2(-18, -12)]), c_col, 4.0, true)
			if cover_anchored:
				draw_circle(p1, 5.5, c_col)

			# Icon 2: Tactical Flashlight Beam
			var l_col := Color(1.0, 0.92, 0.54, 1.0) if flashlight_on else dim
			var p2 := Vector2(xs[1], cy)
			draw_circle(p2 + Vector2(-8, 0), 7.5, l_col)
			draw_line(p2 + Vector2(2, -5), p2 + Vector2(20, -15), l_col, 3.6, true)
			draw_line(p2 + Vector2(4, 0), p2 + Vector2(24, 0), l_col, 3.6, true)
			draw_line(p2 + Vector2(2, 5), p2 + Vector2(20, 15), l_col, 3.6, true)

			# Icon 3: Thermal Detonator Orb + radial cooldown ring
			var g_col := Color(1.0, 0.34, 0.18, 1.0) if grenade_ready else Color(0.95, 0.42, 0.18, 0.38)
			var p3 := Vector2(xs[2], cy)
			draw_arc(p3, 17.5, -PI * 0.5, -PI * 0.5 + TAU * clampf(grenade_ratio, 0.0, 1.0), 20, g_col, 4.0, true)
			draw_line(p3 + Vector2(-14, 0), p3 + Vector2(14, 0), g_col, 2.6, true)
			draw_circle(p3 + Vector2(0, -6.5), 4.5, Color(1.0, 0.18, 0.10, 1.0) if grenade_ready else dim)

			# Icon 4: Recon Scan Pulse + radial cooldown ring
			var s_col := Color(0.26, 0.90, 1.0, 1.0) if scan_ready else Color(0.26, 0.78, 1.0, 0.36)
			var p4 := Vector2(xs[3], cy)
			draw_circle(p4, 4.5, s_col)
			draw_arc(p4, 11.0, -PI * 0.72, PI * 0.72, 14, s_col, 3.2, true)
			draw_arc(p4, 18.0, -PI * 0.5, -PI * 0.5 + TAU * clampf(scan_ratio, 0.0, 1.0), 18, s_col, 3.0, true)

			# 3-Quadrant Jedi Proximity Radar right on the Trooper's left gauntlet!
			var rad_origin := Vector2(w - pad_x - 66.0, 192.0)
			_draw_radar_wedge(rad_origin, 26.0, 62.0, -152.0, -114.0, radar_sectors.x)
			_draw_radar_wedge(rad_origin, 26.0, 62.0, -109.0, -71.0, radar_sectors.y)
			_draw_radar_wedge(rad_origin, 26.0, 62.0, -66.0, -28.0, radar_sectors.z)

		# Bottom Context Strip: Dojo Trial/Remaining Pips OR Battle Jedi/501st Progress (ZERO text!)
		var pip_y: float = h - 24.0
		if dojo_stage > 0:
			var shown_stage := mini(dojo_stage, 12)
			for si in 12:
				var spx := pad_x + 10.0 + float(si) * 18.0
				var scol := Color(1.0, 0.84, 0.28, 0.96) if si < shown_stage else Color(0.18, 0.24, 0.32, 0.55)
				draw_circle(Vector2(spx, pip_y), 5.0, scol)
			var rem_n := mini(dojo_remaining, 8)
			for ri in rem_n:
				var rpx := w - pad_x - 10.0 - float(ri) * 20.0
				var dpts := PackedVector2Array([
					Vector2(rpx, pip_y - 7.0),
					Vector2(rpx + 7.0, pip_y),
					Vector2(rpx, pip_y + 7.0),
					Vector2(rpx - 7.0, pip_y),
				])
				draw_colored_polygon(dpts, Color(1.0, 0.26, 0.18, 0.95))
		elif match_jedi_alive >= 0:
			for ji in 4:
				var px: float = pad_x + 12.0 + float(ji) * 24.0
				var alive_col: Color = Color(0.98, 0.80, 0.24, 0.96) if ji < match_jedi_alive else Color(0.18, 0.22, 0.28, 0.65)
				draw_circle(Vector2(px, pip_y), 6.0, alive_col)
			if match_trooper_progress >= 0.0:
				var prog_x: float = pad_x + 124.0
				var prog_w: float = maxf(20.0, bar_w - 124.0)
				draw_rect(Rect2(prog_x, pip_y - 4.0, prog_w, 8.0), Color(0.10, 0.14, 0.20, 0.85))
				var fill_p: float = prog_w * clampf(match_trooper_progress, 0.0, 1.0)
				if fill_p > 1.5:
					draw_rect(Rect2(prog_x, pip_y - 4.0, fill_p, 8.0), Color(0.24, 0.56, 0.98, 0.95))


func _build_wrist_hud() -> void:
	if _housing_mat == null:
		_housing_mat = StandardMaterial3D.new()
		_housing_mat.albedo_color = Color(0.08, 0.095, 0.12, 1.0)
		_housing_mat.roughness = 0.26
		_housing_mat.metallic = 0.86

	_wrist_hud_root = Node3D.new()
	_wrist_hud_root.name = "WristHUD"
	_wrist_hud_root.add_to_group("fpv_visible")
	# Ergonomic inner-top forearm bevel mounted flush on the off-hand gauntlet (angled toward HMD eyes!)
	var side_sign: float = 1.0 if hand_side == "left" else -1.0
	var hud_x: float = (0.044 if team_style == "trooper" else 0.036) * side_sign
	var hud_y: float = 0.028 if team_style == "trooper" else 0.024
	_wrist_hud_root.position = Vector3(hud_x, hud_y, 0.112)
	_wrist_hud_root.rotation = Vector3(deg_to_rad(-28.0), deg_to_rad(52.0) * side_sign, deg_to_rad(14.0) * side_sign)
	_visual_root.add_child(_wrist_hud_root)

	var housing := MeshInstance3D.new()
	housing.name = "Housing"
	housing.mesh = _make_rounded_housing_mesh(Vector3(0.078, 0.040, 0.0068), 0.0024)
	housing.position = Vector3(0.0, 0.0, -0.0036)
	housing.material_override = _housing_mat
	housing.add_to_group("fpv_visible")
	_wrist_hud_root.add_child(housing)

	_wrist_viewport = SubViewport.new()
	_wrist_viewport.name = "WristHUDViewport"
	_wrist_viewport.size = Vector2i(512, 256)
	_wrist_viewport.transparent_bg = true
	_wrist_viewport.render_target_update_mode = SubViewport.UPDATE_ONCE
	_wrist_hud_root.add_child(_wrist_viewport)

	_wrist_canvas = _WristHudCanvas.new()
	_wrist_canvas.name = "PureGraphicWristCanvas"
	_wrist_canvas.set_anchors_preset(Control.PRESET_FULL_RECT)
	_wrist_viewport.add_child(_wrist_canvas)

	var screen := MeshInstance3D.new()
	screen.name = "WristHUDScreen"
	var quad := QuadMesh.new()
	quad.size = Vector2(0.072, 0.036)
	screen.mesh = quad
	screen.position = Vector3(0.0, 0.0, 0.0006)
	screen.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	screen.add_to_group("fpv_visible")
	var sm := StandardMaterial3D.new()
	sm.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	sm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	sm.albedo_texture = _wrist_viewport.get_texture()
	sm.albedo_color = Color(1.0, 1.0, 1.0, _wrist_hud_alpha)
	screen.material_override = sm
	screen.visible = _wrist_hud_alpha > 0.015
	_wrist_screen_mesh = screen
	_wrist_screen_mat = sm
	_wrist_hud_root.add_child(screen)

	_last_hud_key = ""
	update_wrist_hud(1.0, 1.0, team_style == "jedi", false, false, true, true)


static func _make_rounded_housing_mesh(size: Vector3, bevel: float) -> Mesh:
	var bm := BoxMesh.new()
	bm.size = size
	bm.subdivide_width = 4
	bm.subdivide_height = 4
	bm.subdivide_depth = 2
	var st := SurfaceTool.new()
	st.create_from(bm, 0)
	var arr := st.commit()
	var mdt := MeshDataTool.new()
	if mdt.create_from_surface(arr, 0) != OK:
		return bm
	var half := size * 0.5
	var r := clampf(bevel, 0.0008, minf(half.x, minf(half.y, half.z)) * 0.90)
	var inner := half - Vector3(r, r, r)
	for vi in mdt.get_vertex_count():
		var v := mdt.get_vertex(vi)
		var clamped := Vector3(
			clampf(v.x, -inner.x, inner.x),
			clampf(v.y, -inner.y, inner.y),
			clampf(v.z, -inner.z, inner.z)
		)
		var d := v - clamped
		if d.length_squared() > 0.00000001:
			mdt.set_vertex(vi, clamped + d.normalized() * r)
			mdt.set_vertex_normal(vi, d.normalized())
	var out := ArrayMesh.new()
	mdt.commit_to_surface(out)
	return out
