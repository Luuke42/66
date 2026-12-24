class_name TrooperController
extends CharacterBase
## 501st Legion Phase II Clone Trooper controller.
##
## DualShock 4 / Keyboard+Mouse:
##   L2 / RMB          Aim (Division shoulder zoom in TPV, ADS zoom in FPV, pop-up/lean in cover)
##   R2 / LMB          Fire DC-15S (0.135 s interval, recoil, BlasterBolt toward crosshair)
##   R1 / E            Take cover / leave cover (The Division style)
##   X  / Space        Vault (0.40-1.32 m) / climb (1.32-2.35 m) / tactical hop
##   O  / Alt          Tap (< 0.25 s): Battlefront combat roll. Hold (>= 0.25 s): toggle crouch
##   Ctrl              Toggle crouch immediately (keyboard)
##   Square / F        DC-15S rifle-butt melee bash (1.8 m arc, 30 dmg, knockback)
##   Triangle / T      Tactical under-barrel flashlight ON/OFF
##   D-Pad Down / V    First-person / third-person toggle
##   L3 / Shift        Sprint toggle
##
## Plugs into CharacterBase hooks: `_gather_input` (local player input), `_always_tick` (timers,
## AI intent, aim), `_physics_tick` (writes velocity; base calls move_and_slide), `_post_move`.
##
## AI command surface (used by TrooperAI): ai_set_move, ai_set_aim, ai_clear_aim, ai_try_fire,
## ai_toggle_flashlight, ai_set_flashlight, ai_take_cover, ai_exit_cover, ai_roll,
## ai_vault_or_climb, ai_melee, ai_set_crouch.
##
## 501st skins (GameConfig.CLONE_SKIN_CATALOG): `trooper_skin_id` picks the skin at spawn;
## `apply_clone_skin()` swaps it live (texture-only when the base GLB is shared, full model
## rebuild with skeleton/animation/weapon re-bind when the skin ships its own GLB, e.g. Kix).

signal weapon_fired(origin: Vector3, direction: Vector3)
signal flashlight_toggled(enabled: bool)
signal first_person_toggled(enabled: bool)
signal cover_changed(active: bool, cover_type: String)
signal combat_rolled(direction: Vector3)
signal melee_swung()

const MODEL_PATH := "res://assets/characters/clone_501st.glb"
const ANIM_LIB_PATH := "res://assets/animations/trooper_anim_lib.glb"
const BLASTER_PATH := "res://assets/weapons/dc15s_blaster.glb"
const SIDEARM_PATH := "res://assets/weapons/dc17_sidearm.glb"
const WEAPONS_MANIFEST_PATH := "res://assets/weapons/weapons_manifest.json"
const BOLT_SCENE_PATH := "res://scenes/combat/blaster_bolt.tscn"
const CLONE_MODEL_NODE_NAME := "Clone501st"
const DEFAULT_SKIN_ID := "standard_501st"
const BattleDirectorScript := preload("res://scripts/ai/battle_director.gd")

## Accepted key aliases for per-material texture overrides in skin entries.
const SKIN_TEXTURE_SLOT_ALIASES := {
	"albedo": ["albedo", "albedo_texture", "base_color", "basecolor"],
	"roughness": ["roughness", "roughness_texture"],
	"normal": ["normal", "normal_texture", "normal_map"],
	"metallic": ["metallic", "metallic_texture"],
	"emission": ["emission", "emission_texture", "emissive"],
}
const SKIN_FLAT_PARTS := ["armor", "helmet"]

const WALK_SPEED := 2.25
const SPRINT_SPEED := 4.55
const CROUCH_SPEED := 1.40
const AIM_SPEED := 1.45
const GROUND_ACCEL := 9.5
const GROUND_DECEL := 10.5
const SPRINT_ACCEL := 7.2
const PIVOT_BRAKE_MULT := 1.9
const AIR_ACCEL := 3.5
const TURN_RATE := 6.2
const SPRINT_TURN_RATE := 4.6
const AIM_TURN_RATE := 8.8

const FIRE_INTERVAL := 0.135
const HIP_SPREAD_DEG := 1.5
const ADS_SPREAD_DEG := 0.5
const FPV_ADS_SPREAD_DEG := 0.3
const AIM_RAY_LENGTH := 250.0
const AIM_RAY_MASK := 1 | 2 | 4
const AI_MAX_FIRE_ANGLE_DEG := 60.0
const RECOIL_PITCH_DEG := 0.92
const RECOIL_YAW_DEG := 0.38

const ROLL_SPEED := 7.6
const ROLL_DURATION := 0.56
const ROLL_RECOVERY := 0.26
const ROLL_TAP_MAX := 0.25

const CROUCH_HEIGHT := 1.15

const MELEE_RANGE := 1.8
const MELEE_DAMAGE := 30.0
const MELEE_ARC_DEG := 75.0
const MELEE_DURATION := 0.62
const MELEE_HIT_TIME := 0.2
const MELEE_KNOCKBACK := 6.5

const FLASHLIGHT_RANGE := 28.0
const FLASHLIGHT_ANGLE := 30.0
const FLASHLIGHT_ENERGY := 5.5
const FLASHLIGHT_COLOR := Color(0.92, 0.96, 1.0)

const DC15S_LENGTH_M := 0.68
const DC17_LENGTH_M := 0.24
const FPV_HIP_OFFSET := Vector3(0.17, -0.19, -0.42)
const FPV_ADS_OFFSET := Vector3(0.0, -0.105, -0.34)
const TPV_READY_OFFSET := Vector3(0.2, 1.3, -0.32)
const DUST_COLOR := Color(0.62, 0.56, 0.48)
const MUZZLE_FLASH_COLOR := Color(0.38, 0.7, 1.0)

@export var bolt_damage: float = -1.0 ## > 0 overrides the BlasterBolt default damage.
## 501st skin id from GameConfig.CLONE_SKIN_CATALOG. Empty = resolve from GameConfig at spawn.
@export var trooper_skin_id: String = ""

## Shared across all troopers so 28 clones reuse one texture / material per skin.
static var _skin_texture_cache: Dictionary = {}
static var _skin_material_cache: Dictionary = {}
static var _runtime_gltf_cache: Dictionary = {}
static var _weapons_manifest_cache: Dictionary = {}
static var _weapons_manifest_loaded: bool = false

var cover_system: CoverSystem = null
var climb_vault: ClimbVaultSystem = null

var is_first_person: bool = false
var is_aiming: bool = false
var flashlight_on: bool = false
var in_cover: bool = false
var is_rolling: bool = false
var vr_rig: Node3D = null
var _vr_wall_crouched: bool = false
var _vr_two_hand_active: bool = false
var _vr_cover_normal: Vector3 = Vector3.BACK
var _vr_weapon_saved_parent: Node = null
var _vr_muzzle_rise: float = 0.0
var _vr_prev_rifle_local: Vector3 = Vector3.ZERO
var _vr_has_prev_rifle: bool = false
var _vr_melee_cd: float = 0.0
## Extra AI inaccuracy (degrees), driven by TrooperAI.
var ai_spread_deg: float = 0.0

var _capsule_crouched: bool = false
var _crouch_toggle: bool = false
var _climb_saved_mask: int = CHARACTER_COLLISION_MASK

var _hand_attach: BoneAttachment3D = null
var _weapon_pivot: Node3D = null
var _weapon_model: Node3D = null
var _muzzle: Marker3D = null
var _flashlight: SpotLight3D = null
var _muzzle_flash: OmniLight3D = null
var _sidearm: Node3D = null
var _holster_root: Node3D = null
var _bolt_scene: PackedScene = null

var _model_node: Node3D = null
var _current_skin_id: String = ""
var _current_skin_glb: String = ""

var _fire_cd: float = 0.0
var _kick: float = 0.0
var _muzzle_flash_t: float = 0.0
var _blind_fire_t: float = 0.0
var _want_fire: bool = false
var _roll_t: float = 0.0
var _roll_dir: Vector3 = Vector3.ZERO
var _roll_cd: float = 0.0
var _roll_midpoint_done: bool = false
var _air_time: float = 0.0
var _was_on_floor: bool = true
var _land_recover_t: float = 0.0
var _melee_t: float = 0.0
var _melee_hit_done: bool = true
var _roll_btn_down: bool = false
var _roll_btn_t: float = 0.0
var _roll_btn_consumed: bool = false
var _footstep_t: float = 0.0
var _grab_panic_burst_cd: float = 0.0
var _grab_panic_shots_left: int = 0
var _grab_panic_shot_cd: float = 0.0
var _grab_panic_shots_fired: int = 0

var _move_input: Vector2 = Vector2.ZERO
var _move_world: Vector3 = Vector3.ZERO
var _ai_move: Vector3 = Vector3.ZERO
var _ai_move_age: float = 99.0
var _ai_sprint: bool = false
var _ai_aim_point: Vector3 = Vector3.ZERO
var _ai_has_aim: bool = false
var _ai_aiming: bool = false
var _aim_point: Vector3 = Vector3.ZERO
var _aim_dir: Vector3 = Vector3.FORWARD
var _cover_res: Dictionary = {}
var perf_lod_tier: int = 0
var _lod_frame_idx: int = 0
var _lod_anim_accum: float = 0.0
var _ai_flashlight_budget_ok: bool = true


# =============================================================================
# Setup
# =============================================================================

func _ready() -> void:
	team = "trooper"
	_spawn_model()
	if ResourceLoader.exists(ANIM_LIB_PATH) and not animation_library_paths.has(ANIM_LIB_PATH):
		var paths := animation_library_paths.duplicate()
		paths.append(ANIM_LIB_PATH)
		animation_library_paths = paths
	super()
	for g in ["trooper", "troopers", "character", "characters"]:
		if not is_in_group(g):
			add_to_group(g)
	_setup_weapons()
	_setup_systems()
	if ResourceLoader.exists(BOLT_SCENE_PATH):
		_bolt_scene = load(BOLT_SCENE_PATH) as PackedScene
	_aim_dir = get_facing_direction()
	_aim_point = get_aim_origin() + _aim_dir * 20.0
	_lod_frame_idx = abs(get_instance_id()) % 6


## Instantiates the 501st Phase II clone (skin-specific GLB + texture overrides) under VisualRoot
## before CharacterBase discovers the Skeleton3D / AnimationPlayer and merges the animation library.
func _spawn_model() -> void:
	var vr := get_node_or_null("VisualRoot") as Node3D
	if vr == null:
		vr = Node3D.new()
		vr.name = "VisualRoot"
		add_child(vr)
	var entry := _get_skin_entry(_resolve_skin_id())
	_current_skin_id = str(entry.get("id", DEFAULT_SKIN_ID))
	trooper_skin_id = _current_skin_id
	var existing := _find_first(vr, "Skeleton3D")
	if existing != null:
		# Scene-authored clone model: keep it and only apply the skin textures.
		_model_node = _direct_child_of(vr, existing) as Node3D
		_current_skin_glb = MODEL_PATH
		_apply_skin_textures(vr, entry)
		return
	var glb := resolve_skin_glb_path(entry)
	var model := instantiate_clone_skin_model(glb)
	if model == null and glb != MODEL_PATH:
		glb = MODEL_PATH
		model = instantiate_clone_skin_model(MODEL_PATH)
	if model == null:
		return
	model.name = CLONE_MODEL_NODE_NAME
	vr.add_child(model)
	_model_node = model
	_current_skin_glb = glb
	_apply_skin_textures(model, entry)


# -----------------------------------------------------------------------------
# 501st skins (texture overrides + optional per-skin GLB)
# -----------------------------------------------------------------------------

## Switches this trooper to another 501st skin at runtime.
## Same base GLB: textures are swapped in place (no animation / weapon rebuild).
## Different GLB (e.g. Kix once clone_kix.glb exists): the clone model is rebuilt and the
## skeleton, animations, DC-15S / DC-17 weapons, flashlight and FPV visibility are re-bound.
func apply_clone_skin(skin_id: String) -> void:
	var entry := _get_skin_entry(skin_id)
	var resolved_id := str(entry.get("id", DEFAULT_SKIN_ID))
	trooper_skin_id = resolved_id
	if not is_node_ready() or visual_root == null:
		return # _spawn_model() picks trooper_skin_id up in _ready().
	var target_glb := resolve_skin_glb_path(entry)
	if _model_node != null and is_instance_valid(_model_node) and target_glb == _current_skin_glb:
		_apply_skin_textures(_model_node, entry)
		_current_skin_id = resolved_id
		return
	_rebuild_clone_model(entry, target_glb)


func get_clone_skin_id() -> String:
	return _current_skin_id


func get_clone_skin_glb() -> String:
	return _current_skin_glb


func _resolve_skin_id() -> String:
	if not trooper_skin_id.strip_edges().is_empty():
		return trooper_skin_id.strip_edges()
	if is_player_controlled:
		return GameConfig.player_trooper_skin
	if GameConfig.randomize_npc_trooper_skins and not GameConfig.CLONE_SKIN_CATALOG.is_empty():
		var idx := randi() % GameConfig.CLONE_SKIN_CATALOG.size()
		return str(GameConfig.CLONE_SKIN_CATALOG[idx]["id"])
	return DEFAULT_SKIN_ID


func _get_skin_entry(skin_id: String) -> Dictionary:
	var entry: Dictionary = GameConfig.get_clone_skin_entry(skin_id)
	return entry if not entry.is_empty() else {"id": DEFAULT_SKIN_ID, "glb_path": MODEL_PATH}


## GLB for a skin entry; falls back to the standard 501st clone while a skin GLB is still building.
static func resolve_skin_glb_path(skin_entry: Dictionary) -> String:
	var glb_path := str(skin_entry.get("glb_path", MODEL_PATH)).strip_edges()
	if glb_path.is_empty():
		return MODEL_PATH
	if not ResourceLoader.exists(glb_path) and not FileAccess.file_exists(glb_path):
		return MODEL_PATH
	return glb_path


## Imported GLB via ResourceLoader; a freshly written GLB without .import cache is parsed at runtime.
## Public static helper so the customizer studio preview shares the exact same loader.
static func instantiate_clone_skin_model(glb_path: String) -> Node3D:
	if ResourceLoader.exists(glb_path):
		var ps := load(glb_path) as PackedScene
		if ps != null:
			return ps.instantiate() as Node3D
		return null
	if not FileAccess.file_exists(glb_path):
		return null
	if _runtime_gltf_cache.has(glb_path):
		return (_runtime_gltf_cache[glb_path] as PackedScene).instantiate() as Node3D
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
		_runtime_gltf_cache[glb_path] = packed
		root.free()
		return packed.instantiate() as Node3D
	return root


static func _set_owner_recursive(node: Node, owner_root: Node) -> void:
	for child in node.get_children():
		child.owner = owner_root
		_set_owner_recursive(child, owner_root)


## Returns true if the skin's dedicated GLB or at least one custom texture file is present on disk
## (always true for standard_501st). Used by the customizer UI to report pending asset status cleanly.
static func has_custom_skin_assets(skin_entry: Dictionary) -> bool:
	var sid := str(skin_entry.get("id", DEFAULT_SKIN_ID))
	if sid == DEFAULT_SKIN_ID:
		return true
	var raw_glb := str(skin_entry.get("glb_path", MODEL_PATH)).strip_edges()
	if not raw_glb.is_empty() and raw_glb != MODEL_PATH:
		if ResourceLoader.exists(raw_glb) or FileAccess.file_exists(raw_glb):
			return true
	var overrides := _collect_skin_overrides(skin_entry)
	var exact: Dictionary = overrides.get("exact", {})
	for slots_v in exact.values():
		if slots_v is Dictionary:
			for p in (slots_v as Dictionary).values():
				if _skin_path_exists(str(p)):
					return true
	var flat: Dictionary = overrides.get("flat", {})
	for slots_v in flat.values():
		if slots_v is Dictionary:
			for p in (slots_v as Dictionary).values():
				if _skin_path_exists(str(p)):
					return true
	return false


static func _skin_path_exists(path: String) -> bool:
	if path.is_empty():
		return false
	if ResourceLoader.exists(path):
		return true
	var abs_path := ProjectSettings.globalize_path(path) if path.begins_with("res://") or path.begins_with("user://") else path
	return FileAccess.file_exists(abs_path)


func _rebuild_clone_model(entry: Dictionary, glb_path: String) -> void:
	var keep_flashlight := flashlight_on
	_teardown_weapons()
	if _model_node != null and is_instance_valid(_model_node):
		# Detach immediately so refresh_visual_nodes() cannot rediscover the old skeleton.
		if _model_node.get_parent() != null:
			_model_node.get_parent().remove_child(_model_node)
		_model_node.queue_free()
	_model_node = null
	_current_skin_id = str(entry.get("id", DEFAULT_SKIN_ID))
	var used_glb := glb_path
	var model := instantiate_clone_skin_model(glb_path)
	if model == null and glb_path != MODEL_PATH:
		used_glb = MODEL_PATH
		model = instantiate_clone_skin_model(MODEL_PATH)
	if model != null and visual_root != null:
		model.name = CLONE_MODEL_NODE_NAME
		visual_root.add_child(model)
		_model_node = model
		_current_skin_glb = used_glb
		_apply_skin_textures(model, entry)
	# Re-bind skeleton + animation library through the CharacterBase helpers.
	if anim_player != null and is_instance_valid(anim_player):
		anim_player.stop()
	refresh_visual_nodes()
	for path in animation_library_paths:
		load_animation_library(path)
	if anim_player != null and anim_player.has_method("clear_caches"):
		anim_player.call("clear_caches")
	_current_anim = ""
	_setup_weapons()
	if keep_flashlight and _flashlight != null:
		_flashlight.visible = true
	_update_weapon_pose()
	if not is_dead:
		_update_animation()
	_refresh_first_person_visibility()


func _teardown_weapons() -> void:
	for n in [_weapon_pivot, _hand_attach, _holster_root]:
		if n == null or not is_instance_valid(n):
			continue
		var node := n as Node
		if node != null:
			if node.get_parent() != null:
				node.get_parent().remove_child(node)
			node.queue_free()
	_weapon_pivot = null
	_hand_attach = null
	_holster_root = null
	_weapon_model = null
	_muzzle = null
	_flashlight = null
	_muzzle_flash = null
	_sidearm = null


## FPV keeps the clone body / helmet shadow-only while the DC-15S (group "fpv_visible") stays visible.
func _refresh_first_person_visibility() -> void:
	if camera_rig != null and is_instance_valid(camera_rig) and camera_rig.has_method("refresh_first_person_visibility"):
		camera_rig.refresh_first_person_visibility()


func _apply_skin_textures(model_root: Node, skin_entry: Dictionary) -> void:
	apply_skin_textures_to(model_root, skin_entry)


## Applies a skin entry's texture overrides to every clone mesh under `model_root`.
## Reads `material_overrides` ({material_name: {albedo/roughness/normal: path}}) or, when that is
## empty, the flat `armor_*` / `helmet_*` keys matched against material names. Imported shared
## materials are never mutated: each surface gets a cached duplicate as surface override, and an
## empty override restores the original material. Static so the customizer preview can reuse it.
static func apply_skin_textures_to(model_root: Node, skin_entry: Dictionary) -> void:
	if model_root == null:
		return
	var overrides := _collect_skin_overrides(skin_entry)
	var stack: Array[Node] = [model_root]
	while not stack.is_empty():
		var n: Node = stack.pop_back()
		if n is BoneAttachment3D:
			continue # Weapons / holsters ride on bone attachments: never re-skin them.
		for c in n.get_children():
			stack.append(c)
		var mi := n as MeshInstance3D
		if mi == null or mi.mesh == null:
			continue
		for s in mi.mesh.get_surface_count():
			_apply_surface_skin(mi, s, overrides)


static func _collect_skin_overrides(skin_entry: Dictionary) -> Dictionary:
	var exact := {}
	var raw_mo: Variant = skin_entry.get("material_overrides", {})
	if raw_mo is Dictionary:
		for key in (raw_mo as Dictionary).keys():
			var slots: Variant = (raw_mo as Dictionary)[key]
			if slots is Dictionary:
				exact[str(key).to_lower()] = _normalize_skin_slots(slots)
	var flat := {}
	if exact.is_empty():
		for part in SKIN_FLAT_PARTS:
			var part_slots := {}
			for slot in SKIN_TEXTURE_SLOT_ALIASES.keys():
				var p := str(skin_entry.get("%s_%s" % [part, slot], "")).strip_edges()
				if not p.is_empty():
					part_slots[slot] = p
			flat[part] = part_slots
	return {"exact": exact, "flat": flat}


static func _normalize_skin_slots(raw: Dictionary) -> Dictionary:
	var out := {}
	for slot in SKIN_TEXTURE_SLOT_ALIASES.keys():
		for alias in SKIN_TEXTURE_SLOT_ALIASES[slot]:
			var p := str(raw.get(alias, "")).strip_edges()
			if not p.is_empty():
				out[slot] = p
				break
	return out


static func _apply_surface_skin(mi: MeshInstance3D, surface: int, overrides: Dictionary) -> void:
	var base := _get_base_surface_material(mi, surface) as BaseMaterial3D
	if base == null:
		return
	var mat_name := base.resource_name
	var surf_name := (mi.mesh as ArrayMesh).surface_get_name(surface) if mi.mesh is ArrayMesh else ""
	if mat_name.is_empty():
		mat_name = surf_name
	var lname := mat_name.to_lower()
	var lsurf := surf_name.to_lower()
	var slots: Dictionary = {}
	var exact: Dictionary = overrides.get("exact", {})
	if not exact.is_empty():
		slots = exact.get(lname, {})
		if slots.is_empty() and not lsurf.is_empty():
			slots = exact.get(lsurf, {})
	else:
		var flat: Dictionary = overrides.get("flat", {})
		var combined := "%s %s" % [lname, lsurf]
		if combined.contains("helmet"):
			slots = flat.get("helmet", {})
		elif combined.contains("armor") or combined.contains("armour"):
			slots = flat.get("armor", {})
	var loaded := {}
	var key_parts: PackedStringArray = []
	for slot in slots.keys():
		var tex := _load_skin_texture(str(slots[slot]))
		if tex != null:
			loaded[slot] = tex
			key_parts.append("%s=%s" % [slot, slots[slot]])
	if loaded.is_empty():
		_restore_surface_material(mi, surface)
		return
	key_parts.sort()
	var cache_key := "%d|%s" % [base.get_instance_id(), ";".join(key_parts)]
	var mat := _skin_material_cache.get(cache_key, null) as BaseMaterial3D
	if mat == null:
		mat = base.duplicate() as BaseMaterial3D
		if loaded.has("albedo"):
			mat.albedo_texture = loaded["albedo"]
		if loaded.has("roughness"):
			mat.roughness_texture = loaded["roughness"]
			mat.roughness = 1.0
		if loaded.has("normal"):
			mat.normal_enabled = true
			mat.normal_texture = loaded["normal"]
		if loaded.has("metallic"):
			mat.metallic_texture = loaded["metallic"]
			mat.metallic = 1.0
		if loaded.has("emission"):
			mat.emission_enabled = true
			mat.emission_texture = loaded["emission"]
			if mat.emission.get_luminance() < 0.01:
				mat.emission = Color.WHITE
		_skin_material_cache[cache_key] = mat
	mi.set_surface_override_material(surface, mat)


static func _get_base_surface_material(mi: MeshInstance3D, surface: int) -> Material:
	var meta_key := "o66_skin_base_%d" % surface
	if mi.has_meta(meta_key):
		return mi.get_meta(meta_key) as Material
	var existing := mi.get_surface_override_material(surface)
	var base: Material = existing if existing != null else mi.mesh.surface_get_material(surface)
	if base != null:
		mi.set_meta(meta_key, base)
		mi.set_meta("o66_skin_base_override_%d" % surface, existing != null)
	return base


static func _restore_surface_material(mi: MeshInstance3D, surface: int) -> void:
	var meta_key := "o66_skin_base_%d" % surface
	if not mi.has_meta(meta_key):
		return
	var was_override := bool(mi.get_meta("o66_skin_base_override_%d" % surface, false))
	mi.set_surface_override_material(surface, mi.get_meta(meta_key) as Material if was_override else null)


## Imported texture when the .import cache exists, raw PNG/JPG fallback while it is still building.
static func _load_skin_texture(path: String) -> Texture2D:
	if path.is_empty():
		return null
	if _skin_texture_cache.has(path):
		return _skin_texture_cache[path] as Texture2D
	var tex: Texture2D = null
	if ResourceLoader.exists(path):
		tex = ResourceLoader.load(path) as Texture2D
	if tex == null:
		var abs_path := ProjectSettings.globalize_path(path) if path.begins_with("res://") or path.begins_with("user://") else path
		if FileAccess.file_exists(abs_path):
			var img := Image.load_from_file(abs_path)
			if img != null and not img.is_empty():
				if not img.has_mipmaps() and not img.is_compressed():
					img.generate_mipmaps()
				tex = ImageTexture.create_from_image(img)
	if tex != null:
		_skin_texture_cache[path] = tex
	return tex


static func _direct_child_of(ancestor: Node, descendant: Node) -> Node:
	var n := descendant
	while n != null and n.get_parent() != ancestor:
		n = n.get_parent()
	return n


func _setup_systems() -> void:
	cover_system = get_node_or_null("CoverSystem") as CoverSystem
	if cover_system == null:
		cover_system = CoverSystem.new()
		cover_system.name = "CoverSystem"
		add_child(cover_system)
	climb_vault = get_node_or_null("ClimbVaultSystem") as ClimbVaultSystem
	if climb_vault == null:
		climb_vault = ClimbVaultSystem.new()
		climb_vault.name = "ClimbVaultSystem"
		add_child(climb_vault)
	cover_system.cover_entered.connect(_on_cover_entered)
	cover_system.cover_exited.connect(_on_cover_exited)
	climb_vault.action_started.connect(_on_climb_vault_started)
	climb_vault.action_finished.connect(_on_climb_vault_finished)


# -----------------------------------------------------------------------------
# Weapons (DC-15S in right hand, DC-17 holstered on right hip, flashlight)
# -----------------------------------------------------------------------------

func _setup_weapons() -> void:
	var manifest := _read_manifest()
	var rifle_cfg := _manifest_entry(manifest, ["dc15s_blaster", "dc15s", "DC15S", "dc-15s"])
	var pistol_cfg := _manifest_entry(manifest, ["dc17_sidearm", "dc17", "DC17", "dc-17"])

	_weapon_pivot = Node3D.new()
	_weapon_pivot.name = "WeaponPivot"
	# CameraRig hides the body in FPV except nodes in "fpv_visible": keep the DC-15S on screen.
	_weapon_pivot.add_to_group("fpv_visible")
	var hand_idx := skeleton.find_bone("RightHand") if skeleton != null else -1
	if hand_idx >= 0:
		_hand_attach = BoneAttachment3D.new()
		_hand_attach.name = "RightHandAttachment"
		_hand_attach.bone_name = "RightHand"
		skeleton.add_child(_hand_attach)
		_hand_attach.add_child(_weapon_pivot)
	else:
		add_child(_weapon_pivot)
	# Aim-aligned weapon: position follows the hand bone, orientation follows the crosshair.
	_weapon_pivot.top_level = true
	_weapon_pivot.global_transform = Transform3D(global_transform.basis, global_transform * TPV_READY_OFFSET)

	var align := Node3D.new()
	align.name = "DC15SAlign"
	_weapon_pivot.add_child(align)
	if ResourceLoader.exists(BLASTER_PATH):
		var ps := load(BLASTER_PATH) as PackedScene
		if ps != null:
			_weapon_model = ps.instantiate() as Node3D
			if _weapon_model != null:
				_weapon_model.name = "DC15S"
				align.add_child(_weapon_model)
	_apply_weapon_alignment(align, rifle_cfg, DC15S_LENGTH_M)

	var muzzle_pos := Vector3(0.0, 0.095, -0.53)
	var light_pos := Vector3(0.0, 0.066, -0.485)
	var bounds := _local_aabb(align, _weapon_pivot)
	if bounds.size != Vector3.ZERO and rifle_cfg.is_empty():
		var c := bounds.get_center()
		muzzle_pos = Vector3(c.x, c.y + bounds.size.y * 0.18, bounds.position.z)
		light_pos = Vector3(c.x, bounds.position.y + bounds.size.y * 0.28, bounds.position.z + bounds.size.z * 0.24)
	for key in ["muzzle_godot", "muzzle_offset", "muzzle"]:
		if rifle_cfg.has(key):
			muzzle_pos = align.transform * _vec3(rifle_cfg[key], muzzle_pos)
			break
	for key in ["flashlight_godot", "flashlight_offset", "flashlight", "underbarrel_offset"]:
		if rifle_cfg.has(key):
			light_pos = align.transform * _vec3(rifle_cfg[key], light_pos)
			break
	# Exported socket nodes inside the glb win over manifest numbers.
	var inv := _weapon_pivot.global_transform.affine_inverse()
	if _weapon_model != null:
		var m_node := _weapon_model.find_child("Muzzle", true, false) as Node3D
		if m_node != null:
			muzzle_pos = inv * m_node.global_position
		var f_node := _weapon_model.find_child("Flashlight", true, false) as Node3D
		if f_node != null:
			light_pos = inv * f_node.global_position

	_muzzle = Marker3D.new()
	_muzzle.name = "Muzzle"
	_muzzle.position = muzzle_pos
	_weapon_pivot.add_child(_muzzle)

	_flashlight = SpotLight3D.new()
	_flashlight.name = "TacticalFlashlight"
	_flashlight.position = light_pos
	_flashlight.spot_range = FLASHLIGHT_RANGE
	_flashlight.spot_angle = FLASHLIGHT_ANGLE
	_flashlight.spot_angle_attenuation = 0.85
	_flashlight.light_energy = FLASHLIGHT_ENERGY
	_flashlight.light_color = FLASHLIGHT_COLOR
	_flashlight.light_volumetric_fog_energy = 0.6 if is_player_controlled else 0.20
	_flashlight.shadow_enabled = false # GTX 1650 budget: up to 28 troopers carry lights.
	_flashlight.visible = false
	_weapon_pivot.add_child(_flashlight)

	_muzzle_flash = OmniLight3D.new()
	_muzzle_flash.name = "MuzzleFlash"
	_muzzle_flash.position = muzzle_pos
	_muzzle_flash.omni_range = 7.5 if is_player_controlled else 5.5
	_muzzle_flash.omni_attenuation = 1.3
	_muzzle_flash.light_specular = 0.95
	_muzzle_flash.light_volumetric_fog_energy = 2.2 if is_player_controlled else 0.0
	_muzzle_flash.light_color = MUZZLE_FLASH_COLOR
	_muzzle_flash.light_energy = 0.0
	_muzzle_flash.shadow_enabled = false
	_muzzle_flash.visible = false
	_weapon_pivot.add_child(_muzzle_flash)

	_setup_sidearm(pistol_cfg)


func _setup_sidearm(cfg: Dictionary) -> void:
	if not ResourceLoader.exists(SIDEARM_PATH) or visual_root == null:
		return
	var ps := load(SIDEARM_PATH) as PackedScene
	if ps == null:
		return
	var holster := Node3D.new()
	holster.name = "HipHolster"
	# Model space (glTF): character faces +Z, character right is -X. Barrel (-Z) points down.
	var desired := Transform3D(Basis(Vector3(-1, 0, 0), Vector3(0, 0, 1), Vector3(0, 1, 0)), Vector3(-0.215, 0.93, 0.03))
	var bone_name := ""
	if skeleton != null:
		for candidate in ["RightUpLeg", "Hips"]:
			if skeleton.find_bone(candidate) >= 0:
				bone_name = candidate
				break
	if bone_name != "":
		var attach := BoneAttachment3D.new()
		attach.name = "HipHolsterAttachment"
		attach.bone_name = bone_name
		skeleton.add_child(attach)
		attach.add_child(holster)
		_holster_root = attach
		var bone_rest := skeleton.get_bone_global_rest(skeleton.find_bone(bone_name))
		var skel_from_visual := skeleton.global_transform.affine_inverse() * visual_root.global_transform
		holster.transform = bone_rest.affine_inverse() * skel_from_visual * desired
	else:
		visual_root.add_child(holster)
		_holster_root = holster
		holster.transform = desired
	var align := Node3D.new()
	align.name = "DC17Align"
	holster.add_child(align)
	_sidearm = ps.instantiate() as Node3D
	if _sidearm == null:
		return
	_sidearm.name = "DC17"
	align.add_child(_sidearm)
	_apply_weapon_alignment(align, cfg, DC17_LENGTH_M)
	for child in _sidearm.find_children("*", "MeshInstance3D", true, false):
		var mi := child as MeshInstance3D
		if mi != null:
			mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


## Orients/scales a weapon glb so its barrel points along -Z with the grip at the origin.
## weapons_manifest.json convention: Godot/glTF blasters already have grip at origin, muzzle -Z, up +Y.
func _apply_weapon_alignment(align: Node3D, cfg: Dictionary, target_length: float) -> void:
	var manifest_axes := cfg.has("muzzle_godot") or cfg.has("grip_origin")
	var default_rot := Vector3.ZERO if manifest_axes else Vector3(0.0, 180.0, 0.0)
	var rot_deg := _vec3(cfg.get("rotation_deg", cfg.get("model_rotation_deg", null)), default_rot)
	align.rotation_degrees = rot_deg
	if cfg.has("length_m"):
		target_length = float(cfg["length_m"])
	if cfg.has("scale"):
		align.scale = Vector3.ONE * float(cfg["scale"])
	var parent := align.get_parent() as Node3D
	var bounds := _local_aabb(align, parent)
	if bounds.size == Vector3.ZERO:
		return
	if not cfg.has("scale"):
		var length := maxf(bounds.size.z, 0.001)
		if length < target_length * 0.5 or length > target_length * 2.0:
			align.scale = Vector3.ONE * (target_length / length)
			bounds = _local_aabb(align, parent)
	var grip_key := ""
	for key in ["grip_origin", "grip_offset", "grip"]:
		if cfg.has(key):
			grip_key = key
			break
	if grip_key != "":
		var grip := _vec3(cfg[grip_key], Vector3.ZERO)
		align.position = -(align.transform.basis * grip)
	else:
		var c := bounds.get_center()
		align.position -= c - Vector3(0.0, 0.02, -bounds.size.z * 0.18)


func _read_manifest() -> Dictionary:
	if _weapons_manifest_loaded:
		return _weapons_manifest_cache
	_weapons_manifest_loaded = true
	if not FileAccess.file_exists(WEAPONS_MANIFEST_PATH):
		return _weapons_manifest_cache
	var f := FileAccess.open(WEAPONS_MANIFEST_PATH, FileAccess.READ)
	if f == null:
		return _weapons_manifest_cache
	var parsed = JSON.parse_string(f.get_as_text())
	f.close()
	if typeof(parsed) == TYPE_DICTIONARY:
		_weapons_manifest_cache = parsed
	return _weapons_manifest_cache


func _manifest_entry(manifest: Dictionary, keys: Array) -> Dictionary:
	var pools: Array = [manifest]
	if manifest.get("weapons") is Dictionary:
		pools.append(manifest["weapons"])
	for pool in pools:
		for k in keys:
			if (pool as Dictionary).get(k) is Dictionary:
				return pool[k]
	if manifest.get("weapons") is Array:
		for entry in manifest["weapons"]:
			if entry is Dictionary and keys.has(str(entry.get("id", ""))):
				return entry
	return {}


# =============================================================================
# CharacterBase hooks
# =============================================================================

func _gather_input(delta: float) -> void:
	if _has_local_input():
		_read_player_input(delta)


func _always_tick(delta: float) -> void:
	_fire_cd = maxf(_fire_cd - delta, 0.0)
	_roll_cd = maxf(_roll_cd - delta, 0.0)
	_blind_fire_t = maxf(_blind_fire_t - delta, 0.0)
	_land_recover_t = maxf(_land_recover_t - delta, 0.0)
	_ai_move_age += delta
	if not is_on_floor():
		_air_time += delta
	if not _has_local_input():
		_read_ai_intent()
	_update_aim_target()
	if not _has_local_input():
		aim_direction_override = _aim_dir
	if is_force_grabbed and not is_dead:
		_tick_force_grab_panic_fire(delta)
	# Knockback / stagger / Force grip / ragdoll interrupts kinematic actions so the base state machine owns the body.
	if is_force_grabbed or is_force_held or is_thrown() or stun_timer > 0.0 or is_ragdoll_active():
		_interrupt_actions()


func _physics_tick(delta: float) -> void:
	if climb_vault.is_active():
		if climb_vault.step(self, delta):
			velocity = Vector3.ZERO # step() already placed the body on the arc.
		return
	if is_rolling:
		_tick_roll(delta)
	elif cover_system.in_cover:
		_tick_cover(delta)
	else:
		_tick_locomotion(delta)
	_tick_melee(delta)
	if _want_fire:
		_try_fire()
	_update_capsule()


func _post_move(delta: float) -> void:
	var on_floor := is_on_floor()
	if on_floor and not _was_on_floor and _air_time > 0.28 and not is_rolling:
		var impact_t := clampf((_air_time - 0.28) / 0.65, 0.0, 1.0)
		_land_recover_t = lerpf(0.15, 0.28, impact_t)
		velocity.x *= 0.55
		velocity.z *= 0.55
		if _has_local_input() and camera_rig != null and camera_rig.has_method("add_landing_dip"):
			camera_rig.call("add_landing_dip", lerpf(0.10, 0.22, impact_t))
		AudioManager.play_footstep("trooper", global_position, -7.0)
	if on_floor:
		_air_time = 0.0
	_was_on_floor = on_floor
	if is_rolling and _roll_t >= ROLL_DURATION:
		_end_roll()
	_update_animation()
	_update_footsteps(delta)


func _on_damaged(amount: float, attacker: Node, hit_pos: Vector3, knockback: Vector3) -> void:
	super(amount, attacker, hit_pos, knockback)
	if NetworkManager.is_authority():
		BattleDirectorScript.report_event("damage", global_position)
		if not is_player_controlled:
			var ai := get_node_or_null("TrooperAI")
			if ai != null and ai.has_method("on_damaged"):
				ai.call("on_damaged", attacker)


func _on_death(killer: Node) -> void:
	super(killer)
	_interrupt_actions()
	set_flashlight(false, false)
	_set_aiming(false)
	_want_fire = false


func _on_force_state_changed() -> void:
	super()
	if is_force_grabbed or is_force_held:
		_interrupt_actions()
	if is_force_grabbed:
		_grab_panic_burst_cd = randf_range(0.25, 0.50)
		_grab_panic_shots_left = 0
		_grab_panic_shot_cd = 0.0


func _tick_force_grab_panic_fire(delta: float) -> void:
	if _has_local_input():
		if _want_fire and _fire_cd <= 0.0:
			_fire_force_grab_panic_shot()
		return
	if _grab_panic_shots_left > 0:
		_grab_panic_shot_cd -= delta
		if _grab_panic_shot_cd <= 0.0 and _fire_cd <= 0.0:
			_fire_force_grab_panic_shot()
			_grab_panic_shots_left -= 1
			_grab_panic_shot_cd = randf_range(0.15, 0.22)
	else:
		_grab_panic_burst_cd -= delta
		if _grab_panic_burst_cd <= 0.0:
			_grab_panic_shots_left = randi_range(2, 4)
			_grab_panic_shot_cd = 0.0
			_grab_panic_burst_cd = randf_range(0.55, 1.05)


func _fire_force_grab_panic_shot() -> bool:
	_update_weapon_pose()
	var origin: Vector3
	if _muzzle != null and is_instance_valid(_muzzle) and _muzzle.is_inside_tree():
		origin = _muzzle.global_position
	else:
		var vbasis := visual_root.global_basis if visual_root != null else global_basis
		origin = get_chest_position() + (vbasis * Vector3(-0.35, 0.05, 0.45))
	var raw_dir: Vector3
	if _weapon_pivot != null and is_instance_valid(_weapon_pivot) and _weapon_pivot.is_inside_tree():
		raw_dir = -_weapon_pivot.global_transform.basis.z.normalized()
	else:
		var vbasis2 := visual_root.global_basis if visual_root != null else global_basis
		raw_dir = (vbasis2 * Vector3(-0.15, 0.12, 1.0)).normalized()
	var dir := _apply_spread(raw_dir, 7.5)
	_spawn_bolt(origin, dir)
	# Force Unleashed physical recoil torque whips and spins the levitating trooper.
	var lever := origin - get_chest_position()
	var recoil := -dir
	var phys_torque := lever.cross(recoil)
	var yaw_sign := 1.0 if phys_torque.y >= 0.0 else -1.0
	var spin_kick := phys_torque * 10.0 + Vector3(randf_range(-1.8, 1.8), yaw_sign * 3.8, randf_range(-1.5, 1.5))
	add_force_spin_impulse(spin_kick, recoil * 1.65)
	_fire_cd = FIRE_INTERVAL
	_kick = 1.0
	_muzzle_flash_t = 0.08
	_grab_panic_shots_fired += 1
	AudioManager.play_3d("blaster_dc15s", origin, -2.0)
	VfxManager.spawn_spark_burst(origin, MUZZLE_FLASH_COLOR, 4)
	weapon_fired.emit(origin, dir)
	return true


func get_hud_state() -> Dictionary:
	var s := super()
	s["flashlight_on"] = flashlight_on
	s["in_cover"] = is_in_cover()
	s["cover_type"] = cover_system.cover_type if cover_system != null else "none"
	s["peek"] = cover_system.peek_state if cover_system != null else "none"
	s["aiming"] = is_aiming
	s["first_person"] = is_first_person
	s["rolling"] = is_rolling
	s["climbing"] = climb_vault != null and climb_vault.is_active()
	s["climb_action"] = climb_vault.get_action_type() if climb_vault != null else "none"
	s["meleeing"] = _melee_t > 0.0
	s["crouching"] = is_crouching
	return s


func set_perf_lod_tier(tier: int) -> void:
	var target_tier := 0 if is_player_controlled else clampi(tier, 0, 2)
	if target_tier == perf_lod_tier:
		return
	perf_lod_tier = target_tier
	if _holster_root != null and is_instance_valid(_holster_root):
		_holster_root.visible = (target_tier == 0)
	if anim_player != null and is_instance_valid(anim_player):
		if target_tier == 0:
			anim_player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_IDLE
			_lod_anim_accum = 0.0
		else:
			anim_player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
			_lod_anim_accum = 0.0
	var bias := 1.0 if target_tier == 0 else (0.65 if target_tier == 1 else 0.45)
	if _model_node != null and is_instance_valid(_model_node):
		for child in _model_node.find_children("*", "MeshInstance3D", true, false):
			var mi := child as MeshInstance3D
			if mi != null:
				mi.lod_bias = bias


func set_ai_flashlight_budget_allowed(allowed: bool) -> void:
	_ai_flashlight_budget_ok = allowed
	if _flashlight != null and is_instance_valid(_flashlight):
		_flashlight.visible = flashlight_on and (is_player_controlled or _ai_flashlight_budget_ok)


func _process(delta: float) -> void:
	_lod_frame_idx = (_lod_frame_idx + 1) % 6
	_vr_melee_cd = maxf(0.0, _vr_melee_cd - delta)
	_vr_muzzle_rise = move_toward(_vr_muzzle_rise, 0.0, delta * 0.45)
	if perf_lod_tier >= 1 and anim_player != null and is_instance_valid(anim_player) and not is_dead and not is_ragdoll_active():
		_lod_anim_accum += delta
		var stride := 2 if perf_lod_tier == 1 else 3
		if (_lod_frame_idx % stride) == 0:
			anim_player.advance(_lod_anim_accum)
			_lod_anim_accum = 0.0
			_update_weapon_pose(delta)
	else:
		if anim_player != null and is_instance_valid(anim_player) and anim_player.callback_mode_process == AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL:
			anim_player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_IDLE
			_lod_anim_accum = 0.0
		_update_weapon_pose(delta)
	_kick = move_toward(_kick, 0.0, delta * 9.0)
	if _muzzle_flash != null:
		_muzzle_flash_t = maxf(_muzzle_flash_t - delta, 0.0)
		_muzzle_flash.visible = _muzzle_flash_t > 0.0
		var k := clampf(_muzzle_flash_t / 0.08, 0.0, 1.0)
		_muzzle_flash.light_energy = 5.2 * k if _muzzle_flash_t > 0.0 else 0.0


# -----------------------------------------------------------------------------
# Input / intent
# -----------------------------------------------------------------------------

func _has_local_input() -> bool:
	return is_player_controlled and is_locally_simulated()


func _read_player_input(delta: float) -> void:
	if GameConfig.gameplay_input_blocked:
		_move_input = Vector2.ZERO
		_move_world = Vector3.ZERO
		_want_fire = false
		_roll_btn_down = false
		_set_aiming(false)
		return
	if vr_rig != null and is_instance_valid(vr_rig) and vr_rig.has_method("get_move_input_world"):
		_move_world = vr_rig.call("get_move_input_world") as Vector3
		_move_input = Vector2.ZERO
		_want_fire = bool(vr_rig.call("is_right_trigger_pressed"))
		_set_aiming(_vr_two_hand_active)
		return
	_move_input = Input.get_vector("move_left", "move_right", "move_forward", "move_back")
	var fwd := _view_flat_forward()
	var right := Vector3.UP.cross(-fwd).normalized()
	_move_world = (right * _move_input.x + fwd * -_move_input.y).limit_length(1.0)

	if Input.is_action_just_pressed("sprint_toggle"):
		_crouch_toggle = false
		is_sprinting = not is_sprinting
	_set_aiming(Input.is_action_pressed("trooper_aim"))
	_want_fire = Input.is_action_pressed("trooper_shoot")
	if _want_fire and cover_system.in_cover:
		_blind_fire_t = 0.35

	if Input.is_action_just_pressed("trooper_cover"):
		toggle_cover()
	if Input.is_action_just_pressed("trooper_vault_climb"):
		vault_or_climb(_move_world if _move_world.length() > 0.3 else Vector3.ZERO)
	if Input.is_action_just_pressed("trooper_crouch_kb"):
		toggle_crouch()
	if Input.is_action_just_pressed("trooper_melee"):
		start_melee()
	if Input.is_action_just_pressed("trooper_flashlight"):
		toggle_flashlight()
	if Input.is_action_just_pressed("trooper_toggle_fpv"):
		toggle_first_person()

	# Circle: quick tap (< 0.25 s) = combat roll, hold (>= 0.25 s) = crouch toggle.
	if Input.is_action_just_pressed("trooper_roll_crouch"):
		_roll_btn_down = true
		_roll_btn_t = 0.0
		_roll_btn_consumed = false
	if _roll_btn_down:
		_roll_btn_t += delta
		if not _roll_btn_consumed and _roll_btn_t >= ROLL_TAP_MAX:
			_roll_btn_consumed = true
			toggle_crouch()
		if not Input.is_action_pressed("trooper_roll_crouch"):
			_roll_btn_down = false
			if not _roll_btn_consumed:
				start_roll(_move_world)


func _read_ai_intent() -> void:
	_want_fire = false
	if _ai_move_age > 0.3:
		_ai_move = Vector3.ZERO
	_move_world = _ai_move
	is_sprinting = _ai_sprint and _ai_move.length() > 0.3 and not _ai_aiming and not is_crouching
	_set_aiming(_ai_aiming and _ai_has_aim)
	# Map the world move onto cover-local input (AI view is assumed to face the cover).
	if cover_system != null and cover_system.in_cover:
		_move_input = Vector2(_move_world.dot(cover_system.cover_tangent), _move_world.dot(cover_system.cover_normal))
	else:
		_move_input = Vector2.ZERO


func _update_aim_target() -> void:
	var eye := get_aim_origin()
	if _has_local_input() and camera_rig != null and is_instance_valid(camera_rig):
		var dir := camera_rig.get_aim_ray_direction()
		var from := camera_rig.get_camera_position()
		# Start the ray level with the trooper so geometry between camera and trooper is ignored.
		from += dir * maxf(dir.dot(eye - from), 0.0)
		var to := from + dir * AIM_RAY_LENGTH
		var q := PhysicsRayQueryParameters3D.create(from, to, AIM_RAY_MASK, [get_rid()])
		var hit := get_world_3d().direct_space_state.intersect_ray(q)
		_aim_point = hit["position"] if not hit.is_empty() else to
	elif _ai_has_aim:
		_aim_point = _ai_aim_point
	else:
		var f := _move_world if _move_world.length() > 0.2 else get_facing_direction()
		_aim_point = eye + f.normalized() * 20.0
	var d := _aim_point - eye
	if d.length_squared() > 0.0004:
		_aim_dir = d.normalized()


func _view_flat_forward() -> Vector3:
	if camera_rig != null and is_instance_valid(camera_rig):
		return camera_rig.get_flat_forward()
	return get_facing_direction()


# -----------------------------------------------------------------------------
# Movement states (write velocity only; CharacterBase calls move_and_slide)
# -----------------------------------------------------------------------------

func _tick_locomotion(delta: float) -> void:
	if is_sprinting and (_move_world.length() < 0.2 or is_aiming or _want_fire or _melee_t > 0.0):
		is_sprinting = false
	var speed := WALK_SPEED
	if is_crouching:
		speed = CROUCH_SPEED
	elif is_aiming:
		speed = AIM_SPEED
	elif is_sprinting:
		speed = SPRINT_SPEED
	if _melee_t > 0.0:
		speed *= 0.25
	if _land_recover_t > 0.0:
		speed *= 0.5
	var target_v := _move_world * speed
	var hv := Vector3(velocity.x, 0.0, velocity.z)
	var accel := AIR_ACCEL
	if is_on_floor():
		if target_v.length_squared() < 0.0001:
			accel = GROUND_DECEL
		elif is_sprinting and not is_crouching and not is_aiming:
			accel = SPRINT_ACCEL
		else:
			accel = GROUND_ACCEL
		var h_len := hv.length()
		if h_len > 2.4 and target_v.length_squared() > 0.01:
			if (hv / h_len).dot(target_v.normalized()) < -0.35:
				accel *= PIVOT_BRAKE_MULT
	hv = hv.move_toward(target_v, accel * delta)
	velocity.x = hv.x
	velocity.z = hv.z
	apply_gravity(delta)
	var face := _move_world
	var turn_rate := SPRINT_TURN_RATE if is_sprinting else TURN_RATE
	if is_aiming or _want_fire or (_ai_has_aim and (_ai_aiming or _move_world.length() < 0.2)):
		face = _aim_dir
		turn_rate = AIM_TURN_RATE
	face_direction(face, delta, turn_rate)


func _tick_cover(delta: float) -> void:
	var view_fwd := -cover_system.cover_normal
	if _has_local_input() and camera_rig != null:
		view_fwd = -camera_rig.get_camera_basis().z
	var aiming_now := is_aiming or _blind_fire_t > 0.0
	var res := cover_system.update_cover(self, _move_input, aiming_now, delta, view_fwd)
	if not bool(res.get("active", false)):
		_cover_res = {}
		_tick_locomotion(delta)
		return
	_cover_res = res
	var v: Vector3 = res["velocity"]
	velocity.x = v.x
	velocity.z = v.z
	apply_gravity(delta)
	var face: Vector3 = res["face_dir"]
	if str(res["peek"]) != "none":
		face = _aim_dir
	face_direction(face, delta, TURN_RATE)


func _tick_roll(delta: float) -> void:
	_roll_t += delta
	var k := clampf(_roll_t / ROLL_DURATION, 0.0, 1.0)
	var spd := ROLL_SPEED * pow(sin(k * PI), 0.8) * 1.32
	if not _roll_midpoint_done and k >= 0.45:
		_roll_midpoint_done = true
		if _has_local_input() and camera_rig != null:
			if camera_rig.has_method("add_landing_dip"):
				camera_rig.call("add_landing_dip", 0.14)
			camera_rig.add_shake(0.09)
	velocity.x = _roll_dir.x * spd
	velocity.z = _roll_dir.z * spd
	apply_gravity(delta)
	face_direction(_aim_dir if (is_aiming or _ai_aiming) else _roll_dir, delta, TURN_RATE)
	_update_capsule()


func _tick_melee(delta: float) -> void:
	if _melee_t <= 0.0:
		return
	_melee_t -= delta
	if not _melee_hit_done and MELEE_DURATION - _melee_t >= MELEE_HIT_TIME:
		_melee_hit_done = true
		_do_melee_hit()


func _interrupt_actions() -> void:
	if cover_system != null and cover_system.in_cover:
		cover_system.exit_cover("interrupted")
	if climb_vault != null and climb_vault.is_active():
		climb_vault.cancel()
	if is_rolling:
		_end_roll()
	_melee_t = 0.0
	_melee_hit_done = true
	is_sprinting = false


# =============================================================================
# Actions
# =============================================================================

func toggle_cover() -> bool:
	if cover_system.in_cover:
		cover_system.exit_cover("toggle")
		return false
	return take_cover(_aim_dir)


func can_act() -> bool:
	return not is_dead and not is_force_grabbed and not is_force_held and not is_thrown() and stun_timer <= 0.0 and not is_ragdoll_active()


func take_cover(preferred_dir: Vector3) -> bool:
	if not can_act() or is_rolling or climb_vault.is_active() or _melee_t > 0.0:
		return false
	var dir := Vector3(preferred_dir.x, 0.0, preferred_dir.z)
	if dir.length_squared() < 0.0001:
		dir = get_facing_direction()
	var info := cover_system.probe_cover(self, dir)
	if str(info.get("type", "none")) == "none":
		return false
	is_sprinting = false
	return cover_system.enter_cover(info)


func vault_or_climb(dir: Vector3 = Vector3.ZERO) -> String:
	if not can_act() or is_rolling or _melee_t > 0.0 or climb_vault.is_active():
		return "none"
	var fwd := Vector3(dir.x, 0.0, dir.z)
	if cover_system.in_cover:
		fwd = -cover_system.cover_normal # Vault over low cover straight from the cover lock.
		cover_system.exit_cover("vault")
	if fwd.length_squared() < 0.0001:
		fwd = _move_world if _move_world.length() > 0.3 else get_facing_direction()
	var res := climb_vault.try_start(self, fwd.normalized())
	if res == "none" and velocity.y > 0.5:
		_play_synced(["trooper_jump", "trooper_hop"], 0.5)
	return res


func start_roll(dir: Vector3) -> bool:
	if not can_act() or is_rolling or _roll_cd > 0.0 or climb_vault.is_active() or _melee_t > 0.0:
		return false
	if not is_on_floor():
		return false
	if cover_system.in_cover:
		cover_system.exit_cover("roll")
	var d := Vector3(dir.x, 0.0, dir.z)
	if d.length_squared() < 0.01:
		d = get_facing_direction()
	_roll_dir = d.normalized()
	is_rolling = true
	is_sprinting = false
	_roll_t = 0.0
	_roll_midpoint_done = false
	var suffix := "f"
	if is_aiming or _ai_aiming:
		var local := global_transform.basis.inverse() * _roll_dir
		if absf(local.x) > absf(local.z):
			suffix = "r" if local.x > 0.0 else "l"
		else:
			suffix = "f" if local.z < 0.0 else "b"
	_play_synced(["trooper_dodge_roll_" + suffix, "trooper_dodge_roll_f", "trooper_roll"], ROLL_DURATION)
	AudioManager.play_3d("dodge_roll", global_position + Vector3.UP * 0.5, -4.0)
	VfxManager.spawn_spark_burst(global_position + Vector3.UP * 0.08, DUST_COLOR, 10)
	_update_capsule()
	combat_rolled.emit(_roll_dir)
	return true


func _end_roll() -> void:
	is_rolling = false
	_roll_t = 0.0
	_roll_cd = ROLL_RECOVERY
	velocity.x *= 0.35
	velocity.z *= 0.35
	_current_anim = ""
	_update_capsule()
	if not is_dead:
		_update_animation()


func toggle_crouch() -> void:
	if not can_act() or is_rolling or climb_vault.is_active() or cover_system.in_cover:
		return
	_crouch_toggle = not _crouch_toggle
	if _crouch_toggle:
		is_sprinting = false


func start_melee() -> bool:
	if not can_act() or _melee_t > 0.0 or is_rolling or climb_vault.is_active():
		return false
	if cover_system.in_cover:
		cover_system.exit_cover("melee")
	_melee_t = MELEE_DURATION
	_melee_hit_done = false
	is_sprinting = false
	_play_synced(["trooper_melee_bash", "trooper_melee"], MELEE_DURATION)
	melee_swung.emit()
	return true


func _do_melee_hit() -> void:
	var fwd := get_facing_direction()
	var center := global_position + Vector3.UP * 1.1
	var shape := SphereShape3D.new()
	shape.radius = MELEE_RANGE
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = shape
	q.transform = Transform3D(Basis.IDENTITY, center)
	q.collision_mask = LAYER_CHARACTER | LAYER_PROP
	q.exclude = [get_rid()]
	var hits := get_world_3d().direct_space_state.intersect_shape(q, 16)
	var cos_arc := cos(deg_to_rad(MELEE_ARC_DEG))
	var landed := false
	var done: Array = []
	for h in hits:
		var body = h.get("collider")
		if body == null or not is_instance_valid(body) or done.has(body) or body == self:
			continue
		done.append(body)
		var to: Vector3 = (body as Node3D).global_position - global_position
		to.y = 0.0
		if to.length() > MELEE_RANGE + 0.4:
			continue
		if to.length_squared() > 0.0001 and fwd.dot(to.normalized()) < cos_arc:
			continue
		var hit_pos: Vector3 = (body as Node3D).global_position + Vector3.UP * 1.1
		if body.has_method("apply_damage"):
			var other_team = body.get("team")
			if other_team != null and str(other_team) == team:
				continue # No friendly fire.
			var kb := fwd * MELEE_KNOCKBACK + Vector3.UP * 1.8
			if body.has_method("try_block_melee"):
				var block_res := str(body.call("try_block_melee", self, MELEE_DAMAGE, kb))
				if block_res == "perfect":
					stun_timer = maxf(stun_timer, 0.9)
					_interrupt_actions()
					VfxManager.spawn_spark_burst(hit_pos, Color(0.75, 0.92, 1.0), 14)
					landed = true
					continue
				elif block_res == "block":
					stun_timer = maxf(stun_timer, 0.5)
					_interrupt_actions()
					VfxManager.spawn_spark_burst(hit_pos, Color(1.0, 0.85, 0.5), 10)
					landed = true
					continue
			body.apply_damage(MELEE_DAMAGE, self, hit_pos, kb)
			landed = true
		elif body is RigidBody3D:
			var rb := body as RigidBody3D
			rb.apply_central_impulse((fwd * 3.5 + Vector3.UP * 1.0) * rb.mass * 0.6)
			landed = true
	if landed:
		AudioManager.play_3d("melee_bash", center + fwd * 0.8, -2.0)
		VfxManager.spawn_spark_burst(center + fwd * 0.9, Color(1.0, 0.85, 0.5), 8)
		if _has_local_input() and camera_rig != null:
			camera_rig.add_shake(0.2)


func set_vr_rig(rig: Node3D) -> void:
	vr_rig = rig
	if _weapon_pivot != null and is_instance_valid(_weapon_pivot):
		if vr_rig != null and vr_rig.has_method("get_right_weapon_mount"):
			if _vr_weapon_saved_parent == null:
				_vr_weapon_saved_parent = _weapon_pivot.get_parent()
			var mount := vr_rig.call("get_right_weapon_mount") as Node3D
			if mount != null and _weapon_pivot.get_parent() != mount:
				if _weapon_pivot.get_parent() != null:
					_weapon_pivot.get_parent().remove_child(_weapon_pivot)
				_weapon_pivot.top_level = false
				mount.add_child(_weapon_pivot)
				_weapon_pivot.transform = Transform3D.IDENTITY
				_weapon_pivot.add_to_group("fpv_visible")
		elif _vr_weapon_saved_parent != null and is_instance_valid(_vr_weapon_saved_parent):
			if _weapon_pivot.get_parent() != _vr_weapon_saved_parent:
				if _weapon_pivot.get_parent() != null:
					_weapon_pivot.get_parent().remove_child(_weapon_pivot)
				_vr_weapon_saved_parent.add_child(_weapon_pivot)
			_weapon_pivot.top_level = true
			_vr_weapon_saved_parent = null
	_vr_wall_crouched = false
	_vr_two_hand_active = false
	_vr_has_prev_rifle = false
	if camera_rig != null:
		camera_rig.refresh_first_person_visibility()


func vr_toggle_crouch() -> void:
	_crouch_toggle = not _crouch_toggle
	if _crouch_toggle:
		is_sprinting = false
	_update_capsule()


func set_vr_wall_crouch(active: bool, cover_normal: Vector3 = Vector3.ZERO) -> void:
	_vr_wall_crouched = active
	if active:
		is_sprinting = false
		if cover_normal.length_squared() > 0.0001:
			_vr_cover_normal = cover_normal.normalized()
	_update_capsule()


func is_vr_wall_crouched() -> bool:
	return _vr_wall_crouched


func is_vr_two_handed() -> bool:
	return _vr_two_hand_active


func vr_trigger_hop() -> void:
	if is_on_floor() and not is_rolling and not climb_vault.is_active():
		var res := vault_or_climb(_move_world if _move_world.length() > 0.3 else Vector3.ZERO)
		if res == "none":
			velocity.y = 5.4


func trigger_vr_mantle_vault(anchor_pos: Vector3, cover_normal: Vector3) -> bool:
	_vr_wall_crouched = false
	var fwd := -cover_normal
	fwd.y = 0.0
	if fwd.length_squared() < 0.0001:
		fwd = get_facing_direction()
	var res := vault_or_climb(fwd.normalized())
	if res != "none":
		return true
	# Fallback gentle hop over grabbed ledge when climb geometry probe missed at oblique VR angle.
	if is_on_floor():
		global_position += fwd.normalized() * 0.25
		velocity = fwd.normalized() * 3.8 + Vector3.UP * 5.8
		return true
	return anchor_pos != Vector3.ZERO


func get_dc15s_forend_world_pos() -> Vector3:
	if _weapon_pivot != null and is_instance_valid(_weapon_pivot) and _weapon_pivot.is_inside_tree():
		return _weapon_pivot.global_position + (-_weapon_pivot.global_basis.z) * 0.26
	return global_position + Vector3.UP * 1.2


func _try_fire() -> bool:
	if not can_act() or _fire_cd > 0.0 or is_rolling or climb_vault.is_active() or _melee_t > 0.0:
		return false
	if cover_system.in_cover and cover_system.peek_blend < 0.6:
		_blind_fire_t = 0.35 # Auto pop-up / lean out, then fire.
		return false
	if not _has_local_input():
		var flat_aim := Vector3(_aim_dir.x, 0.0, _aim_dir.z)
		if flat_aim.length_squared() > 0.0001 and get_facing_direction().angle_to(flat_aim.normalized()) > deg_to_rad(AI_MAX_FIRE_ANGLE_DEG):
			return false
	is_sprinting = false
	_fire_cd = maxf(_fire_cd, 0.0) + FIRE_INTERVAL
	var origin := _muzzle.global_position if _muzzle != null else get_aim_origin() + _aim_dir * 0.6
	var dir: Vector3
	if vr_rig != null and is_instance_valid(vr_rig) and _weapon_pivot != null and _weapon_pivot.is_inside_tree():
		dir = -_weapon_pivot.global_basis.z.normalized()
	else:
		dir = _aim_point - origin
		if dir.length() < 1.2 or dir.normalized().dot(_aim_dir) < 0.5:
			dir = _aim_dir
	dir = _apply_spread(dir.normalized(), _current_spread_deg())
	_spawn_bolt(origin, dir)
	_kick = 1.0
	_muzzle_flash_t = 0.05
	if vr_rig != null and is_instance_valid(vr_rig):
		var dom_hand := str(vr_rig.call("get_dominant_hand_name")) if vr_rig.has_method("get_dominant_hand_name") else "right"
		var off_hand := str(vr_rig.call("get_off_hand_name")) if vr_rig.has_method("get_off_hand_name") else "left"
		_vr_muzzle_rise = minf(0.14, _vr_muzzle_rise + (0.025 if _vr_two_hand_active else 0.05))
		XRManager.trigger_haptic(dom_hand, 0.34 if _vr_two_hand_active else 0.44, 0.05, 190.0)
		if _vr_two_hand_active:
			XRManager.trigger_haptic(off_hand, 0.28, 0.05, 180.0)
	elif _has_local_input() and camera_rig != null and is_instance_valid(camera_rig):
		var pitch_k := 0.6 if is_aiming else 1.0
		var dp := deg_to_rad(RECOIL_PITCH_DEG * randf_range(0.8, 1.2) * pitch_k)
		var dy := deg_to_rad(randf_range(-RECOIL_YAW_DEG, RECOIL_YAW_DEG))
		if camera_rig.has_method("add_recoil"):
			camera_rig.call("add_recoil", dp, dy)
		else:
			camera_rig.set_yaw_pitch(camera_rig.yaw + dy, camera_rig.pitch + dp)
	AudioManager.play_3d("blaster_dc15s", origin, -2.0)
	if AudioManager.has_method("report_noise"):
		AudioManager.call("report_noise", origin, 35.0, team)
	if NetworkManager.is_authority():
		BattleDirectorScript.report_event("gunfire", origin)
	weapon_fired.emit(origin, dir)
	return true


func _get_extra_net_flags() -> int:
	var f := 0
	if is_aiming:
		f |= NET_FLAG_AIMING
	if flashlight_on:
		f |= NET_FLAG_FLASHLIGHT
	return f


func _apply_remote_net_state(flags: int, aim_dir: Vector3) -> void:
	super(flags, aim_dir)
	is_aiming = (flags & NET_FLAG_AIMING) != 0
	var want_light := (flags & NET_FLAG_FLASHLIGHT) != 0
	if want_light != flashlight_on:
		set_flashlight(want_light, false)
	if aim_dir.length_squared() > 0.0001:
		_aim_dir = aim_dir.normalized()
		_aim_point = get_aim_origin() + _aim_dir * 20.0


func _broadcast_trooper_skin() -> void:
	if _net_online() and is_inside_tree():
		rpc("_sync_trooper_skin", _current_skin_id)


@rpc("any_peer", "call_remote", "reliable")
func _sync_trooper_skin(skin_id: String) -> void:
	var sender := multiplayer.get_remote_sender_id()
	if sender != get_simulation_peer_id() and sender != 1:
		return
	apply_clone_skin(skin_id)


func _spawn_bolt(origin: Vector3, dir: Vector3, remote_visual: bool = false) -> void:
	if _bolt_scene == null:
		return
	var bolt := _bolt_scene.instantiate() as Node3D
	if bolt == null:
		return
	if "is_remote_visual" in bolt:
		bolt.set("is_remote_visual", remote_visual)
	var parent: Node = get_tree().current_scene
	if parent == null or not parent.is_inside_tree():
		parent = get_parent()
	if bolt.has_method("launch"):
		parent.add_child(bolt)
		bolt.call("launch", origin, dir, self, "trooper")
	else:
		if "shooter" in bolt:
			bolt.set("shooter", self)
		if "team" in bolt:
			bolt.set("team", "trooper")
		if "direction" in bolt:
			bolt.set("direction", dir)
		parent.add_child(bolt)
		bolt.global_position = origin
		var up := Vector3.UP if absf(dir.y) < 0.98 else Vector3.RIGHT
		bolt.look_at(origin + dir, up)
	if bolt_damage > 0.0 and "damage" in bolt:
		bolt.set("damage", bolt_damage)
	if not remote_visual and _net_online() and is_locally_simulated() and is_inside_tree():
		rpc("_rpc_spawn_remote_bolt", origin, dir, bolt_damage)


@rpc("any_peer", "call_remote", "unreliable")
func _rpc_spawn_remote_bolt(origin: Vector3, dir: Vector3, _dmg: float) -> void:
	if multiplayer.get_remote_sender_id() != get_simulation_peer_id():
		return
	_spawn_bolt(origin, dir, true)
	_kick = 1.0
	_muzzle_flash_t = 0.05
	AudioManager.play_3d("blaster_dc15s", origin, -2.0)


func _current_spread_deg() -> float:
	var s := HIP_SPREAD_DEG
	if is_aiming:
		s = FPV_ADS_SPREAD_DEG if (is_first_person or _vr_two_hand_active) else ADS_SPREAD_DEG
	if is_crouching:
		s *= 0.75
	s += Vector2(velocity.x, velocity.z).length() * 0.12
	if not _has_local_input():
		s += ai_spread_deg
	return s


static func _apply_spread(dir: Vector3, deg: float) -> Vector3:
	if deg <= 0.0:
		return dir
	var r := deg_to_rad(deg) * sqrt(randf())
	var phi := randf() * TAU
	var up := Vector3.UP if absf(dir.y) < 0.98 else Vector3.RIGHT
	var right := dir.cross(up).normalized()
	var up2 := right.cross(dir).normalized()
	return (dir + (right * cos(phi) + up2 * sin(phi)) * tan(r)).normalized()


# -----------------------------------------------------------------------------
# Flashlight / camera
# -----------------------------------------------------------------------------

func toggle_flashlight() -> void:
	set_flashlight(not flashlight_on)


func set_flashlight(enabled: bool, play_sfx: bool = true) -> void:
	if flashlight_on == enabled:
		return
	flashlight_on = enabled
	if _flashlight != null:
		_flashlight.visible = enabled and (is_player_controlled or _ai_flashlight_budget_ok)
	if play_sfx:
		AudioManager.play_3d("flashlight_click", global_position + Vector3.UP * 1.4, -6.0)
	flashlight_toggled.emit(enabled)


func toggle_first_person() -> void:
	set_first_person(not is_first_person)


## FPV hides the clone body/helmet (shadow-only via CameraRig) while the DC-15S stays visible.
func set_first_person(enabled: bool) -> void:
	is_first_person = enabled
	if camera_rig != null and is_instance_valid(camera_rig):
		camera_rig.set_first_person(enabled)
	first_person_toggled.emit(enabled)


func _set_aiming(enabled: bool) -> void:
	if enabled == is_aiming:
		return
	is_aiming = enabled
	if enabled:
		is_sprinting = false
	if _has_local_input() and camera_rig != null and is_instance_valid(camera_rig):
		camera_rig.set_aim_zoom(enabled)


# -----------------------------------------------------------------------------
# Weapon pose (aim-aligned, follows the RightHand bone)
# -----------------------------------------------------------------------------

func _update_weapon_pose(delta: float = -1.0) -> void:
	if _weapon_pivot == null:
		return
	var dt := delta if delta > 0.0 else get_physics_process_delta_time()
	dt = maxf(dt, 0.001)
	if vr_rig != null and is_instance_valid(vr_rig):
		var dom_c: XRController3D = vr_rig.call("get_dominant_grip_controller") if vr_rig.has_method("get_dominant_grip_controller") else (vr_rig.call("get_right_controller") if vr_rig.has_method("get_right_controller") else null)
		var off_c: XRController3D = vr_rig.call("get_off_grip_controller") if vr_rig.has_method("get_off_grip_controller") else (vr_rig.call("get_left_controller") if vr_rig.has_method("get_left_controller") else null)
		if dom_c != null and off_c != null:
			var off_grip := off_c.get_float("grip") if off_c.has_method("get_float") else 0.0
			var forend := get_dc15s_forend_world_pos()
			var max_d := 0.38 if _vr_two_hand_active else 0.26
			var min_g := 0.35 if _vr_two_hand_active else 0.65
			var near_forend := off_c.global_position.distance_to(forend) <= max_d
			_vr_two_hand_active = (not _vr_wall_crouched) and off_grip >= min_g and near_forend
			var sm_k := 1.0 - exp(-24.0 * dt)
			var recoil_xf := Transform3D(Basis.from_euler(Vector3(_vr_muzzle_rise, 0.0, 0.0)), Vector3(0.0, 0.0, _kick * (0.018 if _vr_two_hand_active else 0.036)))
			if _vr_two_hand_active:
				var aim_v := off_c.global_position - dom_c.global_position
				if aim_v.length_squared() > 0.0025:
					var up_ref := dom_c.global_basis.y
					var target_b := Basis.looking_at(aim_v.normalized(), up_ref if absf(aim_v.normalized().dot(up_ref)) < 0.94 else Vector3.UP)
					target_b = target_b * Basis.from_euler(Vector3(_vr_muzzle_rise * 0.5, 0.0, 0.0))
					_weapon_pivot.global_basis = _weapon_pivot.global_basis.slerp(target_b, sm_k)
					_weapon_pivot.position = _weapon_pivot.position.lerp(recoil_xf.origin, sm_k)
			else:
				_weapon_pivot.transform = _weapon_pivot.transform.interpolate_with(recoil_xf, sm_k)
			# Physical VR rifle-butt melee swing
			var origin_n: Node3D = vr_rig.get("xr_origin") as Node3D if "xr_origin" in vr_rig else null
			var rifle_loc := origin_n.to_local(_weapon_pivot.global_position) if origin_n != null else _weapon_pivot.global_position
			if _vr_has_prev_rifle and _vr_melee_cd <= 0.0 and can_act():
				var r_spd := rifle_loc.distance_to(_vr_prev_rifle_local) / dt
				if r_spd >= 2.6:
					var world := get_world_3d()
					if world != null and world.direct_space_state != null:
						var q := PhysicsShapeQueryParameters3D.new()
						var sph := SphereShape3D.new()
						sph.radius = 0.24
						q.shape = sph
						q.transform = Transform3D(Basis.IDENTITY, get_dc15s_forend_world_pos())
						q.collision_mask = LAYER_CHARACTER
						q.exclude = [get_rid()]
						for h in world.direct_space_state.intersect_shape(q, 4):
							var body = h.get("collider")
							if body is CharacterBase and body != self and (body as CharacterBase).team != team and not (body as CharacterBase).is_dead:
								_vr_melee_cd = 0.55
								var fwd_m := -_weapon_pivot.global_basis.z.normalized()
								var kb_m := fwd_m * MELEE_KNOCKBACK + Vector3.UP * 1.4
								if body.has_method("try_block_melee"):
									var br := str(body.call("try_block_melee", self, MELEE_DAMAGE, kb_m))
									if br == "perfect" or br == "block":
										var dom_h := str(vr_rig.call("get_dominant_hand_name")) if vr_rig.has_method("get_dominant_hand_name") else "right"
										XRManager.trigger_haptic(dom_h, 0.72, 0.09, 170.0)
										break
								(body as CharacterBase).apply_damage(MELEE_DAMAGE, self, get_dc15s_forend_world_pos(), kb_m)
								AudioManager.play_3d("melee_bash", get_dc15s_forend_world_pos(), -2.0)
								VfxManager.spawn_spark_burst(get_dc15s_forend_world_pos(), Color(1.0, 0.85, 0.5), 8)
								var dom_h2 := str(vr_rig.call("get_dominant_hand_name")) if vr_rig.has_method("get_dominant_hand_name") else "right"
								XRManager.trigger_haptic(dom_h2, 0.65, 0.07, 160.0)
								break
			_vr_prev_rifle_local = rifle_loc
			_vr_has_prev_rifle = true
			return
	if is_dead or is_ragdoll_active() or is_force_grabbed or is_force_held:
		if _hand_attach != null and is_instance_valid(_hand_attach) and _hand_attach.is_inside_tree():
			var hxf := _hand_attach.global_transform.orthonormalized()
			var hbasis := hxf.basis.rotated(hxf.basis.x.normalized(), -PI * 0.5)
			var hpos := hxf.origin + hbasis.z * (_kick * 0.045)
			hbasis = hbasis.rotated(hbasis.x.normalized(), _kick * 0.05)
			_weapon_pivot.global_transform = Transform3D(hbasis, hpos)
		return
	var aim := _aim_dir if _aim_dir.length_squared() > 0.0001 else get_facing_direction()
	var climbing := climb_vault != null and climb_vault.is_active()
	var combat_ready := is_aiming or _want_fire or _fire_cd > 0.0 or _ai_aiming \
		or (cover_system != null and cover_system.is_peeking())
	var pos: Vector3
	var basis: Basis
	var fpv_cam: Camera3D = null
	if is_first_person and _has_local_input() and camera_rig != null and is_instance_valid(camera_rig):
		fpv_cam = camera_rig.camera
	if fpv_cam != null and fpv_cam.is_inside_tree():
		var cx := fpv_cam.global_transform.orthonormalized()
		pos = cx * (FPV_ADS_OFFSET if is_aiming else FPV_HIP_OFFSET)
		basis = cx.basis
	else:
		pos = global_transform * TPV_READY_OFFSET
		if _hand_attach != null and is_instance_valid(_hand_attach) and _hand_attach.is_inside_tree() and anim_player != null and is_instance_valid(anim_player) and anim_player.is_playing():
			var hp := _hand_attach.global_position
			if hp.distance_to(global_position + Vector3.UP * 1.25) < 0.9:
				pos = hp
		var look := aim
		if is_rolling or climbing:
			look = get_facing_direction()
		elif not combat_ready:
			look = (get_facing_direction() + Vector3.DOWN * 0.45).normalized()
		var up := Vector3.UP if absf(look.y) < 0.98 else Vector3.BACK
		basis = Basis.looking_at(look, up)
	pos += basis.z * (_kick * 0.045)
	basis = basis.rotated(basis.x.normalized(), _kick * 0.05)
	_weapon_pivot.global_transform = Transform3D(basis, pos)


# -----------------------------------------------------------------------------
# Capsule / stance
# -----------------------------------------------------------------------------

func _update_capsule() -> void:
	var crouch := _crouch_toggle or _vr_wall_crouched
	if cover_system != null and cover_system.in_cover and not _cover_res.is_empty():
		crouch = str(_cover_res.get("stance", "stand")) == "crouch"
	var want_small := crouch or is_rolling
	if not want_small and _capsule_crouched and not _can_stand():
		want_small = true
		crouch = true
	is_crouching = crouch
	if want_small == _capsule_crouched:
		return
	_capsule_crouched = want_small
	set_capsule_height(CROUCH_HEIGHT if want_small else CAPSULE_HEIGHT)


func _can_stand() -> bool:
	var from := global_position + Vector3.UP * 0.5
	var to := global_position + Vector3.UP * (CAPSULE_HEIGHT + 0.05)
	var q := PhysicsRayQueryParameters3D.create(from, to, LAYER_WORLD | LAYER_PROP, [get_rid()])
	return get_world_3d().direct_space_state.intersect_ray(q).is_empty()


# -----------------------------------------------------------------------------
# Animation
# -----------------------------------------------------------------------------

func _update_animation() -> void:
	if anim_player == null or is_dead:
		return
	if climb_vault.is_active() or is_rolling or _melee_t > 0.0:
		return
	if _current_anim != "" and anim_player.is_playing() and _is_one_shot(_current_anim):
		return
	if is_on_floor() and _current_anim == "trooper_force_thrown":
		_current_anim = ""
	var hs := Vector2(velocity.x, velocity.z).length()
	var names: PackedStringArray
	if not is_on_floor() and velocity.y < -5.5:
		names = ["trooper_fall", "trooper_run", "trooper_idle_rifle"]
	elif cover_system.in_cover and not _cover_res.is_empty():
		var low := str(_cover_res.get("type", "low")) == "low"
		var peek := str(_cover_res.get("peek", "none"))
		var lat := float(_cover_res.get("lateral", 0.0))
		if peek == "top_peek":
			names = ["trooper_cover_peek_top", "trooper_aim_idle", "trooper_idle_rifle"]
		elif peek == "left_peek" or peek == "right_peek":
			var side := "l" if peek == "left_peek" else "r"
			names = ["trooper_cover_peek_aim_" + side, "trooper_aim_idle", "trooper_idle_rifle"]
		elif absf(lat) > 0.1:
			var s := "r" if lat > 0.0 else "l"
			if low:
				names = ["trooper_cover_low_move_" + s, "trooper_crouch_walk"]
			else:
				names = ["trooper_cover_high_move_" + s, "trooper_strafe_" + s, "trooper_walk"]
		else:
			var s := "r" if cover_system.last_lateral_sign > 0.0 else "l"
			if low:
				names = ["trooper_cover_low_idle_" + s, "trooper_crouch_idle"]
			else:
				names = ["trooper_cover_high_idle_" + s, "trooper_idle_rifle"]
	elif is_crouching:
		if hs > 0.3:
			names = ["trooper_crouch_walk", "trooper_crouch_idle"]
		else:
			names = ["trooper_crouch_idle", "trooper_idle_rifle"]
	elif is_sprinting and hs > 4.0:
		names = ["trooper_sprint", "trooper_run", "trooper_walk"]
	elif hs > 0.3:
		if is_aiming:
			var local := global_transform.basis.inverse() * Vector3(velocity.x, 0.0, velocity.z)
			if absf(local.x) > absf(local.z):
				names = ["trooper_strafe_r" if local.x > 0.0 else "trooper_strafe_l", "trooper_walk"]
			else:
				names = ["trooper_walk"]
		elif hs > 4.2:
			names = ["trooper_run", "trooper_sprint", "trooper_walk"]
		else:
			names = ["trooper_walk", "trooper_run"]
	elif is_aiming:
		names = ["trooper_aim_idle", "trooper_idle_rifle", "trooper_idle"]
	else:
		names = ["trooper_idle_rifle", "trooper_idle"]
	var chosen := play_first_available(names, 0.18)
	var ref_spd := get_anim_ground_speed(chosen, 0.0)
	if ref_spd > 0.1 and hs > 0.3:
		anim_player.speed_scale = clampf(hs / ref_spd, 0.75, 1.35)
	else:
		anim_player.speed_scale = 1.0


## Plays the first available one-shot clip, time-scaled to exactly `duration` seconds.
func _play_synced(names: Array, duration: float, blend: float = 0.08) -> void:
	if names.is_empty():
		return
	_net_anim = str(names[0])
	if anim_player == null:
		return
	for n in names:
		var anim_name := str(n)
		if not has_anim(anim_name):
			continue
		var anim := anim_player.get_animation(anim_name)
		var speed := 1.0
		if anim != null and duration > 0.0 and anim.length > 0.0:
			speed = anim.length / duration
		anim_player.play(anim_name, blend, speed)
		anim_player.seek(0.0, true)
		_current_anim = anim_name
		_net_anim = anim_name
		return


func _is_one_shot(anim_name: String) -> bool:
	if anim_player != null and anim_player.has_animation(anim_name):
		var a: Animation = anim_player.get_animation(anim_name)
		if a != null and a.loop_mode != Animation.LOOP_NONE:
			return false
	for word in ["dodge_roll", "vault", "climb", "melee", "jump", "hop", "hit_react", "getup"]:
		if anim_name.contains(word):
			return true
	return false


func _update_footsteps(delta: float) -> void:
	var hs := Vector2(velocity.x, velocity.z).length()
	if not is_on_floor() or hs < 0.8 or is_rolling:
		_footstep_t = 0.0
		return
	var interval := 0.42
	if is_sprinting:
		interval = 0.3
	elif is_crouching:
		interval = 0.6
	_footstep_t += delta
	if _footstep_t >= interval:
		_footstep_t = 0.0
		AudioManager.play_3d("footstep_trooper", global_position, -16.0 if is_crouching else -11.0, 0.1)


# -----------------------------------------------------------------------------
# Signals
# -----------------------------------------------------------------------------

func _on_cover_entered(info: Dictionary) -> void:
	in_cover = true
	_crouch_toggle = false
	cover_changed.emit(true, str(info.get("type", "none")))


func _on_cover_exited(_reason: String) -> void:
	in_cover = false
	_cover_res = {}
	cover_changed.emit(false, "none")


func _on_climb_vault_started(action_type: String, info: Dictionary) -> void:
	if is_rolling:
		_end_roll()
	if cover_system.in_cover:
		cover_system.exit_cover("vault")
	velocity = Vector3.ZERO
	_crouch_toggle = false
	is_sprinting = false
	# The kinematic arc owns the body: no collision response while passing over the obstacle.
	_climb_saved_mask = collision_mask
	collision_mask = 0
	var f: Vector3 = info.get("forward", get_facing_direction())
	rotation.y = atan2(-f.x, -f.z)
	if action_type == "vault":
		_play_synced(["trooper_vault_low", "trooper_vault"], ClimbVaultSystem.VAULT_DURATION)
	else:
		_play_synced(["trooper_climb_high", "trooper_climb", "trooper_mantle"], ClimbVaultSystem.CLIMB_DURATION)
	_update_capsule()


func _on_climb_vault_finished(_action_type: String) -> void:
	collision_mask = LAYER_WORLD if is_dead else (_climb_saved_mask if _climb_saved_mask != 0 else CHARACTER_COLLISION_MASK)
	_current_anim = ""
	if not is_dead:
		_update_animation()


# =============================================================================
# Public helpers & AI command surface
# =============================================================================

func is_in_cover() -> bool:
	return cover_system != null and cover_system.in_cover


func is_busy() -> bool:
	return is_rolling or _melee_t > 0.0 or (climb_vault != null and climb_vault.is_active())


func get_aim_point() -> Vector3:
	return _aim_point


func get_weapon_aim_direction() -> Vector3:
	return _aim_dir


func get_muzzle_position() -> Vector3:
	return _muzzle.global_position if _muzzle != null else get_aim_origin()


func get_flashlight_position() -> Vector3:
	return _flashlight.global_position if _flashlight != null else get_aim_origin()


func get_flashlight_direction() -> Vector3:
	if _flashlight != null and _flashlight.is_inside_tree():
		return -_flashlight.global_transform.basis.z.normalized()
	return _aim_dir


## world_dir: desired horizontal move direction (length <= 1). Call every physics frame.
func ai_set_move(world_dir: Vector3, sprint: bool = false) -> void:
	_ai_move = Vector3(world_dir.x, 0.0, world_dir.z).limit_length(1.0)
	_ai_sprint = sprint
	_ai_move_age = 0.0


## target_point: world point to aim at. aiming = raise weapon (ADS / pop-up / lean in cover).
func ai_set_aim(target_point: Vector3, aiming: bool = true) -> void:
	_ai_aim_point = target_point
	_ai_has_aim = true
	_ai_aiming = aiming


func ai_clear_aim() -> void:
	_ai_has_aim = false
	_ai_aiming = false


## Fires one DC-15S bolt if the cooldown allows. Returns true when a bolt was fired.
func ai_try_fire() -> bool:
	_update_aim_target()
	return _try_fire()


func ai_toggle_flashlight() -> void:
	toggle_flashlight()


func ai_set_flashlight(enabled: bool) -> void:
	set_flashlight(enabled)


func ai_take_cover(preferred_dir: Vector3 = Vector3.ZERO) -> bool:
	var ok := take_cover(preferred_dir)
	if ok:
		_ai_move = Vector3.ZERO
		_ai_sprint = false
		_move_input = Vector2.ZERO
	return ok


func ai_exit_cover() -> void:
	if cover_system != null:
		cover_system.exit_cover("ai")


func ai_roll(world_dir: Vector3) -> bool:
	return start_roll(world_dir)


func ai_vault_or_climb(forward: Vector3 = Vector3.ZERO) -> String:
	return vault_or_climb(forward)


func ai_melee() -> bool:
	return start_melee()


func ai_set_crouch(enabled: bool) -> void:
	if _crouch_toggle != enabled:
		toggle_crouch()


# =============================================================================
# Utilities
# =============================================================================

static func _find_first(root: Node, type_name: String) -> Node:
	if root == null:
		return null
	if root.is_class(type_name):
		return root
	for c in root.get_children():
		var r := _find_first(c, type_name)
		if r != null:
			return r
	return null


## AABB of all meshes under `node`, expressed in `space` local coordinates.
static func _local_aabb(node: Node3D, space: Node3D) -> AABB:
	var result := AABB()
	var first := true
	var inv := space.global_transform.affine_inverse()
	var stack: Array[Node] = [node]
	while not stack.is_empty():
		var n: Node = stack.pop_back()
		if n is MeshInstance3D and (n as MeshInstance3D).mesh != null:
			var mi := n as MeshInstance3D
			var box := (inv * mi.global_transform) * mi.get_aabb()
			if first:
				result = box
				first = false
			else:
				result = result.merge(box)
		for c in n.get_children():
			stack.append(c)
	return result


static func _vec3(v: Variant, fallback: Vector3) -> Vector3:
	if v is Vector3:
		return v
	if v is Array and (v as Array).size() >= 3:
		return Vector3(float(v[0]), float(v[1]), float(v[2]))
	if v is Dictionary and (v as Dictionary).has("x"):
		return Vector3(float(v.get("x", 0.0)), float(v.get("y", 0.0)), float(v.get("z", 0.0)))
	return fallback
