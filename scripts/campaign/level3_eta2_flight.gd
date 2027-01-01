class_name Level3Eta2Flight
extends Node3D
## Campaign Level 3: Scripted Eta-2 Interceptor Space Flight (VR + Non-VR) — Order 66 v3.0.0.
##
## Flies a 40.0-second scripted orbital battle spline rising out of Coruscant dusk clouds
## straight through Separatist capital-ship crossfire, flak bursts, and 3 live pursuing enemy
## patrol interceptors into the Republic Venator Star Destroyer's glowing cyan Mag-Con Hangar
## Shield Portal (Z = 0 -> -950 m), then transitions cleanly to Level 4 (Venator Escape).
##
## Strictly adheres to AGENTS.md: ZERO trick-name or combo-line overlays anywhere.

signal flight_beat_triggered(beat_id: String)
signal enemy_interceptor_destroyed(total_destroyed: int)
signal flight_completed()

const LEVEL4_SCENE_PATH := "res://scenes/campaign/level4_venator_escape.tscn"
const CAMPAIGN_MANAGER_PATH := "res://scripts/campaign/campaign_manager.gd"
const ETA2_COCKPIT_GLB := "res://assets/environment/props/eta2_cockpit_vr.glb"
const VENATOR_SKYBOX_GLB := "res://assets/environment/venator_skybox.glb"
const MUNIFICENT_FRIGATE_GLB := "res://assets/environment/props/munificent_frigate.glb"
const LAAT_ESCORT_GLB := "res://assets/environment/props/laat_gunship_escort.glb"
const ETA2_WINGMAN_GLB := "res://assets/environment/props/eta2_anakin.glb"
const VENATOR_SKY_SHADER_PATH := "res://assets/shaders/venator_space_sky.gdshader"
const VENATOR_MAGCON_SHADER_PATH := "res://assets/shaders/venator_magcon_shield.gdshader"
const CINZEL_FONT_PATH := "res://assets/fonts/Cinzel-Variable.ttf"

const FLIGHT_DURATION_SEC := 40.0
const FLIGHT_START_Z := 0.0
const FLIGHT_END_Z := -950.0
const CORRIDOR_HALF_X := 14.0
const CORRIDOR_HALF_Y := 8.0
const LASER_BARREL_LEFT := Vector3(-0.42, -0.18, -2.65)
const LASER_BARREL_RIGHT := Vector3(0.42, -0.18, -2.65)
const HUD_COMBINER_POS := Vector3(0.0, 0.0, -0.74)
const ETA2_OMEGA_EYE_OFFSET := Vector3(0.0, -0.05, -0.16)
const ETA2_OMEGA_PITCH_DEG := -1.0
const STICK_LEFT_POS := Vector3(-0.145, -0.30, -0.31)
const STICK_RIGHT_POS := Vector3(0.145, -0.30, -0.31)
const THROTTLE_LEFT_POS := Vector3(-0.44, -0.18, -0.24)

const LASER_COOLDOWN_SEC := 0.16
const LASER_BOLT_SPEED := 260.0
const LASER_HIT_CONE_RADIUS := 4.8
const MAX_SHIELD_HP := 100.0
const SHIELD_REGEN_DELAY := 2.2
const SHIELD_REGEN_RATE := 22.0
const ENEMY_SPAWN_TIMES := [6.0, 12.5, 20.0]

## Set false by automated headless tests if they want to stay on this scene after t >= 40s.
var auto_transition_on_complete: bool = true

var _world_env: WorldEnvironment = null
var _sun_light: DirectionalLight3D = null
var _space_root: Node3D = null
var _interceptor_rig: Node3D = null
var _cockpit_visual: Node3D = null
var _pilot_camera: Camera3D = null
var _pause_menu: Node = null

# VR Cockpit Rig
var _vr_origin: XROrigin3D = null
var _vr_camera: XRCamera3D = null
var _vr_left_ctrl: XRController3D = null
var _vr_right_ctrl: XRController3D = null
var _vr_left_hand: VRHandVisual = null
var _vr_right_hand: VRHandVisual = null
var _vr_rig_active: bool = false

# Diegetic 3D Translucent HUD Combiner at (0, -0.047, -0.62)
var _hud_combiner_root: Node3D = null
var _reticle_root: Node3D = null
var _reticle_mat: StandardMaterial3D = null
var _shield_bar_mesh: MeshInstance3D = null
var _shield_bar_mat: StandardMaterial3D = null
var _progress_bar_mesh: MeshInstance3D = null
var _progress_bar_mat: StandardMaterial3D = null
var _lock_diamond_mesh: MeshInstance3D = null

# 2D Minimal Overlay (Intercom Subtitle + Portal Flash + Shield Hit Rim ONLY — ZERO trick/combo text!)
var _overlay_layer: CanvasLayer = null
var _subtitle_panel: PanelContainer = null
var _subtitle_label: Label = null
var _subtitle_timer: float = 0.0
var _portal_flash_rect: ColorRect = null
var _damage_flash_rect: ColorRect = null
var _damage_flash_alpha: float = 0.0

# Audio Players
var _cockpit_loop_player: AudioStreamPlayer = null
var _voice_player: AudioStreamPlayer = null
var _sfx_player: AudioStreamPlayer = null
var _explosion_player: AudioStreamPlayer = null

# Flight State
var _elapsed: float = 0.0
var _flight_phase: String = "coruscant_ascent"
var _flight_completed: bool = false
var _transition_started: bool = false
var _huyang_line_played: bool = false
var _terminal_dive_triggered: bool = false
var _is_quest_mobile: bool = false

var _dodge_offset: Vector2 = Vector2.ZERO
var _dodge_vel: Vector2 = Vector2.ZERO
var _aim_angles: Vector2 = Vector2.ZERO # (yaw_rad, pitch_rad)
var _bank_roll: float = 0.0
var _pitch_tilt: float = 0.0
var _cam_shake: float = 0.0
var _fire_cd: float = 0.0
var _lasers_fired: int = 0
var _shield_hp: float = MAX_SHIELD_HP
var _shield_regen_timer: float = 0.0
var _enemies_spawned_idx: int = 0
var _enemies_destroyed: int = 0

# Dynamic Orbital Entities (pooled/recycled)
var _player_bolts: Array[Dictionary] = []
var _enemy_bolts: Array[Dictionary] = []
var _enemies: Array[Dictionary] = []
var _turbolasers: Array[Dictionary] = []
var _flak_bursts: Array[Dictionary] = []
var _explosions: Array[Dictionary] = []
var _wingmen: Array[Dictionary] = []
var _turbolaser_timer: float = 0.35
var _flak_timer: float = 1.4
var _magcon_portal_mat: Material = null
var _rng := RandomNumberGenerator.new()


func _ready() -> void:
	add_to_group("campaign_level")
	add_to_group("level3_eta2_flight")
	_rng.randomize()
	_is_quest_mobile = GameConfig.is_mobile_renderer() if GameConfig != null else false
	GameConfig.game_mode = "campaign"
	GameConfig.preferred_team = "jedi"
	if MatchManager != null:
		MatchManager.match_active = false
		MatchManager.winner = ""
	Engine.time_scale = 1.0

	_resolve_scene_nodes()
	_setup_orbital_environment()
	_build_orbital_battle_corridor()
	_build_interceptor_cockpit_rig()
	_build_minimal_cockpit_overlay()
	_setup_audio_players()
	_register_campaign_checkpoint()

	if XRManager != null and not XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.connect(_on_vr_state_changed)
	if XRManager != null and XRManager.is_vr_active():
		_setup_vr_cockpit_rig()
	else:
		_activate_desktop_camera()

	if DisplayServer.get_name() != "headless" and (XRManager == null or not XRManager.is_vr_active()):
		Input.mouse_mode = Input.MOUSE_MODE_CAPTURED

	_update_rig_transform(0.0, true)
	if DisplayServer.get_name() != "headless":
		_start_cockpit_engine_loop()


func _exit_tree() -> void:
	Engine.time_scale = 1.0
	if XRManager != null and XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.disconnect(_on_vr_state_changed)
	if _vr_origin != null and is_instance_valid(_vr_origin) and XRManager != null:
		XRManager.clear_rig_nodes(_vr_origin)
	if DisplayServer.get_name() != "headless":
		Input.mouse_mode = Input.MOUSE_MODE_VISIBLE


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
	_space_root = get_node_or_null("SpaceWorldRoot") as Node3D
	if _space_root == null:
		_space_root = Node3D.new()
		_space_root.name = "SpaceWorldRoot"
		add_child(_space_root)
	_interceptor_rig = get_node_or_null("InterceptorRig") as Node3D
	if _interceptor_rig == null:
		_interceptor_rig = Node3D.new()
		_interceptor_rig.name = "InterceptorRig"
		add_child(_interceptor_rig)
	_pause_menu = get_node_or_null("PauseMenu")


func _register_campaign_checkpoint() -> void:
	var cm := _load_campaign_manager_script()
	if cm != null and cm.has_method("unlock_level"):
		cm.call("unlock_level", 3)


func _load_campaign_manager_script() -> Script:
	if ResourceLoader.exists(CAMPAIGN_MANAGER_PATH):
		return load(CAMPAIGN_MANAGER_PATH) as Script
	return null


# ==============================================================================
# SAFE ASSET & AUDIO HELPERS (WORKS PRE-IMPORT & POST-IMPORT)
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


func _load_campaign_audio(stem: String, loop_wav: bool = false) -> AudioStream:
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
	if stream != null and loop_wav and stream is AudioStreamWAV:
		var wav := (stream as AudioStreamWAV).duplicate() as AudioStreamWAV
		var bps := 2 if wav.format == AudioStreamWAV.FORMAT_16_BITS else 1
		var ch := 2 if wav.stereo else 1
		var frames := wav.data.size() / maxi(1, bps * ch)
		if frames > 0:
			wav.loop_mode = AudioStreamWAV.LOOP_FORWARD
			wav.loop_begin = 0
			wav.loop_end = frames
		return wav
	return stream


# ==============================================================================
# ORBITAL ENVIRONMENT & SET-PIECE CORRIDOR (Z = 0 -> -950 m)
# ==============================================================================

func _setup_orbital_environment() -> void:
	var env := Environment.new()
	var sky := Sky.new()
	if ResourceLoader.exists(VENATOR_SKY_SHADER_PATH):
		var sm := ShaderMaterial.new()
		sm.shader = load(VENATOR_SKY_SHADER_PATH) as Shader
		sm.set_shader_parameter("star_density", 0.9 if _is_quest_mobile else 1.35)
		sky.sky_material = sm
	else:
		var psky := ProceduralSkyMaterial.new()
		psky.sky_top_color = Color(0.008, 0.012, 0.028)
		psky.sky_horizon_color = Color(0.32, 0.16, 0.10)
		psky.ground_bottom_color = Color(0.18, 0.09, 0.06)
		psky.ground_horizon_color = Color(0.46, 0.22, 0.11)
		sky.sky_material = psky
	env.background_mode = Environment.BG_SKY
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.32, 0.34, 0.46)
	env.ambient_light_energy = 0.78
	env.tonemap_mode = Environment.TONE_MAPPER_AGX
	env.tonemap_exposure = 1.18
	env.glow_enabled = true
	env.glow_normalized = true
	env.glow_intensity = 0.65
	env.glow_bloom = 0.16
	env.glow_hdr_threshold = 1.05
	# Vacuum of Coruscant high orbit: zero brown atmospheric fog occluding the starfield or fleet!
	env.fog_enabled = false
	env.fog_sky_affect = 0.0
	_world_env.environment = env

	_sun_light.light_color = Color(1.0, 0.76, 0.52)
	_sun_light.light_energy = 1.85
	_sun_light.shadow_enabled = not _is_quest_mobile
	_sun_light.rotation_degrees = Vector3(-22.0, 38.0, 0.0)


func _build_orbital_battle_corridor() -> void:
	# 1. Coruscant Dusk Cloud Sea below the opening climb (Z = 0 .. -460 m)
	var clouds_root := Node3D.new()
	clouds_root.name = "CoruscantDuskClouds"
	_space_root.add_child(clouds_root)

	var cloud_mat := StandardMaterial3D.new()
	cloud_mat.albedo_color = Color(0.55, 0.26, 0.14, 0.72)
	cloud_mat.emission_enabled = true
	cloud_mat.emission = Color(0.68, 0.28, 0.10)
	cloud_mat.emission_energy_multiplier = 0.42
	cloud_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	cloud_mat.roughness = 0.95
	cloud_mat.cull_mode = BaseMaterial3D.CULL_DISABLED

	for i in 12:
		var layer := MeshInstance3D.new()
		layer.name = "DuskCloudBand_%d" % i
		var pm := PlaneMesh.new()
		pm.size = Vector2(360.0 + float(i % 3) * 140.0, 140.0)
		layer.mesh = pm
		layer.position = Vector3(sin(float(i) * 1.3) * 90.0, -78.0 - float(i) * 7.5, -float(i) * 42.0)
		layer.material_override = cloud_mat
		layer.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		clouds_root.add_child(layer)

	# Glowing Coruscant planetary limb far below the orbital battle corridor
	var planet_mi := MeshInstance3D.new()
	planet_mi.name = "CoruscantPlanetLimb"
	var p_sphere := SphereMesh.new()
	p_sphere.radius = 420.0
	p_sphere.height = 840.0
	p_sphere.radial_segments = 48
	p_sphere.rings = 24
	planet_mi.mesh = p_sphere
	planet_mi.position = Vector3(-90.0, -490.0, -640.0)
	var p_mat := StandardMaterial3D.new()
	p_mat.albedo_color = Color(0.16, 0.14, 0.18)
	p_mat.emission_enabled = true
	p_mat.emission = Color(0.42, 0.28, 0.16)
	p_mat.emission_energy_multiplier = 0.45
	p_mat.roughness = 0.85
	planet_mi.material_override = p_mat
	planet_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_space_root.add_child(planet_mi)

	# 2. Towering Republic Venator Star Destroyer Dreadnought & Mag-Con Hangar Portal at Z = -950 m
	var venator_anchor := Node3D.new()
	venator_anchor.name = "TargetVenatorDestroyer"
	venator_anchor.position = Vector3(0.0, 20.0, FLIGHT_END_Z)
	_space_root.add_child(venator_anchor)

	var venator_vis := _load_glb_instance(VENATOR_SKYBOX_GLB)
	if venator_vis != null:
		venator_vis.name = "VenatorHullSilhouette"
		# Position the towering dreadnought directly surrounding our hangar dive target
		venator_vis.position = Vector3(0.0, -18.0, -110.0)
		venator_vis.rotation_degrees = Vector3(0.0, 180.0, 0.0)
		venator_vis.scale = Vector3.ONE * 1.65
		venator_anchor.add_child(venator_vis)

	# Monumental armored hangar jaw frame surrounding the Mag-Con portal so the dive target reads unmistakably!
	var hull_mat := StandardMaterial3D.new()
	hull_mat.albedo_color = Color(0.24, 0.27, 0.32)
	hull_mat.metallic = 0.72
	hull_mat.roughness = 0.42

	var trim_crimson := StandardMaterial3D.new()
	trim_crimson.albedo_color = Color(0.56, 0.11, 0.10)
	trim_crimson.metallic = 0.35
	trim_crimson.roughness = 0.48

	var jaw_specs := [
		{"pos": Vector3(0.0, 13.5, -6.0), "size": Vector3(46.0, 7.0, 22.0), "mat": hull_mat},
		{"pos": Vector3(0.0, -13.5, -6.0), "size": Vector3(46.0, 7.0, 22.0), "mat": hull_mat},
		{"pos": Vector3(-22.0, 0.0, -6.0), "size": Vector3(9.0, 24.0, 24.0), "mat": hull_mat},
		{"pos": Vector3(22.0, 0.0, -6.0), "size": Vector3(9.0, 24.0, 24.0), "mat": hull_mat},
		{"pos": Vector3(0.0, 17.6, -2.0), "size": Vector3(36.0, 1.8, 12.0), "mat": trim_crimson},
		{"pos": Vector3(0.0, -17.6, -2.0), "size": Vector3(36.0, 1.8, 12.0), "mat": trim_crimson},
	]
	for j_idx in jaw_specs.size():
		var js: Dictionary = jaw_specs[j_idx]
		var jm := MeshInstance3D.new()
		jm.name = "HangarJaw_%d" % j_idx
		var b := BoxMesh.new()
		b.size = js["size"] as Vector3
		jm.mesh = b
		jm.position = js["pos"] as Vector3
		jm.material_override = js["mat"] as Material
		venator_anchor.add_child(jm)

	# Glowing Cyan Venator Mag-Con Hangar Shield Curtain right at Z = -950 m!
	var shield_mi := MeshInstance3D.new()
	shield_mi.name = "VenatorMagConShieldPortal"
	var quad := QuadMesh.new()
	quad.size = Vector2(35.0, 21.0)
	shield_mi.mesh = quad
	shield_mi.position = Vector3(0.0, 0.0, 2.0)
	shield_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if ResourceLoader.exists(VENATOR_MAGCON_SHADER_PATH):
		var msm := ShaderMaterial.new()
		msm.shader = load(VENATOR_MAGCON_SHADER_PATH) as Shader
		_magcon_portal_mat = msm
	else:
		var smat := StandardMaterial3D.new()
		smat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		smat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		smat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		smat.albedo_color = Color(0.22, 0.78, 1.0, 0.78)
		smat.cull_mode = BaseMaterial3D.CULL_DISABLED
		_magcon_portal_mat = smat
	shield_mi.material_override = _magcon_portal_mat
	venator_anchor.add_child(shield_mi)

	# Runway cyan approach beacons guiding the eye into the Mag-Con bay
	var beacon_mat := StandardMaterial3D.new()
	beacon_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	beacon_mat.albedo_color = Color(0.32, 0.90, 1.0)
	for b_idx in 6:
		var bz := 14.0 + float(b_idx) * 26.0
		for sx in [-1.0, 1.0]:
			var bm := MeshInstance3D.new()
			bm.name = "ApproachBeacon_%d_%d" % [b_idx, int(sx)]
			var sp := SphereMesh.new()
			sp.radius = 0.85
			sp.height = 1.7
			sp.radial_segments = 24
			sp.rings = 12
			bm.mesh = sp
			bm.position = Vector3(sx * 16.5, -9.0, bz)
			bm.material_override = beacon_mat
			venator_anchor.add_child(bm)

	if DisplayServer.get_name() != "headless":
		var bay_light := OmniLight3D.new()
		bay_light.name = "MagConBayGlow"
		bay_light.position = Vector3(0.0, 0.0, 18.0)
		bay_light.light_color = Color(0.28, 0.84, 1.0)
		bay_light.light_energy = 14.0
		bay_light.omni_range = 120.0
		bay_light.shadow_enabled = false
		venator_anchor.add_child(bay_light)

	# 3. Flanking Separatist Munificent-Class Frigates firing capital-ship broadsides
	var frigate_specs := [
		{"pos": Vector3(-135.0, 42.0, -340.0), "yaw_deg": 28.0, "scale": 1.35},
		{"pos": Vector3(148.0, -14.0, -610.0), "yaw_deg": -24.0, "scale": 1.45},
	]
	for f_idx in frigate_specs.size():
		var fs: Dictionary = frigate_specs[f_idx]
		var f_inst := _load_glb_instance(MUNIFICENT_FRIGATE_GLB)
		if f_inst != null:
			f_inst.name = "SeparatistFrigate_%d" % f_idx
			f_inst.position = fs["pos"] as Vector3
			f_inst.rotation_degrees = Vector3(0.0, float(fs["yaw_deg"]), 0.0)
			f_inst.scale = Vector3.ONE * float(fs["scale"])
			_space_root.add_child(f_inst)

	# 4. Dynamic Republic Escort Wingmen (LAAT/i Gunships & friendly Eta-2 streaking past)
	var wing_specs := [
		{"path": ETA2_WINGMAN_GLB, "offset": Vector3(-24.0, 7.0, -90.0), "speed_z": -38.0},
		{"path": LAAT_ESCORT_GLB, "offset": Vector3(32.0, -6.0, -240.0), "speed_z": -18.0},
		{"path": ETA2_WINGMAN_GLB, "offset": Vector3(26.0, 12.0, -480.0), "speed_z": -42.0},
	]
	for w_idx in wing_specs.size():
		var ws: Dictionary = wing_specs[w_idx]
		var w_inst := _load_glb_instance(str(ws["path"]))
		if w_inst != null:
			w_inst.name = "EscortWingman_%d" % w_idx
			w_inst.position = ws["offset"] as Vector3
			w_inst.rotation_degrees = Vector3(0.0, 180.0, 0.0)
			_space_root.add_child(w_inst)
			_wingmen.append({
				"node": w_inst,
				"base": ws["offset"] as Vector3,
				"speed_z": float(ws["speed_z"]),
				"phase": float(w_idx) * 1.9,
			})


# ==============================================================================
# ETA-2 COCKPIT RIG (VR + NON-VR) & DIEGETIC 3D HUD COMBINER
# ==============================================================================

func _build_interceptor_cockpit_rig() -> void:
	# Calibrated Omega Squadrons (Luuke42/omegasquadrons) Eta-2 Actis cockpit eye & pitch alignment:
	# Places pilot eye squarely inside the cockpit tub looking dead-center through the octagonal spider-web
	# viewport with twin yellow nose forks & R2 astromech dome framing left/right along -Z!
	var ck_holder := Node3D.new()
	ck_holder.name = "Eta2CockpitHolder"
	ck_holder.position = -ETA2_OMEGA_EYE_OFFSET
	_interceptor_rig.add_child(ck_holder)

	_cockpit_visual = _load_glb_instance(ETA2_COCKPIT_GLB)
	if _cockpit_visual != null:
		_cockpit_visual.name = "Eta2CockpitVR"
		_cockpit_visual.transform = Transform3D(
			Basis(Vector3.RIGHT, deg_to_rad(ETA2_OMEGA_PITCH_DEG)) * Basis(Vector3.UP, PI),
			Vector3.ZERO
		)
		ck_holder.add_child(_cockpit_visual)
		# Deploy Eta-2 radiator S-foils into open combat flight configuration (exact Omega Squadrons angles)
		var sfoil_angles := {
			"WingTopLeft": 1.04,
			"WingTopRight": -1.04,
			"WingBottomLeft": -1.44,
			"WingBottomRight": 1.44,
		}
		for wname in sfoil_angles.keys():
			var wn := _cockpit_visual.find_child(wname, true, false) as Node3D
			if wn != null:
				wn.rotation.z += float(sfoil_angles[wname])
	else:
		# Clean minimal canopy frame fallback if GLB unavailable
		_cockpit_visual = Node3D.new()
		_cockpit_visual.name = "Eta2CockpitFallback"
		ck_holder.add_child(_cockpit_visual)

	# Calibrated warm-cyan cockpit fill light matching Omega Squadrons Eta-2 interior tuning
	if DisplayServer.get_name() != "headless":
		var dash_light := OmniLight3D.new()
		dash_light.name = "CockpitDashGlow"
		dash_light.position = Vector3(0.0, 0.08, -0.24)
		dash_light.light_color = Color(0.56, 0.84, 0.96)
		dash_light.light_energy = 0.28
		dash_light.light_specular = 0.16
		dash_light.omni_range = 2.6
		dash_light.shadow_enabled = false
		_interceptor_rig.add_child(dash_light)

	# Desktop Pilot Camera seated right at exact pilot eye origin (0, 0, 0) looking -Z
	_pilot_camera = Camera3D.new()
	_pilot_camera.name = "PilotCamera"
	_pilot_camera.position = Vector3.ZERO
	_pilot_camera.fov = 74.0
	_pilot_camera.near = 0.03
	_pilot_camera.far = 2500.0
	_interceptor_rig.add_child(_pilot_camera)

	# Diegetic 3D Translucent HUD Combiner at exact anchor (0, -0.047, -0.62)
	_build_diegetic_hud_combiner()


func _build_diegetic_hud_combiner() -> void:
	_hud_combiner_root = Node3D.new()
	_hud_combiner_root.name = "HudCombinerDisplay"
	_hud_combiner_root.position = HUD_COMBINER_POS
	_interceptor_rig.add_child(_hud_combiner_root)

	# Translucent holographic glass plate backing
	var glass := MeshInstance3D.new()
	glass.name = "CombinerGlass"
	var gq := QuadMesh.new()
	gq.size = Vector2(0.24, 0.14)
	glass.mesh = gq
	var gmat := StandardMaterial3D.new()
	gmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	gmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	gmat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	gmat.albedo_color = Color(0.14, 0.68, 0.82, 0.14)
	gmat.cull_mode = BaseMaterial3D.CULL_DISABLED
	glass.material_override = gmat
	glass.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_hud_combiner_root.add_child(glass)

	# Dynamic aiming reticle ring (moves with Mouse / Stick / Head-aim)
	_reticle_root = Node3D.new()
	_reticle_root.name = "TargetingReticle"
	_reticle_root.position = Vector3(0.0, 0.01, 0.004)
	_hud_combiner_root.add_child(_reticle_root)

	_reticle_mat = StandardMaterial3D.new()
	_reticle_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_reticle_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_reticle_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_reticle_mat.albedo_color = Color(0.26, 0.96, 0.56, 0.92)

	var ring_mi := MeshInstance3D.new()
	var torus := TorusMesh.new()
	torus.inner_radius = 0.018
	torus.outer_radius = 0.0215
	torus.rings = 24
	torus.ring_segments = 12
	ring_mi.mesh = torus
	ring_mi.rotation_degrees = Vector3(90.0, 0.0, 0.0)
	ring_mi.material_override = _reticle_mat
	ring_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_reticle_root.add_child(ring_mi)

	# Crosshair pip ticks (pure graphic, zero text)
	for tick_pos in [Vector3(-0.030, 0.0, 0.0), Vector3(0.030, 0.0, 0.0), Vector3(0.0, 0.030, 0.0), Vector3(0.0, -0.030, 0.0)]:
		var tmi := MeshInstance3D.new()
		var tb := BoxMesh.new()
		tb.size = Vector3(0.012, 0.0025, 0.001) if absf(tick_pos.x) > 0.01 else Vector3(0.0025, 0.012, 0.001)
		tmi.mesh = tb
		tmi.position = tick_pos
		tmi.material_override = _reticle_mat
		tmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_reticle_root.add_child(tmi)

	# Lock-on diamond indicator
	_lock_diamond_mesh = MeshInstance3D.new()
	_lock_diamond_mesh.name = "TargetLockDiamond"
	var ltorus := TorusMesh.new()
	ltorus.inner_radius = 0.026
	ltorus.outer_radius = 0.029
	ltorus.rings = 4
	ltorus.ring_segments = 8
	_lock_diamond_mesh.mesh = ltorus
	_lock_diamond_mesh.rotation_degrees = Vector3(90.0, 0.0, 45.0)
	var lmat := StandardMaterial3D.new()
	lmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	lmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	lmat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	lmat.albedo_color = Color(1.0, 0.28, 0.18, 0.90)
	_lock_diamond_mesh.material_override = lmat
	_lock_diamond_mesh.visible = false
	_reticle_root.add_child(_lock_diamond_mesh)

	# Diegetic Shield Integrity Bar (bottom-left of combiner)
	_shield_bar_mesh = MeshInstance3D.new()
	_shield_bar_mesh.name = "CockpitShieldBar"
	var sb_box := BoxMesh.new()
	sb_box.size = Vector3(0.095, 0.009, 0.002)
	_shield_bar_mesh.mesh = sb_box
	_shield_bar_mesh.position = Vector3(-0.056, -0.052, 0.004)
	_shield_bar_mat = StandardMaterial3D.new()
	_shield_bar_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_shield_bar_mat.albedo_color = Color(0.24, 0.88, 1.0)
	_shield_bar_mesh.material_override = _shield_bar_mat
	_hud_combiner_root.add_child(_shield_bar_mesh)

	# Diegetic Venator Hangar Approach Bar (bottom-right of combiner)
	_progress_bar_mesh = MeshInstance3D.new()
	_progress_bar_mesh.name = "VenatorApproachBar"
	var pb_box := BoxMesh.new()
	pb_box.size = Vector3(0.095, 0.009, 0.002)
	_progress_bar_mesh.mesh = pb_box
	_progress_bar_mesh.position = Vector3(0.056, -0.052, 0.004)
	_progress_bar_mat = StandardMaterial3D.new()
	_progress_bar_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_progress_bar_mat.albedo_color = Color(0.95, 0.80, 0.36)
	_progress_bar_mesh.material_override = _progress_bar_mat
	_hud_combiner_root.add_child(_progress_bar_mesh)


func _setup_vr_cockpit_rig() -> void:
	if _vr_rig_active and is_instance_valid(_vr_origin):
		return
	_vr_rig_active = true
	if is_instance_valid(_pilot_camera):
		_pilot_camera.current = false

	_vr_origin = XROrigin3D.new()
	_vr_origin.name = "CockpitXROrigin"
	_vr_origin.position = Vector3.ZERO
	_interceptor_rig.add_child(_vr_origin)

	_vr_camera = XRCamera3D.new()
	_vr_camera.name = "CockpitXRCamera"
	_vr_camera.near = 0.03
	_vr_camera.far = 2500.0
	_vr_origin.add_child(_vr_camera)
	_vr_camera.make_current()

	_vr_left_ctrl = XRController3D.new()
	_vr_left_ctrl.name = "CockpitLeftCtrl"
	_vr_left_ctrl.tracker = &"left_hand"
	_vr_left_ctrl.pose = &"grip"
	_vr_origin.add_child(_vr_left_ctrl)

	_vr_right_ctrl = XRController3D.new()
	_vr_right_ctrl.name = "CockpitRightCtrl"
	_vr_right_ctrl.tracker = &"right_hand"
	_vr_right_ctrl.pose = &"grip"
	_vr_origin.add_child(_vr_right_ctrl)

	# Sculpted VRHandVisual hands gripping the twin flight sticks at (±0.145, -0.30, -0.31)
	_vr_left_hand = VRHandVisual.new()
	_vr_left_hand.name = "CockpitLeftHand"
	_vr_left_hand.configure("left", "jedi", false)
	_vr_left_hand.set_wrist_hud_enabled(false)
	_vr_left_hand.set_grip_pose(0.92, 0.25, true, true)
	_vr_left_hand.position = STICK_LEFT_POS
	_interceptor_rig.add_child(_vr_left_hand)

	_vr_right_hand = VRHandVisual.new()
	_vr_right_hand.name = "CockpitRightHand"
	_vr_right_hand.configure("right", "jedi", false)
	_vr_right_hand.set_wrist_hud_enabled(false)
	_vr_right_hand.set_grip_pose(0.92, 0.25, true, true)
	_vr_right_hand.position = STICK_RIGHT_POS
	_interceptor_rig.add_child(_vr_right_hand)

	if XRManager != null:
		XRManager.register_rig_nodes(_vr_origin, _vr_camera, _vr_left_ctrl, _vr_right_ctrl)


func _teardown_vr_cockpit_rig() -> void:
	_vr_rig_active = false
	if _vr_origin != null and is_instance_valid(_vr_origin):
		if XRManager != null:
			XRManager.clear_rig_nodes(_vr_origin)
		_vr_origin.queue_free()
	_vr_origin = null
	_vr_camera = null
	_vr_left_ctrl = null
	_vr_right_ctrl = null
	if _vr_left_hand != null and is_instance_valid(_vr_left_hand):
		_vr_left_hand.queue_free()
	if _vr_right_hand != null and is_instance_valid(_vr_right_hand):
		_vr_right_hand.queue_free()
	_vr_left_hand = null
	_vr_right_hand = null
	_activate_desktop_camera()


func _activate_desktop_camera() -> void:
	if is_instance_valid(_pilot_camera):
		_pilot_camera.current = true
		_pilot_camera.make_current()


func _on_vr_state_changed(active: bool) -> void:
	if active:
		_setup_vr_cockpit_rig()
	else:
		_teardown_vr_cockpit_rig()


# ==============================================================================
# MINIMAL SUBTITLE & PORTAL FLASH OVERLAY (ZERO TRICK/COMBO TEXT)
# ==============================================================================

func _build_minimal_cockpit_overlay() -> void:
	_overlay_layer = CanvasLayer.new()
	_overlay_layer.name = "CockpitOverlay"
	_overlay_layer.layer = 10
	add_child(_overlay_layer)

	_damage_flash_rect = ColorRect.new()
	_damage_flash_rect.name = "ShieldHitFlash"
	_damage_flash_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_damage_flash_rect.color = Color(0.95, 0.22, 0.14, 0.0)
	_damage_flash_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_overlay_layer.add_child(_damage_flash_rect)

	_portal_flash_rect = ColorRect.new()
	_portal_flash_rect.name = "MagConPortalFlash"
	_portal_flash_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_portal_flash_rect.color = Color(0.76, 0.94, 1.0, 0.0)
	_portal_flash_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_overlay_layer.add_child(_portal_flash_rect)

	_subtitle_panel = PanelContainer.new()
	_subtitle_panel.name = "IntercomSubtitle"
	_subtitle_panel.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
	_subtitle_panel.offset_left = 220.0
	_subtitle_panel.offset_right = -220.0
	_subtitle_panel.offset_top = -98.0
	_subtitle_panel.offset_bottom = -28.0
	_subtitle_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color(0.02, 0.035, 0.06, 0.78)
	sb.border_color = Color(0.32, 0.84, 1.0, 0.65)
	sb.border_width_left = 3
	sb.border_width_top = 1
	sb.border_width_right = 1
	sb.border_width_bottom = 1
	sb.corner_radius_top_left = 4
	sb.corner_radius_top_right = 4
	sb.corner_radius_bottom_left = 4
	sb.corner_radius_bottom_right = 4
	sb.content_margin_left = 18
	sb.content_margin_right = 18
	sb.content_margin_top = 10
	sb.content_margin_bottom = 10
	_subtitle_panel.add_theme_stylebox_override("panel", sb)
	_subtitle_panel.visible = false
	_overlay_layer.add_child(_subtitle_panel)

	_subtitle_label = Label.new()
	_subtitle_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_subtitle_label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_subtitle_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_subtitle_label.add_theme_font_size_override("font_size", 17)
	_subtitle_label.add_theme_color_override("font_color", Color(0.92, 0.96, 1.0))
	_subtitle_panel.add_child(_subtitle_label)


func _show_subtitle(text: String, duration: float = 6.5) -> void:
	if _subtitle_label == null or _subtitle_panel == null:
		return
	_subtitle_label.text = text
	_subtitle_panel.visible = true
	_subtitle_timer = duration


# ==============================================================================
# AUDIO SETUP
# ==============================================================================

func _setup_audio_players() -> void:
	_cockpit_loop_player = AudioStreamPlayer.new()
	_cockpit_loop_player.name = "CockpitEngineLoop"
	_cockpit_loop_player.bus = "SFX_Loops" if AudioServer.get_bus_index("SFX_Loops") >= 0 else "Master"
	_cockpit_loop_player.volume_db = -10.5
	add_child(_cockpit_loop_player)

	_voice_player = AudioStreamPlayer.new()
	_voice_player.name = "IntercomVoice"
	_voice_player.bus = "SFX_VO" if AudioServer.get_bus_index("SFX_VO") >= 0 else "Master"
	_voice_player.volume_db = -1.5
	add_child(_voice_player)

	_sfx_player = AudioStreamPlayer.new()
	_sfx_player.name = "Eta2LaserPlayer"
	_sfx_player.bus = "SFX_Weapons" if AudioServer.get_bus_index("SFX_Weapons") >= 0 else "Master"
	_sfx_player.volume_db = -4.5
	add_child(_sfx_player)

	_explosion_player = AudioStreamPlayer.new()
	_explosion_player.name = "SpaceExplosionPlayer"
	_explosion_player.bus = "SFX_Weapons" if AudioServer.get_bus_index("SFX_Weapons") >= 0 else "Master"
	_explosion_player.volume_db = -3.0
	add_child(_explosion_player)


func _start_cockpit_engine_loop() -> void:
	if DisplayServer.get_name() == "headless":
		return
	var stream := _load_campaign_audio("camp_eta2_cockpit_loop", true)
	if stream != null and is_instance_valid(_cockpit_loop_player):
		_cockpit_loop_player.stream = stream
		_cockpit_loop_player.play()


func _play_voice_stem(stem: String) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var stream := _load_campaign_audio(stem, false)
	if stream != null and is_instance_valid(_voice_player):
		_voice_player.stream = stream
		_voice_player.play()


# ==============================================================================
# INPUT (VR FLIGHT STICKS / TRIGGERS + DESKTOP KB/M & GAMEPAD)
# ==============================================================================

func _input(event: InputEvent) -> void:
	if _flight_completed or (GameConfig != null and GameConfig.gameplay_input_blocked):
		return
	if event is InputEventMouseMotion and not _vr_rig_active and DisplayServer.get_name() != "headless":
		var mm := event as InputEventMouseMotion
		var sens := 0.0022 * (float(GameConfig.mouse_sensitivity) if GameConfig != null else 1.0)
		_aim_angles.x = clampf(_aim_angles.x - mm.relative.x * sens, -0.26, 0.26)
		_aim_angles.y = clampf(_aim_angles.y - mm.relative.y * sens, -0.18, 0.18)


func _process(delta: float) -> void:
	if get_tree().paused:
		return
	if _subtitle_timer > 0.0:
		_subtitle_timer = maxf(0.0, _subtitle_timer - delta)
		if _subtitle_timer <= 0.0 and is_instance_valid(_subtitle_panel):
			_subtitle_panel.visible = false

	if _damage_flash_alpha > 0.0:
		_damage_flash_alpha = maxf(0.0, _damage_flash_alpha - delta * 2.4)
		if is_instance_valid(_damage_flash_rect):
			_damage_flash_rect.color.a = _damage_flash_alpha

	if _flight_completed:
		if auto_transition_on_complete and not _transition_started:
			_transition_to_level4()
		return

	_fire_cd = maxf(0.0, _fire_cd - delta)
	_cam_shake = maxf(0.0, _cam_shake - delta * 3.5)

	# Shield regeneration after brief damage delay
	if _shield_regen_timer > 0.0:
		_shield_regen_timer = maxf(0.0, _shield_regen_timer - delta)
	elif _shield_hp < MAX_SHIELD_HP:
		_shield_hp = minf(MAX_SHIELD_HP, _shield_hp + SHIELD_REGEN_RATE * delta)

	_poll_flight_controls(delta)
	_step_flight_timeline(delta)
	_update_rig_transform(delta, false)
	_update_wingmen(delta)
	_update_enemy_interceptors(delta)
	_update_turbolasers_and_flak(delta)
	_update_projectiles_and_explosions(delta)
	_update_diegetic_hud_combiner()


func _poll_flight_controls(delta: float) -> void:
	if GameConfig != null and GameConfig.gameplay_input_blocked:
		return
	var steer := Vector2.ZERO
	var want_fire := false

	if _vr_rig_active:
		# VR: Right hand tilt OR thumbsticks dodge laterally & vertically; either trigger fires twin lasers
		if is_instance_valid(_vr_right_ctrl):
			var rs := _vr_right_ctrl.get_vector2("primary")
			steer += Vector2(rs.x, rs.y)
			# Right controller roll/pitch tilt around the stick also weaves smoothly
			var right_euler := _vr_right_ctrl.basis.get_euler()
			steer.x += clampf(-right_euler.z * 1.4, -0.85, 0.85)
			steer.y += clampf(right_euler.x * 1.2, -0.75, 0.75)
			if _vr_right_ctrl.get_float("trigger") > 0.45:
				want_fire = true
			if is_instance_valid(_vr_right_hand):
				_vr_right_hand.position = STICK_RIGHT_POS + Vector3(clampf(steer.x, -1.0, 1.0) * 0.035, 0.0, clampf(-steer.y, -1.0, 1.0) * 0.035)
				_vr_right_hand.rotation_degrees = Vector3(clampf(steer.y, -1.0, 1.0) * 14.0, 0.0, clampf(-steer.x, -1.0, 1.0) * 18.0)
		if is_instance_valid(_vr_left_ctrl):
			var ls := _vr_left_ctrl.get_vector2("primary")
			steer += Vector2(ls.x, ls.y) * 0.8
			if _vr_left_ctrl.get_float("trigger") > 0.45:
				want_fire = true
			if is_instance_valid(_vr_left_hand):
				_vr_left_hand.position = STICK_LEFT_POS + Vector3(clampf(steer.x, -1.0, 1.0) * 0.03, 0.0, clampf(-steer.y, -1.0, 1.0) * 0.03)
		if is_instance_valid(_vr_camera):
			var hmd_fwd := -_vr_camera.basis.z
			_aim_angles.x = clampf(atan2(-hmd_fwd.x, -hmd_fwd.z), -0.28, 0.28)
			_aim_angles.y = clampf(asin(clampf(hmd_fwd.y, -0.9, 0.9)), -0.20, 0.20)
	else:
		# Desktop KB/M + Gamepad controls
		var mx := Input.get_axis("move_left", "move_right")
		var my := Input.get_axis("move_back", "move_forward")
		steer = Vector2(mx, my)
		var rx := Input.get_axis("look_left", "look_right")
		var ry := Input.get_axis("look_down", "look_up")
		if absf(rx) > 0.05 or absf(ry) > 0.05:
			_aim_angles.x = clampf(_aim_angles.x - rx * delta * 1.45, -0.26, 0.26)
			_aim_angles.y = clampf(_aim_angles.y + ry * delta * 1.15, -0.18, 0.18)
		else:
			_aim_angles = _aim_angles.lerp(Vector2.ZERO, delta * 1.4)

		if Input.is_action_pressed("jedi_light_attack") or Input.is_action_pressed("trooper_shoot") \
			or Input.is_action_pressed("jedi_jump") or Input.is_action_pressed("jedi_force_push") \
			or Input.is_mouse_button_pressed(MOUSE_BUTTON_LEFT):
			want_fire = true

	steer = Vector2(clampf(steer.x, -1.0, 1.0), clampf(steer.y, -1.0, 1.0))

	# During terminal dive (t >= 33 s), funnel player gently toward dead-center of the Mag-Con hangar bay
	var dive_funnel := clampf((_elapsed - 33.0) / 5.5, 0.0, 1.0)
	var target_vel := Vector2(steer.x * 16.5, steer.y * 10.5) * (1.0 - dive_funnel * 0.72)
	_dodge_vel = _dodge_vel.lerp(target_vel, clampf(delta * 6.5, 0.0, 1.0))
	_dodge_offset += _dodge_vel * delta
	if dive_funnel > 0.0:
		_dodge_offset = _dodge_offset.lerp(Vector2.ZERO, clampf(delta * (1.8 + dive_funnel * 4.5), 0.0, 1.0))
	_dodge_offset.x = clampf(_dodge_offset.x, -CORRIDOR_HALF_X, CORRIDOR_HALF_X)
	_dodge_offset.y = clampf(_dodge_offset.y, -CORRIDOR_HALF_Y, CORRIDOR_HALF_Y)

	var target_roll := clampf(-_dodge_vel.x * 0.030, -0.48, 0.48)
	var target_pitch := clampf(_dodge_vel.y * 0.022, -0.28, 0.28)
	_bank_roll = lerpf(_bank_roll, target_roll, clampf(delta * 7.0, 0.0, 1.0))
	_pitch_tilt = lerpf(_pitch_tilt, target_pitch, clampf(delta * 6.5, 0.0, 1.0))

	if want_fire and _fire_cd <= 0.0:
		fire_twin_lasers()


# ==============================================================================
# SCRIPTED 40-SECOND ORBITAL FLIGHT TIMELINE & SPLINE
# ==============================================================================

func _evaluate_flight_spline(t_sec: float) -> Vector3:
	var u := clampf(t_sec / FLIGHT_DURATION_SEC, 0.0, 1.0)
	var z := lerpf(FLIGHT_START_Z, FLIGHT_END_Z, u)
	# Sweeping climb out of Coruscant dusk clouds (Y=0 -> Y=42 -> dive cleanly to Y=20 at Venator Hangar)
	var climb_arc := sin(u * PI) * 28.0
	var base_y := lerpf(0.0, 20.0, smoothstep(0.0, 1.0, u)) + climb_arc * (1.0 - smoothstep(0.76, 1.0, u))
	var weave_x := sin(u * TAU * 1.15) * 14.0 * (1.0 - smoothstep(0.78, 0.96, u))
	return Vector3(weave_x, base_y, z)


func _step_flight_timeline(delta: float) -> void:
	_elapsed = minf(FLIGHT_DURATION_SEC, _elapsed + delta)
	_evaluate_timeline_beats()


func _evaluate_timeline_beats() -> void:
	if _elapsed < 6.0:
		_flight_phase = "coruscant_ascent"
	elif _elapsed < 33.0:
		_flight_phase = "orbital_dogfight"
	elif _elapsed < FLIGHT_DURATION_SEC:
		_flight_phase = "terminal_hangar_dive"
	else:
		_flight_phase = "magcon_breach_complete"

	# Beat 1 (t = 2 s): Huyang cockpit intercom
	if not _huyang_line_played and _elapsed >= 2.0:
		_huyang_line_played = true
		_play_voice_stem("camp_huyang_venator")
		_show_subtitle("PROFESSOR HUYANG: Our Eta-2 has no hyperdrive. Dive straight through the Venator hangar shield — we will commandeer an ARC-170!", 7.2)
		flight_beat_triggered.emit("huyang_intercom")

	# Beat 2 (t = 6..32 s): 3 live pursuing enemy starfighter patrol interceptors
	while _enemies_spawned_idx < ENEMY_SPAWN_TIMES.size() and _elapsed >= float(ENEMY_SPAWN_TIMES[_enemies_spawned_idx]) and _elapsed < 33.0:
		_spawn_enemy_interceptor(_enemies_spawned_idx)
		_enemies_spawned_idx += 1

	# Beat 3 (t = 33..40 s): Terminal Dive into glowing cyan Venator Mag-Con Hangar Shield Portal
	if not _terminal_dive_triggered and _elapsed >= 33.0:
		_terminal_dive_triggered = true
		_show_subtitle("PROFESSOR HUYANG: Mag-Con shield straight ahead — brace for emergency deck landing!", 5.0)
		flight_beat_triggered.emit("terminal_dive")

	# White/cyan Mag-Con breach flash building across t = 38.4 .. 40.0 s
	if is_instance_valid(_portal_flash_rect):
		var flash_a := clampf((_elapsed - 38.4) / 1.4, 0.0, 1.0)
		_portal_flash_rect.color = Color(0.76, 0.95, 1.0, flash_a)

	# Completion at t >= 40.0 s
	if not _flight_completed and _elapsed >= FLIGHT_DURATION_SEC:
		_flight_completed = true
		flight_beat_triggered.emit("flight_completed")
		flight_completed.emit()


func _update_rig_transform(delta: float, snap: bool) -> void:
	var spline_pos := _evaluate_flight_spline(_elapsed)
	var ahead_pos := _evaluate_flight_spline(minf(FLIGHT_DURATION_SEC, _elapsed + 0.65))
	var fwd := (ahead_pos - spline_pos)
	if fwd.length_squared() < 0.0001:
		fwd = Vector3.FORWARD
	else:
		fwd = fwd.normalized()

	var target_pos := spline_pos + Vector3(_dodge_offset.x, _dodge_offset.y, 0.0)
	var look_basis := Basis.looking_at(fwd, Vector3.UP)
	var bank_basis := look_basis * Basis(Vector3.FORWARD, _bank_roll) * Basis(Vector3.RIGHT, _pitch_tilt)

	if snap or delta <= 0.0:
		_interceptor_rig.global_position = target_pos
		_interceptor_rig.global_basis = bank_basis
	else:
		_interceptor_rig.global_position = _interceptor_rig.global_position.lerp(target_pos, clampf(delta * 14.0, 0.0, 1.0))
		_interceptor_rig.global_basis = _interceptor_rig.global_basis.orthonormalized().slerp(bank_basis.orthonormalized(), clampf(delta * 10.0, 0.0, 1.0))

	# Subtle head-roll inertia + cockpit micro-shake for Desktop camera
	if not _vr_rig_active and is_instance_valid(_pilot_camera):
		var shake_v := Vector3(
			_rng.randf_range(-1.0, 1.0),
			_rng.randf_range(-1.0, 1.0),
			0.0
		) * (_cam_shake * 0.018)
		_pilot_camera.position = shake_v
		_pilot_camera.rotation = Vector3(_aim_angles.y * 0.45, _aim_angles.x * 0.45, -_bank_roll * 0.22)


# ==============================================================================
# TWIN ETA-2 LASER CANNONS, ENEMY INTERCEPTORS, TURBOLASERS & FLAK
# ==============================================================================

func fire_twin_lasers() -> bool:
	if _flight_completed:
		return false
	_fire_cd = LASER_COOLDOWN_SEC
	_lasers_fired += 1
	_cam_shake = minf(1.0, _cam_shake + 0.22)

	var aim_dir_local := (Basis(Vector3.UP, _aim_angles.x) * Basis(Vector3.RIGHT, _aim_angles.y) * Vector3.FORWARD).normalized()
	var aim_dir_world := (_interceptor_rig.global_basis * aim_dir_local).normalized()
	var target_point := _interceptor_rig.global_position + aim_dir_world * 120.0

	# Gentle magnetic lead onto nearest enemy interceptor within targeting cone
	var best_enemy_idx := _find_locked_enemy_index(aim_dir_world)
	if best_enemy_idx >= 0:
		var enode := _enemies[best_enemy_idx]["node"] as Node3D
		if is_instance_valid(enode):
			target_point = enode.global_position

	for barrel_local in [LASER_BARREL_LEFT, LASER_BARREL_RIGHT]:
		var spawn_world := _interceptor_rig.to_global(barrel_local)
		var bolt_dir := (target_point - spawn_world).normalized()
		_spawn_laser_bolt(spawn_world, bolt_dir, Color(0.24, 1.0, 0.36), true)

	if DisplayServer.get_name() != "headless":
		var sfx := _load_campaign_audio("camp_eta2_laser", false)
		if sfx != null and is_instance_valid(_sfx_player):
			_sfx_player.stream = sfx
			_sfx_player.pitch_scale = _rng.randf_range(0.95, 1.06)
			_sfx_player.play()
	if _vr_rig_active and XRManager != null:
		XRManager.trigger_haptic("left", 0.30, 0.045, 165.0)
		XRManager.trigger_haptic("right", 0.30, 0.045, 165.0)
	return true


func _spawn_laser_bolt(origin: Vector3, dir: Vector3, col: Color, is_player_bolt: bool) -> void:
	var mi := MeshInstance3D.new()
	var cyl := CylinderMesh.new()
	cyl.top_radius = 0.08 if is_player_bolt else 0.14
	cyl.bottom_radius = 0.08 if is_player_bolt else 0.14
	cyl.height = 5.4 if is_player_bolt else 6.8
	cyl.radial_segments = 12
	mi.mesh = cyl
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = col
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_space_root.add_child(mi)
	mi.global_position = origin
	var b := Basis.looking_at(dir, Vector3.UP)
	mi.global_basis = b * Basis(Vector3.RIGHT, PI * 0.5)

	var rec := {
		"node": mi,
		"pos": origin,
		"dir": dir,
		"speed": LASER_BOLT_SPEED if is_player_bolt else 125.0,
		"ttl": 1.35 if is_player_bolt else 2.2,
	}
	if is_player_bolt:
		_player_bolts.append(rec)
	else:
		_enemy_bolts.append(rec)


func _spawn_enemy_interceptor(idx: int) -> void:
	var root := Node3D.new()
	root.name = "EnemyPatrolInterceptor_%d" % (idx + 1)

	# Multi-layered sculpted Separatist Droid Tri-Fighter / Vulture silhouette (beveled struts, core sphere, glowing crimson photoreceptor)
	var hull_mat := StandardMaterial3D.new()
	hull_mat.albedo_color = Color(0.18, 0.21, 0.28)
	hull_mat.metallic = 0.84
	hull_mat.roughness = 0.30

	var accent_mat := StandardMaterial3D.new()
	accent_mat.albedo_color = Color(0.14, 0.34, 0.58)
	accent_mat.metallic = 0.65
	accent_mat.roughness = 0.38

	var eye_mat := StandardMaterial3D.new()
	eye_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	eye_mat.albedo_color = Color(1.0, 0.16, 0.12)

	var core := MeshInstance3D.new()
	var sph := SphereMesh.new()
	sph.radius = 0.95
	sph.height = 1.9
	sph.radial_segments = 24
	sph.rings = 16
	core.mesh = sph
	core.material_override = hull_mat
	root.add_child(core)

	# 3 beveled Tri-Fighter wing booms spaced 120 deg apart
	for k in 3:
		var ang := deg_to_rad(float(k) * 120.0 + 30.0)
		var arm := Node3D.new()
		arm.rotation.z = ang
		root.add_child(arm)
		var wing := MeshInstance3D.new()
		var wb := BoxMesh.new()
		wb.size = Vector3(0.32, 2.6, 4.4)
		wing.mesh = wb
		wing.position = Vector3(0.0, 1.55, 0.25)
		wing.material_override = accent_mat if k == 0 else hull_mat
		arm.add_child(wing)
		var fin := MeshInstance3D.new()
		var fb := CylinderMesh.new()
		fb.top_radius = 0.10
		fb.bottom_radius = 0.22
		fb.height = 3.2
		fb.radial_segments = 24
		fin.mesh = fb
		fin.rotation_degrees.x = 90.0
		fin.position = Vector3(0.0, 2.45, -0.5)
		fin.material_override = hull_mat
		arm.add_child(fin)

	# Glowing crimson photoreceptor eye & twin ion engines
	var eye := MeshInstance3D.new()
	var es := SphereMesh.new()
	es.radius = 0.34
	es.height = 0.68
	es.radial_segments = 24
	es.rings = 12
	eye.mesh = es
	eye.position = Vector3(0.0, 0.0, 0.85)
	eye.material_override = eye_mat
	root.add_child(eye)

	_space_root.add_child(root)
	var start_pos := _interceptor_rig.global_position + Vector3(_rng.randf_range(-16.0, 16.0), _rng.randf_range(-6.0, 8.0), -85.0)
	root.global_position = start_pos

	_enemies.append({
		"node": root,
		"alive": true,
		"hp": 2.0,
		"phase": float(idx) * 2.1,
		"lead_dist": 34.0 + float(idx) * 11.0,
		"fire_cd": 1.6 + float(idx) * 0.5,
		"peel_off": false,
	})


func _find_locked_enemy_index(aim_dir: Vector3) -> int:
	var best_idx := -1
	var best_dot := 0.94
	var origin := _interceptor_rig.global_position
	for i in _enemies.size():
		var e: Dictionary = _enemies[i]
		if not bool(e["alive"]):
			continue
		var en := e["node"] as Node3D
		if not is_instance_valid(en):
			continue
		var to_e := en.global_position - origin
		var d := to_e.length()
		if d < 5.0 or d > 150.0:
			continue
		var dot_v := to_e.normalized().dot(aim_dir)
		if dot_v > best_dot:
			best_dot = dot_v
			best_idx = i
	return best_idx


func _update_enemy_interceptors(delta: float) -> void:
	var rig_pos := _interceptor_rig.global_position
	for i in _enemies.size():
		var e: Dictionary = _enemies[i]
		if not bool(e["alive"]):
			continue
		var en := e["node"] as Node3D
		if not is_instance_valid(en):
			e["alive"] = false
			continue
		e["phase"] = float(e["phase"]) + delta * 1.45
		var ph := float(e["phase"])

		if _elapsed >= 32.5:
			# Peel off dramatically as we enter the Venator Mag-Con shield lane
			var peel_dir := Vector3(1.0 if (i % 2 == 0) else -1.0, 0.55, -0.4).normalized()
			en.global_position += peel_dir * 42.0 * delta
			en.rotation.z += delta * 2.5
			continue

		var target_pos := Vector3(
			rig_pos.x + sin(ph) * 11.5,
			rig_pos.y + cos(ph * 1.3) * 5.2,
			rig_pos.z - float(e["lead_dist"])
		)
		en.global_position = en.global_position.lerp(target_pos, clampf(delta * 3.4, 0.0, 1.0))
		en.look_at(rig_pos + Vector3(0.0, 0.0, -140.0), Vector3.UP)
		en.rotation.z = sin(ph) * 0.65

		e["fire_cd"] = float(e["fire_cd"]) - delta
		if float(e["fire_cd"]) <= 0.0:
			e["fire_cd"] = _rng.randf_range(2.2, 3.4)
			var to_player := (rig_pos + Vector3(_rng.randf_range(-2.2, 2.2), _rng.randf_range(-1.4, 1.4), 0.0) - en.global_position).normalized()
			_spawn_laser_bolt(en.global_position, to_player, Color(1.0, 0.18, 0.14), false)


func _destroy_enemy_interceptor(idx: int) -> void:
	var e: Dictionary = _enemies[idx]
	if not bool(e["alive"]):
		return
	e["alive"] = false
	var en := e["node"] as Node3D
	var pos := en.global_position if is_instance_valid(en) else _interceptor_rig.global_position + Vector3(0, 0, -35)
	if is_instance_valid(en):
		en.queue_free()
	_enemies_destroyed += 1
	_spawn_space_explosion(pos, 4.6)
	if DisplayServer.get_name() != "headless":
		if VfxManager != null:
			VfxManager.spawn_spark_burst(pos, Color(1.0, 0.64, 0.22), 20)
		var exp_s := AudioManager.get_stream("thermal_detonator_explode") if AudioManager != null else null
		if exp_s != null and is_instance_valid(_explosion_player):
			_explosion_player.stream = exp_s
			_explosion_player.pitch_scale = _rng.randf_range(0.88, 1.12)
			_explosion_player.play()
	if _vr_rig_active and XRManager != null:
		XRManager.trigger_haptic("both", 0.55, 0.12, 110.0)
	enemy_interceptor_destroyed.emit(_enemies_destroyed)


func _spawn_space_explosion(pos: Vector3, max_radius: float) -> void:
	var mi := MeshInstance3D.new()
	var sph := SphereMesh.new()
	sph.radius = 1.0
	sph.height = 2.0
	sph.radial_segments = 24
	sph.rings = 14
	mi.mesh = sph
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.albedo_color = Color(1.0, 0.58, 0.18, 0.92)
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_space_root.add_child(mi)
	mi.global_position = pos
	_explosions.append({
		"node": mi,
		"mat": mat,
		"t": 0.0,
		"dur": 0.65,
		"max_r": max_radius,
	})


func _update_turbolasers_and_flak(delta: float) -> void:
	if _elapsed >= 5.0 and _elapsed <= 34.0:
		_turbolaser_timer -= delta
		if _turbolaser_timer <= 0.0:
			_turbolaser_timer = _rng.randf_range(0.28, 0.58)
			_spawn_capital_turbolaser()

		_flak_timer -= delta
		if _flak_timer <= 0.0:
			_flak_timer = _rng.randf_range(1.1, 2.0)
			_spawn_flak_burst()

	# Tick crisscrossing capital-ship turbolasers
	var keep_tl: Array[Dictionary] = []
	for tl in _turbolasers:
		var mi := tl["node"] as Node3D
		tl["ttl"] = float(tl["ttl"]) - delta
		if float(tl["ttl"]) <= 0.0 or not is_instance_valid(mi):
			if is_instance_valid(mi):
				mi.queue_free()
			continue
		mi.global_position += (tl["vel"] as Vector3) * delta
		keep_tl.append(tl)
	_turbolasers = keep_tl

	# Tick glowing orange flak bursts
	var keep_flak: Array[Dictionary] = []
	var rig_pos := _interceptor_rig.global_position
	for fl in _flak_bursts:
		var mi := fl["node"] as MeshInstance3D
		var mat := fl["mat"] as StandardMaterial3D
		fl["t"] = float(fl["t"]) + delta
		var u := float(fl["t"]) / float(fl["dur"])
		if u >= 1.0 or not is_instance_valid(mi):
			if is_instance_valid(mi):
				mi.queue_free()
			continue
		var s := lerpf(0.8, float(fl["radius"]), smoothstep(0.0, 0.35, u))
		mi.scale = Vector3.ONE * s
		if mat != null:
			mat.albedo_color.a = (1.0 - u) * 0.85
		if not bool(fl["hit_checked"]) and u > 0.15 and mi.global_position.distance_to(rig_pos) < float(fl["radius"]) * 0.85:
			fl["hit_checked"] = true
			_apply_cockpit_shield_hit(12.0)
		keep_flak.append(fl)
	_flak_bursts = keep_flak


func _spawn_capital_turbolaser() -> void:
	var rig_pos := _interceptor_rig.global_position
	var from_left := _rng.randf() < 0.5
	var z_mid := rig_pos.z - _rng.randf_range(35.0, 140.0)
	var start_p := Vector3(-115.0 if from_left else 115.0, rig_pos.y + _rng.randf_range(-24.0, 28.0), z_mid + _rng.randf_range(-30.0, 30.0))
	var end_p := Vector3(115.0 if from_left else -115.0, rig_pos.y + _rng.randf_range(-20.0, 24.0), z_mid + _rng.randf_range(-40.0, 40.0))
	var dir := (end_p - start_p).normalized()
	var is_republic_green := not from_left

	var mi := MeshInstance3D.new()
	var cyl := CylinderMesh.new()
	cyl.top_radius = 0.24
	cyl.bottom_radius = 0.24
	cyl.height = 24.0
	cyl.radial_segments = 10
	mi.mesh = cyl
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = Color(0.24, 1.0, 0.36) if is_republic_green else Color(1.0, 0.20, 0.14)
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_space_root.add_child(mi)
	mi.global_position = start_p
	mi.global_basis = Basis.looking_at(dir, Vector3.UP) * Basis(Vector3.RIGHT, PI * 0.5)

	_turbolasers.append({
		"node": mi,
		"vel": dir * 195.0,
		"ttl": 1.45,
	})


func _spawn_flak_burst() -> void:
	var rig_pos := _interceptor_rig.global_position
	var pos := rig_pos + Vector3(_rng.randf_range(-16.0, 16.0), _rng.randf_range(-9.0, 9.0), -_rng.randf_range(38.0, 75.0))
	var mi := MeshInstance3D.new()
	var sph := SphereMesh.new()
	sph.radius = 1.0
	sph.height = 2.0
	sph.radial_segments = 24
	sph.rings = 12
	mi.mesh = sph
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.albedo_color = Color(1.0, 0.46, 0.12, 0.85)
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_space_root.add_child(mi)
	mi.global_position = pos

	_flak_bursts.append({
		"node": mi,
		"mat": mat,
		"t": 0.0,
		"dur": 1.1,
		"radius": _rng.randf_range(3.6, 5.4),
		"hit_checked": false,
	})


func _update_projectiles_and_explosions(delta: float) -> void:
	# Player green Eta-2 laser bolts
	var keep_pb: Array[Dictionary] = []
	for pb in _player_bolts:
		var mi := pb["node"] as Node3D
		pb["ttl"] = float(pb["ttl"]) - delta
		if float(pb["ttl"]) <= 0.0 or not is_instance_valid(mi):
			if is_instance_valid(mi):
				mi.queue_free()
			continue
		var prev_p: Vector3 = pb["pos"]
		var next_p: Vector3 = prev_p + (pb["dir"] as Vector3) * float(pb["speed"]) * delta
		pb["pos"] = next_p
		mi.global_position = next_p

		var hit_enemy := false
		for e_idx in _enemies.size():
			var e: Dictionary = _enemies[e_idx]
			if not bool(e["alive"]):
				continue
			var en := e["node"] as Node3D
			if not is_instance_valid(en):
				continue
			var seg_dist := _point_to_segment_distance(en.global_position, prev_p, next_p)
			if seg_dist <= LASER_HIT_CONE_RADIUS:
				e["hp"] = float(e["hp"]) - 1.0
				hit_enemy = true
				if float(e["hp"]) <= 0.0:
					_destroy_enemy_interceptor(e_idx)
				elif DisplayServer.get_name() != "headless" and VfxManager != null:
					VfxManager.spawn_spark_burst(en.global_position, Color(0.4, 1.0, 0.5), 10)
				break
		if hit_enemy:
			mi.queue_free()
			continue
		keep_pb.append(pb)
	_player_bolts = keep_pb

	# Enemy crimson bolts
	var keep_eb: Array[Dictionary] = []
	var rig_pos := _interceptor_rig.global_position
	for eb in _enemy_bolts:
		var mi := eb["node"] as Node3D
		eb["ttl"] = float(eb["ttl"]) - delta
		if float(eb["ttl"]) <= 0.0 or not is_instance_valid(mi):
			if is_instance_valid(mi):
				mi.queue_free()
			continue
		var prev_p: Vector3 = eb["pos"]
		var next_p: Vector3 = prev_p + (eb["dir"] as Vector3) * float(eb["speed"]) * delta
		eb["pos"] = next_p
		mi.global_position = next_p
		if _point_to_segment_distance(rig_pos, prev_p, next_p) <= 2.2:
			_apply_cockpit_shield_hit(10.0)
			mi.queue_free()
			continue
		keep_eb.append(eb)
	_enemy_bolts = keep_eb

	# Plasma explosions
	var keep_exp: Array[Dictionary] = []
	for ex in _explosions:
		var mi := ex["node"] as MeshInstance3D
		var mat := ex["mat"] as StandardMaterial3D
		ex["t"] = float(ex["t"]) + delta
		var u := float(ex["t"]) / float(ex["dur"])
		if u >= 1.0 or not is_instance_valid(mi):
			if is_instance_valid(mi):
				mi.queue_free()
			continue
		mi.scale = Vector3.ONE * lerpf(0.6, float(ex["max_r"]), u)
		if mat != null:
			mat.albedo_color.a = (1.0 - u) * 0.92
		keep_exp.append(ex)
	_explosions = keep_exp


func _apply_cockpit_shield_hit(damage: float) -> void:
	# Fair regenerating deflector shield floor so the scripted orbital flight stays intense & completable
	_shield_hp = maxf(18.0, _shield_hp - damage)
	_shield_regen_timer = SHIELD_REGEN_DELAY
	_damage_flash_alpha = 0.42
	_cam_shake = minf(1.0, _cam_shake + 0.65)
	if _vr_rig_active and XRManager != null:
		XRManager.trigger_haptic("both", 0.68, 0.14, 95.0)
	if DisplayServer.get_name() != "headless" and AudioManager != null:
		AudioManager.play_2d("armor_impact_1", -5.0, 0.92)


func _update_wingmen(delta: float) -> void:
	for w in _wingmen:
		var n := w["node"] as Node3D
		if not is_instance_valid(n):
			continue
		w["phase"] = float(w["phase"]) + delta
		var ph := float(w["phase"])
		n.position.z += float(w["speed_z"]) * delta
		n.position.y = (w["base"] as Vector3).y + sin(ph * 1.4) * 3.5
		n.rotation.z = cos(ph * 1.4) * 0.25


func _update_diegetic_hud_combiner() -> void:
	if not is_instance_valid(_reticle_root):
		return
	_reticle_root.position = Vector3(
		clampf(-_aim_angles.x * 0.22, -0.075, 0.075),
		clampf(_aim_angles.y * 0.22 + 0.01, -0.035, 0.055),
		0.004
	)
	var aim_dir_local := (Basis(Vector3.UP, _aim_angles.x) * Basis(Vector3.RIGHT, _aim_angles.y) * Vector3.FORWARD).normalized()
	var aim_dir_world := (_interceptor_rig.global_basis * aim_dir_local).normalized()
	var locked := _find_locked_enemy_index(aim_dir_world) >= 0
	if is_instance_valid(_lock_diamond_mesh):
		_lock_diamond_mesh.visible = locked
	if _reticle_mat != null:
		_reticle_mat.albedo_color = Color(1.0, 0.34, 0.22, 0.96) if locked else Color(0.26, 0.96, 0.56, 0.92)

	if is_instance_valid(_shield_bar_mesh):
		var sh_ratio := clampf(_shield_hp / MAX_SHIELD_HP, 0.05, 1.0)
		_shield_bar_mesh.scale.x = sh_ratio
		if _shield_bar_mat != null:
			_shield_bar_mat.albedo_color = Color(1.0, 0.28, 0.20) if (_damage_flash_alpha > 0.08 or sh_ratio < 0.35) else Color(0.24, 0.88, 1.0)

	if is_instance_valid(_progress_bar_mesh):
		var prog := clampf(_elapsed / FLIGHT_DURATION_SEC, 0.04, 1.0)
		_progress_bar_mesh.scale.x = prog


static func _point_to_segment_distance(p: Vector3, a: Vector3, b: Vector3) -> float:
	var ab := b - a
	var len_sq := ab.length_squared()
	if len_sq < 0.00001:
		return p.distance_to(a)
	var t := clampf((p - a).dot(ab) / len_sq, 0.0, 1.0)
	return p.distance_to(a + ab * t)


func _transition_to_level4() -> void:
	if _transition_started:
		return
	_transition_started = true
	if is_instance_valid(_cockpit_loop_player):
		_cockpit_loop_player.stop()
	var cm := _load_campaign_manager_script()
	if cm != null:
		if cm.has_method("unlock_level"):
			cm.call("unlock_level", 4)
		if cm.has_method("transition_to_level") and get_tree() != null:
			if bool(cm.call("transition_to_level", get_tree(), 4)):
				return
	if SceneTransition != null and SceneTransition.has_method("transition_to_scene"):
		SceneTransition.transition_to_scene(
			LEVEL4_SCENE_PATH,
			"IV. VENATOR BREAKOUT",
			"Emergency landing inside Main Starfighter Hangar..."
		)
	elif get_tree() != null:
		get_tree().change_scene_to_file(LEVEL4_SCENE_PATH)


# ==============================================================================
# PUBLIC TESTABLE API (SUITE [59])
# ==============================================================================

func get_flight_status() -> Dictionary:
	var alive_enemies := 0
	for e in _enemies:
		if bool(e.get("alive", false)):
			alive_enemies += 1
	return {
		"elapsed": _elapsed,
		"duration": FLIGHT_DURATION_SEC,
		"progress": clampf(_elapsed / FLIGHT_DURATION_SEC, 0.0, 1.0),
		"phase": _flight_phase,
		"rig_position": _interceptor_rig.global_position if is_instance_valid(_interceptor_rig) else Vector3.ZERO,
		"shield_hp": _shield_hp,
		"max_shield_hp": MAX_SHIELD_HP,
		"lasers_fired": _lasers_fired,
		"active_enemies": alive_enemies,
		"enemies_destroyed": _enemies_destroyed,
		"huyang_line_played": _huyang_line_played,
		"terminal_dive": _terminal_dive_triggered,
		"completed": _flight_completed,
		"vr_active": _vr_rig_active,
	}


func advance_flight_progress(t_sec: float) -> void:
	var target := clampf(t_sec, 0.0, FLIGHT_DURATION_SEC)
	# Step incrementally in <= 2.0 s slices so every scripted beat fires cleanly in order
	while _elapsed < target:
		var step := minf(2.0, target - _elapsed)
		_elapsed += step
		_evaluate_timeline_beats()
		_update_rig_transform(0.0, true)
	if is_equal_approx(target, 0.0):
		_elapsed = 0.0
		_evaluate_timeline_beats()
		_update_rig_transform(0.0, true)
	_update_diegetic_hud_combiner()
