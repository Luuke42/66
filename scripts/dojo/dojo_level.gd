class_name DojoLevel
extends Node3D
## Jedi Temple Lightsaber Dojo — VR-First Vader Immortal-Style Training Sanctuary (v2.1.0).
##
## Features:
## - Dedicated 90 Hz Quest 3 / Quest 3S & PCVR circular Jedi Temple Sanctuary arena
##   (`temple_lightsaber_dojo.glb`) with exact matching runtime colliders & dynamic reflections.
## - 12 handcrafted escalating Trials (Initiate -> Padawan -> Knight -> Master -> Grand Master)
##   plus Infinite Endless Mastery mode with persisted 1-3 Star Kyber ratings (`GameConfig`).
## - Diegetic 3D Dojo Holocron Activator Pedestal: start/advance trials physically in VR by
##   tapping the floating Holocron with your lightsaber blade or hand, Force Pushing/Pulling it,
##   or pressing Interact / slashing on Desktop.
## - 3 floating Kyber Mastery Star Crystals rising beside the pedestal + 8 recessed floor-ring
##   360-degree diegetic spatial threat & wave-progress light arcs (ZERO trick/combo text overlays!).
## - Seamless VR + Desktop parity: full Marksman-H Training Remotes (blaster deflection + Force
##   Grab/Crush/Throw + Saber slicing), Sparring Sentinel/Sith Duelists (real VR blade clash &
##   golden parries), 501st Clone Marksmen, and perimeter Force-throwable Power Cells & Crates.

signal player_changed(new_player: Node3D)
signal dojo_state_changed(state_name: String, stage_num: int, wave_idx: int)
signal dojo_stage_cleared(stage_num: int, stars: int, endless: bool)
signal dojo_stage_failed(stage_num: int, endless: bool)

enum DojoState {
	INTERMISSION,
	WAVE_ACTIVE,
	WAVE_PAUSE,
	STAGE_CLEAR,
	STAGE_FAILED,
}

const DOJO_ARENA_GLB := "res://assets/environment/temple_lightsaber_dojo.glb"
const PEDESTAL_GLB := "res://assets/environment/props/dojo_holocron_pedestal.glb"
const KYBER_GLB := "res://assets/weapons/saber_parts/kyber_crystal.glb"
const JEDI_SCENE_PATH := "res://scenes/characters/jedi.tscn"
const TROOPER_SCENE_PATH := "res://scenes/characters/trooper.tscn"
const PROP_SCENE_PATH := "res://scenes/combat/physics_prop.tscn"
const JEDI_AI_SCRIPT_PATH := "res://scripts/ai/jedi_ai.gd"
const TROOPER_AI_SCRIPT_PATH := "res://scripts/ai/trooper_ai.gd"
const CRATE_GLB_PATH := "res://assets/environment/props/republic_crate_low.glb"
const POWER_CELL_GLB_PATH := "res://assets/environment/props/explosive_power_cell.glb"

const ARENA_PLAYABLE_RADIUS := 11.4
const DAIS_RING_RADIUS := 5.28
const PEDESTAL_POS := Vector3(0.0, 0.0, -2.55)
const HOLOCRON_ACTIVE_Y := 1.24
const HOLOCRON_STOWED_Y := 0.72
const HOLOCRON_SABER_TOUCH_RADIUS := 0.38
const HOLOCRON_HAND_TOUCH_RADIUS := 0.30
const HOLOCRON_DESKTOP_INTERACT_DIST := 3.4

## 4 cardinal alcove deployment points (North -Z, East +X, South +Z, West -X)
const ALCOVE_SPAWNS := [
	{"pos": Vector3(0.0, 0.0, -9.2), "yaw": 0.0},
	{"pos": Vector3(9.2, 0.0, 0.0), "yaw": -PI * 0.5},
	{"pos": Vector3(0.0, 0.0, 9.2), "yaw": PI},
	{"pos": Vector3(-9.2, 0.0, 0.0), "yaw": PI * 0.5},
]

## 4 diagonal perimeter prop plinth tops (matching temple_lightsaber_dojo.glb!)
const PROP_PLINTHS := [
	Vector3(5.52, 0.44, -5.52),
	Vector3(-5.52, 0.44, -5.52),
	Vector3(5.52, 0.44, 5.52),
	Vector3(-5.52, 0.44, 5.52),
]

var state: DojoState = DojoState.INTERMISSION
var current_stage: int = 1
var endless_mode: bool = false
var endless_wave: int = 1
var boss_trial_id: String = ""
var current_wave_index: int = 0
var _stage_cfg: Dictionary = {}
var _stage_elapsed: float = 0.0
var _stage_deflect_parry_count: int = 0
var _last_earned_stars: int = 0
var _wave_pause_timer: float = 0.0
var _intermission_lock_timer: float = 0.0
var _holocron_touch_cd: float = 0.0
var _star_reveal_timer: float = 0.0
var _star_revealed_count: int = 0
var _anim_clock: float = 0.0

var _is_quest_mobile: bool = false
var _player_node: Node3D = null
var _vr_rig: Node3D = null
var _hud: Node = null
var _pause_menu: Node = null
var _world_env: WorldEnvironment = null
var _sun_light: DirectionalLight3D = null
var _env_root: Node3D = null
var _props_root: Node3D = null
var _vfx_root: Node3D = null
var _actors_root: Node3D = null

var _jedi_scene: PackedScene = null
var _trooper_scene: PackedScene = null
var _prop_scene: PackedScene = null
var _jedi_ai_script: Script = null
var _trooper_ai_script: Script = null

var _active_remotes: Array = []
var _active_duelists: Array = []
var _active_troopers: Array = []
var _active_props: Array = []
var _spawn_counter: int = 0

# Diegetic 3D Sanctuary Architecture nodes
var _pedestal_root: Node3D = null
var _holocron_node: Node3D = null
var _holocron_mat: StandardMaterial3D = null
var _holocron_light: OmniLight3D = null
var _pedestal_plaque: Label3D = null
var _pedestal_sub_plaque: Label3D = null
var _star_crystals: Array[Node3D] = []
var _star_mats: Array[StandardMaterial3D] = []
var _ring_arcs: Array[MeshInstance3D] = []
var _ring_mats: Array[StandardMaterial3D] = []


func _ready() -> void:
	add_to_group("temple_level")
	add_to_group("dojo_level")
	GameConfig.game_mode = "dojo"
	GameConfig.preferred_team = "jedi"
	current_stage = clampi(GameConfig.dojo_stage, 1, DojoStageCatalog.get_stage_count())
	endless_mode = bool(GameConfig.dojo_endless)
	endless_wave = 1
	_is_quest_mobile = GameConfig.is_mobile_renderer()

	_resolve_scene_nodes()
	_load_packed_assets()
	_setup_environment_and_lighting()
	_build_sanctuary_geometry_and_colliders()
	_build_diegetic_floor_ring()
	_build_holocron_pedestal()
	_setup_acoustic_reverb()
	_spawn_player_jedi()

	if not XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.connect(_on_vr_state_changed)

	# Keep MatchManager clean so PauseMenu / HUD never confuse Dojo with Temple TDM!
	if MatchManager != null:
		MatchManager.match_active = false
		MatchManager.winner = ""

	if DisplayServer.get_name() != "headless" and not XRManager.is_vr_active():
		Input.mouse_mode = Input.MOUSE_MODE_CAPTURED
	if DisplayServer.get_name() != "headless" and AudioManager != null:
		AudioManager.play_music("temple_ambient_theme")

	_enter_intermission(false)


func _exit_tree() -> void:
	if XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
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
	_sun_light = get_node_or_null("SunDirectionalLight") as DirectionalLight3D
	if _sun_light == null:
		_sun_light = DirectionalLight3D.new()
		_sun_light.name = "SunDirectionalLight"
		add_child(_sun_light)
	_env_root = get_node_or_null("DojoNavigation/EnvironmentRoot") as Node3D
	if _env_root == null:
		_env_root = Node3D.new()
		_env_root.name = "EnvironmentRoot"
		add_child(_env_root)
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
	_actors_root = get_node_or_null("ActorsRoot") as Node3D
	if _actors_root == null:
		_actors_root = Node3D.new()
		_actors_root.name = "ActorsRoot"
		add_child(_actors_root)
	_hud = get_node_or_null("HUD")
	_pause_menu = get_node_or_null("PauseMenu")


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


# ==============================================================================
# ENVIRONMENT, LIGHTING & EXACT MATCHING COLLIDERS
# ==============================================================================

func _setup_environment_and_lighting() -> void:
	var env := Environment.new()
	env.background_mode = Environment.BG_SKY
	var sky := Sky.new()
	var sky_mat := ProceduralSkyMaterial.new()
	# Warm Coruscant sunset twilight through the domed Dojo oculus
	sky_mat.sky_top_color = Color(0.08, 0.11, 0.22)
	sky_mat.sky_horizon_color = Color(0.58, 0.34, 0.22)
	sky_mat.ground_bottom_color = Color(0.04, 0.04, 0.06)
	sky_mat.ground_horizon_color = Color(0.28, 0.18, 0.14)
	sky_mat.sky_energy_multiplier = 1.15
	sky.sky_material = sky_mat
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_energy = 0.62
	env.ambient_light_sky_contribution = 0.72
	env.tonemap_mode = Environment.TONE_MAPPER_ACES
	env.tonemap_exposure = 0.95
	env.glow_enabled = true
	env.glow_intensity = 0.42
	env.glow_bloom = 0.14
	env.glow_hdr_threshold = 1.12
	env.fog_enabled = true
	env.fog_light_color = Color(0.24, 0.18, 0.16)
	env.fog_light_energy = 0.55
	env.fog_density = 0.0022
	env.volumetric_fog_enabled = not _is_quest_mobile
	env.volumetric_fog_density = 0.0085
	env.volumetric_fog_albedo = Color(0.46, 0.34, 0.26)
	env.volumetric_fog_anisotropy = 0.68
	env.volumetric_fog_length = 42.0
	_world_env.environment = env

	# Single shadow-casting warm Coruscant dusk skylight beam pouring down through the oculus
	_sun_light.light_color = Color(1.0, 0.80, 0.56)
	_sun_light.light_energy = 1.55
	_sun_light.light_specular = 0.65
	_sun_light.light_volumetric_fog_energy = 1.8
	_sun_light.shadow_enabled = true
	_sun_light.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS if _is_quest_mobile else DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS
	_sun_light.directional_shadow_max_distance = 36.0
	_sun_light.shadow_blur = 1.4
	_sun_light.rotation_degrees = Vector3(-66.0, -28.0, 0.0)

	# Budgeted Quest-3-safe shadowless architectural fills (central warm shaft + 4 perimeter sconce fills)
	var lights_root := Node3D.new()
	lights_root.name = "DojoLights"
	add_child(lights_root)

	var oculus_fill := OmniLight3D.new()
	oculus_fill.name = "OculusKeyFill"
	oculus_fill.position = Vector3(0.0, 9.2, 0.0)
	oculus_fill.light_color = Color(1.0, 0.84, 0.62)
	oculus_fill.light_energy = 4.8
	oculus_fill.omni_range = 24.0
	oculus_fill.omni_attenuation = 1.15
	oculus_fill.light_specular = 0.52
	oculus_fill.shadow_enabled = false
	lights_root.add_child(oculus_fill)

	var sconce_angles := [0.0, PI * 0.5, PI, PI * 1.5]
	for idx in sconce_angles.size():
		var ang: float = sconce_angles[idx]
		var l := OmniLight3D.new()
		l.name = "AlcoveFill_%d" % idx
		l.position = Vector3(cos(ang) * 8.6, 3.6, sin(ang) * 8.6)
		l.light_color = Color(0.96, 0.72, 0.44) if (idx % 2 == 0) else Color(0.42, 0.72, 0.98)
		l.light_energy = 2.4
		l.omni_range = 16.0
		l.omni_attenuation = 1.35
		l.light_specular = 0.35
		l.shadow_enabled = false
		lights_root.add_child(l)

	if DisplayServer.get_name() != "headless":
		var probe := ReflectionProbe.new()
		probe.name = "DojoReflectionProbe"
		probe.position = Vector3(0.0, 4.2, 0.0)
		probe.size = Vector3(28.0, 16.0, 28.0)
		probe.intensity = 0.78
		probe.update_mode = ReflectionProbe.UPDATE_ONCE
		add_child(probe)


func _build_sanctuary_geometry_and_colliders() -> void:
	if ResourceLoader.exists(DOJO_ARENA_GLB):
		var packed := load(DOJO_ARENA_GLB) as PackedScene
		if packed != null:
			var inst := packed.instantiate()
			if inst != null:
				inst.name = "TempleLightsaberDojoMesh"
				_env_root.add_child(inst)

	# Rock-solid exact collision shell on layer 1 (matches temple_lightsaber_dojo.glb coordinates 1:1!)
	var col_body := StaticBody3D.new()
	col_body.name = "DojoArenaCollision"
	col_body.collision_layer = 1
	col_body.collision_mask = 0
	_env_root.add_child(col_body)

	# 1. Flat circular sparring floor (top exact Y = 0.0, radius 12.6 m)
	var floor_col := CollisionShape3D.new()
	floor_col.name = "FloorCollision"
	var floor_cyl := CylinderShape3D.new()
	floor_cyl.radius = 12.6
	floor_cyl.height = 0.8
	floor_col.shape = floor_cyl
	floor_col.position = Vector3(0.0, -0.4, 0.0)
	col_body.add_child(floor_col)

	# 2. 16-segment cylindrical perimeter wall (inner wall at R = 11.75 m, height 12.0 m)
	var segs := 16
	var wall_r := 11.95
	var seg_w := (2.0 * PI * wall_r / float(segs)) + 0.35
	for i in segs:
		var a := float(i) * (TAU / float(segs))
		var wcol := CollisionShape3D.new()
		wcol.name = "PerimeterWall_%d" % i
		var box := BoxShape3D.new()
		box.size = Vector3(seg_w, 12.0, 0.6)
		wcol.shape = box
		wcol.position = Vector3(sin(a) * wall_r, 6.0, cos(a) * wall_r)
		wcol.rotation.y = a
		col_body.add_child(wcol)

	# 3. 8 Fluted Sanctuary Columns at R = 10.4 m, angles 22.5 deg + k * 45 deg
	for k in 8:
		var ang := deg_to_rad(22.5 + float(k) * 45.0)
		var ccol := CollisionShape3D.new()
		ccol.name = "ColumnCol_%d" % k
		var ccyl := CylinderShape3D.new()
		ccyl.radius = 0.58
		ccyl.height = 11.5
		ccol.shape = ccyl
		ccol.position = Vector3(cos(ang) * 10.4, 5.75, sin(ang) * 10.4)
		col_body.add_child(ccol)

	# 4. 4 Diagonal Prop Plinths at R = 7.8 m, height 0.42 m
	for p_idx in PROP_PLINTHS.size():
		var p_top: Vector3 = PROP_PLINTHS[p_idx]
		var pcol := CollisionShape3D.new()
		pcol.name = "PropPlinthCol_%d" % p_idx
		var pcyl := CylinderShape3D.new()
		pcyl.radius = 0.58
		pcyl.height = 0.42
		pcol.shape = pcyl
		pcol.position = Vector3(p_top.x, 0.21, p_top.z)
		col_body.add_child(pcol)


func _setup_acoustic_reverb() -> void:
	# v2.2.0: focused resonant stone chamber preset (room 0.58 / damping 0.48 / 30 ms predelay).
	if AudioManager != null and AudioManager.has_method("set_reverb_preset"):
		AudioManager.set_reverb_preset("dojo")
	if DisplayServer.get_name() == "headless":
		return
	var rev_area := Area3D.new()
	rev_area.name = "DojoAcousticZone"
	rev_area.collision_layer = AudioManager.REVERB_AREA_LAYER
	rev_area.collision_mask = 0
	rev_area.monitoring = false
	rev_area.monitorable = true
	# Real reverb SEND (dry stays dry) instead of the old full bus override onto the pure-wet room bus.
	rev_area.audio_bus_override = false
	rev_area.reverb_bus_enabled = true
	rev_area.reverb_bus_name = "SFX_Cloister"
	rev_area.reverb_bus_amount = 0.25
	rev_area.reverb_bus_uniformity = 0.15
	var cs := CollisionShape3D.new()
	var cyl := CylinderShape3D.new()
	cyl.radius = 14.0
	cyl.height = 16.0
	cs.shape = cyl
	cs.position = Vector3(0.0, 8.0, 0.0)
	rev_area.add_child(cs)
	add_child(rev_area)


# ==============================================================================
# DIEGETIC 3D FLOOR THREAT RING & HOLOCRON ACTIVATOR PEDESTAL
# ==============================================================================

func _build_diegetic_floor_ring() -> void:
	var ring_root := Node3D.new()
	ring_root.name = "DiegeticFloorRing"
	add_child(ring_root)
	_ring_arcs.clear()
	_ring_mats.clear()

	# 8 curved arc segments seated flush inside the dais perimeter bronze channel (R = 5.28 m)
	for sector in 8:
		var a_center := deg_to_rad(float(sector) * 45.0)
		var a_start := a_center - deg_to_rad(19.5)
		var a_end := a_center + deg_to_rad(19.5)
		var mesh := _create_floor_arc_mesh(DAIS_RING_RADIUS - 0.11, DAIS_RING_RADIUS + 0.11, a_start, a_end, 14)
		var mi := MeshInstance3D.new()
		mi.name = "RingArc_%d" % sector
		mi.mesh = mesh
		mi.position.y = 0.014
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var mat := StandardMaterial3D.new()
		mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		mat.cull_mode = BaseMaterial3D.CULL_DISABLED
		mat.albedo_color = Color(0.92, 0.74, 0.34, 0.32)
		mi.material_override = mat
		ring_root.add_child(mi)
		_ring_arcs.append(mi)
		_ring_mats.append(mat)


func _create_floor_arc_mesh(r_inner: float, r_outer: float, a0: float, a1: float, steps: int) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for i in steps:
		var t0 := float(i) / float(steps)
		var t1 := float(i + 1) / float(steps)
		var ang0 := lerpf(a0, a1, t0)
		var ang1 := lerpf(a0, a1, t1)
		var p0_in := Vector3(sin(ang0) * r_inner, 0.0, -cos(ang0) * r_inner)
		var p0_out := Vector3(sin(ang0) * r_outer, 0.0, -cos(ang0) * r_outer)
		var p1_in := Vector3(sin(ang1) * r_inner, 0.0, -cos(ang1) * r_inner)
		var p1_out := Vector3(sin(ang1) * r_outer, 0.0, -cos(ang1) * r_outer)
		st.set_normal(Vector3.UP)
		st.add_vertex(p0_in)
		st.add_vertex(p0_out)
		st.add_vertex(p1_out)
		st.add_vertex(p0_in)
		st.add_vertex(p1_out)
		st.add_vertex(p1_in)
	return st.commit()


func _build_holocron_pedestal() -> void:
	_pedestal_root = Node3D.new()
	_pedestal_root.name = "DojoHolocronPedestal"
	_pedestal_root.position = PEDESTAL_POS
	add_child(_pedestal_root)

	if ResourceLoader.exists(PEDESTAL_GLB):
		var packed := load(PEDESTAL_GLB) as PackedScene
		if packed != null:
			var inst := packed.instantiate()
			if inst != null:
				inst.name = "PedestalMesh"
				_pedestal_root.add_child(inst)

	# Pedestal solid collision so player/AI never walk through the stone plinth
	var pbody := StaticBody3D.new()
	pbody.name = "PedestalCollision"
	pbody.collision_layer = 1
	pbody.collision_mask = 0
	var pcol := CollisionShape3D.new()
	var pcyl := CylinderShape3D.new()
	pcyl.radius = 0.42
	pcyl.height = 1.02
	pcol.shape = pcyl
	pcol.position = Vector3(0.0, 0.51, 0.0)
	pbody.add_child(pcol)
	_pedestal_root.add_child(pbody)

	# Floating luminous Jedi Holocron activator cube above the bronze prongs (Y = 1.24 m)
	_holocron_node = Node3D.new()
	_holocron_node.name = "FloatingHolocron"
	_holocron_node.position = Vector3(0.0, HOLOCRON_ACTIVE_Y, 0.0)
	_pedestal_root.add_child(_holocron_node)

	var core_mi := MeshInstance3D.new()
	core_mi.name = "HolocronCore"
	var core_box := BoxMesh.new()
	core_box.size = Vector3(0.16, 0.16, 0.16)
	core_mi.mesh = core_box
	_holocron_mat = StandardMaterial3D.new()
	_holocron_mat.albedo_color = Color(0.28, 0.86, 1.0, 0.88)
	_holocron_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_holocron_mat.emission_enabled = true
	_holocron_mat.emission = Color(0.32, 0.88, 1.0)
	_holocron_mat.emission_energy_multiplier = 3.2
	_holocron_mat.metallic = 0.45
	_holocron_mat.roughness = 0.18
	core_mi.material_override = _holocron_mat
	_holocron_node.add_child(core_mi)

	# Beveled bronze filigree frame around Holocron core
	var frame_mi := MeshInstance3D.new()
	frame_mi.name = "HolocronFiligreeRing"
	var f_torus := TorusMesh.new()
	f_torus.inner_radius = 0.11
	f_torus.outer_radius = 0.135
	f_torus.rings = 24
	f_torus.ring_segments = 12
	frame_mi.mesh = f_torus
	frame_mi.rotation_degrees = Vector3(45.0, 0.0, 35.0)
	var f_mat := StandardMaterial3D.new()
	f_mat.albedo_color = Color(0.84, 0.66, 0.30)
	f_mat.metallic = 0.92
	f_mat.roughness = 0.24
	frame_mi.material_override = f_mat
	_holocron_node.add_child(frame_mi)

	if DisplayServer.get_name() != "headless":
		_holocron_light = OmniLight3D.new()
		_holocron_light.name = "HolocronGlow"
		_holocron_light.light_color = Color(0.36, 0.86, 1.0)
		_holocron_light.light_energy = 1.6
		_holocron_light.omni_range = 4.2
		_holocron_light.omni_attenuation = 1.6
		_holocron_light.shadow_enabled = false
		_holocron_node.add_child(_holocron_light)

	# 3 Floating Kyber Mastery Star Crystals flanking behind the Holocron cradle
	_star_crystals.clear()
	_star_mats.clear()
	var star_offsets := [
		Vector3(-0.44, 1.22, -0.18),
		Vector3(0.0, 1.54, -0.22),
		Vector3(0.44, 1.22, -0.18),
	]
	var kyber_packed: PackedScene = load(KYBER_GLB) as PackedScene if ResourceLoader.exists(KYBER_GLB) else null
	for s_idx in 3:
		var holder := Node3D.new()
		holder.name = "MasteryStarCrystal_%d" % (s_idx + 1)
		holder.position = star_offsets[s_idx]
		_pedestal_root.add_child(holder)

		var smat := StandardMaterial3D.new()
		smat.albedo_color = Color(0.24, 0.26, 0.32, 0.55)
		smat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		smat.emission_enabled = true
		smat.emission = Color(0.12, 0.14, 0.18)
		smat.emission_energy_multiplier = 0.2
		smat.roughness = 0.16
		smat.metallic = 0.15

		if kyber_packed != null:
			var kinst := kyber_packed.instantiate()
			if kinst != null:
				kinst.scale = Vector3.ONE * 1.9
				_override_mesh_materials(kinst, smat)
				holder.add_child(kinst)
		else:
			var fallback := MeshInstance3D.new()
			var pm := PrismMesh.new()
			pm.size = Vector3(0.09, 0.22, 0.09)
			fallback.mesh = pm
			fallback.material_override = smat
			holder.add_child(fallback)

		_star_crystals.append(holder)
		_star_mats.append(smat)

	# Diegetic static carved brass plaque floating cleanly above the Holocron cradle (fades out during combat!)
	_pedestal_plaque = Label3D.new()
	_pedestal_plaque.name = "PedestalStagePlaque"
	_pedestal_plaque.position = Vector3(0.0, 1.76, 0.0)
	_pedestal_plaque.font_size = 34
	_pedestal_plaque.pixel_size = 0.0022
	_pedestal_plaque.modulate = Color(0.98, 0.86, 0.56, 0.96)
	_pedestal_plaque.outline_modulate = Color(0.04, 0.05, 0.08, 0.88)
	_pedestal_plaque.outline_size = 7
	_pedestal_plaque.billboard = BaseMaterial3D.BILLBOARD_FIXED_Y
	_pedestal_plaque.text = "TRIAL I"
	_pedestal_root.add_child(_pedestal_plaque)

	_pedestal_sub_plaque = Label3D.new()
	_pedestal_sub_plaque.name = "PedestalPromptPlaque"
	_pedestal_sub_plaque.position = Vector3(0.0, 1.63, 0.0)
	_pedestal_sub_plaque.font_size = 24
	_pedestal_sub_plaque.pixel_size = 0.0019
	_pedestal_sub_plaque.modulate = Color(0.55, 0.90, 1.0, 0.92)
	_pedestal_sub_plaque.outline_modulate = Color(0.04, 0.05, 0.08, 0.88)
	_pedestal_sub_plaque.outline_size = 6
	_pedestal_sub_plaque.billboard = BaseMaterial3D.BILLBOARD_FIXED_Y
	_pedestal_sub_plaque.text = "TOUCH HOLOCRON TO BEGIN"
	_pedestal_root.add_child(_pedestal_sub_plaque)


func _override_mesh_materials(node: Node, mat: Material) -> void:
	if node is MeshInstance3D:
		(node as MeshInstance3D).material_override = mat
	for ch in node.get_children():
		_override_mesh_materials(ch, mat)


# ==============================================================================
# PLAYER JEDI SPAWNING & VR RIG BINDING
# ==============================================================================

func _spawn_player_jedi() -> void:
	if _jedi_scene == null:
		return
	var jedi := _jedi_scene.instantiate() as Node3D
	if jedi == null:
		return
	jedi.name = "DojoPlayerJedi"
	var prof: Dictionary = GameConfig.sanitize_jedi_profile(GameConfig.player_jedi_profile)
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
	if "peer_id" in jedi:
		jedi.set("peer_id", 1)
	if "jedi_profile" in jedi:
		jedi.set("jedi_profile", prof)
	if "profile" in jedi:
		jedi.set("profile", prof)
	if "ignite_on_spawn" in jedi:
		jedi.set("ignite_on_spawn", true)

	_actors_root.add_child(jedi)
	# Spawn dead-center on the sparring dais facing -Z (directly toward the Holocron Pedestal!)
	jedi.global_position = Vector3(0.0, 0.05, 0.65)
	jedi.rotation.y = 0.0
	jedi.add_to_group("jedi")
	jedi.add_to_group("character")
	jedi.add_to_group("characters")

	if jedi.has_method("set_is_player"):
		jedi.call("set_is_player", true)
	if jedi.has_method("set_player_controlled"):
		jedi.call("set_player_controlled", true)
	if jedi.has_method("apply_profile"):
		jedi.call("apply_profile", prof)
	else:
		_apply_jedi_profile_fallback(jedi, prof)

	if jedi.has_signal("bolt_deflected") and not jedi.is_connected("bolt_deflected", _on_player_deflect_or_parry):
		jedi.connect("bolt_deflected", _on_player_deflect_or_parry)
	if jedi.has_signal("died") and not jedi.is_connected("died", _on_player_died):
		jedi.connect("died", _on_player_died)

	_player_node = jedi
	_set_character_camera_active(jedi, not XRManager.is_vr_active())
	_align_character_camera_yaw(jedi, 0.0)

	if XRManager.is_vr_active() and jedi is CharacterBase:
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


func _apply_jedi_profile_fallback(jedi: Node3D, prof: Dictionary) -> void:
	var app := jedi.get_node_or_null("VisualRoot/JediAppearance")
	if app != null and app.has_method("apply_profile"):
		app.call("apply_profile", prof)
	var sb: Variant = jedi.get("lightsaber") if ("lightsaber" in jedi) else jedi.find_child("Lightsaber", true, false)
	if is_instance_valid(sb) and sb.has_method("apply_profile"):
		sb.call("apply_profile", prof)


func get_player_node() -> Node3D:
	return _player_node if is_instance_valid(_player_node) else null


func refresh_player_jedi_appearance() -> void:
	if not is_instance_valid(_player_node):
		return
	var prof: Dictionary = GameConfig.sanitize_jedi_profile(GameConfig.player_jedi_profile)
	if _player_node.has_method("apply_profile"):
		_player_node.call("apply_profile", prof)
	else:
		_apply_jedi_profile_fallback(_player_node, prof)


# ==============================================================================
# PUBLIC DOJO CONTROLS (CALLED BY HOLOCRON, PAUSE MENU, AND TESTS)
# ==============================================================================

func dojo_start_stage(stage_num: int = -1, endless: bool = false) -> void:
	boss_trial_id = ""
	endless_mode = endless
	GameConfig.dojo_endless = endless_mode
	if endless_mode:
		endless_wave = maxi(1, stage_num if stage_num > 0 else 1)
	else:
		current_stage = clampi(stage_num if stage_num > 0 else current_stage, 1, DojoStageCatalog.get_stage_count())
		GameConfig.dojo_stage = current_stage
	_begin_active_stage()


func dojo_start_boss_trial(boss_id: String = "darth_jar_jar") -> void:
	endless_mode = false
	GameConfig.dojo_endless = false
	boss_trial_id = boss_id if not boss_id.is_empty() else "darth_jar_jar"
	_begin_active_stage()


func dojo_restart_stage() -> void:
	_begin_active_stage()


func dojo_next_stage() -> void:
	if endless_mode:
		endless_wave += 1
	else:
		current_stage = clampi(current_stage + 1, 1, DojoStageCatalog.get_stage_count())
		GameConfig.dojo_stage = current_stage
	_begin_active_stage()


func dojo_select_stage_intermission(stage_num: int, endless: bool = false) -> void:
	_clear_all_enemies_and_projectiles()
	boss_trial_id = ""
	endless_mode = endless
	GameConfig.dojo_endless = endless_mode
	if endless_mode:
		endless_wave = 1
	else:
		current_stage = clampi(stage_num, 1, DojoStageCatalog.get_stage_count())
		GameConfig.dojo_stage = current_stage
	_restore_player_full(false)
	_enter_intermission(false)


func dojo_get_status() -> Dictionary:
	return {
		"state": DojoState.keys()[state],
		"stage": endless_wave if endless_mode else current_stage,
		"endless": endless_mode,
		"wave_index": current_wave_index,
		"wave_count": (_stage_cfg.get("waves", []) as Array).size(),
		"remaining_enemies": get_remaining_enemy_count(),
		"last_stars": _last_earned_stars,
		"title": str(_stage_cfg.get("title", "LIGHTSABER DOJO")),
	}


func get_remaining_enemy_count() -> int:
	var count := 0
	for r in _active_remotes:
		if is_instance_valid(r) and not bool(r.get("is_destroyed")):
			count += 1
	for d in _active_duelists:
		if is_instance_valid(d) and not bool(d.get("is_dead")):
			count += 1
	for t in _active_troopers:
		if is_instance_valid(t) and not bool(t.get("is_dead")):
			count += 1
	return count


# ==============================================================================
# STAGE & WAVE STATE MACHINE
# ==============================================================================

func _enter_intermission(just_cleared: bool) -> void:
	state = DojoState.STAGE_CLEAR if just_cleared else DojoState.INTERMISSION
	_intermission_lock_timer = 0.85 if just_cleared else 0.35
	_stage_cfg = DojoStageCatalog.get_stage_config(current_stage, endless_mode, endless_wave)
	_refresh_pedestal_plaques()
	if not just_cleared:
		_last_earned_stars = GameConfig.get_dojo_stage_stars(current_stage) if not endless_mode else 0
		_star_revealed_count = _last_earned_stars
		_apply_star_crystal_visuals(_star_revealed_count)
	dojo_state_changed.emit(DojoState.keys()[state], endless_wave if endless_mode else current_stage, 0)


func _begin_active_stage() -> void:
	_clear_all_enemies_and_projectiles()
	_restore_player_full(false)
	if not boss_trial_id.is_empty():
		_stage_cfg = DojoStageCatalog.get_boss_trial_config(boss_trial_id)
	else:
		_stage_cfg = DojoStageCatalog.get_stage_config(current_stage, endless_mode, endless_wave)
	current_wave_index = 0
	_stage_elapsed = 0.0
	_stage_deflect_parry_count = 0
	_star_revealed_count = 0
	_apply_star_crystal_visuals(0)
	_spawn_stage_props(_stage_cfg.get("props", []) as Array)

	state = DojoState.WAVE_ACTIVE
	_refresh_pedestal_plaques()
	_play_dojo_gong()
	if DisplayServer.get_name() != "headless":
		VfxManager.spawn_force_ring(PEDESTAL_POS + Vector3.UP * HOLOCRON_ACTIVE_Y, Vector3.UP, 2.2)
	if XRManager.is_vr_active():
		XRManager.trigger_haptic("left", 0.38, 0.08, 120.0)
		XRManager.trigger_haptic("right", 0.38, 0.08, 120.0)

	_spawn_wave(current_wave_index)
	dojo_state_changed.emit("WAVE_ACTIVE", endless_wave if endless_mode else current_stage, current_wave_index)


func _spawn_wave(wave_idx: int) -> void:
	var waves: Array = _stage_cfg.get("waves", []) as Array
	if wave_idx < 0 or wave_idx >= waves.size():
		return
	var w: Dictionary = waves[wave_idx] as Dictionary
	var remotes: Array = w.get("remotes", []) as Array
	var duelists: Array = w.get("duelists", []) as Array
	var troopers: Array = w.get("troopers", []) as Array

	for i in remotes.size():
		var alc: Dictionary = ALCOVE_SPAWNS[i % ALCOVE_SPAWNS.size()]
		var base_p: Vector3 = alc["pos"] as Vector3
		var spawn_p := Vector3(base_p.x * 0.72, 1.55 + float(i % 2) * 0.25, base_p.z * 0.72)
		_spawn_training_remote(str(remotes[i]), spawn_p, i)

	for j in duelists.size():
		var alc_d: Dictionary = ALCOVE_SPAWNS[(j + 1) % ALCOVE_SPAWNS.size()]
		var spawn_d: Vector3 = alc_d["pos"] as Vector3
		var yaw_d: float = float(alc_d["yaw"])
		_spawn_sparring_duelist(str(duelists[j]), spawn_d, yaw_d, j)

	for k in troopers.size():
		var alc_t: Dictionary = ALCOVE_SPAWNS[(k + 2) % ALCOVE_SPAWNS.size()]
		var offset_t := Vector3(float((k % 3) - 1) * 1.1, 0.0, 0.0)
		var spawn_t: Vector3 = (alc_t["pos"] as Vector3) + offset_t
		var yaw_t: float = float(alc_t["yaw"])
		_spawn_dojo_trooper(spawn_t, yaw_t, k)


func _spawn_training_remote(remote_tier: String, spawn_pos: Vector3, slot_idx: int) -> DojoTrainingRemote:
	var rem := DojoTrainingRemote.new()
	_spawn_counter += 1
	rem.name = "DojoRemote_%d" % _spawn_counter
	rem.configure_remote(remote_tier, spawn_pos, _player_node, slot_idx)
	_actors_root.add_child(rem)
	rem.global_position = spawn_pos
	if not rem.remote_destroyed.is_connected(_on_remote_destroyed):
		rem.remote_destroyed.connect(_on_remote_destroyed)
	_active_remotes.append(rem)
	if DisplayServer.get_name() != "headless":
		VfxManager.spawn_force_ring(spawn_pos, Vector3.UP, 0.9)
	return rem


func _spawn_sparring_duelist(archetype: String, spawn_pos: Vector3, yaw: float, slot_idx: int) -> Node3D:
	if _jedi_scene == null:
		return null
	var spec := DojoStageCatalog.get_duelist_spec(archetype)
	var prof: Dictionary = GameConfig.sanitize_jedi_profile(spec.get("profile", {}) as Dictionary)
	var duelist := _jedi_scene.instantiate() as Node3D
	if duelist == null:
		return null
	_spawn_counter += 1
	duelist.name = "DojoDuelist_%d" % _spawn_counter
	if "team" in duelist:
		duelist.set("team", "dojo_enemy")
	if "is_player_controlled" in duelist:
		duelist.set("is_player_controlled", false)
	if "is_player" in duelist:
		duelist.set("is_player", false)
	if "is_local_player" in duelist:
		duelist.set("is_local_player", false)
	if "is_bot" in duelist:
		duelist.set("is_bot", true)
	if "peer_id" in duelist:
		duelist.set("peer_id", 0)
	if "jedi_profile" in duelist:
		duelist.set("jedi_profile", prof)
	if "profile" in duelist:
		duelist.set("profile", prof)
	if "ignite_on_spawn" in duelist:
		duelist.set("ignite_on_spawn", true)

	_actors_root.add_child(duelist)
	if "team" in duelist:
		duelist.set("team", "dojo_enemy")
	duelist.global_position = spawn_pos
	duelist.rotation.y = yaw
	# Join "trooper" + "dojo_enemy" + "character" so ForceSystem, VRTelekinesis, Lightsaber & HUD radar track them!
	duelist.add_to_group("trooper")
	duelist.add_to_group("dojo_enemy")
	duelist.add_to_group("character")
	duelist.add_to_group("characters")

	_set_character_camera_active(duelist, false)
	if duelist.has_method("apply_profile"):
		duelist.call("apply_profile", prof)
	else:
		_apply_jedi_profile_fallback(duelist, prof)

	var hero_glb := str(spec.get("hero_glb", ""))
	if not hero_glb.is_empty() and ResourceLoader.exists(hero_glb) and duelist is JediController:
		_swap_dojo_duelist_to_hero_glb(duelist as JediController, hero_glb, prof, bool(spec.get("double_blade", false)))

	var max_hp_v := float(spec.get("hp", 145.0))
	var max_pos_v := float(spec.get("posture", 90.0))
	if "max_health" in duelist:
		duelist.set("max_health", max_hp_v)
	if "health" in duelist:
		duelist.set("health", max_hp_v)
	if "max_posture" in duelist:
		duelist.set("max_posture", max_pos_v)
	if "posture" in duelist:
		duelist.set("posture", max_pos_v)

	if _jedi_ai_script != null:
		var ai_node: Node = _jedi_ai_script.new()
		ai_node.name = "JediAI"
		duelist.add_child(ai_node)
		var bcol := str(prof.get("blade_color", "red"))
		if ai_node.has_method("configure_from_blade_color"):
			ai_node.call("configure_from_blade_color", bcol, slot_idx)

	if duelist.has_signal("died") and not duelist.is_connected("died", _on_enemy_actor_died):
		duelist.connect("died", _on_enemy_actor_died)
	_active_duelists.append(duelist)
	return duelist


func _spawn_dojo_trooper(spawn_pos: Vector3, yaw: float, _slot_idx: int) -> Node3D:
	if _trooper_scene == null:
		return null
	var tr := _trooper_scene.instantiate() as Node3D
	if tr == null:
		return null
	_spawn_counter += 1
	tr.name = "DojoTrooper_%d" % _spawn_counter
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

	_actors_root.add_child(tr)
	tr.global_position = spawn_pos
	tr.rotation.y = yaw
	tr.add_to_group("trooper")
	tr.add_to_group("troopers")
	tr.add_to_group("dojo_enemy")
	tr.add_to_group("character")
	tr.add_to_group("characters")
	_set_character_camera_active(tr, false)

	if _trooper_ai_script != null:
		var ai_node: Node = _trooper_ai_script.new()
		ai_node.name = "TrooperAI"
		tr.add_child(ai_node)

	if tr.has_signal("died") and not tr.is_connected("died", _on_enemy_actor_died):
		tr.connect("died", _on_enemy_actor_died)
	_active_troopers.append(tr)
	return tr


func _spawn_stage_props(prop_kinds: Array) -> void:
	for raw_p in _active_props:
		if is_instance_valid(raw_p):
			(raw_p as Node).queue_free()
	_active_props.clear()
	if _prop_scene == null or prop_kinds.is_empty():
		return

	var count := mini(prop_kinds.size(), PROP_PLINTHS.size())
	for i in count:
		var kind := str(prop_kinds[i])
		var prop := _prop_scene.instantiate() as RigidBody3D
		if prop == null:
			continue
		var is_cell := (kind == "power_cell")
		prop.name = "DojoProp_%s_%d" % [kind, i]
		if "prop_id" in prop:
			prop.set("prop_id", "explosive_power_cell" if is_cell else "republic_crate_low")
		if "is_explosive" in prop:
			prop.set("is_explosive", is_cell)
		if "is_force_throwable" in prop:
			prop.set("is_force_throwable", true)
		if "destructible" in prop:
			prop.set("destructible", true)
		prop.mass = 18.0 if is_cell else 26.0
		_props_root.add_child(prop)
		prop.global_position = (PROP_PLINTHS[i] as Vector3) + Vector3(0.0, 0.36, 0.0)
		prop.add_to_group("physics_prop")
		prop.add_to_group("physics_props")
		if is_cell:
			prop.add_to_group("explosive_power_cell")
		var mesh_path := POWER_CELL_GLB_PATH if is_cell else CRATE_GLB_PATH
		if ResourceLoader.exists(mesh_path):
			var mp := load(mesh_path) as PackedScene
			if mp != null:
				var mi := mp.instantiate()
				if mi != null:
					var vis_anchor := prop.get_node_or_null("VisualRoot")
					if vis_anchor != null:
						for c in vis_anchor.get_children():
							c.queue_free()
						vis_anchor.add_child(mi)
					else:
						prop.add_child(mi)
		_active_props.append(prop)


func _clear_all_enemies_and_projectiles() -> void:
	for r in _active_remotes:
		if is_instance_valid(r):
			(r as Node).queue_free()
	_active_remotes.clear()
	for d in _active_duelists:
		if is_instance_valid(d):
			(d as Node).queue_free()
	_active_duelists.clear()
	for t in _active_troopers:
		if is_instance_valid(t):
			(t as Node).queue_free()
	_active_troopers.clear()
	var tree := get_tree()
	if tree != null:
		for raw_b in tree.get_nodes_in_group("blaster_bolts"):
			if is_instance_valid(raw_b):
				(raw_b as Node).queue_free()
		for raw_det in tree.get_nodes_in_group("thermal_detonators"):
			if is_instance_valid(raw_det):
				(raw_det as Node).queue_free()


func _restore_player_full(reset_position: bool) -> void:
	if not is_instance_valid(_player_node):
		return
	if "is_dead" in _player_node and bool(_player_node.get("is_dead")):
		if _player_node.has_method("respawn"):
			_player_node.call("respawn", Vector3(0.0, 0.05, 0.65))
		else:
			_player_node.set("is_dead", false)
	if "max_health" in _player_node and "health" in _player_node:
		_player_node.set("health", float(_player_node.get("max_health")))
	if "max_posture" in _player_node and "posture" in _player_node:
		_player_node.set("posture", float(_player_node.get("max_posture")))
	if "force" in _player_node:
		var fv: Variant = _player_node.get("force")
		if is_instance_valid(fv) and fv.has_method("restore_energy"):
			fv.call("restore_energy", 100.0)
	if reset_position:
		_player_node.global_position = Vector3(0.0, 0.05, 0.65)
		if _player_node is CharacterBody3D:
			(_player_node as CharacterBody3D).velocity = Vector3.ZERO


# ==============================================================================
# SIGNAL HANDLERS & PER-FRAME UPDATE
# ==============================================================================

func _on_player_deflect_or_parry(kind: String) -> void:
	if kind == "perfect" or kind == "parry" or kind == "block":
		_stage_deflect_parry_count += 1


func _on_remote_destroyed(_remote: DojoTrainingRemote, _cause: String) -> void:
	_check_wave_completion()


func _on_enemy_actor_died(_victim: Node = null, _killer: Node = null) -> void:
	_check_wave_completion()


func _on_player_died(_victim: Node = null, _killer: Node = null) -> void:
	if state != DojoState.WAVE_ACTIVE and state != DojoState.WAVE_PAUSE:
		return
	state = DojoState.STAGE_FAILED
	_intermission_lock_timer = 1.4
	_clear_all_enemies_and_projectiles()
	_restore_player_full(true)
	_refresh_pedestal_plaques()
	dojo_stage_failed.emit(endless_wave if endless_mode else current_stage, endless_mode)
	dojo_state_changed.emit("STAGE_FAILED", endless_wave if endless_mode else current_stage, current_wave_index)


func _check_wave_completion() -> void:
	if state != DojoState.WAVE_ACTIVE:
		return
	if get_remaining_enemy_count() > 0:
		return
	var waves: Array = _stage_cfg.get("waves", []) as Array
	if current_wave_index + 1 < waves.size():
		state = DojoState.WAVE_PAUSE
		_wave_pause_timer = 1.85
		# Softly top off posture + 25% health between sub-waves
		if is_instance_valid(_player_node) and "health" in _player_node and "max_health" in _player_node:
			var mh := float(_player_node.get("max_health"))
			_player_node.set("health", minf(mh, float(_player_node.get("health")) + mh * 0.25))
		dojo_state_changed.emit("WAVE_PAUSE", endless_wave if endless_mode else current_stage, current_wave_index)
		return
	_complete_current_stage()


func _complete_current_stage() -> void:
	if not boss_trial_id.is_empty():
		boss_trial_id = ""
		_last_earned_stars = 3
		_star_revealed_count = 0
		_star_reveal_timer = 0.35
		_restore_player_full(false)
		_play_dojo_gong()
		dojo_stage_cleared.emit(13, 3, false)
		_enter_intermission(true)
		return
	if endless_mode:
		GameConfig.record_dojo_endless_wave(endless_wave)
		_last_earned_stars = 3
		dojo_stage_cleared.emit(endless_wave, 3, true)
		endless_wave += 1
		state = DojoState.WAVE_PAUSE
		_wave_pause_timer = 2.4
		_stage_cfg = DojoStageCatalog.get_stage_config(current_stage, true, endless_wave)
		_restore_player_full(false)
		_play_dojo_gong()
		dojo_state_changed.emit("STAGE_CLEAR", endless_wave - 1, 0)
		return

	var hp_ratio := 1.0
	if is_instance_valid(_player_node) and "health" in _player_node and "max_health" in _player_node:
		hp_ratio = clampf(float(_player_node.get("health")) / maxf(float(_player_node.get("max_health")), 1.0), 0.0, 1.0)
	var par_t := float(_stage_cfg.get("par_time", 60.0))
	var stars := DojoStageCatalog.compute_stage_stars(hp_ratio, _stage_elapsed, par_t, _stage_deflect_parry_count)
	_last_earned_stars = stars
	_star_revealed_count = 0
	_star_reveal_timer = 0.35
	GameConfig.record_dojo_stage_clear(current_stage, stars)
	var cleared_num := current_stage
	if current_stage < DojoStageCatalog.get_stage_count():
		current_stage += 1
		GameConfig.dojo_stage = current_stage

	_restore_player_full(false)
	_play_dojo_gong()
	dojo_stage_cleared.emit(cleared_num, stars, false)
	_enter_intermission(true)


func _unhandled_input(event: InputEvent) -> void:
	if GameConfig.gameplay_input_blocked:
		return
	if state == DojoState.INTERMISSION or state == DojoState.STAGE_CLEAR or state == DojoState.STAGE_FAILED:
		var key_e := (event is InputEventKey) and (event as InputEventKey).pressed and not (event as InputEventKey).echo and (event as InputEventKey).keycode == KEY_E
		if _intermission_lock_timer <= 0.0 and (key_e or event.is_action_pressed("ui_accept") or event.is_action_pressed("jedi_force_pull") or event.is_action_pressed("jedi_light_attack")):
			if _is_player_near_pedestal(HOLOCRON_DESKTOP_INTERACT_DIST):
				if key_e or event.is_action_pressed("ui_accept") or _is_player_near_pedestal(2.2):
					_trigger_holocron_activation()
					var vp := get_viewport()
					if vp != null:
						vp.set_input_as_handled()


func _process(delta: float) -> void:
	_anim_clock += delta
	if _intermission_lock_timer > 0.0:
		_intermission_lock_timer = maxf(0.0, _intermission_lock_timer - delta)
	if _holocron_touch_cd > 0.0:
		_holocron_touch_cd = maxf(0.0, _holocron_touch_cd - delta)

	if state == DojoState.WAVE_ACTIVE:
		_stage_elapsed += delta
		# Safety check in case an enemy was freed externally
		if get_remaining_enemy_count() == 0:
			_check_wave_completion()
	elif state == DojoState.WAVE_PAUSE:
		_wave_pause_timer -= delta
		if _wave_pause_timer <= 0.0:
			if endless_mode:
				current_wave_index = 0
				_stage_cfg = DojoStageCatalog.get_stage_config(current_stage, true, endless_wave)
				_spawn_stage_props(_stage_cfg.get("props", []) as Array)
			else:
				current_wave_index += 1
			state = DojoState.WAVE_ACTIVE
			_spawn_wave(current_wave_index)
			dojo_state_changed.emit("WAVE_ACTIVE", endless_wave if endless_mode else current_stage, current_wave_index)

	# Sequential crystalline star reveal upon clearing a trial!
	if state == DojoState.STAGE_CLEAR and _star_revealed_count < _last_earned_stars:
		_star_reveal_timer -= delta
		if _star_reveal_timer <= 0.0:
			_star_revealed_count += 1
			_star_reveal_timer = 0.38
			_apply_star_crystal_visuals(_star_revealed_count)
			if DisplayServer.get_name() != "headless":
				var pitch := 0.94 + float(_star_revealed_count - 1) * 0.14
				if AudioManager.has_method("get_stream") and AudioManager.call("get_stream", "dojo_star_chime") != null:
					AudioManager.play_3d("dojo_star_chime", PEDESTAL_POS + Vector3.UP * 1.35, -2.2, 0.01, pitch)
				if _star_revealed_count - 1 < _star_crystals.size():
					VfxManager.spawn_spark_burst(_star_crystals[_star_revealed_count - 1].global_position, Color(1.0, 0.86, 0.34), 14, Vector3.UP, 42.0)

	_tick_holocron_visual_and_vr_touch(delta)
	_tick_diegetic_floor_ring(delta)


func _tick_holocron_visual_and_vr_touch(delta: float) -> void:
	var ready_to_activate := (state == DojoState.INTERMISSION or state == DojoState.STAGE_CLEAR or state == DojoState.STAGE_FAILED)
	if is_instance_valid(_holocron_node):
		var target_y := (HOLOCRON_ACTIVE_Y + sin(_anim_clock * 2.2) * 0.045) if ready_to_activate else HOLOCRON_STOWED_Y
		_holocron_node.position.y = lerpf(_holocron_node.position.y, target_y, 1.0 - exp(-6.0 * delta))
		_holocron_node.rotation.y += delta * (0.95 if ready_to_activate else 0.25)
		_holocron_node.rotation.x = sin(_anim_clock * 1.3) * 0.18
		if _holocron_mat != null:
			var col := Color(1.0, 0.78, 0.28) if state == DojoState.STAGE_CLEAR else (Color(1.0, 0.32, 0.22) if state == DojoState.STAGE_FAILED else Color(0.28, 0.88, 1.0))
			_holocron_mat.albedo_color = Color(col.r, col.g, col.b, 0.88 if ready_to_activate else 0.25)
			_holocron_mat.emission = col
			_holocron_mat.emission_energy_multiplier = (2.8 + 0.8 * sin(_anim_clock * 3.8)) if ready_to_activate else 0.4
		if _holocron_light != null and is_instance_valid(_holocron_light):
			_holocron_light.light_energy = 1.65 if ready_to_activate else 0.2

	# Gently rotate floating Mastery Star Crystals
	for idx in _star_crystals.size():
		var sc := _star_crystals[idx]
		if is_instance_valid(sc):
			sc.rotation.y += delta * (0.85 + float(idx) * 0.18)

	# Fade pedestal plaques out completely during active combat for 100% clean immersion!
	var plaque_alpha := 0.96 if ready_to_activate else 0.0
	if is_instance_valid(_pedestal_plaque):
		_pedestal_plaque.modulate.a = lerpf(_pedestal_plaque.modulate.a, plaque_alpha, 1.0 - exp(-8.0 * delta))
		_pedestal_plaque.visible = _pedestal_plaque.modulate.a > 0.02
	if is_instance_valid(_pedestal_sub_plaque):
		_pedestal_sub_plaque.modulate.a = lerpf(_pedestal_sub_plaque.modulate.a, plaque_alpha * 0.92, 1.0 - exp(-8.0 * delta))
		_pedestal_sub_plaque.visible = _pedestal_sub_plaque.modulate.a > 0.02

	# Check physical VR lightsaber blade touch OR VR hand touch on the floating Holocron!
	if ready_to_activate and _intermission_lock_timer <= 0.0 and _holocron_touch_cd <= 0.0 and is_instance_valid(_holocron_node) and is_instance_valid(_player_node):
		var holo_pos := _holocron_node.global_position
		var touched := false
		# 1. Lightsaber blade contact (works in BOTH VR physical saber & Desktop slash!)
		var sb_v: Variant = _player_node.get("lightsaber") if ("lightsaber" in _player_node) else null
		if is_instance_valid(sb_v) and sb_v.has_method("get_blade_base") and sb_v.has_method("get_blade_tip"):
			var lit := bool(sb_v.get("is_ignited")) if ("is_ignited" in sb_v) else false
			if lit:
				var b_base: Vector3 = sb_v.call("get_blade_base") as Vector3
				var b_tip: Vector3 = sb_v.call("get_blade_tip") as Vector3
				var cp := _closest_pt_seg(holo_pos, b_base, b_tip)
				if cp.distance_to(holo_pos) <= HOLOCRON_SABER_TOUCH_RADIUS:
					# Require physical VR presence OR active swing on Desktop
					if XRManager.is_vr_active() or (sb_v.has_method("is_swinging") and bool(sb_v.call("is_swinging"))):
						touched = true
		# 2. Direct VR hand touch (reach out and tap the floating Holocron!)
		if not touched and XRManager.is_vr_active() and is_instance_valid(_vr_rig):
			for cname in ["XROrigin3D/LeftGripController", "XROrigin3D/RightGripController"]:
				var ctrl := _vr_rig.get_node_or_null(cname) as Node3D
				if ctrl != null and ctrl.is_inside_tree() and ctrl.global_position.distance_to(holo_pos) <= HOLOCRON_HAND_TOUCH_RADIUS:
					touched = true
					break
		if touched:
			_trigger_holocron_activation()


func _trigger_holocron_activation() -> void:
	_holocron_touch_cd = 1.0
	_begin_active_stage()


func _is_player_near_pedestal(max_dist: float) -> bool:
	if not is_instance_valid(_player_node):
		return false
	var p := _player_node.global_position
	var flat := Vector2(p.x - PEDESTAL_POS.x, p.z - PEDESTAL_POS.z)
	return flat.length() <= max_dist


func _tick_diegetic_floor_ring(delta: float) -> void:
	if _ring_mats.size() != 8:
		return
	var sector_threat := [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
	var sector_charging := [false, false, false, false, false, false, false, false]
	var origin := _player_node.global_position if is_instance_valid(_player_node) else Vector3.ZERO

	if state == DojoState.WAVE_ACTIVE:
		for raw_r in _active_remotes:
			if not is_instance_valid(raw_r) or bool(raw_r.get("is_destroyed")):
				continue
			var r := raw_r as DojoTrainingRemote
			var s_idx := _world_dir_to_sector(r.global_position - origin)
			var w := 1.0 if r.is_charging_shot() else 0.45
			sector_threat[s_idx] = maxf(float(sector_threat[s_idx]), w)
			if r.is_charging_shot():
				sector_charging[s_idx] = true
		for raw_d in _active_duelists:
			if not is_instance_valid(raw_d) or bool(raw_d.get("is_dead")):
				continue
			var d := raw_d as Node3D
			var s_idx_d := _world_dir_to_sector(d.global_position - origin)
			var dist_d := d.global_position.distance_to(origin)
			var w_d := clampf(1.0 - (dist_d - 2.0) / 10.0, 0.35, 1.0)
			sector_threat[s_idx_d] = maxf(float(sector_threat[s_idx_d]), w_d)
			if dist_d <= 3.6:
				sector_charging[s_idx_d] = true
		for raw_t in _active_troopers:
			if not is_instance_valid(raw_t) or bool(raw_t.get("is_dead")):
				continue
			var t := raw_t as Node3D
			var s_idx_t := _world_dir_to_sector(t.global_position - origin)
			sector_threat[s_idx_t] = maxf(float(sector_threat[s_idx_t]), 0.65)
			if ("is_aiming" in t) and bool(t.get("is_aiming")):
				sector_charging[s_idx_t] = true

	var blend := 1.0 - exp(-10.0 * delta)
	var unlocked_ratio := float(int(GameConfig.dojo_progress.get("highest_unlocked", 1))) / float(DojoStageCatalog.get_stage_count())
	for i in 8:
		var mat := _ring_mats[i]
		if mat == null:
			continue
		var target_col: Color
		if state == DojoState.WAVE_ACTIVE:
			var thr: float = float(sector_threat[i])
			if bool(sector_charging[i]):
				var pulse := 0.72 + 0.28 * sin(_anim_clock * 14.0)
				target_col = Color(1.0, 0.22, 0.14, 0.85 * pulse)
			elif thr > 0.05:
				target_col = Color(1.0, 0.58, 0.16, lerpf(0.24, 0.68, thr))
			else:
				target_col = Color(0.26, 0.74, 0.96, 0.12)
		elif state == DojoState.STAGE_CLEAR:
			var wave_p := 0.65 + 0.35 * sin(_anim_clock * 4.5 + float(i) * 0.78)
			target_col = Color(1.0, 0.84, 0.34, 0.68 * wave_p)
		elif state == DojoState.STAGE_FAILED:
			target_col = Color(0.95, 0.24, 0.18, 0.36)
		else:
			var lit_seg := (float(i) / 8.0) < unlocked_ratio
			var breathe := 0.75 + 0.25 * sin(_anim_clock * 2.2 + float(i) * 0.4)
			target_col = Color(0.94, 0.76, 0.36, 0.44 * breathe) if lit_seg else Color(0.32, 0.58, 0.82, 0.14)
		mat.albedo_color = mat.albedo_color.lerp(target_col, blend)


func _world_dir_to_sector(diff: Vector3) -> int:
	# Sector 0 is -Z (North), clockwise around Y
	var ang := atan2(diff.x, -diff.z)
	if ang < 0.0:
		ang += TAU
	return int(roundf(ang / (TAU / 8.0))) % 8


func _apply_star_crystal_visuals(lit_stars: int) -> void:
	var colors := [
		Color(0.96, 0.66, 0.28), # Bronze/Amber Star 1
		Color(0.36, 0.88, 1.0),  # Kyber Cyan Star 2
		Color(1.0, 0.86, 0.26),  # Radiant Gold Star 3
	]
	for idx in _star_mats.size():
		var m := _star_mats[idx]
		if m == null:
			continue
		if idx < lit_stars:
			var c: Color = colors[idx]
			m.albedo_color = Color(c.r, c.g, c.b, 0.94)
			m.emission = c
			m.emission_energy_multiplier = 3.6
		else:
			m.albedo_color = Color(0.24, 0.28, 0.36, 0.38)
			m.emission = Color(0.10, 0.14, 0.22)
			m.emission_energy_multiplier = 0.25


func _refresh_pedestal_plaques() -> void:
	if not is_instance_valid(_pedestal_plaque) or not is_instance_valid(_pedestal_sub_plaque):
		return
	var title := str(_stage_cfg.get("title", "LIGHTSABER DOJO"))
	var prompt_begin := "TAP HOLOCRON WITH SABER OR HAND TO BEGIN" if XRManager.is_vr_active() else "SLASH HOLOCRON OR PRESS E / ENTER TO BEGIN"
	var prompt_cont := "TAP HOLOCRON WITH SABER OR HAND TO CONTINUE" if XRManager.is_vr_active() else "SLASH HOLOCRON OR PRESS E / ENTER TO CONTINUE"
	var prompt_retry := "TAP HOLOCRON TO RETRY TRIAL" if XRManager.is_vr_active() else "SLASH HOLOCRON OR PRESS E / ENTER TO RETRY"
	if state == DojoState.STAGE_CLEAR:
		_pedestal_plaque.text = "TRIAL COMPLETE  ·  NEXT: %s" % title
		_pedestal_sub_plaque.text = prompt_cont
	elif state == DojoState.STAGE_FAILED:
		_pedestal_plaque.text = "REFOCUS  ·  %s" % title
		_pedestal_sub_plaque.text = prompt_retry
	else:
		_pedestal_plaque.text = title
		_pedestal_sub_plaque.text = prompt_begin


func _play_dojo_gong() -> void:
	if DisplayServer.get_name() == "headless":
		return
	if AudioManager.has_method("get_stream") and AudioManager.call("get_stream", "dojo_wave_gong") != null:
		AudioManager.play_3d("dojo_wave_gong", PEDESTAL_POS + Vector3.UP * 1.4, -2.5, 0.01, 1.0)
	else:
		AudioManager.play_2d("kyber_select_yellow", -6.0)


func _swap_dojo_duelist_to_hero_glb(duelist: JediController, glb_path: String, saber_profile: Dictionary, double_blade: bool) -> void:
	if not is_instance_valid(duelist) or not ResourceLoader.exists(glb_path):
		return
	var packed := load(glb_path) as PackedScene
	if packed == null:
		return
	var hero_inst := packed.instantiate() as Node3D
	if hero_inst == null:
		return
	var sb: Lightsaber = duelist.lightsaber
	if sb != null and is_instance_valid(sb) and sb.get_parent() != null:
		sb.get_parent().remove_child(sb)
	if duelist.appearance != null and is_instance_valid(duelist.appearance):
		if duelist.appearance.get_parent() != null:
			duelist.appearance.get_parent().remove_child(duelist.appearance)
		duelist.appearance.queue_free()
		duelist.appearance = null
	hero_inst.name = "DojoHeroBodyGLB"
	duelist.visual_root.add_child(hero_inst)

	var sk := _find_first_skeleton_in_node(hero_inst)
	var hand_att: BoneAttachment3D = null
	if sk != null:
		var bidx := sk.find_bone("RightHand")
		if bidx >= 0:
			hand_att = BoneAttachment3D.new()
			hand_att.name = "DojoHeroSocket_RightHand"
			sk.add_child(hand_att)
			hand_att.bone_name = "RightHand"
			hand_att.bone_idx = bidx
			hand_att.transform = sk.get_bone_global_pose(bidx)

	duelist.refresh_visual_nodes()
	if duelist.has_method("_setup_character_ik_modifier"):
		duelist.call("_setup_character_ik_modifier")
	if duelist.has_method("_setup_hit_reaction_modifier"):
		duelist.call("_setup_hit_reaction_modifier")
	# Attach next-gen 4-node RobeClothModifier last on Skeleton3D so Dojo hero bosses (Darth Jar Jar) have flowing robes!
	if sk != null:
		var old_cloth := sk.get_node_or_null("RobeClothModifier")
		if old_cloth != null:
			old_cloth.free()
		var cloth_mod := RobeClothModifier.new()
		cloth_mod.name = "RobeClothModifier"
		sk.add_child(cloth_mod)
		cloth_mod.setup(sk, hero_inst, "male", duelist, true)
	duelist.load_animation_directory("res://assets/animations", PackedStringArray(["jedi", "shared", "common"]))
	duelist.play_first_available(PackedStringArray(["jedi_idle_ready", "jedi_idle"]), 0.0)

	if sb != null and is_instance_valid(sb):
		if hand_att != null:
			hand_att.add_child(sb)
			sb.transform = Transform3D(
				Basis(Vector3(0.0, -1.0, 0.0), Vector3(1.0, 0.0, 0.0), Vector3(0.0, 0.0, 1.0)),
				JediAppearance.RIGHT_GRIP_LOCAL_ORIGIN
			)
		else:
			duelist.visual_root.add_child(sb)
		sb.apply_profile(saber_profile)
		sb.ignite(true)
		if double_blade:
			var rev_sb := Lightsaber.new()
			rev_sb.name = "ReverseDoubleBlade"
			rev_sb.wielder = duelist
			rev_sb.position = Vector3(0.0, -0.26, 0.0)
			rev_sb.rotation_degrees = Vector3(180.0, 0.0, 0.0)
			sb.add_child(rev_sb)
			rev_sb.apply_profile(saber_profile)
			rev_sb.ignite(true)


func _find_first_skeleton_in_node(n: Node) -> Skeleton3D:
	if n is Skeleton3D:
		return n as Skeleton3D
	for ch in n.get_children():
		var found := _find_first_skeleton_in_node(ch)
		if found != null:
			return found
	return null


static func _closest_pt_seg(p: Vector3, a: Vector3, b: Vector3) -> Vector3:
	var ab := b - a
	var lsq := ab.length_squared()
	if lsq < 0.00001:
		return a
	return a + ab * clampf((p - a).dot(ab) / lsq, 0.0, 1.0)
