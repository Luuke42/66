class_name JediController
extends CharacterBase
## Jedi Knight controller: one unified single-blade style (Ghost of Tsushima swordplay + Force Unleashed powers).
##
## DualShock 4 (KB/M fallback in InputSetup):
## - X       Force Jump (tap 7.4 m/s ~2.8 m; hold up to 0.35 s for ~4.3 m peak)
## - Square  Light attack 3-hit chain (34 dmg, 3 hits kill a 100 HP trooper)
## - Triangle Heavy attack (120 dmg, 1-hit kill, windup + hit-stop)
## - Circle  Directional dodge (14.5 m/s for 0.26 s, 0.24 s i-frames)
## - L1      Defend (hold = safe off-angle block) / timed tap within 0.22 s of impact = Perfect Deflect
## - L2      Force Grab (both sticks steer target, R2 = launch)
## - R2      Force Push (hold to charge up to 1.2 s)
## - R1      Force Pull -> Close Force Hold (Square/Triangle = saber stab, R2 = throw)
## - L3      Sprint toggle
##
## Bots: set `jedi_ai_override = true` (or leave is_player_controlled false) and drive with the ai_* methods.

signal attack_started(kind: String)
signal bolt_deflected(result: String)
signal state_changed(new_state: String)

enum JediState { LOCOMOTION, ATTACK, DODGE, FORCE_GRAB, FORCE_PUSH, FORCE_HOLD, FORCE_STAB, FORCE_CAST, FORCE_SLAM, FINISHER }
const BattleDirectorScript := preload("res://scripts/ai/battle_director.gd")

const JEDI_MAX_HEALTH := 320.0 # ~20 DC-15S blaster hits (16 dmg each)
const JEDI_HP_REGEN_DELAY := 5.0
const JEDI_HP_REGEN_RATE := 30.0
const JEDI_HP_REGEN_BURST_ALLOWANCE := 80.0 # Light skirmish hits up to 80 HP heal back 100% cleanly (BF2 2017 Hero style)
const JEDI_HP_CHIP_RATIO := 0.35 # Heavy burst damage past 80 HP chips the fast-regen ceiling by 35% of overflow
const JEDI_HP_REGEN_MIN_CAP := 120.0
const JEDI_HP_REGEN_LAST_STAND_MIN_CAP := 150.0
const JEDI_HP_CAP_RECOVERY_DELAY := 11.5 # Sustained out-of-combat meditation restores chipped cap toward max_health
const JEDI_HP_CAP_RECOVERY_RATE := 16.0
const JEDI_KILL_HEAL_BONUS := 18.0 # BF2-style Health-on-Kill micro-reward (+18 HP & +18 regen cap)

const WALK_SPEED := 2.3
const RUN_SPEED := 5.1
const SPRINT_SPEED := 7.6
const DEFEND_WALK_SPEED := 2.0
const PUSH_CHARGE_WALK_SPEED := 1.25
const RUN_STICK_THRESHOLD := 0.55
const GROUND_ACCEL := 16.5
const GROUND_DECEL := 14.0
const SPRINT_ACCEL := 11.5
const PIVOT_BRAKE_MULT := 2.15
const AIR_ACCEL := 12.5
const AIR_TURN_SPEED := 5.6
const TURN_SPEED := 7.8
const DEFEND_TURN_SPEED := 5.4
const SPRINT_TURN_SPEED := 6.2
const ATTACK_TURN_SPEED := 3.8
const IDLE_AIM_TURN_SPEED := 1.2

const JUMP_VELOCITY := 7.6
const JUMP_HOLD_MAX := 0.35
## Upward boost while X is held (first 0.35 s).
const JUMP_HOLD_BOOST_ACCEL := 6.6
const FALL_GRAVITY_MULT := 1.65
const COYOTE_TIME := 0.12
const JUMP_BUFFER := 0.12

const LIGHT_DAMAGE := 34.0
const HEAVY_DAMAGE := 120.0
const STAB_DAMAGE := 120.0
const LIGHT_KNOCKBACK := 4.2
const LIGHT_FINISHER_KNOCKBACK := 5.8
const HEAVY_KNOCKBACK := 8.6
const STAB_KNOCKBACK := 1.4
const LUNGE_SPEED := 4.5
const LUNGE_TIME := 0.12
const HEAVY_LUNGE_SPEED := 3.2
const HEAVY_LUNGE_START := 0.24
const HEAVY_LUNGE_END := 0.42
const LIGHT_TEMPO := 0.92
const HEAVY_TEMPO := 0.86
const SOFT_LOCK_STOP_DIST := 1.05
const JEDI_HITSTOP_SEC := 0.040
const HEAVY_HIT_STOP := JEDI_HITSTOP_SEC
const INPUT_BUFFER_TIME := 0.35
const COMBO_RESET_TIME := 0.55

const DODGE_SPEED := 9.4
const DODGE_TIME := 0.34
const DODGE_IFRAMES := 0.25
const DODGE_COOLDOWN := 0.52
const AIR_DASH_SPEED := 12.2
const AIR_DASH_TIME := 0.25
const AIR_DASH_IFRAMES := 0.22

const PERFECT_DEFLECT_WINDOW := 0.22
const DEFEND_WHIFF_LOCKOUT := 0.35
const DEFLECT_CONE_DEG := 140.0
const PERFECT_DEFLECT_HITSTOP := JEDI_HITSTOP_SEC
const DEFLECT_HIGH_HEIGHT := 1.24

const SOFT_LOCK_RANGE := 3.6
const SOFT_LOCK_DOT := 0.35
const STAB_STRIKE_TIME := 0.28
const STAB_DURATION := 0.78
const FINISHER_DURATION := 0.55
const FINISHER_STRIKE_TIME := 0.26
const FINISHER_RANGE := 2.75
const FINISHER_DAMAGE := 160.0
const FORCE_CAST_TIME := 0.38
const SABER_THROW_FORCE_COST := 25.0
const SABER_THROW_COOLDOWN := 3.2
const SABER_THROW_RANGE := 18.0
const SABER_THROW_SPEED := 18.5
const FORCE_SLAM_MIN_AIR_TIME := 0.20
const FORCE_SLAM_PLUNGE_SPEED := 18.5
const FORCE_SLAM_RADIUS := 5.5
const FORCE_SLAM_DAMAGE := 85.0
const FORCE_SLAM_LAUNCH_SPEED := 10.5
const SPRINT_SLASH_MIN_SPEED := 5.6
const SPRINT_SLASH_LUNGE_MULT := 1.42
const SPRINT_SLASH_TIME_MULT := 1.55
const SPRINT_SLASH_BONUS_DAMAGE := 12.0
const AI_MOVE_TIMEOUT := 0.3
const SMALL_KNOCKBACK_RESIST := 4.0

## Attack timing (seconds): duration, damage window [active_start, active_end], chain window opens at combo_open.
## combo_open >= active_end so active frames cannot be cancelled early.
const LIGHT_ATTACKS := [
	{"anim": "jedi_attack_light_1", "duration": 0.72, "active_start": 0.18, "active_end": 0.36, "combo_open": 0.36},
	{"anim": "jedi_attack_light_2", "duration": 0.74, "active_start": 0.20, "active_end": 0.38, "combo_open": 0.38},
	{"anim": "jedi_attack_light_3", "duration": 0.96, "active_start": 0.33, "active_end": 0.56, "combo_open": 0.88},
]
const HEAVY_ATTACK := {"anim": "jedi_attack_heavy", "duration": 1.08, "active_start": 0.38, "active_end": 0.55, "combo_open": 0.90}

@export var use_player_profile_when_controlled: bool = true
## Explicit profile; empty = player profile (if controlled) or a weighted random NPC profile.
@export var jedi_profile: Dictionary = {}
@export var ignite_on_spawn: bool = true
@export var animation_directory: String = "res://assets/animations"

var jedi_ai_override: bool = false
var vr_rig: Node3D = null
var appearance: JediAppearance
var lightsaber: Lightsaber
var force: ForceSystem
var state: int = JediState.LOCOMOTION

var _physics_clock: float = 0.0
var _state_time: float = 0.0
var _defend_press_time: float = -10.0
var _defend_whiff_lockout: float = 0.0
var _defend_input: bool = false
var _ai_defend_timer: float = 0.0
var _ai_defend_hold: bool = false
var _combo_index: int = 0
var _combo_reset_timer: float = 0.0
var _queued_action: String = ""
var _queued_timer: float = 0.0
var _attack_data: Dictionary = {}
var _attack_kind: String = ""
var _attack_damage: float = 0.0
var _attack_window_open: bool = false
var _attack_window_done: bool = false
var _lunge_timer: float = 0.0
var _lunge_speed_cur: float = LUNGE_SPEED
var _lunge_dir: Vector3 = Vector3.FORWARD
var _saber_throw_cd: float = 0.0
var _slam_dir: Vector3 = Vector3.FORWARD
var _slam_detonated: bool = false
var _last_attack_was_sprint_slash: bool = false
var _soft_lock_target: CharacterBase = null
var _dodge_dir: Vector3 = Vector3.BACK
var _dodge_cooldown: float = 0.0
var _is_air_dash: bool = false
var _air_dash_used: bool = false
var _jump_input_held: bool = false
var _jump_buffer_timer: float = 0.0
var _coyote_timer: float = 0.0
var _jump_boosting: bool = false
var _jump_hold_time: float = 0.0
var _air_time: float = 0.0
var _pre_land_vy: float = 0.0
var _move_input: Vector2 = Vector2.ZERO
var _look_input: Vector2 = Vector2.ZERO
var _move_world: Vector3 = Vector3.ZERO
var _sprint_idle_time: float = 0.0
var _grab_input: bool = false
var _grab_fling_dir: Vector3 = Vector3.ZERO
var _grab_fling_timer: float = 0.0
var _grab_fling_mag: float = 0.0
var _push_input: bool = false
var _ai_move_dir: Vector3 = Vector3.ZERO
var _ai_move_scale: float = 0.0
var _ai_move_timer: float = 0.0
var _ai_jump_hold: float = 0.0
var _ai_dodge_dir: Vector3 = Vector3.ZERO
var _ai_push_charge_target: float = 0.0
var _ai_push_charging: bool = false
var _ai_grab_timer: float = 0.0
var _ai_grab_throw: bool = true
var _ai_grab_target: Node3D = null
var _ai_grab_target_height: float = 2.4
var _ai_grab_floor_y: float = 0.0
var _cast_duration: float = FORCE_CAST_TIME
var _stab_target: CharacterBase = null
var _stab_struck: bool = false
var _was_on_floor: bool = true
var _anim_lock_timer: float = 0.0
var _land_recover_timer: float = 0.0
var _hp_regen_delay_timer: float = 0.0
var _hp_cap_recovery_timer: float = 0.0
var _hp_regen_net_accum: float = 0.0
var hp_regen_cap: float = JEDI_MAX_HEALTH
var _ik_mod: CharacterIKModifier = null
var _ik_prev_yaw: float = 0.0
var _jedi_hem_wetness: float = 0.0
var _jedi_soot: float = 0.0
var _jedi_weather_accum: float = 0.0
var _holster_swap_t: float = 0.0
var _idle_flourish_timer: float = 0.0
var _finisher_target: CharacterBase = null
var _finisher_struck: bool = false
var _finisher_count: int = 0


# ==============================================================================
# SETUP
# ==============================================================================

func _ready() -> void:
	team = "jedi"
	if is_equal_approx(max_health, 100.0):
		max_health = JEDI_MAX_HEALTH
	hp_regen_cap = max_health
	super._ready()
	_resolve_profile()
	_setup_force_system()
	_setup_appearance()
	_setup_character_ik_modifier()
	_setup_lightsaber()
	load_animation_directory(animation_directory, PackedStringArray(["jedi", "shared", "common"]))
	play_first_available(PackedStringArray(["jedi_idle_ready", "jedi_idle"]), 0.0)
	if ignite_on_spawn and is_inside_tree():
		get_tree().create_timer(0.35).timeout.connect(_on_spawn_ignite)
	if _net_online() and is_locally_simulated():
		call_deferred("_broadcast_profile")


func _resolve_profile() -> void:
	if not jedi_profile.is_empty():
		return
	if is_player_controlled and use_player_profile_when_controlled:
		jedi_profile = GameConfig.player_jedi_profile.duplicate(true)
	else:
		jedi_profile = GameConfig.generate_random_jedi_profile()


func _setup_force_system() -> void:
	force = get_node_or_null("ForceSystem") as ForceSystem
	if force == null:
		force = ForceSystem.new()
		force.name = "ForceSystem"
		add_child(force)
	force.jedi = self


func _setup_appearance() -> void:
	appearance = visual_root.get_node_or_null("JediAppearance") as JediAppearance
	if appearance == null:
		appearance = find_child("JediAppearance", true, false) as JediAppearance
	if appearance == null:
		appearance = JediAppearance.new()
		appearance.name = "JediAppearance"
		visual_root.add_child(appearance)
	if not appearance.appearance_changed.is_connected(_on_appearance_changed):
		appearance.appearance_changed.connect(_on_appearance_changed)
	appearance.set_cloth_owner(self)
	appearance.apply_profile(jedi_profile)


func _setup_lightsaber() -> void:
	lightsaber = find_child("Lightsaber", true, false) as Lightsaber
	if lightsaber == null:
		lightsaber = Lightsaber.new()
		lightsaber.name = "Lightsaber"
	lightsaber.wielder = self
	_mount_lightsaber()
	lightsaber.configure(appearance.get_hilt_scene_path(), appearance.get_blade_color())
	if not lightsaber.hit_landed.is_connected(_on_saber_hit):
		lightsaber.hit_landed.connect(_on_saber_hit)


func _mount_lightsaber() -> void:
	if lightsaber == null:
		return
	if vr_rig != null and is_instance_valid(vr_rig) and vr_rig.has_method("get_right_weapon_mount"):
		var vr_mount := vr_rig.call("get_right_weapon_mount") as Node3D
		if vr_mount != null:
			if lightsaber.get_parent() != vr_mount:
				if lightsaber.get_parent() != null:
					lightsaber.get_parent().remove_child(lightsaber)
				vr_mount.add_child(lightsaber)
			lightsaber.transform = Transform3D.IDENTITY
			lightsaber.add_to_group("fpv_visible")
			lightsaber.vr_physical_mode = true
			if lightsaber.has_method("set_hero_detail_mode"):
				lightsaber.call("set_hero_detail_mode", true)
			return
	lightsaber.vr_physical_mode = false
	if lightsaber.has_method("set_hero_detail_mode"):
		lightsaber.call("set_hero_detail_mode", false)
	var hand: BoneAttachment3D = appearance.get_right_hand_attachment() if appearance != null else null
	var parent: Node = hand if hand != null else visual_root
	if lightsaber.get_parent() != parent:
		if lightsaber.get_parent() != null:
			lightsaber.get_parent().remove_child(lightsaber)
		parent.add_child(lightsaber)
	if hand != null:
		lightsaber.transform = appearance.get_right_hand_grip_transform()
	else:
		# VisualRoot space (glTF): right hand side = -X, forward = +Z.
		lightsaber.transform = Transform3D(Basis(Vector3.RIGHT, deg_to_rad(70.0)), Vector3(-0.32, 1.0, 0.28))


func _on_appearance_changed(_profile: Dictionary) -> void:
	refresh_visual_nodes()
	_setup_character_ik_modifier()
	if appearance != null:
		appearance.set_cloth_owner(self)
	if lightsaber != null and appearance != null:
		_mount_lightsaber()
		lightsaber.apply_profile(appearance.profile if not appearance.profile.is_empty() else jedi_profile)
	if camera_rig != null:
		camera_rig.refresh_first_person_visibility()


func _setup_character_ik_modifier() -> void:
	if skeleton == null or not is_instance_valid(skeleton):
		return
	var existing := skeleton.get_node_or_null("CharacterIKModifier") as CharacterIKModifier
	if existing != null:
		_ik_mod = existing
		_ik_mod.setup(self)
	else:
		var ikm := CharacterIKModifier.new()
		ikm.name = "CharacterIKModifier"
		ikm.setup(self)
		skeleton.add_child(ikm)
		_ik_mod = ikm
	# Keep RobeClothModifier strictly last on Skeleton3D so flowing cloth always evaluates on final poses.
	if appearance != null and appearance.robe_cloth != null and is_instance_valid(appearance.robe_cloth) and appearance.robe_cloth.get_parent() == skeleton:
		skeleton.move_child(appearance.robe_cloth, skeleton.get_child_count() - 1)


func get_ik_modifier() -> CharacterIKModifier:
	return _ik_mod


func _on_spawn_ignite() -> void:
	if ignite_on_spawn and is_instance_valid(self) and not is_dead and lightsaber != null:
		lightsaber.ignite()


## Applies a new customization profile at runtime (also used by multiplayer sync).
func apply_jedi_profile(profile: Dictionary) -> void:
	jedi_profile = profile.duplicate(true)
	if appearance != null:
		appearance.apply_profile(jedi_profile)


## Alias used by TempleLevel / spawners: safe before or after _ready.
func apply_profile(profile: Dictionary) -> void:
	apply_jedi_profile(profile)


func get_jedi_profile() -> Dictionary:
	return jedi_profile.duplicate(true)


func _broadcast_profile() -> void:
	if _net_online() and is_inside_tree():
		rpc("_sync_jedi_profile", jedi_profile)


@rpc("any_peer", "call_remote", "reliable")
func _sync_jedi_profile(profile: Dictionary) -> void:
	var sender := multiplayer.get_remote_sender_id()
	if sender != get_simulation_peer_id() and sender != 1:
		return
	apply_jedi_profile(profile)


# ==============================================================================
# INPUT
# ==============================================================================

func set_vr_rig(rig: Node3D) -> void:
	vr_rig = rig
	if lightsaber != null:
		_mount_lightsaber()
	if camera_rig != null:
		camera_rig.refresh_first_person_visibility()


func vr_trigger_jump() -> void:
	_jump_buffer_timer = JUMP_BUFFER


func vr_trigger_dodge(world_dir: Vector3 = Vector3.ZERO) -> void:
	if is_dead or state == JediState.DODGE or stun_timer > 0.0:
		return
	var dir := _flat(world_dir)
	if dir.length_squared() < 0.04:
		dir = _flat(vr_rig.call("get_move_input_world") as Vector3) if (vr_rig != null and vr_rig.has_method("get_move_input_world")) else Vector3.ZERO
	if dir.length_squared() < 0.04:
		dir = get_facing_direction()
	_move_world = dir.normalized()
	_queue_action("dodge")
	_jump_input_held = true


func _has_local_input() -> bool:
	return is_player_controlled and not jedi_ai_override and is_locally_simulated()


func _get_extra_net_flags() -> int:
	return NET_FLAG_SABER_LIT if (lightsaber != null and lightsaber.is_ignited) else 0


func _apply_remote_net_state(flags: int, aim_dir: Vector3) -> void:
	super(flags, aim_dir)
	var lit := (flags & NET_FLAG_SABER_LIT) != 0
	if lightsaber != null:
		if lit and not lightsaber.is_ignited:
			lightsaber.ignite()
		elif not lit and lightsaber.is_ignited:
			lightsaber.retract()


func _gather_input(_delta: float) -> void:
	if not is_player_controlled or jedi_ai_override:
		_gather_ai_input()
		return
	if not is_locally_simulated():
		return
	if vr_rig != null and is_instance_valid(vr_rig) and vr_rig.has_method("get_move_input_world"):
		if GameConfig.gameplay_input_blocked:
			_move_world = Vector3.ZERO
			_move_input = Vector2.ZERO
			_look_input = Vector2.ZERO
			_defend_input = false
			_grab_input = false
			_push_input = false
			_jump_input_held = false
			return
		_move_world = vr_rig.call("get_move_input_world") as Vector3
		_move_input = Vector2.ZERO
		_look_input = Vector2.ZERO
		_defend_input = false
		_grab_input = false
		_push_input = false
		_jump_input_held = bool(vr_rig.call("is_vr_jump_held")) if vr_rig.has_method("is_vr_jump_held") else false
		return
	if GameConfig.gameplay_input_blocked:
		_move_input = Vector2.ZERO
		_look_input = Vector2.ZERO
		_move_world = Vector3.ZERO
		_defend_input = false
		_grab_input = false
		_push_input = false
		_jump_input_held = false
		return
	_move_input = Input.get_vector("move_left", "move_right", "move_forward", "move_back")
	_look_input = Input.get_vector("look_left", "look_right", "look_up", "look_down")
	# Direct hardware right-stick fallback so Force Grip UP/DOWN flings ALWAYS register even with custom bindings.
	if _look_input.length_squared() < 0.025:
		for joy_id in Input.get_connected_joypads():
			var rx := Input.get_joy_axis(joy_id, JOY_AXIS_RIGHT_X)
			var ry := Input.get_joy_axis(joy_id, JOY_AXIS_RIGHT_Y)
			var raw_r := Vector2(rx if absf(rx) >= 0.16 else 0.0, ry if absf(ry) >= 0.16 else 0.0)
			if raw_r.length_squared() > _look_input.length_squared():
				_look_input = raw_r.limit_length(1.0)
	var cam_basis := _get_control_basis()
	_move_world = _flat(cam_basis.x) * _move_input.x + _flat(-cam_basis.z) * (-_move_input.y)
	if Input.is_action_just_pressed("sprint_toggle"):
		is_sprinting = not is_sprinting
	if Input.is_action_just_pressed("jedi_jump"):
		_jump_buffer_timer = JUMP_BUFFER
	_jump_input_held = Input.is_action_pressed("jedi_jump")
	if Input.is_action_just_pressed("jedi_defend"):
		_on_defend_pressed()
	_defend_input = Input.is_action_pressed("jedi_defend")
	_grab_input = Input.is_action_pressed("jedi_force_grab")
	_push_input = Input.is_action_pressed("jedi_force_push")
	if Input.is_action_just_pressed("jedi_light_attack"):
		_queue_action("light")
	if Input.is_action_just_pressed("jedi_heavy_attack"):
		_queue_action("heavy")
	if Input.is_action_just_pressed("jedi_dodge"):
		_queue_action("dodge")
	if Input.is_action_just_pressed("jedi_force_grab"):
		_queue_action("grab")
	if Input.is_action_just_pressed("jedi_force_push"):
		_queue_action("push")
	if Input.is_action_just_pressed("jedi_force_pull"):
		_queue_action("pull")
	if InputMap.has_action("jedi_saber_throw") and Input.is_action_just_pressed("jedi_saber_throw"):
		_queue_action("saber_throw")
	if Input.is_action_just_pressed("jedi_toggle_saber") and lightsaber != null and not lightsaber.is_thrown():
		var will_ignite := not lightsaber.is_ignited
		if will_ignite:
			lightsaber.visible = true
			if appearance != null:
				appearance.set_hip_saber_holstered(false)
			_holster_swap_t = 0.0
		else:
			_holster_swap_t = 0.16
		lightsaber.toggle_ignition()
		if _ik_mod != null and is_instance_valid(_ik_mod):
			_ik_mod.trigger_saber_holster_reach(will_ignite)
	if Input.is_action_just_pressed("trooper_cover"):
		try_interact_nearest_blast_door(3.4)


func _gather_ai_input() -> void:
	_move_input = Vector2.ZERO
	_look_input = Vector2.ZERO
	_move_world = _ai_move_dir * _ai_move_scale if _ai_move_timer > 0.0 else Vector3.ZERO
	_jump_input_held = _ai_jump_hold > 0.0
	_defend_input = _ai_defend_hold or _ai_defend_timer > 0.0
	_grab_input = _ai_grab_timer > 0.0
	_push_input = _ai_push_charging and state == JediState.FORCE_PUSH and force != null and force.push_charge_time < _ai_push_charge_target


func _queue_action(action: String) -> void:
	_queued_action = action
	_queued_timer = INPUT_BUFFER_TIME


func _get_control_basis() -> Basis:
	if _has_local_input() and camera_rig != null:
		return camera_rig.get_camera_basis()
	var f := get_facing_direction()
	if aim_direction_override.length_squared() > 0.0001:
		var aim_flat := _flat(aim_direction_override)
		if aim_flat.length_squared() > 0.0001:
			f = aim_flat
	return Basis.looking_at(f, Vector3.UP)


func _get_aim_flat() -> Vector3:
	if _has_local_input() and camera_rig != null:
		return camera_rig.get_flat_forward()
	if aim_direction_override.length_squared() > 0.0001:
		return _flat(aim_direction_override)
	return get_facing_direction()


func _flat(v: Vector3) -> Vector3:
	var f := Vector3(v.x, 0.0, v.z)
	return f.normalized() if f.length_squared() > 0.0001 else Vector3.ZERO


func _now() -> float:
	return _physics_clock


# ==============================================================================
# PHYSICS / STATE MACHINE
# ==============================================================================

func _always_tick(delta: float) -> void:
	_physics_clock += delta
	_queued_timer = maxf(0.0, _queued_timer - delta)
	if _queued_timer <= 0.0:
		_queued_action = ""
	_combo_reset_timer = maxf(0.0, _combo_reset_timer - delta)
	_dodge_cooldown = maxf(0.0, _dodge_cooldown - delta)
	_saber_throw_cd = maxf(0.0, _saber_throw_cd - delta)
	_defend_whiff_lockout = maxf(0.0, _defend_whiff_lockout - delta)
	_jump_buffer_timer = maxf(0.0, _jump_buffer_timer - delta)
	_ai_move_timer = maxf(0.0, _ai_move_timer - delta)
	_ai_defend_timer = maxf(0.0, _ai_defend_timer - delta)
	_ai_jump_hold = maxf(0.0, _ai_jump_hold - delta)
	_ai_grab_timer = maxf(0.0, _ai_grab_timer - delta)
	_anim_lock_timer = maxf(0.0, _anim_lock_timer - delta)
	_land_recover_timer = maxf(0.0, _land_recover_timer - delta)
	if _hp_cap_recovery_timer > 0.0:
		_hp_cap_recovery_timer = maxf(0.0, _hp_cap_recovery_timer - delta)
	elif hp_regen_cap < max_health and not is_dead and NetworkManager.is_authority():
		hp_regen_cap = minf(max_health, hp_regen_cap + JEDI_HP_CAP_RECOVERY_RATE * delta)
	if _hp_regen_delay_timer > 0.0:
		_hp_regen_delay_timer = maxf(0.0, _hp_regen_delay_timer - delta)
	elif not is_dead and NetworkManager.is_authority():
		var eff_cap := get_hp_regen_cap()
		if health < eff_cap:
			var prev_hp := health
			health = minf(eff_cap, health + JEDI_HP_REGEN_RATE * delta)
			if health > prev_hp:
				health_changed.emit(health, max_health)
				_hp_regen_net_accum += delta
				if _hp_regen_net_accum >= 0.25 or health >= eff_cap:
					_hp_regen_net_accum = 0.0
					_net_push_health()
	if not is_on_floor():
		_air_time += delta
		_pre_land_vy = minf(_pre_land_vy, velocity.y)
	_tick_v1310_jedi_visuals(delta)


func _tick_v1310_jedi_visuals(delta: float) -> void:
	# v1.31.0 P2: Sync visible Belt D-Ring Lightsaber Holster when retracted!
	if lightsaber != null and is_instance_valid(lightsaber) and appearance != null and vr_rig == null:
		if _holster_swap_t > 0.0:
			_holster_swap_t = maxf(0.0, _holster_swap_t - delta)
		var retracted := (not lightsaber.is_ignited) and (not lightsaber.is_thrown())
		if retracted:
			if _holster_swap_t <= 0.0:
				if not appearance.is_hip_saber_holstered():
					appearance.set_hip_saber_holstered(true)
				lightsaber.visible = false
		else:
			if appearance.is_hip_saber_holstered():
				appearance.set_hip_saber_holstered(false)
			if not lightsaber.visible and not is_remote_vr_saber_holstered():
				lightsaber.visible = true
	# v1.31.0 P4: Low-Force / Critical-HP lightsaber plasma flicker!
	if lightsaber != null and is_instance_valid(lightsaber) and lightsaber.has_method("set_low_stamina_flicker"):
		var force_low := clampf((22.0 - force.force_energy) / 22.0, 0.0, 1.0) if force != null else 0.0
		var hp_low := clampf((0.25 - (health / maxf(max_health, 1.0))) / 0.25, 0.0, 1.0)
		lightsaber.call("set_low_stamina_flicker", maxf(force_low, hp_low))
	# v1.31.0 P1: Live lower-hem fountain/rain wetness & siege soot on Jedi robe cloth!
	_jedi_weather_accum -= delta
	if _jedi_weather_accum <= 0.0 and appearance != null and is_inside_tree():
		_jedi_weather_accum = 0.20
		var in_rain := global_position.z >= 38.0
		var on_water := AudioManager.has_method("detect_floor_surface") and str(AudioManager.call("detect_floor_surface", global_position)) == "water"
		var target_wet := 0.95 if (on_water or in_rain) else 0.0
		var wet_rate := 0.55 if target_wet > _jedi_hem_wetness else 0.06
		_jedi_hem_wetness = move_toward(_jedi_hem_wetness, target_wet, wet_rate * 0.20)
		var target_soot := 0.0
		if not GameConfig.is_sandbox_mode():
			var lvl := get_tree().get_first_node_in_group("temple_level")
			var esc := float(lvl.call("get_siege_escalation")) if (lvl != null and lvl.has_method("get_siege_escalation")) else 0.25
			target_soot = clampf(esc * 0.65, 0.0, 0.72)
		_jedi_soot = move_toward(_jedi_soot, target_soot, 0.03 * 0.20)
		appearance.set_live_weathering(_jedi_hem_wetness, _jedi_soot)


func get_live_weathering() -> Dictionary:
	return {"wetness": _jedi_hem_wetness, "soot": _jedi_soot}


func trigger_saber_flourish() -> void:
	if _ik_mod != null and is_instance_valid(_ik_mod) and lightsaber != null and lightsaber.is_ignited and not lightsaber.is_thrown():
		_ik_mod.trigger_saber_flourish(get_lightsaber_form())


func _physics_tick(delta: float) -> void:
	_state_time += delta
	match state:
		JediState.LOCOMOTION:
			_tick_locomotion(delta)
		JediState.ATTACK:
			_tick_attack(delta)
		JediState.DODGE:
			_tick_dodge(delta)
		JediState.FORCE_GRAB:
			_tick_force_grab(delta)
		JediState.FORCE_PUSH:
			_tick_force_push(delta)
		JediState.FORCE_HOLD:
			_tick_force_hold(delta)
		JediState.FORCE_STAB:
			_tick_force_stab(delta)
		JediState.FORCE_CAST:
			_tick_force_cast(delta)
		JediState.FORCE_SLAM:
			_tick_force_slam(delta)
		JediState.FINISHER:
			_tick_finisher(delta)
	if state != JediState.LOCOMOTION:
		is_defending = false
	_update_vertical(delta)


func _post_move(delta: float) -> void:
	var on_floor := is_on_floor()
	if on_floor:
		_coyote_timer = COYOTE_TIME
		_air_dash_used = false
		if not _was_on_floor:
			_jump_boosting = false
			var heavy_land := _air_time > 0.25 or _pre_land_vy < -4.0
			if state == JediState.LOCOMOTION and heavy_land:
				var impact_t := clampf((_air_time - 0.25) / 0.65, 0.0, 1.0)
				_land_recover_timer = lerpf(0.08, 0.18, impact_t)
				velocity.x *= 0.78
				velocity.z *= 0.78
				if play_first_available(PackedStringArray(["jedi_jump_land", "jedi_land"]), 0.06, true) != "":
					_anim_lock_timer = _land_recover_timer
				if camera_rig != null and camera_rig.has_method("add_landing_dip"):
					camera_rig.call("add_landing_dip", lerpf(0.10, 0.24, impact_t))
				if camera_rig != null:
					camera_rig.add_shake(lerpf(0.06, 0.18, impact_t))
				AudioManager.play_footstep("jedi", global_position, -7.0)
				# v1.31.0 N1: 3-point Hard-Landing Hand-Plant IK on high Force-Jump drops!
				if (_air_time > 0.56 or _pre_land_vy < -7.2) and _ik_mod != null and is_instance_valid(_ik_mod):
					_ik_mod.trigger_hard_landing_plant(clampf((-_pre_land_vy - 5.5) / 8.0, 0.48, 1.0))
					if VfxManager.has_method("spawn_stagger_dust"):
						VfxManager.spawn_stagger_dust(global_position, get_facing_direction())
			_air_time = 0.0
			_pre_land_vy = 0.0
	else:
		_coyote_timer = maxf(0.0, _coyote_timer - delta)
	_was_on_floor = on_floor
	_update_character_ik(delta)


func _update_character_ik(delta: float) -> void:
	if _ik_mod == null or not is_instance_valid(_ik_mod):
		return
	var suppressed := is_dead or is_ragdoll_active() or is_force_grabbed or is_force_held \
		or state == JediState.DODGE or state == JediState.ATTACK or state == JediState.FORCE_STAB \
		or (vr_rig != null and is_instance_valid(vr_rig))
	var yaw_rate := wrapf(rotation.y - _ik_prev_yaw, -PI, PI) / maxf(delta, 0.004)
	_ik_prev_yaw = rotation.y
	var h_vel := Vector3(velocity.x, 0.0, velocity.z)
	var hs := h_vel.length()
	var fwd := get_facing_direction()
	var right := fwd.cross(Vector3.UP).normalized()
	var strafe_v := h_vel.dot(right)
	var fwd_v := h_vel.dot(fwd)
	var lean_roll := clampf(yaw_rate * 0.055 + strafe_v * 0.022, -0.17, 0.17) * clampf(hs / 4.2, 0.0, 1.0)
	var lean_pitch := clampf(fwd_v * 0.015, -0.06, 0.11) if is_sprinting else 0.0
	var look_pt := global_position + Vector3.UP * EYE_HEIGHT + get_aim_direction() * 14.0
	var has_look := not suppressed and (state == JediState.LOCOMOTION or state == JediState.FORCE_HOLD or state == JediState.FORCE_PUSH)
	_ik_mod.update_ik_inputs(look_pt, has_look, 0.0, lean_roll, lean_pitch, is_on_floor(), suppressed, 0)

	# v1.30.0 A2/A3/A4: Locomotion dynamics, breathing, facial combat intensity, Lightsaber Form & Clash-Lockup!
	var clash_ratio := lightsaber.get_clash_lockup_ratio() if (lightsaber != null and lightsaber.has_method("get_clash_lockup_ratio")) else 0.0
	var in_combat := is_defending or state != JediState.LOCOMOTION or clash_ratio > 0.01 or hs > 3.5
	var combat_intensity := 1.0 if clash_ratio > 0.01 else (0.75 if (state == JediState.ATTACK or is_defending) else (0.45 if in_combat else 0.0))
	_ik_mod.update_locomotion_dynamics(velocity, fwd, is_on_floor(), delta, combat_intensity)
	var form_id := get_lightsaber_form()
	var saber_lit := lightsaber != null and lightsaber.is_ignited and not lightsaber.is_thrown()
	var form_weight := 0.0
	if not suppressed and saber_lit and state == JediState.LOCOMOTION and is_on_floor():
		form_weight = 0.85 if is_defending else clampf(1.0 - hs / 5.5, 0.25, 1.0)
	_ik_mod.update_jedi_combat_pose(form_id, form_weight, clash_ratio)
	_ik_mod.update_wounded_state(health / maxf(max_health, 1.0))
	# v1.31.0 N2: Subtle interruptible Form-specific saber flourish when standing calmly with lit saber
	if not suppressed and saber_lit and state == JediState.LOCOMOTION and is_on_floor() and not is_defending and hs < 0.25 and clash_ratio <= 0.01:
		_idle_flourish_timer += delta
		if _idle_flourish_timer >= 6.5:
			_idle_flourish_timer = 0.0
			_ik_mod.trigger_saber_flourish(form_id)
	else:
		_idle_flourish_timer = 0.0
		if state != JediState.LOCOMOTION or is_defending or hs > 1.2:
			_ik_mod.cancel_flourish()
	if appearance != null and appearance.facial_animator != null and is_instance_valid(appearance.facial_animator):
		appearance.facial_animator.set_combat_intensity(combat_intensity)


func get_lightsaber_form() -> String:
	var col_id := appearance.get_blade_color_id() if appearance != null else str(jedi_profile.get("blade_color", "blue"))
	return CharacterIKModifier.resolve_lightsaber_form(col_id)


func _set_state(new_state: int) -> void:
	if state == new_state:
		_state_time = 0.0
		return
	state = new_state
	_state_time = 0.0
	state_changed.emit(get_state_name())


func get_state_name() -> String:
	return String(JediState.keys()[state]).to_lower()


func _set_horizontal(v: Vector3) -> void:
	velocity.x = v.x
	velocity.z = v.z


func _accelerate_horizontal(desired: Vector3, delta: float) -> void:
	var h := Vector3(velocity.x, 0.0, velocity.z)
	var accel := AIR_ACCEL
	if is_on_floor():
		if desired.length_squared() < 0.0001:
			accel = GROUND_DECEL
		elif is_sprinting and desired.length() > RUN_SPEED + 0.2:
			accel = SPRINT_ACCEL
		else:
			accel = GROUND_ACCEL
		var h_len := h.length()
		if h_len > 3.2 and desired.length_squared() > 0.01:
			if (h / h_len).dot(desired.normalized()) < -0.35:
				accel *= PIVOT_BRAKE_MULT
	h = h.move_toward(desired, accel * delta)
	velocity.x = h.x
	velocity.z = h.z


func _update_vertical(delta: float) -> void:
	if state == JediState.DODGE and _is_air_dash:
		# Momentary Force levitation glide during mid-air Force Dash (no mid-air drop or roll).
		velocity.y = maxf(velocity.y - get_gravity_strength() * 0.14 * delta, -0.6)
		return
	if _jump_boosting:
		if _jump_input_held and _jump_hold_time < JUMP_HOLD_MAX and velocity.y > 0.0:
			var boost_dt := minf(delta, JUMP_HOLD_MAX - _jump_hold_time)
			velocity.y += JUMP_HOLD_BOOST_ACCEL * boost_dt
			_jump_hold_time += delta
		else:
			_jump_boosting = false
	if not is_on_floor() or velocity.y > 0.0:
		var mult := FALL_GRAVITY_MULT if velocity.y < 0.0 else 1.0
		velocity.y -= get_gravity_strength() * mult * delta


func _try_start_jump() -> void:
	if _jump_buffer_timer <= 0.0 or _coyote_timer <= 0.0:
		return
	velocity.y = JUMP_VELOCITY
	# Match horizontal leap carry cleanly to the Force Jump launch animation while keeping full air steering.
	var horiz := Vector3(velocity.x, 0.0, velocity.z)
	var h_spd := horiz.length()
	if h_spd > 1.5:
		var boosted := minf(h_spd + 0.65, SPRINT_SPEED)
		var nh := (horiz / h_spd) * boosted
		velocity.x = nh.x
		velocity.z = nh.z
	elif _move_world.length() > 0.25:
		var mdir := _flat(_move_world)
		velocity.x = mdir.x * WALK_SPEED * 1.15
		velocity.z = mdir.z * WALK_SPEED * 1.15
	_jump_boosting = true
	_jump_hold_time = 0.0
	_jump_buffer_timer = 0.0
	_coyote_timer = 0.0
	if play_first_available(PackedStringArray(["jedi_jump_launch", "jedi_jump"]), 0.06, true) != "":
		_anim_lock_timer = 0.16
	_pulse_robe_wind(Vector3.DOWN * 6.5 - get_facing_direction() * 3.5)


# ------------------------------------------------------------------------------
# LOCOMOTION
# ------------------------------------------------------------------------------

func _tick_locomotion(delta: float) -> void:
	var defending := _defend_input
	is_defending = defending
	var mag := clampf(_move_world.length(), 0.0, 1.0)
	var dir := _move_world.normalized() if mag > 0.08 else Vector3.ZERO
	var target_speed := 0.0
	if mag > 0.08:
		_sprint_idle_time = 0.0
		if is_player_controlled and not jedi_ai_override and GameConfig.auto_sprint_enabled and mag >= 0.78 and not defending:
			is_sprinting = true
		if defending:
			target_speed = DEFEND_WALK_SPEED
		elif is_sprinting:
			target_speed = SPRINT_SPEED
		elif mag >= RUN_STICK_THRESHOLD:
			target_speed = RUN_SPEED
		else:
			target_speed = WALK_SPEED * clampf(mag / RUN_STICK_THRESHOLD, 0.55, 1.0)
	else:
		_sprint_idle_time += delta
		if _sprint_idle_time > 0.3:
			is_sprinting = false
	if _land_recover_timer > 0.0:
		target_speed *= 0.65
	if not is_on_floor():
		# Responsive mid-air Force Jump directional control: preserve takeoff momentum when stick is released,
		# and steer cleanly toward desired air velocity when directional input is held.
		if mag > 0.08:
			var air_cap := maxf(target_speed, RUN_SPEED if not defending else DEFEND_WALK_SPEED)
			_accelerate_horizontal(dir * air_cap, delta)
		else:
			var air_h := Vector3(velocity.x, 0.0, velocity.z).move_toward(Vector3.ZERO, 2.2 * delta)
			velocity.x = air_h.x
			velocity.z = air_h.z
	else:
		_accelerate_horizontal(dir * target_speed, delta)
	if defending:
		face_direction(_get_aim_flat(), delta, DEFEND_TURN_SPEED)
	elif mag > 0.08:
		var turn_spd := AIR_TURN_SPEED if not is_on_floor() else (SPRINT_TURN_SPEED if is_sprinting else TURN_SPEED)
		face_direction(dir, delta, turn_spd)
	elif vr_rig != null and is_instance_valid(vr_rig) and "xr_camera" in vr_rig:
		var xcam := vr_rig.get("xr_camera") as Node3D
		if xcam != null and xcam.is_inside_tree():
			var h_fwd := _flat(-xcam.global_basis.z)
			if h_fwd.length_squared() > 0.001:
				face_direction(h_fwd, delta, 8.5)
	elif aim_direction_override.length_squared() > 0.0001 and (not is_player_controlled or jedi_ai_override):
		face_direction(aim_direction_override, delta, IDLE_AIM_TURN_SPEED)
	_try_start_jump()
	_update_locomotion_anim(defending, dir)
	_try_queued_actions()


func _update_locomotion_anim(defending: bool, move_dir: Vector3) -> void:
	if _anim_lock_timer > 0.0:
		if anim_player != null:
			anim_player.speed_scale = 1.0
		return
	if not is_on_floor():
		if anim_player != null:
			anim_player.speed_scale = 1.0
		if velocity.y > 1.2:
			play_first_available(PackedStringArray(["jedi_jump_launch", "jedi_jump_air", "jedi_jump"]), 0.12)
		elif velocity.y > -1.0:
			play_first_available(PackedStringArray(["jedi_jump_air", "jedi_fall"]), 0.15)
		else:
			play_first_available(PackedStringArray(["jedi_fall", "jedi_jump_air"]), 0.15)
		return
	var speed := Vector2(velocity.x, velocity.z).length()
	var chosen := ""
	var f := get_facing_direction()
	var r := f.cross(Vector3.UP).normalized()
	var h_vel := Vector3(velocity.x, 0.0, velocity.z)
	var fwd_n := clampf(h_vel.dot(f) / SPRINT_SPEED, -1.0, 1.0)
	var strafe_n := clampf(h_vel.dot(r) / RUN_SPEED, -1.0, 1.0)
	if defending:
		if speed > 0.4:
			var side := move_dir.dot(f.cross(Vector3.UP))
			if absf(side) > absf(move_dir.dot(f)):
				chosen = "jedi_strafe_r" if side > 0.0 else "jedi_strafe_l"
			else:
				chosen = "jedi_walk_guard"
		else:
			chosen = "jedi_guard_idle"
	elif speed > 6.2:
		chosen = "jedi_sprint"
	elif speed > 3.1:
		chosen = "jedi_run"
	elif speed > 0.35:
		chosen = "jedi_walk"
	else:
		chosen = "jedi_idle_ready"
	if not has_anim(chosen):
		chosen = "jedi_idle_ready" if has_anim("jedi_idle_ready") else "jedi_idle"
	var ref_spd := get_anim_ground_speed(chosen, 0.0)
	var spd_scale := clampf(speed / ref_spd, 0.8, 1.3) if (ref_spd > 0.1 and speed > 0.35) else 1.0
	if has_animation_tree():
		var upper_clip := _pick_first_existing_clip(["jedi_guard_idle", "jedi_walk_guard", "jedi_deflect_mid", "jedi_idle_ready"]) if defending else ""
		var upper_w := 0.92 if defending else 0.0
		update_locomotion_blend_space(Vector2(strafe_n, fwd_n), spd_scale, chosen, upper_clip, upper_w)
	else:
		play_first_available(PackedStringArray([chosen, "jedi_idle_ready", "jedi_idle"]), 0.16)
		set_anim_speed_scale(spd_scale)


func _try_queued_actions() -> void:
	if _queued_action == "":
		return
	var action := _queued_action
	var consumed := true
	match action:
		"light":
			_start_light_attack()
		"heavy":
			_start_heavy_attack()
		"dodge":
			consumed = _start_dodge()
		"grab":
			_start_force_grab()
		"push":
			_start_force_push()
		"pull":
			_start_force_pull()
		"saber_throw":
			consumed = start_saber_throw()
	if consumed and _queued_action == action:
		_queued_action = ""


# ------------------------------------------------------------------------------
# ATTACKS
# ------------------------------------------------------------------------------

func _start_light_attack() -> void:
	if lightsaber != null and lightsaber.is_thrown():
		lightsaber.recall_throw()
		return
	if not is_on_floor() and _air_time >= FORCE_SLAM_MIN_AIR_TIME:
		_start_force_slam()
		return
	var hs := Vector2(velocity.x, velocity.z).length()
	var is_sprint_slash := is_sprinting and hs >= SPRINT_SLASH_MIN_SPEED
	_last_attack_was_sprint_slash = is_sprint_slash
	if _combo_reset_timer <= 0.0:
		_combo_index = 0
	var data: Dictionary = LIGHT_ATTACKS[_combo_index]
	var dmg := LIGHT_DAMAGE + (SPRINT_SLASH_BONUS_DAMAGE if is_sprint_slash else 0.0)
	_begin_attack(data, dmg, "light")
	_lunge_speed_cur = LUNGE_SPEED * (SPRINT_SLASH_LUNGE_MULT if is_sprint_slash else 1.0)
	_lunge_timer = LUNGE_TIME * (SPRINT_SLASH_TIME_MULT if is_sprint_slash else 1.0)
	if is_sprint_slash and _has_local_input() and camera_rig != null and camera_rig.has_method("add_fov_punch"):
		camera_rig.call("add_fov_punch", 2.2)
	_combo_index = (_combo_index + 1) % LIGHT_ATTACKS.size()
	_combo_reset_timer = (float(data["duration"]) / LIGHT_TEMPO) + COMBO_RESET_TIME
	var swing_pitch := lightsaber.get_swing_pitch() if (lightsaber != null and lightsaber.has_method("get_swing_pitch")) else 1.0
	AudioManager.play_3d("saber_swing_light", global_position + Vector3.UP * 1.2, -3.0, 0.05, swing_pitch * (1.08 if is_sprint_slash else 1.0))
	var swing_side := _lunge_dir.cross(Vector3.UP)
	var arc_sign := -1.0 if (_combo_index == 1) else 1.0
	var swing_wind := -_lunge_dir * (10.5 if is_sprint_slash else 5.8) + swing_side * (5.6 * arc_sign) + Vector3.UP * (2.6 if is_sprint_slash else 1.4)
	_pulse_robe_wind(swing_wind)


func _start_heavy_attack() -> void:
	if lightsaber != null and lightsaber.is_thrown():
		lightsaber.recall_throw()
		return
	if not is_on_floor() and _air_time >= FORCE_SLAM_MIN_AIR_TIME:
		_start_force_slam()
		return
	if try_start_takedown_finisher():
		return
	_last_attack_was_sprint_slash = false
	_begin_attack(HEAVY_ATTACK, HEAVY_DAMAGE, "heavy")
	_combo_index = 0
	_combo_reset_timer = 0.0
	_lunge_timer = 0.0
	_lunge_speed_cur = LUNGE_SPEED
	_pulse_robe_wind(-_lunge_dir * 7.8 + _lunge_dir.cross(Vector3.UP) * 6.8 + Vector3.UP * 2.8)


## v1.31.0 N3: Brisk 0.55 s i-framed Close-Range Takedown Finisher against staggered / low-HP / Force-Held troopers!
## Fully compatible with Exact-Plane Dismemberment (delivers a crisp diagonal slash vector).
func try_start_takedown_finisher(explicit_target: CharacterBase = null) -> bool:
	if is_dead or state != JediState.LOCOMOTION or not is_on_floor() or not is_inside_tree():
		return false
	if lightsaber == null or lightsaber.is_thrown():
		return false
	var candidate: CharacterBase = explicit_target
	if candidate == null:
		var best_d := FINISHER_RANGE
		var aim_f := _get_aim_flat()
		for n in get_tree().get_nodes_in_group("character"):
			var c := n as CharacterBase
			if c == null or c == self or c.is_dead or c.team == team:
				continue
			var diff := c.global_position - global_position
			diff.y = 0.0
			var d := diff.length()
			if d > best_d or d < 0.05:
				continue
			if (diff / d).dot(aim_f) < 0.30:
				continue
			var is_vulnerable := c.stun_timer > 0.0 or c.is_force_held or c.is_force_grabbed \
				or (c.health / maxf(c.max_health, 1.0)) <= 0.35
			if not is_vulnerable and c.has_method("get_hit_reaction_modifier"):
				var hrm: Variant = c.call("get_hit_reaction_modifier")
				if hrm != null and is_instance_valid(hrm) and hrm.has_method("is_reacting") and bool(hrm.call("is_reacting")):
					is_vulnerable = true
			if is_vulnerable:
				best_d = d
				candidate = c
	if candidate == null or not is_instance_valid(candidate) or candidate.is_dead or candidate.team == team:
		return false
	_ensure_saber_ignited()
	lightsaber.end_swing()
	_queued_action = ""
	_finisher_target = candidate
	_finisher_struck = false
	_finisher_count += 1
	invulnerable_timer = maxf(invulnerable_timer, FINISHER_DURATION + 0.04)
	is_defending = false
	is_sprinting = false
	set_root_motion_enabled(false)
	var to_t := _flat(candidate.global_position - global_position)
	if to_t.length_squared() > 0.0001:
		face_direction(to_t, 0.0, 0.0)
	_set_state(JediState.FINISHER)
	play_first_available(PackedStringArray(["jedi_attack_heavy", "jedi_attack_light_3", "jedi_attack_stab"]), 0.05, true)
	set_anim_speed_scale(1.55)
	var sw_p := lightsaber.get_swing_pitch() if lightsaber.has_method("get_swing_pitch") else 1.0
	AudioManager.play_3d("saber_swing_heavy", global_position + Vector3.UP * 1.25, -1.5, 0.04, sw_p * 1.12)
	_pulse_robe_wind(-get_facing_direction() * 9.5 + Vector3.UP * 3.0)
	attack_started.emit("finisher")
	return true


func _tick_finisher(delta: float) -> void:
	_accelerate_horizontal(Vector3.ZERO, delta)
	if _finisher_target != null and is_instance_valid(_finisher_target) and not _finisher_target.is_dead:
		var to_t := _finisher_target.global_position - global_position
		var flat_t := Vector3(to_t.x, 0.0, to_t.z)
		var d := flat_t.length()
		if d > 0.05:
			face_direction(flat_t / d, delta, 18.0)
			if not _finisher_struck and d > 1.32:
				_set_horizontal((flat_t / d) * minf((d - 1.22) * 8.5, 6.5))
	if not _finisher_struck and _state_time >= FINISHER_STRIKE_TIME:
		_finisher_struck = true
		if _finisher_target != null and is_instance_valid(_finisher_target) and not _finisher_target.is_dead and lightsaber != null:
			var f_fwd := get_facing_direction()
			var f_right := f_fwd.cross(Vector3.UP).normalized()
			var diag_slash := (f_right * 0.78 + Vector3.DOWN * 0.62).normalized()
			_finisher_target.set_pending_hit_context("heavy", diag_slash)
			lightsaber.strike_target(_finisher_target, FINISHER_DAMAGE, _finisher_target.get_chest_position(), "heavy", HEAVY_KNOCKBACK)
			var is_vr := vr_rig != null and is_instance_valid(vr_rig) and XRManager.is_vr_active()
			if not is_vr:
				trigger_hitstop(JEDI_HITSTOP_SEC)
			if _has_local_input() and camera_rig != null:
				camera_rig.add_shake(0.38)
				if camera_rig.has_method("add_fov_punch"):
					camera_rig.call("add_fov_punch", 2.8)
	if _state_time >= FINISHER_DURATION:
		set_anim_speed_scale(1.0)
		_finisher_target = null
		_set_state(JediState.LOCOMOTION)


func get_finisher_count() -> int:
	return _finisher_count


## Throws the ignited lightsaber in a spinning boomerang arc (costs 25 Force, 18 m range).
func start_saber_throw(custom_dir: Vector3 = Vector3.ZERO) -> bool:
	if is_dead or lightsaber == null or lightsaber.is_thrown() or _saber_throw_cd > 0.0:
		return false
	if force != null and not force.spend(SABER_THROW_FORCE_COST):
		return false
	var dir := custom_dir.normalized() if custom_dir.length_squared() > 0.0001 else get_aim_direction()
	if dir.length_squared() < 0.0001:
		dir = get_facing_direction()
	var origin := global_position + Vector3.UP * 1.32 + dir * 0.65
	if not lightsaber.launch_throw(origin, dir, SABER_THROW_RANGE, SABER_THROW_SPEED):
		return false
	_saber_throw_cd = SABER_THROW_COOLDOWN
	face_direction(_flat(dir), 0.0, 0.0)
	play_first_available(PackedStringArray(["jedi_force_push_release", "jedi_attack_light_1"]), 0.05, true)
	_anim_lock_timer = 0.24
	if _has_local_input() and camera_rig != null and camera_rig.has_method("add_fov_punch"):
		camera_rig.call("add_fov_punch", 2.0)
	_pulse_robe_wind(dir * 8.5 + Vector3.UP * 1.8)
	attack_started.emit("saber_throw")
	return true


func is_saber_thrown() -> bool:
	return lightsaber != null and lightsaber.is_thrown()


func get_saber_throw_cooldown() -> float:
	return _saber_throw_cd


func was_last_attack_sprint_slash() -> bool:
	return _last_attack_was_sprint_slash


## Force-Jump Slam Attack: plunges straight down from mid-air into a 5.5 m radial Force-Plasma shockwave.
func _start_force_slam() -> void:
	_ensure_saber_ignited()
	if lightsaber != null:
		lightsaber.end_swing()
	_queued_action = ""
	_jump_boosting = false
	_slam_detonated = false
	_slam_dir = _soft_lock_direction()
	face_direction(_slam_dir, 0.0, 0.0)
	_set_state(JediState.FORCE_SLAM)
	is_defending = false
	is_sprinting = false
	set_root_motion_enabled(false)
	velocity.x = _slam_dir.x * 4.5
	velocity.z = _slam_dir.z * 4.5
	velocity.y = -FORCE_SLAM_PLUNGE_SPEED
	play_first_available(PackedStringArray(["jedi_attack_heavy", "jedi_fall"]), 0.05, true)
	AudioManager.play_3d("saber_swing_heavy", global_position + Vector3.UP * 1.2, -2.0, 0.06, 0.90)
	_pulse_robe_wind(Vector3.UP * 11.0 - _slam_dir * 6.0)
	attack_started.emit("force_slam")


func _tick_force_slam(delta: float) -> void:
	if not _slam_detonated:
		velocity.y = minf(velocity.y - get_gravity_strength() * 1.5 * delta, -FORCE_SLAM_PLUNGE_SPEED)
		if is_on_floor() or _state_time >= 1.4:
			_detonate_force_slam()
	else:
		_accelerate_horizontal(Vector3.ZERO, delta)
		if _state_time >= 0.42:
			_set_state(JediState.LOCOMOTION)


func _detonate_force_slam() -> void:
	_slam_detonated = true
	_state_time = 0.0
	velocity = Vector3.ZERO
	var origin := global_position + Vector3.UP * 0.25
	var blade_col := lightsaber.blade_color if lightsaber != null else Color(0.24, 0.68, 1.0)
	AudioManager.play_3d("force_slam_boom", origin, -1.0, 0.05)
	if AudioManager.has_method("report_noise"):
		AudioManager.report_noise(origin, 42.0, team)
	VfxManager.spawn_force_ring(origin, Vector3.UP, FORCE_SLAM_RADIUS * 1.15)
	VfxManager.spawn_impact_flash(origin + Vector3.UP * 0.2, blade_col.lerp(Color(0.85, 0.92, 1.0), 0.45), 6.5, 7.2, 0.22)
	VfxManager.spawn_spark_burst(origin + Vector3.UP * 0.12, blade_col.lerp(Color(1.0, 0.86, 0.52), 0.5), 26, Vector3.UP, 68.0)
	_pulse_robe_wind(Vector3.UP * 9.5 - _slam_dir * 8.5)
	if is_inside_tree():
		RobeClothModifier.broadcast_force_gust(get_tree(), origin, Vector3.UP, 22.0, FORCE_SLAM_RADIUS + 4.5)
	if _has_local_input() and camera_rig != null:
		camera_rig.add_shake(0.55)
		if camera_rig.has_method("add_landing_dip"):
			camera_rig.call("add_landing_dip", 0.30)
	if _has_local_input() and is_inside_tree():
		var lvl_slam := get_tree().get_first_node_in_group("temple_level")
		if lvl_slam != null:
			var hud_slam := lvl_slam.get_node_or_null("HUD")
			if hud_slam != null and hud_slam.has_method("trigger_combat_fx_pulse"):
				hud_slam.call("trigger_combat_fx_pulse", 0.78, blade_col, 0.42)
	if not is_inside_tree():
		return
	var r2 := FORCE_SLAM_RADIUS * FORCE_SLAM_RADIUS
	for n in get_tree().get_nodes_in_group("character"):
		var c := n as CharacterBase
		if c == null or c == self or c.is_dead or c.team == team:
			continue
		var diff := c.global_position - global_position
		if diff.length_squared() > r2:
			continue
		var flat_d := Vector3(diff.x, 0.0, diff.z)
		var away := flat_d.normalized() if flat_d.length_squared() > 0.0001 else get_facing_direction()
		var falloff := clampf(1.0 - (diff.length() / FORCE_SLAM_RADIUS) * 0.35, 0.55, 1.0)
		var launch_v := away * (FORCE_SLAM_LAUNCH_SPEED * falloff) + Vector3.UP * (5.2 * falloff)
		c.set_pending_damage_kind("force")
		c.set_pending_hit_context("heavy", away)
		c.apply_damage(FORCE_SLAM_DAMAGE * falloff, self, c.get_chest_position(), launch_v)
		if not c.is_dead and c.has_method("launch_as_thrown"):
			c.launch_as_thrown(launch_v, self)
	var prop_r2 := (FORCE_SLAM_RADIUS + 0.8) * (FORCE_SLAM_RADIUS + 0.8)
	for pn in get_tree().get_nodes_in_group("physics_prop"):
		var prop := pn as PhysicsProp
		if prop == null or not is_instance_valid(prop):
			continue
		var diff_p := prop.global_position - global_position
		if diff_p.length_squared() > prop_r2:
			continue
		var pdir := (diff_p.normalized() + Vector3.UP * 0.45).normalized()
		if prop.has_method("take_prop_damage"):
			prop.call("take_prop_damage", 120.0, prop.global_position, pdir * 13.0)
		else:
			prop.apply_impulse(pdir * prop.mass * 8.5)


func _begin_attack(data: Dictionary, damage: float, kind: String) -> void:
	_ensure_saber_ignited()
	if lightsaber != null:
		lightsaber.end_swing()
	_queued_action = ""
	_set_state(JediState.ATTACK)
	_attack_data = data
	_attack_damage = damage
	_attack_kind = kind
	_attack_window_open = false
	_attack_window_done = false
	is_defending = false
	is_sprinting = false
	_lunge_dir = _soft_lock_direction()
	face_direction(_lunge_dir, 0.0, 0.0)
	set_root_motion_enabled(true)
	var tempo := LIGHT_TEMPO if kind == "light" else HEAVY_TEMPO
	set_anim_speed_scale(tempo)
	play_anim(str(data["anim"]), 0.06, true)
	attack_started.emit(kind)


func _tick_attack(delta: float) -> void:
	var anim_name := str(_attack_data["anim"])
	var tempo := LIGHT_TEMPO if _attack_kind == "light" else HEAVY_TEMPO
	var t := _state_time * tempo
	if anim_player != null and anim_player.current_animation == anim_name and anim_player.is_playing():
		t = anim_player.current_animation_position
	var active_start := float(_attack_data["active_start"])
	var active_end := float(_attack_data["active_end"])
	var combo_open := maxf(float(_attack_data["combo_open"]), active_end)
	var duration := float(_attack_data["duration"])
	var too_close := false
	if _soft_lock_target != null and is_instance_valid(_soft_lock_target) and not _soft_lock_target.is_dead:
		var dist := Vector2(_soft_lock_target.global_position.x - global_position.x, _soft_lock_target.global_position.z - global_position.z).length()
		too_close = dist <= SOFT_LOCK_STOP_DIST
	if _attack_kind == "light":
		if _lunge_timer > 0.0 and not too_close:
			_lunge_timer -= delta
			_set_horizontal(_lunge_dir * _lunge_speed_cur)
		else:
			_lunge_timer = 0.0
			_accelerate_horizontal(Vector3.ZERO, delta)
	else:
		if t < active_start:
			_lunge_dir = _soft_lock_direction()
			face_direction(_lunge_dir, delta, ATTACK_TURN_SPEED)
		if t >= HEAVY_LUNGE_START and t < HEAVY_LUNGE_END and not too_close:
			_set_horizontal(_lunge_dir * HEAVY_LUNGE_SPEED)
		else:
			_accelerate_horizontal(Vector3.ZERO, delta)

	if not _attack_window_open and not _attack_window_done and t >= active_start:
		_attack_window_open = true
		var is_finisher := _attack_kind == "light" and anim_name == "jedi_attack_light_3"
		var swing_kind := "combo_finisher" if is_finisher else _attack_kind
		var kb := LIGHT_FINISHER_KNOCKBACK if is_finisher else (LIGHT_KNOCKBACK if _attack_kind == "light" else HEAVY_KNOCKBACK)
		if lightsaber != null:
			lightsaber.begin_swing(_attack_damage, swing_kind, kb)
		if _attack_kind == "heavy":
			var heavy_pitch := lightsaber.get_swing_pitch() if (lightsaber != null and lightsaber.has_method("get_swing_pitch")) else 1.0
			AudioManager.play_3d("saber_swing_heavy", global_position + Vector3.UP * 1.2, -2.0, 0.05, heavy_pitch)
	if _attack_window_open and t >= active_end:
		_attack_window_open = false
		_attack_window_done = true
		if lightsaber != null:
			lightsaber.end_swing()

	if t >= combo_open and _queued_action != "":
		if _queued_action == "light" and _attack_kind == "light" and _combo_index != 0:
			_start_light_attack()
			return
		if _queued_action == "heavy":
			_start_heavy_attack()
			return
	if _attack_window_done:
		if _queued_action == "dodge" and _dodge_cooldown <= 0.0:
			_end_attack()
			_try_queued_actions()
			return
		if _queued_action == "grab" or _queued_action == "push" or _queued_action == "pull":
			_end_attack()
			_try_queued_actions()
			return
	if _state_time * tempo >= duration:
		_end_attack()


func _end_attack() -> void:
	if lightsaber != null:
		lightsaber.end_swing()
	set_root_motion_enabled(false)
	set_anim_speed_scale(1.0)
	_soft_lock_target = null
	_attack_window_open = false
	_set_state(JediState.LOCOMOTION)


## Soft lock-on: nearest living enemy within 3.6 m roughly in the intended direction.
func _soft_lock_direction() -> Vector3:
	_soft_lock_target = null
	var pref := _flat(_move_world) if _move_world.length() > 0.2 else _get_aim_flat()
	if pref.length_squared() < 0.0001:
		pref = get_facing_direction()
	if not is_inside_tree():
		return pref
	var best: CharacterBase = null
	var best_d := SOFT_LOCK_RANGE
	for n in get_tree().get_nodes_in_group("character"):
		var c := n as CharacterBase
		if c == null or c == self or c.is_dead or c.team == team:
			continue
		var to := c.global_position - global_position
		to.y = 0.0
		var d := to.length()
		if d > best_d or d < 0.01:
			continue
		if (to / d).dot(pref) < SOFT_LOCK_DOT:
			continue
		best = c
		best_d = d
	if best != null:
		_soft_lock_target = best
		var dir := _flat(best.global_position - global_position)
		if dir.length_squared() > 0.0001:
			return dir
	return pref


func _on_saber_hit(_target: Node, _damage: float, _lethal: bool) -> void:
	var is_vr := vr_rig != null and is_instance_valid(vr_rig) and XRManager.is_vr_active()
	if not is_vr:
		trigger_hitstop(JEDI_HITSTOP_SEC)
	if state == JediState.ATTACK and _attack_kind == "heavy":
		if camera_rig != null:
			camera_rig.add_shake(0.4)
		if _has_local_input() and is_inside_tree():
			var lvl_h := get_tree().get_first_node_in_group("temple_level")
			if lvl_h != null:
				var hud_h := lvl_h.get_node_or_null("HUD")
				if hud_h != null and hud_h.has_method("trigger_combat_fx_pulse"):
					var bcol := lightsaber.blade_color if lightsaber != null else Color(0.32, 0.74, 1.0)
					hud_h.call("trigger_combat_fx_pulse", 0.56, bcol, 0.28)


func _ensure_saber_ignited() -> void:
	if lightsaber != null and not lightsaber.is_ignited:
		lightsaber.ignite()


# ------------------------------------------------------------------------------
# DODGE
# ------------------------------------------------------------------------------

func _start_dodge() -> bool:
	if _dodge_cooldown > 0.0:
		return false
	var airborne := not is_on_floor()
	if airborne and _air_dash_used:
		return false
	var dir := Vector3.ZERO
	if _ai_dodge_dir.length_squared() > 0.01:
		dir = _flat(_ai_dodge_dir)
		_ai_dodge_dir = Vector3.ZERO
	elif _move_world.length() > 0.2:
		dir = _flat(_move_world)
	if dir.length_squared() < 0.0001:
		dir = get_facing_direction() if airborne else -get_facing_direction()
	if lightsaber != null:
		lightsaber.end_swing()
	if force != null:
		force.cancel_push()
	_set_state(JediState.DODGE)
	_dodge_dir = dir
	is_defending = false
	if airborne:
		_is_air_dash = true
		_air_dash_used = true
		_jump_boosting = false
		velocity.y = maxf(velocity.y * 0.25, 0.35)
		invulnerable_timer = AIR_DASH_IFRAMES
		_dodge_cooldown = AIR_DASH_TIME + 0.38
		set_root_motion_enabled(false)
		face_direction(dir, 0.0, 0.0)
		if anim_player != null:
			anim_player.speed_scale = 1.0
		play_first_available(PackedStringArray(["jedi_jump_air", "jedi_jump_launch", "jedi_fall"]), 0.05, true)
		VfxManager.spawn_force_ring(global_position + Vector3.UP * 1.0 - dir * 0.45, -dir, 2.2)
		AudioManager.play_3d("force_pull", global_position + Vector3.UP * 1.0, -6.5, 0.08, 1.32)
		if _has_local_input() and camera_rig != null and camera_rig.has_method("add_fov_punch"):
			camera_rig.call("add_fov_punch", 3.0)
		_pulse_robe_wind(-dir * 13.5 + Vector3.UP * 3.5)
		return true
	_is_air_dash = false
	invulnerable_timer = DODGE_IFRAMES
	_dodge_cooldown = DODGE_TIME + DODGE_COOLDOWN
	set_root_motion_enabled(true)
	if anim_player != null:
		anim_player.speed_scale = 1.0
	var f := get_facing_direction()
	var r := f.cross(Vector3.UP)
	var fd := dir.dot(f)
	var rd := dir.dot(r)
	var anim := "jedi_dodge_f"
	if fd >= absf(rd):
		anim = "jedi_dodge_f"
	elif -fd >= absf(rd):
		anim = "jedi_dodge_b"
	elif rd > 0.0:
		anim = "jedi_dodge_r"
	else:
		anim = "jedi_dodge_l"
	play_first_available(PackedStringArray([anim, "jedi_dodge"]), 0.05, true)
	AudioManager.play_3d("dodge_roll", global_position, -3.0)
	_pulse_robe_wind(-dir * 9.0 + Vector3.UP * 2.2)
	return true


func _end_air_dash_visuals() -> void:
	_is_air_dash = false
	if visual_root != null and is_instance_valid(visual_root) and not is_force_grabbed and not is_force_held:
		visual_root.basis = Basis(Vector3.UP, PI)


func _tick_dodge(_delta: float) -> void:
	if _is_air_dash:
		var k_air := clampf(_state_time / AIR_DASH_TIME, 0.0, 1.0)
		var spd_air := AIR_DASH_SPEED * (1.15 - 0.65 * k_air * k_air)
		_set_horizontal(_dodge_dir * spd_air)
		if visual_root != null and is_instance_valid(visual_root):
			var lean := sin(k_air * PI) * deg_to_rad(20.0)
			# VisualRoot is rotated PI around Y so local +Z faces world -Z forward; +X pitch tilts forward!
			visual_root.basis = Basis(Vector3.UP, PI) * Basis(Vector3.RIGHT, lean)
		if _state_time >= AIR_DASH_TIME or is_on_floor():
			_end_air_dash_visuals()
			velocity.x *= 0.62
			velocity.z *= 0.62
			_set_state(JediState.LOCOMOTION)
		return
	var k := clampf(_state_time / DODGE_TIME, 0.0, 1.0)
	var spd := DODGE_SPEED * pow(sin(k * PI), 0.75) * 1.25
	_set_horizontal(_dodge_dir * spd)
	if _state_time >= DODGE_TIME:
		set_root_motion_enabled(false)
		velocity.x *= 0.35
		velocity.z *= 0.35
		_set_state(JediState.LOCOMOTION)


# ------------------------------------------------------------------------------
# DEFEND & DEFLECT
# ------------------------------------------------------------------------------

func _on_defend_pressed() -> void:
	_ensure_saber_ignited()
	if _defend_whiff_lockout <= 0.0:
		_defend_press_time = _now()
		_defend_whiff_lockout = DEFEND_WHIFF_LOCKOUT
		if _net_online() and not multiplayer.is_server() and _has_local_input() and is_inside_tree():
			rpc_id(1, "_rpc_remote_defend_tap")
	if state == JediState.ATTACK and not _attack_window_open:
		_end_attack()


@rpc("any_peer", "call_remote", "reliable")
func _rpc_remote_defend_tap() -> void:
	if not multiplayer.is_server():
		return
	if multiplayer.get_remote_sender_id() != get_simulation_peer_id():
		return
	_defend_press_time = _now()
	_defend_whiff_lockout = DEFEND_WHIFF_LOCKOUT


func get_hp_regen_cap() -> float:
	var tier := MatchManager.get_jedi_last_stand_tier() if (MatchManager != null and MatchManager.has_method("get_jedi_last_stand_tier")) else 0
	var min_cap := JEDI_HP_REGEN_LAST_STAND_MIN_CAP if tier >= 2 else JEDI_HP_REGEN_MIN_CAP
	return clampf(maxf(hp_regen_cap, maxf(health, min_cap)), 0.0, max_health)


func _get_effective_deflect_cone_deg() -> float:
	var tier := MatchManager.get_jedi_last_stand_tier() if (MatchManager != null and MatchManager.has_method("get_jedi_last_stand_tier")) else 0
	if tier >= 2:
		return 175.0
	if tier == 1:
		return 158.0
	return DEFLECT_CONE_DEG


func _get_effective_perfect_deflect_window() -> float:
	var tier := MatchManager.get_jedi_last_stand_tier() if (MatchManager != null and MatchManager.has_method("get_jedi_last_stand_tier")) else 0
	if tier >= 2:
		return PERFECT_DEFLECT_WINDOW + 0.07
	if tier == 1:
		return PERFECT_DEFLECT_WINDOW + 0.04
	return PERFECT_DEFLECT_WINDOW


## Called by TrooperController._do_melee_hit() when a rifle-butt bash reaches this Jedi.
func try_block_melee(attacker: Node3D, _damage: float, _knockback: Vector3) -> String:
	if is_dead or stun_timer > 0.0 or is_force_grabbed or is_force_held or _thrown_timer > 0.0:
		return "none"
	if vr_rig != null and is_instance_valid(vr_rig):
		var sh = vr_rig.get("saber_handler")
		if sh != null and sh.has_method("try_block_melee"):
			return str(sh.call("try_block_melee", attacker, _damage, _knockback))
		return "none"
	if attacker != null:
		var incoming := _flat(attacker.global_position - global_position)
		if incoming.length_squared() > 0.0001 and incoming.dot(get_facing_direction()) < cos(deg_to_rad(_get_effective_deflect_cone_deg() * 0.5)):
			return "none"
	if _now() - _defend_press_time <= _get_effective_perfect_deflect_window():
		_defend_whiff_lockout = 0.0
		_ensure_saber_ignited()
		trigger_hitstop(JEDI_HITSTOP_SEC)
		AudioManager.play_3d(AudioManager.pick_saber_clash_sfx(), global_position + Vector3.UP * 1.2, -1.0)
		VfxManager.spawn_spark_burst(global_position + Vector3.UP * 1.2 + get_facing_direction() * 0.45, Color(0.85, 0.95, 1.0), 14)
		if _has_local_input() and camera_rig != null:
			camera_rig.add_shake(0.24)
		bolt_deflected.emit("perfect")
		return "perfect"
	if is_defending:
		if force != null and not force.consume_block_bolt():
			_clear_defend_state()
			stun_timer = maxf(stun_timer, ForceSystem.GUARD_BREAK_STUN)
			AudioManager.play_3d("melee_bash", global_position + Vector3.UP * 1.2, -1.5)
			VfxManager.spawn_spark_burst(global_position + Vector3.UP * 1.25 + get_facing_direction() * 0.45, Color(1.0, 0.62, 0.22), 14)
			bolt_deflected.emit("guard_break")
			return "none"
		_ensure_saber_ignited()
		AudioManager.play_3d(AudioManager.pick_saber_clash_sfx(), global_position + Vector3.UP * 1.2, -3.0)
		VfxManager.spawn_spark_burst(global_position + Vector3.UP * 1.2 + get_facing_direction() * 0.45, Color(1.0, 0.85, 0.55), 10)
		bolt_deflected.emit("block")
		return "block"
	return "none"


func _clear_defend_state() -> void:
	is_defending = false
	_defend_input = false
	_ai_defend_hold = false
	_ai_defend_timer = 0.0


## Called by BlasterBolt before it damages this Jedi.
## "perfect" = L1 pressed within 0.22 s before impact (bolt returns to the shooter),
## "block" = L1 held (safe off-angle deflection), "none" = take the hit.
func try_deflect_bolt(bolt: Node3D) -> String:
	if is_dead or bolt == null:
		return "none"
	if stun_timer > 0.0 or is_force_grabbed or is_force_held or _thrown_timer > 0.0:
		return "none"
	# In VR mode, physical blade deflection is resolved strictly by VRLightsaberHandler (no cone auto-block).
	if vr_rig != null and is_instance_valid(vr_rig):
		return "none"
	var incoming := Vector3.ZERO
	var dir_v: Variant = bolt.get("direction")
	if dir_v is Vector3 and (dir_v as Vector3).length_squared() > 0.0001:
		incoming = -(dir_v as Vector3)
	else:
		incoming = bolt.global_position - global_position
	incoming.y = 0.0
	if incoming.length_squared() < 0.0001:
		incoming = get_facing_direction()
	incoming = incoming.normalized()
	var cos_half := cos(deg_to_rad(_get_effective_deflect_cone_deg() * 0.5))
	if incoming.dot(get_facing_direction()) < cos_half:
		return "none"
	var now := _now()
	var incoming_3d := (bolt.global_position - get_chest_position()).normalized()
	if incoming_3d.length_squared() < 0.0001:
		incoming_3d = get_facing_direction()
	if now - _defend_press_time <= _get_effective_perfect_deflect_window():
		_defend_whiff_lockout = 0.0
		_ensure_saber_ignited()
		trigger_hitstop(PERFECT_DEFLECT_HITSTOP)
		_play_deflect_anim(bolt)
		if _ik_mod != null and is_instance_valid(_ik_mod):
			_ik_mod.trigger_directional_deflect(incoming_3d, true)
		if _has_local_input() and camera_rig != null:
			camera_rig.add_shake(0.18)
		bolt_deflected.emit("perfect")
		return "perfect"
	if is_defending:
		if force != null and not force.consume_block_bolt():
			_clear_defend_state()
			stun_timer = maxf(stun_timer, ForceSystem.GUARD_BREAK_STUN)
			AudioManager.play_3d("melee_bash", global_position + Vector3.UP * 1.2, -1.5)
			VfxManager.spawn_spark_burst(global_position + Vector3.UP * 1.25 + get_facing_direction() * 0.45, Color(1.0, 0.62, 0.22), 14)
			if _has_local_input() and camera_rig != null:
				camera_rig.add_shake(0.28)
			bolt_deflected.emit("guard_break")
			return "none"
		_ensure_saber_ignited()
		_play_deflect_anim(bolt)
		if _ik_mod != null and is_instance_valid(_ik_mod):
			_ik_mod.trigger_directional_deflect(incoming_3d, false)
		bolt_deflected.emit("block")
		return "block"
	return "none"


func notify_enemy_killed(kind: String = "saber") -> void:
	if is_dead:
		return
	if force != null:
		force.grant_kill_refill(kind)
	# Battlefront II (2017) Hero Health-on-Kill micro-reward (+18 HP & lifts chipped regen cap)
	if NetworkManager.is_authority() and health < max_health:
		hp_regen_cap = minf(max_health, hp_regen_cap + JEDI_KILL_HEAL_BONUS)
		var prev_hp := health
		health = minf(max_health, health + JEDI_KILL_HEAL_BONUS)
		if health > prev_hp:
			health_changed.emit(health, max_health)
			_net_push_health()


## Optional smart Perfect-Deflect redirect hook for AI Jedi (bends bolts into uncovered / flanking Troopers).
func get_ai_deflect_redirect_target(bolt: Node3D) -> Node3D:
	if is_dead or (is_player_controlled and not jedi_ai_override):
		return null
	var ai := get_node_or_null("JediAI")
	if ai != null and ai.has_method("pick_deflect_redirect_target"):
		var res: Variant = ai.call("pick_deflect_redirect_target", bolt)
		if res is Node3D and is_instance_valid(res):
			return res as Node3D
	return null


@rpc("any_peer", "call_remote", "reliable")
func _rpc_notify_enemy_killed(kill_kind: String) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	notify_enemy_killed(kill_kind)


var _deflect_anim_counter: int = 0


func _play_deflect_anim(bolt: Node3D) -> void:
	if state != JediState.LOCOMOTION:
		return
	var rel := bolt.global_position - global_position
	var right := get_facing_direction().cross(Vector3.UP)
	var side_dot := rel.dot(right)
	_deflect_anim_counter += 1
	var anim := "jedi_deflect_mid"
	if side_dot > 0.20 or (rel.y > DEFLECT_HIGH_HEIGHT and side_dot >= 0.0):
		anim = "jedi_deflect_high_r"
	elif side_dot < -0.20 or (rel.y > DEFLECT_HIGH_HEIGHT and side_dot < 0.0):
		anim = "jedi_deflect_high_l"
	elif _deflect_anim_counter % 3 == 1:
		anim = "jedi_deflect_high_r"
	elif _deflect_anim_counter % 3 == 2:
		anim = "jedi_deflect_high_l"
	play_first_available(PackedStringArray([anim, "jedi_deflect_mid"]), 0.04, true)


# ------------------------------------------------------------------------------
# FORCE POWERS
# ------------------------------------------------------------------------------

func _start_force_grab() -> Node3D:
	if force == null:
		return null
	var t: Node3D = null
	if _ai_grab_target != null and is_instance_valid(_ai_grab_target):
		t = force.grab_begin_target(_ai_grab_target, get_aim_direction())
		_ai_grab_target = null
	if t == null:
		t = force.grab_begin(get_aim_direction())
	if t == null:
		return null
	_ai_grab_floor_y = t.global_position.y
	_grab_fling_dir = Vector3.ZERO
	_grab_fling_timer = 0.0
	_set_state(JediState.FORCE_GRAB)
	is_defending = false
	is_sprinting = false
	play_first_available(PackedStringArray(["jedi_force_grab_hold", "jedi_force_grab"]), 0.1, true)
	if NetworkManager.is_authority():
		BattleDirectorScript.report_event("force_power", global_position)
	if _has_local_input() and camera_rig != null:
		camera_rig.set_force_grab_framing(true, t)
		camera_rig.stick_look_enabled = false
	return t


func _tick_force_grab(delta: float) -> void:
	_accelerate_horizontal(Vector3.ZERO, delta)
	if force == null or not force.is_grabbing():
		_end_force_grab()
		return
	var grabbed := force.grabbed_target
	face_direction(grabbed.global_position - global_position, delta, 8.0)
	var ai_driven := not is_player_controlled or jedi_ai_override
	if ai_driven:
		# Smoothly levitate the grabbed target to 2.2-2.6 m above floor without orbiting sideways.
		var to_grab := _flat(grabbed.global_position - global_position)
		var lift_basis := Basis.looking_at(to_grab if to_grab.length_squared() > 0.001 else get_facing_direction(), Vector3.UP)
		var desired_y := _ai_grab_floor_y + _ai_grab_target_height
		var cur_goal_y := force.get_grab_target_position().y
		var lift_stick_y := clampf(-(desired_y - cur_goal_y) * 1.8, -1.0, 1.0)
		force.grab_update(Vector2.ZERO, Vector2(0.0, lift_stick_y), lift_basis, delta)
	else:
		var ctrl_basis := _get_control_basis()
		force.grab_update(_move_input, _look_input, ctrl_basis, delta)
		var stick_fling := _compute_grab_fling_dir(ctrl_basis)
		var stick_mag := maxf(_move_input.length(), _look_input.length())
		if stick_fling.length_squared() > 0.001:
			# Preserve strong directional (especially vertical UP/DOWN) fling intent against slight thumb relaxation jitter!
			if stick_mag >= 0.42 or _grab_fling_timer <= 0.10 or stick_mag >= _grab_fling_mag * 0.72:
				_grab_fling_dir = stick_fling
				_grab_fling_mag = stick_mag
				_grab_fling_timer = 0.30
		else:
			_grab_fling_timer = maxf(_grab_fling_timer - delta, 0.0)
			if _grab_fling_timer <= 0.0:
				_grab_fling_mag = 0.0
	if _queued_action == "push" or (ai_driven and not _grab_input and _ai_grab_throw):
		_queued_action = ""
		var throw_dir := get_aim_direction()
		if not ai_driven:
			var stick_dir := _compute_grab_fling_dir(_get_control_basis())
			if stick_dir.length_squared() > 0.001:
				throw_dir = stick_dir
			elif _grab_fling_timer > 0.0 and _grab_fling_dir.length_squared() > 0.001:
				throw_dir = _grab_fling_dir
		force.grab_throw(throw_dir)
		_end_force_grab()
		_start_force_cast("jedi_force_push_release")
		if camera_rig != null:
			camera_rig.add_shake(0.35)
		return
	if not _grab_input:
		if not ai_driven:
			var fling_dir := _compute_grab_fling_dir(_get_control_basis())
			var live_mag := maxf(_move_input.length(), _look_input.length())
			if _grab_fling_timer > 0.0 and _grab_fling_dir.length_squared() > 0.001 and (fling_dir.length_squared() <= 0.001 or (live_mag < 0.35 and _grab_fling_mag >= 0.48)):
				fling_dir = _grab_fling_dir
			if fling_dir.length_squared() > 0.001:
				var speed_mult := 1.0
				if fling_dir.y <= -0.65:
					speed_mult = 1.15
				elif fling_dir.y >= 0.65:
					speed_mult = 1.08
				force.grab_release_with_velocity(fling_dir * (ForceSystem.GRAB_THROW_SPEED * speed_mult))
				_end_force_grab()
				_start_force_cast("jedi_force_push_release")
				if camera_rig != null:
					camera_rig.add_shake(0.34 if absf(fling_dir.y) >= 0.65 else 0.28)
				return
		force.grab_release(Vector3.ZERO, true)
		_end_force_grab()


## Computes a 3D Force-Throw direction from BOTH sticks (Left Stick: lateral + forward/back;
## Right Stick: lateral + vertical skyward launch / floor-slam) in camera-relative space.
func _compute_grab_fling_dir(ctrl_basis: Basis) -> Vector3:
	var has_left := _move_input.length() >= 0.16
	var has_right := _look_input.length() >= 0.16
	if not has_left and not has_right:
		return Vector3.ZERO
	var ctrl_right := _flat(ctrl_basis.x)
	var ctrl_fwd := _flat(-ctrl_basis.z)
	var lat := clampf((_move_input.x if has_left else 0.0) + (_look_input.x if has_right else 0.0), -1.0, 1.0)
	var fwd := (-_move_input.y) if has_left else 0.0
	var horiz := ctrl_right * lat + ctrl_fwd * fwd
	var has_right_vert := has_right and absf(_look_input.y) >= 0.18
	if has_right_vert:
		var raw_vert := -_look_input.y  # Physical Stick Up (-Y) -> +UP skyward launch; Stick Down (+Y) -> -UP floor slam
		# Give strong vertical deflections (UP / DOWN) unmistakable skyward launch / floor-slam dominance!
		var vert := raw_vert * (1.45 if absf(_look_input.y) >= 0.35 else 1.10)
		var horiz_weight := 0.55 if absf(_look_input.y) >= 0.50 else 1.0
		var fwd_assist := (0.28 if raw_vert > 0.0 else 0.24) if horiz.length_squared() < 0.06 else 0.0
		var v3 := horiz * horiz_weight + ctrl_fwd * fwd_assist + Vector3.UP * vert
		return v3.normalized() if v3.length_squared() > 0.0001 else Vector3.ZERO
	if horiz.length_squared() <= 0.0001:
		return Vector3.ZERO
	return (horiz.normalized() + Vector3.UP * 0.24).normalized()


func _end_force_grab() -> void:
	_ai_grab_target = null
	_grab_fling_dir = Vector3.ZERO
	_grab_fling_timer = 0.0
	_grab_fling_mag = 0.0
	if camera_rig != null:
		camera_rig.set_force_grab_framing(false)
		camera_rig.stick_look_enabled = true
	if state == JediState.FORCE_GRAB:
		_set_state(JediState.LOCOMOTION)


func _start_force_push() -> bool:
	if force == null or not force.push_begin():
		return false
	_set_state(JediState.FORCE_PUSH)
	is_sprinting = false
	if NetworkManager.is_authority():
		BattleDirectorScript.report_event("force_power", global_position)
	play_first_available(PackedStringArray(["jedi_force_push_charge", "jedi_force_push_release"]), 0.1, true)
	return true


func _tick_force_push(delta: float) -> void:
	face_direction(_get_aim_flat(), delta, 10.0)
	var mag := clampf(_move_world.length(), 0.0, 1.0)
	var desired := _flat(_move_world) * PUSH_CHARGE_WALK_SPEED * mag if mag > 0.08 else Vector3.ZERO
	_accelerate_horizontal(desired, delta)
	var charge := force.push_charge(delta)
	if _has_local_input() and camera_rig != null:
		camera_rig.add_shake(0.5 * charge * delta)
	if not _push_input:
		_ai_push_charging = false
		var used := force.push_release(get_aim_direction())
		_start_force_cast("jedi_force_push_release")
		if used > 0.0 and _has_local_input() and camera_rig != null:
			camera_rig.add_shake(0.25 + 0.3 * used)


func broadcast_force_push_vfx(origin: Vector3, aim: Vector3, push_range: float, half_angle_deg: float, charge: float) -> void:
	if _net_online() and is_inside_tree():
		rpc("_rpc_play_force_push_vfx", origin, aim, push_range, half_angle_deg, charge)


func broadcast_vr_saber_swing(kind: String, tip_pos: Vector3, pitch: float) -> void:
	if _net_online() and is_inside_tree():
		rpc("_rpc_vr_saber_swing", kind, tip_pos, pitch)


@rpc("any_peer", "call_remote", "unreliable")
func _rpc_vr_saber_swing(kind: String, tip_pos: Vector3, pitch: float) -> void:
	var sender := multiplayer.get_remote_sender_id()
	if sender != get_simulation_peer_id() and sender != 1:
		return
	var sfx_name := "saber_swing_light" if kind == "light" else "saber_swing_heavy"
	AudioManager.play_3d(sfx_name, tip_pos, -4.0 if kind == "light" else -1.5, 0.04, clampf(pitch, 0.75, 1.45))


func _process(_delta: float) -> void:
	if has_active_remote_vr_pose() and vr_rig == null:
		_sync_remote_vr_saber()


func _process_remote_interpolation(delta: float) -> void:
	super(delta)
	_sync_remote_vr_saber()


func _sync_remote_vr_saber() -> void:
	if lightsaber != null and is_instance_valid(lightsaber) and not is_dead:
		if has_active_remote_vr_pose():
			lightsaber.visible = not is_remote_vr_saber_holstered()
			var dom_xf := get_remote_vr_dom_world_transform()
			var pitch_b := Basis.from_euler(Vector3(deg_to_rad(GameConfig.vr_saber_pitch_deg), 0.0, 0.0))
			var target_b := (dom_xf.basis * pitch_b).orthonormalized()
			if is_remote_vr_two_handed():
				var off_xf := get_remote_vr_off_world_transform()
				var dir_v := dom_xf.origin - off_xf.origin
				if dir_v.length_squared() > 0.0004:
					var y_ax := dir_v.normalized()
					var x_ax := y_ax.cross(dom_xf.basis.z)
					if x_ax.length_squared() < 0.0001:
						x_ax = y_ax.cross(Vector3.RIGHT)
					x_ax = x_ax.normalized()
					target_b = Basis(x_ax, y_ax, x_ax.cross(y_ax).normalized())
			lightsaber.top_level = true
			lightsaber.global_transform = Transform3D(target_b, dom_xf.origin)
		elif lightsaber.top_level:
			lightsaber.top_level = false
			lightsaber.visible = true
			_mount_lightsaber()


@rpc("any_peer", "call_remote", "unreliable")
func _rpc_play_force_push_vfx(origin: Vector3, aim: Vector3, push_range: float, half_angle_deg: float, charge: float) -> void:
	var sender := multiplayer.get_remote_sender_id()
	if sender != get_simulation_peer_id() and sender != 1:
		return
	var safe_range := clampf(push_range, 4.0, 24.0)
	var safe_angle := clampf(half_angle_deg, 15.0, 60.0)
	var safe_charge := clampf(charge, 0.0, 1.0)
	VfxManager.spawn_force_push_funnel(origin, aim, safe_range, safe_angle, safe_charge)
	AudioManager.play_3d("force_push_release", origin, -0.5)
	RobeClothModifier.broadcast_force_gust(get_tree(), origin, aim, 16.0 + 22.0 * safe_charge, safe_range + 4.0)


func _start_force_pull() -> Node3D:
	if force == null:
		return null
	var t := force.pull_execute(get_aim_direction())
	if t == null:
		return null
	is_sprinting = false
	if NetworkManager.is_authority():
		BattleDirectorScript.report_event("force_power", global_position)
	if force.is_holding():
		_set_state(JediState.FORCE_HOLD)
		play_first_available(PackedStringArray(["jedi_force_pull", "jedi_force_grab_hold"]), 0.08, true)
	else:
		_start_force_cast("jedi_force_pull")
	_pulse_robe_wind(-get_aim_direction() * 9.5 + Vector3.UP * 2.2)
	return t


func _pulse_robe_wind(impulse_world: Vector3) -> void:
	if appearance != null and appearance.robe_cloth != null and is_instance_valid(appearance.robe_cloth):
		appearance.robe_cloth.apply_wind_impulse(impulse_world)


func _tick_force_hold(delta: float) -> void:
	_accelerate_horizontal(Vector3.ZERO, delta)
	if force == null or not force.is_holding():
		_set_state(JediState.LOCOMOTION)
		return
	var held := force.get_held_trooper()
	face_direction(held.global_position - global_position, delta, 10.0)
	if _state_time > 0.35:
		play_first_available(PackedStringArray(["jedi_force_grab_hold", "jedi_guard_idle", "jedi_idle_ready"]), 0.2)
	match _queued_action:
		"light", "heavy":
			if force.can_stab():
				_queued_action = ""
				_start_force_stab()
		"push":
			_queued_action = ""
			var hold_dir := get_aim_direction()
			if _has_local_input():
				var stick_hold := _compute_grab_fling_dir(_get_control_basis())
				if stick_hold.length_squared() > 0.001:
					hold_dir = stick_hold
			force.hold_throw(hold_dir)
			_start_force_cast("jedi_force_push_release")
			if camera_rig != null:
				camera_rig.add_shake(0.35)
		"dodge":
			force.release_hold(Vector3.ZERO)
			_set_state(JediState.LOCOMOTION)
		"pull", "grab":
			_queued_action = ""


func _start_force_stab() -> void:
	_stab_target = force.get_held_trooper()
	_stab_struck = false
	_ensure_saber_ignited()
	_set_state(JediState.FORCE_STAB)
	play_first_available(PackedStringArray(["jedi_attack_stab", "jedi_force_stab", "jedi_attack_heavy"]), 0.05, true)
	AudioManager.play_3d("saber_swing_heavy", global_position + Vector3.UP * 1.2, -2.0)


func _tick_force_stab(delta: float) -> void:
	_accelerate_horizontal(Vector3.ZERO, delta)
	if _stab_target != null and is_instance_valid(_stab_target):
		face_direction(_stab_target.global_position - global_position, delta, 14.0)
	if not _stab_struck and _state_time >= STAB_STRIKE_TIME:
		_stab_struck = true
		if _stab_target != null and is_instance_valid(_stab_target) and not _stab_target.is_dead and lightsaber != null:
			lightsaber.strike_target(_stab_target, STAB_DAMAGE, _stab_target.get_chest_position(), "stab", STAB_KNOCKBACK)
			trigger_hitstop(JEDI_HITSTOP_SEC)
		if force.is_holding():
			force.release_hold(Vector3.ZERO)
		_stab_target = null
	if _state_time >= STAB_DURATION:
		_set_state(JediState.LOCOMOTION)


func _start_force_cast(anim: String) -> void:
	_set_state(JediState.FORCE_CAST)
	_cast_duration = FORCE_CAST_TIME
	play_first_available(PackedStringArray([anim, "jedi_force_push_release"]), 0.06, true)


func _tick_force_cast(delta: float) -> void:
	_accelerate_horizontal(Vector3.ZERO, delta)
	if _state_time >= _cast_duration:
		_set_state(JediState.LOCOMOTION)


# ==============================================================================
# DAMAGE / DEATH OVERRIDES
# ==============================================================================

func _apply_knockback(knockback: Vector3, source: Node) -> void:
	# Jedi shrug off small knockback (blaster bolts) without losing control.
	if knockback.length() < SMALL_KNOCKBACK_RESIST:
		velocity += knockback * 0.5
		return
	super._apply_knockback(knockback, source)


func _on_damaged(_amount: float, attacker: Node, _hit_pos: Vector3, knockback: Vector3) -> void:
	_hp_regen_delay_timer = JEDI_HP_REGEN_DELAY
	_hp_cap_recovery_timer = JEDI_HP_CAP_RECOVERY_DELAY
	_hp_regen_net_accum = 0.0
	# Battlefront II (2017) chip-damage ceiling: light skirmish damage <= 80 HP below cap regenerates 100%;
	# sustained heavy burst damage past the 80 HP allowance chips the fast-regen ceiling down cleanly.
	var tier := MatchManager.get_jedi_last_stand_tier() if (MatchManager != null and MatchManager.has_method("get_jedi_last_stand_tier")) else 0
	var min_cap := JEDI_HP_REGEN_LAST_STAND_MIN_CAP if tier >= 2 else JEDI_HP_REGEN_MIN_CAP
	var burst_floor := hp_regen_cap - JEDI_HP_REGEN_BURST_ALLOWANCE
	if health < burst_floor:
		var overflow := burst_floor - health
		hp_regen_cap = maxf(min_cap, hp_regen_cap - overflow * JEDI_HP_CHIP_RATIO)
	if NetworkManager.is_authority():
		BattleDirectorScript.report_event("damage", global_position)
		if not is_player_controlled or jedi_ai_override:
			var ai := get_node_or_null("JediAI")
			if ai != null and ai.has_method("on_damaged"):
				ai.call("on_damaged", attacker)
	if knockback.length() >= SMALL_KNOCKBACK_RESIST or stun_timer > 0.0 or _thrown_timer > 0.0:
		_interrupt_actions()
		play_anim("jedi_hit_react", 0.06, true)
	if _has_local_input() and camera_rig != null:
		camera_rig.add_shake(0.22)


func _on_force_state_changed() -> void:
	if is_force_grabbed or is_force_held:
		_interrupt_actions()
	super._on_force_state_changed()


func _on_death(killer: Node) -> void:
	_interrupt_actions()
	if lightsaber != null:
		lightsaber.cancel_throw_immediate()
		lightsaber.retract()
	super._on_death(killer)


func _interrupt_actions() -> void:
	if lightsaber != null:
		lightsaber.end_swing()
	if force != null:
		force.cancel_all()
	if camera_rig != null:
		camera_rig.set_force_grab_framing(false)
		camera_rig.stick_look_enabled = true
	set_root_motion_enabled(false)
	if anim_player != null:
		anim_player.speed_scale = 1.0
	_clear_defend_state()
	_queued_action = ""
	_jump_boosting = false
	_attack_window_open = false
	_soft_lock_target = null
	_stab_target = null
	_finisher_target = null
	_ai_push_charging = false
	if state != JediState.LOCOMOTION:
		_set_state(JediState.LOCOMOTION)


func get_hud_state() -> Dictionary:
	var s := super.get_hud_state()
	if force != null:
		s.merge(force.get_hud_state(), true)
	s["saber_ignited"] = lightsaber != null and lightsaber.is_ignited
	s["state"] = get_state_name()
	s["invulnerable"] = invulnerable_timer > 0.0
	return s


# ==============================================================================
# AI COMMAND API (used by Delegate F's jedi_ai.gd via callv)
# ==============================================================================

## Move along a world-space direction (re-issue every frame; commands expire after 0.3 s).
## speed_scale < 0.55 walks (3.2 m/s), >= 0.55 runs (6.4 m/s); sprint = 9.8 m/s.
func ai_move(world_dir: Vector3, sprint: bool = false, speed_scale: float = 1.0) -> void:
	var flat := Vector3(world_dir.x, 0.0, world_dir.z)
	_ai_move_dir = flat.normalized() if flat.length_squared() > 0.0001 else Vector3.ZERO
	_ai_move_scale = clampf(speed_scale, 0.0, 1.0)
	_ai_move_timer = AI_MOVE_TIMEOUT
	is_sprinting = sprint and _ai_move_dir != Vector3.ZERO


func ai_stop() -> void:
	_ai_move_dir = Vector3.ZERO
	_ai_move_timer = 0.0
	is_sprinting = false


## Sets the aim / facing direction used by attacks, Force powers, guard facing, and idle facing.
func ai_set_aim(world_dir: Vector3) -> void:
	aim_direction_override = world_dir.normalized() if world_dir.length_squared() > 0.0001 else Vector3.ZERO


## Aim at and turn toward a world direction.
func ai_face(world_dir: Vector3) -> void:
	ai_set_aim(world_dir)
	if state == JediState.LOCOMOTION and world_dir.length_squared() > 0.0001:
		face_direction(world_dir, get_physics_process_delta_time(), TURN_SPEED)


func ai_look_at(world_pos: Vector3) -> void:
	ai_set_aim(world_pos - get_aim_origin())


func ai_light_attack() -> void:
	_queue_action("light")


func ai_heavy_attack() -> void:
	_queue_action("heavy")


func ai_dodge(world_dir: Vector3 = Vector3.ZERO) -> void:
	_ai_dodge_dir = world_dir
	_queue_action("dodge")


## Timed L1 tap: the perfect-deflect window opens now; guard is held for `hold_time` seconds.
func ai_defend_tap(hold_time: float = 0.3) -> void:
	_on_defend_pressed()
	_ai_defend_timer = maxf(_ai_defend_timer, hold_time)
	is_defending = true


## Continuous guard (held block). Starting the hold counts as an L1 press.
func ai_defend_hold(active: bool) -> void:
	if active and not _ai_defend_hold and not is_defending:
		_on_defend_pressed()
	_ai_defend_hold = active
	is_defending = active or _ai_defend_timer > 0.0


## Force Push along `aim_dir` with charge progress 0..1 (0 = tap at 0.25 power, 1 = full 1.2 s charge).
## Executes immediately when free; otherwise buffers and charges for the equivalent time.
func ai_force_push(aim_dir: Vector3 = Vector3.ZERO, charge: float = 0.0) -> float:
	if aim_dir.length_squared() > 0.0001:
		ai_set_aim(aim_dir)
	var charge_time := clampf(charge, 0.0, 1.0) * ForceSystem.PUSH_MAX_CHARGE_TIME
	if state == JediState.LOCOMOTION and force != null and not is_dead and stun_timer <= 0.0 and _thrown_timer <= 0.0:
		if not force.push_begin():
			return 0.0
		force.push_charge_time = charge_time
		var used := force.push_release(get_aim_direction())
		if NetworkManager.is_authority():
			BattleDirectorScript.report_event("force_power", global_position)
		_start_force_cast("jedi_force_push_release")
		return used
	_ai_push_charge_target = charge_time
	_ai_push_charging = true
	_queue_action("push")
	return 0.0


## Begins an actual charged Force Push that holds in FORCE_PUSH for `charge_time` seconds before releasing.
func ai_force_push_charged(aim_dir: Vector3 = Vector3.ZERO, charge_time: float = 0.6) -> void:
	if aim_dir.length_squared() > 0.0001:
		ai_set_aim(aim_dir)
	_ai_push_charge_target = clampf(charge_time, 0.1, ForceSystem.PUSH_MAX_CHARGE_TIME)
	_ai_push_charging = true
	_queue_action("push")


## Force Pull now if free (returns the target), otherwise buffers the request and returns null.
func ai_force_pull(aim_dir: Vector3 = Vector3.ZERO) -> Node3D:
	if aim_dir.length_squared() > 0.0001:
		ai_set_aim(aim_dir)
	if state == JediState.LOCOMOTION and not is_dead and stun_timer <= 0.0 and _thrown_timer <= 0.0:
		return _start_force_pull()
	_queue_action("pull")
	return null


## Force Jump. strength 0..1 maps to X hold time 0..0.35 s (peak ~2.8 m .. ~4.3 m).
func ai_force_jump(strength: float = 1.0) -> void:
	_jump_buffer_timer = JUMP_BUFFER
	_ai_jump_hold = clampf(strength, 0.0, 1.0) * JUMP_HOLD_MAX


## Force Grab for `hold_time` seconds, then throw along the aim (or drop when throw_after = false).
## Optional `target_node` explicitly locks onto an intended target and levitates them `lift_height` m above floor.
func ai_force_grab(hold_time: float = 1.2, throw_after: bool = true, target_node: Node3D = null, lift_height: float = 2.4) -> Node3D:
	_ai_grab_timer = maxf(hold_time, 0.25)
	_ai_grab_throw = throw_after
	_ai_grab_target = target_node
	_ai_grab_target_height = clampf(lift_height, 1.8, 3.2)
	if target_node != null and is_instance_valid(target_node):
		ai_set_aim((target_node.global_position + Vector3.UP * 1.1) - get_aim_origin())
	if state == JediState.LOCOMOTION and not is_dead and stun_timer <= 0.0 and _thrown_timer <= 0.0:
		_grab_input = true
		return _start_force_grab()
	_queue_action("grab")
	return null


## During Close Force Hold: lethal saber stab (same as Square/Triangle).
func ai_saber_stab() -> void:
	_queue_action("light")


func ai_force_stab() -> void:
	ai_saber_stab()


## During Force Grab or Close Force Hold: throw (same as R2).
func ai_force_throw() -> void:
	_queue_action("push")


func ai_is_busy() -> bool:
	return state != JediState.LOCOMOTION or stun_timer > 0.0 or _thrown_timer > 0.0


func ai_get_state() -> String:
	return get_state_name()
