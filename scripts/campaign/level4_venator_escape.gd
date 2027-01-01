class_name Level4VenatorEscape
extends Node3D
## Campaign Level 4: Venator Escape -> Hangar Lockdown Override -> ARC-170 Boarding & Encrypted Naboo Beacon (Order 66 v3.0.0).
##
## Playable in both VR (automatic VRPlayerRig) and Non-VR (KB/M & Gamepad) with zero TDM match-end logic.
## Uses the real Venator Star Destroyer GLB wings (Main Hangar, Corridors/Medbay, Hyperdrive Reactor,
## Space Vista), Professor Huyang companion (huyang.glb), 501st Clone Troopers (6 initial + 4 breach),
## interactive red->green Venator Lockdown Console, Hyperdrive ARC-170 boarding zone, and a 6.5 s
## in-engine hyperspace star-tunnel & encrypted Naboo distress holo-waveform finale leading into Level 5.
##
## Strictly adheres to AGENTS.md: ZERO trick-name or combo-line overlays anywhere.

signal player_changed(new_player: Node3D)
signal console_overridden()
signal arc170_boarded()
signal venator_escape_completed()

const LEVEL5_SCENE_PATH := "res://scenes/campaign/level5_naboo_finale.tscn"
const CAMPAIGN_MANAGER_PATH := "res://scripts/campaign/campaign_manager.gd"
const JEDI_SCENE_PATH := "res://scenes/characters/jedi.tscn"
const TROOPER_SCENE_PATH := "res://scenes/characters/trooper.tscn"
const TROOPER_AI_SCRIPT_PATH := "res://scripts/ai/trooper_ai.gd"
const JEDI_ANIM_LIB_PATH := "res://assets/animations/jedi_anim_lib.glb"

const VENATOR_MAIN_HANGAR_GLB := "res://assets/environment/venator_main_hangar.glb"
const VENATOR_CORRIDORS_GLB := "res://assets/environment/venator_corridors_medbay.glb"
const VENATOR_REACTOR_GLB := "res://assets/environment/venator_hyperdrive_reactor.glb"
const VENATOR_SPACE_VISTA_GLB := "res://assets/environment/venator_space_vista.glb"
const VENATOR_SKY_SHADER_PATH := "res://assets/shaders/venator_space_sky.gdshader"
const VENATOR_MAGCON_SHADER_PATH := "res://assets/shaders/venator_magcon_shield.gdshader"
const HUYANG_GLB := "res://assets/characters/huyang.glb"
const CONSOLE_GLB := "res://assets/environment/props/venator_control_console.glb"
const ARC170_GLB := "res://assets/environment/props/arc170_starfighter.glb"
const ARC170_COCKPIT_GLB := "res://assets/environment/props/arc170_cockpit_vr.glb"
const ETA2_CRASHED_GLB := "res://assets/environment/props/eta2_anakin.glb"
const CRATE_LOW_GLB := "res://assets/environment/props/republic_crate_low.glb"
const BARRICADE_GLB := "res://assets/environment/props/clone_field_barricade.glb"

const PLAYER_SPAWN_POS := Vector3(0.0, 0.12, 14.0)
const CRASHED_ETA2_POS := Vector3(-4.8, 0.0, 15.8)
const CONSOLE_POS := Vector3(0.0, 0.0, -20.0)
const ARC170_POS := Vector3(11.5, 0.0, 4.0)
const ARC170_BOARD_ANCHOR := Vector3(8.5, 0.0, 4.0)
const ARC170_BOARD_RADIUS := 4.0
const CONSOLE_INTERACT_DIST := 3.4
const HYPERSPACE_DURATION_SEC := 6.5

const INITIAL_TROOPER_SPAWNS := [
	{"pos": Vector3(-8.5, 0.1, 4.5), "yaw": 0.35},
	{"pos": Vector3(6.5, 0.1, 2.0), "yaw": -0.30},
	{"pos": Vector3(-11.5, 0.1, -6.5), "yaw": 0.45},
	{"pos": Vector3(9.5, 0.1, -7.5), "yaw": -0.45},
	{"pos": Vector3(-4.2, 0.1, -15.2), "yaw": 0.15},
	{"pos": Vector3(4.2, 0.1, -15.2), "yaw": -0.15},
]

const BREACH_TROOPER_SPAWNS := [
	{"pos": Vector3(-21.0, 0.1, -4.0), "yaw": -PI * 0.5},
	{"pos": Vector3(-20.0, 0.1, 2.5), "yaw": -PI * 0.42},
	{"pos": Vector3(21.0, 0.1, -5.0), "yaw": PI * 0.5},
	{"pos": Vector3(19.5, 0.1, 9.5), "yaw": PI * 0.65},
]

var auto_transition_on_complete: bool = true

var _world_env: WorldEnvironment = null
var _key_light: DirectionalLight3D = null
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
var _active_troopers: Array[Node3D] = []
var _trooper_spawn_counter: int = 0
var _is_quest_mobile: bool = false

# Console & ARC-170 Interactive Landmarks
var _console_root: Node3D = null
var _console_beacon_mat: StandardMaterial3D = null
var _console_light: OmniLight3D = null
var _console_prompt_lbl: Label3D = null
var _lockdown_strobes: Array[OmniLight3D] = []

var _arc170_root: Node3D = null
var _arc170_beacon_root: Node3D = null
var _arc170_beacon_mat: StandardMaterial3D = null
var _arc170_beacon_light: OmniLight3D = null
var _arc170_prompt_lbl: Label3D = null
var _arc170_engine_lights: Array[OmniLight3D] = []
var _arc170_start_pos: Vector3 = ARC170_POS

# Hyperspace Sequence Rig & Star Tunnel
var _arc170_cockpit_holder: Node3D = null
var _hyperspace_cam: Camera3D = null
var _hyperspace_tunnel_root: Node3D = null
var _hyperspace_streaks: Array[MeshInstance3D] = []
var _hyperspace_active: bool = false
var _hyperspace_elapsed: float = 0.0
var _hyperspace_sfx_played: bool = false
var _naboo_beacon_played: bool = false

# Minimal Campaign HUD Overlay (Objective pill + Subtitle + Holo-Waveform ONLY — ZERO trick/combo text!)
var _overlay_layer: CanvasLayer = null
var _objective_pill: PanelContainer = null
var _objective_label: Label = null
var _subtitle_panel: PanelContainer = null
var _subtitle_label: Label = null
var _subtitle_timer: float = 0.0
var _holo_wave_panel: PanelContainer = null
var _holo_wave_bars: Array[ColorRect] = []
var _fade_rect: ColorRect = null

var _voice_player: AudioStreamPlayer = null
var _sfx_player: AudioStreamPlayer = null

# Objective State Machine
var _console_overridden: bool = false
var _arc170_boarded: bool = false
var _escape_completed: bool = false
var _transition_started: bool = false
var _anim_clock: float = 0.0
var _e_key_prev: bool = false


func _ready() -> void:
	add_to_group("temple_level")
	add_to_group("campaign_level")
	add_to_group("level4_venator_escape")
	_is_quest_mobile = GameConfig.is_mobile_renderer() if GameConfig != null else false
	GameConfig.game_mode = "campaign"
	GameConfig.preferred_team = "jedi"
	if MatchManager != null:
		MatchManager.match_active = false
		MatchManager.winner = ""
	Engine.time_scale = 1.0

	_resolve_scene_nodes()
	_setup_venator_atmosphere()
	_build_venator_geometry_and_colliders()
	_build_hangar_cover_and_landmarks()
	_setup_acoustic_reverb()
	_build_campaign_overlay()
	_setup_audio_players()
	_spawn_player_jedi()
	_spawn_professor_huyang()
	_spawn_trooper_squad(INITIAL_TROOPER_SPAWNS, "Patrol")
	_register_campaign_checkpoint()

	if XRManager != null and not XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.connect(_on_vr_state_changed)

	if DisplayServer.get_name() != "headless" and (XRManager == null or not XRManager.is_vr_active()):
		Input.mouse_mode = Input.MOUSE_MODE_CAPTURED
	if DisplayServer.get_name() != "headless" and AudioManager != null:
		AudioManager.play_music("temple_ambient_theme")

	_set_objective_text("OBJECTIVE 1: OVERRIDE HANGAR LOCKDOWN CONSOLE")
	_show_subtitle("PROFESSOR HUYANG: The deck is locked down! Fight to the North Control Console and release the hangar clamps — I am right behind you.", 7.0)


func _exit_tree() -> void:
	Engine.time_scale = 1.0
	if XRManager != null and XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.disconnect(_on_vr_state_changed)
	if _vr_rig != null and is_instance_valid(_vr_rig):
		if _vr_rig.has_method("unbind"):
			_vr_rig.call("unbind")
		_vr_rig.queue_free()
		_vr_rig = null


func _resolve_scene_nodes() -> void:
	_world_env = get_node_or_null("WorldEnvironment") as WorldEnvironment
	if _world_env == null:
		_world_env = WorldEnvironment.new()
		_world_env.name = "WorldEnvironment"
		add_child(_world_env)
	_key_light = get_node_or_null("MoonDirectionalLight") as DirectionalLight3D
	if _key_light == null:
		_key_light = DirectionalLight3D.new()
		_key_light.name = "MoonDirectionalLight"
		add_child(_key_light)
	_env_root = get_node_or_null("VenatorNavigation/EnvironmentRoot") as Node3D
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


func _register_campaign_checkpoint() -> void:
	var cm := _load_campaign_manager_script()
	if cm != null and cm.has_method("unlock_level"):
		cm.call("unlock_level", 4)


func _load_campaign_manager_script() -> Script:
	if ResourceLoader.exists(CAMPAIGN_MANAGER_PATH):
		return load(CAMPAIGN_MANAGER_PATH) as Script
	return null


func _build_player_campaign_profile() -> Dictionary:
	var cm := _load_campaign_manager_script()
	if cm != null and cm.has_method("build_jedi_profile_with_forged_saber"):
		var raw: Variant = cm.call("build_jedi_profile_with_forged_saber")
		if raw is Dictionary and not (raw as Dictionary).is_empty():
			return raw as Dictionary
	return GameConfig.sanitize_jedi_profile(GameConfig.player_jedi_profile)


# ==============================================================================
# SAFE ASSET & AUDIO HELPERS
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


func _create_static_trimesh_colliders(root: Node) -> void:
	if root is MeshInstance3D:
		var mi := root as MeshInstance3D
		if mi.mesh != null:
			mi.create_trimesh_collision()
			for ch in mi.get_children():
				if ch is StaticBody3D:
					var sb := ch as StaticBody3D
					sb.collision_layer = 1
					sb.collision_mask = 0
	for child in root.get_children():
		_create_static_trimesh_colliders(child)


# ==============================================================================
# VENATOR ARCHITECTURE, LIGHTING & LANDMARKS
# ==============================================================================

func _setup_venator_atmosphere() -> void:
	var env := Environment.new()
	var sky := Sky.new()
	if ResourceLoader.exists(VENATOR_SKY_SHADER_PATH):
		var sm := ShaderMaterial.new()
		sm.shader = load(VENATOR_SKY_SHADER_PATH) as Shader
		sm.set_shader_parameter("star_density", 0.75 if _is_quest_mobile else 1.15)
		sky.sky_material = sm
	else:
		var psky := ProceduralSkyMaterial.new()
		psky.sky_top_color = Color(0.005, 0.010, 0.022)
		psky.sky_horizon_color = Color(0.028, 0.055, 0.105)
		sky.sky_material = psky
	env.background_mode = Environment.BG_SKY
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.26, 0.32, 0.44)
	env.ambient_light_energy = 0.76
	env.tonemap_mode = Environment.TONE_MAPPER_AGX
	env.tonemap_exposure = 1.24
	env.glow_enabled = true
	env.glow_normalized = true
	env.glow_intensity = 0.56
	env.glow_bloom = 0.12
	env.glow_hdr_threshold = 1.15
	env.fog_enabled = true
	env.fog_mode = Environment.FOG_MODE_EXPONENTIAL
	env.fog_light_color = Color(0.06, 0.10, 0.18)
	env.fog_density = 0.0022
	_world_env.environment = env

	_key_light.light_color = Color(0.78, 0.88, 1.0)
	_key_light.light_energy = 0.86
	_key_light.shadow_enabled = not _is_quest_mobile
	_key_light.rotation_degrees = Vector3(-52.0, 28.0, 0.0)

	if DisplayServer.get_name() != "headless":
		var bay_fill := OmniLight3D.new()
		bay_fill.name = "HangarOverheadFill"
		bay_fill.position = Vector3(0.0, 14.5, 0.0)
		bay_fill.light_color = Color(0.84, 0.90, 1.0)
		bay_fill.light_energy = 6.5
		bay_fill.omni_range = 42.0
		bay_fill.shadow_enabled = false
		add_child(bay_fill)

		for sx in [-18.0, 18.0]:
			var st := OmniLight3D.new()
			st.name = "LockdownStrobe_%d" % int(sx)
			st.position = Vector3(sx, 8.5, -14.0)
			st.light_color = Color(1.0, 0.18, 0.12)
			st.light_energy = 4.2
			st.omni_range = 24.0
			st.shadow_enabled = false
			add_child(st)
			_lockdown_strobes.append(st)


func _build_venator_geometry_and_colliders() -> void:
	var zone_specs := [
		{"id": "main_hangar", "path": VENATOR_MAIN_HANGAR_GLB, "collide": true},
		{"id": "corridors_medbay", "path": VENATOR_CORRIDORS_GLB, "collide": true},
		{"id": "hyperdrive_reactor", "path": VENATOR_REACTOR_GLB, "collide": true},
		{"id": "space_vista", "path": VENATOR_SPACE_VISTA_GLB, "collide": false},
	]
	for zs in zone_specs:
		var inst := _load_glb_instance(str(zs["path"]))
		if inst != null:
			inst.name = "VenatorZone_%s" % str(zs["id"])
			_env_root.add_child(inst)
			if bool(zs["collide"]):
				_create_static_trimesh_colliders(inst)

	# Rock-solid safety floor & aft Mag-Con invisible containment barrier
	var safety := StaticBody3D.new()
	safety.name = "VenatorSafetyColliders"
	safety.collision_layer = 1
	safety.collision_mask = 0
	_env_root.add_child(safety)

	var floor_cs := CollisionShape3D.new()
	var floor_box := BoxShape3D.new()
	floor_box.size = Vector3(130.0, 1.0, 96.0)
	floor_cs.shape = floor_box
	floor_cs.position = Vector3(0.0, -0.5, 0.0)
	safety.add_child(floor_cs)

	var aft_cs := CollisionShape3D.new()
	var aft_box := BoxShape3D.new()
	aft_box.size = Vector3(56.0, 22.0, 1.2)
	aft_cs.shape = aft_box
	aft_cs.position = Vector3(0.0, 11.0, 26.5)
	safety.add_child(aft_cs)

	# Glowing Cyan Aft Mag-Con Shield Curtain at Z = +26.2 m
	var shield_mi := MeshInstance3D.new()
	shield_mi.name = "AftMagConShield"
	var quad := QuadMesh.new()
	quad.size = Vector2(36.0, 16.5)
	shield_mi.mesh = quad
	shield_mi.position = Vector3(0.0, 8.2, 26.1)
	shield_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if ResourceLoader.exists(VENATOR_MAGCON_SHADER_PATH):
		var msm := ShaderMaterial.new()
		msm.shader = load(VENATOR_MAGCON_SHADER_PATH) as Shader
		shield_mi.material_override = msm
	else:
		var smat := StandardMaterial3D.new()
		smat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		smat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		smat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		smat.albedo_color = Color(0.22, 0.80, 1.0, 0.45)
		smat.cull_mode = BaseMaterial3D.CULL_DISABLED
		shield_mi.material_override = smat
	_env_root.add_child(shield_mi)


func _build_hangar_cover_and_landmarks() -> void:
	# 1. Crashed Smoking Eta-2 Interceptor on the landing pad behind spawn
	var eta2_body := StaticBody3D.new()
	eta2_body.name = "CrashedEta2Interceptor"
	eta2_body.collision_layer = 1
	eta2_body.collision_mask = 0
	eta2_body.position = CRASHED_ETA2_POS
	eta2_body.rotation_degrees = Vector3(4.5, 26.0, -9.0)
	_props_root.add_child(eta2_body)
	var eta2_vis := _load_glb_instance(ETA2_CRASHED_GLB)
	if eta2_vis != null:
		eta2_body.add_child(eta2_vis)
	var eta2_cs := CollisionShape3D.new()
	var eta2_box := BoxShape3D.new()
	eta2_box.size = Vector3(4.2, 1.8, 5.2)
	eta2_cs.shape = eta2_box
	eta2_cs.position = Vector3(0.0, 0.9, 0.0)
	eta2_body.add_child(eta2_cs)

	# 2. Tactical cover crates & barricades across the deck
	var cover_spots := [
		{"path": BARRICADE_GLB, "pos": Vector3(-5.5, 0.0, 6.0), "yaw": 0.25},
		{"path": BARRICADE_GLB, "pos": Vector3(4.8, 0.0, 5.2), "yaw": -0.20},
		{"path": CRATE_LOW_GLB, "pos": Vector3(-7.5, 0.0, -3.5), "yaw": 0.1},
		{"path": CRATE_LOW_GLB, "pos": Vector3(5.5, 0.0, -5.0), "yaw": -0.3},
		{"path": BARRICADE_GLB, "pos": Vector3(-3.5, 0.0, -13.0), "yaw": 0.12},
		{"path": BARRICADE_GLB, "pos": Vector3(3.5, 0.0, -13.0), "yaw": -0.12},
	]
	for idx in cover_spots.size():
		var cs_d: Dictionary = cover_spots[idx]
		var cb := StaticBody3D.new()
		cb.name = "HangarCover_%d" % idx
		cb.collision_layer = 1
		cb.collision_mask = 0
		cb.add_to_group("cover_surface")
		cb.position = cs_d["pos"] as Vector3
		cb.rotation.y = float(cs_d["yaw"])
		_props_root.add_child(cb)
		var vis := _load_glb_instance(str(cs_d["path"]))
		if vis != null:
			cb.add_child(vis)
		var col := CollisionShape3D.new()
		var box := BoxShape3D.new()
		box.size = Vector3(2.4, 1.25, 1.1)
		col.shape = box
		col.position = Vector3(0.0, 0.625, 0.0)
		cb.add_child(col)

	# 3. Objective 1 Landmark: Glowing Red -> Green Venator Lockdown Control Console
	_console_root = Node3D.new()
	_console_root.name = "VenatorLockdownConsole"
	_console_root.position = CONSOLE_POS
	_props_root.add_child(_console_root)

	var console_vis := _load_glb_instance(CONSOLE_GLB)
	if console_vis != null:
		_console_root.add_child(console_vis)
	var c_body := StaticBody3D.new()
	c_body.collision_layer = 1
	c_body.collision_mask = 0
	var c_cs := CollisionShape3D.new()
	var c_box := BoxShape3D.new()
	c_box.size = Vector3(3.6, 1.25, 0.95)
	c_cs.shape = c_box
	c_cs.position = Vector3(0.0, 0.62, 0.0)
	c_body.add_child(c_cs)
	_console_root.add_child(c_body)

	# Pulsing Red -> Green Console Holo Beacon Ring & Column
	_console_beacon_mat = StandardMaterial3D.new()
	_console_beacon_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_console_beacon_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_console_beacon_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_console_beacon_mat.albedo_color = Color(1.0, 0.16, 0.12, 0.85)

	var ring_mi := MeshInstance3D.new()
	ring_mi.name = "ConsoleBeaconRing"
	var ring_t := TorusMesh.new()
	ring_t.inner_radius = 1.65
	ring_t.outer_radius = 1.82
	ring_t.rings = 32
	ring_t.ring_segments = 12
	ring_mi.mesh = ring_t
	ring_mi.position = Vector3(0.0, 0.06, 1.2)
	ring_mi.material_override = _console_beacon_mat
	_console_root.add_child(ring_mi)

	var beam_mi := MeshInstance3D.new()
	beam_mi.name = "ConsoleHoloPillar"
	var bcyl := CylinderMesh.new()
	bcyl.top_radius = 0.22
	bcyl.bottom_radius = 0.45
	bcyl.height = 4.2
	bcyl.radial_segments = 24
	beam_mi.mesh = bcyl
	beam_mi.position = Vector3(0.0, 2.2, 0.0)
	beam_mi.material_override = _console_beacon_mat
	_console_root.add_child(beam_mi)

	if DisplayServer.get_name() != "headless":
		_console_light = OmniLight3D.new()
		_console_light.position = Vector3(0.0, 1.8, 0.8)
		_console_light.light_color = Color(1.0, 0.16, 0.12)
		_console_light.light_energy = 4.5
		_console_light.omni_range = 10.0
		_console_light.shadow_enabled = false
		_console_root.add_child(_console_light)

	_console_prompt_lbl = Label3D.new()
	_console_prompt_lbl.name = "ConsolePromptLabel"
	_console_prompt_lbl.position = Vector3(0.0, 2.35, 0.35)
	_console_prompt_lbl.font_size = 32
	_console_prompt_lbl.pixel_size = 0.0024
	_console_prompt_lbl.modulate = Color(1.0, 0.45, 0.38)
	_console_prompt_lbl.outline_size = 6
	_console_prompt_lbl.billboard = BaseMaterial3D.BILLBOARD_FIXED_Y
	_console_prompt_lbl.text = "LOCKDOWN CONSOLE — [E] / TOUCH TO OVERRIDE"
	_console_root.add_child(_console_prompt_lbl)

	# 4. Objective 2 Landmark: Parked Hyperdrive ARC-170 Starfighter aimed toward Aft Mag-Con Shield (+Z)
	_arc170_root = Node3D.new()
	_arc170_root.name = "EscapeARC170Starfighter"
	_arc170_root.position = ARC170_POS
	_arc170_root.rotation.y = 0.0
	_arc170_start_pos = ARC170_POS
	_props_root.add_child(_arc170_root)

	var arc_vis := _load_glb_instance(ARC170_GLB)
	if arc_vis != null:
		arc_vis.name = "ARC170Mesh"
		_arc170_root.add_child(arc_vis)

	var arc_body := StaticBody3D.new()
	arc_body.name = "ARC170Collider"
	arc_body.collision_layer = 1
	arc_body.collision_mask = 0
	var arc_cs := CollisionShape3D.new()
	var arc_box := BoxShape3D.new()
	arc_box.size = Vector3(4.8, 2.4, 8.2)
	arc_cs.shape = arc_box
	arc_cs.position = Vector3(0.0, 1.2, 0.0)
	arc_body.add_child(arc_cs)
	_arc170_root.add_child(arc_body)

	# ARC-170 twin engine thruster lights (boosted during launch!)
	if DisplayServer.get_name() != "headless":
		for sx in [-1.15, 1.15]:
			var el := OmniLight3D.new()
			el.name = "ARC170EngineGlow_%d" % int(sx * 10.0)
			el.position = Vector3(sx, 1.25, -4.4)
			el.light_color = Color(0.28, 0.78, 1.0)
			el.light_energy = 1.6
			el.omni_range = 8.0
			el.shadow_enabled = false
			_arc170_root.add_child(el)
			_arc170_engine_lights.append(el)

	# Pulsing Cyan Boarding Beacon beside the ARC-170 cockpit ramp (activates after Objective 1!)
	_arc170_beacon_root = Node3D.new()
	_arc170_beacon_root.name = "ARC170BoardingBeacon"
	_arc170_beacon_root.position = ARC170_BOARD_ANCHOR
	_arc170_beacon_root.visible = false
	_props_root.add_child(_arc170_beacon_root)

	_arc170_beacon_mat = StandardMaterial3D.new()
	_arc170_beacon_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_arc170_beacon_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_arc170_beacon_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_arc170_beacon_mat.albedo_color = Color(0.22, 0.90, 1.0, 0.88)

	var br_mi := MeshInstance3D.new()
	var br_torus := TorusMesh.new()
	br_torus.inner_radius = 2.0
	br_torus.outer_radius = 2.24
	br_torus.rings = 32
	br_torus.ring_segments = 12
	br_mi.mesh = br_torus
	br_mi.position = Vector3(0.0, 0.08, 0.0)
	br_mi.material_override = _arc170_beacon_mat
	_arc170_beacon_root.add_child(br_mi)

	var bcol_mi := MeshInstance3D.new()
	var bcol_cyl := CylinderMesh.new()
	bcol_cyl.top_radius = 0.28
	bcol_cyl.bottom_radius = 0.65
	bcol_cyl.height = 5.4
	bcol_cyl.radial_segments = 24
	bcol_mi.mesh = bcol_cyl
	bcol_mi.position = Vector3(0.0, 2.7, 0.0)
	bcol_mi.material_override = _arc170_beacon_mat
	_arc170_beacon_root.add_child(bcol_mi)

	if DisplayServer.get_name() != "headless":
		_arc170_beacon_light = OmniLight3D.new()
		_arc170_beacon_light.position = Vector3(0.0, 2.0, 0.0)
		_arc170_beacon_light.light_color = Color(0.24, 0.92, 1.0)
		_arc170_beacon_light.light_energy = 5.2
		_arc170_beacon_light.omni_range = 12.0
		_arc170_beacon_light.shadow_enabled = false
		_arc170_beacon_root.add_child(_arc170_beacon_light)

	_arc170_prompt_lbl = Label3D.new()
	_arc170_prompt_lbl.position = Vector3(0.0, 2.8, 0.0)
	_arc170_prompt_lbl.font_size = 34
	_arc170_prompt_lbl.pixel_size = 0.0024
	_arc170_prompt_lbl.modulate = Color(0.45, 0.94, 1.0)
	_arc170_prompt_lbl.outline_size = 6
	_arc170_prompt_lbl.billboard = BaseMaterial3D.BILLBOARD_FIXED_Y
	_arc170_prompt_lbl.text = "ARC-170 HYPERDRIVE FIGHTER — ENTER TO LAUNCH"
	_arc170_beacon_root.add_child(_arc170_prompt_lbl)


func _setup_acoustic_reverb() -> void:
	if AudioManager != null and AudioManager.has_method("set_reverb_preset"):
		AudioManager.set_reverb_preset("venator")


# ==============================================================================
# PLAYER JEDI, PROFESSOR HUYANG & 501ST CLONE TROOPERS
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
	jedi.name = "CampaignPlayerJedi"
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


func _on_vr_state_changed(active: bool) -> void:
	if _hyperspace_active:
		return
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
			if DisplayServer.get_name() != "headless":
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
	if _hyperspace_active or not is_instance_valid(_player_node):
		return
	# Campaign checkpoint respawn cleanly on the landing pad with full HP
	if _player_node.has_method("respawn"):
		_player_node.call("respawn", PLAYER_SPAWN_POS)
	elif "is_dead" in _player_node:
		_player_node.set("is_dead", false)
		_player_node.global_position = PLAYER_SPAWN_POS
	if "max_health" in _player_node and "health" in _player_node:
		_player_node.set("health", float(_player_node.get("max_health")))
	_show_subtitle("PROFESSOR HUYANG: Focus, Padawan — regroup and push forward!", 4.0)


func _spawn_professor_huyang() -> void:
	_huyang_root = Node3D.new()
	_huyang_root.name = "ProfessorHuyangCompanion"
	_huyang_root.position = Vector3(2.4, 0.0, 13.2)
	_actors_root.add_child(_huyang_root)

	var vis_anchor := Node3D.new()
	vis_anchor.name = "VisualRoot"
	vis_anchor.rotation.y = PI
	_huyang_root.add_child(vis_anchor)

	var huyang_inst := _load_glb_instance(HUYANG_GLB)
	if huyang_inst != null:
		huyang_inst.name = "HuyangModel"
		vis_anchor.add_child(huyang_inst)
		_bind_companion_animations(vis_anchor, huyang_inst)


func _bind_companion_animations(vis_root: Node3D, model_root: Node3D) -> void:
	var sk := _find_first_skeleton(model_root)
	if sk == null:
		return
	var ap := AnimationPlayer.new()
	ap.name = "HuyangAnimPlayer"
	vis_root.add_child(ap)
	ap.root_node = NodePath("..")
	var lib := AnimationLibrary.new()
	ap.add_animation_library("", lib)
	_huyang_anim = ap

	if ResourceLoader.exists(JEDI_ANIM_LIB_PATH):
		var anim_packed := load(JEDI_ANIM_LIB_PATH) as PackedScene
		if anim_packed != null:
			var ainst := anim_packed.instantiate()
			var sk_prefix := String(vis_root.get_path_to(sk))
			var src_players: Array[AnimationPlayer] = []
			_collect_anim_players(ainst, src_players)
			for sap in src_players:
				for lname in sap.get_animation_library_list():
					var slib := sap.get_animation_library(lname)
					if slib == null:
						continue
					for aname in slib.get_animation_list():
						var clean := String(aname).to_lower()
						if not (clean.contains("idle") or clean.contains("walk") or clean.contains("run")):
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
	for pref in ["jedi_idle_ready", "jedi_idle"]:
		if lib.has_animation(pref):
			ap.play(pref)
			break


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


func _spawn_trooper_squad(spawns: Array, tag: String) -> void:
	if not ResourceLoader.exists(TROOPER_SCENE_PATH):
		return
	var trooper_packed := load(TROOPER_SCENE_PATH) as PackedScene
	var ai_script := load(TROOPER_AI_SCRIPT_PATH) as Script if ResourceLoader.exists(TROOPER_AI_SCRIPT_PATH) else null
	if trooper_packed == null:
		return
	for sp in spawns:
		var tr := trooper_packed.instantiate() as Node3D
		if tr == null:
			continue
		_trooper_spawn_counter += 1
		tr.name = "Venator501st_%s_%d" % [tag, _trooper_spawn_counter]
		if "team" in tr:
			tr.set("team", "trooper")
		if "is_player_controlled" in tr:
			tr.set("is_player_controlled", false)
		if "is_bot" in tr:
			tr.set("is_bot", true)
		if "trooper_skin_id" in tr:
			tr.set("trooper_skin_id", "standard_501st")
		if "clone_profile" in tr and GameConfig != null:
			tr.set("clone_profile", GameConfig.get_map_npc_clone_profile("venator_hangar"))
		_actors_root.add_child(tr)
		tr.global_position = sp["pos"] as Vector3
		tr.rotation.y = float(sp["yaw"])
		tr.add_to_group("trooper")
		tr.add_to_group("troopers")
		tr.add_to_group("character")
		tr.add_to_group("characters")
		_set_character_camera_active(tr, false)
		if ai_script != null:
			var ai_n: Node = ai_script.new()
			ai_n.name = "TrooperAI"
			tr.add_child(ai_n)
		_active_troopers.append(tr)


# ==============================================================================
# MINIMAL OVERLAY & AUDIO (ZERO TRICK/COMBO TEXT)
# ==============================================================================

func _build_campaign_overlay() -> void:
	_overlay_layer = CanvasLayer.new()
	_overlay_layer.name = "VenatorEscapeOverlay"
	_overlay_layer.layer = 12
	add_child(_overlay_layer)

	# Sleek minimal top-center objective pill
	_objective_pill = PanelContainer.new()
	_objective_pill.name = "ObjectivePill"
	_objective_pill.set_anchors_preset(Control.PRESET_CENTER_TOP)
	_objective_pill.offset_left = -260.0
	_objective_pill.offset_right = 260.0
	_objective_pill.offset_top = 18.0
	_objective_pill.offset_bottom = 56.0
	_objective_pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var osb := StyleBoxFlat.new()
	osb.bg_color = Color(0.025, 0.038, 0.068, 0.82)
	osb.border_color = Color(0.92, 0.78, 0.42, 0.82)
	osb.border_width_left = 3
	osb.border_width_top = 1
	osb.border_width_right = 1
	osb.border_width_bottom = 1
	osb.corner_radius_top_left = 4
	osb.corner_radius_top_right = 4
	osb.corner_radius_bottom_left = 4
	osb.corner_radius_bottom_right = 4
	osb.content_margin_left = 16
	osb.content_margin_right = 16
	osb.content_margin_top = 6
	osb.content_margin_bottom = 6
	_objective_pill.add_theme_stylebox_override("panel", osb)
	_overlay_layer.add_child(_objective_pill)

	_objective_label = Label.new()
	_objective_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_objective_label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_objective_label.add_theme_font_size_override("font_size", 15)
	_objective_label.add_theme_color_override("font_color", Color(0.95, 0.86, 0.54))
	_objective_pill.add_child(_objective_label)

	# Encrypted Jedi Distress Holo-Waveform (shown ONLY during the Naboo beacon in hyperspace!)
	_holo_wave_panel = PanelContainer.new()
	_holo_wave_panel.name = "NabooDistressHoloWaveform"
	_holo_wave_panel.set_anchors_preset(Control.PRESET_CENTER_BOTTOM)
	_holo_wave_panel.offset_left = -210.0
	_holo_wave_panel.offset_right = 210.0
	_holo_wave_panel.offset_top = -182.0
	_holo_wave_panel.offset_bottom = -110.0
	_holo_wave_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var hsb := StyleBoxFlat.new()
	hsb.bg_color = Color(0.015, 0.055, 0.11, 0.82)
	hsb.border_color = Color(0.28, 0.84, 1.0, 0.88)
	hsb.border_width_left = 2
	hsb.border_width_top = 1
	hsb.border_width_right = 2
	hsb.border_width_bottom = 1
	hsb.corner_radius_top_left = 6
	hsb.corner_radius_top_right = 6
	hsb.corner_radius_bottom_left = 6
	hsb.corner_radius_bottom_right = 6
	hsb.content_margin_left = 14
	hsb.content_margin_right = 14
	hsb.content_margin_top = 8
	hsb.content_margin_bottom = 8
	_holo_wave_panel.add_theme_stylebox_override("panel", hsb)
	_holo_wave_panel.visible = false
	_overlay_layer.add_child(_holo_wave_panel)

	var wave_box := HBoxContainer.new()
	wave_box.alignment = BoxContainer.ALIGNMENT_CENTER
	wave_box.add_theme_constant_override("separation", 5)
	_holo_wave_panel.add_child(wave_box)
	for i in 24:
		var bar := ColorRect.new()
		bar.custom_minimum_size = Vector2(9.0, 14.0)
		bar.size_flags_vertical = Control.SIZE_SHRINK_CENTER
		bar.color = Color(0.32, 0.88, 1.0, 0.92)
		wave_box.add_child(bar)
		_holo_wave_bars.append(bar)

	# Bottom voice subtitle panel
	_subtitle_panel = PanelContainer.new()
	_subtitle_panel.name = "CampaignSubtitle"
	_subtitle_panel.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
	_subtitle_panel.offset_left = 220.0
	_subtitle_panel.offset_right = -220.0
	_subtitle_panel.offset_top = -96.0
	_subtitle_panel.offset_bottom = -26.0
	_subtitle_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var ssb := StyleBoxFlat.new()
	ssb.bg_color = Color(0.02, 0.032, 0.058, 0.80)
	ssb.border_color = Color(0.32, 0.84, 1.0, 0.65)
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
	_subtitle_label.add_theme_color_override("font_color", Color(0.92, 0.96, 1.0))
	_subtitle_panel.add_child(_subtitle_label)

	_fade_rect = ColorRect.new()
	_fade_rect.name = "HyperspaceFadeRect"
	_fade_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_fade_rect.color = Color(0.78, 0.94, 1.0, 0.0)
	_fade_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_overlay_layer.add_child(_fade_rect)


func _setup_audio_players() -> void:
	_voice_player = AudioStreamPlayer.new()
	_voice_player.name = "CampaignVoicePlayer"
	_voice_player.bus = "SFX_VO" if AudioServer.get_bus_index("SFX_VO") >= 0 else "Master"
	_voice_player.volume_db = -1.0
	add_child(_voice_player)

	_sfx_player = AudioStreamPlayer.new()
	_sfx_player.name = "CampaignSfxPlayer"
	_sfx_player.bus = "SFX_Direct" if AudioServer.get_bus_index("SFX_Direct") >= 0 else "Master"
	_sfx_player.volume_db = -2.0
	add_child(_sfx_player)


func _play_audio_stem(player: AudioStreamPlayer, stem: String) -> void:
	if DisplayServer.get_name() == "headless" or not is_instance_valid(player):
		return
	var s := _load_campaign_audio(stem)
	if s != null:
		player.stream = s
		player.play()


func _set_objective_text(txt: String) -> void:
	if is_instance_valid(_objective_label):
		_objective_label.text = txt


func _show_subtitle(txt: String, dur: float = 6.0) -> void:
	if is_instance_valid(_subtitle_label) and is_instance_valid(_subtitle_panel):
		_subtitle_label.text = txt
		_subtitle_panel.visible = true
		_subtitle_timer = dur


# ==============================================================================
# RUNTIME LOOP: INTERACTIONS, HUYANG COMPANION & 6.5 s HYPERSPACE SEQUENCE
# ==============================================================================

func _process(delta: float) -> void:
	if get_tree().paused:
		return
	_anim_clock += delta

	if _subtitle_timer > 0.0:
		_subtitle_timer = maxf(0.0, _subtitle_timer - delta)
		if _subtitle_timer <= 0.0 and is_instance_valid(_subtitle_panel):
			_subtitle_panel.visible = false

	# Pulse lockdown strobes & beacon alpha
	var pulse := 0.55 + 0.45 * sin(_anim_clock * 5.2)
	for st in _lockdown_strobes:
		if is_instance_valid(st):
			st.light_energy = (1.8 + 2.6 * pulse) if not _console_overridden else 2.2
	if _console_beacon_mat != null:
		_console_beacon_mat.albedo_color.a = 0.50 + 0.38 * pulse
	if _arc170_beacon_mat != null and is_instance_valid(_arc170_beacon_root) and _arc170_beacon_root.visible:
		_arc170_beacon_mat.albedo_color.a = 0.52 + 0.40 * (0.5 + 0.5 * sin(_anim_clock * 6.4))

	if _escape_completed:
		if auto_transition_on_complete and not _transition_started:
			_transition_to_level5()
		return

	if _hyperspace_active:
		_tick_hyperspace_sequence(delta)
		return

	_update_huyang_companion(delta)
	_poll_objective_interactions()


func _update_huyang_companion(delta: float) -> void:
	if not is_instance_valid(_huyang_root) or not is_instance_valid(_player_node):
		return
	var goal := ARC170_BOARD_ANCHOR + Vector3(-1.8, 0.0, -1.2) if _console_overridden else (_player_node.global_position + Vector3(2.0, 0.0, 1.5))
	goal.y = 0.0
	var cur := _huyang_root.global_position
	var to_g := goal - cur
	to_g.y = 0.0
	var dist := to_g.length()
	if dist > 1.8:
		var spd := 5.6 if _console_overridden else 4.6
		var dir := to_g / dist
		_huyang_root.global_position += dir * minf(spd * delta, dist - 1.4)
		_huyang_root.rotation.y = lerp_angle(_huyang_root.rotation.y, atan2(-dir.x, -dir.z), clampf(delta * 8.0, 0.0, 1.0))
		if is_instance_valid(_huyang_anim) and _huyang_anim.has_animation("jedi_run") and _huyang_anim.current_animation != "jedi_run":
			_huyang_anim.play("jedi_run")
	else:
		if is_instance_valid(_huyang_anim) and _huyang_anim.has_animation("jedi_idle_ready") and _huyang_anim.current_animation != "jedi_idle_ready":
			_huyang_anim.play("jedi_idle_ready")


func _poll_objective_interactions() -> void:
	if not is_instance_valid(_player_node) or (GameConfig != null and GameConfig.gameplay_input_blocked):
		return
	var ppos := _player_node.global_position

	# Objective 1: Console Override (E key OR VR hand physical touch!)
	if not _console_overridden:
		var e_down := Input.is_physical_key_pressed(KEY_E) or Input.is_action_just_pressed("trooper_cover")
		var e_just := e_down and not _e_key_prev
		_e_key_prev = e_down

		var dist_console := Vector2(ppos.x - CONSOLE_POS.x, ppos.z - CONSOLE_POS.z).length()
		var vr_touched := false
		if _vr_rig != null and is_instance_valid(_vr_rig) and _vr_rig.has_method("get_resolved_dominant_hand_pos"):
			var console_panel_pos := CONSOLE_POS + Vector3(0.0, 1.05, 0.25)
			var dom_p: Vector3 = _vr_rig.call("get_resolved_dominant_hand_pos")
			var off_p: Vector3 = _vr_rig.call("get_resolved_off_hand_pos")
			if dom_p.distance_to(console_panel_pos) < 1.15 or off_p.distance_to(console_panel_pos) < 1.15:
				vr_touched = true
		if (dist_console <= CONSOLE_INTERACT_DIST and e_just) or vr_touched:
			trigger_console_override()
		return

	# Objective 2: Enter pulsing cyan ARC-170 Boarding Zone (dist < 4.0 m)
	if not _arc170_boarded:
		var d_anchor := Vector2(ppos.x - ARC170_BOARD_ANCHOR.x, ppos.z - ARC170_BOARD_ANCHOR.z).length()
		var d_ship := Vector2(ppos.x - ARC170_POS.x, ppos.z - ARC170_POS.z).length()
		if d_anchor < ARC170_BOARD_RADIUS or d_ship < ARC170_BOARD_RADIUS:
			board_arc170()


func trigger_console_override() -> bool:
	if _console_overridden:
		return false
	_console_overridden = true

	# Flip console beacon & hangar lockdown strobes RED -> EMERALD GREEN!
	var green_col := Color(0.18, 0.96, 0.42)
	if _console_beacon_mat != null:
		_console_beacon_mat.albedo_color = Color(green_col.r, green_col.g, green_col.b, 0.78)
	if is_instance_valid(_console_light):
		_console_light.light_color = green_col
	for st in _lockdown_strobes:
		if is_instance_valid(st):
			st.light_color = green_col
	if is_instance_valid(_console_prompt_lbl):
		_console_prompt_lbl.modulate = Color(0.42, 1.0, 0.58)
		_console_prompt_lbl.text = "LOCKDOWN OVERRIDDEN — HANGAR CLEARED!"

	# Ignite pulsing cyan boarding beacon on the ARC-170
	if is_instance_valid(_arc170_beacon_root):
		_arc170_beacon_root.visible = true

	# Spawn 4-Trooper breach reinforcement squad trying to block your sprint back!
	_spawn_trooper_squad(BREACH_TROOPER_SPAWNS, "Breach")

	if DisplayServer.get_name() != "headless":
		if AudioManager != null:
			AudioManager.play_2d("dojo_star_chime", -3.0, 1.08)
		if VfxManager != null:
			VfxManager.spawn_force_ring(CONSOLE_POS + Vector3.UP * 1.1, Vector3.UP, 2.6)
	if XRManager != null and XRManager.is_vr_active():
		XRManager.trigger_haptic("both", 0.48, 0.12, 150.0)

	_set_objective_text("OBJECTIVE 2: FIGHT BACK & BOARD THE HYPERDRIVE ARC-170")
	_show_subtitle("PROFESSOR HUYANG: Clamps released! Clone reinforcements breaching — fight back to the ARC-170!", 6.2)
	console_overridden.emit()
	return true


func board_arc170() -> bool:
	if _arc170_boarded:
		return false
	if not _console_overridden:
		_console_overridden = true
	_arc170_boarded = true
	_hyperspace_active = true
	_hyperspace_elapsed = 0.0
	_hyperspace_sfx_played = false
	_naboo_beacon_played = false

	# Hide boarding beacon & freeze combat cleanly
	if is_instance_valid(_arc170_beacon_root):
		_arc170_beacon_root.visible = false
	if is_instance_valid(_huyang_root):
		_huyang_root.visible = false
	if is_instance_valid(_player_node):
		_player_node.visible = false
		if _player_node.has_method("set_player_controlled"):
			_player_node.call("set_player_controlled", false)
		_set_character_camera_active(_player_node, false)
	for tr in _active_troopers:
		if is_instance_valid(tr):
			tr.set_physics_process(false)
			for ch in tr.get_children():
				if ch.name == "TrooperAI":
					ch.set_physics_process(false)

	# Boost ARC-170 engines for heroic hangar blast-out!
	for el in _arc170_engine_lights:
		if is_instance_valid(el):
			el.light_energy = 11.0
			el.omni_range = 24.0

	_build_hyperspace_camera_and_tunnel()
	_set_objective_text("HYPERSPACE JUMP — ENCRYPTED TRANSMISSION")
	arc170_boarded.emit()
	return true


func _build_hyperspace_camera_and_tunnel() -> void:
	# Hide exterior ARC-170 mesh once seated inside the real Omega Squadrons 3D ARC-170 Cockpit!
	var ext_mesh := _arc170_root.get_node_or_null("ARC170Mesh") as Node3D
	if is_instance_valid(ext_mesh):
		ext_mesh.visible = false

	# Mount Omega Squadrons ARC-170 VR Cockpit facing +Z (straight out the Venator Mag-Con shield!)
	_arc170_cockpit_holder = Node3D.new()
	_arc170_cockpit_holder.name = "ARC170CockpitRig"
	_arc170_cockpit_holder.position = Vector3(0.0, 1.55, 0.0)
	_arc170_cockpit_holder.rotation_degrees = Vector3(0.0, 180.0, 0.0)
	_arc170_root.add_child(_arc170_cockpit_holder)

	var ck_inst := _load_glb_instance(ARC170_COCKPIT_GLB)
	if ck_inst != null:
		ck_inst.name = "ARC170CockpitVR"
		ck_inst.position = Vector3.ZERO
		_arc170_cockpit_holder.add_child(ck_inst)

	if DisplayServer.get_name() != "headless":
		var ck_light := OmniLight3D.new()
		ck_light.name = "ARC170CockpitDashLight"
		ck_light.position = Vector3(0.0, 0.08, -0.25)
		ck_light.light_color = Color(0.46, 0.80, 0.96)
		ck_light.light_energy = 0.34
		ck_light.light_specular = 0.16
		ck_light.omni_range = 2.6
		ck_light.shadow_enabled = false
		_arc170_cockpit_holder.add_child(ck_light)

	# Desktop Pilot Camera seated at exact Omega Squadrons ARC-170 eye origin (0, 0, 0) looking -Z (= +Z world!)
	_hyperspace_cam = Camera3D.new()
	_hyperspace_cam.name = "ARC170LaunchCamera"
	_hyperspace_cam.fov = 74.0
	_hyperspace_cam.near = 0.03
	_hyperspace_cam.far = 2200.0
	_arc170_cockpit_holder.add_child(_hyperspace_cam)
	_hyperspace_cam.position = Vector3.ZERO
	_hyperspace_cam.rotation = Vector3.ZERO
	if XRManager == null or not XRManager.is_vr_active():
		_hyperspace_cam.current = true
		_hyperspace_cam.make_current()
	elif _vr_rig != null and is_instance_valid(_vr_rig):
		# Seat VR rig at exact Omega Squadrons ARC-170 pilot eye origin (0, 0, 0) inside the cockpit!
		if _vr_rig.has_method("unbind"):
			_vr_rig.call("unbind")
		_vr_rig.top_level = false
		if _vr_rig.get_parent() != _arc170_cockpit_holder:
			_vr_rig.get_parent().remove_child(_vr_rig)
			_arc170_cockpit_holder.add_child(_vr_rig)
		_vr_rig.position = Vector3.ZERO
		_vr_rig.rotation = Vector3.ZERO

	# 96 glowing blue/white stretched hyperspace star-tunnel streaks around the ARC-170!
	_hyperspace_tunnel_root = Node3D.new()
	_hyperspace_tunnel_root.name = "HyperspaceStarTunnel"
	_hyperspace_tunnel_root.visible = false
	_arc170_root.add_child(_hyperspace_tunnel_root)

	var streak_mat := StandardMaterial3D.new()
	streak_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	streak_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	streak_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	streak_mat.albedo_color = Color(0.56, 0.88, 1.0, 0.92)

	var white_mat := StandardMaterial3D.new()
	white_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	white_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	white_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	white_mat.albedo_color = Color(0.92, 0.98, 1.0, 0.96)

	var rng := RandomNumberGenerator.new()
	rng.seed = 66170
	_hyperspace_streaks.clear()
	for i in 96:
		var mi := MeshInstance3D.new()
		var cyl := CylinderMesh.new()
		cyl.top_radius = rng.randf_range(0.04, 0.11)
		cyl.bottom_radius = cyl.top_radius
		cyl.height = rng.randf_range(16.0, 42.0)
		cyl.radial_segments = 8
		mi.mesh = cyl
		mi.rotation_degrees.x = 90.0
		var ang := rng.randf_range(0.0, TAU)
		var rad := rng.randf_range(5.5, 28.0)
		mi.position = Vector3(cos(ang) * rad, sin(ang) * rad, rng.randf_range(-20.0, 95.0))
		mi.material_override = white_mat if (i % 3 == 0) else streak_mat
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_hyperspace_tunnel_root.add_child(mi)
		_hyperspace_streaks.append(mi)


func _tick_hyperspace_sequence(delta: float) -> void:
	_hyperspace_elapsed = minf(HYPERSPACE_DURATION_SEC, _hyperspace_elapsed + delta)
	_evaluate_hyperspace_state(delta)


func _evaluate_hyperspace_state(delta: float) -> void:
	# Stage A (0.0 .. 1.8 s): ARC-170 lifts & blasts straight out through the Venator Mag-Con Shield (+Z)
	var launch_u := clampf(_hyperspace_elapsed / 1.8, 0.0, 1.0)
	var lift_y := smoothstep(0.0, 0.45, launch_u) * 6.5
	var forward_z := _arc170_start_pos.z + (launch_u * launch_u) * 78.0
	if _hyperspace_elapsed > 1.8:
		forward_z += (_hyperspace_elapsed - 1.8) * 140.0
	var center_x := lerpf(_arc170_start_pos.x, 0.0, smoothstep(0.0, 0.85, launch_u))
	if is_instance_valid(_arc170_root):
		_arc170_root.global_position = Vector3(center_x, lift_y, forward_z)
		_arc170_root.rotation.z = sin(launch_u * PI) * 0.14

	# Stage B (t >= 1.6 s): Hyperspace jump star-tunnel streaks engage + camp_hyperspace_jump.wav!
	if not _hyperspace_sfx_played and _hyperspace_elapsed >= 1.6:
		_hyperspace_sfx_played = true
		_play_audio_stem(_sfx_player, "camp_hyperspace_jump")
		if is_instance_valid(_hyperspace_tunnel_root):
			_hyperspace_tunnel_root.visible = true
		if XRManager != null and XRManager.is_vr_active():
			XRManager.trigger_haptic("both", 0.72, 0.35, 130.0)

	if is_instance_valid(_hyperspace_tunnel_root) and _hyperspace_tunnel_root.visible:
		for s_idx in _hyperspace_streaks.size():
			var sm := _hyperspace_streaks[s_idx]
			if not is_instance_valid(sm):
				continue
			sm.position.z -= 165.0 * maxf(delta, 0.016)
			if sm.position.z < -30.0:
				sm.position.z += 125.0

	# Stage C (t >= 2.6 s): Encrypted Naboo Jedi Distress Beacon + animated blue holo-waveform!
	if not _naboo_beacon_played and _hyperspace_elapsed >= 2.6:
		_naboo_beacon_played = true
		_play_audio_stem(_voice_player, "camp_naboo_beacon")
		if is_instance_valid(_holo_wave_panel):
			_holo_wave_panel.visible = true
		_show_subtitle("ENCRYPTED JEDI BEACON — MASTER WINDU: To any surviving Jedi... this is Master Windu. Rendezvous at Naboo... Theed Hangar.", 4.5)

	if is_instance_valid(_holo_wave_panel) and _holo_wave_panel.visible:
		for b_idx in _holo_wave_bars.size():
			var bar := _holo_wave_bars[b_idx]
			var h := 10.0 + 38.0 * absf(sin(_hyperspace_elapsed * 9.5 + float(b_idx) * 0.48)) * (0.65 + 0.35 * cos(_hyperspace_elapsed * 3.7 + float(b_idx)))
			bar.custom_minimum_size.y = h

	# Smooth cyan/white exit flash (t = 5.6 .. 6.5 s)
	if is_instance_valid(_fade_rect):
		_fade_rect.color.a = clampf((_hyperspace_elapsed - 5.6) / 0.85, 0.0, 1.0)

	if not _escape_completed and _hyperspace_elapsed >= HYPERSPACE_DURATION_SEC:
		_escape_completed = true
		venator_escape_completed.emit()


func _transition_to_level5() -> void:
	if _transition_started:
		return
	_transition_started = true
	var cm := _load_campaign_manager_script()
	if cm != null:
		if cm.has_method("unlock_level"):
			cm.call("unlock_level", 5)
		if cm.has_method("transition_to_level") and get_tree() != null:
			if bool(cm.call("transition_to_level", get_tree(), 5)):
				return
	if SceneTransition != null and SceneTransition.has_method("transition_to_scene"):
		SceneTransition.transition_to_scene(
			LEVEL5_SCENE_PATH,
			"V. SHADOW OVER NABOO",
			"Answering Master Windu's encrypted distress beacon..."
		)
	elif get_tree() != null:
		get_tree().change_scene_to_file(LEVEL5_SCENE_PATH)


func _get_living_trooper_count() -> int:
	var c := 0
	for tr in _active_troopers:
		if is_instance_valid(tr) and not bool(tr.get("is_dead")):
			c += 1
	return c


# ==============================================================================
# PUBLIC TESTABLE API (SUITE [59])
# ==============================================================================

func get_venator_escape_status() -> Dictionary:
	var obj := "override_console"
	if _escape_completed:
		obj = "completed"
	elif _hyperspace_active:
		obj = "hyperspace_naboo_beacon"
	elif _console_overridden:
		obj = "board_arc170"
	return {
		"objective": obj,
		"console_overridden": _console_overridden,
		"arc170_boarded": _arc170_boarded,
		"hyperspace_active": _hyperspace_active,
		"hyperspace_elapsed": _hyperspace_elapsed,
		"hyperspace_duration": HYPERSPACE_DURATION_SEC,
		"naboo_beacon_played": _naboo_beacon_played,
		"completed": _escape_completed,
		"troopers_spawned": _trooper_spawn_counter,
		"troopers_remaining": _get_living_trooper_count(),
		"huyang_present": is_instance_valid(_huyang_root),
		"player_alive": is_instance_valid(_player_node) and not bool(_player_node.get("is_dead")),
	}


func advance_hyperspace(t_sec: float) -> void:
	if not _hyperspace_active:
		board_arc170()
	var target := clampf(t_sec, 0.0, HYPERSPACE_DURATION_SEC)
	while _hyperspace_elapsed < target:
		var step := minf(0.5, target - _hyperspace_elapsed)
		_hyperspace_elapsed += step
		_evaluate_hyperspace_state(step)
	if is_equal_approx(target, 0.0):
		_evaluate_hyperspace_state(0.0)
