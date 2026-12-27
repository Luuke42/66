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
static var _tex_cache: Dictionary = {}
static var _mat_cache: Dictionary = {}
static var _gear_scene_cache: Dictionary = {}


static func _get_shader() -> Shader:
	if _shader_cache == null and ResourceLoader.exists(SHADER_PATH):
		_shader_cache = load(SHADER_PATH) as Shader
	return _shader_cache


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
		return mi.get_meta(key) as Material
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

	var stack: Array[Node] = [model_root]
	while not stack.is_empty():
		var n: Node = stack.pop_back()
		if n is BoneAttachment3D or n.has_meta(GEAR_META_KEY):
			continue
		for c in n.get_children():
			stack.append(c)
		var mi := n as MeshInstance3D
		if mi == null or mi.mesh == null:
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

			var cache_key := ""
			if is_helmet:
				cache_key = "H|%d|%d|%s" % [base.get_instance_id(), h_pat, str(profile["helmet_color"])]
			else:
				cache_key = "B|%d|%d|%s|%d|%s" % [base.get_instance_id(), t_pat, str(profile["torso_color"]), l_pat, str(profile["legs_color"])]

			var sm := _mat_cache.get(cache_key, null) as ShaderMaterial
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
					sm.set_shader_parameter("wear_strength", 0.34 if bool(h_ci["is_shiny"]) else 0.44)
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
					sm.set_shader_parameter("wear_strength", 0.44)
				_mat_cache[cache_key] = sm
			mi.set_surface_override_material(s, sm)


static func _clear_modular_gear(model_root: Node3D, skel: Skeleton3D) -> void:
	for parent in [model_root, skel]:
		if parent == null or not is_instance_valid(parent):
			continue
		var to_remove: Array[Node] = []
		for c in parent.get_children():
			if c.has_meta(GEAR_META_KEY):
				to_remove.append(c)
		for rem in to_remove:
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

	# 3. Shoulder Pauldron (Officer / Heavy, rigidly bound to Spine2 bone)
	var pl_entry := GameConfig.find_entry(GameConfig.CLONE_PAULDRON_CATALOG, str(profile["pauldron"]))
	var pl_path := str(pl_entry.get("path", ""))
	if not pl_path.is_empty():
		_mount_rigid_bone_gear(model_root, skel, "Spine2", "ModularGear_Pauldron", pl_path, t_accent)

	# 4. Rigged Kama Waist Cape ("kleines Cape", skinned directly to live Clone Skeleton3D!)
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
	for mn in mesh_nodes:
		var mi := mn as MeshInstance3D
		if mi == null or mi.mesh == null:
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
	inst.free()


static func _tint_legion_accent_meshes(root: Node, accent_color: Color) -> void:
	var stack: Array[Node] = [root]
	while not stack.is_empty():
		var n: Node = stack.pop_back()
		for c in n.get_children():
			stack.append(c)
		var mi := n as MeshInstance3D
		if mi == null or mi.mesh == null:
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
	for child in hand_node.find_children("*", "MeshInstance3D", true, false):
		var mi := child as MeshInstance3D
		if mi == null or mi.mesh == null:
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
