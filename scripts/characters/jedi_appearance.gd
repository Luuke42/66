class_name JediAppearance
extends Node3D
## Modular Jedi character composer (used by JediController AND the live 3D Jedi Customizer).
##
## Builds, in glTF model space (+Y up, +Z forward, feet at Y = 0):
## - Body GLB (`male` / `female`) conformed to the 69-bone Order66Rig.
## - Head GLB (4 options) mounted on the `Head` bone via BoneAttachment3D (Head-pivot origin by default),
##   using `res://assets/characters/heads_manifest.json` overrides when present.
## - Hood GLB (`up` / `down`) mounted on the `Head` bone (skinned parts are bound to the body skeleton instead).
## - Brown robe tint (albedo multiply on robe/cloth surfaces).
## - Hilt path + blade color accessors for the Lightsaber.
##
## Missing GLBs never crash: a geometry-free fallback skeleton (bones from rig_spec.json) keeps
## BoneAttachment3D sockets valid so headless tests and gameplay keep running while assets build.
## Inside a character, place this node under VisualRoot (which is rotated PI around Y).

signal appearance_changed(profile: Dictionary)

const HEADS_MANIFEST_PATH := "res://assets/characters/heads_manifest.json"
const RIG_SPEC_PATH := "res://assets/characters/rig_spec.json"
const HOOD_HAIR_SHADER_PATH := "res://assets/shaders/jedi_hood_hair.gdshader"
const HEAD_BONE := "Head"
const RIGHT_HAND_BONE := "RightHand"
const LEFT_HAND_BONE := "LeftHand"
const PART_META := "o66_appearance_part"
## Bone-local lightsaber hilt grip constants matching Order66Rig curled fists and 0.28m hilts (+Y emitter).
const RIGHT_GRIP_LOCAL_ORIGIN := Vector3(-0.056, 0.080, 0.020)
const LEFT_GRIP_LOCAL_ORIGIN := Vector3(0.056, 0.086, 0.020)

const DEFAULT_PROFILE := {
	"body": "male",
	"head": "human_male_a",
	"hair": "default",
	"hair_color_index": 1,
	"beard": "none",
	"scar": "none",
	"skin_tone": "default",
	"padawan_braid": "none",
	"hood": "up",
	"wear_robe": true,
	"robe_tint_index": 0,
	"tunic_tint_index": 0,
	"hilt": "guardian",
	"blade_color": "blue",
}

const ROBE_KEYWORDS := ["robe", "cloak", "tunic", "cloth", "fabric", "tabard", "trousers", "collar_liner", "armored_body", "coat", "hood", "garment", "sash", "wrap"]
const NON_ROBE_KEYWORDS := [
	"skin", "face", "head", "eye", "hair", "hand", "teeth", "tongue", "lash", "brow", "beard",
	"metal", "leather", "boot", "sole", "belt", "buckle", "clasp", "pouch", "gold", "gunmetal",
	"lekku", "montral", "horn", "mask", "glove", "gear", "neck_seal",
]
## Standalone outer-cloak mesh identifiers toggled by `wear_robe` (keeps Sentinel combined body visible).
const OUTER_ROBE_VIS_KEYWORDS := ["outer rove", "outer_rove", "outer_robe", "outer robe", "jedi_outer_robe_wool"]
## Outer robe / cloak / coat / sentinel coat surfaces tinted by `robe_tint_index`.
const OUTER_ROBE_KEYWORDS := [
	"outer rove", "outer_rove", "outer_robe", "outer robe",
	"jedi_outer_robe_wool", "jedi_sentinel_coat_wool", "cloak",
]
## Inner tunic / outer tunic / tabards / trousers / armored under-suit surfaces tinted by `tunic_tint_index`.
const TUNIC_KEYWORDS := [
	"inner_tunic", "outer_tunic", "inner tunic", "outer tunic", "tunic",
	"tabard", "trousers", "collar_liner", "armored_body",
	"jedi_sentinel_tunic_wool", "jedi_sentinel_trousers",
]
const OUTER_TUNIC_COVERED_KEYWORDS := ["outer tunic covered", "outer_tunic_covered"]
const BUILTIN_HOOD_KEYWORDS := ["hooddown", "hood_down", "hood-down"]

## Minimal canonical socket bones (glTF model space) used when rig_spec.json can't be read.
const FALLBACK_BONES := [
	{"name": "Hips", "parent": "", "pos": Vector3(0.0, 1.02733, 0.0)},
	{"name": "Spine2", "parent": "Hips", "pos": Vector3(-0.00038, 1.37562, -0.0449)},
	{"name": "Neck", "parent": "Spine2", "pos": Vector3(-0.00054, 1.52488, -0.06415)},
	{"name": "Head", "parent": "Neck", "pos": Vector3(-0.00043, 1.57852, -0.05095)},
	{"name": "RightHand", "parent": "Spine2", "pos": Vector3(-0.61892, 1.13428, -0.05309)},
	{"name": "LeftHand", "parent": "Spine2", "pos": Vector3(0.61791, 1.13428, -0.06615)},
]
const FALLBACK_HEAD_PIVOT := Vector3(-0.00043, 1.57852, -0.05095)

## Customizer helper: when true, a Lightsaber is spawned in the right hand for previews.
@export var show_lightsaber: bool = false
## Customizer helper: apply GameConfig.player_jedi_profile automatically on _ready.
@export var auto_apply_player_profile: bool = false

var profile: Dictionary = {}
var body_root: Node3D
var skeleton: Skeleton3D
var head_attachment: BoneAttachment3D
var right_hand_attachment: BoneAttachment3D
var left_hand_attachment: BoneAttachment3D
var hips_attachment: BoneAttachment3D
var robe_cloth: RobeClothModifier
var facial_animator: JediFacialAnimator
var preview_lightsaber: Lightsaber
var hip_holster_saber: Lightsaber
var using_fallback_body: bool = false
var using_fallback_head: bool = false
var cloth_owner_body: Node3D = null

var _body_id: String = ""
var _head_id: String = ""
var _hair_id: String = ""
var _hair_color_index: int = -1
var _hair_in_hood: bool = false
var _beard_id: String = ""
var _scar_id: String = ""
var _skin_tone_id: String = ""
var _braid_id: String = ""
var _hood_id: String = ""
var _hip_saber_holstered: bool = false
var _tint_index: int = -1
var _tunic_tint_index: int = -1
var _wear_robe: bool = true
var _robe_vis_applied: bool = false
var _attachments: Dictionary = {}
var _parts: Dictionary = {}

static var _manifest_cache: Dictionary = {}
static var _manifest_loaded: bool = false
static var _rig_bones_cache: Array = []
## Shared tinted robe materials keyed by base material + tint (avoids per-Jedi material churn).
static var _tint_cache: Dictionary = {}
static var _hair_mat_cache: Dictionary = {}


func _ready() -> void:
	if auto_apply_player_profile and profile.is_empty():
		apply_profile(GameConfig.player_jedi_profile)


# ==============================================================================
# PUBLIC API
# ==============================================================================

## Applies (or incrementally updates) a Jedi profile:
## {"body", "head", "hood", "wear_robe", "robe_tint_index", "hilt", "blade_color"}. Missing keys use defaults.
func apply_profile(new_profile: Dictionary) -> void:
	var merged: Dictionary = DEFAULT_PROFILE.duplicate()
	for key in new_profile.keys():
		merged[key] = new_profile[key]
	profile = merged
	var body_id := str(profile["body"])
	var head_id := str(profile["head"])
	var wear_robe := bool(profile.get("wear_robe", true))
	var hood_id := str(profile["hood"])
	if not wear_robe:
		hood_id = "none"
	var tint_idx := int(profile["robe_tint_index"])
	var tunic_idx := int(profile.get("tunic_tint_index", 0))

	if body_root == null or not is_instance_valid(body_root) or body_id != _body_id:
		_build_body(body_id)
		_head_id = ""
		_hair_id = ""
		_hair_color_index = -1
		_beard_id = ""
		_scar_id = ""
		_skin_tone_id = ""
		_braid_id = ""
		_hood_id = ""
		_tint_index = -1
		_tunic_tint_index = -1
		_robe_vis_applied = false
	if head_id != _head_id:
		_build_head(head_id)
		_hair_id = ""
		_hair_color_index = -1
		_beard_id = ""
		_scar_id = ""
		_skin_tone_id = ""
		_braid_id = ""
		_hood_id = ""
	var head_entry := _get_manifest_entry(head_id)
	if wear_robe and hood_id == "up" and not _manifest_bool(head_entry, ["hood_compatible", "hood_up_allowed", "allows_hood"], true):
		hood_id = "down"
	var hood_changed := (hood_id != _hood_id)
	if hood_changed:
		_build_hood(hood_id)
		_tint_index = -1
		_tunic_tint_index = -1
	var req_hair := str(profile.get("hair", "default"))
	var req_hair_color := clampi(int(profile.get("hair_color_index", 1)), 0, GameConfig.HAIR_COLORS.size() - 1)
	var in_hood_up := wear_robe and hood_id == "up"
	var effective_hair := ""
	if GameConfig.head_supports_modular_hair(head_id):
		if req_hair == "default" or req_hair.is_empty():
			var cat_head := GameConfig.find_entry(GameConfig.HEAD_CATALOG, head_id)
			effective_hair = _manifest_string(head_entry, ["default_hair"], str(cat_head.get("default_hair", "")))
		else:
			effective_hair = req_hair
	if effective_hair != _hair_id or req_hair_color != _hair_color_index or in_hood_up != _hair_in_hood:
		_build_hair(effective_hair, req_hair_color, in_hood_up)
	# v1.31.0 P2: Modular Jedi Beards, Facial Scars, Skin Tone & Woven Padawan Braid
	var req_beard := str(profile.get("beard", "none"))
	var req_scar := str(profile.get("scar", "none"))
	var req_skin := str(profile.get("skin_tone", "default"))
	var req_braid := str(profile.get("padawan_braid", "none"))
	if req_beard != _beard_id or req_hair_color != _hair_color_index:
		_build_beard(req_beard, req_hair_color)
	if req_scar != _scar_id:
		_build_facial_scar(req_scar)
	if req_skin != _skin_tone_id:
		_apply_head_skin_tone(req_skin)
	if req_braid != _braid_id or req_hair_color != _hair_color_index:
		_build_padawan_braid(req_braid, req_hair_color)
	if not _robe_vis_applied or wear_robe != _wear_robe or hood_changed:
		_apply_outer_robe_visibility(wear_robe, hood_id)
		_tint_index = -1
		_tunic_tint_index = -1
	if tint_idx != _tint_index or tunic_idx != _tunic_tint_index:
		_apply_robe_and_tunic_tints(tint_idx, tunic_idx)
	_setup_robe_cloth(wear_robe)
	_update_preview_lightsaber()
	_sync_hip_holster_saber()
	appearance_changed.emit(profile)


## Forces a full rebuild of every part.
func rebuild() -> void:
	_body_id = ""
	body_root = null
	apply_profile(profile if not profile.is_empty() else DEFAULT_PROFILE)


func get_profile() -> Dictionary:
	return profile.duplicate()


func get_skeleton() -> Skeleton3D:
	return skeleton


func get_right_hand_attachment() -> BoneAttachment3D:
	return right_hand_attachment


func get_left_hand_attachment() -> BoneAttachment3D:
	return left_hand_attachment


func get_head_attachment() -> BoneAttachment3D:
	return head_attachment


func get_hilt_scene_path() -> String:
	var entry: Dictionary = GameConfig.find_entry(GameConfig.HILT_CATALOG, str(profile.get("hilt", DEFAULT_PROFILE["hilt"])))
	return str(entry.get("path", ""))


func get_blade_color_id() -> String:
	return str(profile.get("blade_color", DEFAULT_PROFILE["blade_color"]))


func get_blade_color() -> Color:
	return GameConfig.get_blade_color(get_blade_color_id())


func get_robe_tint() -> Color:
	var idx := clampi(int(profile.get("robe_tint_index", 0)), 0, GameConfig.ROBE_TINTS.size() - 1)
	return GameConfig.ROBE_TINTS[idx]


func get_tunic_tint() -> Color:
	var idx := clampi(int(profile.get("tunic_tint_index", 0)), 0, GameConfig.TUNIC_TINTS.size() - 1)
	return GameConfig.TUNIC_TINTS[idx]


## Local transform (relative to the right-hand BoneAttachment3D) that seats a saber hilt in the palm,
## with the hilt axis (+Y) pointing forward (+Z model space) in the rest T-pose.
func get_right_hand_grip_transform() -> Transform3D:
	return _compute_grip_transform(RIGHT_HAND_BONE)


func get_left_hand_grip_transform() -> Transform3D:
	return _compute_grip_transform(LEFT_HAND_BONE)


# ==============================================================================
# BODY
# ==============================================================================

func _build_body(body_id: String) -> void:
	var rescued := _rescue_foreign_children()
	_clear_all_parts()
	if body_root != null and is_instance_valid(body_root):
		if body_root.get_parent() == self:
			remove_child(body_root)
		body_root.queue_free()
	body_root = null
	skeleton = null
	_attachments.clear()
	head_attachment = null
	right_hand_attachment = null
	left_hand_attachment = null

	var entry: Dictionary = GameConfig.find_entry(GameConfig.BODY_CATALOG, body_id)
	var inst := _instantiate_glb(str(entry.get("path", "")))
	if inst != null:
		inst.name = "Body"
		inst.set_meta(PART_META, "body")
		add_child(inst)
		body_root = inst
		using_fallback_body = false
		skeleton = _find_skeleton(body_root)
	else:
		body_root = Node3D.new()
		body_root.name = "BodyFallback"
		body_root.set_meta(PART_META, "body")
		add_child(body_root)
		using_fallback_body = true
	if skeleton == null:
		skeleton = _build_fallback_skeleton()
		body_root.add_child(skeleton)
	robe_cloth = null
	_robe_vis_applied = false
	_body_id = body_id

	head_attachment = _get_or_create_attachment(HEAD_BONE)
	right_hand_attachment = _get_or_create_attachment(RIGHT_HAND_BONE)
	left_hand_attachment = _get_or_create_attachment(LEFT_HAND_BONE)
	hips_attachment = _get_or_create_attachment("Hips")
	_restore_foreign_children(rescued)


func _build_fallback_skeleton() -> Skeleton3D:
	var sk := Skeleton3D.new()
	sk.name = "Skeleton3D"
	sk.set_meta(PART_META, "fallback_skeleton")
	var bones := _get_rig_bones()
	var positions := {}
	for b in bones:
		var bd: Dictionary = b
		sk.add_bone(str(bd["name"]))
		positions[str(bd["name"])] = bd["pos"]
	for b in bones:
		var bd: Dictionary = b
		var idx := sk.find_bone(str(bd["name"]))
		var parent_name := str(bd["parent"])
		var parent_idx := sk.find_bone(parent_name) if parent_name != "" else -1
		var pos: Vector3 = bd["pos"]
		var local := pos
		if parent_idx >= 0:
			sk.set_bone_parent(idx, parent_idx)
			var ppos: Vector3 = positions[parent_name]
			local = pos - ppos
		sk.set_bone_rest(idx, Transform3D(Basis.IDENTITY, local))
	sk.reset_bone_poses()
	return sk


## Returns [{name, parent, pos(Vector3 glTF space)}] from rig_spec.json, or the minimal fallback set.
func _get_rig_bones() -> Array:
	if not _rig_bones_cache.is_empty():
		return _rig_bones_cache
	var out: Array = []
	if FileAccess.file_exists(RIG_SPEC_PATH):
		var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(RIG_SPEC_PATH))
		if parsed is Dictionary and (parsed as Dictionary).has("bones"):
			var bones_v: Variant = (parsed as Dictionary)["bones"]
			if bones_v is Array:
				for b in bones_v:
					if not (b is Dictionary):
						continue
					var bd: Dictionary = b
					var head_v: Variant = bd.get("head", null)
					if not (head_v is Array) or (head_v as Array).size() < 3:
						continue
					var h: Array = head_v
					# Blender (x, y, z) Z-up/-Y-forward -> glTF (x, z, -y) Y-up/+Z-forward.
					var pos := Vector3(float(h[0]), float(h[2]), -float(h[1]))
					var parent_v: Variant = bd.get("parent", null)
					out.append({"name": str(bd.get("name", "")), "parent": str(parent_v) if parent_v != null else "", "pos": pos})
	if out.is_empty():
		out = FALLBACK_BONES.duplicate(true)
	_rig_bones_cache = out
	return out


func _get_or_create_attachment(bone_name: String) -> BoneAttachment3D:
	if _attachments.has(bone_name):
		var raw_existing: Variant = _attachments[bone_name]
		if is_instance_valid(raw_existing) and raw_existing is BoneAttachment3D:
			return raw_existing as BoneAttachment3D
	if not is_instance_valid(skeleton) or skeleton.find_bone(bone_name) < 0:
		return null
	var att := BoneAttachment3D.new()
	att.name = "Socket_%s" % bone_name
	att.set_meta(PART_META, "socket")
	skeleton.add_child(att)
	att.bone_name = bone_name
	att.bone_idx = skeleton.find_bone(bone_name)
	# Seed the transform from the rest pose so sockets are correct before the first pose update.
	att.transform = skeleton.get_bone_global_pose(att.bone_idx)
	_attachments[bone_name] = att
	return att


func _rescue_foreign_children() -> Array:
	var rescued: Array = []
	for bone in _attachments.keys():
		var raw_att: Variant = _attachments[bone]
		if not is_instance_valid(raw_att) or not (raw_att is BoneAttachment3D):
			continue
		var att := raw_att as BoneAttachment3D
		for child in att.get_children():
			if not is_instance_valid(child) or child.has_meta(PART_META):
				continue
			var n3: Node3D = (child as Node3D) if child is Node3D else null
			rescued.append({"node": child, "bone": str(bone), "xf": n3.transform if n3 != null else Transform3D.IDENTITY})
			att.remove_child(child)
	return rescued


func _restore_foreign_children(rescued: Array) -> void:
	for r in rescued:
		var rd: Dictionary = r
		var raw_node: Variant = rd.get("node", null)
		if not is_instance_valid(raw_node) or not (raw_node is Node):
			continue
		var node := raw_node as Node
		var att := _get_or_create_attachment(str(rd["bone"]))
		var parent: Node = att if att != null else self
		parent.add_child(node)
		if node is Node3D:
			(node as Node3D).transform = rd["xf"]


# ==============================================================================
# HEAD & HOOD
# ==============================================================================

func _build_head(head_id: String) -> void:
	_clear_slot("head")
	_head_id = head_id
	var entry: Dictionary = GameConfig.find_entry(GameConfig.HEAD_CATALOG, head_id)
	var man := _get_manifest_entry(head_id)
	var catalog_path := _normalize_res_path(str(entry.get("path", "")))
	var path := _normalize_res_path(_manifest_string(man, ["path", "glb_path", "glb", "file"], catalog_path))
	var inst := _instantiate_glb(path)
	if inst == null and path != catalog_path:
		inst = _instantiate_glb(catalog_path)
	if inst == null:
		using_fallback_head = true
		return
	using_fallback_head = false
	inst.name = "Head_%s" % head_id
	_tag_subtree_meta(inst, "head")
	_fix_head_alpha_materials(inst)
	_attach_part("head", inst, _manifest_string(man, ["mount_bone", "bone"], HEAD_BONE), man)
	_setup_facial_animator(inst, head_id)


func _setup_facial_animator(head_inst: Node3D, head_id: String) -> void:
	if facial_animator == null or not is_instance_valid(facial_animator):
		facial_animator = JediFacialAnimator.new()
		facial_animator.name = "JediFacialAnimator"
		add_child(facial_animator)
	facial_animator.bind_head(head_inst, head_id)


func get_facial_animator() -> JediFacialAnimator:
	return facial_animator


func _build_hair(hair_id: String, color_idx: int, in_hood_up: bool = false) -> void:
	_clear_slot("hair")
	_hair_id = hair_id
	_hair_color_index = color_idx
	_hair_in_hood = in_hood_up
	if hair_id.is_empty() or hair_id == "default":
		return
	var entry: Dictionary = GameConfig.find_entry(GameConfig.HAIR_CATALOG, hair_id)
	var hair_path := _normalize_res_path(str(entry.get("path", "")))
	if hair_path.is_empty():
		return
	var inst := _instantiate_glb(hair_path)
	if inst == null:
		return
	inst.name = "Hair_%s" % hair_id
	_tag_subtree_meta(inst, "hair")
	_apply_hair_material(inst, color_idx, bool(entry.get("opaque", false)), in_hood_up)
	var hair_man := {}
	var head_man := _get_manifest_entry(_head_id)
	if head_man.has("hair_offset_godot"):
		hair_man["offset"] = head_man["hair_offset_godot"]
	if head_man.has("hair_scale_godot"):
		hair_man["scale"] = head_man["hair_scale_godot"]
	_attach_part("hair", inst, HEAD_BONE, hair_man)


func has_visible_hair_under_hood() -> bool:
	return _hair_in_hood and not _hair_id.is_empty() and _parts.has("hair") and not (_parts["hair"] as Array).is_empty()


func _tag_subtree_meta(node: Node, slot: String) -> void:
	node.set_meta(PART_META, slot)
	for child in node.get_children():
		_tag_subtree_meta(child, slot)


func _fix_head_alpha_materials(inst: Node3D) -> void:
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(inst, meshes)
	var low_head := _head_id.to_lower()
	var is_alien_keldor := low_head.contains("keldor")
	var is_alien_togruta := low_head.contains("togruta")
	for mi in meshes:
		if mi.mesh == null:
			continue
		for s in mi.mesh.get_surface_count():
			var label := _surface_label(mi, s)
			var orig := mi.mesh.surface_get_material(s) as BaseMaterial3D
			if orig == null:
				continue
			if label.contains("brow") or label.contains("lash"):
				var bm := orig.duplicate() as BaseMaterial3D
				bm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
				bm.alpha_scissor_threshold = 0.35
				bm.cull_mode = BaseMaterial3D.CULL_DISABLED
				mi.set_surface_override_material(s, bm)
			elif label.contains("goggle") or label.contains("lens") or label.contains("optical"):
				# Glossy dark polarized optical glass (Kel Dor antiox goggles) — crisp Fresnel clearcoat, ZERO skin SSS!
				var gm := orig.duplicate() as BaseMaterial3D
				gm.subsurf_scatter_enabled = false
				gm.roughness = minf(gm.roughness, 0.06)
				gm.metallic_specular = 0.94
				gm.clearcoat_enabled = true
				gm.clearcoat = 1.0
				gm.clearcoat_roughness = 0.02
				mi.set_surface_override_material(s, gm)
			elif label.contains("eye") or label.contains("cornea") or label.contains("iris") or label.contains("sclera"):
				# Wet cornea gloss + crisp corneal reflection for film-grade portraits.
				var em := orig.duplicate() as BaseMaterial3D
				em.metallic = 0.0
				em.roughness = 0.05
				em.metallic_specular = 0.92
				em.clearcoat_enabled = true
				em.clearcoat = 1.0
				em.clearcoat_roughness = 0.03
				mi.set_surface_override_material(s, em)
			elif (orig.metallic_texture == null and orig.metallic > 0.25) or _matches_keywords(label, [
				"metal", "gunmetal", "titanium", "bronze", "steel", "gold", "mask", "antiox",
				"respirator", "hardware", "conduit", "vent", "grille", "helmet", "visor",
				"horn", "circlet", "neckcap", "neck_cap", "hair", "beard", "teeth", "mouth_in", "cloth"
			]):
				# Preserve authored PBR hard-surface metals, antique bronze circlets, Akul teeth & dark neck caps!
				continue
			elif label.contains("lekku") or label.contains("montral") or label.contains("headcrown") or label.contains("crown"):
				# Matte organic Togruta montral/lekku hide: zero SSS/rim blowout under close lightsaber point lights!
				var lm := orig.duplicate() as BaseMaterial3D
				lm.subsurf_scatter_enabled = false
				lm.metallic = 0.0
				lm.metallic_specular = 0.22
				lm.rim_enabled = false
				if lm.roughness_texture == null:
					lm.roughness = clampf(lm.roughness, 0.66, 0.84)
				mi.set_surface_override_material(s, lm)
			else:
				# Hardware Godot 4.8 Subsurface Scattering Skin Mode + calibrated rim (never halve roughness_texture!).
				var sm := orig.duplicate() as BaseMaterial3D
				sm.metallic = minf(sm.metallic, 0.04)
				if is_alien_keldor:
					# Thick weathered leathery Kel Dor hide: zero screen-space pink SSS washout under close saber lights!
					sm.subsurf_scatter_enabled = false
					sm.metallic_specular = 0.24
					sm.rim_enabled = false
					if sm.roughness_texture == null:
						sm.roughness = clampf(sm.roughness, 0.64, 0.82)
				elif is_alien_togruta:
					# Rich burnt-terracotta Togruta skin: ultra-subtle warm SSS, zero rim washout under close saber lights!
					sm.subsurf_scatter_enabled = true
					sm.subsurf_scatter_skin_mode = true
					sm.subsurf_scatter_strength = 0.08
					sm.metallic_specular = 0.26
					sm.rim_enabled = false
					if sm.roughness_texture == null:
						sm.roughness = clampf(sm.roughness, 0.56, 0.72)
				else:
					sm.subsurf_scatter_enabled = true
					sm.subsurf_scatter_skin_mode = true
					sm.subsurf_scatter_strength = 0.42
					sm.rim_enabled = true
					sm.rim = 0.16
					sm.rim_tint = 0.45
					if sm.roughness_texture == null:
						sm.roughness = clampf(sm.roughness, 0.42, 0.62)
				mi.set_surface_override_material(s, sm)


func _apply_hair_material(inst: Node3D, color_idx: int, is_opaque: bool, in_hood_up: bool = false) -> void:
	var idx := clampi(color_idx, 0, GameConfig.HAIR_COLORS.size() - 1)
	var col: Color = GameConfig.HAIR_COLORS[idx]
	var hood_shader: Shader = null
	if in_hood_up and ResourceLoader.exists(HOOD_HAIR_SHADER_PATH):
		hood_shader = load(HOOD_HAIR_SHADER_PATH) as Shader
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(inst, meshes)
	for mi in meshes:
		if mi.mesh == null:
			continue
		for s in mi.mesh.get_surface_count():
			var base := mi.mesh.surface_get_material(s) as BaseMaterial3D
			if base == null:
				continue
			if in_hood_up and hood_shader != null:
				var skey := "hood_%d_%s_%d" % [base.get_instance_id(), col.to_html(), 1 if is_opaque else 0]
				var smat: Material = _hair_mat_cache.get(skey, null)
				if smat == null:
					var sh_mat := ShaderMaterial.new()
					sh_mat.shader = hood_shader
					sh_mat.set_shader_parameter("hair_color", col)
					sh_mat.set_shader_parameter("is_opaque", is_opaque)
					sh_mat.set_shader_parameter("alpha_scissor", 0.38)
					sh_mat.set_shader_parameter("roughness_val", 0.56)
					sh_mat.set_shader_parameter("hood_clip_enabled", true)
					if base.albedo_texture != null:
						sh_mat.set_shader_parameter("albedo_tex", base.albedo_texture)
						sh_mat.set_shader_parameter("has_albedo_tex", true)
					else:
						sh_mat.set_shader_parameter("has_albedo_tex", false)
					_hair_mat_cache[skey] = sh_mat
					smat = sh_mat
				mi.set_surface_override_material(s, smat)
				continue
			var key := "%d_%s_%d" % [base.get_instance_id(), col.to_html(), 1 if is_opaque else 0]
			var dup: Material = _hair_mat_cache.get(key, null)
			if dup == null:
				var std_dup := base.duplicate() as BaseMaterial3D
				std_dup.vertex_color_use_as_albedo = false
				std_dup.albedo_color = col
				std_dup.cull_mode = BaseMaterial3D.CULL_DISABLED
				std_dup.roughness = 0.56
				if not is_opaque:
					std_dup.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
					std_dup.alpha_scissor_threshold = 0.38
				else:
					std_dup.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
				_hair_mat_cache[key] = std_dup
				dup = std_dup
			mi.set_surface_override_material(s, dup)


func _build_hood(hood_id: String) -> void:
	_clear_slot("hood")
	_hood_id = hood_id
	if hood_id == "none" or hood_id.is_empty():
		return
	var entry: Dictionary = GameConfig.find_entry(GameConfig.HOOD_CATALOG, hood_id)
	var hood_path := str(entry.get("path", ""))
	if hood_path.is_empty():
		return
	var inst := _instantiate_glb(hood_path)
	if inst == null:
		return
	inst.name = "Hood_%s" % hood_id
	var hood_man := {}
	var head_man := _get_manifest_entry(_head_id)
	var hood_offset_v: Variant = head_man.get("hood_offset", null)
	if hood_offset_v != null:
		hood_man["offset"] = hood_offset_v
	var hood_scale_v: Variant = head_man.get("hood_scale", null)
	if hood_scale_v != null:
		hood_man["scale"] = hood_scale_v
	_attach_part("hood", inst, HEAD_BONE, hood_man)


## Skinned meshes are rebound to the body skeleton; rigid geometry is mounted on `bone_name`.
func _attach_part(slot: String, inst: Node3D, bone_name: String, man: Dictionary) -> void:
	var nodes: Array = []
	var skinned: Array[MeshInstance3D] = []
	_collect_skinned_meshes(inst, skinned)
	if skeleton != null and not skinned.is_empty():
		for mi in skinned:
			mi.get_parent().remove_child(mi)
			_clear_owner_recursive(mi)
			skeleton.add_child(mi)
			mi.transform = Transform3D.IDENTITY
			mi.skeleton = NodePath("..")
			mi.set_meta(PART_META, slot)
			nodes.append(mi)
		if not _has_geometry(inst):
			inst.free()
			_parts[slot] = nodes
			return
	inst.set_meta(PART_META, slot)
	var mount_parent: Node3D = _get_or_create_attachment(bone_name)
	if mount_parent == null:
		mount_parent = body_root if body_root != null else self
		mount_parent.add_child(inst)
		inst.transform = _compute_unboned_mount(man, inst)
	else:
		mount_parent.add_child(inst)
		inst.transform = _compute_mount_transform(bone_name, man, inst)
	nodes.append(inst)
	_parts[slot] = nodes


func _compute_mount_transform(bone_name: String, man: Dictionary, inst: Node3D) -> Transform3D:
	var idx := skeleton.find_bone(bone_name)
	if idx < 0:
		return _compute_unboned_mount(man, inst)
	var rest_model := _skeleton_to_model() * skeleton.get_bone_global_rest(idx)
	var origin_model := rest_model.origin if _is_pivot_authored(man, inst) else Vector3.ZERO
	var pivot_v: Variant = man.get("pivot_position", null)
	if pivot_v != null:
		origin_model = _to_vec3(pivot_v, origin_model)
	return rest_model.affine_inverse() * _part_transform(man, origin_model)


func _compute_unboned_mount(man: Dictionary, inst: Node3D) -> Transform3D:
	var origin_model := FALLBACK_HEAD_PIVOT if _is_pivot_authored(man, inst) else Vector3.ZERO
	return _part_transform(man, origin_model)


func _part_transform(man: Dictionary, origin_model: Vector3) -> Transform3D:
	var offset := Vector3.ZERO
	for key in ["mount_offset_godot", "offset", "mount_offset", "neck_offset"]:
		if man.has(key):
			offset = _to_vec3(man[key], Vector3.ZERO)
			break
	if man.has("offset_blender"):
		var ob := _to_vec3(man["offset_blender"], Vector3.ZERO)
		offset += Vector3(ob.x, ob.z, -ob.y)
	var rot_deg := Vector3.ZERO
	for key in ["rotation_deg", "rotation_degrees", "rotation"]:
		if man.has(key):
			rot_deg = _to_vec3(man[key], Vector3.ZERO)
			break
	var scale_v := Vector3.ONE
	if man.has("scale"):
		var s: Variant = man["scale"]
		if s is float or s is int:
			scale_v = Vector3.ONE * float(s)
		else:
			scale_v = _to_vec3(s, Vector3.ONE)
	var basis := Basis.from_euler(Vector3(deg_to_rad(rot_deg.x), deg_to_rad(rot_deg.y), deg_to_rad(rot_deg.z))).scaled(scale_v)
	return Transform3D(basis, origin_model + offset)


## True when the part's origin sits at the bone pivot (Head-pivot export), false when authored in full rig space.
func _is_pivot_authored(man: Dictionary, inst: Node3D) -> bool:
	var mode := _manifest_string(man, ["origin", "pivot", "pivot_mode", "origin_mode"], "").to_lower()
	if mode in ["rig", "rig_space", "model", "model_space", "feet", "world"]:
		return false
	if mode in ["head", "head_pivot", "bone", "pivot", "neck", "neck_pivot", "bone_pivot"]:
		return true
	var aabb := _estimate_aabb(inst, Transform3D.IDENTITY)
	return not (aabb.size.length() > 0.001 and aabb.get_center().y > 1.0)


func _compute_grip_transform(bone_name: String) -> Transform3D:
	if bone_name == LEFT_HAND_BONE:
		# LeftHand bone-local: -X = radial/thumb (blade +Y), +Y = wrist->knuckles (fist at 0.086),
		# +Z = out of palm (hilt centerline at 0.020).
		return Transform3D(
			Basis(Vector3(0.0, 1.0, 0.0), Vector3(-1.0, 0.0, 0.0), Vector3(0.0, 0.0, 1.0)),
			LEFT_GRIP_LOCAL_ORIGIN
		)
	# RightHand bone-local: +X = radial/thumb (blade +Y), +Y = wrist->knuckles (fist at 0.080),
	# +Z = out of palm (hilt centerline at 0.020). Offset -0.056 along +X seats RightHand on the
	# upper half of the 0.28m hilt (+0.056m) and LeftHand cleanly on the lower half (-0.068m).
	return Transform3D(
		Basis(Vector3(0.0, -1.0, 0.0), Vector3(1.0, 0.0, 0.0), Vector3(0.0, 0.0, 1.0)),
		RIGHT_GRIP_LOCAL_ORIGIN
	)


## Transform from skeleton space into body model space (accounts for Armature node transforms).
func _skeleton_to_model() -> Transform3D:
	var xf := Transform3D.IDENTITY
	var n: Node = skeleton
	while n != null and n != body_root and n != self:
		var n3 := n as Node3D
		if n3 != null:
			xf = n3.transform * xf
		n = n.get_parent()
	return xf


# ==============================================================================
# OUTER ROBE & INNER TUNIC TINTS
# ==============================================================================

func _apply_robe_tint(tint_idx: int) -> void:
	var tunic_idx := clampi(int(profile.get("tunic_tint_index", 0)), 0, GameConfig.TUNIC_TINTS.size() - 1)
	_apply_robe_and_tunic_tints(tint_idx, tunic_idx)


func _apply_robe_and_tunic_tints(robe_idx: int, tunic_idx: int) -> void:
	_tint_index = robe_idx
	_tunic_tint_index = tunic_idx
	if body_root == null:
		return
	var robe_tint := GameConfig.ROBE_TINTS[clampi(robe_idx, 0, GameConfig.ROBE_TINTS.size() - 1)] as Color
	var tunic_tint := GameConfig.TUNIC_TINTS[clampi(tunic_idx, 0, GameConfig.TUNIC_TINTS.size() - 1)] as Color
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(body_root, meshes)
	var body_meshes: Array[MeshInstance3D] = []
	var any_keyword := false
	var low_h_neck := _head_id.to_lower()
	for mi in meshes:
		var slot := str(mi.get_meta(PART_META, "body"))
		if slot == "head" or slot == "hair" or slot == "beard" or slot == "scar" or slot == "braid":
			continue
		var mi_low := String(mi.name).to_lower()
		var is_neck_liner := mi_low.contains("neck_liner") or mi_low.contains("collar_liner")
		if not is_neck_liner and mi.mesh != null:
			for ns in mi.mesh.get_surface_count():
				var nlbl := _surface_label(mi, ns)
				if nlbl.contains("collar_liner") or nlbl.contains("neck_liner"):
					is_neck_liner = true
					break
		if is_neck_liner:
			# Togruta & Kel Dor carry full sculpted alien necks extending down to Z=-0.122m into the V-neck tunic;
			# hide the generic grey neck-liner stub so it never pokes through their terracotta/ochre neck!
			mi.visible = not (low_h_neck.contains("togruta") or low_h_neck.contains("keldor"))
			if not mi.visible:
				continue
		if slot == "hood":
			_tint_surface_uniform(mi, robe_tint)
			continue
		body_meshes.append(mi)
		if mi.mesh != null:
			for s in mi.mesh.get_surface_count():
				var lbl := _surface_label(mi, s)
				if _matches_keywords(lbl, OUTER_ROBE_KEYWORDS) or _matches_keywords(lbl, TUNIC_KEYWORDS) or _matches_keywords(lbl, ROBE_KEYWORDS):
					any_keyword = true
	for mi in body_meshes:
		_tint_body_mesh(mi, robe_tint, tunic_tint, any_keyword)


func _tint_surface_uniform(mi: MeshInstance3D, tint: Color) -> void:
	if mi.mesh == null:
		return
	for s in mi.mesh.get_surface_count():
		var base := mi.mesh.surface_get_material(s) as BaseMaterial3D
		if base == null:
			continue
		base.vertex_color_use_as_albedo = false
		_apply_tinted_override(mi, s, base, tint, false)


func _tint_body_mesh(mi: MeshInstance3D, robe_tint: Color, tunic_tint: Color, require_keyword: bool) -> void:
	if mi.mesh == null:
		return
	for s in mi.mesh.get_surface_count():
		var base := mi.mesh.surface_get_material(s) as BaseMaterial3D
		if base == null:
			continue
		var label := _surface_label(mi, s)
		var is_outer_robe := _matches_keywords(label, OUTER_ROBE_KEYWORDS) or _matches_keywords(label, BUILTIN_HOOD_KEYWORDS)
		var is_tunic := (not is_outer_robe) and _matches_keywords(label, TUNIC_KEYWORDS)
		# Never let baked hem-weight COLOR_0 darken fallback StandardMaterial3D cloth surfaces.
		if is_outer_robe or is_tunic or _matches_keywords(label, ROBE_KEYWORDS):
			base.vertex_color_use_as_albedo = false
			if _matches_keywords(label, OUTER_ROBE_KEYWORDS):
				base.cull_mode = BaseMaterial3D.CULL_DISABLED
		# Always protect belts, boots, gloves, metal clasps, skin, hair, etc.
		if _matches_keywords(label, NON_ROBE_KEYWORDS):
			mi.set_surface_override_material(s, null)
			continue
		var chosen_tint: Color
		if is_outer_robe:
			chosen_tint = robe_tint
		elif is_tunic:
			chosen_tint = tunic_tint
		elif not require_keyword:
			chosen_tint = robe_tint
		elif _matches_keywords(label, ROBE_KEYWORDS):
			chosen_tint = robe_tint
		else:
			mi.set_surface_override_material(s, null)
			continue
		_apply_tinted_override(mi, s, base, chosen_tint, _matches_keywords(label, OUTER_ROBE_KEYWORDS))


func _apply_tinted_override(mi: MeshInstance3D, surface: int, base: BaseMaterial3D, tint: Color, double_sided: bool) -> void:
	if tint.is_equal_approx(Color(1, 1, 1)):
		mi.set_surface_override_material(surface, null)
		return
	var key := "%d_%s_%d" % [base.get_instance_id(), tint.to_html(), 1 if double_sided else 0]
	var dup: BaseMaterial3D = _tint_cache.get(key, null)
	if dup == null:
		dup = base.duplicate() as BaseMaterial3D
		dup.vertex_color_use_as_albedo = false
		if double_sided:
			dup.cull_mode = BaseMaterial3D.CULL_DISABLED
		dup.albedo_color = Color(base.albedo_color.r * tint.r, base.albedo_color.g * tint.g, base.albedo_color.b * tint.b, base.albedo_color.a)
		_tint_cache[key] = dup
	mi.set_surface_override_material(surface, dup)


func _surface_label(mi: MeshInstance3D, surface: int) -> String:
	var label := String(mi.name)
	var mat := mi.mesh.surface_get_material(surface)
	if mat != null:
		label += " " + mat.resource_name
	var arr := mi.mesh as ArrayMesh
	if arr != null:
		label += " " + arr.surface_get_name(surface)
	return label.to_lower()


func _matches_keywords(label: String, words: Array) -> bool:
	for w in words:
		if label.contains(str(w)):
			return true
	return false


func _apply_outer_robe_visibility(wear_robe: bool, effective_hood: String) -> void:
	_wear_robe = wear_robe
	_robe_vis_applied = true
	if body_root == null:
		return
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(body_root, meshes)
	for mi in meshes:
		var slot := str(mi.get_meta(PART_META, "body"))
		if slot == "head" or slot == "hood" or slot == "hair":
			continue
		var label := String(mi.name).to_lower()
		if mi.mesh != null:
			for s in mi.mesh.get_surface_count():
				label += " " + _surface_label(mi, s)
		if _matches_keywords(label, OUTER_TUNIC_COVERED_KEYWORDS):
			# Hide tunic faces covered by Outer rove when robed (0.0mm poke-through + cuts overdraw),
			# and show them seamlessly when wear_robe = false.
			mi.visible = not wear_robe
		elif _matches_keywords(label, OUTER_ROBE_VIS_KEYWORDS):
			mi.visible = wear_robe
			if mi.mesh != null:
				for s in mi.mesh.get_surface_count():
					var bm := mi.mesh.surface_get_material(s) as BaseMaterial3D
					if bm != null:
						bm.cull_mode = BaseMaterial3D.CULL_DISABLED
						bm.vertex_color_use_as_albedo = false
		elif _matches_keywords(label, BUILTIN_HOOD_KEYWORDS):
			mi.visible = wear_robe and effective_hood != "none"


func is_wearing_outer_robe() -> bool:
	return _wear_robe


func has_visible_outer_robe_mesh() -> bool:
	if body_root == null:
		return false
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(body_root, meshes)
	for mi in meshes:
		if not mi.visible:
			continue
		var slot := str(mi.get_meta(PART_META, "body"))
		if slot == "head" or slot == "hood" or slot == "hair":
			continue
		var label := String(mi.name).to_lower()
		if mi.mesh != null:
			for s in mi.mesh.get_surface_count():
				label += " " + _surface_label(mi, s)
		if _matches_keywords(label, OUTER_ROBE_VIS_KEYWORDS):
			return true
	return false


func _setup_robe_cloth(wear_robe: bool = true) -> void:
	if skeleton == null or body_root == null:
		return
	if robe_cloth == null or not is_instance_valid(robe_cloth) or robe_cloth.get_parent() != skeleton:
		if robe_cloth != null and is_instance_valid(robe_cloth):
			if robe_cloth.get_parent() != null:
				robe_cloth.get_parent().remove_child(robe_cloth)
			robe_cloth.queue_free()
		robe_cloth = RobeClothModifier.new()
		robe_cloth.name = "RobeClothModifier"
		robe_cloth.set_meta(PART_META, "cloth")
		skeleton.add_child(robe_cloth)
		robe_cloth.setup(skeleton, body_root, _body_id, cloth_owner_body, wear_robe)
	else:
		robe_cloth.owner_body = cloth_owner_body
		robe_cloth.bind_cloth_meshes(body_root, _body_id, wear_robe)
	if robe_cloth.get_parent() == skeleton:
		skeleton.move_child(robe_cloth, skeleton.get_child_count() - 1)


func set_cloth_owner(owner_node: Node3D) -> void:
	cloth_owner_body = owner_node
	if robe_cloth != null and is_instance_valid(robe_cloth):
		robe_cloth.owner_body = owner_node


## v1.31.0 P1: Streams sanctuary fountain / Coruscant rain hem wetness & siege soot into Jedi cloth.
func set_live_weathering(hem_wetness: float, soot_amount: float) -> void:
	if robe_cloth != null and is_instance_valid(robe_cloth) and robe_cloth.has_method("set_weathering"):
		robe_cloth.call("set_weathering", hem_wetness, soot_amount)


## v1.31.0 P2: Shows the Jedi's actual custom-forged lightsaber hilt hanging on their left hip belt D-ring when retracted!
func set_hip_saber_holstered(holstered: bool) -> void:
	_hip_saber_holstered = holstered
	_sync_hip_holster_saber()


func is_hip_saber_holstered() -> bool:
	return _hip_saber_holstered and hip_holster_saber != null and is_instance_valid(hip_holster_saber) and hip_holster_saber.visible


func _sync_hip_holster_saber() -> void:
	if not _hip_saber_holstered or show_lightsaber:
		if hip_holster_saber != null and is_instance_valid(hip_holster_saber):
			hip_holster_saber.visible = false
		return
	var parent: Node = hips_attachment if (hips_attachment != null and is_instance_valid(hips_attachment)) else body_root
	if parent == null:
		return
	if hip_holster_saber == null or not is_instance_valid(hip_holster_saber):
		hip_holster_saber = Lightsaber.new()
		hip_holster_saber.name = "BeltHolsterLightsaber"
		hip_holster_saber.start_ignited = false
		hip_holster_saber.set_meta(PART_META, "holster_saber")
	if hip_holster_saber.get_parent() != parent:
		if hip_holster_saber.get_parent() != null:
			hip_holster_saber.get_parent().remove_child(hip_holster_saber)
		parent.add_child(hip_holster_saber)
	# Hang cleanly at left hip belt D-ring (+X left in glTF model space, angled slightly back!)
	hip_holster_saber.transform = Transform3D(
		Basis.from_euler(Vector3(deg_to_rad(14.0), 0.0, deg_to_rad(172.0))),
		Vector3(0.185, -0.025, 0.025)
	)
	hip_holster_saber.apply_profile(profile)
	hip_holster_saber.retract(true)
	hip_holster_saber.visible = true


func _build_beard(beard_id: String, color_idx: int) -> void:
	_clear_slot("beard")
	_beard_id = beard_id
	if beard_id == "none" or beard_id.is_empty():
		return
	# Skip beards on helmets, Kel Dor breath-masks, or female heads
	var low_h := _head_id.to_lower()
	if low_h.contains("helmet") or low_h.contains("keldor") or low_h.contains("togruta") or low_h.contains("female"):
		return
	var entry := GameConfig.find_entry(GameConfig.JEDI_BEARD_CATALOG, beard_id)
	var bpath := str(entry.get("path", ""))
	if bpath.is_empty():
		return
	var inst := _instantiate_glb(bpath)
	if inst == null:
		return
	inst.name = "Beard_%s" % beard_id
	_apply_hair_material(inst, color_idx, true, false)
	_attach_part("beard", inst, HEAD_BONE, {"origin": "head_pivot"})


func _build_padawan_braid(braid_id: String, color_idx: int) -> void:
	_clear_slot("braid")
	_braid_id = braid_id
	if braid_id == "none" or braid_id.is_empty():
		return
	var low_h := _head_id.to_lower()
	if low_h.contains("helmet") or low_h.contains("togruta") or low_h.contains("keldor"):
		return
	var entry := GameConfig.find_entry(GameConfig.JEDI_BRAID_CATALOG, braid_id)
	var ppath := str(entry.get("path", ""))
	if ppath.is_empty():
		return
	var inst := _instantiate_glb(ppath)
	if inst == null:
		return
	inst.name = "PadawanBraid"
	# Tint ONLY the braided hair mesh, leaving the brushed-bronze & crimson honor clasps gleaming!
	var col: Color = GameConfig.HAIR_COLORS[clampi(color_idx, 0, GameConfig.HAIR_COLORS.size() - 1)]
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(inst, meshes)
	for mi in meshes:
		if String(mi.name).to_lower().contains("braid") and mi.mesh != null:
			for s in mi.mesh.get_surface_count():
				var base := mi.mesh.surface_get_material(s) as BaseMaterial3D
				if base != null:
					var dup := base.duplicate() as BaseMaterial3D
					dup.albedo_color = col
					mi.set_surface_override_material(s, dup)
	_attach_part("braid", inst, HEAD_BONE, {"origin": "head_pivot"})


func _build_facial_scar(scar_id: String) -> void:
	_clear_slot("scar")
	_scar_id = scar_id
	if scar_id == "none" or scar_id.is_empty():
		return
	var low_h := _head_id.to_lower()
	if low_h.contains("helmet") or low_h.contains("keldor"):
		return
	var root_n := Node3D.new()
	root_n.name = "FacialScar_%s" % scar_id
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.46, 0.21, 0.19, 0.92)
	mat.roughness = 0.42
	mat.metallic = 0.0
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	# Contoured slim vertical Skywalker eye-scar or veteran angled cheek scar seated flush on right cheek/brow (+Z front!)
	var scar_mi := MeshInstance3D.new()
	scar_mi.name = "ScarMesh"
	var cap := CapsuleMesh.new()
	cap.radius = 0.0022
	cap.height = 0.048 if scar_id == "eye_scar" else 0.040
	cap.radial_segments = 12
	cap.rings = 4
	scar_mi.mesh = cap
	scar_mi.material_override = mat
	scar_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if scar_id == "eye_scar":
		scar_mi.position = Vector3(-0.036, 0.106, 0.098)
		scar_mi.rotation_degrees = Vector3(-14.0, -24.0, 12.0)
	else:
		scar_mi.position = Vector3(0.044, 0.068, 0.094)
		scar_mi.rotation_degrees = Vector3(-12.0, 32.0, -52.0)
	scar_mi.scale = Vector3(1.0, 1.0, 0.35)
	root_n.add_child(scar_mi)
	_attach_part("scar", root_n, HEAD_BONE, {"origin": "head_pivot"})


func _apply_head_skin_tone(skin_id: String) -> void:
	_skin_tone_id = skin_id
	var head_nodes: Array = _parts.get("head", [])
	if head_nodes.is_empty():
		return
	var low_h := _head_id.to_lower()
	if low_h.contains("helmet") or low_h.contains("togruta") or low_h.contains("zabrak") or low_h.contains("keldor"):
		return
	var entry := GameConfig.find_entry(GameConfig.JEDI_SKIN_TONES, skin_id)
	var tint: Color = entry.get("tint", Color.WHITE) as Color
	for hn_raw: Variant in head_nodes:
		if not is_instance_valid(hn_raw) or not (hn_raw is Node3D):
			continue
		var n3 := hn_raw as Node3D
		var meshes: Array[MeshInstance3D] = []
		_collect_meshes(n3, meshes)
		for mi in meshes:
			if mi.mesh == null:
				continue
			for s in mi.mesh.get_surface_count():
				var lbl := _surface_label(mi, s)
				if lbl.contains("eye") or lbl.contains("lash") or lbl.contains("brow") or lbl.contains("hair") or lbl.contains("teeth") or lbl.contains("tongue"):
					continue
				var mat := mi.get_active_material(s) as BaseMaterial3D
				if mat != null:
					var dup := mat.duplicate() as BaseMaterial3D
					dup.albedo_color = tint
					mi.set_surface_override_material(s, dup)


# ==============================================================================
# PREVIEW LIGHTSABER (Customizer)
# ==============================================================================

func _update_preview_lightsaber() -> void:
	if not show_lightsaber:
		if preview_lightsaber != null and is_instance_valid(preview_lightsaber):
			preview_lightsaber.queue_free()
		preview_lightsaber = null
		return
	if preview_lightsaber == null or not is_instance_valid(preview_lightsaber):
		preview_lightsaber = Lightsaber.new()
		preview_lightsaber.name = "PreviewLightsaber"
	var has_rh := is_instance_valid(right_hand_attachment)
	var parent: Node = right_hand_attachment if has_rh else self
	if preview_lightsaber.get_parent() != parent:
		if preview_lightsaber.get_parent() != null:
			preview_lightsaber.get_parent().remove_child(preview_lightsaber)
		parent.add_child(preview_lightsaber)
	preview_lightsaber.transform = get_right_hand_grip_transform() if has_rh else Transform3D(Basis.IDENTITY, Vector3(-0.62, 1.1, 0.1))
	preview_lightsaber.apply_profile(profile)
	if not preview_lightsaber.is_ignited:
		preview_lightsaber.ignite(true)


# ==============================================================================
# MANIFEST
# ==============================================================================

static func _load_manifest() -> Dictionary:
	if _manifest_loaded:
		return _manifest_cache
	_manifest_loaded = true
	_manifest_cache = {}
	if not FileAccess.file_exists(HEADS_MANIFEST_PATH):
		return _manifest_cache
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(HEADS_MANIFEST_PATH))
	var list: Array = []
	if parsed is Dictionary:
		var d: Dictionary = parsed
		var heads_v: Variant = d.get("heads", null)
		var source: Variant = heads_v if heads_v != null else d
		if source is Array:
			list = source
		elif source is Dictionary:
			var sd: Dictionary = source
			for k in sd.keys():
				var v: Variant = sd[k]
				if v is Dictionary:
					var e: Dictionary = (v as Dictionary).duplicate()
					if not e.has("id"):
						e["id"] = str(k)
					list.append(e)
	elif parsed is Array:
		list = parsed
	for e in list:
		if e is Dictionary and (e as Dictionary).has("id"):
			_manifest_cache[str((e as Dictionary)["id"])] = e
	return _manifest_cache


## Clears the cached manifest (e.g. after the asset pipeline regenerates it).
static func reload_manifest() -> void:
	_manifest_loaded = false
	_manifest_cache = {}


func _get_manifest_entry(head_id: String) -> Dictionary:
	var m := _load_manifest()
	if m.has(head_id):
		return m[head_id]
	return {}


func _manifest_string(man: Dictionary, keys: Array, fallback: String) -> String:
	for k in keys:
		if man.has(k) and man[k] != null and str(man[k]) != "":
			return str(man[k])
	return fallback


func _manifest_bool(man: Dictionary, keys: Array, fallback: bool) -> bool:
	for k in keys:
		if man.has(k):
			return man[k] == true
	return fallback


func _to_vec3(v: Variant, fallback: Vector3) -> Vector3:
	if v is Vector3:
		return v
	if v is Array and (v as Array).size() >= 3:
		var a: Array = v
		return Vector3(float(a[0]), float(a[1]), float(a[2]))
	if v is Dictionary:
		var d: Dictionary = v
		return Vector3(float(d.get("x", fallback.x)), float(d.get("y", fallback.y)), float(d.get("z", fallback.z)))
	return fallback


# ==============================================================================
# HELPERS
# ==============================================================================

func _normalize_res_path(raw: String) -> String:
	var p := raw.strip_edges().replace("\\", "/")
	if p.is_empty():
		return ""
	if p.begins_with("res://") or p.begins_with("user://"):
		return p
	while p.begins_with("./"):
		p = p.substr(2)
	while p.begins_with("/"):
		p = p.substr(1)
	return "res://" + p


func _instantiate_glb(path: String) -> Node3D:
	path = _normalize_res_path(path)
	if path.is_empty():
		return null
	if ResourceLoader.exists(path):
		var scene := load(path) as PackedScene
		if scene != null:
			var node := scene.instantiate()
			var n3 := node as Node3D
			if n3 == null and node != null:
				node.free()
			return n3
	if not FileAccess.file_exists(path):
		return null
	var gltf_doc := GLTFDocument.new()
	var gltf_state := GLTFState.new()
	var abs_path := ProjectSettings.globalize_path(path)
	var err := gltf_doc.append_from_file(abs_path, gltf_state)
	if err != OK:
		return null
	var generated := gltf_doc.generate_scene(gltf_state)
	var g3 := generated as Node3D
	if g3 == null and generated != null:
		generated.free()
	return g3


func _find_skeleton(root: Node) -> Skeleton3D:
	if not is_instance_valid(root):
		return null
	if root is Skeleton3D:
		return root as Skeleton3D
	for child in root.get_children():
		var s := _find_skeleton(child)
		if s != null:
			return s
	return null


func _collect_meshes(root: Node, out: Array[MeshInstance3D]) -> void:
	if not is_instance_valid(root):
		return
	if root is MeshInstance3D:
		out.append(root as MeshInstance3D)
	for child in root.get_children():
		_collect_meshes(child, out)


func _collect_skinned_meshes(root: Node, out: Array[MeshInstance3D]) -> void:
	if not is_instance_valid(root):
		return
	if root is MeshInstance3D:
		var mi := root as MeshInstance3D
		if mi.skin != null:
			out.append(mi)
	for child in root.get_children():
		_collect_skinned_meshes(child, out)


func _has_geometry(root: Node) -> bool:
	if not is_instance_valid(root):
		return false
	if root is GeometryInstance3D:
		return true
	for child in root.get_children():
		if _has_geometry(child):
			return true
	return false


func _clear_owner_recursive(node: Node) -> void:
	if not is_instance_valid(node):
		return
	node.owner = null
	for child in node.get_children():
		_clear_owner_recursive(child)


func _estimate_aabb(node: Node, xf: Transform3D) -> AABB:
	var result := AABB()
	if not is_instance_valid(node):
		return result
	var has := false
	if node is MeshInstance3D:
		var mi := node as MeshInstance3D
		if mi.mesh != null:
			result = xf * mi.mesh.get_aabb()
			has = true
	for child in node.get_children():
		if not is_instance_valid(child):
			continue
		var child_xf := xf * (child as Node3D).transform if child is Node3D else xf
		var sub := _estimate_aabb(child, child_xf)
		if sub.size.length() > 0.0:
			result = sub if not has else result.merge(sub)
			has = true
	return result


func _clear_slot(slot: String) -> void:
	if not _parts.has(slot):
		return
	for n_raw: Variant in _parts[slot]:
		if is_instance_valid(n_raw) and n_raw is Node:
			var node := n_raw as Node
			if node.get_parent() != null:
				node.get_parent().remove_child(node)
			node.queue_free()
	_parts.erase(slot)


func _clear_all_parts() -> void:
	for slot in _parts.keys():
		_clear_slot(str(slot))
	_parts.clear()
