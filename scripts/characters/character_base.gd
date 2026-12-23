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
signal died(character: CharacterBase, killer: Node)
signal force_state_changed(grabbed: bool, held: bool)
signal thrown_impact(impact_speed: float, damage: float)

const LAYER_WORLD := 1
const LAYER_CHARACTER := 2
const LAYER_PROP := 4
const LAYER_PROJECTILE := 8
const CHARACTER_COLLISION_MASK := LAYER_WORLD | LAYER_CHARACTER | LAYER_PROP

const CAPSULE_RADIUS := 0.36
const CAPSULE_HEIGHT := 1.80
const EYE_HEIGHT := 1.62
const EYE_HEIGHT_CROUCH := 1.12
const AIM_ORIGIN_HEIGHT := 1.45
const AIM_ORIGIN_HEIGHT_CROUCH := 1.0
const CHEST_HEIGHT := 1.2

const THROWN_LETHAL_SPEED := 8.5
const THROWN_DAMAGE_BASE_SPEED := 6.0
const THROWN_DAMAGE_PER_MPS := 14.0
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

static var _anim_loop_flags: Dictionary = {}
static var _anim_loop_flags_loaded: bool = false

@export var team: String = "jedi"
@export var is_player_controlled: bool = false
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
var camera_rig: CameraRig
var collision_shape: CollisionShape3D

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
var _hitstop_timer: float = 0.0
var _anim_speed_before_hitstop: float = 1.0
var _current_anim: String = ""
var _skeleton_track_prefix: String = ""
var _net_send_timer: float = 0.0
var _net_has_state: bool = false
var _net_pos: Vector3 = Vector3.ZERO
var _net_vel: Vector3 = Vector3.ZERO
var _net_yaw: float = 0.0
var _net_anim: String = ""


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
		if _hitstop_timer <= 0.0:
			_end_hitstop()
		return
	if not local:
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
		_process_stunned(delta)
	else:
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


func _on_damaged(_amount: float, _attacker: Node, _hit_pos: Vector3, knockback: Vector3) -> void:
	if knockback.length() > 0.5:
		_play_team_anim(PackedStringArray(["hit_react", "hit"]), 0.06, true)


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
	var res: Resource = load(glb_path)
	if res == null:
		return false
	if res is AnimationLibrary:
		return _merge_library(res as AnimationLibrary) > 0
	var scene := res as PackedScene
	if scene == null:
		return false
	var inst: Node = scene.instantiate()
	if inst == null:
		return false
	var players: Array[AnimationPlayer] = []
	_find_animation_players(inst, players)
	var merged := 0
	for ap in players:
		merged += _merge_from_player(ap)
	inst.free()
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
	var merged := 0
	for anim_name in lib.get_animation_list():
		var src_anim := lib.get_animation(anim_name)
		if src_anim == null:
			continue
		var anim := src_anim.duplicate(true) as Animation
		_prepare_animation(anim)
		var clean := _clean_anim_name(String(anim_name))
		if clean.is_empty() or clean == "reset":
			continue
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


static func _get_anim_loop_flags() -> Dictionary:
	if _anim_loop_flags_loaded:
		return _anim_loop_flags
	_anim_loop_flags_loaded = true
	if not FileAccess.file_exists(ANIM_METADATA_PATH):
		return _anim_loop_flags
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(ANIM_METADATA_PATH))
	if parsed is Dictionary:
		var clips: Variant = (parsed as Dictionary).get("clips", null)
		if clips is Dictionary:
			for clip_name in (clips as Dictionary).keys():
				var entry: Variant = (clips as Dictionary)[clip_name]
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


## Keeps only bone transform tracks, points them at our skeleton, and strips horizontal root motion.
func _prepare_animation(anim: Animation) -> void:
	var prefix := _get_skeleton_track_prefix()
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
		if strip_root_motion and ttype == Animation.TYPE_POSITION_3D and bone == "Hips" and not anim.track_is_compressed(i):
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
		var anim := lib.get_animation(anim_name)
		if anim == null:
			continue
		for i in anim.get_track_count():
			var path: NodePath = anim.track_get_path(i)
			if path.get_subname_count() == 0:
				continue
			var bone := String(path.get_subname(path.get_subname_count() - 1))
			anim.track_set_path(i, NodePath("%s:%s" % [prefix, bone]))


func has_anim(anim_name: String) -> bool:
	return anim_player != null and anim_player.has_animation(anim_name)


## Plays `anim_name` with cross-fade. Missing clips are ignored silently (assets may still be building).
func play_anim(anim_name: String, blend: float = 0.14, force_restart: bool = false) -> void:
	_net_anim = anim_name
	if not has_anim(anim_name):
		return
	if not force_restart and _current_anim == anim_name and anim_player.is_playing():
		return
	anim_player.play(anim_name, blend)
	if force_restart:
		anim_player.seek(0.0, true)
	_current_anim = anim_name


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

func apply_damage(amount: float, attacker: Node = null, hit_pos: Vector3 = Vector3.ZERO, knockback: Vector3 = Vector3.ZERO) -> void:
	if is_dead or amount <= 0.0:
		return
	if invulnerable_timer > 0.0:
		return
	match _damage_routing(attacker):
		1:
			_forward_damage_to_server(amount, attacker, hit_pos, knockback)
			return
		2:
			return
	_apply_damage_local(amount, attacker, hit_pos, knockback)


func _apply_damage_local(amount: float, attacker: Node, hit_pos: Vector3, knockback: Vector3) -> void:
	if is_dead:
		return
	health = maxf(0.0, health - amount)
	last_attacker = attacker
	health_changed.emit(health, max_health)
	if health <= 0.0:
		if knockback.length_squared() > 0.01:
			velocity += knockback
		_die(attacker)
	else:
		if knockback.length_squared() > 0.01:
			_apply_knockback(knockback, attacker)
		_on_damaged(amount, attacker, hit_pos, knockback)
	_net_push_health()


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
	if knockback.length() >= KNOCKBACK_BALLISTIC_SPEED:
		apply_force_impulse(knockback, source)
	else:
		velocity += knockback
		stun_timer = maxf(stun_timer, 0.22)


func heal(amount: float) -> void:
	if is_dead:
		return
	health = minf(max_health, health + amount)
	health_changed.emit(health, max_health)
	_net_push_health()


func is_alive() -> bool:
	return not is_dead


func trigger_hitstop(duration: float = 0.045) -> void:
	if duration <= 0.0:
		return
	if _hitstop_timer <= 0.0 and anim_player != null:
		_anim_speed_before_hitstop = anim_player.speed_scale
		anim_player.speed_scale = 0.02
	_hitstop_timer = maxf(_hitstop_timer, duration)


func _end_hitstop() -> void:
	_hitstop_timer = 0.0
	if anim_player != null:
		anim_player.speed_scale = _anim_speed_before_hitstop if _anim_speed_before_hitstop > 0.05 else 1.0


func is_in_hitstop() -> bool:
	return _hitstop_timer > 0.0


func kill(killer: Node = null) -> void:
	if not is_dead:
		_apply_damage_local(health + 1.0, killer, global_position, Vector3.ZERO)


func _die(killer: Node) -> void:
	if is_dead:
		return
	is_dead = true
	health = 0.0
	var was_suspended := is_force_grabbed or is_force_held
	is_force_grabbed = false
	is_force_held = false
	force_holder = null
	_force_has_target = false
	is_defending = false
	is_sprinting = false
	stun_timer = 0.0
	if was_suspended:
		force_state_changed.emit(false, false)
	# Corpses keep colliding with the world only.
	collision_layer = 0
	collision_mask = LAYER_WORLD
	_end_hitstop()
	_on_death(killer)
	_register_death_with_match()
	died.emit(self, killer)
	_net_push_health()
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
		queue_free()


# ==============================================================================
# FORCE GRAB / HOLD / THROW
# ==============================================================================

func enter_force_grab(grabber: Node3D) -> void:
	if is_dead:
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
	if is_dead:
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


## Launches the character ballistically (Force Push, big knockback). Impacts above 8.5 m/s deal damage.
func apply_force_impulse(vel: Vector3, source: Node = null) -> void:
	if is_force_grabbed or is_force_held:
		is_force_grabbed = false
		is_force_held = false
		force_holder = null
		_force_has_target = false
		force_state_changed.emit(false, false)
	velocity = vel
	thrower = source
	_thrown_timer = THROWN_MAX_TIME
	_thrown_elapsed = 0.0
	_impact_cooldown = 0.05
	stun_timer = 0.0
	is_sprinting = false
	is_defending = false
	if not is_dead:
		_play_team_anim(PackedStringArray(["force_thrown", "thrown", "force_grabbed"]), 0.08, true)


func is_thrown() -> bool:
	return _thrown_timer > 0.0


func _enter_force_suspension(holder: Node3D) -> void:
	force_holder = holder
	thrower = holder
	_force_has_target = false
	force_target_velocity = Vector3.ZERO
	_thrown_timer = 0.0
	stun_timer = 0.0
	is_sprinting = false
	is_defending = false
	velocity = velocity * 0.25 + Vector3.UP * 1.6
	_on_force_state_changed()
	force_state_changed.emit(is_force_grabbed, is_force_held)


func _release_from_force(throw_vel: Vector3) -> void:
	var holder := force_holder
	force_holder = null
	_force_has_target = false
	velocity = throw_vel
	thrower = holder
	# Always ballistic after release so drops from height and throws both deal impact damage.
	_thrown_timer = THROWN_MAX_TIME
	_thrown_elapsed = 0.0
	_impact_cooldown = 0.06
	force_state_changed.emit(false, false)
	_on_force_state_changed()
	if throw_vel.length() > 1.0:
		_play_team_anim(PackedStringArray(["force_thrown", "thrown", "force_grabbed"]), 0.08, true)


func _process_force_suspended(delta: float) -> void:
	if force_holder != null and not is_instance_valid(force_holder):
		if is_force_grabbed:
			exit_force_grab(Vector3.ZERO)
		else:
			exit_force_hold(Vector3.ZERO)
		return
	var response := 1.0 - exp(-FORCE_VELOCITY_RESPONSE * delta)
	if _force_has_target:
		var desired := ((force_target_position - global_position) * FORCE_SPRING_GAIN).limit_length(FORCE_MAX_SPEED)
		velocity = velocity.lerp(desired, response)
	else:
		velocity = velocity.lerp(force_target_velocity, response)
	move_and_slide()


func _process_thrown(delta: float) -> void:
	_thrown_elapsed += delta
	_thrown_timer -= delta
	velocity.y -= _gravity * delta
	if is_on_floor():
		var h := Vector3(velocity.x, 0.0, velocity.z).move_toward(Vector3.ZERO, THROWN_GROUND_FRICTION * delta)
		velocity.x = h.x
		velocity.z = h.z
	var pre_vel := velocity
	move_and_slide()
	_check_thrown_impacts(pre_vel)
	if is_dead:
		return
	var h_speed := Vector2(velocity.x, velocity.z).length()
	if (is_on_floor() and h_speed < THROWN_RECOVER_SPEED and _thrown_elapsed > 0.25) or _thrown_timer <= 0.0:
		_thrown_timer = 0.0
		thrower = null
		stun_timer = THROWN_RECOVER_STUN
		_play_team_anim(PackedStringArray(["getup", "jump_land", "land"]), 0.12, true)


func _check_thrown_impacts(pre_vel: Vector3) -> void:
	if _impact_cooldown > 0.0:
		return
	var speed := pre_vel.length()
	if speed < THROWN_LETHAL_SPEED:
		return
	for i in get_slide_collision_count():
		var col := get_slide_collision(i)
		if col == null:
			continue
		var n := col.get_normal()
		var into := pre_vel.dot(-n)
		var impact := 0.0
		if n.y > 0.65:
			# Floor: only the velocity component into the ground counts (skids don't kill).
			impact = into
		else:
			# Walls, ceilings, props, characters: non-grazing hits count with full speed.
			impact = speed if into > speed * 0.25 else into
		if impact <= THROWN_LETHAL_SPEED:
			continue
		var dmg := (impact - THROWN_DAMAGE_BASE_SPEED) * THROWN_DAMAGE_PER_MPS
		var pos := col.get_position()
		_impact_cooldown = 0.2
		var other := col.get_collider() as CharacterBase
		if other != null and other != thrower and not other.is_dead:
			other.apply_damage(dmg * 0.75, thrower, pos, pre_vel * 0.45)
		VfxManager.spawn_spark_burst(pos, Color(0.85, 0.82, 0.78), 10)
		AudioManager.play_3d("melee_bash", pos, -3.0)
		if camera_rig != null:
			camera_rig.add_shake(0.45)
		thrown_impact.emit(impact, dmg)
		apply_damage(dmg, thrower, pos, Vector3.ZERO)
		return


func _process_dead(delta: float) -> void:
	velocity.y -= _gravity * delta
	if is_on_floor():
		var h := Vector3(velocity.x, 0.0, velocity.z).move_toward(Vector3.ZERO, THROWN_GROUND_FRICTION * delta)
		velocity.x = h.x
		velocity.z = h.z
	move_and_slide()


func _process_stunned(delta: float) -> void:
	apply_gravity(delta)
	var h := Vector3(velocity.x, 0.0, velocity.z).move_toward(Vector3.ZERO, 18.0 * delta)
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
	return flags


func _net_broadcast(delta: float) -> void:
	if not _net_online() or not is_inside_tree():
		return
	_net_send_timer -= delta
	if _net_send_timer > 0.0:
		return
	_net_send_timer = NET_SEND_INTERVAL
	rpc("_sync_remote_state", global_position, rotation.y, velocity, _net_anim, _get_net_flags())


## Unreliable transform/animation sync from the simulating peer to everyone else.
@rpc("any_peer", "call_remote", "unreliable_ordered")
func _sync_remote_state(pos: Vector3, yaw: float, vel: Vector3, anim_name: String, flags: int) -> void:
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
	if anim_name != "" and anim_name != _current_anim:
		play_anim(anim_name)


## Reliable authoritative health sync (server -> clients).
@rpc("any_peer", "call_remote", "reliable")
func _sync_health(hp: float, dead: bool) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	health = hp
	health_changed.emit(health, max_health)
	if dead and not is_dead:
		_die(null)


## Client -> server damage request for hits caused by the client's own player character.
@rpc("any_peer", "call_remote", "reliable")
func _rpc_request_damage(amount: float, hit_pos: Vector3, knockback: Vector3, attacker_path: NodePath) -> void:
	if not multiplayer.is_server():
		return
	var attacker: Node = get_node_or_null(attacker_path) if not attacker_path.is_empty() else null
	var attacker_char := attacker as CharacterBase
	if attacker_char != null and attacker_char.get_simulation_peer_id() != multiplayer.get_remote_sender_id():
		return
	_apply_damage_local(clampf(amount, 0.0, 200.0), attacker, hit_pos, knockback)


func _forward_damage_to_server(amount: float, attacker: Node, hit_pos: Vector3, knockback: Vector3) -> void:
	if not is_inside_tree():
		return
	var path := NodePath("")
	if attacker != null and attacker.is_inside_tree():
		path = get_path_to(attacker)
	rpc_id(1, "_rpc_request_damage", amount, hit_pos, knockback, path)


func _net_push_health() -> void:
	if _net_online() and multiplayer.is_server() and is_inside_tree():
		rpc("_sync_health", health, is_dead)


func _process_remote_interpolation(delta: float) -> void:
	if not _net_has_state:
		return
	var predicted := _net_pos + _net_vel * 0.05
	if global_position.distance_to(predicted) > 4.0:
		global_position = predicted
	else:
		global_position = global_position.lerp(predicted, 1.0 - exp(-15.0 * delta))
	rotation.y = lerp_angle(rotation.y, _net_yaw, 1.0 - exp(-15.0 * delta))
	velocity = _net_vel
