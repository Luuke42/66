class_name CloneAppearance
extends RefCounted
## Battlefront II (2017) Modular Phase II Clone Trooper Appearance Applier.
##
## Drives:
## - Independent Helmet, Torso, and Legs markings (6 patterns + Clean/Shiny) & 9 Legion/Shiny colors
##   via a single shared PBR clearcoat shader (clone_modular_armor.gdshader).
## - Film-grade 3D modular gear attachments: Visor (Sun Visor / Macrobinoculars / Rangefinder),
##   Backpack (Republic Field Pack / Tactical Comms Pack), Rigged Kama Waist Cape ("kleines Cape"),
##   and Shoulder Pauldron (Officer / Heavy) — dynamically tinted to the part's chosen Legion color.
## - Desktop FPV 501st gauntlet color matching so First-Person arms reflect the chosen Torso Legion color.

const SHADER_PATH := "res://assets/shaders/clone_modular_armor.gdshader"
const FPV_UNDERSUIT_SHADER_PATH := "res://assets/shaders/clone_fpv_clip_undersuit.gdshader"
const KAMA_CLOTH_SHADER_PATH := "res://assets/shaders/clone_kama_cloth.gdshader"
const TEX_DIR := "res://assets/characters/clone_modular/"

const SHINY_ARMOR_BC := TEX_DIR + "clone_shiny_armor_bc.png"
const SHINY_HELMET_BC := TEX_DIR + "clone_shiny_helmet_bc.png"
const ARMOR_PART_WEAR := TEX_DIR + "clone_armor_part_wear.png"
const HELMET_WEAR := TEX_DIR + "clone_helmet_wear.png"
const HELMET_MASKS_A := TEX_DIR + "clone_helmet_masks_a.png"
const HELMET_MASKS_B := TEX_DIR + "clone_helmet_masks_b.png"
const HELMET_MASKS_C := TEX_DIR + "clone_helmet_masks_c.png"
const TORSO_MASKS_A := TEX_DIR + "clone_torso_masks_a.png"
const TORSO_MASKS_B := TEX_DIR + "clone_torso_masks_b.png"
const TORSO_MASKS_C := TEX_DIR + "clone_torso_masks_c.png"
const LEGS_MASKS_A := TEX_DIR + "clone_legs_masks_a.png"
const LEGS_MASKS_B := TEX_DIR + "clone_legs_masks_b.png"
const LEGS_MASKS_C := TEX_DIR + "clone_legs_masks_c.png"

const GEAR_META_KEY := "o66_modular_clone_gear"

static var _shader_cache: Shader = null
static var _fpv_undersuit_shader: Shader = null
static var _kama_shader_cache: Shader = null
static var _tex_cache: Dictionary = {}
static var _mat_cache: Dictionary = {}
static var _gear_scene_cache: Dictionary = {}


static func _get_shader() -> Shader:
	if _shader_cache == null and ResourceLoader.exists(SHADER_PATH):
		_shader_cache = load(SHADER_PATH) as Shader
	return _shader_cache


static func _get_kama_shader() -> Shader:
	if _kama_shader_cache == null and ResourceLoader.exists(KAMA_CLOTH_SHADER_PATH):
		_kama_shader_cache = load(KAMA_CLOTH_SHADER_PATH) as Shader
	return _kama_shader_cache


static func _load_tex(path: String) -> Texture2D:
	if path.is_empty():
		return null
	if _tex_cache.has(path):
		return _tex_cache[path] as Texture2D
	var tex: Texture2D = null
	if ResourceLoader.exists(path):
		tex = ResourceLoader.load(path) as Texture2D
	if tex == null:
		var abs_p := ProjectSettings.globalize_path(path) if path.begins_with("res://") else path
		if FileAccess.file_exists(abs_p):
			var img := Image.load_from_file(abs_p)
			if img != null and not img.is_empty():
				if not img.has_mipmaps() and not img.is_compressed():
					img.generate_mipmaps()
				tex = ImageTexture.create_from_image(img)
	if tex != null:
		_tex_cache[path] = tex
	return tex


static func _instantiate_gear_glb(glb_path: String) -> Node3D:
	if glb_path.is_empty():
		return null
	if ResourceLoader.exists(glb_path):
		var ps := load(glb_path) as PackedScene
		if ps != null:
			return ps.instantiate() as Node3D
	if _gear_scene_cache.has(glb_path):
		return (_gear_scene_cache[glb_path] as PackedScene).instantiate() as Node3D
	var abs_p := ProjectSettings.globalize_path(glb_path) if glb_path.begins_with("res://") else glb_path
	if not FileAccess.file_exists(abs_p):
		return null
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	if doc.append_from_file(abs_p, state) != OK:
		return null
	var root := doc.generate_scene(state) as Node3D
	if root == null:
		return null
	_set_owner_recursive(root, root)
	var packed := PackedScene.new()
	if packed.pack(root) == OK:
		_gear_scene_cache[glb_path] = packed
		root.free()
		return packed.instantiate() as Node3D
	return root


static func _set_owner_recursive(node: Node, owner_root: Node) -> void:
	for c in node.get_children():
		c.owner = owner_root
		_set_owner_recursive(c, owner_root)


static func _find_skeleton(node: Node) -> Skeleton3D:
	if not is_instance_valid(node):
		return null
	if node is Skeleton3D:
		return node as Skeleton3D
	for c in node.get_children():
		var s := _find_skeleton(c)
		if s != null:
			return s
	return null


static func _get_base_material(mi: MeshInstance3D, surface: int) -> Material:
	var key := "o66_clone_base_mat_%d" % surface
	if mi.has_meta(key):
		var raw_m: Variant = mi.get_meta(key)
		if is_instance_valid(raw_m) and raw_m is Material:
			return raw_m as Material
	var existing := mi.get_surface_override_material(surface)
	var base: Material = existing if existing != null else mi.mesh.surface_get_material(surface)
	if base != null:
		mi.set_meta(key, base)
	return base


static func _pattern_index(catalog: Array, id_str: String) -> int:
	for entry in catalog:
		if str(entry.get("id", "")) == id_str:
			return int(entry.get("pattern_idx", 0))
	return 0


static func _legion_color_info(color_id: String) -> Dictionary:
	var entry := GameConfig.get_clone_legion_color_entry(color_id)
	return {
		"color": entry.get("color", Color(0.09, 0.27, 0.64)) as Color,
		"is_shiny": bool(entry.get("is_shiny", false)),
	}


## Applies a complete modular Battlefront II Clone Trooper profile (armor/helmet shader + 3D gear)
## to any Clone Trooper model root (live gameplay TrooperController OR 3D Customizer preview).
static func apply_to_model(model_root: Node3D, skeleton: Skeleton3D, raw_profile: Dictionary) -> void:
	if model_root == null or not is_instance_valid(model_root):
		return
	var profile: Dictionary = GameConfig.sanitize_clone_profile(raw_profile)
	var skel := skeleton if (skeleton != null and is_instance_valid(skeleton)) else _find_skeleton(model_root)

	_apply_modular_materials(model_root, profile)
	if skel != null:
		_clear_modular_gear(model_root, skel)
		_attach_modular_gear(model_root, skel, profile)


static func _apply_modular_materials(model_root: Node3D, profile: Dictionary) -> void:
	var shader := _get_shader()
	if shader == null:
		return

	var h_pat := _pattern_index(GameConfig.CLONE_HELMET_MARKINGS, str(profile["helmet_marking"]))
	var t_pat := _pattern_index(GameConfig.CLONE_TORSO_MARKINGS, str(profile["torso_marking"]))
	var l_pat := _pattern_index(GameConfig.CLONE_LEGS_MARKINGS, str(profile["legs_marking"]))

	var h_ci := _legion_color_info(str(profile["helmet_color"]))
	var t_ci := _legion_color_info(str(profile["torso_color"]))
	var l_ci := _legion_color_info(str(profile["legs_color"]))
	var wear_entry := GameConfig.find_entry(GameConfig.CLONE_WEAR_CATALOG, str(profile.get("armor_wear", "field_worn")))
	var wear_val := float(wear_entry.get("wear", 0.44))
	var base_soot := float(wear_entry.get("soot", 0.14))

	var stack: Array = [model_root]
	while not stack.is_empty():
		var raw_n: Variant = stack.pop_back()
		if not is_instance_valid(raw_n) or not (raw_n is Node):
			continue
		var n := raw_n as Node
		if n is BoneAttachment3D or n.has_meta(GEAR_META_KEY):
			continue
		for c in n.get_children():
			stack.append(c)
		if not (n is MeshInstance3D):
			continue
		var mi := n as MeshInstance3D
		if mi.mesh == null:
			continue
		for s in mi.mesh.get_surface_count():
			var base := _get_base_material(mi, s) as BaseMaterial3D
			if base == null:
				continue
			var mname := base.resource_name.to_lower()
			var sname := (mi.mesh as ArrayMesh).surface_get_name(s).to_lower() if mi.mesh is ArrayMesh else ""
			var comb := "%s %s" % [mname, sname]
			var is_helmet := comb.contains("helmet")
			var is_armor := (not is_helmet) and (comb.contains("armor") or comb.contains("armour"))
			if not is_helmet and not is_armor:
				continue

			var w_tag := str(profile.get("armor_wear", "field_worn"))
			var cache_key := ""
			if is_helmet:
				cache_key = "H|%d|%d|%s|%s" % [base.get_instance_id(), h_pat, str(profile["helmet_color"]), w_tag]
			else:
				cache_key = "B|%d|%d|%s|%d|%s|%s" % [base.get_instance_id(), t_pat, str(profile["torso_color"]), l_pat, str(profile["legs_color"]), w_tag]

			var raw_sm: Variant = _mat_cache.get(cache_key, null)
			var sm: ShaderMaterial = (raw_sm as ShaderMaterial) if (is_instance_valid(raw_sm) and raw_sm is ShaderMaterial) else null
			if sm == null:
				sm = ShaderMaterial.new()
				sm.shader = shader
				sm.set_shader_parameter("is_helmet", is_helmet)
				sm.set_shader_parameter("base_albedo_tex", _load_tex(SHINY_HELMET_BC if is_helmet else SHINY_ARMOR_BC))
				if base.normal_texture != null:
					sm.set_shader_parameter("normal_tex", base.normal_texture)
				if base.roughness_texture != null:
					sm.set_shader_parameter("orm_tex", base.roughness_texture)
				elif base.metallic_texture != null:
					sm.set_shader_parameter("orm_tex", base.metallic_texture)
				sm.set_shader_parameter("part_wear_tex", _load_tex(HELMET_WEAR if is_helmet else ARMOR_PART_WEAR))
				if is_helmet:
					sm.set_shader_parameter("torso_or_helmet_masks_a", _load_tex(HELMET_MASKS_A))
					sm.set_shader_parameter("torso_or_helmet_masks_b", _load_tex(HELMET_MASKS_B))
					sm.set_shader_parameter("torso_or_helmet_masks_c", _load_tex(HELMET_MASKS_C))
					sm.set_shader_parameter("primary_pattern", h_pat)
					sm.set_shader_parameter("primary_color", h_ci["color"])
					sm.set_shader_parameter("primary_is_shiny", 1.0 if bool(h_ci["is_shiny"]) else 0.0)
					sm.set_shader_parameter("wear_strength", wear_val * (0.78 if bool(h_ci["is_shiny"]) else 1.0))
					sm.set_shader_parameter("soot_amount", base_soot)
				else:
					sm.set_shader_parameter("torso_or_helmet_masks_a", _load_tex(TORSO_MASKS_A))
					sm.set_shader_parameter("torso_or_helmet_masks_b", _load_tex(TORSO_MASKS_B))
					sm.set_shader_parameter("torso_or_helmet_masks_c", _load_tex(TORSO_MASKS_C))
					sm.set_shader_parameter("legs_masks_a", _load_tex(LEGS_MASKS_A))
					sm.set_shader_parameter("legs_masks_b", _load_tex(LEGS_MASKS_B))
					sm.set_shader_parameter("legs_masks_c", _load_tex(LEGS_MASKS_C))
					sm.set_shader_parameter("primary_pattern", t_pat)
					sm.set_shader_parameter("primary_color", t_ci["color"])
					sm.set_shader_parameter("primary_is_shiny", 1.0 if bool(t_ci["is_shiny"]) else 0.0)
					sm.set_shader_parameter("legs_pattern", l_pat)
					sm.set_shader_parameter("legs_color", l_ci["color"])
					sm.set_shader_parameter("legs_is_shiny", 1.0 if bool(l_ci["is_shiny"]) else 0.0)
					sm.set_shader_parameter("wear_strength", wear_val)
					sm.set_shader_parameter("soot_amount", base_soot)
				_mat_cache[cache_key] = sm
			mi.set_surface_override_material(s, sm)


static func _clear_modular_gear(model_root: Node3D, skel: Skeleton3D) -> void:
	for parent in [model_root, skel]:
		if parent == null or not is_instance_valid(parent):
			continue
		var to_remove: Array = []
		for c in parent.get_children():
			if is_instance_valid(c) and c.has_meta(GEAR_META_KEY):
				to_remove.append(c)
		for raw_rem: Variant in to_remove:
			if is_instance_valid(raw_rem) and raw_rem is Node:
				var rem := raw_rem as Node
				parent.remove_child(rem)
				rem.queue_free()


static func _attach_modular_gear(model_root: Node3D, skel: Skeleton3D, profile: Dictionary) -> void:
	var h_ci := _legion_color_info(str(profile["helmet_color"]))
	var t_ci := _legion_color_info(str(profile["torso_color"]))
	var l_ci := _legion_color_info(str(profile["legs_color"]))

	var h_accent: Color = Color(0.18, 0.19, 0.22) if bool(h_ci["is_shiny"]) else (h_ci["color"] as Color)
	# Shiny White Pauldron uses authentic Episode III tactical light-slate grey (One Sixth Clones reference!)
	var t_accent: Color = Color(0.56, 0.59, 0.63) if bool(t_ci["is_shiny"]) else (t_ci["color"] as Color)
	var l_accent: Color = Color(0.24, 0.26, 0.29) if bool(l_ci["is_shiny"]) else (l_ci["color"] as Color)

	# 1. Helmet Visor / Macrobinoculars / Rangefinder (rigidly bound to Head bone)
	var visor_entry := GameConfig.find_entry(GameConfig.CLONE_VISOR_CATALOG, str(profile["visor"]))
	var visor_path := str(visor_entry.get("path", ""))
	if not visor_path.is_empty():
		_mount_rigid_bone_gear(model_root, skel, "Head", "ModularGear_Visor", visor_path, h_accent)

	# 2. Backpack / Comms Pack (rigidly bound to Spine2 bone)
	var bp_entry := GameConfig.find_entry(GameConfig.CLONE_BACKPACK_CATALOG, str(profile["backpack"]))
	var bp_path := str(bp_entry.get("path", ""))
	if not bp_path.is_empty():
		_mount_rigid_bone_gear(model_root, skel, "Spine2", "ModularGear_Backpack", bp_path, t_accent)

	# 3. Shoulder Pauldron (Officer / Heavy / Rex / ARC Dual, rigidly bound to Spine2 bone)
	var pl_entry := GameConfig.find_entry(GameConfig.CLONE_PAULDRON_CATALOG, str(profile["pauldron"]))
	var pl_path := str(pl_entry.get("path", ""))
	if not pl_path.is_empty():
		_mount_rigid_bone_gear(model_root, skel, "Spine2", "ModularGear_Pauldron", pl_path, t_accent)

	# 3b. v1.31.0 P3 Tactical Chest Pouch Rig / Cross-Bandolier (rigidly bound to Spine2 bone)
	var cr_entry := GameConfig.find_entry(GameConfig.CLONE_CHEST_RIG_CATALOG, str(profile.get("chest_rig", "none")))
	var cr_path := str(cr_entry.get("path", ""))
	if not cr_path.is_empty():
		_mount_rigid_bone_gear(model_root, skel, "Spine2", "ModularGear_ChestRig", cr_path, t_accent)

	# 4. Rigged Kama Waist Cape ("kleines Cape", skinned to Skeleton3D + live GPU Verlet cloth physics!)
	var km_entry := GameConfig.find_entry(GameConfig.CLONE_KAMA_CATALOG, str(profile["kama"]))
	var km_path := str(km_entry.get("path", ""))
	if not km_path.is_empty():
		_mount_skinned_kama_gear(skel, km_path, l_accent)


static func _mount_rigid_bone_gear(
	model_root: Node3D,
	skel: Skeleton3D,
	bone_name: String,
	attach_name: String,
	glb_path: String,
	accent_color: Color
) -> void:
	var b_idx := skel.find_bone(bone_name)
	if b_idx < 0:
		return
	var gear_inst := _instantiate_gear_glb(glb_path)
	if gear_inst == null:
		return
	var ba := BoneAttachment3D.new()
	ba.name = attach_name
	ba.bone_name = bone_name
	ba.set_meta(GEAR_META_KEY, true)
	skel.add_child(ba)

	# Gear GLB vertices are authored in Clone model space: transform cleanly into rest-pose bone local space.
	var bone_rest := skel.get_bone_global_rest(b_idx)
	var skel_from_model := Transform3D.IDENTITY
	if skel.is_inside_tree() and model_root.is_inside_tree():
		skel_from_model = skel.global_transform.affine_inverse() * model_root.global_transform
	gear_inst.transform = bone_rest.affine_inverse() * skel_from_model
	gear_inst.set_meta(GEAR_META_KEY, true)
	ba.add_child(gear_inst)
	_tint_legion_accent_meshes(gear_inst, accent_color)


static func _mount_skinned_kama_gear(target_skel: Skeleton3D, glb_path: String, trim_color: Color) -> void:
	var inst := _instantiate_gear_glb(glb_path)
	if inst == null:
		return
	var src_skel := _find_skeleton(inst)
	var mesh_nodes := inst.find_children("*", "MeshInstance3D", true, false)
	for mn_raw: Variant in mesh_nodes:
		if not is_instance_valid(mn_raw) or not (mn_raw is MeshInstance3D):
			continue
		var mi := mn_raw as MeshInstance3D
		if mi.mesh == null:
			continue
		var new_mi := MeshInstance3D.new()
		new_mi.name = "ModularGear_" + String(mi.name)
		new_mi.mesh = mi.mesh
		new_mi.set_meta(GEAR_META_KEY, true)
		if mi.skin != null and src_skel != null:
			var src_skin := mi.skin
			var rebound := Skin.new()
			for bi in src_skin.get_bind_count():
				var bname := String(src_skin.get_bind_name(bi))
				if bname.is_empty():
					var sb_idx := src_skin.get_bind_bone(bi)
					if sb_idx >= 0 and sb_idx < src_skel.get_bone_count():
						bname = src_skel.get_bone_name(sb_idx)
				if not bname.is_empty():
					rebound.add_named_bind(bname, src_skin.get_bind_pose(bi))
			new_mi.skin = rebound
		target_skel.add_child(new_mi)
		new_mi.skeleton = NodePath("..")
		_tint_legion_accent_meshes(new_mi, trim_color)
		# v1.31.0 P3: Bind real-time GPU Kama cloth shader onto flexible waist-cape skirt surfaces (never rigid holsters!)
		var nm_low := String(mi.name).to_lower()
		if nm_low.contains("kama") and not nm_low.contains("holster") and not nm_low.contains("pistol"):
			_bind_kama_cloth_shader(new_mi, trim_color)
	inst.free()


static func _bind_kama_cloth_shader(mi: MeshInstance3D, trim_color: Color) -> void:
	var sh := _get_kama_shader()
	if sh == null or mi == null or mi.mesh == null:
		return
	mi.set_meta("o66_kama_cloth_mesh", true)
	for s in mi.mesh.get_surface_count():
		var active_m := mi.get_active_material(s) as BaseMaterial3D
		var sm := ShaderMaterial.new()
		sm.shader = sh
		if active_m != null:
			var mname := active_m.resource_name.to_lower()
			var col := trim_color if (mname.contains("legionaccent") or mname.contains("trim")) else active_m.albedo_color
			sm.set_shader_parameter("albedo_color", Color(col.r, col.g, col.b, 1.0))
			sm.set_shader_parameter("roughness_val", clampf(active_m.roughness, 0.35, 0.92))
			sm.set_shader_parameter("metallic_val", clampf(active_m.metallic, 0.0, 0.25))
			if active_m.albedo_texture != null:
				sm.set_shader_parameter("albedo_texture", active_m.albedo_texture)
				sm.set_shader_parameter("use_albedo_tex", 1.0)
			if active_m.normal_texture != null:
				sm.set_shader_parameter("normal_texture", active_m.normal_texture)
				sm.set_shader_parameter("use_normal_tex", 1.0)
		mi.set_surface_override_material(s, sm)


## v1.31.0 P3: Streams live trooper velocity, wind gusts, leg capsules & weather onto Kama cloth meshes.
static func update_kama_cloth(
	skel: Skeleton3D,
	local_vel: Vector3,
	wind_gust: Vector3,
	cloth_time: float,
	spin_flare: float,
	wetness: float,
	soot: float
) -> int:
	if skel == null or not is_instance_valid(skel):
		return 0
	var lu_i := skel.find_bone("LeftUpLeg")
	var ll_i := skel.find_bone("LeftLeg")
	var lf_i := skel.find_bone("LeftFoot")
	var ru_i := skel.find_bone("RightUpLeg")
	var rl_i := skel.find_bone("RightLeg")
	var rf_i := skel.find_bone("RightFoot")
	var lu_a := Vector4(0.08, 0.96, 0.0, 0.115)
	var lu_b := Vector3(0.12, 0.54, 0.0)
	var ru_a := Vector4(-0.08, 0.96, 0.0, 0.115)
	var ru_b := Vector3(-0.12, 0.54, 0.0)
	var ll_a := Vector4(0.12, 0.54, 0.0, 0.095)
	var ll_b := Vector3(0.16, 0.12, 0.0)
	var rl_a := Vector4(-0.12, 0.54, 0.0, 0.095)
	var rl_b := Vector3(-0.16, 0.12, 0.0)
	if lu_i >= 0 and ll_i >= 0:
		var p0 := skel.get_bone_global_pose(lu_i).origin
		var p1 := skel.get_bone_global_pose(ll_i).origin
		lu_a = Vector4(p0.x, p0.y, p0.z, 0.118)
		lu_b = p1
		if lf_i >= 0:
			ll_a = Vector4(p1.x, p1.y, p1.z, 0.098)
			ll_b = skel.get_bone_global_pose(lf_i).origin
	if ru_i >= 0 and rl_i >= 0:
		var p0 := skel.get_bone_global_pose(ru_i).origin
		var p1 := skel.get_bone_global_pose(rl_i).origin
		ru_a = Vector4(p0.x, p0.y, p0.z, 0.118)
		ru_b = p1
		if rf_i >= 0:
			rl_a = Vector4(p1.x, p1.y, p1.z, 0.098)
			rl_b = skel.get_bone_global_pose(rf_i).origin

	var updated := 0
	for child_raw: Variant in skel.get_children():
		if not is_instance_valid(child_raw) or not (child_raw is MeshInstance3D):
			continue
		var mi := child_raw as MeshInstance3D
		if not mi.has_meta("o66_kama_cloth_mesh") or mi.mesh == null:
			continue
		for s in mi.mesh.get_surface_count():
			var sm := mi.get_surface_override_material(s) as ShaderMaterial
			if sm == null:
				continue
			sm.set_shader_parameter("u_local_vel", local_vel)
			sm.set_shader_parameter("u_wind_gust", wind_gust)
			sm.set_shader_parameter("u_cloth_time", cloth_time)
			sm.set_shader_parameter("u_spin_flare", clampf(spin_flare, 0.0, 1.0))
			sm.set_shader_parameter("u_wetness", clampf(wetness, 0.0, 1.0))
			sm.set_shader_parameter("u_soot_amount", clampf(soot, 0.0, 1.0))
			sm.set_shader_parameter("u_cap_lu_a", lu_a)
			sm.set_shader_parameter("u_cap_lu_b", lu_b)
			sm.set_shader_parameter("u_cap_ru_a", ru_a)
			sm.set_shader_parameter("u_cap_ru_b", ru_b)
			sm.set_shader_parameter("u_cap_ll_a", ll_a)
			sm.set_shader_parameter("u_cap_ll_b", ll_b)
			sm.set_shader_parameter("u_cap_rl_a", rl_a)
			sm.set_shader_parameter("u_cap_rl_b", rl_b)
			updated += 1
	return updated


## v1.31.0 P1: Streams per-trooper Coruscant rain wetness, siege soot & up to 3 glowing-to-charred armor scorch hits!
static func update_live_weathering(model_root: Node3D, wetness: float, soot: float, scorches: Array) -> void:
	if model_root == null or not is_instance_valid(model_root):
		return
	var need_unique := wetness > 0.02 or soot > 0.02 or not scorches.is_empty()
	var stack: Array = [model_root]
	while not stack.is_empty():
		var raw_n: Variant = stack.pop_back()
		if not is_instance_valid(raw_n) or not (raw_n is Node):
			continue
		var n := raw_n as Node
		if n is BoneAttachment3D or n.has_meta(GEAR_META_KEY):
			continue
		for c in n.get_children():
			stack.append(c)
		if not (n is MeshInstance3D):
			continue
		var mi := n as MeshInstance3D
		if mi.mesh == null:
			continue
		for s in mi.mesh.get_surface_count():
			var sm := mi.get_surface_override_material(s) as ShaderMaterial
			if sm == null or sm.shader != _get_shader():
				continue
			if need_unique and not mi.has_meta("o66_unique_weather_mat_%d" % s):
				sm = sm.duplicate() as ShaderMaterial
				mi.set_surface_override_material(s, sm)
				mi.set_meta("o66_unique_weather_mat_%d" % s, true)
			if not mi.has_meta("o66_unique_weather_mat_%d" % s):
				continue
			sm.set_shader_parameter("wetness", clampf(wetness, 0.0, 1.0))
			sm.set_shader_parameter("soot_amount", clampf(soot, 0.0, 1.0))
			for idx in 3:
				var pname := "scorch_pos_age_%d" % idx
				if idx < scorches.size():
					var sd: Dictionary = scorches[idx]
					var lp: Vector3 = sd.get("pos", Vector3(0.0, -99.0, 0.0))
					var wp: Vector3 = model_root.to_global(lp) if model_root.is_inside_tree() else lp
					var age := float(sd.get("age", 99.0))
					sm.set_shader_parameter(pname, Vector4(wp.x, wp.y, wp.z, age))
				else:
					sm.set_shader_parameter(pname, Vector4(0.0, -99.0, 0.0, 99.0))


## v1.31.0 N4: Clips helmet, neck & both TPV arm chains (via live bone capsules) in desktop FPV so looking down reveals real modular armor, belt, GPU Kama & boots with zero floating hands!
static func set_fpv_body_clip(model_root: Node3D, enabled: bool, head_world: Vector3 = Vector3.ZERO, fwd_world: Vector3 = Vector3.FORWARD, skel: Skeleton3D = null) -> void:
	if model_root == null or not is_instance_valid(model_root):
		return
	var l_sh := Vector3(0.0, -99.0, 0.0)
	var l_el := Vector3(0.0, -99.0, 0.0)
	var l_ha := Vector3(0.0, -99.0, 0.0)
	var r_sh := Vector3(0.0, -99.0, 0.0)
	var r_el := Vector3(0.0, -99.0, 0.0)
	var r_ha := Vector3(0.0, -99.0, 0.0)
	if enabled and skel != null and is_instance_valid(skel) and skel.is_inside_tree():
		var sxf := skel.global_transform
		var li0 := skel.find_bone("LeftArm")
		var li1 := skel.find_bone("LeftForeArm")
		var li2 := skel.find_bone("LeftHand")
		var ri0 := skel.find_bone("RightArm")
		var ri1 := skel.find_bone("RightForeArm")
		var ri2 := skel.find_bone("RightHand")
		if li0 >= 0 and li1 >= 0 and li2 >= 0:
			l_sh = sxf * skel.get_bone_global_pose(li0).origin
			l_el = sxf * skel.get_bone_global_pose(li1).origin
			l_ha = sxf * skel.get_bone_global_pose(li2).origin
		if ri0 >= 0 and ri1 >= 0 and ri2 >= 0:
			r_sh = sxf * skel.get_bone_global_pose(ri0).origin
			r_el = sxf * skel.get_bone_global_pose(ri1).origin
			r_ha = sxf * skel.get_bone_global_pose(ri2).origin
	if _fpv_undersuit_shader == null and ResourceLoader.exists(FPV_UNDERSUIT_SHADER_PATH):
		_fpv_undersuit_shader = load(FPV_UNDERSUIT_SHADER_PATH) as Shader
	var stack: Array = [model_root]
	while not stack.is_empty():
		var raw_n: Variant = stack.pop_back()
		if not is_instance_valid(raw_n) or not (raw_n is Node):
			continue
		var n := raw_n as Node
		if n is BoneAttachment3D or n.has_meta(GEAR_META_KEY):
			continue
		for c in n.get_children():
			stack.append(c)
		if not (n is MeshInstance3D):
			continue
		var mi := n as MeshInstance3D
		if mi.mesh == null:
			continue
		for s in mi.mesh.get_surface_count():
			var sm := mi.get_surface_override_material(s) as ShaderMaterial
			if sm != null and sm.shader == _get_shader():
				if enabled and not mi.has_meta("o66_unique_weather_mat_%d" % s):
					sm = sm.duplicate() as ShaderMaterial
					mi.set_surface_override_material(s, sm)
					mi.set_meta("o66_unique_weather_mat_%d" % s, true)
				if not mi.has_meta("o66_unique_weather_mat_%d" % s) and not enabled:
					continue
				sm.set_shader_parameter("fpv_body_clip", 1.0 if enabled else 0.0)
				if enabled:
					sm.set_shader_parameter("fpv_head_world", head_world)
					sm.set_shader_parameter("fpv_fwd_world", fwd_world.normalized() if fwd_world.length_squared() > 0.0001 else Vector3.FORWARD)
					sm.set_shader_parameter("fpv_l_sh", l_sh)
					sm.set_shader_parameter("fpv_l_el", l_el)
					sm.set_shader_parameter("fpv_l_ha", l_ha)
					sm.set_shader_parameter("fpv_r_sh", r_sh)
					sm.set_shader_parameter("fpv_r_el", r_el)
					sm.set_shader_parameter("fpv_r_ha", r_ha)
			elif _fpv_undersuit_shader != null:
				# Non-armor surfaces (black rubber undersuit & gloves): swap to identical capsule-clip shader in FPV!
				var u_meta := "o66_fpv_us_mat_%d" % s
				var orig_meta := "o66_fpv_us_orig_%d" % s
				if enabled:
					var usm_raw: Variant = mi.get_meta(u_meta) if mi.has_meta(u_meta) else null
					var usm: ShaderMaterial = (usm_raw as ShaderMaterial) if (is_instance_valid(usm_raw) and usm_raw is ShaderMaterial) else null
					if usm == null:
						var cur_ov := mi.get_surface_override_material(s)
						mi.set_meta(orig_meta, cur_ov)
						var base_m := mi.get_active_material(s) as BaseMaterial3D
						usm = ShaderMaterial.new()
						usm.shader = _fpv_undersuit_shader
						if base_m != null:
							usm.set_shader_parameter("albedo_col", base_m.albedo_color)
							usm.set_shader_parameter("rough_val", base_m.roughness)
							usm.set_shader_parameter("metal_val", base_m.metallic)
							if base_m.albedo_texture != null:
								usm.set_shader_parameter("albedo_tex", base_m.albedo_texture)
							if base_m.normal_texture != null:
								usm.set_shader_parameter("normal_tex", base_m.normal_texture)
								usm.set_shader_parameter("has_normal_tex", true)
						mi.set_meta(u_meta, usm)
					if mi.get_surface_override_material(s) != usm:
						mi.set_surface_override_material(s, usm)
					usm.set_shader_parameter("fpv_body_clip", 1.0)
					usm.set_shader_parameter("fpv_head_world", head_world)
					usm.set_shader_parameter("fpv_l_sh", l_sh)
					usm.set_shader_parameter("fpv_l_el", l_el)
					usm.set_shader_parameter("fpv_l_ha", l_ha)
					usm.set_shader_parameter("fpv_r_sh", r_sh)
					usm.set_shader_parameter("fpv_r_el", r_el)
					usm.set_shader_parameter("fpv_r_ha", r_ha)
				elif mi.has_meta(u_meta):
					var orig_raw: Variant = mi.get_meta(orig_meta, null)
					var orig_ov: Material = (orig_raw as Material) if (is_instance_valid(orig_raw) and orig_raw is Material) else null
					mi.set_surface_override_material(s, orig_ov)
					mi.remove_meta(u_meta)
					mi.remove_meta(orig_meta)


## v1.31.0 P3: Smoothly flips the equipped Clone helmet Rangefinder down in front of the visor during ADS (L2)!
static func set_rangefinder_ads_angle(skel: Skeleton3D, ads_blend: float) -> void:
	if skel == null or not is_instance_valid(skel):
		return
	var visor_ba := skel.get_node_or_null("ModularGear_Visor") as Node3D
	if visor_ba == null or visor_ba.get_child_count() == 0:
		return
	var gear_raw: Variant = visor_ba.get_child(0)
	if not is_instance_valid(gear_raw) or not (gear_raw is Node3D):
		return
	var gear := gear_raw as Node3D
	if not gear.has_meta("o66_rf_checked"):
		var is_rf := false
		for ch in gear.find_children("*", "MeshInstance3D", true, false):
			var nm := String(ch.name).to_lower()
			if nm.contains("rangefinder") or nm.contains("stalk") or nm.contains("antenna"):
				is_rf = true
				break
		gear.set_meta("o66_rf_checked", true)
		gear.set_meta("o66_is_rf", is_rf)
		gear.set_meta("o66_rf_base_xf", gear.transform)
	if not bool(gear.get_meta("o66_is_rf", false)):
		return
	var base_xf: Transform3D = gear.get_meta("o66_rf_base_xf", Transform3D.IDENTITY)
	var k := clampf(ads_blend, 0.0, 1.0)
	if k <= 0.002:
		gear.transform = base_xf
		return
	# Pivot cleanly around right ear-cap mount (~+X=0.105, Y=0.065, Z=0.015 in Head bone space) ~86 deg forward!
	var pivot := Vector3(-0.105, 0.062, 0.015)
	var rot_xf := Transform3D(Basis.IDENTITY, pivot) * Transform3D(Basis(Vector3.RIGHT, deg_to_rad(86.0 * k)), Vector3.ZERO) * Transform3D(Basis.IDENTITY, -pivot)
	gear.transform = rot_xf * base_xf


## v1.31.0 P3: Tints subtle Legion trim stripe accents on DC-15S blasters (both 3rd-Person and 1st-Person).
static func tint_blaster_legion_finish(weapon_root: Node3D, raw_profile: Dictionary) -> void:
	if weapon_root == null or not is_instance_valid(weapon_root):
		return
	var profile := GameConfig.sanitize_clone_profile(raw_profile)
	var tc_id := str(profile.get("torso_color", "501st"))
	var t_ci := _legion_color_info(tc_id)
	var col: Color = Color(0.82, 0.84, 0.86) if bool(t_ci["is_shiny"]) else (t_ci["color"] as Color)
	var wear_e := GameConfig.find_entry(GameConfig.CLONE_WEAR_CATALOG, str(profile.get("armor_wear", "field_worn")))
	var wear_r := float(wear_e.get("wear", 0.44))
	# Add subtle precision Legion stripe band on DC-15S receiver shroud if not yet mounted
	var band := weapon_root.get_node_or_null("LegionBlasterStripe") as MeshInstance3D
	if band == null:
		band = MeshInstance3D.new()
		band.name = "LegionBlasterStripe"
		var bm := BoxMesh.new()
		bm.size = Vector3(0.044, 0.016, 0.115)
		band.mesh = bm
		band.position = Vector3(0.0, 0.064, -0.135)
		band.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		weapon_root.add_child(band)
	var mat := StandardMaterial3D.new()
	mat.albedo_color = col.lerp(Color(0.14, 0.15, 0.17), wear_r * 0.25)
	mat.roughness = clampf(0.32 + wear_r * 0.35, 0.24, 0.80)
	mat.metallic = 0.28
	band.material_override = mat


static func _tint_legion_accent_meshes(root: Node, accent_color: Color) -> void:
	if not is_instance_valid(root):
		return
	var stack: Array = [root]
	while not stack.is_empty():
		var raw_n: Variant = stack.pop_back()
		if not is_instance_valid(raw_n) or not (raw_n is Node):
			continue
		var n := raw_n as Node
		for c in n.get_children():
			stack.append(c)
		if not (n is MeshInstance3D):
			continue
		var mi := n as MeshInstance3D
		if mi.mesh == null:
			continue
		for s in mi.mesh.get_surface_count():
			var mat := mi.get_active_material(s) as StandardMaterial3D
			if mat == null:
				continue
			var mname := mat.resource_name.to_lower()
			var nname := String(mi.name).to_lower()
			if mname.contains("legionaccent") or nname.contains("legion") or nname.contains("sunvisor_armoredbrim"):
				var dup := mat.duplicate() as StandardMaterial3D
				dup.albedo_color = Color(accent_color.r, accent_color.g, accent_color.b, 1.0)
				mi.set_surface_override_material(s, dup)


## Tints desktop FPV 501st gauntlets subtly when player equips a non-501st Torso Legion color or Shiny White.
static func tint_fpv_gauntlets(hand_node: Node3D, raw_profile: Dictionary) -> void:
	if hand_node == null or not is_instance_valid(hand_node):
		return
	var profile := GameConfig.sanitize_clone_profile(raw_profile)
	var tc_id := str(profile.get("torso_color", "501st"))
	var t_ci := _legion_color_info(tc_id)
	var is_shiny := bool(t_ci["is_shiny"])
	var col: Color = t_ci["color"] as Color
	for child_raw: Variant in hand_node.find_children("*", "MeshInstance3D", true, false):
		if not is_instance_valid(child_raw) or not (child_raw is MeshInstance3D):
			continue
		var mi := child_raw as MeshInstance3D
		if mi.mesh == null:
			continue
		var nm := String(mi.name).to_lower()
		if not (nm.contains("armor") or nm.contains("elbowguard") or nm.contains("bicepcuff")):
			continue
		for s in mi.mesh.get_surface_count():
			var base := _get_base_material(mi, s) as StandardMaterial3D
			if base == null:
				continue
			var dup := base.duplicate() as StandardMaterial3D
			if is_shiny:
				dup.albedo_color = Color(0.88, 0.89, 0.87, 1.0)
				dup.roughness = 0.36
			elif tc_id == "501st":
				dup.albedo_color = Color(0.84, 0.84, 0.84, 1.0)
			else:
				# Gentle harmonic tint so the gauntlet accent echoes the chosen Torso legion color
				dup.albedo_color = Color(0.84, 0.84, 0.84, 1.0).lerp(col.lightened(0.45), 0.22)
			mi.set_surface_override_material(s, dup)
