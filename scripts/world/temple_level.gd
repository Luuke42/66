class_name TempleLevel
extends Node3D
## Coruscant Jedi Temple (Night) level orchestrator for Order 66: Fall of the Temple.
##
## Loads the 5 Temple zones + hovering Venator Star Destroyer, configures Coruscant night
## lighting & HDR bloom, spawns PhysicsProps, Galactic Holomap, fire emitters, NavigationRegion3D,
## 4 Jedi vs 28 501st Phase II Clone Troopers (6 selectable legion skins), and handles seamless respawn switching.

signal player_changed(new_player: Node3D)

const JEDI_SCENE_PATH := "res://scenes/characters/jedi.tscn"
const TROOPER_SCENE_PATH := "res://scenes/characters/trooper.tscn"
const PHYSICS_PROP_SCENE_PATH := "res://scenes/combat/physics_prop.tscn"
const JEDI_AI_SCRIPT_PATH := "res://scripts/ai/jedi_ai.gd"
const TROOPER_AI_SCRIPT_PATH := "res://scripts/ai/trooper_ai.gd"
const LAAT_DROPSHIP_SCRIPT_PATH := "res://scripts/world/laat_dropship.gd"
const LAYOUT_JSON_PATH := "res://assets/environment/temple_layout.json"
const PREBAKED_NAVMESH_PATH := "res://assets/environment/temple_navmesh.tres"
const VENATOR_GLB_PATH := "res://assets/environment/venator_skybox.glb"
const HOLOMAP_SHADER_PATH := "res://assets/shaders/hologram_map.gdshader"
const WINDOWS_SHADER_PATH := "res://assets/shaders/coruscant_windows.gdshader"
const NIGHT_SKY_SHADER_PATH := "res://assets/shaders/coruscant_night_sky.gdshader"
const SKYBOX_PANO_PATH := "res://assets/environment/coruscant_skybox_360.jpg"
const SKYLINE_TOWER_SHADER_PATH := "res://assets/shaders/coruscant_skyline_tower.gdshader"
const BEACON_SHADER_PATH := "res://assets/shaders/coruscant_beacon.gdshader"
const BattleDirectorScript := preload("res://scripts/ai/battle_director.gd")
const SMOKE_SHADER_PATH := "res://assets/shaders/volumetric_smoke_particle.gdshader"
const SPARK_SHADER_PATH := "res://assets/shaders/soft_spark_particle.gdshader"
const TEMPLE_WATER_SHADER_PATH := "res://assets/shaders/temple_water.gdshader"
const BLASTER_SCORCH_SHADER_PATH := "res://assets/shaders/blaster_scorch_mark.gdshader"
const SABER_SCORCH_SHADER_PATH := "res://assets/shaders/saber_scorch_mark.gdshader"
const TEMPLE_CHANDELIER_SCRIPT_PATH := "res://scripts/world/temple_chandelier.gd"
const TEMPLE_BLAST_DOOR_SCRIPT_PATH := "res://scripts/world/temple_blast_door.gd"

const TEMPLE_ZONE_GLBS := [
	{"id": "grand_hall", "path": "res://assets/environment/temple_grand_hall.glb"},
	{"id": "archives", "path": "res://assets/environment/temple_archives.glb"},
	{"id": "council_chamber", "path": "res://assets/environment/temple_council_chamber.glb"},
	{"id": "map_room", "path": "res://assets/environment/temple_map_room.glb"},
	{"id": "terrace_skyline", "path": "res://assets/environment/temple_terrace_skyline.glb"},
	{"id": "east_training", "path": "res://assets/environment/temple_east_training.glb"},
	{"id": "west_sanctum", "path": "res://assets/environment/temple_west_sanctum.glb"},
	{"id": "black_vault", "path": "res://assets/environment/temple_black_vault.glb"},
	{"id": "hangar", "path": "res://assets/environment/temple_hangar.glb"},
]

const PROP_MASS_TABLE := {
	"jedi_crest": 20.0,
	"astromech_r2": 34.0,
	"astromech_r2_red": 34.0,
	"astromech_r2_gold": 34.0,
	"astromech_r2_green": 34.0,
	"astromech_r2_black": 34.0,
	"astromech_r2_purple": 34.0,
	"council_chair": 18.0,
	"broken_pillar_drum": 68.0,
	"archive_bust": 12.0,
	"temple_bench": 28.0,
	"republic_crate_low": 22.0,
	"republic_crate_tall": 38.0,
	"holo_table": 44.0,
	"jedi_statue": 85.0,
	"burning_debris": 38.0,
	"burning_arch_keystone": 74.0,
	"burning_holo_wreck": 46.0,
	"scorched_gunship_panel": 58.0,
	"clone_field_barricade": 62.0,
	"explosive_power_cell": 26.0,
	"venator_hyperdrive_core": 800.0,
	"venator_medical_pod": 180.0,
	"venator_holo_bridge_table": 160.0,
	"venator_control_console": 140.0,
}

const PROP_FALLBACK_SIZES := {
	"jedi_crest": Vector3(1.1, 0.22, 1.1),
	"astromech_r2": Vector3(0.62, 1.02, 0.62),
	"astromech_r2_red": Vector3(0.62, 1.02, 0.62),
	"astromech_r2_gold": Vector3(0.62, 1.02, 0.62),
	"astromech_r2_green": Vector3(0.62, 1.02, 0.62),
	"astromech_r2_black": Vector3(0.62, 1.02, 0.62),
	"astromech_r2_purple": Vector3(0.62, 1.02, 0.62),
	"council_chair": Vector3(0.95, 1.15, 0.92),
	"broken_pillar_drum": Vector3(1.43, 1.18, 1.37),
	"archive_bust": Vector3(0.46, 0.72, 0.46),
	"temple_bench": Vector3(2.2, 0.62, 0.78),
	"republic_crate_low": Vector3(1.2, 0.88, 0.95),
	"republic_crate_tall": Vector3(1.25, 1.78, 1.1),
	"holo_table": Vector3(1.8, 0.96, 1.8),
	"jedi_statue": Vector3(1.2, 2.3, 1.2),
	"burning_debris": Vector3(2.36, 1.18, 1.53),
	"burning_arch_keystone": Vector3(2.57, 1.48, 1.76),
	"burning_holo_wreck": Vector3(2.48, 1.04, 1.33),
	"scorched_gunship_panel": Vector3(2.73, 1.32, 1.66),
	"clone_field_barricade": Vector3(2.36, 1.18, 0.72),
	"explosive_power_cell": Vector3(0.76, 1.38, 0.76),
	"venator_hyperdrive_core": Vector3(9.0, 18.5, 9.0),
	"venator_medical_pod": Vector3(1.5, 3.2, 1.5),
	"venator_holo_bridge_table": Vector3(2.8, 1.08, 2.2),
	"venator_control_console": Vector3(3.2, 1.45, 1.35),
}

const COVER_PROP_TYPES := [
	"republic_crate_low",
	"republic_crate_tall",
	"broken_pillar_drum",
	"temple_bench",
	"council_chair",
	"holo_table",
	"burning_debris",
	"burning_arch_keystone",
	"burning_holo_wreck",
	"scorched_gunship_panel",
	"clone_field_barricade",
	"venator_holo_bridge_table",
	"venator_control_console",
	"venator_medical_pod",
]

const MAX_FIRE_LIGHTS := 6
const MAX_FIRE_LIGHTS_QUEST3 := 3
const MAX_AI_FLASHLIGHTS := 4
const QUEST3_TROOPER_SLOTS := 18
const ALPHA_CENTER_ORDER := [2, 4, 1, 5, 3, 0, 6]
const LAAT_WAVE_INTERVAL_SEC := 5.0
const LAAT_BATCH_MAX_SIZE := 28
const LAAT_PER_SHIP_MAX_DROPS := 6
const LAAT_OPENING_WAVE_SIZE := 4
const LAAT_COOLDOWN_SEC := 0.0
const LAAT_DROP_ZONES := [
	{
		"name": "CentralTerrace",
		"hover": Vector3(-1.2, 0.24, 55.8),
		"yaw_deg": 90.0,
		"deploy_side": "right",
		"approach": Vector3(58.0, 26.0, 102.0),
		"extract": Vector3(-109.2, 48.24, 55.8),
	},
	{
		"name": "EastLaatPad",
		"hover": Vector3(61.8, 0.24, 60.0),
		"yaw_deg": 100.0,
		"deploy_side": "right",
		"approach": Vector3(88.0, 28.0, 102.0),
		"extract": Vector3(-44.56, 48.24, 78.75),
	},
	{
		"name": "EastTerrace",
		"hover": Vector3(24.8, 0.24, 53.8),
		"yaw_deg": 92.0,
		"deploy_side": "right",
		"approach": Vector3(74.0, 26.0, 100.0),
		"extract": Vector3(-83.13, 48.24, 57.57),
	},
]

var dark_stealth_zones: Array[AABB] = []
var black_vault_zones: Array[AABB] = []
var _sparking_cable_specs: Array[Dictionary] = []
var _sparking_cables: Array[Dictionary] = []
var _sparking_cables_override: String = "auto"
var _upper_temple_lights: Array[Dictionary] = []
var _explore_npcs: Array[Dictionary] = []
var _fallen_casualties: Array[Dictionary] = []
var _black_vault_blend: float = 0.0
var _base_env_ambient: float = 0.88
var _base_env_fog_energy: float = 0.85
var _base_env_vol_inject: float = 0.25
var _base_env_vol_emission: float = 0.26
var _base_moon_energy: float = 0.92

const DYNAMIC_COVER_MAX_DISP_SQ := 1.44 # 1.2 m displacement invalidates dynamic prop cover
const DYNAMIC_COVER_MIN_UP_DOT := 0.81915 # cos(35 deg) tilt invalidates dynamic prop cover

var _jedi_nodes: Array = []
var _trooper_nodes: Array = []
var _cover_anchors: Array[Vector3] = []
var _dynamic_cover_anchors: Array[Dictionary] = []
var _tactical_barricade_count: int = 0
var _layout_power_cell_count: int = 0
var _wall_run_surface_count: int = 0
var _wall_run_panels_root: Node3D = null
var _jedi_spawns: Array[Dictionary] = []
var _trooper_spawns: Array[Dictionary] = []
var _prop_anchors: Array[Dictionary] = []
var _hangar_ships: Array[Dictionary] = []
var _fire_emitters: Array[Dictionary] = []
var _camera_views: Array[Dictionary] = []
var _holomap_center: Vector3 = Vector3(-34.0, 1.35, -9.2)

var _player_node: Node3D = null
var _player_was_dead: bool = false
var _player_team: String = "jedi"
var _rng := RandomNumberGenerator.new()

var _environment_root: Node3D
var _props_root: Node3D
var _vfx_root: Node3D
var _actors_root: Node3D
var _nav_region: NavigationRegion3D
var _world_env: WorldEnvironment
var _moon_light: DirectionalLight3D
var _venator_node: Node3D
var _venator_base_pos: Vector3 = Vector3(146.0, 88.0, -28.0)
var _venator_rot_deg: Vector3 = Vector3(8.73, 136.19, 14.17)
var _venator_scale: Vector3 = Vector3.ONE * 1.38
var _has_venator_placement: bool = false
var _holomap_root: Node3D
var _holomap_rings: Array[Node3D] = []
var _holomap_time: float = 0.0
var _fire_lights: Array[Dictionary] = []
var _traffic_vehicles: Array[Dictionary] = []
var _traffic_streams: Array[Dictionary] = []
var _skyline_beacon_points: Array[Dictionary] = []
var _skyline_tower_mat_tall: ShaderMaterial = null
var _skyline_tower_mat_floor: ShaderMaterial = null
var _water_mat_pool: ShaderMaterial = null
var _water_mat_cascade: ShaderMaterial = null
var _siege_echo_timer: float = 3.5
var _astromech_nodes: Array[Node3D] = []
var _astromech_chirp_timer: float = 7.0
var _hud: Node = null
var _pause_menu: Node = null
var _ambient_players: Array[AudioStreamPlayer] = []
var _vr_rig: Node3D = null
var _is_quest_mobile: bool = false
var _shadow_cull_t: float = 0.0
var _hero_spots: Array[SpotLight3D] = []
var _arch_lights: Array[OmniLight3D] = []
var _zone_roots: Dictionary = {}
var _pbr_mat_cache: Dictionary = {}
var _traffic_root: Node3D = null
var _char_mesh_cache: Dictionary = {}
var _next_respawn_uid: int = 0
var _peer_assigned_actor: Dictionary = {}
var _battle_director: Node = null
var _jedi_hiding_spots: Array[Dictionary] = []
var _high_ground_perches: Array[Dictionary] = []
var _patrol_waypoints: Array[Dictionary] = []

var _jedi_scene: PackedScene
var _trooper_scene: PackedScene
var _prop_scene: PackedScene
var _jedi_ai_script: Script
var _trooper_ai_script: Script
var _laat_script: Script = null
var _laat_root: Node3D = null
var _active_laats: Array = []
var _pending_laat_manifest: Array[Dictionary] = []
var _laat_wave_timer: float = LAAT_WAVE_INTERVAL_SEC
var _laat_lz_cursor: int = 0
var _opening_laat_delay: float = -1.0
var _laat_boarded_troopers: Dictionary = {}
var _laat_inflight_manifest: Dictionary = {}
var _laat_ride_ship: Node3D = null
var _laat_ride_cam: Camera3D = null
var force_laat_wave_in_headless: bool = false
var force_opening_laat_in_headless: bool = false
var _debug_jedi_actor: Node3D = null
var _debug_trooper_actor: Node3D = null
var _explore_spawned_units: Array = []
var _explore_spawn_uid: int = 0
var _explore_infinite_hp: bool = true
var _last_match_jedi_spawn_ids: Array[String] = []
static var _last_player_jedi_spawn_id: String = ""
var _god_rays_root: Node3D = null
var _god_ray_count: int = 0
var _knightfall_ring_root: Node3D = null
var _knightfall_ring_mat: ShaderMaterial = null
var _knightfall_ring_light: OmniLight3D = null
var _intro_cam: Camera3D = null
var _intro_active: bool = false
var _intro_t: float = 0.0
var _intro_duration: float = 2.8
var _slowmo_active: bool = false
var _v1280_root: Node3D = null
var _v1280_chandeliers: Array = []
var _v1280_blast_doors: Array = []
var _v1280_power_cells: Array = []
var _v1280_barricade_count: int = 0
var _v1280_scorch_decal_count: int = 0
var _v1280_tree_count: int = 0
var _v1280_tapestry_count: int = 0
var _v1280_weapon_rack_count: int = 0
var _v1280_gantry_count: int = 0
var _v1280_caustic_lights: Array[Dictionary] = []
var _v1280_venator_beams: Array[Dictionary] = []
var _v1280_flak_light: OmniLight3D = null
var _v1280_flak_timer: float = 2.8
var _zone_ambient_color: Color = Color(0.24, 0.28, 0.40)
var _zone_fog_color: Color = Color(0.082, 0.092, 0.138)
var _zone_vol_albedo: Color = Color(0.20, 0.24, 0.34)
var _zone_vol_emission: Color = Color(0.035, 0.024, 0.018)
var _active_zone_id: String = "grand_hall"
const GOD_RAY_SHADER_PATH := "res://assets/shaders/volumetric_god_ray.gdshader"
const CAPTURE_HOLO_SHADER_PATH := "res://assets/shaders/capture_zone_holo.gdshader"
const WATER_RIPPLE_SHADER_PATH := "res://assets/shaders/temple_water_ripple.gdshader"
const TEMPLE_HOLO_LANDMARK_SCRIPT_PATH := "res://scripts/world/temple_holo_landmark.gd"
const HOLOBOOK_GLB_PATH := "res://assets/environment/props/temple_holobook_cassette.glb"
const MAX_ACTIVE_HOLOBOOKS := 24

var _v1300_root: Node3D = null
var _v1300_decal_count: int = 0
var _v1300_wet_decal_count: int = 0
var _v1300_ash_decal_count: int = 0
var _v1300_archive_bust_count: int = 0
var _v1300_starmap_node: Node3D = null
var _v1300_recall_beacon_node: Node3D = null
var _v1300_crashed_speeder_node: Node3D = null
var _v1300_ember_particles: GPUParticles3D = null
var _v1300_rain_particles: GPUParticles3D = null
var _v1300_vault_smoke_nodes: Array[GPUParticles3D] = []
var _v1300_archive_flicker_lights: Array[Dictionary] = []
var _v1300_water_mats: Array[ShaderMaterial] = []
var _v1300_water_ripples: Array[Dictionary] = []
var _v1300_water_ripple_idx: int = 0
var _v1300_siege_escalation: float = 0.0
var _v1300_siege_escalation_override: float = -1.0
var _v1300_reflection_probe_count: int = 0
var _v1300_speeder_spark_timer: float = 1.4
var _v1300_speeder_light: OmniLight3D = null
const TempleTacticalSystemScript := preload("res://scripts/world/temple_tactical_system.gd")
const TempleAstromechScript := preload("res://scripts/world/temple_astromech.gd")
const AmbientStarWarsDroidScript := preload("res://scripts/world/ambient_star_wars_droids.gd")
const XJ6_SPEEDER_GLB_PATH := "res://assets/environment/props/coruscant_xj6_speeder.glb"
const LAAT_ESCORT_GLB_PATH := "res://assets/environment/props/laat_gunship_escort.glb"
const GONK_DROID_GLB_PATH := "res://assets/environment/props/droid_gonk.glb"
const MOUSE_DROID_GLB_PATH := "res://assets/environment/props/droid_mouse.glb"
const JN66_DROID_GLB_PATH := "res://assets/environment/props/droid_jn66_archive.glb"
const HOLOCRON_HERO_GLB_PATH := "res://assets/environment/props/jedi_holocron_hero.glb"
var _v1310_tactical_system: Node3D = null
var _v1310_holobook_scene: PackedScene = null
var _v1310_active_holobooks: Array[PhysicsProp] = []
var _v1310_holobook_spawned_total: int = 0
var _v1310_marble_chunks_total: int = 0
var _v1310_living_astromechs: Array[Node] = []
var _v1380_living_droids: Array[Node] = []
var _v1380_hero_traffic: Array[Dictionary] = []
var _v1380_archive_holocrons: Array[Node3D] = []
var _v1380_parked_escort_laat: Node3D = null
static var _v1300_wet_albedo_tex: ImageTexture = null
static var _v1300_wet_orm_tex: ImageTexture = null
static var _v1300_ash_albedo_tex: ImageTexture = null
static var _v1300_ash_orm_tex: ImageTexture = null


func _get_map_id() -> String:
	return "coruscant_temple"


func _get_layout_json_path() -> String:
	return LAYOUT_JSON_PATH


func _get_prebaked_navmesh_path() -> String:
	return PREBAKED_NAVMESH_PATH


func _get_zone_glbs() -> Array:
	return TEMPLE_ZONE_GLBS


func _get_laat_drop_zones() -> Array:
	return LAAT_DROP_ZONES


func _get_explore_start_pos() -> Vector3:
	return Vector3(0.0, 0.4, 8.0)


func _get_explore_start_yaw() -> float:
	return 0.0


func _get_nav_fallback_bounds() -> PackedVector3Array:
	return PackedVector3Array([
		Vector3(-82.0, 0.05, -66.0),
		Vector3(82.0, 0.05, -66.0),
		Vector3(82.0, 0.05, 98.0),
		Vector3(-82.0, 0.05, 98.0),
	])


func _get_static_architectural_prop_types() -> Array[String]:
	return []


func _setup_level_atmosphere() -> void:
	_setup_coruscant_night_atmosphere()


func _spawn_level_specific_features() -> void:
	_spawn_venator_skybox()
	_spawn_holomap()
	_spawn_physics_props()
	_spawn_hangar_ships()
	_spawn_fire_emitters()
	_spawn_fallen_battlefield_casualties()
	_spawn_sparking_cables()
	_spawn_v1280_temple_overhaul()
	_spawn_v1300_graphics_and_living_temple()
	_spawn_v1310_world_interactions()
	_spawn_v1380_sketchfab_features()
	_spawn_wall_run_panels(DisplayServer.get_name() == "headless")
	_setup_acoustic_zones()
	_setup_reflection_probes()
	_spawn_coruscant_traffic_lanes()
	_spawn_skyline_beacons()
	_spawn_ziggurat_roof_smoke()
	_spawn_ambient_ash()
	_spawn_volumetric_god_rays()


func _animate_level_specific(delta: float) -> void:
	_holomap_time += delta
	_animate_holomap(delta)
	_animate_venator()
	_animate_fires()
	_animate_sparking_cables(delta)
	_animate_v1280_atmosphere(delta)
	_animate_v1300_living_temple(delta)
	_animate_v1380_sketchfab_features(delta)
	_animate_traffic(delta)
	_tick_distant_siege_audio(delta)
	_tick_astromech_audio(delta)


func _ready() -> void:
	add_to_group("temple_level")
	_rng.randomize()
	_is_quest_mobile = XRManager.is_quest_standalone()
	GameConfig.active_map_id = _get_map_id()

	_ensure_scene_containers()
	_preload_runtime_resources()
	_setup_level_atmosphere()
	_load_layout_data()
	_build_temple_environment()
	_spawn_level_specific_features()
	_setup_knightfall_capture_ring()
	_setup_vignette_overlay()
	_setup_navigation()
	_start_level_music()
	_setup_ambient_audio()

	_hud = get_node_or_null("HUD")
	_pause_menu = get_node_or_null("PauseMenu")

	if not MatchManager.respawn_requested.is_connected(_on_respawn_requested):
		MatchManager.respawn_requested.connect(_on_respawn_requested)
	if not MatchManager.match_ended.is_connected(_on_match_ended):
		MatchManager.match_ended.connect(_on_match_ended)
	if not GameConfig.settings_changed.is_connected(_on_game_settings_changed):
		GameConfig.settings_changed.connect(_on_game_settings_changed)
	if not NetworkManager.peer_arena_ready.is_connected(_on_peer_arena_ready):
		NetworkManager.peer_arena_ready.connect(_on_peer_arena_ready)
	if not NetworkManager.peer_left.is_connected(_on_peer_left):
		NetworkManager.peer_left.connect(_on_peer_left)
	if not NetworkManager.server_disconnected_signal.is_connected(_on_server_disconnected):
		NetworkManager.server_disconnected_signal.connect(_on_server_disconnected)
	if not XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.connect(_on_vr_state_changed)

	_apply_quality_preset()
	_start_new_match()


func _exit_tree() -> void:
	Engine.time_scale = 1.0
	_slowmo_active = false
	_stop_cinematic_intro()
	MatchManager.stop_match()
	TrooperAI.reset_squad()
	BattleDirectorScript.reset()
	_char_mesh_cache.clear()
	_peer_assigned_actor.clear()
	if GameConfig.settings_changed.is_connected(_on_game_settings_changed):
		GameConfig.settings_changed.disconnect(_on_game_settings_changed)
	if MatchManager.respawn_requested.is_connected(_on_respawn_requested):
		MatchManager.respawn_requested.disconnect(_on_respawn_requested)
	if MatchManager.match_ended.is_connected(_on_match_ended):
		MatchManager.match_ended.disconnect(_on_match_ended)
	if NetworkManager.peer_arena_ready.is_connected(_on_peer_arena_ready):
		NetworkManager.peer_arena_ready.disconnect(_on_peer_arena_ready)
	if NetworkManager.peer_left.is_connected(_on_peer_left):
		NetworkManager.peer_left.disconnect(_on_peer_left)
	if NetworkManager.server_disconnected_signal.is_connected(_on_server_disconnected):
		NetworkManager.server_disconnected_signal.disconnect(_on_server_disconnected)
	if XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.disconnect(_on_vr_state_changed)
	if _vr_rig != null and is_instance_valid(_vr_rig):
		if _vr_rig.has_method("unbind"):
			_vr_rig.call("unbind")
		_vr_rig.queue_free()
		_vr_rig = null


func _on_vr_state_changed(active: bool) -> void:
	if active and is_instance_valid(_player_node) and _player_node is CharacterBase:
		_set_character_camera_active(_player_node, false)
		if _vr_rig == null or not is_instance_valid(_vr_rig):
			var rig_script := load("res://scripts/vr/vr_player_rig.gd") as Script
			if rig_script != null:
				_vr_rig = rig_script.new() as Node3D
				_vr_rig.name = "VRPlayerRig"
				add_child(_vr_rig)
		if _vr_rig != null and _vr_rig.has_method("bind_to_character"):
			_vr_rig.call("bind_to_character", _player_node)
	elif not active:
		if _vr_rig != null and is_instance_valid(_vr_rig):
			if _vr_rig.has_method("unbind"):
				_vr_rig.call("unbind")
			_vr_rig.queue_free()
			_vr_rig = null
		if is_instance_valid(_player_node):
			_set_character_camera_active(_player_node, true)
	_apply_quality_preset()


func _unhandled_input(event: InputEvent) -> void:
	if _intro_active:
		if event.is_action_pressed("ui_accept") or event.is_action_pressed("ui_cancel") \
			or event.is_action_pressed("jedi_jump") or event.is_action_pressed("jedi_light_attack") \
			or (event is InputEventMouseButton and (event as InputEventMouseButton).pressed):
			_stop_cinematic_intro()
			var _vp := get_viewport()
			if is_inside_tree() and _vp != null:
				_vp.set_input_as_handled()
			return
	if GameConfig.is_sandbox_mode() and not GameConfig.gameplay_input_blocked and event.is_action_pressed("debug_swap_team"):
		debug_toggle_player_team()
		var _vp2 := get_viewport()
		if is_inside_tree() and _vp2 != null:
			_vp2.set_input_as_handled()


func _process(delta: float) -> void:
	_animate_level_specific(delta)
	_tick_laat_system(delta)
	_tick_adaptive_music(delta)
	_tick_knightfall_siege(delta)
	_tick_cinematic_intro(delta)
	_update_black_vault_atmosphere(delta)
	_monitor_player_vitality()
	_shadow_cull_t -= delta
	if _shadow_cull_t <= 0.0:
		_shadow_cull_t = 0.15
		_update_character_shadow_culling()
		if _is_quest_mobile or GameConfig.is_mobile_renderer():
			_update_mobile_arch_light_culling()


# ------------------------------------------------------------------------------
# Public API (Required by Delegate F AI & Gameplay Systems)
# ------------------------------------------------------------------------------

func is_position_in_dark_zone(pos: Vector3) -> bool:
	for zone in dark_stealth_zones:
		if zone.has_point(pos):
			return true
	return false


func is_position_in_black_vault(pos: Vector3) -> bool:
	for zone in black_vault_zones:
		if zone.has_point(pos):
			return true
	return false


func is_position_in_laat_landing_zone(pos: Vector3) -> bool:
	# Permanent East LAAT Circular Landing Pad & approach deck exclusion for AI Jedi
	if pos.x >= 42.0 and pos.z >= 46.0:
		return true
	# Active descending / unloading LAAT drop-zone safety radius on the Terrace
	for raw_ship: Variant in _active_laats:
		if not is_instance_valid(raw_ship):
			continue
		var ship := raw_ship as Node3D
		if ship == null:
			continue
		var ph := int(ship.call("get_phase")) if ship.has_method("get_phase") else 0
		if ph >= 1 and ph <= 3:
			var sp: Vector3 = ship.global_position
			var dx: float = pos.x - sp.x
			var dz: float = pos.z - sp.z
			if dx * dx + dz * dz <= 10.5 * 10.5 and pos.z >= 42.0:
				return true
	return false


func get_zone_display_name(pos: Vector3) -> String:
	if is_position_in_black_vault(pos):
		return "DARKENED TRAINING CHAMBER (POWER OUT)"
	if pos.z >= 62.0 and absf(pos.x) <= 16.0:
		return "PROCESSIONAL CAUSEWAY"
	if pos.z >= 38.0 and pos.x >= 32.0:
		return "EAST LAAT LANDING PAD"
	if pos.z >= 38.0 and pos.x <= -32.0:
		return "WEST MEMORIAL COURTYARD"
	if pos.z >= 38.0:
		return "EXTERIOR NIGHT TERRACE"
	if pos.z <= -38.0 and absf(pos.x) <= 14.0:
		return "HIGH COUNCIL CHAMBER"
	if pos.x >= 78.0 or (pos.x >= 56.0 and pos.z >= 21.0 and pos.z <= 28.0):
		return "JEDI TEMPLE STARFIGHTER HANGAR"
	if pos.x >= 50.0 and pos.z >= -18.0 and pos.z <= 18.0:
		return "EAST TRAINING DOJO"
	if pos.x >= 20.0 and pos.z <= -18.0:
		return "ROOM OF A THOUSAND FOUNTAINS"
	if pos.x >= 20.0 and pos.z >= 18.0:
		return "SOUTHEAST GUARDHOUSE"
	if pos.x >= 20.0:
		return "JEDI ARCHIVES"
	if pos.x <= -48.0 and pos.z >= -18.0 and pos.z <= 18.0:
		return "WEST SANCTUM & HEALING HALLS"
	if pos.x <= -20.0 and pos.z <= -18.0:
		return "NORTHWEST REFLECTION ROTUNDA"
	if pos.x <= -20.0 and pos.z >= 18.0:
		return "SOUTHWEST SHADOW GALLERY"
	if pos.x <= -20.0 and pos.z < 0.0:
		return "HOLOMAP AMPHITHEATER"
	if pos.x <= -20.0:
		return "DARK MEDITATION CLOISTERS"
	return "GRAND PROCESSIONAL HALL"


func get_zone_id_at(pos: Vector3) -> String:
	if is_position_in_black_vault(pos):
		return "black_vault"
	if pos.z >= 38.0:
		return "terrace_skyline"
	if pos.z <= -38.0 and absf(pos.x) <= 14.0:
		return "council_chamber"
	if pos.x >= 78.0 or (pos.x >= 56.0 and pos.z >= 21.0 and pos.z <= 28.0):
		return "hangar"
	if pos.x >= 50.0 and pos.z >= -18.0 and pos.z <= 18.0:
		return "east_training"
	if pos.x >= 20.0 and pos.z <= -18.0:
		return "fountains"
	if pos.x >= 20.0:
		return "archives"
	if pos.x <= -20.0 and pos.z <= -18.0:
		return "west_sanctum"
	if pos.x <= -48.0 and pos.z >= -18.0 and pos.z <= 18.0:
		return "west_sanctum"
	if pos.x <= -20.0:
		return "map_room"
	return "grand_hall"


func _is_dynamic_cover_anchor_valid(rec: Dictionary) -> bool:
	var ref_v: Variant = rec.get("prop_ref", null)
	if not (ref_v is WeakRef):
		return false
	var obj: Variant = (ref_v as WeakRef).get_ref()
	if obj == null or not is_instance_valid(obj) or not (obj is Node3D):
		return false
	var node := obj as Node3D
	if not node.is_inside_tree():
		return false
	if node is PhysicsProp:
		var pp := node as PhysicsProp
		if pp.is_shattered or pp.is_exploded or pp.is_force_grabbed:
			return false
	var orig: Vector3 = rec.get("origin_pos", Vector3.ZERO) as Vector3
	if node.global_position.distance_squared_to(orig) > DYNAMIC_COVER_MAX_DISP_SQ:
		return false
	if node.global_basis.y.dot(Vector3.UP) < DYNAMIC_COVER_MIN_UP_DOT:
		return false
	return true


func _prune_invalid_dynamic_cover_anchors() -> void:
	var i := _dynamic_cover_anchors.size() - 1
	while i >= 0:
		if not _is_dynamic_cover_anchor_valid(_dynamic_cover_anchors[i]):
			_dynamic_cover_anchors.remove_at(i)
		i -= 1


func get_active_dynamic_cover_anchor_count() -> int:
	_prune_invalid_dynamic_cover_anchors()
	return _dynamic_cover_anchors.size()


func get_nearest_cover_anchor(pos: Vector3) -> Vector3:
	_prune_invalid_dynamic_cover_anchors()
	var found := false
	var best_anchor: Vector3 = pos
	var best_dist_sq: float = INF
	for i in _cover_anchors.size():
		var candidate: Vector3 = _cover_anchors[i]
		var d_sq: float = pos.distance_squared_to(candidate)
		if d_sq < best_dist_sq:
			best_dist_sq = d_sq
			best_anchor = candidate
			found = true
	for i in _dynamic_cover_anchors.size():
		var rec: Dictionary = _dynamic_cover_anchors[i]
		var candidate: Vector3 = rec["pos"] as Vector3
		var d_sq: float = pos.distance_squared_to(candidate)
		if d_sq < best_dist_sq:
			best_dist_sq = d_sq
			best_anchor = candidate
			found = true
	return best_anchor if found else pos


func get_cover_anchors_in_radius(pos: Vector3, radius: float) -> Array[Vector3]:
	var result: Array[Vector3] = []
	if radius <= 0.0:
		return result
	_prune_invalid_dynamic_cover_anchors()
	var r2 := radius * radius
	for i in _cover_anchors.size():
		var candidate: Vector3 = _cover_anchors[i]
		if pos.distance_squared_to(candidate) <= r2:
			result.append(candidate)
	for i in _dynamic_cover_anchors.size():
		var rec: Dictionary = _dynamic_cover_anchors[i]
		var candidate: Vector3 = rec["pos"] as Vector3
		if pos.distance_squared_to(candidate) <= r2:
			result.append(candidate)
	return result


func get_jedi_hiding_spots() -> Array[Dictionary]:
	return _jedi_hiding_spots.duplicate(true)


func get_high_ground_perches() -> Array[Dictionary]:
	return _high_ground_perches.duplicate(true)


func get_patrol_waypoints() -> Array[Dictionary]:
	return _patrol_waypoints.duplicate(true)


func get_battle_director() -> Node:
	return _battle_director


func get_jedi_nodes() -> Array[Node3D]:
	var alive: Array[Node3D] = []
	for i in range(_jedi_nodes.size() - 1, -1, -1):
		var node: Node3D = _jedi_nodes[i]
		if not is_instance_valid(node) or not node.is_inside_tree():
			_jedi_nodes.remove_at(i)
			continue
		if _is_character_alive(node):
			alive.append(node)
	return alive


func get_trooper_nodes() -> Array[Node3D]:
	var alive: Array[Node3D] = []
	for i in range(_trooper_nodes.size() - 1, -1, -1):
		var node: Node3D = _trooper_nodes[i]
		if not is_instance_valid(node) or not node.is_inside_tree():
			_trooper_nodes.remove_at(i)
			continue
		if _is_character_alive(node):
			alive.append(node)
	return alive


func get_player_node() -> Node3D:
	return _player_node if is_instance_valid(_player_node) else null


func get_camera_views() -> Array[Dictionary]:
	return _camera_views.duplicate(true)


func get_holomap_center() -> Vector3:
	return _holomap_center


func refresh_player_jedi_appearance() -> void:
	if is_instance_valid(_player_node) and _player_team == "jedi":
		_apply_jedi_profile(_player_node, GameConfig.player_jedi_profile)
		if NetworkManager.is_online and _player_node.has_method("_broadcast_profile"):
			_player_node.call("_broadcast_profile")
	elif GameConfig.is_debug_mode() and is_instance_valid(_debug_jedi_actor):
		_apply_jedi_profile(_debug_jedi_actor, GameConfig.player_jedi_profile)


func refresh_player_trooper_appearance() -> void:
	if is_instance_valid(_player_node) and (_player_team == "trooper" or _player_node.is_in_group("trooper")):
		if _player_node.has_method("apply_clone_profile"):
			_player_node.call("apply_clone_profile", GameConfig.player_clone_profile)
		elif _player_node.has_method("apply_clone_skin"):
			_player_node.call("apply_clone_skin", GameConfig.player_trooper_skin)
		if NetworkManager.is_online and _player_node.has_method("_broadcast_trooper_skin"):
			_player_node.call("_broadcast_trooper_skin")
	elif GameConfig.is_debug_mode() and is_instance_valid(_debug_trooper_actor):
		if _debug_trooper_actor.has_method("apply_clone_profile"):
			_debug_trooper_actor.call("apply_clone_profile", GameConfig.player_clone_profile)


# ------------------------------------------------------------------------------
# Scene Containers & Resource Preloading
# ------------------------------------------------------------------------------

func _ensure_scene_containers() -> void:
	_nav_region = _get_or_create_node("TempleNavigation", NavigationRegion3D) as NavigationRegion3D
	_environment_root = _get_or_create_node("EnvironmentRoot", Node3D, _nav_region) as Node3D
	_props_root = _get_or_create_node("PropsRoot", Node3D) as Node3D
	_vfx_root = _get_or_create_node("VfxRoot", Node3D) as Node3D
	_actors_root = _get_or_create_node("ActorsRoot", Node3D) as Node3D
	_laat_root = _get_or_create_node("LaatRoot", Node3D) as Node3D
	_world_env = _get_or_create_node("WorldEnvironment", WorldEnvironment) as WorldEnvironment
	_moon_light = _get_or_create_node("MoonDirectionalLight", DirectionalLight3D) as DirectionalLight3D
	_battle_director = _get_or_create_node("BattleDirector", BattleDirectorScript)


func _get_or_create_node(node_name: String, node_class, parent: Node = self) -> Node:
	var existing := parent.get_node_or_null(node_name)
	if existing != null:
		return existing
	var created: Node = node_class.new()
	created.name = node_name
	parent.add_child(created)
	return created


func _preload_runtime_resources() -> void:
	if ResourceLoader.exists(JEDI_SCENE_PATH):
		_jedi_scene = load(JEDI_SCENE_PATH) as PackedScene
	if ResourceLoader.exists(TROOPER_SCENE_PATH):
		_trooper_scene = load(TROOPER_SCENE_PATH) as PackedScene
	if ResourceLoader.exists(PHYSICS_PROP_SCENE_PATH):
		_prop_scene = load(PHYSICS_PROP_SCENE_PATH) as PackedScene
	if ResourceLoader.exists(JEDI_AI_SCRIPT_PATH):
		_jedi_ai_script = load(JEDI_AI_SCRIPT_PATH) as Script
	if ResourceLoader.exists(TROOPER_AI_SCRIPT_PATH):
		_trooper_ai_script = load(TROOPER_AI_SCRIPT_PATH) as Script
	if ResourceLoader.exists(LAAT_DROPSHIP_SCRIPT_PATH):
		_laat_script = load(LAAT_DROPSHIP_SCRIPT_PATH) as Script


# ------------------------------------------------------------------------------
# Coruscant Night Atmosphere & Budgeted Lighting (GTX 1650 Friendly)
# ------------------------------------------------------------------------------

func _setup_coruscant_night_atmosphere() -> void:
	var env := Environment.new()
	var sky := Sky.new()
	if ResourceLoader.exists(NIGHT_SKY_SHADER_PATH):
		var sky_sm := ShaderMaterial.new()
		sky_sm.shader = load(NIGHT_SKY_SHADER_PATH) as Shader
		sky_sm.set_shader_parameter("moon_dir", Vector3(-0.42, 0.56, -0.71).normalized())
		sky_sm.set_shader_parameter("fbm_octaves", 2 if (_is_quest_mobile or GameConfig.is_mobile_renderer()) else 5)
		if ResourceLoader.exists(SKYBOX_PANO_PATH):
			var pano_tex := load(SKYBOX_PANO_PATH) as Texture2D
			if pano_tex != null:
				sky_sm.set_shader_parameter("use_panorama", true)
				sky_sm.set_shader_parameter("panorama_tex", pano_tex)
				sky_sm.set_shader_parameter("panorama_exposure", 1.18)
				sky_sm.set_shader_parameter("horizon_shift", -0.015)
				sky_sm.set_shader_parameter("twinkle_strength", 0.55)
		sky.sky_material = sky_sm
	else:
		var sky_mat := ProceduralSkyMaterial.new()
		sky_mat.sky_top_color = Color(0.014, 0.024, 0.062)
		sky_mat.sky_horizon_color = Color(0.145, 0.082, 0.058)
		sky_mat.sky_curve = 0.22
		sky_mat.ground_bottom_color = Color(0.012, 0.014, 0.025)
		sky_mat.ground_horizon_color = Color(0.11, 0.062, 0.048)
		sky_mat.ground_curve = 0.08
		sky_mat.sun_angle_max = 10.0
		sky.sky_material = sky_mat

	env.background_mode = Environment.BG_SKY
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_color = Color(0.24, 0.28, 0.40)
	env.ambient_light_energy = 0.88
	env.reflected_light_source = Environment.REFLECTION_SOURCE_SKY

	# Cinema AgX filmic tonemapping preserves rich lightsaber/fire hues without clipping.
	env.tonemap_mode = Environment.TONE_MAPPER_AGX
	env.tonemap_exposure = 1.38
	env.tonemap_white = 8.0

	# Real-time Forward+ GI, contact occlusion & honed-marble reflections (disabled on Quest 3 mobile).
	env.ssao_enabled = not _is_quest_mobile
	env.ssao_radius = 1.15
	env.ssao_intensity = 2.1
	env.ssao_power = 1.6
	env.ssao_detail = 0.65
	env.ssao_horizon = 0.06
	env.ssao_light_affect = 0.15

	env.ssil_enabled = not _is_quest_mobile
	env.ssil_radius = 4.2
	env.ssil_intensity = 0.78
	env.ssil_sharpness = 0.92
	env.ssil_normal_rejection = 1.0

	env.ssr_enabled = not _is_quest_mobile
	env.ssr_max_steps = 36
	env.ssr_fade_in = 0.14
	env.ssr_fade_out = 2.0
	env.ssr_depth_tolerance = 0.25

	# Multi-octave normalized cinema bloom for lightsabers, bolts & flames.
	env.glow_enabled = true
	env.glow_normalized = true
	env.glow_intensity = 0.55
	env.glow_strength = 0.95
	env.glow_bloom = 0.10
	env.glow_hdr_threshold = 1.25
	env.glow_hdr_scale = 2.2
	env.glow_blend_mode = Environment.GLOW_BLEND_MODE_SCREEN
	env.set("glow_levels/1", 0.20)
	env.set("glow_levels/2", 0.65)
	env.set("glow_levels/3", 1.00)
	env.set("glow_levels/4", 0.85)
	env.set("glow_levels/5", 0.45)
	env.set("glow_levels/6", 0.20)

	# Filmic contrast & saturation grade.
	env.adjustment_enabled = true
	env.adjustment_brightness = 1.06
	env.adjustment_contrast = 1.04
	env.adjustment_saturation = 1.06

	# Atmospheric aerial perspective + volumetric Coruscant storm mist.
	env.fog_enabled = true
	env.fog_light_color = Color(0.082, 0.092, 0.138)
	env.fog_light_energy = 0.85
	env.fog_density = 0.00105
	env.fog_aerial_perspective = 0.78
	env.fog_sky_affect = 0.16

	env.volumetric_fog_enabled = not _is_quest_mobile
	env.volumetric_fog_density = 0.0052
	env.volumetric_fog_albedo = Color(0.20, 0.24, 0.34)
	env.volumetric_fog_emission = Color(0.035, 0.024, 0.018)
	env.volumetric_fog_emission_energy = 0.26
	env.volumetric_fog_anisotropy = 0.62
	env.volumetric_fog_length = 125.0
	env.volumetric_fog_ambient_inject = 0.25

	_world_env.environment = env

	# Gentle optical far-field bokeh (0-220 m keeps gameplay & hovering Venator razor sharp).
	var cam_attr := CameraAttributesPractical.new()
	cam_attr.exposure_multiplier = 1.0
	cam_attr.dof_blur_far_enabled = true
	cam_attr.dof_blur_far_distance = 220.0
	cam_attr.dof_blur_far_transition = 140.0
	cam_attr.dof_blur_amount = 0.018
	_world_env.camera_attributes = cam_attr

	# Single shadow-casting cool Coruscant moonlight directional light with specular & soft splits.
	_moon_light.light_color = Color(0.66, 0.78, 1.0)
	_moon_light.light_energy = 0.92
	_moon_light.light_specular = 0.58
	_moon_light.light_volumetric_fog_energy = 1.4
	_moon_light.shadow_enabled = true
	_moon_light.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS
	_moon_light.directional_shadow_blend_splits = true
	_moon_light.directional_shadow_max_distance = 115.0
	_moon_light.shadow_blur = 1.6
	_moon_light.shadow_bias = 0.025
	_moon_light.shadow_normal_bias = 1.1
	_moon_light.rotation_degrees = Vector3(-42.0, -34.0, 0.0)

	# Budgeted shadowless architectural accents with restored PBR specular highlights.
	var accent_root := _get_or_create_node("ArchitecturalLights", Node3D) as Node3D
	if accent_root.get_child_count() == 0:
		var accents := [
			# Enlarged Grand Hall (40m x 76m x 27.4m — 3 warm nave accents + South entrance firelight fill)
			{"pos": Vector3(0.0, 9.8, -20.0), "color": Color(1.0, 0.72, 0.42), "energy": 5.4, "range": 38.0, "atten": 1.15},
			{"pos": Vector3(0.0, 9.8, 2.0),   "color": Color(1.0, 0.72, 0.42), "energy": 5.4, "range": 38.0, "atten": 1.15},
			{"pos": Vector3(0.0, 9.8, 22.0),  "color": Color(1.0, 0.72, 0.42), "energy": 5.4, "range": 38.0, "atten": 1.15},
			{"pos": Vector3(0.0, 4.2, 33.0),  "color": Color(1.0, 0.48, 0.16), "energy": 6.4, "range": 28.0, "atten": 1.18},
			# Archives (+6 X)
			{"pos": Vector3(32.0, 7.6, 0.0),  "color": Color(0.42, 0.78, 1.0), "energy": 4.1, "range": 32.0, "atten": 1.18},
			{"pos": Vector3(44.0, 7.6, 0.0),  "color": Color(0.42, 0.78, 1.0), "energy": 4.1, "range": 32.0, "atten": 1.18},
			# High Council Chamber (+10 Y Blender = -10 Z Godot)
			{"pos": Vector3(0.0, 5.8, -58.0), "color": Color(0.48, 0.66, 0.98), "energy": 5.4, "range": 28.0, "atten": 1.04},
			{"pos": Vector3(0.0, 6.4, -65.0), "color": Color(0.58, 0.76, 1.0),  "energy": 6.6, "range": 32.0, "atten": 0.96},
			{"pos": Vector3(0.0, 2.4, -54.0), "color": Color(1.0, 0.56, 0.24),  "energy": 3.0, "range": 20.0, "atten": 1.16},
			# Map Room / Dark Cloisters (-6 X)
			{"pos": Vector3(-32.0, 6.2, -9.0), "color": Color(0.45, 0.56, 0.78), "energy": 2.2, "range": 24.0, "atten": 1.25},
			{"pos": Vector3(-32.0, 6.2, 9.0),  "color": Color(0.45, 0.56, 0.78), "energy": 2.2, "range": 24.0, "atten": 1.25},
			# Exterior Terrace + expanded Causeway, East LAAT Pad & West Memorial Courtyard warm fills
			{"pos": Vector3(-12.0, 7.2, 50.0), "color": Color(0.95, 0.74, 0.48), "energy": 5.4, "range": 38.0, "atten": 1.10},
			{"pos": Vector3(12.0, 7.2, 50.0),  "color": Color(0.95, 0.74, 0.48), "energy": 5.4, "range": 38.0, "atten": 1.10},
			{"pos": Vector3(0.0, 6.2, 80.0),   "color": Color(0.95, 0.74, 0.48), "energy": 5.2, "range": 36.0, "atten": 1.12},
			{"pos": Vector3(60.0, 6.8, 60.0),  "color": Color(0.95, 0.74, 0.48), "energy": 5.2, "range": 36.0, "atten": 1.12},
			{"pos": Vector3(-60.0, 6.8, 59.0), "color": Color(0.95, 0.74, 0.48), "energy": 5.2, "range": 36.0, "atten": 1.12},
			# East Training Dojo & Room of a Thousand Fountains (+6 X)
			{"pos": Vector3(64.0, 8.2, 0.0),   "color": Color(1.0, 0.78, 0.52),  "energy": 6.2, "range": 28.0, "atten": 1.15},
			{"pos": Vector3(31.5, 6.2, -26.0), "color": Color(0.42, 0.80, 0.96), "energy": 4.2, "range": 22.0, "atten": 1.18},
			{"pos": Vector3(48.5, 6.2, -26.0), "color": Color(0.42, 0.80, 0.96), "energy": 4.2, "range": 22.0, "atten": 1.18},
			# West Sanctum Healing Halls & NW Reflection Rotunda (-6 X, ranges clear of Black Vault below Y=-1.0!)
			{"pos": Vector3(-64.0, 6.8, -10.5),"color": Color(0.94, 0.84, 0.68), "energy": 4.6, "range": 14.0, "atten": 1.25},
			{"pos": Vector3(-40.0, 7.2, -31.5),"color": Color(0.52, 0.78, 1.0),  "energy": 5.4, "range": 22.0, "atten": 1.18},
			# Jedi Temple Starfighter Hangar Bay (X=[78,126], Z=[-26,26])
			{"pos": Vector3(92.0, 9.6, 0.0),   "color": Color(1.0, 0.80, 0.56),  "energy": 6.4, "range": 38.0, "atten": 1.12},
			{"pos": Vector3(110.0, 9.8, 0.0),  "color": Color(0.96, 0.82, 0.64), "energy": 6.6, "range": 42.0, "atten": 1.10},
			{"pos": Vector3(103.0, 7.6, -15.0),"color": Color(0.95, 0.78, 0.56), "energy": 4.8, "range": 30.0, "atten": 1.16},
			{"pos": Vector3(103.0, 7.6, 15.0), "color": Color(0.95, 0.78, 0.56), "energy": 4.8, "range": 30.0, "atten": 1.16},
			{"pos": Vector3(121.0, 7.2, 0.0),  "color": Color(0.42, 0.78, 1.0),  "energy": 4.2, "range": 32.0, "atten": 1.15},
		]
		for i in accents.size():
			var spec: Dictionary = accents[i]
			var omni := OmniLight3D.new()
			omni.name = "AccentLight_%d" % i
			omni.position = spec["pos"]
			omni.light_color = spec["color"]
			omni.light_energy = float(spec["energy"])
			omni.omni_range = float(spec["range"])
			omni.omni_attenuation = float(spec.get("atten", 1.2))
			omni.light_specular = 0.68
			omni.light_volumetric_fog_energy = 0.65
			omni.shadow_enabled = false
			accent_root.add_child(omni)
			_arch_lights.append(omni)

		# 4 budgeted hero shadow-casting SpotLight3Ds for cinematic key shafts & grounded shadows (G2).
		var hero_spots := [
			{
				"name": "HeroSpot_GrandHall",
				"pos": Vector3(0.0, 14.5, 6.0),
				"target": Vector3(0.0, 0.0, -6.0),
				"color": Color(1.0, 0.74, 0.46),
				"energy": 14.0,
				"range": 44.0,
				"angle": 52.0,
				"fog": 1.4,
			},
			{
				"name": "HeroSpot_ArchivesRose",
				"pos": Vector3(36.0, 11.5, -16.0),
				"target": Vector3(36.0, 0.5, 2.0),
				"color": Color(0.48, 0.80, 1.0),
				"energy": 13.5,
				"range": 40.0,
				"angle": 44.0,
				"fog": 2.0,
			},
			{
				"name": "HeroSpot_CouncilStorm",
				"pos": Vector3(0.0, 8.6, -62.5),
				"target": Vector3(0.0, 0.4, -52.5),
				"color": Color(0.56, 0.76, 1.0),
				"energy": 12.0,
				"range": 30.0,
				"angle": 58.0,
				"fog": 1.5,
				"spec": 0.22,
			},
			{
				"name": "HeroSpot_HangarFlood",
				"pos": Vector3(104.0, 14.8, -11.0),
				"target": Vector3(106.0, 0.5, 2.0),
				"color": Color(1.0, 0.82, 0.56),
				"energy": 14.5,
				"range": 42.0,
				"angle": 54.0,
				"fog": 1.6,
				"spec": 0.82,
			},
		]
		for hs in hero_spots:
			var spot := SpotLight3D.new()
			spot.name = str(hs["name"])
			spot.position = hs["pos"]
			spot.light_color = hs["color"]
			spot.light_energy = float(hs["energy"])
			spot.light_specular = float(hs.get("spec", 0.78))
			spot.light_volumetric_fog_energy = float(hs["fog"])
			spot.spot_range = float(hs["range"])
			spot.spot_angle = float(hs["angle"])
			spot.spot_angle_attenuation = 1.15
			spot.shadow_enabled = not _is_quest_mobile
			spot.shadow_bias = 0.03
			accent_root.add_child(spot)
			spot.look_at(hs["target"], Vector3.UP)
			_hero_spots.append(spot)

	_upper_temple_lights.clear()
	for child in accent_root.get_children():
		if child is Light3D:
			var l := child as Light3D
			_upper_temple_lights.append({"light": l, "base_energy": l.light_energy})


func _apply_quality_preset() -> void:
	if _world_env == null or _world_env.environment == null:
		return
	var env := _world_env.environment
	var preset := GameConfig.quality_preset
	var mobile := _is_quest_mobile or GameConfig.is_mobile_renderer()
	if mobile:
		env.ssao_enabled = false
		env.ssil_enabled = false
		env.ssr_enabled = false
		env.volumetric_fog_enabled = false
		env.set("glow_levels/1", 0.0)
		env.set("glow_levels/2", 0.70)
		env.set("glow_levels/3", 1.00)
		env.set("glow_levels/4", 0.0)
		env.set("glow_levels/5", 0.0)
		env.set("glow_levels/6", 0.0)
		if _world_env.camera_attributes is CameraAttributesPractical:
			(_world_env.camera_attributes as CameraAttributesPractical).dof_blur_far_enabled = false
		if _moon_light != null:
			_moon_light.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS
			_moon_light.directional_shadow_max_distance = 35.0
		for sp in _hero_spots:
			if is_instance_valid(sp):
				sp.shadow_enabled = false
		var vig := get_node_or_null("OpticalVignette") as CanvasLayer
		if vig != null:
			vig.visible = false
		return
	match preset:
		"Performance":
			env.ssao_enabled = false
			env.ssil_enabled = false
			env.ssr_enabled = false
			env.volumetric_fog_enabled = false
			if _moon_light != null:
				_moon_light.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS
				_moon_light.directional_shadow_max_distance = 55.0
		"Balanced":
			env.ssao_enabled = true
			env.ssao_intensity = 1.25
			env.ssil_enabled = false
			env.ssr_enabled = true
			env.ssr_max_steps = 20
			env.volumetric_fog_enabled = true
			env.volumetric_fog_length = 64.0
			if _moon_light != null:
				_moon_light.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS
				_moon_light.directional_shadow_max_distance = 80.0
		_:
			env.ssao_enabled = true
			env.ssao_intensity = 2.1
			env.ssil_enabled = true
			env.ssr_enabled = true
			env.ssr_max_steps = 36
			env.volumetric_fog_enabled = true
			env.volumetric_fog_length = 125.0
			if _moon_light != null:
				_moon_light.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS
				_moon_light.directional_shadow_max_distance = 115.0
	if _world_env.camera_attributes is CameraAttributesPractical:
		(_world_env.camera_attributes as CameraAttributesPractical).dof_blur_far_enabled = (preset == "Ultra") and not XRManager.is_vr_active()
	if XRManager.is_vr_active():
		# PCVR stereo hygiene: disable single-view screen-space effects that swim or double-cost in HMD.
		env.ssr_enabled = false
		env.ssil_enabled = false
	var cam_now := get_viewport().get_camera_3d() if get_viewport() != null else null
	for sp in _hero_spots:
		if is_instance_valid(sp):
			var in_range := (cam_now == null) or (sp.global_position.distance_squared_to(cam_now.global_position) <= 38.0 * 38.0)
			sp.shadow_enabled = (preset != "Performance" and in_range)


func _on_game_settings_changed() -> void:
	_apply_quality_preset()
	_start_level_music()
	if not GameConfig.is_sandbox_mode():
		_sync_trooper_count_live()
	if is_instance_valid(_player_node) and _player_team == "trooper" and not XRManager.is_vr_active():
		if _player_node.has_method("set_first_person"):
			var want_fpv := bool(GameConfig.trooper_first_person)
			if bool(_player_node.get("is_first_person")) != want_fpv:
				_player_node.call("set_first_person", want_fpv)


func _get_cached_char_meshes(node: Node3D) -> Array[MeshInstance3D]:
	var out: Array[MeshInstance3D] = []
	if not is_instance_valid(node):
		return out
	var id := node.get_instance_id()
	if _char_mesh_cache.has(id):
		var cached_raw: Variant = _char_mesh_cache[id]
		if cached_raw is Array:
			var all_valid := true
			for raw_mi: Variant in (cached_raw as Array):
				if not is_instance_valid(raw_mi):
					all_valid = false
					break
				var mi := raw_mi as MeshInstance3D
				if mi != null:
					out.append(mi)
			if all_valid:
				return out
			out.clear()
	var raw_list: Array = []
	var vr: Node = node.get_node_or_null("VisualRoot")
	if is_instance_valid(vr):
		for raw_child: Variant in vr.find_children("*", "MeshInstance3D", true, false):
			if not is_instance_valid(raw_child):
				continue
			var mi := raw_child as MeshInstance3D
			if mi != null:
				raw_list.append(mi)
				out.append(mi)
	_char_mesh_cache[id] = raw_list
	return out


func _set_char_shadow_mode(node: Node3D, mode: GeometryInstance3D.ShadowCastingSetting) -> void:
	if not is_instance_valid(node):
		return
	for mi in _get_cached_char_meshes(node):
		if is_instance_valid(mi) and mi.cast_shadow != GeometryInstance3D.SHADOW_CASTING_SETTING_SHADOWS_ONLY and mi.cast_shadow != mode:
			mi.cast_shadow = mode


func _update_character_shadow_culling() -> void:
	var cam := get_viewport().get_camera_3d() if get_viewport() != null else null
	if not is_instance_valid(cam):
		return
	var cam_pos := cam.global_position
	var mobile := _is_quest_mobile or GameConfig.is_mobile_renderer()
	var preset := GameConfig.quality_preset
	var max_d2 := (10.0 * 10.0) if (mobile or preset == "Performance") else (14.0 * 14.0)
	var max_shadow_troopers := 3 if (mobile or preset == "Performance") else 6

	# Distance-cull hero spotlight shadows
	for raw_sp: Variant in _hero_spots:
		if not is_instance_valid(raw_sp):
			continue
		var sp := raw_sp as SpotLight3D
		if sp != null:
			var want_spot_shadow := (not mobile and preset != "Performance" and sp.global_position.distance_squared_to(cam_pos) <= 38.0 * 38.0)
			if sp.shadow_enabled != want_spot_shadow:
				sp.shadow_enabled = want_spot_shadow

	# Prune stale mesh-cache entries
	for cid in _char_mesh_cache.keys():
		if instance_from_id(int(cid)) == null:
			_char_mesh_cache.erase(cid)

	# Jedi shadows (living Jedi within 16m + player)
	var jedi_d2 := 16.0 * 16.0
	for raw_j: Variant in _jedi_nodes:
		if not is_instance_valid(raw_j):
			continue
		var j := raw_j as Node3D
		if j == null:
			continue
		var is_p := (j == _player_node)
		var mode := GeometryInstance3D.SHADOW_CASTING_SETTING_ON if (is_p or j.global_position.distance_squared_to(cam_pos) <= jedi_d2) else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_set_char_shadow_mode(j, mode)

	# 501st Trooper Crowd Director: hard shadow cap + 3-tier LOD + AI flashlight budget
	var trooper_entries: Array[Dictionary] = []
	var flashlight_entries: Array[Dictionary] = []
	for raw_t: Variant in _trooper_nodes:
		if not is_instance_valid(raw_t):
			continue
		var t := raw_t as Node3D
		if t == null:
			continue
		var d2 := t.global_position.distance_squared_to(cam_pos)
		if is_nan(d2) or is_inf(d2):
			continue
		if t == _player_node:
			_set_char_shadow_mode(t, GeometryInstance3D.SHADOW_CASTING_SETTING_ON)
			if t.has_method("set_perf_lod_tier"):
				t.call("set_perf_lod_tier", 0)
			if t.has_method("set_ai_flashlight_budget_allowed"):
				t.call("set_ai_flashlight_budget_allowed", true)
			continue
		trooper_entries.append({"node": t, "d2": d2})
		if ("flashlight_on" in t) and (t.get("flashlight_on") == true):
			flashlight_entries.append({"node": t, "d2": d2})
		if t.has_method("set_perf_lod_tier"):
			var in_frustum := cam.is_position_in_frustum(t.global_position + Vector3.UP * 1.0)
			var tier := 2
			if d2 <= 18.0 * 18.0 and in_frustum:
				tier = 0
			elif (d2 <= 34.0 * 34.0 and in_frustum) or d2 <= 22.0 * 22.0:
				tier = 1
			t.call("set_perf_lod_tier", tier)

	trooper_entries.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["d2"]) < float(b["d2"]))
	for i in trooper_entries.size():
		var e: Dictionary = trooper_entries[i]
		var en_raw: Variant = e["node"]
		if not is_instance_valid(en_raw):
			continue
		var cast := (i < max_shadow_troopers) and (float(e["d2"]) <= max_d2)
		_set_char_shadow_mode(en_raw as Node3D, GeometryInstance3D.SHADOW_CASTING_SETTING_ON if cast else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF)

	var ai_flashlight_cap: int = MAX_AI_FLASHLIGHTS
	var tsys: Node = get_tactical_system()
	if is_instance_valid(tsys):
		var blackout_active: bool = false
		if tsys.has_method("is_blackout_active") and (tsys.call("is_blackout_active") == true):
			blackout_active = true
		elif tsys.has_method("get_metrics"):
			var tmet_v: Variant = tsys.call("get_metrics")
			if tmet_v is Dictionary and int((tmet_v as Dictionary).get("active_blackouts", 0)) > 0:
				blackout_active = true
		if blackout_active:
			ai_flashlight_cap = maxi(MAX_AI_FLASHLIGHTS, 6)

	flashlight_entries.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["d2"]) < float(b["d2"]))
	for i in flashlight_entries.size():
		var fn_raw: Variant = flashlight_entries[i]["node"]
		if not is_instance_valid(fn_raw):
			continue
		var tn := fn_raw as Node3D
		if tn != null and tn.has_method("set_ai_flashlight_budget_allowed"):
			tn.call("set_ai_flashlight_budget_allowed", i < ai_flashlight_cap)


# ------------------------------------------------------------------------------
# Layout JSON Parsing + Solid 5-Zone Fallback
# ------------------------------------------------------------------------------

func _load_layout_data() -> void:
	_jedi_spawns.clear()
	_trooper_spawns.clear()
	_prop_anchors.clear()
	_fire_emitters.clear()
	_camera_views.clear()
	dark_stealth_zones.clear()
	black_vault_zones.clear()
	_sparking_cable_specs.clear()
	_explore_npcs.clear()
	_fallen_casualties.clear()
	_cover_anchors.clear()
	_dynamic_cover_anchors.clear()
	_jedi_hiding_spots.clear()
	_high_ground_perches.clear()
	_patrol_waypoints.clear()
	_tactical_barricade_count = 0
	_layout_power_cell_count = 0
	_wall_run_surface_count = 0

	var loaded := false
	var layout_path := _get_layout_json_path()
	if FileAccess.file_exists(layout_path):
		var f := FileAccess.open(layout_path, FileAccess.READ)
		if f != null:
			var parsed: Variant = JSON.parse_string(f.get_as_text())
			f.close()
			if typeof(parsed) == TYPE_DICTIONARY:
				_parse_layout_dict(parsed)
				loaded = true

	if not loaded:
		_populate_fallback_layout()
	else:
		# Fill any missing optional sections from fallback so gameplay is always populated
		if _jedi_spawns.is_empty() or _trooper_spawns.is_empty():
			var fallback := _build_fallback_layout_dict()
			if _jedi_spawns.is_empty():
				_parse_spawns(fallback["jedi_spawns"], _jedi_spawns)
			if _trooper_spawns.is_empty():
				_parse_spawns(fallback["trooper_spawns"], _trooper_spawns)
			if dark_stealth_zones.is_empty():
				_parse_dark_zones(fallback["dark_stealth_zones"])

	_add_architectural_cover_anchors()
	_populate_jedi_hiding_spots()
	_populate_high_ground_perches()
	_populate_patrol_waypoints()


func _parse_layout_dict(data: Dictionary) -> void:
	if data.has("zones") and data["zones"] is Dictionary:
		var zones: Dictionary = data["zones"]
		if zones.has("venator_skybox") and zones["venator_skybox"] is Dictionary:
			var v_zone: Dictionary = zones["venator_skybox"]
			if v_zone.has("recommended_skybox_placement") and v_zone["recommended_skybox_placement"] is Dictionary:
				var placement: Dictionary = v_zone["recommended_skybox_placement"]
				if placement.has("pos"):
					_venator_base_pos = _parse_vec3(placement["pos"], _venator_base_pos)
				if placement.has("rot_deg"):
					_venator_rot_deg = _parse_vec3(placement["rot_deg"], _venator_rot_deg)
				if placement.has("scale"):
					var sv: Variant = placement["scale"]
					if sv is float or sv is int:
						_venator_scale = Vector3.ONE * float(sv)
					else:
						_venator_scale = _parse_vec3(sv, _venator_scale)
				_has_venator_placement = true

	if data.has("jedi_spawns") and data["jedi_spawns"] is Array:
		_parse_spawns(data["jedi_spawns"], _jedi_spawns)
	if data.has("trooper_spawns") and data["trooper_spawns"] is Array:
		_parse_spawns(data["trooper_spawns"], _trooper_spawns)

	if data.has("prop_anchors") and data["prop_anchors"] is Array:
		for raw in data["prop_anchors"]:
			if raw is Dictionary:
				var prop_type := str(raw.get("type", raw.get("prop", raw.get("model", raw.get("id", "republic_crate_low")))))
				var pos := _parse_vec3(raw.get("pos", raw.get("position", [0.0, 0.0, 0.0])))
				var yaw := deg_to_rad(float(raw["yaw_deg"])) if raw.has("yaw_deg") else float(raw.get("yaw", raw.get("rot_y", raw.get("rotation_y", 0.0))))
				if raw.has("rotation") and raw["rotation"] is Array and (raw["rotation"] as Array).size() >= 2:
					yaw = float(raw["rotation"][1])
				var scale_val: Variant = raw.get("scale", 1.0)
				var scale_vec := Vector3.ONE
				if scale_val is float or scale_val is int:
					scale_vec = Vector3.ONE * float(scale_val)
				else:
					scale_vec = _parse_vec3(scale_val, Vector3.ONE)
				_prop_anchors.append({
					"type": prop_type,
					"pos": pos,
					"yaw": yaw,
					"scale": scale_vec,
					"mass": float(raw.get("mass", PROP_MASS_TABLE.get(prop_type, 22.0))),
				})

	if data.has("fire_emitters") and data["fire_emitters"] is Array:
		for raw in data["fire_emitters"]:
			if raw is Dictionary:
				_fire_emitters.append({
					"pos": _parse_vec3(raw.get("pos", raw.get("position", [0.0, 0.0, 0.0]))),
					"scale": float(raw.get("scale", raw.get("intensity", 1.0))),
					"smoke": bool(raw.get("smoke", true)),
					"radius": float(raw.get("radius", 1.0)),
					"zone": str(raw.get("zone", "grand_hall")),
				})
			else:
				_fire_emitters.append({
					"pos": _parse_vec3(raw),
					"scale": 1.0,
					"smoke": true,
					"radius": 1.0,
					"zone": "grand_hall",
				})

	if data.has("hangar_ships") and data["hangar_ships"] is Array:
		for raw_ship in data["hangar_ships"]:
			if raw_ship is Dictionary:
				var yaw_s := deg_to_rad(float(raw_ship["yaw_deg"])) if raw_ship.has("yaw_deg") else float(raw_ship.get("yaw", 0.0))
				_hangar_ships.append({
					"id": str(raw_ship.get("id", "hangar_ship_%d" % _hangar_ships.size())),
					"model": str(raw_ship.get("model", "eta2_obiwan")),
					"name": str(raw_ship.get("name", "Eta-2 Interceptor")),
					"pos": _parse_vec3(raw_ship.get("pos", [108.5, 0.0, 0.0])),
					"yaw": yaw_s,
				})

	if data.has("dark_stealth_zones") and data["dark_stealth_zones"] is Array:
		_parse_dark_zones(data["dark_stealth_zones"])

	if data.has("black_vault_zones") and data["black_vault_zones"] is Array:
		_parse_aabb_zones(data["black_vault_zones"], black_vault_zones)

	if data.has("sparking_cables") and data["sparking_cables"] is Array:
		for raw_cable in data["sparking_cables"]:
			if raw_cable is Dictionary:
				_sparking_cable_specs.append({
					"id": str(raw_cable.get("id", "cable_%d" % _sparking_cable_specs.size())),
					"pos": _parse_vec3(raw_cable.get("pos", [-40.2, -4.35, 8.4])),
					"dir": _parse_vec3(raw_cable.get("dir", [0.0, -1.0, 0.0])).normalized(),
					"range": float(raw_cable.get("range", 11.5)),
					"peak_energy": float(raw_cable.get("peak_energy", 6.8)),
				})

	if data.has("explore_npcs") and data["explore_npcs"] is Array:
		for raw_npc in data["explore_npcs"]:
			if raw_npc is Dictionary:
				_explore_npcs.append((raw_npc as Dictionary).duplicate(true))

	if data.has("fallen_casualties") and data["fallen_casualties"] is Array:
		for raw_cas in data["fallen_casualties"]:
			if raw_cas is Dictionary:
				_fallen_casualties.append((raw_cas as Dictionary).duplicate(true))

	if data.has("skyline_beacon_points") and data["skyline_beacon_points"] is Array:
		for raw_b in data["skyline_beacon_points"]:
			if raw_b is Dictionary:
				_skyline_beacon_points.append((raw_b as Dictionary).duplicate(true))

	if data.has("holomap_center"):
		var raw_holo: Variant = data["holomap_center"]
		if raw_holo is Dictionary and (raw_holo as Dictionary).has("pos"):
			_holomap_center = _parse_vec3((raw_holo as Dictionary)["pos"], _holomap_center)
		else:
			_holomap_center = _parse_vec3(raw_holo, _holomap_center)

	if data.has("cover_anchors") and data["cover_anchors"] is Array:
		for raw in data["cover_anchors"]:
			var pt := _parse_vec3(raw.get("pos", raw.get("position", raw)) if raw is Dictionary else raw)
			_cover_anchors.append(pt)

	if data.has("jedi_hiding_spots") and data["jedi_hiding_spots"] is Array:
		for raw_hs in data["jedi_hiding_spots"]:
			if raw_hs is Dictionary:
				var hs_d: Dictionary = raw_hs
				var amb := _parse_vec3(hs_d.get("ambush_dir", [0.0, 0.0, 1.0]), Vector3(0.0, 0.0, 1.0))
				if amb.length_squared() > 0.0001:
					amb = amb.normalized()
				_jedi_hiding_spots.append({
					"id": str(hs_d.get("id", "hiding_%d" % _jedi_hiding_spots.size())),
					"zone": str(hs_d.get("zone", "")),
					"pos": _parse_vec3(hs_d.get("pos", hs_d.get("position", [0.0, 0.0, 0.0]))),
					"ambush_dir": amb,
				})

	if data.has("high_ground_perches") and data["high_ground_perches"] is Array:
		for raw_hp in data["high_ground_perches"]:
			if raw_hp is Dictionary:
				var hp_d: Dictionary = raw_hp
				var ddir := _parse_vec3(hp_d.get("drop_dir", [0.0, 0.0, 1.0]), Vector3(0.0, 0.0, 1.0))
				if ddir.length_squared() > 0.0001:
					ddir = ddir.normalized()
				_high_ground_perches.append({
					"id": str(hp_d.get("id", "perch_%d" % _high_ground_perches.size())),
					"zone": str(hp_d.get("zone", "")),
					"pos": _parse_vec3(hp_d.get("pos", hp_d.get("position", [0.0, 4.6, 0.0]))),
					"drop_dir": ddir,
				})

	if data.has("patrol_waypoints") and data["patrol_waypoints"] is Array:
		for raw_pw in data["patrol_waypoints"]:
			if raw_pw is Dictionary:
				var pw_d: Dictionary = raw_pw
				_patrol_waypoints.append({
					"zone": str(pw_d.get("zone", "")),
					"pos": _parse_vec3(pw_d.get("pos", pw_d.get("position", [0.0, 0.0, 0.0]))),
				})

	if data.has("camera_views"):
		var raw_views: Variant = data["camera_views"]
		if raw_views is Array:
			for v in raw_views:
				if v is Dictionary:
					_camera_views.append({
						"name": str(v.get("name", "view")),
						"pos": _parse_vec3(v.get("pos", v.get("position", [0.0, 5.0, 14.0]))),
						"look_at": _parse_vec3(v.get("look_at", v.get("target", [0.0, 2.0, 0.0]))),
					})
		elif raw_views is Dictionary:
			for key in raw_views.keys():
				var v: Variant = raw_views[key]
				if v is Dictionary:
					_camera_views.append({
						"name": str(key),
						"pos": _parse_vec3(v.get("pos", v.get("position", [0.0, 5.0, 14.0]))),
						"look_at": _parse_vec3(v.get("look_at", v.get("target", [0.0, 2.0, 0.0]))),
					})


func _parse_spawns(raw_list: Array, out_list: Array[Dictionary]) -> void:
	for entry in raw_list:
		if entry is Dictionary:
			var yaw_val := deg_to_rad(float(entry["yaw_deg"])) if entry.has("yaw_deg") else float(entry.get("yaw", entry.get("rotation_y", 0.0)))
			var idx_id := str(entry.get("id", "spawn_%d" % out_list.size()))
			out_list.append({
				"id": idx_id,
				"zone": str(entry.get("zone", "")),
				"pos": _parse_vec3(entry.get("pos", entry.get("position", [0.0, 0.1, 0.0]))),
				"yaw": yaw_val,
			})
		else:
			out_list.append({
				"id": "spawn_%d" % out_list.size(),
				"zone": "",
				"pos": _parse_vec3(entry),
				"yaw": 0.0,
			})


func _parse_dark_zones(raw_list: Array) -> void:
	_parse_aabb_zones(raw_list, dark_stealth_zones)


func _parse_aabb_zones(raw_list: Array, out_zones: Array[AABB]) -> void:
	for entry in raw_list:
		if not (entry is Dictionary):
			continue
		if entry.has("min") and entry.has("max"):
			var min_v := _parse_vec3(entry["min"])
			var max_v := _parse_vec3(entry["max"])
			var lo := Vector3(minf(min_v.x, max_v.x), minf(min_v.y, max_v.y), minf(min_v.z, max_v.z))
			var hi := Vector3(maxf(min_v.x, max_v.x), maxf(min_v.y, max_v.y), maxf(min_v.z, max_v.z))
			out_zones.append(AABB(lo, hi - lo))
		elif entry.has("center") and (entry.has("size") or entry.has("extents")):
			var center := _parse_vec3(entry["center"])
			var size := _parse_vec3(entry.get("size", entry.get("extents", [10.0, 6.0, 10.0])))
			if entry.has("extents") and not entry.has("size"):
				size *= 2.0
			out_zones.append(AABB(center - size * 0.5, size))
		elif entry.has("position") and entry.has("size"):
			var origin := _parse_vec3(entry["position"])
			var size := _parse_vec3(entry["size"])
			out_zones.append(AABB(origin, size))


func _parse_vec3(raw: Variant, fallback: Vector3 = Vector3.ZERO) -> Vector3:
	if raw is Vector3:
		return raw
	if raw is Array and (raw as Array).size() >= 3:
		return Vector3(float(raw[0]), float(raw[1]), float(raw[2]))
	if raw is Dictionary:
		return Vector3(
			float(raw.get("x", fallback.x)),
			float(raw.get("y", fallback.y)),
			float(raw.get("z", fallback.z))
		)
	return fallback


func _populate_fallback_layout() -> void:
	_parse_layout_dict(_build_fallback_layout_dict())


func _build_fallback_layout_dict() -> Dictionary:
	var trooper_spawns: Array = []
	# South Terrace landing ranks & Grand Hall flanking breach points (28+ grounded spawns)
	var rows := [
		# Alpha Squad (7, Vanguard South Steps)
		Vector3(-12.0, 0.1, 32.0), Vector3(-8.0, 0.1, 31.0), Vector3(-4.0, 0.1, 30.5),
		Vector3(0.0, 0.1, 30.5), Vector3(4.0, 0.1, 30.5), Vector3(8.0, 0.1, 31.0), Vector3(12.0, 0.1, 32.0),
		# Bravo Squad (7, Mid Terrace Center)
		Vector3(-15.0, 0.1, 37.0), Vector3(-10.0, 0.1, 36.5), Vector3(-5.0, 0.1, 36.0),
		Vector3(0.0, 0.1, 36.5), Vector3(5.0, 0.1, 36.0), Vector3(10.0, 0.1, 36.5), Vector3(15.0, 0.1, 37.0),
		# Charlie Squad (7, West Terrace Column)
		Vector3(-20.0, 0.1, 41.0), Vector3(-16.5, 0.1, 41.5), Vector3(-13.0, 0.1, 42.0),
		Vector3(-9.5, 0.1, 42.5), Vector3(-6.0, 0.1, 43.0), Vector3(-3.0, 0.1, 43.5), Vector3(-17.5, 0.1, 45.0),
		# Delta Squad (7, East Terrace Column)
		Vector3(3.0, 0.1, 43.5), Vector3(6.0, 0.1, 43.0), Vector3(9.5, 0.1, 42.5),
		Vector3(13.0, 0.1, 42.0), Vector3(16.5, 0.1, 41.5), Vector3(20.0, 0.1, 41.0), Vector3(17.5, 0.1, 45.0),
	]
	for p in rows:
		trooper_spawns.append({"pos": [p.x, p.y, p.z], "yaw": 0.0})

	return {
		"jedi_spawns": [
			{"id": "jedi_grand_hall_dais", "zone": "grand_hall", "pos": [0.0, 0.4, -29.5], "yaw": PI},
			{"id": "jedi_grand_hall_skybridge", "zone": "grand_hall", "pos": [0.0, 4.6, -13.0], "yaw": PI},
			{"id": "jedi_archives_mezzanine", "zone": "archives", "pos": [32.8, 4.6, -8.2], "yaw": PI * 0.5},
			{"id": "jedi_archives_hall", "zone": "archives", "pos": [36.2, 0.0, -3.2], "yaw": PI * 0.5},
			{"id": "jedi_council_chamber", "zone": "council_chamber", "pos": [0.0, 1.2, -49.0], "yaw": PI},
			{"id": "jedi_holomap_north", "zone": "map_room", "pos": [-34.0, 0.0, -13.5], "yaw": deg_to_rad(-140.0)},
		],
		"trooper_spawns": trooper_spawns,
		"holomap_center": [-34.0, 1.35, -9.2],
		"fallen_casualties": [
			{"id": "fallen_trooper_01", "team": "trooper", "pos": [-2.6, 0.40, 34.2], "yaw_deg": 42.0, "skin": "standard_501st"},
			{"id": "fallen_trooper_02", "team": "trooper", "pos": [3.4, 0.40, 31.6], "yaw_deg": -128.0, "skin": "appo"},
			{"id": "fallen_trooper_03", "team": "trooper", "pos": [7.2, 0.00, 30.2], "yaw_deg": 96.0, "skin": "dogma"},
			{"id": "fallen_jedi_01", "team": "jedi", "pos": [1.8, 0.40, 28.6], "yaw_deg": 162.0, "body": "male", "head": "mh_male_elder", "hair": "long_master", "hair_color_index": 5, "wear_robe": true, "hilt": "master"},
			{"id": "fallen_jedi_02", "team": "jedi", "pos": [-7.4, 0.00, 27.8], "yaw_deg": -64.0, "body": "female", "head": "mh_female_caucasian", "hair": "braid_guardian", "hair_color_index": 2, "wear_robe": false, "hilt": "consular"},
			{"id": "fallen_jedi_03", "team": "jedi", "pos": [-2.1, 0.40, 21.8], "yaw_deg": 18.0, "body": "armored", "head": "mh_male_young", "hair": "short_knight", "hair_color_index": 1, "wear_robe": true, "hilt": "guardian"},
		],
		"dark_stealth_zones": [
			{"min": [-44.0, -1.0, -24.0], "max": [-16.0, 8.0, 14.0]},
			{"min": [16.0, -1.0, 4.0], "max": [44.0, 8.0, 18.0]},
			{"min": [-14.0, -1.0, -52.0], "max": [14.0, 8.0, -32.0]},
		],
		"fire_emitters": [
			{"pos": [-6.5, 0.1, 16.0], "scale": 1.15},
			{"pos": [7.2, 0.1, 11.5], "scale": 1.05},
			{"pos": [-8.0, 0.1, -3.5], "scale": 1.0},
			{"pos": [6.8, 0.1, -15.0], "scale": 1.1},
			{"pos": [20.5, 0.1, 3.0], "scale": 0.95},
			{"pos": [-19.5, 0.1, 6.0], "scale": 0.95},
			{"pos": [-12.0, 0.1, 31.0], "scale": 1.25},
			{"pos": [12.5, 0.1, 32.0], "scale": 1.2},
		],
		"prop_anchors": [
			{"type": "broken_pillar_drum", "pos": [-4.8, 0.0, 13.0], "yaw": 0.4},
			{"type": "broken_pillar_drum", "pos": [5.4, 0.0, 6.0], "yaw": -0.6},
			{"type": "broken_pillar_drum", "pos": [-5.2, 0.0, -10.0], "yaw": 1.1},
			{"type": "republic_crate_low", "pos": [-3.2, 0.0, 19.5], "yaw": 0.15},
			{"type": "republic_crate_low", "pos": [3.5, 0.0, 19.2], "yaw": -0.2},
			{"type": "republic_crate_tall", "pos": [-8.5, 0.0, 24.5], "yaw": 0.0},
			{"type": "republic_crate_tall", "pos": [8.5, 0.0, 24.5], "yaw": 0.0},
			{"type": "republic_crate_low", "pos": [0.0, 0.0, 26.0], "yaw": 0.0},
			{"type": "temple_bench", "pos": [-9.5, 0.0, 2.0], "yaw": PI * 0.5},
			{"type": "temple_bench", "pos": [9.5, 0.0, -4.0], "yaw": PI * 0.5},
			{"type": "archive_bust", "pos": [23.0, 0.0, -9.0], "yaw": 0.0},
			{"type": "archive_bust", "pos": [31.0, 0.0, -9.0], "yaw": 0.0},
			{"type": "archive_bust", "pos": [27.0, 0.0, 2.0], "yaw": PI},
			{"type": "holo_table", "pos": [28.0, 0.0, -3.5], "yaw": 0.0},
			{"type": "astromech_r2", "pos": [22.0, 0.0, -1.5], "yaw": 0.9},
			{"type": "council_chair", "pos": [-5.0, 0.0, -42.0], "yaw": 0.6},
			{"type": "council_chair", "pos": [0.0, 0.0, -45.0], "yaw": 0.0},
			{"type": "council_chair", "pos": [5.0, 0.0, -42.0], "yaw": -0.6},
			{"type": "jedi_crest", "pos": [0.0, 0.0, -24.0], "yaw": 0.0},
			{"type": "jedi_statue", "pos": [-10.0, 0.0, -22.0], "yaw": 0.35},
			{"type": "jedi_statue", "pos": [10.0, 0.0, -22.0], "yaw": -0.35},
			{"type": "burning_debris", "pos": [-6.5, 0.0, 16.0], "yaw": 0.2},
			{"type": "burning_debris", "pos": [7.2, 0.0, 11.5], "yaw": -0.7},
			{"type": "republic_crate_low", "pos": [-22.0, 0.0, 2.5], "yaw": 0.3},
			{"type": "republic_crate_tall", "pos": [-34.0, 0.0, -11.0], "yaw": -0.4},
		],
		"camera_views": [
			{"name": "grand_hall_hero", "pos": [0.0, 4.6, 20.0], "look_at": [0.0, 2.4, -12.0]},
			{"name": "terrace_skyline", "pos": [12.0, 5.2, 42.0], "look_at": [-4.0, 6.0, 16.0]},
			{"name": "archives_gallery", "pos": [21.0, 4.2, 10.0], "look_at": [30.0, 2.5, -10.0]},
			{"name": "holomap_chamber", "pos": [-19.0, 3.8, 5.0], "look_at": [-28.0, 1.8, -4.0]},
		],
	}


func _add_architectural_cover_anchors() -> void:
	# Multi-zone stand-off cover anchors (~1.05 m outside colliders, clear of solid geometry)
	# 1. Enlarged Grand Hall (40x76m): 16 hero columns (X=+/-6.15, walkway Y=0.40, side aisles Y=0.0)
	for z_val in [-30.0, -21.4, -12.8, -4.2, 4.2, 12.8, 21.4, 30.0]:
		_cover_anchors.append(Vector3(-4.45, 0.40, z_val))
		_cover_anchors.append(Vector3(4.45, 0.40, z_val))
		_cover_anchors.append(Vector3(-7.85, 0.0, z_val))
		_cover_anchors.append(Vector3(7.85, 0.0, z_val))
	# Grand Hall twin Ceremonial Skybridges (v1.28.0 M3, Z=+/-13.0, Y=4.60)
	for sz_br in [-13.0, 13.0]:
		_cover_anchors.append(Vector3(-7.4, 4.60, sz_br))
		_cover_anchors.append(Vector3(7.4, 4.60, sz_br))

	# Grand Hall 8 Jedi Statues (X=+/-10.05, plinth radius 1.18, shifted to Z=+/-17.5 clear of stairs) -> north/south stand-off
	for z_val in [-17.5, -9.0, 9.0, 17.5]:
		_cover_anchors.append(Vector3(-10.05, 0.0, z_val + 1.95))
		_cover_anchors.append(Vector3(10.05, 0.0, z_val + 1.95))
		_cover_anchors.append(Vector3(-10.05, 0.0, z_val - 1.95))
		_cover_anchors.append(Vector3(10.05, 0.0, z_val - 1.95))

	# Grand Hall outer colonnade piers (X=+/-13.05) -> inward stand-off
	for z_val in [-25.5, -14.5, 14.5, 25.5]:
		_cover_anchors.append(Vector3(-11.65, 0.0, z_val))
		_cover_anchors.append(Vector3(11.65, 0.0, z_val))

	# 2. South Breach rubble flanks (clear of rubble colliders)
	for pt in [
		Vector3(-5.6, 0.0, 32.5), Vector3(5.8, 0.0, 32.1),
		Vector3(-9.8, 0.0, 31.0), Vector3(9.6, 0.0, 30.4),
		Vector3(-4.5, 0.40, 27.9), Vector3(8.4, 0.0, 25.4),
		Vector3(-5.6, 0.0, 36.8), Vector3(5.8, 0.0, 36.4),
	]:
		_cover_anchors.append(pt)

	# 3. Exterior Terrace & Processional Causeway low cover walls
	for pt in [
		Vector3(-18.5, 0.0, 45.2), Vector3(18.5, 0.0, 45.2),
		Vector3(-18.5, 0.0, 47.8), Vector3(18.5, 0.0, 47.8),
		Vector3(-5.6, -2.40, 77.2), Vector3(5.6, -2.40, 77.2),
		Vector3(-5.6, -2.40, 79.8), Vector3(5.6, -2.40, 79.8),
		Vector3(-5.6, -2.40, 85.7), Vector3(5.6, -2.40, 85.7),
		Vector3(-5.6, -2.40, 88.3), Vector3(5.6, -2.40, 88.3),
	]:
		_cover_anchors.append(pt)

	# 4. Jedi Archives (Library): central reading islands + nave colonnade piers
	for rx in [28.0, 34.4, 40.6]:
		_cover_anchors.append(Vector3(rx, 0.0, -2.25))
		_cover_anchors.append(Vector3(rx, 0.0, 2.25))
	for cx in [27.5, 35.5, 43.5]:
		_cover_anchors.append(Vector3(cx, 0.0, -4.15))
		_cover_anchors.append(Vector3(cx, 0.0, 4.15))

	# 5. High Council Chamber bridge piers & portal jambs
	for pt in [
		Vector3(-3.55, 0.80, -39.5), Vector3(3.55, 0.80, -39.5),
		Vector3(-3.55, 1.10, -43.0), Vector3(3.55, 1.10, -43.0),
		Vector3(-4.20, 1.20, -46.8), Vector3(4.20, 1.20, -46.8),
		Vector3(-5.80, 1.20, -52.0), Vector3(5.80, 1.20, -52.0),
	]:
		_cover_anchors.append(pt)

	# 6. Map Room & Dark Meditation Cloisters low partitions + north amphitheater columns
	for pt in [
		Vector3(-28.2, 0.0, 11.9), Vector3(-34.0, 0.0, 11.9),
		Vector3(-39.8, 0.0, 6.6), Vector3(-39.8, 0.0, 9.0),
		Vector3(-34.0, 0.0, 2.0), Vector3(-34.0, 0.0, 4.4),
		Vector3(-25.5, 0.0, -5.2), Vector3(-31.0, 0.0, -5.2),
		Vector3(-37.0, 0.0, -5.2), Vector3(-42.5, 0.0, -5.2),
	]:
		_cover_anchors.append(pt)

	# 7. East Training Wing (Dojo ring columns + SE Guardhouse half-walls)
	for k in 8:
		var ang := float(k) * PI * 0.25
		_cover_anchors.append(Vector3(64.0 + cos(ang) * 8.2, 0.0, sin(ang) * 8.2))
	for pt in [
		Vector3(26.5, 0.0, 23.3), Vector3(33.5, 0.0, 23.3), Vector3(45.5, 0.0, 23.3),
		Vector3(30.0, 0.0, 31.0), Vector3(37.5, 0.0, 31.0), Vector3(48.5, 0.0, 31.0),
	]:
		_cover_anchors.append(pt)

	# 8. West Sanctum & Healing Halls + NW Reflection Rotunda
	for pt in [
		Vector3(-54.0, 0.0, -8.0), Vector3(-66.0, 0.0, -8.0), Vector3(-72.0, 0.0, -8.0),
		Vector3(-54.0, 0.0, -12.0), Vector3(-66.0, 0.0, -12.0),
		Vector3(-40.0, 0.0, -26.2), Vector3(-40.0, 0.0, -36.8),
		Vector3(-34.7, 0.0, -31.5), Vector3(-45.3, 0.0, -31.5),
	]:
		_cover_anchors.append(pt)

	# 9. Black Vault (Darkened Training Chamber, Y=-6.8): colonnade pillars around dueling circle
	for pt in [
		Vector3(-62.5, -6.8, 15.5), Vector3(-62.5, -6.8, 7.0),
		Vector3(-58.5, -6.8, 14.0), Vector3(-46.0, -6.8, 15.5),
		Vector3(-46.0, -6.8, 7.0), Vector3(-46.0, -6.8, -1.5),
		Vector3(-55.5, -6.8, 0.0), Vector3(-48.0, -6.8, 0.0),
	]:
		_cover_anchors.append(pt)

	# 10. Jedi Temple Starfighter Hangar Bay & SE Access Corridor
	for pt in [
		Vector3(62.0, 0.0, 24.5), Vector3(70.5, 0.0, 24.5),
		Vector3(84.0, 0.0, -7.5), Vector3(84.0, 0.0, 7.5),
		Vector3(96.5, 0.0, -7.0), Vector3(96.5, 0.0, 7.0),
		Vector3(114.0, 0.0, -6.5), Vector3(114.0, 0.0, 6.5),
		Vector3(82.0, 4.6, 0.0), Vector3(82.0, 4.6, -12.0), Vector3(82.0, 4.6, 12.0),
	]:
		_cover_anchors.append(pt)


func _populate_jedi_hiding_spots() -> void:
	if not _jedi_hiding_spots.is_empty():
		return
	# Curated shadow sanctuary spots verified clear of shelves, baffles, columns, and training dummies.
	_jedi_hiding_spots = [
		{
			"id": "archives_damaged_west_stacks",
			"zone": "archives",
			"pos": Vector3(29.5, 0.0, 8.1),
			"ambush_dir": Vector3(0.0, 0.0, -1.0),
		},
		{
			"id": "archives_damaged_mid_stacks",
			"zone": "archives",
			"pos": Vector3(33.5, 0.0, 8.1),
			"ambush_dir": Vector3(0.0, 0.0, -1.0),
		},
		{
			"id": "archives_east_glowing_stacks",
			"zone": "archives",
			"pos": Vector3(45.2, 0.0, -7.8),
			"ambush_dir": Vector3(0.0, 0.0, 1.0),
		},
		{
			"id": "archives_north_mezzanine_alcove",
			"zone": "archives",
			"pos": Vector3(37.5, 4.6, -7.8),
			"ambush_dir": Vector3(0.0, 0.0, 1.0),
		},
		{
			"id": "black_vault_dueling_south",
			"zone": "black_vault",
			"pos": Vector3(-52.0, -6.8, 12.2),
			"ambush_dir": Vector3(0.0, 0.0, -1.0),
		},
		{
			"id": "black_vault_west_colonnade",
			"zone": "black_vault",
			"pos": Vector3(-64.5, -6.8, 3.2),
			"ambush_dir": Vector3(0.0, 0.0, 1.0),
		},
		{
			"id": "black_vault_south_alcove",
			"zone": "black_vault",
			"pos": Vector3(-55.0, -6.8, 11.5),
			"ambush_dir": Vector3(0.3, 0.0, -0.95).normalized(),
		},
		{
			"id": "map_room_dark_cloister",
			"zone": "map_room",
			"pos": Vector3(-39.8, 0.0, 10.4),
			"ambush_dir": Vector3(1.0, 0.0, 0.0),
		},
		{
			"id": "map_room_west_bypass",
			"zone": "map_room",
			"pos": Vector3(-44.8, 0.0, -2.5),
			"ambush_dir": Vector3(1.0, 0.0, 0.0),
		},
		{
			"id": "west_sanctum_shadow_gallery",
			"zone": "west_sanctum",
			"pos": Vector3(-36.0, 0.0, 29.0),
			"ambush_dir": Vector3(0.0, 0.0, -1.0),
		},
		{
			"id": "hangar_mezzanine_alcove",
			"zone": "hangar",
			"pos": Vector3(81.5, 4.6, -14.0),
			"ambush_dir": Vector3(1.0, 0.0, 0.0),
		},
		{
			"id": "hangar_north_wing_shadow",
			"zone": "hangar",
			"pos": Vector3(86.5, 0.0, -19.5),
			"ambush_dir": Vector3(0.6, 0.0, 0.8).normalized(),
		},
	]


func _validate_jedi_hiding_spots_on_navmesh() -> void:
	if _nav_region == null or not is_instance_valid(_nav_region) or not _nav_region.is_inside_tree():
		return
	if DisplayServer.get_name() == "headless":
		return
	var map_rid := _nav_region.get_navigation_map()
	if not map_rid.is_valid() or NavigationServer3D.map_get_iteration_id(map_rid) == 0:
		return
	for i in _jedi_hiding_spots.size():
		var spot: Dictionary = _jedi_hiding_spots[i]
		var orig: Vector3 = spot["pos"]
		var snapped := NavigationServer3D.map_get_closest_point(map_rid, orig)
		# Keep multi-floor elevation integrity (Black Vault Y=-6.8, Mezzanine Y=4.6).
		if absf(snapped.y - orig.y) <= 1.0 and Vector2(snapped.x - orig.x, snapped.z - orig.z).length() <= 2.2:
			spot["pos"] = snapped
			_jedi_hiding_spots[i] = spot


func _populate_high_ground_perches() -> void:
	if not _high_ground_perches.is_empty():
		return
	# Elevated vantage ledges & galleries verified clear of walls and excluded from the East LAAT Pad.
	_high_ground_perches = [
		{"id": "grand_hall_skybridge_north", "zone": "grand_hall", "pos": Vector3(0.0, 4.6, -13.0), "drop_dir": Vector3(0.0, 0.0, 1.0)},
		{"id": "grand_hall_skybridge_south", "zone": "grand_hall", "pos": Vector3(0.0, 4.6, 13.0), "drop_dir": Vector3(0.0, 0.0, -1.0)},
		{"id": "grand_hall_skybridge_nw", "zone": "grand_hall", "pos": Vector3(-7.5, 4.6, -13.0), "drop_dir": Vector3(0.35, 0.0, 0.94).normalized()},
		{"id": "grand_hall_skybridge_se", "zone": "grand_hall", "pos": Vector3(7.5, 4.6, 13.0), "drop_dir": Vector3(-0.35, 0.0, -0.94).normalized()},
		{"id": "archives_north_balcony_w", "zone": "archives", "pos": Vector3(32.8, 4.6, -8.0), "drop_dir": Vector3(0.0, 0.0, 1.0)},
		{"id": "archives_north_balcony_e", "zone": "archives", "pos": Vector3(41.5, 4.6, -7.8), "drop_dir": Vector3(0.0, 0.0, 1.0)},
		{"id": "archives_south_balcony_w", "zone": "archives", "pos": Vector3(32.8, 4.6, 8.0), "drop_dir": Vector3(0.0, 0.0, -1.0)},
		{"id": "archives_south_balcony_e", "zone": "archives", "pos": Vector3(41.5, 4.6, 7.8), "drop_dir": Vector3(0.0, 0.0, -1.0)},
		{"id": "council_north_bridge", "zone": "council", "pos": Vector3(0.0, 1.25, -44.5), "drop_dir": Vector3(0.0, 0.0, 1.0)},
		{"id": "council_dais_west", "zone": "council", "pos": Vector3(-4.2, 1.25, -48.0), "drop_dir": Vector3(0.4, 0.0, 0.9).normalized()},
		{"id": "council_dais_east", "zone": "council", "pos": Vector3(4.2, 1.25, -48.0), "drop_dir": Vector3(-0.4, 0.0, 0.9).normalized()},
		{"id": "hangar_mezzanine_center", "zone": "hangar", "pos": Vector3(82.0, 4.6, 0.0), "drop_dir": Vector3(1.0, 0.0, 0.0)},
		{"id": "hangar_mezzanine_north", "zone": "hangar", "pos": Vector3(82.0, 4.6, -12.0), "drop_dir": Vector3(1.0, 0.0, 0.0)},
		{"id": "hangar_mezzanine_south", "zone": "hangar", "pos": Vector3(82.0, 4.6, 12.0), "drop_dir": Vector3(1.0, 0.0, 0.0)},
		{"id": "black_vault_upper_landing", "zone": "black_vault", "pos": Vector3(-59.5, -3.4, 4.0), "drop_dir": Vector3(1.0, 0.0, 0.2).normalized()},
	]


func _populate_patrol_waypoints() -> void:
	if not _patrol_waypoints.is_empty():
		return
	# Multi-wing sweep routes for 501st Clone Trooper teams, explicitly including Archives & Black Vault.
	_patrol_waypoints = [
		{"zone": "grand_hall", "pos": Vector3(0.0, 0.4, 8.0)},
		{"zone": "grand_hall", "pos": Vector3(-8.5, 0.0, -6.0)},
		{"zone": "grand_hall", "pos": Vector3(8.5, 0.0, -14.0)},
		{"zone": "grand_hall", "pos": Vector3(0.0, 0.4, -26.0)},
		{"zone": "archives", "pos": Vector3(24.5, 0.0, 0.0)},
		{"zone": "archives", "pos": Vector3(31.5, 0.0, 7.6)},
		{"zone": "archives", "pos": Vector3(38.0, 0.0, -7.6)},
		{"zone": "archives", "pos": Vector3(44.0, 0.0, 2.8)},
		{"zone": "map_room", "pos": Vector3(-26.0, 0.0, -4.0)},
		{"zone": "map_room", "pos": Vector3(-34.0, 0.0, 8.5)},
		{"zone": "map_room", "pos": Vector3(-42.5, 0.0, 0.0)},
		{"zone": "black_vault", "pos": Vector3(-59.5, -3.4, 4.0)},
		{"zone": "black_vault", "pos": Vector3(-51.5, -6.8, 7.0)},
		{"zone": "black_vault", "pos": Vector3(-58.0, -6.8, 11.5)},
		{"zone": "council", "pos": Vector3(0.0, 1.2, -46.0)},
		{"zone": "east_training", "pos": Vector3(56.0, 0.0, 0.0)},
		{"zone": "east_training", "pos": Vector3(36.0, 0.0, 27.5)},
		{"zone": "west_sanctum", "pos": Vector3(-58.0, 0.0, -9.5)},
		{"zone": "west_sanctum", "pos": Vector3(-38.0, 0.0, 27.0)},
		{"zone": "hangar", "pos": Vector3(67.0, 0.0, 24.5)},
		{"zone": "hangar", "pos": Vector3(89.0, 0.0, 0.0)},
		{"zone": "hangar", "pos": Vector3(103.5, 0.0, -8.5)},
		{"zone": "hangar", "pos": Vector3(103.5, 0.0, 8.5)},
	]


# ------------------------------------------------------------------------------
# Temple Environment GLB Loading + Grounded Fallback Arena
# ------------------------------------------------------------------------------

func _build_temple_environment() -> void:
	var loaded_zones := 0
	for zone in _get_zone_glbs():
		var path: String = zone["path"]
		if ResourceLoader.exists(path):
			var packed := load(path) as PackedScene
			if packed != null:
				var inst := packed.instantiate()
				inst.name = "Zone_%s" % zone["id"]
				_environment_root.add_child(inst)
				_zone_roots[str(zone["id"])] = inst as Node3D
				_enhance_temple_pbr_materials(inst, str(zone["id"]))
				_ensure_zone_static_collisions(inst)
				var vis_end := 70.0 if _is_quest_mobile else 95.0
				var z_meshes: Array[MeshInstance3D] = []
				_collect_nodes_of_type(inst, MeshInstance3D, z_meshes)
				for zmi in z_meshes:
					var zn := String(zmi.name).to_lower()
					var is_distant_sky := zn.contains("skyline") or zn.contains("distant") or zn.contains("cityfloor") or zn.contains("traffic") or zn.contains("cloud") or zn.contains("fx_ziggurat")
					var is_macro_exterior := zn.contains("foundation") or zn.contains("ziggurat") or zn.contains("terrace") or zn.contains("megastructure") or zn.contains("skirt")
					if is_distant_sky:
						zmi.visibility_range_end = 0.0
						zmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
					elif is_macro_exterior or zn.contains("outer") or zn.contains("spire") or zn.contains("floor") or zn.contains("wall") or zn.contains("hangar"):
						zmi.visibility_range_end = 0.0
					else:
						zmi.visibility_range_end = vis_end
				loaded_zones += 1

	if loaded_zones == 0:
		_build_fallback_temple_architecture()


func _should_tag_body_wall_runnable(body: StaticBody3D) -> bool:
	var bname := String(body.name).to_lower()
	var pname := ""
	var par := body.get_parent()
	if par != null:
		pname = String(par.name).to_lower()
	var combined := bname + " " + pname
	if combined.contains("floor") or combined.contains("stair") or combined.contains("ramp") or combined.contains("rubble") or combined.contains("chair") or combined.contains("bust") or combined.contains("shelf") or combined.contains("shelves") or combined.contains("magfield") or combined.contains("windowguard") or combined.contains("laser") or combined.contains("pit") or combined.contains("catwalk") or combined.contains("terrace"):
		return false
	if combined.contains("wall") or combined.contains("pillar") or combined.contains("column") or combined.contains("architecture") or combined.contains("corridor") or combined.contains("balcon") or combined.contains("colonnade"):
		return true
	# Godot GLTF -colonly static colliders whose base name collides with a visual mesh import as @StaticBody3D@N
	# under Zone_* roots; JediController still enforces strict near-vertical normal & floor clearance checks.
	if bname.begins_with("@staticbody3d@") and pname.begins_with("zone_"):
		return true
	return false


func _ensure_zone_static_collisions(zone_root: Node) -> void:
	var existing_bodies: Array[StaticBody3D] = []
	_collect_nodes_of_type(zone_root, StaticBody3D, existing_bodies)
	if not existing_bodies.is_empty():
		for body in existing_bodies:
			body.collision_layer = 1
			body.collision_mask = 0
			if _should_tag_body_wall_runnable(body):
				if not body.is_in_group("wall_run_surface"):
					body.add_to_group("wall_run_surface")
					_wall_run_surface_count += 1
		return

	var meshes: Array[MeshInstance3D] = []
	_collect_nodes_of_type(zone_root, MeshInstance3D, meshes)
	for mi in meshes:
		if mi.mesh == null:
			continue
		var lower := mi.name.to_lower()
		# Skip distant skybox/traffic/window glow cards that are non-playable background
		if lower.contains("skyline") or lower.contains("distant") or lower.contains("traffic") or lower.contains("cloud") or lower.contains("fx_"):
			continue
		mi.create_trimesh_collision()
		for child in mi.get_children():
			if child is StaticBody3D:
				var sb := child as StaticBody3D
				sb.collision_layer = 1
				sb.collision_mask = 0
				if _should_tag_body_wall_runnable(sb):
					if not sb.is_in_group("wall_run_surface"):
						sb.add_to_group("wall_run_surface")
						_wall_run_surface_count += 1


func _collect_nodes_of_type(node: Node, target_type, out_list: Array) -> void:
	if is_instance_of(node, target_type):
		out_list.append(node)
	for child in node.get_children():
		_collect_nodes_of_type(child, target_type, out_list)


func _build_fallback_temple_architecture() -> void:
	# Clean grounded Coruscant Jedi Temple architecture used only until GLB zones arrive
	var fallback_root := Node3D.new()
	fallback_root.name = "FallbackTempleArena"
	_environment_root.add_child(fallback_root)

	var marble_mat := StandardMaterial3D.new()
	marble_mat.albedo_color = Color(0.18, 0.16, 0.15)
	marble_mat.roughness = 0.42
	marble_mat.metallic = 0.08

	var crimson_mat := StandardMaterial3D.new()
	crimson_mat.albedo_color = Color(0.28, 0.065, 0.055)
	crimson_mat.roughness = 0.55

	var bronze_mat := StandardMaterial3D.new()
	bronze_mat.albedo_color = Color(0.38, 0.30, 0.20)
	bronze_mat.roughness = 0.36
	bronze_mat.metallic = 0.72

	var dark_stone_mat := StandardMaterial3D.new()
	dark_stone_mat.albedo_color = Color(0.09, 0.10, 0.13)
	dark_stone_mat.roughness = 0.62
	dark_stone_mat.metallic = 0.12

	# Main continuous Temple floor deck across all 5 zones
	_add_static_box(fallback_root, "TempleFloor", Vector3(0.0, -0.5, -4.0), Vector3(96.0, 1.0, 112.0), marble_mat)
	# Grand Processional crimson runner
	_add_visual_box(fallback_root, "CrimsonRunner", Vector3(0.0, 0.015, 0.0), Vector3(4.8, 0.03, 52.0), crimson_mat)

	# Grand Hall colonnade pillars (24-segment fluted bronze/marble columns with plinths & angled collars)
	for side in [-1.0, 1.0]:
		for z_val in [-20.0, -12.0, -4.0, 4.0, 12.0, 20.0]:
			_add_temple_pillar(fallback_root, Vector3(side * 9.0, 0.0, z_val), bronze_mat, marble_mat)

	# Perimeter walls framing Archives (East), Map Room & Cloisters (West), Council (North)
	_add_static_box(fallback_root, "WallNorth", Vector3(0.0, 6.0, -54.0), Vector3(44.0, 12.0, 2.0), dark_stone_mat)
	_add_static_box(fallback_root, "WallEast", Vector3(46.0, 6.0, -4.0), Vector3(2.0, 12.0, 56.0), dark_stone_mat)
	_add_static_box(fallback_root, "WallWest", Vector3(-46.0, 6.0, -4.0), Vector3(2.0, 12.0, 56.0), dark_stone_mat)
	# Wing partition arches with wide doorways
	_add_static_box(fallback_root, "ArchEastSouth", Vector3(16.0, 4.5, 14.0), Vector3(1.6, 9.0, 16.0), marble_mat)
	_add_static_box(fallback_root, "ArchEastNorth", Vector3(16.0, 4.5, -18.0), Vector3(1.6, 9.0, 16.0), marble_mat)
	_add_static_box(fallback_root, "ArchWestSouth", Vector3(-16.0, 4.5, 14.0), Vector3(1.6, 9.0, 16.0), marble_mat)
	_add_static_box(fallback_root, "ArchWestNorth", Vector3(-16.0, 4.5, -18.0), Vector3(1.6, 9.0, 16.0), marble_mat)

	# Exterior Terrace low parapet & guard rails (playable vault/cover height)
	_add_static_box(fallback_root, "TerraceParapetLeft", Vector3(-14.0, 0.55, 45.0), Vector3(18.0, 1.1, 0.9), dark_stone_mat)
	_add_static_box(fallback_root, "TerraceParapetRight", Vector3(14.0, 0.55, 45.0), Vector3(18.0, 1.1, 0.9), dark_stone_mat)

	# Distant Coruscant Night Skyline towers using coruscant_windows.gdshader
	var win_mat: Material = dark_stone_mat
	if ResourceLoader.exists(WINDOWS_SHADER_PATH):
		var sm := ShaderMaterial.new()
		sm.shader = load(WINDOWS_SHADER_PATH) as Shader
		sm.set_shader_parameter("window_density", 0.46)
		sm.set_shader_parameter("emissive_power", 2.6)
		win_mat = sm

	var skyline_specs := [
		{"pos": Vector3(-75.0, 28.0, 95.0), "size": Vector3(22.0, 110.0, 22.0)},
		{"pos": Vector3(-28.0, 38.0, 115.0), "size": Vector3(26.0, 135.0, 24.0)},
		{"pos": Vector3(32.0, 34.0, 110.0), "size": Vector3(24.0, 128.0, 24.0)},
		{"pos": Vector3(82.0, 26.0, 90.0), "size": Vector3(22.0, 105.0, 22.0)},
		{"pos": Vector3(-105.0, 32.0, -40.0), "size": Vector3(28.0, 124.0, 28.0)},
		{"pos": Vector3(105.0, 36.0, -45.0), "size": Vector3(26.0, 130.0, 26.0)},
		{"pos": Vector3(0.0, 44.0, -125.0), "size": Vector3(32.0, 145.0, 28.0)},
	]
	for i in skyline_specs.size():
		var s: Dictionary = skyline_specs[i]
		_add_visual_box(fallback_root, "SkylineTower_%d" % i, s["pos"], s["size"], win_mat)


func _add_temple_pillar(parent: Node3D, base_pos: Vector3, bronze_mat: Material, marble_mat: Material) -> void:
	var pillar := StaticBody3D.new()
	pillar.name = "TemplePillar"
	pillar.position = base_pos
	pillar.collision_layer = 1
	pillar.collision_mask = 0
	parent.add_child(pillar)

	var col := CollisionShape3D.new()
	var col_shape := CylinderShape3D.new()
	col_shape.radius = 0.92
	col_shape.height = 11.0
	col.shape = col_shape
	col.position = Vector3(0.0, 5.5, 0.0)
	pillar.add_child(col)

	var plinth := MeshInstance3D.new()
	var plinth_mesh := CylinderMesh.new()
	plinth_mesh.top_radius = 0.95
	plinth_mesh.bottom_radius = 1.15
	plinth_mesh.height = 1.1
	plinth_mesh.radial_segments = 24
	plinth.mesh = plinth_mesh
	plinth.material_override = bronze_mat
	plinth.position = Vector3(0.0, 0.55, 0.0)
	pillar.add_child(plinth)

	var shaft := MeshInstance3D.new()
	var shaft_mesh := CylinderMesh.new()
	shaft_mesh.top_radius = 0.72
	shaft_mesh.bottom_radius = 0.85
	shaft_mesh.height = 9.2
	shaft_mesh.radial_segments = 24
	shaft.mesh = shaft_mesh
	shaft.material_override = marble_mat
	shaft.position = Vector3(0.0, 5.7, 0.0)
	pillar.add_child(shaft)

	var collar := MeshInstance3D.new()
	var collar_mesh := CylinderMesh.new()
	collar_mesh.top_radius = 1.05
	collar_mesh.bottom_radius = 0.82
	collar_mesh.height = 0.75
	collar_mesh.radial_segments = 24
	collar.mesh = collar_mesh
	collar.material_override = bronze_mat
	collar.position = Vector3(0.0, 2.8, 0.0)
	collar.rotation_degrees = Vector3(0.0, 0.0, 6.0)
	pillar.add_child(collar)


func _add_static_box(parent: Node3D, node_name: String, pos: Vector3, size: Vector3, mat: Material) -> void:
	var body := StaticBody3D.new()
	body.name = node_name
	body.position = pos
	body.collision_layer = 1
	body.collision_mask = 0
	parent.add_child(body)

	var col := CollisionShape3D.new()
	var shape := BoxShape3D.new()
	shape.size = size
	col.shape = shape
	body.add_child(col)

	var mi := MeshInstance3D.new()
	var mesh := BoxMesh.new()
	mesh.size = size
	mi.mesh = mesh
	mi.material_override = mat
	body.add_child(mi)


func _add_visual_box(parent: Node3D, node_name: String, pos: Vector3, size: Vector3, mat: Material) -> void:
	var mi := MeshInstance3D.new()
	mi.name = node_name
	mi.position = pos
	var mesh := BoxMesh.new()
	mesh.size = size
	mi.mesh = mesh
	mi.material_override = mat
	parent.add_child(mi)


# ------------------------------------------------------------------------------
# Hovering Republic Venator-Class Star Destroyer Skybox
# ------------------------------------------------------------------------------

func _spawn_venator_skybox() -> void:
	if not ResourceLoader.exists(VENATOR_GLB_PATH):
		return
	var packed := load(VENATOR_GLB_PATH) as PackedScene
	if packed == null:
		return
	var venator := packed.instantiate() as Node3D
	if venator == null:
		return
	venator.name = "VenatorStarDestroyer"
	_vfx_root.add_child(venator)

	if _has_venator_placement:
		venator.scale = _venator_scale
	else:
		# Fallback extent normalization when layout placement is absent
		var bounds := _compute_hierarchy_aabb(venator)
		var max_dim := maxf(bounds.size.x, maxf(bounds.size.y, bounds.size.z))
		var scale_factor := _venator_scale.x
		if max_dim > 0.01 and max_dim < 12.0:
			scale_factor = 195.0 / max_dim
		elif max_dim > 260.0:
			scale_factor = 220.0 / max_dim
		venator.scale = Vector3.ONE * scale_factor

	venator.position = _venator_base_pos
	venator.rotation_degrees = _venator_rot_deg

	# Disable shadow casting on the distant skybox capital ship for crisp GPU performance
	var meshes: Array[MeshInstance3D] = []
	_collect_nodes_of_type(venator, MeshInstance3D, meshes)
	for mi in meshes:
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF

	_venator_node = venator
	# No 240 m omni lights on the distant skybox Venator: keeps interior marble free of washout
	# while the skybox shader + directional moonlight illuminate the hull cleanly.


func _animate_venator() -> void:
	if not is_instance_valid(_venator_node):
		return
	var hover_y := sin(_holomap_time * 0.16) * 2.2
	_venator_node.position = _venator_base_pos + Vector3(0.0, hover_y, 0.0)


# ------------------------------------------------------------------------------
# Map Room Rotating Galactic Holomap (hologram_map.gdshader)
# ------------------------------------------------------------------------------

func _spawn_holomap() -> void:
	_holomap_rings.clear()
	_holomap_root = Node3D.new()
	_holomap_root.name = "GalacticHolomap"
	_holomap_root.position = _holomap_center
	_vfx_root.add_child(_holomap_root)

	var existing_holo := _environment_root.find_child("FX_MapRoom_HolomapProjection", true, false) as Node3D if _environment_root != null else null
	var orrery_path := "res://assets/environment/props/holo_orrery.glb"
	if existing_holo != null:
		# temple_map_room.glb already ships its full amphitheater holomap projection centered at the Map Room;
		# skip overlapping a second projector inside the globe (and do not rotate around world origin).
		pass
	elif ResourceLoader.exists(orrery_path):
		var packed := load(orrery_path) as PackedScene
		if packed != null:
			var orrery := packed.instantiate() as Node3D
			if orrery != null:
				orrery.name = "HoloOrrery"
				_holomap_root.add_child(orrery)
				for child in orrery.find_children("*", "Node3D", true, false):
					if child is Node3D:
						var cname := child.name.to_lower()
						if cname.contains("ring") or cname.contains("arm") or cname.contains("gimbal") or cname.contains("pivot") or cname.contains("holoprojection"):
							_holomap_rings.append(child as Node3D)
				if _holomap_rings.is_empty():
					_holomap_rings.append(orrery)
	else:
		push_warning("TempleLevel: %s missing; waiting for sculpted holo orrery GLB (no primitive torus/sphere fallback)." % orrery_path)

	# Subtle cyan holoprojector fill light (shadowless)
	var holo_light := OmniLight3D.new()
	holo_light.name = "HolomapLight"
	holo_light.light_color = Color(0.22, 0.72, 1.0)
	holo_light.light_energy = 2.4
	holo_light.omni_range = 16.0
	holo_light.shadow_enabled = false
	_holomap_root.add_child(holo_light)


func _animate_holomap(delta: float) -> void:
	if _holomap_rings.is_empty():
		return
	var speeds := [0.24, -0.17, 0.11, -0.08]
	for i in _holomap_rings.size():
		if is_instance_valid(_holomap_rings[i]):
			var spd: float = speeds[i % speeds.size()]
			_holomap_rings[i].rotate_y(spd * delta)


# ------------------------------------------------------------------------------
# PhysicsProp Spawning (GLB auto-load + automatic collision sizing)
# ------------------------------------------------------------------------------

func _spawn_physics_props() -> void:
	_astromech_nodes.clear()
	var static_types := _get_static_architectural_prop_types()
	for idx in _prop_anchors.size():
		var anc: Dictionary = _prop_anchors[idx]
		var ptype := str(anc.get("type", ""))
		if static_types.has(ptype):
			_spawn_static_architectural_prop(anc, idx)
		else:
			_spawn_single_physics_prop(anc, idx)


func _spawn_static_architectural_prop(anchor: Dictionary, idx: int) -> StaticBody3D:
	var prop_type := str(anchor.get("type", "prop"))
	var body := StaticBody3D.new()
	body.name = "Fixture_%s_%d" % [prop_type, idx]
	body.collision_layer = 1
	body.collision_mask = 0
	if COVER_PROP_TYPES.has(prop_type):
		body.add_to_group("cover_surface")
	_props_root.add_child(body)

	var visual_anchor := Node3D.new()
	visual_anchor.name = "VisualAnchor"
	body.add_child(visual_anchor)

	var glb_path := "res://assets/environment/props/%s.glb" % prop_type
	var prop_scale: Vector3 = anchor.get("scale", Vector3.ONE)
	var bounds := AABB()
	if ResourceLoader.exists(glb_path):
		var packed := load(glb_path) as PackedScene
		if packed != null:
			var inst := packed.instantiate() as Node3D
			if inst != null:
				inst.scale = prop_scale
				visual_anchor.add_child(inst)
				bounds = _compute_hierarchy_aabb(visual_anchor)
	if bounds.size.length_squared() < 0.0001:
		var fallback_size: Vector3 = PROP_FALLBACK_SIZES.get(prop_type, Vector3(1.5, 1.5, 1.5)) * prop_scale
		_attach_fallback_prop_mesh(visual_anchor, prop_type, fallback_size)
		bounds = AABB(Vector3(-fallback_size.x * 0.5, 0.0, -fallback_size.z * 0.5), fallback_size)

	var y_off := -bounds.position.y
	if absf(y_off) > 0.001:
		visual_anchor.position.y += y_off
		bounds.position.y = 0.0

	var cs := CollisionShape3D.new()
	cs.name = "CollisionShape3D"
	var box := BoxShape3D.new()
	box.size = Vector3(maxf(0.4, bounds.size.x), maxf(0.4, bounds.size.y), maxf(0.4, bounds.size.z))
	cs.shape = box
	cs.position = bounds.get_center()
	body.add_child(cs)

	var spawn_pos: Vector3 = anchor["pos"]
	body.global_position = spawn_pos
	body.rotation.y = float(anchor.get("yaw", 0.0))
	if COVER_PROP_TYPES.has(prop_type):
		var basis_y := Basis(Vector3.UP, body.rotation.y)
		var sx := maxf(1.2, box.size.x * 0.5 + 0.6)
		var sz := maxf(1.2, box.size.z * 0.5 + 0.6)
		for local_off in [Vector3(sx, 0.0, 0.0), Vector3(-sx, 0.0, 0.0), Vector3(0.0, 0.0, sz), Vector3(0.0, 0.0, -sz)]:
			_cover_anchors.append(spawn_pos + basis_y * local_off)
	return body


func _spawn_single_physics_prop(anchor: Dictionary, idx: int, name_prefix: String = "Prop") -> RigidBody3D:
	var prop_type: String = str(anchor["type"])
	var prop_node: RigidBody3D
	if _prop_scene != null:
		prop_node = _prop_scene.instantiate() as RigidBody3D
	else:
		prop_node = RigidBody3D.new()
		prop_node.collision_layer = 4
		prop_node.collision_mask = 7

	prop_node.name = "%s_%s_%d" % [name_prefix, prop_type, idx]
	prop_node.mass = float(anchor.get("mass", PROP_MASS_TABLE.get(prop_type, 20.0)))
	if "prop_type" in prop_node:
		prop_node.set("prop_type", prop_type)
	if "prop_id" in prop_node:
		prop_node.set("prop_id", prop_type)
	if prop_type == "explosive_power_cell":
		if "is_explosive" in prop_node:
			prop_node.set("is_explosive", true)
		if "prop_max_hp" in prop_node:
			prop_node.set("prop_max_hp", 36.0)
		if "prop_hp" in prop_node:
			prop_node.set("prop_hp", 36.0)
		if not prop_node.is_in_group("explosive_power_cell"):
			prop_node.add_to_group("explosive_power_cell")
		if name_prefix == "Prop":
			_layout_power_cell_count += 1
	if prop_type == "clone_field_barricade":
		if not prop_node.is_in_group("clone_field_barricade"):
			prop_node.add_to_group("clone_field_barricade")
		_tactical_barricade_count += 1
	prop_node.can_sleep = true
	if not prop_node.is_in_group("physics_prop"):
		prop_node.add_to_group("physics_prop")
	if not prop_node.is_in_group("physics_props"):
		prop_node.add_to_group("physics_props")
	if COVER_PROP_TYPES.has(prop_type) and not prop_node.is_in_group("cover_surface"):
		prop_node.add_to_group("cover_surface")
	_props_root.add_child(prop_node)

	var visual_anchor := prop_node.get_node_or_null("VisualAnchor") as Node3D
	if visual_anchor == null:
		visual_anchor = Node3D.new()
		visual_anchor.name = "VisualAnchor"
		prop_node.add_child(visual_anchor)

	var glb_path := "res://assets/environment/props/%s.glb" % prop_type
	var prop_scale: Vector3 = anchor.get("scale", Vector3.ONE)
	var bounds := AABB()

	if ResourceLoader.exists(glb_path):
		var packed := load(glb_path) as PackedScene
		if packed != null:
			var mesh_scene := packed.instantiate() as Node3D
			if mesh_scene != null:
				mesh_scene.scale = prop_scale
				visual_anchor.add_child(mesh_scene)
				bounds = _compute_hierarchy_aabb(visual_anchor)

	if bounds.size.length_squared() < 0.0001:
		var fallback_size: Vector3 = PROP_FALLBACK_SIZES.get(prop_type, Vector3(0.95, 0.85, 0.95)) * prop_scale
		_attach_fallback_prop_mesh(visual_anchor, prop_type, fallback_size)
		bounds = AABB(Vector3(-fallback_size.x * 0.5, 0.0, -fallback_size.z * 0.5), fallback_size)

	# Shift visual so its bottom rests cleanly at local Y = 0
	var y_offset := -bounds.position.y
	if absf(y_offset) > 0.001:
		visual_anchor.position.y += y_offset
		bounds.position.y = 0.0

	var col_shape_node := prop_node.get_node_or_null("CollisionShape3D") as CollisionShape3D
	if col_shape_node == null:
		col_shape_node = CollisionShape3D.new()
		col_shape_node.name = "CollisionShape3D"
		prop_node.add_child(col_shape_node)
	var box := BoxShape3D.new()
	box.size = Vector3(
		maxf(0.28, bounds.size.x),
		maxf(0.22, bounds.size.y),
		maxf(0.28, bounds.size.z)
	)
	col_shape_node.shape = box
	col_shape_node.position = bounds.get_center()
	if "cover_height" in prop_node:
		prop_node.set("cover_height", box.size.y)

	var spawn_pos: Vector3 = anchor["pos"]
	var spawn_lift := 0.005 if prop_type == "clone_field_barricade" else 0.03
	prop_node.global_position = spawn_pos + Vector3(0.0, spawn_lift, 0.0)
	prop_node.rotation.y = float(anchor.get("yaw", 0.0))
	if prop_type.begins_with("astromech_r2"):
		_astromech_nodes.append(prop_node)
		if prop_node is PhysicsProp:
			var r2_ai := TempleAstromechScript.new() as Node
			r2_ai.name = "TempleAstromechAI"
			prop_node.add_child(r2_ai)
			_v1310_living_astromechs.append(r2_ai)

	if COVER_PROP_TYPES.has(prop_type):
		var yaw_rad := float(anchor.get("yaw", 0.0))
		var basis_y := Basis(Vector3.UP, yaw_rad)
		var standoff_x := maxf(1.15, box.size.x * 0.5 + 0.58)
		var standoff_z := maxf(1.15, box.size.z * 0.5 + 0.58)
		var prop_ref: WeakRef = weakref(prop_node)
		for local_off in [
			Vector3(standoff_x, 0.0, 0.0),
			Vector3(-standoff_x, 0.0, 0.0),
			Vector3(0.0, 0.0, standoff_z),
			Vector3(0.0, 0.0, -standoff_z),
		]:
			var world_off: Vector3 = basis_y * (local_off as Vector3)
			_dynamic_cover_anchors.append({
				"pos": spawn_pos + world_off,
				"prop_ref": prop_ref,
				"origin_pos": prop_node.global_position,
				"normal": world_off.normalized(),
			})
	return prop_node


func _spawn_hangar_ships() -> void:
	if _hangar_ships.is_empty():
		return
	var ships_root := _get_or_create_node("HangarShipsRoot", Node3D, _props_root) as Node3D
	for idx in _hangar_ships.size():
		var entry: Dictionary = _hangar_ships[idx]
		var ship_id := str(entry.get("id", "hangar_ship_%d" % idx))
		var model_id := str(entry.get("model", "eta2_obiwan"))
		var ship_body := StaticBody3D.new()
		ship_body.name = ship_id
		ship_body.collision_layer = 1
		ship_body.collision_mask = 0
		ship_body.set_meta("ship_model", model_id)
		ship_body.set_meta("ship_name", str(entry.get("name", model_id)))
		ship_body.add_to_group("hangar_ship")
		ship_body.add_to_group("cover_surface")
		ships_root.add_child(ship_body)

		var visual_anchor := Node3D.new()
		visual_anchor.name = "VisualAnchor"
		ship_body.add_child(visual_anchor)

		var glb_path := "res://assets/environment/props/%s.glb" % model_id
		var bounds := AABB()
		if ResourceLoader.exists(glb_path):
			var packed := load(glb_path) as PackedScene
			if packed != null:
				var mesh_inst := packed.instantiate() as Node3D
				if mesh_inst != null:
					visual_anchor.add_child(mesh_inst)
					bounds = _compute_hierarchy_aabb(visual_anchor)

		if bounds.size.length_squared() < 0.001:
			var fallback_sz := Vector3(4.67, 2.09, 5.47)
			bounds = AABB(Vector3(-fallback_sz.x * 0.5, 0.0, -fallback_sz.z * 0.5), fallback_sz)

		if absf(bounds.position.y) > 0.001:
			visual_anchor.position.y -= bounds.position.y
			bounds.position.y = 0.0

		var b_center := bounds.get_center()
		var fuse_col := CollisionShape3D.new()
		fuse_col.name = "FuselageCollision"
		var fuse_box := BoxShape3D.new()
		fuse_box.size = Vector3(bounds.size.x * 0.42, maxf(0.85, bounds.size.y * 0.92), bounds.size.z * 0.92)
		fuse_col.shape = fuse_box
		fuse_col.position = Vector3(b_center.x, bounds.size.y * 0.48, b_center.z)
		ship_body.add_child(fuse_col)

		var wing_col := CollisionShape3D.new()
		wing_col.name = "WingDeckCollision"
		var wing_box := BoxShape3D.new()
		wing_box.size = Vector3(bounds.size.x * 0.94, maxf(0.65, bounds.size.y * 0.46), bounds.size.z * 0.56)
		wing_col.shape = wing_box
		wing_col.position = Vector3(b_center.x, bounds.size.y * 0.52, b_center.z)
		ship_body.add_child(wing_col)

		var spawn_pos: Vector3 = entry.get("pos", Vector3(108.5, 0.0, 0.0))
		var yaw_rad := float(entry.get("yaw", 0.0))
		ship_body.global_position = spawn_pos
		ship_body.rotation.y = yaw_rad

		var basis_y := Basis(Vector3.UP, yaw_rad)
		var standoff_x := maxf(2.4, bounds.size.x * 0.5 + 0.72)
		var standoff_z := maxf(2.8, bounds.size.z * 0.5 + 0.72)
		for local_off in [
			Vector3(standoff_x, 0.0, 0.0),
			Vector3(-standoff_x, 0.0, 0.0),
			Vector3(0.0, 0.0, standoff_z),
			Vector3(0.0, 0.0, -standoff_z),
		]:
			_cover_anchors.append(spawn_pos + basis_y * local_off)


func _attach_fallback_prop_mesh(parent: Node3D, prop_type: String, size: Vector3) -> void:
	var mat := StandardMaterial3D.new()
	mat.roughness = 0.45
	mat.metallic = 0.35
	if prop_type.contains("crate"):
		mat.albedo_color = Color(0.26, 0.29, 0.35)
	elif prop_type.contains("pillar") or prop_type.contains("statue") or prop_type.contains("bust"):
		mat.albedo_color = Color(0.36, 0.31, 0.25)
	elif prop_type.contains("r2"):
		mat.albedo_color = Color(0.75, 0.78, 0.84)
	else:
		mat.albedo_color = Color(0.32, 0.24, 0.19)

	var mi := MeshInstance3D.new()
	if prop_type == "broken_pillar_drum" or prop_type.begins_with("astromech_r2"):
		var cyl := CylinderMesh.new()
		cyl.top_radius = minf(size.x, size.z) * 0.48
		cyl.bottom_radius = minf(size.x, size.z) * 0.5
		cyl.height = size.y
		cyl.radial_segments = 24
		mi.mesh = cyl
	else:
		var box := BoxMesh.new()
		box.size = size
		mi.mesh = box
	mi.position = Vector3(0.0, size.y * 0.5, 0.0)
	mi.material_override = mat
	parent.add_child(mi)


func _compute_hierarchy_aabb(root: Node3D) -> AABB:
	var has_bounds := false
	var combined := AABB()
	var meshes: Array[MeshInstance3D] = []
	_collect_nodes_of_type(root, MeshInstance3D, meshes)
	var inv_root := root.global_transform.affine_inverse()
	for mi in meshes:
		if mi.mesh == null:
			continue
		var local_aabb := mi.mesh.get_aabb()
		var rel_xform := inv_root * mi.global_transform
		var xformed := _transform_aabb(local_aabb, rel_xform)
		if not has_bounds:
			combined = xformed
			has_bounds = true
		else:
			combined = combined.merge(xformed)
	return combined


func _transform_aabb(aabb: AABB, xform: Transform3D) -> AABB:
	var corners := [
		Vector3(aabb.position.x, aabb.position.y, aabb.position.z),
		Vector3(aabb.end.x, aabb.position.y, aabb.position.z),
		Vector3(aabb.position.x, aabb.end.y, aabb.position.z),
		Vector3(aabb.end.x, aabb.end.y, aabb.position.z),
		Vector3(aabb.position.x, aabb.position.y, aabb.end.z),
		Vector3(aabb.end.x, aabb.position.y, aabb.end.z),
		Vector3(aabb.position.x, aabb.end.y, aabb.end.z),
		Vector3(aabb.end.x, aabb.end.y, aabb.end.z),
	]
	var out := AABB(xform * corners[0], Vector3.ZERO)
	for i in range(1, corners.size()):
		out = out.expand(xform * corners[i])
	return out


# ------------------------------------------------------------------------------
# Fire Emitters (Capped Dynamic Lights)
# ------------------------------------------------------------------------------

func _spawn_fire_emitters() -> void:
	_fire_lights.clear()
	if GameConfig.is_sandbox_mode():
		return
	var max_lights := MAX_FIRE_LIGHTS_QUEST3 if _is_quest_mobile else MAX_FIRE_LIGHTS
	var lights_used := 0
	var fire_audio_positions: Array[Vector3] = []
	for i in _fire_emitters.size():
		var spec: Dictionary = _fire_emitters[i]
		var cast_light := lights_used < max_lights
		if cast_light:
			lights_used += 1
		var is_exterior := str(spec.get("zone", "grand_hall")) == "terrace_skyline"
		var fire_node: Node3D = VfxManager.create_fire_node(
			spec["pos"],
			float(spec.get("scale", 1.0)),
			cast_light,
			bool(spec.get("smoke", true)),
			float(spec.get("radius", 1.0)),
			is_exterior
		)
		fire_node.name = "TempleFire_%d" % i
		fire_node.add_to_group("temple_fire")
		_vfx_root.add_child(fire_node)
		# Attach up to 4 well-spaced 3D spatial fire audio emitters so walking near roaring blazes feels alive!
		if fire_audio_positions.size() < 4:
			var fp: Vector3 = spec["pos"]
			var too_close := false
			for prev_fp in fire_audio_positions:
				if prev_fp.distance_to(fp) < 14.0:
					too_close = true
					break
			if not too_close:
				var f_audio := AudioManager.create_looping_player_3d("fire_crackle", fire_node, -7.5, 4.5, 22.0)
				if f_audio != null:
					f_audio.play()
					fire_audio_positions.append(fp)
		var fl := fire_node.get_node_or_null("FireLight") as OmniLight3D
		if fl != null:
			_fire_lights.append({
				"light": fl,
				"base_energy": fl.light_energy,
				"phase": float(i) * 1.93,
				"speed": 6.5 + fmod(float(i) * 1.37, 2.8),
			})


func _animate_fires() -> void:
	if _fire_lights.is_empty():
		return
	var t := _holomap_time
	for entry in _fire_lights:
		var fl_raw: Variant = entry["light"]
		if not is_instance_valid(fl_raw):
			continue
		var fl := fl_raw as OmniLight3D
		if fl == null:
			continue
		var ph := float(entry["phase"])
		var spd := float(entry["speed"])
		var base := float(entry["base_energy"])
		var wave := 1.0 + 0.14 * sin(t * spd + ph) + 0.08 * sin(t * spd * 2.13 + ph * 0.7) + 0.05 * cos(t * spd * 3.41 + ph * 1.3)
		fl.light_energy = maxf(0.4, base * wave)


func _spawn_fallen_battlefield_casualties() -> void:
	var old_root := get_node_or_null("FallenCasualties")
	if old_root != null:
		remove_child(old_root)
		old_root.queue_free()
	var container := Node3D.new()
	container.name = "FallenCasualties"
	add_child(container)
	if GameConfig.is_sandbox_mode():
		return

	var headless := DisplayServer.get_name() == "headless"
	var specs := _fallen_casualties
	if specs.is_empty():
		specs = [
			{"id": "fallen_trooper_01", "team": "trooper", "pos": [-2.6, 0.40, 34.2], "yaw_deg": 42.0, "skin": "standard_501st"},
			{"id": "fallen_trooper_02", "team": "trooper", "pos": [3.4, 0.40, 31.6], "yaw_deg": -128.0, "skin": "appo"},
			{"id": "fallen_trooper_03", "team": "trooper", "pos": [7.2, 0.00, 30.2], "yaw_deg": 96.0, "skin": "dogma"},
			{"id": "fallen_jedi_01", "team": "jedi", "pos": [1.8, 0.40, 28.6], "yaw_deg": 162.0, "body": "male", "head": "mh_male_elder", "hair": "long_master", "hair_color_index": 5, "wear_robe": true, "hilt": "master"},
			{"id": "fallen_jedi_02", "team": "jedi", "pos": [-7.4, 0.00, 27.8], "yaw_deg": -64.0, "body": "female", "head": "mh_female_caucasian", "hair": "braid_guardian", "hair_color_index": 2, "wear_robe": false, "hilt": "consular"},
			{"id": "fallen_jedi_03", "team": "jedi", "pos": [-2.1, 0.40, 21.8], "yaw_deg": 18.0, "body": "armored", "head": "mh_male_young", "hair": "short_knight", "hair_color_index": 1, "wear_robe": true, "hilt": "guardian"},
		]

	for i in specs.size():
		var spec: Dictionary = specs[i]
		var cid := str(spec.get("id", "fallen_%d" % i))
		var team := str(spec.get("team", "trooper"))
		var marker := Node3D.new()
		marker.name = cid
		marker.position = _parse_vec3(spec.get("pos", [0.0, 0.0, 30.0]))
		marker.rotation.y = deg_to_rad(float(spec.get("yaw_deg", 0.0)))
		marker.set_meta("casualty_team", team)
		marker.set_meta("casualty_id", cid)
		container.add_child(marker)
		if headless:
			continue

		if team == "trooper":
			var skin_entry := GameConfig.get_clone_skin_entry(str(spec.get("skin", "standard_501st")))
			var glb_path := str(skin_entry.get("glb_path", "res://assets/characters/clone_501st.glb"))
			if not ResourceLoader.exists(glb_path):
				glb_path = "res://assets/characters/clone_501st.glb"
			var packed := load(glb_path) as PackedScene if ResourceLoader.exists(glb_path) else null
			if packed != null:
				var body := packed.instantiate() as Node3D
				if body != null:
					body.name = "Body"
					marker.add_child(body)
					TrooperController.apply_skin_textures_to(body, skin_entry)
					_pose_static_death_frame(body, "res://assets/animations/trooper_anim_lib.glb", "trooper_death")
			var blaster_path := "res://assets/weapons/dc15s_blaster.glb"
			if ResourceLoader.exists(blaster_path):
				var bp := (load(blaster_path) as PackedScene).instantiate() as Node3D
				if bp != null:
					bp.name = "DroppedBlaster"
					bp.position = Vector3(0.58, 0.05, 0.28)
					bp.rotation_degrees = Vector3(8.0, 38.0, 86.0)
					marker.add_child(bp)
		else:
			var app := JediAppearance.new()
			app.name = "Appearance"
			app.show_lightsaber = false
			marker.add_child(app)
			var wear_robe := bool(spec.get("wear_robe", true))
			var prof := GameConfig.sanitize_jedi_profile({
				"body": str(spec.get("body", "male")),
				"head": str(spec.get("head", "human_male_a")),
				"hair": str(spec.get("hair", "default")),
				"hair_color_index": int(spec.get("hair_color_index", 1)),
				"wear_robe": wear_robe,
				"hood": "down" if wear_robe else "none",
				"hilt": str(spec.get("hilt", "guardian")),
				"blade_color": str(spec.get("blade_color", "blue")),
			})
			app.apply_profile(prof)
			if app.body_root != null:
				_pose_static_death_frame(app.body_root, "res://assets/animations/jedi_anim_lib.glb", "jedi_death")
			var hilt_path := app.get_hilt_scene_path()
			if not hilt_path.is_empty() and ResourceLoader.exists(hilt_path):
				var hp := (load(hilt_path) as PackedScene).instantiate() as Node3D
				if hp != null:
					hp.name = "DroppedHilt"
					hp.position = Vector3(-0.52, 0.03, 0.36)
					hp.rotation_degrees = Vector3(88.0, 24.0, 12.0)
					marker.add_child(hp)

		for col_node in marker.find_children("*", "CollisionObject3D", true, false):
			col_node.queue_free()
		marker.process_mode = Node.PROCESS_MODE_DISABLED


func _pose_static_death_frame(model_root: Node3D, anim_lib_path: String, clip_name: String) -> void:
	if not ResourceLoader.exists(anim_lib_path):
		return
	var lib_scene := load(anim_lib_path) as PackedScene
	if lib_scene == null:
		return
	var lib_inst := lib_scene.instantiate()
	var src_ap := lib_inst.find_child("*", true, false) as AnimationPlayer
	if src_ap == null:
		for ch in lib_inst.find_children("*", "AnimationPlayer", true, false):
			src_ap = ch as AnimationPlayer
			break
	if src_ap == null:
		lib_inst.free()
		return
	var chosen := ""
	for aname in src_ap.get_animation_list():
		var s := String(aname)
		if s == clip_name or s.ends_with("/" + clip_name) or s.contains(clip_name):
			chosen = s
			break
	if chosen.is_empty():
		lib_inst.free()
		return
	var anim := src_ap.get_animation(chosen)
	if anim == null:
		lib_inst.free()
		return
	var skel: Skeleton3D = null
	for ch in model_root.find_children("*", "Skeleton3D", true, false):
		skel = ch as Skeleton3D
		break
	if skel == null:
		lib_inst.free()
		return
	var prefix := str(model_root.get_path_to(skel))
	var anim_dup := anim.duplicate(true) as Animation
	lib_inst.free()
	var i := anim_dup.get_track_count() - 1
	while i >= 0:
		var ttype := anim_dup.track_get_type(i)
		var path: NodePath = anim_dup.track_get_path(i)
		var is_bone_track := (ttype == Animation.TYPE_POSITION_3D or ttype == Animation.TYPE_ROTATION_3D or ttype == Animation.TYPE_SCALE_3D) and path.get_subname_count() > 0
		if not is_bone_track:
			anim_dup.remove_track(i)
			i -= 1
			continue
		var bone := String(path.get_subname(path.get_subname_count() - 1))
		if skel.find_bone(bone) == -1:
			anim_dup.remove_track(i)
		else:
			anim_dup.track_set_path(i, NodePath("%s:%s" % [prefix, bone]))
		i -= 1
	var ap := AnimationPlayer.new()
	ap.name = "DeathPosePlayer"
	model_root.add_child(ap)
	var alib := AnimationLibrary.new()
	alib.add_animation(clip_name, anim_dup)
	ap.add_animation_library("", alib)
	ap.root_node = NodePath("..")
	ap.play(clip_name, 0.0)
	ap.seek(maxf(0.0, anim_dup.length - 0.02), true)
	ap.advance(0.0)
	ap.pause()


func _spawn_sparking_cables() -> void:
	_sparking_cables.clear()
	var old_root := _vfx_root.get_node_or_null("SparkingCables")
	if old_root != null:
		old_root.queue_free()
	var specs := _sparking_cable_specs
	if specs.is_empty():
		specs = [
			{"id": "cable_training_main", "pos": Vector3(-46.2, -4.35, 8.4), "dir": Vector3(0.0, -1.0, 0.0), "range": 11.5, "peak_energy": 6.8},
		]
	var container := Node3D.new()
	container.name = "SparkingCables"
	_vfx_root.add_child(container)

	var core_mat := StandardMaterial3D.new()
	core_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	core_mat.albedo_color = Color(0.84, 0.96, 1.0)
	core_mat.emission_enabled = true
	core_mat.emission = Color(0.60, 0.88, 1.0)
	core_mat.emission_energy_multiplier = 9.0
	var core_mesh := SphereMesh.new()
	core_mesh.radius = 0.075
	core_mesh.height = 0.15
	core_mesh.radial_segments = 16
	core_mesh.rings = 8
	core_mesh.material = core_mat

	var headless := DisplayServer.get_name() == "headless"
	for i in specs.size():
		var spec: Dictionary = specs[i]
		var cable_node := Node3D.new()
		cable_node.name = "BrokenCable_%s" % str(spec.get("id", str(i)))
		cable_node.position = spec["pos"]
		container.add_child(cable_node)

		var arc_light := OmniLight3D.new()
		arc_light.name = "ArcLight"
		arc_light.light_color = Color(0.60, 0.86, 1.0)
		arc_light.omni_range = float(spec.get("range", 11.5))
		arc_light.omni_attenuation = 1.45
		arc_light.light_volumetric_fog_energy = 2.6
		arc_light.light_specular = 0.85
		arc_light.shadow_enabled = false
		arc_light.light_energy = 0.0
		arc_light.visible = false
		cable_node.add_child(arc_light)

		var arc_core := MeshInstance3D.new()
		arc_core.name = "ArcCore"
		arc_core.mesh = core_mesh
		arc_core.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		arc_core.visible = false
		cable_node.add_child(arc_core)

		var shower: GPUParticles3D = null
		if not headless:
			shower = GPUParticles3D.new()
			shower.name = "SparkShower"
			shower.one_shot = true
			shower.explosiveness = 0.86
			shower.emitting = false
			shower.amount = 10 if _is_quest_mobile else 22
			shower.lifetime = 0.72
			shower.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			var pm := ParticleProcessMaterial.new()
			var d_vec: Vector3 = spec.get("dir", Vector3.DOWN)
			pm.direction = d_vec.normalized() if d_vec.length_squared() > 0.001 else Vector3.DOWN
			pm.spread = 52.0
			pm.initial_velocity_min = 1.6
			pm.initial_velocity_max = 4.8
			pm.gravity = Vector3(0.0, -11.5, 0.0)
			pm.damping_min = 0.6
			pm.damping_max = 1.8
			pm.scale_min = 0.045
			pm.scale_max = 0.115
			var grad := Gradient.new()
			grad.set_color(0, Color(0.86, 0.96, 1.0, 1.0))
			grad.add_point(0.28, Color(1.0, 0.74, 0.30, 0.95))
			grad.set_color(grad.get_point_count() - 1, Color(0.95, 0.38, 0.12, 0.0))
			var gtex := GradientTexture1D.new()
			gtex.gradient = grad
			pm.color_ramp = gtex
			shower.process_material = pm
			var quad := QuadMesh.new()
			quad.size = Vector2(0.09, 0.09)
			if ResourceLoader.exists(SPARK_SHADER_PATH):
				var sm := ShaderMaterial.new()
				sm.shader = load(SPARK_SHADER_PATH) as Shader
				sm.set_shader_parameter("core_intensity", 7.2)
				sm.set_shader_parameter("halo_softness", 2.4)
				quad.material = sm
			shower.draw_pass_1 = quad
			cable_node.add_child(shower)

		_sparking_cables.append({
			"node": cable_node,
			"light": arc_light,
			"core": arc_core,
			"shower": shower,
			"peak_energy": float(spec.get("peak_energy", 6.8)),
			"state": "dark",
			"timer": _rng.randf_range(0.6, 2.8),
			"phase": float(i) * 3.17,
		})


func set_sparking_cables_override(mode: String) -> void:
	_sparking_cables_override = mode
	for entry in _sparking_cables:
		var al_raw: Variant = entry["light"]
		var ac_raw: Variant = entry["core"]
		var sh_raw: Variant = entry["shower"]
		if not is_instance_valid(al_raw) or not is_instance_valid(ac_raw):
			continue
		var arc_light := al_raw as OmniLight3D
		var arc_core := ac_raw as MeshInstance3D
		var shower: GPUParticles3D = sh_raw as GPUParticles3D if is_instance_valid(sh_raw) else null
		if arc_light == null or arc_core == null:
			continue
		if mode == "off":
			arc_light.light_energy = 0.0
			arc_light.visible = false
			arc_core.visible = false
			entry["state"] = "dark"
		elif mode == "spark":
			arc_light.visible = true
			arc_light.light_energy = float(entry["peak_energy"])
			arc_core.visible = true
			if shower != null and is_instance_valid(shower):
				shower.restart()
				shower.emitting = true
			entry["state"] = "burst"


func _animate_sparking_cables(delta: float) -> void:
	if _sparking_cables.is_empty():
		return
	if _sparking_cables_override == "off":
		return
	if _sparking_cables_override == "spark":
		for entry in _sparking_cables:
			var al_raw: Variant = entry["light"]
			var ac_raw: Variant = entry["core"]
			var sh_raw: Variant = entry["shower"]
			if is_instance_valid(al_raw):
				var arc_light := al_raw as OmniLight3D
				if arc_light != null:
					arc_light.visible = true
					arc_light.light_energy = float(entry["peak_energy"])
			if is_instance_valid(ac_raw):
				var arc_core := ac_raw as MeshInstance3D
				if arc_core != null:
					arc_core.visible = true
			if is_instance_valid(sh_raw):
				var shower := sh_raw as GPUParticles3D
				if shower != null and not shower.emitting:
					shower.restart()
					shower.emitting = true
		return

	var cam := get_viewport().get_camera_3d() if get_viewport() != null else null
	var headless := DisplayServer.get_name() == "headless"
	var t := _holomap_time
	for entry in _sparking_cables:
		var al_raw: Variant = entry["light"]
		var ac_raw: Variant = entry["core"]
		var sh_raw: Variant = entry["shower"]
		var cn_raw: Variant = entry["node"]
		if not is_instance_valid(al_raw) or not is_instance_valid(ac_raw) or not is_instance_valid(cn_raw):
			continue
		var arc_light := al_raw as OmniLight3D
		var arc_core := ac_raw as MeshInstance3D
		var shower: GPUParticles3D = sh_raw as GPUParticles3D if is_instance_valid(sh_raw) else null
		var cable_node := cn_raw as Node3D
		if arc_light == null or arc_core == null or cable_node == null:
			continue
		var timer := float(entry["timer"]) - delta
		if str(entry["state"]) == "dark":
			if timer <= 0.0:
				entry["state"] = "burst"
				entry["timer"] = _rng.randf_range(0.14, 0.48)
				arc_light.visible = true
				arc_core.visible = true
				if shower != null and is_instance_valid(shower):
					shower.restart()
					shower.emitting = true
				if not headless and cam != null and cam.global_position.distance_squared_to(cable_node.global_position) <= 28.0 * 28.0:
					AudioManager.play_3d("cable_spark", cable_node.global_position, -6.5)
			else:
				entry["timer"] = timer
		else:
			if timer <= 0.0:
				entry["state"] = "dark"
				entry["timer"] = _rng.randf_range(0.22, 0.55) if _rng.randf() < 0.35 else _rng.randf_range(1.4, 4.8)
				arc_light.light_energy = 0.0
				arc_light.visible = false
				arc_core.visible = false
			else:
				entry["timer"] = timer
				var ph := float(entry["phase"])
				var peak := float(entry["peak_energy"])
				var jag := 0.70 + 0.30 * sin(t * 175.0 + ph) + 0.22 * cos(t * 265.0 + ph * 1.9)
				var gain := clampf(jag, 0.25, 1.15)
				arc_light.visible = true
				arc_light.light_energy = peak * gain
				arc_core.visible = gain > 0.38


# ------------------------------------------------------------------------------
# Photorealism Pass: PBR Calibration, Static ReflectionProbes, Ash & Vignette
# ------------------------------------------------------------------------------

func _enhance_temple_pbr_materials(zone_root: Node, zone_id: String) -> void:
	var meshes: Array[MeshInstance3D] = []
	_collect_nodes_of_type(zone_root, MeshInstance3D, meshes)
	for mi in meshes:
		if mi.mesh == null:
			continue
		var mname := String(mi.name).to_lower()
		for s in mi.mesh.get_surface_count():
			var base := mi.mesh.surface_get_material(s) as StandardMaterial3D
			if base == null:
				continue
			var label := (mname + " " + base.resource_name).to_lower()
			if label.contains("coruscanttower") and ResourceLoader.exists(SKYLINE_TOWER_SHADER_PATH):
				var is_city_floor := mname.contains("cityfloor")
				var t_mat := _get_skyline_tower_shader_mat(is_city_floor)
				if t_mat != null:
					mi.set_surface_override_material(s, t_mat)
					mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
					continue
			if mname.contains("magfield"):
				var mf := StandardMaterial3D.new()
				mf.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
				mf.cull_mode = BaseMaterial3D.CULL_DISABLED
				mf.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
				mf.albedo_color = Color(0.14, 0.60, 1.0, 0.08)
				mf.emission_enabled = true
				mf.emission = Color(0.18, 0.76, 1.0)
				mf.emission_energy_multiplier = 0.65
				mf.disable_fog = true
				mi.set_surface_override_material(s, mf)
				mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
				continue
			if label.contains("fountainwater") and ResourceLoader.exists(TEMPLE_WATER_SHADER_PATH):
				var is_cascade := label.contains("cascade")
				var w_mat := _get_temple_water_shader_mat(is_cascade)
				if w_mat != null:
					mi.set_surface_override_material(s, w_mat)
					mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
					continue
			var needs_dup := false
			var dup: StandardMaterial3D = null

			var is_floor := label.contains("floor") or label.contains("marble") or label.contains("terrace") or label.contains("stone") or label.contains("slab") or label.contains("tile")
			var is_metal := label.contains("bronze") or label.contains("metal") or label.contains("gold") or label.contains("brass") or label.contains("statue") or label.contains("collar")
			var is_fixture := label.contains("lamp") or label.contains("lantern") or label.contains("sconce") or label.contains("window") or label.contains("light")

			if is_floor and (base.roughness < 0.36 or (zone_id == "council_chamber" and base.roughness < 0.44)):
				needs_dup = true
			if is_metal and (base.roughness < 0.24 or base.roughness > 0.48 or base.metallic_specular < 0.58):
				needs_dup = true
			if is_fixture and base.emission_enabled and base.emission_energy_multiplier > 3.2:
				needs_dup = true
			if zone_id == "council_chamber" and base.emission_enabled and (label.contains("debris") or label.contains("ember") or label.contains("speck") or label.contains("spark") or label.contains("floor")):
				if base.emission_energy_multiplier > 1.8:
					needs_dup = true
			if needs_dup:
				var pkey := "%d|%s|%d|%d|%d" % [base.get_instance_id(), zone_id, int(is_floor), int(is_metal), int(is_fixture)]
				if _pbr_mat_cache.has(pkey):
					dup = _pbr_mat_cache[pkey] as StandardMaterial3D
				else:
					dup = base.duplicate() as StandardMaterial3D
					if is_floor and (base.roughness < 0.36 or (zone_id == "council_chamber" and base.roughness < 0.44)):
						if zone_id == "council_chamber":
							dup.roughness = clampf(maxf(base.roughness, 0.48), 0.44, 0.58)
							dup.metallic_specular = 0.28
						else:
							dup.roughness = clampf(maxf(base.roughness, 0.38), 0.36, 0.48)
							dup.metallic_specular = 0.36
					if is_metal and (base.roughness < 0.24 or base.roughness > 0.48 or base.metallic_specular < 0.58):
						dup.roughness = clampf(base.roughness, 0.24, 0.44)
						dup.metallic_specular = 0.60
					if is_fixture and base.emission_enabled and base.emission_energy_multiplier > 3.2:
						dup.emission_energy_multiplier = 2.6
					if zone_id == "council_chamber" and base.emission_enabled and (label.contains("debris") or label.contains("ember") or label.contains("speck") or label.contains("spark") or label.contains("floor")):
						if base.emission_energy_multiplier > 1.8:
							dup.emission_energy_multiplier = 1.35
							dup.emission = base.emission.lerp(Color(1.0, 0.52, 0.18), 0.65)
					_pbr_mat_cache[pkey] = dup
				mi.set_surface_override_material(s, dup)


func _setup_reflection_probes() -> void:
	var probe_root := _get_or_create_node("ReflectionProbes", Node3D) as Node3D
	if probe_root.get_child_count() > 0:
		_v1300_reflection_probe_count = probe_root.get_child_count()
		return
	# 8 calibrated Temple wing ReflectionProbes (v1.30.0 G1: interior wings use interior=true; Black Vault excluded!)
	var specs := [
		{"name": "Probe_GrandHall",      "pos": Vector3(0.0, 7.5, 0.0),    "size": Vector3(42.0, 26.0, 78.0),  "interior": true,  "intensity": 0.94},
		{"name": "Probe_Archives",       "pos": Vector3(36.0, 5.5, 0.0),   "size": Vector3(32.0, 14.0, 42.0),  "interior": true,  "intensity": 0.92},
		{"name": "Probe_CouncilChamber", "pos": Vector3(0.0, 4.5, -55.0),  "size": Vector3(26.0, 12.0, 26.0),  "interior": true,  "intensity": 0.90},
		{"name": "Probe_MapRoom",        "pos": Vector3(-34.0, 4.5, -4.0), "size": Vector3(28.0, 12.0, 34.0),  "interior": true,  "intensity": 0.88},
		{"name": "Probe_Terrace",        "pos": Vector3(0.0, 6.0, 66.0),   "size": Vector3(152.0, 20.0, 68.0), "interior": false, "intensity": 0.96},
		{"name": "Probe_EastTraining",   "pos": Vector3(60.0, 5.5, -8.0),  "size": Vector3(42.0, 14.0, 78.0),  "interior": true,  "intensity": 0.92},
		{"name": "Probe_WestSanctum",    "pos": Vector3(-54.0, 6.2, -10.0),"size": Vector3(46.0, 11.4, 78.0),  "interior": true,  "intensity": 0.90},
		{"name": "Probe_Hangar",         "pos": Vector3(102.0, 9.0, 0.0),  "size": Vector3(52.0, 19.0, 54.0),  "interior": true,  "intensity": 0.95},
	]
	if not (_is_quest_mobile or GameConfig.is_mobile_renderer()):
		for spec in specs:
			var rp := ReflectionProbe.new()
			rp.name = str(spec["name"])
			rp.position = spec["pos"]
			rp.size = spec["size"]
			rp.interior = bool(spec["interior"])
			rp.box_projection = true
			rp.ambient_mode = ReflectionProbe.AMBIENT_ENVIRONMENT
			rp.intensity = float(spec["intensity"])
			rp.blend_distance = 3.0
			rp.enable_shadows = false
			rp.update_mode = ReflectionProbe.UPDATE_ONCE
			probe_root.add_child(rp)
	var bv := ReflectionProbe.new()
	bv.name = "Probe_BlackVault"
	bv.position = Vector3(-53.0, -3.8, 7.0)
	bv.size = Vector3(48.0, 6.4, 44.0)
	bv.interior = true
	bv.box_projection = true
	bv.ambient_mode = ReflectionProbe.AMBIENT_COLOR
	bv.ambient_color = Color(0.001, 0.0015, 0.0025)
	bv.ambient_color_energy = 0.01
	bv.intensity = 0.04
	bv.blend_distance = 1.6
	bv.enable_shadows = false
	bv.update_mode = ReflectionProbe.UPDATE_ONCE
	probe_root.add_child(bv)
	_v1300_reflection_probe_count = probe_root.get_child_count()


func _spawn_ambient_ash() -> void:
	if DisplayServer.get_name() == "headless":
		return
	var ash := GPUParticles3D.new()
	ash.name = "AmbientTempleAsh"
	ash.amount = 40 if _is_quest_mobile else 110
	ash.lifetime = 6.5
	ash.preprocess = 3.0
	ash.position = Vector3(0.0, 4.0, 10.0)
	ash.visibility_aabb = AABB(Vector3(-42.0, -8.0, -45.0), Vector3(84.0, 24.0, 96.0))
	ash.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var pm := ParticleProcessMaterial.new()
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	pm.emission_box_extents = Vector3(24.0, 5.5, 34.0)
	pm.direction = Vector3(0.25, 0.35, 0.15)
	pm.spread = 65.0
	pm.initial_velocity_min = 0.25
	pm.initial_velocity_max = 0.9
	pm.gravity = Vector3(0.06, -0.08, 0.04)
	pm.turbulence_enabled = true
	pm.turbulence_noise_strength = 0.85
	pm.turbulence_noise_scale = 3.2
	pm.scale_min = 0.03
	pm.scale_max = 0.085
	var g := Gradient.new()
	g.set_color(0, Color(1.0, 0.62, 0.26, 0.0))
	g.add_point(0.25, Color(1.0, 0.56, 0.22, 0.72))
	g.add_point(0.75, Color(0.86, 0.44, 0.18, 0.55))
	g.set_color(g.get_point_count() - 1, Color(0.65, 0.36, 0.20, 0.0))
	var gt := GradientTexture1D.new()
	gt.gradient = g
	pm.color_ramp = gt
	ash.process_material = pm
	var quad := QuadMesh.new()
	quad.size = Vector2(0.09, 0.09)
	if ResourceLoader.exists(SPARK_SHADER_PATH):
		var sm := ShaderMaterial.new()
		sm.shader = load(SPARK_SHADER_PATH) as Shader
		sm.set_shader_parameter("core_intensity", 3.4)
		sm.set_shader_parameter("halo_softness", 2.8)
		quad.material = sm
	ash.draw_pass_1 = quad
	_vfx_root.add_child(ash)


func _setup_vignette_overlay() -> void:
	if DisplayServer.get_name() == "headless" or XRManager.is_vr_active():
		return
	if get_node_or_null("OpticalVignette") != null:
		return
	var cl := CanvasLayer.new()
	cl.name = "OpticalVignette"
	cl.layer = 1
	var rect := ColorRect.new()
	rect.name = "VignetteRect"
	rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var sh := Shader.new()
	sh.code = """
shader_type canvas_item;
void fragment() {
	vec2 d = (UV - vec2(0.5)) * vec2(1.15, 1.0);
	float r = length(d) * 1.414;
	float vig = smoothstep(0.58, 1.18, r);
	COLOR = vec4(0.008, 0.012, 0.024, vig * 0.16);
}
"""
	var sm := ShaderMaterial.new()
	sm.shader = sh
	rect.material = sm
	cl.add_child(rect)
	add_child(cl)


# ------------------------------------------------------------------------------
# Cathedral Multi-Room Acoustic Zones, Distant Siege Ambience & Traffic Scale
# ------------------------------------------------------------------------------

func _setup_acoustic_zones() -> void:
	# v2.2.0: real Grand Hall marble reverb (room 0.75 / damping 0.55 / 45 ms predelay) + early reflections.
	if AudioManager != null and AudioManager.has_method("set_reverb_preset"):
		AudioManager.set_reverb_preset("grand_hall")
	var zone_root := _get_or_create_node("AcousticZones", Node3D) as Node3D
	if zone_root.get_child_count() > 0:
		return
	var specs := [
		{"name": "AcousticZone_GrandHall", "center": Vector3(0.0, 13.7, 0.0), "size": Vector3(40.0, 27.4, 76.0), "bus": "SFX_Cathedral_Hall", "amount": 0.32, "uniformity": 0.15},
		{"name": "AcousticZone_Archives", "center": Vector3(35.0, 7.0, 0.0), "size": Vector3(30.0, 14.0, 36.0), "bus": "SFX_Cathedral_Hall", "amount": 0.28, "uniformity": 0.15},
		{"name": "AcousticZone_Council", "center": Vector3(0.0, 9.0, -50.5), "size": Vector3(22.0, 17.5, 25.0), "bus": "SFX_Cathedral_Hall", "amount": 0.30, "uniformity": 0.15},
		{"name": "AcousticZone_MapRoom", "center": Vector3(-34.0, 6.0, 0.0), "size": Vector3(28.0, 12.0, 36.0), "bus": "SFX_Cloister", "amount": 0.30, "uniformity": 0.15},
		{"name": "AcousticZone_Terrace", "center": Vector3(0.0, 9.0, 66.0), "size": Vector3(150.0, 22.0, 66.0), "bus": "SFX_Exterior", "amount": 0.26, "uniformity": 0.10},
		{"name": "AcousticZone_EastTraining", "center": Vector3(50.0, 6.5, -3.0), "size": Vector3(58.0, 13.5, 80.0), "bus": "SFX_Cathedral_Hall", "amount": 0.28, "uniformity": 0.15},
		{"name": "AcousticZone_WestSanctum", "center": Vector3(-50.0, 6.0, -3.0), "size": Vector3(58.0, 12.0, 80.0), "bus": "SFX_Cloister", "amount": 0.30, "uniformity": 0.15},
		{"name": "AcousticZone_BlackVault", "center": Vector3(-53.0, -3.8, 7.0), "size": Vector3(48.0, 6.8, 44.0), "bus": "SFX_Cloister", "amount": 0.34, "uniformity": 0.15},
		{"name": "AcousticZone_Hangar", "center": Vector3(102.0, 9.2, 0.0), "size": Vector3(52.0, 19.0, 54.0), "bus": "SFX_Cathedral_Hall", "amount": 0.30, "uniformity": 0.15},
	]
	for spec in specs:
		var area := Area3D.new()
		area.name = str(spec["name"])
		area.position = spec["center"]
		area.monitoring = false
		area.monitorable = true
		area.collision_layer = AudioManager.REVERB_AREA_LAYER
		area.collision_mask = 0
		area.audio_bus_override = false
		area.reverb_bus_enabled = true
		area.reverb_bus_name = str(spec["bus"])
		area.reverb_bus_amount = float(spec["amount"])
		area.reverb_bus_uniformity = float(spec["uniformity"])
		var col := CollisionShape3D.new()
		var box := BoxShape3D.new()
		box.size = spec["size"]
		col.shape = box
		area.add_child(col)
		zone_root.add_child(area)


func _tick_distant_siege_audio(delta: float) -> void:
	if DisplayServer.get_name() == "headless" or GameConfig.is_sandbox_mode():
		return
	_siege_echo_timer -= delta
	if _siege_echo_timer > 0.0:
		return
	var phase_params := BattleDirectorScript.get_phase_params()
	var echo_min := float(phase_params.get("echo_interval_min", 8.0))
	var echo_max := float(phase_params.get("echo_interval_max", 14.0))
	_siege_echo_timer = _rng.randf_range(echo_min, echo_max)
	var wing_anchors := [
		Vector3(-85.0, 6.0, -40.0),
		Vector3(90.0, 8.0, -35.0),
		Vector3(0.0, 14.0, -95.0),
		Vector3(-75.0, 4.0, 55.0),
		Vector3(85.0, 5.0, 50.0),
	]
	var anchor: Vector3 = wing_anchors[_rng.randi() % wing_anchors.size()]
	var roll := _rng.randf()
	if roll < 0.35:
		AudioManager.play_distant_siege_echo("blaster_dc15s", anchor, _rng.randf_range(-30.0, -26.5))
	elif roll < 0.72:
		AudioManager.play_distant_siege_echo("force_push_release", anchor, -24.5)
	else:
		AudioManager.play_distant_siege_echo("blaster_deflect", anchor, -26.0)


func _tick_astromech_audio(delta: float) -> void:
	if DisplayServer.get_name() == "headless" or _astromech_nodes.is_empty():
		return
	_astromech_chirp_timer -= delta
	if _astromech_chirp_timer > 0.0:
		return
	_astromech_chirp_timer = _rng.randf_range(11.0, 20.0)
	var vp := get_viewport()
	var cam := vp.get_camera_3d() if vp != null else null
	if cam == null or not cam.is_inside_tree():
		return
	var cam_pos := cam.global_position
	var nearby: Array[Node3D] = []
	for dn in _astromech_nodes:
		if is_instance_valid(dn) and dn.global_position.distance_to(cam_pos) <= 28.0:
			nearby.append(dn)
	if nearby.is_empty():
		return
	var chosen := nearby[_rng.randi() % nearby.size()]
	AudioManager.play_3d("droid_astromech", chosen.global_position + Vector3.UP * 0.75, -11.5, 0.05)


func _get_temple_water_shader_mat(is_cascade: bool) -> ShaderMaterial:
	if is_cascade and _water_mat_cascade != null:
		return _water_mat_cascade
	if not is_cascade and _water_mat_pool != null:
		return _water_mat_pool
	var sh := load(TEMPLE_WATER_SHADER_PATH) as Shader
	if sh == null:
		return null
	var sm := ShaderMaterial.new()
	sm.shader = sh
	sm.set_shader_parameter("cascade_mode", is_cascade)
	if is_cascade:
		_water_mat_cascade = sm
	else:
		_water_mat_pool = sm
	return sm


func _get_skyline_tower_shader_mat(is_city_floor: bool) -> ShaderMaterial:
	if is_city_floor and _skyline_tower_mat_floor != null:
		return _skyline_tower_mat_floor
	if not is_city_floor and _skyline_tower_mat_tall != null:
		return _skyline_tower_mat_tall
	var sh := load(SKYLINE_TOWER_SHADER_PATH) as Shader
	if sh == null:
		return null
	var sm := ShaderMaterial.new()
	sm.shader = sh
	sm.set_shader_parameter("mobile_fast", _is_quest_mobile or GameConfig.is_mobile_renderer())
	if is_city_floor:
		sm.set_shader_parameter("canyon_glow_strength", 0.56)
		sm.set_shader_parameter("window_density", 0.30)
		sm.set_shader_parameter("emissive_power", 1.15)
		_skyline_tower_mat_floor = sm
	else:
		sm.set_shader_parameter("canyon_glow_strength", 0.38)
		sm.set_shader_parameter("window_density", 0.24)
		sm.set_shader_parameter("emissive_power", 0.96)
		_skyline_tower_mat_tall = sm
	return sm


func _spawn_coruscant_traffic_lanes() -> void:
	if DisplayServer.get_name() == "headless":
		return
	var traffic_root := _get_or_create_node("CoruscantTrafficLanes", Node3D) as Node3D
	_traffic_root = traffic_root
	if traffic_root.get_child_count() > 0:
		return
	_traffic_vehicles.clear()
	_traffic_streams.clear()

	var is_mob := _is_quest_mobile or GameConfig.is_mobile_renderer()
	var total_cars := 140 if is_mob else 340
	var stream_defs := [
		{"name": "TrafficStream_Headlights", "color": Color(1.0, 0.78, 0.42), "energy": 2.6, "count": int(total_cars * 0.42)},
		{"name": "TrafficStream_Taillights", "color": Color(1.0, 0.30, 0.12), "energy": 2.9, "count": int(total_cars * 0.36)},
		{"name": "TrafficStream_CyanExpress", "color": Color(0.42, 0.88, 1.0), "energy": 2.5, "count": total_cars - int(total_cars * 0.42) - int(total_cars * 0.36)},
	]

	# 12 sweeping multi-altitude Coruscant aerial highways covering Terrace, Flanks, Hangar & High Council windows
	var highway_arcs := [
		{"cx": 0.0, "cz": 0.0, "rx": 182.0, "rz": 148.0, "y": -20.0, "dir": 1.0, "spd": 0.14},
		{"cx": 0.0, "cz": 0.0, "rx": 218.0, "rz": 168.0, "y": -6.0,  "dir": -1.0, "spd": 0.11},
		{"cx": 0.0, "cz": 0.0, "rx": 258.0, "rz": 204.0, "y": 8.0,   "dir": 1.0, "spd": 0.095},
		{"cx": 0.0, "cz": 0.0, "rx": 302.0, "rz": 244.0, "y": 22.0,  "dir": -1.0, "spd": 0.075},
		{"cx": 0.0, "cz": 18.0, "rx": 348.0, "rz": 288.0, "y": 38.0, "dir": 1.0, "spd": 0.062},
		{"cx": 0.0, "cz": 12.0, "rx": 162.0, "rz": 160.0, "y": -28.0, "dir": -1.0, "spd": 0.155},
		{"cx": 0.0, "cz": -24.0, "rx": 156.0, "rz": 118.0, "y": 4.0, "dir": 1.0, "spd": 0.165},
		{"cx": 0.0, "cz": -28.0, "rx": 195.0, "rz": 142.0, "y": 16.0, "dir": -1.0, "spd": 0.12},
		{"cx": 0.0, "cz": -10.0, "rx": 240.0, "rz": 180.0, "y": 32.0, "dir": 1.0, "spd": 0.088},
		{"cx": 0.0, "cz": 8.0, "rx": 388.0, "rz": 318.0, "y": 46.0, "dir": -1.0, "spd": 0.055},
		{"cx": 65.0, "cz": 2.0, "rx": 148.0, "rz": 135.0, "y": 12.0, "dir": 1.0, "spd": 0.145},
		{"cx": 42.0, "cz": 14.0, "rx": 210.0, "rz": 172.0, "y": 28.0, "dir": -1.0, "spd": 0.105},
	]

	var streak_mesh := BoxMesh.new()
	streak_mesh.size = Vector3(0.18, 0.11, 2.2)

	for s_idx in stream_defs.size():
		var sd: Dictionary = stream_defs[s_idx]
		var count: int = int(sd["count"])
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.mesh = streak_mesh
		mm.instance_count = count

		var mat := StandardMaterial3D.new()
		mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		mat.albedo_color = sd["color"]
		mat.emission_enabled = true
		mat.emission = sd["color"]
		mat.emission_energy_multiplier = float(sd["energy"])
		mat.disable_fog = true

		var mmi := MultiMeshInstance3D.new()
		mmi.name = str(sd["name"])
		mmi.multimesh = mm
		mmi.material_override = mat
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mmi.visibility_range_end = 0.0
		traffic_root.add_child(mmi)

		var cars: Array[Dictionary] = []
		for ci in count:
			var arc: Dictionary = highway_arcs[(ci * 3 + s_idx * 2) % highway_arcs.size()]
			cars.append({
				"cx": float(arc["cx"]),
				"cz": float(arc["cz"]),
				"rx": float(arc["rx"]) + _rng.randf_range(-9.0, 9.0),
				"rz": float(arc["rz"]) + _rng.randf_range(-9.0, 9.0),
				"y": float(arc["y"]) + _rng.randf_range(-3.2, 3.2),
				"ang": _rng.randf_range(0.0, TAU),
				"spd": float(arc["spd"]) * float(arc["dir"]) * _rng.randf_range(0.82, 1.24),
				"amp_y": _rng.randf_range(0.6, 2.4),
				"freq_y": _rng.randf_range(2.0, 4.0),
				"len_s": _rng.randf_range(0.72, 1.75),
			})
		_traffic_streams.append({"mm": mm, "cars": cars})

	_v1380_hero_traffic.clear()
	var xj6_packed := load(XJ6_SPEEDER_GLB_PATH) as PackedScene if ResourceLoader.exists(XJ6_SPEEDER_GLB_PATH) else null
	var laat_escort_packed := load(LAAT_ESCORT_GLB_PATH) as PackedScene if ResourceLoader.exists(LAAT_ESCORT_GLB_PATH) else null
	# Strictly OUTSIDE the Temple interior footprint (X=[-80..+130], Z=[-65..+42], Y<28) so ZERO speeders clip indoors!
	var hero_specs := [
		{"kind": "xj6", "cx": 0.0, "cz": 122.0, "rx": 110.0, "rz": 42.0, "y": 14.5, "ang": 0.35, "spd": 0.24, "scale": 1.05},
		{"kind": "xj6", "cx": 0.0, "cz": 136.0, "rx": 135.0, "rz": 48.0, "y": 21.0, "ang": 2.15, "spd": -0.21, "scale": 1.05},
		{"kind": "xj6", "cx": 0.0, "cz": -10.0, "rx": 168.0, "rz": 126.0, "y": 18.5, "ang": 1.15, "spd": 0.16, "scale": 1.05},
		{"kind": "xj6", "cx": 15.0, "cz": 8.0, "rx": 185.0, "rz": 138.0, "y": 14.0, "ang": 4.20, "spd": -0.15, "scale": 1.05},
		{"kind": "xj6", "cx": -12.0, "cz": 24.0, "rx": 196.0, "rz": 146.0, "y": 26.0, "ang": 3.40, "spd": 0.14, "scale": 1.05},
		{"kind": "xj6", "cx": 0.0, "cz": 112.0, "rx": 96.0, "rz": 34.0, "y": 9.5, "ang": 5.30, "spd": -0.25, "scale": 1.05},
		{"kind": "laat_escort", "cx": 0.0, "cz": 126.0, "rx": 88.0, "rz": 36.0, "y": 23.5, "ang": 0.80, "spd": 0.13, "scale": 0.92},
		{"kind": "laat_escort", "cx": 0.0, "cz": 142.0, "rx": 112.0, "rz": 42.0, "y": 30.5, "ang": 3.90, "spd": -0.11, "scale": 0.92},
	]
	var max_hero := 4 if is_mob else hero_specs.size()
	for hi in max_hero:
		var hs: Dictionary = hero_specs[hi]
		var pk := xj6_packed if str(hs["kind"]) == "xj6" else laat_escort_packed
		if pk == null:
			continue
		var hnode := pk.instantiate() as Node3D
		if hnode == null:
			continue
		hnode.name = "HeroTraffic_%s_%d" % [str(hs["kind"]), hi]
		hnode.scale = Vector3.ONE * float(hs["scale"])
		for mi in hnode.find_children("*", "GeometryInstance3D", true, false):
			(mi as GeometryInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		traffic_root.add_child(hnode)
		var rec := hs.duplicate()
		rec["node"] = hnode
		_v1380_hero_traffic.append(rec)

	_animate_traffic(0.0)


func _animate_traffic(delta: float) -> void:
	for h in _v1380_hero_traffic:
		var hn_raw: Variant = h.get("node", null)
		if not is_instance_valid(hn_raw):
			continue
		var hn := hn_raw as Node3D
		if hn == null:
			continue
		var hang := wrapf(float(h["ang"]) + float(h["spd"]) * delta, 0.0, TAU)
		h["ang"] = hang
		var rx := float(h["rx"])
		var rz := float(h["rz"])
		var px := float(h["cx"]) + cos(hang) * rx
		var pz := float(h["cz"]) + sin(hang) * rz
		var py := float(h["y"]) + sin(hang * 2.0) * 1.4
		var sgn := 1.0 if float(h["spd"]) >= 0.0 else -1.0
		var fwd := Vector3(-sin(hang) * rx * sgn, 0.0, cos(hang) * rz * sgn).normalized()
		hn.global_position = Vector3(px, py, pz)
		if fwd.length_squared() > 0.001:
			hn.look_at(hn.global_position + fwd, Vector3.UP)
			hn.rotate_object_local(Vector3.FORWARD, -0.14 * sgn)
	if _traffic_streams.is_empty():
		return
	for stream in _traffic_streams:
		var mm := stream["mm"] as MultiMesh
		if mm == null:
			continue
		var cars: Array = stream["cars"]
		for i in cars.size():
			var c: Dictionary = cars[i]
			var ang: float = wrapf(float(c["ang"]) + float(c["spd"]) * delta, 0.0, TAU)
			c["ang"] = ang
			var rx := float(c["rx"])
			var rz := float(c["rz"])
			var px := float(c["cx"]) + cos(ang) * rx
			var pz := float(c["cz"]) + sin(ang) * rz
			var py := float(c["y"]) + sin(ang * float(c["freq_y"])) * float(c["amp_y"])
			var sgn := 1.0 if float(c["spd"]) >= 0.0 else -1.0
			var fwd := Vector3(-sin(ang) * rx * sgn, 0.0, cos(ang) * rz * sgn).normalized()
			var right := Vector3.UP.cross(fwd).normalized()
			var ls := float(c["len_s"])
			var basis := Basis(right, Vector3.UP, fwd * ls)
			mm.set_instance_transform(i, Transform3D(basis, Vector3(px, py, pz)))


func _spawn_skyline_beacons() -> void:
	if DisplayServer.get_name() == "headless" or not ResourceLoader.exists(BEACON_SHADER_PATH):
		return
	var root_n := _get_or_create_node("SkylineBeaconsRoot", Node3D) as Node3D
	if root_n.get_child_count() > 0:
		return
	var pts: Array[Dictionary] = _skyline_beacon_points
	if pts.is_empty():
		for bi in 64:
			var ang := TAU * float(bi) / 64.0
			var rad := _rng.randf_range(165.0, 400.0)
			pts.append({
				"pos": Vector3(cos(ang) * rad, _rng.randf_range(42.0, 148.0), sin(ang) * rad),
				"phase": _rng.randf(),
				"color_sel": 0.25 if (bi % 5 < 3) else (0.72 if (bi % 5 == 3) else 0.92),
			})
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	var qm := QuadMesh.new()
	qm.size = Vector2(3.8, 3.8)
	mm.mesh = qm
	mm.instance_count = pts.size()
	for i in pts.size():
		var item: Dictionary = pts[i]
		var pos := _parse_vec3(item.get("pos", Vector3.ZERO), Vector3.ZERO)
		mm.set_instance_transform(i, Transform3D(Basis.IDENTITY, pos))
		mm.set_instance_custom_data(i, Color(float(item.get("phase", 0.0)), float(item.get("color_sel", 0.25)), 0.0, 0.0))

	var sm := ShaderMaterial.new()
	sm.shader = load(BEACON_SHADER_PATH) as Shader
	var mmi := MultiMeshInstance3D.new()
	mmi.name = "SkylineBeacons"
	mmi.multimesh = mm
	mmi.material_override = sm
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mmi.visibility_range_end = 0.0
	root_n.add_child(mmi)


func _spawn_ziggurat_roof_smoke() -> void:
	if DisplayServer.get_name() == "headless" or GameConfig.is_sandbox_mode():
		return
	if _vfx_root == null or _vfx_root.get_node_or_null("BurningZigguratSmoke") != null:
		return
	var smoke := GPUParticles3D.new()
	smoke.name = "BurningZigguratSmoke"
	smoke.amount = 16 if _is_quest_mobile else 40
	smoke.lifetime = 12.0
	smoke.preprocess = 6.0
	smoke.position = Vector3(0.0, 47.0, 5.0)
	smoke.visibility_aabb = AABB(Vector3(-48.0, -8.0, -48.0), Vector3(96.0, 92.0, 96.0))
	smoke.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF

	var pm := ParticleProcessMaterial.new()
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	pm.emission_box_extents = Vector3(14.0, 2.5, 10.0)
	pm.direction = Vector3(-0.35, 1.0, -0.22).normalized()
	pm.spread = 22.0
	pm.initial_velocity_min = 3.2
	pm.initial_velocity_max = 6.8
	pm.gravity = Vector3(-0.65, 0.25, -0.35)
	pm.scale_min = 8.0
	pm.scale_max = 18.0
	var grad := Gradient.new()
	grad.set_color(0, Color(0.95, 0.36, 0.08, 0.0))
	grad.add_point(0.18, Color(0.72, 0.26, 0.09, 0.52))
	grad.add_point(0.55, Color(0.14, 0.11, 0.12, 0.42))
	grad.set_color(grad.get_point_count() - 1, Color(0.06, 0.06, 0.08, 0.0))
	var gt := GradientTexture1D.new()
	gt.gradient = grad
	pm.color_ramp = gt
	smoke.process_material = pm

	var qm := QuadMesh.new()
	qm.size = Vector2(1.0, 1.0)
	if ResourceLoader.exists(SMOKE_SHADER_PATH):
		var sm := ShaderMaterial.new()
		sm.shader = load(SMOKE_SHADER_PATH) as Shader
		qm.material = sm
	else:
		var smat := StandardMaterial3D.new()
		smat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		smat.vertex_color_use_as_albedo = true
		smat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		smat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
		smat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
		qm.material = smat
	smoke.draw_pass_1 = qm
	_vfx_root.add_child(smoke)


# ------------------------------------------------------------------------------
# Runtime NavigationRegion3D (Safe in Headless Mode)
# ------------------------------------------------------------------------------

func _get_zone_atmosphere_palette(zone_id: String) -> Dictionary:
	match zone_id:
		"archives":
			return {
				"ambient": Color(0.18, 0.28, 0.44),
				"fog": Color(0.064, 0.098, 0.165),
				"vol_albedo": Color(0.16, 0.26, 0.40),
				"vol_emission": Color(0.014, 0.032, 0.052),
			}
		"council_chamber":
			return {
				"ambient": Color(0.20, 0.26, 0.45),
				"fog": Color(0.068, 0.088, 0.168),
				"vol_albedo": Color(0.18, 0.24, 0.42),
				"vol_emission": Color(0.018, 0.024, 0.044),
			}
		"fountains", "west_sanctum":
			return {
				"ambient": Color(0.17, 0.30, 0.34),
				"fog": Color(0.056, 0.106, 0.124),
				"vol_albedo": Color(0.15, 0.28, 0.32),
				"vol_emission": Color(0.012, 0.036, 0.040),
			}
		"east_training":
			return {
				"ambient": Color(0.28, 0.25, 0.32),
				"fog": Color(0.102, 0.086, 0.112),
				"vol_albedo": Color(0.25, 0.22, 0.28),
				"vol_emission": Color(0.040, 0.024, 0.014),
			}
		"hangar":
			return {
				"ambient": Color(0.24, 0.25, 0.34),
				"fog": Color(0.086, 0.088, 0.128),
				"vol_albedo": Color(0.22, 0.23, 0.32),
				"vol_emission": Color(0.038, 0.026, 0.022),
			}
		"map_room":
			return {
				"ambient": Color(0.15, 0.20, 0.36),
				"fog": Color(0.052, 0.068, 0.132),
				"vol_albedo": Color(0.14, 0.19, 0.34),
				"vol_emission": Color(0.012, 0.022, 0.046),
			}
		"terrace_skyline":
			return {
				"ambient": Color(0.26, 0.27, 0.38),
				"fog": Color(0.095, 0.088, 0.132),
				"vol_albedo": Color(0.22, 0.22, 0.32),
				"vol_emission": Color(0.044, 0.026, 0.016),
			}
		_:
			return {
				"ambient": Color(0.27, 0.26, 0.35),
				"fog": Color(0.094, 0.088, 0.126),
				"vol_albedo": Color(0.24, 0.23, 0.31),
				"vol_emission": Color(0.042, 0.026, 0.016),
			}


func _update_black_vault_atmosphere(delta: float) -> void:
	if _world_env == null or _world_env.environment == null:
		return
	var cam := get_viewport().get_camera_3d() if get_viewport() != null else null
	var ref_pos := cam.global_position if cam != null else (_player_node.global_position if is_instance_valid(_player_node) else Vector3.ZERO)
	var in_vault := cam != null and is_position_in_black_vault(cam.global_position)
	_active_zone_id = get_zone_id_at(ref_pos)
	var target := 1.0 if in_vault else 0.0
	_black_vault_blend = move_toward(_black_vault_blend, target, delta * 4.0)
	var env := _world_env.environment
	# M5: smooth per-zone atmospheric color-grading fingerprint (overridden cleanly by Black Vault pitch-black!)
	if not in_vault:
		var pal := _get_zone_atmosphere_palette(_active_zone_id)
		var rate := clampf(delta * 2.2, 0.0, 1.0)
		_zone_ambient_color = _zone_ambient_color.lerp(pal["ambient"] as Color, rate)
		_zone_fog_color = _zone_fog_color.lerp(pal["fog"] as Color, rate)
		_zone_vol_albedo = _zone_vol_albedo.lerp(pal["vol_albedo"] as Color, rate)
		_zone_vol_emission = _zone_vol_emission.lerp(pal["vol_emission"] as Color, rate)
	env.ambient_light_color = _zone_ambient_color
	env.fog_light_color = _zone_fog_color
	env.volumetric_fog_albedo = _zone_vol_albedo
	env.volumetric_fog_emission = _zone_vol_emission
	env.ambient_light_energy = lerpf(_base_env_ambient, 0.008, _black_vault_blend)
	env.fog_light_energy = lerpf(_base_env_fog_energy, 0.010, _black_vault_blend)
	env.volumetric_fog_ambient_inject = lerpf(_base_env_vol_inject, 0.0, _black_vault_blend)
	env.volumetric_fog_emission_energy = lerpf(_base_env_vol_emission, 0.0, _black_vault_blend)
	if _moon_light != null:
		_moon_light.light_energy = lerpf(_base_moon_energy, 0.0, _black_vault_blend)
	var upper_scale := lerpf(1.0, 0.0, _black_vault_blend)
	for entry in _upper_temple_lights:
		var ul_raw: Variant = entry["light"]
		if is_instance_valid(ul_raw):
			var ul := ul_raw as Light3D
			if ul != null:
				ul.light_energy = float(entry["base_energy"]) * upper_scale
	if _is_quest_mobile or GameConfig.is_mobile_renderer():
		var show_upper := _black_vault_blend < 0.99
		for zid in _zone_roots.keys():
			if str(zid) != "black_vault":
				var zn_raw: Variant = _zone_roots[zid]
				if is_instance_valid(zn_raw):
					var zn := zn_raw as Node3D
					if zn != null and zn.visible != show_upper:
						zn.visible = show_upper
		if is_instance_valid(_venator_node) and _venator_node.visible != show_upper:
			_venator_node.visible = show_upper
		if is_instance_valid(_traffic_root) and _traffic_root.visible != show_upper:
			_traffic_root.visible = show_upper


func _update_mobile_arch_light_culling() -> void:
	if _arch_lights.is_empty():
		return
	var cam := get_viewport().get_camera_3d() if get_viewport() != null else null
	if cam == null:
		return
	var ref_pos := cam.global_position
	var scored: Array[Dictionary] = []
	for raw_l: Variant in _arch_lights:
		if not is_instance_valid(raw_l):
			continue
		var l := raw_l as OmniLight3D
		if l == null:
			continue
		var d2 := l.global_position.distance_squared_to(ref_pos)
		if is_nan(d2) or is_inf(d2):
			continue
		if d2 <= 34.0 * 34.0:
			scored.append({"light": l, "d2": d2})
		else:
			l.visible = false
	scored.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["d2"]) < float(b["d2"]))
	for i in scored.size():
		var sl_raw: Variant = scored[i]["light"]
		if is_instance_valid(sl_raw):
			(sl_raw as OmniLight3D).visible = (i < 6)


func _start_explore_mode() -> void:
	_clear_active_laats()
	MatchManager.stop_match()
	_explore_spawned_units.clear()
	_explore_spawn_uid = 0
	_player_team = GameConfig.preferred_team
	var player_is_jedi := (_player_team == "jedi")
	var start_pos := _get_explore_start_pos()
	var start_yaw := _get_explore_start_yaw()
	if player_is_jedi:
		var p_jedi := _spawn_jedi(start_pos, start_yaw, GameConfig.player_jedi_profile.duplicate(true), true, 1, 0, "Jedi_0")
		if p_jedi != null:
			_set_active_player(p_jedi, "jedi")
	else:
		var p_tr := _spawn_trooper(start_pos, start_yaw, true, 1, 0, "Trooper_0", GameConfig.player_trooper_skin)
		if p_tr != null:
			_set_active_player(p_tr, "trooper")

	var npc_specs := _explore_npcs
	if npc_specs.is_empty():
		npc_specs = [
			{"id": "npc_gh_master", "team": "jedi", "pos": [0.0, 0.4, -16.0], "yaw_deg": 180.0, "body": "male", "head": "human_male_a", "saber_ignited": false},
			{"id": "npc_gh_guard", "team": "trooper", "pos": [5.8, 0.0, -12.0], "yaw_deg": 90.0, "skin": "standard_501st", "flashlight": false},
		]
	for idx in npc_specs.size():
		var spec: Dictionary = npc_specs[idx]
		var n_team := str(spec.get("team", "jedi"))
		var n_pos := _parse_vec3(spec.get("pos", [0.0, 0.0, 0.0]))
		var n_yaw := deg_to_rad(float(spec.get("yaw_deg", 0.0)))
		var n_name := str(spec.get("id", "ExploreNPC_%d" % idx))
		var unit: Node3D = null
		if n_team == "jedi":
			var prof := GameConfig.generate_random_jedi_profile(_rng, GameConfig.npc_jedi_no_robes)
			if spec.has("body"):
				prof["body"] = str(spec["body"])
			if spec.has("head"):
				prof["head"] = str(spec["head"])
			prof = GameConfig.sanitize_jedi_profile(prof)
			unit = _jedi_scene.instantiate() as Node3D if _jedi_scene != null else null
			if unit != null:
				unit.name = n_name
				_preconfigure_character(unit, "jedi", false, false, 0)
				if "is_peaceful_npc" in unit:
					unit.set("is_peaceful_npc", true)
				if "ignite_on_spawn" in unit:
					unit.set("ignite_on_spawn", bool(spec.get("saber_ignited", false)))
				if "jedi_profile" in unit:
					unit.set("jedi_profile", prof)
				_actors_root.add_child(unit)
				unit.global_position = n_pos
				unit.rotation.y = n_yaw
				unit.add_to_group("jedi")
				unit.add_to_group("character")
				unit.add_to_group("characters")
				_postconfigure_character(unit, false, false)
				_apply_jedi_profile(unit, prof)
				_jedi_nodes.append(unit)
		else:
			var skin_id := str(spec.get("skin", "standard_501st"))
			unit = _trooper_scene.instantiate() as Node3D if _trooper_scene != null else null
			if unit != null:
				unit.name = n_name
				_preconfigure_character(unit, "trooper", false, false, 0, skin_id)
				if "is_peaceful_npc" in unit:
					unit.set("is_peaceful_npc", true)
				_actors_root.add_child(unit)
				unit.global_position = n_pos
				unit.rotation.y = n_yaw
				unit.add_to_group("trooper")
				unit.add_to_group("troopers")
				unit.add_to_group("character")
				unit.add_to_group("characters")
				_postconfigure_character(unit, false, false)
				if bool(spec.get("flashlight", false)) and unit.has_method("set_flashlight"):
					unit.call("set_flashlight", true, false)
				_trooper_nodes.append(unit)

	_spawn_parked_explore_laat()

	if DisplayServer.get_name() != "headless":
		Input.mouse_mode = Input.MOUSE_MODE_CAPTURED
	_sync_knightfall_ring_to_active_sector()
	if DisplayServer.get_name() != "headless" and not NetworkManager.is_online and not XRManager.is_vr_active():
		_start_cinematic_intro()


## Dedicated Starfighter Hangar Debug Sandbox (Zone 9):
## - Player spawns as Jedi (with custom profile & modular saber) in the open central Hangar bay
## - 1 Partner Jedi stands nearby (infinite health, ignited saber, no AI)
## - 3 501st Clone Troopers stand ahead (infinite health, full Force-power/ragdoll/combat reaction, no AI)
## - Press Tab (or D-Pad Left / Select) at any time to swap control instantaneously between Jedi & Clone Trooper!
func _start_debug_hangar_mode() -> void:
	_clear_active_laats()
	MatchManager.stop_match()
	_debug_jedi_actor = null
	_debug_trooper_actor = null
	_player_team = "jedi"

	# 1. Local Player Jedi on the open Starfighter Hangar deck facing East (+X) toward the Clones & Eta-2 fighters
	var player_jedi_pos := Vector3(87.5, 0.05, 0.0)
	var player_jedi_yaw := -PI * 0.5
	var p_jedi := _spawn_jedi(player_jedi_pos, player_jedi_yaw, GameConfig.player_jedi_profile.duplicate(true), true, 1, 0, "DebugJedi_Player")
	if p_jedi != null:
		p_jedi.set("infinite_health", true)
		_debug_jedi_actor = p_jedi
		_set_active_player(p_jedi, "jedi")
		_align_character_camera_yaw(p_jedi, player_jedi_yaw)

	# 2. 1 Partner Jedi standing beside the player in the Hangar (distinct iconic preset, infinite health, no AI)
	var partner_preset := "obiwan" if str(GameConfig.player_jedi_profile.get("saber_preset", "")) == "mace" else "mace"
	var partner_prof := GameConfig.apply_saber_preset({
		"body": "male",
		"head": "human_male_a" if partner_preset == "obiwan" else "human_male_c",
		"hair": "default",
		"hair_color_index": 1,
		"hood": "down",
		"wear_robe": true,
		"robe_tint_index": 1,
	}, partner_preset)
	if _jedi_scene != null:
		var partner := _jedi_scene.instantiate() as Node3D
		if partner != null:
			partner.name = "DebugJedi_Partner"
			_preconfigure_character(partner, "jedi", false, false, 0)
			partner.set("infinite_health", true)
			if "ignite_on_spawn" in partner:
				partner.set("ignite_on_spawn", true)
			if "jedi_profile" in partner:
				partner.set("jedi_profile", partner_prof)
			if "profile" in partner:
				partner.set("profile", partner_prof)
			_actors_root.add_child(partner)
			partner.global_position = Vector3(89.4, 0.05, -3.4)
			partner.rotation.y = -PI * 0.40
			partner.add_to_group("jedi")
			partner.add_to_group("character")
			partner.add_to_group("characters")
			_postconfigure_character(partner, false, false)
			_apply_jedi_profile(partner, partner_prof)
			_jedi_nodes.append(partner)

	# 3. Three Infinite-Health Clone Troopers lined up cleanly ahead on the open Hangar deck (full Force/ragdoll/hit reaction, no AI).
	# Slot 0 carries the player's own modular Clone armor (e.g. Captain Rex!) and serves as the instant Tab-swap vessel.
	var clone_specs := [
		{"name": "DebugTrooper_0", "pos": Vector3(95.5, 0.05,  0.0), "yaw": PI * 0.5,        "profile": GameConfig.sanitize_clone_profile(GameConfig.player_clone_profile)},
		{"name": "DebugTrooper_1", "pos": Vector3(96.8, 0.05, -2.6), "yaw": PI * 0.5 + 0.16, "profile": GameConfig.get_map_npc_clone_profile("coruscant_temple")},
		{"name": "DebugTrooper_2", "pos": Vector3(96.8, 0.05,  2.6), "yaw": PI * 0.5 - 0.16, "profile": GameConfig.get_map_npc_clone_profile("coruscant_temple")},
	]
	for idx in clone_specs.size():
		var spec: Dictionary = clone_specs[idx]
		if _trooper_scene == null:
			break
		var tr := _trooper_scene.instantiate() as Node3D
		if tr == null:
			continue
		tr.name = str(spec["name"])
		_preconfigure_character(tr, "trooper", false, false, 0, "standard_501st", spec["profile"] as Dictionary)
		tr.set("infinite_health", true)
		_actors_root.add_child(tr)
		tr.global_position = spec["pos"] as Vector3
		tr.rotation.y = float(spec["yaw"])
		tr.add_to_group("trooper")
		tr.add_to_group("troopers")
		tr.add_to_group("character")
		tr.add_to_group("characters")
		_postconfigure_character(tr, false, false)
		_trooper_nodes.append(tr)
		if idx == 0:
			_debug_trooper_actor = tr

	if DisplayServer.get_name() != "headless":
		Input.mouse_mode = Input.MOUSE_MODE_CAPTURED
	_sync_knightfall_ring_to_active_sector()
	if DisplayServer.get_name() != "headless" and not NetworkManager.is_online and not XRManager.is_vr_active():
		_start_cinematic_intro()


func _align_character_camera_yaw(unit: Node3D, yaw_rad: float) -> void:
	if not is_instance_valid(unit):
		return
	var rig := unit.get_node_or_null("CameraRig")
	if rig != null:
		if rig.has_method("set_yaw_pitch"):
			rig.call("set_yaw_pitch", yaw_rad, -0.14)
		elif "yaw" in rig:
			rig.set("yaw", yaw_rad)
		if rig.has_method("_update_transforms"):
			rig.call("_update_transforms", 0.0, true)


## Instantly toggles player possession between Jedi and Clone Trooper (`Tab` / `D-Pad Left` or Pause Menu).
## Works in both Explore Sandbox Mode and legacy Hangar Debug Mode.
## Returns the newly controlled team ("jedi" or "trooper"), or "" if unavailable.
func debug_toggle_player_team() -> String:
	if GameConfig.is_explore_mode():
		return explore_switch_player_team()
	if not GameConfig.is_debug_mode():
		return ""
	var target: Node3D = _debug_trooper_actor if _player_team == "jedi" else _debug_jedi_actor
	var target_team := "trooper" if _player_team == "jedi" else "jedi"
	if target == null or not is_instance_valid(target) or not target.is_inside_tree():
		return ""

	var outgoing := _player_node
	if is_instance_valid(outgoing) and outgoing != target:
		# Release active Force powers cleanly before leaving Jedi
		var fs: Variant = outgoing.get("force") if "force" in outgoing else outgoing.get_node_or_null("ForceSystem")
		if fs != null and is_instance_valid(fs) and fs.has_method("cancel_all"):
			fs.call("cancel_all")
		# Exit FPV, ADS, cover/roll, and buffered inputs on outgoing actor cleanly
		if outgoing.has_method("set_first_person"):
			outgoing.call("set_first_person", false)
		if outgoing.has_method("_set_aiming"):
			outgoing.call("_set_aiming", false)
		if outgoing.has_method("_interrupt_actions"):
			outgoing.call("_interrupt_actions")
		if outgoing.has_method("ai_set_move"):
			outgoing.call("ai_set_move", Vector3.ZERO, false)
		if outgoing.has_method("ai_move"):
			outgoing.call("ai_move", Vector3.ZERO, false, 0.0)
		if "_want_fire" in outgoing:
			outgoing.set("_want_fire", false)
		if "_defend_input" in outgoing:
			outgoing.set("_defend_input", false)
		if "state" in outgoing and str(outgoing.get("team")) == "jedi":
			outgoing.set("state", 0)
		var out_rig := outgoing.get_node_or_null("CameraRig")
		if out_rig != null and out_rig.has_method("set_aim_zoom"):
			out_rig.call("set_aim_zoom", false)
		if "velocity" in outgoing:
			outgoing.set("velocity", Vector3.ZERO)
		if "is_sprinting" in outgoing:
			outgoing.set("is_sprinting", false)
		if "is_defending" in outgoing:
			outgoing.set("is_defending", false)
		if "is_bot" in outgoing:
			outgoing.set("is_bot", true)
		if "peer_id" in outgoing:
			outgoing.set("peer_id", 0)

	# Ensure target is upright and ready if it was just Force-thrown / ragdolled
	if target.has_method("force_recover_upright"):
		target.call("force_recover_upright")
	if "peer_id" in target:
		target.set("peer_id", 1)
	if "is_player_controlled" in target:
		target.set("is_player_controlled", true)
	if "is_player" in target:
		target.set("is_player", true)
	if "is_local_player" in target:
		target.set("is_local_player", true)
	if "is_bot" in target:
		target.set("is_bot", false)
	if target.has_method("set_player_controlled"):
		target.call("set_player_controlled", true)

	_set_active_player(target, target_team)
	_align_character_camera_yaw(target, target.rotation.y)
	AudioManager.play_2d("saber_ignite" if target_team == "jedi" else "weapon_swap", -8.0)
	return target_team


# ------------------------------------------------------------------------------
# Explore Mode Pause Debug & Spawn Sandbox API (v1.36.0)
# ------------------------------------------------------------------------------

func _prune_explore_spawned_units() -> void:
	var live: Array[Node3D] = []
	for u in _explore_spawned_units:
		if is_instance_valid(u) and u.is_inside_tree():
			live.append(u)
	_explore_spawned_units = live


func get_explore_spawned_count() -> int:
	_prune_explore_spawned_units()
	return _explore_spawned_units.size()


func _compute_explore_spawn_ahead(dist: float = 5.5) -> Dictionary:
	var origin := _get_explore_start_pos()
	var fwd := Vector3(0.0, 0.0, -1.0)
	if is_instance_valid(_player_node):
		origin = _player_node.global_position
		var rig := _player_node.get_node_or_null("CameraRig")
		if rig != null and rig.has_method("get_flat_forward"):
			fwd = rig.call("get_flat_forward") as Vector3
		else:
			fwd = -_player_node.global_basis.z
		fwd.y = 0.0
		if fwd.length_squared() < 0.001:
			fwd = Vector3(0.0, 0.0, -1.0)
		else:
			fwd = fwd.normalized()

	var right := Vector3(-fwd.z, 0.0, fwd.x).normalized()
	var lane_idx := (_explore_spawn_uid % 3) - 1
	var lateral := right * (float(lane_idx) * 1.45)
	var desired := origin + fwd * dist + lateral

	# Avoid spawning inside walls by raycasting from player chest to desired point
	if is_inside_tree() and get_world_3d() != null and get_world_3d().direct_space_state != null:
		var space := get_world_3d().direct_space_state
		var wall_q := PhysicsRayQueryParameters3D.create(origin + Vector3(0.0, 1.15, 0.0), desired + Vector3(0.0, 1.15, 0.0), 1)
		var wall_hit := space.intersect_ray(wall_q)
		if not wall_hit.is_empty():
			var hp := wall_hit["position"] as Vector3
			var back := (hp - origin)
			back.y = 0.0
			var safe_d := maxf(2.0, back.length() - 1.05)
			desired = origin + (back.normalized() if back.length_squared() > 0.001 else fwd) * safe_d
			desired.y = origin.y
		# Snap onto exact floor/catwalk height underneath the spawn point
		var floor_q := PhysicsRayQueryParameters3D.create(desired + Vector3(0.0, 1.8, 0.0), desired + Vector3(0.0, -3.5, 0.0), 1)
		var floor_hit := space.intersect_ray(floor_q)
		if not floor_hit.is_empty():
			desired.y = (floor_hit["position"] as Vector3).y + 0.05

	var to_player := origin - desired
	to_player.y = 0.0
	var face_yaw := atan2(-to_player.x, -to_player.z) if to_player.length_squared() > 0.001 else atan2(fwd.x, fwd.z)
	return {"pos": desired, "yaw": face_yaw}


func explore_switch_player_team() -> String:
	if not GameConfig.is_sandbox_mode():
		return ""
	if GameConfig.is_debug_mode():
		return debug_toggle_player_team()
	var target_team := "trooper" if _player_team == "jedi" else "jedi"
	var spawn_pos := _get_explore_start_pos()
	var spawn_yaw := _get_explore_start_yaw()
	var saved_pitch := -0.14
	var outgoing := _player_node
	if is_instance_valid(outgoing):
		spawn_pos = outgoing.global_position
		spawn_yaw = outgoing.rotation.y
		var out_rig := outgoing.get_node_or_null("CameraRig")
		if out_rig != null:
			if "yaw" in out_rig:
				spawn_yaw = float(out_rig.get("yaw"))
			if "pitch" in out_rig:
				saved_pitch = float(out_rig.get("pitch"))
		var fs: Variant = outgoing.get("force") if "force" in outgoing else outgoing.get_node_or_null("ForceSystem")
		if fs != null and is_instance_valid(fs) and fs.has_method("cancel_all"):
			fs.call("cancel_all")
		if outgoing.has_method("set_first_person"):
			outgoing.call("set_first_person", false)
		_set_character_camera_active(outgoing, false)
		_jedi_nodes.erase(outgoing)
		_trooper_nodes.erase(outgoing)
		if outgoing is CollisionObject3D:
			(outgoing as CollisionObject3D).collision_layer = 0
			(outgoing as CollisionObject3D).collision_mask = 0
		outgoing.global_position = Vector3(0.0, -250.0, 0.0)
		outgoing.queue_free()
		_player_node = null

	_explore_spawn_uid += 1
	var new_unit: Node3D = null
	if target_team == "jedi":
		new_unit = _spawn_jedi(spawn_pos, spawn_yaw, GameConfig.player_jedi_profile.duplicate(true), true, 1, 0, "ExploreJedi_Player_%d" % _explore_spawn_uid)
	else:
		new_unit = _spawn_trooper(spawn_pos, spawn_yaw, true, 1, 0, "ExploreTrooper_Player_%d" % _explore_spawn_uid, GameConfig.player_trooper_skin)
	if new_unit == null:
		return ""
	_set_active_player(new_unit, target_team)
	var new_rig := new_unit.get_node_or_null("CameraRig")
	if new_rig != null and new_rig.has_method("set_yaw_pitch"):
		new_rig.call("set_yaw_pitch", spawn_yaw, saved_pitch)
		if new_rig.has_method("_update_transforms"):
			new_rig.call("_update_transforms", 0.0, true)
	AudioManager.play_2d("saber_ignite" if target_team == "jedi" else "weapon_swap", -8.0)
	return target_team


func explore_spawn_trooper(with_ai: bool = false, infinite_hp: bool = true) -> Node3D:
	if not GameConfig.is_sandbox_mode() or _trooper_scene == null:
		return null
	_prune_explore_spawned_units()
	var spot := _compute_explore_spawn_ahead(7.0 if with_ai else 5.2)
	_explore_spawn_uid += 1
	var tr := _trooper_scene.instantiate() as Node3D
	if tr == null:
		return null
	tr.name = "SandboxTrooper_%s_%d" % ["AI" if with_ai else "Dummy", _explore_spawn_uid]
	var clone_prof := GameConfig.get_map_npc_clone_profile(_get_map_id())
	_preconfigure_character(tr, "trooper", false, false, 0, "standard_501st", clone_prof)
	if "is_peaceful_npc" in tr:
		tr.set("is_peaceful_npc", false)
	tr.set("infinite_health", infinite_hp)
	_actors_root.add_child(tr)
	tr.global_position = spot["pos"] as Vector3
	tr.rotation.y = float(spot["yaw"])
	tr.add_to_group("trooper")
	tr.add_to_group("troopers")
	tr.add_to_group("character")
	tr.add_to_group("characters")
	_postconfigure_character(tr, false, false)
	if with_ai:
		_attach_ai(tr, _trooper_ai_script, "TrooperAI")
	_trooper_nodes.append(tr)
	_explore_spawned_units.append(tr)
	AudioManager.play_2d("weapon_swap", -10.0)
	return tr


func explore_spawn_jedi(infinite_hp: bool = true) -> Node3D:
	if not GameConfig.is_sandbox_mode() or _jedi_scene == null:
		return null
	_prune_explore_spawned_units()
	var spot := _compute_explore_spawn_ahead(5.5)
	_explore_spawn_uid += 1
	var prof := GameConfig.generate_random_jedi_profile(_rng, false)
	var j := _jedi_scene.instantiate() as Node3D
	if j == null:
		return null
	j.name = "SandboxJedi_%d" % _explore_spawn_uid
	_preconfigure_character(j, "jedi", false, false, 0)
	if "is_peaceful_npc" in j:
		j.set("is_peaceful_npc", false)
	if "ignite_on_spawn" in j:
		j.set("ignite_on_spawn", true)
	if "jedi_profile" in j:
		j.set("jedi_profile", prof)
	if "profile" in j:
		j.set("profile", prof)
	j.set("infinite_health", infinite_hp)
	_actors_root.add_child(j)
	j.global_position = spot["pos"] as Vector3
	j.rotation.y = float(spot["yaw"])
	j.add_to_group("jedi")
	j.add_to_group("character")
	j.add_to_group("characters")
	_postconfigure_character(j, false, false)
	_apply_jedi_profile(j, prof)
	_jedi_nodes.append(j)
	_explore_spawned_units.append(j)
	AudioManager.play_2d("saber_ignite", -10.0)
	return j


func explore_set_spawned_infinite_hp(enabled: bool) -> void:
	_explore_infinite_hp = enabled
	_prune_explore_spawned_units()
	for u in _explore_spawned_units:
		if "infinite_health" in u:
			u.set("infinite_health", enabled)
		if enabled and "max_health" in u and "health" in u and not bool(u.get("is_dead")):
			u.set("health", float(u.get("max_health")))
	if GameConfig.is_debug_mode():
		for u in _jedi_nodes + _trooper_nodes:
			if is_instance_valid(u) and u != _player_node and "infinite_health" in u:
				u.set("infinite_health", enabled)


func explore_refill_player() -> void:
	if not is_instance_valid(_player_node):
		return
	if _player_node.has_method("force_recover_upright"):
		_player_node.call("force_recover_upright")
	if "is_dead" in _player_node:
		_player_node.set("is_dead", false)
	if "max_health" in _player_node and "health" in _player_node:
		var mh := float(_player_node.get("max_health"))
		_player_node.set("health", mh)
		if _player_node.has_signal("health_changed"):
			_player_node.emit_signal("health_changed", mh, mh)
	var fs: Variant = _player_node.get("force") if "force" in _player_node else _player_node.get_node_or_null("ForceSystem")
	if fs != null and is_instance_valid(fs):
		if fs.has_method("restore_energy"):
			fs.call("restore_energy", 100.0)
		elif "force_energy" in fs:
			fs.set("force_energy", 100.0)
	_player_was_dead = false
	AudioManager.play_2d("saber_ignite", -12.0)


func explore_clear_spawned_units() -> int:
	_prune_explore_spawned_units()
	var count := _explore_spawned_units.size()
	for u in _explore_spawned_units:
		_jedi_nodes.erase(u)
		_trooper_nodes.erase(u)
		if is_instance_valid(u):
			u.queue_free()
	_explore_spawned_units.clear()
	return count


static func reset_last_player_jedi_spawn_id() -> void:
	_last_player_jedi_spawn_id = ""


func get_last_match_jedi_spawn_ids() -> Array[String]:
	return _last_match_jedi_spawn_ids.duplicate()


## Returns all bright, well-lit, non-dark Jedi spawn points for the active map.
## Guarantees zero spawns inside dark_stealth_zones, black_vault_zones, or subterranean rooms (Y < -0.5).
func get_bright_jedi_spawn_pool() -> Array[Dictionary]:
	var pool: Array[Dictionary] = []
	var compact_temple := (_get_map_id() == "coruscant_temple" and GameConfig.is_compact_temple_arena())
	for sp in _jedi_spawns:
		var pos: Vector3 = sp["pos"] as Vector3
		if pos.y < -0.5:
			continue
		if is_position_in_dark_zone(pos) or is_position_in_black_vault(pos):
			continue
		if compact_temple and not _is_compact_core_pos(pos):
			continue
		pool.append(sp)
	if pool.is_empty():
		if _get_map_id() == "venator_hangar":
			pool.append({"id": "jedi_bridge_dais", "zone": "bridge_command", "pos": Vector3(0.0, 5.4, -52.5), "yaw": PI})
		else:
			pool.append({"id": "jedi_grand_hall_dais", "zone": "grand_hall", "pos": Vector3(0.0, 0.4, -29.5), "yaw": PI})
	return pool


func _select_randomized_jedi_match_spawns(count: int) -> Array[Dictionary]:
	var pool := get_bright_jedi_spawn_pool()
	# Fisher-Yates shuffle for genuine per-match variety across all bright wings
	for idx in range(pool.size() - 1, 0, -1):
		var j_idx := _rng.randi_range(0, idx)
		var tmp: Dictionary = pool[idx]
		pool[idx] = pool[j_idx]
		pool[j_idx] = tmp
	# Guarantee the local player's spawn (slot 0) never repeats back-to-back across matches
	if pool.size() > 1 and not _last_player_jedi_spawn_id.is_empty():
		if str(pool[0].get("id", "")) == _last_player_jedi_spawn_id:
			var alt := _rng.randi_range(1, pool.size() - 1)
			var swap_tmp: Dictionary = pool[0]
			pool[0] = pool[alt]
			pool[alt] = swap_tmp
	_last_player_jedi_spawn_id = str(pool[0].get("id", ""))
	var selected: Array[Dictionary] = []
	for i in count:
		selected.append(_get_spawn_entry(pool, i, Vector3(float(i - 1) * 3.0, 0.4, -12.0)))
	return selected


func _spawn_parked_explore_laat() -> void:
	if _laat_script == null or _laat_root == null:
		return
	var parked: Node3D = _laat_script.new() as Node3D
	if parked == null:
		return
	parked.name = "LAAT_ParkedShowcase"
	_laat_root.add_child(parked)
	if parked.has_method("configure_parked_showcase"):
		parked.call("configure_parked_showcase", Vector3(62.0, 0.0, 60.0), deg_to_rad(42.0), _is_quest_mobile)
	_active_laats.append(parked)


func _setup_navigation() -> void:
	var nav_path := _get_prebaked_navmesh_path()
	if ResourceLoader.exists(nav_path):
		var prebaked := load(nav_path) as NavigationMesh
		if prebaked != null:
			_nav_region.navigation_mesh = prebaked
			TrooperAI.set_nav_baked(true)
			return

	var nav_mesh := NavigationMesh.new()
	nav_mesh.agent_radius = 0.42
	nav_mesh.agent_height = 1.8
	nav_mesh.agent_max_climb = 0.55
	nav_mesh.agent_max_slope = 42.0
	nav_mesh.cell_size = 0.25
	nav_mesh.cell_height = 0.25
	nav_mesh.geometry_parsed_geometry_type = NavigationMesh.PARSED_GEOMETRY_STATIC_COLLIDERS
	nav_mesh.geometry_collision_mask = 1
	_nav_region.navigation_mesh = nav_mesh

	if DisplayServer.get_name() == "headless":
		# Lightweight flat walkable fallback polygon so headless tests never hang on baking
		nav_mesh.vertices = _get_nav_fallback_bounds()
		nav_mesh.add_polygon(PackedInt32Array([0, 1, 2, 3]))
		TrooperAI.set_nav_baked(true)
		return

	if not _nav_region.bake_finished.is_connected(_on_nav_bake_finished):
		_nav_region.bake_finished.connect(_on_nav_bake_finished)
	call_deferred("_bake_navmesh_deferred")


func _on_nav_bake_finished() -> void:
	TrooperAI.set_nav_baked(true)
	_validate_jedi_hiding_spots_on_navmesh()


func _bake_navmesh_deferred() -> void:
	if not is_instance_valid(_nav_region) or _nav_region.navigation_mesh == null:
		return
	_nav_region.bake_navigation_mesh(true)


# ------------------------------------------------------------------------------
# Ambient Night Wind & Distant Fire Audio
# ------------------------------------------------------------------------------

func _setup_ambient_audio() -> void:
	if DisplayServer.get_name() == "headless":
		return
	_add_looping_ambient("night_wind", -16.0)
	_add_looping_ambient("fire_crackle", -25.0)
	# v2.2.0 stereo beds (SFX_Loops): marble room tone + distant Coruscant battle wash (skipped until imported).
	_add_looping_ambient("ambient_temple_roomtone_stereo", -21.0)
	_add_looping_ambient("ambient_distant_battle_stereo", -24.0)


func _add_looping_ambient(sfx_name: String, volume_db: float) -> void:
	if AudioManager.has_method("has_sfx") and not AudioManager.has_sfx(sfx_name):
		return
	var player := AudioManager.create_looping_player_2d(sfx_name, self, volume_db)
	if player == null:
		return
	# Desync stereo beds so room tone / battle wash never phase-lock with other loops.
	var len_s := player.stream.get_length() if player.stream != null else 0.0
	player.play(randf_range(0.0, maxf(0.0, len_s - 0.05)) if sfx_name.begins_with("ambient_") else 0.0)
	_ambient_players.append(player)


# ------------------------------------------------------------------------------
# Match Startup, 4 Jedi + 28 Troopers Spawning & Respawn Handling
# ------------------------------------------------------------------------------

func _start_new_match() -> void:
	_clear_active_laats()
	TrooperAI.reset_squad()
	BattleDirectorScript.reset()
	_jedi_nodes.clear()
	_trooper_nodes.clear()
	_explore_spawned_units.clear()
	_explore_spawn_uid = 0
	_last_match_jedi_spawn_ids.clear()
	_char_mesh_cache.clear()
	_peer_assigned_actor.clear()
	_next_respawn_uid = 0
	_player_node = null
	_player_was_dead = false
	_player_team = GameConfig.preferred_team

	if GameConfig.is_debug_mode() and not NetworkManager.is_online:
		_start_debug_hangar_mode()
		return
	if GameConfig.is_explore_mode() and not NetworkManager.is_online:
		_start_explore_mode()
		return

	# Online clients wait for the Host's authoritative match snapshot instead of spawning local bots.
	if NetworkManager.is_online and not multiplayer.is_server():
		call_deferred("_request_client_join_snapshot")
		return

	var trooper_slots := GameConfig.get_effective_trooper_count(_is_quest_mobile)
	if NetworkManager.is_authority():
		MatchManager.start_match(
			GameConfig.TOTAL_JEDI_SLOTS,
			trooper_slots,
			GameConfig.trooper_kill_target
		)

	var local_peer_id: int = multiplayer.get_unique_id() if NetworkManager.is_online else 1
	var player_is_jedi: bool = (GameConfig.preferred_team == "jedi")

	# Spawn 4 Jedi with deterministic names Jedi_0..Jedi_3 across Host & Clients.
	# Canon blade-color-coupled defender squad: Blue Guardian, Green Consular (Archives), Yellow Sentinel (Temple Guard), White Shadow Lurker (Black Vault).
	var slot_blade_colors: Array[String] = [
		"orange" if _rng.randf() < 0.15 else "blue",
		"green",
		"yellow",
		"white",
	]
	var jedi_match_spawns := _select_randomized_jedi_match_spawns(GameConfig.TOTAL_JEDI_SLOTS)
	for i in GameConfig.TOTAL_JEDI_SLOTS:
		var is_local_player := player_is_jedi and i == 0
		var spawn_data: Dictionary = jedi_match_spawns[i]
		_last_match_jedi_spawn_ids.append(str(spawn_data.get("id", "jedi_spawn_%d" % i)))
		var profile: Dictionary = GameConfig.player_jedi_profile.duplicate(true) if is_local_player else GameConfig.generate_random_jedi_profile(_rng, GameConfig.npc_jedi_no_robes)
		if not is_local_player:
			profile["blade_color"] = slot_blade_colors[i % slot_blade_colors.size()]
			if str(profile["blade_color"]) == "yellow":
				profile["hilt"] = "sentinel"
			elif str(profile["blade_color"]) == "green":
				profile["hilt"] = "consular"
			elif str(profile["blade_color"]) == "white":
				profile["hilt"] = "slim"
			else:
				profile["hilt"] = "guardian"
		var jedi := _spawn_jedi(spawn_data["pos"], float(spawn_data["yaw"]), profile, is_local_player, local_peer_id if is_local_player else 0, i, "Jedi_%d" % i)
		if is_local_player and jedi != null:
			_peer_assigned_actor[local_peer_id] = jedi
			_set_active_player(jedi, "jedi")

	# Spawn configurable 501st Phase II Clone Troopers.
	# In live gameplay, keep the Exterior Terrace clean of idle trooper crowds at match start:
	# spawn only a human Trooper player on the ground (0 ground AI when playing Jedi) and
	# deliver all AI 501st troopers dynamically via Republic LAAT/i Gunship insertion waves!
	var use_opening_laat_waves := (DisplayServer.get_name() != "headless" or force_opening_laat_in_headless) and _laat_script != null
	if use_opening_laat_waves:
		_pending_laat_manifest.clear()
		var ai_to_fly := trooper_slots
		if not player_is_jedi:
			var p_slot: int = ALPHA_CENTER_ORDER[0] if not ALPHA_CENTER_ORDER.is_empty() else 0
			var p_spawn := _get_spawn_entry(_trooper_spawns, p_slot, Vector3(0.0, 0.1, 40.5))
			var p_trooper := _spawn_trooper(p_spawn["pos"], float(p_spawn["yaw"]), true, local_peer_id, 0, "Trooper_0")
			if p_trooper != null:
				_peer_assigned_actor[local_peer_id] = p_trooper
				_set_active_player(p_trooper, "trooper")
				ai_to_fly = maxi(0, trooper_slots - 1)
		for _k in ai_to_fly:
			_pending_laat_manifest.append({
				"is_player": false,
				"peer_id": 0,
			})
		_opening_laat_delay = -1.0
		_laat_wave_timer = 0.35 if ai_to_fly > 0 else LAAT_WAVE_INTERVAL_SEC
	else:
		for i in trooper_slots:
			var is_local_player := (not player_is_jedi) and i == 0
			var spawn_slot: int = ALPHA_CENTER_ORDER[i] if i < ALPHA_CENTER_ORDER.size() else i
			var spawn_data := _get_spawn_entry(_trooper_spawns, spawn_slot, Vector3(float((i % 7) - 3) * 3.0, 0.1, 30.5 + float(i / 7) * 4.0))
			var trooper := _spawn_trooper(spawn_data["pos"], float(spawn_data["yaw"]), is_local_player, local_peer_id if is_local_player else 0, i, "Trooper_%d" % i)
			if is_local_player and trooper != null:
				_peer_assigned_actor[local_peer_id] = trooper
				_set_active_player(trooper, "trooper")

	# Drain any clients that finished loading before Host finished spawning.
	if NetworkManager.is_online and multiplayer.is_server():
		var waiting: Dictionary = NetworkManager.consume_all_pending_arena_peers()
		for cid_key in waiting.keys():
			_on_peer_arena_ready(int(cid_key), waiting[cid_key] as Dictionary)

	if DisplayServer.get_name() != "headless":
		Input.mouse_mode = Input.MOUSE_MODE_CAPTURED
	_sync_knightfall_ring_to_active_sector()
	if DisplayServer.get_name() != "headless" and not NetworkManager.is_online and not XRManager.is_vr_active():
		_start_cinematic_intro()


func _request_client_join_snapshot() -> void:
	if not is_inside_tree() or not NetworkManager.is_online or multiplayer.is_server():
		return
	NetworkManager.notify_arena_ready(
		GameConfig.preferred_team,
		GameConfig.player_jedi_profile,
		GameConfig.player_trooper_skin,
		GameConfig.player_clone_profile,
		XRManager.is_vr_active()
	)


func _on_peer_arena_ready(cid: int, prefs: Dictionary) -> void:
	if not NetworkManager.is_online or not multiplayer.is_server() or cid <= 1:
		return
	var consumed := NetworkManager.consume_pending_arena_peer(cid)
	var use_prefs := prefs if not prefs.is_empty() else consumed
	var pref_team := str(use_prefs.get("team", "trooper"))
	var pref_jedi_profile: Dictionary = GameConfig.sanitize_jedi_profile(use_prefs.get("jedi_profile", {}))
	var pref_skin := str(use_prefs.get("trooper_skin", "standard_501st"))
	var pref_clone_profile: Dictionary = GameConfig.sanitize_clone_profile(use_prefs.get("clone_profile", {}))

	var assigned: Node3D = null
	if _peer_assigned_actor.has(cid):
		var ex_raw: Variant = _peer_assigned_actor[cid]
		if is_instance_valid(ex_raw):
			var existing := ex_raw as Node3D
			if existing != null and _is_character_alive(existing):
				assigned = existing

	if assigned == null:
		if pref_team == "jedi":
			for j in _jedi_nodes:
				if is_instance_valid(j) and _is_character_alive(j) and not bool(j.get("is_player_controlled")) and int(j.get("peer_id")) == 0:
					assigned = j
					break
		if assigned == null:
			for t in _trooper_nodes:
				if is_instance_valid(t) and _is_character_alive(t) and not bool(t.get("is_player_controlled")) and int(t.get("peer_id")) == 0:
					assigned = t
					break
		if assigned == null:
			_next_respawn_uid += 1
			var spawn_data := _pick_safe_trooper_spawn()
			assigned = _spawn_trooper(
				spawn_data["pos"],
				float(spawn_data["yaw"]),
				true,
				cid,
				_next_respawn_uid,
				"Trooper_R_%d" % _next_respawn_uid,
				pref_skin
			)
			if assigned != null:
				var consumed_queued_ai := false
				for qi in _pending_laat_manifest.size():
					if not bool(_pending_laat_manifest[qi].get("is_player", false)):
						_pending_laat_manifest.remove_at(qi)
						consumed_queued_ai = true
						break
				if not consumed_queued_ai:
					MatchManager.adjust_trooper_alive(1)
				for other_id in NetworkManager.connected_peers:
					if other_id != 1 and other_id != cid:
						rpc_id(other_id, "_rpc_spawn_actor", _serialize_actor(assigned))

	if assigned != null:
		var assigned_team := str(assigned.get("team"))
		_detach_ai(assigned)
		assigned.set("peer_id", cid)
		assigned.set("is_player_controlled", true)
		if "is_player" in assigned:
			assigned.set("is_player", true)
		if "is_local_player" in assigned:
			assigned.set("is_local_player", false)
		if "is_bot" in assigned:
			assigned.set("is_bot", false)
		if "jedi_ai_override" in assigned:
			assigned.set("jedi_ai_override", false)
		if assigned.has_method("set_player_controlled"):
			assigned.call("set_player_controlled", true)
		_set_character_camera_active(assigned, false)
		var out_profile: Dictionary = {}
		var out_skin := ""
		if assigned_team == "jedi":
			out_profile = pref_jedi_profile
			_apply_jedi_profile(assigned, out_profile)
		else:
			out_skin = pref_skin
			out_profile = pref_clone_profile
			if assigned.has_method("apply_clone_profile"):
				assigned.call("apply_clone_profile", pref_clone_profile)
			elif assigned.has_method("apply_clone_skin"):
				assigned.call("apply_clone_skin", out_skin)
		_peer_assigned_actor[cid] = assigned
		for other_id in NetworkManager.connected_peers:
			if other_id != 1 and other_id != cid:
				rpc_id(other_id, "_rpc_assign_actor_owner", String(assigned.name), cid, true, out_profile, out_skin)

	var match_state := {
		"jedi_alive": MatchManager.jedi_alive,
		"jedi_reinforcements": MatchManager.jedi_reinforcements,
		"trooper_alive": MatchManager.trooper_alive,
		"trooper_kills": MatchManager.trooper_kills,
		"kill_target": MatchManager.kill_target,
		"match_active": MatchManager.match_active,
		"elapsed_time": MatchManager.elapsed_time,
	}
	var actors_arr: Array = []
	for raw_child: Variant in _actors_root.get_children():
		if is_instance_valid(raw_child) and raw_child is Node3D and not (raw_child as Node3D).is_queued_for_deletion():
			actors_arr.append(_serialize_actor(raw_child as Node3D))
	rpc_id(cid, "_rpc_receive_match_snapshot", match_state, actors_arr)


func _on_peer_left(left_peer_id: int) -> void:
	if not NetworkManager.is_authority():
		return
	MatchManager.cancel_pending_respawns_for_peer(left_peer_id)
	for i in _pending_laat_manifest.size():
		if int(_pending_laat_manifest[i].get("peer_id", 0)) == left_peer_id:
			_pending_laat_manifest[i]["is_player"] = false
			_pending_laat_manifest[i]["peer_id"] = 0
	for sid in _laat_inflight_manifest.keys():
		var arr: Array = _laat_inflight_manifest[sid]
		for j in arr.size():
			if int(arr[j].get("peer_id", 0)) == left_peer_id:
				arr[j]["is_player"] = false
				arr[j]["peer_id"] = 0
	if not _peer_assigned_actor.has(left_peer_id):
		return
	var unit_raw: Variant = _peer_assigned_actor[left_peer_id]
	_peer_assigned_actor.erase(left_peer_id)
	if not is_instance_valid(unit_raw):
		return
	var unit := unit_raw as Node3D
	if unit == null or unit.is_queued_for_deletion():
		return
	unit.set("peer_id", 0)
	unit.set("is_player_controlled", false)
	if "is_player" in unit:
		unit.set("is_player", false)
	if "is_local_player" in unit:
		unit.set("is_local_player", false)
	if "is_bot" in unit:
		unit.set("is_bot", true)
	if unit.has_method("set_player_controlled"):
		unit.call("set_player_controlled", false)
	if _is_character_alive(unit):
		var ut := str(unit.get("team"))
		if ut == "jedi":
			_attach_ai(unit, _jedi_ai_script, "JediAI")
		else:
			_attach_ai(unit, _trooper_ai_script, "TrooperAI")
	if NetworkManager.is_online:
		rpc("_rpc_assign_actor_owner", String(unit.name), 0, false, {}, "")


func _on_server_disconnected() -> void:
	GameConfig.clear_gameplay_input_blocks()
	get_tree().paused = false
	if DisplayServer.get_name() != "headless":
		Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	SceneTransition.transition_to_scene("res://scenes/ui/main_menu.tscn", "MAIN MENU", "Returning to Coruscant...")


func _serialize_actor(node: Node3D) -> Dictionary:
	var ut := str(node.get("team"))
	var saber_lit := false
	var saber: Node = (node.get("lightsaber") as Node) if "lightsaber" in node else node.find_child("Lightsaber", true, false)
	if saber != null and "is_ignited" in saber:
		saber_lit = bool(saber.get("is_ignited"))
	var snap: Dictionary = {
		"name": String(node.name),
		"team": ut,
		"pos": node.global_position,
		"yaw": node.rotation.y,
		"hp": float(node.get("health")) if "health" in node else 100.0,
		"is_dead": (node.get("is_dead") == true) if "is_dead" in node else false,
		"is_player_controlled": (node.get("is_player_controlled") == true) if "is_player_controlled" in node else false,
		"peer_id": int(node.get("peer_id")) if "peer_id" in node else 0,
		"jedi_profile": (node.get("jedi_profile") as Dictionary).duplicate(true) if (ut == "jedi" and node.get("jedi_profile") is Dictionary) else {},
		"clone_profile": (node.get("clone_profile") as Dictionary).duplicate(true) if (ut == "trooper" and node.get("clone_profile") is Dictionary) else {},
		"trooper_skin_id": str(node.get("trooper_skin_id")) if ut == "trooper" else "",
		"saber_ignited": saber_lit,
		"is_vr_peer": (node.get("is_remote_vr_player") == true) or (node.get("vr_rig") != null),
	}
	if NetworkManager != null and NetworkManager.has_method("serialize_actor_combat_snapshot"):
		var csnap: Dictionary = NetworkManager.serialize_actor_combat_snapshot(node)
		for k in csnap.keys():
			snap[k] = csnap[k]
	return snap


func _instantiate_snapshot_actor(data: Dictionary) -> Node3D:
	var aname := str(data.get("name", ""))
	if aname.is_empty():
		return null
	var existing := _actors_root.get_node_or_null(aname) as Node3D
	if existing != null:
		return existing
	var ut := str(data.get("team", "trooper"))
	var pos: Vector3 = data.get("pos", Vector3.ZERO)
	var yaw := float(data.get("yaw", 0.0))
	var hp := float(data.get("hp", 100.0))
	var dead := bool(data.get("is_dead", false))
	var human := bool(data.get("is_player_controlled", false))
	var pid := int(data.get("peer_id", 0))
	var local_id := multiplayer.get_unique_id() if NetworkManager.is_online else 1
	var is_local := human and pid == local_id
	var unit: Node3D = null
	if ut == "jedi":
		var prof: Dictionary = data.get("jedi_profile", {})
		unit = _spawn_jedi(pos, yaw, prof, human, pid, 0, aname)
		if unit != null and bool(data.get("saber_ignited", false)):
			var s: Node = (unit.get("lightsaber") as Node) if "lightsaber" in unit else unit.find_child("Lightsaber", true, false)
			if s != null and s.has_method("ignite"):
				s.call("ignite", true)
	else:
		var skin := str(data.get("trooper_skin_id", "standard_501st"))
		var cprof: Dictionary = data.get("clone_profile", {}) if data.get("clone_profile") is Dictionary else {}
		unit = _spawn_trooper(pos, yaw, human, pid, 0, aname, skin, cprof)
	if unit == null:
		return null
	if (data.get("is_vr_peer", false) == true) and not is_local and "is_remote_vr_player" in unit:
		unit.set("is_remote_vr_player", true)
	unit.set("health", hp)
	if NetworkManager != null and NetworkManager.has_method("apply_actor_combat_snapshot"):
		NetworkManager.apply_actor_combat_snapshot(unit, data, false)
	if dead:
		unit.set("is_dead", true)
		unit.collision_layer = 0
		unit.collision_mask = 0
	if is_local and not dead:
		_set_active_player(unit, ut)
	return unit


@rpc("any_peer", "call_remote", "reliable")
func _rpc_receive_match_snapshot(match_state: Dictionary, actors_arr: Array) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	for child in _actors_root.get_children():
		_actors_root.remove_child(child)
		child.queue_free()
	_jedi_nodes.clear()
	_trooper_nodes.clear()
	_explore_spawned_units.clear()
	_explore_spawn_uid = 0
	_last_match_jedi_spawn_ids.clear()
	_char_mesh_cache.clear()
	_player_node = null
	_player_was_dead = false

	MatchManager.apply_remote_snapshot(
		int(match_state.get("jedi_alive", 4)),
		int(match_state.get("trooper_alive", GameConfig.DEFAULT_TROOPER_COUNT)),
		int(match_state.get("trooper_kills", 0)),
		int(match_state.get("kill_target", GameConfig.trooper_kill_target)),
		bool(match_state.get("match_active", true)),
		float(match_state.get("elapsed_time", 0.0)),
		int(match_state.get("jedi_reinforcements", MatchManager.DEFAULT_JEDI_REINFORCEMENTS))
	)
	for entry in actors_arr:
		if entry is Dictionary:
			_instantiate_snapshot_actor(entry)
	if DisplayServer.get_name() != "headless":
		Input.mouse_mode = Input.MOUSE_MODE_CAPTURED
	_sync_knightfall_ring_to_active_sector()
	if DisplayServer.get_name() != "headless" and not NetworkManager.is_online and not XRManager.is_vr_active():
		_start_cinematic_intro()


@rpc("any_peer", "call_remote", "reliable")
func _rpc_spawn_actor(data: Dictionary) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	var unit := _instantiate_snapshot_actor(data)
	if unit != null:
		var local_id := multiplayer.get_unique_id() if NetworkManager.is_online else 1
		if bool(data.get("is_player_controlled", false)) and int(data.get("peer_id", 0)) == local_id:
			if is_instance_valid(_hud) and _hud.has_method("hide_respawn_countdown"):
				_hud.call("hide_respawn_countdown")
			AudioManager.play_2d("flashlight_click", -8.0)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_despawn_actor(actor_name: String) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	var node := _actors_root.get_node_or_null(actor_name) as Node3D
	if node == null or not is_instance_valid(node):
		return
	_jedi_nodes.erase(node)
	_trooper_nodes.erase(node)
	_char_mesh_cache.erase(node.get_instance_id())
	var rs: Variant = node.get("ragdoll_system")
	if rs != null and is_instance_valid(rs):
		rs.call("cleanup")
	node.queue_free()


@rpc("any_peer", "call_remote", "reliable")
func _rpc_assign_actor_owner(actor_name: String, new_peer_id: int, human: bool, jedi_profile: Dictionary, skin_id: String) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	var node := _actors_root.get_node_or_null(actor_name) as Node3D
	if node == null or not is_instance_valid(node):
		return
	_detach_ai(node)
	var local_id := multiplayer.get_unique_id() if NetworkManager.is_online else 1
	var is_local := human and new_peer_id == local_id
	node.set("peer_id", new_peer_id)
	node.set("is_player_controlled", human)
	if "is_player" in node:
		node.set("is_player", human)
	if "is_local_player" in node:
		node.set("is_local_player", is_local)
	if "is_bot" in node:
		node.set("is_bot", not human)
	if node.has_method("set_player_controlled"):
		node.call("set_player_controlled", human)
	if str(node.get("team")) == "jedi" and not jedi_profile.is_empty():
		_apply_jedi_profile(node, jedi_profile)
	elif str(node.get("team")) == "trooper":
		if not jedi_profile.is_empty() and node.has_method("apply_clone_profile"):
			node.call("apply_clone_profile", jedi_profile)
		elif not skin_id.is_empty() and node.has_method("apply_clone_skin"):
			node.call("apply_clone_skin", skin_id)
	if is_local:
		_set_active_player(node, str(node.get("team")))
	else:
		_set_character_camera_active(node, false)


func broadcast_deflected_bolt(origin: Vector3, new_dir: Vector3, deflector_name: String, perfect: bool, exclude_peer_id: int = 0) -> void:
	if not (NetworkManager.is_online and multiplayer.is_server() and is_inside_tree()):
		return
	if exclude_peer_id <= 1:
		rpc("_rpc_spawn_deflected_bolt", origin, new_dir, deflector_name, perfect)
	else:
		for cid in NetworkManager.connected_peers:
			if cid != 1 and cid != exclude_peer_id:
				rpc_id(cid, "_rpc_spawn_deflected_bolt", origin, new_dir, deflector_name, perfect)


## VR Client -> Server authoritative physical lightsaber bolt deflection RPC (VR <-> Non-VR Cross-Play).
func request_vr_deflected_bolt(origin: Vector3, new_dir: Vector3, deflector_name: String, perfect: bool) -> void:
	if not (NetworkManager.is_online and not multiplayer.is_server() and is_inside_tree()):
		return
	rpc_id(1, "_rpc_request_vr_deflect", origin, new_dir.normalized(), deflector_name, perfect)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_request_vr_deflect(origin: Vector3, new_dir: Vector3, deflector_name: String, perfect: bool) -> void:
	if not multiplayer.is_server() or _actors_root == null:
		return
	var sender := multiplayer.get_remote_sender_id()
	var deflector := _actors_root.get_node_or_null(deflector_name) as CharacterBase
	if deflector == null or deflector.is_dead or deflector.team != "jedi":
		return
	if deflector.get_simulation_peer_id() != sender:
		return
	# Reject spoofed distant origins (> 3.2 m from the Jedi's body).
	if origin.distance_to(deflector.get_chest_position()) > 3.2:
		return
	var safe_dir := new_dir.normalized() if new_dir.length_squared() > 0.0001 else deflector.get_facing_direction()
	var bolt_script := load("res://scripts/combat/blaster_bolt.gd") as Script
	if bolt_script == null:
		return
	var bolt := bolt_script.call("create", self, origin + safe_dir * 0.22, safe_dir, deflector, "jedi") as Node3D
	if bolt == null:
		return
	bolt.set("is_remote_visual", false)
	bolt.set("was_deflected", true)
	bolt.set("is_perfect_deflect", perfect)
	if perfect:
		bolt.set("speed", float(bolt_script.get("PERFECT_SPEED")))
		bolt.set("damage", float(bolt_script.get("PERFECT_DAMAGE")))
		AudioManager.play_3d("blaster_deflect_perfect", origin, -1.0)
	else:
		AudioManager.play_3d("blaster_deflect", origin, -2.0)
	broadcast_deflected_bolt(origin, safe_dir, deflector_name, perfect, sender)


@rpc("any_peer", "call_remote", "unreliable")
func _rpc_spawn_deflected_bolt(origin: Vector3, new_dir: Vector3, deflector_name: String, perfect: bool) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	var deflector := _actors_root.get_node_or_null(deflector_name) as Node3D
	var bolt_script := load("res://scripts/combat/blaster_bolt.gd") as Script
	if bolt_script == null:
		return
	var bolt := bolt_script.call("create", self, origin, new_dir, deflector, "jedi") as Node3D
	if bolt == null:
		return
	bolt.set("is_remote_visual", true)
	bolt.set("was_deflected", true)
	bolt.set("is_perfect_deflect", perfect)
	if perfect:
		bolt.set("speed", float(bolt_script.get("PERFECT_SPEED")))
		AudioManager.play_3d("blaster_deflect_perfect", origin, -1.0)
	else:
		AudioManager.play_3d("blaster_deflect", origin, -2.0)


func _detach_ai(unit: Node3D) -> void:
	for ai_name in ["JediAI", "TrooperAI"]:
		var ai_node := unit.get_node_or_null(ai_name)
		if ai_node != null:
			unit.remove_child(ai_node)
			ai_node.queue_free()


func _sync_trooper_count_live() -> void:
	if GameConfig.is_sandbox_mode() or not MatchManager.match_active or not NetworkManager.is_authority():
		return
	var perm_fallen_jedi := maxi(0, GameConfig.TOTAL_JEDI_SLOTS - MatchManager.jedi_alive - MatchManager._count_pending_jedi_respawns())
	var desired := GameConfig.get_effective_trooper_count(_is_quest_mobile) + perm_fallen_jedi
	var alive_troopers := get_trooper_nodes()
	var current := alive_troopers.size() + MatchManager.get_pending_respawn_count() + _count_inflight_laat_slots()
	if desired > current:
		var to_add := desired - current
		var added := 0
		for k in to_add:
			_next_respawn_uid += 1
			var spawn_data := _pick_safe_trooper_spawn()
			var t := _spawn_trooper(spawn_data["pos"], float(spawn_data["yaw"]), false, 0, _next_respawn_uid, "Trooper_R_%d" % _next_respawn_uid)
			if t != null:
				added += 1
				if NetworkManager.is_online and multiplayer.is_server():
					rpc("_rpc_spawn_actor", _serialize_actor(t))
		if added > 0:
			MatchManager.adjust_trooper_alive(added)
	elif desired < current:
		var to_remove := current - desired
		var ref_pos := _player_node.global_position if is_instance_valid(_player_node) else Vector3.ZERO
		var candidates: Array[Dictionary] = []
		for raw_t: Variant in alive_troopers:
			if not is_instance_valid(raw_t):
				continue
			var t := raw_t as Node3D
			if t != null and t != _player_node and int(t.get("peer_id")) == 0:
				var d2 := t.global_position.distance_squared_to(ref_pos)
				if not is_nan(d2) and not is_inf(d2):
					candidates.append({"node": t, "d2": d2})
		candidates.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["d2"]) > float(b["d2"]))
		var removed := 0
		for i in mini(to_remove, candidates.size()):
			var v_raw: Variant = candidates[i]["node"]
			if not is_instance_valid(v_raw):
				continue
			var victim := v_raw as Node3D
			if victim == null:
				continue
			var vname := String(victim.name)
			_trooper_nodes.erase(victim)
			_char_mesh_cache.erase(victim.get_instance_id())
			var rs: Variant = victim.get("ragdoll_system")
			if rs != null and is_instance_valid(rs):
				rs.call("cleanup")
			victim.queue_free()
			if NetworkManager.is_online and multiplayer.is_server():
				rpc("_rpc_despawn_actor", vname)
			removed += 1
		if removed > 0:
			MatchManager.adjust_trooper_alive(-removed)


func _get_spawn_entry(spawns: Array[Dictionary], index: int, fallback_pos: Vector3) -> Dictionary:
	if spawns.is_empty():
		return {"pos": fallback_pos, "yaw": 0.0}
	var base: Dictionary = spawns[index % spawns.size()]
	var pos: Vector3 = base["pos"]
	# Slight spiral offset if wrapping around more units than authored spawns
	var lap: int = index / spawns.size()
	if lap > 0:
		var angle := float(index) * 1.15
		pos += Vector3(cos(angle) * 1.6 * float(lap), 0.0, sin(angle) * 1.6 * float(lap))
	return {"id": str(base.get("id", "spawn_%d" % index)), "zone": str(base.get("zone", "")), "pos": pos, "yaw": float(base.get("yaw", 0.0))}


func _spawn_jedi(spawn_pos: Vector3, yaw: float, profile: Dictionary, is_human_unit: bool, peer_id: int, slot_idx: int, forced_name: String = "") -> Node3D:
	if _jedi_scene == null:
		return null
	var jedi := _jedi_scene.instantiate() as Node3D
	if jedi == null:
		return null

	var local_peer_id: int = multiplayer.get_unique_id() if NetworkManager.is_online else 1
	var is_local_unit := is_human_unit and (not NetworkManager.is_online or peer_id == local_peer_id)
	jedi.name = forced_name if not forced_name.is_empty() else "Jedi_%d" % slot_idx
	_preconfigure_character(jedi, "jedi", is_human_unit, is_local_unit, peer_id)
	var blade_color_id := str(profile.get("blade_color", "blue")).strip_edges().to_lower()
	if not is_human_unit and (blade_color_id == "white" or slot_idx % 4 == 1 or slot_idx % 4 == 3) and "ignite_on_spawn" in jedi:
		jedi.set("ignite_on_spawn", false)
	if "jedi_profile" in jedi:
		jedi.set("jedi_profile", profile)
	if "profile" in jedi:
		jedi.set("profile", profile)

	_actors_root.add_child(jedi)
	jedi.global_position = spawn_pos
	jedi.rotation.y = yaw
	jedi.add_to_group("jedi")
	jedi.add_to_group("character")
	jedi.add_to_group("characters")

	_postconfigure_character(jedi, is_human_unit, is_local_unit)
	if is_local_unit:
		_align_character_camera_yaw(jedi, yaw)
	_apply_jedi_profile(jedi, profile)
	if jedi.has_signal("died") and not jedi.is_connected("died", _on_actor_died):
		jedi.connect("died", _on_actor_died)

	if NetworkManager.is_authority() and not is_human_unit:
		var ai_node := _attach_ai(jedi, _jedi_ai_script, "JediAI")
		if ai_node != null:
			if ai_node.has_method("configure_from_blade_color"):
				ai_node.call("configure_from_blade_color", blade_color_id, slot_idx)
			elif ai_node.has_method("configure_slot"):
				ai_node.call("configure_slot", slot_idx)

	_jedi_nodes.append(jedi)
	return jedi


func _spawn_trooper(spawn_pos: Vector3, yaw: float, is_human_unit: bool, peer_id: int, slot_idx: int, forced_name: String = "", forced_skin_id: String = "", forced_clone_profile: Dictionary = {}) -> Node3D:
	if _trooper_scene == null:
		return null
	var trooper := _trooper_scene.instantiate() as Node3D
	if trooper == null:
		return null

	var local_peer_id: int = multiplayer.get_unique_id() if NetworkManager.is_online else 1
	var is_local_unit := is_human_unit and (not NetworkManager.is_online or peer_id == local_peer_id)
	trooper.name = forced_name if not forced_name.is_empty() else "Trooper_%d" % slot_idx
	_preconfigure_character(trooper, "trooper", is_human_unit, is_local_unit, peer_id, forced_skin_id, forced_clone_profile)

	_actors_root.add_child(trooper)
	trooper.global_position = spawn_pos
	trooper.rotation.y = yaw
	trooper.add_to_group("trooper")
	trooper.add_to_group("troopers")
	trooper.add_to_group("character")
	trooper.add_to_group("characters")

	_postconfigure_character(trooper, is_human_unit, is_local_unit)
	if is_local_unit:
		_align_character_camera_yaw(trooper, yaw)
	if trooper.has_signal("died") and not trooper.is_connected("died", _on_actor_died):
		trooper.connect("died", _on_actor_died)

	if NetworkManager.is_authority() and not is_human_unit:
		_attach_ai(trooper, _trooper_ai_script, "TrooperAI")

	_trooper_nodes.append(trooper)
	return trooper


func _preconfigure_character(unit: Node3D, team_name: String, is_human_unit: bool, is_local_unit: bool, peer_id: int, forced_skin_id: String = "", forced_clone_profile: Dictionary = {}) -> void:
	if "team" in unit:
		unit.set("team", team_name)
	if "is_player_controlled" in unit:
		unit.set("is_player_controlled", is_human_unit)
	if "is_player" in unit:
		unit.set("is_player", is_human_unit)
	if "is_local_player" in unit:
		unit.set("is_local_player", is_local_unit)
	if "is_bot" in unit:
		unit.set("is_bot", not is_human_unit)
	if "peer_id" in unit:
		unit.set("peer_id", peer_id)
	if team_name == "trooper":
		# Coruscant Jedi Temple map: AI NPC troopers ALWAYS deploy in canonical 501st Legion armor.
		# Only human players carry their modular custom armor/gear loadout.
		if "trooper_skin_id" in unit:
			unit.set("trooper_skin_id", "standard_501st")
		if "clone_profile" in unit:
			if not forced_clone_profile.is_empty():
				unit.set("clone_profile", GameConfig.sanitize_clone_profile(forced_clone_profile))
			elif is_local_unit:
				unit.set("clone_profile", GameConfig.sanitize_clone_profile(GameConfig.player_clone_profile))
			else:
				unit.set("clone_profile", GameConfig.get_map_npc_clone_profile("coruscant_temple"))


func _postconfigure_character(unit: Node3D, is_human_unit: bool, is_local_unit: bool) -> void:
	if unit.has_method("set_is_player"):
		unit.call("set_is_player", is_human_unit)
	if unit.has_method("set_player_controlled"):
		unit.call("set_player_controlled", is_human_unit)
	_set_character_camera_active(unit, is_local_unit)


func _apply_jedi_profile(jedi: Node3D, profile: Dictionary) -> void:
	if jedi.has_method("apply_profile"):
		jedi.call("apply_profile", profile)
		return

	var appearance := jedi.get_node_or_null("VisualRoot/JediAppearance")
	if appearance != null:
		if appearance.has_method("apply_profile"):
			appearance.call("apply_profile", profile)
		elif appearance.has_method("apply_customization"):
			appearance.call("apply_customization", profile)

	var saber: Node = (jedi.get("lightsaber") as Node) if "lightsaber" in jedi else jedi.find_child("Lightsaber", true, false)
	if saber != null:
		if saber.has_method("apply_profile"):
			saber.call("apply_profile", profile)
		else:
			var hilt_id := str(profile.get("hilt", "guardian"))
			var color_id := str(profile.get("blade_color", "blue"))
			var blade_col := GameConfig.get_blade_color(color_id)
			if saber.has_method("set_hilt"):
				saber.call("set_hilt", hilt_id)
			if saber.has_method("set_blade_color_id"):
				saber.call("set_blade_color_id", color_id)
			elif saber.has_method("set_blade_color"):
				saber.call("set_blade_color", blade_col)


func _attach_ai(unit: Node3D, ai_script: Script, ai_node_name: String) -> Node:
	if ai_script == null:
		return null
	var existing := unit.get_node_or_null(ai_node_name)
	if existing != null:
		return existing
	var ai := Node.new()
	ai.name = ai_node_name
	ai.set_script(ai_script)
	unit.add_child(ai)
	return ai


func _on_actor_died(actor: Node, _killer: Node) -> void:
	if not NetworkManager.is_authority():
		return
	var pos := (actor as Node3D).global_position if (is_instance_valid(actor) and actor is Node3D) else Vector3.ZERO
	BattleDirectorScript.report_event("kill", pos)
	if is_instance_valid(actor) and actor.is_in_group("trooper"):
		if actor.get_node_or_null("TrooperAI") == null:
			# Human Clone Trooper death: also alert nearby 501st AI squadmates for regroup logic.
			TrooperAI.notify_ally_killed(pos)


func _set_character_camera_active(unit: Node3D, active: bool) -> void:
	if not is_instance_valid(unit):
		return
	var cam_active := active and not XRManager.is_vr_active()
	var rig := unit.get_node_or_null("CameraRig")
	if rig != null:
		if rig.has_method("set_active"):
			rig.call("set_active", cam_active)
		elif "active" in rig:
			rig.set("active", cam_active)
		elif "enabled" in rig:
			rig.set("enabled", cam_active)
	var cam := unit.get_node_or_null("CameraRig/SpringArm3D/Camera3D") as Camera3D
	if cam != null:
		cam.current = cam_active
		if cam_active:
			cam.make_current()


func _set_active_player(unit: Node3D, team_name: String) -> void:
	if is_instance_valid(_player_node) and _player_node != unit:
		_set_character_camera_active(_player_node, false)
		if _player_node.has_method("set_player_controlled"):
			_player_node.call("set_player_controlled", false)
		elif "is_player_controlled" in _player_node:
			_player_node.set("is_player_controlled", false)
		if "is_player" in _player_node:
			_player_node.set("is_player", false)
		if "is_local_player" in _player_node:
			_player_node.set("is_local_player", false)

	_player_node = unit
	_player_team = team_name
	_player_was_dead = false
	_set_character_camera_active(unit, true)
	_align_character_camera_yaw(unit, unit.rotation.y)
	if team_name == "trooper" and not XRManager.is_vr_active() and unit.has_method("set_first_person"):
		unit.call("set_first_person", bool(GameConfig.trooper_first_person))

	if XRManager.is_vr_active() and unit is CharacterBase:
		if _vr_rig == null or not is_instance_valid(_vr_rig):
			var rig_script := load("res://scripts/vr/vr_player_rig.gd") as Script
			if rig_script != null:
				_vr_rig = rig_script.new() as Node3D
				_vr_rig.name = "VRPlayerRig"
				add_child(_vr_rig)
		if _vr_rig != null and _vr_rig.has_method("bind_to_character"):
			_vr_rig.call("bind_to_character", unit)

	if is_instance_valid(_hud) and _hud.has_method("bind_player"):
		_hud.call("bind_player", unit, team_name)
	player_changed.emit(unit)


func _monitor_player_vitality() -> void:
	if GameConfig.is_explore_mode():
		if is_instance_valid(_player_node) and not _is_character_alive(_player_node):
			explore_refill_player()
		return
	if GameConfig.is_sandbox_mode() or not MatchManager.match_active:
		return
	if _player_was_dead:
		return
	if not is_instance_valid(_player_node) or not _is_character_alive(_player_node):
		_player_was_dead = true
		var local_peer_id: int = multiplayer.get_unique_id() if NetworkManager.is_online else 1
		var will_reinforce_jedi := _player_team == "jedi" and (MatchManager.jedi_reinforcements > 0 or MatchManager.has_pending_jedi_respawn_for_peer(local_peer_id))
		if will_reinforce_jedi:
			if is_instance_valid(_hud) and _hud.has_method("show_respawn_countdown"):
				_hud.call("show_respawn_countdown", MatchManager.JEDI_REINFORCE_RESPAWN_DELAY, "")
			return
		var delay := MatchManager.JEDI_RESPAWN_DELAY if _player_team == "jedi" else MatchManager.TROOPER_RESPAWN_DELAY
		var wave_active := (DisplayServer.get_name() != "headless" or force_laat_wave_in_headless) and _laat_script != null
		var est_wait := (delay + _laat_wave_timer) if wave_active else delay
		var prefix := "Next LAAT/i Wave in %d..." if wave_active else ""
		if is_instance_valid(_hud) and _hud.has_method("show_respawn_countdown"):
			_hud.call("show_respawn_countdown", est_wait, prefix)


func _on_respawn_requested(team_to_spawn: String, is_player_respawn: bool, peer_id: int) -> void:
	if not MatchManager.match_active or not NetworkManager.is_authority():
		return
	if team_to_spawn == "jedi":
		_spawn_jedi_reinforcement_respawn(is_player_respawn, peer_id)
		return
	# Collect ALL fallen AI troopers and respawning human players into the dynamic LAAT/i wave.
	if (DisplayServer.get_name() != "headless" or force_laat_wave_in_headless) and _laat_script != null:
		_pending_laat_manifest.append({
			"is_player": is_player_respawn,
			"peer_id": peer_id,
		})
		var local_peer_id: int = multiplayer.get_unique_id() if NetworkManager.is_online else 1
		var is_local := is_player_respawn and (not NetworkManager.is_online or peer_id == local_peer_id)
		if is_local and is_instance_valid(_hud) and _hud.has_method("show_respawn_countdown"):
			_hud.call("show_respawn_countdown", maxf(0.5, _laat_wave_timer), "Next LAAT/i Wave in %d...")
		return
	_spawn_trooper_ground_respawn(is_player_respawn, peer_id)


func _compute_combat_centroid() -> Vector3:
	var sum := Vector3.ZERO
	var weight_sum := 0.0
	if is_instance_valid(_player_node) and _is_character_alive(_player_node):
		sum += _player_node.global_position * 2.5
		weight_sum += 2.5
	for j in get_jedi_nodes():
		sum += j.global_position
		weight_sum += 1.0
	if weight_sum <= 0.01:
		return Vector3(0.0, 0.4, 2.0)
	return sum / weight_sum


func _is_compact_core_pos(pos: Vector3) -> bool:
	return absf(pos.x) <= 46.0 and pos.z >= -62.0 and pos.z <= 58.0 and pos.y >= -1.0


func _pick_safe_jedi_spawn() -> Dictionary:
	var candidates: Array[Dictionary] = get_bright_jedi_spawn_pool()
	var troopers := get_trooper_nodes()
	if troopers.is_empty():
		return candidates[_rng.randi_range(0, candidates.size() - 1)]
	var centroid := _compute_combat_centroid()
	var best_idx := 0
	var best_score := -1e9
	for i in candidates.size():
		var cpos: Vector3 = candidates[i]["pos"]
		var min_t_dist := INF
		for t in troopers:
			min_t_dist = minf(min_t_dist, cpos.distance_to(t.global_position))
		# M5 proximity-weighted scoring: safe distance from enemies (>=14m) AND close enough to rejoin combat (22..46m)!
		var safety := minf(min_t_dist, 34.0)
		var d_action := cpos.distance_to(centroid)
		var prox_bonus := clampf(26.0 - absf(d_action - 32.0) * 0.55, -24.0, 26.0)
		var score := safety + prox_bonus + _rng.randf_range(0.0, 6.0)
		if score > best_score:
			best_score = score
			best_idx = i
	return candidates[best_idx]


func _spawn_jedi_reinforcement_respawn(is_player_respawn: bool, peer_id: int) -> void:
	var local_peer_id: int = multiplayer.get_unique_id() if NetworkManager.is_online else 1
	var is_local := is_player_respawn and (not NetworkManager.is_online or peer_id == local_peer_id)
	var spawn_data := _pick_safe_jedi_spawn()
	_next_respawn_uid += 1
	var profile: Dictionary = GameConfig.player_jedi_profile.duplicate(true) if is_local else GameConfig.generate_random_jedi_profile(_rng, GameConfig.npc_jedi_no_robes)
	var new_jedi := _spawn_jedi(
		spawn_data["pos"],
		float(spawn_data["yaw"]),
		profile,
		is_player_respawn,
		peer_id if is_player_respawn else 0,
		_next_respawn_uid,
		"Jedi_R_%d" % _next_respawn_uid
	)
	if is_player_respawn and new_jedi != null and peer_id > 0:
		_peer_assigned_actor[peer_id] = new_jedi
	if NetworkManager.is_online and multiplayer.is_server() and new_jedi != null:
		rpc("_rpc_spawn_actor", _serialize_actor(new_jedi))
	if is_local and new_jedi != null:
		_set_active_player(new_jedi, "jedi")
		if is_instance_valid(_hud) and _hud.has_method("hide_respawn_countdown"):
			_hud.call("hide_respawn_countdown")
		AudioManager.play_2d("saber_ignite", -8.0)


func _spawn_trooper_ground_respawn(is_player_respawn: bool, peer_id: int) -> void:
	var local_peer_id: int = multiplayer.get_unique_id() if NetworkManager.is_online else 1
	var is_local := is_player_respawn and (not NetworkManager.is_online or peer_id == local_peer_id)

	var spawn_data := _pick_safe_trooper_spawn()
	_next_respawn_uid += 1
	var skin_override := GameConfig.player_trooper_skin if is_local else ""
	var new_trooper := _spawn_trooper(
		spawn_data["pos"],
		float(spawn_data["yaw"]),
		is_player_respawn,
		peer_id if is_player_respawn else 0,
		_next_respawn_uid,
		"Trooper_R_%d" % _next_respawn_uid,
		skin_override
	)
	if is_player_respawn and new_trooper != null and peer_id > 0:
		_peer_assigned_actor[peer_id] = new_trooper
	if NetworkManager.is_online and multiplayer.is_server() and new_trooper != null:
		rpc("_rpc_spawn_actor", _serialize_actor(new_trooper))

	if is_local and new_trooper != null:
		# Dead Jedi (or dead Trooper) seamlessly takes control of their newly spawned 501st Clone Trooper
		_set_active_player(new_trooper, "trooper")
		if is_instance_valid(_hud) and _hud.has_method("hide_respawn_countdown"):
			_hud.call("hide_respawn_countdown")
		AudioManager.play_2d("flashlight_click", -8.0)


# ------------------------------------------------------------------------------
# Republic LAAT/i 501st Dropship System (v1.12.0)
# ------------------------------------------------------------------------------

func clear_active_laats() -> void:
	_clear_active_laats()


func spawn_laat_showcase_for_capture() -> Node3D:
	_clear_active_laats()
	if _laat_script == null or _laat_root == null:
		return null
	var ship: Node3D = _laat_script.new() as Node3D
	if ship == null:
		return null
	ship.name = "LAAT_CaptureShowcase"
	_laat_root.add_child(ship)
	if ship.has_method("set_showcase_hover_pose"):
		var drop_zones := _get_laat_drop_zones()
		var central_lz: Dictionary = drop_zones[0]
		ship.call("set_showcase_hover_pose", central_lz["hover"], deg_to_rad(float(central_lz["yaw_deg"])), false)

	# Pose three temporary 501st troopers charging straight out of the North-facing open bay.
	if _trooper_scene != null:
		var drop_poses := [
			{"pos": Vector3(-2.6, 0.05, 52.8), "yaw": 0.06},
			{"pos": Vector3(-1.1, 0.05, 51.6), "yaw": 0.0},
			{"pos": Vector3(0.4, 0.05, 52.5), "yaw": -0.08},
		]
		for i in drop_poses.size():
			var tr := _trooper_scene.instantiate() as Node3D
			if tr == null:
				continue
			tr.name = "CaptureDropTrooper_%d" % i
			_preconfigure_character(tr, "trooper", false, false, 0, "standard_501st")
			if "is_peaceful_npc" in tr:
				tr.set("is_peaceful_npc", true)
			ship.add_child(tr)
			tr.set_physics_process(false)
			tr.global_position = drop_poses[i]["pos"]
			tr.rotation.y = float(drop_poses[i]["yaw"])
			_postconfigure_character(tr, false, false)
	return ship


func get_pending_laat_manifest_count() -> int:
	return _pending_laat_manifest.size()


func get_laat_wave_timer() -> float:
	return _laat_wave_timer


func get_active_laat_count() -> int:
	_prune_active_laats()
	return _active_laats.size()


func _start_laat_ride_camera(ship: Node3D) -> void:
	if ship == null or not is_instance_valid(ship) or XRManager.is_vr_active() or DisplayServer.get_name() == "headless":
		return
	if is_instance_valid(_player_node):
		_set_character_camera_active(_player_node, false)
	if ship.has_method("set_player_ride_open_bay"):
		ship.call("set_player_ride_open_bay", true)
	_laat_ride_ship = ship
	if _laat_ride_cam == null or not is_instance_valid(_laat_ride_cam):
		_laat_ride_cam = Camera3D.new()
		_laat_ride_cam.name = "LaatRideCamera"
		_laat_ride_cam.fov = 72.0
		_laat_ride_cam.near = 0.08
		_laat_ride_cam.far = 1400.0
		add_child(_laat_ride_cam)
	_update_laat_ride_camera(0.0, true)
	_laat_ride_cam.current = true
	_laat_ride_cam.make_current()


func _update_laat_ride_camera(_delta: float, _snap: bool = false) -> void:
	if _laat_ride_ship == null or not is_instance_valid(_laat_ride_ship) or _laat_ride_cam == null or not is_instance_valid(_laat_ride_cam):
		return
	if XRManager.is_vr_active() or DisplayServer.get_name() == "headless":
		return
	# Authentic Clone Trooper First-Person POV standing inside the open LAAT/i troop bay:
	# Port-side grab-rail position looking cleanly out the wide-open starboard bay door (+X)
	# across the burning Jedi Temple South Facade and approaching Terrace (ZERO building clipping!).
	var xf := _laat_ride_ship.global_transform
	var vib := Vector3(
		sin(_holomap_time * 17.3) * 0.005,
		cos(_holomap_time * 23.1) * 0.007,
		sin(_holomap_time * 13.7) * 0.004
	)
	var eye_local := Vector3(-0.32, 1.72, -0.78) + vib
	var look_local := Vector3(14.0, 0.45, -1.60)
	var eye_world := xf * eye_local
	var look_world := xf * look_local
	var ship_up := Vector3.UP.lerp(xf.basis.y.normalized(), 0.32).normalized()
	_laat_ride_cam.global_position = eye_world
	_laat_ride_cam.look_at(look_world, ship_up)


func _stop_laat_ride_camera() -> void:
	_laat_ride_ship = null
	if _laat_ride_cam != null and is_instance_valid(_laat_ride_cam):
		_laat_ride_cam.current = false


func _clear_active_laats() -> void:
	_stop_laat_ride_camera()
	_opening_laat_delay = -1.0
	_pending_laat_manifest.clear()
	_laat_wave_timer = LAAT_WAVE_INTERVAL_SEC
	for ship_id in _laat_boarded_troopers.keys():
		var arr: Array = _laat_boarded_troopers[ship_id]
		for item in arr:
			if not is_instance_valid(item):
				continue
			var t := item as Node3D
			if t != null:
				t.global_position = Vector3(t.global_position.x, 0.12, t.global_position.z)
				t.set_physics_process(true)
				var ai_node := t.get_node_or_null("TrooperAI")
				if ai_node != null:
					ai_node.set_physics_process(true)
					ai_node.set_process(true)
	_laat_boarded_troopers.clear()
	_laat_inflight_manifest.clear()
	for ship in _active_laats:
		if ship != null and is_instance_valid(ship):
			ship.queue_free()
	_active_laats.clear()
	if _laat_root != null:
		for ch in _laat_root.get_children():
			ch.queue_free()


func _prune_active_laats() -> void:
	var i := _active_laats.size() - 1
	while i >= 0:
		var s: Variant = _active_laats[i]
		if not is_instance_valid(s) or (s is Node and (s as Node).is_queued_for_deletion()):
			_active_laats.remove_at(i)
		i -= 1


func _count_inflight_laat_slots() -> int:
	var total := _pending_laat_manifest.size()
	for k in _laat_inflight_manifest.keys():
		var arr: Array = _laat_inflight_manifest[k]
		total += arr.size()
	return total


## Dynamic LAAT/i reinforcement wave cadence:
## Calm measured opening (7.5s) -> mid-match tactical tempo (5.5s) -> intense siege / Last Stand (4.2s).
func get_dynamic_laat_wave_interval() -> float:
	if not MatchManager.match_active:
		return LAAT_WAVE_INTERVAL_SEC
	var phase := BattleDirectorScript.get_phase()
	if phase == BattleDirectorScript.Phase.HECTIC_ASSAULT or MatchManager.get_jedi_last_stand_tier() > 0 or MatchManager.elapsed_time >= 180.0:
		return 4.2
	if phase == BattleDirectorScript.Phase.QUIET_HUNT and MatchManager.elapsed_time < 75.0:
		return 7.5
	return 5.5


func _tick_laat_system(delta: float) -> void:
	if _opening_laat_delay > 0.0:
		_opening_laat_delay -= delta
		if _opening_laat_delay <= 0.0:
			_opening_laat_delay = -1.0
			_launch_opening_laat_sortie()
	if MatchManager.match_active and NetworkManager.is_authority() and not GameConfig.is_sandbox_mode():
		_laat_wave_timer -= delta
		if _laat_wave_timer <= 0.0:
			_laat_wave_timer = get_dynamic_laat_wave_interval()
			if not _pending_laat_manifest.is_empty():
				_flush_laat_respawn_batch()
	if is_instance_valid(_laat_ride_ship) and not XRManager.is_vr_active() and DisplayServer.get_name() != "headless":
		_update_laat_ride_camera(delta, false)
	# Keep any boarded opening-sortie troopers cleanly inside their flying gunship cabin.
	for raw_ship: Variant in _active_laats:
		if not is_instance_valid(raw_ship):
			continue
		var ship := raw_ship as Node3D
		if ship == null:
			continue
		var sid: int = ship.get_instance_id()
		if _laat_boarded_troopers.has(sid):
			var arr: Array = _laat_boarded_troopers[sid]
			for idx in arr.size():
				var raw_item: Variant = arr[idx]
				if not is_instance_valid(raw_item):
					continue
				var t := raw_item as Node3D
				if t != null:
					t.global_position = ship.global_position + Vector3(float(idx) * 0.5 - 0.25, 1.05, 0.0)


func _launch_opening_laat_sortie() -> void:
	if not MatchManager.match_active or not NetworkManager.is_authority() or _laat_script == null or _laat_root == null:
		return
	var boarded: Array[Node3D] = []
	for t in get_trooper_nodes():
		if boarded.size() >= 2:
			break
		if t != _player_node and int(t.get("peer_id")) == 0 and t.global_position.z >= 36.0:
			boarded.append(t)
	var lz_idx := 0
	var ship := _instantiate_laat_sortie(lz_idx, boarded.size(), true)
	if ship == null:
		return
	if not boarded.is_empty():
		var sid := ship.get_instance_id()
		for t in boarded:
			t.set_physics_process(false)
			var ai_node := t.get_node_or_null("TrooperAI")
			if ai_node != null:
				ai_node.set_physics_process(false)
				ai_node.set_process(false)
			t.global_position = ship.global_position + Vector3(0.0, 1.05, 0.0)
		_laat_boarded_troopers[sid] = boarded
	if NetworkManager.is_online and multiplayer.is_server():
		rpc("_rpc_spawn_laat_drop", lz_idx, 0)


func _flush_laat_respawn_batch() -> void:
	if _pending_laat_manifest.is_empty() or not MatchManager.match_active or not NetworkManager.is_authority():
		return
	var per_ship_cap := LAAT_OPENING_WAVE_SIZE if (MatchManager.elapsed_time < 3.0 and not force_laat_wave_in_headless) else LAAT_PER_SHIP_MAX_DROPS
	var count := mini(_pending_laat_manifest.size(), mini(LAAT_BATCH_MAX_SIZE, per_ship_cap))
	var wave_manifest: Array[Dictionary] = []
	for _i in count:
		wave_manifest.append(_pending_laat_manifest.pop_front())
	if not _pending_laat_manifest.is_empty():
		# Dispatch follow-up opening/reinforcement LAAT wave briskly on an alternate landing zone.
		_laat_wave_timer = minf(_laat_wave_timer, 4.2)
	var max_laats := 1 if _is_quest_mobile else 3
	_prune_active_laats()
	if _active_laats.size() >= max_laats or _laat_script == null or _laat_root == null:
		for entry in wave_manifest:
			_spawn_trooper_ground_respawn(bool(entry.get("is_player", false)), int(entry.get("peer_id", 0)))
		return
	# Place a human player at slot 1 when riding with a squad so they leap out beside teammates.
	if wave_manifest.size() >= 2:
		for i in wave_manifest.size():
			if bool(wave_manifest[i].get("is_player", false)):
				if i != 1:
					var player_entry: Dictionary = wave_manifest[i]
					wave_manifest.remove_at(i)
					wave_manifest.insert(1, player_entry)
				break
	var drop_zones := _get_laat_drop_zones()
	var lz_idx := _laat_lz_cursor % drop_zones.size()
	if GameConfig.is_compact_temple_arena() and drop_zones.size() >= 3:
		# Compact Arena: focus LAAT waves on Central & East Terrace right outside the Grand Hall!
		var compact_lzs := [0, 2]
		lz_idx = compact_lzs[_laat_lz_cursor % compact_lzs.size()]
		_laat_lz_cursor = (_laat_lz_cursor + 1) % compact_lzs.size()
	else:
		# Proximity-aware LZ preference: send EastLaatPad drops when combat shifts to East Wing/Hangar!
		var centroid := _compute_combat_centroid()
		if _get_map_id() == "coruscant_temple" and centroid.x > 36.0 and (_laat_lz_cursor % 2 == 0) and drop_zones.size() > 1:
			lz_idx = 1
		_laat_lz_cursor = (_laat_lz_cursor + 1) % drop_zones.size()
	var ship := _instantiate_laat_sortie(lz_idx, wave_manifest.size(), false)
	if ship == null:
		for entry in wave_manifest:
			_spawn_trooper_ground_respawn(bool(entry.get("is_player", false)), int(entry.get("peer_id", 0)))
		return
	_laat_inflight_manifest[ship.get_instance_id()] = wave_manifest
	var local_peer_id: int = multiplayer.get_unique_id() if NetworkManager.is_online else 1
	var has_local_player := false
	for entry in wave_manifest:
		if bool(entry.get("is_player", false)) and (not NetworkManager.is_online or int(entry.get("peer_id", 0)) == local_peer_id):
			has_local_player = true
			break
	if has_local_player:
		_start_laat_ride_camera(ship)
		if is_instance_valid(_hud) and _hud.has_method("show_respawn_countdown"):
			_hud.call("show_respawn_countdown", 5.2, "LAAT/i Inbound — Drop in %d...")
	if NetworkManager.is_online and multiplayer.is_server():
		rpc("_rpc_spawn_laat_drop", lz_idx, wave_manifest.size())


func _instantiate_laat_sortie(lz_idx: int, drop_count: int, is_boarded_sortie: bool) -> Node3D:
	if _laat_script == null or _laat_root == null:
		return null
	var drop_zones := _get_laat_drop_zones()
	var lz: Dictionary = drop_zones[clampi(lz_idx, 0, drop_zones.size() - 1)]
	var ship: Node3D = _laat_script.new() as Node3D
	if ship == null:
		return null
	ship.name = "LAAT_Sortie_%d_%d" % [lz_idx, Time.get_ticks_msec()]
	_laat_root.add_child(ship)
	var sid := ship.get_instance_id()
	ship.connect("trooper_deploy_requested", func(world_pos: Vector3, launch_vel: Vector3, yaw: float, _slot_index: int, _side: String) -> void:
		_on_laat_trooper_deploy(sid, is_boarded_sortie, world_pos, launch_vel, yaw)
	)
	ship.connect("mission_completed", func(completed_ship: Node3D) -> void:
		_on_laat_mission_completed(completed_ship)
	)
	if ship.has_method("start_insertion"):
		ship.call(
			"start_insertion",
			lz["hover"],
			deg_to_rad(float(lz["yaw_deg"])),
			lz["approach"],
			lz["extract"],
			drop_count,
			_is_quest_mobile,
			false,
			str(lz.get("deploy_side", "right"))
		)
	_active_laats.append(ship)
	return ship


func _on_laat_trooper_deploy(ship_id: int, is_boarded_sortie: bool, world_pos: Vector3, launch_vel: Vector3, yaw: float) -> void:
	if not MatchManager.match_active or not NetworkManager.is_authority():
		return
	var safe_pos := Vector3(world_pos.x, clampf(world_pos.y, 0.12, 1.20), world_pos.z)
	var charge_flat := Vector3(launch_vel.x, 0.0, launch_vel.z)
	var charge_dir: Vector3 = charge_flat.normalized() if charge_flat.length_squared() > 0.001 else Vector3(0.0, 0.0, -1.0)
	var charge_goal := Vector3(safe_pos.x, 0.05, safe_pos.z) + charge_dir * 10.5
	# East LAAT Pad squads push toward the East Training / Starfighter Hangar SE flank for map-wide pressure!
	if safe_pos.x > 42.0:
		charge_goal = Vector3(62.0, 0.05, 36.0)
	if is_boarded_sortie:
		if not _laat_boarded_troopers.has(ship_id):
			return
		var arr: Array = _laat_boarded_troopers[ship_id]
		if arr.is_empty():
			return
		var raw_boarded: Variant = arr.pop_front()
		if not is_instance_valid(raw_boarded):
			return
		var boarded_t := raw_boarded as Node3D
		if boarded_t != null:
			boarded_t.global_position = safe_pos
			boarded_t.rotation.y = yaw
			if boarded_t is CharacterBody3D:
				(boarded_t as CharacterBody3D).velocity = launch_vel
			boarded_t.set_physics_process(true)
			var ai_node := boarded_t.get_node_or_null("TrooperAI")
			if ai_node != null:
				ai_node.set_physics_process(true)
				ai_node.set_process(true)
				if ai_node.has_method("start_laat_drop_charge"):
					ai_node.call("start_laat_drop_charge", charge_goal, 2.0)
			AudioManager.play_footstep("trooper", safe_pos, -8.0)
			BattleDirectorScript.report_event("contact", safe_pos)
		return
	var is_player_entry := false
	var entry_peer_id := 0
	if _laat_inflight_manifest.has(ship_id):
		var manifest: Array = _laat_inflight_manifest[ship_id]
		if manifest.is_empty():
			return
		var entry: Dictionary = manifest.pop_front()
		is_player_entry = bool(entry.get("is_player", false))
		entry_peer_id = int(entry.get("peer_id", 0))
	var local_peer_id: int = multiplayer.get_unique_id() if NetworkManager.is_online else 1
	var is_local := is_player_entry and (not NetworkManager.is_online or entry_peer_id == local_peer_id)
	var deploy_pos := Vector3(world_pos.x, clampf(world_pos.y, 0.25, 1.35), world_pos.z)
	var skin_override := GameConfig.player_trooper_skin if is_local else ""
	_next_respawn_uid += 1
	var t := _spawn_trooper(
		deploy_pos,
		yaw,
		is_player_entry,
		entry_peer_id if is_player_entry else 0,
		_next_respawn_uid,
		"Trooper_R_%d" % _next_respawn_uid,
		skin_override
	)
	if t != null:
		if t is CharacterBody3D:
			(t as CharacterBody3D).velocity = launch_vel
		if is_player_entry:
			if entry_peer_id > 0:
				_peer_assigned_actor[entry_peer_id] = t
			if is_local:
				_stop_laat_ride_camera()
				_set_active_player(t, "trooper")
				var rig := t.get_node_or_null("CameraRig")
				if rig != null and rig.has_method("set_yaw_pitch"):
					rig.call("set_yaw_pitch", yaw, -0.14)
				if is_instance_valid(_hud) and _hud.has_method("hide_respawn_countdown"):
					_hud.call("hide_respawn_countdown")
				AudioManager.play_footstep("trooper", deploy_pos, -4.0)
				AudioManager.play_2d("flashlight_click", -8.0)
		else:
			var ai_spawn := t.get_node_or_null("TrooperAI")
			if ai_spawn != null and ai_spawn.has_method("start_laat_drop_charge"):
				ai_spawn.call("start_laat_drop_charge", charge_goal, 2.0)
			AudioManager.play_footstep("trooper", deploy_pos, -8.0)
		BattleDirectorScript.report_event("contact", deploy_pos)
		if NetworkManager.is_online and multiplayer.is_server():
			rpc("_rpc_spawn_actor", _serialize_actor(t))


func _on_laat_mission_completed(completed_ship: Node3D) -> void:
	if completed_ship == null or not is_instance_valid(completed_ship):
		return
	if _laat_ride_ship == completed_ship:
		_stop_laat_ride_camera()
	var sid := completed_ship.get_instance_id()
	if _laat_boarded_troopers.has(sid):
		var arr: Array = _laat_boarded_troopers[sid]
		for item in arr:
			if not is_instance_valid(item):
				continue
			var t := item as Node3D
			if t != null:
				t.global_position = Vector3(t.global_position.x, 0.12, t.global_position.z)
				t.set_physics_process(true)
				var ai_node := t.get_node_or_null("TrooperAI")
				if ai_node != null:
					ai_node.set_physics_process(true)
					ai_node.set_process(true)
		_laat_boarded_troopers.erase(sid)
	if _laat_inflight_manifest.has(sid):
		var undropped: Array = _laat_inflight_manifest[sid]
		_laat_inflight_manifest.erase(sid)
		for entry in undropped:
			if MatchManager.match_active and NetworkManager.is_authority():
				_spawn_trooper_ground_respawn(bool(entry.get("is_player", false)), int(entry.get("peer_id", 0)))
	_active_laats.erase(completed_ship)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_spawn_laat_drop(lz_idx: int, _drop_count: int) -> void:
	if multiplayer.get_remote_sender_id() != 1 or _laat_script == null or _laat_root == null:
		return
	var ship := _instantiate_laat_sortie(lz_idx, 0, false)
	if ship == null:
		return
	# Remote clients receive authoritative trooper spawns via _rpc_spawn_actor.


func _pick_safe_trooper_spawn() -> Dictionary:
	if _trooper_spawns.is_empty():
		return {"pos": Vector3(0.0, 0.1, 32.0), "yaw": 0.0}
	var pool: Array[Dictionary] = _trooper_spawns
	if GameConfig.is_compact_temple_arena():
		var core_pool: Array[Dictionary] = []
		for sp in _trooper_spawns:
			var p: Vector3 = sp["pos"]
			if absf(p.x) <= 28.0 and p.z >= 18.0 and p.z <= 58.0:
				core_pool.append(sp)
		if not core_pool.is_empty():
			pool = core_pool
	var jedi_list := get_jedi_nodes()
	if jedi_list.is_empty():
		return pool[_rng.randi_range(0, pool.size() - 1)]

	var centroid := _compute_combat_centroid()
	var best_idx := 0
	var best_score := -1e9
	for i in pool.size():
		var candidate_pos: Vector3 = pool[i]["pos"]
		var min_jedi_dist := INF
		for j in jedi_list:
			min_jedi_dist = minf(min_jedi_dist, candidate_pos.distance_to(j.global_position))
		# M5 proximity-weighted scoring: safe distance from Jedi while keeping action within 22..48m!
		var safety := minf(min_jedi_dist, 30.0)
		var d_action := candidate_pos.distance_to(centroid)
		var prox_bonus := clampf(24.0 - absf(d_action - 34.0) * 0.5, -24.0, 24.0)
		var score := safety + prox_bonus + _rng.randf_range(0.0, 6.0)
		if score > best_score:
			best_score = score
			best_idx = i
	return pool[best_idx]


func _on_match_ended(_winner: String, _reason: String) -> void:
	_stop_cinematic_intro()
	_stop_laat_ride_camera()
	_pending_laat_manifest.clear()
	_laat_inflight_manifest.clear()
	_laat_wave_timer = LAAT_WAVE_INTERVAL_SEC
	if not NetworkManager.is_online and not XRManager.is_vr_active():
		_trigger_final_killcam_slowmo()
	if DisplayServer.get_name() != "headless":
		Input.mouse_mode = Input.MOUSE_MODE_VISIBLE


# ==============================================================================
# v1.26.0 AAA SYSTEMS: GOD-RAYS, ADAPTIVE SCORE, OPERATION KNIGHTFALL & CINEMATICS
# ==============================================================================

func _spawn_volumetric_god_rays() -> void:
	if _god_rays_root != null and is_instance_valid(_god_rays_root):
		_god_rays_root.queue_free()
	_god_rays_root = Node3D.new()
	_god_rays_root.name = "VolumetricGodRays"
	add_child(_god_rays_root)
	_god_ray_count = 0
	var ray_shader: Shader = load(GOD_RAY_SHADER_PATH) as Shader if ResourceLoader.exists(GOD_RAY_SHADER_PATH) else null
	if ray_shader == null:
		return
	# Carefully placed angled cathedral shafts avoiding the pitch-black Black Vault!
	var specs := [
		# Grand Hall Clerestory Lancets (warm Coruscant siege twilight slanting INWARD into the central nave, clear of 2nd-floor decks!)
		{"pos": Vector3(-11.8, 14.5, -18.0), "rot": Vector3(0.0, 0.0,  0.42), "r_top": 1.15, "r_bot": 3.4, "h": 17.5, "col": Color(0.95, 0.72, 0.44), "op": 0.145, "mobile": true},
		{"pos": Vector3( 11.8, 14.5, -18.0), "rot": Vector3(0.0, 0.0, -0.42), "r_top": 1.15, "r_bot": 3.4, "h": 17.5, "col": Color(0.86, 0.76, 0.62), "op": 0.13,  "mobile": false},
		{"pos": Vector3(-11.8, 14.5,   0.0), "rot": Vector3(0.0, 0.0,  0.42), "r_top": 1.25, "r_bot": 3.7, "h": 18.0, "col": Color(0.98, 0.68, 0.40), "op": 0.155, "mobile": true},
		{"pos": Vector3( 11.8, 14.5,   0.0), "rot": Vector3(0.0, 0.0, -0.42), "r_top": 1.25, "r_bot": 3.7, "h": 18.0, "col": Color(0.76, 0.80, 0.94), "op": 0.125, "mobile": false},
		{"pos": Vector3(-11.8, 14.5,  18.0), "rot": Vector3(0.0, 0.0,  0.40), "r_top": 1.2,  "r_bot": 3.5, "h": 17.5, "col": Color(1.00, 0.62, 0.32), "op": 0.15,  "mobile": false},
		{"pos": Vector3( 11.8, 14.5,  18.0), "rot": Vector3(0.0, 0.0, -0.40), "r_top": 1.2,  "r_bot": 3.5, "h": 17.5, "col": Color(0.92, 0.66, 0.38), "op": 0.14,  "mobile": false},
		# High Council Chamber Spire Windows (cool silver-blue Coruscant moonlight)
		{"pos": Vector3(0.0, 10.5, -55.0),   "rot": Vector3(0.46, 0.0, 0.0),  "r_top": 1.4,  "r_bot": 3.8, "h": 14.0, "col": Color(0.64, 0.78, 1.00), "op": 0.16,  "mobile": true},
		{"pos": Vector3(-6.2, 10.2, -52.5),  "rot": Vector3(0.32, 0.0, -0.34),"r_top": 1.0,  "r_bot": 2.9, "h": 13.5, "col": Color(0.60, 0.75, 0.98), "op": 0.135, "mobile": false},
		{"pos": Vector3(6.2, 10.2, -52.5),   "rot": Vector3(0.32, 0.0, 0.34), "r_top": 1.0,  "r_bot": 2.9, "h": 13.5, "col": Color(0.60, 0.75, 0.98), "op": 0.135, "mobile": false},
		# Jedi Archives Tall Gallery Windows (cerulean holocron glow + warm skylight)
		{"pos": Vector3(35.0, 11.2, -8.0),   "rot": Vector3(0.16, 0.0, 0.24), "r_top": 1.1,  "r_bot": 3.2, "h": 14.5, "col": Color(0.54, 0.78, 1.00), "op": 0.13,  "mobile": true},
		{"pos": Vector3(35.0, 11.2, 8.0),    "rot": Vector3(-0.16, 0.0, 0.24),"r_top": 1.1,  "r_bot": 3.2, "h": 14.5, "col": Color(0.76, 0.80, 0.92), "op": 0.12,  "mobile": false},
		# Starfighter Hangar Bay Skylight / Aperture
		{"pos": Vector3(88.0, 11.5, 22.0),   "rot": Vector3(0.0, 0.0, 0.35),  "r_top": 1.8,  "r_bot": 5.2, "h": 16.0, "col": Color(0.95, 0.66, 0.36), "op": 0.145, "mobile": true},
		{"pos": Vector3(88.0, 11.5, 32.0),   "rot": Vector3(0.0, 0.0, 0.35),  "r_top": 1.6,  "r_bot": 4.8, "h": 16.0, "col": Color(0.66, 0.76, 0.96), "op": 0.125, "mobile": false},
	]
	var mobile := _is_quest_mobile or GameConfig.is_mobile_renderer()
	for i in specs.size():
		var sp: Dictionary = specs[i]
		if mobile and not bool(sp["mobile"]):
			continue
		var pos_v: Vector3 = sp["pos"]
		if is_position_in_black_vault(pos_v):
			continue
		var mi := MeshInstance3D.new()
		mi.name = "GodRay_%d" % i
		var cyl := CylinderMesh.new()
		cyl.top_radius = float(sp["r_top"])
		cyl.bottom_radius = float(sp["r_bot"])
		cyl.height = float(sp["h"])
		cyl.radial_segments = 24
		cyl.rings = 1
		cyl.cap_top = false
		cyl.cap_bottom = false
		mi.mesh = cyl
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var sm := ShaderMaterial.new()
		sm.shader = ray_shader
		sm.set_shader_parameter("ray_color", sp["col"])
		sm.set_shader_parameter("opacity", float(sp["op"]))
		sm.set_shader_parameter("dust_strength", 0.24 if mobile else 0.38)
		mi.material_override = sm
		mi.position = pos_v
		mi.rotation = sp["rot"] as Vector3
		_god_rays_root.add_child(mi)
		_god_ray_count += 1


func get_god_ray_count() -> int:
	return _god_ray_count


func _start_level_music() -> void:
	if GameConfig.adaptive_music_enabled and not GameConfig.is_explore_mode():
		if AudioManager.has_method("start_adaptive_score"):
			if not bool(AudioManager.call("is_adaptive_score_active")):
				AudioManager.call("start_adaptive_score", -13.0, 0.0)
	else:
		if AudioManager.has_method("play_music"):
			AudioManager.play_music("beethoven_7_allegretto", -9.5)


func _tick_adaptive_music(delta: float) -> void:
	if not GameConfig.adaptive_music_enabled or GameConfig.is_explore_mode():
		return
	if not AudioManager.has_method("is_adaptive_score_active") or not bool(AudioManager.call("is_adaptive_score_active")):
		return
	var target_intensity := 0.0
	if MatchManager.match_active:
		var phase := BattleDirectorScript.get_phase()
		match phase:
			BattleDirectorScript.Phase.QUIET_HUNT:
				target_intensity = 0.08
			BattleDirectorScript.Phase.SKIRMISH:
				target_intensity = 1.05
			BattleDirectorScript.Phase.HECTIC_ASSAULT:
				target_intensity = 1.85
		var ls_tier := MatchManager.get_jedi_last_stand_tier()
		if ls_tier >= 2:
			target_intensity = 2.0
		elif ls_tier == 1:
			target_intensity = maxf(target_intensity, 1.45)
		if MatchManager.is_knightfall and MatchManager.knightfall_phase >= 2:
			target_intensity = maxf(target_intensity, 1.65)
	AudioManager.call("update_adaptive_score", target_intensity, delta)


func _setup_knightfall_capture_ring() -> void:
	if _knightfall_ring_root != null and is_instance_valid(_knightfall_ring_root):
		_knightfall_ring_root.queue_free()
	_knightfall_ring_root = Node3D.new()
	_knightfall_ring_root.name = "KnightfallCaptureRing"
	_knightfall_ring_root.visible = false
	add_child(_knightfall_ring_root)
	var disc := MeshInstance3D.new()
	disc.name = "HoloDisc"
	var plane := PlaneMesh.new()
	plane.size = Vector2(15.0, 15.0)
	disc.mesh = plane
	disc.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if ResourceLoader.exists(CAPTURE_HOLO_SHADER_PATH):
		_knightfall_ring_mat = ShaderMaterial.new()
		_knightfall_ring_mat.shader = load(CAPTURE_HOLO_SHADER_PATH) as Shader
		disc.material_override = _knightfall_ring_mat
	_knightfall_ring_root.add_child(disc)
	_knightfall_ring_light = OmniLight3D.new()
	_knightfall_ring_light.name = "CaptureBeaconLight"
	_knightfall_ring_light.position = Vector3(0.0, 1.8, 0.0)
	_knightfall_ring_light.light_color = Color(0.32, 0.72, 1.0)
	_knightfall_ring_light.light_energy = 2.2
	_knightfall_ring_light.omni_range = 10.5
	_knightfall_ring_light.shadow_enabled = false
	_knightfall_ring_root.add_child(_knightfall_ring_light)


func _sync_knightfall_ring_to_active_sector() -> void:
	if _knightfall_ring_root == null or not is_instance_valid(_knightfall_ring_root):
		return
	if not MatchManager.is_knightfall or not MatchManager.match_active:
		_knightfall_ring_root.visible = false
		return
	var sec := MatchManager.get_active_knightfall_sector()
	if sec.is_empty():
		_knightfall_ring_root.visible = false
		return
	var center: Vector3 = sec.get("center", Vector3.ZERO)
	var radius := float(sec.get("radius", 7.5))
	_knightfall_ring_root.visible = true
	_knightfall_ring_root.global_position = center + Vector3(0.0, 0.06, 0.0)
	var disc := _knightfall_ring_root.get_node_or_null("HoloDisc") as MeshInstance3D
	if disc != null:
		disc.scale = Vector3(radius / 7.5, 1.0, radius / 7.5)


func _tick_knightfall_siege(delta: float) -> void:
	if not MatchManager.is_knightfall or not MatchManager.match_active:
		if _knightfall_ring_root != null and _knightfall_ring_root.visible:
			_knightfall_ring_root.visible = false
		return
	var sec := MatchManager.get_active_knightfall_sector()
	if sec.is_empty():
		return
	_sync_knightfall_ring_to_active_sector()
	var center: Vector3 = sec.get("center", Vector3.ZERO)
	var r := float(sec.get("radius", 7.5))
	var r2 := r * r
	var troopers_in := 0
	var jedi_in := 0
	if NetworkManager.is_authority():
		for raw_t: Variant in _trooper_nodes:
			if is_instance_valid(raw_t) and _is_character_alive(raw_t as Node3D):
				var dp := (raw_t as Node3D).global_position - center
				if dp.x * dp.x + dp.z * dp.z <= r2 and absf(dp.y) <= 3.5:
					troopers_in += 1
		for raw_j: Variant in _jedi_nodes:
			if is_instance_valid(raw_j) and _is_character_alive(raw_j as Node3D):
				var dpj := (raw_j as Node3D).global_position - center
				if dpj.x * dpj.x + dpj.z * dpj.z <= r2 and absf(dpj.y) <= 3.5:
					jedi_in += 1
		MatchManager.step_knightfall_capture(troopers_in, jedi_in, delta)
	if _knightfall_ring_mat != null:
		_knightfall_ring_mat.set_shader_parameter("progress", MatchManager.knightfall_progress)
		_knightfall_ring_mat.set_shader_parameter("contested", 1.0 if MatchManager.knightfall_contested else 0.0)
	if _knightfall_ring_light != null and is_instance_valid(_knightfall_ring_light):
		if MatchManager.knightfall_contested:
			_knightfall_ring_light.light_color = Color(1.0, 0.34, 0.18)
		else:
			_knightfall_ring_light.light_color = Color(0.95, 0.78, 0.34).lerp(Color(0.24, 0.62, 1.0), MatchManager.knightfall_progress)


func get_knightfall_capture_ring() -> Node3D:
	return _knightfall_ring_root


func _start_cinematic_intro() -> void:
	if _intro_active or XRManager.is_vr_active() or NetworkManager.is_online:
		return
	_intro_active = true
	_intro_t = 0.0
	_intro_cam = Camera3D.new()
	_intro_cam.name = "CinematicIntroCamera"
	_intro_cam.fov = 58.0
	_intro_cam.near = 0.1
	_intro_cam.far = 900.0
	add_child(_intro_cam)
	_intro_cam.current = true
	GameConfig.set_gameplay_input_blocked(true, "cinematic_intro")
	_tick_cinematic_intro(0.0)


func start_cinematic_intro_for_test() -> bool:
	if XRManager.is_vr_active() or NetworkManager.is_online:
		return false
	_start_cinematic_intro()
	return _intro_active


func is_cinematic_intro_active() -> bool:
	return _intro_active


func _tick_cinematic_intro(delta: float) -> void:
	if not _intro_active or _intro_cam == null or not is_instance_valid(_intro_cam):
		return
	_intro_t += delta
	var u := clampf(_intro_t / _intro_duration, 0.0, 1.0)
	var ease_u := u * u * (3.0 - 2.0 * u)
	var p0 := Vector3(16.0, 15.0, 62.0)
	var p1 := Vector3(-6.0, 9.5, 42.0)
	var p2 := Vector3(0.0, 3.8, 12.0)
	var look_target := Vector3(0.0, 4.5, 0.0)
	if is_instance_valid(_player_node):
		var pfwd := -_player_node.global_basis.z
		pfwd.y = 0.0
		pfwd = pfwd.normalized() if pfwd.length_squared() > 0.001 else Vector3(0.0, 0.0, -1.0)
		p2 = _player_node.global_position - pfwd * 4.2 + Vector3(0.0, 2.2, 0.0)
		look_target = _player_node.global_position + Vector3(0.0, 1.4, 0.0) + pfwd * 2.0
	var q0 := p0.lerp(p1, ease_u)
	var q1 := p1.lerp(p2, ease_u)
	var cam_pos := q0.lerp(q1, ease_u)
	_intro_cam.global_position = cam_pos
	if cam_pos.distance_squared_to(look_target) > 0.01:
		_intro_cam.look_at(look_target, Vector3.UP)
	if u >= 1.0:
		_stop_cinematic_intro()


func _stop_cinematic_intro() -> void:
	if not _intro_active:
		return
	_intro_active = false
	GameConfig.set_gameplay_input_blocked(false, "cinematic_intro")
	if _intro_cam != null and is_instance_valid(_intro_cam):
		_intro_cam.current = false
		_intro_cam.queue_free()
	_intro_cam = null
	if is_instance_valid(_player_node) and not XRManager.is_vr_active():
		_set_character_camera_active(_player_node, true)
		_align_character_camera_yaw(_player_node, _player_node.rotation.y)


func _trigger_final_killcam_slowmo() -> void:
	if _slowmo_active or NetworkManager.is_online or XRManager.is_vr_active() or not is_inside_tree():
		return
	_slowmo_active = true
	Engine.time_scale = 0.28
	var tree := get_tree()
	if tree != null:
		# ignore_time_scale = true so 1.4 real seconds elapse cleanly before restoring 1.0!
		tree.create_timer(1.4, true, false, true).timeout.connect(func():
			Engine.time_scale = 1.0
			_slowmo_active = false
		)


func _is_character_alive(node: Node) -> bool:
	if not is_instance_valid(node) or not node.is_inside_tree():
		return false
	if "is_dead" in node and bool(node.get("is_dead")):
		return false
	if node.has_method("is_alive"):
		if not bool(node.call("is_alive")):
			return false
	if "health" in node and float(node.get("health")) <= 0.0:
		return false
	if "current_health" in node and float(node.get("current_health")) <= 0.0:
		return false
	return true


# ==============================================================================
# v1.28.0 AAA CORUSCANT JEDI TEMPLE MAP OVERHAUL (PACKAGES M1 - M5)
# M1: Knightfall Battlefield Cover, Scorch Decals & Interior Vault Smoke
# M2: Room of a Thousand Fountains Flora, Caustics, Wall Tapestries & Shrines
# M3: Explosive Power Cells, Force-Pull Chandeliers & Interactive Blast Doors
# M4: Venator Sweeping Searchlights, Distant AA Flak & Hangar Gantry Cranes
# M5: Zone Atmosphere Fingerprints & Compact Arena Telemetry
# ==============================================================================

func _spawn_v1280_temple_overhaul() -> void:
	if _v1280_root != null and is_instance_valid(_v1280_root):
		_v1280_root.queue_free()
	_v1280_root = Node3D.new()
	_v1280_root.name = "TempleOverhaulV1280"
	add_child(_v1280_root)

	_v1280_chandeliers.clear()
	_v1280_blast_doors.clear()
	_v1280_power_cells.clear()
	_v1280_caustic_lights.clear()
	_v1280_venator_beams.clear()
	_v1280_barricade_count = 0
	_v1280_scorch_decal_count = 0
	_v1280_tree_count = 0
	_v1280_tapestry_count = 0
	_v1280_weapon_rack_count = 0
	_v1280_gantry_count = 0

	var is_battle := not GameConfig.is_sandbox_mode()
	var headless := DisplayServer.get_name() == "headless"

	# --- M1: Knightfall Siege Barricades (Battle + Debug Hangar Sandbox; Explore gets 24+ layout barricades!) ---
	# Scorch decals & interior ceiling smoke stay Battle-only so peaceful Explore remains visually pristine.
	if not GameConfig.is_explore_mode():
		_spawn_v1280_knightfall_barricades()
	if is_battle:
		_spawn_v1280_battle_scorch_decals()
		if not headless:
			_spawn_v1280_interior_vault_smoke()

	# --- M2: Living Sanctuary Flora, Mist, Caustics, Tapestries, Shrines & Hangar Gantries ---
	_spawn_v1280_sanctuary_trees_and_caustics(headless)
	_spawn_v1280_wall_tapestries_and_shrines()
	_spawn_v1280_hangar_gantries_and_runway(headless, is_battle)

	# --- M3: Explosive Power Cells, Hanging Chandeliers & Interactive Blast Doors ---
	_spawn_v1280_explosive_power_cells()
	_spawn_v1280_chandeliers()
	_spawn_v1280_blast_doors(is_battle)

	# --- M4: Sweeping Venator Searchlight Cones & Distant Coruscant Siege Flak ---
	if is_battle and not headless:
		_spawn_v1280_venator_searchlights()


func _spawn_v1280_knightfall_barricades() -> void:
	# Staggered 501st durasteel field barricades breaking up the long Grand Hall sightlines
	# Cleared >= 3m from all layout prop anchors; alternating South/North faces show 501st cobalt armor cleanly!
	var specs := [
		{"pos": Vector3(-1.8, 0.40,  18.8), "yaw":  PI - 0.20},
		{"pos": Vector3( 2.2, 0.40,  14.2), "yaw":  PI + 0.24},
		{"pos": Vector3(-2.1, 0.40,   1.6), "yaw":  PI - 0.18},
		{"pos": Vector3( 2.2, 0.40,  -4.2), "yaw": -0.22},
		{"pos": Vector3(-2.2, 0.40, -16.8), "yaw":  PI + 0.20},
		{"pos": Vector3( 2.2, 0.40, -24.5), "yaw": -0.18},
		{"pos": Vector3(-7.2, 0.00,  45.2), "yaw":  PI + 0.28},
		{"pos": Vector3( 7.2, 0.00,  45.2), "yaw":  PI - 0.28},
		{"pos": Vector3(24.5, 0.00,  -3.6), "yaw":  PI * 0.5 + 0.16},
	]
	for i in specs.size():
		var sp: Dictionary = specs[i]
		var anchor := {
			"type": "clone_field_barricade",
			"pos": sp["pos"],
			"yaw": float(sp["yaw"]),
			"scale": Vector3.ONE,
			"mass": PROP_MASS_TABLE["clone_field_barricade"],
		}
		var body := _spawn_single_physics_prop(anchor, i, "Barricade")
		if body != null:
			_v1280_barricade_count += 1


func _spawn_v1280_battle_scorch_decals() -> void:
	var decal_root := Node3D.new()
	decal_root.name = "KnightfallBattleScars"
	_v1280_root.add_child(decal_root)
	var blaster_sh: Shader = load(BLASTER_SCORCH_SHADER_PATH) as Shader if ResourceLoader.exists(BLASTER_SCORCH_SHADER_PATH) else null
	var saber_sh: Shader = load(SABER_SCORCH_SHADER_PATH) as Shader if ResourceLoader.exists(SABER_SCORCH_SHADER_PATH) else null

	# Curated permanent blaster carbon craters along Grand Hall hero column faces & breach steps
	var blaster_specs := [
		{"pos": Vector3(-5.18, 1.55,  21.4), "nrm": Vector3( 1.0, 0.0, 0.0), "sz": 0.48},
		{"pos": Vector3(-5.18, 2.25,  21.1), "nrm": Vector3( 1.0, 0.0, 0.0), "sz": 0.36},
		{"pos": Vector3( 5.18, 1.80,  21.4), "nrm": Vector3(-1.0, 0.0, 0.0), "sz": 0.46},
		{"pos": Vector3(-5.18, 1.65,  12.8), "nrm": Vector3( 1.0, 0.0, 0.0), "sz": 0.44},
		{"pos": Vector3( 5.18, 1.35,  12.8), "nrm": Vector3(-1.0, 0.0, 0.0), "sz": 0.50},
		{"pos": Vector3( 5.18, 2.45,   4.2), "nrm": Vector3(-1.0, 0.0, 0.0), "sz": 0.42},
		{"pos": Vector3(-5.18, 1.72,   4.2), "nrm": Vector3( 1.0, 0.0, 0.0), "sz": 0.45},
		{"pos": Vector3(-5.18, 1.48,  -4.2), "nrm": Vector3( 1.0, 0.0, 0.0), "sz": 0.40},
		{"pos": Vector3( 5.18, 2.05,  -4.2), "nrm": Vector3(-1.0, 0.0, 0.0), "sz": 0.46},
		{"pos": Vector3( 5.18, 1.62, -12.8), "nrm": Vector3(-1.0, 0.0, 0.0), "sz": 0.42},
		{"pos": Vector3(-5.18, 1.92, -12.8), "nrm": Vector3( 1.0, 0.0, 0.0), "sz": 0.44},
		{"pos": Vector3( 0.85, 0.41,  26.5), "nrm": Vector3( 0.0, 1.0, 0.0), "sz": 0.55},
		{"pos": Vector3(-1.60, 0.41,  19.2), "nrm": Vector3( 0.0, 1.0, 0.0), "sz": 0.52},
		{"pos": Vector3( 1.40, 0.41,   6.4), "nrm": Vector3( 0.0, 1.0, 0.0), "sz": 0.48},
		{"pos": Vector3(-0.90, 0.41,  -8.8), "nrm": Vector3( 0.0, 1.0, 0.0), "sz": 0.50},
		{"pos": Vector3( 2.20, 1.21, -49.5), "nrm": Vector3( 0.0, 1.0, 0.0), "sz": 0.46},
	]
	for i in blaster_specs.size():
		var sp: Dictionary = blaster_specs[i]
		var mi := MeshInstance3D.new()
		mi.name = "BattleScorch_Blaster_%d" % i
		var qm := QuadMesh.new()
		var sz := float(sp["sz"])
		qm.size = Vector2(sz, sz)
		mi.mesh = qm
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		if blaster_sh != null:
			var sm := ShaderMaterial.new()
			sm.shader = blaster_sh
			sm.set_shader_parameter("burn_age", 3.6)
			sm.set_shader_parameter("glow_duration", 2.2)
			sm.set_shader_parameter("total_lifetime", 99999.0)
			sm.set_shader_parameter("seed", float(i) * 3.7 + 1.1)
			sm.set_shader_parameter("surface_bias", 0.012)
			mi.material_override = sm
		decal_root.add_child(mi)
		_orient_decal_quad(mi, sp["pos"] as Vector3, sp["nrm"] as Vector3, float(i) * 0.73)
		_v1280_scorch_decal_count += 1

	# Curated cooling lightsaber plasma gouges across pillars, doorway jambs & Council floor
	var saber_specs := [
		{"pos": Vector3(-5.17, 1.45,  12.4), "nrm": Vector3( 1.0, 0.0, 0.0), "len": 1.25, "roll":  0.58},
		{"pos": Vector3( 5.17, 1.60,   4.6), "nrm": Vector3(-1.0, 0.0, 0.0), "len": 1.35, "roll": -0.45},
		{"pos": Vector3(-5.17, 1.50,  -4.5), "nrm": Vector3( 1.0, 0.0, 0.0), "len": 1.15, "roll":  0.34},
		{"pos": Vector3( 5.17, 1.55, -21.0), "nrm": Vector3(-1.0, 0.0, 0.0), "len": 1.20, "roll": -0.62},
		{"pos": Vector3(-1.40, 0.41,  14.2), "nrm": Vector3( 0.0, 1.0, 0.0), "len": 1.45, "roll":  0.42},
		{"pos": Vector3( 1.85, 0.41,  -5.4), "nrm": Vector3( 0.0, 1.0, 0.0), "len": 1.38, "roll": -0.78},
		{"pos": Vector3( 0.65, 0.41, -18.5), "nrm": Vector3( 0.0, 1.0, 0.0), "len": 1.30, "roll":  0.22},
		{"pos": Vector3(-1.80, 1.21, -50.8), "nrm": Vector3( 0.0, 1.0, 0.0), "len": 1.28, "roll":  0.95},
	]
	for i in saber_specs.size():
		var sp: Dictionary = saber_specs[i]
		var mi := MeshInstance3D.new()
		mi.name = "BattleScorch_Saber_%d" % i
		var qm := QuadMesh.new()
		qm.size = Vector2(0.18, float(sp["len"]))
		mi.mesh = qm
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		if saber_sh != null:
			var sm := ShaderMaterial.new()
			sm.shader = saber_sh
			sm.set_shader_parameter("blade_color", Color(0.24, 0.62, 1.0, 1.0))
			sm.set_shader_parameter("burn_age", 2.35)
			sm.set_shader_parameter("glow_duration", 3.6)
			sm.set_shader_parameter("total_lifetime", 99999.0)
			sm.set_shader_parameter("seed", float(i) * 5.3 + 2.4)
			sm.set_shader_parameter("surface_bias", 0.014)
			mi.material_override = sm
		decal_root.add_child(mi)
		_orient_decal_quad(mi, sp["pos"] as Vector3, sp["nrm"] as Vector3, float(sp["roll"]))
		_v1280_scorch_decal_count += 1


func _orient_decal_quad(mi: MeshInstance3D, pos: Vector3, normal: Vector3, roll: float) -> void:
	var n := normal.normalized()
	var up := Vector3.UP if absf(n.dot(Vector3.UP)) < 0.92 else Vector3.FORWARD
	var x_axis := up.cross(n).normalized()
	var y_axis := n.cross(x_axis).normalized()
	var b := Basis(x_axis, y_axis, n).rotated(n, roll)
	mi.global_transform = Transform3D(b, pos + n * 0.012)


func _spawn_v1280_interior_vault_smoke() -> void:
	# Subtle cathedral ceiling smoke wisps drifting high beneath Grand Hall vault
	var smoke_sh: Shader = load(SMOKE_SHADER_PATH) as Shader if ResourceLoader.exists(SMOKE_SHADER_PATH) else null
	for i in 2:
		var smoke := GPUParticles3D.new()
		smoke.name = "GrandHallCeilingSmoke_%d" % i
		smoke.amount = 10 if _is_quest_mobile else 22
		smoke.lifetime = 9.0
		smoke.preprocess = 4.0
		smoke.position = Vector3(0.0, 13.8, 16.0 if i == 0 else -10.0)
		smoke.visibility_aabb = AABB(Vector3(-18.0, -4.0, -18.0), Vector3(36.0, 14.0, 36.0))
		smoke.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var pm := ParticleProcessMaterial.new()
		pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
		pm.emission_box_extents = Vector3(9.0, 1.4, 9.0)
		pm.direction = Vector3(0.18, 0.45, -0.30).normalized()
		pm.spread = 38.0
		pm.initial_velocity_min = 0.45
		pm.initial_velocity_max = 1.15
		pm.gravity = Vector3(0.0, 0.06, -0.05)
		pm.scale_min = 3.8
		pm.scale_max = 8.2
		var grad := Gradient.new()
		grad.set_color(0, Color(0.28, 0.20, 0.16, 0.0))
		grad.add_point(0.28, Color(0.18, 0.14, 0.13, 0.22))
		grad.add_point(0.72, Color(0.10, 0.10, 0.12, 0.16))
		grad.set_color(grad.get_point_count() - 1, Color(0.06, 0.07, 0.09, 0.0))
		var gt := GradientTexture1D.new()
		gt.gradient = grad
		pm.color_ramp = gt
		smoke.process_material = pm
		var qm := QuadMesh.new()
		qm.size = Vector2(1.0, 1.0)
		if smoke_sh != null:
			var sm := ShaderMaterial.new()
			sm.shader = smoke_sh
			qm.material = sm
		smoke.draw_pass_1 = qm
		_v1280_root.add_child(smoke)
		_v1300_vault_smoke_nodes.append(smoke)


func _spawn_v1280_sanctuary_trees_and_caustics(headless: bool) -> void:
	var flora_root := Node3D.new()
	flora_root.name = "SanctuaryFlora"
	_v1280_root.add_child(flora_root)

	var tree_path := "res://assets/environment/props/temple_fountain_tree.glb"
	var tree_packed: PackedScene = load(tree_path) as PackedScene if ResourceLoader.exists(tree_path) else null
	var tree_specs := [
		# NW Reflection Rotunda surrounding (-40.0, 0.0, -31.5)
		{"pos": Vector3(-49.2, 0.0, -26.0), "yaw":  0.40, "scale": 1.05},
		{"pos": Vector3(-49.2, 0.0, -37.2), "yaw":  1.75, "scale": 0.96},
		{"pos": Vector3(-30.5, 0.0, -37.2), "yaw": -1.10, "scale": 1.08},
		{"pos": Vector3(-30.5, 0.0, -25.2), "yaw":  2.40, "scale": 0.94},
		# West Healing Halls framing fountains (-69, -10) & (-62, -10)
		{"pos": Vector3(-74.2, 0.0, -14.2), "yaw":  0.85, "scale": 0.92},
		{"pos": Vector3(-55.6, 0.0, -14.2), "yaw": -0.65, "scale": 0.95},
		# East Room of a Thousand Fountains Annex framing (31.5, -26.0) & (48.5, -26.0)
		{"pos": Vector3( 24.8, 0.0, -24.5), "yaw":  0.35, "scale": 1.04},
		{"pos": Vector3( 38.2, 0.0, -24.5), "yaw": -1.45, "scale": 0.98},
		{"pos": Vector3( 41.8, 0.0, -24.5), "yaw":  1.90, "scale": 1.02},
		{"pos": Vector3( 55.2, 0.0, -25.2), "yaw": -0.50, "scale": 1.06},
	]
	for i in tree_specs.size():
		var sp: Dictionary = tree_specs[i]
		var body := StaticBody3D.new()
		body.name = "SanctuaryTree_%d" % i
		body.position = sp["pos"] as Vector3
		body.rotation.y = float(sp["yaw"])
		body.collision_layer = 1
		body.collision_mask = 0
		body.add_to_group("sanctuary_tree")
		body.add_to_group("cover_surface")
		var cs := CollisionShape3D.new()
		var cyl := CylinderShape3D.new()
		cyl.radius = 0.85 * float(sp["scale"])
		cyl.height = 1.45
		cs.shape = cyl
		cs.position = Vector3(0.0, 0.725, 0.0)
		body.add_child(cs)
		if tree_packed != null:
			var inst := tree_packed.instantiate() as Node3D
			if inst != null:
				inst.scale = Vector3.ONE * float(sp["scale"])
				body.add_child(inst)
		flora_root.add_child(body)
		_v1280_tree_count += 1

	# Shimmering aqua fountain caustic lights & gentle rising mist plumes (off in headless)
	if headless:
		return
	var fountain_centers := [
		Vector3(-40.0, 1.55, -31.5),
		Vector3( 31.5, 1.55, -26.0),
		Vector3( 48.5, 1.55, -26.0),
	]
	var smoke_sh: Shader = load(SMOKE_SHADER_PATH) as Shader if ResourceLoader.exists(SMOKE_SHADER_PATH) else null
	for i in fountain_centers.size():
		var fp: Vector3 = fountain_centers[i]
		var caust := OmniLight3D.new()
		caust.name = "FountainCaustic_%d" % i
		caust.position = fp
		caust.light_color = Color(0.32, 0.90, 1.0)
		caust.light_energy = 3.8
		caust.omni_range = 16.5
		caust.omni_attenuation = 1.15
		caust.shadow_enabled = false
		flora_root.add_child(caust)
		_v1280_caustic_lights.append({"light": caust, "base_pos": fp, "base_energy": 3.8, "phase": float(i) * 2.15})

		var mist := GPUParticles3D.new()
		mist.name = "FountainMist_%d" % i
		mist.amount = 10 if _is_quest_mobile else 20
		mist.lifetime = 3.8
		mist.preprocess = 1.5
		mist.position = Vector3(fp.x, 0.55, fp.z)
		mist.visibility_aabb = AABB(Vector3(-5.0, -1.0, -5.0), Vector3(10.0, 6.0, 10.0))
		mist.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var pm := ParticleProcessMaterial.new()
		pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_RING
		pm.emission_ring_radius = 2.4
		pm.emission_ring_inner_radius = 0.6
		pm.emission_ring_height = 0.4
		pm.direction = Vector3.UP
		pm.spread = 32.0
		pm.initial_velocity_min = 0.25
		pm.initial_velocity_max = 0.65
		pm.gravity = Vector3(0.0, 0.04, 0.0)
		pm.scale_min = 1.1
		pm.scale_max = 2.4
		var g := Gradient.new()
		g.set_color(0, Color(0.62, 0.90, 1.0, 0.0))
		g.add_point(0.32, Color(0.66, 0.92, 1.0, 0.14))
		g.set_color(g.get_point_count() - 1, Color(0.62, 0.88, 1.0, 0.0))
		var gt := GradientTexture1D.new()
		gt.gradient = g
		pm.color_ramp = gt
		mist.process_material = pm
		var qm := QuadMesh.new()
		qm.size = Vector2(1.0, 1.0)
		if smoke_sh != null:
			var sm := ShaderMaterial.new()
			sm.shader = smoke_sh
			qm.material = sm
		mist.draw_pass_1 = qm
		flora_root.add_child(mist)


func _spawn_v1280_wall_tapestries_and_shrines() -> void:
	var dress_root := Node3D.new()
	dress_root.name = "TempleWallDressing"
	_v1280_root.add_child(dress_root)

	# Crimson Jedi Starbird tapestries (front normal = +Z at yaw 0)
	var tap_path := "res://assets/environment/props/temple_wall_tapestry.glb"
	var tap_packed: PackedScene = load(tap_path) as PackedScene if ResourceLoader.exists(tap_path) else null
	var tap_specs := [
		# West Sanctum NW Rotunda North & West walls (0.35m proud of inner masonry faces)
		{"pos": Vector3(-46.0, 1.35, -41.62), "yaw":  0.0},
		{"pos": Vector3(-40.0, 1.35, -41.62), "yaw":  0.0},
		{"pos": Vector3(-34.0, 1.35, -41.62), "yaw":  0.0},
		{"pos": Vector3(-59.62, 1.35, -27.5), "yaw":  PI * 0.5},
		{"pos": Vector3(-59.62, 1.35, -35.5), "yaw":  PI * 0.5},
		# East Training Dojo West wall & Fountains East wall
		{"pos": Vector3( 51.02, 1.35,  -9.5), "yaw":  PI * 0.5},
		{"pos": Vector3( 51.02, 1.35,   9.5), "yaw":  PI * 0.5},
		{"pos": Vector3( 59.62, 1.35, -25.0), "yaw": -PI * 0.5},
		# Grand Hall North & South outer alcove bays (clear of lower WallRun_GH_* tracks at Z in [-16.6..-5.4] & [+5.4..+16.6])
		{"pos": Vector3(-19.55, 1.55, -31.2), "yaw":  PI * 0.5},
		{"pos": Vector3(-19.55, 1.55,  31.2), "yaw":  PI * 0.5},
		{"pos": Vector3( 19.55, 1.55, -31.2), "yaw": -PI * 0.5},
		{"pos": Vector3( 19.55, 1.55,  31.2), "yaw": -PI * 0.5},
	]
	for i in tap_specs.size():
		var sp: Dictionary = tap_specs[i]
		var n := Node3D.new()
		n.name = "WallTapestry_%d" % i
		n.position = sp["pos"] as Vector3
		n.rotation.y = float(sp["yaw"])
		n.add_to_group("temple_tapestry")
		if tap_packed != null:
			var inst := tap_packed.instantiate() as Node3D
			if inst != null:
				n.add_child(inst)
		dress_root.add_child(n)
		_v1280_tapestry_count += 1

	# Marble & bronze training lightsaber + glowing Holocron display shrines (front normal = -Z at yaw 0)
	var rack_path := "res://assets/environment/props/temple_weapon_rack.glb"
	var rack_packed: PackedScene = load(rack_path) as PackedScene if ResourceLoader.exists(rack_path) else null
	var rack_specs := [
		{"pos": Vector3( 51.45, 0.0,  -5.8), "yaw": -PI * 0.5},  # East Dojo West wall (facing +X)
		{"pos": Vector3( 51.45, 0.0,   5.8), "yaw": -PI * 0.5},  # East Dojo West wall (facing +X)
		{"pos": Vector3( 59.05, 0.0, -28.5), "yaw":  PI * 0.5},  # Fountains East wall (facing -X)
		{"pos": Vector3(-58.85, 0.0, -31.5), "yaw": -PI * 0.5},  # West Rotunda West wall (facing +X)
		{"pos": Vector3(-27.20, 0.0, -40.8), "yaw":  PI},        # West Rotunda North wall (facing +Z)
		{"pos": Vector3( 18.55, 0.0, -26.2), "yaw":  PI * 0.5},  # Grand Hall East North alcove (clear of WallRun_GH_EastNorth, facing -X)
	]
	for i in rack_specs.size():
		var sp: Dictionary = rack_specs[i]
		var body := StaticBody3D.new()
		body.name = "TempleWeaponRack_%d" % i
		body.position = sp["pos"] as Vector3
		body.rotation.y = float(sp["yaw"])
		body.collision_layer = 1
		body.collision_mask = 0
		body.add_to_group("temple_weapon_rack")
		body.add_to_group("cover_surface")
		var cs := CollisionShape3D.new()
		var box := BoxShape3D.new()
		box.size = Vector3(2.15, 2.35, 0.68)
		cs.shape = box
		cs.position = Vector3(0.0, 1.18, 0.0)
		body.add_child(cs)
		if rack_packed != null:
			var inst := rack_packed.instantiate() as Node3D
			if inst != null:
				body.add_child(inst)
		dress_root.add_child(body)
		_v1280_weapon_rack_count += 1


func _spawn_v1280_hangar_gantries_and_runway(headless: bool, is_battle: bool) -> void:
	var hangar_root := Node3D.new()
	hangar_root.name = "HangarIndustrialSetDressing"
	_v1280_root.add_child(hangar_root)

	var gantry_path := "res://assets/environment/props/hangar_gantry_crane.glb"
	var gantry_packed: PackedScene = load(gantry_path) as PackedScene if ResourceLoader.exists(gantry_path) else null
	var gantry_specs := [
		{"pos": Vector3(97.2, 0.0, -15.0), "yaw": 0.0},
		{"pos": Vector3(97.2, 0.0,  15.0), "yaw": PI},
	]
	for i in gantry_specs.size():
		var sp: Dictionary = gantry_specs[i]
		var body := StaticBody3D.new()
		body.name = "HangarGantryCrane_%d" % i
		body.position = sp["pos"] as Vector3
		body.rotation.y = float(sp["yaw"])
		body.collision_layer = 1
		body.collision_mask = 0
		body.add_to_group("hangar_gantry")
		# Two sturdy leg colliders leaving the central bay open to walk right beneath the crane!
		for sx in [-2.05, 2.05]:
			var cs := CollisionShape3D.new()
			var leg_box := BoxShape3D.new()
			leg_box.size = Vector3(0.45, 4.4, 1.25)
			cs.shape = leg_box
			cs.position = Vector3(sx, 2.2, 0.0)
			body.add_child(cs)
		if gantry_packed != null:
			var inst := gantry_packed.instantiate() as Node3D
			if inst != null:
				hangar_root.add_child(body)
				body.add_child(inst)
		else:
			hangar_root.add_child(body)
		_v1280_gantry_count += 1

	if headless:
		return
	# Runway guide strip beacons lining the central Hangar launch deck (X = 95, 107, 119; Z = +/-5.4)
	var beacon_mat := StandardMaterial3D.new()
	beacon_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	beacon_mat.albedo_color = Color(1.0, 0.68, 0.22)
	beacon_mat.emission_enabled = true
	beacon_mat.emission = Color(1.0, 0.62, 0.16)
	beacon_mat.emission_energy_multiplier = 3.4
	var b_mesh := CylinderMesh.new()
	b_mesh.top_radius = 0.14
	b_mesh.bottom_radius = 0.18
	b_mesh.height = 0.08
	b_mesh.radial_segments = 24
	for bx in [95.0, 107.0, 119.0]:
		for bz in [-5.4, 5.4]:
			var bmi := MeshInstance3D.new()
			bmi.name = "HangarRunwayBeacon_%d_%d" % [int(bx), int(bz)]
			bmi.mesh = b_mesh
			bmi.material_override = beacon_mat
			bmi.position = Vector3(bx, 0.04, bz)
			bmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			hangar_root.add_child(bmi)

	# Sparking maintenance damage on North-East Hangar fighter bay during Battle/Siege
	if is_battle:
		var spark := GPUParticles3D.new()
		spark.name = "DamagedFighterSparks"
		spark.amount = 10 if _is_quest_mobile else 20
		spark.lifetime = 0.85
		spark.position = Vector3(115.5, 1.35, -14.2)
		spark.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var pm := ParticleProcessMaterial.new()
		pm.direction = Vector3(0.0, 1.0, 0.4).normalized()
		pm.spread = 58.0
		pm.initial_velocity_min = 1.4
		pm.initial_velocity_max = 4.2
		pm.gravity = Vector3(0.0, -9.8, 0.0)
		pm.scale_min = 0.04
		pm.scale_max = 0.09
		var qm := QuadMesh.new()
		qm.size = Vector2(0.09, 0.09)
		if ResourceLoader.exists(SPARK_SHADER_PATH):
			var sm := ShaderMaterial.new()
			sm.shader = load(SPARK_SHADER_PATH) as Shader
			sm.set_shader_parameter("core_intensity", 6.5)
			sm.set_shader_parameter("halo_softness", 2.2)
			qm.material = sm
		spark.process_material = pm
		spark.draw_pass_1 = qm
		hangar_root.add_child(spark)


func _spawn_v1280_explosive_power_cells() -> void:
	# Every explosive power cell is paired within 3.7..4.3 m (< 6.2 m blast radius) for Synapse chain reactions!
	var cell_specs := [
		# Grand Hall South chain-reaction trio
		{"pos": Vector3(-4.2, 0.40,  14.8), "yaw": 0.2},
		{"pos": Vector3(-3.3, 0.40,  15.6), "yaw": 1.1},
		{"pos": Vector3(-0.4, 0.40,  15.8), "yaw": -0.3},
		# Grand Hall Mid-North paired cluster (4.0 m spacing)
		{"pos": Vector3( 4.1, 0.40,  -7.8), "yaw": -0.5},
		{"pos": Vector3( 4.2, 0.40, -11.8), "yaw": 0.7},
		# Grand Hall North Dais paired cluster (4.0 m spacing)
		{"pos": Vector3(-3.8, 0.40, -21.2), "yaw": 0.8},
		{"pos": Vector3(-3.8, 0.40, -25.2), "yaw": -0.4},
		# Exterior Terrace East paired cluster (3.81 m spacing)
		{"pos": Vector3( 9.8, 0.00,  44.5), "yaw": 0.3},
		{"pos": Vector3(13.6, 0.00,  44.2), "yaw": -0.6},
		# East Training Dojo paired cluster (3.97 m spacing)
		{"pos": Vector3(55.5, 0.00,  -5.8), "yaw": -0.4},
		{"pos": Vector3(58.5, 0.00,  -8.4), "yaw": 0.9},
		# Starfighter Hangar North chain-reaction cluster (testable in Hangar Debug Sandbox!)
		{"pos": Vector3(100.8, 0.00, -7.6), "yaw": 0.1},
		{"pos": Vector3(102.0, 0.00, -7.2), "yaw": 1.4},
		{"pos": Vector3(105.6, 0.00, -6.2), "yaw": -0.7},
	]
	for i in cell_specs.size():
		var sp: Dictionary = cell_specs[i]
		var anchor := {
			"type": "explosive_power_cell",
			"pos": sp["pos"],
			"yaw": float(sp["yaw"]),
			"scale": Vector3.ONE,
			"mass": PROP_MASS_TABLE["explosive_power_cell"],
		}
		var cell := _spawn_single_physics_prop(anchor, i, "PowerCell")
		if cell != null:
			_v1280_power_cells.append(cell)


func _spawn_v1280_chandeliers() -> void:
	var ch_script: Script = load(TEMPLE_CHANDELIER_SCRIPT_PATH) as Script if ResourceLoader.exists(TEMPLE_CHANDELIER_SCRIPT_PATH) else null
	if ch_script == null:
		return
	var specs := [
		{"name": "Chandelier_GrandHall_Center", "pos": Vector3(  0.0, 8.80,   0.0), "floor_y": 0.40, "energy": 2.6},
		{"name": "Chandelier_GrandHall_North",  "pos": Vector3(  0.0, 8.80, -22.5), "floor_y": 0.40, "energy": 2.4},
		{"name": "Chandelier_EastDojo",         "pos": Vector3( 64.0, 7.45,   0.0), "floor_y": 0.00, "energy": 2.4},
		{"name": "Chandelier_WestRotunda",      "pos": Vector3(-40.0, 7.60, -31.5), "floor_y": 0.00, "energy": 2.2},
	]
	for sp in specs:
		var ch := ch_script.new() as Node3D
		if ch == null:
			continue
		ch.name = str(sp["name"])
		ch.set("floor_y", float(sp["floor_y"]))
		ch.set("light_energy", float(sp["energy"]))
		ch.position = sp["pos"] as Vector3
		_v1280_root.add_child(ch)
		ch.global_position = sp["pos"] as Vector3
		_v1280_chandeliers.append(ch)


func _spawn_v1280_blast_doors(is_battle: bool) -> void:
	var bd_script: Script = load(TEMPLE_BLAST_DOOR_SCRIPT_PATH) as Script if ResourceLoader.exists(TEMPLE_BLAST_DOOR_SCRIPT_PATH) else null
	if bd_script == null:
		return
	var specs := [
		# Flush-fitted to exact 3.8..4.6 m Temple wing portals!
		{"id": "blast_door_archives_dojo", "pos": Vector3( 50.0, 0.0,   0.0), "yaw": PI * 0.5, "scale": Vector3(1.00, 1.00, 1.0), "closed_in_battle": false},
		{"id": "blast_door_dojo_hangar",   "pos": Vector3( 78.0, 0.0,   0.0), "yaw": PI * 0.5, "scale": Vector3(1.08, 1.05, 1.0), "closed_in_battle": true},
		{"id": "blast_door_west_flank",    "pos": Vector3(-20.0, 0.0, -21.1), "yaw": PI * 0.5, "scale": Vector3(0.92, 0.96, 1.0), "closed_in_battle": false},
	]
	for sp in specs:
		var door := bd_script.new() as Node3D
		if door == null:
			continue
		door.name = str(sp["id"])
		door.set("door_id", str(sp["id"]))
		door.set("start_closed", is_battle and bool(sp["closed_in_battle"]))
		_v1280_root.add_child(door)
		door.global_position = sp["pos"] as Vector3
		door.rotation.y = float(sp["yaw"])
		door.scale = sp["scale"] as Vector3
		_v1280_blast_doors.append(door)


func _spawn_v1280_venator_searchlights() -> void:
	if not is_instance_valid(_venator_node):
		return
	var ray_sh: Shader = load(GOD_RAY_SHADER_PATH) as Shader if ResourceLoader.exists(GOD_RAY_SHADER_PATH) else null
	if ray_sh == null:
		return
	var mobile := _is_quest_mobile or GameConfig.is_mobile_renderer()
	var beam_count := 1 if mobile else 2
	for i in beam_count:
		var pivot := Node3D.new()
		pivot.name = "VenatorSearchlight_%d" % i
		pivot.position = Vector3(-12.0 if i == 0 else 14.0, -6.0, -10.0 if i == 0 else 8.0)
		var cone := MeshInstance3D.new()
		var cyl := CylinderMesh.new()
		cyl.top_radius = 1.4
		cyl.bottom_radius = 14.5
		cyl.height = 135.0
		cyl.radial_segments = 24
		cyl.rings = 1
		cyl.cap_top = false
		cyl.cap_bottom = false
		cone.mesh = cyl
		cone.position = Vector3(0.0, -67.5, 0.0)
		cone.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		cone.visibility_range_end = 0.0
		var sm := ShaderMaterial.new()
		sm.shader = ray_sh
		sm.set_shader_parameter("ray_color", Color(0.68, 0.84, 1.0))
		sm.set_shader_parameter("opacity", 0.095)
		sm.set_shader_parameter("dust_strength", 0.22)
		cone.material_override = sm
		pivot.add_child(cone)
		_venator_node.add_child(pivot)
		_v1280_venator_beams.append({"pivot": pivot, "phase": float(i) * 2.4, "speed": 0.24 + float(i) * 0.09})

	# Subtle distant skyline AA siege flak light (shadowless, exterior atmosphere only)
	_v1280_flak_light = OmniLight3D.new()
	_v1280_flak_light.name = "DistantSiegeFlak"
	_v1280_flak_light.position = Vector3(115.0, 58.0, 95.0)
	_v1280_flak_light.light_color = Color(1.0, 0.62, 0.28)
	_v1280_flak_light.light_energy = 0.0
	_v1280_flak_light.omni_range = 140.0
	_v1280_flak_light.shadow_enabled = false
	_v1280_root.add_child(_v1280_flak_light)


func _animate_v1280_atmosphere(delta: float) -> void:
	var t := _holomap_time
	# Shimmering aqua fountain caustics
	for entry in _v1280_caustic_lights:
		var cl_raw: Variant = entry["light"]
		if not is_instance_valid(cl_raw):
			continue
		var cl := cl_raw as OmniLight3D
		if cl == null:
			continue
		var ph := float(entry["phase"])
		var bp: Vector3 = entry["base_pos"]
		cl.position = bp + Vector3(sin(t * 1.45 + ph) * 0.42, sin(t * 2.1 + ph) * 0.08, cos(t * 1.25 + ph) * 0.42)
		cl.light_energy = float(entry["base_energy"]) * (0.88 + 0.14 * sin(t * 2.8 + ph))

	# Sweeping Venator searchlights
	for b in _v1280_venator_beams:
		var piv_raw: Variant = b["pivot"]
		if not is_instance_valid(piv_raw):
			continue
		var piv := piv_raw as Node3D
		if piv == null:
			continue
		var ph := float(b["phase"])
		var spd := float(b["speed"])
		piv.rotation = Vector3(sin(t * spd + ph) * 0.34, 0.0, cos(t * spd * 0.72 + ph) * 0.42)

	# Distant skyline AA flak flash pulse
	if _v1280_flak_light != null and is_instance_valid(_v1280_flak_light):
		if _v1280_flak_light.light_energy > 0.02:
			_v1280_flak_light.light_energy = maxf(0.0, _v1280_flak_light.light_energy - delta * 18.0)
		_v1280_flak_timer -= delta
		if _v1280_flak_timer <= 0.0:
			var esc := _v1300_siege_escalation
			_v1280_flak_timer = _rng.randf_range(lerpf(3.2, 1.2, esc), lerpf(7.5, 3.0, esc))
			var ang := _rng.randf_range(0.0, TAU)
			_v1280_flak_light.position = Vector3(cos(ang) * 145.0, _rng.randf_range(44.0, 92.0), sin(ang) * 145.0)
			_v1280_flak_light.light_energy = _rng.randf_range(2.8, 5.2) * lerpf(1.0, 1.45, esc)


func get_v1280_map_metrics() -> Dictionary:
	return {
		"barricades": _v1280_barricade_count,
		"tactical_barricades": _tactical_barricade_count,
		"scorch_decals": _v1280_scorch_decal_count,
		"sanctuary_trees": _v1280_tree_count,
		"wall_tapestries": _v1280_tapestry_count,
		"weapon_racks": _v1280_weapon_rack_count,
		"hangar_gantries": _v1280_gantry_count,
		"explosive_power_cells": _v1280_power_cells.size(),
		"total_explosive_power_cells": _layout_power_cell_count + _v1280_power_cells.size(),
		"chandeliers": _v1280_chandeliers.size(),
		"blast_doors": _v1280_blast_doors.size(),
		"wall_run_surfaces": _wall_run_surface_count,
		"dynamic_cover_anchors": get_active_dynamic_cover_anchor_count(),
		"compact_arena": GameConfig.is_compact_temple_arena(),
		"active_zone_id": _active_zone_id,
	}


## v2.0.0: Builds a multi-layered chamfered PBR wall-run traction track panel (beveled frame + horizontal scored ribs).
## Local axes: X = length along wall, Y = vertical height, +Z = inward playable face normal.
static func _build_beveled_wall_run_panel_mesh(length_m: float, height_m: float, depth_m: float, rib_count: int = 5) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var add_chamfered_slab := func(cx: float, cy: float, cz: float, sx: float, sy: float, sz: float, bev: float) -> void:
		var hx := sx * 0.5
		var hy := sy * 0.5
		var hz := sz * 0.5
		var b := minf(bev, minf(hx * 0.35, minf(hy * 0.35, hz * 0.45)))
		# Front recessed face (+Z), beveled front rim, and 4 side skirts (back face sits flush against masonry/bulkhead)
		var f_z := cz + hz
		var r_z := cz + hz - b
		var b_z := cz - hz
		var fi0 := Vector3(cx - hx + b, cy - hy + b, f_z)
		var fi1 := Vector3(cx + hx - b, cy - hy + b, f_z)
		var fi2 := Vector3(cx + hx - b, cy + hy - b, f_z)
		var fi3 := Vector3(cx - hx + b, cy + hy - b, f_z)
		var fo0 := Vector3(cx - hx, cy - hy, r_z)
		var fo1 := Vector3(cx + hx, cy - hy, r_z)
		var fo2 := Vector3(cx + hx, cy + hy, r_z)
		var fo3 := Vector3(cx - hx, cy + hy, r_z)
		var bk0 := Vector3(cx - hx, cy - hy, b_z)
		var bk1 := Vector3(cx + hx, cy - hy, b_z)
		var bk2 := Vector3(cx + hx, cy + hy, b_z)
		var bk3 := Vector3(cx - hx, cy + hy, b_z)
		var add_q := func(p0: Vector3, p1: Vector3, p2: Vector3, p3: Vector3, u_scale: float, v_scale: float) -> void:
			# Godot 4 clockwise front-face winding so SurfaceTool.generate_normals() faces outward.
			st.set_uv(Vector2(0.0, 0.0)); st.add_vertex(p0)
			st.set_uv(Vector2(0.0, v_scale)); st.add_vertex(p3)
			st.set_uv(Vector2(u_scale, v_scale)); st.add_vertex(p2)
			st.set_uv(Vector2(0.0, 0.0)); st.add_vertex(p0)
			st.set_uv(Vector2(u_scale, v_scale)); st.add_vertex(p2)
			st.set_uv(Vector2(u_scale, 0.0)); st.add_vertex(p1)
		add_q.call(fi0, fi1, fi2, fi3, sx * 0.5, sy * 0.5)
		add_q.call(fo0, fo1, fi1, fi0, sx * 0.5, 0.15)
		add_q.call(fi3, fi2, fo2, fo3, sx * 0.5, 0.15)
		add_q.call(fo0, fi0, fi3, fo3, 0.15, sy * 0.5)
		add_q.call(fi1, fo1, fo2, fi2, 0.15, sy * 0.5)
		add_q.call(bk0, bk1, fo1, fo0, sx * 0.5, 0.2)
		add_q.call(fo3, fo2, bk2, bk3, sx * 0.5, 0.2)
		add_q.call(bk0, fo0, fo3, bk3, 0.2, sy * 0.5)
		add_q.call(fo1, bk1, bk2, fo2, 0.2, sy * 0.5)

	# 1. Beveled recessed architectural backing plate
	add_chamfered_slab.call(0.0, 0.0, 0.0, length_m, height_m, depth_m, 0.032)
	# 2. Upper & lower sculpted guide rails
	var rail_h := clampf(height_m * 0.08, 0.10, 0.20)
	add_chamfered_slab.call(0.0, height_m * 0.5 - rail_h * 0.65, depth_m * 0.42, length_m - 0.12, rail_h, depth_m * 0.62, 0.022)
	add_chamfered_slab.call(0.0, -height_m * 0.5 + rail_h * 0.65, depth_m * 0.42, length_m - 0.12, rail_h, depth_m * 0.62, 0.022)
	# 3. Horizontal scored traction ribs guiding Jedi foot-strike direction cleanly along the run
	var n_ribs := maxi(2, rib_count)
	var usable_h := height_m - rail_h * 3.0
	var rib_h := clampf(usable_h / float(n_ribs * 2 + 1), 0.05, 0.14)
	for ri in n_ribs:
		var frac := (float(ri) + 0.5) / float(n_ribs) - 0.5
		var ry := frac * usable_h
		add_chamfered_slab.call(0.0, ry, depth_m * 0.44, length_m - 0.36, rib_h, depth_m * 0.48, 0.016)
	# 4. Vertical structural expansion stiles every ~3.8 m breaking long spans with crisp depth
	var segs := maxi(2, int(round(length_m / 3.8)))
	for si in range(1, segs):
		var sx := -length_m * 0.5 + (length_m * float(si) / float(segs))
		add_chamfered_slab.call(sx, 0.0, depth_m * 0.38, 0.11, height_m - 0.14, depth_m * 0.55, 0.018)

	st.generate_normals()
	return st.commit()


func _mount_wall_run_track_panel(
	parent: Node3D,
	panel_name: String,
	center: Vector3,
	yaw_rad: float,
	pitch_rad: float,
	length_m: float,
	height_m: float,
	base_mat: Material,
	accent_mat: Material,
	headless: bool
) -> StaticBody3D:
	var body := StaticBody3D.new()
	body.name = panel_name
	body.collision_layer = 1
	body.collision_mask = 0
	body.add_to_group("wall_run_surface")
	body.position = center
	body.rotation = Vector3(pitch_rad, yaw_rad, 0.0)

	var cs := CollisionShape3D.new()
	cs.name = "WallRunTrackCollider"
	var box := BoxShape3D.new()
	box.size = Vector3(length_m, height_m, 0.14)
	cs.shape = box
	body.add_child(cs)

	if not headless:
		var mi := MeshInstance3D.new()
		mi.name = "BeveledTractionPlate"
		mi.mesh = _build_beveled_wall_run_panel_mesh(length_m, height_m, 0.10, 5)
		mi.material_override = base_mat
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		body.add_child(mi)

		# Low-intensity architectural bronze/amber inlaid edge strips (diegetic wall-run readability, zero text!)
		if accent_mat != null:
			var strip_st := SurfaceTool.new()
			strip_st.begin(Mesh.PRIMITIVE_TRIANGLES)
			var half_l := length_m * 0.5 - 0.16
			var half_h := height_m * 0.5 - 0.09
			var sz_f := 0.076
			for sy_sign: float in [-1.0, 1.0]:
				var y0: float = sy_sign * half_h - 0.024
				var y1: float = sy_sign * half_h + 0.024
				strip_st.add_vertex(Vector3(-half_l, y0, sz_f))
				strip_st.add_vertex(Vector3(-half_l, y1, sz_f))
				strip_st.add_vertex(Vector3(half_l, y1, sz_f))
				strip_st.add_vertex(Vector3(-half_l, y0, sz_f))
				strip_st.add_vertex(Vector3(half_l, y1, sz_f))
				strip_st.add_vertex(Vector3(half_l, y0, sz_f))
			strip_st.generate_normals()
			var accent_mi := MeshInstance3D.new()
			accent_mi.name = "TractionEdgeInlay"
			accent_mi.mesh = strip_st.commit()
			accent_mi.material_override = accent_mat
			accent_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			body.add_child(accent_mi)

	parent.add_child(body)
	_wall_run_surface_count += 1
	return body


## v2.0.0: Mounts beveled brushed-bronze Temple wall-run track panels across long gallery & corridor walls.
func _spawn_wall_run_panels(headless: bool) -> void:
	if _wall_run_panels_root != null and is_instance_valid(_wall_run_panels_root):
		_wall_run_panels_root.queue_free()
	_wall_run_panels_root = Node3D.new()
	_wall_run_panels_root.name = "TempleWallRunTracks"
	_vfx_root.add_child(_wall_run_panels_root)

	var bronze_mat: StandardMaterial3D = null
	var inlay_mat: StandardMaterial3D = null
	if not headless:
		bronze_mat = StandardMaterial3D.new()
		bronze_mat.albedo_color = Color(0.28, 0.23, 0.17)
		bronze_mat.metallic = 0.72
		bronze_mat.roughness = 0.38
		inlay_mat = StandardMaterial3D.new()
		inlay_mat.albedo_color = Color(0.86, 0.64, 0.28)
		inlay_mat.metallic = 0.45
		inlay_mat.roughness = 0.28
		inlay_mat.emission_enabled = true
		inlay_mat.emission = Color(0.95, 0.68, 0.26)
		inlay_mat.emission_energy_multiplier = 0.65

	# Local +Z faces inward into playable space: yaw=+PI/2 -> +X, yaw=-PI/2 -> -X, yaw=0 -> +Z, yaw=PI -> -Z
	var specs := [
		# Grand Hall West & East outer aisle runs (|X| = 19.34 sits proud of |X| = 19.40 wall pilasters for zero snagging!)
		{"name": "WallRun_GH_WestNorth",   "pos": Vector3(-19.34, 2.85, -11.0), "yaw":  PI * 0.5, "pitch": 0.0, "len": 11.2, "h": 2.5},
		{"name": "WallRun_GH_WestSouth",   "pos": Vector3(-19.34, 2.85,  11.0), "yaw":  PI * 0.5, "pitch": 0.0, "len": 11.2, "h": 2.5},
		{"name": "WallRun_GH_EastNorth",   "pos": Vector3( 19.34, 2.85, -11.0), "yaw": -PI * 0.5, "pitch": 0.0, "len": 11.2, "h": 2.5},
		{"name": "WallRun_GH_EastSouth",   "pos": Vector3( 19.34, 2.85,  11.0), "yaw": -PI * 0.5, "pitch": 0.0, "len": 11.2, "h": 2.5},
		# Grand Hall Upper Gallery runs (Y=4.60 deck -> wall-run tracks Y=5.4..8.0, proud of |X| = 19.40 pilasters)
		{"name": "WallRun_GH_BalcWest",    "pos": Vector3(-19.34, 6.75,   0.0), "yaw":  PI * 0.5, "pitch": 0.0, "len": 24.0, "h": 2.4},
		{"name": "WallRun_GH_BalcEast",    "pos": Vector3( 19.34, 6.75,   0.0), "yaw": -PI * 0.5, "pitch": 0.0, "len": 24.0, "h": 2.4},
		# SE Hangar Access Corridor twin wall-kick gauntlet (X=58.2..76.8, Z=21.46 & 27.54)
		{"name": "WallRun_SECorr_North",   "pos": Vector3( 67.50, 2.45,  21.46), "yaw": 0.0,      "pitch": 0.0, "len": 17.8, "h": 2.3},
		{"name": "WallRun_SECorr_South",   "pos": Vector3( 67.50, 2.45,  27.54), "yaw": PI,       "pitch": 0.0, "len": 17.8, "h": 2.3},
		# Temple Starfighter Hangar North & South side bays (bridging rib piers at Z=+/-24.72)
		{"name": "WallRun_Hangar_North",   "pos": Vector3(104.00, 2.85, -24.72), "yaw": 0.0,     "pitch": 0.0, "len": 30.0, "h": 2.5},
		{"name": "WallRun_Hangar_South",   "pos": Vector3(104.00, 2.85,  24.72), "yaw": PI,      "pitch": 0.0, "len": 30.0, "h": 2.5},
	]
	for sp in specs:
		_mount_wall_run_track_panel(
			_wall_run_panels_root,
			str(sp["name"]),
			sp["pos"] as Vector3,
			float(sp["yaw"]),
			float(sp["pitch"]),
			float(sp["len"]),
			float(sp["h"]),
			bronze_mat,
			inlay_mat,
			headless
		)


func get_map_flow_metrics() -> Dictionary:
	return {
		"map_id": _get_map_id(),
		"tactical_barricades": _tactical_barricade_count,
		"explosive_power_cells_total": _layout_power_cell_count + _v1280_power_cells.size(),
		"wall_run_surfaces": _wall_run_surface_count,
		"static_cover_anchors": _cover_anchors.size(),
		"dynamic_cover_anchors": get_active_dynamic_cover_anchor_count(),
		"high_ground_perches": _high_ground_perches.size(),
		"jedi_hiding_spots": _jedi_hiding_spots.size(),
		"patrol_waypoints": _patrol_waypoints.size(),
	}


# ==============================================================================
# v1.30.0 GRAFIK (G1-G4) & LIVING EPISODE III TEMPLE (W1-W3)
# G1: 8 Interior/Exterior Wing ReflectionProbes
# G2: 4 Budgeted Hero Shadow-Casting SpotLight3Ds
# G3: 24+ Procedural PBR Weathering, Wet-Marble Puddle & Battle Ash Decals
# G4: Rising Siege Fire Embers + Exterior Coruscant Night Drizzle
# W1: Dynamic Siege Escalation (Explore=0.0 -> Wave/Last-Stand/Knightfall=1.0)
# W2: 4 Episode III Temple Landmarks (12 Archive Busts, Interactive Star-Map,
#     Interactive Recall Beacon, Smoking Crashed 501st BARC Speeder)
# W3: Interactive Animated Fountain Water Surfaces & Live Footstep Ripples
# ==============================================================================

func _spawn_v1300_graphics_and_living_temple() -> void:
	if _v1300_root != null and is_instance_valid(_v1300_root):
		_v1300_root.queue_free()
	_v1300_root = Node3D.new()
	_v1300_root.name = "TempleLivingV1300"
	add_child(_v1300_root)

	_v1300_decal_count = 0
	_v1300_wet_decal_count = 0
	_v1300_ash_decal_count = 0
	_v1300_archive_bust_count = 0
	_v1300_starmap_node = null
	_v1300_recall_beacon_node = null
	_v1300_crashed_speeder_node = null
	_v1300_ember_particles = null
	_v1300_rain_particles = null
	_v1300_archive_flicker_lights.clear()
	_v1300_water_mats.clear()
	_v1300_water_ripples.clear()
	for i in 4:
		_v1300_water_ripples.append({"pos": Vector2.ZERO, "age": -10.0, "amp": 0.0})
	_v1300_water_ripple_idx = 0
	_v1300_siege_escalation = 0.0
	_v1300_speeder_light = null

	var is_battle := not GameConfig.is_sandbox_mode()
	var headless := DisplayServer.get_name() == "headless"

	_spawn_v1300_weathering_decals(is_battle)
	_spawn_v1300_weather_and_embers(is_battle, headless)
	_spawn_v1300_landmarks(is_battle, headless)
	_spawn_v1300_interactive_water(headless)
	_spawn_v1300_archive_flicker_shelves(is_battle, headless)


static func _ensure_v1300_decal_textures() -> void:
	if _v1300_wet_albedo_tex != null:
		return
	var sz := 64
	var wet_alb := Image.create(sz, sz, false, Image.FORMAT_RGBA8)
	var wet_orm := Image.create(sz, sz, false, Image.FORMAT_RGBA8)
	var ash_alb := Image.create(sz, sz, false, Image.FORMAT_RGBA8)
	var ash_orm := Image.create(sz, sz, false, Image.FORMAT_RGBA8)
	for y in sz:
		for x in sz:
			var u := (float(x) / float(sz - 1)) * 2.0 - 1.0
			var v := (float(y) / float(sz - 1)) * 2.0 - 1.0
			var r := sqrt(u * u + v * v)
			var wobble := sin(u * 5.2 + v * 3.8) * 0.12 + cos(u * 8.4 - v * 6.5) * 0.08
			var edge := clampf(1.0 - smoothstep(0.45, 0.96, r + wobble), 0.0, 1.0)
			var grit := 0.5 + 0.5 * sin(float(x) * 1.7 + float(y) * 2.3) * cos(float(x) * 3.1 - float(y) * 1.9)
			# Wet marble puddle: subtle cool-dark mirror sheen (low roughness 0.05 in ORM green channel)
			wet_alb.set_pixel(x, y, Color(0.06, 0.11, 0.15, edge * 0.42))
			wet_orm.set_pixel(x, y, Color(1.0, 0.05, 0.12, edge * 0.92))
			# Battle ash & soot drift: dark matte carbon dust (high roughness 0.92 in ORM green channel)
			var ash_a := edge * clampf(0.46 + 0.44 * grit, 0.0, 0.88)
			ash_alb.set_pixel(x, y, Color(0.055 + 0.03 * grit, 0.050 + 0.025 * grit, 0.052 + 0.025 * grit, ash_a))
			ash_orm.set_pixel(x, y, Color(0.65, 0.92, 0.04, ash_a))
	_v1300_wet_albedo_tex = ImageTexture.create_from_image(wet_alb)
	_v1300_wet_orm_tex = ImageTexture.create_from_image(wet_orm)
	_v1300_ash_albedo_tex = ImageTexture.create_from_image(ash_alb)
	_v1300_ash_orm_tex = ImageTexture.create_from_image(ash_orm)


func _spawn_v1300_weathering_decals(is_battle: bool) -> void:
	_ensure_v1300_decal_textures()
	var decal_root := Node3D.new()
	decal_root.name = "TempleWeatheringDecals"
	_v1300_root.add_child(decal_root)

	# 14 Wet-Marble Puddle Decals (Fountains, NW Reflection Rotunda & Exterior Coruscant Rain Terrace — Explore + Battle)
	var wet_specs := [
		{"pos": Vector3(-35.2, 0.02, -29.5), "sz": Vector3(3.4, 0.6, 2.8), "yaw": 0.4},
		{"pos": Vector3(-44.6, 0.02, -33.2), "sz": Vector3(3.2, 0.6, 2.6), "yaw": 1.2},
		{"pos": Vector3(-40.4, 0.02, -25.8), "sz": Vector3(2.9, 0.6, 2.4), "yaw": -0.7},
		{"pos": Vector3( 27.2, 0.02, -24.0), "sz": Vector3(3.1, 0.6, 2.7), "yaw": 0.8},
		{"pos": Vector3( 35.8, 0.02, -28.6), "sz": Vector3(3.4, 0.6, 2.5), "yaw": -0.3},
		{"pos": Vector3( 44.2, 0.02, -24.2), "sz": Vector3(3.2, 0.6, 2.9), "yaw": 1.5},
		{"pos": Vector3( 52.8, 0.02, -27.4), "sz": Vector3(3.0, 0.6, 2.6), "yaw": 0.2},
		{"pos": Vector3( -5.4, 0.02,  43.5), "sz": Vector3(4.6, 0.6, 3.8), "yaw": 0.5},
		{"pos": Vector3(  6.2, 0.02,  44.8), "sz": Vector3(4.2, 0.6, 3.6), "yaw": -0.6},
		{"pos": Vector3( -1.8, 0.02,  52.6), "sz": Vector3(5.2, 0.6, 4.1), "yaw": 1.1},
		{"pos": Vector3( 11.4, 0.02,  54.0), "sz": Vector3(4.4, 0.6, 3.5), "yaw": 0.3},
		{"pos": Vector3(-14.6, 0.02,  53.2), "sz": Vector3(4.6, 0.6, 3.8), "yaw": -0.9},
		{"pos": Vector3(  0.4, -2.38, 72.5), "sz": Vector3(5.6, 0.6, 4.4), "yaw": 0.2},
		{"pos": Vector3(  3.2, -2.38, 82.0), "sz": Vector3(4.8, 0.6, 4.0), "yaw": 1.4},
	]
	for i in wet_specs.size():
		var sp: Dictionary = wet_specs[i]
		var d := Decal.new()
		d.name = "WetMarblePuddle_%d" % i
		d.position = sp["pos"] as Vector3
		d.size = sp["sz"] as Vector3
		d.rotation.y = float(sp["yaw"])
		d.texture_albedo = _v1300_wet_albedo_tex
		d.texture_orm = _v1300_wet_orm_tex
		d.albedo_mix = 0.58
		d.upper_fade = 0.25
		d.lower_fade = 0.25
		d.cull_mask = 1
		d.add_to_group("v1300_wet_decal")
		decal_root.add_child(d)
		_v1300_wet_decal_count += 1
		_v1300_decal_count += 1

	# 14 Battle Ash & Scorch Weathering Decals (Battle / Knightfall ONLY — strictly clean in Explore!)
	if not is_battle:
		return
	var ash_specs := [
		{"pos": Vector3( -3.6, 0.42,  29.2), "sz": Vector3(4.8, 0.6, 4.2), "yaw": 0.2},
		{"pos": Vector3(  3.8, 0.42,  26.4), "sz": Vector3(4.5, 0.6, 3.8), "yaw": -0.8},
		{"pos": Vector3( -1.2, 0.42,  18.0), "sz": Vector3(5.0, 0.6, 4.4), "yaw": 1.1},
		{"pos": Vector3(  2.6, 0.42,  10.8), "sz": Vector3(4.4, 0.6, 3.9), "yaw": 0.4},
		{"pos": Vector3( -4.2, 0.42,   2.4), "sz": Vector3(4.6, 0.6, 4.0), "yaw": -0.5},
		{"pos": Vector3(  3.4, 0.42,  -6.8), "sz": Vector3(4.8, 0.6, 4.1), "yaw": 0.9},
		{"pos": Vector3( -2.8, 0.42, -16.4), "sz": Vector3(4.4, 0.6, 3.6), "yaw": 1.6},
		{"pos": Vector3(  1.6, 0.42, -26.0), "sz": Vector3(4.2, 0.6, 3.8), "yaw": -0.3},
		{"pos": Vector3( 22.8, 0.02,   0.4), "sz": Vector3(4.0, 0.6, 3.4), "yaw": 0.7},
		{"pos": Vector3( 31.2, 0.02,  -2.2), "sz": Vector3(3.8, 0.6, 3.2), "yaw": -1.1},
		{"pos": Vector3(-22.5, 0.02,   0.6), "sz": Vector3(4.0, 0.6, 3.5), "yaw": 0.5},
		{"pos": Vector3(  0.0, 1.22, -48.6), "sz": Vector3(4.2, 0.6, 3.6), "yaw": 0.1},
		{"pos": Vector3(-11.4, 0.02,  48.0), "sz": Vector3(6.2, 0.6, 5.4), "yaw": -0.6},
		{"pos": Vector3(  8.8, 0.02,  41.8), "sz": Vector3(4.6, 0.6, 4.0), "yaw": 0.9},
	]
	for i in ash_specs.size():
		var sp: Dictionary = ash_specs[i]
		var d := Decal.new()
		d.name = "BattleAshWear_%d" % i
		d.position = sp["pos"] as Vector3
		d.size = sp["sz"] as Vector3
		d.rotation.y = float(sp["yaw"])
		d.texture_albedo = _v1300_ash_albedo_tex
		d.texture_orm = _v1300_ash_orm_tex
		d.albedo_mix = 0.72
		d.upper_fade = 0.25
		d.lower_fade = 0.25
		d.cull_mask = 1
		d.add_to_group("v1300_ash_decal")
		decal_root.add_child(d)
		_v1300_ash_decal_count += 1
		_v1300_decal_count += 1


func _spawn_v1300_weather_and_embers(is_battle: bool, headless: bool) -> void:
	if headless:
		return
	var spark_sh: Shader = load(SPARK_SHADER_PATH) as Shader if ResourceLoader.exists(SPARK_SHADER_PATH) else null

	# 1. Rising Fire Embers (Grand Hall Breach & Exterior Steps — Battle/Knightfall only, scales with Siege Escalation!)
	if is_battle:
		var embers := GPUParticles3D.new()
		embers.name = "SiegeRisingEmbers"
		embers.amount = 48 if _is_quest_mobile else 140
		embers.amount_ratio = 0.40
		embers.lifetime = 5.4
		embers.preprocess = 2.4
		embers.position = Vector3(0.0, 1.4, 20.0)
		embers.visibility_aabb = AABB(Vector3(-28.0, -2.0, -48.0), Vector3(56.0, 26.0, 96.0))
		embers.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var pm := ParticleProcessMaterial.new()
		pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
		pm.emission_box_extents = Vector3(16.0, 1.8, 28.0)
		pm.direction = Vector3(0.14, 1.0, -0.18).normalized()
		pm.spread = 32.0
		pm.initial_velocity_min = 0.95
		pm.initial_velocity_max = 2.65
		pm.gravity = Vector3(0.12, 0.28, -0.10)
		pm.turbulence_enabled = true
		pm.turbulence_noise_strength = 1.15
		pm.turbulence_noise_scale = 2.4
		pm.scale_min = 0.035
		pm.scale_max = 0.095
		var g := Gradient.new()
		g.set_color(0, Color(1.0, 0.74, 0.30, 0.0))
		g.add_point(0.18, Color(1.0, 0.56, 0.16, 0.96))
		g.add_point(0.72, Color(1.0, 0.34, 0.08, 0.72))
		g.set_color(g.get_point_count() - 1, Color(0.75, 0.20, 0.05, 0.0))
		var gt := GradientTexture1D.new()
		gt.gradient = g
		pm.color_ramp = gt
		embers.process_material = pm
		var qm := QuadMesh.new()
		qm.size = Vector2(0.08, 0.08)
		if spark_sh != null:
			var sm := ShaderMaterial.new()
			sm.shader = spark_sh
			sm.set_shader_parameter("core_intensity", 5.2)
			sm.set_shader_parameter("halo_softness", 2.4)
			qm.material = sm
		embers.draw_pass_1 = qm
		_v1300_root.add_child(embers)
		_v1300_ember_particles = embers

	# 2. Exterior Coruscant Night Drizzle (strictly outside Z >= 38 on Terrace & Causeway!)
	var rain := GPUParticles3D.new()
	rain.name = "CoruscantNightDrizzle"
	rain.amount = 85 if _is_quest_mobile else 240
	rain.lifetime = 1.65
	rain.preprocess = 1.2
	rain.position = Vector3(0.0, 15.5, 58.0)
	rain.visibility_aabb = AABB(Vector3(-56.0, -20.0, -20.0), Vector3(112.0, 26.0, 56.0))
	rain.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var rpm := ParticleProcessMaterial.new()
	rpm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	rpm.emission_box_extents = Vector3(44.0, 3.0, 18.0)
	rpm.direction = Vector3(0.10, -1.0, -0.06).normalized()
	rpm.spread = 4.5
	rpm.initial_velocity_min = 12.5
	rpm.initial_velocity_max = 16.5
	rpm.gravity = Vector3(0.0, -4.0, 0.0)
	rpm.scale_min = 0.85
	rpm.scale_max = 1.25
	rain.process_material = rpm
	var streak := QuadMesh.new()
	streak.size = Vector2(0.018, 0.58)
	var rmat := StandardMaterial3D.new()
	rmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	rmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	rmat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	rmat.billboard_mode = BaseMaterial3D.BILLBOARD_FIXED_Y
	rmat.albedo_color = Color(0.56, 0.74, 0.96, 0.24)
	streak.material = rmat
	rain.draw_pass_1 = streak
	_v1300_root.add_child(rain)
	_v1300_rain_particles = rain


func _spawn_v1300_landmarks(is_battle: bool, headless: bool) -> void:
	var lm_root := Node3D.new()
	lm_root.name = "EpisodeIIILandmarks"
	_v1300_root.add_child(lm_root)

	# 1. 12 Sculpted Bronze Jedi Master Archive Busts flanking the 6 holobook stack ends (Z=±8.65, keeping EVERY archway & promenade 100% open!)
	var bust_path := "res://assets/environment/props/temple_archive_bust.glb"
	var bust_packed: PackedScene = load(bust_path) as PackedScene if ResourceLoader.exists(bust_path) else null
	var bust_xs := [27.5, 31.5, 35.5, 39.5, 43.5, 47.0]
	var bust_idx := 0
	for bx in bust_xs:
		for side in [-1.0, 1.0]:
			var body := StaticBody3D.new()
			body.name = "ArchiveBronzeBust_%d" % bust_idx
			body.position = Vector3(bx, 0.0, side * 8.65)
			body.rotation.y = 0.0 if side < 0.0 else PI
			body.collision_layer = 1
			body.collision_mask = 0
			body.add_to_group("temple_archive_bust")
			body.add_to_group("cover_surface")
			var cs := CollisionShape3D.new()
			var box := BoxShape3D.new()
			box.size = Vector3(0.72, 2.05, 0.72)
			cs.shape = box
			cs.position = Vector3(0.0, 1.025, 0.0)
			body.add_child(cs)
			if bust_packed != null:
				var inst := bust_packed.instantiate() as Node3D
				if inst != null:
					body.add_child(inst)
			lm_root.add_child(body)
			_v1300_archive_bust_count += 1
			bust_idx += 1

	# 2 & 3. Interactive Map Room Galaxy Star-Map & High Council Recall Beacon Terminal!
	var holo_script: Script = load(TEMPLE_HOLO_LANDMARK_SCRIPT_PATH) as Script if ResourceLoader.exists(TEMPLE_HOLO_LANDMARK_SCRIPT_PATH) else null
	if holo_script != null:
		var starmap := holo_script.new() as Node3D
		if starmap != null:
			starmap.name = "MapRoomHoloStarMap"
			starmap.set("landmark_kind", "starmap")
			starmap.position = Vector3(-34.0, 0.0, -2.6)
			lm_root.add_child(starmap)
			_v1300_starmap_node = starmap

		var beacon := holo_script.new() as Node3D
		if beacon != null:
			beacon.name = "CouncilRecallBeacon"
			beacon.set("landmark_kind", "recall_beacon")
			beacon.set("start_warning_blue", not is_battle)
			beacon.position = Vector3(0.0, 1.20, -54.8)
			lm_root.add_child(beacon)
			_v1300_recall_beacon_node = beacon

	# 4. Smoking Shattered 501st BARC Recon Speeder Wreckage on Exterior Steps (Battle/Knightfall ONLY!)
	if is_battle:
		var speeder_path := "res://assets/environment/props/temple_crashed_speeder.glb"
		var speeder_packed: PackedScene = load(speeder_path) as PackedScene if ResourceLoader.exists(speeder_path) else null
		var sbody := StaticBody3D.new()
		sbody.name = "Crashed501stBARCSpeeder"
		sbody.position = Vector3(-1.5, 0.0, 56.5)
		sbody.rotation.y = 0.52
		sbody.collision_layer = 1
		sbody.collision_mask = 0
		sbody.add_to_group("temple_crashed_speeder")
		sbody.add_to_group("cover_surface")
		var scs := CollisionShape3D.new()
		var sbox := BoxShape3D.new()
		sbox.size = Vector3(1.55, 1.05, 3.65)
		scs.shape = sbox
		scs.position = Vector3(0.0, 0.525, 0.0)
		sbody.add_child(scs)
		if speeder_packed != null:
			var sinst := speeder_packed.instantiate() as Node3D
			if sinst != null:
				sbody.add_child(sinst)
		if not headless:
			_v1300_speeder_light = OmniLight3D.new()
			_v1300_speeder_light.name = "SpeederTurbineGlow"
			_v1300_speeder_light.position = Vector3(0.0, 0.72, 0.25)
			_v1300_speeder_light.light_color = Color(1.0, 0.44, 0.14)
			_v1300_speeder_light.light_energy = 3.2
			_v1300_speeder_light.omni_range = 9.5
			_v1300_speeder_light.shadow_enabled = false
			sbody.add_child(_v1300_speeder_light)

			var smoke := GPUParticles3D.new()
			smoke.name = "SpeederWreckSmoke"
			smoke.amount = 10 if _is_quest_mobile else 22
			smoke.lifetime = 4.6
			smoke.preprocess = 2.0
			smoke.position = Vector3(0.0, 0.75, 0.2)
			smoke.visibility_aabb = AABB(Vector3(-4.0, -1.0, -4.0), Vector3(8.0, 12.0, 8.0))
			smoke.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			var spm := ParticleProcessMaterial.new()
			spm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
			spm.emission_sphere_radius = 0.45
			spm.direction = Vector3(0.15, 1.0, -0.10).normalized()
			spm.spread = 22.0
			spm.initial_velocity_min = 0.75
			spm.initial_velocity_max = 1.65
			spm.gravity = Vector3(0.0, 0.15, 0.0)
			spm.scale_min = 1.2
			spm.scale_max = 3.4
			var sg := Gradient.new()
			sg.set_color(0, Color(0.24, 0.18, 0.14, 0.0))
			sg.add_point(0.22, Color(0.16, 0.14, 0.14, 0.42))
			sg.add_point(0.75, Color(0.08, 0.08, 0.10, 0.22))
			sg.set_color(sg.get_point_count() - 1, Color(0.05, 0.06, 0.08, 0.0))
			var sgt := GradientTexture1D.new()
			sgt.gradient = sg
			spm.color_ramp = sgt
			smoke.process_material = spm
			var sqm := QuadMesh.new()
			sqm.size = Vector2(1.0, 1.0)
			if ResourceLoader.exists(SMOKE_SHADER_PATH):
				var ssm := ShaderMaterial.new()
				ssm.shader = load(SMOKE_SHADER_PATH) as Shader
				sqm.material = ssm
			smoke.draw_pass_1 = sqm
			sbody.add_child(smoke)
		lm_root.add_child(sbody)
		_v1300_crashed_speeder_node = sbody


func _spawn_v1300_interactive_water(headless: bool) -> void:
	var water_root := Node3D.new()
	water_root.name = "SanctuaryInteractiveWater"
	_v1300_root.add_child(water_root)
	var water_sh: Shader = load(WATER_RIPPLE_SHADER_PATH) as Shader if ResourceLoader.exists(WATER_RIPPLE_SHADER_PATH) else null
	var pools := [
		{"name": "WaterSurface_NWRotunda",    "pos": Vector3(-40.0, 0.24, -31.5), "radius": 4.35},
		{"name": "WaterSurface_FountainsWest","pos": Vector3( 31.5, 0.24, -26.0), "radius": 3.15},
		{"name": "WaterSurface_FountainsEast","pos": Vector3( 48.5, 0.24, -26.0), "radius": 3.15},
	]
	for p in pools:
		var mi := MeshInstance3D.new()
		mi.name = str(p["name"])
		mi.position = p["pos"] as Vector3
		var disc := CylinderMesh.new()
		var r := float(p["radius"])
		disc.top_radius = r
		disc.bottom_radius = r
		disc.height = 0.04
		disc.radial_segments = 48
		disc.rings = 16
		mi.mesh = disc
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.add_to_group("sanctuary_water_surface")
		if not headless and water_sh != null:
			var sm := ShaderMaterial.new()
			sm.shader = water_sh
			mi.material_override = sm
			_v1300_water_mats.append(sm)
		water_root.add_child(mi)


func _spawn_v1300_archive_flicker_shelves(is_battle: bool, headless: bool) -> void:
	if headless:
		return
	var shelf_positions := [
		Vector3(29.5, 2.8, 7.2),
		Vector3(35.5, 2.8, 7.2),
		Vector3(41.5, 2.8, -7.2),
	]
	for i in shelf_positions.size():
		var fl := OmniLight3D.new()
		fl.name = "ArchiveShelfHoloFlicker_%d" % i
		fl.position = shelf_positions[i]
		fl.light_color = Color(0.28, 0.78, 1.0)
		fl.light_energy = 2.2 if is_battle else 1.4
		fl.omni_range = 9.5
		fl.shadow_enabled = false
		_v1300_root.add_child(fl)
		_v1300_archive_flicker_lights.append({
			"light": fl,
			"base_energy": fl.light_energy,
			"phase": float(i) * 3.17,
			"spark_cd": 2.0 + float(i) * 1.4,
		})


## Registers a live footstep/landing water ripple onto the sanctuary pool GPU shaders (v1.30.0 W3).
func register_water_ripple_impact(world_pos: Vector3, strength: float = 1.0) -> void:
	if _v1300_water_ripples.is_empty():
		return
	_v1300_water_ripples[_v1300_water_ripple_idx] = {
		"pos": Vector2(world_pos.x, world_pos.z),
		"age": 0.0,
		"amp": clampf(strength, 0.35, 1.4),
	}
	_v1300_water_ripple_idx = (_v1300_water_ripple_idx + 1) % _v1300_water_ripples.size()


func set_siege_escalation_override(val: float) -> void:
	_v1300_siege_escalation_override = val


func get_siege_escalation() -> float:
	if _v1300_siege_escalation_override >= 0.0:
		return clampf(_v1300_siege_escalation_override, 0.0, 1.0)
	if GameConfig.is_sandbox_mode():
		return 0.0
	var esc := 0.14
	if MatchManager.is_knightfall and not MatchManager.knightfall_sectors.is_empty():
		var kf_ratio := (float(MatchManager.knightfall_phase) + MatchManager.knightfall_progress) / float(maxi(1, MatchManager.knightfall_sectors.size()))
		esc = maxf(esc, clampf(0.18 + kf_ratio * 0.82, 0.0, 1.0))
	if MatchManager.kill_target > 0:
		esc = maxf(esc, clampf(0.14 + (float(MatchManager.trooper_kills) / float(MatchManager.kill_target)) * 0.72, 0.0, 1.0))
	esc = maxf(esc, clampf(0.14 + (MatchManager.elapsed_time / 240.0) * 0.58, 0.0, 1.0))
	var ls_tier := MatchManager.get_jedi_last_stand_tier() if MatchManager.has_method("get_jedi_last_stand_tier") else 0
	if ls_tier == 1:
		esc = maxf(esc, 0.72)
	elif ls_tier >= 2:
		esc = 1.0
	return clampf(esc, 0.0, 1.0)


func _animate_v1300_living_temple(delta: float) -> void:
	_v1300_siege_escalation = get_siege_escalation()
	var esc := _v1300_siege_escalation
	var t := _holomap_time

	# 1. Dynamic Siege Escalation scales embers & ceiling smoke density (never resizes SSBO .amount!)
	if _v1300_ember_particles != null and is_instance_valid(_v1300_ember_particles):
		_v1300_ember_particles.amount_ratio = lerpf(0.35, 1.0, esc)
	for smk in _v1300_vault_smoke_nodes:
		if is_instance_valid(smk):
			smk.amount_ratio = lerpf(0.45, 1.0, esc)

	# 2. Flickering & short-circuiting Archive holo-shelves as Siege intensifies (steady in Explore!)
	for entry in _v1300_archive_flicker_lights:
		var fl_raw: Variant = entry["light"]
		if not is_instance_valid(fl_raw):
			continue
		var fl := fl_raw as OmniLight3D
		if fl == null:
			continue
		var ph := float(entry["phase"])
		var base := float(entry["base_energy"])
		if esc <= 0.01:
			fl.light_energy = base * (0.96 + 0.04 * sin(t * 2.0 + ph))
			fl.light_color = Color(0.28, 0.78, 1.0)
		else:
			var glitch := sin(t * (9.0 + esc * 16.0) + ph) * sin(t * 23.0 + ph * 1.7)
			var drop := 0.22 if glitch > (0.78 - esc * 0.36) else 1.0
			fl.light_energy = base * drop * (0.85 + 0.35 * esc)
			fl.light_color = Color(0.28, 0.78, 1.0).lerp(Color(1.0, 0.56, 0.22), 0.75 if drop < 0.5 else 0.0)
			var cd := float(entry["spark_cd"]) - delta * (0.6 + esc * 1.6)
			if cd <= 0.0:
				cd = _rng.randf_range(2.6, 5.8)
				if esc >= 0.35:
					VfxManager.spawn_spark_burst(fl.global_position, Color(0.48, 0.88, 1.0), 8, Vector3.DOWN, 55.0)
			entry["spark_cd"] = cd

	# 3. Smoking 501st BARC Speeder turbine ember pulse & periodic electrical sparks
	if _v1300_speeder_light != null and is_instance_valid(_v1300_speeder_light):
		_v1300_speeder_light.light_energy = 2.6 + 1.15 * sin(t * 7.8) + 0.45 * cos(t * 15.2)
		_v1300_speeder_spark_timer -= delta
		if _v1300_speeder_spark_timer <= 0.0:
			_v1300_speeder_spark_timer = _rng.randf_range(1.6, 3.8)
			VfxManager.spawn_spark_burst(_v1300_speeder_light.global_position, Color(1.0, 0.72, 0.28), 9, Vector3.UP, 62.0)

	# 4. Advance GPU sanctuary water ripple uniforms
	if not _v1300_water_ripples.is_empty() and not _v1300_water_mats.is_empty():
		for i in _v1300_water_ripples.size():
			var rec: Dictionary = _v1300_water_ripples[i]
			var age := float(rec["age"])
			if age >= 0.0 and age < 2.5:
				rec["age"] = age + delta
		for wm in _v1300_water_mats:
			for i in _v1300_water_ripples.size():
				var r: Dictionary = _v1300_water_ripples[i]
				var p: Vector2 = r["pos"]
				wm.set_shader_parameter("impact_ripple_%d" % i, Vector4(p.x, p.y, float(r["age"]), float(r["amp"])))


func get_v1300_temple_metrics() -> Dictionary:
	var hero_spot_count := 0
	for sp in _hero_spots:
		if is_instance_valid(sp):
			hero_spot_count += 1
	return {
		"reflection_probes": _v1300_reflection_probe_count,
		"hero_spotlights": hero_spot_count,
		"decals_total": _v1300_decal_count,
		"wet_puddle_decals": _v1300_wet_decal_count,
		"battle_ash_decals": _v1300_ash_decal_count,
		"archive_busts": _v1300_archive_bust_count,
		"has_starmap": is_instance_valid(_v1300_starmap_node),
		"has_recall_beacon": is_instance_valid(_v1300_recall_beacon_node),
		"has_crashed_speeder": is_instance_valid(_v1300_crashed_speeder_node),
		"water_surfaces": _v1300_water_mats.size(),
		"siege_escalation": _v1300_siege_escalation,
		"starmap_node": _v1300_starmap_node,
		"recall_beacon_node": _v1300_recall_beacon_node,
	}


# ==============================================================================
# v1.31.0 WORLD INTERACTION SYSTEMS (I1-I4)
# I1: Archive Holobook Cassette Swarms & Breakable Marble Column Rubble Chunks
# I2: Tactical Wing Power/Blackout Consoles, Hangar Crane/Vent Console & Holocron Shrines
# I3: Elemental Chain Reactions (Water Steam, Fire Wave Gusts, Force-Caught Detonators)
# I4: Telekinetic Prop Shield & Living Interactive R2 Astromechs
# ==============================================================================

func _spawn_v1310_world_interactions() -> void:
	if _v1310_tactical_system != null and is_instance_valid(_v1310_tactical_system):
		_v1310_tactical_system.queue_free()
	if ResourceLoader.exists(HOLOBOOK_GLB_PATH):
		_v1310_holobook_scene = load(HOLOBOOK_GLB_PATH) as PackedScene
	_v1310_tactical_system = TempleTacticalSystemScript.new() as Node3D
	_v1310_tactical_system.name = "TempleTacticalSystem"
	add_child(_v1310_tactical_system)
	_v1310_tactical_system.call("setup", self)


func get_tactical_system() -> Node3D:
	return _v1310_tactical_system


## v1.31.0 I1: Bursts 8-16 glowing throwable Jedi Archive Holobook Cassettes out of the stacks!
func trigger_archive_holobook_swarm(origin: Vector3, dir: Vector3, count: int = 10, source: Node = null) -> Array:
	var spawned: Array = []
	var parent: Node = _props_root if _props_root != null else self
	var n_count := clampi(count, 4, 16)
	var base_dir := dir.normalized() if dir.length_squared() > 0.001 else Vector3.FORWARD
	var right_v := base_dir.cross(Vector3.UP)
	right_v = right_v.normalized() if right_v.length_squared() > 0.001 else Vector3.RIGHT
	for i in n_count:
		while _v1310_active_holobooks.size() >= MAX_ACTIVE_HOLOBOOKS:
			var old: PhysicsProp = _v1310_active_holobooks.pop_front()
			if is_instance_valid(old):
				old.queue_free()
		var book := PhysicsProp.new()
		book.name = "ArchiveHolobook_%d" % _v1310_holobook_spawned_total
		book.prop_id = "archive_holobook"
		book.mass = 2.4
		book.destructible = false
		book.is_debris_chunk = true
		book.is_force_throwable = true
		book.add_to_group("archive_holobook")
		var cs := CollisionShape3D.new()
		var bsh := BoxShape3D.new()
		bsh.size = Vector3(0.32, 0.24, 0.08)
		cs.shape = bsh
		book.add_child(cs)
		if _v1310_holobook_scene != null:
			var vis := _v1310_holobook_scene.instantiate() as Node3D
			if vis != null:
				book.add_child(vis)
		else:
			var mi := MeshInstance3D.new()
			var bm := BoxMesh.new()
			bm.size = Vector3(0.30, 0.22, 0.06)
			mi.mesh = bm
			book.add_child(mi)
		parent.add_child(book)
		var jitter := right_v * _rng.randf_range(-1.4, 1.4) + Vector3(0.0, _rng.randf_range(0.6, 2.4), 0.0) + base_dir * _rng.randf_range(-0.4, 1.2)
		book.global_position = origin + jitter
		var burst_vel := (base_dir * _rng.randf_range(5.5, 11.5) + right_v * _rng.randf_range(-3.2, 3.2) + Vector3.UP * _rng.randf_range(2.0, 5.2))
		book.apply_force_push(burst_vel, source)
		_v1310_active_holobooks.append(book)
		_v1310_holobook_spawned_total += 1
		spawned.append(book)
	VfxManager.spawn_spark_burst(origin + Vector3.UP * 1.4, Color(0.28, 0.86, 1.0), 12, base_dir, 65.0)
	return spawned


## v1.31.0 I1: Shears off breakable Temple marble rubble chunks on heavy Force impacts or explosions!
func trigger_marble_fragment_burst(pos: Vector3, dir: Vector3, count: int = 5, source: Node = null) -> Array:
	var spawned: Array = []
	var parent: Node = _props_root if _props_root != null else self
	var base_dir := dir.normalized() if dir.length_squared() > 0.001 else Vector3.UP
	var marble_mat := StandardMaterial3D.new()
	marble_mat.albedo_color = Color(0.76, 0.72, 0.65)
	marble_mat.roughness = 0.42
	marble_mat.metallic = 0.06
	for i in clampi(count, 2, 8):
		var chunk := PhysicsProp.new()
		chunk.name = "MarbleRubbleChunk_%d" % _v1310_marble_chunks_total
		chunk.prop_id = "marble_rubble"
		chunk.mass = 8.5
		chunk.destructible = false
		chunk.is_debris_chunk = true
		chunk.is_force_throwable = true
		chunk.add_to_group("marble_rubble")
		var sz := Vector3(_rng.randf_range(0.24, 0.44), _rng.randf_range(0.18, 0.34), _rng.randf_range(0.22, 0.40))
		var cs := CollisionShape3D.new()
		var bsh := BoxShape3D.new()
		bsh.size = sz
		cs.shape = bsh
		chunk.add_child(cs)
		var mi := MeshInstance3D.new()
		var pm: PrimitiveMesh = PrismMesh.new() if (i % 2 == 0) else BoxMesh.new()
		if pm is PrismMesh:
			(pm as PrismMesh).size = sz
		else:
			(pm as BoxMesh).size = sz
		mi.mesh = pm
		mi.material_override = marble_mat
		chunk.add_child(mi)
		parent.add_child(chunk)
		chunk.global_position = pos + Vector3(_rng.randf_range(-0.45, 0.45), _rng.randf_range(0.2, 1.3), _rng.randf_range(-0.45, 0.45))
		var vel := (base_dir * _rng.randf_range(4.5, 9.5) + Vector3(_rng.randf_range(-2.6, 2.6), _rng.randf_range(2.2, 5.0), _rng.randf_range(-2.6, 2.6)))
		chunk.apply_force_push(vel, source)
		_v1310_marble_chunks_total += 1
		spawned.append(chunk)
	VfxManager.spawn_spark_burst(pos + Vector3.UP * 0.6, Color(0.84, 0.78, 0.68), 10, base_dir, 58.0)
	return spawned


## Called by ForceSystem.push_release() to drive I1 Archive Holobook Swarms & Marble Column Rubble!
func on_force_push_environment(origin: Vector3, aim: Vector3, eff_range: float, charge: float, source: Node = null) -> void:
	var probe_pt := origin + aim * minf(eff_range * 0.45, 6.5)
	# Jedi Archives wing holoshelf bounds (X in [20..50], Z in [-15..15])
	if (origin.x >= 18.0 and origin.x <= 52.0 and absf(origin.z) <= 16.0) or (probe_pt.x >= 20.0 and probe_pt.x <= 50.0 and absf(probe_pt.z) <= 15.0):
		var book_n := clampi(int(round(lerpf(8.0, 14.0, charge))), 8, 16)
		trigger_archive_holobook_swarm(probe_pt, aim, book_n, source)
	# Heavy Force Push impacting Grand Hall marble columns/balustrades shears off throwable marble rubble!
	if charge >= 0.45 and is_inside_tree():
		var w := get_world_3d()
		if w != null and w.direct_space_state != null:
			var q := PhysicsRayQueryParameters3D.create(origin, origin + aim * minf(eff_range * 0.65, 9.0), 1)
			q.collide_with_areas = false
			var hit := w.direct_space_state.intersect_ray(q)
			if not hit.is_empty():
				var hpos: Vector3 = hit["position"]
				var hnrm: Vector3 = hit["normal"]
				trigger_marble_fragment_burst(hpos + hnrm * 0.25, (hnrm + aim * 0.35).normalized(), 4, source)


func get_v1310_world_metrics() -> Dictionary:
	var t_metrics: Dictionary = _v1310_tactical_system.call("get_metrics") if (_v1310_tactical_system != null and is_instance_valid(_v1310_tactical_system)) else {}
	var vfx_metrics: Dictionary = VfxManager.get_v1310_vfx_counts() if VfxManager.has_method("get_v1310_vfx_counts") else {}
	var alive_r2 := 0
	for r2 in _v1310_living_astromechs:
		if is_instance_valid(r2):
			alive_r2 += 1
	return {
		"tactical": t_metrics,
		"vfx": vfx_metrics,
		"holobooks_spawned": _v1310_holobook_spawned_total,
		"marble_chunks_spawned": _v1310_marble_chunks_total,
		"living_astromechs": alive_r2,
		"prop_shield_blocks": BlasterBolt.prop_shield_blocks_total,
	}


# ==============================================================================
# v1.38.0 SKETCHFAB CC-BY 4.0 HERO ASSETS & LIVING STAR WARS DROIDS
# ==============================================================================

func _spawn_ambient_star_wars_droid(
	droid_name: String,
	kind: String,
	glb_path: String,
	patrol_pts: Array[Vector3],
	yaw_rad: float = 0.0
) -> PhysicsProp:
	if patrol_pts.is_empty():
		return null
	var prop := PhysicsProp.new()
	prop.name = droid_name
	prop.prop_id = "droid_%s" % kind
	prop.destructible = false
	prop.is_force_throwable = true
	prop.mass = 26.0 if kind == "gonk" else (7.5 if kind == "mouse" else 14.0)
	_props_root.add_child(prop)

	var visual_anchor := Node3D.new()
	visual_anchor.name = "VisualAnchor"
	prop.add_child(visual_anchor)

	var bounds := AABB()
	if ResourceLoader.exists(glb_path):
		var pk := load(glb_path) as PackedScene
		if pk != null:
			var inst := pk.instantiate() as Node3D
			if inst != null:
				visual_anchor.add_child(inst)
				bounds = _compute_hierarchy_aabb(visual_anchor)
	if bounds.size.length_squared() < 0.0001:
		var fb := Vector3(0.58, 1.14, 0.84) if kind == "gonk" else (Vector3(0.26, 0.34, 0.46) if kind == "mouse" else Vector3(0.90, 1.12, 0.55))
		bounds = AABB(Vector3(-fb.x * 0.5, 0.0, -fb.z * 0.5), fb)
	if absf(bounds.position.y) > 0.001:
		visual_anchor.position.y -= bounds.position.y
		bounds.position.y = 0.0

	var cs := CollisionShape3D.new()
	cs.name = "CollisionShape3D"
	var box := BoxShape3D.new()
	box.size = Vector3(maxf(0.24, bounds.size.x * 0.92), maxf(0.24, bounds.size.y * 0.95), maxf(0.24, bounds.size.z * 0.92))
	cs.shape = box
	cs.position = bounds.get_center()
	prop.add_child(cs)
	prop.cover_height = box.size.y

	var lift := 0.82 if kind == "jn66" else 0.04
	prop.global_position = patrol_pts[0] + Vector3(0.0, lift, 0.0)
	prop.rotation.y = yaw_rad

	var ai := AmbientStarWarsDroidScript.new() as Node
	ai.name = "AmbientDroidAI"
	ai.set("droid_kind", kind)
	ai.set("patrol_points", patrol_pts)
	prop.add_child(ai)
	_v1380_living_droids.append(ai)
	return prop


func _spawn_v1380_sketchfab_features() -> void:
	_v1380_living_droids.clear()
	_v1380_archive_holocrons.clear()
	_v1380_parked_escort_laat = null

	# 1. Two hovering JN-66 Jedi Archives Analysis Droids gliding along the Archives aisles!
	var jn_pts_n: Array[Vector3] = [Vector3(29.5, 0.0, -3.6), Vector3(43.5, 0.0, -3.6), Vector3(43.5, 0.0, -1.8), Vector3(29.5, 0.0, -1.8)]
	var jn_pts_s: Array[Vector3] = [Vector3(43.5, 0.0,  3.6), Vector3(29.5, 0.0,  3.6), Vector3(29.5, 0.0,  1.8), Vector3(43.5, 0.0,  1.8)]
	_spawn_ambient_star_wars_droid("TempleJN66_ArchivesNorth", "jn66", JN66_DROID_GLB_PATH, jn_pts_n, -PI * 0.5)
	_spawn_ambient_star_wars_droid("TempleJN66_ArchivesSouth", "jn66", JN66_DROID_GLB_PATH, jn_pts_s, PI * 0.5)

	# 2. Living waddling GNK Gonk Power Droid in the Temple Starfighter Hangar!
	var gonk_pts: Array[Vector3] = [Vector3(93.5, 0.0, -2.8), Vector3(103.5, 0.0, -2.8), Vector3(103.5, 0.0, 2.8), Vector3(93.5, 0.0, 2.8)]
	_spawn_ambient_star_wars_droid("TempleGonk_Hangar", "gonk", GONK_DROID_GLB_PATH, gonk_pts, 0.4)

	# 3. Two Hero Floating Open Jedi Holocrons hovering above the Jedi Archives reading pedestals!
	var headless := DisplayServer.get_name() == "headless"
	var holo_pk := load(HOLOCRON_HERO_GLB_PATH) as PackedScene if ResourceLoader.exists(HOLOCRON_HERO_GLB_PATH) else null
	if holo_pk != null:
		for hspec in [
			{"name": "ArchivesHeroHolocron_West", "pos": Vector3(28.5, 1.56, 0.0)},
			{"name": "ArchivesHeroHolocron_East", "pos": Vector3(45.5, 1.56, 0.0)},
		]:
			var pivot := Node3D.new()
			pivot.name = str(hspec["name"])
			pivot.position = hspec["pos"] as Vector3
			pivot.add_to_group("hero_jedi_holocron")
			var hinst := holo_pk.instantiate() as Node3D
			if hinst != null:
				pivot.add_child(hinst)
			if not headless:
				var hl := OmniLight3D.new()
				hl.name = "HolocronAura"
				hl.light_color = Color(0.32, 0.88, 1.0)
				hl.light_energy = 1.65
				hl.omni_range = 4.6
				hl.shadow_enabled = false
				pivot.add_child(hl)
			_vfx_root.add_child(pivot)
			_v1380_archive_holocrons.append(pivot)

	# 4. Parked Hero LAAT/i Gunship Escort on the East LAAT Landing Pad in Explore mode (zero Battle wave overlap!)
	if GameConfig.is_explore_mode() and ResourceLoader.exists(LAAT_ESCORT_GLB_PATH):
		var lpk := load(LAAT_ESCORT_GLB_PATH) as PackedScene
		if lpk != null:
			var lbody := StaticBody3D.new()
			lbody.name = "ExploreHeroLaatEscort"
			lbody.position = Vector3(61.8, 0.0, 60.0)
			lbody.rotation.y = deg_to_rad(-118.0)
			lbody.collision_layer = 1
			lbody.collision_mask = 0
			lbody.add_to_group("hangar_ship")
			lbody.add_to_group("cover_surface")
			var linst := lpk.instantiate() as Node3D
			if linst != null:
				lbody.add_child(linst)
			var lcs := CollisionShape3D.new()
			var lbox := BoxShape3D.new()
			lbox.size = Vector3(6.5, 5.2, 14.5)
			lcs.shape = lbox
			lcs.position = Vector3(0.0, 2.6, 0.0)
			lbody.add_child(lcs)
			_props_root.add_child(lbody)
			_v1380_parked_escort_laat = lbody


func _animate_v1380_sketchfab_features(delta: float) -> void:
	var t := _holomap_time
	for i in _v1380_archive_holocrons.size():
		var hp := _v1380_archive_holocrons[i]
		if not is_instance_valid(hp):
			continue
		hp.rotation.y += delta * 0.95
		hp.rotation.x = sin(t * 1.2 + float(i) * 1.7) * 0.18
		hp.position.y = 1.56 + sin(t * 2.1 + float(i) * 2.0) * 0.07


func get_sketchfab_v1380_metrics() -> Dictionary:
	var gonk_n := 0
	var mouse_n := 0
	var jn66_n := 0
	for d in _v1380_living_droids:
		if not is_instance_valid(d):
			continue
		var k := str(d.get("droid_kind"))
		if k == "gonk":
			gonk_n += 1
		elif k == "mouse":
			mouse_n += 1
		elif k == "jn66":
			jn66_n += 1
	var t_metrics: Dictionary = _v1310_tactical_system.call("get_metrics") if (_v1310_tactical_system != null and is_instance_valid(_v1310_tactical_system)) else {}
	return {
		"map_id": _get_map_id(),
		"gonk_droids": gonk_n,
		"mouse_droids": mouse_n,
		"jn66_droids": jn66_n,
		"living_droids_total": gonk_n + mouse_n + jn66_n,
		"shrine_hero_holocrons": int(t_metrics.get("hero_holocrons_mounted", 0)),
		"archive_hero_holocrons": _v1380_archive_holocrons.size(),
		"hero_skyline_traffic": _v1380_hero_traffic.size(),
		"has_explore_escort_laat": is_instance_valid(_v1380_parked_escort_laat),
		"has_crashed_xj6": is_instance_valid(_v1300_crashed_speeder_node),
	}
