class_name RobeClothModifier
extends SkeletonModifier3D
## Hybrid two-layer real-time Jedi robe cloth physics:
## - Layer 1 (SkeletonModifier3D): world-space Verlet simulation on the four canonical
##   robe bones (RobeFrontL, RobeFrontR, RobeBackL, RobeBackR) with gravity, linear
##   velocity drag, Hips centripetal spin flare, ambient Temple night draft, Force
##   shockwave gusts, leg-capsule collision, and floor clearance.
## - Layer 2 (Spatial shader): per-instance ShaderMaterial driving multi-octave hem
##   flutter on cloth surfaces while keeping shoulders/chest/belt/armor rigid.
##
## Always keep this modifier as the last child of Skeleton3D so robes drape over
## both live AnimationPlayer combat poses and active PhysicalBoneSimulator3D ragdolls.

const GROUP_NAME := "robe_cloth_modifiers"
const CLOTH_SHADER_PATH := "res://shaders/jedi_robe_cloth.gdshader"
const CLOTH_SHADER_BACKCULLED_PATH := "res://shaders/jedi_robe_cloth_backculled.gdshader"
const BASE_MAT_META_PREFIX := "o66_cloth_base_mat_"
const ROBE_BONES := ["RobeFrontL", "RobeFrontR", "RobeBackL", "RobeBackR"]

const OPEN_ROBE_SURFACE_KEYWORDS := [
	"outer rove", "outer_rove", "outer_robe", "outer robe",
	"jedi_outer_robe_wool", "jedi_sentinel_coat_wool",
]
const CLOTH_SURFACE_KEYWORDS := [
	"outer rove", "outer_rove", "outer_robe", "outer robe",
	"outer tunic", "outer_tunic", "tabard",
	"jedi_outer_robe_wool", "jedi_outer_tunic", "jedi_tabard",
	"jedi_sentinel_coat_wool", "jedi_sentinel_tunic_wool",
]
const EXCLUDED_KEYWORDS := [
	"skin", "face", "head", "eye", "hair", "hand", "teeth", "tongue", "lash", "brow", "beard",
	"metal", "leather", "boot", "belt", "buckle", "lekku", "montral", "horn", "mask", "glove",
	"trouser", "armored", "collar", "liner", "gunmetal", "gold", "pouch", "sole", "gear",
]

const PRESETS := {
	"male": {
		"panel_len": 0.72,
		"stiffness": 14.0,
		"damping": 4.6,
		"drag": 0.58,
		"spin_flare": 0.34,
		"max_angle_deg": 58.0,
		"shader_enabled": true,
		"waist_y": 0.95,
		"hem_y": 0.14,
	},
	"female": {
		"panel_len": 0.72,
		"stiffness": 14.0,
		"damping": 4.6,
		"drag": 0.58,
		"spin_flare": 0.34,
		"max_angle_deg": 58.0,
		"shader_enabled": true,
		"waist_y": 0.95,
		"hem_y": 0.14,
	},
	"sentinel": {
		"panel_len": 0.68,
		"stiffness": 16.5,
		"damping": 5.0,
		"drag": 0.52,
		"spin_flare": 0.30,
		"max_angle_deg": 52.0,
		"shader_enabled": true,
		"waist_y": 0.95,
		"hem_y": 0.28,
	},
	"armored": {
		"panel_len": 0.38,
		"stiffness": 26.0,
		"damping": 6.5,
		"drag": 0.32,
		"spin_flare": 0.22,
		"max_angle_deg": 36.0,
		"shader_enabled": false,
		"waist_y": 0.95,
		"hem_y": 0.64,
	},
	"tunic_only": {
		"panel_len": 0.42,
		"stiffness": 22.0,
		"damping": 5.8,
		"drag": 0.38,
		"spin_flare": 0.26,
		"max_angle_deg": 40.0,
		"shader_enabled": true,
		"waist_y": 0.96,
		"hem_y": 0.68,
	},
}

const GRAVITY := Vector3(0.0, -9.81, 0.0)
const THIGH_RADIUS := 0.13
const SHIN_RADIUS := 0.10
const FLOOR_CLEARANCE := 0.05
const TELEPORT_SNAP_DIST := 1.8
const WORLD_FLOOR_MASK := 1

var owner_body: Node3D = null
var body_id: String = "male"
var wear_robe: bool = true

var _preset: Dictionary = PRESETS["male"]
var _skeleton: Skeleton3D = null
var _hips_idx: int = -1
var _leg_indices := {
	"l_up": -1, "l_leg": -1, "l_foot": -1,
	"r_up": -1, "r_leg": -1, "r_foot": -1,
}
var _panels: Array[Dictionary] = []
var _cloth_materials: Array[ShaderMaterial] = []
var _cloth_mesh_count: int = 0
var _shader: Shader = null
var _shader_backculled: Shader = null

var _initialized: bool = false
var _last_hips_world: Vector3 = Vector3.ZERO
var _last_hips_fwd: Vector3 = Vector3.FORWARD
var _hips_vel_smooth: Vector3 = Vector3.ZERO
var _gust_vel: Vector3 = Vector3.ZERO
var _time: float = 0.0
var _cloth_phase: float = 0.0
var _max_deflection_deg: float = 0.0
var _floor_ray_cd: float = 0.0
var _cached_floor_y: float = 0.0
var _rng_seed: float = 0.0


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
	_panels.clear()

	if _skeleton == null:
		return

	# Always run last so robes drape over both AnimationPlayer poses and active ragdolls.
	if get_parent() == _skeleton:
		var last := _skeleton.get_child_count() - 1
		if get_index() != last:
			_skeleton.move_child(self, last)

	_hips_idx = _skeleton.find_bone("Hips")
	_leg_indices["l_up"] = _skeleton.find_bone("LeftUpLeg")
	_leg_indices["l_leg"] = _skeleton.find_bone("LeftLeg")
	_leg_indices["l_foot"] = _skeleton.find_bone("LeftFoot")
	_leg_indices["r_up"] = _skeleton.find_bone("RightUpLeg")
	_leg_indices["r_leg"] = _skeleton.find_bone("RightLeg")
	_leg_indices["r_foot"] = _skeleton.find_bone("RightFoot")

	for bname: String in ROBE_BONES:
		var idx := _skeleton.find_bone(bname)
		if idx < 0:
			continue
		var parent_idx := _skeleton.get_bone_parent(idx)
		var is_front: bool = bname.begins_with("RobeFront")
		var is_left: bool = bname.ends_with("L")
		var rest_xf := _skeleton.get_bone_rest(idx)
		var rest_rot := rest_xf.basis.get_rotation_quaternion().normalized()
		_panels.append({
			"name": bname,
			"idx": idx,
			"parent_idx": parent_idx,
			"is_front": is_front,
			"is_left": is_left,
			"rest_xf": rest_xf,
			"rest_rot": rest_rot,
			"pos": Vector3.ZERO,
			"prev_pos": Vector3.ZERO,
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
	var waist_y := float(_preset.get("waist_y", 0.95))
	var hem_y := float(_preset.get("hem_y", 0.14))

	if enable_shader:
		if _shader == null and ResourceLoader.exists(CLOTH_SHADER_PATH):
			_shader = load(CLOTH_SHADER_PATH) as Shader
		if _shader_backculled == null and ResourceLoader.exists(CLOTH_SHADER_BACKCULLED_PATH):
			_shader_backculled = load(CLOTH_SHADER_BACKCULLED_PATH) as Shader

	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(body_root, meshes)
	for mi in meshes:
		if mi.mesh == null:
			continue
		if not mi.visible:
			continue
		var slot := str(mi.get_meta("o66_appearance_part", "body"))
		if slot == "head" or slot == "hood":
			continue
		var mesh_bound := false
		for s in mi.mesh.get_surface_count():
			var label := _surface_label(mi, s)
			if not _is_pure_cloth_surface(label):
				continue
			var is_open_robe := _is_open_outer_robe_surface(label)
			var target_shader: Shader = _shader if is_open_robe else (_shader_backculled if _shader_backculled != null else _shader)
			if not enable_shader or target_shader == null:
				# Restore standard material if switching onto armored kama body (preserving CULL_DISABLED on open robes).
				if mi.has_meta(BASE_MAT_META_PREFIX + str(s)):
					var saved := mi.get_meta(BASE_MAT_META_PREFIX + str(s)) as Material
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
				src_std = mi.get_meta(BASE_MAT_META_PREFIX + str(s)) as BaseMaterial3D
			else:
				src_std = mi.mesh.surface_get_material(s) as BaseMaterial3D
			if src_std == null:
				continue
			# Never let glTF baked hem-weight COLOR_0 darken fallback StandardMaterial3D surfaces.
			src_std.vertex_color_use_as_albedo = false
			if is_open_robe:
				src_std.cull_mode = BaseMaterial3D.CULL_DISABLED
			mi.set_meta(BASE_MAT_META_PREFIX + str(s), src_std)

			var has_vcol: bool = (int(mi.mesh.surface_get_format(s)) & Mesh.ARRAY_FORMAT_COLOR) != 0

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
			mi.set_surface_override_material(s, smat)
			_cloth_materials.append(smat)
			mesh_bound = true
		if mesh_bound:
			_cloth_mesh_count += 1


## Adds a world-space Force or blast wind impulse to this robe.
func apply_wind_impulse(impulse_world: Vector3) -> void:
	if not impulse_world.is_finite():
		return
	_gust_vel = (_gust_vel + impulse_world).limit_length(24.0)


## Broadcasts a distance-attenuated Force shockwave gust to all active Jedi robes.
static func broadcast_force_gust(tree: SceneTree, origin: Vector3, direction: Vector3, strength: float, radius: float = 16.0) -> void:
	if tree == null or radius <= 0.01:
		return
	var dir := direction.normalized() if direction.length_squared() > 0.0001 else Vector3.FORWARD
	for node in tree.get_nodes_in_group(GROUP_NAME):
		var mod := node as RobeClothModifier
		if mod == null or not is_instance_valid(mod) or not mod.is_inside_tree():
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
		var push_dir := dir.lerp(radial, 0.35).normalized()
		mod.apply_wind_impulse(push_dir * strength * atten)


func get_tracked_bone_names() -> PackedStringArray:
	var out := PackedStringArray()
	for p in _panels:
		out.append(str(p["name"]))
	return out


func get_max_deflection_deg() -> float:
	return _max_deflection_deg


func get_cloth_mesh_count() -> int:
	return _cloth_mesh_count


func reset_simulation() -> void:
	_initialized = false
	_gust_vel = Vector3.ZERO
	_hips_vel_smooth = Vector3.ZERO
	_max_deflection_deg = 0.0


# ==============================================================================
# SIMULATION (SkeletonModifier3D callback)
# ==============================================================================

func _process_modification_with_delta(delta: float) -> void:
	var skel := get_skeleton()
	if skel == null:
		skel = _skeleton
	if skel == null or _panels.is_empty():
		return
	_skeleton = skel

	var dt := clampf(delta, 0.0, 0.05)
	if dt <= 0.00001:
		dt = 1.0 / 60.0
	_time += dt

	var skel_xf := skel.global_transform if skel.is_inside_tree() else Transform3D.IDENTITY
	var hips_global := skel.get_bone_global_pose(_hips_idx) if _hips_idx >= 0 else Transform3D.IDENTITY
	var hips_world := skel_xf * hips_global.origin
	var hips_basis_world := (skel_xf.basis * hips_global.basis).orthonormalized()
	var hips_fwd := hips_basis_world.z
	hips_fwd.y = 0.0
	hips_fwd = hips_fwd.normalized() if hips_fwd.length_squared() > 0.0001 else Vector3.FORWARD

	if not _initialized or hips_world.distance_to(_last_hips_world) > TELEPORT_SNAP_DIST:
		_snap_particles(skel, skel_xf)
		_last_hips_world = hips_world
		_last_hips_fwd = hips_fwd
		_hips_vel_smooth = Vector3.ZERO
		_initialized = true
		_update_shader_uniforms(skel_xf, dt)
		return

	var inst_vel := (hips_world - _last_hips_world) / dt
	if owner_body is CharacterBody3D:
		var cb_vel := (owner_body as CharacterBody3D).velocity
		if cb_vel.length_squared() > inst_vel.length_squared() * 0.25:
			inst_vel = inst_vel.lerp(cb_vel, 0.45)
	_hips_vel_smooth = _hips_vel_smooth.lerp(inst_vel.limit_length(30.0), 1.0 - exp(-10.0 * dt))

	var yaw_delta := _last_hips_fwd.signed_angle_to(hips_fwd, Vector3.UP)
	var hips_ang_speed := clampf(yaw_delta / dt, -18.0, 18.0)

	_last_hips_world = hips_world
	_last_hips_fwd = hips_fwd

	var floor_y := _sample_floor_y(hips_world, dt)

	# Ambient Temple night draft keeps robes alive during idle and Customizer turntable previews.
	var t := _time + _rng_seed
	var ambient_wind := Vector3(
		sin(t * 1.15) * 0.85 + cos(t * 2.43) * 0.35,
		sin(t * 1.72) * 0.14,
		cos(t * 0.91) * 0.85 + sin(t * 2.11) * 0.30
	)
	var wind_total := ambient_wind + _gust_vel
	_gust_vel *= exp(-4.2 * dt)

	# Gather live leg capsules in world space to prevent thigh/shin clipping.
	var leg_capsules := _gather_leg_capsules(skel, skel_xf)

	var panel_len := float(_preset["panel_len"])
	var stiffness := float(_preset["stiffness"])
	var damping := float(_preset["damping"])
	var drag := float(_preset["drag"])
	var spin_flare := float(_preset["spin_flare"])
	var max_angle_rad := deg_to_rad(float(_preset["max_angle_deg"]))

	var steps := 2 if dt > 0.018 else 1
	var sub_dt := dt / float(steps)
	var damp_factor := clampf(1.0 - damping * sub_dt, 0.65, 0.985)
	var peak_defl := 0.0

	for step in steps:
		for i in _panels.size():
			var p: Dictionary = _panels[i]
			var parent_idx: int = int(p["parent_idx"])
			var parent_global := skel.get_bone_global_pose(parent_idx) if parent_idx >= 0 else Transform3D.IDENTITY
			var rest_xf: Transform3D = p["rest_xf"]
			var rest_origin_skel := parent_global * rest_xf.origin
			var rest_basis_skel := (parent_global.basis * rest_xf.basis).orthonormalized()
			var head_world := skel_xf * rest_origin_skel
			var rest_basis_world := (skel_xf.basis * rest_basis_skel).orthonormalized()
			var rest_dir_world := rest_basis_world.y.normalized()
			var rest_tip_world := head_world + rest_dir_world * panel_len

			var cur_pos: Vector3 = p["pos"]
			var prev_pos: Vector3 = p["prev_pos"]
			var vel := (cur_pos - prev_pos) * damp_factor

			var outward := cur_pos - hips_world
			outward.y = 0.0
			outward = outward.normalized() if outward.length_squared() > 0.0004 else hips_fwd
			var flare_accel := outward * (absf(hips_ang_speed) * spin_flare * 2.2)
			var panel_wind := wind_total + Vector3(
				sin(t * 2.9 + float(i) * 1.7) * 0.25,
				0.0,
				cos(t * 2.5 + float(i) * 2.1) * 0.25
			)
			var aero_accel := (panel_wind - _hips_vel_smooth * drag) * 1.65
			var spring_accel := (rest_tip_world - cur_pos) * stiffness
			var accel := GRAVITY + spring_accel + aero_accel + flare_accel

			var next_pos := cur_pos + vel + accel * (sub_dt * sub_dt)

			# Leg capsule push-out (thighs & shins) + gentle front/back hemisphere clearance.
			for cap in leg_capsules:
				next_pos = _push_out_of_capsule(next_pos, cap["a"], cap["b"], cap["r"])

			var rel_hips := next_pos - hips_world
			var fwd_dot := rel_hips.dot(hips_fwd)
			if bool(p["is_front"]) and fwd_dot < 0.05:
				next_pos += hips_fwd * (0.05 - fwd_dot) * 0.65
			elif (not bool(p["is_front"])) and fwd_dot > -0.05:
				next_pos -= hips_fwd * (fwd_dot + 0.05) * 0.65

			# Keep hems cleanly above the Temple floor / ground plane.
			if next_pos.y < floor_y + FLOOR_CLEARANCE:
				next_pos.y = floor_y + FLOOR_CLEARANCE

			# Exact length projection + cone clamp around rest direction.
			var d := next_pos - head_world
			if d.length_squared() < 0.00001 or not d.is_finite():
				d = rest_dir_world * panel_len
			var dir := d.normalized()
			var angle := rest_dir_world.angle_to(dir)
			if angle > max_angle_rad:
				var axis := rest_dir_world.cross(dir)
				if axis.length_squared() > 0.00001:
					dir = rest_dir_world.rotated(axis.normalized(), max_angle_rad).normalized()
					angle = max_angle_rad
				else:
					dir = rest_dir_world
					angle = 0.0
			next_pos = head_world + dir * panel_len

			p["prev_pos"] = cur_pos
			p["pos"] = next_pos
			var defl_deg := rad_to_deg(angle)
			p["deflection_deg"] = defl_deg
			if defl_deg > peak_defl:
				peak_defl = defl_deg

			if step == steps - 1:
				var desired_local := (rest_basis_world.inverse() * dir).normalized()
				var swing := _quat_from_to(Vector3.UP, desired_local)
				var rest_rot: Quaternion = p["rest_rot"]
				var final_rot := (rest_rot * swing).normalized()
				if final_rot.is_finite():
					skel.set_bone_pose_rotation(int(p["idx"]), final_rot)
			_panels[i] = p

	_max_deflection_deg = peak_defl
	_update_shader_uniforms(skel_xf, dt)


func _snap_particles(skel: Skeleton3D, skel_xf: Transform3D) -> void:
	var panel_len := float(_preset["panel_len"])
	for i in _panels.size():
		var p: Dictionary = _panels[i]
		var parent_idx := int(p["parent_idx"])
		var parent_global := skel.get_bone_global_pose(parent_idx) if parent_idx >= 0 else Transform3D.IDENTITY
		var rest_xf: Transform3D = p["rest_xf"]
		var head_world := skel_xf * (parent_global * rest_xf.origin)
		var rest_basis_world := (skel_xf.basis * (parent_global.basis * rest_xf.basis)).orthonormalized()
		var tip := head_world + rest_basis_world.y.normalized() * panel_len
		p["pos"] = tip
		p["prev_pos"] = tip
		p["deflection_deg"] = 0.0
		_panels[i] = p


func _sample_floor_y(hips_world: Vector3, dt: float) -> float:
	if owner_body != null and is_instance_valid(owner_body):
		var is_ragdolling := owner_body.has_method("is_ragdoll_active") and bool(owner_body.call("is_ragdoll_active"))
		if not is_ragdolling and owner_body is CharacterBody3D:
			_cached_floor_y = owner_body.global_position.y
			return _cached_floor_y
	_floor_ray_cd -= dt
	if _floor_ray_cd <= 0.0 and is_inside_tree():
		_floor_ray_cd = 0.10
		var world := get_world_3d()
		if world != null and world.direct_space_state != null:
			var from := hips_world + Vector3.UP * 0.25
			var to := hips_world + Vector3.DOWN * 2.4
			var q := PhysicsRayQueryParameters3D.create(from, to, WORLD_FLOOR_MASK)
			var hit := world.direct_space_state.intersect_ray(q)
			if not hit.is_empty():
				_cached_floor_y = float(hit["position"].y)
				return _cached_floor_y
		_cached_floor_y = hips_world.y - 1.05
	return _cached_floor_y


func _gather_leg_capsules(skel: Skeleton3D, skel_xf: Transform3D) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var l_up := int(_leg_indices["l_up"])
	var l_leg := int(_leg_indices["l_leg"])
	var l_foot := int(_leg_indices["l_foot"])
	var r_up := int(_leg_indices["r_up"])
	var r_leg := int(_leg_indices["r_leg"])
	var r_foot := int(_leg_indices["r_foot"])
	if l_up >= 0 and l_leg >= 0:
		out.append({"a": skel_xf * skel.get_bone_global_pose(l_up).origin, "b": skel_xf * skel.get_bone_global_pose(l_leg).origin, "r": THIGH_RADIUS})
	if l_leg >= 0 and l_foot >= 0:
		out.append({"a": skel_xf * skel.get_bone_global_pose(l_leg).origin, "b": skel_xf * skel.get_bone_global_pose(l_foot).origin, "r": SHIN_RADIUS})
	if r_up >= 0 and r_leg >= 0:
		out.append({"a": skel_xf * skel.get_bone_global_pose(r_up).origin, "b": skel_xf * skel.get_bone_global_pose(r_leg).origin, "r": THIGH_RADIUS})
	if r_leg >= 0 and r_foot >= 0:
		out.append({"a": skel_xf * skel.get_bone_global_pose(r_leg).origin, "b": skel_xf * skel.get_bone_global_pose(r_foot).origin, "r": SHIN_RADIUS})
	return out


static func _push_out_of_capsule(point: Vector3, a: Vector3, b: Vector3, radius: float) -> Vector3:
	var ab := b - a
	var ab_len_sq := ab.length_squared()
	var closest := a
	if ab_len_sq > 0.00001:
		var t := clampf((point - a).dot(ab) / ab_len_sq, 0.0, 1.0)
		closest = a + ab * t
	var diff := point - closest
	var dist := diff.length()
	if dist < radius:
		if dist > 0.0001:
			return closest + (diff / dist) * radius
		return closest + Vector3.FORWARD * radius
	return point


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


func _update_shader_uniforms(skel_xf: Transform3D, dt: float) -> void:
	if _cloth_materials.is_empty():
		return
	var inv_basis := skel_xf.basis.orthonormalized().inverse()
	var local_vel := (inv_basis * _hips_vel_smooth).limit_length(12.0)
	var local_gust := (inv_basis * _gust_vel).limit_length(14.0)
	var speed := _hips_vel_smooth.length() + _gust_vel.length() * 0.6
	var amp := clampf(0.008 + speed * 0.0042, 0.008, 0.055)
	_cloth_phase += dt * (1.0 + clampf(speed * 0.16, 0.0, 2.2))

	for smat in _cloth_materials:
		if smat == null or not is_instance_valid(smat):
			continue
		smat.set_shader_parameter("u_cloth_local_vel", local_vel)
		smat.set_shader_parameter("u_cloth_gust", local_gust)
		smat.set_shader_parameter("u_cloth_flutter_amp", amp)
		smat.set_shader_parameter("u_cloth_time", _cloth_phase + _rng_seed * 0.1)


func _is_open_outer_robe_surface(label: String) -> bool:
	for kw in OPEN_ROBE_SURFACE_KEYWORDS:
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
	if root is MeshInstance3D:
		out.append(root as MeshInstance3D)
	for child in root.get_children():
		_collect_meshes(child, out)
