class_name JediController
extends CharacterBase
## Jedi Knight controller: Fallen Order / Survivor lightsaber combat & Synapse telekinesis.
##
## DualShock 4 (KB/M fallback in InputSetup):
## - X       Force Jump (tap 7.6 m/s; hold up to 0.35 s for ~5.1 m peak; mid-air tap = Force Double-Jump; wall = Wall-Kick)
## - Square  Light attack 3-hit chain (pause 0.24..0.56 s after L1/L2 = Delay-Combo Heavy Cleave; mid-air = Air Slash; Force Grab = Kinetic Crush)
## - Triangle Heavy attack (120 dmg / Finisher / Riposte; hold >= 0.22 s or L2+Triangle = Force Dash Strike; mid-air = Targeted Plunge Slam)
## - Circle  Single-tap = Evade Slip (Precision Evade window); double-tap = Combat Roll; mid-air = Force Air-Dash
## - L2      Defend (posture-based block) / timed tap = Perfect Deflect / Melee Parry (+Riposte window)
## - L1      Force Grab (both sticks steer target, hold Attack = Kinetic Crush, R2 = magnetic whip-throw)
## - R2      Force Push (hold to charge up to 1.2 s)
## - R1      Force Pull -> Close Force Hold (Light = Pull-Slash, Heavy = Force Stab, R2 = throw; catches mid-air grenades!)
## - R3/Tab  Combat Target Lock-On toggle (Right-Stick horizontal flick switches locked target)
## - L3      Sprint toggle
##
## Bots: set `jedi_ai_override = true` (or leave is_player_controlled false) and drive with the ai_* methods.

signal attack_started(kind: String)
signal bolt_deflected(result: String)
signal state_changed(new_state: String)

enum JediState {
	LOCOMOTION,
	ATTACK,
	DODGE,
	FORCE_GRAB,
	FORCE_PUSH,
	FORCE_HOLD,
	FORCE_STAB,
	FORCE_CAST,
	FORCE_SLAM,
	FINISHER,
	WALL_RUN,
	GUARD_BROKEN,
	DASH_STRIKE,
}
const BattleDirectorScript := preload("res://scripts/ai/battle_director.gd")

const FLAG_GUARD_BROKEN := 2048
const FLAG_UNBLOCKABLE := 8192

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
## Upward boost while X is held (first 0.35 s) — reaches Temple Y=4.6 m & Venator Y=5.4 m decks cleanly.
const JUMP_HOLD_BOOST_ACCEL := 8.2
const FALL_GRAVITY_MULT := 1.65
const APEX_VY_THRESHOLD := 1.85
const APEX_GRAVITY_MULT := 0.58
const APEX_AIR_ACCEL_MULT := 1.35
const DOUBLE_JUMP_VELOCITY := 7.4
const COYOTE_TIME := 0.12
const JUMP_BUFFER := 0.12

const WALL_RUN_MIN_SPEED := 3.8
const WALL_RUN_MIN_FLOOR_CLEAR := 0.55
const WALL_RUN_PROBE_DIST := 0.88
const WALL_RUN_MAX_NORMAL_Y := 0.34
const WALL_RUN_SPEED := 8.8
const WALL_RUN_GRAVITY_MULT := 0.22
const WALL_RUN_MAX_TIME := 1.85
const WALL_RUN_SAME_WALL_CD := 0.35
const WALL_RUN_ROLL_DEG := 9.5
const WALL_KICK_UP_VEL := 8.4
const WALL_KICK_OUT_VEL := 6.8
const WALL_KICK_FWD_VEL := 7.6
const WALL_RUN_STEP_INTERVAL := 0.21

const LIGHT_DAMAGE := 34.0
const HEAVY_DAMAGE := 120.0
const STAB_DAMAGE := 120.0
const UNBLOCKABLE_DAMAGE := 115.0
const DELAY_CLEAVE_DAMAGE := 92.0
const AIR_SLASH_DAMAGE := 44.0
const PULL_SLASH_DAMAGE := 120.0
const RIPOSTE_DAMAGE := 115.0
const DASH_STRIKE_DAMAGE := 95.0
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
const PARRY_HITSTOP_SEC := 0.055
const SLAM_HITSTOP_SEC := 0.055
const INPUT_BUFFER_TIME := 0.35
const COMBO_RESET_TIME := 0.55
const DELAY_COMBO_MIN := 0.24
const DELAY_COMBO_MAX := 0.56
const AIR_SLASH_HANG_TIME := 0.18
const AIR_SLASH_GRAVITY_MULT := 0.25
const HEAVY_HOLD_DASH_THRESHOLD := 0.22
const DASH_STRIKE_FORCE_COST := 14.0
const DASH_STRIKE_SPEED := 18.0
const DASH_STRIKE_MAX_RANGE := 9.5
const DASH_STRIKE_MAX_SURGE_TIME := 0.40
const DASH_STRIKE_STOP_DIST := 1.35
const DASH_STRIKE_CLEAVE_DURATION := 0.46

const DODGE_SPEED := 9.4
const DODGE_TIME := 0.34
const DODGE_IFRAMES := 0.25
const DODGE_COOLDOWN := 0.52
const EVADE_SLIP_SPEED := 8.8
const EVADE_SLIP_TIME := 0.22
const EVADE_SLIP_IFRAMES := 0.19
const EVADE_SLIP_COOLDOWN := 0.18
const DOUBLE_TAP_DODGE_WINDOW := 0.28
const PRECISION_EVADE_WINDOW := 0.18
const PRECISION_EVADE_RETRIGGER_CD := 0.65
const PRECISION_EVADE_FORCE_REFUND := 15.0
const PRECISION_EVADE_POSTURE_REFUND := 18.0
const PRECISION_EVADE_SLOWMO_SCALE := 0.38
const PRECISION_EVADE_SLOWMO_DUR := 0.22
const EVADE_COUNTER_WINDOW := 0.48
const EVADE_COUNTER_DAMAGE_MULT := 1.45
const AIR_DASH_SPEED := 12.2
const AIR_DASH_TIME := 0.25
const AIR_DASH_IFRAMES := 0.22

const PERFECT_DEFLECT_WINDOW := 0.22
const DEFEND_WHIFF_LOCKOUT := 0.35
const DEFLECT_CONE_DEG := 140.0
const PERFECT_DEFLECT_HITSTOP := JEDI_HITSTOP_SEC
const BLOCK_DEFLECT_HITSTOP := 0.038
const BLOCK_DEFLECT_HITSTOP_COOLDOWN := 0.14
const DEFLECT_HIGH_HEIGHT := 1.24
const BOLT_BLOCK_POSTURE_COST := 12.0
const LIGHT_MELEE_BLOCK_POSTURE_COST := 24.0
const HEAVY_MELEE_BLOCK_POSTURE_COST := 38.0
const PERFECT_DEFLECT_POSTURE_RESTORE := 20.0
const PARRY_POSTURE_RESTORE := 22.0
const PARRY_FORCE_RESTORE := 12.0
const GUARD_BROKEN_DURATION := 1.25
const RIPOSTE_WINDOW_TIME := 1.15
const RIPOSTE_RANGE := 3.4
const LIGHT_POSTURE_DAMAGE := 22.0
const HEAVY_POSTURE_DAMAGE := 46.0
const DELAY_CLEAVE_POSTURE_DAMAGE := 55.0
const DASH_STRIKE_POSTURE_DAMAGE := 48.0
const UNBLOCKABLE_POSTURE_DAMAGE := 999.0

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
const FORCE_SLAM_MAX_RADIUS := 7.8
const FORCE_SLAM_DAMAGE := 85.0
const FORCE_SLAM_MAX_DAMAGE := 150.0
const FORCE_SLAM_LAUNCH_SPEED := 10.5
const FORCE_SLAM_STEER_RANGE := 9.0
const SPRINT_SLASH_MIN_SPEED := 5.6
const SPRINT_SLASH_LUNGE_MULT := 1.42
const SPRINT_SLASH_TIME_MULT := 1.55
const SPRINT_SLASH_BONUS_DAMAGE := 12.0
const AI_MOVE_TIMEOUT := 0.3
const SMALL_KNOCKBACK_RESIST := 4.0

## Attack timing (seconds): duration, damage window [active_start, active_end], chain window opens at combo_open.
## combo_open >= active_end so active frames cannot be cancelled early.
const LIGHT_ATTACKS := [
	{"anim": "jedi_attack_light_1", "duration": 0.80, "active_start": 0.18, "active_end": 0.36, "combo_open": 0.36},
	{"anim": "jedi_attack_light_2", "duration": 0.8333, "active_start": 0.20, "active_end": 0.38, "combo_open": 0.38},
	{"anim": "jedi_attack_light_3", "duration": 1.0667, "active_start": 0.33, "active_end": 0.56, "combo_open": 0.88},
]
const HEAVY_ATTACK := {"anim": "jedi_attack_heavy", "duration": 1.20, "active_start": 0.38, "active_end": 0.55, "combo_open": 0.90}
const UNBLOCKABLE_ATTACK := {"anim": "jedi_attack_heavy", "duration": 1.28, "windup_telegraph": 0.60, "active_start": 0.60, "active_end": 0.80, "combo_open": 1.12}
const DELAY_CLEAVE_ATTACK := {"anim": "jedi_attack_heavy", "duration": 0.84, "active_start": 0.24, "active_end": 0.44, "combo_open": 0.72}
const AIR_SLASH_ATTACK := {"anim": "jedi_air_slash", "fallback_anim": "jedi_attack_light_1", "duration": 0.45, "active_start": 0.10, "active_end": 0.30, "combo_open": 0.45}
const PULL_SLASH_ATTACK := {"anim": "jedi_pull_slash", "fallback_anim": "jedi_attack_heavy", "duration": 0.50, "active_start": 0.14, "active_end": 0.32, "combo_open": 0.46}
const RIPOSTE_ATTACK := {"anim": "jedi_riposte", "fallback_anim": "jedi_attack_heavy", "duration": 0.45, "active_start": 0.10, "active_end": 0.28, "combo_open": 0.42}
const CLASH_LOCKUP_ANIM_SCALE := 0.10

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
var climb_vault: ClimbVaultSystem = null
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
var _delay_combo_armed: bool = false
var _delay_combo_elapsed: float = 0.0
var _delay_combo_glint_done: bool = false
var _queued_action: String = ""
var _queued_timer: float = 0.0
var _attack_data: Dictionary = {}
var _attack_kind: String = ""
var _attack_damage: float = 0.0
var _attack_tempo: float = LIGHT_TEMPO
var _attack_posture_damage: float = LIGHT_POSTURE_DAMAGE
var _attack_is_unblockable: bool = false
var _attack_evade_empowered: bool = false
var _attack_window_open: bool = false
var _attack_window_done: bool = false
var _lunge_timer: float = 0.0
var _lunge_speed_cur: float = LUNGE_SPEED
var _lunge_dir: Vector3 = Vector3.FORWARD
var _saber_throw_cd: float = 0.0
var _slam_dir: Vector3 = Vector3.FORWARD
var _slam_detonated: bool = false
var _slam_start_y: float = 0.0
var _slam_target: CharacterBase = null
var _slam_dive_player: AudioStreamPlayer3D = null
var _last_attack_was_sprint_slash: bool = false
var _soft_lock_target: CharacterBase = null
var _dodge_dir: Vector3 = Vector3.BACK
var _dodge_cooldown: float = 0.0
var _dodge_is_roll: bool = false
var _last_dodge_tap_time: float = -10.0
var _precision_evade_window: float = 0.0
var _precision_evade_triggered_this_dodge: bool = false
var _precision_evade_retrigger_cd: float = 0.0
var _evade_counter_timer: float = 0.0
var _evade_slowmo_active: bool = false
var _evade_slowmo_remaining: float = 0.0
var _evade_slowmo_last_usec: int = 0
var _riposte_window_timer: float = 0.0
var _riposte_target: CharacterBase = null
var _guard_broken_duration: float = GUARD_BROKEN_DURATION
var _guard_break_flash_timer: float = 0.0
var _local_unblockable_attacking: bool = false
var _heavy_hold_timer: float = 0.0
var _heavy_hold_consumed: bool = false
var _dash_strike_target: CharacterBase = null
var _dash_strike_target_pos: Vector3 = Vector3.ZERO
var _dash_strike_has_explicit_pos: bool = false
var _dash_strike_dir: Vector3 = Vector3.FORWARD
var _dash_strike_phase: int = 0
var _dash_strike_phase_t: float = 0.0
var _dash_strike_traveled: float = 0.0
var _dash_strike_swing_opened: bool = false
var _dash_strike_swing_closed: bool = false
var _is_air_dash: bool = false
var _air_dash_used: bool = false
var _air_slash_used: bool = false
var _air_slash_hang_timer: float = 0.0
var _double_jump_used: bool = false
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
var _grab_sticky_catch: bool = false
var _crush_input_held: bool = false
var _hover_poll_accum: float = 0.0
var _grab_fling_dir: Vector3 = Vector3.ZERO
var _grab_fling_timer: float = 0.0
var _grab_fling_mag: float = 0.0
var _push_input: bool = false
var _pull_queued_followup: String = ""
var _wall_ray_query: PhysicsRayQueryParameters3D = null
var _wall_run_normal: Vector3 = Vector3.ZERO
var _wall_run_tangent: Vector3 = Vector3.ZERO
var _wall_run_side: int = 0
var _wall_run_contact: Vector3 = Vector3.ZERO
var _wall_run_prev_normal: Vector3 = Vector3.ZERO
var _wall_run_prev_collider_id: int = 0
var _wall_run_same_cd: float = 0.0
var _wall_run_step_accum: float = 0.0
var _climb_saved_mask: int = 0
var _climb_probe_accum: float = 0.0
var _climb_cooldown: float = 0.0
var _lock_cycle_cd: float = 0.0
var _jedi_step_accum: float = 0.0
var _jedi_dust_cd: float = 0.0
var _active_loco_clip: String = "jedi_idle_ready"
var _last_deflect_anim: String = ""
var _last_clash_break_anim: String = ""
var _clash_lockup_holding: bool = false
var _deflect_hitstop_cd: float = 0.0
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
var _hit_react_mod: HitReactionModifier = null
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
	if team != "dojo_enemy":
		team = "jedi"
	if is_equal_approx(max_health, 100.0):
		max_health = JEDI_MAX_HEALTH
	hp_regen_cap = max_health
	super._ready()
	_resolve_profile()
	_setup_force_system()
	_setup_climb_vault()
	_setup_appearance()
	_setup_character_ik_modifier()
	_setup_hit_reaction_modifier()
	_setup_lightsaber()
	load_animation_directory(animation_directory, PackedStringArray(["jedi", "shared", "common"]))
	play_first_available(PackedStringArray(["jedi_idle_ready", "jedi_idle"]), 0.0)
	if has_signal("guard_broken_changed") and not is_connected("guard_broken_changed", _on_guard_broken_changed):
		connect("guard_broken_changed", _on_guard_broken_changed)
	if GameConfig != null and GameConfig.has_signal("handedness_changed") and not GameConfig.handedness_changed.is_connected(_on_handedness_changed):
		GameConfig.handedness_changed.connect(_on_handedness_changed)
	if ignite_on_spawn and is_inside_tree():
		get_tree().create_timer(0.35).timeout.connect(_on_spawn_ignite)
	if _net_online() and is_locally_simulated():
		call_deferred("_broadcast_profile")


func _exit_tree() -> void:
	_restore_evade_slowmo_immediate()
	_stop_slam_dive_audio()
	_clear_wall_run_roll()


func _notification(what: int) -> void:
	if what == NOTIFICATION_PAUSED or what == NOTIFICATION_WM_WINDOW_FOCUS_OUT:
		_restore_evade_slowmo_immediate()


func set_player_controlled(enabled: bool) -> void:
	if not enabled:
		_restore_evade_slowmo_immediate()
		_clear_wall_run_roll()
	super.set_player_controlled(enabled)
	if is_node_ready() and lightsaber != null and is_instance_valid(lightsaber) and vr_rig == null:
		_mount_lightsaber()


func is_desktop_left_handed() -> bool:
	if not is_player_controlled or vr_rig != null:
		return false
	if has_method("is_locally_simulated") and not is_locally_simulated():
		return false
	return GameConfig != null and GameConfig.has_method("is_left_handed") and bool(GameConfig.call("is_left_handed"))


func _on_handedness_changed(_is_left: bool) -> void:
	if is_node_ready() and lightsaber != null and is_instance_valid(lightsaber) and vr_rig == null:
		_mount_lightsaber()


func _setup_climb_vault() -> void:
	climb_vault = get_node_or_null("ClimbVaultSystem") as ClimbVaultSystem
	if climb_vault == null:
		climb_vault = ClimbVaultSystem.new()
		climb_vault.name = "ClimbVaultSystem"
		add_child(climb_vault)
	if not climb_vault.action_started.is_connected(_on_climb_vault_started):
		climb_vault.action_started.connect(_on_climb_vault_started)
	if not climb_vault.action_finished.is_connected(_on_climb_vault_finished):
		climb_vault.action_finished.connect(_on_climb_vault_finished)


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
		var vr_mount_raw: Variant = vr_rig.call("get_right_weapon_mount")
		if is_instance_valid(vr_mount_raw) and vr_mount_raw is Node3D:
			var vr_mount := vr_mount_raw as Node3D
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
	var use_left := is_desktop_left_handed()
	var hand: BoneAttachment3D = null
	if appearance != null:
		hand = appearance.get_left_hand_attachment() if use_left else appearance.get_right_hand_attachment()
	var parent: Node = hand if hand != null else visual_root
	if lightsaber.get_parent() != parent:
		if lightsaber.get_parent() != null:
			lightsaber.get_parent().remove_child(lightsaber)
		parent.add_child(lightsaber)
	if hand != null:
		lightsaber.transform = appearance.get_left_hand_grip_transform() if use_left else appearance.get_right_hand_grip_transform()
	else:
		# VisualRoot space (glTF): right hand side = -X, left hand side = +X, forward = +Z.
		lightsaber.transform = Transform3D(Basis(Vector3.RIGHT, deg_to_rad(70.0)), Vector3(0.32 if use_left else -0.32, 1.0, 0.28))


func _on_appearance_changed(_profile: Dictionary) -> void:
	refresh_visual_nodes()
	_setup_character_ik_modifier()
	_setup_hit_reaction_modifier()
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
	_ensure_modifier_order()


func _setup_hit_reaction_modifier() -> void:
	if skeleton == null or not is_instance_valid(skeleton):
		return
	var existing := skeleton.get_node_or_null("HitReactionModifier") as HitReactionModifier
	if existing != null:
		_hit_react_mod = existing
	else:
		var hmod := HitReactionModifier.new()
		hmod.name = "HitReactionModifier"
		skeleton.add_child(hmod)
		_hit_react_mod = hmod
	_ensure_modifier_order()


func _ensure_modifier_order() -> void:
	if skeleton == null or not is_instance_valid(skeleton):
		return
	# Preserve strict modifier order: ... -> CharacterIKModifier -> HitReactionModifier -> RobeClothModifier (strictly last).
	if _hit_react_mod != null and is_instance_valid(_hit_react_mod) and _hit_react_mod.get_parent() == skeleton:
		skeleton.move_child(_hit_react_mod, skeleton.get_child_count() - 1)
	if appearance != null and appearance.robe_cloth != null and is_instance_valid(appearance.robe_cloth) and appearance.robe_cloth.get_parent() == skeleton:
		skeleton.move_child(appearance.robe_cloth, skeleton.get_child_count() - 1)


func get_ik_modifier() -> CharacterIKModifier:
	return _ik_mod


func get_hit_reaction_modifier() -> HitReactionModifier:
	return _hit_react_mod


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
	var flags: int = NET_FLAG_SABER_LIT if (lightsaber != null and lightsaber.is_ignited) else 0
	if _is_guard_broken_now():
		flags |= FLAG_GUARD_BROKEN
	if _is_unblockable_active():
		flags |= FLAG_UNBLOCKABLE
	return flags


func _apply_remote_net_state(flags: int, aim_dir: Vector3) -> void:
	super(flags, aim_dir)
	var lit: bool = (flags & NET_FLAG_SABER_LIT) != 0
	if lightsaber != null:
		if lit and not lightsaber.is_ignited:
			lightsaber.ignite()
		elif not lit and lightsaber.is_ignited:
			lightsaber.retract()
		var remote_unb: bool = (flags & FLAG_UNBLOCKABLE) != 0
		if lightsaber.has_method("set_unblockable_glow"):
			lightsaber.call("set_unblockable_glow", 1.0 if remote_unb else 0.0)


func _gather_input(delta: float) -> void:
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
			_crush_input_held = false
			return
		_move_world = vr_rig.call("get_move_input_world") as Vector3
		_move_input = Vector2.ZERO
		_look_input = Vector2.ZERO
		_defend_input = false
		_grab_input = false
		_push_input = false
		_crush_input_held = false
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
		_crush_input_held = false
		_heavy_hold_timer = 0.0
		_heavy_hold_consumed = false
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
	if InputMap.has_action("target_lock"):
		var lock_mode: String = str(GameConfig.get("target_lock_mode")) if (GameConfig != null and "target_lock_mode" in GameConfig) else "toggle"
		if camera_rig != null and not camera_rig.is_active:
			if lock_mode == "hold":
				if Input.is_action_just_pressed("target_lock") and camera_rig.has_method("acquire_target_lock"):
					camera_rig.call("acquire_target_lock", self)
				elif Input.is_action_just_released("target_lock") and camera_rig.has_method("clear_target_lock"):
					camera_rig.call("clear_target_lock")
			elif Input.is_action_just_pressed("target_lock") and camera_rig.has_method("toggle_target_lock"):
				camera_rig.call("toggle_target_lock", self)
	# Right-stick horizontal flick cycles locked combat target (fallback when CameraRig isn't actively handling stick look).
	if state != JediState.FORCE_GRAB and _lock_cycle_cd <= 0.0 and absf(_look_input.x) > 0.72:
		if _get_locked_target() != null and camera_rig != null and (not camera_rig.is_active or not camera_rig.stick_look_enabled) and camera_rig.has_method("cycle_target_lock"):
			camera_rig.call("cycle_target_lock", signf(_look_input.x))
			_lock_cycle_cd = 0.28
	if Input.is_action_just_pressed("jedi_jump"):
		_jump_buffer_timer = JUMP_BUFFER
	_jump_input_held = Input.is_action_pressed("jedi_jump")
	if Input.is_action_just_pressed("jedi_defend"):
		_on_defend_pressed()
	_defend_input = Input.is_action_pressed("jedi_defend")
	_grab_input = Input.is_action_pressed("jedi_force_grab")
	_push_input = Input.is_action_pressed("jedi_force_push")
	var light_held: bool = Input.is_action_pressed("jedi_light_attack") or (InputMap.has_action("jedi_attack_light") and Input.is_action_pressed("jedi_attack_light"))
	var heavy_held: bool = Input.is_action_pressed("jedi_heavy_attack") or (InputMap.has_action("jedi_attack_heavy") and Input.is_action_pressed("jedi_attack_heavy"))
	var crush_held: bool = InputMap.has_action("jedi_force_crush") and Input.is_action_pressed("jedi_force_crush")
	_crush_input_held = crush_held or light_held or heavy_held
	if Input.is_action_just_pressed("jedi_light_attack"):
		_queue_action("light")
	if Input.is_action_just_pressed("jedi_heavy_attack"):
		_heavy_hold_timer = 0.0
		_heavy_hold_consumed = false
		if _defend_input and is_on_floor() and state == JediState.LOCOMOTION:
			_heavy_hold_consumed = true
			_queue_action("dash_strike")
		else:
			_queue_action("heavy")
	elif heavy_held and not _heavy_hold_consumed and state != JediState.FORCE_GRAB and is_on_floor():
		_heavy_hold_timer += delta
		if _heavy_hold_timer >= HEAVY_HOLD_DASH_THRESHOLD:
			if state == JediState.LOCOMOTION or (state == JediState.ATTACK and _attack_kind == "heavy" and not _attack_window_open and not _attack_window_done):
				_heavy_hold_consumed = true
				_queue_action("dash_strike")
	elif not heavy_held:
		_heavy_hold_timer = 0.0
		_heavy_hold_consumed = false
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
	_crush_input_held = false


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
	if _delay_combo_armed:
		_delay_combo_elapsed += delta
		if not _delay_combo_glint_done and _delay_combo_elapsed >= DELAY_COMBO_MIN:
			_delay_combo_glint_done = true
			if lightsaber != null and is_instance_valid(lightsaber) and lightsaber.is_ignited and not lightsaber.is_thrown():
				if lightsaber.has_method("_trigger_emissive_boost"):
					lightsaber.call("_trigger_emissive_boost", 1.42, 0.14)
				AudioManager.play_3d("saber_swing_light", lightsaber.get_blade_base(), -9.5, 0.03, 0.78)
		if _delay_combo_elapsed > DELAY_COMBO_MAX:
			_delay_combo_armed = false
			_delay_combo_glint_done = false
	_dodge_cooldown = maxf(0.0, _dodge_cooldown - delta)
	_saber_throw_cd = maxf(0.0, _saber_throw_cd - delta)
	_defend_whiff_lockout = maxf(0.0, _defend_whiff_lockout - delta)
	_jump_buffer_timer = maxf(0.0, _jump_buffer_timer - delta)
	_precision_evade_window = maxf(0.0, _precision_evade_window - delta)
	_precision_evade_retrigger_cd = maxf(0.0, _precision_evade_retrigger_cd - delta)
	if _evade_counter_timer > 0.0:
		_evade_counter_timer = maxf(0.0, _evade_counter_timer - delta)
		if _evade_counter_timer <= 0.0 and state != JediState.ATTACK and lightsaber != null and lightsaber.has_method("set_evade_counter_boost"):
			lightsaber.call("set_evade_counter_boost", false)
	if _riposte_window_timer > 0.0:
		_riposte_window_timer = maxf(0.0, _riposte_window_timer - delta)
		if _riposte_window_timer <= 0.0:
			_riposte_target = null
	_guard_break_flash_timer = maxf(0.0, _guard_break_flash_timer - delta)
	_wall_run_same_cd = maxf(0.0, _wall_run_same_cd - delta)
	_climb_cooldown = maxf(0.0, _climb_cooldown - delta)
	_lock_cycle_cd = maxf(0.0, _lock_cycle_cd - delta)
	_jedi_dust_cd = maxf(0.0, _jedi_dust_cd - delta)
	_deflect_hitstop_cd = maxf(0.0, _deflect_hitstop_cd - delta)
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
	# v2.0.0: Low-Posture / Low-Force / Critical-HP lightsaber plasma flicker!
	if lightsaber != null and is_instance_valid(lightsaber) and lightsaber.has_method("set_low_stamina_flicker"):
		var force_low := clampf((22.0 - force.force_energy) / 22.0, 0.0, 1.0) if force != null else 0.0
		var posture_low := clampf((0.25 - _get_posture_ratio_safe()) / 0.25, 0.0, 1.0)
		var hp_low := clampf((0.25 - (health / maxf(max_health, 1.0))) / 0.25, 0.0, 1.0)
		lightsaber.call("set_low_stamina_flicker", maxf(maxf(force_low, posture_low), hp_low))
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
	if climb_vault != null and climb_vault.is_active():
		if climb_vault.step(self, delta):
			velocity = Vector3.ZERO
		is_defending = false
		return
	_state_time += delta
	# Live Synapse pre-grab Fresnel hover highlight for local desktop Jedi.
	_tick_local_tk_hover(delta)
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
		JediState.WALL_RUN:
			_tick_wall_run(delta)
		JediState.GUARD_BROKEN:
			_tick_guard_broken(delta)
		JediState.DASH_STRIKE:
			_tick_dash_strike(delta)
	if state != JediState.LOCOMOTION:
		is_defending = false
	_update_vertical(delta)


func _post_move(delta: float) -> void:
	var on_floor := is_on_floor()
	if on_floor:
		_coyote_timer = COYOTE_TIME
		_air_dash_used = false
		_air_slash_used = false
		_double_jump_used = false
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
				AudioManager.play_footstep("jedi", global_position, -14.0)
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
	_update_jedi_footsteps(delta)
	_update_character_ik(delta)


func _update_jedi_footsteps(delta: float) -> void:
	if is_dead or not is_on_floor() or state != JediState.LOCOMOTION:
		_jedi_step_accum = 0.14
		reset_metadata_footsteps()
		return
	if climb_vault != null and climb_vault.is_active():
		return
	var hs: float = Vector2(velocity.x, velocity.z).length()
	if hs <= 0.65:
		_jedi_step_accum = 0.14
		reset_metadata_footsteps()
		return
	var vol_db: float = -22.0
	var cadence: float = 0.44
	if hs > 6.0 and is_sprinting:
		cadence = 0.26
		vol_db = -16.5
	elif hs > 3.0 and not is_defending:
		cadence = 0.33
		vol_db = -19.0
	# v2.2.0 A2: Drive footstep SFX from active locomotion clip's metadata `footsteps_sec` phase!
	var step_side := advance_metadata_footsteps(_active_loco_clip, delta, _current_loco_scale)
	if step_side == "__NO_META__":
		_jedi_step_accum += delta
		if _jedi_step_accum >= cadence:
			_jedi_step_accum = 0.0
			AudioManager.play_footstep("jedi", global_position, vol_db)
	elif not step_side.is_empty():
		AudioManager.play_footstep("jedi", global_position, vol_db)
	if _ik_mod != null and is_instance_valid(_ik_mod) and _jedi_dust_cd <= 0.0 and _ik_mod.has_method("get_locomotion_dynamics_state"):
		var dyn: Dictionary = _ik_mod.get_locomotion_dynamics_state()
		if float(dyn.get("stop_brace", 0.0)) > 0.55 or float(dyn.get("pivot_weight", 0.0)) > 0.55:
			_jedi_dust_cd = 0.35
			if VfxManager.has_method("spawn_stagger_dust"):
				VfxManager.spawn_stagger_dust(global_position, get_facing_direction())


func _update_character_ik(delta: float) -> void:
	if _ik_mod == null or not is_instance_valid(_ik_mod):
		return
	var in_evade_slip: bool = state == JediState.DODGE and not _is_air_dash and not _dodge_is_roll
	var in_wall_run: bool = state == JediState.WALL_RUN
	var in_plunge: bool = state == JediState.FORCE_SLAM
	var suppressed := is_dead or is_ragdoll_active() or is_force_grabbed or is_force_held \
		or (state == JediState.DODGE and not in_evade_slip) \
		or state == JediState.ATTACK or state == JediState.FORCE_STAB or state == JediState.DASH_STRIKE \
		or (climb_vault != null and climb_vault.is_active()) \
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
	var locked: CharacterBase = _get_locked_target()
	var look_pt: Vector3 = locked.get_chest_position() if locked != null else (global_position + Vector3.UP * EYE_HEIGHT + get_aim_direction() * 14.0)
	var has_look := not suppressed and (state == JediState.LOCOMOTION or state == JediState.FORCE_HOLD or state == JediState.FORCE_PUSH or in_evade_slip or in_wall_run)
	_ik_mod.update_ik_inputs(look_pt, has_look, 0.0, lean_roll, lean_pitch, is_on_floor(), suppressed, 0)
	if _ik_mod.has_method("update_wall_run_pose"):
		_ik_mod.call("update_wall_run_pose", in_wall_run, _wall_run_side, clampf(_state_time / WALL_RUN_MAX_TIME, 0.0, 1.0))
	if _ik_mod.has_method("update_aerial_plunge"):
		_ik_mod.call("update_aerial_plunge", in_plunge and not _slam_detonated, 1.0 if (in_plunge and _slam_detonated) else 0.0)

	# v1.30.0 A2/A3/A4 & v2.2.0 A3: Locomotion dynamics, breathing, Lightsaber Form & Clash-Lockup contact steering!
	var clash_ratio := lightsaber.get_clash_lockup_ratio() if (lightsaber != null and lightsaber.has_method("get_clash_lockup_ratio")) else 0.0
	var clash_contact := lightsaber.get_clash_lockup_position() if (clash_ratio > 0.01 and lightsaber != null and lightsaber.has_method("get_clash_lockup_position")) else Vector3.ZERO
	if clash_ratio > 0.01 and not _clash_lockup_holding:
		_clash_lockup_holding = true
		set_anim_speed_scale(CLASH_LOCKUP_ANIM_SCALE)
	elif clash_ratio <= 0.01 and _clash_lockup_holding:
		_clash_lockup_holding = false
		set_anim_speed_scale(1.0)
	var in_combat := is_defending or state != JediState.LOCOMOTION or clash_ratio > 0.01 or hs > 3.5 or locked != null
	var combat_intensity := 1.0 if (clash_ratio > 0.01 or state == JediState.GUARD_BROKEN) else (0.75 if (state == JediState.ATTACK or state == JediState.DASH_STRIKE or is_defending) else (0.45 if in_combat else 0.0))
	_ik_mod.update_locomotion_dynamics(velocity, fwd, is_on_floor(), delta, combat_intensity)
	var form_id := get_lightsaber_form()
	var saber_lit := lightsaber != null and lightsaber.is_ignited and not lightsaber.is_thrown()
	var form_weight := 0.0
	if not suppressed and saber_lit and state == JediState.LOCOMOTION and is_on_floor():
		form_weight = 0.85 if is_defending else clampf(1.0 - hs / 5.5, 0.25, 1.0)
	_ik_mod.update_jedi_combat_pose(form_id, form_weight, clash_ratio, clash_contact)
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
	elif absf(velocity.y) < APEX_VY_THRESHOLD:
		# Fallen Order jump-apex air horizontal steering boost.
		accel = AIR_ACCEL * APEX_AIR_ACCEL_MULT
	h = h.move_toward(desired, accel * delta)
	velocity.x = h.x
	velocity.z = h.z


func _update_vertical(delta: float) -> void:
	if state == JediState.WALL_RUN:
		var wall_g_mult: float = WALL_RUN_GRAVITY_MULT if _state_time < 1.15 else (WALL_RUN_GRAVITY_MULT * 2.0)
		velocity.y = maxf(velocity.y - get_gravity_strength() * wall_g_mult * delta, -2.4)
		return
	if state == JediState.ATTACK and _attack_kind == "air_slash" and _air_slash_hang_timer > 0.0:
		_air_slash_hang_timer = maxf(0.0, _air_slash_hang_timer - delta)
		velocity.y -= get_gravity_strength() * AIR_SLASH_GRAVITY_MULT * delta
		return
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
		var mult: float = 1.0
		if not is_on_floor() and not _jump_boosting and absf(velocity.y) < APEX_VY_THRESHOLD:
			mult = APEX_GRAVITY_MULT
		elif velocity.y < 0.0:
			mult = lerpf(1.0, FALL_GRAVITY_MULT, clampf(-velocity.y / 6.0, 0.0, 1.0))
		velocity.y -= get_gravity_strength() * mult * delta


func _try_start_jump() -> void:
	if _jump_buffer_timer <= 0.0:
		return
	if _coyote_timer > 0.0:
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
		return
	# Fallen Order Force Double-Jump (Jedi Flip) once per airborne phase!
	if not is_on_floor() and not _double_jump_used and _air_time >= 0.10:
		_double_jump_used = true
		_jump_buffer_timer = 0.0
		_jump_boosting = false
		velocity.y = DOUBLE_JUMP_VELOCITY
		if _move_world.length() > 0.20:
			var mdir2: Vector3 = _flat(_move_world)
			var keep_spd: float = maxf(Vector2(velocity.x, velocity.z).length(), RUN_SPEED)
			velocity.x = mdir2.x * keep_spd
			velocity.z = mdir2.z * keep_spd
			face_direction(mdir2, 0.0, 0.0)
		if play_first_available(PackedStringArray(["jedi_jump_launch", "jedi_jump_air", "jedi_jump"]), 0.05, true) != "":
			_anim_lock_timer = 0.18
		VfxManager.spawn_force_ring(global_position + Vector3.UP * 0.15, Vector3.UP, 1.85)
		_play_sfx_3d_with_fallback("force_precision_evade", "force_slam_boom", global_position, -7.5, 0.06, 0.78, 0.76)
		_pulse_robe_wind(Vector3.DOWN * 8.5 - get_facing_direction() * 3.0)
		if _has_local_input() and camera_rig != null and camera_rig.has_method("add_fov_punch"):
			camera_rig.call("add_fov_punch", 1.8)


# ------------------------------------------------------------------------------
# FALLEN ORDER WALL-RUN & AIRBORNE LEDGE-MANTLE
# ------------------------------------------------------------------------------

func _cast_wall_ray(space: PhysicsDirectSpaceState3D, from: Vector3, to: Vector3) -> Dictionary:
	if _wall_ray_query == null:
		_wall_ray_query = PhysicsRayQueryParameters3D.new()
		_wall_ray_query.collision_mask = LAYER_WORLD
		_wall_ray_query.collide_with_areas = false
		_wall_ray_query.collide_with_bodies = true
	_wall_ray_query.from = from
	_wall_ray_query.to = to
	_wall_ray_query.exclude = [get_rid()]
	return space.intersect_ray(_wall_ray_query)


func _try_start_wall_run() -> bool:
	if is_dead or is_on_floor() or state != JediState.LOCOMOTION or _air_time < 0.08 or is_defending:
		return false
	if not is_inside_tree():
		return false
	var h_vel: Vector3 = Vector3(velocity.x, 0.0, velocity.z)
	var h_spd: float = h_vel.length()
	var fwd: Vector3 = get_facing_direction()
	var fwd_input: float = (-_move_input.y) if _has_local_input() else _move_world.dot(fwd)
	if h_spd < WALL_RUN_MIN_SPEED and fwd_input <= 0.5:
		return false
	var world := get_world_3d()
	if world == null or world.direct_space_state == null:
		return false
	var space := world.direct_space_state
	# Require >= 0.55 m floor clearance so wall-running never triggers on low curbs/stairs.
	var floor_hit: Dictionary = _cast_wall_ray(space, global_position + Vector3.UP * 0.25, global_position - Vector3.UP * WALL_RUN_MIN_FLOOR_CLEAR)
	if not floor_hit.is_empty():
		return false
	var travel_dir: Vector3 = (h_vel / h_spd) if h_spd > 0.5 else (_flat(_move_world) if _move_world.length() > 0.2 else fwd)
	if travel_dir.length_squared() < 0.0001:
		travel_dir = fwd
	var right_dir: Vector3 = travel_dir.cross(Vector3.UP).normalized()
	if right_dir.length_squared() < 0.0001:
		right_dir = Vector3.RIGHT
	var chest: Vector3 = global_position + Vector3.UP * 1.05
	# Lateral left/right + 45-deg forward probes (0.88 m, World layer 1).
	var probes: Array = [
		{"dir": -right_dir, "side": 1},
		{"dir": right_dir, "side": -1},
		{"dir": (-right_dir + travel_dir).normalized(), "side": 1},
		{"dir": (right_dir + travel_dir).normalized(), "side": -1},
	]
	var best_hit: Dictionary = {}
	var best_dist: float = INF
	var best_side: int = 0
	var best_tangent: Vector3 = Vector3.ZERO
	for probe in probes:
		var pd: Dictionary = probe
		var pdir: Vector3 = pd["dir"] as Vector3
		var hit: Dictionary = _cast_wall_ray(space, chest, chest + pdir * WALL_RUN_PROBE_DIST)
		if hit.is_empty():
			continue
		var nrm: Vector3 = (hit["normal"] as Vector3).normalized()
		if absf(nrm.y) > WALL_RUN_MAX_NORMAL_Y:
			continue
		var col_v: Variant = hit.get("collider", null)
		var col_id: int = (col_v as Object).get_instance_id() if (is_instance_valid(col_v) and col_v is Object) else 0
		if _wall_run_same_cd > 0.0:
			if (col_id != 0 and col_id == _wall_run_prev_collider_id) or nrm.dot(_wall_run_prev_normal) > 0.72:
				continue
		var n_flat: Vector3 = _flat(nrm)
		if n_flat.length_squared() < 0.001:
			continue
		var tan_a: Vector3 = Vector3.UP.cross(n_flat).normalized()
		var tan_b: Vector3 = -tan_a
		var chosen_tan: Vector3 = tan_a if tan_a.dot(travel_dir) >= tan_b.dot(travel_dir) else tan_b
		if chosen_tan.dot(travel_dir) < 0.42:
			continue
		var hp: Vector3 = hit["position"] as Vector3
		var d: float = chest.distance_to(hp)
		if d < best_dist:
			best_dist = d
			best_hit = hit
			best_side = int(pd["side"])
			best_tangent = chosen_tan
	if best_hit.is_empty():
		return false
	var hit_n: Vector3 = (best_hit["normal"] as Vector3).normalized()
	var hit_p: Vector3 = best_hit["position"] as Vector3
	var hit_col_v: Variant = best_hit.get("collider", null)
	_wall_run_normal = hit_n
	_wall_run_tangent = best_tangent
	_wall_run_side = best_side
	_wall_run_contact = hit_p
	_wall_run_prev_collider_id = (hit_col_v as Object).get_instance_id() if (is_instance_valid(hit_col_v) and hit_col_v is Object) else 0
	_wall_run_step_accum = 0.0
	_jump_boosting = false
	_double_jump_used = false
	_air_dash_used = false
	_air_slash_used = false
	is_defending = false
	set_root_motion_enabled(false)
	velocity.y = clampf(velocity.y, 1.2, 3.6)
	_set_state(JediState.WALL_RUN)
	face_direction(_wall_run_tangent, 0.0, 0.0)
	play_first_available(PackedStringArray(["jedi_sprint", "jedi_run"]), 0.06, true)
	set_anim_speed_scale(1.18)
	_set_wall_run_roll(float(-_wall_run_side) * WALL_RUN_ROLL_DEG)
	_set_cloth_wall_plane(true, _wall_run_contact, _wall_run_normal)
	AudioManager.play_footstep("jedi", _wall_run_contact, -14.0)
	_pulse_robe_wind(-_wall_run_tangent * 8.5 + _flat(_wall_run_normal) * 4.5)
	return true


func _tick_wall_run(delta: float) -> void:
	if is_on_floor() or _state_time >= WALL_RUN_MAX_TIME:
		_end_wall_run(not is_on_floor())
		return
	# Wall-Kick Leap: push cleanly outward + upward & reset Double-Jump / Air-Dash / Air-Slash!
	if _jump_buffer_timer > 0.0:
		_jump_buffer_timer = 0.0
		_jump_boosting = false
		_double_jump_used = false
		_air_dash_used = false
		_air_slash_used = false
		var wall_n_flat: Vector3 = _flat(_wall_run_normal)
		var kick_h: Vector3 = wall_n_flat * WALL_KICK_OUT_VEL + _wall_run_tangent * WALL_KICK_FWD_VEL
		velocity = Vector3(kick_h.x, WALL_KICK_UP_VEL, kick_h.z)
		face_direction(_flat(kick_h), 0.0, 0.0)
		VfxManager.spawn_force_ring(_wall_run_contact, _wall_run_normal, 1.8)
		_play_sfx_3d_with_fallback("force_precision_evade", "force_slam_boom", _wall_run_contact, -6.5, 0.05, 0.80, 0.78)
		AudioManager.play_footstep("jedi", _wall_run_contact, -12.5)
		_pulse_robe_wind(-_wall_run_tangent * 10.0 + wall_n_flat * 6.5)
		if _has_local_input() and camera_rig != null and camera_rig.has_method("add_fov_punch"):
			camera_rig.call("add_fov_punch", 2.8)
		_end_wall_run(true)
		if play_first_available(PackedStringArray(["jedi_jump_launch", "jedi_jump_air", "jedi_jump"]), 0.05, true) != "":
			_anim_lock_timer = 0.16
		return
	if _try_airborne_ledge_mantle(delta):
		return
	if _queued_action != "" and _queued_action != "pull":
		_end_wall_run(true)
		_try_queued_actions()
		return
	var world := get_world_3d()
	if world == null or world.direct_space_state == null:
		_end_wall_run(true)
		return
	var space := world.direct_space_state
	var chest: Vector3 = global_position + Vector3.UP * 1.05
	var stick_hit: Dictionary = _cast_wall_ray(space, chest, chest - _wall_run_normal * (WALL_RUN_PROBE_DIST + 0.25))
	if stick_hit.is_empty():
		_end_wall_run(true)
		return
	var new_n: Vector3 = (stick_hit["normal"] as Vector3).normalized()
	if absf(new_n.y) > WALL_RUN_MAX_NORMAL_Y:
		_end_wall_run(true)
		return
	var stick_col_v: Variant = stick_hit.get("collider", null)
	if is_instance_valid(stick_col_v) and stick_col_v is Object:
		_wall_run_prev_collider_id = (stick_col_v as Object).get_instance_id()
	_wall_run_normal = new_n
	_wall_run_contact = stick_hit["position"] as Vector3
	var n_flat: Vector3 = _flat(new_n)
	if n_flat.length_squared() > 0.001:
		var tan_a: Vector3 = Vector3.UP.cross(n_flat).normalized()
		var tan_b: Vector3 = -tan_a
		_wall_run_tangent = tan_a if tan_a.dot(_wall_run_tangent) >= tan_b.dot(_wall_run_tangent) else tan_b
	var cruise: Vector3 = _wall_run_tangent * WALL_RUN_SPEED - n_flat * 2.2
	_set_horizontal(cruise)
	face_direction(_wall_run_tangent, delta, 12.0)
	_set_wall_run_roll(float(-_wall_run_side) * WALL_RUN_ROLL_DEG)
	_set_cloth_wall_plane(true, _wall_run_contact, _wall_run_normal)
	_wall_run_step_accum += delta
	if _wall_run_step_accum >= WALL_RUN_STEP_INTERVAL:
		_wall_run_step_accum = 0.0
		AudioManager.play_footstep("jedi", _wall_run_contact, -14.0)
		if VfxManager.has_method("spawn_stagger_dust"):
			VfxManager.spawn_stagger_dust(_wall_run_contact, _wall_run_normal)


func _end_wall_run(apply_same_wall_cd: bool) -> void:
	if apply_same_wall_cd:
		_wall_run_same_cd = WALL_RUN_SAME_WALL_CD
		_wall_run_prev_normal = _wall_run_normal
	_clear_wall_run_roll()
	_set_cloth_wall_plane(false, Vector3.ZERO, Vector3.UP)
	set_anim_speed_scale(1.0)
	if state == JediState.WALL_RUN:
		_set_state(JediState.LOCOMOTION)


func _set_wall_run_roll(roll_deg: float) -> void:
	if not _has_local_input() or XRManager.is_vr_active() or vr_rig != null:
		return
	if camera_rig != null and is_instance_valid(camera_rig) and camera_rig.has_method("set_wall_run_roll"):
		camera_rig.call("set_wall_run_roll", roll_deg)


func _clear_wall_run_roll() -> void:
	if camera_rig != null and is_instance_valid(camera_rig) and camera_rig.has_method("set_wall_run_roll"):
		camera_rig.call("set_wall_run_roll", 0.0)


func _set_cloth_wall_plane(active: bool, point_world: Vector3, normal_world: Vector3) -> void:
	if appearance != null and appearance.robe_cloth != null and is_instance_valid(appearance.robe_cloth):
		if appearance.robe_cloth.has_method("set_wall_plane"):
			appearance.robe_cloth.call("set_wall_plane", active, point_world, normal_world)


func _try_airborne_ledge_mantle(delta: float) -> bool:
	if climb_vault == null or climb_vault.is_active() or _climb_cooldown > 0.0:
		return false
	if is_dead or is_on_floor() or _air_time < 0.08 or velocity.y > 5.5:
		return false
	if state != JediState.LOCOMOTION and state != JediState.WALL_RUN:
		return false
	if _move_world.length() <= 0.25 and not _jump_input_held and state != JediState.WALL_RUN:
		return false
	_climb_probe_accum += delta
	if _climb_probe_accum < 0.06 and _jump_buffer_timer <= 0.0:
		return false
	_climb_probe_accum = 0.0
	var fwd: Vector3 = _flat(_move_world) if _move_world.length() > 0.25 else get_facing_direction()
	if fwd.length_squared() < 0.0001:
		return false
	var info: Dictionary = climb_vault.probe(self, fwd, true)
	if str(info.get("type", "none")) == "none":
		return false
	if state == JediState.WALL_RUN:
		_end_wall_run(true)
	var started: String = climb_vault.try_start(self, fwd, false, true)
	return started != "none"


func _on_climb_vault_started(_action_type: String, info: Dictionary) -> void:
	if lightsaber != null:
		lightsaber.end_swing()
	_jump_boosting = false
	_jump_buffer_timer = 0.0
	_double_jump_used = false
	_air_dash_used = false
	_air_slash_used = false
	is_defending = false
	_climb_saved_mask = collision_mask
	collision_mask = 0
	var fwd: Vector3 = info.get("forward", get_facing_direction()) as Vector3
	if fwd.length_squared() > 0.0001:
		face_direction(fwd, 0.0, 0.0)
	set_anim_speed_scale(1.0)
	play_first_available(PackedStringArray(["jedi_jump_launch", "jedi_jump_air", "jedi_jump_land"]), 0.05, true)
	_pulse_robe_wind(-fwd * 6.5 + Vector3.UP * 3.0)


func _on_climb_vault_finished(_action_type: String) -> void:
	collision_mask = LAYER_WORLD if is_dead else (_climb_saved_mask if _climb_saved_mask != 0 else CHARACTER_COLLISION_MASK)
	_climb_cooldown = 0.25
	_air_time = 0.0
	_pre_land_vy = 0.0
	if _ik_mod != null and is_instance_valid(_ik_mod):
		_ik_mod.trigger_hard_landing_plant(0.45)


# ------------------------------------------------------------------------------
# GUARD-BROKEN & FORCE DASH STRIKE STATES
# ------------------------------------------------------------------------------

func _tick_guard_broken(delta: float) -> void:
	_accelerate_horizontal(Vector3.ZERO, delta)
	is_defending = false
	_queued_action = ""
	var char_gb_t: float = float(get("guard_broken_timer")) if ("guard_broken_timer" in self) else 0.0
	if _state_time >= _guard_broken_duration and (char_gb_t <= 0.0 or _state_time >= _guard_broken_duration + 0.15):
		if "is_guard_broken" in self:
			set("is_guard_broken", false)
		if "guard_broken_timer" in self:
			set("guard_broken_timer", 0.0)
		if _get_posture_ratio_safe() <= 0.05:
			_restore_posture_safe(35.0)
		set_anim_speed_scale(1.0)
		_set_state(JediState.LOCOMOTION)


func _start_dash_strike(explicit_target_pos: Vector3 = Vector3.ZERO) -> bool:
	if is_dead or _is_guard_broken_now() or lightsaber == null or lightsaber.is_thrown():
		return false
	if force != null and not force.spend(DASH_STRIKE_FORCE_COST):
		return false
	_ensure_saber_ignited()
	lightsaber.end_swing()
	_queued_action = ""
	_delay_combo_armed = false
	is_defending = false
	is_sprinting = false
	set_root_motion_enabled(false)
	_dash_strike_target = null
	_dash_strike_has_explicit_pos = false
	_dash_strike_target_pos = Vector3.ZERO
	var aim_f: Vector3 = _get_aim_flat()
	if explicit_target_pos.length_squared() > 0.0001:
		_dash_strike_target_pos = explicit_target_pos
		_dash_strike_has_explicit_pos = true
		if is_inside_tree():
			var best_d: float = 2.5
			for raw_n: Variant in get_tree().get_nodes_in_group("character"):
				if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
					continue
				var c := raw_n as CharacterBase
				if c == self or c.is_dead or c.team == team:
					continue
				var ed: float = c.global_position.distance_to(explicit_target_pos)
				if ed < best_d:
					best_d = ed
					_dash_strike_target = c
	else:
		var locked: CharacterBase = _get_locked_target()
		if locked != null and global_position.distance_to(locked.global_position) <= DASH_STRIKE_MAX_RANGE:
			_dash_strike_target = locked
		elif is_inside_tree():
			var best_score: float = INF
			for raw_n: Variant in get_tree().get_nodes_in_group("character"):
				if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
					continue
				var c := raw_n as CharacterBase
				if c == self or c.is_dead or c.team == team:
					continue
				var to_c: Vector3 = c.global_position - global_position
				to_c.y = 0.0
				var d: float = to_c.length()
				if d < 1.2 or d > DASH_STRIKE_MAX_RANGE:
					continue
				var dot: float = (to_c / d).dot(aim_f)
				if dot < 0.45:
					continue
				var sc: float = d * (1.0 + (1.0 - dot) * 2.5)
				if sc < best_score:
					best_score = sc
					_dash_strike_target = c
	if _dash_strike_target != null:
		_dash_strike_dir = _flat(_dash_strike_target.global_position - global_position)
	elif _dash_strike_has_explicit_pos:
		_dash_strike_dir = _flat(_dash_strike_target_pos - global_position)
	else:
		_dash_strike_dir = aim_f
	if _dash_strike_dir.length_squared() < 0.0001:
		_dash_strike_dir = get_facing_direction()
	_dash_strike_phase = 0
	_dash_strike_phase_t = 0.0
	_dash_strike_traveled = 0.0
	_dash_strike_swing_opened = false
	_dash_strike_swing_closed = false
	_attack_evade_empowered = _evade_counter_timer > 0.0
	if _attack_evade_empowered:
		_evade_counter_timer = 0.0
		if lightsaber.has_method("set_evade_counter_boost"):
			lightsaber.call("set_evade_counter_boost", true)
	face_direction(_dash_strike_dir, 0.0, 0.0)
	_set_state(JediState.DASH_STRIKE)
	play_first_available(PackedStringArray(["jedi_sprint", "jedi_attack_heavy"]), 0.04, true)
	set_anim_speed_scale(1.25)
	VfxManager.spawn_force_ring(global_position + Vector3.UP * 1.0, -_dash_strike_dir, 2.2)
	_play_sfx_3d_with_fallback("force_whip_throw", "force_pull", global_position + Vector3.UP * 1.0, -2.5, 0.05, 0.88, 0.74)
	if _has_local_input() and camera_rig != null and camera_rig.has_method("add_fov_punch"):
		camera_rig.call("add_fov_punch", 3.6)
	_pulse_robe_wind(-_dash_strike_dir * 14.0 + Vector3.UP * 2.5)
	attack_started.emit("dash_strike")
	return true


func _tick_dash_strike(delta: float) -> void:
	_dash_strike_phase_t += delta
	if _dash_strike_phase == 0:
		var goal_dist: float = DASH_STRIKE_MAX_RANGE
		if _dash_strike_target != null and is_instance_valid(_dash_strike_target) and not _dash_strike_target.is_dead:
			var to_t: Vector3 = _dash_strike_target.global_position - global_position
			to_t.y = 0.0
			goal_dist = to_t.length()
			if goal_dist > 0.05:
				_dash_strike_dir = to_t / goal_dist
		elif _dash_strike_has_explicit_pos:
			var to_p: Vector3 = _dash_strike_target_pos - global_position
			to_p.y = 0.0
			goal_dist = to_p.length()
			if goal_dist > 0.05:
				_dash_strike_dir = to_p / goal_dist
		face_direction(_dash_strike_dir, delta, 16.0)
		_set_horizontal(_dash_strike_dir * DASH_STRIKE_SPEED)
		_dash_strike_traveled += DASH_STRIKE_SPEED * delta
		if goal_dist <= DASH_STRIKE_STOP_DIST or _dash_strike_traveled >= DASH_STRIKE_MAX_RANGE or _dash_strike_phase_t >= DASH_STRIKE_MAX_SURGE_TIME or is_on_wall():
			_dash_strike_phase = 1
			_dash_strike_phase_t = 0.0
			play_first_available(PackedStringArray(["jedi_attack_heavy", "jedi_attack_light_3"]), 0.04, true)
			set_anim_speed_scale(1.28)
			_pulse_robe_wind(-_dash_strike_dir * 9.5 + _dash_strike_dir.cross(Vector3.UP) * 6.0 + Vector3.UP * 2.4)
		return
	# Phase 1: Explosive Dash-Strike Heavy Cleave
	_accelerate_horizontal(_dash_strike_dir * 2.2 if _dash_strike_phase_t < 0.14 else Vector3.ZERO, delta)
	if not _dash_strike_swing_opened and _dash_strike_phase_t >= 0.08:
		_dash_strike_swing_opened = true
		var dmg: float = DASH_STRIKE_DAMAGE * (EVADE_COUNTER_DAMAGE_MULT if _attack_evade_empowered else 1.0)
		if lightsaber != null:
			lightsaber.begin_swing(dmg, "dash_strike", HEAVY_KNOCKBACK, false, DASH_STRIKE_POSTURE_DAMAGE)
		var sw_p: float = lightsaber.get_swing_pitch() if (lightsaber != null and lightsaber.has_method("get_swing_pitch")) else 1.0
		AudioManager.play_3d("saber_swing_heavy", global_position + Vector3.UP * 1.2, -1.5, 0.05, sw_p * 1.08)
	if _dash_strike_swing_opened and not _dash_strike_swing_closed and _dash_strike_phase_t >= 0.28:
		_dash_strike_swing_closed = true
		if lightsaber != null:
			lightsaber.end_swing()
	if _dash_strike_swing_closed and _queued_action == "dodge" and _dodge_cooldown <= 0.0:
		_end_dash_strike()
		_try_queued_actions()
		return
	if _dash_strike_phase_t >= DASH_STRIKE_CLEAVE_DURATION:
		_end_dash_strike()


func _end_dash_strike() -> void:
	if lightsaber != null:
		lightsaber.end_swing()
		if _evade_counter_timer <= 0.0 and lightsaber.has_method("set_evade_counter_boost"):
			lightsaber.call("set_evade_counter_boost", false)
	_attack_evade_empowered = false
	_dash_strike_target = null
	_dash_strike_has_explicit_pos = false
	set_anim_speed_scale(1.0)
	if state == JediState.DASH_STRIKE:
		_set_state(JediState.LOCOMOTION)


# ------------------------------------------------------------------------------
# LOCOMOTION
# ------------------------------------------------------------------------------

func _tick_locomotion(delta: float) -> void:
	var saber_thrown_now: bool = lightsaber != null and lightsaber.is_thrown()
	var defending := _defend_input and not saber_thrown_now and not _is_guard_broken_now()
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
	var locked: CharacterBase = _get_locked_target()
	if defending:
		var def_face: Vector3 = _flat(locked.global_position - global_position) if locked != null else _get_aim_flat()
		if def_face.length_squared() < 0.0001:
			def_face = _get_aim_flat()
		face_direction(def_face, delta, DEFEND_TURN_SPEED)
	elif locked != null and not is_sprinting:
		var to_locked: Vector3 = _flat(locked.global_position - global_position)
		if to_locked.length_squared() > 0.0001:
			face_direction(to_locked, delta, DEFEND_TURN_SPEED * 1.45)
	elif mag > 0.08:
		var turn_spd := AIR_TURN_SPEED if not is_on_floor() else (SPRINT_TURN_SPEED if is_sprinting else TURN_SPEED)
		face_direction(dir, delta, turn_spd)
	elif vr_rig != null and is_instance_valid(vr_rig) and "xr_camera" in vr_rig:
		var xcam_raw: Variant = vr_rig.get("xr_camera")
		if is_instance_valid(xcam_raw) and xcam_raw is Node3D:
			var xcam := xcam_raw as Node3D
			if xcam.is_inside_tree():
				var h_fwd := _flat(-xcam.global_basis.z)
				if h_fwd.length_squared() > 0.001:
					face_direction(h_fwd, delta, 8.5)
	elif aim_direction_override.length_squared() > 0.0001 and (not is_player_controlled or jedi_ai_override):
		face_direction(aim_direction_override, delta, IDLE_AIM_TURN_SPEED)
	_try_start_jump()
	if not is_on_floor():
		if _try_airborne_ledge_mantle(delta):
			return
		if _try_start_wall_run():
			return
	_update_locomotion_anim(defending, dir)
	_try_queued_actions()


func _update_locomotion_anim(defending: bool, move_dir: Vector3) -> void:
	if _anim_lock_timer > 0.0:
		if not _clash_lockup_holding:
			set_anim_speed_scale(1.0)
		return
	if is_turning_in_place() and Vector2(velocity.x, velocity.z).length() < 0.35 and is_on_floor():
		return
	if not is_on_floor():
		set_anim_speed_scale(1.0)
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
	var fwd_mps := h_vel.dot(f)
	var strafe_mps := h_vel.dot(r)
	var locked_strafe: bool = (_get_locked_target() != null and not is_sprinting)
	var backpedaling: bool = (fwd_mps < -0.25 and absf(fwd_mps) > absf(strafe_mps))
	if defending and speed <= 0.35:
		chosen = "jedi_guard_idle"
	elif backpedaling and speed > 0.35:
		chosen = "jedi_walk_back" if has_anim("jedi_walk_back") else "jedi_walk_guard"
	elif defending or (locked_strafe and speed > 0.4 and absf(strafe_mps) > absf(fwd_mps)):
		if speed > 0.4:
			var side := move_dir.dot(r)
			if absf(side) > absf(move_dir.dot(f)):
				chosen = "jedi_strafe_r" if side > 0.0 else "jedi_strafe_l"
			else:
				chosen = "jedi_walk_guard"
		else:
			chosen = "jedi_guard_idle"
	elif speed > 5.4:
		chosen = "jedi_sprint"
	elif speed > 3.1:
		chosen = "jedi_run"
	elif speed > 0.35:
		chosen = "jedi_walk"
	else:
		chosen = "jedi_idle_ready"
	if not has_anim(chosen):
		chosen = "jedi_idle_ready" if has_anim("jedi_idle_ready") else "jedi_idle"
	_active_loco_clip = chosen
	if has_animation_tree():
		var local_mps := Vector2(strafe_mps, fwd_mps)
		var tree_spd := compute_locomotion_time_scale(local_mps)
		var upper_clip := _pick_first_existing_clip(["jedi_guard_idle", "jedi_deflect_mid", "jedi_walk_guard", "jedi_idle_ready"]) if defending else ""
		var upper_w := 0.94 if defending else 0.0
		update_locomotion_blend_space(local_mps, tree_spd, chosen, upper_clip, upper_w)
	else:
		var ref_spd := get_anim_ground_speed(chosen, 0.0)
		var spd_scale := clampf(speed / ref_spd, 0.65, 1.35) if (ref_spd > 0.1 and speed > 0.35) else 1.0
		play_first_available(PackedStringArray([chosen, "jedi_idle_ready", "jedi_idle"]), 0.16)
		set_anim_speed_scale(spd_scale if uses_real_walk_back() or not backpedaling else -clampf(spd_scale, 0.72, 1.15))


func _try_queued_actions() -> void:
	if _queued_action == "" or _is_guard_broken_now():
		return
	var action := _queued_action
	var consumed := true
	match action:
		"light":
			_start_light_attack()
		"heavy":
			_start_heavy_attack()
		"unblockable":
			_start_unblockable_attack()
		"dash_strike":
			var target_p: Vector3 = _dash_strike_target_pos if _dash_strike_has_explicit_pos else Vector3.ZERO
			consumed = _start_dash_strike(target_p)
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
	if _riposte_window_timer > 0.0 and is_on_floor() and _try_start_riposte_slash():
		return
	if not is_on_floor():
		if not _air_slash_used:
			_start_air_slash()
		return
	# Fallen Order Delay-Combo Heavy Cleave (pause 0.24..0.56 s after Light 1 or Light 2 active frames).
	if _delay_combo_armed and _delay_combo_elapsed >= DELAY_COMBO_MIN and _delay_combo_elapsed <= DELAY_COMBO_MAX:
		_delay_combo_armed = false
		_delay_combo_glint_done = false
		_last_attack_was_sprint_slash = false
		_begin_attack(DELAY_CLEAVE_ATTACK, DELAY_CLEAVE_DAMAGE, "delay_cleave", 1.18, DELAY_CLEAVE_POSTURE_DAMAGE, false)
		_lunge_speed_cur = 5.8
		_lunge_timer = 0.18
		_combo_index = 0
		_combo_reset_timer = 0.0
		_pulse_robe_wind(-_lunge_dir * 8.6 + _lunge_dir.cross(Vector3.UP) * 7.2 + Vector3.UP * 2.4)
		return
	_delay_combo_armed = false
	_delay_combo_glint_done = false
	var hs := Vector2(velocity.x, velocity.z).length()
	var is_sprint_slash := is_sprinting and hs >= SPRINT_SLASH_MIN_SPEED
	_last_attack_was_sprint_slash = is_sprint_slash
	if _combo_reset_timer <= 0.0:
		_combo_index = 0
	var data: Dictionary = LIGHT_ATTACKS[_combo_index]
	var dmg := LIGHT_DAMAGE + (SPRINT_SLASH_BONUS_DAMAGE if is_sprint_slash else 0.0)
	_begin_attack(data, dmg, "light", LIGHT_TEMPO, LIGHT_POSTURE_DAMAGE, false)
	_lunge_speed_cur = LUNGE_SPEED * (SPRINT_SLASH_LUNGE_MULT if is_sprint_slash else 1.0)
	_lunge_timer = LUNGE_TIME * (SPRINT_SLASH_TIME_MULT if is_sprint_slash else 1.0)
	if is_sprint_slash and _has_local_input() and camera_rig != null and camera_rig.has_method("add_fov_punch"):
		camera_rig.call("add_fov_punch", 2.2)
	_combo_index = (_combo_index + 1) % LIGHT_ATTACKS.size()
	_combo_reset_timer = (float(data["duration"]) / LIGHT_TEMPO) + COMBO_RESET_TIME
	var swing_side := _lunge_dir.cross(Vector3.UP)
	var arc_sign := -1.0 if (_combo_index == 1) else 1.0
	var swing_wind := -_lunge_dir * (10.5 if is_sprint_slash else 5.8) + swing_side * (5.6 * arc_sign) + Vector3.UP * (2.6 if is_sprint_slash else 1.4)
	_pulse_robe_wind(swing_wind)


func _start_air_slash() -> void:
	_air_slash_used = true
	_air_slash_hang_timer = AIR_SLASH_HANG_TIME
	_jump_boosting = false
	velocity.y = maxf(velocity.y * 0.35, 0.8)
	_last_attack_was_sprint_slash = false
	_delay_combo_armed = false
	_begin_attack(AIR_SLASH_ATTACK, AIR_SLASH_DAMAGE, "air_slash", 1.0, LIGHT_POSTURE_DAMAGE, false)
	_lunge_speed_cur = LUNGE_SPEED * 0.9
	_lunge_timer = 0.14
	_pulse_robe_wind(-_lunge_dir * 7.5 + _lunge_dir.cross(Vector3.UP) * 6.0 + Vector3.UP * 2.0)


func _start_heavy_attack() -> void:
	if lightsaber != null and lightsaber.is_thrown():
		lightsaber.recall_throw()
		return
	if not is_on_floor() and _air_time >= FORCE_SLAM_MIN_AIR_TIME:
		_start_force_slam()
		return
	if _riposte_window_timer > 0.0 and is_on_floor() and _try_start_riposte_slash():
		return
	if try_start_takedown_finisher():
		return
	_delay_combo_armed = false
	_delay_combo_glint_done = false
	_last_attack_was_sprint_slash = false
	_begin_attack(HEAVY_ATTACK, HEAVY_DAMAGE, "heavy", HEAVY_TEMPO, HEAVY_POSTURE_DAMAGE, false)
	_combo_index = 0
	_combo_reset_timer = 0.0
	_lunge_timer = 0.0
	_lunge_speed_cur = LUNGE_SPEED
	_pulse_robe_wind(-_lunge_dir * 7.8 + _lunge_dir.cross(Vector3.UP) * 6.8 + Vector3.UP * 2.8)


func _start_unblockable_attack() -> void:
	if lightsaber != null and lightsaber.is_thrown():
		lightsaber.recall_throw()
		return
	_delay_combo_armed = false
	_delay_combo_glint_done = false
	_last_attack_was_sprint_slash = false
	_begin_attack(UNBLOCKABLE_ATTACK, UNBLOCKABLE_DAMAGE, "unblockable", 0.56, UNBLOCKABLE_POSTURE_DAMAGE, true)
	_set_unblockable_flag(true)
	_combo_index = 0
	_combo_reset_timer = 0.0
	_lunge_timer = 0.0
	_lunge_speed_cur = HEAVY_LUNGE_SPEED
	var hilt_pos: Vector3 = lightsaber.get_blade_base() if lightsaber != null else (global_position + Vector3.UP * 1.25 + get_facing_direction() * 0.45)
	var windup_sec: float = float(UNBLOCKABLE_ATTACK["windup_telegraph"])
	if VfxManager.has_method("apply_unblockable_telegraph"):
		VfxManager.call("apply_unblockable_telegraph", self, windup_sec, hilt_pos)
	else:
		VfxManager.spawn_impact_flash(hilt_pos, Color(1.0, 0.12, 0.06), 6.4, 5.2, 0.34)
	if lightsaber != null and lightsaber.has_method("set_unblockable_glow"):
		lightsaber.call("set_unblockable_glow", 1.0)
	_play_sfx_3d_with_fallback("saber_unblockable_warn", "force_push_charge", global_position + Vector3.UP * 1.2, -1.5, 0.04, 1.0, 0.62)
	_broadcast_mp_combat_event("unblockable_telegraph", _soft_lock_target, hilt_pos, _lunge_dir, windup_sec, {"duration": windup_sec})
	_pulse_robe_wind(-_lunge_dir * 8.5 + Vector3.UP * 3.0)


func _try_start_riposte_slash() -> bool:
	if _riposte_window_timer <= 0.0 or lightsaber == null or lightsaber.is_thrown():
		return false
	var candidate: CharacterBase = _riposte_target
	if candidate == null or not is_instance_valid(candidate) or candidate.is_dead or candidate.team == team or global_position.distance_to(candidate.global_position) > RIPOSTE_RANGE:
		candidate = null
		if is_inside_tree():
			var best_d: float = RIPOSTE_RANGE
			for raw_n: Variant in get_tree().get_nodes_in_group("character"):
				if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
					continue
				var c := raw_n as CharacterBase
				if c == self or c.is_dead or c.team == team:
					continue
				var c_gb: bool = bool(c.get("is_guard_broken")) if ("is_guard_broken" in c) else false
				if c.stun_timer <= 0.0 and not c_gb:
					continue
				var d: float = global_position.distance_to(c.global_position)
				if d < best_d:
					best_d = d
					candidate = c
	if candidate == null:
		return false
	_riposte_window_timer = 0.0
	_riposte_target = null
	_delay_combo_armed = false
	_last_attack_was_sprint_slash = false
	invulnerable_timer = maxf(invulnerable_timer, 0.36)
	_soft_lock_target = candidate
	var to_t: Vector3 = _flat(candidate.global_position - global_position)
	_begin_attack(RIPOSTE_ATTACK, RIPOSTE_DAMAGE, "riposte", 1.38, 65.0, false)
	if to_t.length_squared() > 0.0001:
		_lunge_dir = to_t
		face_direction(_lunge_dir, 0.0, 0.0)
	_lunge_speed_cur = 7.4
	_lunge_timer = 0.16
	var flash_pos: Vector3 = lightsaber.get_blade_base()
	if VfxManager.has_method("spawn_parry_golden_burst"):
		VfxManager.call("spawn_parry_golden_burst", flash_pos, _lunge_dir)
	else:
		VfxManager.spawn_impact_flash(flash_pos, Color(1.0, 0.86, 0.28), 7.4, 6.2, 0.18)
	_trigger_hud_fx_pulse(0.55, Color(1.0, 0.84, 0.26), 0.28)
	_pulse_robe_wind(-_lunge_dir * 10.5 + Vector3.UP * 2.6)
	return true


func _start_pull_slash() -> void:
	var victim: CharacterBase = force.get_held_trooper() if force != null else null
	if victim == null or not is_instance_valid(victim):
		_set_state(JediState.LOCOMOTION)
		return
	var to_v: Vector3 = _flat(victim.global_position - global_position)
	if force != null and force.is_holding():
		force.release_hold(Vector3.ZERO)
	victim.stun_timer = maxf(victim.stun_timer, 0.65)
	_pull_queued_followup = ""
	_delay_combo_armed = false
	_last_attack_was_sprint_slash = false
	_soft_lock_target = victim
	_begin_attack(PULL_SLASH_ATTACK, PULL_SLASH_DAMAGE, "pull_slash", 1.24, 60.0, false)
	if to_v.length_squared() > 0.0001:
		_lunge_dir = to_v
		face_direction(_lunge_dir, 0.0, 0.0)
	_lunge_speed_cur = 5.6
	_lunge_timer = 0.16
	_pulse_robe_wind(-_lunge_dir * 9.5 + _lunge_dir.cross(Vector3.UP) * 6.5 + Vector3.UP * 2.0)


## v1.31.0 N3: Brisk 0.55 s i-framed Close-Range Takedown Finisher against staggered / guard-broken / low-HP / Force-Held enemies!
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
		for raw_n: Variant in get_tree().get_nodes_in_group("character"):
			if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
				continue
			var c := raw_n as CharacterBase
			if c == self or c.is_dead or c.team == team:
				continue
			var diff := c.global_position - global_position
			diff.y = 0.0
			var d := diff.length()
			if d > best_d or d < 0.05:
				continue
			if (diff / d).dot(aim_f) < 0.30:
				continue
			var c_gb: bool = bool(c.get("is_guard_broken")) if ("is_guard_broken" in c) else false
			var c_stag: int = int(c.get("stagger_tier")) if ("stagger_tier" in c) else 0
			var is_vulnerable := c.stun_timer > 0.0 or c_gb or c_stag >= 2 or c.is_force_held or c.is_force_grabbed \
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


## Throws the ignited lightsaber in a spinning homing boomerang arc (costs 25 Force, 18 m range).
func start_saber_throw(custom_dir: Vector3 = Vector3.ZERO, homing_target: Node3D = null) -> bool:
	if is_dead or _is_guard_broken_now() or lightsaber == null or lightsaber.is_thrown() or _saber_throw_cd > 0.0:
		return false
	if force != null and not force.spend(SABER_THROW_FORCE_COST):
		return false
	var target_homing: Node3D = homing_target
	if target_homing == null:
		var locked: CharacterBase = _get_locked_target()
		if locked != null and global_position.distance_to(locked.global_position) <= SABER_THROW_RANGE + 3.0:
			target_homing = locked
	var dir := custom_dir.normalized() if custom_dir.length_squared() > 0.0001 else Vector3.ZERO
	if dir.length_squared() < 0.0001 and target_homing != null and is_instance_valid(target_homing):
		var tp: Vector3 = (target_homing as CharacterBase).get_chest_position() if target_homing is CharacterBase else target_homing.global_position
		dir = (tp - (global_position + Vector3.UP * 1.32)).normalized()
	if dir.length_squared() < 0.0001:
		dir = get_aim_direction()
	if dir.length_squared() < 0.0001:
		dir = get_facing_direction()
	var origin := global_position + Vector3.UP * 1.32 + dir * 0.65
	if not lightsaber.launch_throw(origin, dir, SABER_THROW_RANGE, SABER_THROW_SPEED, target_homing):
		return false
	_saber_throw_cd = SABER_THROW_COOLDOWN
	face_direction(_flat(dir), 0.0, 0.0)
	play_first_available(PackedStringArray(["jedi_force_push_release", "jedi_attack_light_1"]), 0.05, true)
	_anim_lock_timer = 0.24
	if _has_local_input() and camera_rig != null and camera_rig.has_method("add_fov_punch"):
		camera_rig.call("add_fov_punch", 2.0)
	_pulse_robe_wind(dir * 8.5 + Vector3.UP * 1.8)
	_broadcast_mp_combat_event("saber_throw", target_homing, origin, dir, 1.0)
	attack_started.emit("saber_throw")
	return true


func is_saber_thrown() -> bool:
	return lightsaber != null and lightsaber.is_thrown()


func get_saber_throw_cooldown() -> float:
	return _saber_throw_cd


func was_last_attack_sprint_slash() -> bool:
	return _last_attack_was_sprint_slash


## Targeted Aerial Plunge Slam: plunges from mid-air with height-scaled damage (85..150), 55 ms hitstop & saber ground-stab.
func _start_force_slam() -> void:
	_ensure_saber_ignited()
	if lightsaber != null:
		lightsaber.end_swing()
	_queued_action = ""
	_jump_boosting = false
	_slam_detonated = false
	_slam_start_y = global_position.y
	_slam_target = _find_plunge_slam_target()
	if _slam_target != null and is_instance_valid(_slam_target):
		_slam_dir = _flat(_slam_target.global_position - global_position)
	else:
		_slam_dir = _soft_lock_direction()
	if _slam_dir.length_squared() < 0.0001:
		_slam_dir = get_facing_direction()
	face_direction(_slam_dir, 0.0, 0.0)
	_set_state(JediState.FORCE_SLAM)
	is_defending = false
	is_sprinting = false
	set_root_motion_enabled(false)
	velocity.x = _slam_dir.x * 5.2
	velocity.z = _slam_dir.z * 5.2
	velocity.y = -FORCE_SLAM_PLUNGE_SPEED
	play_first_available(PackedStringArray(["jedi_attack_heavy", "jedi_fall"]), 0.05, true)
	AudioManager.play_3d("saber_swing_heavy", global_position + Vector3.UP * 1.2, -2.0, 0.06, 0.90)
	_start_slam_dive_audio()
	_pulse_robe_wind(Vector3.UP * 11.0 - _slam_dir * 6.0)
	attack_started.emit("force_slam")


func _find_plunge_slam_target() -> CharacterBase:
	var locked: CharacterBase = _get_locked_target()
	if locked != null and global_position.distance_to(locked.global_position) <= FORCE_SLAM_STEER_RANGE and locked.global_position.y <= global_position.y + 0.6:
		return locked
	if not is_inside_tree():
		return null
	var aim_f: Vector3 = _get_aim_flat()
	var best: CharacterBase = null
	var best_score: float = INF
	for raw_n: Variant in get_tree().get_nodes_in_group("character"):
		if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
			continue
		var c := raw_n as CharacterBase
		if c == self or c.is_dead or c.team == team:
			continue
		if c.global_position.y > global_position.y + 0.5:
			continue
		var diff: Vector3 = c.global_position - global_position
		var flat_d: float = Vector2(diff.x, diff.z).length()
		if flat_d > FORCE_SLAM_STEER_RANGE:
			continue
		var dot: float = (_flat(diff).dot(aim_f)) if flat_d > 0.25 else 1.0
		if dot < 0.20:
			continue
		var sc: float = flat_d * (1.0 + (1.0 - dot) * 2.2)
		if sc < best_score:
			best_score = sc
			best = c
	return best


func _start_slam_dive_audio() -> void:
	_stop_slam_dive_audio()
	if DisplayServer.get_name() == "headless" or not AudioManager.has_method("create_looping_player_3d"):
		return
	var sfx_key: String = "force_plunge_dive_loop"
	if AudioManager.has_method("get_stream") and AudioManager.call("get_stream", sfx_key) == null:
		sfx_key = "force_grab_loop"
	var pl_raw: Variant = AudioManager.call("create_looping_player_3d", sfx_key, self, -7.0, 5.0, 28.0)
	if is_instance_valid(pl_raw) and pl_raw is AudioStreamPlayer3D:
		_slam_dive_player = pl_raw as AudioStreamPlayer3D
		_slam_dive_player.pitch_scale = 0.84
		_slam_dive_player.play()


func _stop_slam_dive_audio() -> void:
	if _slam_dive_player != null and is_instance_valid(_slam_dive_player):
		_slam_dive_player.stop()
		_slam_dive_player.queue_free()
	_slam_dive_player = null


func _tick_force_slam(delta: float) -> void:
	if not _slam_detonated:
		# Steer horizontally toward targeted enemy beneath the plunge!
		if _slam_target != null and is_instance_valid(_slam_target) and not _slam_target.is_dead:
			var to_t: Vector3 = _slam_target.global_position - global_position
			to_t.y = 0.0
			var td: float = to_t.length()
			if td > 0.45 and td <= FORCE_SLAM_STEER_RANGE:
				var desired_h: Vector3 = (to_t / td) * minf(td * 3.8, 7.8)
				velocity.x = lerpf(velocity.x, desired_h.x, minf(1.0, delta * 9.0))
				velocity.z = lerpf(velocity.z, desired_h.z, minf(1.0, delta * 9.0))
				face_direction(to_t / td, delta, 12.0)
		if _slam_dive_player != null and is_instance_valid(_slam_dive_player):
			_slam_dive_player.pitch_scale = lerpf(0.84, 0.98, clampf(_state_time / 0.65, 0.0, 1.0))
		velocity.y = minf(velocity.y - get_gravity_strength() * 1.5 * delta, -FORCE_SLAM_PLUNGE_SPEED)
		if is_on_floor() or _state_time >= 1.4:
			_detonate_force_slam()
	else:
		_accelerate_horizontal(Vector3.ZERO, delta)
		if _state_time >= 0.24 and (_queued_action == "dodge" or _defend_input):
			_slam_target = null
			_set_state(JediState.LOCOMOTION)
			_try_queued_actions()
			return
		if _state_time >= 0.42:
			_slam_target = null
			_set_state(JediState.LOCOMOTION)


func _detonate_force_slam() -> void:
	_stop_slam_dive_audio()
	_slam_detonated = true
	_state_time = 0.0
	velocity = Vector3.ZERO
	var drop_h: float = maxf(_slam_start_y - global_position.y, 0.0)
	var drop_t: float = clampf((drop_h - 1.5) / 5.5, 0.0, 1.0)
	var slam_dmg: float = lerpf(FORCE_SLAM_DAMAGE, FORCE_SLAM_MAX_DAMAGE, drop_t)
	var slam_radius: float = lerpf(FORCE_SLAM_RADIUS, FORCE_SLAM_MAX_RADIUS, drop_t)
	var origin := global_position + Vector3.UP * 0.25
	var blade_col := lightsaber.blade_color if lightsaber != null else Color(0.24, 0.68, 1.0)
	AudioManager.play_3d("force_slam_boom", origin, lerpf(-2.0, 0.2, drop_t), 0.05, lerpf(0.96, 0.80, drop_t))
	_play_sfx_3d_with_fallback("saber_ground_stab", "saber_hit", origin, -1.5, 0.05, 1.0, 0.88)
	if AudioManager.has_method("report_noise"):
		AudioManager.report_noise(origin, 42.0 + 12.0 * drop_t, team)
	if VfxManager.has_method("spawn_surface_shockwave"):
		VfxManager.call("spawn_surface_shockwave", origin, Vector3.UP, slam_radius * 1.15, blade_col)
	VfxManager.spawn_force_ring(origin, Vector3.UP, slam_radius * 1.15)
	VfxManager.spawn_impact_flash(origin + Vector3.UP * 0.2, blade_col.lerp(Color(0.85, 0.92, 1.0), 0.45), 6.5 + 2.5 * drop_t, 7.2 + 2.0 * drop_t, 0.24)
	VfxManager.spawn_spark_burst(origin + Vector3.UP * 0.12, blade_col.lerp(Color(1.0, 0.86, 0.52), 0.5), 26, Vector3.UP, 68.0)
	_broadcast_mp_combat_event("force_slam", null, origin, Vector3.UP, drop_t, {"radius": slam_radius})
	_pulse_robe_wind(Vector3.UP * (9.5 + 3.5 * drop_t) - _slam_dir * 8.5)
	if _ik_mod != null and is_instance_valid(_ik_mod):
		_ik_mod.trigger_hard_landing_plant(lerpf(0.75, 1.0, drop_t))
	var is_vr: bool = vr_rig != null and is_instance_valid(vr_rig) and XRManager.is_vr_active()
	if not is_vr and is_locally_simulated():
		trigger_hitstop(SLAM_HITSTOP_SEC)
	if is_inside_tree():
		RobeClothModifier.broadcast_force_gust(get_tree(), origin, Vector3.UP, 22.0 + 8.0 * drop_t, slam_radius + 4.5)
	if _has_local_input() and camera_rig != null:
		camera_rig.add_shake(0.55 + 0.20 * drop_t)
		if camera_rig.has_method("add_landing_dip"):
			camera_rig.call("add_landing_dip", lerpf(0.26, 0.34, drop_t))
	_trigger_hud_fx_pulse(0.78, blade_col, 0.42)
	if not is_inside_tree():
		return
	var r2 := slam_radius * slam_radius
	for raw_n: Variant in get_tree().get_nodes_in_group("character"):
		if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
			continue
		var c := raw_n as CharacterBase
		if c == self or c.is_dead or c.team == team:
			continue
		var diff := c.global_position - global_position
		if diff.length_squared() > r2:
			continue
		var flat_d := Vector3(diff.x, 0.0, diff.z)
		var away := flat_d.normalized() if flat_d.length_squared() > 0.0001 else get_facing_direction()
		var falloff := clampf(1.0 - (diff.length() / slam_radius) * 0.35, 0.55, 1.0)
		var launch_v := away * (FORCE_SLAM_LAUNCH_SPEED * falloff) + Vector3.UP * (5.2 * falloff)
		if c.has_method("apply_posture_damage"):
			c.call("apply_posture_damage", 60.0 * falloff, self, c.get_chest_position())
		c.set_pending_damage_kind("force")
		c.set_pending_hit_context("heavy", away)
		c.apply_damage(slam_dmg * falloff, self, c.get_chest_position(), launch_v)
		if not c.is_dead and c.has_method("launch_as_thrown"):
			c.launch_as_thrown(launch_v, self)
	var prop_r2 := (slam_radius + 0.8) * (slam_radius + 0.8)
	for raw_pn: Variant in get_tree().get_nodes_in_group("physics_prop"):
		if not is_instance_valid(raw_pn) or not (raw_pn is PhysicsProp):
			continue
		var prop := raw_pn as PhysicsProp
		var diff_p := prop.global_position - global_position
		if diff_p.length_squared() > prop_r2:
			continue
		var pdir := (diff_p.normalized() + Vector3.UP * 0.45).normalized()
		prop.thrower = self
		if prop.has_method("take_prop_damage"):
			prop.call("take_prop_damage", 120.0, prop.global_position, pdir * 13.0)
		else:
			prop.apply_impulse(pdir * prop.mass * 8.5)


## Resolves authoritative attack clip & `hit_window` [active_start, active_end] dynamically from anim_metadata.json (v2.2.0 A3).
func get_resolved_attack_data(data: Dictionary, kind: String = "") -> Dictionary:
	var resolved := data.duplicate()
	var anim_name := str(resolved.get("anim", ""))
	if not has_anim(anim_name) and resolved.has("fallback_anim"):
		var fb := str(resolved["fallback_anim"])
		if has_anim(fb):
			anim_name = fb
			resolved["anim"] = anim_name
	var meta := get_anim_metadata(anim_name)
	if not meta.is_empty() and kind != "unblockable" and kind != "delay_cleave":
		var hw: Variant = meta.get("hit_window", null)
		if hw is Array and (hw as Array).size() >= 2:
			var a_start := float((hw as Array)[0])
			var a_end := float((hw as Array)[1])
			if a_end > a_start:
				resolved["active_start"] = a_start
				resolved["active_end"] = a_end
				resolved["combo_open"] = maxf(float(resolved.get("combo_open", a_end)), a_end)
		if meta.has("duration_sec"):
			var d_meta := float(meta["duration_sec"])
			if d_meta > 0.1:
				resolved["duration"] = d_meta
				resolved["combo_open"] = minf(float(resolved.get("combo_open", d_meta)), d_meta)
	return resolved


func _begin_attack(data: Dictionary, damage: float, kind: String, custom_tempo: float = -1.0, posture_dmg: float = -1.0, is_unblockable: bool = false) -> void:
	_ensure_saber_ignited()
	if lightsaber != null:
		lightsaber.end_swing()
	_queued_action = ""
	var prev_was_attack := (state == JediState.ATTACK)
	_set_state(JediState.ATTACK)
	_attack_data = get_resolved_attack_data(data, kind)
	_attack_evade_empowered = _evade_counter_timer > 0.0
	if _attack_evade_empowered:
		_evade_counter_timer = 0.0
		if lightsaber != null and lightsaber.has_method("set_evade_counter_boost"):
			lightsaber.call("set_evade_counter_boost", true)
	_attack_damage = damage * (EVADE_COUNTER_DAMAGE_MULT if _attack_evade_empowered else 1.0)
	_attack_kind = kind
	_attack_is_unblockable = is_unblockable
	_attack_posture_damage = posture_dmg if posture_dmg >= 0.0 else (LIGHT_POSTURE_DAMAGE if kind == "light" else HEAVY_POSTURE_DAMAGE)
	_attack_window_open = false
	_attack_window_done = false
	is_defending = false
	is_sprinting = false
	if _soft_lock_target == null or not is_instance_valid(_soft_lock_target) or _soft_lock_target.is_dead:
		_lunge_dir = _soft_lock_direction()
	else:
		_lunge_dir = _flat(_soft_lock_target.global_position - global_position)
		if _lunge_dir.length_squared() < 0.0001:
			_lunge_dir = _soft_lock_direction()
	face_direction(_lunge_dir, 0.0, 0.0)
	set_root_motion_enabled(kind != "air_slash")
	_attack_tempo = custom_tempo if custom_tempo > 0.0 else (LIGHT_TEMPO if kind == "light" else HEAVY_TEMPO)
	if _attack_evade_empowered and not is_unblockable:
		_attack_tempo *= 1.12
	set_anim_speed_scale(_attack_tempo)
	var combo_blend := 0.08 if prev_was_attack else 0.07
	play_anim(str(_attack_data["anim"]), combo_blend, true)
	attack_started.emit(kind)


func _tick_attack(delta: float) -> void:
	var anim_name := str(_attack_data["anim"])
	var tempo := _attack_tempo
	var t := _state_time * tempo
	if anim_player != null and anim_player.current_animation == anim_name and anim_player.is_playing() and _attack_kind != "unblockable":
		t = anim_player.current_animation_position
	elif _attack_kind == "unblockable":
		# Track elapsed wall time directly for crisp 0.60 s crimson windup telegraph & 0.60..0.80 s strike window!
		t = _state_time
	var active_start := float(_attack_data["active_start"])
	var active_end := float(_attack_data["active_end"])
	var combo_open := maxf(float(_attack_data["combo_open"]), active_end)
	var duration := float(_attack_data["duration"])
	# If local player held Heavy past threshold during early heavy windup, morph cleanly into Force Dash Strike!
	if _queued_action == "dash_strike" and _attack_kind == "heavy" and not _attack_window_open and not _attack_window_done \
			and (force == null or force.has_energy(DASH_STRIKE_FORCE_COST)) and lightsaber != null and not lightsaber.is_thrown():
		_end_attack()
		_try_queued_actions()
		return
	var too_close := false
	if _soft_lock_target != null and is_instance_valid(_soft_lock_target) and not _soft_lock_target.is_dead:
		var dist := Vector2(_soft_lock_target.global_position.x - global_position.x, _soft_lock_target.global_position.z - global_position.z).length()
		too_close = dist <= SOFT_LOCK_STOP_DIST
	if _attack_kind in ["light", "delay_cleave", "air_slash", "pull_slash", "riposte"]:
		if _lunge_timer > 0.0 and not too_close:
			_lunge_timer -= delta
			var evade_lunge_mult: float = 1.22 if _attack_evade_empowered else 1.0
			_set_horizontal(_lunge_dir * (_lunge_speed_cur * evade_lunge_mult))
		else:
			_lunge_timer = 0.0
			_accelerate_horizontal(Vector3.ZERO, delta)
	elif _attack_kind == "unblockable":
		# Lock facing 0.14 s before strike so late lateral Precision Evades reliably clear the crimson cleave!
		if t < active_start - 0.14:
			_lunge_dir = _soft_lock_direction()
			face_direction(_lunge_dir, delta, ATTACK_TURN_SPEED)
		if t >= active_start - 0.12 and t < active_end and not too_close:
			_set_horizontal(_lunge_dir * (HEAVY_LUNGE_SPEED * 1.45))
		else:
			_accelerate_horizontal(Vector3.ZERO, delta)
		if t >= active_start and _attack_tempo < 1.0:
			_attack_tempo = 1.12
			set_anim_speed_scale(_attack_tempo)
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
		if _attack_kind in ["unblockable", "pull_slash", "riposte"]:
			swing_kind = "heavy"
		var kb := LIGHT_FINISHER_KNOCKBACK if is_finisher else (LIGHT_KNOCKBACK if (_attack_kind == "light" or _attack_kind == "air_slash") else HEAVY_KNOCKBACK)
		if _attack_kind == "unblockable":
			kb = 5.5
		if lightsaber != null:
			lightsaber.begin_swing(_attack_damage, swing_kind, kb, _attack_is_unblockable, _attack_posture_damage)
		var sw_pitch: float = lightsaber.get_swing_pitch() if (lightsaber != null and lightsaber.has_method("get_swing_pitch")) else 1.0
		if _attack_kind in ["light", "air_slash"]:
			AudioManager.play_3d("saber_swing_light", global_position + Vector3.UP * 1.2, -3.0, 0.05, sw_pitch * (1.10 if (_last_attack_was_sprint_slash or _attack_kind == "air_slash") else 1.0))
		else:
			AudioManager.play_3d("saber_swing_heavy", global_position + Vector3.UP * 1.2, -1.8, 0.05, sw_pitch * (1.12 if _attack_kind == "riposte" else 1.0))
	if _attack_window_open and t >= active_end:
		_attack_window_open = false
		_attack_window_done = true
		if lightsaber != null:
			lightsaber.end_swing()
			if _attack_is_unblockable and lightsaber.has_method("set_unblockable_glow"):
				lightsaber.call("set_unblockable_glow", 0.0)
		if _attack_is_unblockable:
			_set_unblockable_flag(false)
		# Arm Fallen Order Delay-Combo Heavy Cleave after Light 1 or Light 2 finishes active frames!
		if _attack_kind == "light" and (_combo_index == 1 or _combo_index == 2):
			_delay_combo_armed = true
			_delay_combo_elapsed = 0.0
			_delay_combo_glint_done = false

	if t >= combo_open and _queued_action != "":
		if _queued_action == "light" and _attack_kind == "light" and (_combo_index != 0 or (_delay_combo_armed and _delay_combo_elapsed >= DELAY_COMBO_MIN)):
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
	var elapsed_eval: float = _state_time if _attack_kind == "unblockable" else (_state_time * tempo)
	if elapsed_eval >= duration:
		_end_attack()


func _end_attack() -> void:
	if lightsaber != null:
		lightsaber.end_swing()
		if _attack_is_unblockable and lightsaber.has_method("set_unblockable_glow"):
			lightsaber.call("set_unblockable_glow", 0.0)
		if _evade_counter_timer <= 0.0 and lightsaber.has_method("set_evade_counter_boost"):
			lightsaber.call("set_evade_counter_boost", false)
	_set_unblockable_flag(false)
	_attack_is_unblockable = false
	_attack_evade_empowered = false
	set_root_motion_enabled(false)
	set_anim_speed_scale(1.0)
	_soft_lock_target = null
	_attack_window_open = false
	_set_state(JediState.LOCOMOTION)


## Soft lock-on: prioritizes R3 locked target if in range, else nearest living enemy within 3.6 m.
func _soft_lock_direction() -> Vector3:
	_soft_lock_target = null
	var locked: CharacterBase = _get_locked_target()
	if locked != null:
		var to_l: Vector3 = locked.global_position - global_position
		to_l.y = 0.0
		var ld: float = to_l.length()
		if ld > 0.01 and ld <= 22.0:
			if ld <= SOFT_LOCK_RANGE * 1.65:
				_soft_lock_target = locked
			return to_l / ld
	var pref := _flat(_move_world) if _move_world.length() > 0.2 else _get_aim_flat()
	if pref.length_squared() < 0.0001:
		pref = get_facing_direction()
	if not is_inside_tree():
		return pref
	var best: CharacterBase = null
	var best_d := SOFT_LOCK_RANGE
	for raw_n: Variant in get_tree().get_nodes_in_group("character"):
		if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
			continue
		var c := raw_n as CharacterBase
		if c == self or c.is_dead or c.team == team:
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
	var is_thrown_now: bool = lightsaber != null and lightsaber.is_thrown()
	if not is_vr and not is_thrown_now and not is_in_hitstop() and is_locally_simulated():
		trigger_hitstop(JEDI_HITSTOP_SEC)
	if state == JediState.ATTACK and _attack_kind in ["heavy", "unblockable", "delay_cleave", "riposte", "pull_slash"]:
		if camera_rig != null:
			camera_rig.add_shake(0.4)
		var bcol := lightsaber.blade_color if lightsaber != null else Color(0.32, 0.74, 1.0)
		_trigger_hud_fx_pulse(0.56, bcol, 0.28)


func _ensure_saber_ignited() -> void:
	if lightsaber != null and not lightsaber.is_ignited:
		lightsaber.ignite()


# ------------------------------------------------------------------------------
# DODGE & FALLEN ORDER PRECISION EVADE
# ------------------------------------------------------------------------------

func _start_dodge(force_roll: bool = false) -> bool:
	var airborne := not is_on_floor()
	if airborne and _air_dash_used:
		return false
	var now: float = _now()
	var is_double_tap: bool = (not airborne) and (force_roll or (now - _last_dodge_tap_time <= DOUBLE_TAP_DODGE_WINDOW and not _dodge_is_roll))
	if _dodge_cooldown > 0.0 and not is_double_tap:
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
	_delay_combo_armed = false
	_delay_combo_glint_done = false
	_set_state(JediState.DODGE)
	_dodge_dir = dir
	is_defending = false
	_precision_evade_window = PRECISION_EVADE_WINDOW
	_precision_evade_triggered_this_dodge = false
	if airborne:
		_is_air_dash = true
		_dodge_is_roll = false
		_air_dash_used = true
		_jump_boosting = false
		velocity.y = maxf(velocity.y * 0.25, 0.35)
		invulnerable_timer = maxf(invulnerable_timer, AIR_DASH_IFRAMES)
		_dodge_cooldown = AIR_DASH_TIME + 0.38
		set_root_motion_enabled(false)
		face_direction(dir, 0.0, 0.0)
		set_anim_speed_scale(1.0)
		play_first_available(PackedStringArray(["jedi_jump_air", "jedi_jump_launch", "jedi_fall"]), 0.05, true)
		VfxManager.spawn_force_ring(global_position + Vector3.UP * 1.0 - dir * 0.45, -dir, 2.2)
		_play_sfx_3d_with_fallback("force_precision_evade", "force_pull", global_position + Vector3.UP * 1.0, -5.5, 0.06, 0.86, 0.78)
		if _has_local_input() and camera_rig != null and camera_rig.has_method("add_fov_punch"):
			camera_rig.call("add_fov_punch", 3.0)
		_pulse_robe_wind(-dir * 13.5 + Vector3.UP * 3.5)
		_scan_imminent_precision_evade_threats()
		return true
	_is_air_dash = false
	_dodge_is_roll = is_double_tap
	var f := get_facing_direction()
	var r := f.cross(Vector3.UP)
	var fd := dir.dot(f)
	var rd := dir.dot(r)
	if is_double_tap:
		# Double-tap Combat Roll: full tactical distance roll.
		_last_dodge_tap_time = -10.0
		invulnerable_timer = maxf(invulnerable_timer, DODGE_IFRAMES)
		_dodge_cooldown = DODGE_TIME + DODGE_COOLDOWN
		set_root_motion_enabled(true)
		set_anim_speed_scale(1.0)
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
		_pulse_robe_wind(-dir * 9.5 + Vector3.UP * 2.2)
	else:
		# Single-tap Fallen Order Evade Slip: crisp athletic sidestep / backstep (zero tumble roll!).
		_last_dodge_tap_time = now
		invulnerable_timer = maxf(invulnerable_timer, EVADE_SLIP_IFRAMES)
		_dodge_cooldown = EVADE_SLIP_TIME + EVADE_SLIP_COOLDOWN
		set_root_motion_enabled(false)
		set_anim_speed_scale(1.18)
		var slip_anim: String = "jedi_walk_back" if (fd < -0.25 and has_anim("jedi_walk_back")) else "jedi_walk_guard"
		if absf(rd) >= absf(fd):
			slip_anim = "jedi_strafe_r" if rd > 0.0 else "jedi_strafe_l"
		play_first_available(PackedStringArray([slip_anim, "jedi_guard_idle", "jedi_idle_ready"]), 0.06, true)
		if _ik_mod != null and is_instance_valid(_ik_mod) and _ik_mod.has_method("trigger_precision_evade_slip"):
			_ik_mod.call("trigger_precision_evade_slip", 1.0 if rd >= 0.0 else -1.0, EVADE_SLIP_TIME)
		AudioManager.play_footstep("jedi", global_position, -15.0)
		_pulse_robe_wind(-dir * 10.5 + Vector3.UP * 1.8)
	_scan_imminent_precision_evade_threats()
	return true


func _end_dodge_visuals() -> void:
	_is_air_dash = false
	if visual_root != null and is_instance_valid(visual_root) and not is_force_grabbed and not is_force_held:
		visual_root.basis = Basis(Vector3.UP, PI)


func _end_air_dash_visuals() -> void:
	_end_dodge_visuals()


func _tick_dodge(_delta: float) -> void:
	if _precision_evade_window > 0.0 and not _precision_evade_triggered_this_dodge:
		_scan_imminent_precision_evade_threats()
	if _is_air_dash:
		var k_air := clampf(_state_time / AIR_DASH_TIME, 0.0, 1.0)
		var spd_air := AIR_DASH_SPEED * (1.15 - 0.65 * k_air * k_air)
		_set_horizontal(_dodge_dir * spd_air)
		if visual_root != null and is_instance_valid(visual_root):
			var lean := sin(k_air * PI) * deg_to_rad(20.0)
			# VisualRoot is rotated PI around Y so local +Z faces world -Z forward; +X pitch tilts forward!
			visual_root.basis = Basis(Vector3.UP, PI) * Basis(Vector3.RIGHT, lean)
		if _state_time >= AIR_DASH_TIME or is_on_floor():
			_end_dodge_visuals()
			set_anim_speed_scale(1.0)
			velocity.x *= 0.62
			velocity.z *= 0.62
			_set_state(JediState.LOCOMOTION)
		return
	if not _dodge_is_roll:
		# Single-tap Evade Slip: allow double-tap upgrade into Combat Roll or fast Precision Counter-Slash cancel!
		if _queued_action == "dodge" and _state_time >= 0.08 and _now() - _last_dodge_tap_time <= DOUBLE_TAP_DODGE_WINDOW:
			_queued_action = ""
			_end_dodge_visuals()
			_start_dodge(true)
			return
		if _evade_counter_timer > 0.0 and _state_time >= 0.10 and (_queued_action == "light" or _queued_action == "heavy"):
			_end_dodge_visuals()
			set_anim_speed_scale(1.0)
			_set_state(JediState.LOCOMOTION)
			_try_queued_actions()
			return
		var ks: float = clampf(_state_time / EVADE_SLIP_TIME, 0.0, 1.0)
		var spd_s: float = EVADE_SLIP_SPEED * (1.18 - 0.55 * ks * ks)
		_set_horizontal(_dodge_dir * spd_s)
		var locked: CharacterBase = _get_locked_target()
		if locked != null:
			face_direction(_flat(locked.global_position - global_position), _delta, 14.0)
		if visual_root != null and is_instance_valid(visual_root):
			var f: Vector3 = get_facing_direction()
			var r: Vector3 = f.cross(Vector3.UP)
			var side_sign: float = clampf(_dodge_dir.dot(r), -1.0, 1.0)
			var slip_roll: float = sin(ks * PI) * deg_to_rad(14.0) * side_sign
			visual_root.basis = Basis(Vector3.UP, PI) * Basis(Vector3.FORWARD, slip_roll)
		if _state_time >= EVADE_SLIP_TIME:
			_end_dodge_visuals()
			set_anim_speed_scale(1.0)
			velocity.x *= 0.42
			velocity.z *= 0.42
			_set_state(JediState.LOCOMOTION)
		return
	var k := clampf(_state_time / DODGE_TIME, 0.0, 1.0)
	var spd := DODGE_SPEED * pow(sin(k * PI), 0.75) * 1.25
	_set_horizontal(_dodge_dir * spd)
	if _state_time >= DODGE_TIME:
		set_root_motion_enabled(false)
		set_anim_speed_scale(1.0)
		velocity.x *= 0.35
		velocity.z *= 0.35
		_set_state(JediState.LOCOMOTION)


## Triggers Fallen Order Precision Evade when dodging cleanly through an imminent threat within the 0.18 s window.
func try_trigger_precision_evade(threat_pos: Vector3, threat_node: Node = null) -> bool:
	if is_dead or _precision_evade_window <= 0.0 or _precision_evade_triggered_this_dodge or _precision_evade_retrigger_cd > 0.0:
		return false
	_precision_evade_triggered_this_dodge = true
	_precision_evade_window = 0.0
	_precision_evade_retrigger_cd = PRECISION_EVADE_RETRIGGER_CD
	invulnerable_timer = maxf(invulnerable_timer, 0.16)
	# Cyan posed Force afterimage silhouette (diegetic 3D, ZERO text!)
	if VfxManager.has_method("spawn_evade_afterimage"):
		VfxManager.call("spawn_evade_afterimage", self, Color(0.28, 0.88, 1.0), 0.34)
	else:
		VfxManager.spawn_force_ring(global_position + Vector3.UP * 1.0, _dodge_dir, 1.6)
	# Refund +15 Force & +18 posture
	if force != null:
		force.restore_energy(PRECISION_EVADE_FORCE_REFUND)
	_restore_posture_safe(PRECISION_EVADE_POSTURE_REFUND)
	# Deep sub-bass Precision Evade audio (28-340 Hz, zero shrill highs!)
	_play_sfx_3d_with_fallback("force_precision_evade", "force_pull", global_position + Vector3.UP * 1.0, -1.8, 0.04, 1.0, 0.72)
	_broadcast_mp_combat_event("precision_evade", threat_node, global_position + Vector3.UP * 1.0, _dodge_dir, 1.0, {"duration": 0.34})
	# Open 0.48 s empowered Precision Counter-Slash window (1.45x dmg + cyan trail boost!)
	_evade_counter_timer = EVADE_COUNTER_WINDOW
	if lightsaber != null and lightsaber.has_method("set_evade_counter_boost"):
		lightsaber.call("set_evade_counter_boost", true)
	# Local visual & solo-desktop reflex slow-mo pulse (NEVER in MP or VR!)
	if _has_local_input():
		if camera_rig != null and camera_rig.has_method("add_fov_punch"):
			camera_rig.call("add_fov_punch", 2.6)
		_trigger_hud_fx_pulse(0.56, Color(0.24, 0.90, 1.0), 0.28)
		var allow_slowmo: bool = (GameConfig.get("precision_evade_slowmo") == true) if (GameConfig != null and "precision_evade_slowmo" in GameConfig) else true
		if allow_slowmo and not _is_multiplayer_active() and not XRManager.is_vr_active() and vr_rig == null:
			_start_evade_slowmo()
	# Slight brief punish opening if evading a close melee/unblockable attacker
	if threat_node != null and is_instance_valid(threat_node) and threat_node is CharacterBase:
		var attacker_c := threat_node as CharacterBase
		if attacker_c.team != team and attacker_c.global_position.distance_to(global_position) <= 4.0:
			_soft_lock_target = attacker_c
	var _unused_pos: Vector3 = threat_pos
	return true


func _scan_imminent_precision_evade_threats() -> void:
	if not is_inside_tree() or _precision_evade_window <= 0.0 or _precision_evade_triggered_this_dodge:
		return
	var chest: Vector3 = get_chest_position()
	var tree := get_tree()
	# 1. Incoming enemy blaster bolts within 0.22 s time-to-impact passing within 1.35 m of chest
	for raw_b: Variant in tree.get_nodes_in_group("blaster_bolts"):
		if not is_instance_valid(raw_b) or not (raw_b is Node3D):
			continue
		var bolt := raw_b as Node3D
		if str(bolt.get("team")) == team:
			continue
		var rel: Vector3 = chest - bolt.global_position
		var d: float = rel.length()
		if d > 11.5:
			continue
		var bdir_v: Variant = bolt.get("direction")
		var bdir: Vector3 = (bdir_v as Vector3).normalized() if (bdir_v is Vector3 and (bdir_v as Vector3).length_squared() > 0.0001) else Vector3.ZERO
		if bdir.length_squared() < 0.001:
			continue
		var along: float = rel.dot(bdir)
		if along < -0.4:
			continue
		var bspd: float = maxf(float(bolt.get("speed")), 20.0)
		if (along / bspd) > 0.22:
			continue
		var closest_pt: Vector3 = bolt.global_position + bdir * maxf(along, 0.0)
		if closest_pt.distance_to(chest) <= 1.35:
			if try_trigger_precision_evade(bolt.global_position, bolt):
				return
	# 2. Active close-range enemy melee or enemy Jedi attack swings within 3.2 m
	for raw_n: Variant in tree.get_nodes_in_group("character"):
		if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
			continue
		var c := raw_n as CharacterBase
		if c == self or c.is_dead or c.team == team:
			continue
		var d: float = c.global_position.distance_to(global_position)
		if d > 3.2:
			continue
		var c_melee_t: float = float(c.get("_melee_t")) if ("_melee_t" in c) else 0.0
		var c_unb: bool = bool(c.get("is_unblockable_attacking")) if ("is_unblockable_attacking" in c) else false
		var c_saber_v: Variant = c.get("lightsaber") if ("lightsaber" in c) else null
		var c_swinging: bool = (is_instance_valid(c_saber_v) and c_saber_v is Lightsaber and (c_saber_v as Lightsaber).is_swinging())
		if c_melee_t > 0.0 or c_unb or c_swinging:
			if try_trigger_precision_evade(c.get_chest_position(), c):
				return


func _start_evade_slowmo() -> void:
	_evade_slowmo_active = true
	_evade_slowmo_remaining = PRECISION_EVADE_SLOWMO_DUR
	_evade_slowmo_last_usec = Time.get_ticks_usec()
	Engine.time_scale = PRECISION_EVADE_SLOWMO_SCALE


func _tick_evade_slowmo() -> void:
	if not _evade_slowmo_active:
		return
	var cfg_slowmo: bool = (GameConfig.get("precision_evade_slowmo") == true) if (GameConfig != null and "precision_evade_slowmo" in GameConfig) else true
	if is_dead or not cfg_slowmo or _is_multiplayer_active() or XRManager.is_vr_active() or vr_rig != null:
		_restore_evade_slowmo_immediate()
		return
	var now_usec: int = Time.get_ticks_usec()
	var real_dt: float = clampf(float(now_usec - _evade_slowmo_last_usec) * 0.000001, 0.0, 0.08)
	_evade_slowmo_last_usec = now_usec
	_evade_slowmo_remaining -= real_dt
	if _evade_slowmo_remaining <= 0.0:
		_restore_evade_slowmo_immediate()
	else:
		var t_back: float = clampf(1.0 - (_evade_slowmo_remaining / PRECISION_EVADE_SLOWMO_DUR), 0.0, 1.0)
		var smooth_scale: float = PRECISION_EVADE_SLOWMO_SCALE if t_back < 0.55 else lerpf(PRECISION_EVADE_SLOWMO_SCALE, 1.0, (t_back - 0.55) / 0.45)
		Engine.time_scale = clampf(smooth_scale, PRECISION_EVADE_SLOWMO_SCALE, 1.0)


func _restore_evade_slowmo_immediate() -> void:
	if _evade_slowmo_active:
		_evade_slowmo_active = false
		_evade_slowmo_remaining = 0.0
		Engine.time_scale = 1.0


# ------------------------------------------------------------------------------
# DEFEND, POSTURE, PARRY & DEFLECT
# ------------------------------------------------------------------------------

func _on_defend_pressed() -> void:
	if _is_guard_broken_now() or (lightsaber != null and lightsaber.is_thrown()):
		return
	_ensure_saber_ignited()
	if _defend_whiff_lockout <= 0.0:
		_defend_press_time = _now()
		_defend_whiff_lockout = DEFEND_WHIFF_LOCKOUT
		if _net_online() and not multiplayer.is_server() and _has_local_input() and is_inside_tree():
			rpc_id(1, "_rpc_remote_defend_tap")
	if state == JediState.ATTACK and not _attack_window_open:
		_end_attack()
	elif state == JediState.FORCE_HOLD and force != null:
		force.release_hold(Vector3.ZERO)
		_pull_queued_followup = ""
		_set_state(JediState.LOCOMOTION)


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


## Consumes posture via CharacterBase.apply_posture_damage (decoupled from offensive Force energy!).
## Falls back cleanly to ForceSystem.consume_block_energy when posture is absent.
## Returns true if guard BROKE, false if guard HELD.
func _consume_block_posture(posture_cost: float, attacker: Node = null, hit_pos: Vector3 = Vector3.ZERO, legacy_force_cost: float = -1.0) -> bool:
	if has_method("apply_posture_damage"):
		var broke: bool = bool(call("apply_posture_damage", posture_cost, attacker, hit_pos))
		if not broke and "is_guard_broken" in self:
			broke = bool(get("is_guard_broken"))
		if broke and force != null:
			force.guard_broken.emit()
		return broke
	if force != null:
		var fcost: float = legacy_force_cost if legacy_force_cost >= 0.0 else posture_cost
		return not force.consume_block_energy(fcost, attacker, hit_pos)
	return false


func _on_guard_broken_changed(broken: bool) -> void:
	if broken:
		if not is_dead and state != JediState.GUARD_BROKEN:
			_enter_guard_broken(GUARD_BROKEN_DURATION, null, Vector3.ZERO, true)
	elif state == JediState.GUARD_BROKEN:
		set_anim_speed_scale(1.0)
		_set_state(JediState.LOCOMOTION)


func _enter_guard_broken(duration: float = GUARD_BROKEN_DURATION, attacker: Node = null, hit_pos: Vector3 = Vector3.ZERO, fx_already_played: bool = false) -> void:
	var dur: float = maxf(duration, 0.35)
	if state == JediState.GUARD_BROKEN and fx_already_played:
		_guard_broken_duration = maxf(_guard_broken_duration, dur)
		stun_timer = maxf(stun_timer, dur)
		if "guard_broken_timer" in self:
			set("guard_broken_timer", maxf(float(get("guard_broken_timer")), dur))
		return
	_interrupt_actions()
	_guard_broken_duration = dur
	_guard_break_flash_timer = 0.55
	stun_timer = maxf(stun_timer, dur)
	if "is_guard_broken" in self:
		set("is_guard_broken", true)
	if "guard_broken_timer" in self:
		set("guard_broken_timer", maxf(float(get("guard_broken_timer")), dur))
	var burst_pos: Vector3 = hit_pos if hit_pos.length_squared() > 0.0001 else (global_position + Vector3.UP * 1.25 + get_facing_direction() * 0.45)
	var away_dir: Vector3 = -get_facing_direction()
	if attacker != null and is_instance_valid(attacker) and attacker is Node3D:
		var a_off: Vector3 = _flat(global_position - (attacker as Node3D).global_position)
		if a_off.length_squared() > 0.0001:
			away_dir = a_off
	_set_state(JediState.GUARD_BROKEN)
	play_first_available(PackedStringArray(["jedi_guard_break", "jedi_stagger_heavy", "jedi_hit_react", "jedi_guard_idle"]), 0.06, true)
	if not fx_already_played:
		if has_method("apply_stagger"):
			call("apply_stagger", 3, dur, away_dir)
		if _hit_react_mod != null and is_instance_valid(_hit_react_mod):
			_hit_react_mod.apply_hit_impulse(self, burst_pos, away_dir * 5.2, Vector3.ZERO, "heavy", 65.0)
		_play_sfx_3d_with_fallback("saber_guard_break", "force_slam_boom", burst_pos, -0.8, 0.04, 1.0, 0.78)
		if VfxManager.has_method("spawn_guard_break_burst"):
			VfxManager.call("spawn_guard_break_burst", burst_pos)
		else:
			VfxManager.spawn_spark_burst(burst_pos, Color(1.0, 0.52, 0.18), 18, -away_dir, 60.0)
			VfxManager.spawn_impact_flash(burst_pos, Color(1.0, 0.36, 0.12), 7.2, 6.8, 0.22)
		_trigger_hud_guard_break_flash()
	if _has_local_input() and camera_rig != null:
		camera_rig.add_shake(0.36)
		if camera_rig.has_method("add_fov_punch"):
			camera_rig.call("add_fov_punch", -2.4)
	bolt_deflected.emit("guard_break")


## Unified Fallen Order Melee & Enemy-Saber Parry / Block / Guard-Break resolver.
## Returns "parry", "block", "guard_break", or "none".
func try_parry_or_block_melee(attacker: Node, damage: float, knockback: Vector3 = Vector3.ZERO, is_saber: bool = false, is_unblockable: bool = false) -> String:
	if is_dead or stun_timer > 0.0 or _is_guard_broken_now() or is_force_grabbed or is_force_held or _thrown_timer > 0.0:
		return "none"
	if lightsaber == null or lightsaber.is_thrown():
		return "none"
	var impact_pos: Vector3 = global_position + Vector3.UP * 1.22 + get_facing_direction() * 0.48
	var incoming_3d: Vector3 = get_facing_direction()
	if attacker != null and is_instance_valid(attacker) and attacker is Node3D:
		var attacker_pos: Vector3 = (attacker as Node3D).global_position
		var incoming_flat: Vector3 = _flat(attacker_pos - global_position)
		if incoming_flat.length_squared() > 0.0001 and incoming_flat.dot(get_facing_direction()) < cos(deg_to_rad(_get_effective_deflect_cone_deg() * 0.5)):
			return "none"
		incoming_3d = ((attacker_pos + Vector3.UP * 1.2) - get_chest_position()).normalized()
		if incoming_3d.length_squared() < 0.0001:
			incoming_3d = get_facing_direction()
		impact_pos = (get_chest_position() + (attacker_pos + Vector3.UP * 1.2)) * 0.5
	if vr_rig != null and is_instance_valid(vr_rig):
		if is_unblockable:
			if is_defending:
				_consume_block_posture(999.0, attacker, impact_pos, 999.0)
				_enter_guard_broken(GUARD_BROKEN_DURATION, attacker, impact_pos, has_method("apply_posture_damage"))
				return "guard_break"
			return "none"
		var sh: Variant = vr_rig.get("saber_handler")
		if sh != null and is_instance_valid(sh):
			if sh.has_method("try_parry_or_block_melee"):
				return str(sh.call("try_parry_or_block_melee", attacker, damage, knockback, is_saber, is_unblockable))
			if sh.has_method("try_block_melee"):
				var safe_att: Node3D = (attacker as Node3D) if (is_instance_valid(attacker) and attacker is Node3D) else null
				var vr_res: String = str(sh.call("try_block_melee", safe_att, damage, knockback))
				return "parry" if vr_res == "perfect" else vr_res
		return "none"
	var in_parry_window: bool = (_now() - _defend_press_time <= _get_effective_perfect_deflect_window())
	# Unblockable Crimson-Glint attacks CANNOT be blocked or parried — break guard to enforce Precision Evade!
	if is_unblockable:
		if is_defending or in_parry_window:
			_consume_block_posture(999.0, attacker, impact_pos, 999.0)
			_enter_guard_broken(GUARD_BROKEN_DURATION, attacker, impact_pos, has_method("apply_posture_damage"))
			return "guard_break"
		return "none"
	# Timed Parry: 55 ms hitstop on both, +22 posture, +12 Force, golden burst, heavy attacker stagger & 1.15 s Riposte window!
	if in_parry_window:
		_defend_whiff_lockout = 0.0
		_ensure_saber_ignited()
		if is_locally_simulated():
			trigger_hitstop(PARRY_HITSTOP_SEC)
		_restore_posture_safe(PARRY_POSTURE_RESTORE)
		if force != null:
			force.restore_energy(PARRY_FORCE_RESTORE)
		if lightsaber.has_method("_trigger_emissive_boost"):
			lightsaber.call("_trigger_emissive_boost", 1.88, 0.14)
		_play_sfx_3d_with_fallback("saber_parry_golden", AudioManager.pick_saber_clash_sfx(), impact_pos, -0.8, 0.04)
		if VfxManager.has_method("spawn_parry_golden_burst"):
			VfxManager.call("spawn_parry_golden_burst", impact_pos, incoming_3d)
		else:
			VfxManager.spawn_impact_flash(impact_pos, Color(1.0, 0.84, 0.24), 8.6, 8.2, 0.20)
			VfxManager.spawn_spark_burst(impact_pos, Color(1.0, 0.88, 0.34), 22, incoming_3d, 58.0)
		play_upper_oneshot(_pick_first_existing_clip(["jedi_deflect_mid", "jedi_deflect_high_r"]), 0.04, 0.12, 1.0)
		if _ik_mod != null and is_instance_valid(_ik_mod):
			if _ik_mod.has_method("trigger_parry_clash"):
				_ik_mod.trigger_parry_clash(incoming_3d, true)
			else:
				_ik_mod.trigger_directional_deflect(incoming_3d, true)
		if _has_local_input() and camera_rig != null:
			camera_rig.add_shake(0.30)
			if camera_rig.has_method("add_fov_punch"):
				camera_rig.call("add_fov_punch", -2.2)
		_trigger_hud_fx_pulse(0.64, Color(1.0, 0.84, 0.24), 0.30)
		_broadcast_mp_combat_event("parry_golden", attacker, impact_pos, incoming_3d, 1.0)
		var attacker_saber_thrown: bool = attacker != null and is_instance_valid(attacker) and attacker.has_method("is_saber_thrown") and attacker.call("is_saber_thrown") == true
		if attacker != null and is_instance_valid(attacker) and not attacker_saber_thrown:
			var push_dir: Vector3 = _flat((attacker as Node3D).global_position - global_position) if attacker is Node3D else get_facing_direction()
			if push_dir.length_squared() < 0.0001:
				push_dir = get_facing_direction()
			if attacker.has_method("trigger_hitstop"):
				attacker.call("trigger_hitstop", PARRY_HITSTOP_SEC, push_dir)
			if attacker.has_method("apply_stagger"):
				attacker.call("apply_stagger", 3, 1.25, push_dir)
			if "stun_timer" in attacker:
				attacker.set("stun_timer", maxf(float(attacker.get("stun_timer")), 1.25))
			if attacker.has_method("apply_posture_damage"):
				attacker.call("apply_posture_damage", 65.0, self, impact_pos)
			if is_instance_valid(attacker) and attacker is CharacterBody3D:
				(attacker as CharacterBody3D).velocity += push_dir * 4.2
			if is_instance_valid(attacker) and attacker.has_method("get_hit_reaction_modifier"):
				var att_hrm: Variant = attacker.call("get_hit_reaction_modifier")
				if att_hrm != null and is_instance_valid(att_hrm) and att_hrm.has_method("apply_hit_impulse"):
					att_hrm.call("apply_hit_impulse", attacker, impact_pos, push_dir * 5.0, push_dir, "parry_recoil", 60.0)
			if is_instance_valid(attacker) and attacker.has_method("_interrupt_actions"):
				attacker.call("_interrupt_actions")
			if is_instance_valid(attacker) and attacker.has_method("on_melee_parried"):
				attacker.call("on_melee_parried", self, impact_pos, true)
		_riposte_window_timer = RIPOSTE_WINDOW_TIME
		_riposte_target = (attacker as CharacterBase) if (not attacker_saber_thrown and is_instance_valid(attacker) and attacker is CharacterBase) else null
		bolt_deflected.emit("perfect")
		return "parry"
	# Held Block: drain posture (24 light / 38 heavy melee); break guard cleanly at 0 posture!
	if is_defending:
		var is_heavy_hit: bool = damage >= 50.0 or knockback.length() >= 6.0
		var posture_cost: float = HEAVY_MELEE_BLOCK_POSTURE_COST if is_heavy_hit else LIGHT_MELEE_BLOCK_POSTURE_COST
		var broke: bool = _consume_block_posture(posture_cost, attacker, impact_pos, ForceSystem.BLOCK_BOLT_COST)
		if broke:
			_enter_guard_broken(GUARD_BROKEN_DURATION, attacker, impact_pos, has_method("apply_posture_damage"))
			return "guard_break"
		_ensure_saber_ignited()
		AudioManager.play_3d(AudioManager.pick_saber_clash_sfx(), impact_pos, -2.5)
		VfxManager.spawn_spark_burst(impact_pos, Color(1.0, 0.85, 0.55), 12, incoming_3d, 48.0)
		VfxManager.spawn_impact_flash(impact_pos, Color(0.65, 0.90, 1.0), 4.6, 4.8, 0.14)
		play_upper_oneshot(_pick_first_existing_clip(["jedi_deflect_mid", "jedi_deflect_high_l"]), 0.04, 0.12, 1.0)
		if _ik_mod != null and is_instance_valid(_ik_mod):
			if is_saber and _ik_mod.has_method("trigger_parry_clash"):
				_ik_mod.trigger_parry_clash(incoming_3d, false)
			else:
				_ik_mod.trigger_directional_deflect(incoming_3d, false)
		if _hit_react_mod != null and is_instance_valid(_hit_react_mod):
			_hit_react_mod.apply_hit_impulse(self, impact_pos, -incoming_3d * 2.4, Vector3.ZERO, "deflect", 26.0)
		if _has_local_input() and camera_rig != null:
			camera_rig.add_shake(0.24 if is_heavy_hit else 0.16)
		bolt_deflected.emit("block")
		return "block"
	return "none"


## Backward-compatible wrapper forwarding to try_parry_or_block_melee().
func try_block_melee(attacker: Node3D, damage: float, knockback: Vector3) -> String:
	var res: String = try_parry_or_block_melee(attacker, damage, knockback, false, false)
	if res == "parry":
		return "perfect"
	if res == "guard_break":
		return "none"
	return res


func _clear_defend_state() -> void:
	is_defending = false
	_defend_input = false
	_ai_defend_hold = false
	_ai_defend_timer = 0.0


## Called by BlasterBolt before it damages this Jedi.
## "perfect" = L2 pressed within 0.22 s before impact (bolt returns to the shooter, 0 posture cost +20 restore),
## "block" = L2 held (posture-based off-angle deflection), "none" = take the hit (or guard broken).
func try_deflect_bolt(bolt: Node3D) -> String:
	if is_dead or bolt == null:
		return "none"
	if stun_timer > 0.0 or _is_guard_broken_now() or is_force_grabbed or is_force_held or _thrown_timer > 0.0:
		return "none"
	# NEVER allow unarmed deflection while Saber Throw is mid-air!
	if lightsaber == null or lightsaber.is_thrown():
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
	var impact_pt: Vector3 = bolt.global_position
	var bolt_shooter_v: Variant = bolt.get("shooter")
	var bolt_shooter: Node = bolt_shooter_v as Node if (is_instance_valid(bolt_shooter_v) and bolt_shooter_v is Node) else null
	if now - _defend_press_time <= _get_effective_perfect_deflect_window():
		_defend_whiff_lockout = 0.0
		_ensure_saber_ignited()
		_restore_posture_safe(PERFECT_DEFLECT_POSTURE_RESTORE)
		trigger_hitstop(PERFECT_DEFLECT_HITSTOP)
		_deflect_hitstop_cd = BLOCK_DEFLECT_HITSTOP_COOLDOWN
		_play_deflect_anim(bolt)
		if lightsaber != null and is_instance_valid(lightsaber) and lightsaber.has_method("trigger_deflect_flare"):
			lightsaber.call("trigger_deflect_flare", impact_pt, true)
		if _ik_mod != null and is_instance_valid(_ik_mod):
			_ik_mod.trigger_directional_deflect(incoming_3d, true)
		if _hit_react_mod != null and is_instance_valid(_hit_react_mod):
			_hit_react_mod.apply_hit_impulse(self, impact_pt, -incoming_3d * 2.2, Vector3.ZERO, "deflect", 22.0)
		_pulse_robe_wind(-incoming_3d * 7.5 + Vector3.UP * 2.0)
		if _has_local_input():
			if camera_rig != null and is_instance_valid(camera_rig):
				camera_rig.add_shake(0.24)
				if camera_rig.has_method("add_fov_punch"):
					camera_rig.call("add_fov_punch", 2.4)
			if AudioManager.has_method("trigger_combat_focus_duck"):
				AudioManager.call("trigger_combat_focus_duck", 0.15, -3.5, 2200.0)
			if is_inside_tree():
				var lvl_df := get_tree().get_first_node_in_group("temple_level")
				if lvl_df != null and is_instance_valid(lvl_df):
					var hud_df := lvl_df.get_node_or_null("HUD")
					if hud_df != null and hud_df.has_method("trigger_combat_fx_pulse"):
						hud_df.call("trigger_combat_fx_pulse", 0.34, Color(1.0, 0.86, 0.36, 1.0), 0.22)
		_broadcast_mp_combat_event("parry_golden", bolt_shooter, impact_pt, incoming_3d, 0.85)
		bolt_deflected.emit("perfect")
		return "perfect"
	if is_defending:
		var broke: bool = _consume_block_posture(BOLT_BLOCK_POSTURE_COST, bolt_shooter, impact_pt, ForceSystem.BLOCK_BOLT_COST)
		if broke:
			_enter_guard_broken(GUARD_BROKEN_DURATION, bolt_shooter, impact_pt, has_method("apply_posture_damage"))
			return "none"
		_ensure_saber_ignited()
		if _deflect_hitstop_cd <= 0.0:
			trigger_hitstop(BLOCK_DEFLECT_HITSTOP)
			_deflect_hitstop_cd = BLOCK_DEFLECT_HITSTOP_COOLDOWN
		_play_deflect_anim(bolt)
		if lightsaber != null and is_instance_valid(lightsaber) and lightsaber.has_method("trigger_deflect_flare"):
			lightsaber.call("trigger_deflect_flare", impact_pt, false)
		if _ik_mod != null and is_instance_valid(_ik_mod):
			_ik_mod.trigger_directional_deflect(incoming_3d, false)
		if _hit_react_mod != null and is_instance_valid(_hit_react_mod):
			_hit_react_mod.apply_hit_impulse(self, impact_pt, -incoming_3d * 1.5, Vector3.ZERO, "deflect", 16.0)
		_pulse_robe_wind(-incoming_3d * 4.5 + Vector3.UP * 1.2)
		if _has_local_input() and camera_rig != null and is_instance_valid(camera_rig):
			camera_rig.add_shake(0.11)
			if camera_rig.has_method("add_fov_punch"):
				camera_rig.call("add_fov_punch", 1.1)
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
		if is_instance_valid(res) and res is Node3D:
			return res as Node3D
	return null


@rpc("any_peer", "call_remote", "reliable")
func _rpc_notify_enemy_killed(kill_kind: String) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	notify_enemy_killed(kill_kind)


var _deflect_anim_counter: int = 0


## v2.2.0 A3: Selects across all 6 Jedi deflect zones using impact height relative to chest:
##   >= +0.42 m -> overhead, +0.10..+0.42 m -> high L/R, -0.18..+0.10 m -> mid, < -0.18 m -> low L/R.
func select_deflect_anim(impact_world_pos: Vector3) -> String:
	var rel := impact_world_pos - get_chest_position()
	var right := get_facing_direction().cross(Vector3.UP).normalized()
	var side_dot := rel.dot(right)
	var anim := "jedi_deflect_mid"
	if rel.y >= 0.42:
		anim = "jedi_deflect_overhead"
	elif rel.y >= 0.10:
		anim = "jedi_deflect_high_r" if side_dot >= 0.0 else "jedi_deflect_high_l"
	elif rel.y < -0.18:
		anim = "jedi_deflect_low_r" if side_dot >= 0.0 else "jedi_deflect_low_l"
	else:
		anim = "jedi_deflect_mid"
	if not has_anim(anim):
		anim = "jedi_deflect_mid"
	return anim


func _play_deflect_anim(bolt: Node3D) -> void:
	if state != JediState.LOCOMOTION or bolt == null:
		return
	_deflect_anim_counter += 1
	var anim := select_deflect_anim(bolt.global_position)
	_last_deflect_anim = anim
	if has_animation_tree():
		play_upper_oneshot(anim, 0.04, 0.12, 1.0)
	else:
		play_first_available(PackedStringArray([anim, "jedi_deflect_mid"]), 0.04, true)


## v2.2.0 A3: Clash-lockup lifecycle hooks (0.10x contact-frame TimeScale hold + win/lose break clips).
func on_clash_lockup_started(_contact_pos: Vector3, _other_saber: Lightsaber = null) -> void:
	_clash_lockup_holding = true
	set_anim_speed_scale(CLASH_LOCKUP_ANIM_SCALE)


func on_clash_lockup_ended(won_clash: bool, _break_away: Vector3 = Vector3.ZERO) -> void:
	_clash_lockup_holding = false
	set_anim_speed_scale(1.0)
	var break_clip := "jedi_clash_break_win" if won_clash else "jedi_clash_break_lose"
	_last_clash_break_anim = break_clip
	if has_anim(break_clip):
		play_anim(break_clip, 0.06, true)
		_anim_lock_timer = maxf(_anim_lock_timer, 0.42)


## v2.2.0 A3: Plays directional parry recoil (`jedi_parry_recoil_l/r`) or non-freezing heavy stagger (`jedi_stagger_heavy`, 1.15 s).
func on_melee_parried(_defender: Node, impact_pos: Vector3, is_heavy_stagger: bool = true) -> void:
	if is_dead or state == JediState.GUARD_BROKEN:
		return
	if is_heavy_stagger and has_anim("jedi_stagger_heavy"):
		set_anim_speed_scale(1.0)
		play_anim("jedi_stagger_heavy", 0.06, true)
		_anim_lock_timer = maxf(_anim_lock_timer, 0.95)
		return
	var right := get_facing_direction().cross(Vector3.UP).normalized()
	var side_dot := (impact_pos - get_chest_position()).dot(right)
	var recoil_clip := "jedi_parry_recoil_r" if side_dot >= 0.0 else "jedi_parry_recoil_l"
	if has_anim(recoil_clip):
		set_anim_speed_scale(1.0)
		play_anim(recoil_clip, 0.06, true)
		_anim_lock_timer = maxf(_anim_lock_timer, 0.45)


func get_jedi_v220_anim_telemetry() -> Dictionary:
	return {
		"active_loco_clip": _active_loco_clip,
		"last_deflect_anim": _last_deflect_anim,
		"last_clash_break_anim": _last_clash_break_anim,
		"clash_lockup_holding": _clash_lockup_holding,
	}


# ------------------------------------------------------------------------------
# FORCE POWERS
# ------------------------------------------------------------------------------

func _tick_local_tk_hover(delta: float) -> void:
	if force == null or is_dead or not _has_local_input() or XRManager.is_vr_active() or vr_rig != null:
		return
	if state != JediState.LOCOMOTION or force.is_grabbing() or force.is_holding() or force.is_push_charging:
		_hover_poll_accum = 0.0
		if state != JediState.LOCOMOTION and not force.is_grabbing() and not force.is_holding() and force.hover_target != null:
			force.call("_clear_hover_target")
		return
	_hover_poll_accum += delta
	if _hover_poll_accum < 0.033:
		return
	var step_dt: float = _hover_poll_accum
	_hover_poll_accum = 0.0
	var cam_dir: Vector3 = get_aim_direction()
	var cam_origin: Vector3 = Vector3.INF
	if camera_rig != null and is_instance_valid(camera_rig):
		if camera_rig.has_method("get_aim_ray_direction"):
			cam_dir = camera_rig.call("get_aim_ray_direction") as Vector3
		if camera_rig.has_method("get_camera_position"):
			var cpos: Vector3 = camera_rig.call("get_camera_position") as Vector3
			var proj: float = maxf(0.0, (get_chest_position() - cpos).dot(cam_dir))
			cam_origin = cpos + cam_dir * proj
	if force.has_method("update_hover_target"):
		force.call("update_hover_target", cam_dir, cam_origin, step_dt)


func _start_force_grab() -> Node3D:
	if force == null:
		return null
	var aim_dir: Vector3 = get_aim_direction()
	if _has_local_input() and not XRManager.is_vr_active() and camera_rig != null and is_instance_valid(camera_rig) and camera_rig.has_method("get_aim_ray_direction"):
		aim_dir = camera_rig.call("get_aim_ray_direction") as Vector3
	var t: Node3D = null
	if _ai_grab_target != null and is_instance_valid(_ai_grab_target):
		t = force.grab_begin_target(_ai_grab_target, aim_dir)
		_ai_grab_target = null
	# 100% WYSIWYG: always lift the exact object currently outlined by Force Grip hover!
	if t == null and _has_local_input() and force.hover_target != null and is_instance_valid(force.hover_target):
		t = force.grab_begin_target(force.hover_target, aim_dir)
	if t == null:
		t = force.grab_begin(aim_dir)
	if t == null:
		return null
	_grab_sticky_catch = false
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
	if not is_instance_valid(grabbed):
		_end_force_grab()
		return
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
		# Transition seamlessly from sticky mid-air catch to hold-to-grip once L1/F is pressed.
		if _grab_sticky_catch and _grab_input:
			_grab_sticky_catch = false
		var ctrl_basis := _get_control_basis()
		force.grab_update(_move_input, _look_input, ctrl_basis, delta)
		# Synapse Kinetic Crush: holding Attack while in Force Grab squeezes Troopers & primes/airbursts explosive barrels!
		if force.has_method("grab_crush_update"):
			var crush_prog: float = float(force.call("grab_crush_update", _crush_input_held, delta))
			if _crush_input_held:
				if _queued_action == "light" or _queued_action == "heavy":
					_queued_action = ""
				if camera_rig != null and crush_prog > 0.05:
					camera_rig.add_shake(0.14 * crush_prog * delta)
		if not force.is_grabbing():
			_end_force_grab()
			return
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
	if _grab_sticky_catch and not ai_driven:
		# Sticky catch (e.g. mid-air caught ThermalDetonator): stay cleanly in FORCE_GRAB until thrown, dropped, or dodged!
		if _queued_action == "dodge":
			_queued_action = ""
			force.grab_release(Vector3.ZERO, false)
			_end_force_grab()
			_start_dodge()
			return
		if _queued_action == "pull":
			_queued_action = ""
			force.grab_release(Vector3.ZERO, false)
			_end_force_grab()
			return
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
	_grab_sticky_catch = false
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
	# v2.2.0 A1: Keep legs walking naturally under upper-body Force Push charge when moving!
	if has_animation_tree() and is_on_floor():
		var f := get_facing_direction()
		var r := f.cross(Vector3.UP).normalized()
		var hv := Vector3(velocity.x, 0.0, velocity.z)
		var lvel := Vector2(hv.dot(r), hv.dot(f))
		if lvel.length() > 0.25:
			update_locomotion_blend_space(lvel, compute_locomotion_time_scale(lvel), "jedi_force_push_charge", "jedi_force_push_charge", 1.0)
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
	_tick_evade_slowmo()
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
		_pull_queued_followup = ""
		_set_state(JediState.FORCE_HOLD)
		play_first_available(PackedStringArray(["jedi_force_pull", "jedi_force_grab_hold"]), 0.08, true)
	elif force.is_grabbing():
		# P0 FIX: Mid-air ThermalDetonator / prop caught into Telekinetic Grip enters FORCE_GRAB cleanly (no soft-lock!).
		var caught: Node3D = force.grabbed_target
		_grab_sticky_catch = true
		_ai_grab_floor_y = caught.global_position.y if (caught != null and is_instance_valid(caught)) else global_position.y
		_grab_fling_dir = Vector3.ZERO
		_grab_fling_timer = 0.0
		_grab_fling_mag = 0.0
		_set_state(JediState.FORCE_GRAB)
		is_defending = false
		play_first_available(PackedStringArray(["jedi_force_grab_hold", "jedi_force_grab"]), 0.08, true)
		if _has_local_input() and camera_rig != null:
			camera_rig.set_force_grab_framing(true, caught)
			camera_rig.stick_look_enabled = false
	else:
		_start_force_cast("jedi_force_pull")
	_pulse_robe_wind(-get_aim_direction() * 9.5 + Vector3.UP * 2.2)
	return t


func _pulse_robe_wind(impulse_world: Vector3) -> void:
	if appearance != null and appearance.robe_cloth != null and is_instance_valid(appearance.robe_cloth):
		appearance.robe_cloth.apply_wind_impulse(impulse_world)


func _tick_force_hold(delta: float) -> void:
	var mag: float = clampf(_move_world.length(), 0.0, 1.0)
	var step_vel: Vector3 = _flat(_move_world) * (1.6 * mag) if mag > 0.12 else Vector3.ZERO
	_accelerate_horizontal(step_vel, delta)
	if force == null or not force.is_holding():
		_pull_queued_followup = ""
		_set_state(JediState.LOCOMOTION)
		return
	var held := force.get_held_trooper()
	if not is_instance_valid(held):
		_pull_queued_followup = ""
		_set_state(JediState.LOCOMOTION)
		return
	face_direction(held.global_position - global_position, delta, 10.0)
	if _state_time > 0.35:
		play_first_available(PackedStringArray(["jedi_force_grab_hold", "jedi_guard_idle", "jedi_idle_ready"]), 0.2)
	# Preserve buffered Pull-Slash / Pull-Stab / Unblockable intent across the ENTIRE is_hold_pulling reel-in!
	match _queued_action:
		"light":
			_queued_action = ""
			_pull_queued_followup = "slash"
		"heavy", "stab":
			_queued_action = ""
			_pull_queued_followup = "stab"
		"unblockable":
			_queued_action = ""
			_pull_queued_followup = "unblockable"
		"push":
			_queued_action = ""
			_pull_queued_followup = ""
			var hold_dir := get_aim_direction()
			if _has_local_input():
				var stick_hold := _compute_grab_fling_dir(_get_control_basis())
				if stick_hold.length_squared() > 0.001:
					hold_dir = stick_hold
			force.hold_throw(hold_dir)
			_start_force_cast("jedi_force_push_release")
			if camera_rig != null:
				camera_rig.add_shake(0.35)
			return
		"dodge":
			_queued_action = ""
			_pull_queued_followup = ""
			force.release_hold(Vector3.ZERO)
			_set_state(JediState.LOCOMOTION)
			_start_dodge()
			return
		"pull", "grab":
			_queued_action = ""
	if _pull_queued_followup != "" and force.can_stab():
		var followup: String = _pull_queued_followup
		_pull_queued_followup = ""
		if followup == "slash":
			_start_pull_slash()
		elif followup == "unblockable":
			if force.is_holding():
				force.release_hold(Vector3.ZERO)
			if held != null and is_instance_valid(held) and not held.is_dead:
				_soft_lock_target = held
			_start_unblockable_attack()
		else:
			_start_force_stab()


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
	if has_animation_tree() and Vector2(velocity.x, velocity.z).length() > 0.45 and has_anim(anim):
		play_upper_oneshot(anim, 0.05, 0.14, 1.0)
	else:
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


func _on_damaged(amount: float, attacker: Node, hit_pos: Vector3, knockback: Vector3) -> void:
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
	if _hit_react_mod != null and is_instance_valid(_hit_react_mod):
		var hit_ctx: String = _last_hit_ctx_kind if not _last_hit_ctx_kind.is_empty() else ("heavy" if knockback.length() >= SMALL_KNOCKBACK_RESIST else "blaster")
		_hit_react_mod.apply_hit_impulse(self, hit_pos, knockback, _last_hit_slash_dir, hit_ctx, amount)
	if knockback.length() >= SMALL_KNOCKBACK_RESIST or stun_timer > 0.0 or _thrown_timer > 0.0:
		if state != JediState.GUARD_BROKEN:
			_interrupt_actions()
			if (stagger_tier >= StaggerTier.HEAVY or knockback.length() >= 5.5) and has_anim("jedi_stagger_heavy"):
				play_anim("jedi_stagger_heavy", 0.06, true)
			else:
				play_anim("jedi_hit_react", 0.06, true)
	if _has_local_input() and camera_rig != null:
		camera_rig.add_shake(0.22)


func _on_force_state_changed() -> void:
	if is_force_grabbed or is_force_held:
		_interrupt_actions()
	super._on_force_state_changed()


func _on_death(killer: Node) -> void:
	_restore_evade_slowmo_immediate()
	_stop_slam_dive_audio()
	_clear_wall_run_roll()
	if camera_rig != null and camera_rig.has_method("clear_target_lock"):
		camera_rig.call("clear_target_lock")
	_interrupt_actions()
	if lightsaber != null:
		lightsaber.cancel_throw_immediate()
		lightsaber.retract()
	super._on_death(killer)


func _interrupt_actions() -> void:
	_stop_slam_dive_audio()
	_clear_wall_run_roll()
	_set_cloth_wall_plane(false, Vector3.ZERO, Vector3.UP)
	_end_dodge_visuals()
	if climb_vault != null and climb_vault.is_active():
		climb_vault.cancel(self)
	if lightsaber != null:
		lightsaber.end_swing()
		if lightsaber.has_method("set_unblockable_glow"):
			lightsaber.call("set_unblockable_glow", 0.0)
		if _evade_counter_timer <= 0.0 and lightsaber.has_method("set_evade_counter_boost"):
			lightsaber.call("set_evade_counter_boost", false)
	_set_unblockable_flag(false)
	_attack_is_unblockable = false
	_attack_evade_empowered = false
	if force != null:
		force.cancel_all()
	if camera_rig != null:
		camera_rig.set_force_grab_framing(false)
		camera_rig.stick_look_enabled = true
	set_root_motion_enabled(false)
	set_anim_speed_scale(1.0)
	_clear_defend_state()
	_queued_action = ""
	_pull_queued_followup = ""
	_grab_sticky_catch = false
	_delay_combo_armed = false
	_delay_combo_glint_done = false
	_jump_boosting = false
	_attack_window_open = false
	_soft_lock_target = null
	_stab_target = null
	_finisher_target = null
	_slam_target = null
	_dash_strike_target = null
	_dash_strike_has_explicit_pos = false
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
	s["guard_broken"] = _is_guard_broken_now()
	s["guard_break_flash"] = clampf(_guard_break_flash_timer / 0.55, 0.0, 1.0)
	s["riposte_ready"] = _riposte_window_timer > 0.0
	s["evade_counter_ready"] = _evade_counter_timer > 0.0
	s["wall_running"] = state == JediState.WALL_RUN
	s["unblockable_attacking"] = _is_unblockable_active()
	s["posture_ratio"] = _get_posture_ratio_safe()
	return s


# ==============================================================================
# CROSS-SYSTEM SAFE HELPERS (v2.0.0)
# ==============================================================================

func _get_locked_target() -> CharacterBase:
	if camera_rig == null or not is_instance_valid(camera_rig):
		return null
	var lt_v: Variant = null
	if "lock_target" in camera_rig:
		lt_v = camera_rig.get("lock_target")
	elif "locked_target" in camera_rig:
		lt_v = camera_rig.get("locked_target")
	if is_instance_valid(lt_v) and lt_v is CharacterBase:
		var c := lt_v as CharacterBase
		if not c.is_dead and c.team != team:
			return c
	return null


func _get_posture_ratio_safe() -> float:
	if has_method("get_posture_ratio"):
		return clampf(float(call("get_posture_ratio")), 0.0, 1.0)
	if "posture" in self and "max_posture" in self:
		var mp: float = float(get("max_posture"))
		if mp > 0.001:
			return clampf(float(get("posture")) / mp, 0.0, 1.0)
	if force != null:
		return force.get_posture_ratio()
	return 1.0


func _restore_posture_safe(amount: float) -> void:
	if amount <= 0.0:
		return
	if has_method("restore_posture"):
		call("restore_posture", amount)


func _is_guard_broken_now() -> bool:
	if state == JediState.GUARD_BROKEN:
		return true
	if "is_guard_broken" in self and bool(get("is_guard_broken")):
		return true
	return false


func _is_unblockable_active() -> bool:
	if _local_unblockable_attacking:
		return true
	if "is_unblockable_attacking" in self and bool(get("is_unblockable_attacking")):
		return true
	return false


func _set_unblockable_flag(active: bool) -> void:
	_local_unblockable_attacking = active
	if "is_unblockable_attacking" in self:
		set("is_unblockable_attacking", active)


func _is_multiplayer_active() -> bool:
	if NetworkManager != null and NetworkManager.has_method("is_multiplayer"):
		if NetworkManager.call("is_multiplayer") == true:
			return true
	return _net_online()


func _broadcast_mp_combat_event(event_kind: String, target: Variant = null, origin: Vector3 = Vector3.ZERO, direction: Vector3 = Vector3.ZERO, intensity: float = 1.0, extra: Dictionary = {}) -> void:
	if not _is_multiplayer_active():
		return
	if not is_locally_simulated() and not NetworkManager.is_authority():
		return
	if NetworkManager != null and NetworkManager.has_method("broadcast_combat_event"):
		var safe_target: Node = (target as Node) if (is_instance_valid(target) and target is Node) else null
		NetworkManager.call("broadcast_combat_event", event_kind, self, safe_target, origin, direction, intensity, extra)


func _play_sfx_3d_with_fallback(primary: String, fallback: String, world_pos: Vector3, vol_db: float = -2.0, pitch_var: float = 0.05, primary_pitch: float = 1.0, fallback_pitch: float = 1.0) -> void:
	if AudioManager == null:
		return
	if AudioManager.has_method("get_stream") and AudioManager.call("get_stream", primary) != null:
		AudioManager.play_3d(primary, world_pos, vol_db, pitch_var, primary_pitch)
	else:
		AudioManager.play_3d(fallback, world_pos, vol_db, pitch_var, fallback_pitch)


func _trigger_hud_fx_pulse(strength: float, tint: Color, duration: float) -> void:
	if not _has_local_input() or XRManager.is_vr_active() or vr_rig != null or not is_inside_tree():
		return
	var lvl := get_tree().get_first_node_in_group("temple_level")
	if lvl != null:
		var hud := lvl.get_node_or_null("HUD")
		if hud != null and hud.has_method("trigger_combat_fx_pulse"):
			hud.call("trigger_combat_fx_pulse", strength, tint, duration)


func _trigger_hud_guard_break_flash() -> void:
	if not _has_local_input() or XRManager.is_vr_active() or vr_rig != null or not is_inside_tree():
		return
	var lvl := get_tree().get_first_node_in_group("temple_level")
	if lvl != null:
		var hud := lvl.get_node_or_null("HUD")
		if hud != null:
			if hud.has_method("trigger_guard_break_flash"):
				hud.call("trigger_guard_break_flash", 1.0)
			if hud.has_method("trigger_combat_fx_pulse"):
				hud.call("trigger_combat_fx_pulse", 0.82, Color(1.0, 0.42, 0.12), 0.45)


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


## Fires a Fallen Order Crimson-Glint Unblockable heavy cleave (0.60 s telegraph, 115 dmg, breaks held guard).
func ai_unblockable_attack() -> void:
	if state == JediState.LOCOMOTION and not is_dead and stun_timer <= 0.0 and _thrown_timer <= 0.0 and not _is_guard_broken_now():
		_start_unblockable_attack()
		return
	_queue_action("unblockable")


## Executes a Force Dash Strike gap-closer lunge directly toward `target_pos` (up to 9.5 m, 14 Force).
func ai_dash_strike(target_pos: Vector3 = Vector3.ZERO) -> bool:
	_dash_strike_target_pos = target_pos
	_dash_strike_has_explicit_pos = target_pos.length_squared() > 0.0001
	if _dash_strike_has_explicit_pos:
		ai_look_at(target_pos + Vector3.UP * 1.0)
	if state == JediState.LOCOMOTION and not is_dead and stun_timer <= 0.0 and _thrown_timer <= 0.0 and not _is_guard_broken_now():
		return _start_dash_strike(target_pos)
	_queue_action("dash_strike")
	return true


## Executes an Aerial Plunge Force Slam (height-scaled damage 85..150, 55 ms hitstop, saber ground-stab).
func ai_force_slam() -> void:
	if is_dead or _is_guard_broken_now() or stun_timer > 0.0 or _thrown_timer > 0.0:
		return
	_start_force_slam()


## Launches a homing Boomerang Lightsaber Throw aimed at `target_pos`.
func ai_saber_throw(target_pos: Vector3 = Vector3.ZERO) -> bool:
	if is_dead or _is_guard_broken_now():
		return false
	var homing: Node3D = null
	var aim_dir: Vector3 = get_aim_direction()
	if target_pos.length_squared() > 0.0001:
		var origin: Vector3 = global_position + Vector3.UP * 1.32
		var to_pos: Vector3 = (target_pos + Vector3.UP * 1.05) - origin
		if to_pos.length_squared() > 0.0001:
			aim_dir = to_pos.normalized()
			ai_set_aim(aim_dir)
		if is_inside_tree():
			var best_d: float = 2.6
			for raw_n: Variant in get_tree().get_nodes_in_group("character"):
				if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
					continue
				var c := raw_n as CharacterBase
				if c == self or c.is_dead or c.team == team:
					continue
				var d: float = c.global_position.distance_to(target_pos)
				if d < best_d:
					best_d = d
					homing = c
	return start_saber_throw(aim_dir, homing)


func ai_dodge(world_dir: Vector3 = Vector3.ZERO) -> void:
	_ai_dodge_dir = world_dir
	_queue_action("dodge")


## Timed L1 tap: the perfect-deflect window opens now; guard is held for `hold_time` seconds.
func ai_defend_tap(hold_time: float = 0.3) -> void:
	if _is_guard_broken_now() or (lightsaber != null and lightsaber.is_thrown()):
		return
	_on_defend_pressed()
	_ai_defend_timer = maxf(_ai_defend_timer, hold_time)
	is_defending = true


## Continuous guard (held block). Starting the hold counts as an L1 press.
func ai_defend_hold(active: bool) -> void:
	if active and (_is_guard_broken_now() or (lightsaber != null and lightsaber.is_thrown())):
		_ai_defend_hold = false
		is_defending = false
		return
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


## During Close Force Hold: lethal saber stab.
func ai_saber_stab() -> void:
	_queue_action("stab")


func ai_force_stab() -> void:
	ai_saber_stab()


## During Force Grab or Close Force Hold: throw (same as R2).
func ai_force_throw() -> void:
	_queue_action("push")


func ai_is_busy() -> bool:
	return state != JediState.LOCOMOTION or stun_timer > 0.0 or _thrown_timer > 0.0


func ai_get_state() -> String:
	return get_state_name()
