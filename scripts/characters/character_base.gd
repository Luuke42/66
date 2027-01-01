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
signal posture_changed(current: float, maximum: float)
signal guard_broken_changed(broken: bool)
signal armor_changed(current: float, maximum: float)
signal suppression_changed(value: float)

enum StaggerTier { NONE, LIGHT, HEAVY, GUARD_BREAK }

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
const TROOPER_FORCE_THROW_CRACKED_MAX_DAMAGE := 120.0
const BASE_POSTURE_REGEN_RATE := 28.0
const BASE_POSTURE_REGEN_DELAY_SEC := 0.85
const BASE_GUARD_BROKEN_DURATION := 1.25
const BASE_SUPPRESSION_DECAY_RATE := 35.0
const BASE_SUPPRESSION_DECAY_DELAY_SEC := 1.6
const BASE_ARMOR_PLATES := 3
const BASE_ARMOR_DAMAGE_ABSORB_MULT := 0.85
const BASE_ARMOR_REGEN_RATE := 8.0
const BASE_ARMOR_REGEN_DELAY_SEC := 6.5
const BASE_RAGDOLL_BOWLING_RADIUS := 1.15
const RAGDOLL_BOWLING_MIN_SPEED := 3.6
const RAGDOLL_PROP_KNOCK_RADIUS := 1.25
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
const NET_FLAG_GUARD_BROKEN := 2048
const NET_FLAG_SUPPRESSED := 4096
const NET_FLAG_UNBLOCKABLE := 8192
const NET_FLAG_IN_COVER := 16384
const NET_FLAG_COVER_HIGH := 32768
const NET_FLAG_COVER_PEEK_L := 65536
const NET_FLAG_COVER_PEEK_R := 131072
const NET_FLAG_COVER_PEEK_TOP := 262144
const NET_FLAG_COVER_DASH := 524288

const LOOPING_ANIM_KEYWORDS := [
	"idle", "walk", "run", "sprint", "loop", "guard", "hold", "fall", "crouch",
	"strafe", "grabbed", "aim", "cover", "shimmy", "suspended",
]
const NON_LOOPING_ANIM_KEYWORDS := [
	"enter", "exit", "start", "end", "_to_", "land", "attack", "hit", "death",
	"throw", "stab", "deflect", "dodge", "roll", "vault", "climb", "launch", "getup", "react",
	"recoil", "bash", "release", "stagger", "guard_break", "turn_90", "riposte", "pull_slash",
	"air_slash", "clash_break",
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
@export var max_posture: float = 100.0
@export var max_armor: float = 0.0
## Multiplier on project gravity for free movement.
@export var gravity_multiplier: float = 1.0
## Seconds before a corpse is freed (<= 0 keeps corpses forever).
@export var corpse_cleanup_delay: float = 10.0
## Removes horizontal (X/Z) Hips translation from merged clips so the capsule drives locomotion.
@export var strip_root_motion: bool = true
## Extra animation GLBs merged at _ready (missing files are skipped safely).
@export var animation_library_paths: PackedStringArray = PackedStringArray()

var health: float = 100.0
var posture: float = 100.0
var is_guard_broken: bool = false
var guard_broken_timer: float = 0.0
var posture_regen_delay: float = 0.0
var stagger_tier: int = StaggerTier.NONE
var armor: float = 0.0
var armor_cracked: bool = false
var armor_regen_delay: float = 0.0
var suppression: float = 0.0
var suppression_decay_delay: float = 0.0
var is_unblockable_attacking: bool = false
var last_hit_kind: String = "flesh"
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
var _ragdoll_prev_hips_pos: Vector3 = Vector3.ZERO
var _ragdoll_has_prev_hips: bool = false
var _ragdoll_settle_time: float = 0.0
var _domino_hit_ids: Dictionary = {}
var _dead_wall_splat_done: bool = false
var _force_crush_progress: float = 0.0
var _force_crush_active: bool = false
var _force_crush_stale_timer: float = 0.0
var _force_crush_spasm_cd: float = 0.0
var _force_crush_rpc_cd: float = 0.0
var _force_crush_damage_accum: float = 0.0
var _last_suppression_source_pos: Vector3 = Vector3.ZERO
var _hit_reaction_cached: HitReactionModifier = null
var _server_force_authority_lock: bool = false
var _authoritative_force_remote_lock: bool = false
var _is_physical_grapple: bool = false
var _net_force_auth_pose_cd: float = 0.0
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
var _pre_hitstop_loco_scale: float = 1.0
var _pre_hitstop_upper_os_scale: float = 1.0
var _pre_hitstop_additive_scale: float = 1.0
var _current_loco_scale: float = 1.0
var _current_anim: String = ""
var _skeleton_track_prefix: String = ""
var _anim_tree_ready: bool = false
var _anim_tree_bs2d: AnimationNodeBlendSpace2D = null
var _anim_tree_upper_node: AnimationNodeAnimation = null
var _anim_tree_action_blend: AnimationNodeBlend2 = null
var _anim_tree_action_a: AnimationNodeAnimation = null
var _anim_tree_action_b: AnimationNodeAnimation = null
var _anim_tree_upper_os: AnimationNodeOneShot = null
var _anim_tree_upper_os_node: AnimationNodeAnimation = null
var _anim_tree_additive_node: AnimationNodeAnimation = null
var _anim_tree_upper_filter_count: int = 0
var _anim_tree_loco_pos: Vector2 = Vector2.ZERO
var _anim_tree_loco_target: Vector2 = Vector2.ZERO
var _anim_tree_loco_min_space: Vector2 = Vector2(-2.5, -2.5)
var _anim_tree_loco_max_space: Vector2 = Vector2(2.5, 7.0)
var _anim_tree_loco_speeds: Dictionary = {}
var _anim_tree_has_real_walk_back: bool = false
var _anim_tree_upper_weight: float = 0.0
var _anim_tree_upper_target: float = 0.0
var _anim_tree_action_weight: float = 0.0
var _anim_tree_action_target: float = 0.0
var _anim_tree_action_elapsed: float = 0.0
var _anim_tree_action_duration: float = 0.0
var _anim_tree_action_looping: bool = false
var _anim_tree_speed_scale: float = 1.0
var _anim_tree_blend_rate: float = 12.0
var _anim_tree_action_slot: int = 0
var _anim_tree_action_xfade: float = 0.0
var _anim_tree_action_xfade_target: float = 0.0
var _anim_tree_action_xfade_rate: float = 12.0
var _anim_tree_action_upper_only: bool = false
var _anim_tree_action_allows_moving_legs: bool = false
var _anim_tree_upper_os_scale: float = 1.0
var _anim_tree_upper_os_anim: String = ""
var _anim_tree_upper_os_timer: float = 0.0
var _anim_tree_upper_os_count: int = 0
var _anim_tree_additive_active: bool = false
var _anim_tree_additive_anim: String = ""
var _anim_tree_additive_weight: float = 0.0
var _anim_tree_additive_peak_weight: float = 1.0
var _anim_tree_additive_elapsed: float = 0.0
var _anim_tree_additive_duration: float = 0.25
var _anim_tree_additive_fade_out: float = 0.14
var _anim_tree_additive_scale: float = 1.0
var _anim_tree_additive_count: int = 0
var _turn_in_place_timer: float = 0.0
var _turn_in_place_clip: String = ""
var _grab_enter_timer: float = 0.0
var _loco_phase_clip: String = ""
var _loco_phase_sec: float = 0.0
var _loco_phase_dur: float = 0.8
var _loco_step_events_count: int = 0
var _loco_last_step_side: String = ""
var _net_send_timer: float = 0.0
var _net_has_state: bool = false
var _net_pos: Vector3 = Vector3.ZERO
var _net_vel: Vector3 = Vector3.ZERO
var _net_vel_smooth: Vector3 = Vector3.ZERO
var _net_yaw: float = 0.0
var _net_anim: String = ""
var _net_anim_seq: int = 0
var _net_remote_loco_mps: Vector2 = Vector2.ZERO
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
	posture = max_posture
	armor = max_armor
	is_guard_broken = false
	guard_broken_timer = 0.0
	posture_regen_delay = 0.0
	stagger_tier = StaggerTier.NONE
	armor_cracked = false
	armor_regen_delay = 0.0
	suppression = 0.0
	suppression_decay_delay = 0.0
	is_unblockable_attacking = false
	last_hit_kind = "flesh"
	_gravity = float(ProjectSettings.get_setting("physics/3d/default_gravity", 9.81))
	collision_layer = LAYER_CHARACTER
	collision_mask = CHARACTER_COLLISION_MASK
	floor_snap_length = 0.32
	floor_max_angle = deg_to_rad(50.0)
	wall_min_slide_angle = deg_to_rad(5.0)
	safe_margin = 0.004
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
		var dir_name := _hit_react_direction_name(attacker, hit_pos, knockback)
		var dir_clip := _team_anim("hit_react_" + dir_name)
		if has_anim(dir_clip) and bool(get_clip_metadata(dir_clip).get("is_additive", false)):
			play_additive_anim(dir_clip, 0.92, 0.14)
		else:
			var dir_suffix := _hit_react_direction_suffix(attacker, hit_pos, knockback)
			_play_team_anim(PackedStringArray(["hit_react_" + dir_name, "hit_react_" + dir_suffix, "hit_react", "hit"]), 0.06, true)


func _hit_react_direction_suffix(attacker: Node, hit_pos: Vector3, knockback: Vector3) -> String:
	var incoming := Vector3.ZERO
	if knockback.length_squared() > 0.04:
		incoming = -knockback
	elif is_instance_valid(attacker) and attacker is Node3D:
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


func _hit_react_direction_name(attacker: Node, hit_pos: Vector3, knockback: Vector3) -> String:
	match _hit_react_direction_suffix(attacker, hit_pos, knockback):
		"b":
			return "back"
		"l":
			return "left"
		"r":
			return "right"
		_:
			return "front"


func _on_death(_killer: Node) -> void:
	_grab_enter_timer = 0.0
	_turn_in_place_timer = 0.0
	_play_team_anim(PackedStringArray(["death"]), 0.08, true)


func _on_force_state_changed() -> void:
	if is_force_grabbed or is_force_held:
		var enter_clip := _team_anim("grab_enter")
		if has_anim(enter_clip):
			var enter_dur := float(get_clip_metadata(enter_clip).get("duration_sec", 0.30))
			_grab_enter_timer = maxf(enter_dur, 0.20)
			play_anim(enter_clip, 0.06, true)
		else:
			_grab_enter_timer = 0.0
			_play_team_anim(PackedStringArray(["force_grabbed", "grabbed"]), 0.12)
	else:
		_grab_enter_timer = 0.0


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


## Plays `anim_name` with smooth A/B slot crossfading (v2.2.0 A1: zero hard-snap restarts).
## Missing clips are ignored silently.
func play_anim(anim_name: String, blend: float = 0.12, force_restart: bool = false) -> void:
	_net_anim = anim_name
	if not has_anim(anim_name):
		return
	if _anim_tree_ready and anim_tree != null and is_instance_valid(anim_tree) and anim_tree.active:
		if not force_restart and _current_anim == anim_name and _anim_tree_action_target > 0.5 and is_anim_playing():
			return
		var anim_res := anim_player.get_animation(anim_name)
		var meta := get_clip_metadata(anim_name)
		_anim_tree_action_duration = float(meta.get("duration_sec", anim_res.length if anim_res != null else 0.5))
		_anim_tree_action_looping = anim_res != null and anim_res.loop_mode != Animation.LOOP_NONE
		_anim_tree_action_elapsed = 0.0
		_anim_tree_action_target = 1.0
		_anim_tree_action_allows_moving_legs = _clip_supports_moving_lower_body(anim_name)
		var safe_blend := maxf(blend, 0.0)
		_anim_tree_blend_rate = 1.0 / maxf(safe_blend, 0.025)
		var was_in_action := _anim_tree_action_weight > 0.05
		# Alternate A/B action slots so consecutive clips (including same-clip re-triggers) crossfade smoothly!
		var next_slot := 1 - _anim_tree_action_slot if was_in_action else _anim_tree_action_slot
		_anim_tree_action_slot = next_slot
		if next_slot == 0:
			if _anim_tree_action_a != null:
				_anim_tree_action_a.animation = anim_name
			anim_tree.set("parameters/ActionSeekA/seek_request", 0.0)
			_anim_tree_action_xfade_target = 0.0
		else:
			if _anim_tree_action_b != null:
				_anim_tree_action_b.animation = anim_name
			anim_tree.set("parameters/ActionSeekB/seek_request", 0.0)
			_anim_tree_action_xfade_target = 1.0
		_anim_tree_action_xfade_rate = 1.0 / maxf(safe_blend, 0.025)
		if not was_in_action or safe_blend <= 0.01:
			_anim_tree_action_xfade = _anim_tree_action_xfade_target
			anim_tree.set("parameters/ActionCrossfade/blend_amount", _anim_tree_action_xfade)
		if safe_blend <= 0.01:
			_anim_tree_action_weight = 1.0
			anim_tree.set("parameters/ActionBlend/blend_amount", 1.0)
		# Immediately update lower-body filter state for this action clip
		_update_action_lower_body_filter()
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


## Layer 2 (v2.2.0 A1): Plays an upper-body filtered one-shot (Spine..Head + Arms/Hands/Fingers)
## cleanly over live locomotion without freezing legs! Used for deflects, moving Force gestures, etc.
func play_upper_oneshot(anim_name: String, fade_in: float = 0.06, fade_out: float = 0.12, time_scale: float = 1.0) -> bool:
	if not has_anim(anim_name):
		return false
	if _anim_tree_ready and anim_tree != null and is_instance_valid(anim_tree) and _anim_tree_upper_os != null and _anim_tree_upper_os_node != null:
		_anim_tree_upper_os_node.animation = anim_name
		_anim_tree_upper_os.fadein_time = clampf(fade_in, 0.01, 0.35)
		_anim_tree_upper_os.fadeout_time = clampf(fade_out, 0.02, 0.45)
		var eff_scale := clampf(time_scale, 0.05, 3.0)
		_anim_tree_upper_os_scale = eff_scale
		if is_in_hitstop():
			_pre_hitstop_upper_os_scale = eff_scale
		else:
			anim_tree.set("parameters/UpperOneShotScale/scale", eff_scale)
		anim_tree.set("parameters/UpperOneShot/request", AnimationNodeOneShot.ONE_SHOT_REQUEST_FIRE)
		var anim_res := anim_player.get_animation(anim_name)
		var meta := get_clip_metadata(anim_name)
		var dur := float(meta.get("duration_sec", anim_res.length if anim_res != null else 0.4))
		_anim_tree_upper_os_anim = anim_name
		_anim_tree_upper_os_timer = dur / maxf(eff_scale, 0.1)
		_anim_tree_upper_os_count += 1
		_net_anim = anim_name
		_net_anim_seq += 1
		return true
	play_anim(anim_name, fade_in, true)
	return true


## Layer 3 (v2.2.0 A1): Plays an additive delta clip (`trooper_fire_recoil_add`, `trooper_hit_react_*`)
## cleanly on top of any movement, aiming, or cover pose via AnimationNodeAdd2!
func play_additive_anim(anim_name: String, weight: float = 1.0, fade_out: float = 0.18, time_scale: float = 1.0) -> bool:
	if not has_anim(anim_name):
		return false
	if _anim_tree_ready and anim_tree != null and is_instance_valid(anim_tree) and _anim_tree_additive_node != null:
		_anim_tree_additive_node.animation = anim_name
		var eff_scale := clampf(time_scale, 0.1, 3.0)
		_anim_tree_additive_scale = eff_scale
		if is_in_hitstop():
			_pre_hitstop_additive_scale = eff_scale
		else:
			anim_tree.set("parameters/AdditiveScale/scale", eff_scale)
		anim_tree.set("parameters/AdditiveSeek/seek_request", 0.0)
		var anim_res := anim_player.get_animation(anim_name)
		var meta := get_clip_metadata(anim_name)
		var dur := maxf(float(meta.get("duration_sec", anim_res.length if anim_res != null else 0.25)), 0.05)
		_anim_tree_additive_active = true
		_anim_tree_additive_anim = anim_name
		_anim_tree_additive_peak_weight = clampf(weight, 0.0, 1.5)
		_anim_tree_additive_weight = _anim_tree_additive_peak_weight
		_anim_tree_additive_elapsed = 0.0
		_anim_tree_additive_duration = dur
		_anim_tree_additive_fade_out = clampf(fade_out, 0.02, dur)
		_anim_tree_additive_count += 1
		anim_tree.set("parameters/AdditiveBlend/add_amount", _anim_tree_additive_weight)
		return true
	return false


func set_action_upper_body_only(enabled: bool) -> void:
	_anim_tree_action_upper_only = enabled
	_update_action_lower_body_filter()


func _clip_supports_moving_lower_body(clip_name: String) -> bool:
	var low := clip_name.to_lower()
	if low.contains("attack_light") or low.contains("pull_slash") or low.contains("riposte") or low.contains("melee_bash"):
		return true
	return false


func _update_action_lower_body_filter() -> void:
	if _anim_tree_action_blend == null:
		return
	var hs := Vector2(velocity.x, velocity.z).length()
	var grounded_or_flat := is_on_floor() or absf(velocity.y) < 0.8
	var want_upper_only := _anim_tree_action_upper_only or (_anim_tree_action_allows_moving_legs and _anim_tree_action_target > 0.5 and grounded_or_flat and hs > 0.5)
	if _anim_tree_action_blend.filter_enabled != want_upper_only:
		_anim_tree_action_blend.filter_enabled = want_upper_only


func is_anim_playing() -> bool:
	if _anim_tree_ready and anim_tree != null and is_instance_valid(anim_tree) and anim_tree.active:
		if _anim_tree_action_target <= 0.5:
			return true
		return _anim_tree_action_looping or (_anim_tree_action_elapsed < _anim_tree_action_duration)
	return anim_player != null and anim_player.is_playing()


func set_anim_speed_scale(spd: float) -> void:
	_anim_tree_speed_scale = clampf(spd, 0.0, 3.0)
	if is_in_hitstop():
		_anim_speed_before_hitstop = _anim_tree_speed_scale
		return
	if anim_player != null:
		anim_player.speed_scale = _anim_tree_speed_scale
	if _anim_tree_ready and anim_tree != null and is_instance_valid(anim_tree):
		anim_tree.set("parameters/ActionScale/scale", _anim_tree_speed_scale)


func _configure_upper_body_filter(filter_node: AnimationNode) -> int:
	var skel_prefix := _get_skeleton_track_prefix()
	var upper_bones := [
		"Spine", "Spine1", "Spine2", "Neck", "Head",
		"LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
		"RightShoulder", "RightArm", "RightForeArm", "RightHand",
	]
	var filter_cnt := 0
	for bname in upper_bones:
		if skeleton == null or skeleton.find_bone(bname) >= 0:
			filter_node.set_filter_path(NodePath("%s:%s" % [skel_prefix, bname]), true)
			filter_cnt += 1
	if skeleton != null:
		for bi in skeleton.get_bone_count():
			var bn := skeleton.get_bone_name(bi)
			if bn.contains("HandThumb") or bn.contains("HandIndex") or bn.contains("HandMiddle") or bn.contains("HandRing") or bn.contains("HandPinky"):
				filter_node.set_filter_path(NodePath("%s:%s" % [skel_prefix, bn]), true)
				filter_cnt += 1
	return filter_cnt


## v2.2.0 A1/A2: 3-Layer Blend Graph:
##   Base: Real m/s LocomotionBS2D (with real walk_back) -> LocoScale -> UpperBlend (continuous guard/ADS stance)
##   Layer 1: ActionBlend (A/B crossfade slots ActionSlotA/B via ActionCrossfade; dynamic lower-body locomotion pass-through)
##   Layer 2: UpperOneShot (bone-filtered Spine..Head+Arms OneShot for deflects & moving gestures)
##   Layer 3: AdditiveBlend (AnimationNodeAdd2 for recoil & directional hit flinches)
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

	# 1. Real m/s 8-Way Locomotion BlendSpace2D (X = strafe m/s, Y = forward m/s) driven by anim_metadata.json!
	var bs2d := AnimationNodeBlendSpace2D.new()
	bs2d.blend_mode = AnimationNodeBlendSpace2D.BLEND_MODE_INTERPOLATED
	var walk_clip := _pick_first_existing_clip([prefix + "walk", prefix + "walk_guard", idle_clip])
	var run_clip := _pick_first_existing_clip([prefix + "run", walk_clip, idle_clip])
	var sprint_clip := _pick_first_existing_clip([prefix + "sprint", run_clip, walk_clip])
	var strafe_l := _pick_first_existing_clip([prefix + "strafe_l", walk_clip, idle_clip])
	var strafe_r := _pick_first_existing_clip([prefix + "strafe_r", walk_clip, idle_clip])
	var real_back := prefix + "walk_back"
	_anim_tree_has_real_walk_back = has_anim(real_back)
	var back_clip := real_back if _anim_tree_has_real_walk_back else _pick_first_existing_clip([prefix + "walk_guard", walk_clip, idle_clip])

	var walk_mps := get_anim_ground_speed(walk_clip, 1.70)
	var run_mps := maxf(get_anim_ground_speed(run_clip, 4.00), walk_mps + 0.5)
	var sprint_mps := maxf(get_anim_ground_speed(sprint_clip, 5.50), run_mps + 0.4)
	var strafe_l_mps := get_anim_ground_speed(strafe_l, 1.35)
	var strafe_r_mps := get_anim_ground_speed(strafe_r, 1.35)
	var back_mps := get_anim_ground_speed(back_clip, 1.30)

	_anim_tree_loco_speeds = {
		"walk": walk_mps,
		"run": run_mps,
		"sprint": sprint_mps,
		"strafe_l": strafe_l_mps,
		"strafe_r": strafe_r_mps,
		"back": back_mps,
	}
	var max_lat := maxf(maxf(strafe_l_mps, strafe_r_mps) * 1.35, 2.2)
	var max_back := maxf(back_mps * 1.35, 2.0)
	var max_fwd := maxf(sprint_mps * 1.15, 5.2)
	_anim_tree_loco_min_space = Vector2(-max_lat, -max_back)
	_anim_tree_loco_max_space = Vector2(max_lat, max_fwd)
	bs2d.min_space = _anim_tree_loco_min_space
	bs2d.max_space = _anim_tree_loco_max_space

	var bs_points := [
		[idle_clip, Vector2(0.0, 0.0)],
		[walk_clip, Vector2(0.0, walk_mps)],
		[run_clip, Vector2(0.0, run_mps)],
		[sprint_clip, Vector2(0.0, sprint_mps)],
		[strafe_l, Vector2(-strafe_l_mps, 0.0)],
		[strafe_r, Vector2(strafe_r_mps, 0.0)],
		[back_clip, Vector2(0.0, -back_mps)],
		[strafe_l, Vector2(-strafe_l_mps * 0.72, walk_mps * 0.72)],
		[strafe_r, Vector2(strafe_r_mps * 0.72, walk_mps * 0.72)],
		[strafe_l, Vector2(-strafe_l_mps * 0.72, -back_mps * 0.72)],
		[strafe_r, Vector2(strafe_r_mps * 0.72, -back_mps * 0.72)],
	]
	for idx in bs_points.size():
		var entry: Array = bs_points[idx]
		var an := AnimationNodeAnimation.new()
		an.animation = str(entry[0])
		bs2d.add_blend_point(an, entry[1] as Vector2, -1, "loco_%d" % idx)
	_anim_tree_bs2d = bs2d

	var loco_scale := AnimationNodeTimeScale.new()

	# 2. Continuous Upper-Body Stance Split (Guard / ADS / Force Charge filtered strictly to Spine -> Head & Arms/Hands)
	var upper_node := AnimationNodeAnimation.new()
	var default_upper := _pick_first_existing_clip([prefix + "guard_idle", prefix + "aim_idle", prefix + "walk_guard", prefix + "deflect_mid", idle_clip])
	upper_node.animation = default_upper
	_anim_tree_upper_node = upper_node

	var upper_blend := AnimationNodeBlend2.new()
	upper_blend.filter_enabled = true
	_anim_tree_upper_filter_count = _configure_upper_body_filter(upper_blend)

	# 3. Layer 1: A/B Crossfaded Action Layer (deterministic smooth crossfade between ANY two clips, including re-triggers!)
	var action_a := AnimationNodeAnimation.new()
	action_a.animation = idle_clip
	_anim_tree_action_a = action_a
	var action_seek_a := AnimationNodeTimeSeek.new()

	var action_b := AnimationNodeAnimation.new()
	action_b.animation = idle_clip
	_anim_tree_action_b = action_b
	var action_seek_b := AnimationNodeTimeSeek.new()

	var action_xfade := AnimationNodeBlend2.new()
	var action_scale := AnimationNodeTimeScale.new()
	var action_blend := AnimationNodeBlend2.new()
	# Pre-populate upper-body filter paths on ActionBlend (disabled by default for full-body actions; toggled on for moving attacks!)
	_configure_upper_body_filter(action_blend)
	action_blend.filter_enabled = false
	_anim_tree_action_blend = action_blend

	# 4. Layer 2: UpperOneShot (bone-filtered upper-body OneShot for deflects, moving gestures, recoil bursts)
	var upper_os_clip := AnimationNodeAnimation.new()
	upper_os_clip.animation = default_upper
	_anim_tree_upper_os_node = upper_os_clip
	var upper_os_scale := AnimationNodeTimeScale.new()
	var upper_os := AnimationNodeOneShot.new()
	upper_os.fadein_time = 0.06
	upper_os.fadeout_time = 0.12
	upper_os.mix_mode = AnimationNodeOneShot.MIX_MODE_BLEND
	upper_os.autorestart = false
	upper_os.break_loop_at_end = true
	upper_os.filter_enabled = true
	_configure_upper_body_filter(upper_os)
	_anim_tree_upper_os = upper_os

	# 5. Layer 3: AdditiveBlend (AnimationNodeAdd2 for recoil & directional hit flinch deltas)
	var add_clip := AnimationNodeAnimation.new()
	var default_add := _pick_first_existing_clip([prefix + "fire_recoil_add", prefix + "hit_react_front", idle_clip])
	add_clip.animation = default_add
	_anim_tree_additive_node = add_clip
	var add_seek := AnimationNodeTimeSeek.new()
	var add_scale := AnimationNodeTimeScale.new()
	var add_blend := AnimationNodeAdd2.new()

	bt.add_node("LocomotionBS2D", bs2d, Vector2(0, 0))
	bt.add_node("LocoScale", loco_scale, Vector2(200, 0))
	bt.add_node("UpperClip", upper_node, Vector2(200, 160))
	bt.add_node("UpperBlend", upper_blend, Vector2(400, 40))

	bt.add_node("ActionSlotA", action_a, Vector2(0, 320))
	bt.add_node("ActionSeekA", action_seek_a, Vector2(180, 320))
	bt.add_node("ActionSlotB", action_b, Vector2(0, 440))
	bt.add_node("ActionSeekB", action_seek_b, Vector2(180, 440))
	bt.add_node("ActionCrossfade", action_xfade, Vector2(360, 360))
	bt.add_node("ActionScale", action_scale, Vector2(540, 360))
	bt.add_node("ActionBlend", action_blend, Vector2(720, 160))

	bt.add_node("UpperOneShotClip", upper_os_clip, Vector2(540, 520))
	bt.add_node("UpperOneShotScale", upper_os_scale, Vector2(720, 520))
	bt.add_node("UpperOneShot", upper_os, Vector2(920, 220))

	bt.add_node("AdditiveClip", add_clip, Vector2(720, 660))
	bt.add_node("AdditiveSeek", add_seek, Vector2(880, 660))
	bt.add_node("AdditiveScale", add_scale, Vector2(1040, 660))
	bt.add_node("AdditiveBlend", add_blend, Vector2(1180, 280))

	bt.connect_node("LocoScale", 0, "LocomotionBS2D")
	bt.connect_node("UpperBlend", 0, "LocoScale")
	bt.connect_node("UpperBlend", 1, "UpperClip")

	bt.connect_node("ActionSeekA", 0, "ActionSlotA")
	bt.connect_node("ActionSeekB", 0, "ActionSlotB")
	bt.connect_node("ActionCrossfade", 0, "ActionSeekA")
	bt.connect_node("ActionCrossfade", 1, "ActionSeekB")
	bt.connect_node("ActionScale", 0, "ActionCrossfade")
	bt.connect_node("ActionBlend", 0, "UpperBlend")
	bt.connect_node("ActionBlend", 1, "ActionScale")

	bt.connect_node("UpperOneShotScale", 0, "UpperOneShotClip")
	bt.connect_node("UpperOneShot", 0, "ActionBlend")
	bt.connect_node("UpperOneShot", 1, "UpperOneShotScale")

	bt.connect_node("AdditiveSeek", 0, "AdditiveClip")
	bt.connect_node("AdditiveScale", 0, "AdditiveSeek")
	bt.connect_node("AdditiveBlend", 0, "UpperOneShot")
	bt.connect_node("AdditiveBlend", 1, "AdditiveScale")
	bt.connect_node("output", 0, "AdditiveBlend")

	anim_tree.tree_root = bt
	anim_tree.anim_player = anim_tree.get_path_to(anim_player)
	anim_tree.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_PHYSICS
	anim_tree.active = not is_dead
	anim_tree.set("parameters/LocomotionBS2D/blend_position", Vector2.ZERO)
	anim_tree.set("parameters/LocoScale/scale", 1.0)
	anim_tree.set("parameters/UpperBlend/blend_amount", 0.0)
	anim_tree.set("parameters/ActionCrossfade/blend_amount", 0.0)
	anim_tree.set("parameters/ActionScale/scale", 1.0)
	anim_tree.set("parameters/ActionBlend/blend_amount", 0.0)
	anim_tree.set("parameters/UpperOneShotScale/scale", 1.0)
	anim_tree.set("parameters/AdditiveScale/scale", 1.0)
	anim_tree.set("parameters/AdditiveBlend/add_amount", 0.0)

	_anim_tree_ready = true
	_current_loco_scale = 1.0
	_pre_hitstop_loco_scale = 1.0
	_anim_tree_action_weight = 0.0
	_anim_tree_action_target = 0.0
	_anim_tree_action_slot = 0
	_anim_tree_action_xfade = 0.0
	_anim_tree_action_xfade_target = 0.0
	_anim_tree_action_upper_only = false
	_anim_tree_action_allows_moving_legs = false
	_anim_tree_upper_os_scale = 1.0
	_anim_tree_upper_os_timer = 0.0
	_anim_tree_additive_active = false
	_anim_tree_additive_weight = 0.0


func _pick_first_existing_clip(candidates: Array) -> String:
	for c in candidates:
		var s := str(c)
		if has_anim(s):
			return s
	return ""


## Computes slip-free LocoScale (`actual_horiz_speed / weighted_blendspace_speed`, clamped 0.65..1.35)
## directly against real m/s clip speeds from anim_metadata.json.
func compute_locomotion_time_scale(local_vel_mps: Vector2) -> float:
	var actual_spd := local_vel_mps.length()
	if actual_spd < 0.08:
		return 1.0
	var walk_mps := float(_anim_tree_loco_speeds.get("walk", 1.70))
	var run_mps := float(_anim_tree_loco_speeds.get("run", 4.00))
	var sprint_mps := float(_anim_tree_loco_speeds.get("sprint", 5.50))
	var back_mps := float(_anim_tree_loco_speeds.get("back", 1.30))
	var strafe_l_mps := float(_anim_tree_loco_speeds.get("strafe_l", 1.35))
	var strafe_r_mps := float(_anim_tree_loco_speeds.get("strafe_r", 1.35))
	var dir := local_vel_mps / actual_spd
	var fb_ref := back_mps
	if dir.y >= 0.0:
		if actual_spd <= walk_mps:
			fb_ref = walk_mps
		elif actual_spd <= sprint_mps:
			fb_ref = actual_spd
		else:
			fb_ref = sprint_mps
	var side_ref := strafe_r_mps if dir.x >= 0.0 else strafe_l_mps
	var w_fb := absf(dir.y)
	var w_s := absf(dir.x)
	var weighted_bs_spd := (fb_ref * w_fb + side_ref * w_s) / maxf(w_fb + w_s, 0.001)
	var scale := clampf(actual_spd / maxf(weighted_bs_spd, 0.25), 0.65, 1.35)
	if not _anim_tree_has_real_walk_back and local_vel_mps.y < -0.22 and absf(local_vel_mps.y) > absf(local_vel_mps.x):
		scale = -clampf(scale, 0.72, 1.15)
	return scale


## Drives the real m/s 8-way BlendSpace2D locomotion & optional bone-filtered upper-body stance split.
func update_locomotion_blend_space(
	local_vel: Vector2,
	speed_scale: float = 1.0,
	label_anim: String = "",
	upper_clip: String = "",
	upper_weight: float = 0.0
) -> void:
	if not _anim_tree_ready or anim_tree == null or not is_instance_valid(anim_tree):
		return
	_anim_tree_loco_target = Vector2(
		clampf(local_vel.x, _anim_tree_loco_min_space.x, _anim_tree_loco_max_space.x),
		clampf(local_vel.y, _anim_tree_loco_min_space.y, _anim_tree_loco_max_space.y)
	)
	_anim_tree_action_target = 0.0
	_anim_tree_action_upper_only = false
	_anim_tree_action_allows_moving_legs = false
	_anim_tree_blend_rate = 9.5
	var eff_loco_scale := clampf(speed_scale, -1.35, 1.35)
	if absf(eff_loco_scale) < 0.05:
		eff_loco_scale = 1.0
	elif eff_loco_scale > 0.0:
		eff_loco_scale = clampf(eff_loco_scale, 0.65, 1.35)
	elif _anim_tree_has_real_walk_back:
		# Real walk_back clip exists on negative Y axis -> always play forward (+scale), never reverse!
		eff_loco_scale = clampf(absf(eff_loco_scale), 0.65, 1.35)
	else:
		eff_loco_scale = -clampf(absf(eff_loco_scale), 0.72, 1.15)
	_current_loco_scale = eff_loco_scale
	if is_in_hitstop():
		_pre_hitstop_loco_scale = eff_loco_scale
	else:
		anim_tree.set("parameters/LocoScale/scale", eff_loco_scale)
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
	if _turn_in_place_timer > 0.0:
		_turn_in_place_timer = maxf(0.0, _turn_in_place_timer - dt)
		if Vector2(velocity.x, velocity.z).length() > 0.35:
			_turn_in_place_timer = 0.0
	# Keep LocomotionBS2D smoothly fed during moving attacks so lower-body stride stays alive!
	_update_action_lower_body_filter()
	if _anim_tree_action_blend != null and _anim_tree_action_blend.filter_enabled and _anim_tree_action_target > 0.5:
		var fwd := get_facing_direction()
		var right := fwd.cross(Vector3.UP).normalized()
		var hv := Vector3(velocity.x, 0.0, velocity.z)
		var lvel := Vector2(hv.dot(right), hv.dot(fwd))
		_anim_tree_loco_target = Vector2(
			clampf(lvel.x, _anim_tree_loco_min_space.x, _anim_tree_loco_max_space.x),
			clampf(lvel.y, _anim_tree_loco_min_space.y, _anim_tree_loco_max_space.y)
		)
		var mv_scale := compute_locomotion_time_scale(lvel)
		_current_loco_scale = mv_scale
		anim_tree.set("parameters/LocoScale/scale", mv_scale)

	_anim_tree_loco_pos = _anim_tree_loco_pos.lerp(_anim_tree_loco_target, minf(1.0, dt * 11.0))
	_anim_tree_upper_weight = lerpf(_anim_tree_upper_weight, _anim_tree_upper_target, minf(1.0, dt * 12.0))
	_anim_tree_action_weight = move_toward(_anim_tree_action_weight, _anim_tree_action_target, dt * _anim_tree_blend_rate)
	_anim_tree_action_xfade = move_toward(_anim_tree_action_xfade, _anim_tree_action_xfade_target, dt * _anim_tree_action_xfade_rate)

	anim_tree.set("parameters/LocomotionBS2D/blend_position", _anim_tree_loco_pos)
	anim_tree.set("parameters/UpperBlend/blend_amount", _anim_tree_upper_weight)
	anim_tree.set("parameters/ActionCrossfade/blend_amount", _anim_tree_action_xfade)
	anim_tree.set("parameters/ActionBlend/blend_amount", _anim_tree_action_weight)
	if _anim_tree_action_target > 0.5:
		_anim_tree_action_elapsed += dt * maxf(_anim_tree_speed_scale, 0.01)

	if _anim_tree_upper_os_timer > 0.0:
		_anim_tree_upper_os_timer = maxf(0.0, _anim_tree_upper_os_timer - dt)

	if _anim_tree_additive_active:
		_anim_tree_additive_elapsed += dt * maxf(_anim_tree_additive_scale, 0.01)
		var fade_start := maxf(0.0, _anim_tree_additive_duration - _anim_tree_additive_fade_out)
		if _anim_tree_additive_elapsed >= _anim_tree_additive_duration:
			_anim_tree_additive_active = false
			_anim_tree_additive_weight = 0.0
		elif _anim_tree_additive_elapsed >= fade_start:
			var fade_u := clampf((_anim_tree_additive_elapsed - fade_start) / maxf(_anim_tree_additive_fade_out, 0.01), 0.0, 1.0)
			_anim_tree_additive_weight = _anim_tree_additive_peak_weight * (1.0 - fade_u)
		else:
			_anim_tree_additive_weight = _anim_tree_additive_peak_weight
		anim_tree.set("parameters/AdditiveBlend/add_amount", _anim_tree_additive_weight)


## Plays a stationary Turn-in-Place animation clip (`jedi_turn_90_l/r` or `trooper_turn_90_l/r`).
func play_turn_in_place(clip_name: String) -> bool:
	if not has_anim(clip_name) or is_dead or is_ragdoll_active() or is_force_grabbed or is_force_held:
		return false
	if is_crouching or stun_timer > 0.0 or _thrown_timer > 0.0:
		return false
	if _anim_tree_action_target > 0.5 and _turn_in_place_timer <= 0.0:
		return false
	var dur := float(get_clip_metadata(clip_name).get("duration_sec", 0.4833))
	_turn_in_place_clip = clip_name
	_turn_in_place_timer = maxf(dur, 0.25)
	set_anim_speed_scale(1.0)
	play_anim(clip_name, 0.08, true)
	return true


func is_turning_in_place() -> bool:
	return _turn_in_place_timer > 0.0


## Advances metadata-driven locomotion footstep phase (`footsteps_sec` / `footstep_sides` from anim_metadata.json).
## Returns `"L"` or `"R"` when a footstep timestamp is crossed, `""` if none crossed, or `"__NO_META__"` when clip has no footstep marks.
func advance_metadata_footsteps(clip_name: String, delta: float, time_scale: float = 1.0) -> String:
	var meta := get_clip_metadata(clip_name)
	var fs_raw: Variant = meta.get("footsteps_sec", [])
	if not (fs_raw is Array) or (fs_raw as Array).is_empty():
		return "__NO_META__"
	var fs: Array = fs_raw as Array
	var sides_raw: Variant = meta.get("footstep_sides", [])
	var sides: Array = sides_raw as Array if sides_raw is Array else []
	var dur := float(meta.get("duration_sec", 0.0))
	if dur <= 0.05:
		return "__NO_META__"
	var switched := (clip_name != _loco_phase_clip)
	var fresh_start := _loco_phase_clip.is_empty()
	if switched:
		var norm_p := clampf(_loco_phase_sec / maxf(_loco_phase_dur, 0.05), 0.0, 0.999) if not fresh_start else -0.001
		_loco_phase_clip = clip_name
		_loco_phase_dur = dur
		_loco_phase_sec = -0.001 if fresh_start else (norm_p * dur)
	var prev_t := _loco_phase_sec
	var step_dt := maxf(delta, 0.0) * maxf(absf(time_scale), 0.1)
	var next_t := maxf(prev_t, 0.0) + step_dt
	var triggered_side := ""
	for i in fs.size():
		var mark := float(fs[i])
		var crossed := false
		if next_t < dur:
			crossed = (mark > prev_t and mark <= next_t)
		else:
			var wrapped := fmod(next_t, dur)
			crossed = (mark > prev_t and mark < dur) or (mark >= 0.0 and mark <= wrapped)
		if crossed:
			triggered_side = str(sides[i]) if i < sides.size() else ("L" if (i % 2 == 0) else "R")
			_loco_step_events_count += 1
			_loco_last_step_side = triggered_side
			break
	_loco_phase_sec = fmod(next_t, dur)
	return triggered_side


func reset_metadata_footsteps() -> void:
	_loco_phase_clip = ""
	_loco_phase_sec = 0.0


func get_footstep_phase_telemetry() -> Dictionary:
	return {
		"clip": _loco_phase_clip,
		"phase_sec": _loco_phase_sec,
		"duration_sec": _loco_phase_dur,
		"step_events": _loco_step_events_count,
		"last_side": _loco_last_step_side,
	}


func has_animation_tree() -> bool:
	return _anim_tree_ready and anim_tree != null and is_instance_valid(anim_tree)


func has_blend_graph_v2() -> bool:
	return has_animation_tree() and _anim_tree_action_a != null and _anim_tree_action_b != null and _anim_tree_upper_os != null and _anim_tree_additive_node != null


func get_blend_graph_v2_state() -> Dictionary:
	return {
		"ready": has_blend_graph_v2(),
		"action_slot": _anim_tree_action_slot,
		"action_xfade": _anim_tree_action_xfade,
		"action_weight": _anim_tree_action_weight,
		"action_upper_only": _anim_tree_action_blend.filter_enabled if _anim_tree_action_blend != null else false,
		"upper_oneshot_anim": _anim_tree_upper_os_anim,
		"upper_oneshot_active": _anim_tree_upper_os_timer > 0.0,
		"upper_oneshot_count": _anim_tree_upper_os_count,
		"additive_anim": _anim_tree_additive_anim,
		"additive_weight": _anim_tree_additive_weight,
		"additive_count": _anim_tree_additive_count,
		"loco_scale": _current_loco_scale,
		"pre_hitstop_loco_scale": _pre_hitstop_loco_scale,
		"has_real_walk_back": _anim_tree_has_real_walk_back,
		"loco_min_space": _anim_tree_loco_min_space,
		"loco_max_space": _anim_tree_loco_max_space,
		"remote_loco_mps": _net_remote_loco_mps,
	}


func get_anim_tree() -> AnimationTree:
	return anim_tree


func get_locomotion_blend_pos() -> Vector2:
	return _anim_tree_loco_pos


func get_locomotion_space_bounds() -> Rect2:
	return Rect2(_anim_tree_loco_min_space, _anim_tree_loco_max_space - _anim_tree_loco_min_space)


func uses_real_walk_back() -> bool:
	return _anim_tree_has_real_walk_back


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


## Alias for callers using the canonical Wave B `take_damage` entrypoint.
func take_damage(amount: float, attacker: Node = null, hit_pos: Vector3 = Vector3.ZERO, knockback: Vector3 = Vector3.ZERO) -> void:
	apply_damage(amount, attacker, hit_pos, knockback)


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

	var is_headshot: bool = (damage_kind == "headshot" or hit_ctx == "headshot")
	var bypasses_armor: bool = is_headshot or (damage_kind in ["kill", "saber", "force", "crush", "melee", "stab", "heavy", "light", "combo_finisher"]) or (hit_ctx in ["saber", "light", "heavy", "combo_finisher", "stab"])
	var hp_damage: float = amount
	if is_headshot:
		last_hit_kind = "headshot"
	elif not bypasses_armor and max_armor > 0.0 and armor > 0.0:
		var plate_size: float = maxf(max_armor / float(BASE_ARMOR_PLATES), 0.001)
		var prev_plates: int = int(ceilf(armor / plate_size))
		var eff_dmg: float = amount * BASE_ARMOR_DAMAGE_ABSORB_MULT
		var absorbed: float = minf(armor, eff_dmg)
		if not infinite_health:
			armor = maxf(0.0, armor - absorbed)
		armor_regen_delay = _get_armor_regen_delay()
		hp_damage = maxf(0.0, eff_dmg - absorbed)
		var new_plates: int = int(ceilf(armor / plate_size))
		var broke_plate: bool = (not infinite_health) and ((new_plates < prev_plates) or (armor <= 0.0))
		if armor <= 0.0 and not infinite_health:
			armor_cracked = true
		armor_changed.emit(armor, max_armor)
		if broke_plate:
			last_hit_kind = "armor_break"
			var fx_pos := hit_pos if hit_pos.length_squared() > 0.0001 else get_chest_position()
			var fx_nrm := (-knockback.normalized()) if knockback.length_squared() > 0.001 else get_facing_direction()
			var fx_dir := knockback.normalized() if knockback.length_squared() > 0.001 else Vector3.ZERO
			VfxManager.spawn_armor_break_burst(fx_pos, fx_nrm, fx_dir)
			AudioManager.play_sfx_3d("armor_plate_break", fx_pos, -1.5)
			if _net_online() and multiplayer.is_server() and NetworkManager != null and NetworkManager.has_method("broadcast_combat_event"):
				var valid_att: Node = attacker if (attacker != null and is_instance_valid(attacker)) else null
				NetworkManager.broadcast_combat_event("armor_break", valid_att, self, fx_pos, fx_nrm, 1.0, {"cracked": armor_cracked})
		else:
			last_hit_kind = "armor"
	else:
		last_hit_kind = "flesh"

	if infinite_health:
		health = max_health
		armor = max_armor
	else:
		health = maxf(0.0, health - hp_damage)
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


# ==============================================================================
# v2.0.0 AAA COMBAT METERS: POSTURE, GUARD BREAK, ARMOR, SUPPRESSION, STAGGER, CRUSH
# ==============================================================================

func get_posture_ratio() -> float:
	if max_posture <= 0.0:
		return 0.0
	return clampf(posture / max_posture, 0.0, 1.0)


func get_armor_ratio() -> float:
	if max_armor <= 0.0:
		return 0.0
	return clampf(armor / max_armor, 0.0, 1.0)


## Drains posture; returns true if the hit broke the character's guard (triggers GUARD_BREAK stagger & shatter VFX/SFX).
func apply_posture_damage(amount: float, attacker: Node = null, hit_pos: Vector3 = Vector3.ZERO) -> bool:
	if is_dead or is_peaceful_npc or amount <= 0.0 or max_posture <= 0.0:
		return false
	posture = maxf(0.0, posture - amount)
	posture_regen_delay = BASE_POSTURE_REGEN_DELAY_SEC
	posture_changed.emit(posture, max_posture)
	if posture <= 0.0:
		var newly_broken := not is_guard_broken
		is_guard_broken = true
		guard_broken_timer = maxf(guard_broken_timer, BASE_GUARD_BROKEN_DURATION)
		is_defending = false
		stagger_tier = StaggerTier.GUARD_BREAK
		stun_timer = maxf(stun_timer, BASE_GUARD_BROKEN_DURATION)
		last_hit_kind = "guard_break"
		if newly_broken:
			guard_broken_changed.emit(true)
			var fx_pos := hit_pos if hit_pos.length_squared() > 0.0001 else get_chest_position()
			AudioManager.play_sfx_3d("saber_guard_break", fx_pos, -0.5)
			if is_player_controlled and is_locally_simulated():
				AudioManager.play_2d("saber_guard_break", -5.0)
				AudioManager.trigger_combat_focus_duck(0.32, -4.5, 1300.0)
			VfxManager.spawn_guard_break_burst(fx_pos)
			var hit_dir := -get_facing_direction()
			if attacker != null and is_instance_valid(attacker) and attacker is Node3D:
				var away := global_position - (attacker as Node3D).global_position
				away.y = 0.0
				if away.length_squared() > 0.0001:
					hit_dir = away.normalized()
			apply_stagger(StaggerTier.GUARD_BREAK, BASE_GUARD_BROKEN_DURATION, hit_dir)
			if _net_online() and NetworkManager != null and NetworkManager.has_method("broadcast_combat_event"):
				if multiplayer.is_server() or is_locally_simulated():
					NetworkManager.broadcast_combat_event("guard_break", self, self, fx_pos, hit_dir, 1.0)
		return true
	return false


func restore_posture(amount: float) -> void:
	if is_dead or amount <= 0.0 or max_posture <= 0.0:
		return
	var prev := posture
	posture = clampf(posture + amount, 0.0, max_posture)
	if not is_equal_approx(posture, prev):
		posture_changed.emit(posture, max_posture)


func apply_suppression(amount: float, source_pos: Vector3 = Vector3.ZERO) -> void:
	if is_dead or is_peaceful_npc or amount <= 0.0:
		return
	var prev := suppression
	suppression = clampf(suppression + amount, 0.0, 100.0)
	suppression_decay_delay = BASE_SUPPRESSION_DECAY_DELAY_SEC
	if source_pos.length_squared() > 0.0001:
		_last_suppression_source_pos = source_pos
	if not is_equal_approx(suppression, prev):
		suppression_changed.emit(suppression)
	if is_player_controlled and is_locally_simulated() and prev < 55.0 and suppression >= 55.0:
		AudioManager.trigger_combat_focus_duck(0.24, -2.5, 2200.0)


func apply_stagger(tier: int, duration: float, hit_dir: Vector3 = Vector3.ZERO) -> void:
	if is_dead or is_peaceful_npc:
		return
	var safe_tier: int = clampi(tier, StaggerTier.NONE, StaggerTier.GUARD_BREAK)
	if safe_tier >= stagger_tier or stun_timer <= 0.0:
		stagger_tier = safe_tier
	if duration > 0.0:
		stun_timer = maxf(stun_timer, duration)
		_stun_elapsed = 0.0
	var hr := _get_hit_reaction_modifier()
	if hr != null and safe_tier > StaggerTier.NONE:
		var push_dir := hit_dir.normalized() if hit_dir.length_squared() > 0.0001 else -get_facing_direction()
		var hr_kind := "heavy" if safe_tier >= StaggerTier.HEAVY else "light"
		var hr_mag := 6.2 if safe_tier == StaggerTier.GUARD_BREAK else (4.8 if safe_tier == StaggerTier.HEAVY else 2.6)
		var hr_dmg := 68.0 if safe_tier == StaggerTier.GUARD_BREAK else (52.0 if safe_tier == StaggerTier.HEAVY else 26.0)
		hr.apply_hit_impulse(self, get_chest_position(), push_dir * hr_mag, Vector3.ZERO, hr_kind, hr_dmg)
	if safe_tier >= StaggerTier.HEAVY and not is_force_grabbed and not is_force_held and not is_ragdoll_active():
		var dir_name := _hit_react_direction_name(null, Vector3.ZERO, hit_dir * 4.0)
		var stag_dir := "stagger_back" if dir_name == "back" else "stagger_front"
		if safe_tier == StaggerTier.GUARD_BREAK:
			_play_team_anim(PackedStringArray(["guard_break", "stagger_heavy", stag_dir, "hit_react"]), 0.06, true)
		else:
			_play_team_anim(PackedStringArray(["stagger_heavy", stag_dir, "hit_react"]), 0.06, true)


## Applies continuous Telekinetic Force Crush pressure, cracking plastoid armor at progress >= 0.45.
func apply_force_crush_tick(crusher: Node, progress: float, dt: float) -> void:
	if is_dead or is_peaceful_npc:
		return
	var p: float = clampf(progress, 0.0, 1.0)
	_force_crush_progress = p
	_force_crush_active = p > 0.02
	_force_crush_stale_timer = 0.14
	if not _force_crush_active:
		if _force_aura != null and is_instance_valid(_force_aura) and _force_aura.has_method("set_crush_ratio"):
			_force_aura.call("set_crush_ratio", 0.0, false)
		return

	# Silence AI weapon fire / panic bursts while being crushed in Force Grip.
	stun_timer = maxf(stun_timer, 0.28)
	if "_fire_cd" in self:
		var fc: float = float(get("_fire_cd"))
		set("_fire_cd", maxf(fc, 0.35))
	if "_grab_panic_burst_cd" in self:
		var gpbc: float = float(get("_grab_panic_burst_cd"))
		set("_grab_panic_burst_cd", maxf(gpbc, 0.50))
	if "_grab_panic_shot_cd" in self:
		var gpsc: float = float(get("_grab_panic_shot_cd"))
		set("_grab_panic_shot_cd", maxf(gpsc, 0.35))
	if "_grab_panic_shots_left" in self:
		set("_grab_panic_shots_left", 0)
	if "_want_fire" in self:
		set("_want_fire", false)
	if "_ai_want_fire" in self:
		set("_ai_want_fire", false)
	if max_armor > 0.0:
		armor_regen_delay = maxf(armor_regen_delay, _get_armor_regen_delay())
	if "_armor_regen_delay" in self:
		set("_armor_regen_delay", _get_armor_regen_delay())

	if _force_aura != null and is_instance_valid(_force_aura) and _force_aura.has_method("set_crush_ratio"):
		_force_aura.call("set_crush_ratio", p, false)

	# Continuous skeletal crush spasm via HitReactionModifier.
	_force_crush_spasm_cd -= maxf(dt, 0.0)
	if _force_crush_spasm_cd <= 0.0:
		_force_crush_spasm_cd = lerpf(0.18, 0.08, p)
		var hr := _get_hit_reaction_modifier()
		if hr != null:
			var spasm_dir := Vector3(randf_range(-1.0, 1.0), -0.45, randf_range(-1.0, 1.0)).normalized()
			hr.apply_hit_impulse(self, get_chest_position(), spasm_dir * lerpf(2.2, 5.4, p), Vector3.ZERO, "heavy" if p >= 0.55 else "light", lerpf(18.0, 48.0, p))

	# Cracking armor at 45% progress makes Force Crush + Wall Slam a crisp 1-combo kill!
	if p >= 0.45 and not armor_cracked:
		armor_cracked = true
		if armor > 0.0:
			armor = 0.0
			armor_regen_delay = _get_armor_regen_delay()
			armor_changed.emit(armor, max_armor)
		last_hit_kind = "armor_break"
		var chest_p := get_chest_position()
		VfxManager.spawn_armor_break_burst(chest_p, Vector3.UP, Vector3.ZERO)
		AudioManager.play_sfx_3d("armor_plate_break", chest_p, -1.0)

	# Smoothly drain armor then HP over the crush squeeze.
	var step_dt := maxf(dt, 0.0)
	var drain: float = (26.0 + 30.0 * p) * step_dt
	if armor > 0.0 and not infinite_health:
		var a_take := minf(armor, drain)
		armor = maxf(0.0, armor - a_take)
		armor_regen_delay = _get_armor_regen_delay()
		armor_changed.emit(armor, max_armor)
		drain = maxf(0.0, drain - a_take)
	if drain > 0.0:
		_force_crush_damage_accum += drain
	if p >= 0.99:
		var collapse_dmg: float = maxf(85.0, health + 10.0) if team == "trooper" else 65.0
		_force_crush_damage_accum = 0.0
		_force_crush_active = false
		_force_crush_progress = 0.0
		set_pending_damage_kind("force")
		apply_damage(collapse_dmg, crusher, get_chest_position(), Vector3.DOWN * 5.0)
		AudioManager.play_sfx_3d("force_wall_splat", get_chest_position(), -1.0)
	elif _force_crush_damage_accum >= 4.0:
		var chunk := _force_crush_damage_accum
		_force_crush_damage_accum = 0.0
		set_pending_damage_kind("crush")
		apply_damage(chunk, crusher, get_chest_position(), Vector3.ZERO)

	# Authoritative server broadcast of Force Crush progress to clients (throttled to ~15 Hz).
	if _net_online() and multiplayer.is_server() and is_inside_tree():
		_force_crush_rpc_cd -= step_dt
		if _force_crush_rpc_cd <= 0.0 or p >= 0.99:
			_force_crush_rpc_cd = 0.065
			rpc("_rpc_apply_authoritative_force_crush", p, _force_crush_active)


func _get_hit_reaction_modifier() -> HitReactionModifier:
	if _hit_reaction_cached != null and is_instance_valid(_hit_reaction_cached):
		return _hit_reaction_cached
	if "hit_reaction" in self:
		var raw_hr: Variant = get("hit_reaction")
		if raw_hr is HitReactionModifier and is_instance_valid(raw_hr):
			_hit_reaction_cached = raw_hr as HitReactionModifier
			return _hit_reaction_cached
	if "_hit_reaction" in self:
		var raw_hr2: Variant = get("_hit_reaction")
		if raw_hr2 is HitReactionModifier and is_instance_valid(raw_hr2):
			_hit_reaction_cached = raw_hr2 as HitReactionModifier
			return _hit_reaction_cached
	if skeleton != null and is_instance_valid(skeleton):
		for child in skeleton.get_children():
			if child is HitReactionModifier:
				_hit_reaction_cached = child as HitReactionModifier
				return _hit_reaction_cached
	return null


## Virtual armor regeneration rate (units/s); subclasses (e.g. TrooperController) can override for cover bonuses.
func _get_armor_regen_rate() -> float:
	return BASE_ARMOR_REGEN_RATE


## Virtual armor regeneration delay (seconds after armor damage or Force Crush).
func _get_armor_regen_delay() -> float:
	return BASE_ARMOR_REGEN_DELAY_SEC


func _tick_base_combat_meters(delta: float) -> void:
	if is_dead:
		return
	var was_crushing: bool = _force_crush_active
	if _force_crush_active:
		_force_crush_stale_timer -= delta
		if _force_crush_stale_timer <= 0.0:
			_force_crush_active = false
			_force_crush_progress = 0.0
			_force_crush_damage_accum = 0.0
			if _force_aura != null and is_instance_valid(_force_aura) and _force_aura.has_method("set_crush_ratio"):
				_force_aura.call("set_crush_ratio", 0.0, false)
			if _net_online() and multiplayer.is_server() and is_inside_tree():
				rpc("_rpc_apply_authoritative_force_crush", 0.0, false)

	if is_guard_broken:
		guard_broken_timer = maxf(0.0, guard_broken_timer - delta)
		if guard_broken_timer <= 0.0:
			is_guard_broken = false
			if stagger_tier == StaggerTier.GUARD_BREAK:
				stagger_tier = StaggerTier.NONE
			if max_posture > 0.0:
				posture = maxf(posture, max_posture * 0.60)
				posture_changed.emit(posture, max_posture)
			guard_broken_changed.emit(false)
	else:
		if posture_regen_delay > 0.0:
			posture_regen_delay = maxf(0.0, posture_regen_delay - delta)
		elif not is_defending and max_posture > 0.0 and posture < max_posture:
			posture = minf(max_posture, posture + BASE_POSTURE_REGEN_RATE * delta)
			posture_changed.emit(posture, max_posture)

	if stun_timer <= 0.0 and not is_guard_broken and stagger_tier != StaggerTier.NONE:
		stagger_tier = StaggerTier.NONE

	if suppression_decay_delay > 0.0:
		suppression_decay_delay = maxf(0.0, suppression_decay_delay - delta)
	elif suppression > 0.0:
		suppression = maxf(0.0, suppression - BASE_SUPPRESSION_DECAY_RATE * delta)
		suppression_changed.emit(suppression)

	if max_armor > 0.0 and not is_force_grabbed and not is_force_held and not _force_crush_active and not was_crushing:
		if armor_regen_delay > 0.0:
			armor_regen_delay = maxf(0.0, armor_regen_delay - delta)
		elif armor < max_armor:
			var regen_rate: float = maxf(_get_armor_regen_rate(), 0.0)
			if regen_rate > 0.0:
				armor = minf(max_armor, armor + regen_rate * delta)
				var plate_threshold: float = maxf(max_armor / float(BASE_ARMOR_PLATES), 20.0) if max_armor >= 20.0 else (max_armor / float(BASE_ARMOR_PLATES))
				if armor_cracked and armor >= plate_threshold:
					armor_cracked = false
				armor_changed.emit(armor, max_armor)


## Resets posture, armor, suppression, and stagger meters to clean full defaults.
func reset_combat_meters() -> void:
	posture = max_posture
	is_guard_broken = false
	guard_broken_timer = 0.0
	posture_regen_delay = 0.0
	stagger_tier = StaggerTier.NONE
	armor = max_armor
	armor_cracked = false
	armor_regen_delay = 0.0
	suppression = 0.0
	suppression_decay_delay = 0.0
	is_unblockable_attacking = false
	last_hit_kind = "flesh"
	_force_crush_progress = 0.0
	_force_crush_active = false
	_force_crush_damage_accum = 0.0
	posture_changed.emit(posture, max_posture)
	guard_broken_changed.emit(false)
	armor_changed.emit(armor, max_armor)
	suppression_changed.emit(suppression)


## Restores a character to clean living defaults (used by respawn/reset flows and tests).
func reset_state() -> void:
	force_recover_upright()
	is_dead = false
	health = max_health
	_server_force_authority_lock = false
	_authoritative_force_remote_lock = false
	_is_physical_grapple = false
	_domino_hit_ids.clear()
	_dead_wall_splat_done = false
	reset_combat_meters()
	health_changed.emit(health, max_health)


func respawn(spawn_pos: Vector3 = Vector3.INF) -> void:
	reset_state()
	if spawn_pos.is_finite():
		global_position = spawn_pos


## 0 = apply locally, 1 = forward to server, 2 = ignore (server will receive the owning client's request).
func _damage_routing(attacker: Node) -> int:
	if not _net_online():
		return 0
	var attacker_char: CharacterBase = attacker as CharacterBase if is_instance_valid(attacker) else null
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
		_pre_hitstop_loco_scale = _current_loco_scale
		_pre_hitstop_upper_os_scale = _anim_tree_upper_os_scale
		_pre_hitstop_additive_scale = _anim_tree_additive_scale
		anim_player.speed_scale = 0.0
		if _anim_tree_ready and anim_tree != null and is_instance_valid(anim_tree):
			anim_tree.set("parameters/ActionScale/scale", 0.0)
			anim_tree.set("parameters/LocoScale/scale", 0.0)
			anim_tree.set("parameters/UpperOneShotScale/scale", 0.0)
			anim_tree.set("parameters/AdditiveScale/scale", 0.0)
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
		var rest_spd := _anim_speed_before_hitstop if absf(_anim_speed_before_hitstop) > 0.05 else 1.0
		var rest_loco := _pre_hitstop_loco_scale if absf(_pre_hitstop_loco_scale) > 0.05 else 1.0
		var rest_uos := _pre_hitstop_upper_os_scale if absf(_pre_hitstop_upper_os_scale) > 0.05 else 1.0
		var rest_add := _pre_hitstop_additive_scale if absf(_pre_hitstop_additive_scale) > 0.05 else 1.0
		anim_player.speed_scale = rest_spd
		_current_loco_scale = rest_loco
		if _anim_tree_ready and anim_tree != null and is_instance_valid(anim_tree):
			anim_tree.set("parameters/ActionScale/scale", rest_spd)
			anim_tree.set("parameters/LocoScale/scale", rest_loco)
			anim_tree.set("parameters/UpperOneShotScale/scale", rest_uos)
			anim_tree.set("parameters/AdditiveScale/scale", rest_add)


func is_in_hitstop() -> bool:
	return _hitstop_timer > 0.0


func kill(killer: Node = null) -> void:
	if not is_dead:
		_pending_damage_kind = "kill"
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
	_server_force_authority_lock = false
	_authoritative_force_remote_lock = false
	_is_physical_grapple = false
	_force_crush_active = false
	_force_crush_progress = 0.0
	is_unblockable_attacking = false
	if is_guard_broken:
		is_guard_broken = false
		guard_broken_timer = 0.0
		guard_broken_changed.emit(false)
	is_defending = false
	is_sprinting = false
	stun_timer = 0.0
	stagger_tier = StaggerTier.NONE
	_dead_wall_splat_done = _wall_impact_taken
	if was_suspended:
		_release_force_aura(velocity)
		force_state_changed.emit(false, false)
	_end_hitstop()
	if is_player_controlled and camera_rig != null and is_instance_valid(camera_rig) and camera_rig.is_first_person:
		camera_rig.set_first_person(false)
	var ragdoll_started := false
	if ragdoll_system != null and is_instance_valid(ragdoll_system):
		var already_splatted: bool = ragdoll_system.is_active() and (_wall_impact_taken or _fall_impact_taken)
		var launch_vel := velocity.limit_length(28.0)
		var impulse := _last_knockback * 28.0
		var launch_ang := _force_ang_vel
		if already_splatted:
			launch_vel = Vector3.ZERO
			impulse = Vector3.ZERO
			launch_ang = Vector3.ZERO
		elif kill_kind == "saber":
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
		if not already_splatted and impulse.length_squared() < 1.0 and launch_vel.length_squared() > 4.0:
			impulse = launch_vel * 16.0
		if not already_splatted and launch_vel.length() >= THROWN_LETHAL_SPEED:
			_thrown_elapsed = 0.0
			_domino_hit_ids.clear()
			if (thrower == null or not is_instance_valid(thrower)) and killer != null and is_instance_valid(killer):
				thrower = killer
		var hit_world := _last_hit_pos if _last_hit_pos.length_squared() > 0.0001 else get_chest_position()
		ragdoll_started = ragdoll_system.start_ragdoll(launch_vel, hit_world, impulse, true, launch_ang)
		var post_vel: Vector3 = ragdoll_system.get_hips_linear_velocity() if already_splatted else launch_vel
		_ragdoll_prev_vel = post_vel
		_ragdoll_vel_prev2 = post_vel
		_ragdoll_prev_hips_pos = ragdoll_system.get_hips_world_position()
		_ragdoll_has_prev_hips = true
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
	_enter_force_suspension(grabber, false)


## Enters a bare-handed physical VR grapple (zero ForceGripAura, zero zero-G spin, no duplicate wall-slam).
func enter_physical_grapple(holder: Node3D) -> void:
	if is_peaceful_npc or is_dead:
		return
	is_force_held = false
	is_force_grabbed = true
	_enter_force_suspension(holder, true)


func exit_force_grab(throw_vel: Vector3 = Vector3.ZERO) -> void:
	if not is_force_grabbed:
		return
	is_force_grabbed = false
	_release_from_force(throw_vel, false)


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
	_release_from_force(throw_vel, true)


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
	_domino_hit_ids.clear()
	_ragdoll_has_prev_hips = false
	_dead_wall_splat_done = false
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
			_ragdoll_prev_hips_pos = ragdoll_system.get_hips_world_position()
			_ragdoll_has_prev_hips = true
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
	_is_physical_grapple = false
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


func _enter_force_suspension(holder: Node3D, is_physical: bool = false) -> void:
	_is_physical_grapple = is_physical and not is_force_held
	if is_ragdoll_active():
		ragdoll_system.stop_ragdoll_with_blend(0.18)
		_reset_visual_root_pose(0.0, true)
	if collision_layer == 0:
		collision_layer = LAYER_CHARACTER
		collision_mask = CHARACTER_COLLISION_MASK
	force_holder = holder
	thrower = holder
	_force_has_target = false
	force_target_velocity = Vector3.ZERO
	_thrown_timer = 0.0
	stun_timer = 0.0
	is_sprinting = false
	is_defending = false
	velocity = (velocity * 0.20) if _is_physical_grapple else (velocity * 0.25 + Vector3.UP * 1.6)
	_force_spin_basis = Basis.IDENTITY
	_force_ang_vel = Vector3.ZERO if _is_physical_grapple else Vector3(randf_range(-0.5, 0.5), randf_range(-1.6, 1.6), randf_range(-0.5, 0.5))
	_force_prev_vel = velocity
	_force_float_time = 0.0
	_thrown_peak_y = global_position.y
	_wall_impact_taken = false
	_fall_impact_taken = false
	_throw_damage_taken = 0.0
	_dead_floor_thud_done = false
	_dead_wall_splat_done = false
	_domino_hit_ids.clear()
	_ragdoll_has_prev_hips = false
	_force_crush_progress = 0.0
	_force_crush_active = false
	_force_crush_damage_accum = 0.0
	if _is_physical_grapple:
		_release_force_aura(Vector3.ZERO)
	else:
		_attach_force_aura()
	_on_force_state_changed()
	force_state_changed.emit(is_force_grabbed, is_force_held)
	if _net_online() and multiplayer.is_server() and is_inside_tree():
		if get_simulation_peer_id() != 1:
			_server_force_authority_lock = true
		var hpath := get_path_to(holder) if (holder != null and is_instance_valid(holder) and holder.is_inside_tree()) else NodePath("")
		rpc("_rpc_apply_authoritative_force_grab", hpath, is_force_held, _is_physical_grapple)


func _release_from_force(throw_vel: Vector3, was_hold: bool = false) -> void:
	var holder := force_holder
	force_holder = null
	_is_physical_grapple = false
	_force_has_target = false
	_force_crush_progress = 0.0
	_force_crush_active = false
	_force_crush_damage_accum = 0.0
	velocity = throw_vel
	thrower = holder
	_release_force_aura(throw_vel)
	# Always ballistic after release so drops from height and throws both deal impact damage.
	_thrown_timer = THROWN_MAX_TIME
	_thrown_elapsed = 0.0
	_impact_cooldown = 0.0
	_domino_hit_ids.clear()
	_ragdoll_has_prev_hips = false
	_dead_wall_splat_done = false
	_thrown_peak_y = maxf(_thrown_peak_y, global_position.y)
	_thrown_initial_down_speed = maxf(0.0, -throw_vel.y)
	_wall_impact_taken = false
	_fall_impact_taken = false
	_throw_damage_taken = 0.0
	_dead_floor_thud_done = false
	if _net_online() and multiplayer.is_server() and is_inside_tree():
		_server_force_authority_lock = false
		rpc("_rpc_apply_authoritative_force_release", throw_vel.limit_length(38.0), was_hold)
	force_state_changed.emit(false, false)
	_on_force_state_changed()
	if throw_vel.length() >= RAGDOLL_LAUNCH_SPEED and ragdoll_system != null and is_instance_valid(ragdoll_system):
		var carry_ang := _force_ang_vel
		_reset_visual_root_pose(0.0, true)
		if ragdoll_system.start_ragdoll(throw_vel, get_chest_position(), throw_vel * 7.5, false, carry_ang):
			collision_layer = 0
			collision_mask = 0
			_ragdoll_prev_vel = throw_vel
			_ragdoll_vel_prev2 = throw_vel
			_ragdoll_prev_hips_pos = ragdoll_system.get_hips_world_position()
			_ragdoll_has_prev_hips = true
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
	if _grab_enter_timer > 0.0:
		_grab_enter_timer -= delta
		if _grab_enter_timer <= 0.0:
			_play_team_anim(PackedStringArray(["force_grabbed", "grabbed"]), 0.14)
	_thrown_peak_y = maxf(_thrown_peak_y, global_position.y)
	var response := 1.0 - exp(-FORCE_VELOCITY_RESPONSE * delta)
	if _force_has_target:
		var desired := ((force_target_position - global_position) * FORCE_SPRING_GAIN).limit_length(FORCE_MAX_SPEED)
		velocity = velocity.lerp(desired, response)
	else:
		velocity = velocity.lerp(force_target_velocity, response)
	var pre_vel := velocity
	move_and_slide()

	# Direct wall slam while still holding the enemy in Force Grip (physical grapples own their own wall slam).
	if not _is_physical_grapple and _impact_cooldown <= 0.0:
		var valid_holder: Node = force_holder if (force_holder != null and is_instance_valid(force_holder)) else null
		for i in get_slide_collision_count():
			var col := get_slide_collision(i)
			if col == null:
				continue
			var n := col.get_normal()
			var into := pre_vel.dot(-n)
			if into < FORCE_GRAB_SLAM_SPEED:
				continue
			var raw_slam_dmg := max_health if into >= 10.5 else clampf((into - 3.5) * 14.5, 25.0, max_health)
			var slam_cap := TROOPER_FORCE_THROW_CRACKED_MAX_DAMAGE if armor_cracked else TROOPER_FORCE_THROW_MAX_DAMAGE
			var slam_dmg := minf(raw_slam_dmg, slam_cap) if team == "trooper" else raw_slam_dmg
			var pos := col.get_position()
			_impact_cooldown = 0.25
			var col_obj: Variant = col.get_collider()
			var other: CharacterBase = col_obj as CharacterBase if is_instance_valid(col_obj) else null
			if other != null and (valid_holder == null or other != valid_holder) and not other.is_dead:
				other.set_pending_damage_kind("force")
				other.apply_damage(slam_dmg * 0.65, valid_holder, pos, pre_vel * 0.45)
			elif is_instance_valid(col_obj) and col_obj is PhysicsProp:
				var hit_prop := col_obj as PhysicsProp
				if hit_prop.is_explosive and not hit_prop.is_exploded and into >= 7.0 and hit_prop.has_method("detonate_power_cell"):
					hit_prop.thrower = valid_holder
					hit_prop.call("detonate_power_cell", hit_prop.global_position, valid_holder)
				elif hit_prop.destructible and not hit_prop.is_shattered and hit_prop.has_method("take_prop_damage"):
					hit_prop.thrower = valid_holder
					hit_prop.call("take_prop_damage", slam_dmg, pos, pre_vel * 0.65)
			VfxManager.spawn_wall_splat_burst(pos, n, into)
			AudioManager.play_sfx_3d("force_wall_splat", pos, clampf(lerpf(-6.5, -0.5, (into - 5.5) / 14.0), -6.5, -0.5))
			_trigger_thrower_impact_feedback(into, false)
			add_force_spin_impulse(Vector3(n.z * 4.0, randf_range(-3.0, 3.0), -n.x * 4.0))
			thrown_impact.emit(into, slam_dmg)
			set_pending_damage_kind("force")
			apply_damage(slam_dmg, valid_holder, pos, n * into * 0.35)
			if is_dead:
				return
			break

	# Stream authoritative grabbed pose from server to client-owned victims so client movement never fights the grab.
	if _net_online() and multiplayer.is_server() and _server_force_authority_lock and is_inside_tree():
		_net_force_auth_pose_cd -= delta
		if _net_force_auth_pose_cd <= 0.0:
			_net_force_auth_pose_cd = NET_SEND_INTERVAL
			rpc("_rpc_apply_authoritative_force_pose", global_position, velocity)

	if _is_physical_grapple:
		_force_ang_vel = Vector3.ZERO
		_reset_visual_root_pose(delta)
		_force_prev_vel = velocity
		return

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
		var crush_jitter := Vector3.ZERO
		if _force_crush_active and _force_crush_progress > 0.04:
			var j_amp := 0.024 * _force_crush_progress
			crush_jitter = Vector3(
				sin(_force_float_time * 68.0),
				cos(_force_float_time * 54.0) * 0.6,
				sin(_force_float_time * 79.0 + 1.3)
			) * j_amp
		visual_root.position = FORCE_SPIN_PIVOT - (_force_spin_basis * FORCE_SPIN_PIVOT) + crush_jitter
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
		if ragdoll_system.start_ragdoll(velocity, get_chest_position(), velocity * 6.0, false, carry_ang):
			collision_layer = 0
			collision_mask = 0
			_ragdoll_prev_vel = velocity
			_ragdoll_vel_prev2 = velocity
			_ragdoll_prev_hips_pos = ragdoll_system.get_hips_world_position()
			_ragdoll_has_prev_hips = true
			_ragdoll_settle_time = 0.0
			return
	var pre_vel := velocity
	var pre_chest := get_chest_position()
	if not _ragdoll_has_prev_hips:
		_ragdoll_prev_hips_pos = pre_chest
		_ragdoll_has_prev_hips = true
	move_and_slide()
	_check_ragdoll_domino_bowling(get_chest_position(), pre_vel)
	_ragdoll_prev_hips_pos = get_chest_position()
	_check_thrown_impacts(pre_vel)
	if is_dead:
		return
	var h_speed := Vector2(velocity.x, velocity.z).length()
	if (is_on_floor() and h_speed < THROWN_RECOVER_SPEED and _thrown_elapsed > 0.25) or _thrown_timer <= 0.0:
		_thrown_timer = 0.0
		_current_anim = ""
		thrower = null
		stun_timer = THROWN_RECOVER_STUN
		_play_team_anim(PackedStringArray(["getup_back", "getup_front", "getup", "jump_land", "land"]), 0.12, true)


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
	var wall_hit: Dictionary = {}
	var is_pure_floor_hit := false
	if is_inside_tree():
		var world := get_world_3d()
		if world != null and world.direct_space_state != null:
			var space := world.direct_space_state
			var fq := PhysicsRayQueryParameters3D.create(hips_pos, hips_pos + Vector3.DOWN * 0.95, LAYER_WORLD | LAYER_PROP, [get_rid()])
			floor_hit = space.intersect_ray(fq)
			if not floor_hit.is_empty() and horiz_dv1 < 3.0 and absf(_ragdoll_prev_vel.y - cur_vel.y) > 4.0:
				is_pure_floor_hit = true
			if pre_speed >= THROWN_LETHAL_SPEED and dv1 >= 3.5:
				var probe_dir := _ragdoll_prev_vel.normalized() if pre_speed > 0.01 else Vector3.FORWARD
				var wq := PhysicsRayQueryParameters3D.create(hips_pos - probe_dir * 0.15, hips_pos + probe_dir * 1.15, LAYER_WORLD | LAYER_PROP, [get_rid()])
				var whit := space.intersect_ray(wq)
				if not whit.is_empty():
					wall_hit = whit
					if float((whit["normal"] as Vector3).y) <= 0.65:
						is_pure_floor_hit = false

	# Wall / pillar / ceiling slam damage (100% lethal at >= FORCE_THROW_WALL_LETHAL_SPEED; 1-hit kill if armor_cracked!).
	var wall_trigger := (horiz_prev1 >= THROWN_LETHAL_SPEED and horiz_dv1 >= 4.2) \
		or (horiz_prev2 >= THROWN_LETHAL_SPEED and horiz_dv2 >= 5.5) \
		or (pre_speed >= THROWN_LETHAL_SPEED and dv1 >= 5.0 and not is_pure_floor_hit)
	if _impact_cooldown <= 0.0 and wall_trigger:
		var impact := maxf(maxf(dv1, dv2 * 0.9), maxf(pre_speed, pre_speed2) * 0.92)
		var raw_dmg := max_health if impact >= FORCE_THROW_WALL_LETHAL_SPEED else clampf((impact - THROWN_DAMAGE_BASE_SPEED) * THROWN_DAMAGE_PER_MPS, 25.0, max_health)
		var dmg := _cap_force_throw_damage(raw_dmg)
		_wall_impact_taken = true
		_impact_cooldown = 0.22
		var hit_pos: Vector3 = (wall_hit["position"] as Vector3) if not wall_hit.is_empty() else hips_pos
		var hit_normal: Vector3 = (wall_hit["normal"] as Vector3) if not wall_hit.is_empty() else (-_ragdoll_prev_vel.normalized() if pre_speed > 0.01 else Vector3.UP)
		if dmg > 0.0:
			VfxManager.spawn_wall_splat_burst(hit_pos, hit_normal, impact)
			AudioManager.play_sfx_3d("force_wall_splat", hit_pos, clampf(lerpf(-7.0, -0.5, (impact - 6.0) / 16.0), -7.0, -0.5))
			if ragdoll_system != null and is_instance_valid(ragdoll_system) and ragdoll_system.has_method("apply_wall_splat_response"):
				ragdoll_system.call("apply_wall_splat_response", hit_normal, impact)
			_trigger_thrower_impact_feedback(impact, false)
			thrown_impact.emit(impact, dmg)
			set_pending_damage_kind("force")
			apply_damage(dmg, thrower, hit_pos, Vector3.ZERO)
		if is_dead:
			_ragdoll_prev_hips_pos = hips_pos
			_ragdoll_has_prev_hips = true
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
			var fnrm: Vector3 = floor_hit.get("normal", Vector3.UP) as Vector3
			_fall_impact_taken = true
			if fall_dmg > 0.0:
				var slam_spd := maxf(down_spd, sqrt(2.0 * _gravity * drop_h))
				if active_down_slam or slam_spd >= 9.0:
					VfxManager.spawn_wall_splat_burst(fpos, fnrm, slam_spd)
				else:
					VfxManager.spawn_spark_burst(fpos + Vector3.UP * 0.08, Color(0.72, 0.66, 0.58), 12, fnrm, 52.0)
				AudioManager.play_sfx_3d("force_wall_splat", fpos, -1.5 if active_down_slam else -3.5)
				if ragdoll_system != null and is_instance_valid(ragdoll_system) and ragdoll_system.has_method("apply_wall_splat_response"):
					ragdoll_system.call("apply_wall_splat_response", fnrm, slam_spd)
				_trigger_thrower_impact_feedback(slam_spd, false)
				thrown_impact.emit(slam_spd, fall_dmg)
				if not is_dead:
					set_pending_damage_kind("force")
					apply_damage(fall_dmg, thrower, fpos, Vector3.ZERO)
			if is_dead:
				_ragdoll_prev_hips_pos = hips_pos
				_ragdoll_has_prev_hips = true
				_ragdoll_vel_prev2 = _ragdoll_prev_vel
				_ragdoll_prev_vel = cur_vel
				return

	# Swept multi-pin domino bowling & explosive prop chain-detonation (zero tunneling, zero single-pin break!).
	_check_ragdoll_domino_bowling(hips_pos, cur_vel)
	var cur_speed := cur_vel.length()

	_ragdoll_prev_hips_pos = hips_pos
	_ragdoll_has_prev_hips = true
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
		var ground_orient := _sample_ragdoll_ground_orientation()
		var face_down: bool = bool(ground_orient.get("face_down", false))
		var aligned_yaw: float = float(ground_orient.get("yaw", rotation.y))
		global_position = stand_pos
		rotation.y = aligned_yaw
		velocity = Vector3.ZERO
		collision_layer = LAYER_CHARACTER
		collision_mask = CHARACTER_COLLISION_MASK
		ragdoll_system.stop_ragdoll_with_blend(0.35)
		_reset_visual_root_pose(0.0, true)
		_thrown_timer = 0.0
		_current_anim = ""
		_ragdoll_settle_time = 0.0
		thrower = null
		var getup_primary := "getup_front" if face_down else "getup_back"
		var getup_chosen := _play_team_anim(PackedStringArray([getup_primary, "getup", "jump_land", "land"]), 0.12, true)
		var getup_dur := float(get_clip_metadata(getup_chosen).get("duration_sec", THROWN_RECOVER_STUN)) if getup_chosen != "" else THROWN_RECOVER_STUN
		stun_timer = maxf(THROWN_RECOVER_STUN, minf(getup_dur * 0.85, 1.05))


## Samples live ragdoll Hips bone orientation to classify prone (`face_down`) vs supine and align standing yaw.
func _sample_ragdoll_ground_orientation() -> Dictionary:
	var face_down := false
	var yaw := rotation.y
	if ragdoll_system != null and is_instance_valid(ragdoll_system) and ragdoll_system.has_method("is_face_down"):
		face_down = ragdoll_system.call("is_face_down") == true
	if skeleton != null and is_instance_valid(skeleton):
		var hips_idx := skeleton.find_bone("Hips")
		if hips_idx >= 0:
			var hips_world_b := (skeleton.global_transform.basis * skeleton.get_bone_global_pose(hips_idx).basis).orthonormalized()
			# Canonical skeleton space: +Z = belly/front, +Y = headward along spine
			face_down = hips_world_b.z.y < 0.0
			var spine_flat := Vector3(hips_world_b.y.x, 0.0, hips_world_b.y.z)
			if spine_flat.length_squared() > 0.02:
				# Prone stands up facing headward (+spine_flat); supine rolls up facing feetward (-spine_flat).
				var stand_fwd := (spine_flat if face_down else -spine_flat).normalized()
				yaw = atan2(-stand_fwd.x, -stand_fwd.z)
	return {"face_down": face_down, "yaw": yaw}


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


## Caps cumulative impact damage from a single Force throw on Clone Troopers so a healthy uncracked 100 HP
## Trooper survives 1 full Force throw (~45 HP remaining) and falls cleanly on the 2nd Force throw,
## while a Force-Crushed (`armor_cracked == true`) Trooper is a crisp 1-combo Wall Slam kill!
func _cap_force_throw_damage(raw_dmg: float) -> float:
	if team != "trooper":
		return raw_dmg
	var cap: float = TROOPER_FORCE_THROW_CRACKED_MAX_DAMAGE if armor_cracked else TROOPER_FORCE_THROW_MAX_DAMAGE
	var budget := maxf(0.0, cap - _throw_damage_taken)
	var applied := minf(raw_dmg, budget)
	_throw_damage_taken += applied
	return applied


## Routes wall-splat / domino bowling impact shake & deep sub-bass VR haptics to the THROWER (never a dead victim's null camera!).
func _trigger_thrower_impact_feedback(impact_speed: float, is_multi_pin: bool = false) -> void:
	var src_node: Node = thrower if (thrower != null and is_instance_valid(thrower)) else force_holder
	var thrower_char := src_node as CharacterBase
	if thrower_char != null and is_instance_valid(thrower_char):
		var h_rig_v: Variant = thrower_char.get("vr_rig") if "vr_rig" in thrower_char else null
		var is_vr_thrower := (h_rig_v is Node3D and is_instance_valid(h_rig_v) and XRManager.is_vr_active())
		if is_vr_thrower:
			var off_hand := str((h_rig_v as Node3D).call("get_off_hand_name")) if (h_rig_v as Node3D).has_method("get_off_hand_name") else "left"
			var peak_amp := clampf(impact_speed / 19.0, 0.48, 1.0)
			XRManager.play_haptic_pattern(off_hand, [
				{"amp_start": peak_amp, "amp_end": peak_amp * 0.45, "freq_start": 62.0, "freq_end": 48.0, "duration": 0.11},
				{"amp_start": peak_amp * 0.38, "amp_end": 0.0, "freq_start": 50.0, "freq_end": 44.0, "duration": 0.07},
			], 2)
		else:
			if thrower_char.camera_rig != null and is_instance_valid(thrower_char.camera_rig):
				thrower_char.camera_rig.add_shake(clampf(impact_speed / 24.0, 0.28, 0.65))
			if is_multi_pin and thrower_char.is_player_controlled and thrower_char.is_locally_simulated():
				thrower_char.trigger_hitstop(0.025)
	if not is_dead and is_player_controlled and camera_rig != null and is_instance_valid(camera_rig) and not XRManager.is_vr_active():
		camera_rig.add_shake(clampf(impact_speed / 22.0, 0.30, 0.55))


## Swept segment multi-pin domino bowling & PhysicsProp knockover / chain-detonation
## (shared by living, pre-ragdoll, and dead flying characters).
func _check_ragdoll_domino_bowling(hips_pos: Vector3, cur_vel: Vector3) -> void:
	var cur_speed := cur_vel.length()
	if cur_speed < RAGDOLL_BOWLING_MIN_SPEED or _thrown_elapsed >= THROWN_MAX_TIME or not is_inside_tree():
		return
	var seg_from := _ragdoll_prev_hips_pos if _ragdoll_has_prev_hips else hips_pos
	var seg_to := hips_pos
	var seg := seg_to - seg_from
	var seg_len_sq := seg.length_squared()
	var cur_dir := cur_vel / maxf(cur_speed, 0.001)
	var impact_dmg := clampf((cur_speed - 3.0) * 11.5, 16.0, max_health)

	var valid_thrower: Node = thrower if (thrower != null and is_instance_valid(thrower)) else null
	if thrower != null and valid_thrower == null:
		thrower = null
	var thrower_char: CharacterBase = valid_thrower as CharacterBase

	# 1. Swept multi-pin character bowling (zero break, per-throw _domino_hit_ids so pins #2..#4 are never skipped!).
	var struck_any := false
	for raw_n: Variant in get_tree().get_nodes_in_group("character"):
		if not is_instance_valid(raw_n):
			continue
		var other := raw_n as CharacterBase
		if other == null or other == self or (valid_thrower != null and other == valid_thrower) or other.is_dead:
			continue
		if thrower_char != null and thrower_char.team == other.team:
			continue
		var oid: int = other.get_instance_id()
		if _domino_hit_ids.has(oid):
			continue
		var chest_p := other.get_chest_position()
		var t_seg := clampf((chest_p - seg_from).dot(seg) / seg_len_sq, 0.0, 1.0) if seg_len_sq > 0.0001 else 1.0
		var closest_pt := seg_from + seg * t_seg
		var horiz_dist := Vector2(chest_p.x - closest_pt.x, chest_p.z - closest_pt.z).length()
		var vert_dist := absf(chest_p.y - closest_pt.y)
		if horiz_dist <= BASE_RAGDOLL_BOWLING_RADIUS and vert_dist <= 1.30:
			_domino_hit_ids[oid] = true
			struck_any = true
			var cs_v: Variant = other.get("cover_system") if ("cover_system" in other) else null
			if is_instance_valid(cs_v) and cs_v is Object and cs_v.get("in_cover") == true and cs_v.has_method("exit_cover"):
				cs_v.call("exit_cover", "knocked_down")
			var lat := Vector3(chest_p.x - closest_pt.x, 0.0, chest_p.z - closest_pt.z)
			var lat_dir := lat.normalized() if lat.length_squared() > 0.0004 else Vector3.UP.cross(cur_dir).normalized()
			var launch_dir := (cur_dir * 0.74 + lat_dir * 0.26).normalized()
			var pin_speed := maxf(cur_speed * 0.72, RAGDOLL_LAUNCH_SPEED + 1.4)
			var pin_vel := launch_dir * pin_speed + Vector3.UP * 2.6
			var pin_dmg := minf(impact_dmg, TROOPER_FORCE_THROW_CRACKED_MAX_DAMAGE if other.armor_cracked else TROOPER_FORCE_THROW_MAX_DAMAGE) if other.team == "trooper" else impact_dmg
			other.set_pending_damage_kind("force")
			other.apply_damage(pin_dmg, valid_thrower, closest_pt, Vector3.ZERO)
			if not other.is_dead:
				other.apply_force_impulse(pin_vel, valid_thrower)
			elif other.is_ragdoll_active():
				other.ragdoll_system.apply_ragdoll_impulse(pin_vel * 16.0, closest_pt)
			if ragdoll_system != null and is_instance_valid(ragdoll_system) and ragdoll_system.has_method("apply_bowling_recoil"):
				ragdoll_system.call("apply_bowling_recoil", -cur_dir * 32.0, Vector3.UP.cross(cur_dir) * 3.2)
			VfxManager.spawn_surface_shockwave(closest_pt, cur_dir, 1.55, Color(0.65, 0.88, 1.0))
			VfxManager.spawn_spark_burst(closest_pt, Color(0.92, 0.94, 1.0), 14, -cur_dir, 58.0)
			AudioManager.play_sfx_3d("force_wall_splat", closest_pt, -3.5)
	if struck_any:
		_trigger_thrower_impact_feedback(cur_speed, _domino_hit_ids.size() >= 2)

	# 2. Swept PhysicsProp knockover, shatter & explosive chain-detonation (uses horizontal + prop-center overlap!).
	var knocked_prop_any := false
	for raw_pn: Variant in get_tree().get_nodes_in_group("physics_prop"):
		if not is_instance_valid(raw_pn):
			continue
		var prop := raw_pn as PhysicsProp
		if prop == null or prop.is_shattered or prop.is_exploded:
			continue
		var pid: int = prop.get_instance_id()
		if _domino_hit_ids.has(pid):
			continue
		var ppos := prop.global_position
		var prop_center := ppos + Vector3.UP * 0.55
		var t_p := clampf((prop_center - seg_from).dot(seg) / seg_len_sq, 0.0, 1.0) if seg_len_sq > 0.0001 else 1.0
		var closest_p := seg_from + seg * t_p
		var h_dist := Vector2(prop_center.x - closest_p.x, prop_center.z - closest_p.z).length()
		var v_dist := absf(prop_center.y - closest_p.y)
		if h_dist <= RAGDOLL_PROP_KNOCK_RADIUS and v_dist <= 1.30:
			_domino_hit_ids[pid] = true
			knocked_prop_any = true
			if prop.is_explosive and cur_speed >= 6.5 and prop.has_method("detonate_power_cell"):
				prop.thrower = valid_thrower
				prop.call("detonate_power_cell", prop_center, valid_thrower)
			else:
				if prop.destructible and cur_speed >= 8.5 and prop.has_method("take_prop_damage"):
					prop.thrower = valid_thrower
					prop.call("take_prop_damage", clampf(cur_speed * 4.2, 28.0, 95.0), closest_p, cur_vel * 0.58)
				if is_instance_valid(prop) and not prop.is_shattered and not prop.is_exploded and prop.has_method("knock_over_by_impact"):
					prop.call("knock_over_by_impact", cur_vel, closest_p, valid_thrower)
	if knocked_prop_any and ragdoll_system != null and is_instance_valid(ragdoll_system) and ragdoll_system.has_method("apply_bowling_recoil"):
		ragdoll_system.call("apply_bowling_recoil", -cur_dir * 20.0, Vector3.UP.cross(cur_dir) * 2.4)


func _check_thrown_impacts(pre_vel: Vector3) -> void:
	var valid_thrower: Node = thrower if (thrower != null and is_instance_valid(thrower)) else null
	if thrower != null and valid_thrower == null:
		thrower = null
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
				var slam_spd := maxf(into, sqrt(2.0 * _gravity * drop_h))
				VfxManager.spawn_wall_splat_burst(pos, n, slam_spd)
				AudioManager.play_sfx_3d("force_wall_splat", pos, -3.0)
				_trigger_thrower_impact_feedback(slam_spd, false)
				thrown_impact.emit(slam_spd, fall_dmg)
				set_pending_damage_kind("force")
				apply_damage(fall_dmg, valid_thrower, pos, Vector3.ZERO)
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
		var col_obj: Variant = col.get_collider()
		var other: CharacterBase = col_obj as CharacterBase if is_instance_valid(col_obj) else null
		if other != null and (valid_thrower == null or other != valid_thrower) and not other.is_dead:
			var oid2: int = other.get_instance_id()
			if not _domino_hit_ids.has(oid2):
				_domino_hit_ids[oid2] = true
				var cs_v2: Variant = other.get("cover_system") if ("cover_system" in other) else null
				if is_instance_valid(cs_v2) and cs_v2 is Object and cs_v2.get("in_cover") == true and cs_v2.has_method("exit_cover"):
					cs_v2.call("exit_cover", "knocked_down")
				other.set_pending_damage_kind("force")
				var domino_dmg := minf(raw_dmg * 0.55, TROOPER_FORCE_THROW_MAX_DAMAGE) if other.team == "trooper" else raw_dmg * 0.75
				other.apply_damage(domino_dmg, valid_thrower, pos, Vector3.ZERO)
				var knock_dir := pre_vel.normalized() if speed > 0.01 else Vector3.FORWARD
				var knock_vel := knock_dir * maxf(speed * 0.72, RAGDOLL_LAUNCH_SPEED + 1.2) + Vector3.UP * 2.4
				if not other.is_dead:
					other.apply_force_impulse(knock_vel, valid_thrower)
		elif is_instance_valid(col_obj) and col_obj is PhysicsProp:
			var hit_prop := col_obj as PhysicsProp
			var pid2: int = hit_prop.get_instance_id()
			if not _domino_hit_ids.has(pid2):
				_domino_hit_ids[pid2] = true
				if hit_prop.is_explosive and not hit_prop.is_exploded and impact >= 6.5 and hit_prop.has_method("detonate_power_cell"):
					hit_prop.thrower = valid_thrower
					hit_prop.call("detonate_power_cell", hit_prop.global_position, valid_thrower)
				else:
					if hit_prop.destructible and not hit_prop.is_shattered and impact >= 8.5 and hit_prop.has_method("take_prop_damage"):
						hit_prop.thrower = valid_thrower
						hit_prop.call("take_prop_damage", raw_dmg, pos, pre_vel * 0.60)
					if is_instance_valid(hit_prop) and not hit_prop.is_shattered and not hit_prop.is_exploded and hit_prop.has_method("knock_over_by_impact"):
						hit_prop.call("knock_over_by_impact", pre_vel, pos, valid_thrower)
		if dmg > 0.0:
			VfxManager.spawn_wall_splat_burst(pos, n, impact)
			AudioManager.play_sfx_3d("force_wall_splat", pos, clampf(lerpf(-7.0, -0.5, (impact - 6.0) / 16.0), -7.0, -0.5))
			_trigger_thrower_impact_feedback(impact, false)
			thrown_impact.emit(impact, dmg)
			set_pending_damage_kind("force")
			apply_damage(dmg, valid_thrower, pos, Vector3.ZERO)
		return


func _process_dead(delta: float) -> void:
	if is_ragdoll_active():
		_thrown_elapsed += delta
		var hips_pos := ragdoll_system.get_hips_world_position()
		var cur_vel := ragdoll_system.get_hips_linear_velocity()
		# Swept domino bowling & explosive prop chain-detonation also run on lethally hurled corpses!
		_check_ragdoll_domino_bowling(hips_pos, cur_vel)
		# Wall-splat payoff on flying dead ragdolls (e.g. Force Crush / lethal push hurled into a pillar).
		if not _dead_wall_splat_done and _thrown_elapsed < THROWN_MAX_TIME:
			var pre_spd := _ragdoll_prev_vel.length()
			var horiz_prev := Vector2(_ragdoll_prev_vel.x, _ragdoll_prev_vel.z).length()
			var horiz_dv := Vector2(_ragdoll_prev_vel.x - cur_vel.x, _ragdoll_prev_vel.z - cur_vel.z).length()
			if horiz_prev >= THROWN_LETHAL_SPEED and horiz_dv >= 4.2:
				_dead_wall_splat_done = true
				var hit_pos := hips_pos
				var hit_nrm := (-_ragdoll_prev_vel.normalized()) if pre_spd > 0.01 else Vector3.UP
				if is_inside_tree():
					var world := get_world_3d()
					if world != null and world.direct_space_state != null and pre_spd > 0.01:
						var pdir := _ragdoll_prev_vel / pre_spd
						var wq := PhysicsRayQueryParameters3D.create(hips_pos - pdir * 0.15, hips_pos + pdir * 1.15, LAYER_WORLD | LAYER_PROP, [get_rid()])
						var whit := world.direct_space_state.intersect_ray(wq)
						if not whit.is_empty():
							hit_pos = whit["position"] as Vector3
							hit_nrm = whit["normal"] as Vector3
				VfxManager.spawn_wall_splat_burst(hit_pos, hit_nrm, pre_spd)
				AudioManager.play_sfx_3d("force_wall_splat", hit_pos, clampf(lerpf(-6.5, -0.5, (pre_spd - 6.0) / 16.0), -6.5, -0.5))
				if ragdoll_system.has_method("apply_wall_splat_response"):
					ragdoll_system.call("apply_wall_splat_response", hit_nrm, pre_spd)
				_trigger_thrower_impact_feedback(pre_spd, false)
		if not _dead_floor_thud_done and _ragdoll_prev_vel.y < -5.5 and absf(cur_vel.y) < 1.5:
			_dead_floor_thud_done = true
			AudioManager.play_sfx_3d("force_wall_splat", hips_pos, -4.5)
			VfxManager.spawn_spark_burst(hips_pos + Vector3.DOWN * 0.25, Color(0.72, 0.66, 0.58), 10, Vector3.UP, 55.0)
		_ragdoll_prev_hips_pos = hips_pos
		_ragdoll_has_prev_hips = true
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
	_tick_base_combat_meters(delta)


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
		"posture": posture,
		"max_posture": max_posture,
		"posture_ratio": get_posture_ratio(),
		"guard_broken": is_guard_broken,
		"armor": armor,
		"max_armor": max_armor,
		"armor_ratio": get_armor_ratio(),
		"armor_cracked": armor_cracked,
		"suppression": suppression,
		"stagger_tier": stagger_tier,
		"unblockable": is_unblockable_attacking,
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
	if multiplayer.is_server() and _server_force_authority_lock:
		return true
	if not multiplayer.is_server() and _authoritative_force_remote_lock:
		return false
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
	if is_guard_broken:
		flags |= NET_FLAG_GUARD_BROKEN
	if suppression >= 25.0:
		flags |= NET_FLAG_SUPPRESSED
	if is_unblockable_attacking:
		flags |= NET_FLAG_UNBLOCKABLE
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
	var sender_id := multiplayer.get_remote_sender_id()
	if sender_id != get_simulation_peer_id():
		# Allow server authoritative override packets while server owns Force suspension.
		if not (sender_id == 1 and _authoritative_force_remote_lock):
			return
	# When the server currently owns Force Grab authority over a client-owned character,
	# ignore stale client movement packets so they never rubberband or clear the grab!
	if multiplayer.is_server() and _server_force_authority_lock and sender_id != 1:
		return
	_net_has_state = true
	_net_pos = pos
	_net_yaw = yaw
	_net_vel = vel
	is_crouching = (flags & NET_FLAG_CROUCH) != 0
	is_sprinting = (flags & NET_FLAG_SPRINT) != 0
	is_defending = (flags & NET_FLAG_DEFEND) != 0
	if not _authoritative_force_remote_lock:
		is_force_grabbed = (flags & NET_FLAG_GRABBED) != 0
		is_force_held = (flags & NET_FLAG_HELD) != 0
	is_guard_broken = (flags & NET_FLAG_GUARD_BROKEN) != 0
	is_unblockable_attacking = (flags & NET_FLAG_UNBLOCKABLE) != 0
	if (flags & NET_FLAG_SUPPRESSED) != 0 and suppression < 25.0:
		suppression = 30.0
	if (flags & NET_FLAG_VR_PLAYER) != 0:
		is_remote_vr_player = true
	_apply_remote_net_state(flags, aim_dir)
	if anim_name != "" and (anim_name != _current_anim or anim_seq != _net_last_anim_seq):
		var restarted := (anim_seq != _net_last_anim_seq and anim_name == _current_anim)
		_net_last_anim_seq = anim_seq
		_apply_remote_replicated_anim(anim_name, restarted)


func _is_locomotion_blendspace_clip(clip_name: String) -> bool:
	var low := clip_name.to_lower()
	if low.contains("crouch") or low.contains("cover") or low.contains("force_") or low.contains("jump") or low.contains("fall"):
		return false
	return low.ends_with("_idle") or low.ends_with("_idle_ready") or low.ends_with("_idle_rifle") \
		or low.ends_with("_guard_idle") or low.ends_with("_aim_idle") \
		or low.ends_with("_walk") or low.ends_with("_walk_guard") or low.ends_with("_walk_back") \
		or low.ends_with("_run") or low.ends_with("_sprint") \
		or low.ends_with("_strafe_l") or low.ends_with("_strafe_r")


func _apply_remote_replicated_anim(anim_name: String, restarted: bool) -> void:
	if not has_animation_tree():
		play_anim(anim_name, 0.12, restarted)
		return
	var in_cov_flag: bool = ("in_cover" in self) and (get("in_cover") == true)
	if _is_locomotion_blendspace_clip(anim_name) and not is_dead and not is_crouching and not is_force_grabbed and not is_force_held and not in_cov_flag:
		# Locomotion clips are driven smoothly by LocomotionBS2D from _net_vel instead of full-body play_anim!
		_anim_tree_action_target = 0.0
		_current_anim = anim_name
		_net_anim = anim_name
		return
	if anim_name.to_lower().contains("deflect"):
		play_upper_oneshot(anim_name, 0.05, 0.12, 1.0)
		return
	if bool(get_clip_metadata(anim_name).get("is_additive", false)):
		play_additive_anim(anim_name, 0.85, 0.14)
		return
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
	# Keep PistolStanceModifier (weapon clearance/aim) and RobeClothModifier (bell-sleeve/coat cloth)
	# AFTER VRAvatarIKModifier on skeleton so remote VR avatars track arms & sleeves cleanly.
	var pistol_mods: Array[Node] = []
	var cloth_mods: Array[Node] = []
	for ch in skeleton.get_children():
		if ch == _vr_avatar_ik or not is_instance_valid(ch):
			continue
		if ch is RobeClothModifier:
			cloth_mods.append(ch)
		elif ch is SkeletonModifier3D and (String(ch.name) == "PistolStanceModifier" or String(ch.name).contains("PistolStance")):
			pistol_mods.append(ch)
	for pm in pistol_mods:
		skeleton.move_child(pm, skeleton.get_child_count() - 1)
	for cm in cloth_mods:
		skeleton.move_child(cm, skeleton.get_child_count() - 1)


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


func request_network_force_grab(holder: Node3D, is_hold: bool, is_physical: bool = false) -> void:
	if not _net_online() or multiplayer.is_server() or not is_inside_tree() or holder == null or not is_instance_valid(holder) or not holder.is_inside_tree():
		return
	var eff_physical: bool = is_physical or (_is_physical_grapple and not is_hold)
	rpc_id(1, "_rpc_request_force_grab", get_path_to(holder), is_hold, eff_physical)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_request_force_grab(holder_path: NodePath, is_hold: bool, is_physical: bool = false) -> void:
	if not multiplayer.is_server() or holder_path.is_empty():
		return
	var holder := get_node_or_null(holder_path) as CharacterBase
	if holder == null or holder.get_simulation_peer_id() != multiplayer.get_remote_sender_id():
		return
	if is_hold:
		enter_force_hold(holder)
	elif is_physical:
		enter_physical_grapple(holder)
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
	var holder: CharacterBase = force_holder as CharacterBase if is_instance_valid(force_holder) else null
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
	var holder: CharacterBase = force_holder as CharacterBase if is_instance_valid(force_holder) else null
	if holder == null or holder.get_simulation_peer_id() != multiplayer.get_remote_sender_id():
		return
	add_force_spin_impulse(ang_impulse.limit_length(8.0))


@rpc("any_peer", "call_remote", "reliable")
func _rpc_request_force_release(throw_vel: Vector3, is_hold: bool) -> void:
	if not multiplayer.is_server():
		return
	var holder: CharacterBase = force_holder as CharacterBase if is_instance_valid(force_holder) else null
	if holder == null or holder.get_simulation_peer_id() != multiplayer.get_remote_sender_id():
		return
	if is_hold:
		exit_force_hold(throw_vel)
	else:
		exit_force_grab(throw_vel)


## Authoritative server -> all clients Force Grab/Hold lock so grabbing a client-owned character never fights client movement.
@rpc("any_peer", "call_remote", "reliable")
func _rpc_apply_authoritative_force_grab(holder_path: NodePath, is_hold: bool, is_physical: bool = false) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	var holder: Node3D = get_node_or_null(holder_path) as Node3D if not holder_path.is_empty() else null
	_authoritative_force_remote_lock = true
	_is_physical_grapple = is_physical and not is_hold
	is_force_held = is_hold
	is_force_grabbed = not is_hold
	force_holder = holder
	thrower = holder
	_force_has_target = false
	_thrown_timer = 0.0
	stun_timer = 0.0
	is_sprinting = false
	is_defending = false
	_net_has_state = true
	_net_pos = global_position
	_net_vel = Vector3.ZERO
	if _is_physical_grapple:
		_force_ang_vel = Vector3.ZERO
		_release_force_aura(Vector3.ZERO)
	else:
		_attach_force_aura()
	_on_force_state_changed()
	force_state_changed.emit(is_force_grabbed, is_force_held)


## Authoritative server -> all clients Force Release / Throw impulse.
@rpc("any_peer", "call_remote", "reliable")
func _rpc_apply_authoritative_force_release(throw_vel: Vector3, is_hold: bool) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	_authoritative_force_remote_lock = false
	if is_hold:
		is_force_held = false
	else:
		is_force_grabbed = false
	is_force_grabbed = false
	is_force_held = false
	_force_crush_active = false
	_force_crush_progress = 0.0
	var safe_vel := throw_vel.limit_length(38.0)
	_release_from_force(safe_vel, is_hold)


## Authoritative server -> all clients Force Crush pressure visuals & armor crack state.
@rpc("any_peer", "call_remote", "reliable")
func _rpc_apply_authoritative_force_crush(progress: float, active: bool) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	var p := clampf(progress, 0.0, 1.0)
	_force_crush_progress = p
	_force_crush_active = active and p > 0.02
	_force_crush_stale_timer = 0.25 if _force_crush_active else 0.0
	if _force_aura != null and is_instance_valid(_force_aura) and _force_aura.has_method("set_crush_ratio"):
		_force_aura.call("set_crush_ratio", p if _force_crush_active else 0.0, false)
	if _force_crush_active and p >= 0.45 and not armor_cracked:
		armor_cracked = true
		if armor > 0.0:
			armor = 0.0
			armor_changed.emit(armor, max_armor)
		VfxManager.spawn_armor_break_burst(get_chest_position(), Vector3.UP, Vector3.ZERO)
		AudioManager.play_sfx_3d("armor_plate_break", get_chest_position(), -1.5)


## Authoritative server -> clients 20 Hz suspended Force pose stream during server-locked Force Grab.
@rpc("any_peer", "call_remote", "unreliable_ordered")
func _rpc_apply_authoritative_force_pose(world_pos: Vector3, world_vel: Vector3) -> void:
	if multiplayer.get_remote_sender_id() != 1 or not _authoritative_force_remote_lock:
		return
	_net_has_state = true
	_net_pos = world_pos
	_net_vel = world_vel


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
	var attacker_char: CharacterBase = attacker as CharacterBase if is_instance_valid(attacker) else null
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
	_net_vel_smooth = _net_vel_smooth.lerp(_net_vel, 1.0 - exp(-14.0 * maxf(delta, 0.004)))
	# v2.2.0 A1: Drive remote character's locomotion BlendSpace2D directly from smoothed _net_vel!
	var in_cov_rem: bool = ("in_cover" in self) and (get("in_cover") == true)
	if has_animation_tree() and not is_dead and not is_crouching and not is_force_grabbed and not is_force_held and not in_cov_rem:
		var playing_full_action := _anim_tree_action_target > 0.5 and is_anim_playing()
		if not playing_full_action:
			var fwd := get_facing_direction()
			var right := fwd.cross(Vector3.UP).normalized()
			var hv := Vector3(_net_vel_smooth.x, 0.0, _net_vel_smooth.z)
			var local_mps := Vector2(hv.dot(right), hv.dot(fwd))
			_net_remote_loco_mps = local_mps
			var spd_scale := compute_locomotion_time_scale(local_mps)
			var upper_clip := ""
			var upper_w := 0.0
			if team == "jedi" and is_defending:
				upper_clip = _pick_first_existing_clip(["jedi_guard_idle", "jedi_walk_guard"])
				upper_w = 0.92
			elif team == "trooper" and ("is_aiming" in self) and (get("is_aiming") == true):
				upper_clip = _pick_first_existing_clip(["trooper_aim_idle"])
				upper_w = 0.88
			update_locomotion_blend_space(local_mps, spd_scale, _current_anim, upper_clip, upper_w)


## Interacts with the closest Temple Security Blast Door or Episode III Recall Beacon within 3.6 m.
func try_interact_nearest_blast_door(max_range: float = 3.6) -> bool:
	if is_dead or not is_inside_tree():
		return false
	var best: Node3D = null
	var best_d2 := max_range * max_range
	for raw_n: Variant in get_tree().get_nodes_in_group("temple_blast_door"):
		if not is_instance_valid(raw_n):
			continue
		var d := raw_n as Node3D
		if d == null or not d.has_method("interact_toggle"):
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
	for raw_bn: Variant in get_tree().get_nodes_in_group("temple_recall_beacon"):
		if not is_instance_valid(raw_bn):
			continue
		var b := raw_bn as Node3D
		if b == null or not b.has_method("toggle_beacon_signal"):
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
	for raw_cn: Variant in get_tree().get_nodes_in_group("temple_security_console"):
		if not is_instance_valid(raw_cn):
			continue
		var cnode := raw_cn as Node3D
		if cnode == null or not cnode.has_meta("tactical_system"):
			continue
		var d2 := cnode.global_position.distance_squared_to(global_position)
		if d2 <= best_c2:
			best_c2 = d2
			best_console = cnode
	if best_console != null:
		var tsys_raw: Variant = best_console.get_meta("tactical_system")
		var tsys: Node = tsys_raw as Node if is_instance_valid(tsys_raw) else null
		var cid := str(best_console.get_meta("console_id", ""))
		if tsys != null and tsys.has_method("interact_console_by_id"):
			return bool(tsys.call("interact_console_by_id", cid, self))
	# v1.31.0 I2: Interactive Holocron Shrines (Jedi Force surge / Clone sabotage)
	var best_shrine: Node3D = null
	var best_s2 := (max_range + 0.5) * (max_range + 0.5)
	for raw_sn: Variant in get_tree().get_nodes_in_group("temple_holocron_shrine"):
		if not is_instance_valid(raw_sn):
			continue
		var snode := raw_sn as Node3D
		if snode == null or not snode.has_meta("temple_holocron_shrine"):
			continue
		var d2 := snode.global_position.distance_squared_to(global_position)
		if d2 <= best_s2:
			best_s2 = d2
			best_shrine = snode
	if best_shrine != null:
		var ssys_raw: Variant = best_shrine.get_meta("temple_holocron_shrine")
		var ssys: Node = ssys_raw as Node if is_instance_valid(ssys_raw) else null
		var sid := str(best_shrine.get_meta("shrine_id", ""))
		if ssys != null and ssys.has_method("interact_shrine_by_id"):
			return bool(ssys.call("interact_shrine_by_id", sid, self))
	# v1.31.0 I4: Interactive Living Temple R2 Astromechs (Clone radar hack / Jedi calm-roll)
	var best_r2: Node3D = null
	var best_r2_d2 := (max_range + 0.4) * (max_range + 0.4)
	for raw_rn: Variant in get_tree().get_nodes_in_group("temple_astromech"):
		if not is_instance_valid(raw_rn):
			continue
		var rnode := raw_rn as Node3D
		if rnode == null or not rnode.has_meta("temple_astromech"):
			continue
		var d2 := rnode.global_position.distance_squared_to(global_position)
		if d2 <= best_r2_d2:
			best_r2_d2 = d2
			best_r2 = rnode
	if best_r2 != null:
		var rcomp_raw: Variant = best_r2.get_meta("temple_astromech")
		var rcomp: Node = rcomp_raw as Node if is_instance_valid(rcomp_raw) else null
		if rcomp != null and rcomp.has_method("interact_droid"):
			return bool(rcomp.call("interact_droid", self))
	# v1.38.0: Interactive Living Star Wars Droids (Gonk Power Recharge, MSE-6 Mouse, JN-66 Archives)
	var best_swd: Node3D = null
	var best_swd_d2 := (max_range + 0.5) * (max_range + 0.5)
	for raw_dn: Variant in get_tree().get_nodes_in_group("ambient_star_wars_droid"):
		if not is_instance_valid(raw_dn):
			continue
		var dnode := raw_dn as Node3D
		if dnode == null or not dnode.has_meta("ambient_star_wars_droid"):
			continue
		var d2 := dnode.global_position.distance_squared_to(global_position)
		if d2 <= best_swd_d2:
			best_swd_d2 = d2
			best_swd = dnode
	if best_swd != null:
		var dcomp_raw: Variant = best_swd.get_meta("ambient_star_wars_droid")
		var dcomp: Node = dcomp_raw as Node if is_instance_valid(dcomp_raw) else null
		if dcomp != null and dcomp.has_method("interact_droid"):
			return bool(dcomp.call("interact_droid", self))
	return false
