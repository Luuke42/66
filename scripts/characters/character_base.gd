class_name CharacterBase
extends CharacterBody3D
## Shared character core for Jedi and 501st Clone Troopers.
##
## Responsibilities:
## - Collision setup (layer 2, mask 1|2|4) with a 0.36 m x 1.80 m capsule centered at Y = 0.90.
## - VisualRoot (rotated PI around Y so glTF +Z forward faces CharacterBody3D -Z forward).
## - Skeleton3D / AnimationPlayer discovery and safe GLB AnimationLibrary merging + retargeting.
## - Health, damage, knockback, hit-stop, death registration with MatchManager.
## - Force grab / Force hold suspension (gravity off, spring-damped Force target) and lethal thrown impacts.
## - RPC-ready remote state sync hooks for ENet multiplayer.
##
## Subclass contract (JediController, TrooperController):
## - Override `_ready()` and call `super._ready()` first (set `team` before calling super).
## - Override `_physics_tick(delta)` to write `velocity` while the character is free to act.
##   The base calls `move_and_slide()` right after it and then `_post_move(delta)`.
## - Override `_gather_input(delta)` to read local player input (called every physics frame, even in hit-stop).
## - Override `_always_tick(delta)` for timers that should run in every non-hit-stop physics frame.
## - Optional hooks: `_on_damaged(...)`, `_on_death(killer)`, `_on_force_state_changed()`.

signal health_changed(current: float, maximum: float)
signal damage_taken_from(source_pos: Vector3, amount: float)
signal died(character: CharacterBase, killer: Node)
signal force_state_changed(grabbed: bool, held: bool)
signal thrown_impact(impact_speed: float, damage: float)

const LAYER_WORLD := 1
const LAYER_CHARACTER := 2
const LAYER_PROP := 4
const LAYER_PROJECTILE := 8
const LAYER_RAGDOLL := 16
const CHARACTER_COLLISION_MASK := LAYER_WORLD | LAYER_CHARACTER | LAYER_PROP
const RAGDOLL_LAUNCH_SPEED := 6.5

const CAPSULE_RADIUS := 0.36
const CAPSULE_HEIGHT := 1.80
const EYE_HEIGHT := 1.62
const EYE_HEIGHT_CROUCH := 1.12
const AIM_ORIGIN_HEIGHT := 1.45
const AIM_ORIGIN_HEIGHT_CROUCH := 1.0
const CHEST_HEIGHT := 1.2

const THROWN_LETHAL_SPEED := 6.5
const THROWN_DAMAGE_BASE_SPEED := 4.0
const THROWN_DAMAGE_PER_MPS := 16.0
const FORCE_THROW_WALL_LETHAL_SPEED := 12.5
const TROOPER_FORCE_THROW_MAX_DAMAGE := 55.0
const FORCE_GRAB_SLAM_SPEED := 5.5
const FALL_DAMAGE_MIN_HEIGHT := 2.0
const FALL_DAMAGE_LETHAL_HEIGHT := 5.2
const FALL_DAMAGE_MIN_SPEED := 5.2
const FORCE_SPIN_MAX_RAD_S := 11.0
const FORCE_SPIN_PIVOT := Vector3(0.0, 0.95, 0.0)
const THROWN_MAX_TIME := 4.0
const THROWN_GROUND_FRICTION := 14.0
const THROWN_RECOVER_SPEED := 2.2
const THROWN_RECOVER_STUN := 0.55
const KNOCKBACK_BALLISTIC_SPEED := 7.0

const FORCE_SPRING_GAIN := 8.0
const FORCE_MAX_SPEED := 18.0
const FORCE_VELOCITY_RESPONSE := 12.0

const NET_SEND_INTERVAL := 0.05

const NET_FLAG_CROUCH := 1
const NET_FLAG_SPRINT := 2
const NET_FLAG_DEFEND := 4
const NET_FLAG_GRABBED := 8
const NET_FLAG_HELD := 16
const NET_FLAG_DEAD := 32
const NET_FLAG_AIMING := 64
const NET_FLAG_FLASHLIGHT := 128
const NET_FLAG_SABER_LIT := 256
const NET_FLAG_SIDEARM := 512
const NET_FLAG_VR_PLAYER := 1024

const LOOPING_ANIM_KEYWORDS := [
	"idle", "walk", "run", "sprint", "loop", "guard", "hold", "fall", "crouch",
	"strafe", "grabbed", "aim", "cover", "shimmy", "suspended",
]
const NON_LOOPING_ANIM_KEYWORDS := [
	"enter", "exit", "start", "end", "_to_", "land", "attack", "hit", "death",
	"throw", "stab", "deflect", "dodge", "roll", "vault", "climb", "launch", "getup", "react",
	"recoil", "bash", "release",
]
## Authoritative per-clip loop flags written by tools/blender/build_animations.py.
const ANIM_METADATA_PATH := "res://assets/animations/anim_metadata.json"

static var _anim_meta_cache: Dictionary = {}
static var _anim_meta_loaded: bool = false
static var _anim_loop_flags: Dictionary = {}
static var _anim_loop_flags_loaded: bool = false
static var _shared_anim_lib_cache: Dictionary = {}

@export var team: String = "jedi"
@export var is_player_controlled: bool = false
@export var is_peaceful_npc: bool = false
@export var infinite_health: bool = false
@export var peer_id: int = 1
@export var max_health: float = 100.0
## Multiplier on project gravity for free movement.
@export var gravity_multiplier: float = 1.0
## Seconds before a corpse is freed (<= 0 keeps corpses forever).
@export var corpse_cleanup_delay: float = 10.0
## Removes horizontal (X/Z) Hips translation from merged clips so the capsule drives locomotion.
@export var strip_root_motion: bool = true
## Extra animation GLBs merged at _ready (missing files are skipped safely).
@export var animation_library_paths: PackedStringArray = PackedStringArray()

var health: float = 100.0
var is_dead: bool = false
var is_force_grabbed: bool = false
var is_force_held: bool = false
var is_crouching: bool = false
var is_sprinting: bool = false
var is_defending: bool = false

var visual_root: Node3D
var skeleton: Skeleton3D
var anim_player: AnimationPlayer
var anim_tree: AnimationTree
var camera_rig: CameraRig
var collision_shape: CollisionShape3D
var ragdoll_system: RagdollSystem

## Generic state shared with subclasses / AI.
var invulnerable_timer: float = 0.0
var stun_timer: float = 0.0
var aim_direction_override: Vector3 = Vector3.ZERO

## Force interaction state.
var force_holder: Node3D = null
var force_target_position: Vector3 = Vector3.ZERO
var force_target_velocity: Vector3 = Vector3.ZERO
var thrower: Node = null
var last_attacker: Node = null

var _gravity: float = 9.81
var _force_has_target: bool = false
var _thrown_timer: float = 0.0
var _thrown_elapsed: float = 0.0
var _impact_cooldown: float = 0.0
var _last_hit_pos: Vector3 = Vector3.ZERO
var _last_knockback: Vector3 = Vector3.ZERO
var _pending_damage_kind: String = ""
var _last_damage_kind: String = ""
var _pending_hit_ctx_kind: String = ""
var _pending_hit_slash_dir: Vector3 = Vector3.ZERO
var _last_hit_ctx_kind: String = ""
var _last_hit_slash_dir: Vector3 = Vector3.ZERO
var _stun_elapsed: float = 0.0
var _root_motion_enabled: bool = false
var _ragdoll_prev_vel: Vector3 = Vector3.ZERO
var _ragdoll_vel_prev2: Vector3 = Vector3.ZERO
var _ragdoll_settle_time: float = 0.0
var _force_spin_basis: Basis = Basis.IDENTITY
var _force_ang_vel: Vector3 = Vector3.ZERO
var _force_prev_vel: Vector3 = Vector3.ZERO
var _force_float_time: float = 0.0
var _force_aura: ForceGripAura = null
var _thrown_peak_y: float = 0.0
var _thrown_initial_down_speed: float = 0.0
var _wall_impact_taken: bool = false
var _fall_impact_taken: bool = false
var _throw_damage_taken: float = 0.0
var _dead_floor_thud_done: bool = false
var _hitstop_timer: float = 0.0
var _hitstop_elapsed: float = 0.0
var _hitstop_shudder_dir: Vector3 = Vector3.ZERO
var _anim_speed_before_hitstop: float = 1.0
var _current_anim: String = ""
var _skeleton_track_prefix: String = ""
var _anim_tree_ready: bool = false
var _anim_tree_upper_node: AnimationNodeAnimation = null
var _anim_tree_action_sm: AnimationNodeStateMachine = null
var _anim_tree_upper_filter_count: int = 0
var _anim_tree_loco_pos: Vector2 = Vector2.ZERO
var _anim_tree_loco_target: Vector2 = Vector2.ZERO
var _anim_tree_upper_weight: float = 0.0
var _anim_tree_upper_target: float = 0.0
var _anim_tree_action_weight: float = 0.0
var _anim_tree_action_target: float = 0.0
var _anim_tree_action_elapsed: float = 0.0
var _anim_tree_action_duration: float = 0.0
var _anim_tree_action_looping: bool = false
var _anim_tree_speed_scale: float = 1.0
var _anim_tree_blend_rate: float = 12.0
var _net_send_timer: float = 0.0
var _net_has_state: bool = false
var _net_pos: Vector3 = Vector3.ZERO
var _net_vel: Vector3 = Vector3.ZERO
var _net_yaw: float = 0.0
var _net_anim: String = ""
var _net_anim_seq: int = 0
const VR_AVATAR_IK_SCRIPT := preload("res://scripts/characters/vr_avatar_ik_modifier.gd")

var _net_last_anim_seq: int = -1
var _net_force_target_timer: float = 0.0
var is_remote_vr_player: bool = false
var _vr_remote_flags: int = 0
var _vr_remote_pose_age: float = 99.0
var _vr_avatar_ik: SkeletonModifier3D = null


# ==============================================================================
# LIFECYCLE
# ==============================================================================

func _ready() -> void:
	health = max_health
	_gravity = float(ProjectSettings.get_setting("physics/3d/default_gravity", 9.81))
	collision_layer = LAYER_CHARACTER
	collision_mask = CHARACTER_COLLISION_MASK
	floor_snap_length = 0.32
	floor_max_angle = deg_to_rad(50.0)
	add_to_group("character")
	if team != "" and not is_in_group(team):
		add_to_group(team)
	_ensure_collision_shape()
	_ensure_visual_root()
	refresh_visual_nodes()
	for path in animation_library_paths:
		load_animation_library(path)
	var existing_rig := get_node_or_null("CameraRig") as CameraRig
	if existing_rig != null:
		camera_rig = existing_rig
	if is_player_controlled:
		set_player_controlled(true)
	elif camera_rig != null:
		camera_rig.set_active(false)


func _physics_process(delta: float) -> void:
	var local := is_locally_simulated()
	if local and not is_dead:
		_gather_input(delta)
	if _hitstop_timer > 0.0:
		_hitstop_timer -= delta
		_hitstop_elapsed += delta
		# High-frequency micro-shudder on struck non-player targets so the 40-55ms blade contact feels visceral!
		if _hitstop_shudder_dir.length_squared() > 0.0001 and not is_player_controlled and visual_root != null and is_instance_valid(visual_root):
			var decay := clampf(_hitstop_timer / 0.055, 0.0, 1.0)
			var wave := cos(_hitstop_elapsed * 420.0) * 0.015 * decay
			var local_dir := global_basis.transposed() * _hitstop_shudder_dir
			visual_root.position = Vector3(local_dir.x, local_dir.y * 0.35, local_dir.z) * wave
		if _hitstop_timer <= 0.0:
			_end_hitstop()
		return
	_tick_animation_tree(delta)
	if not local:
		if is_dead:
			_process_dead(delta)
		else:
			_process_remote_interpolation(delta)
		return
	_tick_base_timers(delta)
	if not is_dead:
		_always_tick(delta)
	if is_dead:
		_process_dead(delta)
	elif is_force_grabbed or is_force_held:
		_process_force_suspended(delta)
	elif _thrown_timer > 0.0:
		_process_thrown(delta)
	elif stun_timer > 0.0:
		_reset_visual_root_pose(delta)
		_process_stunned(delta)
	else:
		_reset_visual_root_pose(delta)
		_physics_tick(delta)
		move_and_slide()
		_post_move(delta)
	_net_broadcast(delta)


# ==============================================================================
# VIRTUAL HOOKS
# ==============================================================================

## Read local player input. Called every physics frame (also during hit-stop) for local, living characters.
func _gather_input(_delta: float) -> void:
	pass


## Called every non-hit-stop physics frame while alive, before the state branch.
func _always_tick(_delta: float) -> void:
	pass


## Free-movement tick: write `velocity`. Base applies gravity and ground friction only.
func _physics_tick(delta: float) -> void:
	apply_gravity(delta)
	if is_on_floor():
		var h := Vector3(velocity.x, 0.0, velocity.z).move_toward(Vector3.ZERO, 20.0 * delta)
		velocity.x = h.x
		velocity.z = h.z


## Called after move_and_slide() in free movement.
func _post_move(_delta: float) -> void:
	pass


func _on_damaged(_amount: float, attacker: Node, hit_pos: Vector3, knockback: Vector3) -> void:
	if knockback.length() > 0.5:
		var dir_suffix := _hit_react_direction_suffix(attacker, hit_pos, knockback)
		_play_team_anim(PackedStringArray(["hit_react_" + dir_suffix, "hit_react", "hit"]), 0.06, true)


func _hit_react_direction_suffix(attacker: Node, hit_pos: Vector3, knockback: Vector3) -> String:
	var incoming := Vector3.ZERO
	if knockback.length_squared() > 0.04:
		incoming = -knockback
	elif attacker != null and attacker is Node3D:
		incoming = (attacker as Node3D).global_position - global_position
	elif hit_pos != Vector3.ZERO:
		incoming = hit_pos - global_position
	incoming.y = 0.0
	if incoming.length_squared() < 0.0001:
		return "f"
	incoming = incoming.normalized()
	var fwd := get_facing_direction()
	var right := fwd.cross(Vector3.UP)
	var fd := incoming.dot(fwd)
	var rd := incoming.dot(right)
	if absf(rd) > absf(fd):
		return "r" if rd > 0.0 else "l"
	return "f" if fd >= 0.0 else "b"


func _on_death(_killer: Node) -> void:
	_play_team_anim(PackedStringArray(["death"]), 0.08, true)


func _on_force_state_changed() -> void:
	if is_force_grabbed or is_force_held:
		_play_team_anim(PackedStringArray(["force_grabbed", "grabbed"]), 0.12)


# ==============================================================================
# COLLISION & VISUAL SETUP
# ==============================================================================

func _ensure_collision_shape() -> void:
	collision_shape = null
	for child in get_children():
		if child is CollisionShape3D:
			collision_shape = child as CollisionShape3D
			break
	if collision_shape == null:
		collision_shape = CollisionShape3D.new()
		collision_shape.name = "CollisionShape3D"
		add_child(collision_shape)
	set_capsule_height(CAPSULE_HEIGHT)


## Resizes the capsule while keeping feet at Y = 0 (used for crouching).
func set_capsule_height(height: float) -> void:
	if collision_shape == null:
		return
	var target_height := maxf(height, CAPSULE_RADIUS * 2.0 + 0.02)
	var target_pos := Vector3(0.0, target_height * 0.5, 0.0)
	var capsule := collision_shape.shape as CapsuleShape3D
	if capsule != null and is_equal_approx(capsule.radius, CAPSULE_RADIUS) and is_equal_approx(capsule.height, target_height):
		if not collision_shape.position.is_equal_approx(target_pos) or collision_shape.rotation != Vector3.ZERO:
			collision_shape.position = target_pos
			collision_shape.rotation = Vector3.ZERO
		return
	# Never mutate a capsule shared by other scene instances: build a fresh one.
	capsule = CapsuleShape3D.new()
	capsule.radius = CAPSULE_RADIUS
	capsule.height = target_height
	collision_shape.shape = capsule
	collision_shape.position = target_pos
	collision_shape.rotation = Vector3.ZERO


func _ensure_visual_root() -> void:
	visual_root = get_node_or_null("VisualRoot") as Node3D
	if visual_root == null:
		visual_root = Node3D.new()
		visual_root.name = "VisualRoot"
		add_child(visual_root)
	# glTF exports face +Z; CharacterBody3D forward is -Z.
	visual_root.rotation = Vector3(0.0, PI, 0.0)


## Re-discovers Skeleton3D and the character AnimationPlayer under VisualRoot.
## Call again after swapping body meshes (JediAppearance does this through `appearance_changed`).
func refresh_visual_nodes() -> void:
	if visual_root == null:
		_ensure_visual_root()
	skeleton = _find_first_skeleton(visual_root)
	if anim_player == null or not is_instance_valid(anim_player):
		anim_player = visual_root.get_node_or_null("AnimationPlayer") as AnimationPlayer
	if anim_player == null:
		anim_player = AnimationPlayer.new()
		anim_player.name = "AnimationPlayer"
		visual_root.add_child(anim_player)
		anim_player.root_node = NodePath("..")
	if not anim_player.has_animation_library(""):
		anim_player.add_animation_library("", AnimationLibrary.new())
	_absorb_embedded_animation_players()
	_retarget_library_to_skeleton()
	_ensure_ragdoll_system()
	if _anim_tree_ready or (anim_player != null and anim_player.get_animation_list().size() > 0):
		_setup_animation_tree()


func _ensure_ragdoll_system() -> void:
	if ragdoll_system == null or not is_instance_valid(ragdoll_system):
		ragdoll_system = get_node_or_null("RagdollSystem") as RagdollSystem
	if ragdoll_system == null:
		ragdoll_system = RagdollSystem.new()
		ragdoll_system.name = "RagdollSystem"
		add_child(ragdoll_system)
	if skeleton != null and not ragdoll_system.is_active():
		ragdoll_system.bind_skeleton(skeleton, self)


func _find_first_skeleton(root: Node) -> Skeleton3D:
	if root == null:
		return null
	if root is Skeleton3D:
		return root as Skeleton3D
	for child in root.get_children():
		var found := _find_first_skeleton(child)
		if found != null:
			return found
	return null


func _find_animation_players(root: Node, out: Array[AnimationPlayer]) -> void:
	if root == null:
		return
	if root is AnimationPlayer:
		out.append(root as AnimationPlayer)
	for child in root.get_children():
		_find_animation_players(child, out)


func _absorb_embedded_animation_players() -> void:
	var players: Array[AnimationPlayer] = []
	_find_animation_players(visual_root, players)
	for ap in players:
		if ap == anim_player or ap.has_meta("o66_absorbed"):
			continue
		ap.set_meta("o66_absorbed", true)
		_merge_from_player(ap)
		ap.stop()
		ap.active = false


# ==============================================================================
# ANIMATION LIBRARY MERGING
# ==============================================================================

## Loads an exported GLB (or AnimationLibrary resource), extracts every clip from its AnimationPlayer,
## retargets bone tracks to our Skeleton3D, and merges them into our AnimationPlayer.
## Returns false cleanly if the file doesn't exist yet or contains no animations.
func load_animation_library(glb_path: String) -> bool:
	if glb_path.is_empty() or not ResourceLoader.exists(glb_path):
		return false
	if anim_player == null:
		refresh_visual_nodes()
	var target_lib := anim_player.get_animation_library("")
	if target_lib == null:
		return false
	var prefix := _get_skeleton_track_prefix()
	_skeleton_track_prefix = prefix
	var cache_key := "%s|%s|%s" % [glb_path, prefix, str(strip_root_motion)]
	if _shared_anim_lib_cache.has(cache_key):
		var cached_lib := _shared_anim_lib_cache[cache_key] as AnimationLibrary
		if cached_lib != null:
			var copied := 0
			for cname in cached_lib.get_animation_list():
				var canim := cached_lib.get_animation(cname)
				if canim == null:
					continue
				if target_lib.has_animation(cname):
					target_lib.remove_animation(cname)
				target_lib.add_animation(cname, canim)
				copied += 1
			if copied > 0:
				_setup_animation_tree()
			return copied > 0
	var res: Resource = load(glb_path)
	if res == null:
		return false
	var prep_lib := AnimationLibrary.new()
	var merged := 0
	if res is AnimationLibrary:
		merged = _merge_library_into(res as AnimationLibrary, prep_lib)
	else:
		var scene := res as PackedScene
		if scene == null:
			return false
		var inst: Node = scene.instantiate()
		if inst == null:
			return false
		var players: Array[AnimationPlayer] = []
		_find_animation_players(inst, players)
		for ap in players:
			for lib_name in ap.get_animation_library_list():
				var src_lib := ap.get_animation_library(lib_name)
				if src_lib != null:
					merged += _merge_library_into(src_lib, prep_lib)
		inst.free()
	if merged > 0:
		_shared_anim_lib_cache[cache_key] = prep_lib
		for cname in prep_lib.get_animation_list():
			var canim := prep_lib.get_animation(cname)
			if canim == null:
				continue
			if target_lib.has_animation(cname):
				target_lib.remove_animation(cname)
			target_lib.add_animation(cname, canim)
		_setup_animation_tree()
	return merged > 0


## Loads every animation GLB inside `dir_path` whose file name starts with one of `name_prefixes`.
func load_animation_directory(dir_path: String, name_prefixes: PackedStringArray = PackedStringArray()) -> int:
	if not DirAccess.dir_exists_absolute(dir_path):
		return 0
	var seen := {}
	var count := 0
	for raw in DirAccess.get_files_at(dir_path):
		var fname := String(raw).trim_suffix(".remap").trim_suffix(".import")
		var low := fname.to_lower()
		if not (low.ends_with(".glb") or low.ends_with(".gltf") or low.ends_with(".res") or low.ends_with(".tres")):
			continue
		if seen.has(fname):
			continue
		seen[fname] = true
		if not name_prefixes.is_empty():
			var ok := false
			for prefix in name_prefixes:
				if low.begins_with(String(prefix).to_lower()):
					ok = true
					break
			if not ok:
				continue
		if load_animation_library(dir_path.path_join(fname)):
			count += 1
	if count > 0:
		_setup_animation_tree()
	return count


func _merge_from_player(src: AnimationPlayer) -> int:
	var merged := 0
	for lib_name in src.get_animation_library_list():
		var lib := src.get_animation_library(lib_name)
		if lib != null:
			merged += _merge_library(lib)
	return merged


func _merge_library(lib: AnimationLibrary) -> int:
	if anim_player == null:
		return 0
	var target_lib := anim_player.get_animation_library("")
	if target_lib == null:
		return 0
	return _merge_library_into(lib, target_lib)


func _merge_library_into(lib: AnimationLibrary, target_lib: AnimationLibrary) -> int:
	var merged := 0
	for anim_name in lib.get_animation_list():
		var src_anim := lib.get_animation(anim_name)
		if src_anim == null:
			continue
		var anim := src_anim.duplicate(true) as Animation
		var clean := _clean_anim_name(String(anim_name))
		if clean.is_empty() or clean == "reset":
			continue
		_prepare_animation(anim, clean)
		if target_lib.has_animation(clean):
			target_lib.remove_animation(clean)
		target_lib.add_animation(clean, anim)
		_apply_loop_mode(clean, anim)
		merged += 1
	return merged


func _clean_anim_name(raw: String) -> String:
	var n := raw
	var bar := n.rfind("|")
	if bar >= 0:
		n = n.substr(bar + 1)
	return n.strip_edges().to_lower().replace(" ", "_")


func _apply_loop_mode(anim_name: String, anim: Animation) -> void:
	var flags := _get_anim_loop_flags()
	if flags.has(anim_name):
		anim.loop_mode = Animation.LOOP_LINEAR if bool(flags[anim_name]) else Animation.LOOP_NONE
		return
	for word in NON_LOOPING_ANIM_KEYWORDS:
		if anim_name.contains(word):
			anim.loop_mode = Animation.LOOP_NONE
			return
	for word in LOOPING_ANIM_KEYWORDS:
		if anim_name.contains(word):
			anim.loop_mode = Animation.LOOP_LINEAR
			return


static func _load_anim_metadata() -> Dictionary:
	if _anim_meta_loaded:
		return _anim_meta_cache
	_anim_meta_loaded = true
	if not FileAccess.file_exists(ANIM_METADATA_PATH):
		return _anim_meta_cache
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(ANIM_METADATA_PATH))
	if parsed is Dictionary:
		var clips: Variant = (parsed as Dictionary).get("clips", null)
		if clips is Dictionary:
			for clip_name in (clips as Dictionary).keys():
				var entry: Variant = (clips as Dictionary)[clip_name]
				if entry is Dictionary:
					_anim_meta_cache[str(clip_name).to_lower()] = entry
	return _anim_meta_cache


static func get_clip_metadata(clip_name: String) -> Dictionary:
	var meta := _load_anim_metadata()
	var key := clip_name.to_lower()
	return (meta.get(key, {}) as Dictionary) if meta.has(key) else {}


func get_anim_metadata(clip_name: String) -> Dictionary:
	return get_clip_metadata(clip_name)


func get_anim_ground_speed(clip_name: String, fallback: float = 0.0) -> float:
	var entry := get_clip_metadata(clip_name)
	if entry.has("ground_speed_mps"):
		var spd := float(entry["ground_speed_mps"])
		if spd > 0.05:
			return spd
	return fallback


func _exit_tree() -> void:
	if ragdoll_system != null and is_instance_valid(ragdoll_system):
		ragdoll_system.cleanup()


func set_root_motion_enabled(enabled: bool) -> void:
	_root_motion_enabled = enabled
	if anim_player != null and not anim_player.root_motion_track.is_empty():
		# Never assign Hips as Godot root_motion_track: it strips vertical Y=0.94m and drops the mesh into the floor.
		anim_player.root_motion_track = NodePath("")


func is_root_motion_enabled() -> bool:
	return _root_motion_enabled


static func _get_anim_loop_flags() -> Dictionary:
	if _anim_loop_flags_loaded:
		return _anim_loop_flags
	_anim_loop_flags_loaded = true
	var clips := _load_anim_metadata()
	for clip_name in clips.keys():
		var entry: Variant = clips[clip_name]
		if entry is Dictionary and (entry as Dictionary).has("loop"):
			_anim_loop_flags[str(clip_name).to_lower()] = (entry as Dictionary)["loop"] == true
	return _anim_loop_flags


func _get_skeleton_track_prefix() -> String:
	if anim_player == null or skeleton == null:
		return "Skeleton3D"
	var anim_root := anim_player.get_node_or_null(anim_player.root_node)
	if anim_root == null:
		return "Skeleton3D"
	return str(anim_root.get_path_to(skeleton))


## Keeps only bone transform tracks, points them at our skeleton, and strips horizontal root motion
## except on clips flagged with `"root_motion": true` in anim_metadata.json (or attack/dodge clips).
func _prepare_animation(anim: Animation, _raw_name: String = "") -> void:
	var prefix := _get_skeleton_track_prefix()
	# Always strip horizontal Hips X/Z translation so capsule velocity drives locomotion without snaps.
	var keep_xz := false
	var i := anim.get_track_count() - 1
	while i >= 0:
		var ttype := anim.track_get_type(i)
		var path: NodePath = anim.track_get_path(i)
		var is_bone_track := (ttype == Animation.TYPE_POSITION_3D or ttype == Animation.TYPE_ROTATION_3D or ttype == Animation.TYPE_SCALE_3D) and path.get_subname_count() > 0
		if not is_bone_track:
			anim.remove_track(i)
			i -= 1
			continue
		var bone := String(path.get_subname(path.get_subname_count() - 1))
		anim.track_set_path(i, NodePath("%s:%s" % [prefix, bone]))
		if strip_root_motion and not keep_xz and ttype == Animation.TYPE_POSITION_3D and bone == "Hips" and not anim.track_is_compressed(i):
			var key_count := anim.track_get_key_count(i)
			if key_count > 0:
				var first: Vector3 = anim.track_get_key_value(i, 0)
				for k in key_count:
					var v: Vector3 = anim.track_get_key_value(i, k)
					anim.track_set_key_value(i, k, Vector3(first.x, v.y, first.z))
		i -= 1


func _retarget_library_to_skeleton() -> void:
	if anim_player == null:
		return
	var prefix := _get_skeleton_track_prefix()
	if prefix == _skeleton_track_prefix:
		return
	_skeleton_track_prefix = prefix
	var lib := anim_player.get_animation_library("")
	if lib == null:
		return
	for anim_name in lib.get_animation_list():
		var src_anim := lib.get_animation(anim_name)
		if src_anim == null:
			continue
		var anim := src_anim.duplicate(true) as Animation
		for i in anim.get_track_count():
			var path: NodePath = anim.track_get_path(i)
			if path.get_subname_count() == 0:
				continue
			var bone := String(path.get_subname(path.get_subname_count() - 1))
			anim.track_set_path(i, NodePath("%s:%s" % [prefix, bone]))
		lib.remove_animation(anim_name)
		lib.add_animation(anim_name, anim)


func has_anim(anim_name: String) -> bool:
	return anim_player != null and anim_player.has_animation(anim_name)


## Plays `anim_name` with cross-fade. Missing clips are ignored silently (assets may still be building).
func play_anim(anim_name: String, blend: float = 0.14, force_restart: bool = false) -> void:
	_net_anim = anim_name
	if not has_anim(anim_name):
		return
	if _anim_tree_ready and anim_tree != null and is_instance_valid(anim_tree) and anim_tree.active:
		if not force_restart and _current_anim == anim_name and _anim_tree_action_target > 0.5 and is_anim_playing():
			return
		var anim_res := anim_player.get_animation(anim_name)
		_anim_tree_action_duration = anim_res.length if anim_res != null else 0.5
		_anim_tree_action_looping = anim_res != null and anim_res.loop_mode != Animation.LOOP_NONE
		_anim_tree_action_elapsed = 0.0
		_anim_tree_action_target = 1.0
		_anim_tree_blend_rate = 1.0 / maxf(blend, 0.03)
		if blend <= 0.01:
			_anim_tree_action_weight = 1.0
			anim_tree.set("parameters/ActionBlend/blend_amount", 1.0)
		if _anim_tree_action_sm != null and _anim_tree_action_sm.has_node(anim_name):
			var pb := anim_tree.get("parameters/ActionSM/playback") as AnimationNodeStateMachinePlayback
			if pb != null:
				pb.start(anim_name, true)
		if force_restart:
			_net_anim_seq += 1
		_current_anim = anim_name
		return
	if not force_restart and _current_anim == anim_name and anim_player.is_playing():
		return
	anim_player.play(anim_name, blend)
	if force_restart:
		anim_player.seek(0.0, true)
		_net_anim_seq += 1
	_current_anim = anim_name


func is_anim_playing() -> bool:
	if _anim_tree_ready and anim_tree != null and is_instance_valid(anim_tree) and anim_tree.active:
		if _anim_tree_action_target <= 0.5:
			return true
		return _anim_tree_action_looping or (_anim_tree_action_elapsed < _anim_tree_action_duration)
	return anim_player != null and anim_player.is_playing()


func set_anim_speed_scale(spd: float) -> void:
	_anim_tree_speed_scale = clampf(spd, 0.0, 3.0)
	if anim_player != null:
		anim_player.speed_scale = _anim_tree_speed_scale
	if _anim_tree_ready and anim_tree != null and is_instance_valid(anim_tree):
		anim_tree.set("parameters/ActionScale/scale", _anim_tree_speed_scale)


## v1.30.0 A1: Builds real AnimationTree (8-way BlendSpace2D Locomotion + bone-masked Upper-Body Split + ActionSM).
func _setup_animation_tree() -> void:
	if visual_root == null or anim_player == null or not is_instance_valid(anim_player):
		return
	var lib := anim_player.get_animation_library("")
	if lib == null:
		return
	var all_clips := lib.get_animation_list()
	if all_clips.is_empty():
		return

	var prefix := team + "_"
	var idle_clip := _pick_first_existing_clip([prefix + "idle_ready", prefix + "idle_rifle", prefix + "idle"])
	if idle_clip.is_empty():
		return

	if anim_tree == null or not is_instance_valid(anim_tree):
		anim_tree = visual_root.get_node_or_null("AnimationTree") as AnimationTree
	if anim_tree == null:
		anim_tree = AnimationTree.new()
		anim_tree.name = "AnimationTree"
		visual_root.add_child(anim_tree)

	var bt := AnimationNodeBlendTree.new()

	# 1. 8-Way Locomotion BlendSpace2D (X = strafe [-1..1], Y = forward [-1..1])
	var bs2d := AnimationNodeBlendSpace2D.new()
	bs2d.blend_mode = AnimationNodeBlendSpace2D.BLEND_MODE_INTERPOLATED
	bs2d.min_space = Vector2(-1.0, -1.0)
	bs2d.max_space = Vector2(1.0, 1.0)
	var walk_clip := _pick_first_existing_clip([prefix + "walk", prefix + "walk_guard", idle_clip])
	var run_clip := _pick_first_existing_clip([prefix + "run", walk_clip, idle_clip])
	var sprint_clip := _pick_first_existing_clip([prefix + "sprint", run_clip, walk_clip])
	var strafe_l := _pick_first_existing_clip([prefix + "strafe_l", walk_clip, idle_clip])
	var strafe_r := _pick_first_existing_clip([prefix + "strafe_r", walk_clip, idle_clip])
	var back_clip := _pick_first_existing_clip([prefix + "walk_guard", walk_clip, idle_clip])
	var bs_points := [
		[idle_clip, Vector2(0.0, 0.0)],
		[walk_clip, Vector2(0.0, 0.44)],
		[run_clip, Vector2(0.0, 0.78)],
		[sprint_clip, Vector2(0.0, 1.0)],
		[strafe_l, Vector2(-0.78, 0.0)],
		[strafe_r, Vector2(0.78, 0.0)],
		[back_clip, Vector2(0.0, -0.58)],
		[strafe_l, Vector2(-0.55, 0.55)],
		[strafe_r, Vector2(0.55, 0.55)],
		[strafe_l, Vector2(-0.55, -0.50)],
		[strafe_r, Vector2(0.55, -0.50)],
	]
	for idx in bs_points.size():
		var entry: Array = bs_points[idx]
		var an := AnimationNodeAnimation.new()
		an.animation = str(entry[0])
		bs2d.add_blend_point(an, entry[1] as Vector2, -1, "loco_%d" % idx)

	var loco_scale := AnimationNodeTimeScale.new()

	# 2. Independent Upper-Body Split (Blend2 with bone filter strictly on Spine -> Head & Arms/Hands!)
	var upper_node := AnimationNodeAnimation.new()
	var default_upper := _pick_first_existing_clip([prefix + "guard_idle", prefix + "walk_guard", prefix + "deflect_mid", prefix + "aim_idle", idle_clip])
	upper_node.animation = default_upper
	_anim_tree_upper_node = upper_node

	var upper_blend := AnimationNodeBlend2.new()
	upper_blend.filter_enabled = true
	var skel_prefix := _get_skeleton_track_prefix()
	var upper_bones := [
		"Spine", "Spine1", "Spine2", "Neck", "Head",
		"LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
		"RightShoulder", "RightArm", "RightForeArm", "RightHand",
	]
	var filter_cnt := 0
	for bname in upper_bones:
		if skeleton == null or skeleton.find_bone(bname) >= 0:
			upper_blend.set_filter_path(NodePath("%s:%s" % [skel_prefix, bname]), true)
			filter_cnt += 1
	if skeleton != null:
		for bi in skeleton.get_bone_count():
			var bn := skeleton.get_bone_name(bi)
			if bn.contains("HandThumb") or bn.contains("HandIndex") or bn.contains("HandMiddle") or bn.contains("HandRing") or bn.contains("HandPinky"):
				upper_blend.set_filter_path(NodePath("%s:%s" % [skel_prefix, bn]), true)
				filter_cnt += 1
	_anim_tree_upper_filter_count = filter_cnt

	# 3. Full-Body Action StateMachine (every clip registered for deterministic frame-0 combat restarts!)
	var action_sm := AnimationNodeStateMachine.new()
	for cname in all_clips:
		var an_clip := AnimationNodeAnimation.new()
		an_clip.animation = cname
		action_sm.add_node(cname, an_clip)
	_anim_tree_action_sm = action_sm

	var action_scale := AnimationNodeTimeScale.new()
	var action_blend := AnimationNodeBlend2.new()

	bt.add_node("LocomotionBS2D", bs2d, Vector2(0, 0))
	bt.add_node("LocoScale", loco_scale, Vector2(220, 0))
	bt.add_node("UpperClip", upper_node, Vector2(220, 180))
	bt.add_node("UpperBlend", upper_blend, Vector2(440, 60))
	bt.add_node("ActionSM", action_sm, Vector2(220, 340))
	bt.add_node("ActionScale", action_scale, Vector2(440, 340))
	bt.add_node("ActionBlend", action_blend, Vector2(680, 160))

	bt.connect_node("LocoScale", 0, "LocomotionBS2D")
	bt.connect_node("UpperBlend", 0, "LocoScale")
	bt.connect_node("UpperBlend", 1, "UpperClip")
	bt.connect_node("ActionScale", 0, "ActionSM")
	bt.connect_node("ActionBlend", 0, "UpperBlend")
	bt.connect_node("ActionBlend", 1, "ActionScale")
	bt.connect_node("output", 0, "ActionBlend")

	anim_tree.tree_root = bt
	anim_tree.anim_player = anim_tree.get_path_to(anim_player)
	anim_tree.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_PHYSICS
	anim_tree.active = not is_dead
	anim_tree.set("parameters/LocomotionBS2D/blend_position", Vector2.ZERO)
	anim_tree.set("parameters/LocoScale/scale", 1.0)
	anim_tree.set("parameters/UpperBlend/blend_amount", 0.0)
	anim_tree.set("parameters/ActionScale/scale", 1.0)
	anim_tree.set("parameters/ActionBlend/blend_amount", 0.0)
	_anim_tree_ready = true
	_anim_tree_action_weight = 0.0
	_anim_tree_action_target = 0.0


func _pick_first_existing_clip(candidates: Array) -> String:
	for c in candidates:
		var s := str(c)
		if has_anim(s):
			return s
	return ""


## Drives the 8-way BlendSpace2D locomotion & optional bone-filtered upper-body split (v1.30.0 A1).
func update_locomotion_blend_space(
	local_vel_norm: Vector2,
	speed_scale: float = 1.0,
	label_anim: String = "",
	upper_clip: String = "",
	upper_weight: float = 0.0
) -> void:
	if not _anim_tree_ready or anim_tree == null or not is_instance_valid(anim_tree):
		return
	_anim_tree_loco_target = Vector2(clampf(local_vel_norm.x, -1.0, 1.0), clampf(local_vel_norm.y, -1.0, 1.0))
	_anim_tree_action_target = 0.0
	_anim_tree_blend_rate = 9.5
	anim_tree.set("parameters/LocoScale/scale", clampf(speed_scale, 0.65, 1.5))
	if not upper_clip.is_empty() and has_anim(upper_clip) and _anim_tree_upper_node != null:
		if _anim_tree_upper_node.animation != upper_clip:
			_anim_tree_upper_node.animation = upper_clip
		_anim_tree_upper_target = clampf(upper_weight, 0.0, 1.0)
	else:
		_anim_tree_upper_target = 0.0
	if not label_anim.is_empty():
		_current_anim = label_anim
		_net_anim = label_anim


func _tick_animation_tree(delta: float) -> void:
	if not _anim_tree_ready or anim_tree == null or not is_instance_valid(anim_tree):
		return
	var want_active := not is_ragdoll_active()
	if anim_tree.active != want_active:
		anim_tree.active = want_active
	if not want_active:
		return
	var dt := minf(delta, 0.05)
	_anim_tree_loco_pos = _anim_tree_loco_pos.lerp(_anim_tree_loco_target, minf(1.0, dt * 11.0))
	_anim_tree_upper_weight = lerpf(_anim_tree_upper_weight, _anim_tree_upper_target, minf(1.0, dt * 12.0))
	_anim_tree_action_weight = move_toward(_anim_tree_action_weight, _anim_tree_action_target, dt * _anim_tree_blend_rate)
	anim_tree.set("parameters/LocomotionBS2D/blend_position", _anim_tree_loco_pos)
	anim_tree.set("parameters/UpperBlend/blend_amount", _anim_tree_upper_weight)
	anim_tree.set("parameters/ActionBlend/blend_amount", _anim_tree_action_weight)
	if _anim_tree_action_target > 0.5:
		_anim_tree_action_elapsed += dt * maxf(_anim_tree_speed_scale, 0.01)


func has_animation_tree() -> bool:
	return _anim_tree_ready and anim_tree != null and is_instance_valid(anim_tree)


func get_anim_tree() -> AnimationTree:
	return anim_tree


func get_locomotion_blend_pos() -> Vector2:
	return _anim_tree_loco_pos


func get_upper_body_blend_weight() -> float:
	return _anim_tree_upper_weight


func get_upper_body_filter_count() -> int:
	return _anim_tree_upper_filter_count


## Plays the first clip in `names` that exists. Returns the chosen name (or "").
func play_first_available(names: PackedStringArray, blend: float = 0.14, force_restart: bool = false) -> String:
	for n in names:
		if has_anim(n):
			play_anim(n, blend, force_restart)
			return n
	if not names.is_empty():
		_net_anim = names[0]
	return ""


func get_current_anim() -> String:
	return _current_anim


func _team_anim(suffix: String) -> String:
	return "%s_%s" % [team, suffix]


## Plays the first existing clip among team-prefixed suffixes, e.g. ["force_thrown", "thrown"].
func _play_team_anim(suffixes: PackedStringArray, blend: float = 0.1, force_restart: bool = false) -> String:
	var names := PackedStringArray()
	for s in suffixes:
		names.append(_team_anim(s))
	return play_first_available(names, blend, force_restart)


# ==============================================================================
# DAMAGE, HIT-STOP & DEATH
# ==============================================================================

func set_pending_damage_kind(kind: String) -> void:
	_pending_damage_kind = kind


## Attaches exact strike context ("light", "combo_finisher", "heavy", "stab", "melee", "blaster")
## and 3D slash direction before apply_damage() so directional stagger & lethal ragdolls follow the cut.
func set_pending_hit_context(ctx_kind: String, slash_dir: Vector3 = Vector3.ZERO) -> void:
	_pending_hit_ctx_kind = ctx_kind
	_pending_hit_slash_dir = slash_dir


func apply_damage(amount: float, attacker: Node = null, hit_pos: Vector3 = Vector3.ZERO, knockback: Vector3 = Vector3.ZERO) -> void:
	var kind := _pending_damage_kind
	_pending_damage_kind = ""
	var hit_ctx := _pending_hit_ctx_kind
	var hit_slash := _pending_hit_slash_dir
	_pending_hit_ctx_kind = ""
	_pending_hit_slash_dir = Vector3.ZERO
	if is_peaceful_npc or is_dead or amount <= 0.0 or invulnerable_timer > 0.0:
		return
	match _damage_routing(attacker):
		1:
			_forward_damage_to_server(amount, attacker, hit_pos, knockback, kind)
			return
		2:
			return
	_pending_damage_kind = kind
	_pending_hit_ctx_kind = hit_ctx
	_pending_hit_slash_dir = hit_slash
	_apply_damage_local(amount, attacker, hit_pos, knockback)


func _apply_damage_local(amount: float, attacker: Node, hit_pos: Vector3, knockback: Vector3) -> void:
	var damage_kind := _pending_damage_kind
	_pending_damage_kind = ""
	_last_damage_kind = damage_kind
	var hit_ctx := _pending_hit_ctx_kind
	var hit_slash := _pending_hit_slash_dir
	_pending_hit_ctx_kind = ""
	_pending_hit_slash_dir = Vector3.ZERO
	if hit_ctx.is_empty():
		hit_ctx = damage_kind if not damage_kind.is_empty() else ("heavy" if knockback.length() >= 5.5 else "light")
	_last_hit_ctx_kind = hit_ctx
	_last_hit_slash_dir = hit_slash
	if is_dead:
		return
	if infinite_health:
		health = max_health
	else:
		health = maxf(0.0, health - amount)
	last_attacker = attacker
	_last_hit_pos = hit_pos
	_last_knockback = knockback
	health_changed.emit(health, max_health)
	var src_pos := hit_pos
	if attacker != null and is_instance_valid(attacker) and attacker is Node3D:
		src_pos = (attacker as Node3D).global_position
	elif src_pos == Vector3.ZERO:
		src_pos = global_position - knockback.normalized() * 3.0 if knockback.length_squared() > 0.01 else global_position
	damage_taken_from.emit(src_pos, amount)
	if not infinite_health and health <= 0.0:
		if knockback.length_squared() > 0.01:
			velocity += knockback
		_die(attacker, damage_kind)
	else:
		if knockback.length_squared() > 0.01:
			_apply_knockback(knockback, attacker)
		_on_damaged(amount, attacker, hit_pos, knockback)
	_net_push_health(hit_pos, knockback)


## 0 = apply locally, 1 = forward to server, 2 = ignore (server will receive the owning client's request).
func _damage_routing(attacker: Node) -> int:
	if not _net_online():
		return 0
	var attacker_char := attacker as CharacterBase
	if not multiplayer.is_server():
		if attacker_char != null and attacker_char.is_player_controlled and attacker_char.is_locally_simulated():
			return 1
		return 2
	if attacker_char != null and attacker_char.is_player_controlled and attacker_char.peer_id != 1 and multiplayer.get_remote_sender_id() == 0:
		return 2
	return 0


func _apply_knockback(knockback: Vector3, source: Node) -> void:
	var mag := knockback.length()
	if mag >= KNOCKBACK_BALLISTIC_SPEED:
		apply_force_impulse(knockback, source)
	else:
		velocity += knockback
		_stun_elapsed = 0.0
		if _last_damage_kind == "heavy" or _last_hit_ctx_kind in ["heavy", "combo_finisher", "melee"] or mag >= 5.0:
			stun_timer = maxf(stun_timer, 0.68)
		elif _last_hit_ctx_kind in ["light", "stab", "saber"] or mag >= 3.0:
			stun_timer = maxf(stun_timer, 0.44)
		elif mag >= 2.2:
			stun_timer = maxf(stun_timer, 0.22)
		else:
			stun_timer = maxf(stun_timer, 0.12)


func heal(amount: float) -> void:
	if is_dead:
		return
	health = minf(max_health, health + amount)
	health_changed.emit(health, max_health)
	_net_push_health()


func is_alive() -> bool:
	return not is_dead


func trigger_hitstop(duration: float = 0.040, shudder_dir: Vector3 = Vector3.ZERO) -> void:
	if duration <= 0.0:
		return
	if _hitstop_timer <= 0.0 and anim_player != null:
		_anim_speed_before_hitstop = _anim_tree_speed_scale if _anim_tree_ready else anim_player.speed_scale
		anim_player.speed_scale = 0.0
		if _anim_tree_ready and anim_tree != null and is_instance_valid(anim_tree):
			anim_tree.set("parameters/ActionScale/scale", 0.0)
			anim_tree.set("parameters/LocoScale/scale", 0.0)
	_hitstop_timer = maxf(_hitstop_timer, duration)
	_hitstop_elapsed = 0.0
	if shudder_dir.length_squared() > 0.0001:
		_hitstop_shudder_dir = shudder_dir.normalized()
	elif _last_hit_slash_dir.length_squared() > 0.0001:
		_hitstop_shudder_dir = _last_hit_slash_dir.normalized()
	elif _last_knockback.length_squared() > 0.0001:
		_hitstop_shudder_dir = _last_knockback.normalized()
	else:
		_hitstop_shudder_dir = Vector3.ZERO


func _end_hitstop() -> void:
	_hitstop_timer = 0.0
	_hitstop_elapsed = 0.0
	_hitstop_shudder_dir = Vector3.ZERO
	if not is_force_grabbed and not is_force_held and visual_root != null and is_instance_valid(visual_root):
		visual_root.position = Vector3.ZERO
	if anim_player != null:
		var rest_spd := _anim_speed_before_hitstop if _anim_speed_before_hitstop > 0.05 else 1.0
		anim_player.speed_scale = rest_spd
		if _anim_tree_ready and anim_tree != null and is_instance_valid(anim_tree):
			anim_tree.set("parameters/ActionScale/scale", rest_spd)
			anim_tree.set("parameters/LocoScale/scale", 1.0)


func is_in_hitstop() -> bool:
	return _hitstop_timer > 0.0


func kill(killer: Node = null) -> void:
	if not is_dead:
		_apply_damage_local(health + 1.0, killer, global_position, Vector3.ZERO)


func _die(killer: Node, damage_kind: String = "") -> void:
	if is_dead:
		return
	is_dead = true
	health = 0.0
	var was_suspended := is_force_grabbed or is_force_held
	var kill_kind := damage_kind
	if kill_kind == "":
		if _wall_impact_taken or _fall_impact_taken or _thrown_timer > 0.0 or was_suspended:
			kill_kind = "force"
		else:
			kill_kind = "saber"
	is_force_grabbed = false
	is_force_held = false
	force_holder = null
	_force_has_target = false
	is_defending = false
	is_sprinting = false
	stun_timer = 0.0
	if was_suspended:
		_release_force_aura(velocity)
		force_state_changed.emit(false, false)
	_end_hitstop()
	if is_player_controlled and camera_rig != null and is_instance_valid(camera_rig) and camera_rig.is_first_person:
		camera_rig.set_first_person(false)
	var ragdoll_started := false
	if ragdoll_system != null and is_instance_valid(ragdoll_system):
		var launch_vel := velocity.limit_length(28.0)
		var impulse := _last_knockback * 28.0
		var launch_ang := _force_ang_vel
		if kill_kind == "saber":
			var slash_n := _last_hit_slash_dir.normalized() if _last_hit_slash_dir.length_squared() > 0.001 else Vector3.ZERO
			var kb_flat := Vector3(_last_knockback.x, 0.0, _last_knockback.z)
			var kb_n := kb_flat.normalized() if kb_flat.length_squared() > 0.001 else -get_facing_direction()
			var dir_mix := (kb_n * 0.65 + slash_n * 0.35).normalized() if slash_n.length_squared() > 0.01 else kb_n
			var is_heavy_kill := _last_hit_ctx_kind in ["heavy", "combo_finisher"]
			var min_speed := 7.6 if is_heavy_kill else (2.4 if _last_hit_ctx_kind == "stab" else 4.8)
			if launch_vel.length() < min_speed:
				launch_vel = dir_mix * min_speed + Vector3.UP * (2.2 if is_heavy_kill else 0.95)
			var imp_mag := 290.0 if is_heavy_kill else (95.0 if _last_hit_ctx_kind == "stab" else 175.0)
			if impulse.length() < imp_mag:
				impulse = dir_mix * imp_mag + Vector3.UP * (55.0 if is_heavy_kill else 28.0)
			# Add directional slash twist torque so sliced troopers whirl dramatically along the blade cut!
			var slash_twist := clampf(get_facing_direction().cross(slash_n).y, -1.0, 1.0) if slash_n.length_squared() > 0.01 else 0.6
			var pitch_tumble := Vector3.UP.cross(dir_mix)
			if pitch_tumble.length_squared() > 0.001:
				launch_ang += pitch_tumble.normalized() * (4.4 if is_heavy_kill else 2.8)
			launch_ang += Vector3.UP * (slash_twist * (5.6 if is_heavy_kill else 3.8))
		if impulse.length_squared() < 1.0 and launch_vel.length_squared() > 4.0:
			impulse = launch_vel * 16.0
		var hit_world := _last_hit_pos if _last_hit_pos.length_squared() > 0.0001 else get_chest_position()
		ragdoll_started = ragdoll_system.start_ragdoll(launch_vel, hit_world, impulse, true, launch_ang)
		_ragdoll_prev_vel = launch_vel
		_ragdoll_vel_prev2 = launch_vel
		_dead_floor_thud_done = false
		_reset_visual_root_pose(0.0, true)
	if ragdoll_started:
		# Disable the standing capsule completely so corpses never block living actors or float.
		collision_layer = 0
		collision_mask = 0
	else:
		# Fallback when no full skeleton is present (keeps colliding with the world only).
		collision_layer = 0
		collision_mask = LAYER_WORLD
	_on_death(killer)
	if ragdoll_started and anim_player != null and is_instance_valid(anim_player):
		# _on_death() may call play_anim("death"); keep anim paused while ragdoll owns the skeleton.
		anim_player.pause()
	if killer != null and is_instance_valid(killer) and killer != self:
		var killer_char := killer as CharacterBase
		var enemy := killer_char == null or killer_char.team != team
		if enemy:
			if killer.has_method("notify_enemy_killed"):
				killer.call("notify_enemy_killed", kill_kind)
			if _net_online() and multiplayer.is_server() and killer_char != null and killer_char.is_player_controlled and killer_char.peer_id > 1 and killer.is_inside_tree():
				killer.rpc_id(killer_char.peer_id, "_rpc_notify_enemy_killed", kill_kind)
	_register_death_with_match()
	died.emit(self, killer)
	_net_push_health(_last_hit_pos, _last_knockback)
	if corpse_cleanup_delay > 0.0 and is_inside_tree():
		get_tree().create_timer(corpse_cleanup_delay).timeout.connect(_on_corpse_timeout)


func _register_death_with_match() -> void:
	if not NetworkManager.is_authority():
		return
	if team == "jedi":
		MatchManager.register_jedi_death(is_player_controlled, peer_id)
	elif team == "trooper":
		MatchManager.register_trooper_death(is_player_controlled, peer_id)


func _on_corpse_timeout() -> void:
	if is_instance_valid(self) and is_dead and not is_queued_for_deletion():
		if ragdoll_system != null and is_instance_valid(ragdoll_system):
			ragdoll_system.cleanup()
		queue_free()


# ==============================================================================
# FORCE GRAB / HOLD / THROW
# ==============================================================================

func enter_force_grab(grabber: Node3D) -> void:
	if is_peaceful_npc or is_dead:
		return
	is_force_held = false
	is_force_grabbed = true
	_enter_force_suspension(grabber)


func exit_force_grab(throw_vel: Vector3 = Vector3.ZERO) -> void:
	if not is_force_grabbed:
		return
	is_force_grabbed = false
	_release_from_force(throw_vel)


func enter_force_hold(holder: Node3D) -> void:
	if is_peaceful_npc or is_dead:
		return
	is_force_grabbed = false
	is_force_held = true
	_enter_force_suspension(holder)


func exit_force_hold(throw_vel: Vector3 = Vector3.ZERO) -> void:
	if not is_force_held:
		return
	is_force_held = false
	_release_from_force(throw_vel)


## Spring-damper goal used while grabbed/held (set every frame by ForceSystem).
func set_force_target_position(pos: Vector3) -> void:
	force_target_position = pos
	_force_has_target = true


## Direct velocity goal used while grabbed/held when no target position is set.
func set_force_target_velocity(vel: Vector3) -> void:
	force_target_velocity = vel
	_force_has_target = false


## Launches the character ballistically (Force Push, big knockback). Impacts above 6.5 m/s deal damage.
func apply_force_impulse(vel: Vector3, source: Node = null) -> void:
	if is_peaceful_npc:
		return
	var was_suspended := is_force_grabbed or is_force_held
	if was_suspended:
		is_force_grabbed = false
		is_force_held = false
		force_holder = null
		_force_has_target = false
		_release_force_aura(vel)
		force_state_changed.emit(false, false)
	velocity = vel
	thrower = source
	_thrown_timer = THROWN_MAX_TIME
	_thrown_elapsed = 0.0
	_impact_cooldown = 0.0
	_thrown_peak_y = maxf(_thrown_peak_y, global_position.y) if was_suspended else global_position.y
	_wall_impact_taken = false
	_fall_impact_taken = false
	_throw_damage_taken = 0.0
	_dead_floor_thud_done = false
	stun_timer = 0.0
	is_sprinting = false
	is_defending = false
	if vel.length() >= RAGDOLL_LAUNCH_SPEED and ragdoll_system != null and is_instance_valid(ragdoll_system):
		var carry_ang := _force_ang_vel
		_reset_visual_root_pose(0.0, true)
		var started := ragdoll_system.start_ragdoll(vel, get_chest_position(), vel * 22.0, is_dead, carry_ang)
		if started:
			collision_layer = 0
			collision_mask = 0
			_ragdoll_prev_vel = vel
			_ragdoll_vel_prev2 = vel
			_ragdoll_settle_time = 0.0
			return
	if not is_dead:
		_play_team_anim(PackedStringArray(["force_thrown", "thrown", "force_grabbed"]), 0.08, true)


## Adds angular spin (and optional linear recoil kick) while suspended in Force Grip.
func add_force_spin_impulse(ang_impulse: Vector3, linear_kick: Vector3 = Vector3.ZERO) -> void:
	_force_ang_vel = (_force_ang_vel + ang_impulse).limit_length(FORCE_SPIN_MAX_RAD_S)
	if linear_kick.length_squared() > 0.0001:
		velocity += linear_kick


func get_force_angular_velocity() -> Vector3:
	return _force_ang_vel


func get_force_spin_angle() -> float:
	return Basis.IDENTITY.get_rotation_quaternion().angle_to(_force_spin_basis.get_rotation_quaternion())


func get_force_grip_aura() -> ForceGripAura:
	return _force_aura


func _attach_force_aura() -> void:
	if _force_aura != null and is_instance_valid(_force_aura):
		_force_aura.scatter_and_free(Vector3.ZERO)
		_force_aura = null
	var aura := VfxManager.create_force_grip_aura()
	if aura == null:
		return
	aura.position = Vector3(0.0, 1.05, 0.0)
	add_child(aura)
	_force_aura = aura


func _release_force_aura(throw_vel: Vector3) -> void:
	if _force_aura != null and is_instance_valid(_force_aura):
		_force_aura.scatter_and_free(throw_vel)
	_force_aura = null


func _reset_visual_root_pose(delta: float, instant: bool = false) -> void:
	if visual_root == null or not is_instance_valid(visual_root):
		return
	var base_basis := Basis(Vector3.UP, PI)
	if instant:
		_force_spin_basis = Basis.IDENTITY
		_force_ang_vel = Vector3.ZERO
		visual_root.basis = base_basis
		visual_root.position = Vector3.ZERO
		return
	if _force_spin_basis.get_rotation_quaternion().angle_to(Quaternion.IDENTITY) < 0.002 and visual_root.position.length_squared() < 0.00001:
		if _force_ang_vel.length_squared() > 0.0001:
			_force_ang_vel = Vector3.ZERO
		return
	var t := 1.0 - exp(-10.0 * maxf(delta, 0.0))
	var q := _force_spin_basis.get_rotation_quaternion().slerp(Quaternion.IDENTITY, t).normalized()
	_force_spin_basis = Basis(q).orthonormalized()
	_force_ang_vel = _force_ang_vel.lerp(Vector3.ZERO, t)
	visual_root.basis = _force_spin_basis * base_basis
	visual_root.position = FORCE_SPIN_PIVOT - (_force_spin_basis * FORCE_SPIN_PIVOT)


func is_thrown() -> bool:
	return _thrown_timer > 0.0


func is_ragdoll_active() -> bool:
	return ragdoll_system != null and is_instance_valid(ragdoll_system) and ragdoll_system.is_active()


## Immediately restores a thrown, ragdolled, or Force-suspended character upright on safe floor (used by Debug Hangar possession swap).
func force_recover_upright() -> void:
	if is_force_grabbed:
		exit_force_grab(Vector3.ZERO)
	if is_force_held:
		exit_force_hold(Vector3.ZERO)
	if is_ragdoll_active():
		var hips_pos := ragdoll_system.get_hips_world_position()
		global_position = _resolve_ragdoll_stand_position(hips_pos)
		ragdoll_system.stop_ragdoll_with_blend(0.08)
	collision_layer = LAYER_CHARACTER
	collision_mask = CHARACTER_COLLISION_MASK
	_reset_visual_root_pose(0.0, true)
	velocity = Vector3.ZERO
	_thrown_timer = 0.0
	_ragdoll_settle_time = 0.0
	thrower = null
	stun_timer = 0.0
	is_sprinting = false
	is_defending = false
	_current_anim = ""


func get_camera_follow_position() -> Vector3:
	if is_ragdoll_active():
		return ragdoll_system.get_hips_world_position()
	return global_position


func _enter_force_suspension(holder: Node3D) -> void:
	if is_ragdoll_active():
		ragdoll_system.stop_ragdoll_with_blend(0.18)
		collision_layer = LAYER_CHARACTER
		collision_mask = CHARACTER_COLLISION_MASK
		_reset_visual_root_pose(0.0, true)
	force_holder = holder
	thrower = holder
	_force_has_target = false
	force_target_velocity = Vector3.ZERO
	_thrown_timer = 0.0
	stun_timer = 0.0
	is_sprinting = false
	is_defending = false
	velocity = velocity * 0.25 + Vector3.UP * 1.6
	_force_spin_basis = Basis.IDENTITY
	_force_ang_vel = Vector3(randf_range(-0.5, 0.5), randf_range(-1.6, 1.6), randf_range(-0.5, 0.5))
	_force_prev_vel = velocity
	_force_float_time = 0.0
	_thrown_peak_y = global_position.y
	_wall_impact_taken = false
	_fall_impact_taken = false
	_throw_damage_taken = 0.0
	_dead_floor_thud_done = false
	_attach_force_aura()
	_on_force_state_changed()
	force_state_changed.emit(is_force_grabbed, is_force_held)


func _release_from_force(throw_vel: Vector3) -> void:
	var holder := force_holder
	force_holder = null
	_force_has_target = false
	velocity = throw_vel
	thrower = holder
	_release_force_aura(throw_vel)
	# Always ballistic after release so drops from height and throws both deal impact damage.
	_thrown_timer = THROWN_MAX_TIME
	_thrown_elapsed = 0.0
	_impact_cooldown = 0.0
	_thrown_peak_y = maxf(_thrown_peak_y, global_position.y)
	_thrown_initial_down_speed = maxf(0.0, -throw_vel.y)
	_wall_impact_taken = false
	_fall_impact_taken = false
	_throw_damage_taken = 0.0
	_dead_floor_thud_done = false
	force_state_changed.emit(false, false)
	_on_force_state_changed()
	if throw_vel.length() >= RAGDOLL_LAUNCH_SPEED and ragdoll_system != null and is_instance_valid(ragdoll_system):
		var carry_ang := _force_ang_vel
		_reset_visual_root_pose(0.0, true)
		if ragdoll_system.start_ragdoll(throw_vel, get_chest_position(), throw_vel * 22.0, false, carry_ang):
			collision_layer = 0
			collision_mask = 0
			_ragdoll_prev_vel = throw_vel
			_ragdoll_vel_prev2 = throw_vel
			_ragdoll_settle_time = 0.0
			return
	if throw_vel.length() > 1.0:
		_play_team_anim(PackedStringArray(["force_thrown", "thrown", "force_grabbed"]), 0.08, true)


func _process_force_suspended(delta: float) -> void:
	if force_holder != null and not is_instance_valid(force_holder):
		if is_force_grabbed:
			exit_force_grab(Vector3.ZERO)
		else:
			exit_force_hold(Vector3.ZERO)
		return
	_force_float_time += delta
	_thrown_peak_y = maxf(_thrown_peak_y, global_position.y)
	var response := 1.0 - exp(-FORCE_VELOCITY_RESPONSE * delta)
	if _force_has_target:
		var desired := ((force_target_position - global_position) * FORCE_SPRING_GAIN).limit_length(FORCE_MAX_SPEED)
		velocity = velocity.lerp(desired, response)
	else:
		velocity = velocity.lerp(force_target_velocity, response)
	var pre_vel := velocity
	move_and_slide()

	# Direct wall slam while still holding the enemy in Force Grip.
	if _impact_cooldown <= 0.0:
		for i in get_slide_collision_count():
			var col := get_slide_collision(i)
			if col == null:
				continue
			var n := col.get_normal()
			var into := pre_vel.dot(-n)
			if into < FORCE_GRAB_SLAM_SPEED:
				continue
			var raw_slam_dmg := max_health if into >= 10.5 else clampf((into - 3.5) * 14.5, 25.0, max_health)
			var slam_dmg := minf(raw_slam_dmg, TROOPER_FORCE_THROW_MAX_DAMAGE) if team == "trooper" else raw_slam_dmg
			var pos := col.get_position()
			_impact_cooldown = 0.25
			var other := col.get_collider() as CharacterBase
			if other != null and other != force_holder and not other.is_dead:
				other.set_pending_damage_kind("force")
				other.apply_damage(slam_dmg * 0.65, force_holder, pos, pre_vel * 0.45)
			VfxManager.spawn_spark_burst(pos, Color(0.85, 0.82, 0.78), 10)
			AudioManager.play_3d("melee_bash", pos, -3.0)
			var holder_char := force_holder as CharacterBase
			if holder_char != null:
				if holder_char.camera_rig != null:
					holder_char.camera_rig.add_shake(0.38)
				var h_rig_v: Variant = holder_char.get("vr_rig")
				if h_rig_v is Node3D and is_instance_valid(h_rig_v) and XRManager.is_vr_active():
					var off_hand := str((h_rig_v as Node3D).call("get_off_hand_name")) if (h_rig_v as Node3D).has_method("get_off_hand_name") else "left"
					XRManager.trigger_haptic(off_hand, 0.85, 0.14, 95.0)
			add_force_spin_impulse(Vector3(n.z * 4.0, randf_range(-3.0, 3.0), -n.x * 4.0))
			thrown_impact.emit(into, slam_dmg)
			set_pending_damage_kind("force")
			apply_damage(slam_dmg, force_holder, pos, n * into * 0.35)
			if is_dead:
				return
			break

	# Dynamic 3D spin driven by sweeping/accelerating the floating target + subtle zero-G drift.
	var safe_dt := maxf(delta, 0.001)
	var accel := ((velocity - _force_prev_vel) / safe_dt).limit_length(35.0)
	var sweep := 0.0
	if force_holder != null and is_instance_valid(force_holder):
		var rel := global_position - force_holder.global_position
		rel.y = 0.0
		var r_len := rel.length()
		if r_len > 0.2:
			var flat_v := Vector3(velocity.x, 0.0, velocity.z)
			sweep = clampf(rel.cross(flat_v).y / r_len, -6.0, 6.0)
	_force_ang_vel.y += sweep * 2.4 * delta
	_force_ang_vel += Vector3.UP.cross(velocity) * 0.65 * delta + Vector3.UP.cross(accel) * 0.14 * delta
	if velocity.length() < 1.2:
		_force_ang_vel += Vector3(
			sin(_force_float_time * 1.9) * 0.45,
			sin(_force_float_time * 1.1) * 0.85,
			cos(_force_float_time * 1.6) * 0.45
		) * delta
	_force_ang_vel *= exp(-1.85 * delta)
	_force_ang_vel = _force_ang_vel.limit_length(FORCE_SPIN_MAX_RAD_S)

	var ang_speed := _force_ang_vel.length()
	if ang_speed > 0.001:
		var axis := _force_ang_vel / ang_speed
		_force_spin_basis = (Basis(axis, ang_speed * delta) * _force_spin_basis).orthonormalized()
	if visual_root != null and is_instance_valid(visual_root):
		var base_basis := Basis(Vector3.UP, PI)
		visual_root.basis = _force_spin_basis * base_basis
		visual_root.position = FORCE_SPIN_PIVOT - (_force_spin_basis * FORCE_SPIN_PIVOT)
	if _force_aura != null and is_instance_valid(_force_aura):
		_force_aura.set_kinetic_intensity(velocity.length(), ang_speed)
	_force_prev_vel = velocity


func _process_thrown(delta: float) -> void:
	_thrown_elapsed += delta
	_thrown_timer -= delta
	if is_ragdoll_active():
		_process_thrown_ragdoll(delta)
		return
	_reset_visual_root_pose(delta)
	_thrown_peak_y = maxf(_thrown_peak_y, global_position.y)
	velocity.y -= _gravity * delta
	if is_on_floor():
		var h := Vector3(velocity.x, 0.0, velocity.z).move_toward(Vector3.ZERO, THROWN_GROUND_FRICTION * delta)
		velocity.x = h.x
		velocity.z = h.z
	if velocity.length() >= RAGDOLL_LAUNCH_SPEED and _thrown_elapsed > 0.15 and ragdoll_system != null and is_instance_valid(ragdoll_system):
		var carry_ang := _force_ang_vel
		_reset_visual_root_pose(0.0, true)
		if ragdoll_system.start_ragdoll(velocity, get_chest_position(), velocity * 14.0, false, carry_ang):
			collision_layer = 0
			collision_mask = 0
			_ragdoll_prev_vel = velocity
			_ragdoll_vel_prev2 = velocity
			_ragdoll_settle_time = 0.0
			return
	var pre_vel := velocity
	move_and_slide()
	_check_thrown_impacts(pre_vel)
	if is_dead:
		return
	var h_speed := Vector2(velocity.x, velocity.z).length()
	if (is_on_floor() and h_speed < THROWN_RECOVER_SPEED and _thrown_elapsed > 0.25) or _thrown_timer <= 0.0:
		_thrown_timer = 0.0
		_current_anim = ""
		thrower = null
		stun_timer = THROWN_RECOVER_STUN
		_play_team_anim(PackedStringArray(["getup", "jump_land", "land"]), 0.12, true)


func _process_thrown_ragdoll(delta: float) -> void:
	var hips_pos := ragdoll_system.get_hips_world_position()
	var cur_vel := ragdoll_system.get_hips_linear_velocity()
	velocity = cur_vel
	global_position = Vector3(hips_pos.x, maxf(hips_pos.y - 0.85, -1.5), hips_pos.z)
	_thrown_peak_y = maxf(_thrown_peak_y, hips_pos.y - 0.85)

	var pre_speed := _ragdoll_prev_vel.length()
	var pre_speed2 := _ragdoll_vel_prev2.length()
	var dv1 := (_ragdoll_prev_vel - cur_vel).length()
	var dv2 := (_ragdoll_vel_prev2 - cur_vel).length()
	var horiz_prev1 := Vector2(_ragdoll_prev_vel.x, _ragdoll_prev_vel.z).length()
	var horiz_prev2 := Vector2(_ragdoll_vel_prev2.x, _ragdoll_vel_prev2.z).length()
	var horiz_dv1 := Vector2(_ragdoll_prev_vel.x - cur_vel.x, _ragdoll_prev_vel.z - cur_vel.z).length()
	var horiz_dv2 := Vector2(_ragdoll_vel_prev2.x - cur_vel.x, _ragdoll_vel_prev2.z - cur_vel.z).length()

	var floor_hit: Dictionary = {}
	var is_pure_floor_hit := false
	if is_inside_tree():
		var world := get_world_3d()
		if world != null and world.direct_space_state != null:
			var space := world.direct_space_state
			var fq := PhysicsRayQueryParameters3D.create(hips_pos, hips_pos + Vector3.DOWN * 0.95, LAYER_WORLD | LAYER_PROP, [get_rid()])
			floor_hit = space.intersect_ray(fq)
			if not floor_hit.is_empty() and horiz_dv1 < 3.0 and absf(_ragdoll_prev_vel.y - cur_vel.y) > 4.0:
				is_pure_floor_hit = true
			if pre_speed >= THROWN_LETHAL_SPEED and dv1 >= 4.0:
				var wq := PhysicsRayQueryParameters3D.create(hips_pos, hips_pos + _ragdoll_prev_vel.normalized() * 0.65, LAYER_WORLD | LAYER_PROP, [get_rid()])
				var whit := space.intersect_ray(wq)
				if not whit.is_empty() and float((whit["normal"] as Vector3).y) <= 0.65:
					is_pure_floor_hit = false

	# Wall / pillar / ceiling slam damage (100% lethal at >= FORCE_THROW_WALL_LETHAL_SPEED).
	var wall_trigger := (horiz_prev1 >= THROWN_LETHAL_SPEED and horiz_dv1 >= 4.2) \
		or (horiz_prev2 >= THROWN_LETHAL_SPEED and horiz_dv2 >= 5.5) \
		or (pre_speed >= THROWN_LETHAL_SPEED and dv1 >= 5.0 and not is_pure_floor_hit)
	if _impact_cooldown <= 0.0 and wall_trigger:
		var impact := maxf(maxf(dv1, dv2 * 0.9), maxf(pre_speed, pre_speed2) * 0.92)
		var raw_dmg := max_health if impact >= FORCE_THROW_WALL_LETHAL_SPEED else clampf((impact - THROWN_DAMAGE_BASE_SPEED) * THROWN_DAMAGE_PER_MPS, 25.0, max_health)
		var dmg := _cap_force_throw_damage(raw_dmg)
		_wall_impact_taken = true
		_impact_cooldown = 0.22
		if dmg > 0.0:
			VfxManager.spawn_spark_burst(hips_pos, Color(0.85, 0.82, 0.78), 12)
			AudioManager.play_3d("melee_bash", hips_pos, -2.5)
			if camera_rig != null:
				camera_rig.add_shake(0.5)
			thrown_impact.emit(impact, dmg)
			set_pending_damage_kind("force")
			apply_damage(dmg, thrower, hips_pos, Vector3.ZERO)
		if is_dead:
			_ragdoll_vel_prev2 = _ragdoll_prev_vel
			_ragdoll_prev_vel = cur_vel
			return

	# Fall / downward Force Slam damage on floor landing (independent of wall slam cooldown).
	# Active downward Force Slams (right-stick DOWN release) trigger immediately on ground impact without waiting 0.10 s!
	var active_down_slam := _thrown_initial_down_speed >= THROWN_LETHAL_SPEED
	var min_fall_t := 0.015 if active_down_slam else 0.10
	if not _fall_impact_taken and _thrown_elapsed > min_fall_t and not floor_hit.is_empty():
		var down_spd := maxf(-_ragdoll_prev_vel.y, -_ragdoll_vel_prev2.y)
		if active_down_slam and _thrown_elapsed < 0.38:
			down_spd = maxf(down_spd, _thrown_initial_down_speed * 0.90)
		var drop_h := maxf(0.0, _thrown_peak_y - float((floor_hit["position"] as Vector3).y))
		var vel_arrested := cur_vel.y > -down_spd + 3.0 or absf(cur_vel.y) < 2.2 or (active_down_slam and (hips_pos.y - float((floor_hit["position"] as Vector3).y)) <= 0.72)
		if vel_arrested and (drop_h >= FALL_DAMAGE_MIN_HEIGHT or down_spd >= THROWN_LETHAL_SPEED):
			var h_dmg := ((drop_h - 1.4) / (FALL_DAMAGE_LETHAL_HEIGHT - 1.4)) * max_health if drop_h >= FALL_DAMAGE_MIN_HEIGHT else 0.0
			var v_dmg := (down_spd - THROWN_DAMAGE_BASE_SPEED) * THROWN_DAMAGE_PER_MPS if down_spd >= THROWN_LETHAL_SPEED else 0.0
			var fall_dmg := _cap_force_throw_damage(clampf(maxf(h_dmg, v_dmg), 20.0, max_health))
			var fpos: Vector3 = floor_hit["position"]
			_fall_impact_taken = true
			if fall_dmg > 0.0:
				VfxManager.spawn_spark_burst(fpos + Vector3.UP * 0.08, Color(0.72, 0.66, 0.58), 14 if active_down_slam else 10)
				if active_down_slam:
					VfxManager.spawn_force_ring(fpos + Vector3.UP * 0.08, Vector3.UP, 2.2)
				AudioManager.play_3d("melee_bash", fpos, -1.5 if active_down_slam else -3.0)
				if camera_rig != null:
					camera_rig.add_shake(0.45 if active_down_slam else 0.38)
				var thrower_char := thrower as CharacterBase
				if active_down_slam and thrower_char != null and is_instance_valid(thrower_char) and thrower_char.camera_rig != null:
					thrower_char.camera_rig.add_shake(0.32)
				thrown_impact.emit(maxf(down_spd, sqrt(2.0 * _gravity * drop_h)), fall_dmg)
				if not is_dead:
					set_pending_damage_kind("force")
					apply_damage(fall_dmg, thrower, hips_pos, Vector3.ZERO)
			if is_dead:
				_ragdoll_vel_prev2 = _ragdoll_prev_vel
				_ragdoll_prev_vel = cur_vel
				return

	# Domino bowling: flying ragdolls knock down and damage other living fighters.
	var cur_speed := cur_vel.length()
	if _impact_cooldown <= 0.0 and cur_speed > THROWN_LETHAL_SPEED and is_inside_tree():
		var impact_dmg := (cur_speed - THROWN_DAMAGE_BASE_SPEED) * THROWN_DAMAGE_PER_MPS * 0.75
		for n in get_tree().get_nodes_in_group("character"):
			var other := n as CharacterBase
			if other == null or other == self or other == thrower or other.is_dead:
				continue
			if other.global_position.distance_squared_to(hips_pos) <= 0.75 * 0.75 + 0.85 * 0.85:
				if Vector2(other.global_position.x - hips_pos.x, other.global_position.z - hips_pos.z).length() <= 0.75 and absf((other.global_position.y + 0.9) - hips_pos.y) <= 1.0:
					_impact_cooldown = 0.22
					other.set_pending_damage_kind("force")
					other.apply_damage(impact_dmg, thrower, hips_pos, cur_vel * 0.55)
					VfxManager.spawn_spark_burst(hips_pos, Color(0.85, 0.82, 0.78), 8)
					AudioManager.play_3d("melee_bash", hips_pos, -4.0)
					break

	_ragdoll_vel_prev2 = _ragdoll_prev_vel
	_ragdoll_prev_vel = cur_vel
	if is_dead:
		return

	if cur_speed < 1.35 and _thrown_elapsed > 0.35:
		_ragdoll_settle_time += delta
	else:
		_ragdoll_settle_time = 0.0

	if _ragdoll_settle_time >= 0.45 or _thrown_timer <= 0.0:
		var stand_pos := _resolve_ragdoll_stand_position(hips_pos)
		var face_down := ragdoll_system.is_face_down() if ragdoll_system.has_method("is_face_down") else false
		global_position = stand_pos
		velocity = Vector3.ZERO
		collision_layer = LAYER_CHARACTER
		collision_mask = CHARACTER_COLLISION_MASK
		ragdoll_system.stop_ragdoll_with_blend(0.35)
		_reset_visual_root_pose(0.0, true)
		_thrown_timer = 0.0
		_current_anim = ""
		_ragdoll_settle_time = 0.0
		thrower = null
		stun_timer = THROWN_RECOVER_STUN
		var getup_primary := "getup_front" if face_down else "getup_back"
		_play_team_anim(PackedStringArray([getup_primary, "getup", "jump_land", "land"]), 0.12, true)


func _resolve_ragdoll_stand_position(hips_pos: Vector3) -> Vector3:
	var fallback := Vector3(hips_pos.x, maxf(hips_pos.y - 0.2, 0.05), hips_pos.z)
	if not is_inside_tree():
		return fallback
	var world := get_world_3d()
	if world == null or world.direct_space_state == null:
		return fallback
	var space := world.direct_space_state
	var q := PhysicsRayQueryParameters3D.create(hips_pos + Vector3.UP * 0.65, hips_pos + Vector3.DOWN * 2.5, LAYER_WORLD)
	var hit := space.intersect_ray(q)
	var stand_pos: Vector3 = hit["position"] if not hit.is_empty() else fallback
	# Push slightly away from tight walls so the restored standing capsule doesn't embed.
	for dir in [Vector3.RIGHT, Vector3.LEFT, Vector3.FORWARD, Vector3.BACK]:
		var wq := PhysicsRayQueryParameters3D.create(stand_pos + Vector3.UP * 0.9, stand_pos + Vector3.UP * 0.9 + dir * (CAPSULE_RADIUS + 0.08), LAYER_WORLD)
		var whit := space.intersect_ray(wq)
		if not whit.is_empty():
			var n: Vector3 = whit["normal"]
			n.y = 0.0
			if n.length_squared() > 0.01:
				var pen := (CAPSULE_RADIUS + 0.08) - stand_pos.distance_to(Vector3(whit["position"].x, stand_pos.y, whit["position"].z))
				if pen > 0.0:
					stand_pos += n.normalized() * pen
	# Full capsule clearance check against world + props with 0.1 m step-out retries.
	var cap := CapsuleShape3D.new()
	cap.radius = CAPSULE_RADIUS
	cap.height = CAPSULE_HEIGHT
	var sq := PhysicsShapeQueryParameters3D.new()
	sq.shape = cap
	sq.collision_mask = LAYER_WORLD | LAYER_PROP
	sq.exclude = [get_rid()]
	var base_pos := stand_pos
	sq.transform = Transform3D(Basis.IDENTITY, stand_pos + Vector3.UP * (CAPSULE_HEIGHT * 0.5 + 0.05))
	if not space.intersect_shape(sq, 1).is_empty():
		var found := false
		for radius_v in [0.2, 0.4, 0.6]:
			var radius: float = float(radius_v)
			for i in 8:
				var ang := TAU * float(i) / 8.0
				var cand: Vector3 = base_pos + Vector3(cos(ang), 0.0, sin(ang)) * (radius + 0.1)
				sq.transform = Transform3D(Basis.IDENTITY, cand + Vector3.UP * (CAPSULE_HEIGHT * 0.5 + 0.05))
				if space.intersect_shape(sq, 1).is_empty():
					stand_pos = cand
					found = true
					break
			if found:
				break
	return stand_pos


## Caps cumulative impact damage from a single Force throw on Clone Troopers so a healthy 100 HP
## Trooper survives 1 full Force throw (~45 HP remaining) and falls cleanly on the 2nd Force throw.
func _cap_force_throw_damage(raw_dmg: float) -> float:
	if team != "trooper":
		return raw_dmg
	var budget := maxf(0.0, TROOPER_FORCE_THROW_MAX_DAMAGE - _throw_damage_taken)
	var applied := minf(raw_dmg, budget)
	_throw_damage_taken += applied
	return applied


func _check_thrown_impacts(pre_vel: Vector3) -> void:
	var speed := pre_vel.length()
	for i in get_slide_collision_count():
		var col := get_slide_collision(i)
		if col == null:
			continue
		var n := col.get_normal()
		var into := pre_vel.dot(-n)
		var pos := col.get_position()
		if n.y > 0.65:
			if _fall_impact_taken:
				continue
			var drop_h := maxf(0.0, _thrown_peak_y - global_position.y)
			if drop_h < FALL_DAMAGE_MIN_HEIGHT and into < FALL_DAMAGE_MIN_SPEED:
				continue
			var h_dmg := ((drop_h - 1.4) / (FALL_DAMAGE_LETHAL_HEIGHT - 1.4)) * max_health if drop_h >= FALL_DAMAGE_MIN_HEIGHT else 0.0
			var v_dmg := (into - THROWN_DAMAGE_BASE_SPEED) * THROWN_DAMAGE_PER_MPS if into >= THROWN_LETHAL_SPEED else 0.0
			var fall_dmg := _cap_force_throw_damage(clampf(maxf(h_dmg, v_dmg), 20.0, max_health))
			_fall_impact_taken = true
			if fall_dmg > 0.0:
				VfxManager.spawn_spark_burst(pos + Vector3.UP * 0.06, Color(0.72, 0.66, 0.58), 10)
				AudioManager.play_3d("melee_bash", pos, -3.0)
				if camera_rig != null:
					camera_rig.add_shake(0.38)
				thrown_impact.emit(maxf(into, sqrt(2.0 * _gravity * drop_h)), fall_dmg)
				set_pending_damage_kind("force")
				apply_damage(fall_dmg, thrower, pos, Vector3.ZERO)
			return
		# Walls, ceilings, props, characters: non-grazing hits count with full speed.
		if _impact_cooldown > 0.0 or speed < THROWN_LETHAL_SPEED:
			continue
		var impact := speed if into > speed * 0.25 else into
		if impact < THROWN_LETHAL_SPEED:
			continue
		var raw_dmg := max_health if impact >= FORCE_THROW_WALL_LETHAL_SPEED else clampf((impact - THROWN_DAMAGE_BASE_SPEED) * THROWN_DAMAGE_PER_MPS, 25.0, max_health)
		var dmg := _cap_force_throw_damage(raw_dmg)
		_wall_impact_taken = true
		_impact_cooldown = 0.2
		var other := col.get_collider() as CharacterBase
		if other != null and other != thrower and not other.is_dead:
			other.set_pending_damage_kind("force")
			var domino_dmg := minf(raw_dmg * 0.55, TROOPER_FORCE_THROW_MAX_DAMAGE) if other.team == "trooper" else raw_dmg * 0.75
			other.apply_damage(domino_dmg, thrower, pos, pre_vel * 0.45)
		if dmg > 0.0:
			VfxManager.spawn_spark_burst(pos, Color(0.85, 0.82, 0.78), 12)
			AudioManager.play_3d("melee_bash", pos, -2.5)
			if camera_rig != null:
				camera_rig.add_shake(0.5)
			thrown_impact.emit(impact, dmg)
			set_pending_damage_kind("force")
			apply_damage(dmg, thrower, pos, Vector3.ZERO)
		return


func _process_dead(delta: float) -> void:
	if is_ragdoll_active():
		var hips_pos := ragdoll_system.get_hips_world_position()
		var cur_vel := ragdoll_system.get_hips_linear_velocity()
		if not _dead_floor_thud_done and _ragdoll_prev_vel.y < -5.5 and absf(cur_vel.y) < 1.5:
			_dead_floor_thud_done = true
			AudioManager.play_3d("melee_bash", hips_pos, -4.0)
			VfxManager.spawn_spark_burst(hips_pos + Vector3.DOWN * 0.25, Color(0.72, 0.66, 0.58), 8)
		_ragdoll_vel_prev2 = _ragdoll_prev_vel
		_ragdoll_prev_vel = cur_vel
		global_position = Vector3(hips_pos.x, maxf(hips_pos.y - 0.85, -1.5), hips_pos.z)
		velocity = cur_vel
		return
	velocity.y -= _gravity * delta
	if is_on_floor():
		var h := Vector3(velocity.x, 0.0, velocity.z).move_toward(Vector3.ZERO, THROWN_GROUND_FRICTION * delta)
		velocity.x = h.x
		velocity.z = h.z
	move_and_slide()


func _process_stunned(delta: float) -> void:
	_stun_elapsed += delta
	apply_gravity(delta)
	# Two-stage stagger friction: boots skid back briskly on impact, then bite into the floor to catch balance.
	var fric := lerpf(8.5, 17.5, clampf(_stun_elapsed / 0.24, 0.0, 1.0))
	var h := Vector3(velocity.x, 0.0, velocity.z).move_toward(Vector3.ZERO, fric * delta)
	velocity.x = h.x
	velocity.z = h.z
	move_and_slide()


func _tick_base_timers(delta: float) -> void:
	if invulnerable_timer > 0.0:
		invulnerable_timer = maxf(0.0, invulnerable_timer - delta)
	if stun_timer > 0.0:
		stun_timer = maxf(0.0, stun_timer - delta)
	if _impact_cooldown > 0.0:
		_impact_cooldown = maxf(0.0, _impact_cooldown - delta)


# ==============================================================================
# MOVEMENT HELPERS
# ==============================================================================

func apply_gravity(delta: float, multiplier: float = 1.0) -> void:
	if not is_on_floor():
		velocity.y -= _gravity * gravity_multiplier * multiplier * delta


func get_gravity_strength() -> float:
	return _gravity * gravity_multiplier


## Flattened forward (-Z) direction of the body.
func get_facing_direction() -> Vector3:
	var f := -global_basis.z
	f.y = 0.0
	return f.normalized() if f.length_squared() > 0.0001 else Vector3.FORWARD


## Smoothly turns the body so its -Z axis faces `dir` (flattened). turn_speed <= 0 snaps instantly.
func face_direction(dir: Vector3, delta: float, turn_speed: float = 12.0) -> void:
	var flat := Vector3(dir.x, 0.0, dir.z)
	if flat.length_squared() < 0.0001:
		return
	flat = flat.normalized()
	var target_yaw := atan2(-flat.x, -flat.z)
	if turn_speed <= 0.0:
		rotation.y = target_yaw
	else:
		rotation.y = lerp_angle(rotation.y, target_yaw, 1.0 - exp(-turn_speed * delta))


func get_aim_origin() -> Vector3:
	return global_position + Vector3(0.0, AIM_ORIGIN_HEIGHT_CROUCH if is_crouching else AIM_ORIGIN_HEIGHT, 0.0)


func get_aim_direction() -> Vector3:
	if is_player_controlled and camera_rig != null and is_locally_simulated():
		return camera_rig.get_aim_ray_direction()
	if aim_direction_override.length_squared() > 0.0001:
		return aim_direction_override.normalized()
	return -global_basis.z.normalized()


func get_chest_position() -> Vector3:
	return global_position + Vector3(0.0, CHEST_HEIGHT * (0.72 if is_crouching else 1.0), 0.0)


func get_eye_height() -> float:
	return EYE_HEIGHT_CROUCH if is_crouching else EYE_HEIGHT


# ==============================================================================
# PLAYER CONTROL & HUD
# ==============================================================================

func set_player_controlled(enabled: bool) -> void:
	is_player_controlled = enabled
	if enabled:
		if camera_rig == null or not is_instance_valid(camera_rig):
			camera_rig = CameraRig.new()
			camera_rig.name = "CameraRig"
			add_child(camera_rig)
		var local := is_locally_simulated()
		camera_rig.set_active(local)
		if local and is_inside_tree() and not is_in_group("local_player"):
			add_to_group("local_player")
	else:
		if camera_rig != null and is_instance_valid(camera_rig):
			camera_rig.set_active(false)
		if is_in_group("local_player"):
			remove_from_group("local_player")


func get_hud_state() -> Dictionary:
	return {
		"team": team,
		"health": health,
		"max_health": max_health,
		"is_dead": is_dead,
		"force_energy": 0.0,
		"max_force_energy": 0.0,
		"push_charge": 0.0,
		"defending": is_defending,
		"crouching": is_crouching,
		"sprinting": is_sprinting,
		"flashlight_on": false,
		"in_cover": false,
		"aiming": camera_rig != null and camera_rig.is_aiming,
		"first_person": camera_rig != null and camera_rig.is_first_person,
		"force_grabbed": is_force_grabbed,
		"force_held": is_force_held,
	}


## Overridden by JediController. Returns "none", "block", or "perfect".
func try_deflect_bolt(_bolt: Node3D) -> String:
	return "none"


# ==============================================================================
# NETWORK SYNC
# ==============================================================================

func _net_online() -> bool:
	return NetworkManager.is_online and multiplayer.multiplayer_peer != null and not (multiplayer.multiplayer_peer is OfflineMultiplayerPeer)


## Peer that simulates this character: the owning player, or the server for bots.
func get_simulation_peer_id() -> int:
	return peer_id if is_player_controlled else 1


func is_locally_simulated() -> bool:
	if not _net_online():
		return true
	return multiplayer.get_unique_id() == get_simulation_peer_id()


func _get_net_flags() -> int:
	var flags := 0
	if is_crouching:
		flags |= NET_FLAG_CROUCH
	if is_sprinting:
		flags |= NET_FLAG_SPRINT
	if is_defending:
		flags |= NET_FLAG_DEFEND
	if is_force_grabbed:
		flags |= NET_FLAG_GRABBED
	if is_force_held:
		flags |= NET_FLAG_HELD
	if is_dead:
		flags |= NET_FLAG_DEAD
	var rig_v: Variant = get("vr_rig") if "vr_rig" in self else null
	if rig_v != null and is_instance_valid(rig_v):
		flags |= NET_FLAG_VR_PLAYER
	return flags


func _get_extra_net_flags() -> int:
	return 0


func _apply_remote_net_state(_flags: int, aim_dir: Vector3) -> void:
	if aim_dir.length_squared() > 0.0001:
		aim_direction_override = aim_dir.normalized()


func _net_broadcast(delta: float) -> void:
	if not _net_online() or not is_inside_tree():
		return
	_net_send_timer -= delta
	if _net_send_timer > 0.0:
		return
	_net_send_timer = NET_SEND_INTERVAL
	var flags := _get_net_flags() | _get_extra_net_flags()
	var aim_dir := get_aim_direction()
	rpc("_sync_remote_state", global_position, rotation.y, velocity, _net_anim, _net_anim_seq, flags, aim_dir)
	var rig_v: Variant = get("vr_rig") if "vr_rig" in self else null
	if rig_v != null and is_instance_valid(rig_v) and rig_v.has_method("get_vr_pose_packet"):
		var pkt: Dictionary = rig_v.call("get_vr_pose_packet", self)
		if not pkt.is_empty():
			rpc(
				"_sync_remote_vr_pose",
				pkt["head_rot"],
				pkt["dom_pos"],
				pkt["dom_rot"],
				pkt["off_pos"],
				pkt["off_rot"],
				int(pkt["vr_flags"])
			)


## Unreliable transform/animation/aim sync from the simulating peer to everyone else.
@rpc("any_peer", "call_remote", "unreliable_ordered")
func _sync_remote_state(pos: Vector3, yaw: float, vel: Vector3, anim_name: String, anim_seq: int, flags: int, aim_dir: Vector3) -> void:
	if multiplayer.get_remote_sender_id() != get_simulation_peer_id():
		return
	_net_has_state = true
	_net_pos = pos
	_net_yaw = yaw
	_net_vel = vel
	is_crouching = (flags & NET_FLAG_CROUCH) != 0
	is_sprinting = (flags & NET_FLAG_SPRINT) != 0
	is_defending = (flags & NET_FLAG_DEFEND) != 0
	is_force_grabbed = (flags & NET_FLAG_GRABBED) != 0
	is_force_held = (flags & NET_FLAG_HELD) != 0
	if (flags & NET_FLAG_VR_PLAYER) != 0:
		is_remote_vr_player = true
	_apply_remote_net_state(flags, aim_dir)
	if anim_name != "" and (anim_name != _current_anim or anim_seq != _net_last_anim_seq):
		var restarted := (anim_seq != _net_last_anim_seq and anim_name == _current_anim)
		_net_last_anim_seq = anim_seq
		play_anim(anim_name, 0.12, restarted)


## 20 Hz VR upper-body pose packet from VR owner peer -> Desktop & other VR peers.
@rpc("any_peer", "call_remote", "unreliable_ordered")
func _sync_remote_vr_pose(
	head_rot: Quaternion,
	dom_pos: Vector3,
	dom_rot: Quaternion,
	off_pos: Vector3,
	off_rot: Quaternion,
	vr_flags: int
) -> void:
	if multiplayer.get_remote_sender_id() != get_simulation_peer_id():
		return
	apply_remote_vr_pose(head_rot, dom_pos, dom_rot, off_pos, off_rot, vr_flags, false)


## Applies replicated character-local VR head & hand transforms onto this remote avatar's Skeleton3D IK.
func apply_remote_vr_pose(
	head_rot: Quaternion,
	dom_pos: Vector3,
	dom_rot: Quaternion,
	off_pos: Vector3,
	off_rot: Quaternion,
	vr_flags: int,
	snap: bool = false
) -> void:
	is_remote_vr_player = true
	_vr_remote_flags = vr_flags
	_vr_remote_pose_age = 0.0
	_ensure_vr_avatar_ik()
	if _vr_avatar_ik != null and is_instance_valid(_vr_avatar_ik):
		_vr_avatar_ik.call("set_vr_targets", head_rot, dom_pos, dom_rot, off_pos, off_rot, (vr_flags & 1) != 0, snap)


func _ensure_vr_avatar_ik() -> void:
	if skeleton == null or not is_instance_valid(skeleton):
		refresh_visual_nodes()
	if skeleton == null or not is_instance_valid(skeleton):
		return
	if _vr_avatar_ik != null and is_instance_valid(_vr_avatar_ik) and _vr_avatar_ik.get_parent() == skeleton:
		return
	_vr_avatar_ik = VR_AVATAR_IK_SCRIPT.new() as SkeletonModifier3D
	_vr_avatar_ik.name = "VRAvatarIKModifier"
	_vr_avatar_ik.set("owner_char", self)
	skeleton.add_child(_vr_avatar_ik)


func has_active_remote_vr_pose() -> bool:
	return is_remote_vr_player and _vr_remote_pose_age < 1.5 and _vr_avatar_ik != null and is_instance_valid(_vr_avatar_ik)


func is_remote_vr_two_handed() -> bool:
	return has_active_remote_vr_pose() and (_vr_remote_flags & 2) != 0


func is_remote_vr_saber_holstered() -> bool:
	return has_active_remote_vr_pose() and (_vr_remote_flags & 16) != 0


func get_remote_vr_dom_world_transform() -> Transform3D:
	if _vr_avatar_ik != null and is_instance_valid(_vr_avatar_ik):
		return _vr_avatar_ik.call("get_smoothed_dom_world_transform") as Transform3D
	return global_transform


func get_remote_vr_off_world_transform() -> Transform3D:
	if _vr_avatar_ik != null and is_instance_valid(_vr_avatar_ik):
		return _vr_avatar_ik.call("get_smoothed_off_world_transform") as Transform3D
	return global_transform


## Reliable authoritative health sync (server -> clients).
@rpc("any_peer", "call_remote", "reliable")
func _sync_health(hp: float, dead: bool, hit_pos: Vector3 = Vector3.ZERO, knockback: Vector3 = Vector3.ZERO) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	var prev_hp := health
	health = hp
	_last_hit_pos = hit_pos
	_last_knockback = knockback
	health_changed.emit(health, max_health)
	if dead and not is_dead:
		if knockback.length_squared() > 0.01:
			velocity += knockback
		_die(null)
	elif hp < prev_hp and not is_dead and knockback.length_squared() > 0.04:
		_on_damaged(prev_hp - hp, null, hit_pos, knockback)


## Client -> server Force power RPC helpers.
func request_network_force_impulse(vel: Vector3, source: Node) -> void:
	if not _net_online() or multiplayer.is_server() or not is_inside_tree() or source == null or not source.is_inside_tree():
		return
	rpc_id(1, "_rpc_request_force_impulse", vel, get_path_to(source))


@rpc("any_peer", "call_remote", "reliable")
func _rpc_request_force_impulse(vel: Vector3, source_path: NodePath) -> void:
	if not multiplayer.is_server() or source_path.is_empty():
		return
	var src := get_node_or_null(source_path) as CharacterBase
	if src == null or src.get_simulation_peer_id() != multiplayer.get_remote_sender_id():
		return
	apply_force_impulse(vel.limit_length(38.0), src)


func request_network_force_grab(holder: Node3D, is_hold: bool) -> void:
	if not _net_online() or multiplayer.is_server() or not is_inside_tree() or holder == null or not holder.is_inside_tree():
		return
	rpc_id(1, "_rpc_request_force_grab", get_path_to(holder), is_hold)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_request_force_grab(holder_path: NodePath, is_hold: bool) -> void:
	if not multiplayer.is_server() or holder_path.is_empty():
		return
	var holder := get_node_or_null(holder_path) as CharacterBase
	if holder == null or holder.get_simulation_peer_id() != multiplayer.get_remote_sender_id():
		return
	if is_hold:
		enter_force_hold(holder)
	else:
		enter_force_grab(holder)


func request_network_force_target(target_pos: Vector3, delta: float) -> void:
	if not _net_online() or multiplayer.is_server() or not is_inside_tree():
		return
	_net_force_target_timer -= delta
	if _net_force_target_timer > 0.0:
		return
	_net_force_target_timer = NET_SEND_INTERVAL
	rpc_id(1, "_rpc_request_force_target", target_pos)


@rpc("any_peer", "call_remote", "unreliable_ordered")
func _rpc_request_force_target(target_pos: Vector3) -> void:
	if not multiplayer.is_server():
		return
	var holder := force_holder as CharacterBase
	if holder == null or holder.get_simulation_peer_id() != multiplayer.get_remote_sender_id():
		return
	set_force_target_position(target_pos)


func request_network_force_release(throw_vel: Vector3, is_hold: bool) -> void:
	if not _net_online() or multiplayer.is_server() or not is_inside_tree():
		return
	rpc_id(1, "_rpc_request_force_release", throw_vel.limit_length(38.0), is_hold)


func request_network_force_spin(ang_impulse: Vector3) -> void:
	if not _net_online() or multiplayer.is_server() or not is_inside_tree():
		return
	rpc_id(1, "_rpc_request_force_spin", ang_impulse.limit_length(8.0))


@rpc("any_peer", "call_remote", "unreliable")
func _rpc_request_force_spin(ang_impulse: Vector3) -> void:
	if not multiplayer.is_server():
		return
	var holder := force_holder as CharacterBase
	if holder == null or holder.get_simulation_peer_id() != multiplayer.get_remote_sender_id():
		return
	add_force_spin_impulse(ang_impulse.limit_length(8.0))


@rpc("any_peer", "call_remote", "reliable")
func _rpc_request_force_release(throw_vel: Vector3, is_hold: bool) -> void:
	if not multiplayer.is_server():
		return
	var holder := force_holder as CharacterBase
	if holder == null or holder.get_simulation_peer_id() != multiplayer.get_remote_sender_id():
		return
	if is_hold:
		exit_force_hold(throw_vel)
	else:
		exit_force_grab(throw_vel)


func broadcast_dismemberment(
	bone_name: String,
	local_origin: Vector3,
	local_normal: Vector3,
	slash_vel: Vector3,
	blade_color: Color,
	zone_radius: float,
	cap_radius: float,
	zone_name: String
) -> void:
	if not _net_online() or not is_inside_tree():
		return
	rpc("_rpc_apply_dismemberment", bone_name, local_origin, local_normal, slash_vel.limit_length(24.0), blade_color, zone_radius, cap_radius, zone_name)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_apply_dismemberment(
	bone_name: String,
	local_origin: Vector3,
	local_normal: Vector3,
	slash_vel: Vector3,
	blade_color: Color,
	zone_radius: float,
	cap_radius: float,
	zone_name: String
) -> void:
	if not GameConfig.dismemberment_enabled:
		return
	var safe_norm := local_normal.normalized() if local_normal.length_squared() > 0.0001 else Vector3.UP
	var safe_rad := clampf(zone_radius, 0.14, 3.0)
	var safe_cap := clampf(cap_radius, 0.035, 0.22)
	var d_scr := load("res://scripts/combat/dismemberment_system.gd") as Script
	if d_scr != null:
		d_scr.call("apply_dismemberment_local", self, bone_name, local_origin, safe_norm, slash_vel.limit_length(24.0), blade_color, safe_rad, safe_cap, zone_name)


## Fallback receiver if notify RPC lands on a non-Jedi subclass.
@rpc("any_peer", "call_remote", "reliable")
func _rpc_notify_enemy_killed(_kill_kind: String) -> void:
	pass


## Client -> server damage request for hits caused by the client's own player character.
@rpc("any_peer", "call_remote", "reliable")
func _rpc_request_damage(amount: float, hit_pos: Vector3, knockback: Vector3, attacker_path: NodePath, damage_kind: String = "") -> void:
	if not multiplayer.is_server():
		return
	if attacker_path.is_empty():
		return
	var attacker: Node = get_node_or_null(attacker_path)
	var attacker_char := attacker as CharacterBase
	if attacker_char == null or attacker_char.get_simulation_peer_id() != multiplayer.get_remote_sender_id():
		return
	_pending_damage_kind = damage_kind
	_apply_damage_local(clampf(amount, 0.0, 200.0), attacker_char, hit_pos, knockback)


func _forward_damage_to_server(amount: float, attacker: Node, hit_pos: Vector3, knockback: Vector3, damage_kind: String = "") -> void:
	if not is_inside_tree():
		return
	if attacker == null or not attacker.is_inside_tree():
		return
	var path := get_path_to(attacker)
	rpc_id(1, "_rpc_request_damage", amount, hit_pos, knockback, path, damage_kind)


func _net_push_health(hit_pos: Vector3 = Vector3.ZERO, knockback: Vector3 = Vector3.ZERO) -> void:
	if _net_online() and multiplayer.is_server() and is_inside_tree():
		rpc("_sync_health", health, is_dead, hit_pos, knockback)


func _process_remote_interpolation(delta: float) -> void:
	if is_remote_vr_player:
		_vr_remote_pose_age += delta
		if _vr_remote_pose_age > 1.5 and _vr_avatar_ik != null and is_instance_valid(_vr_avatar_ik):
			_vr_avatar_ik.call("clear_vr_active")
	if not _net_has_state:
		return
	var predicted := _net_pos + _net_vel * 0.05
	if global_position.distance_to(predicted) > 4.0:
		global_position = predicted
	else:
		global_position = global_position.lerp(predicted, 1.0 - exp(-15.0 * delta))
	rotation.y = lerp_angle(rotation.y, _net_yaw, 1.0 - exp(-15.0 * delta))
	velocity = _net_vel


## Interacts with the closest Temple Security Blast Door or Episode III Recall Beacon within 3.6 m.
func try_interact_nearest_blast_door(max_range: float = 3.6) -> bool:
	if is_dead or not is_inside_tree():
		return false
	var best: Node3D = null
	var best_d2 := max_range * max_range
	for n in get_tree().get_nodes_in_group("temple_blast_door"):
		var d := n as Node3D
		if d == null or not is_instance_valid(d) or not d.has_method("interact_toggle"):
			continue
		var d2 := d.global_position.distance_squared_to(global_position)
		if d2 <= best_d2:
			best_d2 = d2
			best = d
	if best != null:
		return bool(best.call("interact_toggle", self))
	# v1.30.0 W2: Interactive Episode III High Council Recall Beacon recalibration (Red Trap <-> Blue Warning)
	var best_beacon: Node3D = null
	var best_b2 := (max_range + 0.8) * (max_range + 0.8)
	for bn in get_tree().get_nodes_in_group("temple_recall_beacon"):
		var b := bn as Node3D
		if b == null or not is_instance_valid(b) or not b.has_method("toggle_beacon_signal"):
			continue
		var d2 := b.global_position.distance_squared_to(global_position)
		if d2 <= best_b2:
			best_b2 = d2
			best_beacon = b
	if best_beacon != null:
		return bool(best_beacon.call("toggle_beacon_signal", self))
	# v1.31.0 I2: Interactive Temple Wing Blackout & Hangar Control Security Consoles
	var best_console: Node3D = null
	var best_c2 := (max_range + 0.6) * (max_range + 0.6)
	for cn in get_tree().get_nodes_in_group("temple_security_console"):
		var cnode := cn as Node3D
		if cnode == null or not is_instance_valid(cnode) or not cnode.has_meta("tactical_system"):
			continue
		var d2 := cnode.global_position.distance_squared_to(global_position)
		if d2 <= best_c2:
			best_c2 = d2
			best_console = cnode
	if best_console != null:
		var tsys := best_console.get_meta("tactical_system") as Node
		var cid := str(best_console.get_meta("console_id", ""))
		if tsys != null and is_instance_valid(tsys) and tsys.has_method("interact_console_by_id"):
			return bool(tsys.call("interact_console_by_id", cid, self))
	# v1.31.0 I2: Interactive Holocron Shrines (Jedi Force surge / Clone sabotage)
	var best_shrine: Node3D = null
	var best_s2 := (max_range + 0.5) * (max_range + 0.5)
	for sn in get_tree().get_nodes_in_group("temple_holocron_shrine"):
		var snode := sn as Node3D
		if snode == null or not is_instance_valid(snode) or not snode.has_meta("temple_holocron_shrine"):
			continue
		var d2 := snode.global_position.distance_squared_to(global_position)
		if d2 <= best_s2:
			best_s2 = d2
			best_shrine = snode
	if best_shrine != null:
		var ssys := best_shrine.get_meta("temple_holocron_shrine") as Node
		var sid := str(best_shrine.get_meta("shrine_id", ""))
		if ssys != null and is_instance_valid(ssys) and ssys.has_method("interact_shrine_by_id"):
			return bool(ssys.call("interact_shrine_by_id", sid, self))
	# v1.31.0 I4: Interactive Living Temple R2 Astromechs (Clone radar hack / Jedi calm-roll)
	var best_r2: Node3D = null
	var best_r2_d2 := (max_range + 0.4) * (max_range + 0.4)
	for rn in get_tree().get_nodes_in_group("temple_astromech"):
		var rnode := rn as Node3D
		if rnode == null or not is_instance_valid(rnode) or not rnode.has_meta("temple_astromech"):
			continue
		var d2 := rnode.global_position.distance_squared_to(global_position)
		if d2 <= best_r2_d2:
			best_r2_d2 = d2
			best_r2 = rnode
	if best_r2 != null:
		var rcomp := best_r2.get_meta("temple_astromech") as Node
		if rcomp != null and is_instance_valid(rcomp) and rcomp.has_method("interact_droid"):
			return bool(rcomp.call("interact_droid", self))
	# v1.38.0: Interactive Living Star Wars Droids (Gonk Power Recharge, MSE-6 Mouse, JN-66 Archives)
	var best_swd: Node3D = null
	var best_swd_d2 := (max_range + 0.5) * (max_range + 0.5)
	for dn in get_tree().get_nodes_in_group("ambient_star_wars_droid"):
		var dnode := dn as Node3D
		if dnode == null or not is_instance_valid(dnode) or not dnode.has_meta("ambient_star_wars_droid"):
			continue
		var d2 := dnode.global_position.distance_squared_to(global_position)
		if d2 <= best_swd_d2:
			best_swd_d2 = d2
			best_swd = dnode
	if best_swd != null:
		var dcomp := best_swd.get_meta("ambient_star_wars_droid") as Node
		if dcomp != null and is_instance_valid(dcomp) and dcomp.has_method("interact_droid"):
			return bool(dcomp.call("interact_droid", self))
	return false
