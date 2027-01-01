class_name Level2TempleEscape
extends CampaignLevelBase
## Chapter II — Fall of the Temple (Order 66 Temple Escape Gauntlet, v3.0.0).
##
## Features:
## - Connected Coruscant Jedi Temple Escape Route (`temple_grand_hall.glb` -> `temple_archives.glb`
##   -> `temple_east_training.glb` -> `temple_hangar.glb`, aligned at (0, 0, 0) within 0.01 m)
##   bathed in burning fires, smoke, and crimson Order 66 emergency strobes.
## - Professor Huyang AI Companion following at a tactical safe offset, animating with `jedi_anim_lib.glb`,
##   and physically unlocking Temple Security Blast Doors as checkpoints clear.
## - 2 Friendly Jedi Allies (`JediAI`) fighting alongside the Padawan.
## - 3 Guided Escape Checkpoints:
##     1. Workshop Corridor Breach (4 breaching 501st Clone Troopers)
##     2. Burning Grand Hall Nave (6 501st ambush Troopers + Barricades + Force-throwable Power Cells)
##     3. Temple Hangar Boarding (4 Hangar 501st defenders around parked `eta2_anakin.glb` with
##        glowing blue holographic Boarding Beacon Ring -> takeoff to Level 3 Coruscant Blockade!)

signal checkpoint_changed(checkpoint_idx: int, checkpoint_name: String)
signal checkpoint_cleared(checkpoint_idx: int)
signal boarding_ready_changed(ready: bool)
signal escape_completed_signal()

const TEMPLE_ESCAPE_ZONES := [
	{"id": "grand_hall",    "path": "res://assets/environment/temple_grand_hall.glb"},
	{"id": "archives",      "path": "res://assets/environment/temple_archives.glb"},
	{"id": "east_training", "path": "res://assets/environment/temple_east_training.glb"},
	{"id": "hangar",        "path": "res://assets/environment/temple_hangar.glb"},
]

const HUYANG_GLB_PATH := "res://assets/characters/huyang.glb"
const ETA2_GLB_PATH := "res://assets/environment/props/eta2_anakin.glb"
const BARRICADE_GLB_PATH := "res://assets/environment/props/clone_field_barricade.glb"
const POWER_CELL_GLB_PATH := "res://assets/environment/props/explosive_power_cell.glb"
const BLAST_DOOR_SCRIPT_PATH := "res://scripts/world/temple_blast_door.gd"
const TROOPER_SCENE_PATH := "res://scenes/characters/trooper.tscn"
const PROP_SCENE_PATH := "res://scenes/combat/physics_prop.tscn"
const JEDI_AI_SCRIPT_PATH := "res://scripts/ai/jedi_ai.gd"
const TROOPER_AI_SCRIPT_PATH := "res://scripts/ai/trooper_ai.gd"
const CAPTURE_RING_SHADER_PATH := "res://assets/shaders/capture_zone_holo.gdshader"

const PLAYER_SPAWN_POS := Vector3(0.0, 0.05, -28.0)
const PLAYER_SPAWN_YAW := PI # Facing +Z straight down the burning Grand Hall red carpet
const HUYANG_START_POS := Vector3(-2.2, 0.0, -26.5)

const ARCHIVES_GATE_POS := Vector3(20.0, 0.0, 0.0)
const HANGAR_GATE_POS := Vector3(78.0, 0.0, 0.0)
const ETA2_HANGAR_POS := Vector3(108.5, 0.0, 0.0)
const ETA2_HANGAR_YAW := PI * 0.5
const BOARDING_RING_RADIUS := 3.5

const CHECKPOINT_NAMES := {
	1: "Workshop Corridor Breach",
	2: "Burning Grand Hall Nave",
	3: "Temple Hangar Boarding",
}

const CHECKPOINT_RESPAWNS := {
	1: {"pos": Vector3(0.0, 0.05, -28.0), "yaw": PI},
	2: {"pos": Vector3(0.0, 0.05, -14.0), "yaw": PI},
	3: {"pos": Vector3(68.0, 0.05, 0.0),  "yaw": -PI * 0.5},
}

const CP1_TROOPER_SPAWNS := [
	{"pos": Vector3(-4.2, 0.05, -14.0), "yaw": 0.0},
	{"pos": Vector3(-1.4, 0.05, -11.5), "yaw": 0.0},
	{"pos": Vector3(1.4,  0.05, -11.5), "yaw": 0.0},
	{"pos": Vector3(4.2,  0.05, -14.0), "yaw": 0.0},
]

const CP2_TROOPER_SPAWNS := [
	{"pos": Vector3(-5.5, 0.05, -2.5), "yaw": 0.15},
	{"pos": Vector3(-1.8, 0.05,  1.5), "yaw": 0.05},
	{"pos": Vector3(2.2,  0.05,  1.8), "yaw": -0.05},
	{"pos": Vector3(6.5,  0.05, -2.0), "yaw": 0.45},
	{"pos": Vector3(11.0, 0.05,  2.2), "yaw": 0.95},
	{"pos": Vector3(14.5, 0.05, -1.5), "yaw": 1.25},
]

const CP3_TROOPER_SPAWNS := [
	{"pos": Vector3(91.5,  0.05, -4.5), "yaw": PI * 0.5},
	{"pos": Vector3(94.0,  0.05,  4.2), "yaw": PI * 0.5},
	{"pos": Vector3(101.0, 0.05, -5.5), "yaw": PI * 0.5},
	{"pos": Vector3(102.0, 0.05,  5.2), "yaw": PI * 0.5},
]

const BARRICADE_PLACEMENTS := [
	{"pos": Vector3(-3.0, 0.0, -15.5), "yaw": 0.0},
	{"pos": Vector3(3.0,  0.0, -15.5), "yaw": 0.0},
	{"pos": Vector3(-4.5, 0.0, -0.8),  "yaw": 0.18},
	{"pos": Vector3(0.2,  0.0,  3.2),  "yaw": 0.0},
	{"pos": Vector3(7.5,  0.0, -0.5),  "yaw": 0.65},
	{"pos": Vector3(12.5, 0.0,  0.8),  "yaw": 1.35},
	{"pos": Vector3(93.0, 0.0, -2.2),  "yaw": 1.57},
	{"pos": Vector3(93.0, 0.0,  2.4),  "yaw": 1.57},
]

const POWER_CELL_PLACEMENTS := [
	Vector3(0.0,  0.70, -16.5),
	Vector3(-2.8, 0.70, -3.5),
	Vector3(4.2,  0.70,  0.5),
	Vector3(10.0, 0.70, -3.2),
	Vector3(96.5, 0.70, -3.8),
	Vector3(97.5, 0.70,  3.8),
]

const FIRE_POSITIONS := [
	Vector3(-7.5, 0.0, -24.0),
	Vector3(7.5,  0.0, -20.0),
	Vector3(-6.2, 0.0, -8.5),
	Vector3(6.8,  0.0,  6.5),
	Vector3(-5.0, 0.0,  14.0),
	Vector3(16.5, 0.0, -5.0),
	Vector3(34.0, 0.0,  4.2),
	Vector3(62.0, 0.0, -4.5),
	Vector3(86.0, 0.0, -8.5),
	Vector3(114.0, 0.0,  7.5),
]

var checkpoint_index: int = 1 # 1..3
var checkpoints_cleared: int = 0
var boarding_ready: bool = false
var escape_completed: bool = false
var total_enemies_spawned: int = 0

var _nav_region: NavigationRegion3D = null
var _env_root: Node3D = null
var _props_root: Node3D = null
var _vfx_root: Node3D = null

var _jedi_scene: PackedScene = null
var _trooper_scene: PackedScene = null
var _prop_scene: PackedScene = null
var _jedi_ai_script: Script = null
var _trooper_ai_script: Script = null
var _blast_door_script: Script = null

var _huyang_npc: Node3D = null
var _huyang_moving: bool = false
var _huyang_target_override: Vector3 = Vector3.ZERO
var _huyang_has_override: bool = false

var _allied_jedi: Array[Node3D] = []
var _active_troopers: Array[Node3D] = []
var _cover_anchors: Array[Vector3] = []
var _fire_lights: Array[Dictionary] = []
var _emergency_strobes: Array[OmniLight3D] = []

var _archives_gate_door: Node3D = null
var _hangar_gate_door: Node3D = null
var _eta2_node: Node3D = null
var _eta2_thruster_light: OmniLight3D = null
var _boarding_ring_mesh: MeshInstance3D = null
var _boarding_ring_mat: ShaderMaterial = null
var _boarding_prompt_lbl: Label3D = null
var _waypoint_marker: Node3D = null
var _waypoint_diamond: MeshInstance3D = null

var _spawn_uid: int = 0
var _clock: float = 0.0
var _player_respawn_timer: float = -1.0
var _takeoff_timer: float = -1.0
var _transition_started: bool = false
var _cp2_spawned: bool = false
var _cp3_spawned: bool = false


func _ready() -> void:
	level_index = 2
	_capture_mouse_on_desktop = true
	super._ready()
	add_to_group("level2_temple_escape")

	_resolve_roots()
	_load_packed_assets()
	_setup_burning_temple_environment()
	_build_temple_escape_architecture()
	_setup_navigation()
	_spawn_burning_fires_and_props()
	_spawn_eta2_interceptor_and_beacon()
	_build_waypoint_marker()

	setup_player_and_vr(PLAYER_SPAWN_POS, PLAYER_SPAWN_YAW, true)
	_configure_campaign_hud()
	if is_instance_valid(player_node) and player_node.has_signal("died"):
		if not player_node.is_connected("died", _on_player_died):
			player_node.connect("died", _on_player_died)

	_spawn_huyang_companion()
	_spawn_friendly_jedi_allies()

	if DisplayServer.get_name() != "headless" and AudioManager != null:
		if AudioManager.has_method("set_reverb_preset"):
			AudioManager.set_reverb_preset("grand_hall")
		AudioManager.play_music("temple_ambient_theme")

	show_campaign_message("CHAPTER II — FALL OF THE TEMPLE", 3.6)
	_start_checkpoint_1()


func _process(delta: float) -> void:
	super._process(delta)
	_clock += delta
	_animate_fires_and_strobes(delta)
	_tick_huyang_companion(delta)
	_tick_waypoint_and_boarding(delta)
	_tick_player_respawn(delta)
	_tick_takeoff_sequence(delta)


func _unhandled_input(event: InputEvent) -> void:
	if get_tree() != null and get_tree().paused:
		return
	if boarding_ready and not escape_completed:
		if event is InputEventKey and (event as InputEventKey).pressed and not (event as InputEventKey).echo:
			if (event as InputEventKey).keycode == KEY_E:
				if is_instance_valid(player_node) and player_node.global_position.distance_to(ETA2_HANGAR_POS) <= BOARDING_RING_RADIUS + 1.5:
					_trigger_eta2_takeoff()
					get_viewport().set_input_as_handled()


# ==============================================================================
# PUBLIC TESTABLE ESCAPE API (FOR SUITE [59] & DEBUG)
# ==============================================================================

func get_escape_status() -> Dictionary:
	return {
		"checkpoint_index": checkpoint_index,
		"checkpoint_name": str(CHECKPOINT_NAMES.get(checkpoint_index, "")),
		"checkpoints_cleared": checkpoints_cleared,
		"remaining_enemies": get_remaining_enemy_count(),
		"total_enemies_spawned": total_enemies_spawned,
		"allied_jedi_alive": get_allied_jedi_alive_count(),
		"huyang_present": is_instance_valid(_huyang_npc),
		"huyang_pos": _huyang_npc.global_position if is_instance_valid(_huyang_npc) else Vector3.ZERO,
		"eta2_present": is_instance_valid(_eta2_node),
		"eta2_pos": _eta2_node.global_position if is_instance_valid(_eta2_node) else Vector3.ZERO,
		"boarding_ready": boarding_ready,
		"escape_completed": escape_completed,
		"archives_gate_open": _is_door_open(_archives_gate_door),
		"hangar_gate_open": _is_door_open(_hangar_gate_door),
	}


func get_remaining_enemy_count() -> int:
	var n := 0
	for t in _active_troopers:
		if is_instance_valid(t) and not bool(t.get("is_dead")):
			n += 1
	return n


func get_allied_jedi_alive_count() -> int:
	var n := 0
	for j in _allied_jedi:
		if is_instance_valid(j) and not bool(j.get("is_dead")):
			n += 1
	return n


## Deterministically clears the active checkpoint squad and advances 1 -> 2 -> 3 -> Escape Complete!
func advance_checkpoint_debug() -> Dictionary:
	# Neutralize every currently alive checkpoint trooper cleanly
	for t in _active_troopers.duplicate():
		if is_instance_valid(t) and not bool(t.get("is_dead")):
			if t.has_method("apply_damage"):
				t.call("apply_damage", 9999.0, player_node, Vector3.ZERO, Vector3.ZERO)
			else:
				t.set("is_dead", true)
				t.queue_free()
	_active_troopers.clear()

	if checkpoint_index == 1:
		_on_checkpoint_1_cleared()
	elif checkpoint_index == 2:
		_on_checkpoint_2_cleared()
	elif checkpoint_index == 3:
		if not boarding_ready:
			_on_checkpoint_3_cleared()
		else:
			_trigger_eta2_takeoff()
	return get_escape_status()


# ==============================================================================
# AI LEVEL QUERY CONTRACTS (TrooperAI & JediAI compatibility)
# ==============================================================================

func get_cover_anchors_in_radius(pos: Vector3, radius: float) -> Array:
	var out: Array = []
	var r_sq := radius * radius
	for a in _cover_anchors:
		if a.distance_squared_to(pos) <= r_sq:
			out.append(a)
	return out


func get_nearest_cover_anchor(pos: Vector3) -> Vector3:
	var best := pos
	var best_d := INF
	for a in _cover_anchors:
		var d := a.distance_squared_to(pos)
		if d < best_d:
			best_d = d
			best = a
	return best


func is_position_in_dark_zone(_pos: Vector3) -> bool:
	return false


func get_high_ground_perches() -> Array:
	return []


func get_jedi_hiding_spots() -> Array:
	return []


func get_patrol_waypoints() -> Array:
	return [
		{"pos": Vector3(0.0, 0.0, -14.0)},
		{"pos": Vector3(6.0, 0.0, 0.0)},
		{"pos": Vector3(45.0, 0.0, 0.0)},
		{"pos": Vector3(96.0, 0.0, 0.0)},
	]


# ==============================================================================
# CHECKPOINT STATE MACHINE (1 -> 2 -> 3 -> ETA-2 TAKEOFF)
# ==============================================================================

func _start_checkpoint_1() -> void:
	checkpoint_index = 1
	checkpoints_cleared = 0
	boarding_ready = false
	set_objective("Checkpoint 1/3 — Defeat Breaching 501st Clone Squad")
	checkpoint_changed.emit(1, CHECKPOINT_NAMES[1])

	play_campaign_audio(
		"camp_order66_alarm",
		"PROFESSOR HUYANG",
		"The 501st have breached the upper Grand Hall! Defend the corridor and push toward the Hangar!"
	)
	_spawn_trooper_squad(CP1_TROOPER_SPAWNS, "CP1")
	_set_waypoint_target(Vector3(0.0, 0.0, -12.0))


func _on_checkpoint_1_cleared() -> void:
	if checkpoints_cleared >= 1:
		return
	checkpoints_cleared = 1
	checkpoint_cleared.emit(1)
	checkpoint_index = 2
	set_objective("Checkpoint 2/3 — Fight Through the Burning Grand Hall Nave")
	show_campaign_message("CORRIDOR BREACH CLEARED — ADVANCE DOWN THE GRAND HALL", 2.8)
	checkpoint_changed.emit(2, CHECKPOINT_NAMES[2])

	play_campaign_audio(
		"",
		"PROFESSOR HUYANG",
		"Well fought! Another 501st platoon is digging in down the central nave — use those explosive power cells!"
	)
	if not _cp2_spawned:
		_cp2_spawned = true
		_spawn_trooper_squad(CP2_TROOPER_SPAWNS, "CP2")
	_set_waypoint_target(Vector3(10.0, 0.0, 0.0))


func _on_checkpoint_2_cleared() -> void:
	if checkpoints_cleared >= 2:
		return
	checkpoints_cleared = 2
	checkpoint_cleared.emit(2)
	checkpoint_index = 3
	set_objective("Checkpoint 3/3 — Reach the Temple Hangar & Clear the Eta-2 Interceptor")
	show_campaign_message("GRAND HALL CLEARED — HUYANG UNLOCKING HANGAR GATES!", 3.2)
	checkpoint_changed.emit(3, CHECKPOINT_NAMES[3])

	# Professor Huyang rushes ahead to unlock the blast doors to Archives & Hangar!
	_huyang_target_override = ARCHIVES_GATE_POS + Vector3(-1.2, 0.0, 0.0)
	_huyang_has_override = true
	_open_door_with_fx(_archives_gate_door)
	_open_door_with_fx(_hangar_gate_door)

	play_campaign_audio(
		"",
		"PROFESSOR HUYANG",
		"Blast doors overridden! Straight through the Archives into the Temple Hangar — an Eta-2 Interceptor is fueled on the deck!"
	)
	if not _cp3_spawned:
		_cp3_spawned = true
		_spawn_trooper_squad(CP3_TROOPER_SPAWNS, "CP3")
	_set_waypoint_target(ETA2_HANGAR_POS)


func _on_checkpoint_3_cleared() -> void:
	if checkpoints_cleared >= 3:
		return
	checkpoints_cleared = 3
	boarding_ready = true
	checkpoint_cleared.emit(3)
	boarding_ready_changed.emit(true)

	# Send Huyang right beside the Eta-2 cockpit to prep hyperdrive
	_huyang_target_override = ETA2_HANGAR_POS + Vector3(-3.4, 0.0, -2.2)
	_huyang_has_override = true

	set_objective("Board the Eta-2 Actis Interceptor (Enter Glowing Ring / Press E)")
	show_campaign_message("HANGAR SECURED — BOARD THE ETA-2 INTERCEPTOR!", 3.4)
	play_campaign_audio(
		"",
		"PROFESSOR HUYANG",
		"Hangar deck is clear! Get into the Eta-2 cockpit — I am slaving my nav-core to the astromech socket!"
	)
	if _boarding_ring_mat != null:
		_boarding_ring_mat.set_shader_parameter("zone_color", Color(0.28, 0.96, 1.0, 1.0))
		_boarding_ring_mat.set_shader_parameter("capture_progress", 1.0)
		_boarding_ring_mat.set_shader_parameter("contested_pulse", 0.65)
	if is_instance_valid(_boarding_prompt_lbl):
		_boarding_prompt_lbl.text = "BOARD ETA-2 INTERCEPTOR\n[ENTER RING / PRESS E]"
		_boarding_prompt_lbl.modulate = Color(0.45, 0.96, 1.0, 0.98)


func _trigger_eta2_takeoff() -> void:
	if escape_completed:
		return
	escape_completed = true
	_takeoff_timer = 0.25 if DisplayServer.get_name() == "headless" else 2.2
	escape_completed_signal.emit()

	set_objective("Launching into Coruscant Orbit...")
	show_campaign_message("ETA-2 LAUNCHING — BREAKING CORUSCANT ORBIT", 2.4)
	play_campaign_audio("camp_eta2_cockpit_loop", "", "", ETA2_HANGAR_POS, true)
	if DisplayServer.get_name() != "headless" and AudioManager != null:
		AudioManager.play_2d("laat_flyby", -2.0, 1.15)
	if is_vr_active() and XRManager != null:
		XRManager.trigger_haptic("left", 0.65, 0.28, 120.0)
		XRManager.trigger_haptic("right", 0.65, 0.28, 120.0)
	if is_instance_valid(_eta2_thruster_light):
		_eta2_thruster_light.light_energy = 7.5
	if is_instance_valid(_eta2_node) and is_inside_tree():
		var tw := create_tween().set_parallel(true)
		tw.set_ease(Tween.EASE_IN).set_trans(Tween.TRANS_QUAD)
		tw.tween_property(_eta2_node, "position", ETA2_HANGAR_POS + Vector3(8.0, 3.2, 0.0), 2.0)


func _on_enemy_trooper_died(_character: CharacterBase = null, _killer: Node = null) -> void:
	if escape_completed:
		return
	var rem := get_remaining_enemy_count()
	if rem > 0:
		return
	if checkpoint_index == 1:
		_on_checkpoint_1_cleared()
	elif checkpoint_index == 2:
		_on_checkpoint_2_cleared()
	elif checkpoint_index == 3 and not boarding_ready:
		_on_checkpoint_3_cleared()


func _on_player_died(_character: CharacterBase = null, _killer: Node = null) -> void:
	if escape_completed or _player_respawn_timer > 0.0:
		return
	_player_respawn_timer = 2.2
	show_campaign_message("RECOVERING AT LAST CHECKPOINT...", 2.1)


func _tick_player_respawn(delta: float) -> void:
	if _player_respawn_timer < 0.0:
		return
	_player_respawn_timer -= delta
	if _player_respawn_timer <= 0.0:
		_player_respawn_timer = -1.0
		_respawn_player_at_checkpoint()


func _respawn_player_at_checkpoint() -> void:
	if not is_instance_valid(player_node):
		return
	var sp: Dictionary = CHECKPOINT_RESPAWNS.get(checkpoint_index, CHECKPOINT_RESPAWNS[1])
	var pos: Vector3 = sp["pos"]
	var yaw: float = float(sp["yaw"])
	if player_node.has_method("revive_at"):
		player_node.call("revive_at", pos, yaw)
	else:
		player_node.global_position = pos
		player_node.rotation.y = yaw
		if "is_dead" in player_node:
			player_node.set("is_dead", false)
		if "max_health" in player_node and "health" in player_node:
			player_node.set("health", float(player_node.get("max_health")))
	align_character_camera_yaw(player_node, yaw)


func _tick_takeoff_sequence(delta: float) -> void:
	if _takeoff_timer < 0.0:
		return
	_takeoff_timer -= delta
	if _takeoff_timer <= 0.0 and not _transition_started:
		_takeoff_timer = -1.0
		_transition_started = true
		advance_to_next_level()


# ==============================================================================
# SCENE CONSTRUCTION — TEMPLE ZONES, DOORS, FIRES, PROPS & ETA-2 INTERCEPTOR
# ==============================================================================

func _resolve_roots() -> void:
	_nav_region = get_node_or_null("TempleNavigation") as NavigationRegion3D
	if _nav_region == null:
		_nav_region = NavigationRegion3D.new()
		_nav_region.name = "TempleNavigation"
		add_child(_nav_region)
	_env_root = _nav_region.get_node_or_null("EnvironmentRoot") as Node3D
	if _env_root == null:
		_env_root = Node3D.new()
		_env_root.name = "EnvironmentRoot"
		_nav_region.add_child(_env_root)
	_props_root = get_node_or_null("PropsRoot") as Node3D
	if _props_root == null:
		_props_root = Node3D.new()
		_props_root.name = "PropsRoot"
		add_child(_props_root)
	_vfx_root = get_node_or_null("VfxRoot") as Node3D
	if _vfx_root == null:
		_vfx_root = Node3D.new()
		_vfx_root.name = "VfxRoot"
		add_child(_vfx_root)


func _load_packed_assets() -> void:
	if ResourceLoader.exists(JEDI_SCENE_PATH):
		_jedi_scene = load(JEDI_SCENE_PATH) as PackedScene
	if ResourceLoader.exists(TROOPER_SCENE_PATH):
		_trooper_scene = load(TROOPER_SCENE_PATH) as PackedScene
	if ResourceLoader.exists(PROP_SCENE_PATH):
		_prop_scene = load(PROP_SCENE_PATH) as PackedScene
	if ResourceLoader.exists(JEDI_AI_SCRIPT_PATH):
		_jedi_ai_script = load(JEDI_AI_SCRIPT_PATH) as Script
	if ResourceLoader.exists(TROOPER_AI_SCRIPT_PATH):
		_trooper_ai_script = load(TROOPER_AI_SCRIPT_PATH) as Script
	if ResourceLoader.exists(BLAST_DOOR_SCRIPT_PATH):
		_blast_door_script = load(BLAST_DOOR_SCRIPT_PATH) as Script


func _setup_burning_temple_environment() -> void:
	var is_mobile := GameConfig.is_mobile_renderer()
	_world_env_node = get_node_or_null("WorldEnvironment") as WorldEnvironment
	if _world_env_node == null:
		_world_env_node = WorldEnvironment.new()
		_world_env_node.name = "WorldEnvironment"
		add_child(_world_env_node)

	var env := Environment.new()
	env.background_mode = Environment.BG_SKY
	var sky := Sky.new()
	var sky_mat := ProceduralSkyMaterial.new()
	# Coruscant siege night: dark indigo upper sky, burning orange-crimson horizon
	sky_mat.sky_top_color = Color(0.03, 0.04, 0.09)
	sky_mat.sky_horizon_color = Color(0.46, 0.16, 0.08)
	sky_mat.ground_bottom_color = Color(0.02, 0.02, 0.03)
	sky_mat.ground_horizon_color = Color(0.24, 0.09, 0.05)
	sky.sky_material = sky_mat
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_energy = 0.62
	env.ambient_light_sky_contribution = 0.55
	env.tonemap_mode = Environment.TONE_MAPPER_AGX
	env.tonemap_exposure = 1.02
	env.glow_enabled = true
	env.glow_intensity = 0.50
	env.glow_bloom = 0.16
	env.glow_hdr_threshold = 1.06
	env.fog_enabled = true
	env.fog_light_color = Color(0.32, 0.13, 0.09)
	env.fog_light_energy = 0.62
	env.fog_density = 0.0052
	env.volumetric_fog_enabled = not is_mobile
	env.volumetric_fog_density = 0.011
	env.volumetric_fog_albedo = Color(0.48, 0.22, 0.14)
	env.volumetric_fog_length = 48.0
	_world_env_node.environment = env

	_sun_light_node = get_node_or_null("SunDirectionalLight") as DirectionalLight3D
	if _sun_light_node == null:
		_sun_light_node = DirectionalLight3D.new()
		_sun_light_node.name = "SunDirectionalLight"
		add_child(_sun_light_node)
	_sun_light_node.light_color = Color(0.88, 0.64, 0.52)
	_sun_light_node.light_energy = 0.92
	_sun_light_node.shadow_enabled = true
	_sun_light_node.directional_shadow_max_distance = 52.0
	_sun_light_node.rotation_degrees = Vector3(-48.0, -35.0, 0.0)

	# Crimson Order 66 emergency strobe lights along the escape route
	_emergency_strobes.clear()
	var strobe_positions := [
		Vector3(0.0,  5.5, -24.0),
		Vector3(0.0,  5.5,  0.0),
		Vector3(35.0, 5.2,  0.0),
		Vector3(64.0, 5.2,  0.0),
		Vector3(96.0, 6.2,  0.0),
	]
	var strobe_root := Node3D.new()
	strobe_root.name = "Order66EmergencyStrobes"
	add_child(strobe_root)
	for i in strobe_positions.size():
		var sl := OmniLight3D.new()
		sl.name = "EmergencyStrobe_%d" % i
		sl.position = strobe_positions[i]
		sl.light_color = Color(1.0, 0.12, 0.08)
		sl.light_energy = 2.8
		sl.omni_range = 24.0
		sl.omni_attenuation = 1.35
		sl.shadow_enabled = false
		strobe_root.add_child(sl)
		_emergency_strobes.append(sl)


func _build_temple_escape_architecture() -> void:
	var skip_kw := PackedStringArray(["skyline", "distant", "traffic", "cloud", "fx_"])
	for zspec in TEMPLE_ESCAPE_ZONES:
		var zpath := str(zspec["path"])
		if not ResourceLoader.exists(zpath):
			continue
		var packed := load(zpath) as PackedScene
		if packed == null:
			continue
		var inst := packed.instantiate() as Node3D
		if inst == null:
			continue
		inst.name = "Zone_%s" % str(zspec["id"])
		_env_root.add_child(inst)
		create_trimesh_colliders(inst, 1, skip_kw)

	# Continuous safety ground slab spanning Grand Hall -> Archives -> East Training -> Hangar
	var floor_body := StaticBody3D.new()
	floor_body.name = "TempleEscapeSafetyFloor"
	floor_body.collision_layer = 1
	floor_body.collision_mask = 0
	var floor_cs := CollisionShape3D.new()
	var floor_box := BoxShape3D.new()
	floor_box.size = Vector3(156.0, 0.5, 88.0)
	floor_cs.shape = floor_box
	floor_cs.position = Vector3(52.0, -0.25, 0.0)
	floor_body.add_child(floor_cs)
	_env_root.add_child(floor_body)

	# Interactive Temple Security Blast Doors unlocked by Huyang during the escape!
	_archives_gate_door = _spawn_blast_door("ArchivesGateDoor", ARCHIVES_GATE_POS, PI * 0.5, true)
	_hangar_gate_door = _spawn_blast_door("HangarGateDoor", HANGAR_GATE_POS, PI * 0.5, true)

	# Sealed perimeter doors on unused Grand Hall exits to frame the linear escape gauntlet
	_spawn_blast_door("WorkshopRearSeal", Vector3(0.0, 0.0, -37.2), 0.0, true)
	_spawn_blast_door("WestWingSeal",     Vector3(-19.8, 0.0, 0.0), PI * 0.5, true)
	_spawn_blast_door("SouthTerraceSeal", Vector3(0.0, 0.0, 37.2), 0.0, true)


func _spawn_blast_door(door_name: String, pos: Vector3, yaw: float, closed: bool) -> Node3D:
	if _blast_door_script == null:
		return null
	var door := _blast_door_script.new() as Node3D
	if door == null:
		return null
	door.name = door_name
	if "door_id" in door:
		door.set("door_id", door_name.to_lower())
	if "start_closed" in door:
		door.set("start_closed", closed)
	_props_root.add_child(door)
	door.global_position = pos
	door.rotation.y = yaw
	return door


func _open_door_with_fx(door: Node3D) -> void:
	if not is_instance_valid(door):
		return
	if door.has_method("force_open"):
		door.call("force_open")
	if DisplayServer.get_name() != "headless":
		if AudioManager != null:
			AudioManager.play_3d("laat_door_open", door.global_position + Vector3(0.0, 1.8, 0.0), -2.0)
		if VfxManager != null and VfxManager.has_method("spawn_sparks"):
			VfxManager.call("spawn_sparks", door.global_position + Vector3(0.0, 1.6, 0.0), Vector3.UP, 16)


func _is_door_open(door: Node3D) -> bool:
	if not is_instance_valid(door):
		return true
	if door.has_method("is_passable"):
		return bool(door.call("is_passable"))
	return true


func _setup_navigation() -> void:
	var nav_mesh := NavigationMesh.new()
	nav_mesh.agent_radius = 0.42
	nav_mesh.agent_height = 1.8
	nav_mesh.agent_max_climb = 0.55
	nav_mesh.agent_max_slope = 42.0
	nav_mesh.cell_size = 0.35
	nav_mesh.cell_height = 0.25
	nav_mesh.geometry_parsed_geometry_type = NavigationMesh.PARSED_GEOMETRY_STATIC_COLLIDERS
	nav_mesh.geometry_collision_mask = 1
	_nav_region.navigation_mesh = nav_mesh

	# Instant walkable polygon spanning Grand Hall through Temple Hangar so AI works immediately!
	nav_mesh.vertices = PackedVector3Array([
		Vector3(-19.0, 0.05, -36.0),
		Vector3(124.0, 0.05, -36.0),
		Vector3(124.0, 0.05,  36.0),
		Vector3(-19.0, 0.05,  36.0),
	])
	nav_mesh.add_polygon(PackedInt32Array([0, 1, 2, 3]))
	TrooperAI.set_nav_baked(true)

	if DisplayServer.get_name() != "headless":
		call_deferred("_bake_escape_navmesh_deferred")


func _bake_escape_navmesh_deferred() -> void:
	if not is_instance_valid(_nav_region) or _nav_region.navigation_mesh == null:
		return
	_nav_region.bake_navigation_mesh(true)


func _spawn_burning_fires_and_props() -> void:
	_fire_lights.clear()
	_cover_anchors.clear()
	var is_mobile := GameConfig.is_mobile_renderer()
	var max_fire_lights := 3 if is_mobile else 5
	var lights_used := 0

	# 1. Burning Temple fire & smoke emitters along the carpet, Archives & Hangar
	if VfxManager != null and VfxManager.has_method("create_fire_node"):
		for i in FIRE_POSITIONS.size():
			var fp: Vector3 = FIRE_POSITIONS[i]
			var cast_light := lights_used < max_fire_lights
			if cast_light:
				lights_used += 1
			var fire_node: Node3D = VfxManager.call("create_fire_node", fp, 1.15, cast_light, true, 1.15, false)
			if fire_node != null:
				fire_node.name = "EscapeFire_%d" % i
				_vfx_root.add_child(fire_node)
				var fl := fire_node.get_node_or_null("FireLight") as OmniLight3D
				if fl != null:
					_fire_lights.append({
						"light": fl,
						"base_energy": fl.light_energy,
						"phase": float(i) * 1.73,
						"speed": 6.8 + fmod(float(i) * 1.29, 2.6),
					})

	# 2. Tactical 501st Field Barricades (with cover anchors for TrooperAI!)
	var bar_packed: PackedScene = load(BARRICADE_GLB_PATH) as PackedScene if ResourceLoader.exists(BARRICADE_GLB_PATH) else null
	for i in BARRICADE_PLACEMENTS.size():
		var spec: Dictionary = BARRICADE_PLACEMENTS[i]
		var bp: Vector3 = spec["pos"]
		var byaw: float = float(spec["yaw"])
		var holder := StaticBody3D.new()
		holder.name = "FieldBarricade_%d" % i
		holder.collision_layer = 1 | 4
		holder.collision_mask = 0
		holder.add_to_group("cover_surface")
		_props_root.add_child(holder)
		holder.global_position = bp
		holder.rotation.y = byaw
		var cs := CollisionShape3D.new()
		var box := BoxShape3D.new()
		box.size = Vector3(2.36, 1.18, 0.72)
		cs.shape = box
		cs.position = Vector3(0.0, 0.59, 0.0)
		holder.add_child(cs)
		if bar_packed != null:
			var bmesh := bar_packed.instantiate() as Node3D
			if bmesh != null:
				holder.add_child(bmesh)
		# Register tactical cover anchors behind & beside each barricade
		var fwd := Vector3(-sin(byaw), 0.0, -cos(byaw))
		_cover_anchors.append(bp + fwd * 1.05)
		_cover_anchors.append(bp - fwd * 1.05)

	# 3. Force-throwable Explosive Power Cells (PhysicsProps!)
	if _prop_scene != null:
		var cell_packed: PackedScene = load(POWER_CELL_GLB_PATH) as PackedScene if ResourceLoader.exists(POWER_CELL_GLB_PATH) else null
		for i in POWER_CELL_PLACEMENTS.size():
			var prop := _prop_scene.instantiate() as RigidBody3D
			if prop == null:
				continue
			prop.name = "EscapePowerCell_%d" % i
			if "prop_id" in prop:
				prop.set("prop_id", "explosive_power_cell")
			if "is_explosive" in prop:
				prop.set("is_explosive", true)
			if "is_force_throwable" in prop:
				prop.set("is_force_throwable", true)
			if "destructible" in prop:
				prop.set("destructible", true)
			prop.mass = 22.0
			_props_root.add_child(prop)
			prop.global_position = POWER_CELL_PLACEMENTS[i]
			prop.add_to_group("physics_prop")
			prop.add_to_group("physics_props")
			prop.add_to_group("explosive_power_cell")
			if cell_packed != null:
				var cinst := cell_packed.instantiate() as Node3D
				if cinst != null:
					var vis_anchor := prop.get_node_or_null("VisualRoot")
					if vis_anchor != null:
						for c in vis_anchor.get_children():
							c.queue_free()
						vis_anchor.add_child(cinst)
					else:
						prop.add_child(cinst)


func _spawn_eta2_interceptor_and_beacon() -> void:
	_eta2_node = Node3D.new()
	_eta2_node.name = "EscapeEta2Interceptor"
	_props_root.add_child(_eta2_node)
	_eta2_node.global_position = ETA2_HANGAR_POS
	_eta2_node.rotation.y = ETA2_HANGAR_YAW

	if ResourceLoader.exists(ETA2_GLB_PATH):
		var packed := load(ETA2_GLB_PATH) as PackedScene
		if packed != null:
			var ship := packed.instantiate() as Node3D
			if ship != null:
				ship.name = "Eta2AnakinMesh"
				_eta2_node.add_child(ship)

	if DisplayServer.get_name() != "headless":
		_eta2_thruster_light = OmniLight3D.new()
		_eta2_thruster_light.name = "Eta2BoardingBeaconLight"
		_eta2_thruster_light.position = Vector3(0.0, 2.2, 0.0)
		_eta2_thruster_light.light_color = Color(0.24, 0.78, 1.0)
		_eta2_thruster_light.light_energy = 3.2
		_eta2_thruster_light.omni_range = 14.0
		_eta2_thruster_light.shadow_enabled = false
		_eta2_node.add_child(_eta2_thruster_light)

	# Glowing blue holographic Boarding Beacon Ring (radius = 3.5 m) around the parked Eta-2
	_boarding_ring_mesh = MeshInstance3D.new()
	_boarding_ring_mesh.name = "Eta2BoardingBeaconRing"
	var quad := QuadMesh.new()
	quad.size = Vector2(BOARDING_RING_RADIUS * 2.0, BOARDING_RING_RADIUS * 2.0)
	_boarding_ring_mesh.mesh = quad
	_boarding_ring_mesh.position = ETA2_HANGAR_POS + Vector3(0.0, 0.04, 0.0)
	_boarding_ring_mesh.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
	_boarding_ring_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if ResourceLoader.exists(CAPTURE_RING_SHADER_PATH):
		var sh := load(CAPTURE_RING_SHADER_PATH) as Shader
		if sh != null:
			_boarding_ring_mat = ShaderMaterial.new()
			_boarding_ring_mat.shader = sh
			_boarding_ring_mat.set_shader_parameter("zone_color", Color(0.22, 0.62, 1.0, 1.0))
			_boarding_ring_mat.set_shader_parameter("capture_progress", 0.35)
			_boarding_ring_mat.set_shader_parameter("contested_pulse", 0.25)
			_boarding_ring_mat.set_shader_parameter("ring_opacity", 0.88)
			_boarding_ring_mesh.material_override = _boarding_ring_mat
	_vfx_root.add_child(_boarding_ring_mesh)

	_boarding_prompt_lbl = Label3D.new()
	_boarding_prompt_lbl.name = "Eta2BoardingLabel"
	_boarding_prompt_lbl.position = ETA2_HANGAR_POS + Vector3(0.0, 3.1, 0.0)
	_boarding_prompt_lbl.font_size = 36
	_boarding_prompt_lbl.pixel_size = 0.0028
	_boarding_prompt_lbl.modulate = Color(0.95, 0.82, 0.44, 0.92)
	_boarding_prompt_lbl.outline_modulate = Color(0.02, 0.03, 0.06, 0.90)
	_boarding_prompt_lbl.outline_size = 8
	_boarding_prompt_lbl.billboard = BaseMaterial3D.BILLBOARD_FIXED_Y
	_boarding_prompt_lbl.text = "CLEAR HANGAR DEFENDERS TO BOARD ETA-2"
	_vfx_root.add_child(_boarding_prompt_lbl)


func _build_waypoint_marker() -> void:
	_waypoint_marker = Node3D.new()
	_waypoint_marker.name = "EscapeWaypointBeacon"
	_vfx_root.add_child(_waypoint_marker)

	_waypoint_diamond = MeshInstance3D.new()
	var pm := PrismMesh.new()
	pm.size = Vector3(0.45, 0.72, 0.45)
	_waypoint_diamond.mesh = pm
	_waypoint_diamond.position = Vector3(0.0, 2.35, 0.0)
	_waypoint_diamond.rotation_degrees = Vector3(180.0, 0.0, 0.0)
	_waypoint_diamond.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.albedo_color = Color(0.32, 0.86, 1.0, 0.82)
	_waypoint_diamond.material_override = mat
	_waypoint_marker.add_child(_waypoint_diamond)


func _set_waypoint_target(pos: Vector3) -> void:
	if is_instance_valid(_waypoint_marker):
		_waypoint_marker.global_position = Vector3(pos.x, 0.0, pos.z)


# ==============================================================================
# COMPANIONS, ALLIED JEDI & 501ST CLONE SQUADS
# ==============================================================================

func _spawn_huyang_companion() -> void:
	_huyang_npc = spawn_campaign_npc(HUYANG_GLB_PATH, "Professor Huyang", HUYANG_START_POS, PLAYER_SPAWN_YAW)
	if is_instance_valid(_huyang_npc):
		_huyang_npc.add_to_group("huyang_companion")


func _tick_huyang_companion(delta: float) -> void:
	if not is_instance_valid(_huyang_npc) or not is_instance_valid(player_node):
		return

	var target_pos: Vector3
	if _huyang_has_override:
		target_pos = _huyang_target_override
		if _huyang_npc.global_position.distance_to(target_pos) < 1.1:
			_huyang_has_override = false
	else:
		# Follow player at a clean safe tactical offset behind & left so Huyang never blocks saber swings
		var p_fwd := -player_node.global_transform.basis.z
		p_fwd.y = 0.0
		if p_fwd.length_squared() < 0.01:
			p_fwd = Vector3.FORWARD
		p_fwd = p_fwd.normalized()
		var p_left := Vector3(-p_fwd.z, 0.0, p_fwd.x)
		target_pos = player_node.global_position - p_fwd * 2.8 + p_left * 1.45
		target_pos.y = 0.0

	var to_target := target_pos - _huyang_npc.global_position
	to_target.y = 0.0
	var dist := to_target.length()

	if dist > 26.0:
		# Catch-up teleport if player Force-dashed far ahead through doors
		_huyang_npc.global_position = target_pos
		play_npc_anim(_huyang_npc, "jedi_idle_ready", 0.15, 1.0)
		_huyang_moving = false
		return

	if dist > 1.35:
		var spd := 5.2 if dist > 5.5 else 2.6
		var move_v := to_target.normalized() * minf(spd * delta, dist)
		_huyang_npc.global_position += move_v
		_huyang_npc.global_position.y = 0.0
		var desired_yaw := compute_yaw_toward(_huyang_npc.global_position, target_pos)
		_huyang_npc.rotation.y = lerp_angle(_huyang_npc.rotation.y, desired_yaw, clampf(delta * 7.0, 0.0, 1.0))
		play_npc_anim(_huyang_npc, "jedi_run" if spd > 3.5 else "jedi_walk", 0.2, 1.0)
		_huyang_moving = true
	else:
		var look_yaw := compute_yaw_toward(_huyang_npc.global_position, player_node.global_position)
		_huyang_npc.rotation.y = lerp_angle(_huyang_npc.rotation.y, look_yaw, clampf(delta * 5.0, 0.0, 1.0))
		if _huyang_moving:
			play_npc_anim(_huyang_npc, "jedi_idle_ready", 0.22, 1.0)
			_huyang_moving = false


func _spawn_friendly_jedi_allies() -> void:
	_allied_jedi.clear()
	if _jedi_scene == null:
		return
	var parent_root := _ensure_actors_container()
	var specs := [
		{"name": "AlliedJedi_Guardian", "pos": Vector3(-3.2, 0.05, -22.5), "color": "blue",  "body": "male",   "head": "human_male_a"},
		{"name": "AlliedJedi_Consular", "pos": Vector3(3.2,  0.05, -22.5), "color": "green", "body": "female", "head": "mh_female_caucasian"},
	]
	for idx in specs.size():
		var s: Dictionary = specs[idx]
		var jedi := _jedi_scene.instantiate() as Node3D
		if jedi == null:
			continue
		jedi.name = str(s["name"])
		var prof := GameConfig.sanitize_jedi_profile({
			"body": s["body"],
			"head": s["head"],
			"blade_color": s["color"],
			"wear_robe": true,
			"hood": "down",
		})
		if "team" in jedi:
			jedi.set("team", "jedi")
		if "is_player_controlled" in jedi:
			jedi.set("is_player_controlled", false)
		if "is_player" in jedi:
			jedi.set("is_player", false)
		if "is_local_player" in jedi:
			jedi.set("is_local_player", false)
		if "is_bot" in jedi:
			jedi.set("is_bot", true)
		if "jedi_profile" in jedi:
			jedi.set("jedi_profile", prof)
		if "ignite_on_spawn" in jedi:
			jedi.set("ignite_on_spawn", true)

		parent_root.add_child(jedi)
		jedi.global_position = s["pos"] as Vector3
		jedi.rotation.y = PLAYER_SPAWN_YAW
		jedi.add_to_group("jedi")
		jedi.add_to_group("character")
		jedi.add_to_group("characters")
		set_character_camera_active(jedi, false)
		if jedi.has_method("apply_profile"):
			jedi.call("apply_profile", prof)

		if _jedi_ai_script != null:
			var ai_node: Node = _jedi_ai_script.new()
			ai_node.name = "JediAI"
			jedi.add_child(ai_node)
			if ai_node.has_method("configure_from_blade_color"):
				ai_node.call("configure_from_blade_color", str(s["color"]), idx)
		_allied_jedi.append(jedi)


func _spawn_trooper_squad(spawns: Array, prefix: String) -> void:
	if _trooper_scene == null:
		return
	var parent_root := _ensure_actors_container()
	for spec in spawns:
		var tr := _trooper_scene.instantiate() as Node3D
		if tr == null:
			continue
		_spawn_uid += 1
		tr.name = "EscapeTrooper_%s_%d" % [prefix, _spawn_uid]
		if "team" in tr:
			tr.set("team", "trooper")
		if "is_player_controlled" in tr:
			tr.set("is_player_controlled", false)
		if "is_player" in tr:
			tr.set("is_player", false)
		if "is_local_player" in tr:
			tr.set("is_local_player", false)
		if "is_bot" in tr:
			tr.set("is_bot", true)
		if "trooper_skin_id" in tr:
			tr.set("trooper_skin_id", "standard_501st")
		if "clone_profile" in tr:
			tr.set("clone_profile", GameConfig.get_map_npc_clone_profile("coruscant_temple"))

		parent_root.add_child(tr)
		tr.global_position = spec["pos"] as Vector3
		tr.rotation.y = float(spec.get("yaw", 0.0))
		tr.add_to_group("trooper")
		tr.add_to_group("troopers")
		tr.add_to_group("character")
		tr.add_to_group("characters")
		set_character_camera_active(tr, false)

		if _trooper_ai_script != null:
			var ai_node: Node = _trooper_ai_script.new()
			ai_node.name = "TrooperAI"
			tr.add_child(ai_node)

		if tr.has_signal("died") and not tr.is_connected("died", _on_enemy_trooper_died):
			tr.connect("died", _on_enemy_trooper_died)
		_active_troopers.append(tr)
		total_enemies_spawned += 1


# ==============================================================================
# RUNTIME ANIMATION, BOARDING RING CHECK & HUD CONFIGURATION
# ==============================================================================

func _animate_fires_and_strobes(_delta: float) -> void:
	for entry in _fire_lights:
		var fl: OmniLight3D = entry.get("light") as OmniLight3D
		if not is_instance_valid(fl):
			continue
		var ph := float(entry["phase"])
		var spd := float(entry["speed"])
		var base := float(entry["base_energy"])
		fl.light_energy = maxf(0.4, base * (1.0 + 0.16 * sin(_clock * spd + ph) + 0.08 * cos(_clock * spd * 2.1 + ph)))

	for i in _emergency_strobes.size():
		var sl := _emergency_strobes[i]
		if not is_instance_valid(sl):
			continue
		var pulse := 0.30 + 0.70 * (0.5 + 0.5 * sin(_clock * 4.8 + float(i) * 1.1))
		sl.light_energy = 1.4 + 2.4 * pulse


func _tick_waypoint_and_boarding(delta: float) -> void:
	if is_instance_valid(_waypoint_diamond):
		_waypoint_diamond.rotation.y += delta * 2.2
		_waypoint_diamond.position.y = 2.35 + sin(_clock * 3.4) * 0.22

	if not boarding_ready or escape_completed or not is_instance_valid(player_node):
		return

	var dist := player_node.global_position.distance_to(ETA2_HANGAR_POS)
	# Auto-board when entering the glowing blue Eta-2 boarding ring (< 3.5 m)
	if dist < BOARDING_RING_RADIUS:
		_trigger_eta2_takeoff()
		return

	# In VR: also allow trigger press when within 4.5 m of the Eta-2 cockpit
	if is_vr_active() and dist <= BOARDING_RING_RADIUS + 1.0 and is_instance_valid(vr_rig):
		var right_ctrl: XRController3D = vr_rig.get("right_ctrl") as XRController3D if ("right_ctrl" in vr_rig) else null
		var left_ctrl: XRController3D = vr_rig.get("left_ctrl") as XRController3D if ("left_ctrl" in vr_rig) else null
		if (is_instance_valid(right_ctrl) and right_ctrl.get_float("trigger") > 0.7) \
			or (is_instance_valid(left_ctrl) and left_ctrl.get_float("trigger") > 0.7):
			_trigger_eta2_takeoff()


func _configure_campaign_hud() -> void:
	if not is_instance_valid(hud_node):
		return
	# Hide TDM Jedi-vs-501st top bar so single-player Campaign shows only clean Health/Force gauges
	var top_box := hud_node.get_node_or_null("TopStatusBox")
	if top_box == null:
		top_box = hud_node.find_child("TopStatusBox", true, false)
	if top_box is CanvasItem:
		(top_box as CanvasItem).visible = false
