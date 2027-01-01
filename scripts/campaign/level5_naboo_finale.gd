class_name Level5NabooFinale
extends Node3D
## Campaign Level 5: Naboo Theed Royal Hangar Reunion & Semi-Scripted Darth Jar Jar Boss Fight (Order 66 v3.0.0).
##
## Features:
## - Full Naboo Theed Royal Hangar (naboo_theed_hangar.glb, emerald marble floor Y = 0.0, sliding
##   HangarBlastDoorLeft / HangarBlastDoorRight with live physics colliders, twin parked N-1 Starfighters,
##   landed ARC-170 Starfighter, warm golden Naboo afternoon sun & Professor Huyang companion).
## - 5 Dramatic Semi-Scripted Phases (100% playable in BOTH VR & Non-VR):
##     1. Reunion with One-Armed Master Mace Windu (mace_windu_one_arm.glb, purple electrum saber in LeftHand)
##        & 2 escalating 501st Clone Trooper ambush waves (4 + 5 clones).
##     2. The Darth Jar Jar Reveal: crimson mist surge, bass drop, blast doors open ±3.6 m, Darth Jar Jar
##        (darth_jar_jar.glb, molten-yellow Sith eyes, crimson double-bladed Sith saberstaff) strides out.
##     3. Joint Boss Duel (One-Armed Mace + Player vs. Darth Jar Jar, 600 HP) with drunken-master lunges
##        and deflectable crimson Force/blaster arcs.
##     4. Scripted Tragedy (< 55% HP / 330 HP): crimson Force lightning & cleave strikes down Master Mace Windu;
##        Mace's glowing Purple Electrum Lightsaber slides across the marble floor inside a pulsing violet
##        Force-beacon ring -> equip to DUAL-WIELD in VR (off-hand physical saber!) or Non-VR (+45% bonus dmg!).
##     5. Climactic Slow-Mo Final Clash Lockup (<= 20 HP, Engine.time_scale = 0.35 for 1.4 s real-time ->
##        shove/attack/auto-break shatters his double-blade in half & restores Engine.time_scale = 1.0!) ->
##        "Army of Meesa Clones" Blast-Door Stinger (doors open ±5.2 m revealing 16 pairs of glowing yellow
##        Sith eyes igniting 16 crimson lightsabers in red strobe darkness while Huyang spools the ARC-170) ->
##        CampaignManager unlocks & sleek Campaign Complete card!
##
## Strictly adheres to AGENTS.md: ZERO trick-name or combo-line overlays anywhere.

signal player_changed(new_player: Node3D)
signal finale_phase_changed(phase_id: int, phase_name: String)
signal mace_purple_saber_equipped()
signal clash_lockup_broken()
signal stinger_revealed(eye_pairs: int)
signal campaign_completed_signal(unlocks: Dictionary)

enum FinalePhase {
	NONE,
	PHASE_1_REUNION_AMBUSH,
	PHASE_2_DARTH_JAR_JAR_REVEAL,
	PHASE_3_JOINT_BOSS_DUEL,
	PHASE_4_MACE_FALL_DUAL_WIELD,
	PHASE_5_CLASH_BREAK_STINGER,
	PHASE_6_CAMPAIGN_COMPLETE,
}

const CAMPAIGN_MANAGER_PATH := "res://scripts/campaign/campaign_manager.gd"
const MAIN_MENU_SCENE_PATH := "res://scenes/ui/main_menu.tscn"
const DOJO_SCENE_PATH := "res://scenes/dojo_arena.tscn"
const LEVEL5_SCENE_PATH := "res://scenes/campaign/level5_naboo_finale.tscn"
const JEDI_SCENE_PATH := "res://scenes/characters/jedi.tscn"
const TROOPER_SCENE_PATH := "res://scenes/characters/trooper.tscn"
const BLASTER_BOLT_SCENE_PATH := "res://scenes/combat/blaster_bolt.tscn"
const JEDI_AI_SCRIPT_PATH := "res://scripts/ai/jedi_ai.gd"
const TROOPER_AI_SCRIPT_PATH := "res://scripts/ai/trooper_ai.gd"
const JEDI_ANIM_LIB_PATH := "res://assets/animations/jedi_anim_lib.glb"
const CINZEL_FONT_PATH := "res://assets/fonts/Cinzel-Variable.ttf"

const NABOO_HANGAR_GLB := "res://assets/environment/naboo_theed_hangar.glb"
const NABOO_N1_GLB := "res://assets/environment/props/naboo_n1_starfighter.glb"
const ARC170_GLB := "res://assets/environment/props/arc170_starfighter.glb"
const HUYANG_GLB := "res://assets/characters/huyang.glb"
const MACE_ONE_ARM_GLB := "res://assets/characters/mace_windu_one_arm.glb"
const DARTH_JAR_JAR_GLB := "res://assets/characters/darth_jar_jar.glb"

const PLAYER_SPAWN_POS := Vector3(0.0, 0.1, 12.0)
const MACE_SPAWN_POS := Vector3(0.0, 0.1, 4.0)
const HUYANG_SPAWN_POS := Vector3(5.5, 0.0, -6.5)
const ARC170_POS := Vector3(8.5, 0.0, -8.5)
const N1_LEFT_POS := Vector3(-8.2, 0.0, 7.5)
const N1_RIGHT_POS := Vector3(8.2, 0.0, 7.5)
const JAR_JAR_REVEAL_START := Vector3(0.0, 0.1, -20.5)
const JAR_JAR_REVEAL_END := Vector3(0.0, 0.1, -10.0)

const BOSS_MAX_HP := 600.0
const BOSS_PHASE4_THRESHOLD_HP := 330.0 # 55% HP triggers Mace Windu's fall & Dual-Wield pickup!
const BOSS_PHASE5_THRESHOLD_HP := 20.0  # <= 20 HP triggers Slow-Mo Final Clash Lockup!
const DUAL_WIELD_BONUS_MULT := 0.45     # +45% Dual-Blade bonus damage!
const CLASH_SLOWMO_SCALE := 0.35
const CLASH_SLOWMO_REAL_DURATION := 1.4
const BLAST_DOOR_REVEAL_OPEN_M := 3.6
const BLAST_DOOR_STINGER_OPEN_M := 5.2
const MEESA_CLONE_PAIR_COUNT := 16

const WAVE_1A_SPAWNS := [
	{"pos": Vector3(-10.5, 0.1, 16.5), "yaw": -2.4},
	{"pos": Vector3(10.5, 0.1, 16.5), "yaw": 2.4},
	{"pos": Vector3(-6.2, 0.1, 18.2), "yaw": -2.9},
	{"pos": Vector3(6.2, 0.1, 18.2), "yaw": 2.9},
]

const WAVE_1B_SPAWNS := [
	{"pos": Vector3(-11.2, 0.1, 2.5), "yaw": -1.55},
	{"pos": Vector3(11.2, 0.1, 2.5), "yaw": 1.55},
	{"pos": Vector3(-10.8, 0.1, -4.5), "yaw": -1.15},
	{"pos": Vector3(10.8, 0.1, -4.5), "yaw": 1.15},
	{"pos": Vector3(0.0, 0.1, 18.4), "yaw": PI},
]

var _world_env: WorldEnvironment = null
var _sun_light: DirectionalLight3D = null
var _env_root: Node3D = null
var _props_root: Node3D = null
var _actors_root: Node3D = null
var _vfx_root: Node3D = null
var _hud: Node = null
var _pause_menu: Node = null

var _player_node: Node3D = null
var _vr_rig: Node3D = null
var _huyang_root: Node3D = null
var _huyang_anim: AnimationPlayer = null
var _mace_windu: JediController = null
var _mace_ai: Node = null
var _darth_jar_jar: JediController = null
var _jar_jar_ai: Node = null
var _jar_jar_reverse_blade: Lightsaber = null
var _active_troopers: Array[Node3D] = []
var _trooper_spawn_counter: int = 0
var _is_quest_mobile: bool = false

# Naboo Blast Doors & Hangar Landmarks
var _blast_door_left: Node3D = null
var _blast_door_right: Node3D = null
var _blast_door_left_base_x: float = 0.0
var _blast_door_right_base_x: float = 0.0
var _blast_door_open_m: float = 0.0
var _blast_door_target_m: float = 0.0
var _crimson_mist_root: Node3D = null
var _crimson_mist_light: OmniLight3D = null
var _arc170_root: Node3D = null
var _arc170_engine_lights: Array[OmniLight3D] = []

# Fallen Mace Purple Saber Pickup & Dual-Wield State
var _fallen_saber_root: Node3D = null
var _fallen_saber_visual: Lightsaber = null
var _fallen_saber_beacon_mat: StandardMaterial3D = null
var _fallen_saber_start: Vector3 = Vector3.ZERO
var _fallen_saber_target: Vector3 = Vector3.ZERO
var _fallen_saber_slide_t: float = 0.0
var _fallen_saber_wait_t: float = 0.0
var _has_mace_purple_saber: bool = false
var _off_hand_saber: Lightsaber = null
var _off_hand_prev_tip: Vector3 = Vector3.ZERO
var _off_hand_has_prev: bool = false
var _off_hand_hit_cd: float = 0.0

# Phase 4/5 Lightning, Clash Lockup & Stinger Nodes
var _lightning_mesh: ImmediateMesh = null
var _lightning_mi: MeshInstance3D = null
var _lightning_timer: float = 0.0
var _lightning_from: Vector3 = Vector3.ZERO
var _lightning_to: Vector3 = Vector3.ZERO

var _clash_flare_root: Node3D = null
var _clash_flare_light: OmniLight3D = null
var _clash_lockup_active: bool = false
var _clash_broken: bool = false
var _clash_start_usec: int = 0
var _clash_prev_dom_pos: Vector3 = Vector3.ZERO
var _clash_has_prev_dom: bool = false

var _stinger_root: Node3D = null
var _stinger_strobe_light: OmniLight3D = null
var _stinger_eye_nodes: Array[Node3D] = []
var _stinger_saber_nodes: Array[MeshInstance3D] = []
var _stinger_triggered: bool = false
var _stinger_elapsed: float = 0.0
var _meesa_clone_eye_pairs: int = 0
var _meesa_clone_sabers_lit: int = 0

# Phase State Machine
var _phase: FinalePhase = FinalePhase.PHASE_1_REUNION_AMBUSH
var _wave1_stage: int = 0 # 0 = Wave 1A, 1 = Wave 1B
var _phase_timer: float = 0.0
var _mace_fallen: bool = false
var _boss_hp: float = BOSS_MAX_HP
var _boss_double_blade_intact: bool = true
var _boss_special_cd: float = 4.5
var _boss_reveal_elapsed: float = 0.0
var _mace_fall_beat_elapsed: float = 0.0
var _mace_fall_beat_active: bool = false
var _final_words_elapsed: float = 0.0
var _final_words_active: bool = false
var _campaign_completed: bool = false
var _recorded_unlocks: Dictionary = {}
var _anim_clock: float = 0.0
var _e_key_prev: bool = false

# Minimal Boss Bar, Subtitle & Campaign Complete Card (ZERO trick/combo text!)
var _overlay_layer: CanvasLayer = null
var _boss_bar_panel: PanelContainer = null
var _boss_bar_fill: ColorRect = null
var _boss_bar_label: Label = null
var _subtitle_panel: PanelContainer = null
var _subtitle_label: Label = null
var _subtitle_timer: float = 0.0
var _fade_rect: ColorRect = null
var _complete_backdrop: ColorRect = null
var _complete_card: PanelContainer = null

var _voice_player: AudioStreamPlayer = null
var _sfx_player: AudioStreamPlayer = null
var _engine_player: AudioStreamPlayer = null
var _rng := RandomNumberGenerator.new()


func _ready() -> void:
	add_to_group("temple_level")
	add_to_group("campaign_level")
	add_to_group("level5_naboo_finale")
	_rng.randomize()
	_is_quest_mobile = GameConfig.is_mobile_renderer() if GameConfig != null else false
	GameConfig.game_mode = "campaign"
	GameConfig.preferred_team = "jedi"
	if MatchManager != null:
		MatchManager.match_active = false
		MatchManager.winner = ""
	Engine.time_scale = 1.0

	_resolve_scene_nodes()
	_setup_naboo_atmosphere()
	_build_naboo_hangar_and_props()
	_build_crimson_mist_and_stinger_chamber()
	_build_lightning_and_clash_vfx()
	_setup_acoustic_reverb()
	_build_finale_overlay_and_end_card()
	_setup_audio_players()
	_spawn_player_jedi()
	_spawn_professor_huyang()
	_spawn_one_armed_mace_windu()
	_register_campaign_checkpoint()

	if XRManager != null and not XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.connect(_on_vr_state_changed)

	if DisplayServer.get_name() != "headless" and (XRManager == null or not XRManager.is_vr_active()):
		Input.mouse_mode = Input.MOUSE_MODE_CAPTURED
	if DisplayServer.get_name() != "headless" and AudioManager != null:
		AudioManager.play_music("temple_ambient_theme")

	_enter_phase_1_reunion()


func _exit_tree() -> void:
	Engine.time_scale = 1.0
	_clash_lockup_active = false
	if XRManager != null and XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.disconnect(_on_vr_state_changed)
	if _vr_rig != null and is_instance_valid(_vr_rig):
		if _vr_rig.has_method("unbind"):
			_vr_rig.call("unbind")
		_vr_rig.queue_free()
		_vr_rig = null


func _notification(what: int) -> void:
	if what == NOTIFICATION_PAUSED or what == NOTIFICATION_WM_WINDOW_FOCUS_OUT:
		if _clash_lockup_active:
			Engine.time_scale = 1.0


func _resolve_scene_nodes() -> void:
	_world_env = get_node_or_null("WorldEnvironment") as WorldEnvironment
	if _world_env == null:
		_world_env = WorldEnvironment.new()
		_world_env.name = "WorldEnvironment"
		add_child(_world_env)
	_sun_light = get_node_or_null("SunDirectionalLight") as DirectionalLight3D
	if _sun_light == null:
		_sun_light = DirectionalLight3D.new()
		_sun_light.name = "SunDirectionalLight"
		add_child(_sun_light)
	_env_root = get_node_or_null("NabooNavigation/EnvironmentRoot") as Node3D
	if _env_root == null:
		_env_root = Node3D.new()
		_env_root.name = "EnvironmentRoot"
		add_child(_env_root)
	_props_root = get_node_or_null("PropsRoot") as Node3D
	if _props_root == null:
		_props_root = Node3D.new()
		_props_root.name = "PropsRoot"
		add_child(_props_root)
	_actors_root = get_node_or_null("ActorsRoot") as Node3D
	if _actors_root == null:
		_actors_root = Node3D.new()
		_actors_root.name = "ActorsRoot"
		add_child(_actors_root)
	_vfx_root = get_node_or_null("VfxRoot") as Node3D
	if _vfx_root == null:
		_vfx_root = Node3D.new()
		_vfx_root.name = "VfxRoot"
		add_child(_vfx_root)
	_hud = get_node_or_null("HUD")
	_pause_menu = get_node_or_null("PauseMenu")


func _load_campaign_manager_script() -> Script:
	if ResourceLoader.exists(CAMPAIGN_MANAGER_PATH):
		return load(CAMPAIGN_MANAGER_PATH) as Script
	return null


func _register_campaign_checkpoint() -> void:
	var cm := _load_campaign_manager_script()
	if cm != null and cm.has_method("unlock_level"):
		cm.call("unlock_level", 5)


func _build_player_campaign_profile() -> Dictionary:
	var cm := _load_campaign_manager_script()
	if cm != null and cm.has_method("build_jedi_profile_with_forged_saber"):
		var raw: Variant = cm.call("build_jedi_profile_with_forged_saber")
		if raw is Dictionary and not (raw as Dictionary).is_empty():
			return raw as Dictionary
	return GameConfig.sanitize_jedi_profile(GameConfig.player_jedi_profile)


# ==============================================================================
# SAFE ASSET, AUDIO & RIG HELPERS
# ==============================================================================

func _load_glb_instance(res_path: String) -> Node3D:
	if res_path.is_empty():
		return null
	if ResourceLoader.exists(res_path):
		var packed := load(res_path) as PackedScene
		if packed != null:
			var inst := packed.instantiate() as Node3D
			if inst != null:
				return inst
	var abs_path := ProjectSettings.globalize_path(res_path)
	if FileAccess.file_exists(abs_path):
		var doc := GLTFDocument.new()
		var st := GLTFState.new()
		if doc.append_from_file(abs_path, st) == OK:
			var gen := doc.generate_scene(st) as Node3D
			if gen != null:
				return gen
	return null


func _load_campaign_audio(stem: String) -> AudioStream:
	var stream: AudioStream = null
	if AudioManager != null and AudioManager.has_method("get_stream"):
		stream = AudioManager.get_stream(stem)
	if stream == null:
		var res_p := "res://assets/audio/%s.wav" % stem
		if ResourceLoader.exists(res_p):
			stream = load(res_p) as AudioStream
		else:
			var abs_p := ProjectSettings.globalize_path(res_p)
			if FileAccess.file_exists(abs_p):
				stream = AudioStreamWAV.load_from_file(abs_p)
	return stream


func _find_first_skeleton(node: Node) -> Skeleton3D:
	if node is Skeleton3D:
		return node as Skeleton3D
	for c in node.get_children():
		var found := _find_first_skeleton(c)
		if found != null:
			return found
	return null


func _collect_anim_players(node: Node, out: Array[AnimationPlayer]) -> void:
	if node is AnimationPlayer:
		out.append(node as AnimationPlayer)
	for c in node.get_children():
		_collect_anim_players(c, out)


func _find_node_by_name(root: Node, target_name: String) -> Node:
	if root == null:
		return null
	if root.name == target_name:
		return root
	for c in root.get_children():
		var found := _find_node_by_name(c, target_name)
		if found != null:
			return found
	return null


# ==============================================================================
# NABOO THEED HANGAR ENVIRONMENT, SLIDING BLAST DOORS & PARKED STARFIGHTERS
# ==============================================================================

func _setup_naboo_atmosphere() -> void:
	var env := Environment.new()
	var sky := Sky.new()
	var psky := ProceduralSkyMaterial.new()
	# Warm golden Naboo afternoon sunlight over Theed cascades
	psky.sky_top_color = Color(0.22, 0.48, 0.78)
	psky.sky_horizon_color = Color(0.95, 0.78, 0.54)
	psky.ground_bottom_color = Color(0.16, 0.24, 0.18)
	psky.ground_horizon_color = Color(0.74, 0.62, 0.44)
	psky.sky_energy_multiplier = 1.25
	sky.sky_material = psky
	env.background_mode = Environment.BG_SKY
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_energy = 0.74
	env.ambient_light_sky_contribution = 0.72
	env.tonemap_mode = Environment.TONE_MAPPER_AGX
	env.tonemap_exposure = 1.06
	env.glow_enabled = true
	env.glow_normalized = true
	env.glow_intensity = 0.55
	env.glow_bloom = 0.14
	env.glow_hdr_threshold = 1.08
	env.fog_enabled = true
	env.fog_mode = Environment.FOG_MODE_EXPONENTIAL
	env.fog_light_color = Color(0.72, 0.58, 0.42)
	env.fog_density = 0.0018
	env.volumetric_fog_enabled = not _is_quest_mobile
	env.volumetric_fog_density = 0.007
	env.volumetric_fog_albedo = Color(0.86, 0.72, 0.52)
	env.volumetric_fog_anisotropy = 0.65
	env.volumetric_fog_length = 48.0
	_world_env.environment = env

	# Warm golden Naboo sun pouring in through the South Sky Arch (+Z -> -Z)
	_sun_light.light_color = Color(1.0, 0.87, 0.64)
	_sun_light.light_energy = 1.95
	_sun_light.light_volumetric_fog_energy = 1.65
	_sun_light.shadow_enabled = true
	_sun_light.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS if _is_quest_mobile else DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS
	_sun_light.directional_shadow_max_distance = 58.0
	_sun_light.rotation_degrees = Vector3(-28.0, 162.0, 0.0)

	if DisplayServer.get_name() != "headless":
		var south_glow := OmniLight3D.new()
		south_glow.name = "SouthArchGoldenFill"
		south_glow.position = Vector3(0.0, 7.5, 16.0)
		south_glow.light_color = Color(1.0, 0.84, 0.56)
		south_glow.light_energy = 5.5
		south_glow.omni_range = 32.0
		south_glow.shadow_enabled = false
		add_child(south_glow)

		var center_fill := OmniLight3D.new()
		center_fill.name = "EmeraldHangarFill"
		center_fill.position = Vector3(0.0, 9.5, -2.0)
		center_fill.light_color = Color(0.82, 0.96, 0.86)
		center_fill.light_energy = 4.2
		center_fill.omni_range = 34.0
		center_fill.shadow_enabled = false
		add_child(center_fill)

		var probe := ReflectionProbe.new()
		probe.name = "NabooMarbleReflectionProbe"
		probe.position = Vector3(0.0, 4.5, 0.0)
		probe.size = Vector3(36.0, 16.0, 48.0)
		probe.intensity = 0.85
		probe.update_mode = ReflectionProbe.UPDATE_ONCE
		add_child(probe)


func _build_naboo_hangar_and_props() -> void:
	var hangar := _load_glb_instance(NABOO_HANGAR_GLB)
	if hangar != null:
		hangar.name = "NabooTheedHangar"
		_env_root.add_child(hangar)
		_blast_door_left = _find_node_by_name(hangar, "HangarBlastDoorLeft") as Node3D
		_blast_door_right = _find_node_by_name(hangar, "HangarBlastDoorRight") as Node3D
		if _blast_door_left != null:
			_blast_door_left_base_x = _blast_door_left.position.x
			_attach_moving_door_collider(_blast_door_left, Vector3(-2.78, 4.65, -21.30))
		if _blast_door_right != null:
			_blast_door_right_base_x = _blast_door_right.position.x
			_attach_moving_door_collider(_blast_door_right, Vector3(2.78, 4.65, -21.30))
		_create_static_hangar_trimeshes(hangar)

	# Guaranteed rock-solid marble floor + perimeter bounds so player/AI never clip out
	var safety := StaticBody3D.new()
	safety.name = "NabooHangarSafetyColliders"
	safety.collision_layer = 1
	safety.collision_mask = 0
	_env_root.add_child(safety)

	var floor_cs := CollisionShape3D.new()
	var floor_box := BoxShape3D.new()
	floor_box.size = Vector3(36.0, 1.0, 62.0)
	floor_cs.shape = floor_box
	floor_cs.position = Vector3(0.0, -0.5, -4.0)
	safety.add_child(floor_cs)

	var south_barrier := CollisionShape3D.new()
	var south_box := BoxShape3D.new()
	south_box.size = Vector3(34.0, 14.0, 1.0)
	south_barrier.shape = south_box
	south_barrier.position = Vector3(0.0, 7.0, 21.5)
	safety.add_child(south_barrier)

	# 2 Gleaming Parked Naboo N-1 Starfighters at (±8.2, 0.0, +7.5)
	_spawn_parked_ship("NabooN1_Port", NABOO_N1_GLB, N1_LEFT_POS, deg_to_rad(16.0), Vector3(4.6, 1.9, 9.6))
	_spawn_parked_ship("NabooN1_Starboard", NABOO_N1_GLB, N1_RIGHT_POS, deg_to_rad(-16.0), Vector3(4.6, 1.9, 9.6))

	# Landed Player ARC-170 Starfighter at (+8.5, 0.0, -8.5)
	_arc170_root = _spawn_parked_ship("LandedARC170", ARC170_GLB, ARC170_POS, deg_to_rad(162.0), Vector3(5.2, 2.4, 8.2))
	if _arc170_root != null and DisplayServer.get_name() != "headless":
		for sx in [-1.1, 1.1]:
			var el := OmniLight3D.new()
			el.name = "ARC170Thruster_%d" % int(sx * 10.0)
			el.position = Vector3(sx, 1.25, -4.3)
			el.light_color = Color(0.28, 0.80, 1.0)
			el.light_energy = 0.6
			el.omni_range = 7.0
			el.shadow_enabled = false
			_arc170_root.add_child(el)
			_arc170_engine_lights.append(el)


func _create_static_hangar_trimeshes(node: Node) -> void:
	if node == _blast_door_left or node == _blast_door_right:
		return
	if node is MeshInstance3D:
		var mi := node as MeshInstance3D
		var lname := String(mi.name).to_lower()
		# Skip distant south vista geometry from heavy trimesh physics
		if mi.mesh != null and not lname.contains("southportal"):
			mi.create_trimesh_collision()
			for ch in mi.get_children():
				if ch is StaticBody3D:
					var sb := ch as StaticBody3D
					sb.collision_layer = 1
					sb.collision_mask = 0
	for c in node.get_children():
		_create_static_hangar_trimeshes(c)


func _attach_moving_door_collider(door_node: Node3D, local_center: Vector3) -> void:
	var sb := StaticBody3D.new()
	sb.name = "%s_Collider" % door_node.name
	sb.collision_layer = 1
	sb.collision_mask = 0
	var cs := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(5.55, 9.3, 0.90)
	cs.shape = box
	cs.position = local_center
	sb.add_child(cs)
	door_node.add_child(sb)


func _spawn_parked_ship(ship_name: String, glb_path: String, pos: Vector3, yaw: float, col_size: Vector3) -> Node3D:
	var root := StaticBody3D.new()
	root.name = ship_name
	root.collision_layer = 1
	root.collision_mask = 0
	root.add_to_group("cover_surface")
	root.position = pos
	root.rotation.y = yaw
	_props_root.add_child(root)
	var vis := _load_glb_instance(glb_path)
	if vis != null:
		root.add_child(vis)
	var cs := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = col_size
	cs.shape = box
	cs.position = Vector3(0.0, col_size.y * 0.5, 0.0)
	root.add_child(cs)
	return root


func _build_crimson_mist_and_stinger_chamber() -> void:
	# 1. Crimson Mist Pool surging along Z = -21.0 .. -13.0 for Phase 2–5
	_crimson_mist_root = Node3D.new()
	_crimson_mist_root.name = "CrimsonSithMist"
	_crimson_mist_root.visible = false
	_vfx_root.add_child(_crimson_mist_root)

	var mist_mat := StandardMaterial3D.new()
	mist_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mist_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mist_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mist_mat.albedo_color = Color(0.88, 0.08, 0.08, 0.24)
	mist_mat.cull_mode = BaseMaterial3D.CULL_DISABLED

	for i in 5:
		var mi := MeshInstance3D.new()
		var pm := PlaneMesh.new()
		pm.size = Vector2(18.0 + float(i) * 2.4, 12.0)
		mi.mesh = pm
		mi.position = Vector3(0.0, 0.16 + float(i) * 0.32, -19.5 + float(i) * 1.1)
		mi.material_override = mist_mat
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_crimson_mist_root.add_child(mi)

	if DisplayServer.get_name() != "headless":
		_crimson_mist_light = OmniLight3D.new()
		_crimson_mist_light.position = Vector3(0.0, 2.2, -19.5)
		_crimson_mist_light.light_color = Color(1.0, 0.10, 0.08)
		_crimson_mist_light.light_energy = 7.5
		_crimson_mist_light.omni_range = 20.0
		_crimson_mist_light.shadow_enabled = false
		_crimson_mist_root.add_child(_crimson_mist_light)

	# 2. Pitch-Black Red-Strobe Vault behind North Blast Doors (Z = -22.2 .. -33.0) for the 16 Meesa Clones!
	_stinger_root = Node3D.new()
	_stinger_root.name = "ArmyOfMeesaClonesVault"
	_stinger_root.visible = false
	_vfx_root.add_child(_stinger_root)

	var dark_mat := StandardMaterial3D.new()
	dark_mat.albedo_color = Color(0.015, 0.012, 0.018)
	dark_mat.roughness = 0.92
	dark_mat.cull_mode = BaseMaterial3D.CULL_DISABLED

	# Enclosing dark corridor shell behind the North Portal
	var back_wall := MeshInstance3D.new()
	var bwb := BoxMesh.new()
	bwb.size = Vector3(16.0, 12.0, 0.6)
	back_wall.mesh = bwb
	back_wall.position = Vector3(0.0, 6.0, -32.8)
	back_wall.material_override = dark_mat
	_stinger_root.add_child(back_wall)

	var roof := MeshInstance3D.new()
	var rfb := BoxMesh.new()
	rfb.size = Vector3(16.0, 0.6, 12.0)
	roof.mesh = rfb
	roof.position = Vector3(0.0, 11.4, -27.0)
	roof.material_override = dark_mat
	_stinger_root.add_child(roof)

	for sx in [-7.6, 7.6]:
		var sw := MeshInstance3D.new()
		var swb := BoxMesh.new()
		swb.size = Vector3(0.6, 12.0, 12.0)
		sw.mesh = swb
		sw.position = Vector3(sx, 6.0, -27.0)
		sw.material_override = dark_mat
		_stinger_root.add_child(sw)

	if DisplayServer.get_name() != "headless":
		_stinger_strobe_light = OmniLight3D.new()
		_stinger_strobe_light.name = "StingerEmergencyStrobe"
		_stinger_strobe_light.position = Vector3(0.0, 6.8, -26.5)
		_stinger_strobe_light.light_color = Color(1.0, 0.08, 0.06)
		_stinger_strobe_light.light_energy = 10.0
		_stinger_strobe_light.omni_range = 24.0
		_stinger_strobe_light.shadow_enabled = false
		_stinger_root.add_child(_stinger_strobe_light)

	# Pre-build ALL 16 pairs of glowing yellow Sith eyes + cloaked Gungan silhouettes + 16 crimson sabers!
	var robe_mat := StandardMaterial3D.new()
	robe_mat.albedo_color = Color(0.025, 0.022, 0.028)
	robe_mat.roughness = 0.88

	var eye_mat := StandardMaterial3D.new()
	eye_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	eye_mat.albedo_color = Color(1.0, 0.84, 0.08)

	var crimson_blade_mat := StandardMaterial3D.new()
	crimson_blade_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	crimson_blade_mat.albedo_color = Color(1.0, 0.10, 0.08)

	_stinger_eye_nodes.clear()
	_stinger_saber_nodes.clear()
	for idx in MEESA_CLONE_PAIR_COUNT:
		var row := idx / 8 # 2 menacing staggered rows of 8!
		var col := idx % 8
		var x_pos := -4.4 + float(col) * 1.26 + (0.32 if row == 1 else 0.0)
		var z_pos := -24.2 - float(row) * 3.1
		var y_base := float(row) * 0.38

		var clone_node := Node3D.new()
		clone_node.name = "MeesaCloneSilhouette_%02d" % (idx + 1)
		clone_node.position = Vector3(x_pos, y_base, z_pos)
		_stinger_root.add_child(clone_node)

		# Cloaked Gungan silhouette (hooded cloak body + tall head)
		var body_mi := MeshInstance3D.new()
		var body_cyl := CylinderMesh.new()
		body_cyl.top_radius = 0.24
		body_cyl.bottom_radius = 0.44
		body_cyl.height = 1.65
		body_cyl.radial_segments = 24
		body_mi.mesh = body_cyl
		body_mi.position = Vector3(0.0, 0.82, 0.0)
		body_mi.material_override = robe_mat
		clone_node.add_child(body_mi)

		# Pair of glowing molten-yellow Sith eyes!
		var eyes_holder := Node3D.new()
		eyes_holder.name = "GlowingSithEyePair_%02d" % (idx + 1)
		eyes_holder.position = Vector3(0.0, 1.82, 0.18)
		eyes_holder.visible = false
		clone_node.add_child(eyes_holder)
		for ex in [-0.048, 0.048]:
			var em := MeshInstance3D.new()
			var es := SphereMesh.new()
			es.radius = 0.026
			es.height = 0.052
			es.radial_segments = 16
			es.rings = 8
			em.mesh = es
			em.position = Vector3(ex, 0.0, 0.0)
			em.material_override = eye_mat
			eyes_holder.add_child(em)
		_stinger_eye_nodes.append(eyes_holder)

		# Ignitable Crimson Sith Lightsaber held vertically/diagonally in the mist!
		var saber_mi := MeshInstance3D.new()
		saber_mi.name = "MeesaCloneCrimsonSaber_%02d" % (idx + 1)
		var scyl := CylinderMesh.new()
		scyl.top_radius = 0.018
		scyl.bottom_radius = 0.024
		scyl.height = 1.25
		scyl.radial_segments = 16
		saber_mi.mesh = scyl
		saber_mi.position = Vector3(0.36 if (idx % 2 == 0) else -0.36, 1.48, 0.24)
		saber_mi.rotation_degrees = Vector3(8.0, 0.0, -14.0 if (idx % 2 == 0) else 14.0)
		saber_mi.material_override = crimson_blade_mat
		saber_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		saber_mi.visible = false
		clone_node.add_child(saber_mi)
		_stinger_saber_nodes.append(saber_mi)


func _build_lightning_and_clash_vfx() -> void:
	# Crackling Crimson Sith Force Lightning mesh
	_lightning_mesh = ImmediateMesh.new()
	_lightning_mi = MeshInstance3D.new()
	_lightning_mi.name = "SithForceLightning"
	_lightning_mi.mesh = _lightning_mesh
	_lightning_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var lmat := StandardMaterial3D.new()
	lmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	lmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	lmat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	lmat.albedo_color = Color(1.0, 0.22, 0.36, 0.96)
	lmat.cull_mode = BaseMaterial3D.CULL_DISABLED
	_lightning_mi.material_override = lmat
	_lightning_mi.visible = false
	_vfx_root.add_child(_lightning_mi)

	# Blinding Final Clash Lockup Plasma Flare Orb
	_clash_flare_root = Node3D.new()
	_clash_flare_root.name = "FinalClashLockupFlare"
	_clash_flare_root.visible = false
	_vfx_root.add_child(_clash_flare_root)

	var orb := MeshInstance3D.new()
	var sph := SphereMesh.new()
	sph.radius = 0.22
	sph.height = 0.44
	sph.radial_segments = 24
	sph.rings = 16
	orb.mesh = sph
	var omat := StandardMaterial3D.new()
	omat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	omat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	omat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	omat.albedo_color = Color(1.0, 0.88, 0.96, 0.96)
	orb.material_override = omat
	orb.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_clash_flare_root.add_child(orb)

	if DisplayServer.get_name() != "headless":
		_clash_flare_light = OmniLight3D.new()
		_clash_flare_light.light_color = Color(1.0, 0.52, 0.95)
		_clash_flare_light.light_energy = 12.0
		_clash_flare_light.omni_range = 16.0
		_clash_flare_light.shadow_enabled = false
		_clash_flare_root.add_child(_clash_flare_light)


func _setup_acoustic_reverb() -> void:
	if AudioManager != null and AudioManager.has_method("set_reverb_preset"):
		AudioManager.set_reverb_preset("grand_hall")


# ==============================================================================
# CHARACTER SPAWNERS (PLAYER, HUYANG, ONE-ARMED MACE WINDU, DARTH JAR JAR, 501ST)
# ==============================================================================

func _spawn_player_jedi() -> void:
	if not ResourceLoader.exists(JEDI_SCENE_PATH):
		return
	var jedi_packed := load(JEDI_SCENE_PATH) as PackedScene
	if jedi_packed == null:
		return
	var jedi := jedi_packed.instantiate() as Node3D
	if jedi == null:
		return
	jedi.name = "FinalePlayerJedi"
	var prof: Dictionary = _build_player_campaign_profile()
	if "team" in jedi:
		jedi.set("team", "jedi")
	if "is_player_controlled" in jedi:
		jedi.set("is_player_controlled", true)
	if "is_player" in jedi:
		jedi.set("is_player", true)
	if "is_local_player" in jedi:
		jedi.set("is_local_player", true)
	if "is_bot" in jedi:
		jedi.set("is_bot", false)
	if "jedi_profile" in jedi:
		jedi.set("jedi_profile", prof)
	if "ignite_on_spawn" in jedi:
		jedi.set("ignite_on_spawn", true)

	_actors_root.add_child(jedi)
	jedi.global_position = PLAYER_SPAWN_POS
	jedi.rotation.y = 0.0
	jedi.add_to_group("jedi")
	jedi.add_to_group("character")
	jedi.add_to_group("characters")

	if jedi.has_method("set_player_controlled"):
		jedi.call("set_player_controlled", true)
	if jedi.has_method("apply_profile"):
		jedi.call("apply_profile", prof)
	if jedi.has_signal("died") and not jedi.is_connected("died", _on_player_died):
		jedi.connect("died", _on_player_died)

	_player_node = jedi
	_set_character_camera_active(jedi, XRManager == null or not XRManager.is_vr_active())
	_align_character_camera_yaw(jedi, 0.0)

	if XRManager != null and XRManager.is_vr_active() and jedi is CharacterBase:
		_mount_vr_rig(jedi)

	if is_instance_valid(_hud) and _hud.has_method("bind_player"):
		_hud.call("bind_player", jedi, "jedi")
	player_changed.emit(jedi)


func _mount_vr_rig(unit: Node3D) -> void:
	if not (unit is CharacterBase):
		return
	_set_character_camera_active(unit, false)
	if _vr_rig == null or not is_instance_valid(_vr_rig):
		var rig_script := load("res://scripts/vr/vr_player_rig.gd") as Script
		if rig_script != null:
			_vr_rig = rig_script.new() as Node3D
			_vr_rig.name = "VRPlayerRig"
			add_child(_vr_rig)
	if _vr_rig != null and _vr_rig.has_method("bind_to_character"):
		_vr_rig.call("bind_to_character", unit)
	if _has_mace_purple_saber:
		_attach_mace_offhand_saber_to_player()


func _on_vr_state_changed(active: bool) -> void:
	if active and is_instance_valid(_player_node) and _player_node is CharacterBase:
		_mount_vr_rig(_player_node)
	elif not active:
		if _vr_rig != null and is_instance_valid(_vr_rig):
			if _vr_rig.has_method("unbind"):
				_vr_rig.call("unbind")
			_vr_rig.queue_free()
			_vr_rig = null
		if is_instance_valid(_player_node):
			_set_character_camera_active(_player_node, true)
			if _has_mace_purple_saber:
				_attach_mace_offhand_saber_to_player()
			if DisplayServer.get_name() != "headless" and _phase != FinalePhase.PHASE_6_CAMPAIGN_COMPLETE:
				Input.mouse_mode = Input.MOUSE_MODE_CAPTURED


func _set_character_camera_active(unit: Node3D, cam_active: bool) -> void:
	if not is_instance_valid(unit):
		return
	var rig := unit.get_node_or_null("CameraRig")
	if rig != null:
		if rig.has_method("set_active"):
			rig.call("set_active", cam_active)
		elif "enabled" in rig:
			rig.set("enabled", cam_active)
	var cam := unit.get_node_or_null("CameraRig/SpringArm3D/Camera3D") as Camera3D
	if cam != null:
		cam.current = cam_active
		if cam_active:
			cam.make_current()


func _align_character_camera_yaw(unit: Node3D, yaw: float) -> void:
	if not is_instance_valid(unit):
		return
	var rig := unit.get_node_or_null("CameraRig")
	if rig != null and "yaw" in rig:
		rig.set("yaw", yaw)


func _on_player_died(_victim: Node = null, _killer: Node = null) -> void:
	if not is_instance_valid(_player_node) or _phase == FinalePhase.PHASE_6_CAMPAIGN_COMPLETE:
		return
	if _player_node.has_method("respawn"):
		_player_node.call("respawn", PLAYER_SPAWN_POS)
	elif "is_dead" in _player_node:
		_player_node.set("is_dead", false)
		_player_node.global_position = PLAYER_SPAWN_POS
	if "max_health" in _player_node and "health" in _player_node:
		_player_node.set("health", float(_player_node.get("max_health")))
	_show_subtitle("PROFESSOR HUYANG: Do not yield to the Dark Side — get back in the fight!", 4.2)


func _spawn_professor_huyang() -> void:
	_huyang_root = Node3D.new()
	_huyang_root.name = "ProfessorHuyangGuard"
	_huyang_root.position = HUYANG_SPAWN_POS
	_huyang_root.rotation.y = deg_to_rad(32.0)
	_actors_root.add_child(_huyang_root)

	var vis_anchor := Node3D.new()
	vis_anchor.name = "VisualRoot"
	vis_anchor.rotation.y = PI
	_huyang_root.add_child(vis_anchor)

	var huyang_inst := _load_glb_instance(HUYANG_GLB)
	if huyang_inst != null:
		huyang_inst.name = "HuyangModel"
		vis_anchor.add_child(huyang_inst)
		var sk := _find_first_skeleton(huyang_inst)
		if sk != null:
			var ap := AnimationPlayer.new()
			ap.name = "HuyangAnimPlayer"
			vis_anchor.add_child(ap)
			ap.root_node = NodePath("..")
			var lib := AnimationLibrary.new()
			ap.add_animation_library("", lib)
			_huyang_anim = ap
			if ResourceLoader.exists(JEDI_ANIM_LIB_PATH):
				var anim_packed := load(JEDI_ANIM_LIB_PATH) as PackedScene
				if anim_packed != null:
					var ainst := anim_packed.instantiate()
					var sk_prefix := String(vis_anchor.get_path_to(sk))
					var src_players: Array[AnimationPlayer] = []
					_collect_anim_players(ainst, src_players)
					for sap in src_players:
						for lname in sap.get_animation_library_list():
							var slib := sap.get_animation_library(lname)
							if slib == null:
								continue
							for aname in slib.get_animation_list():
								var clean := String(aname).to_lower()
								if not (clean.contains("idle") or clean.contains("run")):
									continue
								var dup := slib.get_animation(aname).duplicate(true) as Animation
								for ti in dup.get_track_count():
									var tp := String(dup.track_get_path(ti))
									var col_i := tp.find(":")
									if col_i >= 0:
										dup.track_set_path(ti, NodePath(sk_prefix + tp.substr(col_i)))
								dup.loop_mode = Animation.LOOP_LINEAR
								if not lib.has_animation(clean):
									lib.add_animation(clean, dup)
					ainst.free()
			if lib.has_animation("jedi_idle_ready"):
				ap.play("jedi_idle_ready")


## Swaps a JediController's body to a full 69-bone canonical_rig GLB (One-Armed Mace Windu or Darth Jar Jar)
## and mounts their Lightsaber cleanly onto the chosen hand bone socket!
func _swap_jedi_to_hero_glb(jedi: JediController, glb_path: String, saber_hand: String, saber_profile: Dictionary) -> Node3D:
	if not is_instance_valid(jedi):
		return null
	var custom_model := _load_glb_instance(glb_path)
	if custom_model == null:
		return null
	# Rescue lightsaber before clearing JediAppearance
	var sb: Lightsaber = jedi.lightsaber
	if sb != null and is_instance_valid(sb) and sb.get_parent() != null:
		sb.get_parent().remove_child(sb)
	if jedi.appearance != null and is_instance_valid(jedi.appearance):
		if jedi.appearance.get_parent() != null:
			jedi.appearance.get_parent().remove_child(jedi.appearance)
		jedi.appearance.queue_free()
		jedi.appearance = null

	custom_model.name = "HeroBodyGLB"
	jedi.visual_root.add_child(custom_model)

	var sk := _find_first_skeleton(custom_model)
	var hand_att: BoneAttachment3D = null
	if sk != null:
		var bone_name := "LeftHand" if saber_hand == "left" else "RightHand"
		var bidx := sk.find_bone(bone_name)
		if bidx >= 0:
			hand_att = BoneAttachment3D.new()
			hand_att.name = "HeroSocket_%s" % bone_name
			sk.add_child(hand_att)
			hand_att.bone_name = bone_name
			hand_att.bone_idx = bidx
			hand_att.transform = sk.get_bone_global_pose(bidx)

	jedi.refresh_visual_nodes()
	if jedi.has_method("_setup_character_ik_modifier"):
		jedi.call("_setup_character_ik_modifier")
	if jedi.has_method("_setup_hit_reaction_modifier"):
		jedi.call("_setup_hit_reaction_modifier")
	# Attach next-gen 4-node RobeClothModifier last on Skeleton3D so One-Armed Mace & Darth Jar Jar robes flow dynamically!
	if sk != null:
		var old_cloth := sk.get_node_or_null("RobeClothModifier")
		if old_cloth != null:
			old_cloth.free()
		var cloth_mod := RobeClothModifier.new()
		cloth_mod.name = "RobeClothModifier"
		sk.add_child(cloth_mod)
		cloth_mod.setup(sk, custom_model, "male", jedi, true)
	jedi.load_animation_directory("res://assets/animations", PackedStringArray(["jedi", "shared", "common"]))
	jedi.play_first_available(PackedStringArray(["jedi_idle_ready", "jedi_idle"]), 0.0)

	if sb != null and is_instance_valid(sb):
		if hand_att != null:
			hand_att.add_child(sb)
			if saber_hand == "left":
				sb.transform = Transform3D(
					Basis(Vector3(0.0, 1.0, 0.0), Vector3(-1.0, 0.0, 0.0), Vector3(0.0, 0.0, 1.0)),
					JediAppearance.LEFT_GRIP_LOCAL_ORIGIN
				)
			else:
				sb.transform = Transform3D(
					Basis(Vector3(0.0, -1.0, 0.0), Vector3(1.0, 0.0, 0.0), Vector3(0.0, 0.0, 1.0)),
					JediAppearance.RIGHT_GRIP_LOCAL_ORIGIN
				)
		else:
			jedi.visual_root.add_child(sb)
		sb.apply_profile(saber_profile)
		sb.ignite(true)
	return custom_model


func _get_mace_electrum_profile() -> Dictionary:
	return GameConfig.sanitize_jedi_profile({
		"saber_preset": "mace",
		"saber_emitter": "mace_electrum",
		"saber_switch": "mace_gold_band",
		"saber_sleeve": "mace_rubber_bars",
		"saber_pommel": "mace_electrum_cap",
		"saber_primary_mat": "pearl_silver",
		"saber_secondary_mat": "electrum_gold",
		"saber_grip_mat": "matte_rubber",
		"saber_wear": "pristine",
		"blade_color": "purple",
		"blade_style": "standard",
		"hilt": "consular",
	})


func _spawn_one_armed_mace_windu() -> void:
	if not ResourceLoader.exists(JEDI_SCENE_PATH):
		return
	var jedi_packed := load(JEDI_SCENE_PATH) as PackedScene
	if jedi_packed == null:
		return
	var mace := jedi_packed.instantiate() as JediController
	if mace == null:
		return
	var mace_prof := _get_mace_electrum_profile()
	mace.name = "MasterMaceWinduOneArm"
	mace.team = "jedi"
	mace.is_player_controlled = false
	mace.infinite_health = true # Protected until scripted Phase 4 fall!
	mace.max_health = 520.0
	mace.jedi_profile = mace_prof
	mace.ignite_on_spawn = true

	_actors_root.add_child(mace)
	mace.global_position = MACE_SPAWN_POS
	mace.rotation.y = PI # Faces player at +Z initially
	mace.add_to_group("jedi")
	mace.add_to_group("character")
	mace.add_to_group("characters")
	_set_character_camera_active(mace, false)

	# Mount One-Armed Mace Windu GLB with purple electrum saber in his intact LEFT hand!
	_swap_jedi_to_hero_glb(mace, MACE_ONE_ARM_GLB, "left", mace_prof)

	if ResourceLoader.exists(JEDI_AI_SCRIPT_PATH):
		var ai_sc := load(JEDI_AI_SCRIPT_PATH) as Script
		if ai_sc != null:
			_mace_ai = ai_sc.new()
			_mace_ai.name = "JediAI"
			mace.add_child(_mace_ai)
			if _mace_ai.has_method("configure_from_blade_color"):
				_mace_ai.call("configure_from_blade_color", "purple", 0)
	_mace_windu = mace


func _spawn_darth_jar_jar() -> void:
	if is_instance_valid(_darth_jar_jar):
		return
	if not ResourceLoader.exists(JEDI_SCENE_PATH):
		return
	var jedi_packed := load(JEDI_SCENE_PATH) as PackedScene
	if jedi_packed == null:
		return
	var boss := jedi_packed.instantiate() as JediController
	if boss == null:
		return
	var sith_prof := GameConfig.sanitize_jedi_profile({
		"saber_preset": "sovereign",
		"saber_emitter": "sovereign",
		"saber_switch": "kylo_vented",
		"saber_sleeve": "kylo_scarred_steel",
		"saber_pommel": "kylo_jagged_vent",
		"saber_primary_mat": "imperial_black",
		"saber_secondary_mat": "electrum_gold",
		"saber_grip_mat": "scorched_iron",
		"saber_wear": "battle_scarred",
		"blade_color": "red",
		"blade_style": "unstable",
		"hilt": "sentinel",
	})
	boss.name = "DarthJarJarBoss"
	boss.team = "dojo_enemy"
	boss.is_player_controlled = false
	boss.infinite_health = true # Authoritative _boss_hp tracker guarantees Phase 4 & Phase 5 ALWAYS trigger!
	boss.max_health = BOSS_MAX_HP
	boss.health = BOSS_MAX_HP
	boss.max_posture = 160.0
	boss.posture = 160.0
	boss.jedi_profile = sith_prof
	boss.ignite_on_spawn = true

	_actors_root.add_child(boss)
	boss.team = "dojo_enemy"
	boss.global_position = JAR_JAR_REVEAL_START
	boss.rotation.y = PI # Facing +Z down the marble nave toward player & Mace
	boss.add_to_group("trooper")
	boss.add_to_group("dojo_enemy")
	boss.add_to_group("character")
	boss.add_to_group("characters")
	boss.add_to_group("campaign_boss")
	_set_character_camera_active(boss, false)

	var dj_model := _swap_jedi_to_hero_glb(boss, DARTH_JAR_JAR_GLB, "right", sith_prof)
	if dj_model != null:
		# Boost Darth Jar Jar's molten-yellow Sith eye glow!
		var eyes_mesh := _find_node_by_name(dj_model, "DarthJarJar_SithEyes") as MeshInstance3D
		if eyes_mesh != null:
			var em := StandardMaterial3D.new()
			em.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			em.albedo_color = Color(1.0, 0.84, 0.08)
			eyes_mesh.material_override = em

	# Attach OPPOSING Crimson Reverse Blade onto Darth Jar Jar's hilt -> TRUE Double-Bladed Sith Saberstaff!
	if is_instance_valid(boss.lightsaber):
		_jar_jar_reverse_blade = Lightsaber.new()
		_jar_jar_reverse_blade.name = "SaberstaffReverseBlade"
		_jar_jar_reverse_blade.wielder = boss
		_jar_jar_reverse_blade.position = Vector3(0.0, -0.26, 0.0)
		_jar_jar_reverse_blade.rotation_degrees = Vector3(180.0, 0.0, 0.0)
		boss.lightsaber.add_child(_jar_jar_reverse_blade)
		_jar_jar_reverse_blade.apply_profile(sith_prof)
		_jar_jar_reverse_blade.ignite(true)

	if boss.has_signal("damage_taken_from") and not boss.is_connected("damage_taken_from", _on_boss_damaged):
		boss.connect("damage_taken_from", _on_boss_damaged)

	_boss_hp = BOSS_MAX_HP
	_boss_double_blade_intact = true
	_darth_jar_jar = boss


func _activate_darth_jar_jar_ai() -> void:
	if not is_instance_valid(_darth_jar_jar):
		return
	if _jar_jar_ai == null and ResourceLoader.exists(JEDI_AI_SCRIPT_PATH):
		var ai_sc := load(JEDI_AI_SCRIPT_PATH) as Script
		if ai_sc != null:
			_jar_jar_ai = ai_sc.new()
			_jar_jar_ai.name = "JediAI"
			_darth_jar_jar.add_child(_jar_jar_ai)
			if _jar_jar_ai.has_method("configure_from_blade_color"):
				_jar_jar_ai.call("configure_from_blade_color", "red", 0)
	if is_instance_valid(_jar_jar_ai):
		_jar_jar_ai.set_physics_process(true)


func _spawn_trooper_wave(spawns: Array, tag: String) -> void:
	if not ResourceLoader.exists(TROOPER_SCENE_PATH):
		return
	var tr_packed := load(TROOPER_SCENE_PATH) as PackedScene
	var ai_sc := load(TROOPER_AI_SCRIPT_PATH) as Script if ResourceLoader.exists(TROOPER_AI_SCRIPT_PATH) else null
	if tr_packed == null:
		return
	for sp in spawns:
		var tr := tr_packed.instantiate() as Node3D
		if tr == null:
			continue
		_trooper_spawn_counter += 1
		tr.name = "Naboo501st_%s_%d" % [tag, _trooper_spawn_counter]
		if "team" in tr:
			tr.set("team", "trooper")
		if "is_player_controlled" in tr:
			tr.set("is_player_controlled", false)
		if "is_bot" in tr:
			tr.set("is_bot", true)
		if "trooper_skin_id" in tr:
			tr.set("trooper_skin_id", "standard_501st")
		if "clone_profile" in tr and GameConfig != null:
			tr.set("clone_profile", GameConfig.get_map_npc_clone_profile("coruscant_temple"))
		_actors_root.add_child(tr)
		tr.global_position = sp["pos"] as Vector3
		tr.rotation.y = float(sp["yaw"])
		tr.add_to_group("trooper")
		tr.add_to_group("troopers")
		tr.add_to_group("character")
		tr.add_to_group("characters")
		_set_character_camera_active(tr, false)
		if ai_sc != null:
			var ai_n: Node = ai_sc.new()
			ai_n.name = "TrooperAI"
			tr.add_child(ai_n)
		_active_troopers.append(tr)


func _clear_all_troopers() -> void:
	for tr in _active_troopers:
		if is_instance_valid(tr):
			tr.queue_free()
	_active_troopers.clear()


func _get_living_trooper_count() -> int:
	var c := 0
	for tr in _active_troopers:
		if is_instance_valid(tr) and not bool(tr.get("is_dead")):
			c += 1
	return c


# ==============================================================================
# OVERLAY: SLEEK BOSS HP BAR, SUBTITLE & CAMPAIGN COMPLETE CARD (ZERO TRICK TEXT)
# ==============================================================================

func _build_finale_overlay_and_end_card() -> void:
	_overlay_layer = CanvasLayer.new()
	_overlay_layer.name = "NabooFinaleOverlay"
	_overlay_layer.layer = 14
	add_child(_overlay_layer)

	var title_font: Font = null
	if ResourceLoader.exists(CINZEL_FONT_PATH):
		title_font = load(CINZEL_FONT_PATH) as Font

	# Sleek Darth Jar Jar Boss HP Bar (visible ONLY during Phase 3–4!)
	_boss_bar_panel = PanelContainer.new()
	_boss_bar_panel.name = "DarthJarJarBossBar"
	_boss_bar_panel.set_anchors_preset(Control.PRESET_CENTER_TOP)
	_boss_bar_panel.offset_left = -280.0
	_boss_bar_panel.offset_right = 280.0
	_boss_bar_panel.offset_top = 20.0
	_boss_bar_panel.offset_bottom = 72.0
	_boss_bar_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var bsb := StyleBoxFlat.new()
	bsb.bg_color = Color(0.03, 0.018, 0.025, 0.86)
	bsb.border_color = Color(0.95, 0.16, 0.14, 0.88)
	bsb.border_width_left = 3
	bsb.border_width_top = 1
	bsb.border_width_right = 3
	bsb.border_width_bottom = 1
	bsb.content_margin_left = 14
	bsb.content_margin_right = 14
	bsb.content_margin_top = 6
	bsb.content_margin_bottom = 8
	_boss_bar_panel.add_theme_stylebox_override("panel", bsb)
	_boss_bar_panel.visible = false
	_overlay_layer.add_child(_boss_bar_panel)

	var bvb := VBoxContainer.new()
	bvb.add_theme_constant_override("separation", 5)
	_boss_bar_panel.add_child(bvb)

	_boss_bar_label = Label.new()
	_boss_bar_label.text = "DARTH JAR JAR — DARK LORD OF THE SITH"
	_boss_bar_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	if title_font != null:
		_boss_bar_label.add_theme_font_override("font", title_font)
	_boss_bar_label.add_theme_font_size_override("font_size", 14)
	_boss_bar_label.add_theme_color_override("font_color", Color(1.0, 0.34, 0.28))
	bvb.add_child(_boss_bar_label)

	var track := ColorRect.new()
	track.custom_minimum_size = Vector2(520.0, 10.0)
	track.color = Color(0.14, 0.04, 0.05, 0.95)
	bvb.add_child(track)

	_boss_bar_fill = ColorRect.new()
	_boss_bar_fill.set_anchors_preset(Control.PRESET_TOP_LEFT)
	_boss_bar_fill.position = Vector2.ZERO
	_boss_bar_fill.size = Vector2(520.0, 10.0)
	_boss_bar_fill.color = Color(0.95, 0.14, 0.12, 0.98)
	track.add_child(_boss_bar_fill)

	# Bottom voice subtitle panel
	_subtitle_panel = PanelContainer.new()
	_subtitle_panel.name = "FinaleSubtitle"
	_subtitle_panel.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
	_subtitle_panel.offset_left = 220.0
	_subtitle_panel.offset_right = -220.0
	_subtitle_panel.offset_top = -96.0
	_subtitle_panel.offset_bottom = -26.0
	_subtitle_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var ssb := StyleBoxFlat.new()
	ssb.bg_color = Color(0.02, 0.026, 0.045, 0.84)
	ssb.border_color = Color(0.92, 0.78, 0.42, 0.75)
	ssb.border_width_left = 3
	ssb.border_width_top = 1
	ssb.border_width_right = 1
	ssb.border_width_bottom = 1
	ssb.content_margin_left = 18
	ssb.content_margin_right = 18
	ssb.content_margin_top = 8
	ssb.content_margin_bottom = 8
	_subtitle_panel.add_theme_stylebox_override("panel", ssb)
	_subtitle_panel.visible = false
	_overlay_layer.add_child(_subtitle_panel)

	_subtitle_label = Label.new()
	_subtitle_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_subtitle_label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_subtitle_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_subtitle_label.add_theme_font_size_override("font_size", 16)
	_subtitle_label.add_theme_color_override("font_color", Color(0.94, 0.96, 1.0))
	_subtitle_panel.add_child(_subtitle_label)

	_fade_rect = ColorRect.new()
	_fade_rect.name = "FinaleFadeRect"
	_fade_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_fade_rect.color = Color(0.01, 0.01, 0.02, 0.0)
	_fade_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_overlay_layer.add_child(_fade_rect)

	# Sleek Campaign Complete End Card
	_complete_backdrop = ColorRect.new()
	_complete_backdrop.name = "CampaignCompleteOverlay"
	_complete_backdrop.set_anchors_preset(Control.PRESET_FULL_RECT)
	_complete_backdrop.color = Color(0.01, 0.014, 0.028, 0.88)
	_complete_backdrop.visible = false
	_overlay_layer.add_child(_complete_backdrop)

	_complete_card = PanelContainer.new()
	_complete_card.name = "CampaignCompleteCard"
	_complete_card.set_anchors_preset(Control.PRESET_CENTER)
	_complete_card.offset_left = -290.0
	_complete_card.offset_right = 290.0
	_complete_card.offset_top = -205.0
	_complete_card.offset_bottom = 205.0
	var csb := StyleBoxFlat.new()
	csb.bg_color = Color(0.030, 0.040, 0.070, 0.96)
	csb.border_color = Color(0.94, 0.80, 0.44, 0.95)
	csb.border_width_left = 3
	csb.border_width_top = 2
	csb.border_width_right = 2
	csb.border_width_bottom = 2
	csb.corner_radius_top_left = 6
	csb.corner_radius_top_right = 6
	csb.corner_radius_bottom_left = 6
	csb.corner_radius_bottom_right = 6
	csb.content_margin_left = 28
	csb.content_margin_right = 28
	csb.content_margin_top = 24
	csb.content_margin_bottom = 24
	_complete_card.add_theme_stylebox_override("panel", csb)
	_complete_backdrop.add_child(_complete_card)

	var cvb := VBoxContainer.new()
	cvb.add_theme_constant_override("separation", 14)
	cvb.alignment = BoxContainer.ALIGNMENT_CENTER
	_complete_card.add_child(cvb)

	var hdr := Label.new()
	hdr.text = "CAMPAIGN COMPLETE"
	hdr.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	if title_font != null:
		hdr.add_theme_font_override("font", title_font)
	hdr.add_theme_font_size_override("font_size", 28)
	hdr.add_theme_color_override("font_color", Color(0.96, 0.82, 0.46))
	cvb.add_child(hdr)

	var sub := Label.new()
	sub.text = "The Padawan escaped Naboo... yet the Shadow of the Gungan Sith endures."
	sub.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	sub.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	sub.add_theme_font_size_override("font_size", 14)
	sub.add_theme_color_override("font_color", Color(0.76, 0.84, 0.94))
	cvb.add_child(sub)

	var unlocks_lbl := Label.new()
	unlocks_lbl.text = "UNLOCKED: Mace Windu Electrum Hilt  |  Darth Jar Jar Dojo Trial  |  Sith Kyber Crystal"
	unlocks_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	unlocks_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	unlocks_lbl.add_theme_font_size_override("font_size", 13)
	unlocks_lbl.add_theme_color_override("font_color", Color(0.45, 0.90, 1.0))
	cvb.add_child(unlocks_lbl)

	var btn_menu := _make_end_button("Return to Menu")
	btn_menu.pressed.connect(_on_btn_return_menu)
	cvb.add_child(btn_menu)

	var btn_replay := _make_end_button("Replay Naboo Finale")
	btn_replay.pressed.connect(_on_btn_replay_finale)
	cvb.add_child(btn_replay)

	var btn_dojo := _make_end_button("Enter Lightsaber Dojo")
	btn_dojo.pressed.connect(_on_btn_enter_dojo)
	cvb.add_child(btn_dojo)


func _make_end_button(caption: String) -> Button:
	var btn := Button.new()
	btn.text = caption
	btn.custom_minimum_size = Vector2(360.0, 42.0)
	btn.add_theme_font_size_override("font_size", 16)
	var nb := StyleBoxFlat.new()
	nb.bg_color = Color(0.06, 0.085, 0.14, 0.95)
	nb.border_color = Color(0.86, 0.72, 0.38, 0.80)
	nb.border_width_left = 2
	nb.border_width_top = 1
	nb.border_width_right = 1
	nb.border_width_bottom = 1
	nb.corner_radius_top_left = 4
	nb.corner_radius_top_right = 4
	nb.corner_radius_bottom_left = 4
	nb.corner_radius_bottom_right = 4
	var hb := nb.duplicate() as StyleBoxFlat
	hb.bg_color = Color(0.12, 0.17, 0.28, 0.98)
	hb.border_color = Color(0.38, 0.88, 1.0, 0.95)
	btn.add_theme_stylebox_override("normal", nb)
	btn.add_theme_stylebox_override("hover", hb)
	btn.add_theme_stylebox_override("pressed", hb)
	return btn


func _on_btn_return_menu() -> void:
	Engine.time_scale = 1.0
	if SceneTransition != null and SceneTransition.has_method("transition_to_scene"):
		SceneTransition.transition_to_scene(MAIN_MENU_SCENE_PATH, "ORDER 66", "Returning to Main Menu...")
	elif get_tree() != null:
		get_tree().change_scene_to_file(MAIN_MENU_SCENE_PATH)


func _on_btn_replay_finale() -> void:
	Engine.time_scale = 1.0
	if SceneTransition != null and SceneTransition.has_method("transition_to_scene"):
		SceneTransition.transition_to_scene(LEVEL5_SCENE_PATH, "V. SHADOW OVER NABOO", "Restarting Theed Hangar Finale...")
	elif get_tree() != null:
		get_tree().change_scene_to_file(LEVEL5_SCENE_PATH)


func _on_btn_enter_dojo() -> void:
	Engine.time_scale = 1.0
	if SceneTransition != null and SceneTransition.has_method("transition_to_scene"):
		var meta: Dictionary = SceneTransition.get_dojo_transition_meta() if SceneTransition.has_method("get_dojo_transition_meta") else {}
		SceneTransition.transition_to_scene(DOJO_SCENE_PATH, str(meta.get("title", "LIGHTSABER DOJO")), str(meta.get("subtitle", "Entering Sanctuary...")))
	elif get_tree() != null:
		get_tree().change_scene_to_file(DOJO_SCENE_PATH)


func _setup_audio_players() -> void:
	_voice_player = AudioStreamPlayer.new()
	_voice_player.name = "FinaleVoicePlayer"
	_voice_player.bus = "SFX_VO" if AudioServer.get_bus_index("SFX_VO") >= 0 else "Master"
	_voice_player.volume_db = -1.0
	add_child(_voice_player)

	_sfx_player = AudioStreamPlayer.new()
	_sfx_player.name = "FinaleSfxPlayer"
	_sfx_player.bus = "SFX_Direct" if AudioServer.get_bus_index("SFX_Direct") >= 0 else "Master"
	_sfx_player.volume_db = -1.5
	add_child(_sfx_player)

	_engine_player = AudioStreamPlayer.new()
	_engine_player.name = "ARC170SpoolPlayer"
	_engine_player.bus = "SFX_Loops" if AudioServer.get_bus_index("SFX_Loops") >= 0 else "Master"
	_engine_player.volume_db = -8.0
	add_child(_engine_player)


func _play_audio_stem(player: AudioStreamPlayer, stem: String) -> void:
	if DisplayServer.get_name() == "headless" or not is_instance_valid(player):
		return
	var s := _load_campaign_audio(stem)
	if s != null:
		player.stream = s
		player.play()


func _show_subtitle(txt: String, dur: float = 6.5) -> void:
	if is_instance_valid(_subtitle_label) and is_instance_valid(_subtitle_panel):
		_subtitle_label.text = txt
		_subtitle_panel.visible = true
		_subtitle_timer = dur


func _refresh_boss_hp_bar() -> void:
	if not is_instance_valid(_boss_bar_panel):
		return
	var show_bar := (_phase == FinalePhase.PHASE_3_JOINT_BOSS_DUEL or _phase == FinalePhase.PHASE_4_MACE_FALL_DUAL_WIELD) and is_instance_valid(_darth_jar_jar)
	_boss_bar_panel.visible = show_bar
	if show_bar and is_instance_valid(_boss_bar_fill):
		var ratio := clampf(_boss_hp / BOSS_MAX_HP, 0.0, 1.0)
		_boss_bar_fill.size.x = 520.0 * ratio


# ==============================================================================
# 5-PHASE SEMI-SCRIPTED FINALE STATE MACHINE
# ==============================================================================

func _enter_phase_1_reunion() -> void:
	_phase = FinalePhase.PHASE_1_REUNION_AMBUSH
	_wave1_stage = 0
	_blast_door_target_m = 0.0
	_play_audio_stem(_voice_player, "camp_mace_reunion")
	_show_subtitle("MASTER WINDU: You made it, Padawan. Palpatine took my arm, not my resolve. Clone squads incoming — stand with me!", 7.2)
	_spawn_trooper_wave(WAVE_1A_SPAWNS, "Wave1A")
	finale_phase_changed.emit(int(_phase), FinalePhase.keys()[_phase])


func _enter_phase_2_darth_jar_jar_reveal() -> void:
	_clear_all_troopers()
	_phase = FinalePhase.PHASE_2_DARTH_JAR_JAR_REVEAL
	_boss_reveal_elapsed = 0.0
	_blast_door_target_m = BLAST_DOOR_REVEAL_OPEN_M

	if is_instance_valid(_crimson_mist_root):
		_crimson_mist_root.visible = true
	if is_instance_valid(_sun_light):
		_sun_light.light_color = Color(0.95, 0.62, 0.44)
		_sun_light.light_energy = 1.15

	_play_audio_stem(_sfx_player, "camp_sith_reveal_drop")
	_play_audio_stem(_voice_player, "camp_jarjar_reveal")
	_show_subtitle("DARTH JAR JAR: Yousa tinkin' da Jedi survived? Meesa been orchestratin' dis whole war from da shadows!", 7.0)
	if XRManager != null and XRManager.is_vr_active():
		XRManager.trigger_haptic("both", 0.68, 0.25, 85.0)

	_spawn_darth_jar_jar()
	finale_phase_changed.emit(int(_phase), FinalePhase.keys()[_phase])


func _enter_phase_3_joint_boss_duel() -> void:
	if not is_instance_valid(_darth_jar_jar):
		_spawn_darth_jar_jar()
	_phase = FinalePhase.PHASE_3_JOINT_BOSS_DUEL
	_darth_jar_jar.global_position = JAR_JAR_REVEAL_END
	_activate_darth_jar_jar_ai()
	_boss_special_cd = 4.2
	_refresh_boss_hp_bar()
	_show_subtitle("MASTER WINDU: Stay sharp, Padawan! His form is chaotic — flank him with me!", 5.5)
	finale_phase_changed.emit(int(_phase), FinalePhase.keys()[_phase])


func _enter_phase_4_mace_fall_and_dual_wield() -> void:
	_phase = FinalePhase.PHASE_4_MACE_FALL_DUAL_WIELD
	_mace_fall_beat_active = true
	_mace_fall_beat_elapsed = 0.0
	_mace_fallen = true

	_play_audio_stem(_voice_player, "camp_jarjar_mace_fall")
	_show_subtitle("DARTH JAR JAR: Meesa been waitin' a long time for dis, Jedi!", 5.2)

	# Crimson Sith Force lightning from Darth Jar Jar -> Master Mace Windu!
	var dj_pos := _darth_jar_jar.global_position + Vector3.UP * 1.35 if is_instance_valid(_darth_jar_jar) else Vector3(0, 1.35, -8.0)
	var mace_pos := _mace_windu.global_position + Vector3.UP * 1.15 if is_instance_valid(_mace_windu) else Vector3(0, 1.15, 2.0)
	_trigger_sith_lightning(dj_pos, mace_pos, 1.4)
	if DisplayServer.get_name() != "headless" and VfxManager != null:
		VfxManager.spawn_force_ring(mace_pos, Vector3.UP, 3.8)
		VfxManager.spawn_spark_burst(mace_pos, Color(0.75, 0.25, 1.0), 22)
	if XRManager != null and XRManager.is_vr_active():
		XRManager.trigger_haptic("both", 0.72, 0.22, 110.0)

	# Strike down Master Mace Windu cleanly onto the emerald marble floor
	if is_instance_valid(_mace_windu):
		if is_instance_valid(_mace_ai):
			_mace_ai.set_physics_process(false)
		_mace_windu.infinite_health = false
		_mace_windu.health = 0.0
		_mace_windu.is_dead = true
		if is_instance_valid(_mace_windu.lightsaber):
			_mace_windu.lightsaber.retract(true)
			_mace_windu.lightsaber.visible = false
		_mace_windu.play_first_available(PackedStringArray(["jedi_death", "death"]), 0.08)

	# Spawn Mace Windu's glowing Purple Electrum Lightsaber sliding toward the player!
	_spawn_fallen_mace_purple_saber(Vector3(mace_pos.x, 0.14, mace_pos.z))
	_refresh_boss_hp_bar()
	finale_phase_changed.emit(int(_phase), FinalePhase.keys()[_phase])


func _spawn_fallen_mace_purple_saber(origin_pos: Vector3) -> void:
	if is_instance_valid(_fallen_saber_root):
		_fallen_saber_root.queue_free()
	_fallen_saber_root = Node3D.new()
	_fallen_saber_root.name = "FallenMacePurpleSaberPickup"
	_props_root.add_child(_fallen_saber_root)

	var ppos := _player_node.global_position if is_instance_valid(_player_node) else PLAYER_SPAWN_POS
	var to_p := Vector3(ppos.x - origin_pos.x, 0.0, ppos.z - origin_pos.z)
	var dir_p := to_p.normalized() if to_p.length_squared() > 0.04 else Vector3(0.0, 0.0, 1.0)
	_fallen_saber_start = Vector3(origin_pos.x, 0.14, origin_pos.z)
	_fallen_saber_target = Vector3(
		clampf(ppos.x - dir_p.x * 2.4, -10.5, 10.5),
		0.14,
		clampf(ppos.z - dir_p.z * 2.4, -16.0, 17.5)
	)
	_fallen_saber_slide_t = 0.0
	_fallen_saber_wait_t = 0.0
	_fallen_saber_root.global_position = _fallen_saber_start

	# Live ignited Purple Electrum Lightsaber resting horizontally on the emerald marble!
	_fallen_saber_visual = Lightsaber.new()
	_fallen_saber_visual.name = "MaceFallenLightsaber"
	_fallen_saber_visual.rotation_degrees = Vector3(90.0, 0.0, 0.0)
	_fallen_saber_root.add_child(_fallen_saber_visual)
	_fallen_saber_visual.apply_profile(_get_mace_electrum_profile())
	_fallen_saber_visual.ignite(true)

	# Pulsing Violet Force-Beacon Ring & Shimmer Pillar
	_fallen_saber_beacon_mat = StandardMaterial3D.new()
	_fallen_saber_beacon_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_fallen_saber_beacon_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_fallen_saber_beacon_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_fallen_saber_beacon_mat.albedo_color = Color(0.68, 0.24, 1.0, 0.88)

	var ring := MeshInstance3D.new()
	var torus := TorusMesh.new()
	torus.inner_radius = 0.82
	torus.outer_radius = 0.96
	torus.rings = 32
	torus.ring_segments = 12
	ring.mesh = torus
	ring.position = Vector3(0.0, -0.06, 0.0)
	ring.material_override = _fallen_saber_beacon_mat
	_fallen_saber_root.add_child(ring)

	var pillar := MeshInstance3D.new()
	var pcyl := CylinderMesh.new()
	pcyl.top_radius = 0.14
	pcyl.bottom_radius = 0.34
	pcyl.height = 2.6
	pcyl.radial_segments = 24
	pillar.mesh = pcyl
	pillar.position = Vector3(0.0, 1.25, 0.0)
	pillar.material_override = _fallen_saber_beacon_mat
	_fallen_saber_root.add_child(pillar)

	if DisplayServer.get_name() != "headless":
		var pl := OmniLight3D.new()
		pl.position = Vector3(0.0, 0.65, 0.0)
		pl.light_color = Color(0.68, 0.22, 1.0)
		pl.light_energy = 4.6
		pl.omni_range = 8.5
		pl.shadow_enabled = false
		_fallen_saber_root.add_child(pl)

	var lbl := Label3D.new()
	lbl.position = Vector3(0.0, 1.55, 0.0)
	lbl.font_size = 28
	lbl.pixel_size = 0.0022
	lbl.modulate = Color(0.84, 0.56, 1.0)
	lbl.outline_size = 6
	lbl.billboard = BaseMaterial3D.BILLBOARD_FIXED_Y
	lbl.text = "MACE WINDU'S SABER — REACH / FORCE-PULL / [E] TO DUAL-WIELD"
	_fallen_saber_root.add_child(lbl)


## Public testable method (Suite [59]): equips Master Mace Windu's purple electrum lightsaber onto off-hand!
func equip_mace_purple_saber() -> bool:
	if _has_mace_purple_saber:
		return true
	_has_mace_purple_saber = true
	if is_instance_valid(_fallen_saber_root):
		_fallen_saber_root.queue_free()
		_fallen_saber_root = null
		_fallen_saber_visual = null
	_attach_mace_offhand_saber_to_player()

	if DisplayServer.get_name() != "headless":
		if AudioManager != null:
			AudioManager.play_2d("saber_ignite", -2.0, 0.89)
		if is_instance_valid(_player_node) and VfxManager != null:
			VfxManager.spawn_spark_burst(_player_node.global_position + Vector3.UP * 1.1, Color(0.72, 0.26, 1.0), 22)
	if XRManager != null and XRManager.is_vr_active():
		XRManager.trigger_haptic("left", 0.72, 0.18, 160.0)
	_show_subtitle("MASTER WINDU'S PURPLE ELECTRUM SABER EQUIPPED — DUAL-WIELD ACTIVATED!", 4.5)
	mace_purple_saber_equipped.emit()
	return true


func _attach_mace_offhand_saber_to_player() -> void:
	if not is_instance_valid(_player_node):
		return
	if _off_hand_saber != null and is_instance_valid(_off_hand_saber):
		if _off_hand_saber.get_parent() != null:
			_off_hand_saber.get_parent().remove_child(_off_hand_saber)
	else:
		_off_hand_saber = Lightsaber.new()
		_off_hand_saber.name = "MaceOffHandLightsaber"
		_off_hand_saber.wielder = _player_node

	var mace_prof := _get_mace_electrum_profile()
	# VR: mount directly onto off-hand weapon mount so player physically dual-wields both sabers!
	if _vr_rig != null and is_instance_valid(_vr_rig):
		var off_mount: Node3D = null
		if _vr_rig.has_method("get_dominant_hand_name"):
			var dom := str(_vr_rig.call("get_dominant_hand_name"))
			off_mount = _vr_rig.get("right_weapon_mount") as Node3D if dom == "left" else _vr_rig.get("left_weapon_mount") as Node3D
		if off_mount == null:
			off_mount = _vr_rig.get("left_weapon_mount") as Node3D
		if off_mount != null:
			off_mount.add_child(_off_hand_saber)
			_off_hand_saber.transform = Transform3D(Basis.from_euler(Vector3(deg_to_rad(GameConfig.vr_saber_pitch_deg), 0.0, 0.0)), Vector3.ZERO)
			_off_hand_saber.add_to_group("fpv_visible")
			_off_hand_saber.vr_physical_mode = true
			if _off_hand_saber.has_method("set_hero_detail_mode"):
				_off_hand_saber.call("set_hero_detail_mode", true)
			_off_hand_saber.apply_profile(mace_prof)
			_off_hand_saber.ignite(true)
			_off_hand_has_prev = false
			if _vr_rig.has_method("get_off_hand_visual"):
				var off_vis: Variant = _vr_rig.call("get_off_hand_visual")
				if is_instance_valid(off_vis) and off_vis.has_method("set_grip_pose"):
					off_vis.call("set_grip_pose", 0.92, 0.2, true, true)
			return

	# Non-VR: mount Mace's purple off-hand saber onto the player Jedi's FREE off-hand
	# (LeftHand for right-handed Jedi, RightHand for left-handed Jedi so both sabers never stack!).
	var jc := _player_node as JediController
	var use_right_offhand := jc != null and jc.has_method("is_desktop_left_handed") and bool(jc.call("is_desktop_left_handed"))
	var off_hand: BoneAttachment3D = null
	if jc != null and jc.appearance != null:
		off_hand = jc.appearance.get_right_hand_attachment() if use_right_offhand else jc.appearance.get_left_hand_attachment()
	if off_hand != null:
		off_hand.add_child(_off_hand_saber)
		_off_hand_saber.transform = jc.appearance.get_right_hand_grip_transform() if use_right_offhand else jc.appearance.get_left_hand_grip_transform()
	elif jc != null and jc.visual_root != null:
		jc.visual_root.add_child(_off_hand_saber)
		_off_hand_saber.transform = Transform3D(Basis(Vector3.RIGHT, deg_to_rad(70.0)), Vector3(-0.32 if use_right_offhand else 0.32, 1.0, 0.28))
	else:
		_player_node.add_child(_off_hand_saber)
	_off_hand_saber.vr_physical_mode = false
	_off_hand_saber.apply_profile(mace_prof)
	_off_hand_saber.ignite(true)


func _enter_phase_5_slowmo_clash_lockup() -> void:
	if not _has_mace_purple_saber:
		equip_mace_purple_saber()
	_phase = FinalePhase.PHASE_5_CLASH_BREAK_STINGER
	_clash_lockup_active = true
	_clash_broken = false
	_clash_start_usec = Time.get_ticks_usec()
	_clash_has_prev_dom = false
	_final_words_active = false
	_stinger_triggered = false

	# Disable Boss AI during dramatic blade-lock climax & activate Slow-Motion (Engine.time_scale = 0.35)!
	if is_instance_valid(_jar_jar_ai):
		_jar_jar_ai.set_physics_process(false)
	Engine.time_scale = CLASH_SLOWMO_SCALE

	var ppos := _player_node.global_position if is_instance_valid(_player_node) else Vector3(0.0, 0.1, 2.0)
	var dj_pos := _darth_jar_jar.global_position if is_instance_valid(_darth_jar_jar) else Vector3(0.0, 0.1, -1.0)
	var dir := (dj_pos - ppos)
	dir.y = 0.0
	if dir.length_squared() < 0.01:
		dir = Vector3.FORWARD
	else:
		dir = dir.normalized()
	if is_instance_valid(_darth_jar_jar):
		_darth_jar_jar.global_position = ppos + dir * 1.65
		_darth_jar_jar.velocity = Vector3.ZERO
		_darth_jar_jar.rotation.y = atan2(dir.x, dir.z)

	var mid := ppos + dir * 0.85 + Vector3.UP * 1.25
	if is_instance_valid(_clash_flare_root):
		_clash_flare_root.global_position = mid
		_clash_flare_root.visible = true
	_trigger_sith_lightning(mid + Vector3(0.0, 0.15, 0.0), mid + dir * 0.6, 1.4)
	if DisplayServer.get_name() != "headless":
		if AudioManager != null:
			AudioManager.play_2d("saber_clash_1", -1.0, 0.85)
		if VfxManager != null:
			VfxManager.spawn_spark_burst(mid, Color(1.0, 0.72, 0.96), 26)
	if XRManager != null and XRManager.is_vr_active():
		XRManager.trigger_haptic("left", 0.85, 0.35, 140.0)
		XRManager.trigger_haptic("right", 0.85, 0.35, 140.0)

	_refresh_boss_hp_bar()
	_show_subtitle("CLASH LOCKUP — SHOVE / ATTACK TO SHATTER HIS SABERSTAFF!", 2.5)
	finale_phase_changed.emit(int(_phase), FinalePhase.keys()[_phase])


func _execute_clash_break_and_final_words() -> void:
	if _clash_broken:
		return
	_clash_lockup_active = false
	_clash_broken = true
	# CRITICAL: Immediately restore Engine.time_scale = 1.0 cleanly!
	Engine.time_scale = 1.0

	if is_instance_valid(_clash_flare_root):
		_clash_flare_root.visible = false

	# Shatter Darth Jar Jar's double-bladed Sith saberstaff in half!
	_boss_double_blade_intact = false
	var burst_pos := _darth_jar_jar.global_position + Vector3.UP * 1.2 if is_instance_valid(_darth_jar_jar) else Vector3(0, 1.2, -4.0)
	if is_instance_valid(_jar_jar_reverse_blade):
		_jar_jar_reverse_blade.retract(true)
		_jar_jar_reverse_blade.queue_free()
		_jar_jar_reverse_blade = null
	if is_instance_valid(_darth_jar_jar):
		if is_instance_valid(_darth_jar_jar.lightsaber):
			_darth_jar_jar.lightsaber.retract(true)
		_boss_hp = 0.0
		_darth_jar_jar.infinite_health = false
		_darth_jar_jar.health = 0.0
		_darth_jar_jar.is_dead = true
		_darth_jar_jar.velocity = Vector3.ZERO
		_darth_jar_jar.play_first_available(PackedStringArray(["jedi_guard_break", "jedi_death", "death"]), 0.08)

	if DisplayServer.get_name() != "headless":
		if AudioManager != null:
			AudioManager.play_2d("saber_guard_break", -0.5, 0.92)
		if VfxManager != null:
			VfxManager.spawn_spark_burst(burst_pos, Color(1.0, 0.24, 0.16), 28)
			VfxManager.spawn_force_ring(burst_pos, Vector3.UP, 4.6)
	if XRManager != null and XRManager.is_vr_active():
		XRManager.trigger_haptic("both", 0.95, 0.22, 120.0)

	# Darth Jar Jar collapses to his knees in the crimson mist & delivers his chilling final words!
	_final_words_active = true
	_final_words_elapsed = 0.0
	_play_audio_stem(_voice_player, "camp_jarjar_final_words")
	_show_subtitle("DARTH JAR JAR: Theesa just da beginning... theresa whole army of meesa clones! *sinister laugh*", 6.5)
	clash_lockup_broken.emit()


func _trigger_army_of_meesa_clones_stinger(instant_full_reveal: bool = false) -> void:
	if not _stinger_triggered:
		_stinger_triggered = true
		_stinger_elapsed = 0.0
		_blast_door_target_m = BLAST_DOOR_STINGER_OPEN_M
		if is_instance_valid(_stinger_root):
			_stinger_root.visible = true
		if is_instance_valid(_sun_light):
			_sun_light.light_energy = 0.35
		_play_audio_stem(_sfx_player, "camp_sith_reveal_drop")
		_play_audio_stem(_engine_player, "camp_eta2_cockpit_loop")
		# Spool up ARC-170 engines behind the player as Huyang prepares extraction!
		for el in _arc170_engine_lights:
			if is_instance_valid(el):
				el.light_energy = 8.5
				el.omni_range = 18.0
		if is_instance_valid(_huyang_root):
			_huyang_root.global_position = ARC170_POS + Vector3(-2.4, 0.0, 1.8)
		if XRManager != null and XRManager.is_vr_active():
			XRManager.trigger_haptic("both", 0.78, 0.32, 78.0)

	if instant_full_reveal:
		_blast_door_open_m = BLAST_DOOR_STINGER_OPEN_M
		_apply_blast_door_positions()
		_ignite_meesa_clones_up_to(MEESA_CLONE_PAIR_COUNT, MEESA_CLONE_PAIR_COUNT)
		stinger_revealed.emit(_meesa_clone_eye_pairs)


func _ignite_meesa_clones_up_to(eye_count: int, saber_count: int) -> void:
	var target_eyes := clampi(eye_count, 0, _stinger_eye_nodes.size())
	var target_sabers := clampi(saber_count, 0, _stinger_saber_nodes.size())
	for i in target_eyes:
		if is_instance_valid(_stinger_eye_nodes[i]):
			_stinger_eye_nodes[i].visible = true
	if target_sabers > _meesa_clone_sabers_lit and DisplayServer.get_name() != "headless" and AudioManager != null:
		AudioManager.play_2d("saber_ignite", -4.0, 0.79)
	for j in target_sabers:
		if is_instance_valid(_stinger_saber_nodes[j]):
			_stinger_saber_nodes[j].visible = true
	_meesa_clone_eye_pairs = maxi(_meesa_clone_eye_pairs, target_eyes)
	_meesa_clone_sabers_lit = maxi(_meesa_clone_sabers_lit, target_sabers)


func _enter_phase_6_campaign_complete() -> void:
	if _campaign_completed:
		return
	Engine.time_scale = 1.0
	_clash_lockup_active = false
	_phase = FinalePhase.PHASE_6_CAMPAIGN_COMPLETE
	_campaign_completed = true

	# Persist all 4 end-of-campaign unlocks via CampaignManager (dynamic load + safe fallback!)
	_recorded_unlocks = {
		"completed_campaign": true,
		"unlocked_mace_electrum": true,
		"unlocked_jarjar_dojo_trial": true,
		"unlocked_jarjar_crystal": true,
	}
	var cm := _load_campaign_manager_script()
	if cm != null and cm.has_method("mark_campaign_completed"):
		var prog: Variant = cm.call("mark_campaign_completed")
		if prog is Dictionary:
			_recorded_unlocks["completed_campaign"] = bool((prog as Dictionary).get("completed_campaign", true))
			_recorded_unlocks["unlocked_mace_electrum"] = bool((prog as Dictionary).get("unlocked_mace_electrum", true))
			_recorded_unlocks["unlocked_jarjar_dojo_trial"] = bool((prog as Dictionary).get("unlocked_jarjar_dojo_trial", true))
			_recorded_unlocks["unlocked_jarjar_crystal"] = bool((prog as Dictionary).get("unlocked_jarjar_crystal", true))

	if is_instance_valid(_boss_bar_panel):
		_boss_bar_panel.visible = false
	if is_instance_valid(_complete_backdrop):
		_complete_backdrop.visible = true
	if DisplayServer.get_name() != "headless":
		Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
		if AudioManager != null:
			AudioManager.play_stinger("victory_jedi", -2.0)

	finale_phase_changed.emit(int(_phase), FinalePhase.keys()[_phase])
	campaign_completed_signal.emit(_recorded_unlocks.duplicate(true))


# ==============================================================================
# BOSS DAMAGE HANDLER & PER-FRAME / PHYSICS TICKS
# ==============================================================================

func _on_boss_damaged(_src_pos: Vector3, amount: float) -> void:
	if _phase != FinalePhase.PHASE_3_JOINT_BOSS_DUEL and _phase != FinalePhase.PHASE_4_MACE_FALL_DUAL_WIELD:
		return
	var eff := amount
	if _has_mace_purple_saber:
		eff *= (1.0 + DUAL_WIELD_BONUS_MULT) # +45% Dual-Blade bonus damage!
		if DisplayServer.get_name() != "headless" and is_instance_valid(_darth_jar_jar) and VfxManager != null:
			VfxManager.spawn_spark_burst(_darth_jar_jar.global_position + Vector3.UP * 1.15, Color(0.76, 0.28, 1.0), 10)
	_boss_hp = maxf(15.0, _boss_hp - eff)
	if is_instance_valid(_darth_jar_jar):
		_darth_jar_jar.health = _boss_hp
	_refresh_boss_hp_bar()
	_check_boss_phase_thresholds()


func _check_boss_phase_thresholds() -> void:
	if _phase == FinalePhase.PHASE_3_JOINT_BOSS_DUEL and _boss_hp <= BOSS_PHASE4_THRESHOLD_HP:
		_enter_phase_4_mace_fall_and_dual_wield()
	elif _phase == FinalePhase.PHASE_4_MACE_FALL_DUAL_WIELD and _boss_hp <= BOSS_PHASE5_THRESHOLD_HP:
		_enter_phase_5_slowmo_clash_lockup()


func _process(delta: float) -> void:
	if get_tree().paused:
		return
	_anim_clock += delta

	if _subtitle_timer > 0.0:
		_subtitle_timer = maxf(0.0, _subtitle_timer - delta)
		if _subtitle_timer <= 0.0 and is_instance_valid(_subtitle_panel):
			_subtitle_panel.visible = false

	_tick_blast_doors(delta)
	_tick_sith_lightning(delta)

	match _phase:
		FinalePhase.PHASE_1_REUNION_AMBUSH:
			_tick_phase_1()
		FinalePhase.PHASE_2_DARTH_JAR_JAR_REVEAL:
			_tick_phase_2(delta)
		FinalePhase.PHASE_3_JOINT_BOSS_DUEL:
			_tick_boss_combat(delta)
		FinalePhase.PHASE_4_MACE_FALL_DUAL_WIELD:
			_tick_phase_4_mace_saber_and_boss(delta)
		FinalePhase.PHASE_5_CLASH_BREAK_STINGER:
			_tick_phase_5_clash_and_stinger(delta)
		FinalePhase.PHASE_6_CAMPAIGN_COMPLETE:
			pass


func _physics_process(delta: float) -> void:
	if get_tree().paused:
		return
	# Sync external direct HP mutations in tests/combat cleanly
	if is_instance_valid(_darth_jar_jar) and (_phase == FinalePhase.PHASE_3_JOINT_BOSS_DUEL or _phase == FinalePhase.PHASE_4_MACE_FALL_DUAL_WIELD):
		if _darth_jar_jar.health < _boss_hp:
			_boss_hp = _darth_jar_jar.health
			_refresh_boss_hp_bar()
			_check_boss_phase_thresholds()
	# VR Off-Hand Physical Dual-Wield Slash & Deflection Ticker!
	if _has_mace_purple_saber and _vr_rig != null and is_instance_valid(_vr_rig) and is_instance_valid(_off_hand_saber):
		_tick_vr_offhand_dual_wield(delta)


func _tick_blast_doors(delta: float) -> void:
	if not is_equal_approx(_blast_door_open_m, _blast_door_target_m):
		var spd := 2.4 if _stinger_triggered else 2.0
		_blast_door_open_m = move_toward(_blast_door_open_m, _blast_door_target_m, spd * delta)
		_apply_blast_door_positions()


func _apply_blast_door_positions() -> void:
	if is_instance_valid(_blast_door_left):
		_blast_door_left.position.x = _blast_door_left_base_x - _blast_door_open_m
	if is_instance_valid(_blast_door_right):
		_blast_door_right.position.x = _blast_door_right_base_x + _blast_door_open_m


func _tick_phase_1() -> void:
	if _get_living_trooper_count() > 0:
		return
	if _wave1_stage == 0:
		_wave1_stage = 1
		_show_subtitle("MASTER WINDU: Second 501st flank incoming — hold the center aisle!", 4.5)
		_spawn_trooper_wave(WAVE_1B_SPAWNS, "Wave1B")
	else:
		_enter_phase_2_darth_jar_jar_reveal()


func _tick_phase_2(delta: float) -> void:
	_boss_reveal_elapsed += delta
	var u := clampf(_boss_reveal_elapsed / 2.8, 0.0, 1.0)
	if is_instance_valid(_darth_jar_jar):
		_darth_jar_jar.global_position = JAR_JAR_REVEAL_START.lerp(JAR_JAR_REVEAL_END, smoothstep(0.0, 1.0, u))
		_darth_jar_jar.rotation.y = PI
	if u >= 1.0:
		_enter_phase_3_joint_boss_duel()


func _tick_boss_combat(delta: float) -> void:
	if not is_instance_valid(_darth_jar_jar) or not is_instance_valid(_player_node):
		return
	_boss_special_cd -= delta
	if _boss_special_cd <= 0.0:
		_boss_special_cd = _rng.randf_range(5.2, 7.6)
		_fire_jar_jar_boss_special()


func _fire_jar_jar_boss_special() -> void:
	if not is_instance_valid(_darth_jar_jar) or not is_instance_valid(_player_node):
		return
	var dj_pos := _darth_jar_jar.global_position
	var ppos := _player_node.global_position
	var dist := dj_pos.distance_to(ppos)
	if dist > 6.5 and ResourceLoader.exists(BLASTER_BOLT_SCENE_PATH):
		# Fire a deflectable crimson Sith plasma arc bolt straight toward the player!
		var bolt_packed := load(BLASTER_BOLT_SCENE_PATH) as PackedScene
		if bolt_packed != null:
			var bolt := bolt_packed.instantiate() as Node3D
			if bolt != null:
				_vfx_root.add_child(bolt)
				var from_p := dj_pos + Vector3.UP * 1.4
				var dir := ((ppos + Vector3.UP * 1.2) - from_p).normalized()
				bolt.global_position = from_p
				if bolt.has_method("launch"):
					bolt.call("launch", from_p, dir, _darth_jar_jar, "dojo_enemy", 24.0, Color(1.0, 0.14, 0.10))
				elif "direction" in bolt:
					bolt.set("direction", dir)
	elif dist > 3.0:
		# Acrobatic Drunken-Master Sith Force-lunge impulse toward the player!
		var to_p := (ppos - dj_pos)
		to_p.y = 0.0
		if to_p.length_squared() > 0.04:
			_darth_jar_jar.velocity = to_p.normalized() * 11.5 + Vector3.UP * 4.8


func _tick_phase_4_mace_saber_and_boss(delta: float) -> void:
	if _mace_fall_beat_active:
		_mace_fall_beat_elapsed += delta
		if _mace_fall_beat_elapsed >= 3.5:
			_mace_fall_beat_active = false

	_tick_boss_combat(delta)

	if not _has_mace_purple_saber and is_instance_valid(_fallen_saber_root):
		if _fallen_saber_slide_t < 1.0:
			_fallen_saber_slide_t = minf(1.0, _fallen_saber_slide_t + delta * 1.45)
			var ease_t := 1.0 - pow(1.0 - _fallen_saber_slide_t, 3.0)
			_fallen_saber_root.global_position = _fallen_saber_start.lerp(_fallen_saber_target, ease_t)
			if is_instance_valid(_fallen_saber_visual):
				_fallen_saber_visual.rotation.y += delta * 14.0 * (1.0 - ease_t)
		else:
			_fallen_saber_wait_t += delta
			if _fallen_saber_beacon_mat != null:
				_fallen_saber_beacon_mat.albedo_color.a = 0.55 + 0.35 * sin(_anim_clock * 7.0)
			_check_mace_saber_pickup()


func _check_mace_saber_pickup() -> void:
	if _has_mace_purple_saber or not is_instance_valid(_fallen_saber_root) or not is_instance_valid(_player_node):
		return
	var saber_pos := _fallen_saber_root.global_position
	var ppos := _player_node.global_position

	# 1. VR Physical Off-Hand Reach OR Off-Hand Force-Pull!
	if _vr_rig != null and is_instance_valid(_vr_rig):
		if _vr_rig.has_method("get_resolved_off_hand_pos"):
			var off_pos: Vector3 = _vr_rig.call("get_resolved_off_hand_pos")
			if off_pos.distance_to(saber_pos) < 0.95:
				equip_mace_purple_saber()
				return
			if off_pos.distance_to(saber_pos) < 7.0 and _vr_rig.has_method("get_off_grip_controller"):
				var off_c: XRController3D = _vr_rig.call("get_off_grip_controller") as XRController3D
				if is_instance_valid(off_c) and (off_c.get_float("grip") > 0.55 or off_c.get_float("trigger") > 0.55):
					equip_mace_purple_saber()
					return

	# 2. Desktop Walk Near / Press E — OR Auto-Summon after 5.0 s if player keeps fighting!
	var flat_d := Vector2(ppos.x - saber_pos.x, ppos.z - saber_pos.z).length()
	var e_down := Input.is_physical_key_pressed(KEY_E) or Input.is_action_just_pressed("trooper_cover")
	var e_just := e_down and not _e_key_prev
	_e_key_prev = e_down
	if flat_d < 2.6 or (flat_d < 5.8 and e_just) or _fallen_saber_wait_t >= 5.0:
		equip_mace_purple_saber()


func _tick_vr_offhand_dual_wield(delta: float) -> void:
	_off_hand_hit_cd = maxf(0.0, _off_hand_hit_cd - delta)
	var tip := _off_hand_saber.get_blade_tip() if _off_hand_saber.has_method("get_blade_tip") else _off_hand_saber.global_position
	if _off_hand_has_prev and delta > 0.0001:
		var spd := tip.distance_to(_off_hand_prev_tip) / delta
		if spd >= 2.1 and _off_hand_hit_cd <= 0.0 and is_instance_valid(_darth_jar_jar):
			var boss_c := _darth_jar_jar.global_position + Vector3.UP * 1.1
			if tip.distance_to(boss_c) < 1.35:
				_off_hand_hit_cd = 0.28
				var dmg := 62.0 if spd >= 4.2 else 36.0
				_darth_jar_jar.take_damage(dmg, _player_node, tip, (boss_c - _player_node.global_position).normalized() * 3.5)
				if XRManager != null:
					XRManager.trigger_haptic("left", 0.62, 0.08, 175.0)
	_off_hand_prev_tip = tip
	_off_hand_has_prev = true


func _tick_phase_5_clash_and_stinger(delta: float) -> void:
	# Stage 5A: Slow-Motion Final Clash Lockup (1.4 s REAL wall-clock time!)
	if _clash_lockup_active:
		var real_elapsed := float(Time.get_ticks_usec() - _clash_start_usec) / 1000000.0
		var want_break := real_elapsed >= CLASH_SLOWMO_REAL_DURATION

		# Desktop attack/shove break
		if Input.is_action_just_pressed("jedi_light_attack") or Input.is_action_just_pressed("jedi_heavy_attack") \
			or Input.is_action_just_pressed("jedi_jump") or Input.is_physical_key_pressed(KEY_E):
			if real_elapsed >= 0.35:
				want_break = true

		# VR physical blade shove break!
		if _vr_rig != null and is_instance_valid(_vr_rig) and _vr_rig.has_method("get_resolved_dominant_hand_pos"):
			var dom_p: Vector3 = _vr_rig.call("get_resolved_dominant_hand_pos")
			if _clash_has_prev_dom and delta > 0.0001:
				var hand_spd := dom_p.distance_to(_clash_prev_dom_pos) / maxf(delta / maxf(Engine.time_scale, 0.05), 0.001)
				if hand_spd >= 1.8 and real_elapsed >= 0.30:
					want_break = true
			_clash_prev_dom_pos = dom_p
			_clash_has_prev_dom = true

		if want_break:
			_execute_clash_break_and_final_words()
		return

	# Stage 5B: Darth Jar Jar's Final Words -> Army of Meesa Clones Blast-Door Stinger!
	if _final_words_active:
		_final_words_elapsed += delta
		if not _stinger_triggered and _final_words_elapsed >= 2.2:
			_trigger_army_of_meesa_clones_stinger(false)

	if _stinger_triggered:
		_stinger_elapsed += delta
		if is_instance_valid(_stinger_strobe_light):
			_stinger_strobe_light.light_energy = 13.0 if (fmod(_stinger_elapsed * 4.5, 1.0) < 0.45) else 1.8
		# Cascade all 16 pairs of glowing yellow Sith eyes (0.0..1.4 s), then snap ignite 16 crimson sabers (1.3..3.1 s)!
		var eyes_n := int(floorf(clampf(_stinger_elapsed / 1.4, 0.0, 1.0) * float(MEESA_CLONE_PAIR_COUNT)))
		var sabers_n := int(floorf(clampf((_stinger_elapsed - 1.2) / 1.8, 0.0, 1.0) * float(MEESA_CLONE_PAIR_COUNT)))
		_ignite_meesa_clones_up_to(eyes_n, sabers_n)

		if is_instance_valid(_fade_rect):
			_fade_rect.color.a = clampf((_stinger_elapsed - 4.4) / 1.1, 0.0, 1.0)
		if _stinger_elapsed >= 5.6:
			_ignite_meesa_clones_up_to(MEESA_CLONE_PAIR_COUNT, MEESA_CLONE_PAIR_COUNT)
			stinger_revealed.emit(_meesa_clone_eye_pairs)
			_enter_phase_6_campaign_complete()


func _trigger_sith_lightning(from_p: Vector3, to_p: Vector3, dur: float) -> void:
	_lightning_from = from_p
	_lightning_to = to_p
	_lightning_timer = dur
	if is_instance_valid(_lightning_mi):
		_lightning_mi.visible = true


func _tick_sith_lightning(delta: float) -> void:
	if _lightning_timer <= 0.0 or _lightning_mesh == null or not is_instance_valid(_lightning_mi):
		if is_instance_valid(_lightning_mi):
			_lightning_mi.visible = false
		return
	_lightning_timer = maxf(0.0, _lightning_timer - delta)
	_lightning_mesh.clear_surfaces()
	_lightning_mesh.surface_begin(Mesh.PRIMITIVE_LINES)
	for arc_i in 3:
		var prev := _lightning_from
		var segs := 10
		for s in range(1, segs + 1):
			var u := float(s) / float(segs)
			var pt := _lightning_from.lerp(_lightning_to, u)
			if s < segs:
				var jitter := 0.28 * sin(u * PI)
				pt += Vector3(_rng.randf_range(-jitter, jitter), _rng.randf_range(-jitter, jitter), _rng.randf_range(-jitter, jitter))
			_lightning_mesh.surface_add_vertex(prev)
			_lightning_mesh.surface_add_vertex(pt)
			prev = pt
	_lightning_mesh.surface_end()


# ==============================================================================
# PUBLIC TESTABLE API (SUITE [59])
# ==============================================================================

func get_finale_status() -> Dictionary:
	return {
		"phase": int(_phase),
		"phase_name": FinalePhase.keys()[_phase],
		"mace_alive": is_instance_valid(_mace_windu) and not _mace_fallen,
		"mace_fallen": _mace_fallen,
		"has_mace_purple_saber": _has_mace_purple_saber,
		"dual_wield_active": _has_mace_purple_saber and is_instance_valid(_off_hand_saber),
		"boss_spawned": is_instance_valid(_darth_jar_jar),
		"boss_hp": _boss_hp,
		"boss_max_hp": BOSS_MAX_HP,
		"boss_double_blade_intact": _boss_double_blade_intact,
		"clash_lockup_active": _clash_lockup_active,
		"clash_broken": _clash_broken,
		"engine_time_scale": Engine.time_scale,
		"blast_door_open_amount": _blast_door_open_m,
		"meesa_clone_eye_pairs": _meesa_clone_eye_pairs,
		"meesa_clone_sabers_lit": _meesa_clone_sabers_lit,
		"stinger_triggered": _stinger_triggered,
		"campaign_completed": _campaign_completed,
		"unlocks": _recorded_unlocks.duplicate(true),
		"wave_troopers_remaining": _get_living_trooper_count(),
	}


func debug_advance_phase() -> int:
	match _phase:
		FinalePhase.PHASE_1_REUNION_AMBUSH:
			_enter_phase_2_darth_jar_jar_reveal()
		FinalePhase.PHASE_2_DARTH_JAR_JAR_REVEAL:
			_blast_door_open_m = BLAST_DOOR_REVEAL_OPEN_M
			_apply_blast_door_positions()
			_enter_phase_3_joint_boss_duel()
		FinalePhase.PHASE_3_JOINT_BOSS_DUEL:
			_boss_hp = BOSS_PHASE4_THRESHOLD_HP
			if is_instance_valid(_darth_jar_jar):
				_darth_jar_jar.health = _boss_hp
			_enter_phase_4_mace_fall_and_dual_wield()
		FinalePhase.PHASE_4_MACE_FALL_DUAL_WIELD:
			if not _has_mace_purple_saber:
				equip_mace_purple_saber()
			_boss_hp = BOSS_PHASE5_THRESHOLD_HP
			if is_instance_valid(_darth_jar_jar):
				_darth_jar_jar.health = _boss_hp
			_enter_phase_5_slowmo_clash_lockup()
		FinalePhase.PHASE_5_CLASH_BREAK_STINGER:
			if _clash_lockup_active:
				_execute_clash_break_and_final_words()
				_trigger_army_of_meesa_clones_stinger(true)
			elif not _stinger_triggered:
				_trigger_army_of_meesa_clones_stinger(true)
			else:
				_enter_phase_6_campaign_complete()
		FinalePhase.PHASE_6_CAMPAIGN_COMPLETE:
			pass
	return int(_phase)
