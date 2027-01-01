class_name RobeClothModifier
extends SkeletonModifier3D
## Triple-A hybrid two-layer zero-clip real-time Jedi cloth physics engine (v3.1.0):
## - Layer 1 (SkeletonModifier3D): 4-node multi-segment world-space Verlet chains
##   (anchor -> upper_pos -> mid_pos -> hem_pos) with 4-5 substeps on the four canonical
##   cloth panels (RobeFrontL, RobeFrontR, RobeBackL, RobeBackR), lateral back-cape sheet
##   cohesion, side-seam coupling, live saber-hand + Spine2 angular wake vortex, vertical
##   gait/landing bloom, dynamic knee-kick lateral parting, rear-heel push-back, anatomical
##   per-body pelvis/thigh/knee/shin capsules with lateral edge sampling, final post-clamp
##   & post-cohesion hard clearance enforcement, floor clearance, and bell-sleeve pendulums.
## - Layer 2 (Spatial shaders): per-instance ShaderMaterials streaming live cubic S-curve
##   Verlet bends (u_mid_bend_* + u_bend_*), sleeve drape lag, updraft ballooning, spin
##   flare, position-only 3-octave wool ripples with analytic wave-slope NORMAL perturbation
##   (zero split-normal seam cracks!), subtle wool rim BACKLIGHT, AND 8 live skeleton-local
##   anatomical colliders (pelvis, chest, L/R thighs, L/R shins, L/R knee spheres) with
##   strict per-layer radial clearance (trousers < tunic < tabards < outer robe).
##
## Always keep this modifier as the last child of Skeleton3D so robes drape over
## both live AnimationPlayer combat poses and active PhysicalBoneSimulator3D ragdolls.

const GROUP_NAME := "robe_cloth_modifiers"
const CLOTH_SHADER_V2_PATH := "res://assets/shaders/jedi_robe_cloth.gdshader"
const CLOTH_SHADER_PATH := "res://shaders/jedi_robe_cloth.gdshader"
const CLOTH_SHADER_BACKCULLED_PATH := "res://shaders/jedi_robe_cloth_backculled.gdshader"
const BASE_MAT_META_PREFIX := "o66_cloth_base_mat_"
const ROBE_BONES := ["RobeFrontL", "RobeFrontR", "RobeBackL", "RobeBackR"]

const OPEN_ROBE_SURFACE_KEYWORDS := [
	"outer rove", "outer_rove", "outer_robe", "outer robe",
	"jedi_outer_robe_wool", "jedi_sentinel_coat_wool",
	"sith_outer_robe", "mace_outer_robe",
]
const CLOTH_SURFACE_KEYWORDS := [
	"outer rove", "outer_rove", "outer_robe", "outer robe",
	"outer tunic", "outer_tunic", "tabard",
	"jedi_outer_robe_wool", "jedi_outer_tunic", "jedi_tabard",
	"jedi_sentinel_coat_wool", "jedi_sentinel_tunic_wool",
	"sith_outer_robe", "sith_tabard", "mace_outer_robe",
]
## Stitched embroidery surfaces that share exact cloth hem vertex masks (only bound when COLOR_0 exists).
const STITCHED_TRIM_KEYWORDS := [
	"jedi_sentinel_antique_gold",
]
const EXCLUDED_KEYWORDS := [
	"skin", "face", "head", "eye", "hair", "hand", "teeth", "tongue", "lash", "brow", "beard",
	"metal", "leather", "boot", "belt", "buckle", "lekku", "montral", "horn", "mask", "glove",
	"trouser", "armored", "collar", "liner", "gunmetal", "gold", "pouch", "sole", "gear",
]

const PRESETS := {
	"male": {
		"panel_len": 0.74,
		"stiffness": 6.2,
		"hem_stiffness": 2.5,
		"damping": 3.25,
		"drag": 1.18,
		"spin_flare": 0.56,
		"max_angle_deg": 68.0,
		"max_bend_m": 0.25,
		"open_front": true,
		"shader_enabled": true,
		"waist_y": 0.90,
		"hem_y": 0.14,
		"thigh_r": 0.118,
		"shin_r": 0.098,
		"pelvis_r": 0.150,
		"chest_r": 0.168,
	},
	"female": {
		"panel_len": 0.74,
		"stiffness": 6.2,
		"hem_stiffness": 2.5,
		"damping": 3.25,
		"drag": 1.18,
		"spin_flare": 0.56,
		"max_angle_deg": 68.0,
		"max_bend_m": 0.25,
		"open_front": true,
		"shader_enabled": true,
		"waist_y": 0.90,
		"hem_y": 0.14,
		"thigh_r": 0.116,
		"shin_r": 0.096,
		"pelvis_r": 0.148,
		"chest_r": 0.164,
	},
	"sentinel": {
		"panel_len": 0.68,
		"stiffness": 7.2,
		"hem_stiffness": 3.0,
		"damping": 3.45,
		"drag": 1.10,
		"spin_flare": 0.52,
		"max_angle_deg": 66.0,
		"max_bend_m": 0.22,
		"open_front": true,
		"shader_enabled": true,
		"waist_y": 0.91,
		"hem_y": 0.30,
		"thigh_r": 0.138,
		"shin_r": 0.118,
		"pelvis_r": 0.160,
		"chest_r": 0.174,
	},
	"armored": {
		"panel_len": 0.38,
		"stiffness": 20.0,
		"hem_stiffness": 11.0,
		"damping": 5.4,
		"drag": 0.48,
		"spin_flare": 0.28,
		"max_angle_deg": 38.0,
		"max_bend_m": 0.0,
		"open_front": false,
		"shader_enabled": false,
		"waist_y": 0.95,
		"hem_y": 0.64,
		"thigh_r": 0.138,
		"shin_r": 0.112,
		"pelvis_r": 0.158,
		"chest_r": 0.172,
	},
	"tunic_only": {
		"panel_len": 0.42,
		"stiffness": 11.5,
		"hem_stiffness": 5.0,
		"damping": 4.2,
		"drag": 0.80,
		"spin_flare": 0.40,
		"max_angle_deg": 48.0,
		"max_bend_m": 0.14,
		"open_front": false,
		"shader_enabled": true,
		"waist_y": 0.95,
		"hem_y": 0.72,
		"thigh_r": 0.118,
		"shin_r": 0.098,
		"pelvis_r": 0.150,
		"chest_r": 0.168,
	},
}

const GRAVITY := Vector3(0.0, -11.8, 0.0)
const THIGH_RADIUS := 0.136
const SHIN_RADIUS := 0.112
const PELVIS_RADIUS := 0.160
const CHEST_RADIUS := 0.168
const FLOOR_CLEARANCE := 0.085
const AIRBORNE_FLOOR_RAY_DEPTH := 12.0
const WALL_PLANE_CLEARANCE := 0.08
const TELEPORT_SNAP_DIST := 1.8
const WORLD_FLOOR_MASK := 1
const SLEEVE_PENDULUM_LEN := 0.21
const SLEEVE_MAX_LAG_M := 0.064
const PANEL_EDGE_HALF_WIDTH_UPPER := 0.092
const PANEL_EDGE_HALF_WIDTH_MID := 0.112
const PANEL_EDGE_HALF_WIDTH_HEM := 0.148
const KNEE_CAPSULE_RADIUS_MULT := 1.08
const ROBE_WHOOSH_MIN_SPEED_MPS := 3.4
const CHAIN_NODE_COUNT := 4

var owner_body: Node3D = null
var body_id: String = "male"
var wear_robe: bool = true

var _preset: Dictionary = PRESETS["male"]
var _skeleton: Skeleton3D = null
var _hips_idx: int = -1
var _spine_idx: int = -1
var _spine2_idx: int = -1
var _leg_indices := {
	"l_up": -1, "l_leg": -1, "l_foot": -1,
	"r_up": -1, "r_leg": -1, "r_foot": -1,
}
var _arm_indices := {
	"l_fore": -1, "l_hand": -1,
	"r_fore": -1, "r_hand": -1,
}
var _panels: Array[Dictionary] = []
var _back_l_i: int = -1
var _back_r_i: int = -1
var _front_l_i: int = -1
var _front_r_i: int = -1
var _back_rest_sep_upper: float = 0.23
var _back_rest_sep_mid: float = 0.26
var _back_rest_sep_hem: float = 0.30
var _side_rest_sep_mid: float = 0.26
var _side_rest_sep_hem: float = 0.32

var _sleeve_l := {"pos": Vector3.ZERO, "prev_pos": Vector3.ZERO, "last_anchor": Vector3.ZERO, "lag_local": Vector3.ZERO}
var _sleeve_r := {"pos": Vector3.ZERO, "prev_pos": Vector3.ZERO, "last_anchor": Vector3.ZERO, "lag_local": Vector3.ZERO}

var _cloth_materials: Array[ShaderMaterial] = []
var _cloth_mesh_count: int = 0
var _shader: Shader = null
var _shader_backculled: Shader = null

var _initialized: bool = false
var _last_hips_world: Vector3 = Vector3.ZERO
var _last_hips_fwd: Vector3 = Vector3.FORWARD
var _last_hips_quat: Quaternion = Quaternion.IDENTITY
var _hips_vel_smooth: Vector3 = Vector3.ZERO
var _prev_hips_vel_smooth: Vector3 = Vector3.ZERO
var _hips_accel_smooth: Vector3 = Vector3.ZERO
var _hips_ang_smooth: float = 0.0
var _updraft_smooth: float = 0.0
var _gust_vel: Vector3 = Vector3.ZERO
var _time: float = 0.0
var _cloth_phase: float = 0.0
var _hem_wetness: float = 0.0
var _soot_amount: float = 0.0
var _peak_panel_speed_mps: float = 0.0
var _last_body_capsule_count: int = 0
var _whoosh_trigger_count: int = 0
var _max_deflection_deg: float = 0.0
var _max_bend_mag: float = 0.0
var _max_mid_bend_mag: float = 0.0
var _sleeve_lag_mag: float = 0.0
var _min_capsule_clearance: float = 0.05
var _last_r_hand_world: Vector3 = Vector3.ZERO
var _last_l_hand_world: Vector3 = Vector3.ZERO
var _last_spine2_fwd: Vector3 = Vector3.FORWARD
var _saber_wake_smooth: Vector3 = Vector3.ZERO
var _saber_swirl_smooth: float = 0.0
var _landing_bloom_smooth: float = 0.0
var _floor_ray_cd: float = 0.0
var _cached_floor_y: float = 0.0
var _was_airborne_floor: bool = false
var _floor_ray_q: PhysicsRayQueryParameters3D = null
var _rng_seed: float = 0.0

# v2.0.0 AAA — Wall-Plane Cloth Collision for Jedi Wall-Runs (Temple pillars & Venator corridors)
var _wall_plane_active: bool = false
var _wall_plane_pos: Vector3 = Vector3.ZERO
var _wall_plane_normal: Vector3 = Vector3.UP
var _eff_wall_active: bool = false
var _eff_wall_pos: Vector3 = Vector3.ZERO
var _eff_wall_normal: Vector3 = Vector3.UP
var _min_wall_plane_dist: float = 99.0


func _enter_tree() -> void:
	if not is_in_group(GROUP_NAME):
		add_to_group(GROUP_NAME)
	_rng_seed = fmod(absf(float(get_instance_id()) * 0.6180339), 100.0)


func _exit_tree() -> void:
	if is_in_group(GROUP_NAME):
		remove_from_group(GROUP_NAME)


func _resolve_preset_key(p_body_id: String, p_wear_robe: bool) -> String:
	if not p_wear_robe and (p_body_id == "male" or p_body_id == "female"):
		return "tunic_only"
	return p_body_id if PRESETS.has(p_body_id) else "male"


## Configures the modifier for a given skeleton, body hierarchy, and Jedi body preset.
func setup(skel: Skeleton3D, body_root: Node3D, p_body_id: String, p_owner: Node3D = null, p_wear_robe: bool = true) -> void:
	_skeleton = skel
	if p_owner != null:
		owner_body = p_owner
	body_id = p_body_id if PRESETS.has(p_body_id) else "male"
	wear_robe = p_wear_robe
	_preset = PRESETS[_resolve_preset_key(body_id, wear_robe)]
	active = true
	influence = 1.0
	_initialized = false
	_max_deflection_deg = 0.0
	_max_bend_mag = 0.0
	_max_mid_bend_mag = 0.0
	_sleeve_lag_mag = 0.0
	_min_capsule_clearance = 0.05
	_saber_wake_smooth = Vector3.ZERO
	_saber_swirl_smooth = 0.0
	_landing_bloom_smooth = 0.0
	_panels.clear()
	_back_l_i = -1
	_back_r_i = -1
	_front_l_i = -1
	_front_r_i = -1

	if _skeleton == null:
		return

	# Always run last so robes drape over both AnimationPlayer poses and active ragdolls.
	if get_parent() == _skeleton:
		var last := _skeleton.get_child_count() - 1
		if get_index() != last:
			_skeleton.move_child(self, last)

	_hips_idx = _skeleton.find_bone("Hips")
	_spine_idx = _skeleton.find_bone("Spine")
	_spine2_idx = _skeleton.find_bone("Spine2")
	if _spine2_idx < 0:
		_spine2_idx = _skeleton.find_bone("Spine1")
	_leg_indices["l_up"] = _skeleton.find_bone("LeftUpLeg")
	_leg_indices["l_leg"] = _skeleton.find_bone("LeftLeg")
	_leg_indices["l_foot"] = _skeleton.find_bone("LeftFoot")
	_leg_indices["r_up"] = _skeleton.find_bone("RightUpLeg")
	_leg_indices["r_leg"] = _skeleton.find_bone("RightLeg")
	_leg_indices["r_foot"] = _skeleton.find_bone("RightFoot")
	_arm_indices["l_fore"] = _skeleton.find_bone("LeftForeArm")
	_arm_indices["l_hand"] = _skeleton.find_bone("LeftHand")
	_arm_indices["r_fore"] = _skeleton.find_bone("RightForeArm")
	_arm_indices["r_hand"] = _skeleton.find_bone("RightHand")

	for bname: String in ROBE_BONES:
		var idx := _skeleton.find_bone(bname)
		if idx < 0:
			continue
		var parent_idx := _skeleton.get_bone_parent(idx)
		var is_front: bool = bname.begins_with("RobeFront")
		var is_left: bool = bname.ends_with("L")
		var rest_xf := _skeleton.get_bone_rest(idx)
		var rest_rot := rest_xf.basis.get_rotation_quaternion().normalized()
		var p_idx := _panels.size()
		if bname == "RobeBackL":
			_back_l_i = p_idx
		elif bname == "RobeBackR":
			_back_r_i = p_idx
		elif bname == "RobeFrontL":
			_front_l_i = p_idx
		elif bname == "RobeFrontR":
			_front_r_i = p_idx
		_panels.append({
			"name": bname,
			"idx": idx,
			"parent_idx": parent_idx,
			"is_front": is_front,
			"is_left": is_left,
			"rest_xf": rest_xf,
			"rest_rot": rest_rot,
			"upper_pos": Vector3.ZERO,
			"upper_prev": Vector3.ZERO,
			"mid_pos": Vector3.ZERO,
			"mid_prev": Vector3.ZERO,
			"hem_pos": Vector3.ZERO,
			"hem_prev": Vector3.ZERO,
			"mid_bend_local": Vector3.ZERO,
			"bend_local": Vector3.ZERO,
			"deflection_deg": 0.0,
		})

	bind_cloth_meshes(body_root, body_id, wear_robe)


## Rebinds Layer 2 PBR cloth ShaderMaterials after body, robe-visibility, or robe-tint changes.
func bind_cloth_meshes(body_root: Node3D, p_body_id: String = "", p_wear_robe: bool = true) -> void:
	if not p_body_id.is_empty():
		body_id = p_body_id if PRESETS.has(p_body_id) else "male"
	wear_robe = p_wear_robe
	_preset = PRESETS[_resolve_preset_key(body_id, wear_robe)]
	_cloth_materials.clear()
	_cloth_mesh_count = 0
	if body_root == null:
		return

	var enable_shader := bool(_preset.get("shader_enabled", true))
	var waist_y := float(_preset.get("waist_y", 0.90))
	var hem_y := float(_preset.get("hem_y", 0.14))

	if enable_shader:
		if _shader == null:
			if ResourceLoader.exists(CLOTH_SHADER_V2_PATH):
				_shader = load(CLOTH_SHADER_V2_PATH) as Shader
			elif ResourceLoader.exists(CLOTH_SHADER_PATH):
				_shader = load(CLOTH_SHADER_PATH) as Shader
		if _shader_backculled == null and ResourceLoader.exists(CLOTH_SHADER_BACKCULLED_PATH):
			_shader_backculled = load(CLOTH_SHADER_BACKCULLED_PATH) as Shader

	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(body_root, meshes)
	for mi in meshes:
		if mi.mesh == null or not (mi.mesh is ArrayMesh):
			continue
		if not mi.visible:
			continue
		var slot := str(mi.get_meta("o66_appearance_part", "body"))
		if slot == "head" or slot == "hood":
			continue
		var mesh_bound := false
		for s in mi.mesh.get_surface_count():
			var label := _surface_label(mi, s)
			var has_vcol: bool = (int(mi.mesh.surface_get_format(s)) & Mesh.ARRAY_FORMAT_COLOR) != 0
			var is_pure_cloth := _is_pure_cloth_surface(label)
			var is_stitched_trim := (not is_pure_cloth) and has_vcol and _is_stitched_trim_surface(label)
			if not (is_pure_cloth or is_stitched_trim):
				continue
			var is_open_robe := _is_open_outer_robe_surface(label)
			var target_shader: Shader = _shader if is_open_robe else (_shader_backculled if _shader_backculled != null else _shader)
			if not enable_shader or target_shader == null:
				# Restore standard material if switching onto armored kama body (preserving CULL_DISABLED on open robes).
				if mi.has_meta(BASE_MAT_META_PREFIX + str(s)):
					var saved_raw: Variant = mi.get_meta(BASE_MAT_META_PREFIX + str(s))
					var saved: Material = (saved_raw as Material) if (is_instance_valid(saved_raw) and saved_raw is Material) else null
					if saved is BaseMaterial3D:
						var fb := (saved as BaseMaterial3D).duplicate() as BaseMaterial3D
						fb.vertex_color_use_as_albedo = false
						if is_open_robe:
							fb.cull_mode = BaseMaterial3D.CULL_DISABLED
						mi.set_surface_override_material(s, fb)
					else:
						mi.set_surface_override_material(s, saved if saved != mi.mesh.surface_get_material(s) else null)
				elif is_open_robe:
					var base_fb := mi.mesh.surface_get_material(s) as BaseMaterial3D
					if base_fb != null:
						var dup_fb := base_fb.duplicate() as BaseMaterial3D
						dup_fb.cull_mode = BaseMaterial3D.CULL_DISABLED
						dup_fb.vertex_color_use_as_albedo = false
						mi.set_surface_override_material(s, dup_fb)
				continue

			var current_override := mi.get_surface_override_material(s)
			var src_std: BaseMaterial3D = null
			if current_override is BaseMaterial3D:
				src_std = current_override as BaseMaterial3D
			elif current_override is ShaderMaterial and mi.has_meta(BASE_MAT_META_PREFIX + str(s)):
				var raw_saved: Variant = mi.get_meta(BASE_MAT_META_PREFIX + str(s))
				src_std = (raw_saved as BaseMaterial3D) if (is_instance_valid(raw_saved) and raw_saved is BaseMaterial3D) else null
			else:
				src_std = mi.mesh.surface_get_material(s) as BaseMaterial3D
			if src_std == null:
				continue
			# Never let glTF baked hem-weight COLOR_0 darken fallback StandardMaterial3D surfaces.
			src_std.vertex_color_use_as_albedo = false
			if is_open_robe:
				src_std.cull_mode = BaseMaterial3D.CULL_DISABLED
			mi.set_meta(BASE_MAT_META_PREFIX + str(s), src_std)

			# Strict anatomical radial layering so garments NEVER inter-clip:
			# Trousers/Boots (0mm) < Inner/Outer Tunic (+8mm) < Tabards (+15mm) < Outer Robe / Sentinel Coat & Trim (+30mm).
			var is_sentinel_front_sash := label.contains("006")
			var layer_clearance := 0.008
			var open_front_flag := 0.0
			if is_sentinel_front_sash:
				layer_clearance = 0.015 if is_stitched_trim else 0.012
				open_front_flag = 0.0
			elif is_open_robe or is_stitched_trim:
				layer_clearance = 0.030
				open_front_flag = 1.0
			elif label.contains("tabard"):
				layer_clearance = 0.015
				open_front_flag = 0.0
			elif label.contains("sentinel_tunic"):
				layer_clearance = 0.012
				open_front_flag = 0.0

			var smat := ShaderMaterial.new()
			smat.shader = target_shader
			smat.set_shader_parameter("albedo_color", src_std.albedo_color)
			if src_std.albedo_texture != null:
				smat.set_shader_parameter("albedo_texture", src_std.albedo_texture)
				smat.set_shader_parameter("use_albedo_tex", 1.0)
			if src_std.normal_enabled and src_std.normal_texture != null:
				smat.set_shader_parameter("normal_texture", src_std.normal_texture)
				smat.set_shader_parameter("use_normal_tex", 1.0)
				smat.set_shader_parameter("normal_scale", src_std.normal_scale)
			smat.set_shader_parameter("roughness_val", src_std.roughness)
			if src_std.roughness_texture != null:
				smat.set_shader_parameter("roughness_texture", src_std.roughness_texture)
				smat.set_shader_parameter("use_roughness_tex", 1.0)
			smat.set_shader_parameter("metallic_val", src_std.metallic)
			if src_std.metallic_texture != null:
				smat.set_shader_parameter("metallic_texture", src_std.metallic_texture)
				smat.set_shader_parameter("use_metallic_tex", 1.0)
			if src_std.ao_enabled and src_std.ao_texture != null:
				smat.set_shader_parameter("ao_texture", src_std.ao_texture)
				smat.set_shader_parameter("use_ao_tex", 1.0)
				smat.set_shader_parameter("ao_light_affect", src_std.ao_light_affect)
			smat.set_shader_parameter("uv1_scale", src_std.uv1_scale)
			smat.set_shader_parameter("uv1_offset", src_std.uv1_offset)
			smat.set_shader_parameter("u_use_vertex_hem_mask", 1.0 if has_vcol else 0.0)
			smat.set_shader_parameter("u_waist_y", waist_y)
			smat.set_shader_parameter("u_hem_y", hem_y)
			smat.set_shader_parameter("u_capsule_collision", 1.0)
			smat.set_shader_parameter("u_layer_clearance", layer_clearance)
			smat.set_shader_parameter("u_open_front", open_front_flag)
			mi.set_surface_override_material(s, smat)
			_cloth_materials.append(smat)
			mesh_bound = true
		if mesh_bound:
			_cloth_mesh_count += 1


## Adds a world-space Force, saber-swing, dash, or blast wind impulse to this robe.
func apply_wind_impulse(impulse_world: Vector3) -> void:
	if not impulse_world.is_finite():
		return
	_gust_vel = (_gust_vel + impulse_world).limit_length(24.0)


## Broadcasts a distance-attenuated Force shockwave gust to all active Jedi robes.
static func broadcast_force_gust(tree: SceneTree, origin: Vector3, direction: Vector3, strength: float, radius: float = 16.0) -> void:
	if tree == null or radius <= 0.01:
		return
	var dir := direction.normalized() if direction.length_squared() > 0.0001 else Vector3.FORWARD
	for raw_node: Variant in tree.get_nodes_in_group(GROUP_NAME):
		if not is_instance_valid(raw_node) or not (raw_node is RobeClothModifier):
			continue
		var mod := raw_node as RobeClothModifier
		if not mod.is_inside_tree():
			continue
		var target_pos := mod.global_position
		if mod._skeleton != null and is_instance_valid(mod._skeleton):
			target_pos = mod._skeleton.global_position + Vector3.UP * 1.0
		var to := target_pos - origin
		var d := to.length()
		if d > radius:
			continue
		var atten := 1.0 - (d / radius)
		atten = atten * atten
		var radial := to / d if d > 0.25 else dir
		var push_dir := dir.lerp(radial, 0.40).normalized()
		mod.apply_wind_impulse(push_dir * strength * atten)


func get_tracked_bone_names() -> PackedStringArray:
	var out := PackedStringArray()
	for p in _panels:
		out.append(str(p["name"]))
	return out


func get_max_deflection_deg() -> float:
	return _max_deflection_deg


func get_secondary_bend_magnitude() -> float:
	return _max_bend_mag


func get_mid_bend_magnitude() -> float:
	return _max_mid_bend_mag


func get_chain_node_count() -> int:
	return CHAIN_NODE_COUNT


func get_saber_wake_magnitude() -> float:
	return _saber_wake_smooth.length() + absf(_saber_swirl_smooth)


func get_sleeve_lag_magnitude() -> float:
	return _sleeve_lag_mag


func get_cloth_mesh_count() -> int:
	return _cloth_mesh_count


func get_cloth_materials() -> Array[ShaderMaterial]:
	return _cloth_materials


## v2.0.0 AAA: Sets the world-space wall collision plane during Jedi Wall-Runs so robes billow cleanly away
## from Temple pillars & Venator corridor walls (`dot(p - wall_pos, wall_normal) >= 0.08`).
func set_wall_run_plane(p_active: bool, wall_pos: Vector3 = Vector3.ZERO, wall_normal: Vector3 = Vector3.UP) -> void:
	if not p_active or not wall_pos.is_finite() or not wall_normal.is_finite() or wall_normal.length_squared() < 0.0001:
		_wall_plane_active = false
		_wall_plane_pos = Vector3.ZERO
		_wall_plane_normal = Vector3.UP
		return
	_wall_plane_active = true
	_wall_plane_pos = wall_pos
	_wall_plane_normal = wall_normal.normalized()


## Alias called by JediController._set_cloth_wall_plane().
func set_wall_plane(p_active: bool, point_world: Vector3 = Vector3.ZERO, normal_world: Vector3 = Vector3.UP) -> void:
	set_wall_run_plane(p_active, point_world, normal_world)


func get_wall_plane_state() -> Dictionary:
	return {
		"active": _eff_wall_active,
		"pos": _eff_wall_pos,
		"normal": _eff_wall_normal,
		"min_wall_dist": _min_wall_plane_dist,
	}


func get_last_sampled_floor_y() -> float:
	return _cached_floor_y


func _resolve_effective_wall_plane() -> void:
	if _wall_plane_active:
		_eff_wall_active = true
		_eff_wall_pos = _wall_plane_pos
		_eff_wall_normal = _wall_plane_normal
		return
	# Safe fallback: inspect owner_body wall-run state automatically if set_wall_run_plane() wasn't invoked
	if owner_body != null and is_instance_valid(owner_body):
		if owner_body.has_method("get_state_name") and String(owner_body.call("get_state_name")) == "wall_run":
			var wp_v: Variant = owner_body.get("_wall_run_contact")
			var wn_v: Variant = owner_body.get("_wall_run_normal")
			if wp_v is Vector3 and wn_v is Vector3:
				var wn := wn_v as Vector3
				var wp := wp_v as Vector3
				if wp.is_finite() and wn.is_finite() and wn.length_squared() > 0.0001:
					_eff_wall_active = true
					_eff_wall_pos = wp
					_eff_wall_normal = wn.normalized()
					return
	_eff_wall_active = false
	_eff_wall_pos = Vector3.ZERO
	_eff_wall_normal = Vector3.UP


func get_min_capsule_clearance() -> float:
	return _min_capsule_clearance


func reset_simulation() -> void:
	_initialized = false
	_gust_vel = Vector3.ZERO
	_hips_vel_smooth = Vector3.ZERO
	_prev_hips_vel_smooth = Vector3.ZERO
	_hips_accel_smooth = Vector3.ZERO
	_hips_ang_smooth = 0.0
	_last_hips_quat = Quaternion.IDENTITY
	_updraft_smooth = 0.0
	_max_deflection_deg = 0.0
	_max_bend_mag = 0.0
	_max_mid_bend_mag = 0.0
	_sleeve_lag_mag = 0.0
	_min_capsule_clearance = 0.05
	_saber_wake_smooth = Vector3.ZERO
	_saber_swirl_smooth = 0.0
	_landing_bloom_smooth = 0.0
	_was_airborne_floor = false
	_floor_ray_cd = 0.0
	_wall_plane_active = false
	_eff_wall_active = false
	_min_wall_plane_dist = 99.0


# ==============================================================================
# SIMULATION (SkeletonModifier3D callback)
# ==============================================================================

func _process_modification_with_delta(delta: float) -> void:
	var skel := get_skeleton()
	if not is_instance_valid(skel):
		skel = _skeleton
	if not is_instance_valid(skel) or _panels.is_empty():
		return
	_skeleton = skel

	var dt := clampf(delta, 0.0, 0.05)
	if dt <= 0.00001:
		dt = 1.0 / 60.0
	_time += dt

	var skel_xf := skel.global_transform if skel.is_inside_tree() else Transform3D.IDENTITY
	var inv_skel_basis := skel_xf.basis.orthonormalized().inverse()
	var hips_global := skel.get_bone_global_pose(_hips_idx) if _hips_idx >= 0 else Transform3D.IDENTITY
	var hips_world := skel_xf * hips_global.origin
	var hips_basis_world := (skel_xf.basis * hips_global.basis).orthonormalized()
	var hips_fwd := hips_basis_world.z
	hips_fwd.y = 0.0
	hips_fwd = hips_fwd.normalized() if hips_fwd.length_squared() > 0.0001 else Vector3.FORWARD
	var hips_left := hips_basis_world.x
	hips_left.y = 0.0
	hips_left = hips_left.normalized() if hips_left.length_squared() > 0.0001 else Vector3.RIGHT

	var floor_y := _sample_floor_y(hips_world, dt)
	_resolve_effective_wall_plane()
	var body_capsules := _gather_body_capsules(skel, skel_xf)
	var hips_quat := hips_basis_world.get_rotation_quaternion().normalized()

	var r_hand_idx := int(_arm_indices["r_hand"])
	var l_hand_idx := int(_arm_indices["l_hand"])
	var r_hand_world := skel_xf * skel.get_bone_global_pose(r_hand_idx).origin if r_hand_idx >= 0 else hips_world
	var l_hand_world := skel_xf * skel.get_bone_global_pose(l_hand_idx).origin if l_hand_idx >= 0 else hips_world
	var spine2_fwd := hips_fwd
	if _spine2_idx >= 0:
		var s2_b := (skel_xf.basis * skel.get_bone_global_pose(_spine2_idx).basis).orthonormalized()
		var sf := s2_b.z
		sf.y = 0.0
		if sf.length_squared() > 0.0001:
			spine2_fwd = sf.normalized()

	if not _initialized or hips_world.distance_to(_last_hips_world) > TELEPORT_SNAP_DIST:
		_snap_particles(skel, skel_xf)
		_enforce_all_panels_clearance(body_capsules, floor_y)
		_last_hips_world = hips_world
		_last_hips_fwd = hips_fwd
		_last_hips_quat = hips_quat
		_last_r_hand_world = r_hand_world
		_last_l_hand_world = l_hand_world
		_last_spine2_fwd = spine2_fwd
		_hips_vel_smooth = Vector3.ZERO
		_prev_hips_vel_smooth = Vector3.ZERO
		_hips_accel_smooth = Vector3.ZERO
		_hips_ang_smooth = 0.0
		_updraft_smooth = 0.0
		_saber_wake_smooth = Vector3.ZERO
		_saber_swirl_smooth = 0.0
		_landing_bloom_smooth = 0.0
		_initialized = true
		_update_shader_uniforms(skel, skel_xf, inv_skel_basis, hips_global, floor_y, dt)
		return

	var inst_vel := (hips_world - _last_hips_world) / dt
	if is_instance_valid(owner_body) and owner_body is CharacterBody3D:
		var cb_vel := (owner_body as CharacterBody3D).velocity
		if cb_vel.length_squared() > inst_vel.length_squared() * 0.20:
			inst_vel = inst_vel.lerp(cb_vel, 0.55)
	_prev_hips_vel_smooth = _hips_vel_smooth
	_hips_vel_smooth = _hips_vel_smooth.lerp(inst_vel.limit_length(32.0), 1.0 - exp(-11.0 * dt))
	var inst_accel := ((_hips_vel_smooth - _prev_hips_vel_smooth) / dt).limit_length(24.0)
	_hips_accel_smooth = _hips_accel_smooth.lerp(inst_accel, 1.0 - exp(-14.0 * dt))

	# Full 3D angular flare + upper-torso Spine2 combat twist + live Saber-Hand slipstream wake!
	var ang_delta_3d := _last_hips_quat.angle_to(hips_quat)
	var yaw_delta := _last_hips_fwd.signed_angle_to(hips_fwd, Vector3.UP)
	var spine_yaw_rate := clampf(_last_spine2_fwd.signed_angle_to(spine2_fwd, Vector3.UP) / dt, -18.0, 18.0)
	var hips_ang_speed := clampf(maxf(maxf(ang_delta_3d, absf(yaw_delta)) / dt, absf(spine_yaw_rate) * 0.72), 0.0, 22.0)
	_hips_ang_smooth = lerpf(_hips_ang_smooth, hips_ang_speed, 1.0 - exp(-10.0 * dt))

	var r_hand_rel := ((r_hand_world - _last_r_hand_world) / dt - _hips_vel_smooth).limit_length(18.0)
	var l_hand_rel := ((l_hand_world - _last_l_hand_world) / dt - _hips_vel_smooth).limit_length(18.0)
	var dom_hand_vel := r_hand_rel if r_hand_rel.length_squared() >= l_hand_rel.length_squared() else l_hand_rel
	var target_wake := Vector3.ZERO
	var hand_swirl := 0.0
	if dom_hand_vel.length() > 1.8:
		var excess := clampf((dom_hand_vel.length() - 1.8) / 8.0, 0.0, 1.0)
		target_wake = dom_hand_vel.normalized() * (excess * 7.2)
		var hand_off := (r_hand_world if r_hand_rel.length_squared() >= l_hand_rel.length_squared() else l_hand_world) - hips_world
		hand_off.y = 0.0
		if hand_off.length_squared() > 0.01:
			hand_swirl = clampf(hand_off.cross(dom_hand_vel).y * 1.4, -12.0, 12.0)
	_saber_wake_smooth = _saber_wake_smooth.lerp(target_wake, 1.0 - exp(-14.0 * dt))
	_saber_swirl_smooth = lerpf(_saber_swirl_smooth, spine_yaw_rate * 0.75 + hand_swirl * 0.45, 1.0 - exp(-12.0 * dt))

	# Freefall / Force-Jump descent updraft + touchdown landing bloom parachute robes organically!
	var target_updraft := clampf(-_hips_vel_smooth.y / 10.5, 0.0, 1.0)
	_updraft_smooth = lerpf(_updraft_smooth, target_updraft, 1.0 - exp(-8.0 * dt))
	if _hips_accel_smooth.y > 4.2:
		_landing_bloom_smooth = minf(1.0, _landing_bloom_smooth + (_hips_accel_smooth.y - 4.2) * 0.048)
	_landing_bloom_smooth *= exp(-5.0 * dt)

	_last_hips_world = hips_world
	_last_hips_fwd = hips_fwd
	_last_hips_quat = hips_quat
	_last_r_hand_world = r_hand_world
	_last_l_hand_world = l_hand_world
	_last_spine2_fwd = spine2_fwd

	# Live leg stride kinematics so open front lapels part around lifting knees and back cape clears trailing heels!
	var l_knee_fwd := 0.0
	var r_knee_fwd := 0.0
	var rear_leg_back := 0.0
	var l_leg_idx := int(_leg_indices["l_leg"])
	var r_leg_idx := int(_leg_indices["r_leg"])
	var l_foot_idx := int(_leg_indices["l_foot"])
	var r_foot_idx := int(_leg_indices["r_foot"])
	if l_leg_idx >= 0:
		var lk_w := skel_xf * skel.get_bone_global_pose(l_leg_idx).origin
		var df := (lk_w - hips_world).dot(hips_fwd)
		l_knee_fwd = clampf(df, 0.0, 0.55)
		rear_leg_back = maxf(rear_leg_back, clampf(-df, 0.0, 0.55))
	if r_leg_idx >= 0:
		var rk_w := skel_xf * skel.get_bone_global_pose(r_leg_idx).origin
		var df := (rk_w - hips_world).dot(hips_fwd)
		r_knee_fwd = clampf(df, 0.0, 0.55)
		rear_leg_back = maxf(rear_leg_back, clampf(-df, 0.0, 0.55))
	if l_foot_idx >= 0:
		var lf_w := skel_xf * skel.get_bone_global_pose(l_foot_idx).origin
		rear_leg_back = maxf(rear_leg_back, clampf(-(lf_w - hips_world).dot(hips_fwd) * 0.72, 0.0, 0.65))
	if r_foot_idx >= 0:
		var rf_w := skel_xf * skel.get_bone_global_pose(r_foot_idx).origin
		rear_leg_back = maxf(rear_leg_back, clampf(-(rf_w - hips_world).dot(hips_fwd) * 0.72, 0.0, 0.65))

	# Multi-frequency swirling Temple corridor cross-draft with smooth organic gust envelopes.
	var t := _time + _rng_seed
	var gust_env := 0.65 + 0.55 * (0.5 + 0.5 * sin(t * 0.43 + cos(t * 0.19) * 1.4))
	var ambient_wind := Vector3(
		(sin(t * 1.08) * 1.18 + cos(t * 2.41) * 0.48) * gust_env,
		sin(t * 1.68) * 0.20,
		(cos(t * 0.87) * 1.18 + sin(t * 2.13) * 0.44) * gust_env
	)
	var wind_total := ambient_wind + _gust_vel + _saber_wake_smooth * 0.65
	_gust_vel *= exp(-3.5 * dt)

	var panel_len := float(_preset["panel_len"])
	var len_seg1 := panel_len * 0.34
	var len_seg2 := panel_len * 0.34
	var len_seg3 := panel_len * 0.32
	var stiffness := float(_preset["stiffness"])
	var hem_stiffness := float(_preset.get("hem_stiffness", stiffness * 0.5))
	var mid_stiffness := lerpf(stiffness, hem_stiffness, 0.55)
	var damping := float(_preset["damping"])
	var drag := float(_preset["drag"])
	var spin_flare := float(_preset["spin_flare"])
	var max_angle_rad := deg_to_rad(float(_preset["max_angle_deg"]))
	var max_bend_m := float(_preset.get("max_bend_m", 0.24))
	var is_open_front := bool(_preset.get("open_front", true))

	# 4-5 Verlet substeps for silky, non-stretching 4-node cubic S-curve woven-wool chains.
	var steps := 5 if dt > 0.020 else 4
	var sub_dt := dt / float(steps)
	var sub_dt2 := sub_dt * sub_dt
	var damp_up := clampf(1.0 - damping * sub_dt, 0.78, 0.994)
	var damp_mid := clampf(1.0 - (damping * 0.82) * sub_dt, 0.80, 0.995)
	var damp_hem := clampf(1.0 - (damping * 0.66) * sub_dt, 0.82, 0.996)
	var h_speed := Vector2(_hips_vel_smooth.x, _hips_vel_smooth.z).length()
	var peak_defl := 0.0
	var peak_bend := 0.0
	var peak_mid_bend := 0.0

	# Precompute per-panel anchors & rest frames once per tick.
	var anchors: Array[Vector3] = []
	var rest_bases: Array[Basis] = []
	var rest_dirs: Array[Vector3] = []
	anchors.resize(_panels.size())
	rest_bases.resize(_panels.size())
	rest_dirs.resize(_panels.size())
	for i in _panels.size():
		var p: Dictionary = _panels[i]
		var parent_idx: int = int(p["parent_idx"])
		var parent_global := skel.get_bone_global_pose(parent_idx) if parent_idx >= 0 else Transform3D.IDENTITY
		var rest_xf: Transform3D = p["rest_xf"]
		anchors[i] = skel_xf * (parent_global * rest_xf.origin)
		var rb := (skel_xf.basis * (parent_global.basis * rest_xf.basis)).orthonormalized()
		rest_bases[i] = rb
		rest_dirs[i] = rb.y.normalized()

	for step in steps:
		for i in _panels.size():
			var p: Dictionary = _panels[i]
			var head_world: Vector3 = anchors[i]
			var rest_dir_world: Vector3 = rest_dirs[i]
			var rest_up_world := head_world + rest_dir_world * len_seg1
			var rest_mid_world := head_world + rest_dir_world * (len_seg1 + len_seg2)
			var rest_hem_world := head_world + rest_dir_world * panel_len
			var is_front: bool = bool(p["is_front"])
			var is_left: bool = bool(p["is_left"])
			var side_sign := 1.0 if is_left else -1.0
			var knee_fwd := l_knee_fwd if is_left else r_knee_fwd

			var cur_up: Vector3 = p["upper_pos"]
			var prev_up: Vector3 = p["upper_prev"]
			var cur_mid: Vector3 = p["mid_pos"]
			var prev_mid: Vector3 = p["mid_prev"]
			var cur_hem: Vector3 = p["hem_pos"]
			var prev_hem: Vector3 = p["hem_prev"]

			var outward_up := cur_up - hips_world
			outward_up.y = 0.0
			outward_up = outward_up.normalized() if outward_up.length_squared() > 0.0004 else (hips_fwd if is_front else -hips_fwd)

			var outward_mid := cur_mid - hips_world
			outward_mid.y = 0.0
			outward_mid = outward_mid.normalized() if outward_mid.length_squared() > 0.0004 else outward_up

			var outward_hem := cur_hem - hips_world
			outward_hem.y = 0.0
			outward_hem = outward_hem.normalized() if outward_hem.length_squared() > 0.0004 else outward_mid

			# Phase-shifted organic turbulence per panel + traveling height ripple so panels never move like cardboard.
			var panel_turb := Vector3(
				sin(t * 2.7 + float(i) * 1.73) * (0.56 + h_speed * 0.16),
				sin(t * 2.0 + float(i) * 1.29) * (0.18 + h_speed * 0.05),
				cos(t * 2.4 + float(i) * 2.17) * (0.56 + h_speed * 0.16)
			)
			var panel_wind := wind_total + panel_turb
			var aero_gain := 2.35 if not is_front else (1.52 if is_open_front else 1.26)
			var raw_drag_vec := panel_wind - _hips_vel_smooth * drag
			if is_front and is_open_front:
				var back_drag := maxf(0.0, -raw_drag_vec.dot(hips_fwd))
				raw_drag_vec += hips_fwd * (back_drag * 0.44) + hips_left * (side_sign * back_drag * 0.74)
			var aero_up := raw_drag_vec * (aero_gain * 0.88)
			var aero_mid := raw_drag_vec * (aero_gain * 1.08)
			var aero_hem := (panel_wind * 1.30 - _hips_vel_smooth * (drag * (1.42 if not is_front else 1.00))) * (aero_gain * 1.24)
			if is_front and is_open_front:
				var hb := maxf(0.0, -aero_hem.dot(hips_fwd))
				aero_hem += hips_fwd * (hb * 0.40) + hips_left * (side_sign * hb * 0.70)

			# Tangential cloak swirl from Spine2 torso twists & lightsaber slashes!
			var tang_mid := Vector3.UP.cross(outward_mid)
			tang_mid = tang_mid.normalized() if tang_mid.length_squared() > 0.0001 else hips_left
			var tang_hem := Vector3.UP.cross(outward_hem)
			tang_hem = tang_hem.normalized() if tang_hem.length_squared() > 0.0001 else tang_mid
			var swirl_mid := tang_mid * (_saber_swirl_smooth * 0.36) + _saber_wake_smooth * 0.42
			var swirl_hem := tang_hem * (_saber_swirl_smooth * 0.62) + _saber_wake_smooth * 0.72

			# Anisotropic aerodynamic lift billows trailing back cape off the boots while sprinting/dashing!
			var aero_lift_up := Vector3.ZERO
			var aero_lift_mid := Vector3.ZERO
			var aero_lift_hem := Vector3.ZERO
			if not is_front and h_speed > 1.1:
				var lift_k := clampf((h_speed - 1.1) / 6.0, 0.0, 1.0)
				aero_lift_up = Vector3.UP * (lift_k * 1.5) + outward_up * (lift_k * 1.2)
				aero_lift_mid = Vector3.UP * (lift_k * 3.1) + outward_mid * (lift_k * 2.4)
				aero_lift_hem = Vector3.UP * (lift_k * 6.0) + outward_hem * (lift_k * 4.2)

			# Linear acceleration inertia whip + touchdown landing bloom!
			var inertia_up := -_hips_accel_smooth * (0.20 if is_front else 0.28)
			var inertia_mid := -_hips_accel_smooth * (0.34 if is_front else 0.46)
			var inertia_hem := -_hips_accel_smooth * (0.50 if is_front else 0.68)
			if is_front and is_open_front:
				var ib := maxf(0.0, -inertia_hem.dot(hips_fwd))
				inertia_hem += hips_fwd * (ib * 0.44) + hips_left * (side_sign * ib * 0.66)

			# Dynamic leg-parting force so open front lapels sweep dramatically around forward-kicking knees!
			var leg_part_accel := Vector3.ZERO
			if is_front and knee_fwd > 0.04:
				if is_open_front:
					leg_part_accel = hips_left * (side_sign * knee_fwd * 20.5) + hips_fwd * (knee_fwd * 7.2)
				else:
					leg_part_accel = hips_fwd * (knee_fwd * 17.5) + hips_left * (side_sign * knee_fwd * 5.0)
			elif (not is_front) and rear_leg_back > 0.05:
				leg_part_accel = -hips_fwd * (rear_leg_back * 17.5)

			var spin_up := outward_up * (_hips_ang_smooth * spin_flare * 1.7)
			var spin_mid := outward_mid * (_hips_ang_smooth * spin_flare * 2.8)
			var spin_hem := outward_hem * (_hips_ang_smooth * spin_flare * 4.2)

			var eff_bloom := _updraft_smooth + _landing_bloom_smooth * 0.55
			var updraft_up := outward_up * (eff_bloom * 2.6) + Vector3.UP * (_updraft_smooth * 2.0)
			var updraft_mid := outward_mid * (eff_bloom * 4.8) + Vector3.UP * (_updraft_smooth * 3.8)
			var updraft_hem := outward_hem * (eff_bloom * 8.2) + Vector3.UP * (_updraft_smooth * 6.5 + _landing_bloom_smooth * 2.2)

			# Soft tangent-following 3-stage bend springs for true organic S-curves down the full robe!
			var d1_vec := cur_up - head_world
			var d1_dir := d1_vec.normalized() if d1_vec.length_squared() > 0.0001 else rest_dir_world
			var d2_vec := cur_mid - cur_up
			var d2_dir := d2_vec.normalized() if d2_vec.length_squared() > 0.0001 else d1_dir
			var tangent_mid_world := cur_up + d1_dir * len_seg2
			var tangent_hem_world := cur_mid + d2_dir * len_seg3
			var spring_up := (rest_up_world - cur_up) * stiffness
			var spring_mid := (tangent_mid_world.lerp(rest_mid_world, 0.30) - cur_mid) * mid_stiffness
			var spring_hem := (tangent_hem_world.lerp(rest_hem_world, 0.22) - cur_hem) * hem_stiffness
			var wall_billow_up := _eff_wall_normal * 3.4 if _eff_wall_active else Vector3.ZERO
			var wall_billow_mid := _eff_wall_normal * 5.2 if _eff_wall_active else Vector3.ZERO
			var wall_billow_hem := _eff_wall_normal * 8.0 if _eff_wall_active else Vector3.ZERO

			var accel_up := GRAVITY + spring_up + aero_up + aero_lift_up + inertia_up + spin_up + updraft_up + leg_part_accel * 0.85 + wall_billow_up
			var accel_mid := GRAVITY + spring_mid + aero_mid + aero_lift_mid + inertia_mid + swirl_mid + spin_mid + updraft_mid + leg_part_accel * 1.05 + wall_billow_mid
			var accel_hem := GRAVITY + spring_hem + aero_hem + aero_lift_hem + inertia_hem + swirl_hem + spin_hem + updraft_hem + leg_part_accel * 1.18 + wall_billow_hem

			var next_up := cur_up + (cur_up - prev_up) * damp_up + accel_up * sub_dt2
			var next_mid := cur_mid + (cur_mid - prev_mid) * damp_mid + accel_mid * sub_dt2
			var next_hem := cur_hem + (cur_hem - prev_hem) * damp_hem + accel_hem * sub_dt2

			var pref_dir := (-hips_fwd * 0.88 + hips_left * (side_sign * 0.42)).normalized() if not is_front else (
				(hips_left * (side_sign * 0.86) + hips_fwd * 0.48).normalized() if is_open_front else (hips_fwd * 0.88 + hips_left * (side_sign * 0.40)).normalized()
			)

			# --- 3-iteration 4-node chain distance + body/knee/floor/wall constraint solve ---
			for _iter in 3:
				# 1. Anchor -> Upper exact length
				var du := next_up - head_world
				if du.length_squared() < 0.00001 or not du.is_finite():
					du = rest_dir_world * len_seg1
				next_up = head_world + du.normalized() * len_seg1

				# 2. Upper -> Mid exact length (coupled 24% / 76% for traveling whip inertia)
				var dm := next_mid - next_up
				var dm_len := dm.length()
				if dm_len < 0.0001 or not dm.is_finite():
					next_mid = next_up + rest_dir_world * len_seg2
				else:
					var err_m := (dm_len - len_seg2) / dm_len
					next_up += dm * (err_m * 0.24)
					next_mid -= dm * (err_m * 0.76)

				# 3. Mid -> Hem exact length (coupled 22% / 78%)
				var dh := next_hem - next_mid
				var dh_len := dh.length()
				if dh_len < 0.0001 or not dh.is_finite():
					next_hem = next_mid + rest_dir_world * len_seg3
				else:
					var err_h := (dh_len - len_seg3) / dh_len
					next_mid += dh * (err_h * 0.22)
					next_hem -= dh * (err_h * 0.78)

				# Re-anchor Upper strictly at len_seg1 from head_world
				var du2 := next_up - head_world
				if du2.length_squared() > 0.00001:
					next_up = head_world + du2.normalized() * len_seg1

				# 4. Anatomical pelvis + thigh + knee + shin directional capsule push-out WITH lateral edge sampling!
				next_up = _push_panel_with_edges_out_of_body(next_up, hips_left, PANEL_EDGE_HALF_WIDTH_UPPER, body_capsules, 1.02, pref_dir)
				next_mid = _push_panel_with_edges_out_of_body(next_mid, hips_left, PANEL_EDGE_HALF_WIDTH_MID, body_capsules, 1.05, pref_dir)
				next_hem = _push_panel_with_edges_out_of_body(next_hem, hips_left, PANEL_EDGE_HALF_WIDTH_HEM, body_capsules, 1.08, pref_dir)

				# 5. Anatomical panel parting & rear/front clearance
				var rel_u := next_up - hips_world
				var fu := rel_u.dot(hips_fwd)
				var rel_m := next_mid - hips_world
				var fm := rel_m.dot(hips_fwd)
				var rel_h := next_hem - hips_world
				var fh := rel_h.dot(hips_fwd)
				if not is_front:
					var min_back_u := -(0.095 + rear_leg_back * 0.22)
					var min_back_m := -(0.108 + rear_leg_back * 0.34)
					var min_back_h := -(0.118 + rear_leg_back * 0.42)
					if fu > min_back_u:
						next_up -= hips_fwd * (fu - min_back_u) * 0.85
					if fm > min_back_m:
						next_mid -= hips_fwd * (fm - min_back_m) * 0.84
					if fh > min_back_h:
						next_hem -= hips_fwd * (fh - min_back_h) * 0.82
				elif is_open_front:
					var min_lat_u := 0.122 + knee_fwd * 0.20
					var min_lat_m := 0.136 + knee_fwd * 0.26
					var min_lat_h := 0.150 + knee_fwd * 0.32
					var lat_u := rel_u.dot(hips_left) * side_sign
					if lat_u < min_lat_u:
						next_up += hips_left * (side_sign * (min_lat_u - lat_u) * 0.78)
					var lat_m := rel_m.dot(hips_left) * side_sign
					if lat_m < min_lat_m:
						next_mid += hips_left * (side_sign * (min_lat_m - lat_m) * 0.76)
					var lat_h := rel_h.dot(hips_left) * side_sign
					if lat_h < min_lat_h:
						next_hem += hips_left * (side_sign * (min_lat_h - lat_h) * 0.72)
				else:
					var min_fwd_u := 0.055 + knee_fwd * 0.32
					var min_fwd_m := 0.050 + knee_fwd * 0.40
					var min_fwd_h := 0.045 + knee_fwd * 0.45
					if fu < min_fwd_u:
						next_up += hips_fwd * (min_fwd_u - fu) * 0.72
					if fm < min_fwd_m:
						next_mid += hips_fwd * (min_fwd_m - fm) * 0.70
					if fh < min_fwd_h:
						next_hem += hips_fwd * (min_fwd_h - fh) * 0.68

				# 6. Floor clearance & Jedi Wall-Run wall-plane push-out
				if next_up.y < floor_y + FLOOR_CLEARANCE + 0.14:
					next_up.y = floor_y + FLOOR_CLEARANCE + 0.14
				if next_mid.y < floor_y + FLOOR_CLEARANCE + 0.07:
					next_mid.y = floor_y + FLOOR_CLEARANCE + 0.07
				if next_hem.y < floor_y + FLOOR_CLEARANCE:
					next_hem.y = floor_y + FLOOR_CLEARANCE
				if _eff_wall_active:
					next_up = _push_out_of_wall_plane(next_up, _eff_wall_pos, _eff_wall_normal, WALL_PLANE_CLEARANCE)
					next_mid = _push_out_of_wall_plane(next_mid, _eff_wall_pos, _eff_wall_normal, WALL_PLANE_CLEARANCE + 0.01)
					next_hem = _push_out_of_wall_plane(next_hem, _eff_wall_pos, _eff_wall_normal, WALL_PLANE_CLEARANCE + 0.02)

			# Final cone clamp on segment 1 (head -> upper)
			var d_up := next_up - head_world
			if d_up.length_squared() < 0.00001 or not d_up.is_finite():
				d_up = rest_dir_world * len_seg1
			var up_dir := d_up.normalized()
			var angle := rest_dir_world.angle_to(up_dir)
			if angle > max_angle_rad:
				var axis := rest_dir_world.cross(up_dir)
				if axis.length_squared() > 0.00001:
					up_dir = rest_dir_world.rotated(axis.normalized(), max_angle_rad).normalized()
					angle = max_angle_rad
				else:
					up_dir = rest_dir_world
					angle = 0.0
			next_up = head_world + up_dir * len_seg1

			# Soft curvature clamp on segment 2 (upper -> mid, up to 44 deg)
			var d_md := next_mid - next_up
			if d_md.length_squared() < 0.00001 or not d_md.is_finite():
				d_md = up_dir * len_seg2
			var md_dir := d_md.normalized()
			var max_md_rad := deg_to_rad(44.0)
			var md_ang := up_dir.angle_to(md_dir)
			if md_ang > max_md_rad:
				var maxis := up_dir.cross(md_dir)
				if maxis.length_squared() > 0.00001:
					md_dir = up_dir.rotated(maxis.normalized(), max_md_rad).normalized()
				else:
					md_dir = up_dir
			next_mid = next_up + md_dir * len_seg2

			# Soft curvature clamp on segment 3 (mid -> hem, up to 54 deg flowing S-curve tail!)
			var d_lo := next_hem - next_mid
			if d_lo.length_squared() < 0.00001 or not d_lo.is_finite():
				d_lo = md_dir * len_seg3
			var lo_dir := d_lo.normalized()
			var max_sec_rad := deg_to_rad(54.0)
			var sec_ang := md_dir.angle_to(lo_dir)
			if sec_ang > max_sec_rad:
				var sax := md_dir.cross(lo_dir)
				if sax.length_squared() > 0.00001:
					lo_dir = md_dir.rotated(sax.normalized(), max_sec_rad).normalized()
				else:
					lo_dir = md_dir
			next_hem = next_mid + lo_dir * len_seg3

			# CRITICAL: Re-project center + lateral edges of ALL 3 particles out of body + knee capsules AFTER clamps!
			var pre_col_up := next_up
			var pre_col_mid := next_mid
			var pre_col_hem := next_hem
			next_up = _push_panel_with_edges_out_of_body(next_up, hips_left, PANEL_EDGE_HALF_WIDTH_UPPER, body_capsules, 1.00, pref_dir)
			next_mid = _push_panel_with_edges_out_of_body(next_mid, hips_left, PANEL_EDGE_HALF_WIDTH_MID, body_capsules, 1.02, pref_dir)
			next_hem = _push_panel_with_edges_out_of_body(next_hem, hips_left, PANEL_EDGE_HALF_WIDTH_HEM, body_capsules, 1.05, pref_dir)
			if _eff_wall_active:
				next_up = _push_out_of_wall_plane(next_up, _eff_wall_pos, _eff_wall_normal, WALL_PLANE_CLEARANCE)
				next_mid = _push_out_of_wall_plane(next_mid, _eff_wall_pos, _eff_wall_normal, WALL_PLANE_CLEARANCE + 0.01)
				next_hem = _push_out_of_wall_plane(next_hem, _eff_wall_pos, _eff_wall_normal, WALL_PLANE_CLEARANCE + 0.02)
			if next_up.y < floor_y + FLOOR_CLEARANCE + 0.12:
				next_up.y = floor_y + FLOOR_CLEARANCE + 0.12
			if next_mid.y < floor_y + FLOOR_CLEARANCE + 0.06:
				next_mid.y = floor_y + FLOOR_CLEARANCE + 0.06
			if next_hem.y < floor_y + FLOOR_CLEARANCE:
				next_hem.y = floor_y + FLOOR_CLEARANCE
			# Smooth sliding friction on capsule/floor contact so hems drape cleanly instead of jittering off knees!
			var out_prev_up := cur_up.lerp(next_up, 0.22) if pre_col_up.distance_squared_to(next_up) > 0.000025 else cur_up
			var out_prev_mid := cur_mid.lerp(next_mid, 0.22) if pre_col_mid.distance_squared_to(next_mid) > 0.000025 else cur_mid
			var out_prev_hem := cur_hem.lerp(next_hem, 0.22) if pre_col_hem.distance_squared_to(next_hem) > 0.000025 else cur_hem

			p["upper_prev"] = out_prev_up
			p["upper_pos"] = next_up
			p["mid_prev"] = out_prev_mid
			p["mid_pos"] = next_mid
			p["hem_prev"] = out_prev_hem
			p["hem_pos"] = next_hem
			p["deflection_deg"] = rad_to_deg(rest_dir_world.angle_to((next_up - head_world).normalized()))
			_panels[i] = p

		# Lateral back-cape sheet cohesion across upper, mid & hem so RobeBackL & RobeBackR billow as one woven cloak!
		if _back_l_i >= 0 and _back_r_i >= 0:
			var bl: Dictionary = _panels[_back_l_i]
			var br: Dictionary = _panels[_back_r_i]
			for tier in [["upper_pos", _back_rest_sep_upper, 0.80, 1.28, 0.32, 1.00], ["mid_pos", _back_rest_sep_mid, 0.78, 1.32, 0.36, 1.02], ["hem_pos", _back_rest_sep_hem, 0.74, 1.38, 0.40, 1.05]]:
				var k_pos: String = str(tier[0])
				var rsep: float = float(tier[1])
				var pl_v: Vector3 = bl[k_pos]
				var pr_v: Vector3 = br[k_pos]
				var dv := pr_v - pl_v
				var dist_v := dv.length()
				if dist_v > 0.001:
					var min_d := rsep * float(tier[2])
					var max_d := rsep * float(tier[3])
					if dist_v < min_d or dist_v > max_d:
						var tgt := clampf(dist_v, min_d, max_d)
						var corr := (dv / dist_v) * ((dist_v - tgt) * float(tier[4]))
						bl[k_pos] = pl_v + corr
						br[k_pos] = pr_v - corr
				var rsc := float(tier[5])
				bl[k_pos] = _push_point_out_of_body(bl[k_pos], body_capsules, rsc, (-hips_fwd * 0.88 + hips_left * 0.42).normalized())
				br[k_pos] = _push_point_out_of_body(br[k_pos], body_capsules, rsc, (-hips_fwd * 0.88 - hips_left * 0.42).normalized())
				if _eff_wall_active:
					bl[k_pos] = _push_out_of_wall_plane(bl[k_pos] as Vector3, _eff_wall_pos, _eff_wall_normal, WALL_PLANE_CLEARANCE + 0.01)
					br[k_pos] = _push_out_of_wall_plane(br[k_pos] as Vector3, _eff_wall_pos, _eff_wall_normal, WALL_PLANE_CLEARANCE + 0.01)
			_panels[_back_l_i] = bl
			_panels[_back_r_i] = br

		# Soft side-seam coupling (FrontL <-> BackL, FrontR <-> BackR) on both mid & hem so cloak sides flow continuously!
		for pair in [[_front_l_i, _back_l_i, 1.0], [_front_r_i, _back_r_i, -1.0]]:
			var fi: int = int(pair[0])
			var bi: int = int(pair[1])
			var sgn: float = float(pair[2])
			if fi < 0 or bi < 0:
				continue
			var fp: Dictionary = _panels[fi]
			var bp: Dictionary = _panels[bi]
			var f_pref := (hips_left * (sgn * 0.86) + hips_fwd * 0.48).normalized() if is_open_front else (hips_fwd * 0.88 + hips_left * (sgn * 0.40)).normalized()
			var b_pref := (-hips_fwd * 0.88 + hips_left * (sgn * 0.42)).normalized()
			for stier in [["mid_pos", _side_rest_sep_mid * 1.44, 0.22, 1.02], ["hem_pos", _side_rest_sep_hem * 1.48, 0.24, 1.05]]:
				var skey: String = str(stier[0])
				var max_s: float = float(stier[1])
				var sh_vec: Vector3 = (bp[skey] as Vector3) - (fp[skey] as Vector3)
				var sh_d := sh_vec.length()
				if sh_d > max_s and sh_d > 0.001:
					var scorr := (sh_vec / sh_d) * ((sh_d - max_s) * float(stier[2]))
					fp[skey] = _push_point_out_of_body((fp[skey] as Vector3) + scorr, body_capsules, float(stier[3]), f_pref)
					bp[skey] = _push_point_out_of_body((bp[skey] as Vector3) - scorr, body_capsules, float(stier[3]), b_pref)
					if _eff_wall_active:
						fp[skey] = _push_out_of_wall_plane(fp[skey] as Vector3, _eff_wall_pos, _eff_wall_normal, WALL_PLANE_CLEARANCE + 0.02)
						bp[skey] = _push_out_of_wall_plane(bp[skey] as Vector3, _eff_wall_pos, _eff_wall_normal, WALL_PLANE_CLEARANCE + 0.02)
			_panels[fi] = fp
			_panels[bi] = bp

	# Measure post-solve minimum capsule & wall-plane clearance across all 3 dynamic particles per panel for telemetry.
	var min_clr := 99.0
	var min_wall_d := 99.0
	for p in _panels:
		for pt: Vector3 in [p["upper_pos"], p["mid_pos"], p["hem_pos"]]:
			for cap in body_capsules:
				var sd := _signed_dist_to_capsule(pt, cap["a"], cap["b"], cap["r"])
				if sd < min_clr:
					min_clr = sd
			if _eff_wall_active:
				var wd := (pt - _eff_wall_pos).dot(_eff_wall_normal)
				if wd < min_wall_d:
					min_wall_d = wd
	_min_capsule_clearance = min_clr if min_clr < 50.0 else 0.05
	_min_wall_plane_dist = min_wall_d if _eff_wall_active else 99.0

	# Apply final bone rotations & extract live cubic S-curve bends (u_mid_bend_* + u_bend_*) for Layer 2 shaders!
	for i in _panels.size():
		var p: Dictionary = _panels[i]
		var head_world: Vector3 = anchors[i]
		var rest_basis_world: Basis = rest_bases[i]
		var upper_pos: Vector3 = p["upper_pos"]
		var mid_pos: Vector3 = p["mid_pos"]
		var hem_pos: Vector3 = p["hem_pos"]
		var up_vec := upper_pos - head_world
		var up_dir := up_vec.normalized() if up_vec.length_squared() > 0.00001 else rest_dirs[i]

		var desired_local := (rest_basis_world.inverse() * up_dir).normalized()
		var swing := _quat_from_to(Vector3.UP, desired_local)
		var rest_rot: Quaternion = p["rest_rot"]
		var final_rot := (rest_rot * swing).normalized()
		if final_rot.is_finite():
			skel.set_bone_pose_rotation(int(p["idx"]), final_rot)

		# Trailing hem bend + cubic mid-arch residual bend = authentic traveling S-curves without corner over-stretch!
		var linear_mid_world := head_world + up_dir * (len_seg1 + len_seg2)
		var linear_hem_world := head_world + up_dir * panel_len
		var bend_world := hem_pos - linear_hem_world
		var mid_raw_world := mid_pos - linear_mid_world
		var mid_residual_world := (mid_raw_world - bend_world * 0.38) * 0.85
		if _eff_wall_active:
			var projected_hem := linear_hem_world + bend_world
			var pushed_hem := _push_out_of_wall_plane(projected_hem, _eff_wall_pos, _eff_wall_normal, WALL_PLANE_CLEARANCE + 0.02)
			bend_world = pushed_hem - linear_hem_world
			var projected_mid := linear_mid_world + mid_raw_world
			var pushed_mid := _push_out_of_wall_plane(projected_mid, _eff_wall_pos, _eff_wall_normal, WALL_PLANE_CLEARANCE + 0.01)
			mid_residual_world = ((pushed_mid - linear_mid_world) - bend_world * 0.38) * 0.85
		var bend_local := (inv_skel_basis * bend_world).limit_length(max_bend_m)
		if not bend_local.is_finite():
			bend_local = Vector3.ZERO
		var mid_bend_local := (inv_skel_basis * mid_residual_world).limit_length(max_bend_m * 0.42)
		if not mid_bend_local.is_finite():
			mid_bend_local = Vector3.ZERO
		p["bend_local"] = bend_local
		p["mid_bend_local"] = mid_bend_local
		var defl := float(p["deflection_deg"])
		if defl > peak_defl:
			peak_defl = defl
		var bmag := bend_local.length()
		if bmag > peak_bend:
			peak_bend = bmag
		var mbmag := mid_bend_local.length()
		if mbmag > peak_mid_bend:
			peak_mid_bend = mbmag
		_panels[i] = p

	_max_deflection_deg = peak_defl
	_max_bend_mag = peak_bend
	_max_mid_bend_mag = peak_mid_bend

	# v2.2.0 A4: Measure peak robe panel velocity & trigger Phase 1C AudioManager.play_robe_whoosh on dynamic spikes!
	var peak_panel_v := 0.0
	var safe_inv_dt := 1.0 / maxf(dt, 0.004)
	for p in _panels:
		var h_cur: Vector3 = p["hem_pos"]
		var h_prv: Vector3 = p["hem_prev"]
		var v_hem := (h_cur - h_prv).length() * safe_inv_dt
		if v_hem > peak_panel_v:
			peak_panel_v = v_hem
	_peak_panel_speed_mps = lerpf(_peak_panel_speed_mps, peak_panel_v, minf(1.0, dt * 16.0))
	if peak_panel_v >= ROBE_WHOOSH_MIN_SPEED_MPS and owner_body != null and is_instance_valid(owner_body):
		var whoosh_k := clampf((peak_panel_v - 3.0) / 8.5, 0.0, 1.0)
		if whoosh_k >= 0.12:
			_whoosh_trigger_count += 1
			var am: Node = get_node_or_null("/root/AudioManager")
			if am != null and am.has_method("play_robe_whoosh"):
				am.call("play_robe_whoosh", hips_world, whoosh_k)

	# Simulate wide Episode III outer-robe hanging bell-sleeves (2 lightweight world-space pendulums).
	_step_sleeve_pendulums(skel, skel_xf, inv_skel_basis, wind_total, dt)
	_update_shader_uniforms(skel, skel_xf, inv_skel_basis, hips_global, floor_y, dt)


func _step_sleeve_pendulums(skel: Skeleton3D, skel_xf: Transform3D, inv_skel_basis: Basis, wind_total: Vector3, dt: float) -> void:
	if not wear_robe or (body_id != "male" and body_id != "female"):
		_sleeve_l["lag_local"] = Vector3.ZERO
		_sleeve_r["lag_local"] = Vector3.ZERO
		_sleeve_lag_mag = 0.0
		return
	var lag_l := _step_one_sleeve(skel, skel_xf, inv_skel_basis, int(_arm_indices["l_fore"]), int(_arm_indices["l_hand"]), _sleeve_l, wind_total, dt)
	var lag_r := _step_one_sleeve(skel, skel_xf, inv_skel_basis, int(_arm_indices["r_fore"]), int(_arm_indices["r_hand"]), _sleeve_r, wind_total, dt)
	_sleeve_lag_mag = maxf(lag_l.length(), lag_r.length())


func _step_one_sleeve(skel: Skeleton3D, skel_xf: Transform3D, inv_skel_basis: Basis, fore_idx: int, hand_idx: int, st: Dictionary, wind_total: Vector3, dt: float) -> Vector3:
	if fore_idx < 0:
		st["lag_local"] = Vector3.ZERO
		return Vector3.ZERO
	var fore_p := skel_xf * skel.get_bone_global_pose(fore_idx).origin
	var anchor := fore_p
	if hand_idx >= 0:
		var hand_p := skel_xf * skel.get_bone_global_pose(hand_idx).origin
		anchor = fore_p.lerp(hand_p, 0.58)
	var rest_tip := anchor + Vector3.DOWN * SLEEVE_PENDULUM_LEN
	var cur: Vector3 = st["pos"]
	var prev: Vector3 = st["prev_pos"]
	var last_anchor: Vector3 = st["last_anchor"]
	if cur.distance_to(anchor) > 1.2 or not cur.is_finite():
		st["pos"] = rest_tip
		st["prev_pos"] = rest_tip
		st["last_anchor"] = anchor
		st["lag_local"] = Vector3.ZERO
		return Vector3.ZERO
	var arm_vel := ((anchor - last_anchor) / dt).limit_length(20.0)
	var damp := clampf(1.0 - 5.4 * dt, 0.72, 0.96)
	var accel := GRAVITY + (rest_tip - cur) * 22.0 + (wind_total * 0.62 - arm_vel * 0.95) * 1.0
	var nxt := cur + (cur - prev) * damp + accel * (dt * dt)
	var d := nxt - anchor
	if d.length_squared() < 0.00001 or not d.is_finite():
		d = Vector3.DOWN * SLEEVE_PENDULUM_LEN
	nxt = anchor + d.normalized() * SLEEVE_PENDULUM_LEN
	if _eff_wall_active:
		nxt = _push_out_of_wall_plane(nxt, _eff_wall_pos, _eff_wall_normal, WALL_PLANE_CLEARANCE)
	st["prev_pos"] = cur
	st["pos"] = nxt
	st["last_anchor"] = anchor
	var lag_world := nxt - rest_tip
	var lag_local := (inv_skel_basis * lag_world).limit_length(SLEEVE_MAX_LAG_M)
	if not lag_local.is_finite():
		lag_local = Vector3.ZERO
	st["lag_local"] = lag_local
	return lag_local


func _snap_particles(skel: Skeleton3D, skel_xf: Transform3D) -> void:
	var panel_len := float(_preset["panel_len"])
	var len_seg1 := panel_len * 0.34
	var len_seg12 := panel_len * 0.68
	for i in _panels.size():
		var p: Dictionary = _panels[i]
		var parent_idx := int(p["parent_idx"])
		var parent_global := skel.get_bone_global_pose(parent_idx) if parent_idx >= 0 else Transform3D.IDENTITY
		var rest_xf: Transform3D = p["rest_xf"]
		var head_world := skel_xf * (parent_global * rest_xf.origin)
		var rest_basis_world := (skel_xf.basis * (parent_global.basis * rest_xf.basis)).orthonormalized()
		var rdir := rest_basis_world.y.normalized()
		var up_pt := head_world + rdir * len_seg1
		var mid := head_world + rdir * len_seg12
		var hem := head_world + rdir * panel_len
		p["upper_pos"] = up_pt
		p["upper_prev"] = up_pt
		p["mid_pos"] = mid
		p["mid_prev"] = mid
		p["hem_pos"] = hem
		p["hem_prev"] = hem
		p["mid_bend_local"] = Vector3.ZERO
		p["bend_local"] = Vector3.ZERO
		p["deflection_deg"] = 0.0
		_panels[i] = p
	if _back_l_i >= 0 and _back_r_i >= 0:
		_back_rest_sep_upper = maxf((_panels[_back_l_i]["upper_pos"] as Vector3).distance_to(_panels[_back_r_i]["upper_pos"] as Vector3), 0.16)
		_back_rest_sep_mid = maxf((_panels[_back_l_i]["mid_pos"] as Vector3).distance_to(_panels[_back_r_i]["mid_pos"] as Vector3), 0.18)
		_back_rest_sep_hem = maxf((_panels[_back_l_i]["hem_pos"] as Vector3).distance_to(_panels[_back_r_i]["hem_pos"] as Vector3), 0.22)
	if _front_l_i >= 0 and _back_l_i >= 0:
		_side_rest_sep_mid = maxf((_panels[_front_l_i]["mid_pos"] as Vector3).distance_to(_panels[_back_l_i]["mid_pos"] as Vector3), 0.20)
		_side_rest_sep_hem = maxf((_panels[_front_l_i]["hem_pos"] as Vector3).distance_to(_panels[_back_l_i]["hem_pos"] as Vector3), 0.24)
	_snap_one_sleeve(skel, skel_xf, int(_arm_indices["l_fore"]), int(_arm_indices["l_hand"]), _sleeve_l)
	_snap_one_sleeve(skel, skel_xf, int(_arm_indices["r_fore"]), int(_arm_indices["r_hand"]), _sleeve_r)


func _enforce_all_panels_clearance(body_capsules: Array[Dictionary], floor_y: float) -> void:
	var skel_left := Vector3.RIGHT
	if _skeleton != null and is_instance_valid(_skeleton) and _hips_idx >= 0:
		skel_left = (_skeleton.global_transform.basis * _skeleton.get_bone_global_pose(_hips_idx).basis.x).normalized()
	for i in _panels.size():
		var p: Dictionary = _panels[i]
		var up_pt: Vector3 = _push_panel_with_edges_out_of_body(p["upper_pos"], skel_left, PANEL_EDGE_HALF_WIDTH_UPPER, body_capsules, 1.00, Vector3.ZERO)
		var mid: Vector3 = _push_panel_with_edges_out_of_body(p["mid_pos"], skel_left, PANEL_EDGE_HALF_WIDTH_MID, body_capsules, 1.02, Vector3.ZERO)
		var hem: Vector3 = _push_panel_with_edges_out_of_body(p["hem_pos"], skel_left, PANEL_EDGE_HALF_WIDTH_HEM, body_capsules, 1.05, Vector3.ZERO)
		if _eff_wall_active:
			up_pt = _push_out_of_wall_plane(up_pt, _eff_wall_pos, _eff_wall_normal, WALL_PLANE_CLEARANCE)
			mid = _push_out_of_wall_plane(mid, _eff_wall_pos, _eff_wall_normal, WALL_PLANE_CLEARANCE + 0.01)
			hem = _push_out_of_wall_plane(hem, _eff_wall_pos, _eff_wall_normal, WALL_PLANE_CLEARANCE + 0.02)
		if up_pt.y < floor_y + FLOOR_CLEARANCE + 0.12:
			up_pt.y = floor_y + FLOOR_CLEARANCE + 0.12
		if mid.y < floor_y + FLOOR_CLEARANCE + 0.06:
			mid.y = floor_y + FLOOR_CLEARANCE + 0.06
		if hem.y < floor_y + FLOOR_CLEARANCE:
			hem.y = floor_y + FLOOR_CLEARANCE
		p["upper_pos"] = up_pt
		p["upper_prev"] = up_pt
		p["mid_pos"] = mid
		p["mid_prev"] = mid
		p["hem_pos"] = hem
		p["hem_prev"] = hem
		_panels[i] = p


func _snap_one_sleeve(skel: Skeleton3D, skel_xf: Transform3D, fore_idx: int, hand_idx: int, st: Dictionary) -> void:
	if fore_idx < 0:
		st["lag_local"] = Vector3.ZERO
		return
	var fore_p := skel_xf * skel.get_bone_global_pose(fore_idx).origin
	var anchor := fore_p
	if hand_idx >= 0:
		anchor = fore_p.lerp(skel_xf * skel.get_bone_global_pose(hand_idx).origin, 0.58)
	var rest_tip := anchor + Vector3.DOWN * SLEEVE_PENDULUM_LEN
	st["pos"] = rest_tip
	st["prev_pos"] = rest_tip
	st["last_anchor"] = anchor
	st["lag_local"] = Vector3.ZERO


func _sample_floor_y(hips_world: Vector3, dt: float) -> float:
	var is_ragdolling := false
	if owner_body != null and is_instance_valid(owner_body):
		is_ragdolling = owner_body.has_method("is_ragdoll_active") and owner_body.call("is_ragdoll_active") == true
		# Only shortcut to owner_body.global_position.y when truly grounded on a floor; when airborne
		# (Force Jump, Double-Jump, Wall-Run, Air Dash, Plunge Slam), raycast down ~12 m so robes trail
		# naturally below the Jedi's boots instead of bunching on an invisible mid-air shelf!
		if not is_ragdolling and owner_body is CharacterBody3D and (owner_body as CharacterBody3D).is_on_floor():
			_cached_floor_y = owner_body.global_position.y
			_was_airborne_floor = false
			_floor_ray_cd = 0.0
			return _cached_floor_y
	if not _was_airborne_floor:
		_was_airborne_floor = true
		_floor_ray_cd = 0.0
	_floor_ray_cd -= dt
	if _floor_ray_cd <= 0.0 and is_inside_tree():
		_floor_ray_cd = 0.06
		var world := get_world_3d()
		if world != null and world.direct_space_state != null:
			if _floor_ray_q == null:
				_floor_ray_q = PhysicsRayQueryParameters3D.new()
				_floor_ray_q.collision_mask = WORLD_FLOOR_MASK
				_floor_ray_q.collide_with_areas = false
				_floor_ray_q.collide_with_bodies = true
			_floor_ray_q.from = hips_world + Vector3.UP * 0.25
			_floor_ray_q.to = hips_world + Vector3.DOWN * AIRBORNE_FLOOR_RAY_DEPTH
			if is_instance_valid(owner_body) and owner_body is CollisionObject3D:
				_floor_ray_q.exclude = [(owner_body as CollisionObject3D).get_rid()]
			else:
				_floor_ray_q.exclude = []
			var hit := world.direct_space_state.intersect_ray(_floor_ray_q)
			if not hit.is_empty():
				_cached_floor_y = float((hit["position"] as Vector3).y)
				return _cached_floor_y
		_cached_floor_y = hips_world.y - (1.05 if is_ragdolling else AIRBORNE_FLOOR_RAY_DEPTH)
	return _cached_floor_y


static func _push_out_of_wall_plane(point: Vector3, wall_pos: Vector3, wall_normal: Vector3, clearance: float = WALL_PLANE_CLEARANCE) -> Vector3:
	var signed_d := (point - wall_pos).dot(wall_normal)
	if signed_d < clearance:
		return point + wall_normal * (clearance - signed_d)
	return point


func _gather_body_capsules(skel: Skeleton3D, skel_xf: Transform3D) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var thigh_r := float(_preset.get("thigh_r", THIGH_RADIUS))
	var shin_r := float(_preset.get("shin_r", SHIN_RADIUS))
	var pelvis_r := float(_preset.get("pelvis_r", PELVIS_RADIUS))
	var knee_r := maxf(thigh_r, shin_r) * KNEE_CAPSULE_RADIUS_MULT
	var hips_fwd_world := (skel_xf.basis * skel.get_bone_global_pose(_hips_idx).basis.z).normalized() if _hips_idx >= 0 else Vector3.FORWARD
	if _hips_idx >= 0:
		var hp := skel.get_bone_global_pose(_hips_idx).origin
		var sp := skel.get_bone_global_pose(_spine_idx).origin if _spine_idx >= 0 else (hp + Vector3(0.0, 0.12, 0.0))
		out.append({"a": skel_xf * (hp - Vector3(0.0, 0.08, 0.0)), "b": skel_xf * sp, "r": pelvis_r})
	var l_up := int(_leg_indices["l_up"])
	var l_leg := int(_leg_indices["l_leg"])
	var l_foot := int(_leg_indices["l_foot"])
	var r_up := int(_leg_indices["r_up"])
	var r_leg := int(_leg_indices["r_leg"])
	var r_foot := int(_leg_indices["r_foot"])
	if l_up >= 0 and l_leg >= 0:
		out.append({"a": skel_xf * skel.get_bone_global_pose(l_up).origin, "b": skel_xf * skel.get_bone_global_pose(l_leg).origin, "r": thigh_r})
	if l_leg >= 0 and l_foot >= 0:
		out.append({"a": skel_xf * skel.get_bone_global_pose(l_leg).origin, "b": skel_xf * skel.get_bone_global_pose(l_foot).origin, "r": shin_r})
	# v2.2.0 A4: Dedicated Left/Right Knee capsules preventing knee-poke during wide lunges, kicks & dodges!
	if l_leg >= 0:
		var lk_w := skel_xf * skel.get_bone_global_pose(l_leg).origin
		out.append({"a": lk_w - Vector3.UP * 0.03 + hips_fwd_world * 0.025, "b": lk_w + Vector3.UP * 0.03 + hips_fwd_world * 0.025, "r": knee_r})
	if r_up >= 0 and r_leg >= 0:
		out.append({"a": skel_xf * skel.get_bone_global_pose(r_up).origin, "b": skel_xf * skel.get_bone_global_pose(r_leg).origin, "r": thigh_r})
	if r_leg >= 0 and r_foot >= 0:
		out.append({"a": skel_xf * skel.get_bone_global_pose(r_leg).origin, "b": skel_xf * skel.get_bone_global_pose(r_foot).origin, "r": shin_r})
	if r_leg >= 0:
		var rk_w := skel_xf * skel.get_bone_global_pose(r_leg).origin
		out.append({"a": rk_w - Vector3.UP * 0.03 + hips_fwd_world * 0.025, "b": rk_w + Vector3.UP * 0.03 + hips_fwd_world * 0.025, "r": knee_r})
	_last_body_capsule_count = out.size()
	return out


static func _signed_dist_to_capsule(point: Vector3, a: Vector3, b: Vector3, radius: float) -> float:
	var ab := b - a
	var ab_len_sq := ab.length_squared()
	var closest := a
	if ab_len_sq > 0.00001:
		var t := clampf((point - a).dot(ab) / ab_len_sq, 0.0, 1.0)
		closest = a + ab * t
	return point.distance_to(closest) - radius


static func _push_out_of_capsule(point: Vector3, a: Vector3, b: Vector3, radius: float, pref_dir: Vector3 = Vector3.ZERO) -> Vector3:
	var ab := b - a
	var ab_len_sq := ab.length_squared()
	var closest := a
	if ab_len_sq > 0.00001:
		var t := clampf((point - a).dot(ab) / ab_len_sq, 0.0, 1.0)
		closest = a + ab * t
	var diff := point - closest
	var dist := diff.length()
	if dist < radius:
		var dir := (diff / dist) if dist > 0.0001 else (pref_dir if pref_dir.length_squared() > 0.01 else Vector3.FORWARD)
		if pref_dir.length_squared() > 0.01:
			var align := dir.dot(pref_dir)
			if align < 0.20:
				var steer := clampf((0.20 - align) * 0.80, 0.0, 0.85)
				var blended := dir + pref_dir * (steer * 1.5)
				dir = blended.normalized() if blended.length_squared() > 0.0001 else pref_dir
		return closest + dir * radius
	return point


static func _push_point_out_of_body(point: Vector3, capsules: Array[Dictionary], r_scale: float, pref_dir: Vector3) -> Vector3:
	var p := point
	for _pass in 2:
		for cap in capsules:
			p = _push_out_of_capsule(p, cap["a"], cap["b"], float(cap["r"]) * r_scale, pref_dir)
	return p


## v2.2.0 A4: Lateral edge collision sampling per robe panel — tests center + left/right fabric edges
## against body & knee capsules so wide lunges, kicks & dodges never clip thighs/knees through robe edges!
static func _push_panel_with_edges_out_of_body(
	center_pt: Vector3,
	tangent_dir: Vector3,
	half_width: float,
	capsules: Array[Dictionary],
	r_scale: float,
	pref_dir: Vector3
) -> Vector3:
	var p := _push_point_out_of_body(center_pt, capsules, r_scale, pref_dir)
	if half_width <= 0.005 or tangent_dir.length_squared() < 0.0001:
		return p
	var t_dir := tangent_dir.normalized()
	var edge_off := t_dir * half_width
	var left_pt := p + edge_off
	var right_pt := p - edge_off
	var left_out := _push_point_out_of_body(left_pt, capsules, r_scale * 0.94, pref_dir)
	var right_out := _push_point_out_of_body(right_pt, capsules, r_scale * 0.94, pref_dir)
	var corr_l := left_out - left_pt
	var corr_r := right_out - right_pt
	var edge_corr := Vector3.ZERO
	if corr_l.length_squared() > 0.000001 and corr_r.length_squared() > 0.000001:
		edge_corr = (corr_l + corr_r) * 0.65
	elif corr_l.length_squared() > 0.000001:
		edge_corr = corr_l * 0.85
	elif corr_r.length_squared() > 0.000001:
		edge_corr = corr_r * 0.85
	if edge_corr.length_squared() > 0.000001:
		p = _push_point_out_of_body(p + edge_corr, capsules, r_scale, pref_dir)
	return p


func get_collision_capsule_count() -> int:
	return _last_body_capsule_count


func has_edge_collision_sampling() -> bool:
	return true


func get_cloth_v220_telemetry() -> Dictionary:
	return {
		"capsule_count": _last_body_capsule_count,
		"edge_sampling": true,
		"peak_panel_speed_mps": _peak_panel_speed_mps,
		"whoosh_trigger_count": _whoosh_trigger_count,
	}


static func _quat_from_to(from_v: Vector3, to_v: Vector3) -> Quaternion:
	var a := from_v.normalized()
	var b := to_v.normalized()
	var d := clampf(a.dot(b), -1.0, 1.0)
	if d > 0.99999:
		return Quaternion.IDENTITY
	if d < -0.99999:
		var ortho := a.cross(Vector3.RIGHT)
		if ortho.length_squared() < 0.0001:
			ortho = a.cross(Vector3.FORWARD)
		return Quaternion(ortho.normalized(), PI)
	return Quaternion(a, b)


func _update_shader_uniforms(skel: Skeleton3D, skel_xf: Transform3D, inv_basis: Basis, hips_global: Transform3D, floor_y_world: float, dt: float) -> void:
	if _cloth_materials.is_empty():
		return
	var local_vel := (inv_basis * _hips_vel_smooth).limit_length(16.0)
	var local_accel := (inv_basis * _hips_accel_smooth).limit_length(22.0)
	var wall_gust_bias := _eff_wall_normal * 6.5 if _eff_wall_active else Vector3.ZERO
	var local_gust := (inv_basis * (_gust_vel + _saber_wake_smooth * 0.85 + wall_gust_bias)).limit_length(20.0)
	var speed := _hips_vel_smooth.length() + _gust_vel.length() * 0.65 + _saber_wake_smooth.length() * 0.55
	var amp := clampf(0.013 + speed * 0.0062, 0.013, 0.072)
	_cloth_phase += dt * (1.28 + clampf(speed * 0.28, 0.0, 3.8))

	var mid_bend_bl: Vector3 = _panels[_back_l_i]["mid_bend_local"] if _back_l_i >= 0 else Vector3.ZERO
	var mid_bend_br: Vector3 = _panels[_back_r_i]["mid_bend_local"] if _back_r_i >= 0 else Vector3.ZERO
	var mid_bend_fl: Vector3 = _panels[_front_l_i]["mid_bend_local"] if _front_l_i >= 0 else Vector3.ZERO
	var mid_bend_fr: Vector3 = _panels[_front_r_i]["mid_bend_local"] if _front_r_i >= 0 else Vector3.ZERO
	var bend_bl: Vector3 = _panels[_back_l_i]["bend_local"] if _back_l_i >= 0 else Vector3.ZERO
	var bend_br: Vector3 = _panels[_back_r_i]["bend_local"] if _back_r_i >= 0 else Vector3.ZERO
	var bend_fl: Vector3 = _panels[_front_l_i]["bend_local"] if _front_l_i >= 0 else Vector3.ZERO
	var bend_fr: Vector3 = _panels[_front_r_i]["bend_local"] if _front_r_i >= 0 else Vector3.ZERO
	var sleeve_l_lag: Vector3 = _sleeve_l["lag_local"]
	var sleeve_r_lag: Vector3 = _sleeve_r["lag_local"]
	var spin_norm := clampf((_hips_ang_smooth + absf(_saber_swirl_smooth) * 0.45) * float(_preset["spin_flare"]) * 0.075, 0.0, 0.24)
	var eff_updraft := clampf(_updraft_smooth + _landing_bloom_smooth * 0.52, 0.0, 1.15)
	var hips_origin_local := hips_global.origin
	var hips_left_local := hips_global.basis.x
	hips_left_local.y = 0.0
	hips_left_local = hips_left_local.normalized() if hips_left_local.length_squared() > 0.0001 else Vector3.RIGHT
	var hips_fwd_local := hips_global.basis.z
	hips_fwd_local.y = 0.0
	hips_fwd_local = hips_fwd_local.normalized() if hips_fwd_local.length_squared() > 0.0001 else Vector3.FORWARD

	# Compute live skeleton-local anatomical capsule + knee sphere endpoints for per-vertex GPU zero-clip push-out!
	var thigh_r := float(_preset.get("thigh_r", THIGH_RADIUS))
	var shin_r := float(_preset.get("shin_r", SHIN_RADIUS))
	var knee_r := maxf(thigh_r, shin_r) * KNEE_CAPSULE_RADIUS_MULT
	var pelvis_r := float(_preset.get("pelvis_r", PELVIS_RADIUS))
	var chest_r := float(_preset.get("chest_r", CHEST_RADIUS))

	var cap_pelvis_a := Vector4(hips_origin_local.x, hips_origin_local.y - 0.08, hips_origin_local.z, pelvis_r)
	var cap_pelvis_b := skel.get_bone_global_pose(_spine_idx).origin if _spine_idx >= 0 else (hips_origin_local + Vector3(0.0, 0.12, 0.0))
	var cap_chest_a := Vector4(cap_pelvis_b.x, cap_pelvis_b.y, cap_pelvis_b.z, chest_r)
	var cap_chest_b := skel.get_bone_global_pose(_spine2_idx).origin if _spine2_idx >= 0 else (cap_pelvis_b + Vector3(0.0, 0.26, 0.0))

	var cap_lu_a := Vector4(0.0, 0.0, 0.0, 0.0)
	var cap_lu_b := Vector3.ZERO
	var cap_ru_a := Vector4(0.0, 0.0, 0.0, 0.0)
	var cap_ru_b := Vector3.ZERO
	var cap_ll_a := Vector4(0.0, 0.0, 0.0, 0.0)
	var cap_ll_b := Vector3.ZERO
	var cap_rl_a := Vector4(0.0, 0.0, 0.0, 0.0)
	var cap_rl_b := Vector3.ZERO
	var cap_lknee := Vector4(0.0, 0.0, 0.0, 0.0)
	var cap_rknee := Vector4(0.0, 0.0, 0.0, 0.0)

	var l_up := int(_leg_indices["l_up"])
	var l_leg := int(_leg_indices["l_leg"])
	var l_foot := int(_leg_indices["l_foot"])
	var r_up := int(_leg_indices["r_up"])
	var r_leg := int(_leg_indices["r_leg"])
	var r_foot := int(_leg_indices["r_foot"])

	if l_up >= 0 and l_leg >= 0:
		var a := skel.get_bone_global_pose(l_up).origin
		var b := skel.get_bone_global_pose(l_leg).origin
		cap_lu_a = Vector4(a.x, a.y, a.z, thigh_r)
		cap_lu_b = b
	if r_up >= 0 and r_leg >= 0:
		var a := skel.get_bone_global_pose(r_up).origin
		var b := skel.get_bone_global_pose(r_leg).origin
		cap_ru_a = Vector4(a.x, a.y, a.z, thigh_r)
		cap_ru_b = b
	if l_leg >= 0 and l_foot >= 0:
		var a := skel.get_bone_global_pose(l_leg).origin
		var b := skel.get_bone_global_pose(l_foot).origin
		cap_ll_a = Vector4(a.x, a.y, a.z, shin_r)
		cap_ll_b = b
	if l_leg >= 0:
		var lk := skel.get_bone_global_pose(l_leg).origin + hips_fwd_local * 0.025
		cap_lknee = Vector4(lk.x, lk.y, lk.z, knee_r)
	if r_leg >= 0 and r_foot >= 0:
		var a := skel.get_bone_global_pose(r_leg).origin
		var b := skel.get_bone_global_pose(r_foot).origin
		cap_rl_a = Vector4(a.x, a.y, a.z, shin_r)
		cap_rl_b = b
	if r_leg >= 0:
		var rk := skel.get_bone_global_pose(r_leg).origin + hips_fwd_local * 0.025
		cap_rknee = Vector4(rk.x, rk.y, rk.z, knee_r)

	var skel_inv := skel_xf.affine_inverse()
	var floor_local_y := (skel_inv * Vector3(skel_xf.origin.x, floor_y_world + 0.04, skel_xf.origin.z)).y
	var wall_plane_active_f := 1.0 if _eff_wall_active else 0.0
	var wall_plane_local := Vector4(1.0, 0.0, 0.0, -99.0)
	if _eff_wall_active:
		var wn_loc := (inv_basis * _eff_wall_normal).normalized()
		var wp_loc := skel_inv * _eff_wall_pos
		if wn_loc.is_finite() and wp_loc.is_finite() and wn_loc.length_squared() > 0.0001:
			wall_plane_local = Vector4(wn_loc.x, wn_loc.y, wn_loc.z, wp_loc.dot(wn_loc))
	var wind_flow := -local_vel + local_gust
	var wind_dir_local := wind_flow.normalized() if wind_flow.length_squared() > 0.01 else Vector3(0.0, 0.0, -1.0)

	for smat in _cloth_materials:
		if smat == null or not is_instance_valid(smat):
			continue
		smat.set_shader_parameter("u_cloth_local_vel", local_vel)
		smat.set_shader_parameter("u_cloth_accel_local", local_accel)
		smat.set_shader_parameter("u_cloth_gust", local_gust)
		smat.set_shader_parameter("u_wind_dir_local", wind_dir_local)
		smat.set_shader_parameter("u_cloth_flutter_amp", amp)
		smat.set_shader_parameter("u_cloth_time", _cloth_phase + _rng_seed * 0.1)
		smat.set_shader_parameter("u_mid_bend_back_l", mid_bend_bl)
		smat.set_shader_parameter("u_mid_bend_back_r", mid_bend_br)
		smat.set_shader_parameter("u_mid_bend_front_l", mid_bend_fl)
		smat.set_shader_parameter("u_mid_bend_front_r", mid_bend_fr)
		smat.set_shader_parameter("u_bend_back_l", bend_bl)
		smat.set_shader_parameter("u_bend_back_r", bend_br)
		smat.set_shader_parameter("u_bend_front_l", bend_fl)
		smat.set_shader_parameter("u_bend_front_r", bend_fr)
		smat.set_shader_parameter("u_hem_wetness", _hem_wetness)
		smat.set_shader_parameter("u_soot_amount", _soot_amount)
		smat.set_shader_parameter("u_sleeve_lag_l", sleeve_l_lag)
		smat.set_shader_parameter("u_sleeve_lag_r", sleeve_r_lag)
		smat.set_shader_parameter("u_updraft", eff_updraft)
		smat.set_shader_parameter("u_spin_flare", spin_norm)
		smat.set_shader_parameter("u_hips_origin_local", hips_origin_local)
		smat.set_shader_parameter("u_hips_left_local", hips_left_local)
		smat.set_shader_parameter("u_hips_fwd_local", hips_fwd_local)
		smat.set_shader_parameter("u_floor_local_y", floor_local_y)
		smat.set_shader_parameter("u_wall_plane_active", wall_plane_active_f)
		smat.set_shader_parameter("u_wall_plane", wall_plane_local)
		smat.set_shader_parameter("u_cap_pelvis_a", cap_pelvis_a)
		smat.set_shader_parameter("u_cap_pelvis_b", cap_pelvis_b)
		smat.set_shader_parameter("u_cap_chest_a", cap_chest_a)
		smat.set_shader_parameter("u_cap_chest_b", cap_chest_b)
		smat.set_shader_parameter("u_cap_lu_a", cap_lu_a)
		smat.set_shader_parameter("u_cap_lu_b", cap_lu_b)
		smat.set_shader_parameter("u_cap_ru_a", cap_ru_a)
		smat.set_shader_parameter("u_cap_ru_b", cap_ru_b)
		smat.set_shader_parameter("u_cap_ll_a", cap_ll_a)
		smat.set_shader_parameter("u_cap_ll_b", cap_ll_b)
		smat.set_shader_parameter("u_cap_rl_a", cap_rl_a)
		smat.set_shader_parameter("u_cap_rl_b", cap_rl_b)
		smat.set_shader_parameter("u_cap_lknee", cap_lknee)
		smat.set_shader_parameter("u_cap_rknee", cap_rknee)


func set_weathering(hem_wetness: float, soot_amount: float) -> void:
	_hem_wetness = clampf(hem_wetness, 0.0, 1.0)
	_soot_amount = clampf(soot_amount, 0.0, 1.0)


func get_weathering() -> Dictionary:
	return {"wetness": _hem_wetness, "soot": _soot_amount}


func _is_open_outer_robe_surface(label: String) -> bool:
	for kw in OPEN_ROBE_SURFACE_KEYWORDS:
		if label.contains(kw):
			return true
	return false


func _is_stitched_trim_surface(label: String) -> bool:
	for kw in STITCHED_TRIM_KEYWORDS:
		if label.contains(kw):
			return true
	return false


func _is_pure_cloth_surface(label: String) -> bool:
	for ex in EXCLUDED_KEYWORDS:
		if label.contains(ex):
			return false
	for kw in CLOTH_SURFACE_KEYWORDS:
		if label.contains(kw):
			return true
	return false


func _surface_label(mi: MeshInstance3D, surface: int) -> String:
	var label := String(mi.name)
	var mat := mi.mesh.surface_get_material(surface)
	if mat != null:
		label += " " + mat.resource_name
	var arr := mi.mesh as ArrayMesh
	if arr != null:
		label += " " + arr.surface_get_name(surface)
	return label.to_lower()


func _collect_meshes(root: Node, out: Array[MeshInstance3D]) -> void:
	if not is_instance_valid(root):
		return
	if root is MeshInstance3D:
		out.append(root as MeshInstance3D)
	for child in root.get_children():
		_collect_meshes(child, out)
