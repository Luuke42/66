class_name CampaignLevelBase
extends Node3D
## Shared foundation for all 5 Single-Player Padawan Campaign Chapters (Order 66 v3.0.0).
##
## Provides:
## - `play_campaign_audio(...)` with `AudioManager` + direct `res://assets/audio/*.wav` fallback
##   and sleek cinema dialogue subtitles (Desktop CanvasLayer + diegetic VR gaze-ribbon, ZERO trick/combo overlays!)
## - `set_objective(...)` unobtrusive mission objective pill (Desktop top-left / VR left-gauntlet pulse)
## - `show_campaign_message(...)` brief chapter / milestone banner
## - `spawn_campaign_npc(...)` instantiating 69-bone canonical rig GLBs (`huyang.glb`, `mace_windu.glb`,
##   `mace_windu_one_arm.glb`, `darth_jar_jar.glb`) with retargeted `jedi_anim_lib.glb` animations
## - `attach_npc_saber(...)` & `play_npc_anim(...)` helpers for living companions and bosses
## - `setup_player_and_vr(...)` spawning `jedi.tscn` with forged saber profile, auto-mounting
##   `VRPlayerRig` when `XRManager.is_vr_active()`, mounting `PauseMenu`, and configuring AgX lighting
## - `advance_to_next_level()` unlocking `level_index + 1` and transitioning via `CampaignManager`

signal player_changed(new_player: Node3D)
signal objective_changed(new_objective: String)
signal dialogue_started(wav_stem: String, speaker: String, subtitle: String)
signal dialogue_finished(wav_stem: String)
signal level_completed(level_idx: int)

const JEDI_SCENE_PATH := "res://scenes/characters/jedi.tscn"
const PAUSE_MENU_SCENE_PATH := "res://scenes/ui/pause_menu.tscn"
const JEDI_ANIM_LIB_PATH := "res://assets/animations/jedi_anim_lib.glb"
const CINZEL_FONT_PATH := "res://assets/fonts/Cinzel-Variable.ttf"
const VR_RIG_SCRIPT_PATH := "res://scripts/vr/vr_player_rig.gd"

const COL_GOLD := Color(0.95, 0.80, 0.44, 1.0)
const COL_CYAN := Color(0.42, 0.86, 1.0, 1.0)
const COL_PANEL_BG := Color(0.024, 0.032, 0.054, 0.78)
const COL_TEXT := Color(0.96, 0.97, 0.99, 1.0)

@export var level_index: int = 1
var objective_text: String = ""
var player_node: CharacterBody3D = null
var vr_rig: Node3D = null
var pause_menu: Node = null
var hud_node: Node = null

var _campaign_ui_layer: CanvasLayer = null
var _subtitle_panel: PanelContainer = null
var _subtitle_speaker_lbl: Label = null
var _subtitle_body_lbl: Label = null
var _subtitle_timer: float = 0.0
var _subtitle_active: bool = false

var _objective_panel: PanelContainer = null
var _objective_lbl: Label = null

var _message_panel: PanelContainer = null
var _message_lbl: Label = null
var _message_timer: float = 0.0

var _vr_subtitle_root: Node3D = null
var _vr_subtitle_lbl: Label3D = null
var _vr_subtitle_speaker_lbl: Label3D = null
var _vr_objective_root: Node3D = null
var _vr_objective_lbl: Label3D = null
var _vr_objective_pulse_timer: float = 0.0

var _active_audio_players: Array[Node] = []
var _actors_container: Node3D = null
var _world_env_node: WorldEnvironment = null
var _sun_light_node: DirectionalLight3D = null
var _capture_mouse_on_desktop: bool = true
var _cinzel_font: Font = null

static var _campaign_audio_cache: Dictionary = {}
static var _jedi_anim_cache: Dictionary = {}
static var _jedi_anim_cache_loaded: bool = false


func _ready() -> void:
	add_to_group("campaign_level")
	add_to_group("temple_level")
	GameConfig.game_mode = "campaign"
	GameConfig.preferred_team = "jedi"
	if MatchManager != null:
		MatchManager.match_active = false
		MatchManager.winner = ""
	if ResourceLoader.exists(CINZEL_FONT_PATH):
		_cinzel_font = load(CINZEL_FONT_PATH) as Font
	_ensure_campaign_ui()
	if XRManager != null and not XRManager.vr_state_changed.is_connected(_on_campaign_vr_state_changed):
		XRManager.vr_state_changed.connect(_on_campaign_vr_state_changed)


func _exit_tree() -> void:
	if XRManager != null and XRManager.vr_state_changed.is_connected(_on_campaign_vr_state_changed):
		XRManager.vr_state_changed.disconnect(_on_campaign_vr_state_changed)
	if vr_rig != null and is_instance_valid(vr_rig):
		if vr_rig.has_method("unbind"):
			vr_rig.call("unbind")
		vr_rig.queue_free()
		vr_rig = null


func _process(delta: float) -> void:
	_tick_campaign_ui(delta)


# ==============================================================================
# PUBLIC CAMPAIGN API
# ==============================================================================

func is_vr_active() -> bool:
	return XRManager != null and XRManager.is_vr_active()


func get_player_node() -> Node3D:
	return player_node if is_instance_valid(player_node) else null


func refresh_player_jedi_appearance() -> void:
	if not is_instance_valid(player_node):
		return
	var prof := CampaignManager.build_jedi_profile_with_forged_saber()
	if player_node.has_method("apply_profile"):
		player_node.call("apply_profile", prof)
	else:
		_apply_jedi_profile_fallback(player_node, prof)


## Plays a campaign WAV (voice line or SFX) via AudioManager or direct res://assets/audio/<stem>.wav fallback.
## Displays a sleek minimal cinema subtitle ONLY while `subtitle` is non-empty (auto-fades cleanly).
func play_campaign_audio(
	wav_stem: String,
	speaker_label: String = "",
	subtitle: String = "",
	world_pos: Vector3 = Vector3.ZERO,
	is_3d: bool = false
) -> AudioStreamPlayer:
	var stem := wav_stem.strip_edges()
	var stream := _load_campaign_audio_stream(stem)
	var is_voice := (not speaker_label.is_empty()) or (not subtitle.is_empty())
	var target_bus := _pick_audio_bus(is_voice)

	var player_2d := AudioStreamPlayer.new()
	player_2d.name = "CampAudio_%s" % (stem if not stem.is_empty() else "line")
	player_2d.bus = target_bus
	if stream != null:
		player_2d.stream = stream
	add_child(player_2d)
	_active_audio_players.append(player_2d)

	var duration_sec := 0.0
	if stream != null:
		duration_sec = stream.get_length()
	if duration_sec <= 0.05 and not subtitle.is_empty():
		duration_sec = clampf(float(subtitle.length()) * 0.058, 2.6, 8.0)
	elif duration_sec <= 0.05:
		duration_sec = 1.5

	var self_id := get_instance_id()
	var p2_id := player_2d.get_instance_id()
	var player_3d: AudioStreamPlayer3D = null
	if is_3d and stream != null and DisplayServer.get_name() != "headless":
		player_3d = AudioStreamPlayer3D.new()
		player_3d.name = "CampAudio3D_%s" % stem
		player_3d.stream = stream
		player_3d.bus = target_bus
		player_3d.unit_size = 6.0
		player_3d.max_distance = 45.0
		add_child(player_3d)
		player_3d.global_position = world_pos
		player_3d.play()
		player_2d.volume_db = -80.0
		var p3_id := player_3d.get_instance_id()
		player_3d.finished.connect(func():
			var n3 := instance_from_id(p3_id) as Node
			if is_instance_valid(n3):
				n3.queue_free()
		)
		player_2d.tree_exiting.connect(func():
			var n3 := instance_from_id(p3_id) as AudioStreamPlayer3D
			if is_instance_valid(n3):
				n3.stop()
				n3.queue_free()
		)

	if not subtitle.is_empty():
		_show_subtitle(speaker_label, subtitle, duration_sec + 0.45)
		dialogue_started.emit(stem, speaker_label, subtitle)

	if stream != null and DisplayServer.get_name() != "headless":
		player_2d.play()
		player_2d.finished.connect(func():
			var owner_n := instance_from_id(self_id) as CampaignLevelBase
			var n2 := instance_from_id(p2_id) as Node
			if is_instance_valid(owner_n):
				owner_n.dialogue_finished.emit(stem)
				if n2 != null:
					owner_n._active_audio_players.erase(n2)
			if is_instance_valid(n2):
				n2.queue_free()
		)
	else:
		# Headless or missing audio file fallback: keep player node valid & auto-clean after short tick
		if is_inside_tree():
			var cleanup_t := 0.25 if DisplayServer.get_name() == "headless" else duration_sec
			get_tree().create_timer(cleanup_t).timeout.connect(func():
				var owner_n := instance_from_id(self_id) as CampaignLevelBase
				var n2 := instance_from_id(p2_id) as Node
				if is_instance_valid(owner_n):
					owner_n.dialogue_finished.emit(stem)
					if n2 != null:
						owner_n._active_audio_players.erase(n2)
				if is_instance_valid(n2):
					n2.queue_free()
			)

	return player_2d


func stop_all_campaign_audio() -> void:
	for p in _active_audio_players.duplicate():
		if is_instance_valid(p):
			if p.has_method("stop"):
				p.call("stop")
			(p as Node).queue_free()
	_active_audio_players.clear()
	_hide_subtitle()


func set_objective(text: String) -> void:
	objective_text = text.strip_edges()
	objective_changed.emit(objective_text)
	_ensure_campaign_ui()
	if is_instance_valid(_objective_lbl) and is_instance_valid(_objective_panel):
		_objective_lbl.text = objective_text.to_upper()
		_objective_panel.visible = (not objective_text.is_empty()) and (not is_vr_active())
	if is_instance_valid(_vr_objective_lbl) and is_instance_valid(_vr_objective_root):
		_vr_objective_lbl.text = objective_text.to_upper()
		_vr_objective_root.visible = (not objective_text.is_empty()) and is_vr_active()
		_vr_objective_pulse_timer = 6.5


func show_campaign_message(text: String, duration: float = 3.0) -> void:
	var msg := text.strip_edges()
	if msg.is_empty():
		return
	_ensure_campaign_ui()
	if is_instance_valid(_message_lbl) and is_instance_valid(_message_panel):
		_message_lbl.text = msg
		_message_panel.visible = not is_vr_active()
		_message_panel.modulate.a = 1.0
		_message_timer = maxf(0.8, duration)
	if is_vr_active() and is_instance_valid(_vr_subtitle_lbl) and not _subtitle_active:
		_show_subtitle("", msg, maxf(1.2, duration))


## Instantiates a rigged 69-bone canonical campaign NPC (`huyang.glb`, `mace_windu.glb`,
## `mace_windu_one_arm.glb`, `darth_jar_jar.glb`) and binds retargeted `jedi_anim_lib.glb` animations.
func spawn_campaign_npc(glb_path: String, display_name: String, pos: Vector3, yaw: float) -> Node3D:
	var parent_root := _ensure_actors_container()
	var npc := Node3D.new()
	var safe_name := display_name.replace(" ", "_").replace(".", "").replace("-", "_")
	npc.name = safe_name if not safe_name.is_empty() else "CampaignNPC"
	npc.set_meta("display_name", display_name)
	npc.set_meta("glb_path", glb_path)
	npc.add_to_group("campaign_npc")
	parent_root.add_child(npc)
	npc.global_position = pos
	npc.rotation.y = yaw

	# Match Order 66 CharacterBase convention: VisualRoot rotated PI around Y so glTF +Z faces -Z forward!
	var vis_root := Node3D.new()
	vis_root.name = "VisualRoot"
	vis_root.rotation.y = PI
	npc.add_child(vis_root)

	if not glb_path.is_empty() and ResourceLoader.exists(glb_path):
		var packed := load(glb_path) as PackedScene
		if packed != null:
			var model := packed.instantiate() as Node3D
			if model != null:
				model.name = "CharacterModel"
				vis_root.add_child(model)
				var skel := _find_first_skeleton(model)
				if skel != null:
					npc.set_meta("skeleton", skel)
					var ap := _bind_jedi_animations_to_skeleton(vis_root, skel)
					if ap != null:
						npc.set_meta("anim_player", ap)
						play_npc_anim(npc, "jedi_idle_ready", 0.0, 1.0)
	return npc


func play_npc_anim(npc: Node3D, clip_name: String, blend: float = 0.2, speed: float = 1.0) -> bool:
	if not is_instance_valid(npc):
		return false
	var ap: AnimationPlayer = npc.get_meta("anim_player", null) as AnimationPlayer
	if ap == null or not is_instance_valid(ap):
		return false
	var target := clip_name
	if not ap.has_animation(target):
		for fallback in ["jedi_idle_ready", "jedi_idle", "jedi_walk", "jedi_defend_idle"]:
			if ap.has_animation(fallback):
				target = fallback
				break
	if not ap.has_animation(target):
		return false
	if ap.is_playing() and ap.current_animation == target and is_equal_approx(ap.speed_scale, speed):
		return true
	ap.speed_scale = speed
	ap.play(target, blend)
	return true


## Attaches a live Lightsaber to an NPC's RightHand bone using Order 66's exact grip transform.
func attach_npc_saber(
	npc: Node3D,
	blade_color_id: String = "purple",
	preset_profile: Dictionary = {},
	ignite: bool = true
) -> Lightsaber:
	if not is_instance_valid(npc):
		return null
	var skel: Skeleton3D = npc.get_meta("skeleton", null) as Skeleton3D
	var mount_parent: Node3D = npc.get_node_or_null("VisualRoot") as Node3D
	if mount_parent == null:
		mount_parent = npc

	var grip_xf := Transform3D(
		Basis(Vector3(0.0, -1.0, 0.0), Vector3(1.0, 0.0, 0.0), Vector3(0.0, 0.0, 1.0)),
		JediAppearance.RIGHT_GRIP_LOCAL_ORIGIN
	)
	if skel != null and is_instance_valid(skel) and skel.find_bone("RightHand") >= 0:
		var bone_att := skel.get_node_or_null("RightHandSaberAttachment") as BoneAttachment3D
		if bone_att == null:
			bone_att = BoneAttachment3D.new()
			bone_att.name = "RightHandSaberAttachment"
			bone_att.bone_name = "RightHand"
			skel.add_child(bone_att)
		mount_parent = bone_att
	else:
		grip_xf = Transform3D(Basis.IDENTITY, Vector3(-0.34, 1.08, 0.25))

	var saber := Lightsaber.new()
	saber.name = "NPCLightsaber"
	saber.start_ignited = false
	mount_parent.add_child(saber)
	saber.transform = grip_xf

	var prof := preset_profile.duplicate(true)
	if prof.is_empty():
		prof = GameConfig.sanitize_jedi_profile({"blade_color": blade_color_id})
	else:
		if not blade_color_id.is_empty():
			prof["blade_color"] = blade_color_id
		prof = GameConfig.sanitize_jedi_profile(prof)
	saber.apply_profile(prof)
	if ignite:
		saber.ignite(true)
	npc.set_meta("lightsaber", saber)
	return saber


## Spawns the player Jedi with forged lightsaber profile, mounts VRPlayerRig when VR active,
## mounts PauseMenu, and configures default AgX tone mapping if not already present.
func setup_player_and_vr(spawn_pos: Vector3, spawn_yaw: float, ignite_saber: bool = false) -> CharacterBody3D:
	_ensure_default_environment_and_lighting()
	_ensure_pause_menu()

	var parent_root := _ensure_actors_container()
	var packed: PackedScene = load(JEDI_SCENE_PATH) as PackedScene if ResourceLoader.exists(JEDI_SCENE_PATH) else null
	if packed == null:
		push_error("CampaignLevelBase: Could not load %s" % JEDI_SCENE_PATH)
		return null

	var jedi := packed.instantiate() as CharacterBody3D
	if jedi == null:
		return null
	jedi.name = "CampaignPlayerJedi"

	var prof := CampaignManager.build_jedi_profile_with_forged_saber()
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
		jedi.set("ignite_on_spawn", ignite_saber)

	parent_root.add_child(jedi)
	jedi.global_position = spawn_pos
	jedi.rotation.y = spawn_yaw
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

	player_node = jedi
	set_character_camera_active(jedi, not is_vr_active())
	align_character_camera_yaw(jedi, spawn_yaw)

	if is_vr_active() and jedi is CharacterBase:
		_mount_vr_rig(jedi)
	elif _capture_mouse_on_desktop and DisplayServer.get_name() != "headless":
		Input.mouse_mode = Input.MOUSE_MODE_CAPTURED

	hud_node = get_node_or_null("HUD")
	if is_instance_valid(hud_node) and hud_node.has_method("bind_player"):
		hud_node.call("bind_player", jedi, "jedi")

	player_changed.emit(jedi)
	return jedi


## Unlocks `level_index + 1` in CampaignManager and transitions cleanly to the next chapter.
func advance_to_next_level() -> bool:
	level_completed.emit(level_index)
	var next_idx := level_index + 1
	if next_idx > CampaignManager.get_level_count():
		CampaignManager.mark_campaign_completed()
		return true
	CampaignManager.unlock_level(next_idx)
	return CampaignManager.transition_to_level(get_tree(), next_idx)


## Utility: creates StaticBody3D trimesh colliders on layer `col_layer` for every MeshInstance3D under `root`.
func create_trimesh_colliders(root: Node, col_layer: int = 1, skip_keywords: PackedStringArray = PackedStringArray()) -> int:
	if not is_instance_valid(root):
		return 0
	var created := 0
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(root, meshes)
	for mi in meshes:
		if mi.mesh == null:
			continue
		var low := mi.name.to_lower()
		var skip := false
		for kw in skip_keywords:
			if not kw.is_empty() and low.contains(kw.to_lower()):
				skip = true
				break
		if skip:
			continue
		var has_sb := false
		for c in mi.get_children():
			if c is StaticBody3D:
				(c as StaticBody3D).collision_layer = col_layer
				(c as StaticBody3D).collision_mask = 0
				has_sb = true
				break
		if has_sb:
			continue
		mi.create_trimesh_collision()
		for c in mi.get_children():
			if c is StaticBody3D:
				var sb := c as StaticBody3D
				sb.collision_layer = col_layer
				sb.collision_mask = 0
				created += 1
	return created


static func compute_yaw_toward(from_pos: Vector3, to_pos: Vector3) -> float:
	var dx := to_pos.x - from_pos.x
	var dz := to_pos.z - from_pos.z
	if dx * dx + dz * dz < 0.0001:
		return 0.0
	return atan2(-dx, -dz)


func set_character_camera_active(unit: Node3D, cam_active: bool) -> void:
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


func align_character_camera_yaw(unit: Node3D, yaw: float) -> void:
	if not is_instance_valid(unit):
		return
	var rig := unit.get_node_or_null("CameraRig")
	if rig != null and "yaw" in rig:
		rig.set("yaw", yaw)


# ==============================================================================
# INTERNAL HELPERS — VR RIG, PAUSE MENU, LIGHTING, UI & ANIMATIONS
# ==============================================================================

func _mount_vr_rig(unit: Node3D) -> void:
	if not (unit is CharacterBase):
		return
	set_character_camera_active(unit, false)
	if vr_rig == null or not is_instance_valid(vr_rig):
		if ResourceLoader.exists(VR_RIG_SCRIPT_PATH):
			var rig_script := load(VR_RIG_SCRIPT_PATH) as Script
			if rig_script != null:
				vr_rig = rig_script.new() as Node3D
				vr_rig.name = "VRPlayerRig"
				add_child(vr_rig)
	if vr_rig != null and vr_rig.has_method("bind_to_character"):
		vr_rig.call("bind_to_character", unit)
	_attach_vr_diegetic_ui()


func _on_campaign_vr_state_changed(active: bool) -> void:
	if active and is_instance_valid(player_node) and player_node is CharacterBase:
		_mount_vr_rig(player_node)
		if is_instance_valid(_objective_panel):
			_objective_panel.visible = false
		if is_instance_valid(_subtitle_panel):
			_subtitle_panel.visible = false
	elif not active:
		if vr_rig != null and is_instance_valid(vr_rig):
			if vr_rig.has_method("unbind"):
				vr_rig.call("unbind")
			vr_rig.queue_free()
			vr_rig = null
		_vr_subtitle_root = null
		_vr_subtitle_lbl = null
		_vr_subtitle_speaker_lbl = null
		_vr_objective_root = null
		_vr_objective_lbl = null
		if is_instance_valid(player_node):
			set_character_camera_active(player_node, true)
			if _capture_mouse_on_desktop and DisplayServer.get_name() != "headless":
				Input.mouse_mode = Input.MOUSE_MODE_CAPTURED
		if is_instance_valid(_objective_panel):
			_objective_panel.visible = not objective_text.is_empty()


func _ensure_pause_menu() -> void:
	var existing := get_node_or_null("PauseMenu")
	if existing != null:
		pause_menu = existing
		return
	if ResourceLoader.exists(PAUSE_MENU_SCENE_PATH):
		var pm_scene := load(PAUSE_MENU_SCENE_PATH) as PackedScene
		if pm_scene != null:
			pause_menu = pm_scene.instantiate()
			pause_menu.name = "PauseMenu"
			add_child(pause_menu)


func _ensure_actors_container() -> Node3D:
	if _actors_container != null and is_instance_valid(_actors_container):
		return _actors_container
	var existing := get_node_or_null("ActorsRoot") as Node3D
	if existing != null:
		_actors_container = existing
		return _actors_container
	_actors_container = Node3D.new()
	_actors_container.name = "ActorsRoot"
	add_child(_actors_container)
	return _actors_container


func _ensure_default_environment_and_lighting() -> void:
	_world_env_node = get_node_or_null("WorldEnvironment") as WorldEnvironment
	if _world_env_node == null:
		_world_env_node = WorldEnvironment.new()
		_world_env_node.name = "WorldEnvironment"
		add_child(_world_env_node)
	if _world_env_node.environment == null:
		var env := Environment.new()
		env.background_mode = Environment.BG_SKY
		var sky := Sky.new()
		var sky_mat := ProceduralSkyMaterial.new()
		sky_mat.sky_top_color = Color(0.05, 0.07, 0.14)
		sky_mat.sky_horizon_color = Color(0.32, 0.22, 0.18)
		sky_mat.ground_bottom_color = Color(0.03, 0.03, 0.05)
		sky_mat.ground_horizon_color = Color(0.16, 0.12, 0.11)
		sky.sky_material = sky_mat
		env.sky = sky
		env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
		env.ambient_light_energy = 0.55
		env.ambient_light_sky_contribution = 0.65
		env.tonemap_mode = Environment.TONE_MAPPER_AGX
		env.tonemap_exposure = 1.0
		env.glow_enabled = true
		env.glow_intensity = 0.45
		env.glow_bloom = 0.14
		env.glow_hdr_threshold = 1.08
		_world_env_node.environment = env

	_sun_light_node = get_node_or_null("SunDirectionalLight") as DirectionalLight3D
	if _sun_light_node == null:
		_sun_light_node = get_node_or_null("DirectionalLight3D") as DirectionalLight3D
	if _sun_light_node == null:
		_sun_light_node = DirectionalLight3D.new()
		_sun_light_node.name = "SunDirectionalLight"
		_sun_light_node.light_color = Color(1.0, 0.86, 0.68)
		_sun_light_node.light_energy = 1.2
		_sun_light_node.shadow_enabled = true
		_sun_light_node.rotation_degrees = Vector3(-52.0, -30.0, 0.0)
		add_child(_sun_light_node)


func _ensure_campaign_ui() -> void:
	if _campaign_ui_layer != null and is_instance_valid(_campaign_ui_layer):
		return
	_campaign_ui_layer = CanvasLayer.new()
	_campaign_ui_layer.name = "CampaignOverlayUI"
	_campaign_ui_layer.layer = 16
	add_child(_campaign_ui_layer)

	var root := Control.new()
	root.name = "CampaignUIRoot"
	root.set_anchors_preset(Control.PRESET_FULL_RECT)
	root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_campaign_ui_layer.add_child(root)

	# 1. Subtle unobtrusive top-left mission objective pill
	_objective_panel = PanelContainer.new()
	_objective_panel.name = "ObjectivePill"
	_objective_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_objective_panel.visible = false
	_objective_panel.anchor_left = 0.0
	_objective_panel.anchor_top = 0.0
	_objective_panel.offset_left = 24.0
	_objective_panel.offset_top = 22.0
	var obj_sb := StyleBoxFlat.new()
	obj_sb.bg_color = COL_PANEL_BG
	obj_sb.border_color = COL_GOLD
	obj_sb.border_width_left = 3
	obj_sb.corner_radius_top_right = 4
	obj_sb.corner_radius_bottom_right = 4
	obj_sb.content_margin_left = 14
	obj_sb.content_margin_right = 16
	obj_sb.content_margin_top = 7
	obj_sb.content_margin_bottom = 7
	_objective_panel.add_theme_stylebox_override("panel", obj_sb)
	root.add_child(_objective_panel)

	_objective_lbl = Label.new()
	_objective_lbl.name = "ObjectiveLabel"
	_objective_lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	if _cinzel_font != null:
		_objective_lbl.add_theme_font_override("font", _cinzel_font)
	_objective_lbl.add_theme_font_size_override("font_size", 14)
	_objective_lbl.add_theme_color_override("font_color", COL_GOLD)
	_objective_panel.add_child(_objective_lbl)

	# 2. Brief chapter / milestone banner (top center, auto-fades cleanly)
	_message_panel = PanelContainer.new()
	_message_panel.name = "CampaignMessageBanner"
	_message_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_message_panel.visible = false
	_message_panel.anchor_left = 0.5
	_message_panel.anchor_right = 0.5
	_message_panel.anchor_top = 0.0
	_message_panel.offset_left = -300.0
	_message_panel.offset_right = 300.0
	_message_panel.offset_top = 56.0
	var msg_sb := StyleBoxFlat.new()
	msg_sb.bg_color = Color(0.018, 0.024, 0.042, 0.82)
	msg_sb.border_color = Color(0.95, 0.80, 0.44, 0.65)
	msg_sb.border_width_top = 1
	msg_sb.border_width_bottom = 1
	msg_sb.content_margin_left = 20
	msg_sb.content_margin_right = 20
	msg_sb.content_margin_top = 10
	msg_sb.content_margin_bottom = 10
	_message_panel.add_theme_stylebox_override("panel", msg_sb)
	root.add_child(_message_panel)

	_message_lbl = Label.new()
	_message_lbl.name = "CampaignMessageLabel"
	_message_lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_message_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	if _cinzel_font != null:
		_message_lbl.add_theme_font_override("font", _cinzel_font)
	_message_lbl.add_theme_font_size_override("font_size", 20)
	_message_lbl.add_theme_color_override("font_color", COL_GOLD)
	_message_panel.add_child(_message_lbl)

	# 3. Minimal cinema dialogue subtitle bar (bottom center, visible ONLY during dialogue!)
	_subtitle_panel = PanelContainer.new()
	_subtitle_panel.name = "CinemaSubtitleBar"
	_subtitle_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_subtitle_panel.visible = false
	_subtitle_panel.anchor_left = 0.5
	_subtitle_panel.anchor_right = 0.5
	_subtitle_panel.anchor_top = 1.0
	_subtitle_panel.anchor_bottom = 1.0
	_subtitle_panel.offset_left = -420.0
	_subtitle_panel.offset_right = 420.0
	_subtitle_panel.offset_top = -108.0
	_subtitle_panel.offset_bottom = -28.0
	var sub_sb := StyleBoxFlat.new()
	sub_sb.bg_color = Color(0.012, 0.016, 0.028, 0.74)
	sub_sb.corner_radius_top_left = 6
	sub_sb.corner_radius_top_right = 6
	sub_sb.corner_radius_bottom_left = 6
	sub_sb.corner_radius_bottom_right = 6
	sub_sb.content_margin_left = 22
	sub_sb.content_margin_right = 22
	sub_sb.content_margin_top = 10
	sub_sb.content_margin_bottom = 10
	_subtitle_panel.add_theme_stylebox_override("panel", sub_sb)
	root.add_child(_subtitle_panel)

	var sub_vbox := VBoxContainer.new()
	sub_vbox.mouse_filter = Control.MOUSE_FILTER_IGNORE
	sub_vbox.add_theme_constant_override("separation", 3)
	_subtitle_panel.add_child(sub_vbox)

	_subtitle_speaker_lbl = Label.new()
	_subtitle_speaker_lbl.name = "SubtitleSpeaker"
	_subtitle_speaker_lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_subtitle_speaker_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	if _cinzel_font != null:
		_subtitle_speaker_lbl.add_theme_font_override("font", _cinzel_font)
	_subtitle_speaker_lbl.add_theme_font_size_override("font_size", 13)
	_subtitle_speaker_lbl.add_theme_color_override("font_color", COL_GOLD)
	sub_vbox.add_child(_subtitle_speaker_lbl)

	_subtitle_body_lbl = Label.new()
	_subtitle_body_lbl.name = "SubtitleBody"
	_subtitle_body_lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_subtitle_body_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_subtitle_body_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_subtitle_body_lbl.add_theme_font_size_override("font_size", 17)
	_subtitle_body_lbl.add_theme_color_override("font_color", COL_TEXT)
	sub_vbox.add_child(_subtitle_body_lbl)


func _attach_vr_diegetic_ui() -> void:
	if vr_rig == null or not is_instance_valid(vr_rig):
		return
	var xr_cam: Node3D = vr_rig.get("xr_camera") as Node3D if ("xr_camera" in vr_rig) else null
	if xr_cam != null and is_instance_valid(xr_cam) and (_vr_subtitle_root == null or not is_instance_valid(_vr_subtitle_root)):
		_vr_subtitle_root = Node3D.new()
		_vr_subtitle_root.name = "VRSubtitleRibbon"
		_vr_subtitle_root.position = Vector3(0.0, -0.34, -1.50)
		_vr_subtitle_root.visible = false
		xr_cam.add_child(_vr_subtitle_root)

		_vr_subtitle_speaker_lbl = Label3D.new()
		_vr_subtitle_speaker_lbl.name = "VRSpeakerLabel"
		_vr_subtitle_speaker_lbl.position = Vector3(0.0, 0.055, 0.0)
		_vr_subtitle_speaker_lbl.font_size = 24
		_vr_subtitle_speaker_lbl.pixel_size = 0.0014
		_vr_subtitle_speaker_lbl.modulate = COL_GOLD
		_vr_subtitle_speaker_lbl.outline_modulate = Color(0.02, 0.03, 0.06, 0.92)
		_vr_subtitle_speaker_lbl.outline_size = 6
		_vr_subtitle_speaker_lbl.no_depth_test = true
		_vr_subtitle_root.add_child(_vr_subtitle_speaker_lbl)

		_vr_subtitle_lbl = Label3D.new()
		_vr_subtitle_lbl.name = "VRSubtitleText"
		_vr_subtitle_lbl.position = Vector3(0.0, 0.0, 0.0)
		_vr_subtitle_lbl.font_size = 26
		_vr_subtitle_lbl.pixel_size = 0.0014
		_vr_subtitle_lbl.width = 760.0
		_vr_subtitle_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		_vr_subtitle_lbl.modulate = COL_TEXT
		_vr_subtitle_lbl.outline_modulate = Color(0.02, 0.03, 0.06, 0.92)
		_vr_subtitle_lbl.outline_size = 7
		_vr_subtitle_lbl.no_depth_test = true
		_vr_subtitle_root.add_child(_vr_subtitle_lbl)

	var left_grip: Node3D = vr_rig.get("left_grip_ctrl") as Node3D if ("left_grip_ctrl" in vr_rig) else null
	if left_grip != null and is_instance_valid(left_grip) and (_vr_objective_root == null or not is_instance_valid(_vr_objective_root)):
		_vr_objective_root = Node3D.new()
		_vr_objective_root.name = "VRGauntletObjective"
		_vr_objective_root.position = Vector3(0.0, 0.085, 0.06)
		_vr_objective_root.rotation_degrees = Vector3(-42.0, 0.0, 0.0)
		_vr_objective_root.visible = not objective_text.is_empty()
		left_grip.add_child(_vr_objective_root)

		_vr_objective_lbl = Label3D.new()
		_vr_objective_lbl.name = "VRGauntletObjectiveLabel"
		_vr_objective_lbl.font_size = 22
		_vr_objective_lbl.pixel_size = 0.00075
		_vr_objective_lbl.width = 360.0
		_vr_objective_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		_vr_objective_lbl.modulate = COL_GOLD
		_vr_objective_lbl.outline_modulate = Color(0.02, 0.03, 0.06, 0.92)
		_vr_objective_lbl.outline_size = 5
		_vr_objective_lbl.text = objective_text.to_upper()
		_vr_objective_root.add_child(_vr_objective_lbl)


func _show_subtitle(speaker: String, text: String, duration: float) -> void:
	_ensure_campaign_ui()
	_subtitle_active = true
	_subtitle_timer = maxf(1.2, duration)
	var sp := speaker.strip_edges().to_upper()
	if is_instance_valid(_subtitle_panel):
		_subtitle_speaker_lbl.text = sp
		_subtitle_speaker_lbl.visible = not sp.is_empty()
		_subtitle_body_lbl.text = text
		_subtitle_panel.visible = not is_vr_active()
		_subtitle_panel.modulate.a = 1.0
	if is_instance_valid(_vr_subtitle_root):
		_vr_subtitle_speaker_lbl.text = sp
		_vr_subtitle_speaker_lbl.visible = not sp.is_empty()
		_vr_subtitle_lbl.text = text
		_vr_subtitle_root.visible = is_vr_active()


func _hide_subtitle() -> void:
	_subtitle_active = false
	_subtitle_timer = 0.0
	if is_instance_valid(_subtitle_panel):
		_subtitle_panel.visible = false
	if is_instance_valid(_vr_subtitle_root):
		_vr_subtitle_root.visible = false


func _tick_campaign_ui(delta: float) -> void:
	if _subtitle_active:
		_subtitle_timer -= delta
		if _subtitle_timer <= 0.0:
			_hide_subtitle()
		elif _subtitle_timer < 0.45 and is_instance_valid(_subtitle_panel):
			_subtitle_panel.modulate.a = clampf(_subtitle_timer / 0.45, 0.0, 1.0)

	if _message_timer > 0.0:
		_message_timer -= delta
		if _message_timer <= 0.0 and is_instance_valid(_message_panel):
			_message_panel.visible = false
		elif _message_timer < 0.5 and is_instance_valid(_message_panel):
			_message_panel.modulate.a = clampf(_message_timer / 0.5, 0.0, 1.0)

	if _vr_objective_pulse_timer > 0.0 and is_instance_valid(_vr_objective_lbl):
		_vr_objective_pulse_timer -= delta
		var pulse := 0.78 + 0.22 * sin(_vr_objective_pulse_timer * 6.0)
		_vr_objective_lbl.modulate = Color(COL_GOLD.r, COL_GOLD.g, COL_GOLD.b, pulse)


func _load_campaign_audio_stream(wav_stem: String) -> AudioStream:
	if wav_stem.is_empty():
		return null
	if _campaign_audio_cache.has(wav_stem):
		return _campaign_audio_cache[wav_stem] as AudioStream
	var st: AudioStream = null
	if AudioManager != null and AudioManager.has_method("get_stream"):
		st = AudioManager.call("get_stream", wav_stem) as AudioStream
	if st == null:
		var direct_path := wav_stem if wav_stem.begins_with("res://") else ("res://assets/audio/%s.wav" % wav_stem)
		if ResourceLoader.exists(direct_path):
			st = load(direct_path) as AudioStream
	if st != null:
		_campaign_audio_cache[wav_stem] = st
	return st


func _pick_audio_bus(is_voice: bool) -> String:
	var preferred := "SFX_VO" if is_voice else "SFX_Direct"
	if AudioServer.get_bus_index(preferred) >= 0:
		return preferred
	return "Master"


func _apply_jedi_profile_fallback(jedi: Node3D, prof: Dictionary) -> void:
	var app := jedi.get_node_or_null("VisualRoot/JediAppearance")
	if app != null and app.has_method("apply_profile"):
		app.call("apply_profile", prof)
	var sb: Variant = jedi.get("lightsaber") if ("lightsaber" in jedi) else jedi.find_child("Lightsaber", true, false)
	if is_instance_valid(sb) and sb.has_method("apply_profile"):
		sb.call("apply_profile", prof)


static func _ensure_jedi_anim_cache() -> void:
	if _jedi_anim_cache_loaded:
		return
	_jedi_anim_cache_loaded = true
	if not ResourceLoader.exists(JEDI_ANIM_LIB_PATH):
		return
	var scene := load(JEDI_ANIM_LIB_PATH) as PackedScene
	if scene == null:
		return
	var inst := scene.instantiate()
	if inst == null:
		return
	var players := inst.find_children("*", "AnimationPlayer", true, false)
	if inst is AnimationPlayer:
		players.push_front(inst)
	for raw_p: Variant in players:
		if not is_instance_valid(raw_p) or not (raw_p is AnimationPlayer):
			continue
		var ap := raw_p as AnimationPlayer
		for lib_name in ap.get_animation_library_list():
			var lib := ap.get_animation_library(lib_name)
			if lib == null:
				continue
			for aname in lib.get_animation_list():
				var key := String(aname)
				if not _jedi_anim_cache.has(key):
					_jedi_anim_cache[key] = lib.get_animation(aname).duplicate(true)
	inst.free()


func _bind_jedi_animations_to_skeleton(root_node: Node3D, skel: Skeleton3D) -> AnimationPlayer:
	_ensure_jedi_anim_cache()
	if _jedi_anim_cache.is_empty():
		return null
	var ap := AnimationPlayer.new()
	ap.name = "CampaignNPCAnimPlayer"
	root_node.add_child(ap)
	ap.root_node = NodePath("..")

	var skel_rel := String(root_node.get_path_to(skel))
	var lib := AnimationLibrary.new()
	var loop_keywords := ["idle", "walk", "run", "sprint", "guard", "hold", "crouch", "strafe"]

	for raw_key in _jedi_anim_cache.keys():
		var clip_name := str(raw_key)
		var src_anim := _jedi_anim_cache[raw_key] as Animation
		if src_anim == null:
			continue
		var retargeted := src_anim.duplicate(true) as Animation
		var low_name := clip_name.to_lower()
		var should_loop := false
		for kw in loop_keywords:
			if low_name.contains(kw):
				should_loop = true
				break
		retargeted.loop_mode = Animation.LOOP_LINEAR if should_loop else Animation.LOOP_NONE
		for t in range(retargeted.get_track_count() - 1, -1, -1):
			var path_str := String(retargeted.track_get_path(t))
			var colon_idx := path_str.find(":")
			if colon_idx < 0:
				retargeted.remove_track(t)
				continue
			var bone_name := path_str.substr(colon_idx + 1)
			if skel.find_bone(bone_name) < 0:
				retargeted.remove_track(t)
				continue
			retargeted.track_set_path(t, NodePath("%s:%s" % [skel_rel, bone_name]))
			# Strip horizontal Hips root motion so programmatic companion/cutscene locomotion matches cleanly
			if bone_name == "Hips" and retargeted.track_get_type(t) == Animation.TYPE_POSITION_3D:
				for k in retargeted.track_get_key_count(t):
					var v: Vector3 = retargeted.track_get_key_value(t, k)
					retargeted.track_set_key_value(t, k, Vector3(0.0, v.y, 0.0))
		lib.add_animation(clip_name, retargeted)

	ap.add_animation_library("", lib)
	return ap


func _find_first_skeleton(node: Node) -> Skeleton3D:
	if not is_instance_valid(node):
		return null
	if node is Skeleton3D:
		return node as Skeleton3D
	for c in node.get_children():
		var found := _find_first_skeleton(c)
		if found != null:
			return found
	return null


func _collect_meshes(node: Node, out_list: Array[MeshInstance3D]) -> void:
	if node is MeshInstance3D:
		out_list.append(node as MeshInstance3D)
	for c in node.get_children():
		_collect_meshes(c, out_list)
