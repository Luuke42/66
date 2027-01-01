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
##   L1 / D-Pad R / Q  Switch primary DC-15S carbine <-> DC-17 sidearm pistol (also 1 / 2)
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
signal weapon_switched(weapon_id: String)
signal weapon_overheated(weapon_id: String)
signal weapon_cooled(weapon_id: String, result: String)
signal hit_confirmed(is_headshot: bool, is_kill: bool)
signal hit_feedback(hit_kind: String, is_headshot: bool, is_kill: bool)
signal grenade_thrown(detonator: Node3D)
signal scan_pulse_triggered(revealed_count: int)

const MODEL_PATH := "res://assets/characters/clone_501st.glb"
const ANIM_LIB_PATH := "res://assets/animations/trooper_anim_lib.glb"
const BLASTER_PATH := "res://assets/weapons/dc15s_blaster.glb"
const SIDEARM_PATH := "res://assets/weapons/dc17_sidearm.glb"
const WEAPONS_MANIFEST_PATH := "res://assets/weapons/weapons_manifest.json"
const BOLT_SCENE_PATH := "res://scenes/combat/blaster_bolt.tscn"
const CLONE_MODEL_NODE_NAME := "Clone501st"
const DEFAULT_SKIN_ID := "standard_501st"
const BattleDirectorScript := preload("res://scripts/ai/battle_director.gd")
const BLAST_RING_SHADER_PATH := "res://assets/shaders/tactical_blast_ring.gdshader"
const TROOPER_MAX_ARMOR := 60.0
const TROOPER_ARMOR_REGEN_DELAY := 6.5
const TROOPER_ARMOR_REGEN_RATE := 8.0
const ROLL_IFRAMES_SEC := 0.28
const COVER_HOLD_C2C_SEC := 0.22
const TROOPER_NET_FLAG_IN_COVER := 16384
const TROOPER_NET_FLAG_COVER_HIGH := 32768
const TROOPER_NET_FLAG_COVER_PEEK_L := 65536
const TROOPER_NET_FLAG_COVER_PEEK_R := 131072
const TROOPER_NET_FLAG_COVER_PEEK_TOP := 262144
const TROOPER_NET_FLAG_COVER_DASH := 524288
const ARMOR_SCORCH_BONES := [
	"Spine2", "Spine1", "Head",
	"LeftArm", "RightArm", "LeftForeArm", "RightForeArm",
	"LeftUpLeg", "RightUpLeg", "LeftLeg", "RightLeg",
]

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
const SPRINT_SPEED := 4.05
const CROUCH_SPEED := 1.40
const SLIDE_DURATION := 0.52
const SLIDE_START_SPEED := 5.8
const SLIDE_END_SPEED := 1.9
const SLIDE_COOLDOWN := 1.25
const SLIDE_MIN_SPRINT_SPEED := 3.3
const HOP_COOLDOWN := 0.85
const BACKPEDAL_SPEED_MULT := 0.78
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
const DC17_FIRE_INTERVAL := 0.115
const DC17_DAMAGE := 14.0
const HIP_SPREAD_DEG := 1.5
const ADS_SPREAD_DEG := 0.5
const FPV_ADS_SPREAD_DEG := 0.3
const DC17_HIP_SPREAD_DEG := 1.1
const DC17_ADS_SPREAD_DEG := 0.4
const DC17_FPV_ADS_SPREAD_DEG := 0.25
const DC17_AIM_SPEED := 1.88
const AIM_RAY_LENGTH := 250.0
const AIM_RAY_MASK := 1 | 2 | 4
const AI_MAX_FIRE_ANGLE_DEG := 60.0
const RECOIL_PITCH_DEG := 0.92
const RECOIL_YAW_DEG := 0.38
const DC17_RECOIL_PITCH_DEG := 0.62
const DC17_RECOIL_YAW_DEG := 0.26
const WEAPON_RIFLE := "dc15s"
const WEAPON_PISTOL := "dc17"
const FPV_FOOTSTEP_WALK_DB := -25.0
const FPV_FOOTSTEP_CROUCH_DB := -29.0
const WEAPON_SWAP_DURATION := 0.22
const WEAPON_SWAP_LOCK_SEC := 0.14

# Star Wars Battlefront II (2017) Blaster Overheat & Active/Super Cooling constants
const DC15S_HEAT_PER_SHOT := 0.062
const DC17_HEAT_PER_SHOT := 0.082
const HEAT_COOL_DELAY_SEC := 0.72
const DC15S_PASSIVE_COOL_RATE := 0.42
const DC17_PASSIVE_COOL_RATE := 0.50
const DC15S_OVERHEAT_COOLDOWN_SEC := 2.65
const DC17_OVERHEAT_COOLDOWN_SEC := 2.15
const MANUAL_FLUSH_DURATION_SEC := 0.85
const COOL_BLUE_MIN := 0.44
const COOL_BLUE_MAX := 0.58
const COOL_GOLD_MIN := 0.18
const COOL_GOLD_MAX := 0.30
const SUPER_COOL_DURATION_SEC := 4.5
const COOL_FAIL_PENALTY_SEC := 0.45

const ROLL_SPEED := 5.4
const ROLL_DURATION := 0.56
const ROLL_RECOVERY := 0.34
const ROLL_CHAIN_RECOVERY := 0.26
const ROLL_MAX_CHARGES := 2
const ROLL_RECHARGE_SEC := 3.0
const ROLL_TAP_MAX := 0.25

# Star Wars Battlefront II (2017) Trooper Camera, Passive HP Regen, Abilities & Crosshair Bloom
const TROOPER_TPV_DISTANCE := 2.58
const TROOPER_TPV_SHOULDER := 0.56
const TROOPER_TPV_HEIGHT := 1.54
const TROOPER_ADS_DISTANCE := 1.45
const TROOPER_ADS_SHOULDER := 0.64
const TROOPER_ADS_FOV := 48.0
const TROOPER_HP_REGEN_DELAY := 6.0
const TROOPER_HP_REGEN_RATE := 22.0
const GRENADE_COOLDOWN_SEC := 14.0
const GRENADE_THROW_SPEED := 17.5
const SCAN_PULSE_COOLDOWN_SEC := 18.0
const SCAN_PULSE_RADIUS := 28.0
const SCAN_PULSE_DURATION := 3.5
const BLOOM_SHOT_RIFLE := 4.0
const BLOOM_SHOT_PISTOL := 2.8
const BLOOM_MAX_PX := 14.0
const BLOOM_DECAY_PER_SEC := 28.0

const CROUCH_HEIGHT := 1.15

const MELEE_RANGE := 1.8
const MELEE_DAMAGE := 30.0
const MELEE_ARC_DEG := 75.0
const MELEE_DURATION := 0.62
const MELEE_HIT_TIME := 0.2
const MELEE_KNOCKBACK := 6.5

const FLASHLIGHT_RANGE := 46.0
const FLASHLIGHT_ANGLE := 36.0
const FLASHLIGHT_ENERGY := 14.5
const FLASHLIGHT_COLOR := Color(0.95, 0.98, 1.0)

const DC15S_LENGTH_M := 0.68
const DC17_LENGTH_M := 0.24
const DC15S_GRIP_LOCAL := Vector3(0.0, -0.010, 0.008)
const DC15S_FOREND_LOCAL := Vector3(0.0, 0.056, -0.240)
const DC17_GRIP_LOCAL := Vector3(0.0, 0.005, 0.008)
const DC15S_RIGHT_PALM_LOCAL := Vector3(0.013, 0.065, 0.012)
const DC15S_LEFT_PALM_LOCAL := Vector3(-0.011, 0.079, 0.014)
const DC15S_TWO_HAND_MIN_DIST := 0.16
const DC15S_TWO_HAND_MAX_DIST := 0.34
const FPV_HIP_OFFSET := Vector3(0.155, -0.175, -0.275)
const FPV_ADS_OFFSET := Vector3(0.0, -0.148, -0.345)
const FPV_PISTOL_HIP_OFFSET := Vector3(0.145, -0.158, -0.285)
const FPV_PISTOL_ADS_OFFSET := Vector3(0.0, -0.118, -0.315)
const VENT_SLAP_DURATION := 0.34
const VENT_JAM_DURATION := 0.34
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
static var _vent_steam_tex: ImageTexture = null
static var _fpv_undersuit_mat: StandardMaterial3D = null
static var _fpv_elbow_armor_mat: StandardMaterial3D = null
static var _muzzle_star_mesh: ArrayMesh = null
static var _muzzle_star_shader: Shader = null
static var _vent_slat_mesh: ArrayMesh = null
static var _grenade_arc_shader: Shader = null
static var _blast_ring_shader: Shader = null
static var _blast_ring_quad: QuadMesh = null

var cover_system: CoverSystem = null
var climb_vault: ClimbVaultSystem = null

var is_first_person: bool = false
var is_aiming: bool = false
var flashlight_on: bool = false
var in_cover: bool = false
var is_rolling: bool = false
var is_sliding: bool = false
var _slide_t: float = 0.0
var _slide_cd: float = 0.0
var _slide_dir: Vector3 = Vector3.FORWARD
var _slide_dust_accum: float = 0.0
var active_weapon: String = WEAPON_RIFLE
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
var _ai_windup_active: bool = false
var _ai_windup_progress: float = 0.0

var _capsule_crouched: bool = false
var _crouch_toggle: bool = false
var _climb_saved_mask: int = CHARACTER_COLLISION_MASK
var _vault_yaw_active: bool = false
var _vault_yaw_start: float = 0.0
var _vault_yaw_target: float = 0.0
var _vault_yaw_elapsed: float = 0.0
const VAULT_YAW_BLEND_SEC := 0.10
var _active_loco_clip: String = "trooper_idle_rifle"
var _thermal_ticks_triggered: int = 0
var _additive_recoil_count: int = 0
var _last_hit_anim_played: String = ""

var _hand_attach: BoneAttachment3D = null
var _weapon_pivot: Node3D = null
var _rifle_align: Node3D = null
var _weapon_model: Node3D = null
var _pistol_align: Node3D = null
var _pistol_model: Node3D = null
var _rifle_muzzle_local: Vector3 = Vector3(0.0, 0.095, -0.53)
var _rifle_light_local: Vector3 = Vector3(0.0, 0.066, -0.485)
var _pistol_muzzle_local: Vector3 = Vector3(0.0, 0.0607, -0.2016)
var _pistol_light_local: Vector3 = Vector3(0.0, 0.032, -0.155)
var _muzzle: Marker3D = null
var _flashlight: SpotLight3D = null
var _muzzle_flash: OmniLight3D = null
var _muzzle_flash_mesh: MeshInstance3D = null
var _muzzle_flash_mat: ShaderMaterial = null
var _thermal_glow: OmniLight3D = null
var _thermal_vent_mesh: MeshInstance3D = null
var _thermal_vent_mat: StandardMaterial3D = null
var _thermal_steam: CPUParticles3D = null
var _thermal_steam_mat: StandardMaterial3D = null
var _fpv_hands_root: Node3D = null
var _fpv_hand_r: VRHandVisual = null
var _fpv_hand_l: VRHandVisual = null
var _sidearm: Node3D = null
var _holster_root: Node3D = null
var _back_sling_root: Node3D = null
var _ik_mod: CharacterIKModifier = null
var _ik_prev_yaw: float = 0.0
var _hit_react_mod: HitReactionModifier = null
var _pistol_pose_mod: SkeletonModifier3D = null
var _bolt_scene: PackedScene = null
var _pain_sfx_cd: float = 0.0

var _model_node: Node3D = null
var _current_skin_id: String = ""
var _current_skin_glb: String = ""
var clone_profile: Dictionary = {}

var _fire_cd: float = 0.0
var _weapon_swap_t: float = 0.0
var _pistol_stance_blend: float = 0.0
var _weapon_heat_state: Dictionary = {}
var _overheat_anim_blend: float = 0.0
var _vent_slap_t: float = 0.0
var _vent_jam_t: float = 0.0
var _overheat_steam_cd: float = 0.0
var _overheat_anim_time: float = 0.0
var _fpv_ads_blend: float = 0.0
var _fpv_sprint_blend: float = 0.0
var _fpv_roll_tuck: float = 0.0
var _fpv_bob_t: float = 0.0
var _fpv_bob_amp: float = 0.0
var _fpv_sway: Vector2 = Vector2.ZERO
var _fpv_prev_yaw: float = 0.0
var _fpv_prev_pitch: float = 0.0
var _fpv_has_prev_look: bool = false
var _kick: float = 0.0
var _kick_vel: float = 0.0
var _muzzle_flash_t: float = 0.0
var _blind_fire_t: float = 0.0
var _want_fire: bool = false
var _roll_t: float = 0.0
var _roll_dir: Vector3 = Vector3.ZERO
var _roll_cd: float = 0.0
var _hop_cd: float = 0.0
var _roll_charges: int = ROLL_MAX_CHARGES
var _roll_recharge_t: float = 0.0
var _roll_midpoint_done: bool = false
var _hp_regen_delay: float = 0.0
var _grenade_cd: float = 0.0
var _scan_cd: float = 0.0
var _crosshair_bloom: float = 0.0
var _comm_cd: float = 0.0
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

# v1.31.0 P1/P3/N4 — Live Armor Weathering, 3-Slot Scorches, GPU Kama Cloth, ADS Rangefinder & FPV Rain Visor
var _armor_wetness: float = 0.0
var _armor_soot: float = 0.0
var _armor_scorches: Array[Dictionary] = []
var _armor_scorch_total: int = 0
var _weather_tick_accum: float = 0.0
var _kama_cloth_time: float = 0.0
var _ads_rf_blend: float = 0.0
var _fpv_land_bob: float = 0.0
var _fpv_land_vel: float = 0.0
var _visor_rain_layer: CanvasLayer = null
var _visor_rain_mat: ShaderMaterial = null
var _visor_rain_amount: float = 0.0

# v2.0.0 Wave B3 — Division Armor Rim Flash, Cover-to-Cover 3D HUD, Shoulder Swap & Parabolic Grenade Arc
var last_confirmed_hit_kind: String = ""
var _armor_hit_rim_flash: float = 0.0
var _armor_hit_rim_color: Color = Color(0.45, 0.84, 1.0)
var _armor_regen_delay: float = 0.0
var _cover_hud_3d: DivisionCoverHud3D = null
var _near_cover_preview: Dictionary = {}
var _near_cover_probe_accum: float = 0.0
var _c2c_candidate: Dictionary = {}
var _c2c_candidate_path: PackedVector3Array = PackedVector3Array()
var _c2c_probe_accum: float = 0.0
var _cover_hold_down: bool = false
var _cover_hold_t: float = 0.0
var _cover_hold_consumed: bool = false
var _cover_hold_source: String = ""
var _cover_saved_shoulder: float = 1.0
var _cover_had_saved_shoulder: bool = false
var _updating_cover_camera_framing: bool = false
var _c2c_was_sliding: bool = false
var _vault_preserved_sprint: bool = false
var _tpv_left_shoulder_blend: float = 0.0
var _remote_cover_high: bool = false
var _remote_cover_peek: String = "none"
var _remote_cover_dashing: bool = false
var _grenade_aiming: bool = false
var _grenade_aim_origin: Vector3 = Vector3.ZERO
var _grenade_aim_vel: Vector3 = Vector3.ZERO
var _grenade_arc_root: Node3D = null
var _grenade_arc_mesh: ImmediateMesh = null
var _grenade_arc_inst: MeshInstance3D = null
var _grenade_arc_mat: ShaderMaterial = null
var _grenade_ring_inst: MeshInstance3D = null
var _grenade_ring_mat: ShaderMaterial = null
var _grenade_ring_fallback_mat: StandardMaterial3D = null
var _grenade_preview_enemy_count: int = 0
var _panic_stumble_t: float = 0.0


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
	_init_trooper_armor()
	for g in ["trooper", "troopers", "character", "characters"]:
		if not is_in_group(g):
			add_to_group(g)
	_apply_initial_clone_profile()
	_setup_weapons()
	_init_weapon_heat_states()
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


func _apply_initial_clone_profile() -> void:
	if clone_profile.is_empty():
		if is_player_controlled and _has_local_input():
			clone_profile = GameConfig.sanitize_clone_profile(GameConfig.player_clone_profile)
		else:
			clone_profile = GameConfig.get_map_npc_clone_profile()
	else:
		clone_profile = GameConfig.sanitize_clone_profile(clone_profile)
	if _model_node != null and is_instance_valid(_model_node):
		CloneAppearance.apply_to_model(_model_node, skeleton, clone_profile)


## Applies a Battlefront II (2017) modular Clone Trooper armor & tactical gear profile live.
func apply_clone_profile(profile: Dictionary) -> void:
	clone_profile = GameConfig.sanitize_clone_profile(profile)
	if not is_node_ready() or _model_node == null or not is_instance_valid(_model_node):
		return
	# Ensure modular Clone uses the canonical Phase II mesh (never a fixed single-character GLB).
	if _current_skin_glb != MODEL_PATH:
		_rebuild_clone_model(_get_skin_entry(DEFAULT_SKIN_ID), MODEL_PATH)
		return
	CloneAppearance.apply_to_model(_model_node, skeleton, clone_profile)
	_refresh_back_sling_clearance()
	if _rifle_align != null and is_instance_valid(_rifle_align):
		CloneAppearance.tint_blaster_legion_finish(_rifle_align, clone_profile)
	if _fpv_hand_r != null and is_instance_valid(_fpv_hand_r):
		CloneAppearance.tint_fpv_gauntlets(_fpv_hand_r, clone_profile)
	if _fpv_hand_l != null and is_instance_valid(_fpv_hand_l):
		CloneAppearance.tint_fpv_gauntlets(_fpv_hand_l, clone_profile)
	_refresh_first_person_visibility()


func get_clone_profile() -> Dictionary:
	return clone_profile.duplicate(true)


func _refresh_back_sling_clearance() -> void:
	if _back_sling_root == null or not is_instance_valid(_back_sling_root):
		return
	var sling := _back_sling_root.get_node_or_null("BackRifleSling") as Node3D
	if sling == null or skeleton == null:
		return
	var has_pack := str(clone_profile.get("backpack", "none")) != "none"
	var bx := Vector3(0.0, 0.0, 1.0)
	var bz := Vector3(-0.58, 0.815, 0.0).normalized()
	var by := bz.cross(bx).normalized()
	var offset_pos := Vector3(-0.185, 1.34, -0.285) if has_pack else Vector3(-0.02, 1.38, -0.205)
	var desired := Transform3D(Basis(bx, by, bz).orthonormalized(), offset_pos)
	var bone_name := String((_back_sling_root as BoneAttachment3D).bone_name) if _back_sling_root is BoneAttachment3D else ""
	if not bone_name.is_empty() and skeleton.find_bone(bone_name) >= 0 and visual_root != null:
		var bone_rest := skeleton.get_bone_global_rest(skeleton.find_bone(bone_name))
		var skel_from_visual := skeleton.global_transform.affine_inverse() * visual_root.global_transform
		sling.transform = bone_rest.affine_inverse() * skel_from_visual * desired
	else:
		sling.transform = desired


func _resolve_skin_id() -> String:
	if not trooper_skin_id.strip_edges().is_empty():
		return trooper_skin_id.strip_edges()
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
	if not clone_profile.is_empty() and _model_node != null:
		CloneAppearance.apply_to_model(_model_node, skeleton, clone_profile)
	_setup_weapons()
	if keep_flashlight and _flashlight != null:
		_flashlight.visible = true
	_update_weapon_pose()
	if not is_dead:
		_update_animation()
	_refresh_first_person_visibility()


func _teardown_weapons() -> void:
	for raw_n: Variant in [_weapon_pivot, _hand_attach, _holster_root, _back_sling_root, _hit_react_mod, _pistol_pose_mod]:
		if not is_instance_valid(raw_n) or not (raw_n is Node):
			continue
		var node := raw_n as Node
		if node.get_parent() != null:
			node.get_parent().remove_child(node)
		node.queue_free()
	_weapon_pivot = null
	_hand_attach = null
	_holster_root = null
	_back_sling_root = null
	_hit_react_mod = null
	_pistol_pose_mod = null
	_rifle_align = null
	_weapon_model = null
	_pistol_align = null
	_pistol_model = null
	_muzzle = null
	_flashlight = null
	_muzzle_flash = null
	_muzzle_flash_mesh = null
	_muzzle_flash_mat = null
	_thermal_glow = null
	_fpv_hands_root = null
	_fpv_hand_r = null
	_fpv_hand_l = null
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
	if not is_instance_valid(model_root):
		return
	var overrides := _collect_skin_overrides(skin_entry)
	var stack: Array = [model_root]
	while not stack.is_empty():
		var raw_n: Variant = stack.pop_back()
		if not is_instance_valid(raw_n) or not (raw_n is Node):
			continue
		var n := raw_n as Node
		if n is BoneAttachment3D:
			continue # Weapons / holsters ride on bone attachments: never re-skin them.
		for c in n.get_children():
			stack.append(c)
		if not (n is MeshInstance3D):
			continue
		var mi := n as MeshInstance3D
		if mi.mesh == null:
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
	var raw_mat: Variant = _skin_material_cache.get(cache_key, null)
	var mat: BaseMaterial3D = (raw_mat as BaseMaterial3D) if (is_instance_valid(raw_mat) and raw_mat is BaseMaterial3D) else null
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
		var raw_m: Variant = mi.get_meta(meta_key)
		if is_instance_valid(raw_m) and raw_m is Material:
			return raw_m as Material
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
	var raw_m: Variant = mi.get_meta(meta_key) if was_override else null
	var restored: Material = (raw_m as Material) if (is_instance_valid(raw_m) and raw_m is Material) else null
	mi.set_surface_override_material(surface, restored)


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
	if cover_system.has_signal("cover_dash_started") and not cover_system.is_connected("cover_dash_started", _on_cover_dash_started):
		cover_system.connect("cover_dash_started", _on_cover_dash_started)
	if cover_system.has_signal("cover_dash_finished") and not cover_system.is_connected("cover_dash_finished", _on_cover_dash_finished):
		cover_system.connect("cover_dash_finished", _on_cover_dash_finished)
	climb_vault.action_started.connect(_on_climb_vault_started)
	climb_vault.action_finished.connect(_on_climb_vault_finished)
	_configure_trooper_camera()
	_ensure_cover_hud_3d()


func _init_trooper_armor() -> void:
	if "max_armor" in self:
		set("max_armor", TROOPER_MAX_ARMOR)
	if "armor" in self:
		set("armor", TROOPER_MAX_ARMOR)
	if "armor_cracked" in self:
		set("armor_cracked", false)
	if has_signal("armor_changed"):
		emit_signal("armor_changed", TROOPER_MAX_ARMOR, TROOPER_MAX_ARMOR)


## Resets Trooper combat, armor, heat, cover & tactical ability state cleanly (used on respawn / arena reset).
func reset_state() -> void:
	super()
	_init_trooper_armor()
	stun_timer = 0.0
	invulnerable_timer = 0.0
	_interrupt_actions()
	_cancel_grenade_aim()
	_set_aiming(false)
	_want_fire = false
	_init_weapon_heat_states()
	_roll_charges = ROLL_MAX_CHARGES
	_roll_recharge_t = 0.0
	_roll_cd = 0.0
	_hop_cd = 0.0
	_slide_cd = 0.0
	_grenade_cd = 0.0
	_scan_cd = 0.0
	_crosshair_bloom = 0.0
	_hp_regen_delay = 0.0
	armor_regen_delay = 0.0
	_armor_regen_delay = 0.0
	_armor_hit_rim_flash = 0.0
	_armor_scorches.clear()
	_panic_stumble_t = 0.0
	_kick = 0.0
	_kick_vel = 0.0
	_update_armor_hit_rim_shader(true)


## Respawns Trooper at optional spawn position with full health & 3 plastoid armor plates (60 armor).
func respawn(spawn_pos: Vector3 = Vector3.INF) -> void:
	if spawn_pos.is_finite():
		global_position = spawn_pos
	velocity = Vector3.ZERO
	reset_state()


func _ensure_cover_hud_3d() -> void:
	if not _has_local_input() or vr_rig != null or XRManager.is_vr_active():
		if _cover_hud_3d != null and is_instance_valid(_cover_hud_3d):
			_cover_hud_3d.hide_all()
		return
	if _cover_hud_3d != null and is_instance_valid(_cover_hud_3d):
		return
	_cover_hud_3d = DivisionCoverHud3D.new()
	_cover_hud_3d.name = "DivisionCoverHud3D"
	add_child(_cover_hud_3d)


func _configure_trooper_camera() -> void:
	if camera_rig == null or not is_instance_valid(camera_rig):
		return
	camera_rig.third_person_distance = TROOPER_TPV_DISTANCE
	camera_rig.third_person_shoulder = TROOPER_TPV_SHOULDER
	camera_rig.follow_height = TROOPER_TPV_HEIGHT
	camera_rig.aim_distance = TROOPER_ADS_DISTANCE
	camera_rig.aim_shoulder = TROOPER_ADS_SHOULDER
	camera_rig.aim_fov = TROOPER_ADS_FOV
	if camera_rig.has_signal("shoulder_swapped") and not camera_rig.is_connected("shoulder_swapped", _on_camera_shoulder_swapped):
		camera_rig.connect("shoulder_swapped", _on_camera_shoulder_swapped)


func _on_camera_shoulder_swapped(side: float) -> void:
	if _updating_cover_camera_framing:
		return
	if cover_system != null and cover_system.in_cover:
		cover_system.set_preferred_shoulder_side(side)
		_cover_had_saved_shoulder = false


func set_player_controlled(enabled: bool) -> void:
	super(enabled)
	_configure_trooper_camera()
	_ensure_cover_hud_3d()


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
	_rifle_align = align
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
	# Exported socket nodes inside the glb win over manifest numbers (computed via exact local transform chain,
	# immune to tree/global transform lag during _ready!).
	if _weapon_model != null:
		var m_node := _weapon_model.find_child("Muzzle", true, false) as Node3D
		if m_node != null:
			muzzle_pos = _local_pos_in_ancestor(m_node, _weapon_pivot)
		var f_node := _weapon_model.find_child("Flashlight", true, false) as Node3D
		if f_node != null:
			light_pos = _local_pos_in_ancestor(f_node, _weapon_pivot)
	_rifle_muzzle_local = muzzle_pos
	_rifle_light_local = light_pos

	# Hand-held DC-17 sidearm mounted on the same WeaponPivot (shown when active_weapon == "dc17").
	var p_align := Node3D.new()
	p_align.name = "DC17HandAlign"
	p_align.visible = false
	_weapon_pivot.add_child(p_align)
	_pistol_align = p_align
	var p_muzzle_pos := Vector3(0.0, 0.0607, -0.2016)
	var p_light_pos := Vector3(0.0, 0.032, -0.155)
	if ResourceLoader.exists(SIDEARM_PATH):
		var ps_p := load(SIDEARM_PATH) as PackedScene
		if ps_p != null:
			_pistol_model = ps_p.instantiate() as Node3D
			if _pistol_model != null:
				_pistol_model.name = "DC17Hand"
				p_align.add_child(_pistol_model)
	_apply_weapon_alignment(p_align, pistol_cfg, DC17_LENGTH_M)
	for key in ["muzzle_godot", "muzzle_offset", "muzzle"]:
		if pistol_cfg.has(key):
			p_muzzle_pos = p_align.transform * _vec3(pistol_cfg[key], p_muzzle_pos)
			break
	if _pistol_model != null:
		var pm_node := _pistol_model.find_child("Muzzle", true, false) as Node3D
		if pm_node != null:
			p_muzzle_pos = _local_pos_in_ancestor(pm_node, _weapon_pivot)
	p_light_pos = Vector3(p_muzzle_pos.x, p_muzzle_pos.y - 0.028, p_muzzle_pos.z + 0.045)
	_pistol_muzzle_local = p_muzzle_pos
	_pistol_light_local = p_light_pos

	_muzzle = Marker3D.new()
	_muzzle.name = "Muzzle"
	_muzzle.position = muzzle_pos
	_weapon_pivot.add_child(_muzzle)

	# Crisp HDR 2-plane axial star-cross + front starburst plasma muzzle flare (FPV + TPV + VR).
	_muzzle_flash_mat = ShaderMaterial.new()
	_muzzle_flash_mat.shader = _get_muzzle_star_shader()
	_muzzle_flash_mat.set_shader_parameter("core_color", Color(0.95, 0.99, 1.0))
	_muzzle_flash_mat.set_shader_parameter("tint_color", Color(0.32, 0.78, 1.0))
	_muzzle_flash_mat.set_shader_parameter("intensity", 0.0)
	_muzzle_flash_mesh = MeshInstance3D.new()
	_muzzle_flash_mesh.name = "MuzzleFlashCore"
	_muzzle_flash_mesh.mesh = _get_muzzle_star_mesh()
	_muzzle_flash_mesh.position = Vector3(0.0, 0.0, -0.012)
	_muzzle_flash_mesh.material_override = _muzzle_flash_mat
	_muzzle_flash_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_muzzle_flash_mesh.visible = false
	_muzzle_flash_mesh.add_to_group("fpv_visible")
	_muzzle.add_child(_muzzle_flash_mesh)

	_flashlight = SpotLight3D.new()
	_flashlight.name = "TacticalFlashlight"
	_flashlight.position = light_pos
	_flashlight.spot_range = FLASHLIGHT_RANGE
	_flashlight.spot_angle = FLASHLIGHT_ANGLE
	_flashlight.spot_angle_attenuation = 0.62
	_flashlight.spot_attenuation = 0.85
	_flashlight.light_energy = FLASHLIGHT_ENERGY
	_flashlight.light_color = FLASHLIGHT_COLOR
	_flashlight.light_volumetric_fog_energy = 1.25 if is_player_controlled else 0.45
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

	# Subtle Battlefront II (2017) thermal vent glow + glowing cooling-vent strip + rising steam wisps.
	_thermal_glow = OmniLight3D.new()
	_thermal_glow.name = "ThermalVentGlow"
	_thermal_glow.position = Vector3(0.0, 0.115, -0.34)
	_thermal_glow.omni_range = 0.85
	_thermal_glow.omni_attenuation = 1.9
	_thermal_glow.light_specular = 0.42
	_thermal_glow.light_color = Color(1.0, 0.36, 0.08)
	_thermal_glow.light_energy = 0.0
	_thermal_glow.shadow_enabled = false
	_thermal_glow.visible = false
	_weapon_pivot.add_child(_thermal_glow)

	_thermal_vent_mat = StandardMaterial3D.new()
	_thermal_vent_mat.albedo_color = Color(0.14, 0.08, 0.05, 0.0)
	_thermal_vent_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_thermal_vent_mat.emission_enabled = true
	_thermal_vent_mat.emission = Color(1.0, 0.36, 0.06)
	_thermal_vent_mat.emission_energy_multiplier = 0.0
	_thermal_vent_mat.roughness = 0.35
	_thermal_vent_mat.metallic = 0.2
	_thermal_vent_mesh = MeshInstance3D.new()
	_thermal_vent_mesh.name = "ThermalVentStrip"
	_thermal_vent_mesh.mesh = _get_thermal_vent_slat_mesh()
	_thermal_vent_mesh.position = Vector3(0.0, 0.106, -0.31)
	_thermal_vent_mesh.material_override = _thermal_vent_mat
	_thermal_vent_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_thermal_vent_mesh.visible = false
	_thermal_vent_mesh.add_to_group("fpv_visible")
	_weapon_pivot.add_child(_thermal_vent_mesh)

	_setup_thermal_steam_emitter()

	_setup_sidearm(pistol_cfg)
	_setup_back_sling(rifle_cfg)
	_setup_character_ik_modifier()
	_setup_hit_reaction_modifier()
	_setup_pistol_stance_modifier()
	_apply_active_weapon_visuals()
	if _rifle_align != null and is_instance_valid(_rifle_align):
		CloneAppearance.tint_blaster_legion_finish(_rifle_align, clone_profile)
	if is_first_person and _has_local_input() and vr_rig == null:
		_ensure_fpv_hands()


## Lazily builds sculpted 501st Phase II First-Person gauntlets & articulated gloved hands on WeaponPivot.
## Never instantiated for AI bots or active VR rigs (VR uses VRPlayerRig's own tracked hands).
func _ensure_fpv_hands() -> void:
	if _weapon_pivot == null or not is_instance_valid(_weapon_pivot):
		return
	if _fpv_hands_root != null and is_instance_valid(_fpv_hands_root):
		return
	_fpv_hands_root = Node3D.new()
	_fpv_hands_root.name = "FPVHandsRoot"
	_fpv_hands_root.add_to_group("fpv_visible")
	_fpv_hands_root.visible = false
	_weapon_pivot.add_child(_fpv_hands_root)

	_fpv_hand_r = VRHandVisual.new()
	_fpv_hand_r.name = "FPVHandR"
	_fpv_hand_r.hand_side = "right"
	_fpv_hand_r.team_style = "trooper"
	_fpv_hand_r.show_wrist_hud = false
	_fpv_hand_r.tight_fpv_grip = false
	_fpv_hand_r.desktop_fpv_arms = true
	_fpv_hands_root.add_child(_fpv_hand_r)
	_fpv_hand_r.apply_appearance_tint(Color.WHITE, _current_skin_id)
	_fpv_hand_r.set_fpv_pose_mode("pistol_grip")
	_fpv_hand_r.set_grip_pose(0.95, 0.18, true)
	if not _fpv_hand_r.has_sculpted_fpv_arms():
		_attach_fpv_sleeve_extension(_fpv_hand_r, "right")
	CloneAppearance.tint_fpv_gauntlets(_fpv_hand_r, clone_profile)
	_disable_fpv_hand_shadows(_fpv_hand_r)

	_fpv_hand_l = VRHandVisual.new()
	_fpv_hand_l.name = "FPVHandL"
	_fpv_hand_l.hand_side = "left"
	_fpv_hand_l.team_style = "trooper"
	_fpv_hand_l.show_wrist_hud = false
	_fpv_hand_l.tight_fpv_grip = false
	_fpv_hand_l.desktop_fpv_arms = true
	_fpv_hands_root.add_child(_fpv_hand_l)
	_fpv_hand_l.apply_appearance_tint(Color.WHITE, _current_skin_id)
	_fpv_hand_l.set_fpv_pose_mode("forend_cradle")
	_fpv_hand_l.set_grip_pose(0.88, 0.82, true)
	if not _fpv_hand_l.has_sculpted_fpv_arms():
		_attach_fpv_sleeve_extension(_fpv_hand_l, "left")
	CloneAppearance.tint_fpv_gauntlets(_fpv_hand_l, clone_profile)
	_disable_fpv_hand_shadows(_fpv_hand_l)


## Seamless desktop FPV 501st forearm-to-elbow armor continuation (eliminates floating VR fade cuff).
static func _attach_fpv_sleeve_extension(hand: VRHandVisual, side: String) -> void:
	if hand == null or not is_instance_valid(hand):
		return
	if _fpv_undersuit_mat == null:
		_fpv_undersuit_mat = StandardMaterial3D.new()
		_fpv_undersuit_mat.albedo_color = Color(0.075, 0.080, 0.088, 1.0)
		_fpv_undersuit_mat.roughness = 0.78
		_fpv_undersuit_mat.metallic = 0.08
	if _fpv_elbow_armor_mat == null:
		_fpv_elbow_armor_mat = StandardMaterial3D.new()
		_fpv_elbow_armor_mat.albedo_color = Color(0.76, 0.75, 0.73, 1.0)
		_fpv_elbow_armor_mat.roughness = 0.44
		_fpv_elbow_armor_mat.metallic = 0.06
	# Hide VR's jagged alpha fade-out cuff; Clone_P2_Armor already ends in a crisp gauntlet rim at Z = 0.216.
	for child_raw: Variant in hand.find_children("*", "MeshInstance3D", true, false):
		if not is_instance_valid(child_raw) or not (child_raw is MeshInstance3D):
			continue
		var mi := child_raw as MeshInstance3D
		if String(mi.name).to_lower().contains("fadecuff"):
			mi.visible = false
	var sign_x := -1.0 if side == "left" else 1.0
	var ext_root := Node3D.new()
	ext_root.name = "FPVSleeveExtension"
	ext_root.add_to_group("fpv_visible")
	hand.add_child(ext_root)

	# Matte corrugated black 501st undersuit upper-forearm / elbow sleeve tucked cleanly inside the crisp gauntlet cuff.
	var sleeve_mi := MeshInstance3D.new()
	sleeve_mi.name = "UndersuitSleeve"
	var cyl := CylinderMesh.new()
	cyl.top_radius = 0.041
	cyl.bottom_radius = 0.052
	cyl.height = 0.38
	cyl.radial_segments = 24
	sleeve_mi.mesh = cyl
	sleeve_mi.position = Vector3(0.018 * sign_x, -0.022, 0.385)
	sleeve_mi.rotation_degrees = Vector3(90.0, 0.0, 0.0)
	sleeve_mi.material_override = _fpv_undersuit_mat
	sleeve_mi.add_to_group("fpv_visible")
	ext_root.add_child(sleeve_mi)

	# Subtle beveled Phase II elbow-guard plate further back along the elbow joint.
	var elbow_mi := MeshInstance3D.new()
	elbow_mi.name = "ElbowGuardPlate"
	var cap := CapsuleMesh.new()
	cap.radius = 0.046
	cap.height = 0.135
	cap.radial_segments = 24
	cap.rings = 8
	elbow_mi.mesh = cap
	elbow_mi.position = Vector3(0.020 * sign_x, -0.026, 0.345)
	elbow_mi.rotation_degrees = Vector3(90.0, 0.0, 0.0)
	elbow_mi.material_override = _fpv_elbow_armor_mat
	elbow_mi.add_to_group("fpv_visible")
	ext_root.add_child(elbow_mi)


func _setup_thermal_steam_emitter() -> void:
	if _weapon_pivot == null or not is_instance_valid(_weapon_pivot):
		return
	if _vent_steam_tex == null:
		# Soft wispy multi-lobe vapor puff (never a hard round circle blob).
		var img := Image.create(48, 48, false, Image.FORMAT_RGBA8)
		for y in 48:
			for x in 48:
				var ux := (float(x) - 23.5) / 23.5
				var uy := (float(y) - 23.5) / 23.5
				var r0 := sqrt(ux * ux + uy * uy)
				var r1 := sqrt((ux - 0.24) * (ux - 0.24) + (uy + 0.16) * (uy + 0.16)) * 1.18
				var r2 := sqrt((ux + 0.22) * (ux + 0.22) + (uy - 0.18) * (uy - 0.18)) * 1.22
				var w0 := pow(clampf(1.0 - r0, 0.0, 1.0), 2.4)
				var w1 := pow(clampf(1.0 - r1, 0.0, 1.0), 2.2) * 0.65
				var w2 := pow(clampf(1.0 - r2, 0.0, 1.0), 2.2) * 0.60
				var a := clampf((w0 + w1 + w2) * 0.42, 0.0, 0.48)
				img.set_pixel(x, y, Color(1.0, 0.96, 0.92, a))
		_vent_steam_tex = ImageTexture.create_from_image(img)
	_thermal_steam_mat = StandardMaterial3D.new()
	_thermal_steam_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_thermal_steam_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_thermal_steam_mat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	_thermal_steam_mat.vertex_color_use_as_albedo = true
	_thermal_steam_mat.albedo_texture = _vent_steam_tex
	_thermal_steam_mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	var qm := QuadMesh.new()
	qm.size = Vector2(0.058, 0.058)
	qm.material = _thermal_steam_mat

	var steam_grad := Gradient.new()
	steam_grad.offsets = PackedFloat32Array([0.0, 0.22, 0.72, 1.0])
	steam_grad.colors = PackedColorArray([
		Color(1.0, 1.0, 1.0, 0.0),
		Color(1.0, 1.0, 1.0, 0.68),
		Color(1.0, 1.0, 1.0, 0.28),
		Color(1.0, 1.0, 1.0, 0.0),
	])
	var steam_scale := Curve.new()
	steam_scale.add_point(Vector2(0.0, 0.45))
	steam_scale.add_point(Vector2(0.45, 1.05))
	steam_scale.add_point(Vector2(1.0, 1.75))

	_thermal_steam = CPUParticles3D.new()
	_thermal_steam.name = "ThermalVentSteam"
	_thermal_steam.position = Vector3(0.0, 0.118, -0.32)
	_thermal_steam.mesh = qm
	_thermal_steam.amount = 16
	_thermal_steam.lifetime = 0.46
	_thermal_steam.randomness = 0.42
	_thermal_steam.local_coords = false
	_thermal_steam.emission_shape = CPUParticles3D.EMISSION_SHAPE_BOX
	_thermal_steam.emission_box_extents = Vector3(0.016, 0.006, 0.085)
	_thermal_steam.direction = Vector3(0.04, 1.0, -0.10)
	_thermal_steam.spread = 24.0
	_thermal_steam.gravity = Vector3(0.0, 0.55, 0.0)
	_thermal_steam.initial_velocity_min = 0.18
	_thermal_steam.initial_velocity_max = 0.42
	_thermal_steam.angle_min = -180.0
	_thermal_steam.angle_max = 180.0
	_thermal_steam.scale_amount_curve = steam_scale
	_thermal_steam.color_ramp = steam_grad
	_thermal_steam.color = Color(0.95, 0.88, 0.80, 0.28)
	_thermal_steam.emitting = false
	_thermal_steam.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_thermal_steam.add_to_group("fpv_visible")
	_weapon_pivot.add_child(_thermal_steam)


static func _disable_fpv_hand_shadows(root_node: Node) -> void:
	if not is_instance_valid(root_node):
		return
	for child_raw: Variant in root_node.find_children("*", "GeometryInstance3D", true, false):
		if is_instance_valid(child_raw) and child_raw is GeometryInstance3D:
			(child_raw as GeometryInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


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
	for child_raw: Variant in _sidearm.find_children("*", "MeshInstance3D", true, false):
		if is_instance_valid(child_raw) and child_raw is MeshInstance3D:
			(child_raw as MeshInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


## Magnetically slings the stowed DC-15S diagonally across the upper backplate when using the DC-17.
func _setup_back_sling(cfg: Dictionary) -> void:
	if not ResourceLoader.exists(BLASTER_PATH) or visual_root == null:
		return
	var ps := load(BLASTER_PATH) as PackedScene
	if ps == null:
		return
	var sling := Node3D.new()
	sling.name = "BackRifleSling"
	# Model space (glTF): +Z forward, -Z back, +X left, +Y up. Lay rifle flat against upper backplate,
	# stock over right shoulder (-X, +Y), barrel angled down-left (+X, -Y).
	var bx := Vector3(0.0, 0.0, 1.0)
	var bz := Vector3(-0.58, 0.815, 0.0).normalized()
	var by := bz.cross(bx).normalized()
	var desired := Transform3D(Basis(bx, by, bz).orthonormalized(), Vector3(-0.02, 1.38, -0.205))
	var bone_name := ""
	if skeleton != null:
		for candidate in ["Spine2", "Spine1", "Spine"]:
			if skeleton.find_bone(candidate) >= 0:
				bone_name = candidate
				break
	if bone_name != "":
		var attach := BoneAttachment3D.new()
		attach.name = "BackSlingAttachment"
		attach.bone_name = bone_name
		skeleton.add_child(attach)
		attach.add_child(sling)
		_back_sling_root = attach
		var bone_rest := skeleton.get_bone_global_rest(skeleton.find_bone(bone_name))
		var skel_from_visual := skeleton.global_transform.affine_inverse() * visual_root.global_transform
		sling.transform = bone_rest.affine_inverse() * skel_from_visual * desired
	else:
		visual_root.add_child(sling)
		_back_sling_root = sling
		sling.transform = desired
	var align := Node3D.new()
	align.name = "DC15SBackAlign"
	sling.add_child(align)
	var stowed := ps.instantiate() as Node3D
	if stowed == null:
		return
	stowed.name = "DC15SStowed"
	align.add_child(stowed)
	_apply_weapon_alignment(align, cfg, DC15S_LENGTH_M)
	for child_raw: Variant in stowed.find_children("*", "MeshInstance3D", true, false):
		if is_instance_valid(child_raw) and child_raw is MeshInstance3D:
			(child_raw as MeshInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_back_sling_root.visible = false
	_refresh_back_sling_clearance()


func _setup_character_ik_modifier() -> void:
	if skeleton == null or not is_instance_valid(skeleton):
		return
	var existing := skeleton.get_node_or_null("CharacterIKModifier") as CharacterIKModifier
	if existing != null:
		_ik_mod = existing
		_ik_mod.setup(self)
		return
	var ikm := CharacterIKModifier.new()
	ikm.name = "CharacterIKModifier"
	ikm.setup(self)
	skeleton.add_child(ikm)
	_ik_mod = ikm


func _setup_hit_reaction_modifier() -> void:
	if skeleton == null or not is_instance_valid(skeleton):
		return
	var hmod := HitReactionModifier.new()
	hmod.name = "HitReactionModifier"
	skeleton.add_child(hmod)
	_hit_react_mod = hmod


func _setup_pistol_stance_modifier() -> void:
	if skeleton == null or not is_instance_valid(skeleton):
		return
	var mod := PistolStanceModifier.new()
	mod.name = "PistolStanceModifier"
	mod.on_modified = Callable(self, "_on_pistol_pose_modified")
	skeleton.add_child(mod)
	_pistol_pose_mod = mod


func _on_pistol_pose_modified() -> void:
	if _weapon_pivot != null and is_instance_valid(_weapon_pivot) and not is_dead and not is_ragdoll_active():
		_update_weapon_pose(get_process_delta_time(), true)


func _apply_active_weapon_visuals() -> void:
	var pistol := is_using_pistol()
	if _rifle_align != null and is_instance_valid(_rifle_align):
		_rifle_align.visible = not pistol
	if _pistol_align != null and is_instance_valid(_pistol_align):
		_pistol_align.visible = pistol
	var show_stowed := (perf_lod_tier == 0)
	if _holster_root != null and is_instance_valid(_holster_root):
		_holster_root.visible = show_stowed and not pistol
	if _back_sling_root != null and is_instance_valid(_back_sling_root):
		_back_sling_root.visible = show_stowed and pistol
	var m_pos := _pistol_muzzle_local if pistol else _rifle_muzzle_local
	var l_pos := _pistol_light_local if pistol else _rifle_light_local
	if _muzzle != null and is_instance_valid(_muzzle):
		_muzzle.position = m_pos
	if _muzzle_flash != null and is_instance_valid(_muzzle_flash):
		_muzzle_flash.position = m_pos
	if _flashlight != null and is_instance_valid(_flashlight):
		_flashlight.position = l_pos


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
	_weapon_swap_t = maxf(_weapon_swap_t - delta, 0.0)
	_roll_cd = maxf(_roll_cd - delta, 0.0)
	_hop_cd = maxf(_hop_cd - delta, 0.0)
	_slide_cd = maxf(_slide_cd - delta, 0.0)
	_grenade_cd = maxf(_grenade_cd - delta, 0.0)
	_scan_cd = maxf(_scan_cd - delta, 0.0)
	_comm_cd = maxf(_comm_cd - delta, 0.0)
	_pain_sfx_cd = maxf(_pain_sfx_cd - delta, 0.0)
	_panic_stumble_t = maxf(_panic_stumble_t - delta, 0.0)
	if is_ragdoll_active() and _hit_react_mod != null and is_instance_valid(_hit_react_mod) and _hit_react_mod.is_reacting():
		_hit_react_mod.reset_reaction()
	_crosshair_bloom = maxf(_crosshair_bloom - BLOOM_DECAY_PER_SEC * delta, 0.0)
	_blind_fire_t = maxf(_blind_fire_t - delta, 0.0)
	_land_recover_t = maxf(_land_recover_t - delta, 0.0)
	if _roll_charges < ROLL_MAX_CHARGES:
		_roll_recharge_t += delta
		while _roll_recharge_t >= ROLL_RECHARGE_SEC and _roll_charges < ROLL_MAX_CHARGES:
			_roll_recharge_t -= ROLL_RECHARGE_SEC
			_roll_charges += 1
		if _roll_charges >= ROLL_MAX_CHARGES:
			_roll_recharge_t = 0.0
	_tick_trooper_hp_regen(delta)
	_tick_weapon_heat(delta)
	_ai_move_age += delta
	if not is_on_floor():
		_air_time += delta
	if not _has_local_input():
		_read_ai_intent()
	_update_aim_target()
	if not _has_local_input():
		aim_direction_override = _aim_dir
	if is_force_grabbed and not is_dead and not _force_crush_active:
		_tick_force_grab_panic_fire(delta)
	# Knockback / stagger / Force grip / ragdoll interrupts kinematic actions so the base state machine owns the body.
	if is_force_grabbed or is_force_held or is_thrown() or stun_timer > 0.0 or is_ragdoll_active():
		_interrupt_actions()
	_tick_division_cover_hud_and_c2c(delta)
	_tick_grenade_aim_preview(delta)
	_tick_v1310_trooper_visuals(delta)


func _tick_v1310_trooper_visuals(delta: float) -> void:
	# v1.31.0 P3: Smooth functional ADS Rangefinder flip-down on L2/aim!
	var want_rf := 1.0 if ((is_aiming or _ai_aiming) and not is_dead and not is_rolling and not is_force_grabbed) else 0.0
	_ads_rf_blend = move_toward(_ads_rf_blend, want_rf, delta * 8.5)
	if skeleton != null and is_instance_valid(skeleton):
		CloneAppearance.set_rangefinder_ads_angle(skeleton, _ads_rf_blend)
	# v1.31.0 P3: Real-time GPU Clone Kama Cloth physics (with live leg capsules & exterior wind)
	if perf_lod_tier == 0 and skeleton != null and is_instance_valid(skeleton):
		_kama_cloth_time += delta
		var v_inv := visual_root.global_basis.orthonormalized().transposed() if (visual_root != null and is_instance_valid(visual_root)) else Basis.IDENTITY
		var loc_vel := v_inv * velocity
		var wind_world := Vector3(1.8, 0.15, -1.2) if global_position.z >= 38.0 else Vector3(0.25, 0.0, 0.15)
		var loc_wind := v_inv * wind_world
		var spin_f := clampf(1.0 if is_rolling else (0.55 if is_sliding else 0.0), 0.0, 1.0)
		CloneAppearance.update_kama_cloth(skeleton, loc_vel, loc_wind, _kama_cloth_time, spin_f, _armor_wetness, _armor_soot)
	# v1.31.0 P1 + v2.0.0: Bone-locked armor scorch craters, armor hit rim flash & Coruscant rain/soot weathering.
	var skel_ready: bool = skeleton != null and is_instance_valid(skeleton) and skeleton.is_inside_tree()
	var model_ready: bool = _model_node != null and is_instance_valid(_model_node) and _model_node.is_inside_tree()
	if not _armor_scorches.is_empty():
		for si in range(_armor_scorches.size() - 1, -1, -1):
			var sd: Dictionary = _armor_scorches[si]
			var next_age: float = float(sd.get("age", 0.0)) + delta
			if next_age >= 45.0:
				_armor_scorches.remove_at(si)
				continue
			sd["age"] = next_age
			var b_idx: int = int(sd.get("bone_idx", -1))
			if b_idx >= 0 and skel_ready and model_ready and b_idx < skeleton.get_bone_count():
				var b_loc: Vector3 = sd.get("bone_local", Vector3.ZERO) as Vector3
				var world_p: Vector3 = (skeleton.global_transform * skeleton.get_bone_global_pose(b_idx)) * b_loc
				sd["pos"] = _model_node.to_local(world_p)
		if model_ready:
			CloneAppearance.update_live_weathering(_model_node, _armor_wetness, _armor_soot, _armor_scorches)
	if _armor_hit_rim_flash > 0.001:
		_armor_hit_rim_flash = move_toward(_armor_hit_rim_flash, 0.0, delta * 3.8)
		_update_armor_hit_rim_shader(false)
	_weather_tick_accum -= delta
	if _weather_tick_accum <= 0.0 and model_ready:
		_weather_tick_accum = 0.18
		var in_rain := global_position.z >= 38.0
		var on_water := AudioManager.has_method("detect_floor_surface") and str(AudioManager.call("detect_floor_surface", global_position)) == "water"
		var want_wet := 0.92 if (in_rain or on_water) else 0.0
		_armor_wetness = move_toward(_armor_wetness, want_wet, (0.52 if want_wet > _armor_wetness else 0.05) * 0.18)
		var want_soot := 0.0
		if not GameConfig.is_sandbox_mode():
			var lvl := get_tree().get_first_node_in_group("temple_level")
			var esc := float(lvl.call("get_siege_escalation")) if (lvl != null and lvl.has_method("get_siege_escalation")) else 0.20
			want_soot = clampf(esc * 0.55, 0.0, 0.65)
		_armor_soot = move_toward(_armor_soot, want_soot, 0.03 * 0.18)
		CloneAppearance.update_live_weathering(_model_node, _armor_wetness, _armor_soot, _armor_scorches)
		_update_armor_hit_rim_shader(false)
	# v1.31.0 N4: Full-Body 1st-Person Armor Shader Clip + Exterior Rain Visor Condensation Overlay
	var fpv_desktop := is_first_person and _has_local_input() and vr_rig == null and not is_dead
	if _model_node != null and is_instance_valid(_model_node):
		var cam_pos := camera_rig.get_camera_position() if (camera_rig != null and is_instance_valid(camera_rig)) else get_aim_origin()
		var cam_fwd := camera_rig.get_flat_forward() if (camera_rig != null and is_instance_valid(camera_rig)) else get_facing_direction()
		CloneAppearance.set_fpv_body_clip(_model_node, fpv_desktop, cam_pos, cam_fwd, skeleton)
	_update_fpv_visor_rain(delta, fpv_desktop)
	# N4 landing weapon inertia spring
	var spring_f := -95.0 * _fpv_land_bob - 14.0 * _fpv_land_vel
	_fpv_land_vel += spring_f * delta
	_fpv_land_bob = clampf(_fpv_land_bob + _fpv_land_vel * delta, -0.055, 0.025)


## v2.0.0: Bone-locked blaster/saber scorch craters anchored onto live Skeleton3D armor bones
## so craters track animated/ragdolled plastoid plates cleanly without sliding.
func record_armor_scorch(world_hit_pos: Vector3) -> void:
	if _model_node == null or not is_instance_valid(_model_node) or world_hit_pos == Vector3.ZERO:
		return
	var local_p: Vector3 = _model_node.to_local(world_hit_pos) if _model_node.is_inside_tree() else (world_hit_pos - global_position)
	var best_bone_idx: int = -1
	var best_bone_local: Vector3 = Vector3.ZERO
	if skeleton != null and is_instance_valid(skeleton) and skeleton.is_inside_tree():
		var best_d2: float = 999.0
		var skel_xf: Transform3D = skeleton.global_transform
		for bname in ARMOR_SCORCH_BONES:
			var bi: int = skeleton.find_bone(str(bname))
			if bi < 0:
				continue
			var b_world_xf: Transform3D = skel_xf * skeleton.get_bone_global_pose(bi)
			var d2: float = b_world_xf.origin.distance_squared_to(world_hit_pos)
			if d2 < best_d2:
				best_d2 = d2
				best_bone_idx = bi
				best_bone_local = b_world_xf.affine_inverse() * world_hit_pos
	_armor_scorches.push_front({
		"pos": local_p,
		"bone_idx": best_bone_idx,
		"bone_local": best_bone_local,
		"age": 0.0,
	})
	if _armor_scorches.size() > 3:
		_armor_scorches.resize(3)
	_armor_scorch_total += 1
	CloneAppearance.update_live_weathering(_model_node, _armor_wetness, _armor_soot, _armor_scorches)


## Drives hit_rim_flash, hit_rim_color & armor_damage_ratio on this Trooper's modular armor shader surfaces.
func _update_armor_hit_rim_shader(force_unique: bool) -> void:
	if _model_node == null or not is_instance_valid(_model_node):
		return
	var max_a: float = float(get("max_armor")) if ("max_armor" in self) else TROOPER_MAX_ARMOR
	var cur_a: float = float(get("armor")) if ("armor" in self) else max_a
	var dmg_ratio: float = clampf(1.0 - (cur_a / maxf(max_a, 1.0)), 0.0, 1.0) if max_a > 0.01 else 0.0
	var need_unique: bool = force_unique or _armor_hit_rim_flash > 0.01 or dmg_ratio > 0.02
	var stack: Array = [_model_node]
	while not stack.is_empty():
		var raw_n: Variant = stack.pop_back()
		if not is_instance_valid(raw_n) or not (raw_n is Node):
			continue
		var n := raw_n as Node
		if n is BoneAttachment3D:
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
			if sm == null or sm.shader == null or not sm.shader.resource_path.ends_with("clone_modular_armor.gdshader"):
				continue
			var meta_k: String = "o66_unique_weather_mat_%d" % s
			if need_unique and not mi.has_meta(meta_k):
				sm = sm.duplicate() as ShaderMaterial
				mi.set_surface_override_material(s, sm)
				mi.set_meta(meta_k, true)
			if not mi.has_meta(meta_k):
				continue
			sm.set_shader_parameter("hit_rim_flash", clampf(_armor_hit_rim_flash, 0.0, 1.0))
			sm.set_shader_parameter("hit_rim_color", _armor_hit_rim_color)
			sm.set_shader_parameter("armor_damage_ratio", dmg_ratio)


func get_live_weathering() -> Dictionary:
	return {
		"wetness": _armor_wetness,
		"soot": _armor_soot,
		"scorch_slots": _armor_scorches.size(),
		"scorch_total": _armor_scorch_total,
		"rangefinder_ads": _ads_rf_blend,
		"visor_rain": _visor_rain_amount,
	}


func trigger_squad_signal(signal_kind: String) -> void:
	if _ik_mod != null and is_instance_valid(_ik_mod) and not is_dead:
		_ik_mod.trigger_squad_signal(signal_kind)


func _update_fpv_visor_rain(delta: float, fpv_desktop: bool) -> void:
	var want_rain := 0.58 if (fpv_desktop and global_position.z >= 38.0) else 0.0
	_visor_rain_amount = move_toward(_visor_rain_amount, want_rain, delta * (0.45 if want_rain > _visor_rain_amount else 0.22))
	if DisplayServer.get_name() == "headless":
		return
	if _visor_rain_amount > 0.01 and _visor_rain_layer == null and is_inside_tree():
		_visor_rain_layer = CanvasLayer.new()
		_visor_rain_layer.name = "FPVVisorRainCondensation"
		_visor_rain_layer.layer = 2
		var rect := ColorRect.new()
		rect.set_anchors_preset(Control.PRESET_FULL_RECT)
		rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
		var sh := Shader.new()
		sh.code = """
shader_type canvas_item;
uniform float rain_amount : hint_range(0.0, 1.0) = 0.0;
float hash21(vec2 p) {
	p = fract(p * vec2(123.34, 456.21));
	p += dot(p, p + 45.32);
	return fract(p.x * p.y);
}
void fragment() {
	vec2 d = (UV - vec2(0.5)) * vec2(1.05, 1.0);
	float edge = smoothstep(0.36, 0.68, length(d));
	vec2 grid = UV * vec2(26.0, 14.0) + vec2(0.0, -TIME * 0.45);
	vec2 id = floor(grid);
	vec2 gv = fract(grid) - 0.5;
	float h = hash21(id);
	float drop = smoothstep(0.24, 0.04, length(gv * vec2(1.0, 0.55) + vec2(0.0, sin(TIME * 1.4 + h * 6.28) * 0.14))) * step(0.62, h);
	float alpha = clamp((edge * 0.14 + drop * edge * 0.34) * rain_amount, 0.0, 0.42);
	COLOR = vec4(0.66, 0.80, 0.94, alpha);
}
"""
		_visor_rain_mat = ShaderMaterial.new()
		_visor_rain_mat.shader = sh
		rect.material = _visor_rain_mat
		_visor_rain_layer.add_child(rect)
		add_child(_visor_rain_layer)
	if _visor_rain_layer != null and is_instance_valid(_visor_rain_layer):
		_visor_rain_layer.visible = _visor_rain_amount > 0.01
		if _visor_rain_mat != null:
			_visor_rain_mat.set_shader_parameter("rain_amount", _visor_rain_amount)


func _physics_tick(delta: float) -> void:
	if climb_vault.is_active():
		if _vault_yaw_active:
			_vault_yaw_elapsed += delta
			var u := clampf(_vault_yaw_elapsed / VAULT_YAW_BLEND_SEC, 0.0, 1.0)
			rotation.y = lerp_angle(_vault_yaw_start, _vault_yaw_target, u)
			if u >= 1.0:
				_vault_yaw_active = false
		if climb_vault.step(self, delta):
			velocity = Vector3.ZERO # step() already placed the body on the arc.
		return
	if is_rolling:
		_tick_roll(delta)
	elif is_sliding:
		_tick_slide(delta)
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
		if is_first_person and _has_local_input():
			_fpv_land_vel -= lerpf(0.08, 0.24, impact_t) * 6.5
		var land_db := -20.0 if (is_first_person and _has_local_input()) else -14.0
		if AudioManager.has_method("play_trooper_footstep_layered"):
			AudioManager.play_trooper_footstep_layered(global_position, "", true, is_player_controlled and _has_local_input())
		else:
			AudioManager.play_footstep("trooper", global_position, land_db)
	if on_floor:
		_air_time = 0.0
	_was_on_floor = on_floor
	if is_rolling and _roll_t >= ROLL_DURATION:
		_end_roll()
	if is_sliding and _slide_t >= SLIDE_DURATION:
		_end_slide()
	_update_animation()
	_update_character_ik(delta)
	_update_footsteps(delta)


func _update_character_ik(delta: float) -> void:
	if _ik_mod == null or not is_instance_valid(_ik_mod):
		return
	var suppressed := is_dead or is_ragdoll_active() or is_rolling or is_sliding or is_force_grabbed or is_force_held \
		or (vr_rig != null and is_instance_valid(vr_rig)) or (is_first_person and _has_local_input())
	var yaw_rate := wrapf(rotation.y - _ik_prev_yaw, -PI, PI) / maxf(delta, 0.004)
	_ik_prev_yaw = rotation.y
	var h_vel := Vector3(velocity.x, 0.0, velocity.z)
	var hs := h_vel.length()
	var fwd := get_facing_direction()
	var right := fwd.cross(Vector3.UP).normalized()
	var strafe_v := h_vel.dot(right)
	var fwd_v := h_vel.dot(fwd)
	var lean_roll := clampf(yaw_rate * 0.045 + strafe_v * 0.018, -0.15, 0.15) * clampf(hs / 3.5, 0.0, 1.0)
	var is_c2c_hunch: bool = (cover_system != null and cover_system.is_c2c_dashing) or _remote_cover_dashing
	var lean_pitch: float = 0.24 if is_c2c_hunch else (clampf(fwd_v * 0.016, -0.07, 0.11) if is_sprinting else 0.0)
	var aim_pitch := 0.0
	if not suppressed and (is_aiming or _ai_aiming or _fire_cd > 0.0 or _grenade_aiming):
		aim_pitch = clampf(asin(clampf(-_aim_dir.y, -0.58, 0.58)), -0.52, 0.52)
	var has_look := not suppressed and (is_aiming or _ai_aiming or _grenade_aiming or _aim_point.distance_squared_to(global_position) > 2.0)
	_ik_mod.update_ik_inputs(_aim_point, has_look, aim_pitch, lean_roll, lean_pitch, is_on_floor(), suppressed, perf_lod_tier)
	var combat_int := 0.85 if (_fire_cd > 0.0 or is_aiming or _ai_aiming or _grenade_aiming) else (0.55 if (is_sprinting or is_c2c_hunch) else 0.0)
	_ik_mod.update_locomotion_dynamics(velocity, fwd, is_on_floor(), delta, combat_int)
	var is_remote_cov: bool = not is_locally_simulated() and in_cover
	var cover_hugging: bool = false
	var cover_side: float = 1.0
	var cover_low: bool = true
	if is_remote_cov:
		cover_hugging = not _remote_cover_dashing and _remote_cover_peek == "none"
		cover_side = -1.0 if _remote_cover_peek == "left_peek" else 1.0
		cover_low = not _remote_cover_high
	else:
		var approaching_now: bool = bool(_cover_res.get("approaching", false)) or bool(_cover_res.get("c2c_dashing", false))
		cover_hugging = in_cover and not approaching_now and not (cover_system != null and cover_system.is_peeking())
		cover_side = cover_system.last_lateral_sign if cover_system != null else 1.0
		cover_low = str(_cover_res.get("type", "low")) == "low"
	_ik_mod.update_cover_brace(cover_hugging, cover_side, cover_low)
	_ik_mod.update_wounded_state(health / maxf(max_health, 1.0))


func get_ik_modifier() -> CharacterIKModifier:
	return _ik_mod


func _on_damaged(amount: float, attacker: Node, hit_pos: Vector3, knockback: Vector3) -> void:
	if hit_pos.length_squared() > 0.001:
		record_armor_scorch(hit_pos)
	_hp_regen_delay = TROOPER_HP_REGEN_DELAY
	armor_regen_delay = maxf(armor_regen_delay, _get_armor_regen_delay())
	_armor_regen_delay = armor_regen_delay
	var hit_kind_last: String = str(get("last_hit_kind")) if ("last_hit_kind" in self) else ""
	if hit_kind_last == "armor_break":
		_armor_hit_rim_flash = 1.0
		_armor_hit_rim_color = Color(0.86, 0.97, 1.0)
	elif hit_kind_last == "armor":
		_armor_hit_rim_flash = maxf(_armor_hit_rim_flash, 0.80)
		_armor_hit_rim_color = Color(0.38, 0.84, 1.0)
	else:
		_armor_hit_rim_flash = maxf(_armor_hit_rim_flash, 0.44)
		_armor_hit_rim_color = Color(1.0, 0.44, 0.24)
	_update_armor_hit_rim_shader(true)
	var kb_mag := knockback.length()
	var ctx_kind := _last_hit_ctx_kind if not _last_hit_ctx_kind.is_empty() else ("heavy" if kb_mag >= 5.5 else ("light" if kb_mag >= 2.6 else "blaster"))
	if _hit_react_mod != null and is_instance_valid(_hit_react_mod) and not is_ragdoll_active():
		_hit_react_mod.apply_hit_impulse(self, hit_pos, knockback, _last_hit_slash_dir, ctx_kind, amount)
	var strong_hit := ctx_kind in ["light", "combo_finisher", "heavy", "stab", "melee"] or kb_mag >= 3.0
	var heavy_stagger := ctx_kind in ["heavy", "combo_finisher", "melee", "stab", "force"] or kb_mag >= 4.5 or stagger_tier >= StaggerTier.HEAVY
	# v2.2.0 A4: Additive directional flinches on light hits; full-body stagger_front/back on heavy hits & Force knocks!
	if not is_ragdoll_active() and not is_force_grabbed and not is_force_held:
		var dir_name := _hit_react_direction_name(attacker, hit_pos, knockback)
		if heavy_stagger:
			var stag_clip := "trooper_stagger_back" if dir_name == "back" else "trooper_stagger_front"
			_last_hit_anim_played = play_first_available(PackedStringArray([stag_clip, "trooper_stagger_front"]), 0.08, true)
		else:
			var flinch_clip := "trooper_hit_react_" + dir_name
			if has_anim(flinch_clip) and has_animation_tree():
				play_additive_anim(flinch_clip, 0.95, 0.14)
				_last_hit_anim_played = flinch_clip
			elif kb_mag > 0.5:
				_last_hit_anim_played = play_first_available(PackedStringArray(["trooper_stagger_front", flinch_clip]), 0.06, true)
	if strong_hit:
		_ai_windup_active = false
		_want_fire = false
		if cover_system != null and cover_system.in_cover:
			cover_system.exit_cover("hit")
		if is_on_floor() and kb_mag >= 3.2 and VfxManager.has_method("spawn_stagger_dust"):
			VfxManager.spawn_stagger_dust(global_position, knockback)
	# Layered visceral audio: plastoid armor crack + Episode III helmet-vocoder pain grunt!
	var sfx_pos := hit_pos if hit_pos.length_squared() > 0.001 else get_chest_position()
	if strong_hit or ctx_kind in ["headshot", "deflect"]:
		var armor_db := -1.2 if ctx_kind in ["heavy", "combo_finisher", "melee"] else -3.0
		AudioManager.play_3d("armor_impact", sfx_pos, armor_db, 0.07)
	elif amount >= 10.0:
		AudioManager.play_3d("armor_impact", sfx_pos, -7.5, 0.08)
	if _pain_sfx_cd <= 0.0 and (strong_hit or amount >= 22.0 or ctx_kind == "headshot"):
		_pain_sfx_cd = 0.36
		var pain_db := -2.5 if ctx_kind in ["heavy", "combo_finisher", "stab"] else -4.2
		AudioManager.play_3d("clone_pain", global_position + Vector3.UP * EYE_HEIGHT, pain_db, 0.06)
	# First-person / local player hit camera jolt so taking a heavy melee/saber blow feels weighty!
	if _has_local_input() and camera_rig != null and strong_hit:
		camera_rig.add_shake(0.36 if ctx_kind in ["heavy", "combo_finisher"] else 0.22)
	if NetworkManager.is_authority():
		BattleDirectorScript.report_event("damage", global_position)
		if not is_player_controlled:
			var ai := get_node_or_null("TrooperAI")
			if ai != null and ai.has_method("on_damaged"):
				ai.call("on_damaged", attacker)


func get_hit_reaction_modifier() -> HitReactionModifier:
	return _hit_react_mod


func _get_armor_regen_rate() -> float:
	return TROOPER_ARMOR_REGEN_RATE * (1.45 if (cover_system != null and cover_system.in_cover) else 1.0)


func _get_armor_regen_delay() -> float:
	return TROOPER_ARMOR_REGEN_DELAY


func _tick_trooper_hp_regen(delta: float) -> void:
	if is_dead or infinite_health or not NetworkManager.is_authority():
		return
	if _hp_regen_delay > 0.0:
		_hp_regen_delay = maxf(0.0, _hp_regen_delay - delta)
		return
	if health < max_health and health > 0.0:
		var prev := health
		health = minf(max_health, health + TROOPER_HP_REGEN_RATE * delta)
		if health > prev + 0.001:
			health_changed.emit(health, max_health)
			if is_equal_approx(health, max_health) or int(health) != int(prev):
				_net_push_health()


func _on_death(killer: Node) -> void:
	super(killer)
	if _hit_react_mod != null and is_instance_valid(_hit_react_mod):
		_hit_react_mod.reset_reaction()
	var sfx_pos := _last_hit_pos if _last_hit_pos.length_squared() > 0.001 else get_chest_position()
	AudioManager.play_3d("armor_impact", sfx_pos, -1.5, 0.07)
	AudioManager.play_3d("clone_death", global_position + Vector3.UP * EYE_HEIGHT, -2.8, 0.06)
	_interrupt_actions()
	_cancel_grenade_aim()
	if _cover_hud_3d != null and is_instance_valid(_cover_hud_3d):
		_cover_hud_3d.hide_all()
	set_flashlight(false, false)
	_set_aiming(false)
	_want_fire = false
	_init_weapon_heat_states()
	_roll_charges = ROLL_MAX_CHARGES
	_roll_recharge_t = 0.0
	_grenade_cd = 0.0
	_scan_cd = 0.0
	_crosshair_bloom = 0.0
	_hp_regen_delay = 0.0
	_overheat_anim_blend = 0.0
	_vent_slap_t = 0.0
	_vent_jam_t = 0.0
	_overheat_steam_cd = 0.0
	if _fpv_hands_root != null and is_instance_valid(_fpv_hands_root):
		_fpv_hands_root.visible = false
	if _thermal_glow != null and is_instance_valid(_thermal_glow):
		_thermal_glow.visible = false
		_thermal_glow.light_energy = 0.0


func _on_force_state_changed() -> void:
	super()
	if is_force_grabbed or is_force_held:
		_interrupt_actions()
	if is_force_grabbed:
		_grab_panic_burst_cd = randf_range(0.25, 0.50)
		_grab_panic_shots_left = 0
		_grab_panic_shot_cd = 0.0


func _tick_force_grab_panic_fire(delta: float) -> void:
	if _force_crush_active:
		_grab_panic_shots_left = 0
		return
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
	var chest_o := get_chest_position()
	var w_p := get_world_3d()
	if w_p != null and w_p.direct_space_state != null and chest_o.distance_squared_to(origin) > 0.0025:
		var wq_p := PhysicsRayQueryParameters3D.create(chest_o, origin, LAYER_WORLD, [get_rid()])
		wq_p.collide_with_areas = false
		wq_p.collide_with_bodies = true
		wq_p.hit_from_inside = true
		wq_p.hit_back_faces = true
		var whit_p := w_p.direct_space_state.intersect_ray(wq_p)
		if not whit_p.is_empty():
			return false
	var dir := _apply_spread(raw_dir, 7.5)
	_spawn_bolt(origin, dir)
	# Force Unleashed physical recoil torque whips and spins the levitating trooper.
	var lever := origin - get_chest_position()
	var recoil := -dir
	var phys_torque := lever.cross(recoil)
	var yaw_sign := 1.0 if phys_torque.y >= 0.0 else -1.0
	var spin_kick := phys_torque * 10.0 + Vector3(randf_range(-1.8, 1.8), yaw_sign * 3.8, randf_range(-1.5, 1.5))
	add_force_spin_impulse(spin_kick, recoil * 1.65)
	_fire_cd = DC17_FIRE_INTERVAL if is_using_pistol() else FIRE_INTERVAL
	_kick = 1.0
	_kick_vel = 6.5
	_muzzle_flash_t = 0.08
	if _muzzle_flash_mesh != null and is_instance_valid(_muzzle_flash_mesh):
		_muzzle_flash_mesh.rotation.z = randf() * TAU
	_grab_panic_shots_fired += 1
	_trigger_additive_fire_recoil(is_using_pistol())
	AudioManager.play_3d("blaster_dc17" if is_using_pistol() else "blaster_dc15s", origin, -3.0)
	VfxManager.spawn_spark_burst(origin, MUZZLE_FLASH_COLOR, 4)
	if VfxManager.has_method("spawn_muzzle_smoke"):
		VfxManager.call("spawn_muzzle_smoke", origin, dir, 0.35)
	weapon_fired.emit(origin, dir)
	return true


func get_hud_state() -> Dictionary:
	var s := super()
	s["flashlight_on"] = flashlight_on
	s["in_cover"] = is_in_cover()
	s["cover_type"] = cover_system.cover_type if cover_system != null else "none"
	s["peek"] = cover_system.peek_state if cover_system != null else "none"
	s["cover_dashing"] = cover_system != null and cover_system.is_c2c_dashing
	s["aiming"] = is_aiming
	s["grenade_aiming"] = _grenade_aiming
	s["first_person"] = is_first_person
	s["rolling"] = is_rolling
	s["sliding"] = is_sliding
	s["climbing"] = climb_vault != null and climb_vault.is_active()
	s["climb_action"] = climb_vault.get_action_type() if climb_vault != null else "none"
	s["meleeing"] = _melee_t > 0.0
	s["crouching"] = is_crouching
	s["active_weapon"] = active_weapon
	s["using_pistol"] = is_using_pistol()
	s["armor"] = float(get("armor")) if ("armor" in self) else TROOPER_MAX_ARMOR
	s["max_armor"] = float(get("max_armor")) if ("max_armor" in self) else TROOPER_MAX_ARMOR
	s["armor_cracked"] = bool(get("armor_cracked")) if ("armor_cracked" in self) else false
	s["suppression"] = float(get("suppression")) if ("suppression" in self) else 0.0
	var hs := get_weapon_heat_state()
	s["weapon_heat"] = float(hs["heat"])
	s["weapon_overheated"] = bool(hs["overheated"])
	s["weapon_overheat_progress"] = float(hs["overheat_progress"])
	s["weapon_super_cool_ratio"] = float(hs["super_cool_ratio"])
	s["weapon_cool_failed"] = bool(hs["cool_failed"])
	return s


func set_perf_lod_tier(tier: int) -> void:
	var target_tier := 0 if is_player_controlled else clampi(tier, 0, 2)
	if target_tier == perf_lod_tier:
		return
	perf_lod_tier = target_tier
	var pistol := is_using_pistol()
	if _holster_root != null and is_instance_valid(_holster_root):
		_holster_root.visible = (target_tier == 0 and not pistol)
	if _back_sling_root != null and is_instance_valid(_back_sling_root):
		_back_sling_root.visible = (target_tier == 0 and pistol)
	if anim_player != null and is_instance_valid(anim_player):
		if target_tier == 0:
			anim_player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_IDLE
			_lod_anim_accum = 0.0
		else:
			anim_player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
			_lod_anim_accum = 0.0
	var bias := 1.0 if target_tier == 0 else (0.65 if target_tier == 1 else 0.45)
	if _model_node != null and is_instance_valid(_model_node):
		for child_raw: Variant in _model_node.find_children("*", "MeshInstance3D", true, false):
			if is_instance_valid(child_raw) and child_raw is MeshInstance3D:
				(child_raw as MeshInstance3D).lod_bias = bias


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
	else:
		if anim_player != null and is_instance_valid(anim_player) and anim_player.callback_mode_process == AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL:
			anim_player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_IDLE
			_lod_anim_accum = 0.0
	# Always sync the top-level weapon pivot every frame (never leave rifles floating behind LOD Clones!).
	_update_weapon_pose(delta)
	# Crisp 2nd-order bolt-cycle recoil spring (replaces flat linear decay).
	var dt_k: float = minf(delta, 0.04)
	if absf(_kick) > 0.0005 or absf(_kick_vel) > 0.005:
		var k_acc: float = -190.0 * _kick - 21.0 * _kick_vel
		_kick_vel += k_acc * dt_k
		_kick = clampf(_kick + _kick_vel * dt_k, -0.10, 1.25)
	else:
		_kick = 0.0
		_kick_vel = 0.0
	if _muzzle_flash != null:
		_muzzle_flash_t = maxf(_muzzle_flash_t - delta, 0.0)
		var show_windup := _ai_windup_active and _muzzle_flash_t <= 0.0 and not is_dead and not is_player_controlled
		if _muzzle_flash_t > 0.0:
			_muzzle_flash.visible = true
			var k := clampf(_muzzle_flash_t / 0.08, 0.0, 1.0)
			_muzzle_flash.light_energy = 5.2 * k
			if _muzzle_flash_mesh != null and is_instance_valid(_muzzle_flash_mesh):
				var fm_vis := _muzzle_flash_t > 0.005
				_muzzle_flash_mesh.visible = fm_vis
				if fm_vis:
					var fk := clampf(_muzzle_flash_t / 0.05, 0.0, 1.0)
					var w_sc: float = 0.72 if is_using_pistol() else 1.0
					_muzzle_flash_mesh.scale = Vector3((0.72 + 0.58 * fk) * w_sc, (0.72 + 0.58 * fk) * w_sc, (0.65 + 0.70 * fk) * w_sc)
					if _muzzle_flash_mat != null:
						_muzzle_flash_mat.set_shader_parameter("intensity", fk * 1.15)
						_muzzle_flash_mat.set_shader_parameter("tint_color", Color(0.32, 0.78, 1.0))
		elif show_windup:
			# Subtle cyan barrel-tip power-up telegraph while a Clone aims/winds up before firing.
			var wk := clampf(_ai_windup_progress, 0.15, 1.0)
			_muzzle_flash.visible = true
			_muzzle_flash.light_energy = 0.72 * wk
			if _muzzle_flash_mesh != null and is_instance_valid(_muzzle_flash_mesh):
				_muzzle_flash_mesh.visible = true
				var sc_w := lerpf(0.22, 0.40, wk)
				_muzzle_flash_mesh.scale = Vector3(sc_w, sc_w, sc_w * 0.75)
				if _muzzle_flash_mat != null:
					_muzzle_flash_mat.set_shader_parameter("intensity", lerpf(0.22, 0.52, wk))
					_muzzle_flash_mat.set_shader_parameter("tint_color", Color(0.28, 0.80, 1.0))
		else:
			_muzzle_flash.visible = false
			_muzzle_flash.light_energy = 0.0
			if _muzzle_flash_mesh != null and is_instance_valid(_muzzle_flash_mesh):
				_muzzle_flash_mesh.visible = false
				if _muzzle_flash_mat != null:
					_muzzle_flash_mat.set_shader_parameter("intensity", 0.0)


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
		_cover_hold_down = false
		_cancel_grenade_aim()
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

	# Division L3-while-ADS / in-cover shoulder swap (instead of toggling sprint while aiming/in cover).
	if Input.is_action_just_pressed("sprint_toggle"):
		if (is_aiming or (cover_system != null and cover_system.in_cover)) and camera_rig != null and is_instance_valid(camera_rig) and not is_first_person:
			camera_rig.swap_shoulder()
			AudioManager.play_3d("weapon_swap", get_chest_position(), -13.0, 0.05, 0.74)
		else:
			_crouch_toggle = false
			is_sprinting = not is_sprinting
	var aim_pressed: bool = Input.is_action_pressed("trooper_aim")
	if _grenade_aiming and Input.is_action_just_pressed("trooper_aim"):
		_cancel_grenade_aim()
	if cover_system != null and cover_system.is_c2c_dashing and Input.is_action_just_pressed("trooper_aim"):
		cover_system.cancel_cover_to_cover("aim")
	_set_aiming(aim_pressed and not _grenade_aiming)
	_want_fire = Input.is_action_pressed("trooper_shoot") and not _grenade_aiming
	if _want_fire and cover_system.in_cover and not cover_system.is_c2c_dashing:
		_blind_fire_t = 0.35

	# Division Cover-to-Cover input wiring: honors `trooper_cover_move` rebinding & `GameConfig.cover_move_mode`
	# ("hold_vault" / "hold" vs "dedicated" / "tap").
	var c2c_mode: String = str(GameConfig.get("cover_move_mode")).strip_edges().to_lower() if ("cover_move_mode" in GameConfig) else "hold_vault"
	var dedicated_c2c_only: bool = (c2c_mode == "dedicated")
	var tap_c2c_mode: bool = (c2c_mode == "tap")
	var cover_just_pressed: bool = Input.is_action_just_pressed("trooper_cover")
	var vault_just_pressed: bool = Input.is_action_just_pressed("trooper_vault_climb")
	var cover_move_just_pressed: bool = InputMap.has_action("trooper_cover_move") and Input.is_action_just_pressed("trooper_cover_move")
	var cover_move_is_distinct: bool = cover_move_just_pressed and not vault_just_pressed and not cover_just_pressed

	if cover_move_is_distinct:
		if cover_system != null and cover_system.is_c2c_dashing:
			cover_system.cancel_cover_to_cover("toggle")
			_cover_hold_down = false
		elif cover_system != null and cover_system.in_cover:
			if not bool(_c2c_candidate.get("valid", false)):
				_refresh_c2c_candidate()
			if bool(_c2c_candidate.get("valid", false)):
				if dedicated_c2c_only or tap_c2c_mode:
					_cancel_grenade_aim()
					cover_system.start_cover_to_cover(self, _c2c_candidate)
				else:
					_cover_hold_down = true
					_cover_hold_t = 0.0
					_cover_hold_consumed = false
					_cover_hold_source = "cover_move"
	if cover_just_pressed:
		if cover_system != null and cover_system.is_c2c_dashing:
			cover_system.cancel_cover_to_cover("toggle")
			_cover_hold_down = false
		elif cover_system != null and cover_system.in_cover:
			if not dedicated_c2c_only and bool(_c2c_candidate.get("valid", false)):
				if tap_c2c_mode:
					_cancel_grenade_aim()
					cover_system.start_cover_to_cover(self, _c2c_candidate)
				else:
					_cover_hold_down = true
					_cover_hold_t = 0.0
					_cover_hold_consumed = false
					_cover_hold_source = "cover"
			elif not try_interact_nearest_blast_door():
				toggle_cover()
		else:
			if not try_interact_nearest_blast_door():
				toggle_cover()
	if vault_just_pressed:
		if cover_system != null and cover_system.is_c2c_dashing:
			cover_system.cancel_cover_to_cover("vault")
			_cover_hold_down = false
		elif cover_system != null and cover_system.in_cover and bool(_c2c_candidate.get("valid", false)) and (not dedicated_c2c_only or cover_move_just_pressed):
			if tap_c2c_mode:
				_cancel_grenade_aim()
				cover_system.start_cover_to_cover(self, _c2c_candidate)
			else:
				_cover_hold_down = true
				_cover_hold_t = 0.0
				_cover_hold_consumed = false
				_cover_hold_source = "vault"
		else:
			vault_or_climb(_move_world if _move_world.length() > 0.3 else Vector3.ZERO)
	if _cover_hold_down:
		var hold_action: String = "trooper_cover_move" if _cover_hold_source == "cover_move" else ("trooper_cover" if _cover_hold_source == "cover" else "trooper_vault_climb")
		if cover_system == null or not cover_system.in_cover or cover_system.is_c2c_dashing:
			_cover_hold_down = false
		else:
			_cover_hold_t += delta
			if not _cover_hold_consumed and _cover_hold_t >= COVER_HOLD_C2C_SEC:
				if not bool(_c2c_candidate.get("valid", false)):
					_refresh_c2c_candidate()
				if bool(_c2c_candidate.get("valid", false)):
					_cover_hold_consumed = true
					_cancel_grenade_aim()
					if cover_system.start_cover_to_cover(self, _c2c_candidate):
						_cover_hold_down = false
			if _cover_hold_down and not Input.is_action_pressed(hold_action):
				_cover_hold_down = false
				if not _cover_hold_consumed:
					if _cover_hold_source == "cover":
						if not try_interact_nearest_blast_door():
							toggle_cover()
					elif _cover_hold_source == "vault":
						vault_or_climb(_move_world if _move_world.length() > 0.3 else Vector3.ZERO)
	if Input.is_action_just_pressed("trooper_crouch_kb"):
		var hs_slide := Vector2(velocity.x, velocity.z).length()
		if is_sprinting and is_on_floor() and hs_slide >= SLIDE_MIN_SPRINT_SPEED and not is_sliding and not is_rolling:
			start_slide(_move_world)
		else:
			toggle_crouch()
	if Input.is_action_just_pressed("trooper_cool_flush"):
		try_cooling_flush()
	if Input.is_action_just_pressed("trooper_melee"):
		_cancel_grenade_aim()
		# Battlefront II (2017) PS4 muscle memory: Square triggers Active Cooling while overheated;
		# Keyboard F remains melee bash while R handles cooling flush.
		if is_weapon_overheated() and not Input.is_physical_key_pressed(KEY_F):
			try_cooling_flush()
		else:
			start_melee()
	if Input.is_action_just_pressed("trooper_flashlight"):
		toggle_flashlight()
	if Input.is_action_just_pressed("trooper_toggle_fpv"):
		toggle_first_person()
	if Input.is_action_just_pressed("trooper_swap_weapon"):
		_cancel_grenade_aim()
		toggle_weapon()
	elif Input.is_action_just_pressed("trooper_select_rifle"):
		_cancel_grenade_aim()
		equip_weapon(WEAPON_RIFLE)
	elif Input.is_action_just_pressed("trooper_select_pistol"):
		_cancel_grenade_aim()
		equip_weapon(WEAPON_PISTOL)
	# Division Hold-to-Aim / Release-to-Throw 3D Parabolic Grenade Arc.
	if InputMap.has_action("trooper_grenade"):
		if Input.is_action_just_pressed("trooper_grenade"):
			if not _grenade_aiming:
				_start_grenade_aim()
		elif _grenade_aiming and not Input.is_action_pressed("trooper_grenade"):
			_release_grenade_aim()
	if InputMap.has_action("trooper_scan_dart") and Input.is_action_just_pressed("trooper_scan_dart"):
		trigger_scan_pulse()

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
				_cancel_grenade_aim()
				start_roll(_move_world)


func _read_ai_intent() -> void:
	_want_fire = false
	if _ai_move_age > 0.3:
		_ai_move = Vector3.ZERO
	_move_world = _ai_move
	# Fix AI evade/retreat speed penalty: evading/bounding troopers stand out of crouch so they move briskly!
	if _ai_sprint and not _ai_aiming and _ai_move.length() > 0.3:
		_crouch_toggle = false
	is_sprinting = _ai_sprint and _ai_move.length() > 0.3 and not _ai_aiming and not _ai_windup_active and not _crouch_toggle
	_set_aiming((_ai_aiming or _ai_windup_active) and _ai_has_aim)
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
	if _has_local_input() and GameConfig.auto_sprint_enabled and _move_world.length() >= 0.78 and not is_aiming and not _want_fire and not is_crouching and _melee_t <= 0.0:
		is_sprinting = true
	if is_sprinting and (_move_world.length() < 0.2 or is_aiming or _want_fire or _melee_t > 0.0):
		is_sprinting = false
	var speed := WALK_SPEED
	if is_crouching:
		speed = CROUCH_SPEED
	elif is_aiming:
		speed = DC17_AIM_SPEED if is_using_pistol() else AIM_SPEED
	elif is_sprinting:
		speed = SPRINT_SPEED
	if _melee_t > 0.0:
		speed *= 0.25
	if _land_recover_t > 0.0:
		speed *= 0.5
	# Armored infantry backpedal slower only while actively aiming/FPV-backpedaling (never hobble un-aimed AI evade/retreat!).
	if _move_world.length_squared() > 0.04 and (is_aiming or _ai_aiming or (is_first_person and _has_local_input())):
		var ref_fwd := Vector3(_aim_dir.x, 0.0, _aim_dir.z) if (is_aiming or _ai_aiming) else get_facing_direction()
		if ref_fwd.length_squared() > 0.001 and _move_world.normalized().dot(ref_fwd.normalized()) < -0.35:
			speed *= BACKPEDAL_SPEED_MULT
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
	if vr_rig != null and is_instance_valid(vr_rig) and "xr_camera" in vr_rig:
		var xcam_raw: Variant = vr_rig.get("xr_camera")
		if is_instance_valid(xcam_raw) and xcam_raw is Node3D:
			var xcam := xcam_raw as Node3D
			if xcam.is_inside_tree():
				var hf := Vector3(-xcam.global_basis.z.x, 0.0, -xcam.global_basis.z.z)
				if hf.length_squared() > 0.001:
					face = hf.normalized()
					turn_rate = 10.0
	elif is_first_person and _has_local_input():
		face = _view_flat_forward()
		turn_rate = 18.0
	elif is_aiming or _want_fire or (_ai_has_aim and (_ai_aiming or _move_world.length() < 0.2)):
		face = _aim_dir
		turn_rate = AIM_TURN_RATE
	face_direction(face, delta, turn_rate)


func _tick_cover(delta: float) -> void:
	var view_fwd := -cover_system.cover_normal
	if _has_local_input() and camera_rig != null:
		view_fwd = -camera_rig.get_camera_basis().z
	var aiming_now := (is_aiming or _blind_fire_t > 0.0) and not _grenade_aiming
	var move_world_arg: Vector3 = _move_world if _has_local_input() else Vector3.ZERO
	var res := cover_system.update_cover(self, _move_input, aiming_now, delta, view_fwd, move_world_arg)
	if not bool(res.get("active", false)):
		_cover_res = {}
		_tick_locomotion(delta)
		return
	_cover_res = res
	var v: Vector3 = res["velocity"]
	velocity.x = v.x
	velocity.z = v.z
	apply_gravity(delta)
	var is_dashing_now: bool = bool(res.get("c2c_dashing", false))
	var is_approaching_now: bool = bool(res.get("approaching", false))
	var sliding_in_now: bool = bool(res.get("c2c_sliding", false)) or bool(res.get("sliding_in", false))
	if sliding_in_now and not _c2c_was_sliding:
		VfxManager.spawn_spark_burst(global_position + Vector3.UP * 0.06, DUST_COLOR, 9, Vector3.UP, 40.0)
		if _has_local_input() and camera_rig != null and is_instance_valid(camera_rig) and camera_rig.has_method("add_landing_dip"):
			camera_rig.call("add_landing_dip", 0.09)
	_c2c_was_sliding = sliding_in_now
	var face: Vector3 = res["face_dir"]
	if str(res["peek"]) != "none" or _grenade_aiming:
		face = _aim_dir
	elif (is_dashing_now or is_approaching_now) and v.length_squared() > 0.04:
		face = v.normalized()
	face_direction(face, delta, AIM_TURN_RATE if is_dashing_now else TURN_RATE)
	if _has_local_input() and vr_rig == null and not XRManager.is_vr_active() and camera_rig != null and is_instance_valid(camera_rig) and camera_rig.has_method("set_cover_framing"):
		_updating_cover_camera_framing = true
		if is_dashing_now:
			camera_rig.call("set_cover_framing", false, "none", "none", 0.0, camera_rig.get_shoulder_side())
		else:
			var pref_side: float = float(res.get("preferred_shoulder_side", cover_system.preferred_shoulder_side))
			camera_rig.call("set_cover_framing", true, str(res.get("type", "low")), str(res.get("peek", "none")), float(res.get("peek_blend", 0.0)), pref_side)
		_updating_cover_camera_framing = false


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
	_cancel_grenade_aim()
	_cover_hold_down = false
	if cover_system != null and cover_system.in_cover:
		if cover_system.is_c2c_dashing:
			cover_system.cancel_cover_to_cover("interrupted")
		cover_system.exit_cover("interrupted")
	if climb_vault != null and climb_vault.is_active():
		climb_vault.cancel(self)
	if is_rolling:
		_end_roll()
	if is_sliding:
		_end_slide(false)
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
	var was_in_cover: bool = cover_system != null and cover_system.in_cover
	if was_in_cover:
		fwd = -cover_system.cover_normal # Vault over low cover straight from the cover lock.
	if fwd.length_squared() < 0.0001:
		fwd = _move_world if _move_world.length() > 0.3 else get_facing_direction()
	var fwd_n: Vector3 = fwd.normalized()
	if was_in_cover:
		# Probe BEFORE exiting cover: if the cover face is unvaultable, stay safely locked in cover!
		var probe_info: Dictionary = climb_vault.probe(self, fwd_n)
		if str(probe_info.get("type", "none")) == "none":
			return "none"
		cover_system.exit_cover("vault")
	_vault_preserved_sprint = is_sprinting
	var can_hop := _hop_cd <= 0.0 and not was_in_cover
	var res := climb_vault.try_start(self, fwd_n, can_hop)
	if res == "none" and can_hop and velocity.y > 0.5:
		_hop_cd = HOP_COOLDOWN
		_play_synced(["trooper_jump", "trooper_hop"], 0.5)
	return res


func start_roll(dir: Vector3) -> bool:
	if not can_act() or is_rolling or _roll_cd > 0.0 or _roll_charges <= 0 or climb_vault.is_active() or _melee_t > 0.0:
		return false
	if not is_on_floor():
		return false
	_cancel_grenade_aim()
	if cover_system.in_cover:
		if cover_system.is_c2c_dashing:
			cover_system.cancel_cover_to_cover("roll")
		cover_system.exit_cover("roll")
	var d := Vector3(dir.x, 0.0, dir.z)
	if d.length_squared() < 0.01:
		d = get_facing_direction()
	_roll_dir = d.normalized()
	_roll_charges = maxi(0, _roll_charges - 1)
	is_rolling = true
	is_sprinting = false
	_roll_t = 0.0
	_roll_midpoint_done = false
	# Authentic 0.28 s combat-roll i-frames (enables clean evasion of Fallen Order crimson unblockables!).
	invulnerable_timer = maxf(invulnerable_timer, ROLL_IFRAMES_SEC)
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
	_roll_cd = ROLL_CHAIN_RECOVERY if _roll_charges > 0 else ROLL_RECOVERY
	velocity.x *= 0.35
	velocity.z *= 0.35
	_current_anim = ""
	_update_capsule()
	if not is_dead:
		_update_animation()


## Battlefront II / AAA Tactical Crouch-Slide into cover while sprinting (full freedom to aim & fire).
func start_slide(dir: Vector3 = Vector3.ZERO) -> bool:
	if not can_act() or is_sliding or is_rolling or _slide_cd > 0.0 or climb_vault.is_active() or _melee_t > 0.0:
		return false
	if not is_on_floor():
		return false
	_cancel_grenade_aim()
	if cover_system.in_cover:
		cover_system.exit_cover("slide")
	var d := Vector3(dir.x, 0.0, dir.z)
	if d.length_squared() < 0.01:
		var hvel := Vector3(velocity.x, 0.0, velocity.z)
		d = hvel if hvel.length_squared() > 0.04 else get_facing_direction()
	_slide_dir = d.normalized()
	is_sliding = true
	is_sprinting = false
	_crouch_toggle = true
	_slide_t = 0.0
	_slide_dust_accum = 0.0
	_update_capsule()
	if _has_local_input() and camera_rig != null:
		if camera_rig.has_method("add_landing_dip"):
			camera_rig.call("add_landing_dip", 0.16)
		if camera_rig.has_method("add_fov_punch"):
			camera_rig.call("add_fov_punch", 2.6)
	AudioManager.play_3d("dodge_roll", global_position + Vector3.UP * 0.25, -6.0, 0.05, 0.78)
	VfxManager.spawn_spark_burst(global_position + Vector3.UP * 0.06, DUST_COLOR, 10, Vector3.UP, 42.0)
	return true


func _tick_slide(delta: float) -> void:
	_slide_t += delta
	_slide_dust_accum += delta
	var k := clampf(_slide_t / SLIDE_DURATION, 0.0, 1.0)
	var ease_out := 1.0 - pow(1.0 - k, 2.2)
	var spd := lerpf(SLIDE_START_SPEED, SLIDE_END_SPEED, ease_out)
	velocity.x = _slide_dir.x * spd
	velocity.z = _slide_dir.z * spd
	apply_gravity(delta)
	face_direction(_aim_dir if (is_aiming or _want_fire) else _slide_dir, delta, AIM_TURN_RATE)
	if _slide_dust_accum >= 0.12 and is_on_floor():
		_slide_dust_accum = 0.0
		VfxManager.spawn_spark_burst(global_position + Vector3.UP * 0.05, DUST_COLOR, 4, Vector3.UP, 30.0)
	_update_capsule()


func _end_slide(keep_crouch: bool = true) -> void:
	is_sliding = false
	_slide_t = 0.0
	_slide_cd = SLIDE_COOLDOWN
	_crouch_toggle = keep_crouch
	_update_capsule()


## Battlefront II (2017) Tactical Abilities: Thermal Detonator (G/4) & Recon Scan Pulse (X/3)
func _compute_grenade_launch(custom_dir: Vector3 = Vector3.ZERO) -> Dictionary:
	var throw_dir: Vector3 = custom_dir.normalized() if custom_dir.length_squared() > 0.0001 else _aim_dir
	if throw_dir.length_squared() < 0.0001:
		throw_dir = get_facing_direction()
	var right_v: Vector3 = throw_dir.cross(Vector3.UP)
	if right_v.length_squared() < 0.0001:
		right_v = global_basis.x
	else:
		right_v = right_v.normalized()
	var side_sign: float = camera_rig.get_shoulder_side() if (_has_local_input() and camera_rig != null and is_instance_valid(camera_rig) and camera_rig.has_method("get_shoulder_side")) else 1.0
	var origin: Vector3 = get_aim_origin() + throw_dir * 0.52 + right_v * (0.22 * side_sign) + Vector3.UP * 0.08
	var launch_vel: Vector3 = (throw_dir + Vector3.UP * 0.26).normalized() * GRENADE_THROW_SPEED + velocity * 0.25
	return {"origin": origin, "vel": launch_vel}


func _spawn_detonator_with_velocity(origin: Vector3, launch_vel: Vector3) -> ThermalDetonator:
	if not is_inside_tree():
		return null
	var parent: Node = get_tree().current_scene
	if parent == null or not parent.is_inside_tree():
		parent = get_parent()
	var safe_vel: Vector3 = launch_vel.limit_length(24.0)
	var det: ThermalDetonator = ThermalDetonator.create(parent, origin, safe_vel, self, team, false)
	_grenade_cd = GRENADE_COOLDOWN_SEC
	AudioManager.play_3d("thermal_detonator_throw", origin, -3.5, 0.05)
	if _comm_cd <= 0.0:
		_comm_cd = 2.6
		_play_trooper_comm("grenade", origin)
	if _net_online() and is_locally_simulated():
		rpc("_rpc_spawn_remote_detonator", origin, safe_vel)
	grenade_thrown.emit(det)
	return det


func throw_thermal_detonator(custom_dir: Vector3 = Vector3.ZERO) -> ThermalDetonator:
	if not can_act() or _grenade_cd > 0.0 or not is_inside_tree():
		return null
	var launch: Dictionary = _compute_grenade_launch(custom_dir)
	return _spawn_detonator_with_velocity(launch["origin"] as Vector3, launch["vel"] as Vector3)


func _start_grenade_aim() -> bool:
	var c2c_dashing: bool = cover_system != null and cover_system.is_c2c_dashing
	if not can_act() or _grenade_cd > 0.0 or is_rolling or is_sliding or c2c_dashing or climb_vault.is_active() or _melee_t > 0.0 or not is_inside_tree():
		return false
	_grenade_aiming = true
	is_sprinting = false
	_want_fire = false
	_set_aiming(false)
	if _cover_hud_3d != null and is_instance_valid(_cover_hud_3d):
		_cover_hud_3d.hide_all()
	var launch: Dictionary = _compute_grenade_launch()
	_grenade_aim_origin = launch["origin"] as Vector3
	_grenade_aim_vel = launch["vel"] as Vector3
	ThermalDetonator.play_pin_pull(_grenade_aim_origin)
	_ensure_grenade_arc_visuals()
	return true


func _release_grenade_aim() -> ThermalDetonator:
	if not _grenade_aiming:
		return null
	var origin: Vector3 = _grenade_aim_origin
	var vel: Vector3 = _grenade_aim_vel
	_cancel_grenade_aim()
	if not can_act() or _grenade_cd > 0.0 or not is_inside_tree():
		return null
	if origin == Vector3.ZERO or vel.length_squared() < 0.1:
		var launch: Dictionary = _compute_grenade_launch()
		origin = launch["origin"] as Vector3
		vel = launch["vel"] as Vector3
	return _spawn_detonator_with_velocity(origin, vel)


func _cancel_grenade_aim() -> void:
	_grenade_aiming = false
	_grenade_preview_enemy_count = 0
	if _grenade_arc_root != null and is_instance_valid(_grenade_arc_root):
		_grenade_arc_root.visible = false
	if _grenade_arc_mesh != null:
		_grenade_arc_mesh.clear_surfaces()


func _ensure_grenade_arc_visuals() -> void:
	if DisplayServer.get_name() == "headless" or vr_rig != null or XRManager.is_vr_active():
		return
	if _grenade_arc_root != null and is_instance_valid(_grenade_arc_root):
		return
	_grenade_arc_root = Node3D.new()
	_grenade_arc_root.name = "GrenadeArcPreview3D"
	_grenade_arc_root.top_level = true
	_grenade_arc_root.visible = false
	add_child(_grenade_arc_root)

	_grenade_arc_mesh = ImmediateMesh.new()
	_grenade_arc_mat = ShaderMaterial.new()
	_grenade_arc_mat.shader = _get_grenade_arc_shader()
	_grenade_arc_mat.set_shader_parameter("arc_color", Color(1.0, 0.56, 0.14, 0.90))
	_grenade_arc_mat.set_shader_parameter("arc_length", 8.0)

	_grenade_arc_inst = MeshInstance3D.new()
	_grenade_arc_inst.name = "GrenadeArcRibbon"
	_grenade_arc_inst.add_to_group("vfx_no_overlay")
	_grenade_arc_inst.mesh = _grenade_arc_mesh
	_grenade_arc_inst.material_override = _grenade_arc_mat
	_grenade_arc_inst.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_grenade_arc_root.add_child(_grenade_arc_inst)

	_grenade_ring_inst = MeshInstance3D.new()
	_grenade_ring_inst.name = "GrenadeBlastPreviewRing"
	_grenade_ring_inst.add_to_group("vfx_no_overlay")
	_grenade_ring_inst.mesh = _get_blast_ring_quad()
	_grenade_ring_inst.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var ring_sh: Shader = _get_blast_ring_shader()
	if ring_sh != null:
		_grenade_ring_mat = ShaderMaterial.new()
		_grenade_ring_mat.shader = ring_sh
		_grenade_ring_mat.set_shader_parameter("fuse_progress", 0.45)
		_grenade_ring_mat.set_shader_parameter("ring_color", Color(1.0, 0.56, 0.14, 0.86))
		_grenade_ring_mat.set_shader_parameter("inner_alpha", 0.11)
		_grenade_ring_mat.set_shader_parameter("pulse_rate", 2.4)
		_grenade_ring_inst.material_override = _grenade_ring_mat
	else:
		_grenade_ring_fallback_mat = StandardMaterial3D.new()
		_grenade_ring_fallback_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_grenade_ring_fallback_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		_grenade_ring_fallback_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
		_grenade_ring_fallback_mat.albedo_color = Color(1.0, 0.56, 0.14, 0.32)
		_grenade_ring_inst.material_override = _grenade_ring_fallback_mat
	_grenade_arc_root.add_child(_grenade_ring_inst)


func _tick_grenade_aim_preview(_delta: float) -> void:
	if not _grenade_aiming:
		return
	var c2c_dashing: bool = cover_system != null and cover_system.is_c2c_dashing
	if not can_act() or _grenade_cd > 0.0 or is_rolling or is_sliding or c2c_dashing or climb_vault.is_active() or _melee_t > 0.0 or not _has_local_input():
		_cancel_grenade_aim()
		return
	var launch: Dictionary = _compute_grenade_launch()
	_grenade_aim_origin = launch["origin"] as Vector3
	_grenade_aim_vel = launch["vel"] as Vector3
	var w3d := get_world_3d()
	if w3d == null or w3d.direct_space_state == null:
		return
	var sim: Dictionary = ThermalDetonator.simulate_trajectory(
		w3d.direct_space_state,
		_grenade_aim_origin,
		_grenade_aim_vel,
		[get_rid()],
		ThermalDetonator.FUSE_DURATION,
		0.04
	)
	var pts: PackedVector3Array = sim.get("points", PackedVector3Array()) as PackedVector3Array
	var land_pos: Vector3 = sim.get("landing_pos", _grenade_aim_origin) as Vector3
	var land_n: Vector3 = sim.get("landing_normal", Vector3.UP) as Vector3
	if land_n.length_squared() < 0.0001:
		land_n = Vector3.UP
	else:
		land_n = land_n.normalized()

	# Count living enemy targets inside lethal ThermalDetonator.BLAST_RADIUS so the arc shifts amber -> crimson.
	var enemy_count: int = 0
	var r_sq: float = ThermalDetonator.BLAST_RADIUS * ThermalDetonator.BLAST_RADIUS
	if is_inside_tree():
		for raw_n: Variant in get_tree().get_nodes_in_group("character"):
			if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
				continue
			var ch := raw_n as CharacterBase
			if ch.is_dead or ch.team == team:
				continue
			if ch.get_chest_position().distance_squared_to(land_pos) <= r_sq:
				enemy_count += 1
	_grenade_preview_enemy_count = enemy_count

	if _grenade_arc_root == null or not is_instance_valid(_grenade_arc_root):
		return
	if pts.size() < 2:
		_grenade_arc_root.visible = false
		return
	_grenade_arc_root.visible = true
	var hot_col: Color = Color(1.0, 0.22, 0.08, 0.94) if enemy_count > 0 else Color(1.0, 0.56, 0.14, 0.88)
	# Rebuild dotted 3D parabolic ribbon facing camera / perpendicular to arc tangent.
	_grenade_arc_mesh.clear_surfaces()
	var total_len: float = 0.0
	var cam_pos: Vector3 = camera_rig.get_camera_position() if (camera_rig != null and is_instance_valid(camera_rig)) else get_aim_origin()
	var half_w: float = 0.036
	_grenade_arc_mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLE_STRIP)
	for i in range(pts.size()):
		var p: Vector3 = pts[i]
		if i > 0:
			total_len += pts[i - 1].distance_to(p)
		var tang: Vector3
		if i == 0:
			tang = (pts[1] - p).normalized()
		elif i == pts.size() - 1:
			tang = (p - pts[i - 1]).normalized()
		else:
			tang = (pts[i + 1] - pts[i - 1]).normalized()
		var to_cam: Vector3 = (cam_pos - p).normalized()
		var side: Vector3 = tang.cross(to_cam)
		if side.length_squared() < 0.0001:
			side = tang.cross(Vector3.UP)
		if side.length_squared() < 0.0001:
			side = Vector3.RIGHT
		side = side.normalized() * half_w
		var v_coord: float = float(i) / maxf(float(pts.size() - 1), 1.0)
		_grenade_arc_mesh.surface_set_uv(Vector2(0.0, v_coord))
		_grenade_arc_mesh.surface_add_vertex(p - side)
		_grenade_arc_mesh.surface_set_uv(Vector2(1.0, v_coord))
		_grenade_arc_mesh.surface_add_vertex(p + side)
	_grenade_arc_mesh.surface_end()
	if _grenade_arc_mat != null:
		_grenade_arc_mat.set_shader_parameter("arc_color", hot_col)
		_grenade_arc_mat.set_shader_parameter("arc_length", clampf(total_len, 1.0, 28.0))
	if _grenade_ring_inst != null and is_instance_valid(_grenade_ring_inst):
		var ref_fwd: Vector3 = Vector3.FORWARD if absf(land_n.dot(Vector3.FORWARD)) < 0.94 else Vector3.RIGHT
		var rx: Vector3 = ref_fwd.cross(land_n).normalized()
		var rz: Vector3 = land_n.cross(rx).normalized()
		var ring_basis: Basis = Basis(rx, land_n, rz) * Basis(Vector3.RIGHT, -PI * 0.5)
		_grenade_ring_inst.global_transform = Transform3D(ring_basis.orthonormalized(), land_pos + land_n * 0.04)
		if _grenade_ring_mat != null:
			_grenade_ring_mat.set_shader_parameter("ring_color", hot_col)
			_grenade_ring_mat.set_shader_parameter("fuse_progress", 0.45)
			_grenade_ring_mat.set_shader_parameter("inner_alpha", 0.16 if enemy_count > 0 else 0.10)
			_grenade_ring_mat.set_shader_parameter("pulse_rate", 4.2 if enemy_count > 0 else 2.2)
		elif _grenade_ring_fallback_mat != null:
			_grenade_ring_fallback_mat.albedo_color = Color(hot_col.r, hot_col.g, hot_col.b, 0.34)


func _refresh_c2c_candidate() -> void:
	if cover_system == null or not cover_system.in_cover or camera_rig == null or not is_instance_valid(camera_rig):
		_c2c_candidate = {}
		_c2c_candidate_path = PackedVector3Array()
		return
	var cam_origin: Vector3 = camera_rig.get_camera_position()
	var cam_dir: Vector3 = camera_rig.get_aim_ray_direction()
	_c2c_candidate = cover_system.probe_cover_to_cover(self, cam_origin, cam_dir, 2.8, 15.5)
	if bool(_c2c_candidate.get("valid", false)):
		_c2c_candidate_path = cover_system.compute_c2c_path(self, _c2c_candidate)
	else:
		_c2c_candidate_path = PackedVector3Array()


func _tick_division_cover_hud_and_c2c(delta: float) -> void:
	if not _has_local_input() or vr_rig != null or XRManager.is_vr_active():
		if _cover_hud_3d != null and is_instance_valid(_cover_hud_3d):
			_cover_hud_3d.hide_all()
		_c2c_candidate = {}
		return
	_ensure_cover_hud_3d()
	if _cover_hud_3d == null or not is_instance_valid(_cover_hud_3d):
		return
	var hide_hud: bool = is_dead or is_rolling or is_sliding or _melee_t > 0.0 or _grenade_aiming \
		or (climb_vault != null and climb_vault.is_active()) or is_aiming or GameConfig.gameplay_input_blocked
	if hide_hud:
		_cover_hud_3d.hide_all()
		if not (cover_system != null and cover_system.in_cover):
			_c2c_candidate = {}
		return
	if cover_system != null and cover_system.is_c2c_dashing:
		_cover_hud_3d.update_near_cover(false, Vector3.ZERO, Vector3.FORWARD, "none", delta)
		var dest_info: Dictionary = cover_system.c2c_dest_info
		if not dest_info.is_empty():
			var d_pt: Vector3 = dest_info.get("pos", dest_info.get("point", Vector3.ZERO)) as Vector3
			var d_n: Vector3 = dest_info.get("normal", Vector3.FORWARD) as Vector3
			var d_t: String = str(dest_info.get("cover_type", dest_info.get("type", "low")))
			_cover_hud_3d.update_c2c_path(true, global_position, d_pt, d_n, 1.0, delta, d_t, cover_system.c2c_path)
		return
	if cover_system != null and cover_system.in_cover:
		_cover_hud_3d.update_near_cover(false, Vector3.ZERO, Vector3.FORWARD, "none", delta)
		_c2c_probe_accum -= delta
		if _c2c_probe_accum <= 0.0 or _cover_hold_down:
			_c2c_probe_accum = 0.06
			_refresh_c2c_candidate()
		if bool(_c2c_candidate.get("valid", false)):
			var d_pt2: Vector3 = _c2c_candidate.get("pos", _c2c_candidate.get("point", Vector3.ZERO)) as Vector3
			var d_n2: Vector3 = _c2c_candidate.get("normal", Vector3.FORWARD) as Vector3
			var d_t2: String = str(_c2c_candidate.get("cover_type", _c2c_candidate.get("type", "low")))
			var hold_ratio: float = clampf(_cover_hold_t / COVER_HOLD_C2C_SEC, 0.0, 1.0) if _cover_hold_down else 0.0
			_cover_hud_3d.update_c2c_path(true, global_position, d_pt2, d_n2, hold_ratio, delta, d_t2, _c2c_candidate_path)
		else:
			_cover_hud_3d.update_c2c_path(false, global_position, Vector3.ZERO, Vector3.FORWARD, 0.0, delta)
	else:
		_c2c_candidate = {}
		_c2c_candidate_path = PackedVector3Array()
		_cover_hud_3d.update_c2c_path(false, global_position, Vector3.ZERO, Vector3.FORWARD, 0.0, delta)
		_near_cover_probe_accum -= delta
		if _near_cover_probe_accum <= 0.0 and cover_system != null:
			_near_cover_probe_accum = 0.08
			_near_cover_preview = cover_system.probe_cover(self, _view_flat_forward())
		_cover_hud_3d.update_near_cover_from_info(_near_cover_preview, delta)


## VRAF physical VR palm throw: launches Thermal Detonator from exact hand pose with 1:1 arm velocity + ENet RPC!
func throw_thermal_detonator_physical(origin: Vector3, launch_vel: Vector3) -> ThermalDetonator:
	if not can_act() or _grenade_cd > 0.0 or not is_inside_tree():
		return null
	var parent: Node = get_tree().current_scene
	if parent == null or not parent.is_inside_tree():
		parent = get_parent()
	var safe_vel := launch_vel.limit_length(24.0)
	var det := ThermalDetonator.create(parent, origin, safe_vel, self, team, false)
	_grenade_cd = GRENADE_COOLDOWN_SEC
	AudioManager.play_3d("thermal_detonator_throw", origin, -3.5, 0.05)
	if _comm_cd <= 0.0:
		_comm_cd = 2.6
		_play_trooper_comm("grenade", origin)
	if _net_online() and is_locally_simulated():
		rpc("_rpc_spawn_remote_detonator", origin, safe_vel)
	grenade_thrown.emit(det)
	return det


@rpc("any_peer", "call_remote", "reliable")
func _rpc_spawn_remote_detonator(origin: Vector3, launch_vel: Vector3) -> void:
	if multiplayer.get_remote_sender_id() != get_simulation_peer_id() or not is_inside_tree():
		return
	var parent: Node = get_tree().current_scene
	if parent == null or not parent.is_inside_tree():
		parent = get_parent()
	ThermalDetonator.create(parent, origin, launch_vel, self, team, true)
	AudioManager.play_3d("thermal_detonator_throw", origin, -3.5, 0.05)


func trigger_scan_pulse() -> int:
	if not can_act() or _scan_cd > 0.0 or not is_inside_tree():
		return 0
	var origin := get_chest_position()
	_scan_cd = SCAN_PULSE_COOLDOWN_SEC
	if VfxManager.has_method("spawn_scan_pulse_ring"):
		VfxManager.call("spawn_scan_pulse_ring", origin, SCAN_PULSE_RADIUS)
	AudioManager.play_3d("scan_dart_ping", origin, -2.5, 0.04)
	var revealed := 0
	var r_sq := SCAN_PULSE_RADIUS * SCAN_PULSE_RADIUS
	for raw_n: Variant in get_tree().get_nodes_in_group("jedi"):
		if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
			continue
		var j := raw_n as CharacterBase
		if j.is_dead or j.team == team:
			continue
		if j.global_position.distance_squared_to(origin) <= r_sq:
			if VfxManager.has_method("apply_scan_reveal"):
				VfxManager.call("apply_scan_reveal", j, SCAN_PULSE_DURATION)
			revealed += 1
	if _net_online() and is_locally_simulated():
		rpc("_rpc_trigger_remote_scan_pulse", origin)
	scan_pulse_triggered.emit(revealed)
	return revealed


@rpc("any_peer", "call_remote", "reliable")
func _rpc_trigger_remote_scan_pulse(origin: Vector3) -> void:
	if multiplayer.get_remote_sender_id() != get_simulation_peer_id() or not is_inside_tree():
		return
	if VfxManager.has_method("spawn_scan_pulse_ring"):
		VfxManager.call("spawn_scan_pulse_ring", origin, SCAN_PULSE_RADIUS)
	AudioManager.play_3d("scan_dart_ping", origin, -2.5, 0.04)


## Called by BlasterBolt & ThermalDetonator on hitting an enemy (typed Division shatter / BF2 hitmarker & HUD).
func notify_hit_feedback(hit_kind: String, is_headshot: bool = false, is_kill: bool = false, _hit_pos: Vector3 = Vector3.ZERO) -> void:
	var resolved_kind: String = hit_kind if not hit_kind.is_empty() else ("headshot" if is_headshot else "flesh")
	var hs: bool = is_headshot or resolved_kind == "headshot"
	if _net_online() and multiplayer.is_server() and is_player_controlled and peer_id > 1 and is_inside_tree():
		rpc_id(peer_id, "_rpc_hit_feedback", resolved_kind, hs, is_kill)
		return
	_apply_local_hit_confirmed(hs, is_kill, resolved_kind)


func notify_hit_confirmed(is_headshot: bool, is_kill: bool, _hit_pos: Vector3 = Vector3.ZERO, hit_kind: String = "") -> void:
	var resolved_kind: String = hit_kind if not hit_kind.is_empty() else ("headshot" if is_headshot else "flesh")
	if _net_online() and multiplayer.is_server() and is_player_controlled and peer_id > 1 and is_inside_tree():
		rpc_id(peer_id, "_rpc_hit_feedback", resolved_kind, is_headshot, is_kill)
		return
	_apply_local_hit_confirmed(is_headshot, is_kill, resolved_kind)


@rpc("authority", "call_remote", "unreliable")
func _rpc_hit_confirmed(is_headshot: bool, is_kill: bool) -> void:
	_apply_local_hit_confirmed(is_headshot, is_kill, "headshot" if is_headshot else "flesh")


@rpc("authority", "call_remote", "unreliable")
func _rpc_hit_feedback(hit_kind: String, is_headshot: bool, is_kill: bool) -> void:
	_apply_local_hit_confirmed(is_headshot, is_kill, hit_kind)


func _apply_local_hit_confirmed(is_headshot: bool, is_kill: bool, hit_kind: String = "flesh") -> void:
	var norm_kind: String = hit_kind.strip_edges().to_lower()
	if norm_kind.is_empty():
		norm_kind = "headshot" if is_headshot else "flesh"
	last_confirmed_hit_kind = norm_kind
	hit_feedback.emit(norm_kind, is_headshot, is_kill)
	# Never emit hit_confirmed on blocked/parried shots, and avoid overwriting typed hit_feedback when connected.
	if norm_kind != "guard_block" and norm_kind != "parry" and hit_feedback.get_connections().is_empty():
		hit_confirmed.emit(is_headshot, is_kill)
	if _has_local_input():
		if norm_kind == "guard_block":
			# Blocked by lightsaber: skip flesh hitmarker_body SFX (3D deflect clang already sounded).
			pass
		elif norm_kind == "parry":
			if AudioManager.has_method("get_stream") and AudioManager.call("get_stream", "saber_parry_golden") != null:
				AudioManager.play_2d("saber_parry_golden", -8.0, 1.0)
		elif norm_kind == "armor_break" and AudioManager.has_method("get_stream") and AudioManager.call("get_stream", "armor_plate_break") != null:
			AudioManager.play_2d("armor_plate_break", -5.5)
		elif norm_kind == "guard_break" and AudioManager.has_method("get_stream") and AudioManager.call("get_stream", "saber_guard_break") != null:
			AudioManager.play_2d("saber_guard_break", -5.5)
		elif is_headshot or norm_kind == "headshot":
			AudioManager.play_2d("hitmarker_headshot", -4.5)
		elif norm_kind == "armor":
			# Distinct metallic plastoid armor tick vs softer flesh thud.
			AudioManager.play_2d("hitmarker_body", -7.5, 1.32)
			AudioManager.play_2d("armor_impact", -12.5, 1.18)
		else:
			AudioManager.play_2d("hitmarker_body", -7.0, 0.94)
		if is_kill:
			AudioManager.play_2d("kill_confirm", -4.0)
			if is_headshot and camera_rig != null and is_instance_valid(camera_rig) and camera_rig.has_method("add_fov_punch"):
				camera_rig.call("add_fov_punch", 0.8)
	if is_kill and _comm_cd <= 0.0:
		_comm_cd = 3.2
		_play_trooper_comm("kill", get_chest_position() + Vector3.UP * 0.35)


## Routes Clone Trooper tactical callouts through Phase 1C AudioManager.play_clone_comm (friendly radio vs enemy 3D speech).
func _play_trooper_comm(key: String, pos: Vector3) -> void:
	if AudioManager != null and AudioManager.has_method("play_clone_comm"):
		var friendly := is_player_controlled and _has_local_input()
		if not friendly and is_inside_tree():
			for raw_n: Variant in get_tree().get_nodes_in_group("trooper"):
				if is_instance_valid(raw_n) and raw_n is CharacterBase and (raw_n as CharacterBase).is_player_controlled:
					friendly = true
					break
		AudioManager.play_clone_comm(key, pos, friendly)
	else:
		var full_key := key if key.begins_with("clone_") else ("clone_comm_" + key)
		AudioManager.play_3d(full_key, pos, -8.0, 0.05)


## Triggers Layer 3 additive per-shot recoil (`trooper_fire_recoil_add`: DC-15S 0.85, DC-17 0.55).
func _trigger_additive_fire_recoil(use_pistol: bool) -> void:
	if has_anim("trooper_fire_recoil_add") and has_animation_tree():
		var w := 0.55 if use_pistol else 0.85
		if play_additive_anim("trooper_fire_recoil_add", w, 0.12):
			_additive_recoil_count += 1


func get_tactical_state() -> Dictionary:
	return {
		"bloom_px": _crosshair_bloom,
		"roll_charges": _roll_charges,
		"roll_max_charges": ROLL_MAX_CHARGES,
		"roll_recharge_ratio": clampf(_roll_recharge_t / ROLL_RECHARGE_SEC, 0.0, 1.0) if _roll_charges < ROLL_MAX_CHARGES else 1.0,
		"grenade_cd": _grenade_cd,
		"grenade_ready_ratio": clampf(1.0 - (_grenade_cd / GRENADE_COOLDOWN_SEC), 0.0, 1.0),
		"scan_cd": _scan_cd,
		"scan_ready_ratio": clampf(1.0 - (_scan_cd / SCAN_PULSE_COOLDOWN_SEC), 0.0, 1.0),
		"shoulder_side": camera_rig.get_shoulder_side() if (camera_rig != null and camera_rig.has_method("get_shoulder_side")) else 1.0,
	}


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
		var body: Variant = h.get("collider")
		if not is_instance_valid(body) or not (body is Node3D) or done.has(body) or body == self:
			continue
		done.append(body)
		var body_3d := body as Node3D
		var to: Vector3 = body_3d.global_position - global_position
		to.y = 0.0
		if to.length() > MELEE_RANGE + 0.4:
			continue
		if to.length_squared() > 0.0001 and fwd.dot(to.normalized()) < cos_arc:
			continue
		var hit_pos: Vector3 = body_3d.global_position + Vector3.UP * 1.1
		if body.has_method("apply_damage"):
			var other_team = body.get("team")
			if other_team != null and str(other_team) == team:
				continue # No friendly fire.
			var kb := fwd * MELEE_KNOCKBACK + Vector3.UP * 1.8
			var block_res: String = "none"
			if body.has_method("try_parry_or_block_melee"):
				block_res = str(body.call("try_parry_or_block_melee", self, MELEE_DAMAGE, kb, false, false))
			elif body.has_method("try_block_melee"):
				block_res = str(body.call("try_block_melee", self, MELEE_DAMAGE, kb))
			if block_res == "parry" or block_res == "perfect":
				stun_timer = maxf(stun_timer, 0.9)
				_interrupt_actions()
				if _hit_react_mod != null and is_instance_valid(_hit_react_mod):
					_hit_react_mod.apply_hit_impulse(self, hit_pos, -fwd * 4.2, -fwd, "heavy", MELEE_DAMAGE)
				if VfxManager.has_method("spawn_parry_golden_burst"):
					VfxManager.call("spawn_parry_golden_burst", hit_pos, -fwd)
				else:
					VfxManager.spawn_spark_burst(hit_pos, Color(1.0, 0.84, 0.30), 14)
				notify_hit_feedback("parry", false, false, hit_pos)
				continue
			elif block_res == "block":
				stun_timer = maxf(stun_timer, 0.5)
				_interrupt_actions()
				VfxManager.spawn_spark_burst(hit_pos, Color(0.75, 0.90, 1.0), 10)
				notify_hit_feedback("guard_block", false, false, hit_pos)
				continue
			elif block_res == "guard_break":
				notify_hit_feedback("guard_break", false, false, hit_pos)
			if body.has_method("set_pending_hit_context"):
				body.call("set_pending_hit_context", "melee", fwd)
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
	if vr_rig != null:
		_cancel_grenade_aim()
		if _cover_hud_3d != null and is_instance_valid(_cover_hud_3d):
			_cover_hud_3d.hide_all()
	else:
		_ensure_cover_hud_3d()
	if _fpv_hands_root != null and is_instance_valid(_fpv_hands_root):
		_fpv_hands_root.visible = (vr_rig == null) and is_first_person and _has_local_input() and not is_dead
	if _weapon_pivot != null and is_instance_valid(_weapon_pivot):
		if is_instance_valid(vr_rig) and vr_rig.has_method("get_right_weapon_mount"):
			if _vr_weapon_saved_parent == null:
				_vr_weapon_saved_parent = _weapon_pivot.get_parent()
			var mount_raw: Variant = vr_rig.call("get_right_weapon_mount")
			var mount: Node3D = (mount_raw as Node3D) if (is_instance_valid(mount_raw) and mount_raw is Node3D) else null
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
		if res == "none" and _hop_cd <= 0.0 and velocity.y <= 0.5:
			velocity.y = ClimbVaultSystem.HOP_VELOCITY
			_hop_cd = HOP_COOLDOWN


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
	if _weapon_swap_t > (WEAPON_SWAP_DURATION - WEAPON_SWAP_LOCK_SEC):
		return false
	var w_heat := _ensure_weapon_heat_entry(active_weapon)
	if bool(w_heat["overheated"]):
		return false
	if float(w_heat["manual_flush_t"]) > 0.0:
		# Cancelling a manual vent early lets the trooper return fire immediately (Battlefront II feel).
		w_heat["manual_flush_t"] = 0.0
	if cover_system.in_cover and cover_system.peek_blend < 0.6:
		_blind_fire_t = 0.35 # Auto pop-up / lean out, then fire.
		return false
	if not _has_local_input():
		var flat_aim := Vector3(_aim_dir.x, 0.0, _aim_dir.z)
		if flat_aim.length_squared() > 0.0001 and get_facing_direction().angle_to(flat_aim.normalized()) > deg_to_rad(AI_MAX_FIRE_ANGLE_DEG):
			return false
	var pistol := is_using_pistol()
	is_sprinting = false
	_fire_cd = maxf(_fire_cd, 0.0) + (DC17_FIRE_INTERVAL if pistol else FIRE_INTERVAL)
	# Sync camera (in FPV) & weapon barrel pose RIGHT NOW (before reading _muzzle.global_position)
	# so shot #1 from low-ready/sprint and every moving/turning shot emerges millimeter-exact from the barrel tip!
	if is_first_person and _has_local_input() and vr_rig == null and camera_rig != null and is_instance_valid(camera_rig) and camera_rig.has_method("_update_transforms"):
		camera_rig.call("_update_transforms", 0.0, true)
	_update_weapon_pose(0.0, true)
	var eye_origin := get_aim_origin()
	var wall_guard_origin: Vector3 = eye_origin
	if not is_first_person:
		if _tpv_left_shoulder_blend > 0.25:
			wall_guard_origin += -global_basis.x * (0.22 * _tpv_left_shoulder_blend)
		elif cover_system != null and cover_system.in_cover and cover_system.peek_state == "right_peek":
			wall_guard_origin += global_basis.x * 0.20
	var origin := _muzzle.global_position if (_muzzle != null and is_instance_valid(_muzzle) and _muzzle.is_inside_tree()) else eye_origin + _aim_dir * 0.6
	# Strict chest-to-muzzle wall guard: never allow a rifle barrel poking into/through a wall to shoot targets behind it!
	var w_fire := get_world_3d()
	if w_fire != null and w_fire.direct_space_state != null and wall_guard_origin.distance_squared_to(origin) > 0.0025:
		var wq := PhysicsRayQueryParameters3D.create(wall_guard_origin, origin, LAYER_WORLD, [get_rid()])
		wq.collide_with_areas = false
		wq.collide_with_bodies = true
		wq.hit_from_inside = true
		wq.hit_back_faces = true
		var whit := w_fire.direct_space_state.intersect_ray(wq)
		if not whit.is_empty():
			if not _has_local_input():
				return false
			origin = (whit["position"] as Vector3) + (whit["normal"] as Vector3) * 0.06
	var barrel_fwd := -_weapon_pivot.global_basis.z.normalized() if (_weapon_pivot != null and is_instance_valid(_weapon_pivot) and _weapon_pivot.is_inside_tree()) else _aim_dir
	var dir: Vector3
	if vr_rig != null and is_instance_valid(vr_rig) and _weapon_pivot != null and _weapon_pivot.is_inside_tree():
		dir = barrel_fwd
	else:
		var to_aim := _aim_point - origin
		var dist_aim := to_aim.length()
		if dist_aim < 1.8 or to_aim.normalized().dot(barrel_fwd) < 0.72:
			dir = barrel_fwd
		else:
			dir = to_aim / dist_aim
	dir = _apply_spread(dir.normalized(), _current_spread_deg())
	_spawn_bolt(origin, dir)
	_add_weapon_shot_heat(active_weapon, origin)
	var heat_after: float = float(_ensure_weapon_heat_entry(active_weapon)["heat"])
	if (is_player_controlled or perf_lod_tier == 0) and VfxManager.has_method("spawn_muzzle_smoke"):
		VfxManager.call("spawn_muzzle_smoke", origin, dir, heat_after)
	var bloom_kick := (BLOOM_SHOT_PISTOL if pistol else BLOOM_SHOT_RIFLE) * (0.55 if is_aiming else 1.0)
	_crosshair_bloom = minf(BLOOM_MAX_PX, _crosshair_bloom + bloom_kick)
	_kick = 0.72 if pistol else 1.0
	_kick_vel = 5.4 if pistol else 7.2
	_trigger_additive_fire_recoil(pistol)
	_muzzle_flash_t = 0.045 if pistol else 0.05
	if _muzzle_flash_mesh != null and is_instance_valid(_muzzle_flash_mesh):
		_muzzle_flash_mesh.rotation.z = randf() * TAU
	if vr_rig != null and is_instance_valid(vr_rig):
		var dom_hand := str(vr_rig.call("get_dominant_hand_name")) if vr_rig.has_method("get_dominant_hand_name") else "right"
		var off_hand := str(vr_rig.call("get_off_hand_name")) if vr_rig.has_method("get_off_hand_name") else "left"
		var rise_step := 0.032 if pistol else (0.025 if _vr_two_hand_active else 0.05)
		_vr_muzzle_rise = minf(0.14, _vr_muzzle_rise + rise_step)
		XRManager.trigger_haptic(dom_hand, 0.30 if pistol else (0.34 if _vr_two_hand_active else 0.44), 0.045, 210.0 if pistol else 190.0)
		if _vr_two_hand_active and not pistol:
			XRManager.trigger_haptic(off_hand, 0.28, 0.05, 180.0)
	elif _has_local_input() and camera_rig != null and is_instance_valid(camera_rig):
		var pitch_k := 0.6 if is_aiming else 1.0
		var rec_p := DC17_RECOIL_PITCH_DEG if pistol else RECOIL_PITCH_DEG
		var rec_y := DC17_RECOIL_YAW_DEG if pistol else RECOIL_YAW_DEG
		# Pass DEGREES directly to CameraRig.add_recoil(pitch_deg, yaw_deg); only convert in fallback!
		var dp_deg: float = rec_p * randf_range(0.8, 1.2) * pitch_k
		var dy_deg: float = randf_range(-rec_y, rec_y)
		if camera_rig.has_method("add_recoil"):
			camera_rig.call("add_recoil", dp_deg, dy_deg)
		else:
			camera_rig.set_yaw_pitch(camera_rig.yaw + deg_to_rad(dy_deg), camera_rig.pitch + deg_to_rad(dp_deg))
	AudioManager.play_3d("blaster_dc17" if pistol else "blaster_dc15s", origin, -3.0)
	if AudioManager.has_method("report_noise"):
		AudioManager.call("report_noise", origin, 30.0 if pistol else 35.0, team)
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
	if is_using_pistol():
		f |= NET_FLAG_SIDEARM
	if cover_system != null and cover_system.in_cover:
		f |= TROOPER_NET_FLAG_IN_COVER
		if cover_system.cover_type == "high":
			f |= TROOPER_NET_FLAG_COVER_HIGH
		if cover_system.peek_state == "left_peek":
			f |= TROOPER_NET_FLAG_COVER_PEEK_L
		elif cover_system.peek_state == "right_peek":
			f |= TROOPER_NET_FLAG_COVER_PEEK_R
		elif cover_system.peek_state == "top_peek":
			f |= TROOPER_NET_FLAG_COVER_PEEK_TOP
		if cover_system.is_c2c_dashing:
			f |= TROOPER_NET_FLAG_COVER_DASH
	return f


func _apply_remote_net_state(flags: int, aim_dir: Vector3) -> void:
	super(flags, aim_dir)
	is_aiming = (flags & NET_FLAG_AIMING) != 0
	var want_light := (flags & NET_FLAG_FLASHLIGHT) != 0
	if want_light != flashlight_on:
		set_flashlight(want_light, false)
	var want_pistol := (flags & NET_FLAG_SIDEARM) != 0
	if want_pistol != is_using_pistol():
		equip_weapon(WEAPON_PISTOL if want_pistol else WEAPON_RIFLE, false)
	in_cover = (flags & TROOPER_NET_FLAG_IN_COVER) != 0
	_remote_cover_high = (flags & TROOPER_NET_FLAG_COVER_HIGH) != 0
	_remote_cover_dashing = (flags & TROOPER_NET_FLAG_COVER_DASH) != 0
	if (flags & TROOPER_NET_FLAG_COVER_PEEK_L) != 0:
		_remote_cover_peek = "left_peek"
	elif (flags & TROOPER_NET_FLAG_COVER_PEEK_R) != 0:
		_remote_cover_peek = "right_peek"
	elif (flags & TROOPER_NET_FLAG_COVER_PEEK_TOP) != 0:
		_remote_cover_peek = "top_peek"
	else:
		_remote_cover_peek = "none"
	if aim_dir.length_squared() > 0.0001:
		_aim_dir = aim_dir.normalized()
		_aim_point = get_aim_origin() + _aim_dir * 20.0


func _broadcast_trooper_skin() -> void:
	if _net_online() and is_inside_tree():
		rpc("_sync_trooper_skin", _current_skin_id)
		rpc("_sync_clone_profile", clone_profile)


@rpc("any_peer", "call_remote", "reliable")
func _sync_trooper_skin(skin_id: String) -> void:
	var sender := multiplayer.get_remote_sender_id()
	if sender != get_simulation_peer_id() and sender != 1:
		return
	apply_clone_skin(skin_id)


@rpc("any_peer", "call_remote", "reliable")
func _sync_clone_profile(profile: Dictionary) -> void:
	var sender := multiplayer.get_remote_sender_id()
	if sender != get_simulation_peer_id() and sender != 1:
		return
	apply_clone_profile(profile)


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
	if "damage" in bolt:
		if bolt_damage > 0.0:
			bolt.set("damage", bolt_damage)
		elif is_using_pistol():
			bolt.set("damage", DC17_DAMAGE)
	if not remote_visual and _net_online() and is_locally_simulated() and is_inside_tree():
		rpc("_rpc_spawn_remote_bolt", origin, dir, bolt_damage, is_using_pistol())


@rpc("any_peer", "call_remote", "unreliable")
func _rpc_spawn_remote_bolt(origin: Vector3, dir: Vector3, _dmg: float, use_pistol: bool = false) -> void:
	if multiplayer.get_remote_sender_id() != get_simulation_peer_id():
		return
	_spawn_bolt(origin, dir, true)
	_kick = 0.72 if use_pistol else 1.0
	_kick_vel = 5.4 if use_pistol else 7.2
	_trigger_additive_fire_recoil(use_pistol)
	_muzzle_flash_t = 0.045 if use_pistol else 0.05
	if _muzzle_flash_mesh != null and is_instance_valid(_muzzle_flash_mesh):
		_muzzle_flash_mesh.rotation.z = randf() * TAU
	if perf_lod_tier == 0 and VfxManager.has_method("spawn_muzzle_smoke"):
		VfxManager.call("spawn_muzzle_smoke", origin, dir, 0.3)
	AudioManager.play_3d("blaster_dc17" if use_pistol else "blaster_dc15s", origin, -3.0)


func _current_spread_deg() -> float:
	var pistol := is_using_pistol()
	var s := DC17_HIP_SPREAD_DEG if pistol else HIP_SPREAD_DEG
	if is_aiming:
		if pistol:
			s = DC17_FPV_ADS_SPREAD_DEG if is_first_person else DC17_ADS_SPREAD_DEG
		else:
			s = FPV_ADS_SPREAD_DEG if (is_first_person or _vr_two_hand_active) else ADS_SPREAD_DEG
	# Division burst discipline: crosshair bloom & barrel heat genuinely widen spread!
	var bloom_ratio: float = clampf(_crosshair_bloom / maxf(BLOOM_MAX_PX, 1.0), 0.0, 1.0)
	s += bloom_ratio * (0.95 if is_aiming else 1.85)
	var heat_ratio: float = clampf(float(_ensure_weapon_heat_entry(active_weapon)["heat"]), 0.0, 1.0)
	s *= (1.0 + heat_ratio * 0.35)
	if is_crouching:
		s *= 0.75
	s += Vector2(velocity.x, velocity.z).length() * (0.09 if pistol else 0.12)
	if "suppression" in self:
		var sup_norm: float = clampf(float(get("suppression")) / 100.0, 0.0, 1.0)
		if sup_norm > 0.05:
			var cover_cut: float = 0.35 if is_in_cover() else 1.0
			s += sup_norm * (0.45 if _has_local_input() else 2.8) * cover_cut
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
# Weapon Switching (DC-15S Carbine <-> DC-17 Blaster Pistol)
# -----------------------------------------------------------------------------

func is_using_pistol() -> bool:
	return active_weapon == WEAPON_PISTOL


func get_active_weapon() -> String:
	return active_weapon


func toggle_weapon() -> String:
	var target := WEAPON_RIFLE if is_using_pistol() else WEAPON_PISTOL
	equip_weapon(target, true)
	return active_weapon


func equip_weapon(weapon_id: String, play_sfx: bool = true) -> bool:
	var norm := weapon_id.strip_edges().to_lower()
	var resolved := WEAPON_PISTOL if (norm == WEAPON_PISTOL or norm == "pistol" or norm == "sidearm" or norm == "dc-17") else WEAPON_RIFLE
	if resolved == active_weapon:
		return false
	if play_sfx and not can_act():
		return false
	_cancel_grenade_aim()
	active_weapon = resolved
	_weapon_swap_t = WEAPON_SWAP_DURATION
	if _ik_mod != null and is_instance_valid(_ik_mod):
		_ik_mod.trigger_weapon_swap_reach(is_using_pistol())
	if is_using_pistol():
		_vr_two_hand_active = false
	_apply_active_weapon_visuals()
	_refresh_first_person_visibility()
	if play_sfx:
		AudioManager.play_3d("weapon_swap", get_chest_position(), -5.0)
	weapon_switched.emit(active_weapon)
	return true


# -----------------------------------------------------------------------------
# Battlefront II (2017) Blaster Heat, Overheat & Active / Super Cooling
# -----------------------------------------------------------------------------

func _init_weapon_heat_states() -> void:
	_weapon_heat_state = {
		WEAPON_RIFLE: _make_weapon_heat_dict(),
		WEAPON_PISTOL: _make_weapon_heat_dict(),
	}


static func _make_weapon_heat_dict() -> Dictionary:
	return {
		"heat": 0.0,
		"cool_delay": 0.0,
		"overheated": false,
		"overheat_progress": 0.0,
		"manual_flush_t": 0.0,
		"cool_failed": false,
		"cool_fail_flash": 0.0,
		"cool_success_flash": 0.0,
		"super_cool_t": 0.0,
	}


func _ensure_weapon_heat_entry(weapon_id: String) -> Dictionary:
	if not _weapon_heat_state.has(weapon_id):
		_weapon_heat_state[weapon_id] = _make_weapon_heat_dict()
	return _weapon_heat_state[weapon_id] as Dictionary


func is_weapon_overheated(weapon_id: String = "") -> bool:
	var wid := active_weapon if weapon_id.is_empty() else weapon_id
	return bool(_ensure_weapon_heat_entry(wid)["overheated"])


func is_weapon_super_cooled(weapon_id: String = "") -> bool:
	var wid := active_weapon if weapon_id.is_empty() else weapon_id
	return float(_ensure_weapon_heat_entry(wid)["super_cool_t"]) > 0.0


## v1.38.0: GNK Gonk Power Droid battery recharge — instantly vents blaster heat,
## grants 2.5 s golden Super-Cool, and refreshes Thermal Detonator cooldown!
func apply_gonk_power_recharge() -> void:
	for wid in [WEAPON_RIFLE, WEAPON_PISTOL]:
		var st := _ensure_weapon_heat_entry(wid)
		st["heat"] = 0.0
		st["cool_delay"] = 0.0
		st["overheated"] = false
		st["overheat_progress"] = 0.0
		st["manual_flush_t"] = 0.0
		st["cool_failed"] = false
		st["cool_success_flash"] = 0.55
		st["super_cool_t"] = maxf(float(st["super_cool_t"]), 2.5)
	_grenade_cd = 0.0
	_init_trooper_armor()
	armor_regen_delay = 0.0
	_armor_regen_delay = 0.0
	_update_armor_hit_rim_shader(false)
	weapon_cooled.emit(active_weapon, "super")


func get_weapon_heat_state(weapon_id: String = "") -> Dictionary:
	var wid := active_weapon if weapon_id.is_empty() else weapon_id
	var st := _ensure_weapon_heat_entry(wid)
	return {
		"weapon": wid,
		"heat": float(st["heat"]),
		"overheated": bool(st["overheated"]),
		"overheat_progress": float(st["overheat_progress"]),
		"manual_flushing": float(st["manual_flush_t"]) > 0.0,
		"cool_failed": bool(st["cool_failed"]),
		"cool_fail_flash": float(st["cool_fail_flash"]),
		"cool_success_flash": float(st["cool_success_flash"]),
		"super_cool_t": float(st["super_cool_t"]),
		"super_cool_ratio": clampf(float(st["super_cool_t"]) / SUPER_COOL_DURATION_SEC, 0.0, 1.0),
		"blue_min": COOL_BLUE_MIN,
		"blue_max": COOL_BLUE_MAX,
		"gold_min": COOL_GOLD_MIN,
		"gold_max": COOL_GOLD_MAX,
	}


func _add_weapon_shot_heat(weapon_id: String, muzzle_world: Vector3) -> void:
	var st := _ensure_weapon_heat_entry(weapon_id)
	if float(st["super_cool_t"]) > 0.0:
		st["heat"] = 0.0
		return # Battlefront II Gold Super-Cooling: zero heat buildup while active!
	var step := DC17_HEAT_PER_SHOT if weapon_id == WEAPON_PISTOL else DC15S_HEAT_PER_SHOT
	st["heat"] = minf(1.0, float(st["heat"]) + step)
	st["cool_delay"] = HEAT_COOL_DELAY_SEC
	if float(st["heat"]) >= 0.9999:
		st["heat"] = 1.0
		st["overheated"] = true
		st["overheat_progress"] = 1.0
		st["manual_flush_t"] = 0.0
		st["cool_failed"] = false
		AudioManager.play_3d("blaster_overheat", muzzle_world, -3.5)
		if _comm_cd <= 0.0:
			_comm_cd = 3.2
			_play_trooper_comm("overheat", get_chest_position() + Vector3.UP * 0.35)
		VfxManager.spawn_spark_burst(muzzle_world, Color(1.0, 0.68, 0.32), 10, Vector3.UP, 65.0)
		weapon_overheated.emit(weapon_id)


func _tick_weapon_heat(delta: float) -> void:
	if _weapon_heat_state.is_empty():
		_init_weapon_heat_states()
	_vent_slap_t = maxf(0.0, _vent_slap_t - delta)
	_vent_jam_t = maxf(0.0, _vent_jam_t - delta)
	_overheat_anim_time += delta
	var active_st := _ensure_weapon_heat_entry(active_weapon)
	if bool(active_st["overheated"]) and not is_dead:
		_overheat_steam_cd -= delta
		if _overheat_steam_cd <= 0.0:
			_overheat_steam_cd = 0.24
			var mpos := _muzzle.global_position if (_muzzle != null and is_instance_valid(_muzzle) and _muzzle.is_inside_tree()) else get_chest_position()
			VfxManager.spawn_spark_burst(mpos, Color(0.92, 0.80, 0.68), 3, Vector3.UP, 38.0)
	else:
		_overheat_steam_cd = 0.0
	for wid in _weapon_heat_state.keys():
		var st: Dictionary = _weapon_heat_state[wid]
		st["cool_fail_flash"] = maxf(0.0, float(st["cool_fail_flash"]) - delta)
		st["cool_success_flash"] = maxf(0.0, float(st["cool_success_flash"]) - delta)
		var sup_t := float(st["super_cool_t"])
		if sup_t > 0.0:
			st["super_cool_t"] = maxf(0.0, sup_t - delta)
			st["heat"] = 0.0
			continue
		if bool(st["overheated"]):
			var dur := DC17_OVERHEAT_COOLDOWN_SEC if str(wid) == WEAPON_PISTOL else DC15S_OVERHEAT_COOLDOWN_SEC
			var prog := float(st["overheat_progress"]) - (delta / maxf(dur, 0.25))
			if prog <= 0.0:
				st["overheated"] = false
				st["overheat_progress"] = 0.0
				st["heat"] = 0.0
				st["cool_failed"] = false
				_trigger_thermal_cooling_ticks()
				weapon_cooled.emit(str(wid), "natural")
			else:
				st["overheat_progress"] = prog
				st["heat"] = prog
		elif float(st["manual_flush_t"]) > 0.0:
			var mf := maxf(0.0, float(st["manual_flush_t"]) - delta)
			st["manual_flush_t"] = mf
			var ratio := mf / MANUAL_FLUSH_DURATION_SEC
			st["heat"] = minf(float(st["heat"]), ratio)
			if mf <= 0.0:
				st["heat"] = 0.0
				weapon_cooled.emit(str(wid), "manual")
		else:
			var h := float(st["heat"])
			if h > 0.0:
				var dly := float(st["cool_delay"])
				if dly > 0.0:
					st["cool_delay"] = maxf(0.0, dly - delta)
				else:
					var rate := DC17_PASSIVE_COOL_RATE if str(wid) == WEAPON_PISTOL else DC15S_PASSIVE_COOL_RATE
					st["heat"] = maxf(0.0, h - rate * delta)


## Battlefront II (2017) Active Cooling / Super-Cooling / Manual Flush trigger (R / Square on overheat / D-Pad Up).
## Returns: "blue" (instant flush), "gold" (4.5s zero-heat overcharge), "fail" (jammed), "manual", or "none".
func try_cooling_flush() -> String:
	if not can_act():
		return "none"
	var st := _ensure_weapon_heat_entry(active_weapon)
	var muzzle_pos := _muzzle.global_position if (_muzzle != null and is_instance_valid(_muzzle)) else get_chest_position()
	if bool(st["overheated"]):
		if bool(st["cool_failed"]):
			return "none"
		var prog := float(st["overheat_progress"])
		if prog >= COOL_BLUE_MIN and prog <= COOL_BLUE_MAX:
			# BLUE ZONE: Instant Active Cooling Flush!
			st["overheated"] = false
			st["overheat_progress"] = 0.0
			st["heat"] = 0.0
			st["cool_failed"] = false
			st["cool_success_flash"] = 0.42
			_vent_slap_t = VENT_SLAP_DURATION
			AudioManager.play_3d("blaster_cool_success", muzzle_pos, -3.0)
			_trigger_thermal_cooling_ticks()
			VfxManager.spawn_spark_burst(muzzle_pos, Color(0.32, 0.86, 1.0), 10, Vector3.UP, 55.0)
			weapon_cooled.emit(active_weapon, "blue")
			return "blue"
		if prog >= COOL_GOLD_MIN and prog <= COOL_GOLD_MAX:
			# GOLD ZONE: Battlefront II Super-Cooling Overcharge (4.5s ZERO heat!)
			st["overheated"] = false
			st["overheat_progress"] = 0.0
			st["heat"] = 0.0
			st["cool_failed"] = false
			st["super_cool_t"] = SUPER_COOL_DURATION_SEC
			st["cool_success_flash"] = 0.48
			_vent_slap_t = VENT_SLAP_DURATION
			AudioManager.play_3d("blaster_super_cool", muzzle_pos, -2.5)
			_trigger_thermal_cooling_ticks()
			VfxManager.spawn_spark_burst(muzzle_pos, Color(1.0, 0.84, 0.22), 14, Vector3.UP, 60.0)
			weapon_cooled.emit(active_weapon, "gold")
			return "gold"
		# MISSED BOTH ZONES: Cooling failure jam + brief cooldown stall penalty
		var dur := DC17_OVERHEAT_COOLDOWN_SEC if is_using_pistol() else DC15S_OVERHEAT_COOLDOWN_SEC
		st["cool_failed"] = true
		st["cool_fail_flash"] = 0.48
		_vent_jam_t = VENT_JAM_DURATION
		st["overheat_progress"] = minf(1.0, prog + (COOL_FAIL_PENALTY_SEC / maxf(dur, 0.25)))
		st["heat"] = float(st["overheat_progress"])
		AudioManager.play_3d("blaster_cool_fail", muzzle_pos, -3.0)
		weapon_cooled.emit(active_weapon, "fail")
		return "fail"
	# Not overheated: Manual Flush when weapon carries meaningful heat (>= 15%)
	if float(st["heat"]) >= 0.15 and float(st["manual_flush_t"]) <= 0.0 and float(st["super_cool_t"]) <= 0.0:
		st["manual_flush_t"] = MANUAL_FLUSH_DURATION_SEC * clampf(float(st["heat"]), 0.35, 1.0)
		st["cool_delay"] = 0.0
		_vent_slap_t = VENT_SLAP_DURATION * 0.85
		AudioManager.play_3d("blaster_cool_success", muzzle_pos, -7.0)
		VfxManager.spawn_spark_burst(muzzle_pos, Color(0.68, 0.88, 1.0), 6, Vector3.UP, 45.0)
		return "manual"
	return "none"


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
	if _has_local_input() and vr_rig == null:
		GameConfig.trooper_first_person = is_first_person


## FPV hides the clone body/helmet (shadow-only via CameraRig) while the active blaster & 501st FPV hands stay visible.
func set_first_person(enabled: bool) -> void:
	is_first_person = enabled
	_fpv_has_prev_look = false
	if enabled and _has_local_input() and vr_rig == null:
		_ensure_fpv_hands()
	if _fpv_hands_root != null and is_instance_valid(_fpv_hands_root):
		_fpv_hands_root.visible = enabled and _has_local_input() and vr_rig == null and not is_dead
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
		if not enabled and not in_cover and not is_first_person:
			var keep_mem: bool = (GameConfig.get("shoulder_swap_memory") == true) if ("shoulder_swap_memory" in GameConfig) else true
			if not keep_mem and camera_rig.has_method("set_shoulder_side"):
				camera_rig.call("set_shoulder_side", 1.0)


## Computes the world-space palm grip center for the right or left hand on a Mixamo/501st skeleton.
static func compute_hand_palm_world(skel: Skeleton3D, is_right: bool) -> Dictionary:
	if skel == null or not is_instance_valid(skel) or not skel.is_inside_tree():
		return {"valid": false, "pos": Vector3.ZERO, "wrist": Vector3.ZERO}
	var prefix := "RightHand" if is_right else "LeftHand"
	var h_idx := skel.find_bone(prefix)
	if h_idx < 0:
		return {"valid": false, "pos": Vector3.ZERO, "wrist": Vector3.ZERO}
	var h_pose := skel.get_bone_global_pose(h_idx)
	var m1_idx := skel.find_bone(prefix + "Middle1")
	var m2_idx := skel.find_bone(prefix + "Middle2")
	var t2_idx := skel.find_bone(prefix + "Thumb2")
	var skel_xf := skel.global_transform
	var palm_local: Vector3
	if m1_idx >= 0 and m2_idx >= 0 and t2_idx >= 0:
		palm_local = (
			h_pose.origin
			+ skel.get_bone_global_pose(m1_idx).origin
			+ skel.get_bone_global_pose(m2_idx).origin
			+ skel.get_bone_global_pose(t2_idx).origin
		) * 0.25
	else:
		palm_local = h_pose * (DC15S_RIGHT_PALM_LOCAL if is_right else DC15S_LEFT_PALM_LOCAL)
	return {
		"valid": true,
		"pos": skel_xf * palm_local,
		"wrist": skel_xf * h_pose.origin,
	}


## Aligns the DC-15S pistol grip (DC15S_GRIP_LOCAL) onto the right palm and points the forend
## cradle (DC15S_FOREND_LOCAL) cleanly through the left palm. Rejects one-handed/ragdoll/vault clips
## automatically when hand separation leaves [DC15S_TWO_HAND_MIN_DIST, DC15S_TWO_HAND_MAX_DIST].
static func compute_two_hand_rifle_transform(
	skel: Skeleton3D,
	fallback_up: Vector3 = Vector3.UP,
	fallback_fwd: Vector3 = Vector3.FORWARD
) -> Dictionary:
	var r_info := compute_hand_palm_world(skel, true)
	var l_info := compute_hand_palm_world(skel, false)
	if not bool(r_info.get("valid", false)) or not bool(l_info.get("valid", false)):
		return {"valid": false, "transform": Transform3D.IDENTITY, "r_palm": Vector3.ZERO, "l_palm": Vector3.ZERO, "hand_dist": 0.0}
	var r_palm: Vector3 = r_info["pos"]
	var l_palm: Vector3 = l_info["pos"]
	var delta_v := l_palm - r_palm
	var dist := delta_v.length()
	if dist < DC15S_TWO_HAND_MIN_DIST or dist > DC15S_TWO_HAND_MAX_DIST:
		return {"valid": false, "transform": Transform3D.IDENTITY, "r_palm": r_palm, "l_palm": l_palm, "hand_dist": dist}
	var line_dir := delta_v / dist
	var back_z := -line_dir
	var up_ref := fallback_up.normalized() if fallback_up.length_squared() > 0.0001 else Vector3.UP
	if absf(back_z.dot(up_ref)) > 0.88:
		up_ref = fallback_fwd.normalized() if fallback_fwd.length_squared() > 0.0001 else Vector3.FORWARD
		if absf(back_z.dot(up_ref)) > 0.88:
			up_ref = Vector3.RIGHT
	var right_x := up_ref.cross(back_z).normalized()
	var true_up := back_z.cross(right_x).normalized()
	var b_line := Basis(right_x, true_up, back_z)
	var grip_to_forend := DC15S_FOREND_LOCAL - DC15S_GRIP_LOCAL
	var pitch_comp := atan2(grip_to_forend.y, -grip_to_forend.z)
	var weapon_basis := (b_line * Basis(Vector3.RIGHT, -pitch_comp)).orthonormalized()
	var weapon_origin := r_palm - weapon_basis * DC15S_GRIP_LOCAL
	return {
		"valid": true,
		"transform": Transform3D(weapon_basis, weapon_origin),
		"r_palm": r_palm,
		"l_palm": l_palm,
		"hand_dist": dist,
	}


# -----------------------------------------------------------------------------
# Weapon pose (aim-aligned, follows the RightHand bone)
# -----------------------------------------------------------------------------

func _process_remote_interpolation(delta: float) -> void:
	super(delta)
	if not is_dead and has_active_remote_vr_pose():
		_update_weapon_pose(delta)


func _update_weapon_pose(delta: float = -1.0, from_modifier: bool = false) -> void:
	if _weapon_pivot == null:
		return
	var dt := delta if delta > 0.0 else get_physics_process_delta_time()
	dt = maxf(dt, 0.001)
	var pistol := is_using_pistol()
	var climbing := climb_vault != null and climb_vault.is_active()
	var combat_ready := is_aiming or _want_fire or _fire_cd > 0.0 or _ai_aiming \
		or (cover_system != null and cover_system.is_peeking())
	var heat_st := _ensure_weapon_heat_entry(active_weapon)
	var is_overheated_now := bool(heat_st["overheated"])
	var is_manual_flushing := float(heat_st["manual_flush_t"]) > 0.0
	var want_ov_anim := 1.0 if ((is_overheated_now or is_manual_flushing) and not is_dead and not is_rolling and not climbing) else 0.0
	if not from_modifier:
		_overheat_anim_blend = move_toward(_overheat_anim_blend, want_ov_anim, dt * 6.5)
		var want_pistol_pose := 1.0 if (pistol and not is_dead and not is_ragdoll_active() and not is_rolling and not climbing and _melee_t <= 0.0 and not is_force_grabbed and not is_force_held) else 0.0
		_pistol_stance_blend = move_toward(_pistol_stance_blend, want_pistol_pose, dt * 7.5)
		var slap_pulse := sin(clampf(_vent_slap_t / VENT_SLAP_DURATION, 0.0, 1.0) * PI) if _vent_slap_t > 0.0 else 0.0
		if _pistol_pose_mod != null and is_instance_valid(_pistol_pose_mod):
			var remote_vr_now := has_active_remote_vr_pose() and vr_rig == null
			var react_k := _hit_react_mod.get_reaction_intensity() if (_hit_react_mod != null and is_instance_valid(_hit_react_mod)) else 0.0
			var stance_relax := clampf(1.0 - react_k * 0.85, 0.0, 1.0)
			_pistol_pose_mod.set("pistol_weight", 0.0 if remote_vr_now else _pistol_stance_blend * stance_relax)
			_pistol_pose_mod.set("aim_weight", 0.0 if remote_vr_now else ((_pistol_stance_blend if combat_ready else 0.0) * stance_relax))
			_pistol_pose_mod.set("vent_weight", 0.0 if remote_vr_now else clampf(slap_pulse + _overheat_anim_blend * 0.45, 0.0, 1.0) * stance_relax)
			var want_clear := (not remote_vr_now) and not is_dead and not is_ragdoll_active() and not is_rolling and not climbing and _melee_t <= 0.0 and not is_force_grabbed and not is_force_held
			_pistol_pose_mod.set("arm_clearance_enabled", want_clear)
		_update_thermal_glow(heat_st, pistol)
	if vr_rig != null and is_instance_valid(vr_rig):
		var dom_raw: Variant = vr_rig.call("get_dominant_grip_controller") if vr_rig.has_method("get_dominant_grip_controller") else (vr_rig.call("get_right_controller") if vr_rig.has_method("get_right_controller") else null)
		var off_raw: Variant = vr_rig.call("get_off_grip_controller") if vr_rig.has_method("get_off_grip_controller") else (vr_rig.call("get_left_controller") if vr_rig.has_method("get_left_controller") else null)
		var dom_c: XRController3D = (dom_raw as XRController3D) if (is_instance_valid(dom_raw) and dom_raw is XRController3D) else null
		var off_c: XRController3D = (off_raw as XRController3D) if (is_instance_valid(off_raw) and off_raw is XRController3D) else null
		if dom_c != null and off_c != null:
			var off_grip := off_c.get_float("grip") if off_c.has_method("get_float") else 0.0
			var off_hand_busy: bool = false
			if vr_rig.has_method("is_off_hand_busy"):
				off_hand_busy = vr_rig.call("is_off_hand_busy") == true
			else:
				if "physical_grab_handler" in vr_rig:
					var pgh: Variant = vr_rig.get("physical_grab_handler")
					if pgh != null and is_instance_valid(pgh) and pgh.has_method("is_holding") and pgh.call("is_holding") == true:
						off_hand_busy = true
				if not off_hand_busy and "blaster_vraf_handler" in vr_rig:
					var bvh: Variant = vr_rig.get("blaster_vraf_handler")
					if bvh != null and is_instance_valid(bvh) and bvh.has_method("is_holding_detonator") and bvh.call("is_holding_detonator") == true:
						off_hand_busy = true
			var dom_pos: Vector3 = dom_c.global_position
			var off_pos: Vector3 = off_c.global_position
			if vr_rig.has_method("get_resolved_dominant_hand_pos"):
				var dp_v: Variant = vr_rig.call("get_resolved_dominant_hand_pos")
				if dp_v is Vector3:
					dom_pos = dp_v as Vector3
			elif vr_rig.has_method("get_resolved_dominant_hand_transform"):
				var dxf_v: Variant = vr_rig.call("get_resolved_dominant_hand_transform")
				if dxf_v is Transform3D:
					dom_pos = (dxf_v as Transform3D).origin
			elif ("_has_resolved_hands" in vr_rig) and vr_rig.get("_has_resolved_hands") == true and GameConfig.vr_hand_collision_enabled and XRManager.is_vr_active():
				var dom_side_r: String = str(vr_rig.call("get_dominant_hand_name")) if vr_rig.has_method("get_dominant_hand_name") else "right"
				var dxf_raw: Variant = vr_rig.get("_resolved_left_hand_xf") if dom_side_r == "left" else vr_rig.get("_resolved_right_hand_xf")
				if dxf_raw is Transform3D:
					dom_pos = (dxf_raw as Transform3D).origin
			if vr_rig.has_method("get_resolved_off_hand_pos"):
				var op_v: Variant = vr_rig.call("get_resolved_off_hand_pos")
				if op_v is Vector3:
					off_pos = op_v as Vector3
			elif vr_rig.has_method("get_resolved_off_hand_transform"):
				var oxf_v: Variant = vr_rig.call("get_resolved_off_hand_transform")
				if oxf_v is Transform3D:
					off_pos = (oxf_v as Transform3D).origin
			elif ("_has_resolved_hands" in vr_rig) and vr_rig.get("_has_resolved_hands") == true and GameConfig.vr_hand_collision_enabled and XRManager.is_vr_active():
				var dom_side_o: String = str(vr_rig.call("get_dominant_hand_name")) if vr_rig.has_method("get_dominant_hand_name") else "right"
				var oxf_raw: Variant = vr_rig.get("_resolved_right_hand_xf") if dom_side_o == "left" else vr_rig.get("_resolved_left_hand_xf")
				if oxf_raw is Transform3D:
					off_pos = (oxf_raw as Transform3D).origin
			var forend := get_dc15s_forend_world_pos()
			var max_d := 0.38 if _vr_two_hand_active else 0.26
			var min_g := 0.35 if _vr_two_hand_active else 0.65
			var near_forend := off_pos.distance_to(forend) <= max_d
			_vr_two_hand_active = (not pistol) and (not _vr_wall_crouched) and (not off_hand_busy) and off_grip >= min_g and near_forend
			var sm_k := 1.0 - exp(-24.0 * dt)
			var recoil_xf := Transform3D(Basis.from_euler(Vector3(_vr_muzzle_rise, 0.0, 0.0)), Vector3(0.0, 0.0, _kick * (0.018 if _vr_two_hand_active else 0.036)))
			if _vr_two_hand_active:
				var aim_v := off_pos - dom_pos
				if aim_v.length_squared() > 0.0025:
					var up_ref := dom_c.global_basis.y
					var target_b := Basis.looking_at(aim_v.normalized(), up_ref if absf(aim_v.normalized().dot(up_ref)) < 0.94 else Vector3.UP)
					target_b = target_b * Basis.from_euler(Vector3(_vr_muzzle_rise * 0.5, 0.0, 0.0))
					_weapon_pivot.global_basis = _weapon_pivot.global_basis.slerp(target_b, sm_k)
					_weapon_pivot.position = _weapon_pivot.position.lerp(recoil_xf.origin, sm_k)
			else:
				_weapon_pivot.transform = _weapon_pivot.transform.interpolate_with(recoil_xf, sm_k)
			# Physical VR rifle-butt melee swing
			var origin_raw: Variant = vr_rig.get("xr_origin") if "xr_origin" in vr_rig else null
			var origin_n: Node3D = (origin_raw as Node3D) if (is_instance_valid(origin_raw) and origin_raw is Node3D) else null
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
							var body: Variant = h.get("collider")
							if is_instance_valid(body) and body is CharacterBase and body != self and (body as CharacterBase).team != team and not (body as CharacterBase).is_dead:
								_vr_melee_cd = 0.55
								var fwd_m := -_weapon_pivot.global_basis.z.normalized()
								var kb_m := fwd_m * MELEE_KNOCKBACK + Vector3.UP * 1.4
								var br: String = "none"
								if body.has_method("try_parry_or_block_melee"):
									br = str(body.call("try_parry_or_block_melee", self, MELEE_DAMAGE, kb_m, false, false))
								elif body.has_method("try_block_melee"):
									br = str(body.call("try_block_melee", self, MELEE_DAMAGE, kb_m))
								if br == "parry" or br == "perfect" or br == "block":
									var dom_h := str(vr_rig.call("get_dominant_hand_name")) if vr_rig.has_method("get_dominant_hand_name") else "right"
									XRManager.trigger_haptic(dom_h, 0.72, 0.09, 170.0)
									break
								(body as CharacterBase).set_pending_hit_context("melee", fwd_m)
								(body as CharacterBase).apply_damage(MELEE_DAMAGE, self, get_dc15s_forend_world_pos(), kb_m)
								AudioManager.play_3d("melee_bash", get_dc15s_forend_world_pos(), -2.0)
								VfxManager.spawn_spark_burst(get_dc15s_forend_world_pos(), Color(1.0, 0.85, 0.5), 8)
								var dom_h2 := str(vr_rig.call("get_dominant_hand_name")) if vr_rig.has_method("get_dominant_hand_name") else "right"
								XRManager.trigger_haptic(dom_h2, 0.65, 0.07, 160.0)
								break
			_vr_prev_rifle_local = rifle_loc
			_vr_has_prev_rifle = true
			return
	# Remote VR Clone Trooper on Desktop / other VR peers: lock blaster smoothly to replicated VR hand(s)!
	if has_active_remote_vr_pose() and vr_rig == null and not is_dead and not is_ragdoll_active() and not is_force_grabbed and not is_force_held:
		var dom_xf := get_remote_vr_dom_world_transform()
		var target_b := dom_xf.basis.orthonormalized()
		if (not pistol) and is_remote_vr_two_handed():
			var off_xf := get_remote_vr_off_world_transform()
			var aim_v := off_xf.origin - dom_xf.origin
			if aim_v.length_squared() > 0.0025:
				var up_r := dom_xf.basis.y
				target_b = Basis.looking_at(aim_v.normalized(), up_r if absf(aim_v.normalized().dot(up_r)) < 0.94 else Vector3.UP)
		var grip_drop := Vector3(0.0, 0.028, 0.0) if not pistol else Vector3(0.0, 0.012, 0.0)
		_weapon_pivot.top_level = true
		_weapon_pivot.global_transform = Transform3D(target_b, dom_xf.origin - target_b * grip_drop)
		return
	if is_dead or is_ragdoll_active() or is_force_grabbed or is_force_held:
		var has_skel_dead := skeleton != null and is_instance_valid(skeleton) and skeleton.is_inside_tree() and skeleton.find_bone("RightHand") >= 0
		if has_skel_dead:
			var h_idx := skeleton.find_bone("RightHand")
			var skel_xf := skeleton.global_transform
			var h_xf := (skel_xf * skeleton.get_bone_global_pose(h_idx)).orthonormalized()
			var r_info_d := compute_hand_palm_world(skeleton, true)
			var hbasis := h_xf.basis.rotated(h_xf.basis.x.normalized(), -PI * 0.5)
			var palm_d: Vector3 = (r_info_d["pos"] as Vector3) if bool(r_info_d.get("valid", false)) else h_xf.origin
			var grip_d := DC17_GRIP_LOCAL if pistol else DC15S_GRIP_LOCAL
			var hpos := palm_d - hbasis * grip_d + hbasis.z * (_kick * 0.045)
			hbasis = hbasis.rotated(hbasis.x.normalized(), _kick * 0.05)
			_weapon_pivot.global_transform = Transform3D(hbasis, hpos)
		elif _hand_attach != null and is_instance_valid(_hand_attach) and _hand_attach.is_inside_tree():
			var hxf := _hand_attach.global_transform.orthonormalized()
			var hbasis := hxf.basis.rotated(hxf.basis.x.normalized(), -PI * 0.5)
			var hpos := hxf.origin + hbasis.z * (_kick * 0.045)
			hbasis = hbasis.rotated(hbasis.x.normalized(), _kick * 0.05)
			_weapon_pivot.global_transform = Transform3D(hbasis, hpos)
		return
	var aim := _aim_dir if _aim_dir.length_squared() > 0.0001 else get_facing_direction()
	var pos: Vector3
	var basis: Basis
	var fpv_cam: Camera3D = null
	if is_first_person and _has_local_input() and vr_rig == null and camera_rig != null and is_instance_valid(camera_rig):
		fpv_cam = camera_rig.camera
	var in_fpv_view := fpv_cam != null and fpv_cam.is_inside_tree()
	var fpv_lh_sign: float = -1.0 if (in_fpv_view and is_desktop_left_handed()) else 1.0
	if in_fpv_view:
		_ensure_fpv_hands()
		var cx := fpv_cam.global_transform.orthonormalized()
		var want_ads := 1.0 if (is_aiming and not is_overheated_now and not is_rolling and not climbing) else 0.0
		_fpv_ads_blend = lerpf(_fpv_ads_blend, want_ads, 1.0 - exp(-14.0 * dt))
		var want_sprint := 1.0 if (is_sprinting and not is_aiming and not is_overheated_now and not is_rolling and not climbing) else 0.0
		_fpv_sprint_blend = lerpf(_fpv_sprint_blend, want_sprint, 1.0 - exp(-9.0 * dt))
		var want_tuck := 1.0 if (is_rolling or climbing) else 0.0
		_fpv_roll_tuck = lerpf(_fpv_roll_tuck, want_tuck, 1.0 - exp(-12.0 * dt))

		# Smooth camera look-inertia sway (weighted weapon drag on turns, tightened in ADS)
		var cur_yaw := float(camera_rig.yaw)
		var cur_pitch := float(camera_rig.pitch)
		if _fpv_has_prev_look:
			var dyaw := angle_difference(_fpv_prev_yaw, cur_yaw)
			var dpitch := cur_pitch - _fpv_prev_pitch
			var sway_scale := lerpf(1.0, 0.25, _fpv_ads_blend)
			_fpv_sway.x = clampf(_fpv_sway.x - dyaw * 0.22 * sway_scale, -0.026, 0.026)
			_fpv_sway.y = clampf(_fpv_sway.y - dpitch * 0.18 * sway_scale, -0.022, 0.022)
		_fpv_prev_yaw = cur_yaw
		_fpv_prev_pitch = cur_pitch
		_fpv_has_prev_look = true
		_fpv_sway = _fpv_sway.lerp(Vector2.ZERO, 1.0 - exp(-10.0 * dt))

		# Grounded figure-8 locomotion gait bob
		var h_spd := Vector2(velocity.x, velocity.z).length()
		var want_bob := 0.0
		if is_on_floor() and h_spd > 0.35 and not is_rolling and not climbing:
			_fpv_bob_t += dt * lerpf(6.0, 10.6, clampf(h_spd / SPRINT_SPEED, 0.0, 1.0))
			want_bob = clampf(h_spd / SPRINT_SPEED, 0.25, 1.0) * lerpf(1.0, 0.22, _fpv_ads_blend)
		_fpv_bob_amp = lerpf(_fpv_bob_amp, want_bob, 1.0 - exp(-9.0 * dt))
		var bob_off := Vector3(
			cos(_fpv_bob_t) * 0.0085 * _fpv_bob_amp,
			absf(sin(_fpv_bob_t)) * -0.0095 * _fpv_bob_amp,
			0.0
		)

		var hip_off := FPV_PISTOL_HIP_OFFSET if pistol else FPV_HIP_OFFSET
		hip_off.x *= fpv_lh_sign
		var ads_off := FPV_PISTOL_ADS_OFFSET if pistol else FPV_ADS_OFFSET
		var local_off := hip_off.lerp(ads_off, _fpv_ads_blend)
		local_off += Vector3(_fpv_sway.x, _fpv_sway.y + _fpv_land_bob, 0.0) + bob_off
		# Sprint cant across chest + roll/vault tuck (mirrored cleanly in Left-Handed Mode)
		if _fpv_sprint_blend > 0.001:
			var sp_shift := Vector3(-0.045 * fpv_lh_sign, -0.045, 0.02) if pistol else Vector3(-0.075 * fpv_lh_sign, -0.055, 0.03)
			local_off += sp_shift * _fpv_sprint_blend
		if _fpv_roll_tuck > 0.001:
			local_off += Vector3(0.0, -0.18, 0.08) * _fpv_roll_tuck

		var local_rot := Basis.IDENTITY
		if _fpv_sprint_blend > 0.001:
			var sp_yaw := deg_to_rad(18.0 if pistol else 26.0) * _fpv_sprint_blend * fpv_lh_sign
			var sp_pitch := deg_to_rad(-16.0 if pistol else -14.0) * _fpv_sprint_blend
			var sp_roll := deg_to_rad(12.0 if pistol else 16.0) * _fpv_sprint_blend * fpv_lh_sign
			local_rot = local_rot * Basis.from_euler(Vector3(sp_pitch, sp_yaw, sp_roll))
		if _fpv_roll_tuck > 0.001:
			local_rot = local_rot * Basis.from_euler(Vector3(-0.55 * _fpv_roll_tuck, 0.0, 0.25 * _fpv_roll_tuck * fpv_lh_sign))
		# Subtle sway tilt
		local_rot = local_rot * Basis.from_euler(Vector3(_fpv_sway.y * 1.4, -_fpv_sway.x * 1.8, -_fpv_sway.x * 2.2))

		pos = cx * local_off
		basis = (cx.basis * local_rot).orthonormalized()
		# Gently converge the FPV barrel toward _aim_point while combat-ready so bolts travel straight down the bore!
		if combat_ready and not is_overheated_now and not is_rolling and not climbing:
			var fpv_muzzle_est := pos + basis * (_pistol_muzzle_local if pistol else _rifle_muzzle_local)
			var to_tgt := _aim_point - fpv_muzzle_est
			if to_tgt.length() >= 2.2:
				var tgt_dir := to_tgt.normalized()
				var cur_fwd := -basis.z
				var conv_ang := cur_fwd.angle_to(tgt_dir)
				if conv_ang > 0.001 and conv_ang <= deg_to_rad(5.5):
					var conv_axis := cur_fwd.cross(tgt_dir)
					if conv_axis.length_squared() > 0.000001:
						basis = (Basis(conv_axis.normalized(), conv_ang) * basis).orthonormalized()
	else:
		if _fpv_hands_root != null and is_instance_valid(_fpv_hands_root) and _fpv_hands_root.visible:
			_fpv_hands_root.visible = false
		pos = global_transform * TPV_READY_OFFSET
		# Always read live Skeleton3D hand bones whenever the skeleton is in-tree (even during MANUAL LOD,
		# paused poses, LAAT boarding, or one-shot transitions — never snap the blaster into mid-air!).
		var has_skel_pose := skeleton != null and is_instance_valid(skeleton) and skeleton.is_inside_tree() and skeleton.find_bone("RightHand") >= 0
		var react_intensity := _hit_react_mod.get_reaction_intensity() if (_hit_react_mod != null and is_instance_valid(_hit_react_mod)) else 0.0
		var used_two_hand := false
		if (not pistol) and has_skel_pose and not combat_ready and not is_rolling and not climbing and react_intensity < 0.20:
			var two_h := compute_two_hand_rifle_transform(skeleton, global_basis.y, get_facing_direction())
			if bool(two_h.get("valid", false)):
				var rp: Vector3 = two_h["r_palm"]
				if rp.distance_to(global_position + Vector3.UP * 1.15) < 1.15:
					var wxf: Transform3D = two_h["transform"]
					pos = wxf.origin
					basis = wxf.basis
					used_two_hand = true
		if not used_two_hand:
			var grip_local := DC17_GRIP_LOCAL if pistol else DC15S_GRIP_LOCAL
			if has_skel_pose and react_intensity >= 0.16:
				# Follow the flailing RightHand bone directly during hit stagger so the blaster whips organically off-guard!
				var h_idx_r := skeleton.find_bone("RightHand")
				var h_xf_r := (skeleton.global_transform * skeleton.get_bone_global_pose(h_idx_r)).orthonormalized()
				var r_info_r := compute_hand_palm_world(skeleton, true)
				var hand_basis := h_xf_r.basis.rotated(h_xf_r.basis.x.normalized(), -PI * 0.5)
				var palm_r: Vector3 = (r_info_r["pos"] as Vector3) if bool(r_info_r.get("valid", false)) else h_xf_r.origin
				pos = palm_r - hand_basis * grip_local
				basis = hand_basis
			else:
				var palm_pos := pos
				var has_palm := false
				if has_skel_pose:
					var r_info := compute_hand_palm_world(skeleton, true)
					if bool(r_info.get("valid", false)):
						var rp2: Vector3 = r_info["pos"]
						if rp2.distance_to(global_position + Vector3.UP * 1.15) < 1.15:
							palm_pos = rp2
							has_palm = true
				elif _hand_attach != null and is_instance_valid(_hand_attach) and _hand_attach.is_inside_tree():
					var hp := _hand_attach.global_position
					if hp.distance_to(global_position + Vector3.UP * 1.25) < 0.9:
						palm_pos = hp
						has_palm = true
				var look := aim
				if is_rolling or climbing:
					look = get_facing_direction()
				elif not combat_ready:
					var dip := 0.28 if pistol else 0.45
					look = (get_facing_direction() + Vector3.DOWN * dip).normalized()
				else:
					# Aim the 3D TPV blaster barrel straight at _aim_point so the laser emerges right down the bore!
					var to_aim_tpv := _aim_point - palm_pos
					if to_aim_tpv.length() >= 1.8 and to_aim_tpv.normalized().dot(aim) > 0.78:
						look = to_aim_tpv.normalized()
				var up := Vector3.UP if absf(look.y) < 0.98 else Vector3.BACK
				basis = Basis.looking_at(look, up)
				if has_palm:
					pos = palm_pos - basis * grip_local
				# Division left-shoulder cheek weld & left-cover peek alignment so left-corner shots clear pillars!
				var want_left_sh: float = 0.0
				if combat_ready and not is_rolling and not climbing:
					var cov_left: bool = cover_system != null and cover_system.in_cover and cover_system.peek_state == "left_peek"
					var cam_left: bool = _has_local_input() and camera_rig != null and is_instance_valid(camera_rig) and camera_rig.get_shoulder_side() < 0.0
					if cov_left or cam_left:
						want_left_sh = 1.0
				if not from_modifier:
					_tpv_left_shoulder_blend = lerpf(_tpv_left_shoulder_blend, want_left_sh, 1.0 - exp(-14.0 * dt))
				if _tpv_left_shoulder_blend > 0.005:
					pos += -global_basis.x * (0.28 * _tpv_left_shoulder_blend)

	# Subtle Battlefront II (2017) Overheat, Vent Slap & Cooling-Fail Jam Weapon Animation (FPV + TPV)
	if _overheat_anim_blend > 0.001:
		var ob := _overheat_anim_blend
		var tremble := sin(_overheat_anim_time * 38.0) * 0.0016 * ob if is_overheated_now else 0.0
		var roll_deg := (21.0 if in_fpv_view else 13.0) * ob * fpv_lh_sign
		var pitch_deg := (6.5 if in_fpv_view else 4.0) * ob
		var yaw_deg := (8.0 if in_fpv_view else 4.0) * ob * fpv_lh_sign
		pos += basis.x * (tremble - (0.018 if in_fpv_view else 0.0) * ob * fpv_lh_sign) + basis.y * ((-0.024 if in_fpv_view else -0.014) * ob) + basis.z * ((0.024 if in_fpv_view else 0.012) * ob)
		basis = (basis * Basis.from_euler(Vector3(deg_to_rad(pitch_deg), deg_to_rad(yaw_deg), deg_to_rad(roll_deg)))).orthonormalized()
	if _vent_slap_t > 0.0:
		var su := 1.0 - clampf(_vent_slap_t / VENT_SLAP_DURATION, 0.0, 1.0)
		var bump := pow(sin(su * PI), 1.35)
		pos += basis.y * (-0.022 * bump) + basis.x * (0.014 * bump * fpv_lh_sign)
		basis = (basis * Basis.from_euler(Vector3(deg_to_rad(-6.5 * bump), deg_to_rad(-3.0 * bump * fpv_lh_sign), deg_to_rad(-9.5 * bump * fpv_lh_sign)))).orthonormalized()
	if _vent_jam_t > 0.0:
		var ju := 1.0 - clampf(_vent_jam_t / VENT_JAM_DURATION, 0.0, 1.0)
		var shudder := sin(ju * PI * 4.5) * (1.0 - ju)
		pos += basis.x * (0.012 * shudder) + basis.y * (-0.010 * (1.0 - ju))
		basis = (basis * Basis.from_euler(Vector3(deg_to_rad(-4.0 * absf(shudder)), 0.0, deg_to_rad(11.0 * shudder)))).orthonormalized()

	if _weapon_swap_t > 0.0:
		var swap_u := clampf(_weapon_swap_t / WEAPON_SWAP_DURATION, 0.0, 1.0)
		var dip_k := sin(swap_u * PI)
		pos += basis.y * (-0.12 * dip_k) + basis.z * (0.045 * dip_k)
		basis = basis.rotated(basis.x.normalized(), -0.46 * dip_k)
	var kick_scale := lerpf(1.0, 0.58, _fpv_ads_blend) if in_fpv_view else 1.0
	pos += basis.z * (_kick * (0.032 if pistol else 0.045) * kick_scale)
	basis = basis.rotated(basis.x.normalized(), _kick * (0.072 if pistol else 0.05) * kick_scale)
	_weapon_pivot.global_transform = Transform3D(basis, pos)
	if in_fpv_view:
		_update_fpv_hands(pistol)


func is_desktop_left_handed() -> bool:
	if not is_player_controlled or vr_rig != null:
		return false
	if not _has_local_input():
		return false
	return GameConfig != null and GameConfig.has_method("is_left_handed") and bool(GameConfig.call("is_left_handed"))


func _update_fpv_hands(pistol: bool) -> void:
	if _fpv_hands_root == null or not is_instance_valid(_fpv_hands_root):
		return
	_fpv_hands_root.visible = not is_dead
	if not _fpv_hands_root.visible:
		return
	var is_lh := is_desktop_left_handed()
	var s := -1.0 if is_lh else 1.0
	var grip_hand: VRHandVisual = _fpv_hand_l if is_lh else _fpv_hand_r
	var off_hand: VRHandVisual = _fpv_hand_r if is_lh else _fpv_hand_l
	var slap_k := pow(sin((1.0 - clampf(_vent_slap_t / VENT_SLAP_DURATION, 0.0, 1.0)) * PI), 1.35) if _vent_slap_t > 0.0 else 0.0
	if grip_hand != null and is_instance_valid(grip_hand):
		# Exact identity-calibrated grip seating (matches build_vr_hands.py OpenXR grip centerline)
		# so fingers wrap cleanly around the DC-15S / DC-17 grip with trigger finger inside the guard.
		grip_hand.visible = true
		grip_hand.position = Vector3(0.002 * s, 0.004, 0.004) if pistol else Vector3(0.002 * s, -0.002, 0.004)
		grip_hand.rotation_degrees = Vector3(4.0, 0.0, 0.0) if pistol else Vector3(2.0, 0.0, 0.0)
		grip_hand.set_fpv_pose_mode("pistol_grip")
		grip_hand.set_grip_pose(0.96, 0.92 if _want_fire else 0.16, true)
	if off_hand != null and is_instance_valid(off_hand):
		if pistol:
			var vent_k := clampf(maxf(_overheat_anim_blend, slap_k), 0.0, 1.0)
			off_hand.visible = vent_k > 0.03
			if off_hand.visible:
				var rest_p := Vector3(-0.18 * s, -0.26, 0.02)
				var hover_p := Vector3(-0.056 * s, 0.028, -0.072)
				var tap_p := Vector3(-0.022 * s, 0.038, -0.072)
				var p_l := rest_p.lerp(hover_p, vent_k).lerp(tap_p, slap_k)
				off_hand.position = p_l
				off_hand.rotation_degrees = Vector3(22.0, -34.0 * s, -24.0 * s)
				off_hand.set_fpv_pose_mode("vent_open")
				off_hand.set_grip_pose(lerpf(0.28, 0.72, slap_k), 0.25, false)
		else:
			off_hand.visible = true
			# Forend cradle extends smoothly from bottom-off-side up beneath the DC-15S handguard with open C-grip.
			var ads_drop := Vector3(0.0, -0.012, 0.012) * _fpv_ads_blend
			var fore_p := Vector3(-0.008 * s, 0.024, -0.228) + ads_drop
			var fore_r := Vector3(14.0, -20.0 * s, -76.0 * s)
			var vent_p := Vector3(-0.058 * s, 0.042, -0.140)
			var vent_r := Vector3(18.0, -34.0 * s, -24.0 * s)
			var slap_p := Vector3(-0.022 * s, 0.050, -0.140)
			var k_v := _overheat_anim_blend
			var base_p := fore_p.lerp(vent_p, k_v)
			off_hand.position = base_p.lerp(slap_p, slap_k)
			off_hand.rotation_degrees = fore_r.lerp(vent_r, maxf(k_v, slap_k))
			var venting := k_v >= 0.35 or slap_k >= 0.2
			off_hand.set_fpv_pose_mode("vent_open" if venting else "forend_cradle")
			var curl := lerpf(0.88, 0.36, k_v)
			off_hand.set_grip_pose(lerpf(curl, 0.76, slap_k), 0.80, not venting)


func _update_thermal_glow(heat_st: Dictionary, pistol: bool) -> void:
	if _thermal_glow == null or not is_instance_valid(_thermal_glow):
		return
	if is_dead:
		_thermal_glow.visible = false
		_thermal_glow.light_energy = 0.0
		if is_instance_valid(_thermal_vent_mesh):
			_thermal_vent_mesh.visible = false
		if is_instance_valid(_thermal_steam):
			_thermal_steam.emitting = false
		return
	_thermal_glow.position = Vector3(0.0, 0.098 if pistol else 0.115, -0.145 if pistol else -0.34)
	if _thermal_vent_mesh != null and is_instance_valid(_thermal_vent_mesh):
		_thermal_vent_mesh.position = Vector3(0.0, 0.094 if pistol else 0.106, -0.135 if pistol else -0.31)
		_thermal_vent_mesh.scale = Vector3(0.55, 0.70, 0.36) if pistol else Vector3.ONE
	if _thermal_steam != null and is_instance_valid(_thermal_steam):
		_thermal_steam.position = Vector3(0.0, 0.102 if pistol else 0.122, -0.135 if pistol else -0.32)
		_thermal_steam.emission_box_extents = Vector3(0.010, 0.005, 0.036) if pistol else Vector3(0.016, 0.006, 0.085)

	var heat_v := float(heat_st["heat"])
	var overheated := bool(heat_st["overheated"])
	var manual_flushing := float(heat_st["manual_flush_t"]) > 0.0
	var sup_t := float(heat_st["super_cool_t"])
	var sf := float(heat_st["cool_success_flash"])
	var ff := float(heat_st["cool_fail_flash"])

	var glow_col := Color(1.0, 0.34, 0.06)
	var glow_e := 0.0
	var strip_e := 0.0
	var strip_alpha := 0.0
	var want_steam := false
	var steam_col := Color(0.95, 0.88, 0.80, 0.28)

	if sf > 0.02:
		var k_sf := clampf(sf / 0.45, 0.0, 1.0)
		glow_col = Color(1.0, 0.84, 0.24) if sup_t > 0.0 else Color(0.28, 0.86, 1.0)
		glow_e = k_sf * 0.80
		strip_e = k_sf * 4.5
		strip_alpha = k_sf * 0.92
		want_steam = true
		steam_col = Color(1.0, 0.92, 0.62, 0.34) if sup_t > 0.0 else Color(0.68, 0.94, 1.0, 0.34)
	elif sup_t > 0.01:
		var pulse := 0.82 + 0.18 * sin(_overheat_anim_time * 10.0)
		glow_col = Color(1.0, 0.80, 0.20)
		glow_e = 0.40 * pulse * clampf(sup_t / 0.8, 0.25, 1.0)
		strip_e = 2.8 * pulse * clampf(sup_t / 0.8, 0.3, 1.0)
		strip_alpha = 0.82
		want_steam = false
	elif overheated:
		var prog := float(heat_st["overheat_progress"])
		var pulse2 := 0.84 + 0.16 * sin(_overheat_anim_time * 16.0)
		glow_col = Color(1.0, 0.16, 0.08) if ff > 0.02 else Color(1.0, 0.34, 0.06)
		glow_e = (0.25 + 0.50 * prog) * pulse2
		strip_e = (1.6 + 3.4 * prog) * pulse2
		strip_alpha = clampf(0.45 + 0.50 * prog, 0.0, 0.95)
		want_steam = true
		steam_col = Color(1.0, 0.72, 0.54, 0.32) if ff > 0.02 else Color(0.95, 0.86, 0.76, 0.28)
	elif manual_flushing:
		glow_col = Color(0.42, 0.86, 1.0)
		glow_e = 0.36
		strip_e = 2.2
		strip_alpha = 0.70
		want_steam = true
		steam_col = Color(0.75, 0.92, 1.0, 0.28)
	elif heat_v > 0.58:
		var hot_k := clampf((heat_v - 0.58) / 0.42, 0.0, 1.0)
		glow_col = Color(1.0, 0.42, 0.10)
		glow_e = hot_k * 0.36
		strip_e = hot_k * 2.4
		strip_alpha = hot_k * 0.75
		if heat_v >= 0.65:
			want_steam = true
			steam_col = Color(0.95, 0.90, 0.84, 0.14 + 0.14 * hot_k)

	_thermal_glow.light_color = glow_col
	_thermal_glow.light_energy = glow_e
	_thermal_glow.visible = glow_e > 0.01
	if _thermal_vent_mesh != null and is_instance_valid(_thermal_vent_mesh) and _thermal_vent_mat != null:
		_thermal_vent_mat.emission = glow_col
		_thermal_vent_mat.emission_energy_multiplier = strip_e
		_thermal_vent_mat.albedo_color = Color(glow_col.r * 0.45, glow_col.g * 0.35, glow_col.b * 0.25, strip_alpha)
		_thermal_vent_mesh.visible = strip_e > 0.05
	if _thermal_steam != null and is_instance_valid(_thermal_steam):
		_thermal_steam.color = steam_col
		_thermal_steam.emitting = want_steam and (is_player_controlled or is_first_person)


# -----------------------------------------------------------------------------
# Capsule / stance
# -----------------------------------------------------------------------------

func _update_capsule() -> void:
	var crouch := _crouch_toggle or _vr_wall_crouched
	if cover_system != null and cover_system.in_cover and not _cover_res.is_empty():
		crouch = str(_cover_res.get("stance", "stand")) == "crouch"
	var want_small := crouch or is_rolling or is_sliding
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

func _trigger_thermal_cooling_ticks() -> void:
	_thermal_ticks_triggered += 1
	if AudioManager != null and AudioManager.has_method("play_thermal_cooling_ticks"):
		AudioManager.play_thermal_cooling_ticks(self)


func _update_animation() -> void:
	if anim_player == null or is_dead:
		return
	if climb_vault.is_active() or is_rolling or _melee_t > 0.0:
		return
	var hs := Vector2(velocity.x, velocity.z).length()
	if is_turning_in_place() and hs < 0.35 and is_on_floor() and not is_crouching and not cover_system.in_cover:
		return
	if _current_anim != "" and is_anim_playing() and _is_one_shot(_current_anim):
		# Allow cover_enter/cover_exit to break responsively if the Trooper peeks or starts sprinting!
		var is_cover_trans := _current_anim == "trooper_cover_enter" or _current_anim == "trooper_cover_exit"
		var cancel_trans := is_cover_trans and ((cover_system.in_cover and (str(_cover_res.get("peek", "none")) != "none" or absf(float(_cover_res.get("lateral", 0.0))) > 0.15)) or (not cover_system.in_cover and hs > 1.3))
		if not cancel_trans:
			return
	if is_on_floor() and _current_anim == "trooper_force_thrown":
		_current_anim = ""
	var can_use_bs2d := has_animation_tree() and is_on_floor() and not is_sliding and not is_crouching and not cover_system.in_cover
	if can_use_bs2d:
		var fwd_t := get_facing_direction()
		var right_t := fwd_t.cross(Vector3.UP).normalized()
		var h_vel_t := Vector3(velocity.x, 0.0, velocity.z)
		var fwd_mps := h_vel_t.dot(fwd_t)
		var strafe_mps := h_vel_t.dot(right_t)
		var backpedaling := fwd_mps < -0.25 and absf(fwd_mps) > absf(strafe_mps)
		var label_clip := "trooper_idle_rifle"
		if is_sprinting and hs > 3.9:
			label_clip = "trooper_sprint"
		elif backpedaling and hs > 0.3:
			label_clip = "trooper_walk_back" if has_anim("trooper_walk_back") else "trooper_walk"
		elif hs > 0.3:
			if is_aiming:
				if absf(strafe_mps) > absf(fwd_mps):
					label_clip = "trooper_strafe_r" if strafe_mps > 0.0 else "trooper_strafe_l"
				else:
					label_clip = "trooper_walk"
			elif hs > 3.1:
				label_clip = "trooper_run"
			else:
				label_clip = "trooper_walk"
		elif is_aiming or _ai_aiming or _ai_windup_active or _fire_cd > 0.0:
			label_clip = "trooper_aim_idle"
		_active_loco_clip = label_clip
		var local_mps := Vector2(strafe_mps, fwd_mps)
		var spd_s := compute_locomotion_time_scale(local_mps)
		# v2.2.0 A4: Stationary ADS Quick-Win Fix (no hs > 0.25 gate!) -> stationary aiming/firing/windup holds trooper_aim_idle!
		var upper_active := is_aiming or _ai_aiming or _ai_windup_active or _fire_cd > 0.0
		var upper_clip := "trooper_aim_idle" if upper_active else ""
		var upper_w := 0.90 if upper_active else 0.0
		update_locomotion_blend_space(local_mps, spd_s, label_clip, upper_clip, upper_w)
		return
	var names: PackedStringArray
	if not is_on_floor() and velocity.y < -5.5:
		names = ["trooper_fall", "trooper_run", "trooper_idle_rifle"]
	elif is_sliding:
		names = ["trooper_crouch_walk", "trooper_crouch_idle"]
	elif cover_system.in_cover and not _cover_res.is_empty():
		var low := str(_cover_res.get("type", "low")) == "low"
		var peek := str(_cover_res.get("peek", "none"))
		var lat := float(_cover_res.get("lateral", 0.0))
		var c2c_dashing: bool = bool(_cover_res.get("c2c_dashing", false))
		var approaching: bool = bool(_cover_res.get("approaching", false))
		var sliding_in: bool = bool(_cover_res.get("c2c_sliding", false)) or bool(_cover_res.get("sliding_in", false))
		var rounding_corner: bool = bool(_cover_res.get("rounding_corner", false))
		if sliding_in:
			names = ["trooper_crouch_walk", "trooper_crouch_idle"]
		elif c2c_dashing:
			names = ["trooper_sprint", "trooper_run", "trooper_crouch_walk"]
		elif approaching:
			var app_dist: float = float(_cover_res.get("approach_dist", 0.0))
			if app_dist > 1.0:
				names = ["trooper_sprint", "trooper_run", "trooper_walk"]
			else:
				names = ["trooper_crouch_walk", "trooper_run"]
		elif rounding_corner:
			names = ["trooper_crouch_walk", "trooper_walk"] if low else ["trooper_walk", "trooper_strafe_r"]
		elif peek == "top_peek":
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
	elif is_sprinting and hs > 3.9:
		names = ["trooper_sprint", "trooper_run", "trooper_walk"]
	elif hs > 0.3:
		if is_aiming:
			var local := global_transform.basis.inverse() * Vector3(velocity.x, 0.0, velocity.z)
			if absf(local.x) > absf(local.z):
				names = ["trooper_strafe_r" if local.x > 0.0 else "trooper_strafe_l", "trooper_walk"]
			else:
				names = ["trooper_walk"]
		elif hs > 3.1:
			names = ["trooper_run", "trooper_sprint", "trooper_walk"]
		else:
			names = ["trooper_walk", "trooper_run"]
	elif is_aiming or _ai_aiming or _ai_windup_active or _fire_cd > 0.0:
		names = ["trooper_aim_idle", "trooper_idle_rifle", "trooper_idle"]
	else:
		names = ["trooper_idle_rifle", "trooper_idle"]
	var chosen := play_first_available(names, 0.16)
	if chosen != "":
		_active_loco_clip = chosen
	var ref_spd := get_anim_ground_speed(chosen, 0.0)
	if ref_spd > 0.1 and hs > 0.3:
		set_anim_speed_scale(clampf(hs / ref_spd, 0.65, 1.35))
	else:
		set_anim_speed_scale(1.0)


## Plays the first available one-shot clip, time-scaled to `duration` seconds (optionally clamped for natural pacing).
func _play_synced(names: Array, duration: float, blend: float = 0.08, min_scale: float = 0.5, max_scale: float = 2.5) -> void:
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
			speed = clampf(anim.length / duration, min_scale, max_scale)
		set_anim_speed_scale(speed)
		play_anim(anim_name, blend, true)
		return


func _is_one_shot(anim_name: String) -> bool:
	if anim_player != null and anim_player.has_animation(anim_name):
		var a: Animation = anim_player.get_animation(anim_name)
		if a != null and a.loop_mode != Animation.LOOP_NONE:
			return false
	for word in ["dodge_roll", "vault", "climb", "melee", "jump", "hop", "hit_react", "stagger", "getup", "cover_enter", "cover_exit", "turn_90"]:
		if anim_name.contains(word):
			return true
	return false


func _update_footsteps(delta: float) -> void:
	var hs := Vector2(velocity.x, velocity.z).length()
	if not is_on_floor() or hs < 0.8 or is_rolling:
		_footstep_t = 0.0
		reset_metadata_footsteps()
		return
	var local_fpv := is_first_person and _has_local_input()
	var is_local_player := is_player_controlled and _has_local_input()
	var interval := 0.48 if local_fpv else 0.42
	if is_sprinting:
		interval = 0.34 if local_fpv else 0.30
	elif is_crouching:
		interval = 0.64 if local_fpv else 0.60
	var fire_step := false
	var step_side := advance_metadata_footsteps(_active_loco_clip, delta, _current_loco_scale)
	if step_side == "__NO_META__":
		_footstep_t += delta
		if _footstep_t >= interval:
			_footstep_t = 0.0
			fire_step = true
	elif not step_side.is_empty():
		fire_step = true
	if fire_step:
		if AudioManager != null and AudioManager.has_method("play_trooper_footstep_layered"):
			AudioManager.play_trooper_footstep_layered(global_position, "", is_sprinting, is_local_player)
		else:
			var vol_db := (FPV_FOOTSTEP_CROUCH_DB if is_crouching else FPV_FOOTSTEP_WALK_DB) if local_fpv else (-23.0 if is_crouching else -18.0)
			AudioManager.play_footstep("trooper", global_position, vol_db, 0.1)


# -----------------------------------------------------------------------------
# Signals
# -----------------------------------------------------------------------------

func _on_cover_entered(info: Dictionary) -> void:
	in_cover = true
	_crouch_toggle = false
	_c2c_was_sliding = false
	if not is_dead and not is_rolling and not is_sliding and has_anim("trooper_cover_enter"):
		set_anim_speed_scale(1.0)
		play_anim("trooper_cover_enter", 0.15, true)
	if _has_local_input() and vr_rig == null and camera_rig != null and is_instance_valid(camera_rig):
		if not _cover_had_saved_shoulder:
			_cover_saved_shoulder = camera_rig.get_shoulder_side()
			_cover_had_saved_shoulder = true
	cover_changed.emit(true, str(info.get("type", "none")))


func _on_cover_exited(reason: String) -> void:
	in_cover = false
	_cover_res = {}
	_cover_hold_down = false
	_c2c_was_sliding = false
	if not is_dead and not is_rolling and not climb_vault.is_active() and reason != "hit" and reason != "vault" and has_anim("trooper_cover_exit"):
		set_anim_speed_scale(1.0)
		play_anim("trooper_cover_exit", 0.15, true)
	if _has_local_input() and vr_rig == null and camera_rig != null and is_instance_valid(camera_rig):
		if camera_rig.has_method("set_cover_framing"):
			_updating_cover_camera_framing = true
			var keep_mem: bool = (GameConfig.get("shoulder_swap_memory") == true) if ("shoulder_swap_memory" in GameConfig) else true
			var auto_sh: bool = (GameConfig.get("auto_shoulder_cover") == true) if ("auto_shoulder_cover" in GameConfig) else true
			var exit_side: float = 1.0 if not keep_mem else _cover_saved_shoulder
			camera_rig.call("set_cover_framing", false, "none", "none", 0.0, exit_side)
			if not keep_mem:
				if camera_rig.has_method("set_shoulder_side"):
					camera_rig.call("set_shoulder_side", 1.0)
			elif auto_sh and _cover_had_saved_shoulder and camera_rig.has_method("set_shoulder_side"):
				camera_rig.call("set_shoulder_side", _cover_saved_shoulder)
			_updating_cover_camera_framing = false
		_cover_had_saved_shoulder = false
	cover_changed.emit(false, "none")


func _on_cover_dash_started(_dest_info: Dictionary, _path: PackedVector3Array) -> void:
	_cancel_grenade_aim()
	_c2c_was_sliding = false
	VfxManager.spawn_spark_burst(global_position + Vector3.UP * 0.06, DUST_COLOR, 7, Vector3.UP, 36.0)
	if _has_local_input() and camera_rig != null and is_instance_valid(camera_rig) and camera_rig.has_method("add_fov_punch"):
		camera_rig.call("add_fov_punch", 3.0)


func _on_cover_dash_finished(completed: bool, _reason: String) -> void:
	_c2c_was_sliding = false
	if completed:
		VfxManager.spawn_spark_burst(global_position + Vector3.UP * 0.06, DUST_COLOR, 10, Vector3.UP, 42.0)
		if _has_local_input() and camera_rig != null and is_instance_valid(camera_rig) and camera_rig.has_method("add_landing_dip"):
			camera_rig.call("add_landing_dip", 0.10)


func _on_climb_vault_started(action_type: String, info: Dictionary) -> void:
	_cancel_grenade_aim()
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
	# v2.2.0 A4: Smooth 0.10 s yaw interpolation instead of instantaneous rotation snap!
	_vault_yaw_start = rotation.y
	_vault_yaw_target = atan2(-f.x, -f.z)
	_vault_yaw_elapsed = 0.0
	_vault_yaw_active = true
	var arc_dur: float = climb_vault.get_duration() if climb_vault.has_method("get_duration") else (ClimbVaultSystem.VAULT_DURATION if action_type == "vault" else ClimbVaultSystem.CLIMB_DURATION)
	if action_type == "vault":
		# Properly paced trooper_vault_low (0.50 s) near natural ~1.0x speed (no 2.1x squash!)
		_play_synced(["trooper_vault_low", "trooper_vault"], arc_dur, 0.08, 0.85, 1.25)
		if _vault_preserved_sprint and _has_local_input() and camera_rig != null and is_instance_valid(camera_rig) and camera_rig.has_method("add_fov_punch"):
			camera_rig.call("add_fov_punch", 2.0)
	else:
		# Properly paced trooper_climb_high (0.75 s) near natural ~1.0x speed!
		_play_synced(["trooper_climb_high", "trooper_climb", "trooper_mantle"], arc_dur, 0.08, 0.85, 1.25)
	_update_capsule()


func _on_climb_vault_finished(action_type: String) -> void:
	_vault_yaw_active = false
	collision_mask = LAYER_WORLD if is_dead else (_climb_saved_mask if _climb_saved_mask != 0 else CHARACTER_COLLISION_MASK)
	_current_anim = ""
	if not is_dead:
		if action_type == "vault" and _vault_preserved_sprint:
			is_sprinting = true
			var exit_spd: float = climb_vault.get_exit_speed() if climb_vault.has_method("get_exit_speed") else 4.2
			var fwd_v: Vector3 = get_facing_direction()
			velocity.x = fwd_v.x * exit_spd
			velocity.z = fwd_v.z * exit_spd
		_vault_preserved_sprint = false
		if _has_local_input() and camera_rig != null and is_instance_valid(camera_rig) and camera_rig.has_method("add_landing_dip"):
			camera_rig.call("add_landing_dip", 0.11)
		if AudioManager != null and AudioManager.has_method("play_trooper_footstep_layered"):
			AudioManager.play_trooper_footstep_layered(global_position, "", true, is_player_controlled and _has_local_input())
		else:
			AudioManager.play_footstep("trooper", global_position, -17.0, 0.08)
		_update_animation()


func get_trooper_v220_anim_telemetry() -> Dictionary:
	return {
		"active_loco_clip": _active_loco_clip,
		"additive_recoil_count": _additive_recoil_count,
		"thermal_ticks_triggered": _thermal_ticks_triggered,
		"last_hit_anim": _last_hit_anim_played,
		"vault_yaw_active": _vault_yaw_active,
		"vault_yaw_blend_sec": VAULT_YAW_BLEND_SEC,
	}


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
	return _muzzle.global_position if is_instance_valid(_muzzle) else get_aim_origin()


func get_flashlight_position() -> Vector3:
	return _flashlight.global_position if is_instance_valid(_flashlight) else get_aim_origin()


func get_flashlight_direction() -> Vector3:
	if is_instance_valid(_flashlight) and _flashlight.is_inside_tree():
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
	_ai_windup_active = false
	_ai_windup_progress = 0.0


## Drives visible AI raise-rifle wind-up telegraph state (forces crisp ADS stance + subtle barrel charge glint).
func ai_set_windup(active: bool, progress: float = 0.0) -> void:
	_ai_windup_active = active
	_ai_windup_progress = clampf(progress, 0.0, 1.0) if active else 0.0


func is_ai_winding_up() -> bool:
	return _ai_windup_active


## Fires one active-weapon bolt if the cooldown allows. Returns true when a bolt was fired.
func ai_try_fire() -> bool:
	_update_aim_target()
	return _try_fire()


func ai_switch_weapon(weapon_id: String) -> bool:
	return equip_weapon(weapon_id, true)


func ai_toggle_weapon() -> String:
	return toggle_weapon()


func ai_is_weapon_overheated(weapon_id: String = "") -> bool:
	return is_weapon_overheated(weapon_id)


func ai_get_weapon_heat(weapon_id: String = "") -> float:
	var wid := active_weapon if weapon_id.is_empty() else weapon_id
	return float(_ensure_weapon_heat_entry(wid)["heat"])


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


## Wave A5 TrooperAI Grenadier hook: calculates exact ballistic arc and spawns ThermalDetonator at target_pos.
func ai_throw_grenade_at(target_pos: Vector3) -> bool:
	if not can_act() or _grenade_cd > 0.0 or not is_inside_tree():
		return false
	var to_tgt: Vector3 = target_pos - global_position
	var flat_to: Vector3 = Vector3(to_tgt.x, 0.0, to_tgt.z)
	var flat_dist: float = flat_to.length()
	if flat_dist < 1.2:
		return false
	var flat_dir: Vector3 = flat_to / flat_dist
	var right_v: Vector3 = flat_dir.cross(Vector3.UP)
	right_v = right_v.normalized() if right_v.length_squared() > 0.0001 else global_basis.x
	var origin: Vector3 = get_aim_origin() + flat_dir * 0.45 + right_v * 0.22 + Vector3.UP * 0.14
	var disp: Vector3 = target_pos - origin
	var horiz: float = Vector2(disp.x, disp.z).length()
	var g: float = ThermalDetonator.GRAVITY
	var flight_t: float = clampf(horiz / 13.5, 0.48, 1.45)
	var launch_vel: Vector3 = Vector3(
		disp.x / flight_t,
		(disp.y + 0.5 * g * flight_t * flight_t) / flight_t,
		disp.z / flight_t
	)
	var spd: float = launch_vel.length()
	if spd > 22.0:
		launch_vel = launch_vel * (22.0 / spd)
	elif spd < 6.0 and spd > 0.01:
		launch_vel = launch_vel * (6.0 / spd)
	ThermalDetonator.play_pin_pull(origin, -7.5)
	var det: ThermalDetonator = _spawn_detonator_with_velocity(origin, launch_vel)
	return det != null


## Wave A5 TrooperAI hook: triggers cover-ripped exposed stumble + hit reaction when cover is lost violently.
func ai_panic_stumble(from_dir: Vector3) -> void:
	if is_dead or is_ragdoll_active():
		return
	_ai_windup_active = false
	_ai_aiming = false
	_want_fire = false
	_cancel_grenade_aim()
	if cover_system != null and cover_system.in_cover:
		cover_system.exit_cover("panic")
	var away: Vector3 = Vector3(from_dir.x, 0.0, from_dir.z)
	if away.length_squared() < 0.0001:
		away = -get_facing_direction()
	else:
		away = away.normalized()
	_panic_stumble_t = 0.55
	stun_timer = maxf(stun_timer, 0.28)
	velocity.x = away.x * 2.6
	velocity.z = away.z * 2.6
	if _hit_react_mod != null and is_instance_valid(_hit_react_mod):
		_hit_react_mod.apply_hit_impulse(self, get_chest_position(), away * 3.8, away, "light", 10.0)
	if _pain_sfx_cd <= 0.0:
		_pain_sfx_cd = 0.55
		AudioManager.play_3d("clone_pain", global_position + Vector3.UP * EYE_HEIGHT, -5.5, 0.08)
	VfxManager.spawn_spark_burst(global_position + Vector3.UP * 0.08, DUST_COLOR, 7, Vector3.UP, 38.0)


## Wave A5 TrooperAI hook: triggers tactical knee-slide into cover along dir.
func ai_slide(dir: Vector3) -> bool:
	return start_slide(dir)


# -----------------------------------------------------------------------------
# Procedural AAA VFX Meshes & Shaders (Muzzle Star-Cross, Beveled Louvered Vents, Grenade Arc)
# -----------------------------------------------------------------------------

static func _get_muzzle_star_shader() -> Shader:
	if _muzzle_star_shader != null:
		return _muzzle_star_shader
	var sh := Shader.new()
	sh.code = """
shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_disabled, shadows_disabled;

uniform vec3 core_color : source_color = vec3(0.95, 0.99, 1.0);
uniform vec3 tint_color : source_color = vec3(0.32, 0.78, 1.0);
uniform float intensity : hint_range(0.0, 2.0) = 1.0;

void fragment() {
	vec2 p = UV * 2.0 - vec2(1.0);
	float d = length(p);
	// Tapered plasma star-cross spikes + incandescent nozzle core (zero hard quad edges).
	float core = exp(-d * d * 7.5);
	float cross_h = exp(-abs(p.y) * 9.5) * exp(-abs(p.x) * 2.1);
	float cross_v = exp(-abs(p.x) * 9.5) * exp(-abs(p.y) * 2.1);
	float radial_mask = smoothstep(1.0, 0.25, d);
	float shape = clamp(core * 1.15 + max(cross_h, cross_v) * 0.85, 0.0, 1.35) * radial_mask;
	vec3 col = mix(tint_color, core_color, clamp(core * 1.1, 0.0, 1.0));
	ALBEDO = col * (3.6 * intensity);
	ALPHA = clamp(shape * intensity, 0.0, 1.0);
}
"""
	_muzzle_star_shader = sh
	return sh


static func _get_muzzle_star_mesh() -> ArrayMesh:
	if _muzzle_star_mesh != null:
		return _muzzle_star_mesh
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	# Plane 1: Horizontal axial flare fin extending along -Z from nozzle.
	_add_quad(st, Vector3(-0.044, 0.0, 0.012), Vector3(0.044, 0.0, 0.012), Vector3(0.044, 0.0, -0.175), Vector3(-0.044, 0.0, -0.175))
	# Plane 2: Vertical axial flare fin (90 deg cross) extending along -Z.
	_add_quad(st, Vector3(0.0, -0.044, 0.012), Vector3(0.0, 0.044, 0.012), Vector3(0.0, 0.044, -0.175), Vector3(0.0, -0.044, -0.175))
	# Plane 3: Front orthogonal 4-point starburst disc right at nozzle aperture.
	_add_quad(st, Vector3(-0.088, -0.088, -0.018), Vector3(0.088, -0.088, -0.018), Vector3(0.088, 0.088, -0.018), Vector3(-0.088, 0.088, -0.018))
	# Plane 4: 45-degree diagonal accent star disc slightly forward for rich 3D volume from all angles.
	var r45: float = 0.064
	_add_quad(st, Vector3(0.0, -r45, -0.032), Vector3(r45, 0.0, -0.032), Vector3(0.0, r45, -0.032), Vector3(-r45, 0.0, -0.032))
	st.generate_normals()
	_muzzle_star_mesh = st.commit()
	return _muzzle_star_mesh


static func _get_thermal_vent_slat_mesh() -> ArrayMesh:
	if _vent_slat_mesh != null:
		return _vent_slat_mesh
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	# 5 beveled louvered thermal cooling vent slats replacing the primitive single BoxMesh.
	var slat_count: int = 5
	var total_z: float = 0.140
	var half_x: float = 0.018
	var top_x: float = 0.014
	var slat_h: float = 0.009
	var pitch_z: float = total_z / float(slat_count)
	var slat_len: float = pitch_z * 0.62
	for i in range(slat_count):
		var zc: float = -total_z * 0.5 + pitch_z * (float(i) + 0.5)
		var z0: float = zc - slat_len * 0.5
		var z1: float = zc + slat_len * 0.5
		var z0t: float = z0 + 0.002
		var z1t: float = z1 - 0.002
		# Beveled top louver ridge + front/back/side chamfers.
		_add_quad(st, Vector3(-top_x, slat_h, z0t), Vector3(top_x, slat_h, z0t), Vector3(top_x, slat_h, z1t), Vector3(-top_x, slat_h, z1t))
		_add_quad(st, Vector3(-half_x, 0.0, z0), Vector3(half_x, 0.0, z0), Vector3(top_x, slat_h, z0t), Vector3(-top_x, slat_h, z0t))
		_add_quad(st, Vector3(half_x, 0.0, z1), Vector3(-half_x, 0.0, z1), Vector3(-top_x, slat_h, z1t), Vector3(top_x, slat_h, z1t))
		_add_quad(st, Vector3(-half_x, 0.0, z1), Vector3(-half_x, 0.0, z0), Vector3(-top_x, slat_h, z0t), Vector3(-top_x, slat_h, z1t))
		_add_quad(st, Vector3(half_x, 0.0, z0), Vector3(half_x, 0.0, z1), Vector3(top_x, slat_h, z1t), Vector3(top_x, slat_h, z0t))
	st.generate_normals()
	_vent_slat_mesh = st.commit()
	return _vent_slat_mesh


static func _add_quad(st: SurfaceTool, v0: Vector3, v1: Vector3, v2: Vector3, v3: Vector3) -> void:
	st.set_uv(Vector2(0.0, 0.0)); st.add_vertex(v0)
	st.set_uv(Vector2(1.0, 0.0)); st.add_vertex(v1)
	st.set_uv(Vector2(1.0, 1.0)); st.add_vertex(v2)
	st.set_uv(Vector2(0.0, 0.0)); st.add_vertex(v0)
	st.set_uv(Vector2(1.0, 1.0)); st.add_vertex(v2)
	st.set_uv(Vector2(0.0, 1.0)); st.add_vertex(v3)


static func _get_grenade_arc_shader() -> Shader:
	if _grenade_arc_shader != null:
		return _grenade_arc_shader
	var sh := Shader.new()
	sh.code = """
shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_disabled, shadows_disabled;

uniform vec4 arc_color : source_color = vec4(1.0, 0.56, 0.14, 0.90);
uniform float arc_length : hint_range(1.0, 30.0) = 8.0;

void fragment() {
	float edge_x = 1.0 - smoothstep(0.35, 0.98, abs(UV.x * 2.0 - 1.0));
	float flow = fract(UV.y * (arc_length * 2.2) - TIME * 3.8);
	float dash = smoothstep(0.10, 0.22, flow) * (1.0 - smoothstep(0.58, 0.72, flow));
	float ends = smoothstep(0.0, 0.05, UV.y) * smoothstep(1.0, 0.92, UV.y);
	float alpha = edge_x * (0.24 + 0.76 * dash) * ends * arc_color.a;
	ALBEDO = arc_color.rgb * (1.25 + 0.55 * dash);
	ALPHA = clamp(alpha, 0.0, 0.96);
}
"""
	_grenade_arc_shader = sh
	return sh


static func _get_blast_ring_shader() -> Shader:
	if _blast_ring_shader != null:
		return _blast_ring_shader
	if ResourceLoader.exists(BLAST_RING_SHADER_PATH):
		_blast_ring_shader = load(BLAST_RING_SHADER_PATH) as Shader
	return _blast_ring_shader


static func _get_blast_ring_quad() -> QuadMesh:
	if _blast_ring_quad != null:
		return _blast_ring_quad
	_blast_ring_quad = QuadMesh.new()
	var diam: float = ThermalDetonator.BLAST_RADIUS * 2.0
	_blast_ring_quad.size = Vector2(diam, diam)
	return _blast_ring_quad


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
	if not is_instance_valid(node) or not is_instance_valid(space):
		return result
	var first := true
	var inv := space.global_transform.affine_inverse()
	var stack: Array = [node]
	while not stack.is_empty():
		var raw_n: Variant = stack.pop_back()
		if not is_instance_valid(raw_n) or not (raw_n is Node):
			continue
		var n := raw_n as Node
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


static func _local_pos_in_ancestor(node: Node3D, ancestor: Node3D) -> Vector3:
	var xf := Transform3D.IDENTITY
	var cur: Node = node
	while is_instance_valid(cur) and cur != ancestor:
		if cur is Node3D:
			xf = (cur as Node3D).transform * xf
		cur = cur.get_parent()
	return xf.origin


static func _vec3(v: Variant, fallback: Vector3) -> Vector3:
	if v is Vector3:
		return v
	if v is Array and (v as Array).size() >= 3:
		return Vector3(float(v[0]), float(v[1]), float(v[2]))
	if v is Dictionary and (v as Dictionary).has("x"):
		return Vector3(float(v.get("x", 0.0)), float(v.get("y", 0.0)), float(v.get("z", 0.0)))
	return fallback


## Post-animation SkeletonModifier3D for Phase II Clone Troopers:
## 1) Transitions cleanly between two-handed rifle and one-handed DC-17 pistol / vent-flush stances.
## 2) Runs an analytical 2-bone torso self-collision guard so neither arm, elbow, nor vambrace
##    EVER clips into the bulky Phase II plastoid chestplate or abdomen while preserving exact
##    two-hand DC-15S grip separation.
class PistolStanceModifier extends SkeletonModifier3D:
	# Anatomical Phase II Torso Armor exclusion ellipsoid in Spine2 local space
	# (measured on clone_501st.glb: chestplate |X|<=0.220, frontZ<=+0.191; abdomen |X|<=0.198, frontZ<=+0.172)
	# inflated by bicep/elbow/vambrace armor radius (~0.058 m) so arm bones & meshes stay strictly outside!
	const TORSO_CENTER_Z := 0.015
	const TORSO_Y_MIN := -0.36
	const TORSO_Y_MAX := 0.14
	const TORSO_ARM_RX := 0.258
	const TORSO_ARM_RZ := 0.244
	const TORSO_HAND_RX := 0.226
	const TORSO_HAND_RZ := 0.232

	var pistol_weight: float = 0.0
	var aim_weight: float = 0.0
	var vent_weight: float = 0.0
	var arm_clearance_enabled: bool = true
	var on_modified: Callable = Callable()
	var _spine2_idx: int = -1
	var _l_arm_idx: int = -1
	var _l_forearm_idx: int = -1
	var _l_hand_idx: int = -1
	var _r_arm_idx: int = -1
	var _r_forearm_idx: int = -1
	var _r_hand_idx: int = -1
	var _cached_skel_id: int = 0

	func _cache_bones(skel: Skeleton3D) -> void:
		var sid := skel.get_instance_id()
		if sid == _cached_skel_id:
			return
		_cached_skel_id = sid
		_spine2_idx = skel.find_bone("Spine2")
		_l_arm_idx = skel.find_bone("LeftArm")
		_l_forearm_idx = skel.find_bone("LeftForeArm")
		_l_hand_idx = skel.find_bone("LeftHand")
		_r_arm_idx = skel.find_bone("RightArm")
		_r_forearm_idx = skel.find_bone("RightForeArm")
		_r_hand_idx = skel.find_bone("RightHand")

	func _process_modification_with_delta(_delta: float) -> void:
		var need_stance := pistol_weight > 0.001 or vent_weight > 0.001
		if not need_stance and not arm_clearance_enabled:
			return
		var skel := get_skeleton()
		if not is_instance_valid(skel):
			return
		_cache_bones(skel)
		if _spine2_idx < 0:
			return
		var modified := false
		if need_stance:
			var s2_b := skel.get_bone_global_pose(_spine2_idx).basis.orthonormalized()
			# In glTF/Mixamo clone rig: +X is character left, +Y is up, +Z is forward.
			var w := clampf(pistol_weight, 0.0, 1.0)
			var vw := clampf(vent_weight, 0.0, 1.0)
			if w > 0.001:
				var l_upper_dir := (s2_b.x * 0.24 - s2_b.y * 0.95 - s2_b.z * 0.12).normalized()
				var l_lower_dir := (s2_b.x * 0.12 - s2_b.y * 0.72 + s2_b.z * 0.68).normalized()
				if vw > 0.01:
					var v_upper := (s2_b.x * 0.06 - s2_b.y * 0.62 + s2_b.z * 0.78).normalized()
					var v_lower := (-s2_b.x * 0.42 + s2_b.y * 0.18 + s2_b.z * 0.89).normalized()
					l_upper_dir = l_upper_dir.lerp(v_upper, vw * 0.65).normalized()
					l_lower_dir = l_lower_dir.lerp(v_lower, vw * 0.75).normalized()
				_align_bone_y(skel, _l_arm_idx, l_upper_dir, w)
				_align_bone_y(skel, _l_forearm_idx, l_lower_dir, w)
				if aim_weight > 0.001:
					var aw := clampf(aim_weight, 0.0, 1.0)
					var r_upper_dir := (-s2_b.x * 0.10 - s2_b.y * 0.34 + s2_b.z * 0.93).normalized()
					var r_lower_dir := (s2_b.x * 0.05 + s2_b.y * 0.08 + s2_b.z * 0.99).normalized()
					_align_bone_y(skel, _r_arm_idx, r_upper_dir, aw * 0.92)
					_align_bone_y(skel, _r_forearm_idx, r_lower_dir, aw * 0.92)
					_align_bone_y(skel, _r_hand_idx, r_lower_dir, aw * 0.92)
				else:
					var r_idle_upper := (-s2_b.x * 0.18 - s2_b.y * 0.80 + s2_b.z * 0.57).normalized()
					var r_idle_lower := (-s2_b.x * 0.04 - s2_b.y * 0.28 + s2_b.z * 0.96).normalized()
					_align_bone_y(skel, _r_arm_idx, r_idle_upper, w * 0.82)
					_align_bone_y(skel, _r_forearm_idx, r_idle_lower, w * 0.82)
					_align_bone_y(skel, _r_hand_idx, r_idle_lower, w * 0.82)
			elif vw > 0.01:
				var vent_fore := (-s2_b.x * 0.62 + s2_b.y * 0.14 + s2_b.z * 0.77).normalized()
				_align_bone_y(skel, _l_forearm_idx, vent_fore, vw * 0.42)
			modified = true

		if arm_clearance_enabled:
			if enforce_arm_torso_clearance_cached(skel, _spine2_idx, _l_arm_idx, _l_forearm_idx, _l_hand_idx, 1.0):
				modified = true
			if enforce_arm_torso_clearance_cached(skel, _spine2_idx, _r_arm_idx, _r_forearm_idx, _r_hand_idx, -1.0):
				modified = true

		# Always notify weapon sync right after Skeleton3D evaluates the current frame's animation
		# (even when arm-torso clearance didn't need to nudge a bone), eliminating 1-frame weapon lag!
		if on_modified.is_valid():
			on_modified.call()

	## Evaluates squared elliptical clearance around the Phase II chestplate & abdomen in Spine2 space.
	## Returns >= 1.0 when safely outside the torso armor envelope, < 1.0 when penetrating.
	static func _torso_ellipsoid_u(p: Vector3, rx: float, rz: float) -> float:
		if p.y < TORSO_Y_MIN or p.y > TORSO_Y_MAX:
			return 2.0
		# Abdomen (y < -0.10) tapers slightly narrower (~6%) than broad upper pectoral plate (y >= 0.0)
		var y_t := clampf((p.y + 0.22) / 0.30, 0.0, 1.0)
		var rx_y := rx * lerpf(0.93, 1.02, y_t)
		var rz_y := rz * lerpf(0.95, 1.02, y_t)
		var dz := p.z - TORSO_CENTER_Z
		var ex := p.x / rx_y
		var ez := dz / rz_y
		return ex * ex + ez * ez

	## Computes minimum clearance along an arm's upper bicep, elbow, and mid-forearm segments.
	static func _arm_min_clearance(s_loc: Vector3, e_loc: Vector3, h_loc: Vector3) -> float:
		var u_min := _torso_ellipsoid_u(e_loc, TORSO_ARM_RX, TORSO_ARM_RZ)
		u_min = minf(u_min, _torso_ellipsoid_u(s_loc.lerp(e_loc, 0.62), TORSO_ARM_RX * 0.94, TORSO_ARM_RZ * 0.94))
		u_min = minf(u_min, _torso_ellipsoid_u(e_loc.lerp(h_loc, 0.40), TORSO_HAND_RX, TORSO_HAND_RZ))
		u_min = minf(u_min, _torso_ellipsoid_u(e_loc.lerp(h_loc, 0.72), TORSO_HAND_RX, TORSO_HAND_RZ))
		u_min = minf(u_min, _torso_ellipsoid_u(h_loc, TORSO_HAND_RX, TORSO_HAND_RZ))
		return u_min

	## Public static helper: guarantees both Left & Right arms clear the Phase II torso armor.
	static func enforce_both_arms_clearance(skel: Skeleton3D) -> bool:
		if skel == null or not is_instance_valid(skel):
			return false
		var s2 := skel.find_bone("Spine2")
		if s2 < 0:
			return false
		var ch_l := enforce_arm_torso_clearance_cached(
			skel, s2, skel.find_bone("LeftArm"), skel.find_bone("LeftForeArm"), skel.find_bone("LeftHand"), 1.0
		)
		var ch_r := enforce_arm_torso_clearance_cached(
			skel, s2, skel.find_bone("RightArm"), skel.find_bone("RightForeArm"), skel.find_bone("RightHand"), -1.0
		)
		if ch_l or ch_r:
			skel.force_update_all_bone_transforms()
		return ch_l or ch_r

	## Analytical 2-bone pole-vector swivel + minimal forward hand push so an arm NEVER clips into the torso
	## while keeping the hand locked on the DC-15S whenever reachable!
	static func enforce_arm_torso_clearance_cached(
		skel: Skeleton3D,
		spine2_idx: int,
		arm_idx: int,
		forearm_idx: int,
		hand_idx: int,
		side_sign: float
	) -> bool:
		if spine2_idx < 0 or arm_idx < 0 or forearm_idx < 0 or hand_idx < 0:
			return false
		var s2_pose := skel.get_bone_global_pose(spine2_idx)
		var s2_inv := s2_pose.affine_inverse()
		var s_g := skel.get_bone_global_pose(arm_idx).origin
		var e_g := skel.get_bone_global_pose(forearm_idx).origin
		var h_g := skel.get_bone_global_pose(hand_idx).origin

		var s_loc := s2_inv * s_g
		var e_loc := s2_inv * e_g
		var h_loc := s2_inv * h_g

		if _arm_min_clearance(s_loc, e_loc, h_loc) >= 1.0:
			return false

		var l1 := s_loc.distance_to(e_loc)
		var l2 := e_loc.distance_to(h_loc)
		if l1 < 0.05 or l2 < 0.05:
			return false

		# Stage 1: If the hand itself sits inside the torso ellipsoid, push it minimally forward/outward.
		var h_tgt := h_loc
		var uh := _torso_ellipsoid_u(h_tgt, TORSO_HAND_RX, TORSO_HAND_RZ)
		if uh < 1.02:
			var push_dir := Vector3(side_sign * 0.35, 0.0, 0.94).normalized()
			for _step in 6:
				h_tgt += push_dir * 0.018
				if _torso_ellipsoid_u(h_tgt, TORSO_HAND_RX, TORSO_HAND_RZ) >= 1.04:
					break

		# Clamp target hand within safe 2-bone reach sphere so elbow triangle always exists.
		var max_reach := (l1 + l2) * 0.985
		var min_reach := absf(l1 - l2) + 0.04
		var sh_vec := h_tgt - s_loc
		var d := sh_vec.length()
		if d > max_reach:
			h_tgt = s_loc + sh_vec * (max_reach / d)
			sh_vec = h_tgt - s_loc
			d = max_reach
		elif d < min_reach:
			return false

		# Stage 2: Exact Law-of-Cosines elbow circle around axis (S -> H_tgt).
		# Swivel the elbow along the circle toward the anatomical outward-forward pole until ALL arm samples clear!
		var axis := sh_vec / d
		var cos_a := clampf((l1 * l1 + d * d - l2 * l2) / (2.0 * l1 * d), -0.999, 0.999)
		var sin_a := sqrt(maxf(0.0, 1.0 - cos_a * cos_a))
		var circle_c := s_loc + axis * (l1 * cos_a)
		var circle_r := l1 * sin_a

		var v_cur := e_loc - circle_c
		v_cur -= axis * v_cur.dot(axis)
		var pole := Vector3(side_sign * 0.92, -0.14, 0.36)
		var v_pole := pole - axis * pole.dot(axis)
		if v_pole.length_squared() < 0.0001:
			v_pole = Vector3(side_sign, 0.0, 0.0) - axis * (axis.x * side_sign)
		v_pole = v_pole.normalized()
		if v_cur.length_squared() < 0.0001:
			v_cur = v_pole
		else:
			v_cur = v_cur.normalized()

		# Smoothly search minimal swivel t in [0..1] along the elbow circle that clears the torso!
		var best_e := circle_c + v_pole * circle_r
		var best_u := _arm_min_clearance(s_loc, best_e, h_tgt)
		var solved_e := best_e
		var found_clear := false
		for k in range(1, 13):
			var frac := float(k) / 12.0
			var cand_dir := v_cur.slerp(v_pole, frac).normalized()
			var cand_e := circle_c + cand_dir * circle_r
			var cand_u := _arm_min_clearance(s_loc, cand_e, h_tgt)
			if cand_u > best_u:
				best_u = cand_u
				best_e = cand_e
			if cand_u >= 1.04:
				solved_e = cand_e
				found_clear = true
				break
		if not found_clear:
			# When the arm is stretched nearly straight across the chest (small elbow swivel radius),
			# gently nudge the hand slightly outward (+X) and toward athletic ready height (+Y) so the
			# elbow circle expands outward cleanly around the Phase II chestplate while keeping 2H grip valid!
			solved_e = best_e
			if best_u < 1.02:
				var orig_z := h_tgt.z
				var max_bend_d := (l1 + l2) * (0.94 if orig_z > 0.42 else 0.85)
				for _n in 8:
					# Prefer gentle outward shift (+X) when hand is already extended forward (e.g. walk clip)
					h_tgt.x += side_sign * (0.018 if orig_z > 0.42 else 0.012)
					if orig_z <= 0.42:
						h_tgt.y = lerpf(h_tgt.y, s_loc.y - 0.16, 0.24)
					else:
						h_tgt.y = lerpf(h_tgt.y, s_loc.y - 0.12, 0.10)
					if h_tgt.z < TORSO_CENTER_Z + TORSO_HAND_RZ + 0.06:
						h_tgt.z += 0.014
					elif orig_z <= 0.42:
						h_tgt.z = lerpf(h_tgt.z, TORSO_CENTER_Z + TORSO_HAND_RZ + 0.09, 0.18)
					sh_vec = h_tgt - s_loc
					d = sh_vec.length()
					if d > max_bend_d:
						h_tgt = s_loc + sh_vec * (max_bend_d / d)
						sh_vec = h_tgt - s_loc
						d = max_bend_d
					if d < min_reach:
						break
					axis = sh_vec / d
					cos_a = clampf((l1 * l1 + d * d - l2 * l2) / (2.0 * l1 * d), -0.999, 0.999)
					sin_a = sqrt(maxf(0.0, 1.0 - cos_a * cos_a))
					circle_c = s_loc + axis * (l1 * cos_a)
					circle_r = l1 * sin_a
					v_pole = pole - axis * pole.dot(axis)
					if v_pole.length_squared() > 0.0001:
						solved_e = circle_c + v_pole.normalized() * circle_r
					if _arm_min_clearance(s_loc, solved_e, h_tgt) >= 1.04:
						break

		# Stage 3: Transform solved bone directions back to skeleton space & align upper arm + forearm cleanly!
		var s2_b := s2_pose.basis.orthonormalized()
		var upper_dir_skel := (s2_b * (solved_e - s_loc)).normalized()
		var lower_dir_skel := (s2_b * (h_tgt - solved_e)).normalized()
		_align_bone_y(skel, arm_idx, upper_dir_skel, 1.0)
		_align_bone_y(skel, forearm_idx, lower_dir_skel, 1.0)
		return true

	static func _align_bone_y(skel: Skeleton3D, bone_idx: int, target_dir: Vector3, weight: float) -> void:
		if bone_idx < 0 or weight <= 0.001:
			return
		var parent_idx := skel.get_bone_parent(bone_idx)
		if parent_idx < 0:
			return
		var cur_g := skel.get_bone_global_pose(bone_idx).basis.orthonormalized()
		var cur_dir := cur_g.y.normalized()
		if cur_dir.dot(target_dir) > 0.9999:
			return
		var dq := Quaternion(cur_dir, target_dir)
		var target_g := (Basis(dq) * cur_g).orthonormalized()
		var p_b := skel.get_bone_global_pose(parent_idx).basis.orthonormalized()
		var target_local_q := (p_b.transposed() * target_g).orthonormalized().get_rotation_quaternion()
		var cur_local_q := skel.get_bone_pose_rotation(bone_idx)
		skel.set_bone_pose_rotation(bone_idx, cur_local_q.slerp(target_local_q, weight))
		skel.force_update_bone_child_transform(bone_idx)
