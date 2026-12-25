extends Control
## Live 3D Rotating Character Customizer Studio for Order 66: Fall of the Temple.
##
## Supports two live studio modes via top mode switcher & `set_mode("jedi" | "trooper")`:
## - Jedi Appearance: Body (Male/Female), Head/Species (9 humans & aliens), Hood (Up/Down),
##   Brown Robe Tint, Lightsaber Hilt (4), and ignited glowing Blade Color (5).
## - 501st Trooper Skin: All 6 Phase II 501st Clone Trooper skins (Standard, Appo, Dogma,
##   Hardcase, Kix, Tup) + Varied 501st NPC Squad Skins toggle, with live 3D Clone + DC-15S preview.
## Full DualShock 4 D-pad/stick navigation and GameConfig.save_profile() persistence.

signal closed(saved: bool)

const MAIN_MENU_SCENE := "res://scenes/ui/main_menu.tscn"
const JEDI_APPEARANCE_SCRIPT := "res://scripts/characters/jedi_appearance.gd"
const BLADE_SHADER_PATH := "res://assets/shaders/lightsaber_blade.gdshader"
const HOLOMAP_SHADER_PATH := "res://assets/shaders/hologram_map.gdshader"
const CLONE_BASE_GLB_PATH := "res://assets/characters/clone_501st.glb"
const DC15S_GLB_PATH := "res://assets/weapons/dc15s_blaster.glb"
const JEDI_ANIM_LIB_PATH := "res://assets/animations/jedi_anim_lib.glb"
const TROOPER_ANIM_LIB_PATH := "res://assets/animations/trooper_anim_lib.glb"

static var _preview_anim_cache: Dictionary = {}

const COL_PANEL := Color(0.032, 0.042, 0.072, 0.90)
const COL_CARD := Color(0.055, 0.072, 0.118, 0.92)
const COL_HOVER := Color(0.11, 0.155, 0.25, 0.96)
const COL_GOLD := Color(0.92, 0.78, 0.42, 1.0)
const COL_GOLD_DIM := Color(0.76, 0.62, 0.32, 0.55)
const COL_CYAN := Color(0.30, 0.76, 1.0, 1.0)
const COL_BLUE_501 := Color(0.20, 0.50, 0.98, 1.0)
const COL_TEXT := Color(0.93, 0.95, 0.98, 1.0)
const COL_MUTED := Color(0.58, 0.66, 0.78, 1.0)

## When true (opened inside PauseMenu), Save & Apply emits `closed` instead of changing scene.
var embedded_mode: bool = false

var _mode: String = "jedi"
var _working_profile: Dictionary = {}
var _working_trooper_skin: String = "standard_501st"
var _working_randomize_npcs: bool = false
var _working_npc_jedi_no_robes: bool = false
var _auto_spin: bool = true
var _dragging_turntable: bool = false
var _last_drag_pos: Vector2 = Vector2.ZERO
var _orbit_yaw: float = 0.0
var _orbit_pitch_deg: float = 6.0
var _orbit_dist: float = 3.65
var _undo_stack: Array[Dictionary] = []
var _initial_profile: Dictionary = {}
var _initial_trooper_skin: String = "standard_501st"
var _initial_randomize_npcs: bool = false
var _initial_npc_jedi_no_robes: bool = false
var _vr_stage: Node3D = null
var _reparenting_to_vr: bool = false
var _prev_world_camera: Camera3D = null
var _style_cache: Dictionary = {}
var _lbl_missing_asset: Label = null

var _turntable: Node3D
var _jedi_preview_root: Node3D
var _jedi_appearance_node: Node3D
var _fallback_character_root: Node3D
var _saber_anchor: Node3D
var _trooper_preview_root: Node3D
var _trooper_model_node: Node3D = null
var _trooper_model_glb: String = ""
var _trooper_preview_rifle: Node3D = null
var _trooper_preview_skel: Skeleton3D = null
var _trooper_blaster_anchor: Node3D
var _trooper_rim_light: OmniLight3D
var _blade_material: ShaderMaterial
var _blade_light: OmniLight3D
var _holo_ring: Node3D
var _studio_camera: Camera3D

var _stage_title: Label
var _panel_title: Label
var _panel_sub: Label
var _btn_mode_jedi: Button
var _btn_mode_trooper: Button
var _jedi_fields: VBoxContainer
var _trooper_fields: VBoxContainer

var _lbl_body_val: Label
var _lbl_head_val: Label
var _lbl_head_species: Label
var _lbl_hair_val: Label
var _lbl_hair_hint: Label
var _btn_hair_prev: Button
var _btn_hair_next: Button
var _hair_swatch_btns: Array[Button] = []
var _lbl_robe_val: Label
var _lbl_hood_val: Label
var _btn_hood_prev: Button
var _btn_hood_next: Button
var _lbl_hilt_val: Label
var _lbl_blade_val: Label
var _lbl_trooper_active: Label
var _lbl_trooper_asset_status: Label
var _btn_auto_spin: Button
var _btn_save: Button
var _btn_randomize_npcs: CheckButton
var _btn_npc_jedi_no_robes: CheckButton
var _robe_swatch_btns: Array[Button] = []
var _blade_color_btns: Array[Button] = []
var _trooper_skin_btns: Array[Button] = []
var _first_focus_btn: Button
var _first_trooper_focus_btn: Button


func _ready() -> void:
	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	_working_profile = GameConfig.player_jedi_profile.duplicate(true)
	_working_profile["wear_robe"] = bool(_working_profile.get("wear_robe", true))
	_working_trooper_skin = GameConfig.player_trooper_skin
	_working_randomize_npcs = GameConfig.randomize_npc_trooper_skins
	_working_npc_jedi_no_robes = GameConfig.npc_jedi_no_robes
	_initial_profile = _working_profile.duplicate(true)
	_initial_trooper_skin = _working_trooper_skin
	_initial_randomize_npcs = _working_randomize_npcs
	_initial_npc_jedi_no_robes = _working_npc_jedi_no_robes
	GameConfig.set_gameplay_input_blocked(true, "customizer")
	if embedded_mode and not XRManager.is_vr_active() and get_viewport() != null:
		var wc := get_viewport().get_camera_3d()
		if wc != null and wc != _studio_camera:
			_prev_world_camera = wc
			_prev_world_camera.current = false

	_build_3d_studio()
	_build_ui()
	_apply_mode_state(false)
	_refresh_ui_values()
	_rebuild_active_preview()
	_update_studio_camera()

	if not embedded_mode and not XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.connect(_on_vr_state_changed)
	var focus_target: Button = _first_trooper_focus_btn if _mode == "trooper" else _first_focus_btn
	if is_instance_valid(focus_target):
		focus_target.grab_focus()
	call_deferred("_ensure_vr_stage")


func _exit_tree() -> void:
	if _reparenting_to_vr:
		return
	GameConfig.set_gameplay_input_blocked(false, "customizer")
	if XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.disconnect(_on_vr_state_changed)
	if is_instance_valid(_vr_stage):
		_vr_stage.queue_free()
		_vr_stage = null
	if is_instance_valid(_prev_world_camera) and _prev_world_camera.is_inside_tree():
		_prev_world_camera.current = true
		_prev_world_camera = null


func _on_vr_state_changed(active: bool) -> void:
	if embedded_mode:
		return
	if active:
		call_deferred("_ensure_vr_stage")
	elif is_instance_valid(_vr_stage):
		var tree := get_tree()
		if tree != null and tree.root != null and get_parent() != tree.root:
			_reparenting_to_vr = true
			if get_parent() != null:
				get_parent().remove_child(self)
			tree.root.add_child(self)
			tree.current_scene = self
			set_anchors_preset(Control.PRESET_FULL_RECT)
			_reparenting_to_vr = false
		_vr_stage.queue_free()
		_vr_stage = null


func _ensure_vr_stage() -> void:
	if embedded_mode or not XRManager.is_vr_active():
		return
	if get_parent() is SubViewport:
		return
	var root_parent := get_parent()
	if root_parent == null or root_parent.get_node_or_null("VRCustomizerStage") != null:
		return
	var stage := Node3D.new()
	stage.name = "VRCustomizerStage"
	var we := WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0.025, 0.032, 0.056)
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.36, 0.44, 0.62)
	env.ambient_light_energy = 0.55
	env.tonemap_mode = Environment.TONE_MAPPER_AGX
	we.environment = env
	stage.add_child(we)
	var fill := DirectionalLight3D.new()
	fill.rotation_degrees = Vector3(-34.0, 28.0, 0.0)
	fill.light_color = Color(1.0, 0.92, 0.84)
	fill.light_energy = 1.65
	fill.shadow_enabled = false
	stage.add_child(fill)
	var origin := XROrigin3D.new()
	origin.name = "XROrigin3D"
	stage.add_child(origin)
	var cam := XRCamera3D.new()
	cam.name = "XRCamera3D"
	cam.near = 0.05
	cam.far = 200.0
	origin.add_child(cam)
	var lc := XRController3D.new()
	lc.tracker = &"left_hand"
	lc.pose = &"aim"
	origin.add_child(lc)
	var rc := XRController3D.new()
	rc.tracker = &"right_hand"
	rc.pose = &"aim"
	origin.add_child(rc)
	var lvis := VRHandVisual.new()
	lvis.configure("left", "jedi" if _mode == "jedi" else "trooper")
	lc.add_child(lvis)
	var rvis := VRHandVisual.new()
	rvis.configure("right", "jedi" if _mode == "jedi" else "trooper")
	rc.add_child(rvis)
	var sui := VRSpatialUI.new()
	sui.name = "SpatialCustomizer"
	stage.add_child(sui)
	sui.set_controllers(lc, rc)
	root_parent.add_child(stage)
	_vr_stage = stage
	cam.make_current()
	_reparenting_to_vr = true
	sui.host_control(self)
	_reparenting_to_vr = false
	if get_tree() != null and root_parent == get_tree().root:
		get_tree().current_scene = stage
	sui.place_in_front_of(cam)
	XRManager.register_rig_nodes(origin, cam, lc, rc)


## Switches the live customizer between "jedi" and "trooper" modes.
## Safe to call before or after _ready() (also used by capture_views.gd).
func set_mode(mode: String) -> void:
	var target := "trooper" if mode.strip_edges().to_lower() == "trooper" else "jedi"
	if _mode == target and is_node_ready():
		return
	_mode = target
	if not is_node_ready():
		return
	_apply_mode_state(true)
	_refresh_ui_values()
	_rebuild_active_preview()


func _process(delta: float) -> void:
	if is_instance_valid(_turntable):
		# Right stick horizontal rotation + vertical orbit pitch on DualShock 4
		var stick_x := Input.get_axis("look_left", "look_right")
		var stick_y := Input.get_axis("look_up", "look_down")
		if absf(stick_x) > 0.12:
			_orbit_yaw += stick_x * 2.1 * delta
			_turntable.rotation.y = _orbit_yaw
		elif _auto_spin and not _dragging_turntable:
			_orbit_yaw += 0.32 * delta
			_turntable.rotation.y = _orbit_yaw
		if absf(stick_y) > 0.15:
			_orbit_pitch_deg = clampf(_orbit_pitch_deg - stick_y * 28.0 * delta, -10.0, 25.0)
			_update_studio_camera()
		# L2/R2 zoom
		var zoom_in := Input.get_action_strength("trooper_aim") if InputMap.has_action("trooper_aim") else 0.0
		var zoom_out := Input.get_action_strength("trooper_shoot") if InputMap.has_action("trooper_shoot") else 0.0
		if zoom_in > 0.25 or zoom_out > 0.25:
			_orbit_dist = clampf(_orbit_dist + (zoom_out - zoom_in) * 1.8 * delta, 1.4, 4.2)
			_update_studio_camera()

	if is_instance_valid(_holo_ring):
		_holo_ring.rotate_y(-0.18 * delta)

	if _mode == "trooper":
		_sync_trooper_preview_rifle()


func _gui_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_LEFT:
			if mb.pressed and mb.position.x < size.x * 0.62:
				_dragging_turntable = true
				_last_drag_pos = mb.position
				accept_event()
			elif not mb.pressed:
				_dragging_turntable = false
		elif mb.button_index == MOUSE_BUTTON_WHEEL_UP and mb.pressed:
			_orbit_dist = clampf(_orbit_dist - 0.25, 1.4, 4.2)
			_update_studio_camera()
			accept_event()
		elif mb.button_index == MOUSE_BUTTON_WHEEL_DOWN and mb.pressed:
			_orbit_dist = clampf(_orbit_dist + 0.25, 1.4, 4.2)
			_update_studio_camera()
			accept_event()
	elif event is InputEventMouseMotion and _dragging_turntable:
		var mm := event as InputEventMouseMotion
		var d := mm.position - _last_drag_pos
		_last_drag_pos = mm.position
		_orbit_yaw += d.x * 0.01
		_orbit_pitch_deg = clampf(_orbit_pitch_deg + d.y * 0.14, -10.0, 25.0)
		if is_instance_valid(_turntable):
			_turntable.rotation.y = _orbit_yaw
		_update_studio_camera()
		accept_event()


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventJoypadButton and event.pressed:
		var jb := event as InputEventJoypadButton
		if jb.button_index == JOY_BUTTON_LEFT_SHOULDER:
			_on_mode_tab_pressed("jedi")
			get_viewport().set_input_as_handled()
			return
		elif jb.button_index == JOY_BUTTON_RIGHT_SHOULDER:
			_on_mode_tab_pressed("trooper")
			get_viewport().set_input_as_handled()
			return
		elif jb.button_index == JOY_BUTTON_RIGHT_STICK:
			_reset_camera_view()
			get_viewport().set_input_as_handled()
			return
	if event.is_action_pressed("ui_cancel") or event.is_action_pressed("pause"):
		_on_cancel_pressed()
		get_viewport().set_input_as_handled()


func _update_studio_camera() -> void:
	if not is_instance_valid(_studio_camera):
		return
	var target := Vector3(0.68, 1.06, 0.0)
	var pitch_rad := deg_to_rad(_orbit_pitch_deg)
	var cam_y := target.y + sin(pitch_rad) * _orbit_dist
	var cam_z := cos(pitch_rad) * _orbit_dist
	_studio_camera.position = Vector3(0.85, cam_y, cam_z)
	_studio_camera.look_at(target, Vector3.UP)


func _reset_camera_view() -> void:
	_orbit_yaw = 0.0
	_orbit_pitch_deg = 6.0
	_orbit_dist = 3.65
	if is_instance_valid(_turntable):
		_turntable.rotation.y = 0.0
	_update_studio_camera()


func _push_undo() -> void:
	_undo_stack.append(_working_profile.duplicate(true))
	if _undo_stack.size() > 32:
		_undo_stack.pop_front()


func _on_undo_pressed() -> void:
	if _undo_stack.is_empty():
		return
	_working_profile = _undo_stack.pop_back()
	AudioManager.play_2d("flashlight_click", -10.0)
	_refresh_ui_values()
	_rebuild_preview()


func _on_reset_default_pressed() -> void:
	if _mode == "trooper":
		_working_trooper_skin = "standard_501st"
		_working_randomize_npcs = false
		_refresh_ui_values()
		_rebuild_trooper_preview()
		return
	_push_undo()
	_working_profile = GameConfig.DEFAULT_JEDI_PROFILE.duplicate(true)
	_refresh_ui_values()
	_rebuild_preview()


func _on_cancel_pressed() -> void:
	_working_profile = _initial_profile.duplicate(true)
	_working_trooper_skin = _initial_trooper_skin
	_working_randomize_npcs = _initial_randomize_npcs
	_working_npc_jedi_no_robes = _initial_npc_jedi_no_robes
	if embedded_mode:
		closed.emit(false)
	else:
		get_tree().change_scene_to_file(MAIN_MENU_SCENE)


# ------------------------------------------------------------------------------
# Live 3D Rotating Studio Stage
# ------------------------------------------------------------------------------

func _build_3d_studio() -> void:
	var vp_container := get_node_or_null("StudioViewportContainer") as SubViewportContainer
	var vp := get_node_or_null("StudioViewportContainer/StudioViewport") as SubViewport
	if vp_container == null or vp == null:
		vp_container = SubViewportContainer.new()
		vp_container.name = "StudioViewportContainer"
		vp_container.set_anchors_preset(Control.PRESET_FULL_RECT)
		vp_container.stretch = true
		vp_container.mouse_filter = Control.MOUSE_FILTER_IGNORE
		add_child(vp_container)

		vp = SubViewport.new()
		vp.name = "StudioViewport"
		vp.own_world_3d = true
		vp.msaa_3d = Viewport.MSAA_2X
		vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
		vp_container.add_child(vp)

	var studio := Node3D.new()
	studio.name = "Studio3D"
	vp.add_child(studio)

	# Dark Jedi Temple Chamber Studio Environment with AgX, SSAO, SSR & nocturnal sky reflections.
	var world_env := WorldEnvironment.new()
	var env := Environment.new()
	var sky := Sky.new()
	var sky_shader_path := "res://assets/shaders/coruscant_night_sky.gdshader"
	if ResourceLoader.exists(sky_shader_path):
		var sky_sm := ShaderMaterial.new()
		sky_sm.shader = load(sky_shader_path) as Shader
		sky.sky_material = sky_sm
	else:
		var sky_mat := ProceduralSkyMaterial.new()
		sky_mat.sky_top_color = Color(0.014, 0.022, 0.052)
		sky_mat.sky_horizon_color = Color(0.095, 0.062, 0.052)
		sky_mat.ground_bottom_color = Color(0.012, 0.014, 0.024)
		sky_mat.ground_horizon_color = Color(0.06, 0.045, 0.04)
		sky.sky_material = sky_mat
	env.background_mode = Environment.BG_SKY
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_energy = 0.44
	env.reflected_light_source = Environment.REFLECTION_SOURCE_SKY
	env.tonemap_mode = Environment.TONE_MAPPER_AGX
	env.tonemap_exposure = 1.02
	env.tonemap_white = 8.0
	var mobile_studio := GameConfig.is_mobile_renderer()
	env.ssao_enabled = not mobile_studio
	env.ssao_radius = 0.9
	env.ssao_intensity = 1.85
	env.ssr_enabled = not mobile_studio
	env.ssr_max_steps = 32
	env.glow_enabled = true
	env.glow_normalized = true
	env.glow_intensity = 0.62
	env.glow_strength = 0.98
	env.glow_bloom = 0.14
	env.glow_hdr_threshold = 1.2
	env.glow_blend_mode = Environment.GLOW_BLEND_MODE_SCREEN
	env.volumetric_fog_enabled = not mobile_studio
	env.volumetric_fog_density = 0.008
	env.volumetric_fog_albedo = Color(0.18, 0.22, 0.34)
	env.volumetric_fog_length = 24.0
	world_env.environment = env
	studio.add_child(world_env)

	# Cinematic 3-point studio lighting with crisp specular reflections.
	var key_light := DirectionalLight3D.new()
	key_light.light_color = Color(0.86, 0.91, 1.0)
	key_light.light_energy = 0.92
	key_light.light_specular = 0.62
	key_light.shadow_enabled = not mobile_studio
	key_light.directional_shadow_blend_splits = true
	key_light.shadow_blur = 1.4
	key_light.rotation_degrees = Vector3(-32.0, 28.0, 0.0)
	studio.add_child(key_light)

	var warm_rim := OmniLight3D.new()
	warm_rim.light_color = Color(1.0, 0.56, 0.22)
	warm_rim.light_energy = 2.8
	warm_rim.light_specular = 0.75
	warm_rim.omni_range = 8.0
	warm_rim.position = Vector3(-2.1, 2.2, -1.6)
	warm_rim.shadow_enabled = false
	studio.add_child(warm_rim)

	var cool_fill := OmniLight3D.new()
	cool_fill.light_color = Color(0.28, 0.66, 1.0)
	cool_fill.light_energy = 1.65
	cool_fill.light_specular = 0.65
	cool_fill.omni_range = 8.0
	cool_fill.position = Vector3(2.2, 1.5, 1.4)
	cool_fill.shadow_enabled = false
	studio.add_child(cool_fill)

	if DisplayServer.get_name() != "headless":
		var srp := ReflectionProbe.new()
		srp.name = "StudioReflectionProbe"
		srp.position = Vector3(0.0, 1.6, 0.0)
		srp.size = Vector3(12.0, 8.0, 12.0)
		srp.box_projection = true
		srp.ambient_mode = ReflectionProbe.AMBIENT_ENVIRONMENT
		srp.intensity = 0.9
		srp.update_mode = ReflectionProbe.UPDATE_ONCE
		studio.add_child(srp)

		var spark_path := "res://assets/shaders/soft_spark_particle.gdshader"
		if ResourceLoader.exists(spark_path):
			var ash := GPUParticles3D.new()
			ash.name = "StudioAshMotes"
			ash.amount = 36
			ash.lifetime = 5.0
			ash.preprocess = 2.0
			ash.position = Vector3(0.0, 1.4, 0.0)
			ash.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			var pm := ParticleProcessMaterial.new()
			pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
			pm.emission_box_extents = Vector3(2.4, 1.6, 2.4)
			pm.direction = Vector3(0.15, 0.35, 0.0)
			pm.spread = 50.0
			pm.initial_velocity_min = 0.12
			pm.initial_velocity_max = 0.35
			pm.gravity = Vector3(0.0, 0.02, 0.0)
			pm.scale_min = 0.025
			pm.scale_max = 0.055
			var g := Gradient.new()
			g.set_color(0, Color(1.0, 0.65, 0.3, 0.0))
			g.add_point(0.3, Color(1.0, 0.58, 0.24, 0.55))
			g.set_color(g.get_point_count() - 1, Color(0.8, 0.45, 0.2, 0.0))
			var gt := GradientTexture1D.new()
			gt.gradient = g
			pm.color_ramp = gt
			ash.process_material = pm
			var q := QuadMesh.new()
			q.size = Vector2(0.06, 0.06)
			var asm := ShaderMaterial.new()
			asm.shader = load(spark_path) as Shader
			asm.set_shader_parameter("core_intensity", 3.0)
			q.material = asm
			ash.draw_pass_1 = q
			studio.add_child(ash)

	# Camera framed so Jedi stands proudly in the left 58% open space
	_studio_camera = Camera3D.new()
	_studio_camera.name = "StudioCamera"
	_studio_camera.fov = 38.0
	_studio_camera.near = 0.03
	_studio_camera.far = 120.0
	_studio_camera.position = Vector3(0.85, 1.38, 3.65)
	studio.add_child(_studio_camera)
	_studio_camera.look_at(Vector3(0.68, 1.06, 0.0), Vector3.UP)
	_studio_camera.make_current()

	# Multi-tier beveled Temple meditation dais (48 segments)
	_build_studio_pedestal(studio)

	# Rotating turntable holding the Jedi + ignited Lightsaber
	_turntable = Node3D.new()
	_turntable.name = "Turntable"
	_turntable.position = Vector3(0.0, 0.14, 0.0)
	studio.add_child(_turntable)

	_jedi_preview_root = Node3D.new()
	_jedi_preview_root.name = "JediPreviewRoot"
	_turntable.add_child(_jedi_preview_root)

	if ResourceLoader.exists(JEDI_APPEARANCE_SCRIPT):
		var app_script := load(JEDI_APPEARANCE_SCRIPT) as Script
		if app_script != null:
			_jedi_appearance_node = Node3D.new()
			_jedi_appearance_node.name = "JediAppearance"
			_jedi_appearance_node.set_script(app_script)
			_jedi_preview_root.add_child(_jedi_appearance_node)

	_fallback_character_root = Node3D.new()
	_fallback_character_root.name = "FallbackCharacterRoot"
	_jedi_preview_root.add_child(_fallback_character_root)

	# Ignited Lightsaber fallback studio showcase anchor (tilted outward clear of body/head)
	_saber_anchor = Node3D.new()
	_saber_anchor.name = "SaberPreviewAnchor"
	_saber_anchor.position = Vector3(-0.56, 0.98, 0.24)
	_saber_anchor.rotation_degrees = Vector3(14.0, 6.0, 22.0)
	_turntable.add_child(_saber_anchor)

	# 501st Clone Trooper live 3D studio showcase root
	_trooper_preview_root = Node3D.new()
	_trooper_preview_root.name = "TrooperPreviewRoot"
	_trooper_preview_root.visible = false
	_turntable.add_child(_trooper_preview_root)

	# Optional DC-15S carbine showcase anchor nicely framed beside the trooper's right side
	_trooper_blaster_anchor = Node3D.new()
	_trooper_blaster_anchor.name = "DC15SPreviewAnchor"
	_trooper_blaster_anchor.position = Vector3(-0.42, 1.02, 0.24)
	_trooper_blaster_anchor.rotation_degrees = Vector3(22.0, 142.0, -10.0)
	_trooper_preview_root.add_child(_trooper_blaster_anchor)

	# Subtle 501st Cobalt key/rim accent active in trooper preview mode
	_trooper_rim_light = OmniLight3D.new()
	_trooper_rim_light.name = "TrooperRimLight"
	_trooper_rim_light.light_color = Color(0.24, 0.58, 1.0)
	_trooper_rim_light.light_energy = 2.1
	_trooper_rim_light.omni_range = 7.0
	_trooper_rim_light.position = Vector3(-1.35, 1.75, 1.85)
	_trooper_rim_light.shadow_enabled = false
	_trooper_rim_light.visible = false
	studio.add_child(_trooper_rim_light)


func _build_studio_pedestal(parent: Node3D) -> void:
	var dais_path := "res://assets/environment/props/customizer_dais.glb"
	if ResourceLoader.exists(dais_path):
		var dais := _try_instance_glb(dais_path, parent)
		if dais != null:
			dais.name = "CustomizerDais"
			var top_node := dais.find_child("TopSurface", true, false) as Node3D
			dais.position.y = -top_node.position.y if top_node != null else -0.22
			var ring := dais.find_child("*Holo*", true, false) as Node3D
			if ring != null:
				_holo_ring = ring
			return
	push_warning("JediCustomizer: %s missing; waiting for sculpted customizer dais GLB (no primitive cylinder/torus fallback)." % dais_path)


# ------------------------------------------------------------------------------
# Preview Rebuilding (Jedi + Lightsaber OR 501st Clone Trooper + DC-15S)
# ------------------------------------------------------------------------------

func _rebuild_active_preview() -> void:
	if _mode == "trooper":
		_rebuild_trooper_preview()
	else:
		_rebuild_preview()


func _rebuild_preview() -> void:
	if DisplayServer.get_name() == "headless":
		return

	_clear_children(_fallback_character_root)
	var appearance_populated := false
	var using_real_jedi_saber := false

	if is_instance_valid(_jedi_appearance_node):
		if "show_lightsaber" in _jedi_appearance_node:
			_jedi_appearance_node.set("show_lightsaber", true)
		if _jedi_appearance_node.has_method("apply_profile"):
			_jedi_appearance_node.call("apply_profile", _working_profile)
		elif _jedi_appearance_node.has_method("apply_customization"):
			_jedi_appearance_node.call("apply_customization", _working_profile)
		appearance_populated = _has_any_mesh(_jedi_appearance_node)
		var is_fallback_body := ("using_fallback_body" in _jedi_appearance_node and bool(_jedi_appearance_node.get("using_fallback_body")))
		if appearance_populated and not is_fallback_body:
			using_real_jedi_saber = true
			_apply_preview_idle_pose(_jedi_appearance_node, JEDI_ANIM_LIB_PATH, "jedi_idle_ready")
		elif "show_lightsaber" in _jedi_appearance_node:
			_jedi_appearance_node.set("show_lightsaber", false)
			if _jedi_appearance_node.has_method("apply_profile"):
				_jedi_appearance_node.call("apply_profile", _working_profile)

	if not appearance_populated:
		_build_direct_or_fallback_jedi()

	if is_instance_valid(_saber_anchor):
		if using_real_jedi_saber:
			_saber_anchor.visible = false
			_clear_children(_saber_anchor)
		else:
			_saber_anchor.visible = (_mode != "trooper")
			_rebuild_lightsaber_preview()


func _rebuild_trooper_preview() -> void:
	if DisplayServer.get_name() == "headless":
		return
	if not is_instance_valid(_trooper_preview_root):
		return

	var skin_entry: Dictionary = GameConfig.get_clone_skin_entry(_working_trooper_skin)
	var target_glb: String = TrooperController.resolve_skin_glb_path(skin_entry)

	if _trooper_model_node == null or not is_instance_valid(_trooper_model_node) or target_glb != _trooper_model_glb:
		if _trooper_model_node != null and is_instance_valid(_trooper_model_node):
			if _trooper_model_node.get_parent() != null:
				_trooper_model_node.get_parent().remove_child(_trooper_model_node)
			_trooper_model_node.queue_free()
		_trooper_model_node = null
		_trooper_preview_rifle = null
		_trooper_preview_skel = null

		var used_glb := target_glb
		var model: Node3D = TrooperController.instantiate_clone_skin_model(target_glb)
		if model == null and target_glb != CLONE_BASE_GLB_PATH:
			used_glb = CLONE_BASE_GLB_PATH
			model = TrooperController.instantiate_clone_skin_model(CLONE_BASE_GLB_PATH)
		if model != null:
			model.name = "CloneTrooperPreview"
			_trooper_preview_root.add_child(model)
			_trooper_model_node = model
			_trooper_model_glb = used_glb

	var mounted_in_hand := false
	if _trooper_model_node != null and is_instance_valid(_trooper_model_node):
		TrooperController.apply_skin_textures_to(_trooper_model_node, skin_entry)
		_apply_preview_idle_pose(_trooper_model_node, TROOPER_ANIM_LIB_PATH, "trooper_idle_rifle")
		mounted_in_hand = _mount_trooper_preview_rifle(_trooper_model_node)

	if is_instance_valid(_trooper_blaster_anchor):
		if mounted_in_hand:
			_trooper_blaster_anchor.visible = false
			_clear_children(_trooper_blaster_anchor)
		else:
			_trooper_blaster_anchor.visible = true
			if _trooper_blaster_anchor.get_child_count() == 0:
				var blaster := _try_instance_glb(DC15S_GLB_PATH, _trooper_blaster_anchor)
				if blaster != null:
					blaster.name = "DC15SPreview"


func _find_first_skeleton_in(node: Node) -> Skeleton3D:
	if node is Skeleton3D:
		return node as Skeleton3D
	for child in node.get_children():
		var found := _find_first_skeleton_in(child)
		if found != null:
			return found
	return null


func _load_cached_preview_anim(anim_glb_path: String, clip_name: String) -> Animation:
	var key := "%s::%s" % [anim_glb_path, clip_name.to_lower()]
	if _preview_anim_cache.has(key):
		return _preview_anim_cache[key] as Animation
	if not ResourceLoader.exists(anim_glb_path):
		return null
	var scene := load(anim_glb_path) as PackedScene
	if scene == null:
		return null
	var inst := scene.instantiate()
	if inst == null:
		return null
	var found_anim: Animation = null
	var players := inst.find_children("*", "AnimationPlayer", true, false)
	if inst is AnimationPlayer:
		players.push_front(inst)
	var target_low := clip_name.to_lower()
	for p in players:
		var ap := p as AnimationPlayer
		if ap == null:
			continue
		for lib_name in ap.get_animation_library_list():
			var lib := ap.get_animation_library(lib_name)
			if lib == null:
				continue
			for aname in lib.get_animation_list():
				if String(aname).to_lower() == target_low or String(aname).to_lower().ends_with(target_low):
					found_anim = lib.get_animation(aname).duplicate(true) as Animation
					break
			if found_anim != null:
				break
		if found_anim != null:
			break
	inst.free()
	if found_anim != null:
		_preview_anim_cache[key] = found_anim
	return found_anim


func _apply_preview_idle_pose(root_node: Node3D, anim_glb_path: String, clip_name: String) -> bool:
	if root_node == null or not is_instance_valid(root_node):
		return false
	var skel := _find_first_skeleton_in(root_node)
	if skel == null:
		return false
	var src_anim := _load_cached_preview_anim(anim_glb_path, clip_name)
	if src_anim == null:
		return false

	var skel_rel := String(root_node.get_path_to(skel))
	var retargeted := src_anim.duplicate(true) as Animation
	retargeted.loop_mode = Animation.LOOP_LINEAR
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

	var ap := root_node.get_node_or_null("PreviewAnimPlayer") as AnimationPlayer
	if ap == null:
		ap = AnimationPlayer.new()
		ap.name = "PreviewAnimPlayer"
		root_node.add_child(ap)
		ap.root_node = NodePath("..")
	var lib: AnimationLibrary = ap.get_animation_library("") if ap.has_animation_library("") else AnimationLibrary.new()
	if not ap.has_animation_library(""):
		ap.add_animation_library("", lib)
	if lib.has_animation(clip_name):
		lib.remove_animation(clip_name)
	lib.add_animation(clip_name, retargeted)
	ap.play(clip_name)
	ap.advance(0.18)
	return true


func _mount_trooper_preview_rifle(model_root: Node3D) -> bool:
	var skel := _find_first_skeleton_in(model_root)
	if skel == null or skel.find_bone("RightHand") < 0:
		return false
	_trooper_preview_skel = skel
	var old_att := skel.get_node_or_null("PreviewRightHandAttach")
	if old_att != null:
		old_att.queue_free()
	var existing := model_root.get_node_or_null("DC15SPreview") as Node3D
	if existing != null and is_instance_valid(existing):
		_trooper_preview_rifle = existing
		_sync_trooper_preview_rifle()
		return true
	var blaster := _try_instance_glb(DC15S_GLB_PATH, model_root)
	if blaster == null:
		return false
	blaster.name = "DC15SPreview"
	_trooper_preview_rifle = blaster
	_sync_trooper_preview_rifle()
	return true


func _sync_trooper_preview_rifle() -> void:
	if _trooper_preview_rifle == null or not is_instance_valid(_trooper_preview_rifle):
		return
	if _trooper_preview_skel == null or not is_instance_valid(_trooper_preview_skel) or not _trooper_preview_skel.is_inside_tree():
		return
	var skel_up := _trooper_preview_skel.global_basis.y
	var skel_fwd := _trooper_preview_skel.global_basis.z
	var res: Dictionary = TrooperController.compute_two_hand_rifle_transform(_trooper_preview_skel, skel_up, skel_fwd)
	if bool(res.get("valid", false)):
		_trooper_preview_rifle.global_transform = res["transform"] as Transform3D
		return
	var r_info: Dictionary = TrooperController.compute_hand_palm_world(_trooper_preview_skel, true)
	if bool(r_info.get("valid", false)):
		var b := Basis.looking_at((skel_fwd + Vector3.DOWN * 0.25).normalized(), Vector3.UP)
		_trooper_preview_rifle.global_transform = Transform3D(b, (r_info["pos"] as Vector3) - b * TrooperController.DC15S_GRIP_LOCAL)


func _build_direct_or_fallback_jedi() -> void:
	var body_entry := GameConfig.find_entry(GameConfig.BODY_CATALOG, str(_working_profile.get("body", "male")))
	var head_entry := GameConfig.find_entry(GameConfig.HEAD_CATALOG, str(_working_profile.get("head", "human_male_a")))
	var wear_robe := bool(_working_profile.get("wear_robe", true))
	var hood_entry := GameConfig.find_entry(GameConfig.HOOD_CATALOG, str(_working_profile.get("hood", "up")))
	var tint_idx := clampi(int(_working_profile.get("robe_tint_index", 0)), 0, GameConfig.ROBE_TINTS.size() - 1)
	var robe_tint: Color = GameConfig.ROBE_TINTS[tint_idx]

	var loaded_body := _try_instance_glb(str(body_entry["path"]), _fallback_character_root)
	var loaded_head := _try_instance_glb(str(head_entry["path"]), _fallback_character_root)
	var hood_path := str(hood_entry.get("path", ""))
	var loaded_hood: Node3D = null
	if wear_robe and not hood_path.is_empty():
		loaded_hood = _try_instance_glb(hood_path, _fallback_character_root)

	if loaded_body != null:
		_apply_tint_to_meshes(loaded_body, robe_tint)
	if loaded_hood != null:
		_apply_tint_to_meshes(loaded_hood, robe_tint)

	if loaded_body == null and loaded_head == null:
		push_error("JediCustomizer: Jedi body/head GLBs missing (%s / %s)." % [str(body_entry["path"]), str(head_entry["path"])])
		if is_instance_valid(_lbl_missing_asset):
			_lbl_missing_asset.text = "Missing Jedi character GLB asset."
			_lbl_missing_asset.visible = true
	elif is_instance_valid(_lbl_missing_asset):
		_lbl_missing_asset.visible = false


func _try_instance_glb(path: String, parent: Node3D) -> Node3D:
	if not ResourceLoader.exists(path):
		return null
	var packed := load(path) as PackedScene
	if packed == null:
		return null
	var inst := packed.instantiate() as Node3D
	if inst != null:
		parent.add_child(inst)
	return inst


func _apply_tint_to_meshes(root: Node, tint: Color) -> void:
	if root is MeshInstance3D:
		var mi := root as MeshInstance3D
		if mi.mesh != null:
			for s in mi.mesh.get_surface_count():
				var mat := mi.get_active_material(s)
				if mat is StandardMaterial3D:
					var dup := mat.duplicate() as StandardMaterial3D
					dup.albedo_color = dup.albedo_color * tint
					mi.set_surface_override_material(s, dup)
	for child in root.get_children():
		_apply_tint_to_meshes(child, tint)


func _build_stylized_jedi_mannequin(body_entry: Dictionary, head_entry: Dictionary, hood_entry: Dictionary, robe_tint: Color, wear_robe: bool = true) -> void:
	# Clean layered sculpted mannequin fallback shown only until Blender character GLBs land
	var is_female := str(body_entry["id"]) == "female"
	var shoulder_scale := 0.88 if is_female else 1.0

	var outer_robe_mat := StandardMaterial3D.new()
	outer_robe_mat.albedo_color = Color(0.24, 0.16, 0.11) * robe_tint
	outer_robe_mat.roughness = 0.85

	var tunic_mat := StandardMaterial3D.new()
	tunic_mat.albedo_color = Color(0.62, 0.54, 0.44) * robe_tint
	tunic_mat.roughness = 0.78

	var belt_mat := StandardMaterial3D.new()
	belt_mat.albedo_color = Color(0.16, 0.10, 0.06)
	belt_mat.roughness = 0.45
	belt_mat.metallic = 0.25

	var skin_mat := StandardMaterial3D.new()
	var species := str(head_entry.get("species", "human"))
	match species:
		"twilek":
			skin_mat.albedo_color = Color(0.28, 0.56, 0.76)
		"zabrak":
			skin_mat.albedo_color = Color(0.62, 0.34, 0.24)
		"togruta":
			skin_mat.albedo_color = Color(0.84, 0.44, 0.20)
		"keldor":
			skin_mat.albedo_color = Color(0.56, 0.38, 0.28)
		_:
			skin_mat.albedo_color = Color(0.76, 0.60, 0.49)
	skin_mat.roughness = 0.55

	# Lower draped robe skirt (omitted when wearing tunic only)
	if wear_robe:
		var skirt := MeshInstance3D.new()
		var skirt_mesh := CylinderMesh.new()
		skirt_mesh.top_radius = 0.19 * shoulder_scale
		skirt_mesh.bottom_radius = 0.34
		skirt_mesh.height = 0.96
		skirt_mesh.radial_segments = 24
		skirt.mesh = skirt_mesh
		skirt.position = Vector3(0.0, 0.48, 0.0)
		skirt.material_override = outer_robe_mat
		_fallback_character_root.add_child(skirt)

	# Upper tunic torso
	var torso := MeshInstance3D.new()
	var torso_mesh := CylinderMesh.new()
	torso_mesh.top_radius = 0.23 * shoulder_scale
	torso_mesh.bottom_radius = 0.17 * shoulder_scale
	torso_mesh.height = 0.56
	torso_mesh.radial_segments = 24
	torso.mesh = torso_mesh
	torso.position = Vector3(0.0, 1.22, 0.0)
	torso.material_override = tunic_mat
	_fallback_character_root.add_child(torso)

	# Jedi utility belt
	var belt := MeshInstance3D.new()
	var belt_mesh := CylinderMesh.new()
	belt_mesh.top_radius = 0.195 * shoulder_scale
	belt_mesh.bottom_radius = 0.195 * shoulder_scale
	belt_mesh.height = 0.10
	belt_mesh.radial_segments = 24
	belt.mesh = belt_mesh
	belt.position = Vector3(0.0, 0.98, 0.0)
	belt.material_override = belt_mat
	_fallback_character_root.add_child(belt)

	# Cloak shoulder mantle (omitted when wearing tunic only)
	if wear_robe:
		var mantle := MeshInstance3D.new()
		var mantle_mesh := CylinderMesh.new()
		mantle_mesh.top_radius = 0.16
		mantle_mesh.bottom_radius = 0.29 * shoulder_scale
		mantle_mesh.height = 0.24
		mantle_mesh.radial_segments = 24
		mantle.mesh = mantle_mesh
		mantle.position = Vector3(0.0, 1.42, -0.02)
		mantle.material_override = outer_robe_mat
		_fallback_character_root.add_child(mantle)

	# Sculpted Head
	var head := MeshInstance3D.new()
	var head_mesh := SphereMesh.new()
	head_mesh.radius = 0.125
	head_mesh.height = 0.26
	head_mesh.radial_segments = 24
	head_mesh.rings = 16
	head.mesh = head_mesh
	head.position = Vector3(0.0, 1.66, 0.01)
	head.material_override = skin_mat
	_fallback_character_root.add_child(head)

	# Hood Up or Hood Down collar (omitted when wearing tunic only or No Hood)
	if wear_robe and str(hood_entry["id"]) != "none":
		var hood := MeshInstance3D.new()
		if str(hood_entry["id"]) == "up":
			var hood_mesh := SphereMesh.new()
			hood_mesh.radius = 0.165
			hood_mesh.height = 0.34
			hood_mesh.radial_segments = 24
			hood_mesh.rings = 16
			hood.mesh = hood_mesh
			hood.position = Vector3(0.0, 1.68, -0.04)
		else:
			var collar_mesh := TorusMesh.new()
			collar_mesh.inner_radius = 0.12
			collar_mesh.outer_radius = 0.21
			collar_mesh.rings = 24
			collar_mesh.ring_segments = 12
			hood.mesh = collar_mesh
			hood.position = Vector3(0.0, 1.52, -0.03)
		hood.material_override = outer_robe_mat
		_fallback_character_root.add_child(hood)


func _rebuild_lightsaber_preview() -> void:
	_clear_children(_saber_anchor)

	var hilt_id := str(_working_profile.get("hilt", "guardian"))
	var hilt_entry := GameConfig.find_entry(GameConfig.HILT_CATALOG, hilt_id)
	var blade_id := str(_working_profile.get("blade_color", "blue"))
	var blade_col: Color = GameConfig.get_blade_color(blade_id)

	var hilt_root := _try_instance_glb(str(hilt_entry["path"]), _saber_anchor)
	var emitter_pos := Vector3(0.0, 0.136, 0.0)
	if hilt_root == null:
		push_error("JediCustomizer: lightsaber hilt GLB missing: %s" % str(hilt_entry["path"]))
		return
	else:
		var emitter_node := hilt_root.find_child("Emitter", true, false) as Node3D
		if emitter_node != null:
			emitter_pos = emitter_node.position

	# Ignited Glowing Plasma Blade via lightsaber_blade.gdshader
	var blade_mi := MeshInstance3D.new()
	blade_mi.name = "IgnitedBlade"
	var blade_mesh := CapsuleMesh.new()
	blade_mesh.radius = 0.020
	blade_mesh.height = 1.06
	blade_mesh.radial_segments = 24
	blade_mesh.rings = 8
	blade_mi.mesh = blade_mesh
	blade_mi.position = emitter_pos + Vector3(0.0, blade_mesh.height * 0.5 - 0.015, 0.0)
	blade_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF

	if ResourceLoader.exists(BLADE_SHADER_PATH):
		_blade_material = ShaderMaterial.new()
		_blade_material.shader = load(BLADE_SHADER_PATH) as Shader
		_blade_material.set_shader_parameter("blade_color", blade_col)
		_blade_material.set_shader_parameter("core_intensity", 10.5)
		_blade_material.set_shader_parameter("edge_intensity", 4.6)
		_blade_material.set_shader_parameter("ignition", 1.0)
		blade_mi.material_override = _blade_material
	else:
		var std := StandardMaterial3D.new()
		std.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		std.albedo_color = blade_col.lerp(Color.WHITE, 0.55)
		std.emission_enabled = true
		std.emission = blade_col
		std.emission_energy_multiplier = 7.5
		blade_mi.material_override = std
	_saber_anchor.add_child(blade_mi)

	# Real dynamic saber glow light illuminating the Jedi's robes and studio dais
	_blade_light = OmniLight3D.new()
	_blade_light.name = "SaberBladeLight"
	_blade_light.light_color = blade_col
	_blade_light.light_energy = 2.8
	_blade_light.omni_range = 4.6
	_blade_light.position = Vector3(0.0, 0.65, 0.0)
	_blade_light.shadow_enabled = false
	_saber_anchor.add_child(_blade_light)


func _build_machined_hilt_fallback(hilt_id: String) -> void:
	var chrome_mat := StandardMaterial3D.new()
	chrome_mat.albedo_color = Color(0.76, 0.78, 0.82)
	chrome_mat.metallic = 0.92
	chrome_mat.roughness = 0.22

	var grip_mat := StandardMaterial3D.new()
	grip_mat.albedo_color = Color(0.09, 0.09, 0.11)
	grip_mat.metallic = 0.35
	grip_mat.roughness = 0.58

	var accent_mat := StandardMaterial3D.new()
	accent_mat.albedo_color = Color(0.76, 0.58, 0.24) if hilt_id in ["master", "consular"] else Color(0.45, 0.48, 0.54)
	accent_mat.metallic = 0.88
	accent_mat.roughness = 0.26

	var body := MeshInstance3D.new()
	var body_cyl := CylinderMesh.new()
	body_cyl.top_radius = 0.020
	body_cyl.bottom_radius = 0.021
	body_cyl.height = 0.24
	body_cyl.radial_segments = 24
	body.mesh = body_cyl
	body.position = Vector3(0.0, 0.02, 0.0)
	body.material_override = grip_mat
	_saber_anchor.add_child(body)

	# Emitter neck & shroud differentiated by hilt style
	var neck := MeshInstance3D.new()
	var neck_cyl := CylinderMesh.new()
	neck_cyl.top_radius = 0.014 if hilt_id == "master" else 0.022
	neck_cyl.bottom_radius = 0.022
	neck_cyl.height = 0.075
	neck_cyl.radial_segments = 24
	neck.mesh = neck_cyl
	neck.position = Vector3(0.0, 0.165, 0.0)
	neck.material_override = accent_mat
	_saber_anchor.add_child(neck)

	var emitter := MeshInstance3D.new()
	var em_cyl := CylinderMesh.new()
	em_cyl.top_radius = 0.030 if hilt_id in ["master", "consular"] else 0.026
	em_cyl.bottom_radius = 0.022
	em_cyl.height = 0.04
	em_cyl.radial_segments = 24
	emitter.mesh = em_cyl
	emitter.position = Vector3(0.0, 0.21, 0.0)
	emitter.material_override = chrome_mat
	_saber_anchor.add_child(emitter)

	var pommel := MeshInstance3D.new()
	var pom_cyl := CylinderMesh.new()
	pom_cyl.top_radius = 0.023
	pom_cyl.bottom_radius = 0.020
	pom_cyl.height = 0.045
	pom_cyl.radial_segments = 24
	pommel.mesh = pom_cyl
	pommel.position = Vector3(0.0, -0.11, 0.0)
	pommel.material_override = chrome_mat
	_saber_anchor.add_child(pommel)


func _has_any_mesh(node: Node) -> bool:
	if node is MeshInstance3D and (node as MeshInstance3D).mesh != null:
		return true
	for child in node.get_children():
		if _has_any_mesh(child):
			return true
	return false


func _clear_children(node: Node) -> void:
	for child in node.get_children():
		child.queue_free()


# ------------------------------------------------------------------------------
# Right-Side Sleek Obsidian Selector Panel (Gamepad + Mouse Friendly)
# ------------------------------------------------------------------------------

func _build_ui() -> void:
	# Top-left stage header
	_stage_title = Label.new()
	_stage_title.text = "JEDI KNIGHT ARCHIVES  •  LIVE PREVIEW"
	_stage_title.set_anchors_preset(Control.PRESET_TOP_LEFT)
	_stage_title.offset_left = 36.0
	_stage_title.offset_top = 28.0
	_stage_title.add_theme_font_size_override("font_size", 13)
	_stage_title.add_theme_color_override("font_color", COL_CYAN)
	add_child(_stage_title)

	_lbl_missing_asset = Label.new()
	_lbl_missing_asset.visible = false
	_lbl_missing_asset.set_anchors_preset(Control.PRESET_TOP_LEFT)
	_lbl_missing_asset.offset_left = 36.0
	_lbl_missing_asset.offset_top = 52.0
	_lbl_missing_asset.add_theme_font_size_override("font_size", 13)
	_lbl_missing_asset.add_theme_color_override("font_color", Color(1.0, 0.45, 0.35))
	add_child(_lbl_missing_asset)

	# Bottom-left turntable rotation toolbar
	var spin_bar := HBoxContainer.new()
	spin_bar.set_anchors_preset(Control.PRESET_BOTTOM_LEFT)
	spin_bar.offset_left = 36.0
	spin_bar.offset_top = -66.0
	spin_bar.offset_right = 400.0
	spin_bar.offset_bottom = -26.0
	spin_bar.add_theme_constant_override("separation", 8)
	add_child(spin_bar)

	var btn_rot_l := _make_small_btn("< Rotate", COL_GOLD_DIM)
	btn_rot_l.pressed.connect(func(): _rotate_manual(-0.45))
	spin_bar.add_child(btn_rot_l)

	_btn_auto_spin = _make_small_btn("Auto-Spin: ON", COL_CYAN)
	_btn_auto_spin.pressed.connect(_toggle_auto_spin)
	spin_bar.add_child(_btn_auto_spin)

	var btn_rot_r := _make_small_btn("Rotate >", COL_GOLD_DIM)
	btn_rot_r.pressed.connect(func(): _rotate_manual(0.45))
	spin_bar.add_child(btn_rot_r)

	# Right-Side Selector Panel
	var panel := PanelContainer.new()
	panel.name = "CustomizerPanel"
	panel.set_anchors_preset(Control.PRESET_RIGHT_WIDE)
	panel.offset_left = -496.0
	panel.offset_top = 28.0
	panel.offset_right = -32.0
	panel.offset_bottom = -28.0
	panel.add_theme_stylebox_override("panel", _make_panel_style(COL_PANEL, COL_GOLD_DIM, 3))
	add_child(panel)

	var outer := VBoxContainer.new()
	outer.add_theme_constant_override("separation", 10)
	panel.add_child(outer)

	# Sleek Top Mode Switcher: [ JEDI APPEARANCE ] | [ 501ST TROOPER SKIN ]
	var mode_bar := HBoxContainer.new()
	mode_bar.name = "ModeSwitcher"
	mode_bar.add_theme_constant_override("separation", 8)
	outer.add_child(mode_bar)

	_btn_mode_jedi = _make_mode_tab_btn("JEDI APPEARANCE")
	_btn_mode_jedi.pressed.connect(func(): _on_mode_tab_pressed("jedi"))
	mode_bar.add_child(_btn_mode_jedi)

	_btn_mode_trooper = _make_mode_tab_btn("501ST TROOPER SKIN")
	_btn_mode_trooper.pressed.connect(func(): _on_mode_tab_pressed("trooper"))
	mode_bar.add_child(_btn_mode_trooper)

	_panel_title = Label.new()
	_panel_title.text = "CUSTOMIZE JEDI"
	_panel_title.add_theme_font_size_override("font_size", 22)
	_panel_title.add_theme_color_override("font_color", COL_GOLD)
	outer.add_child(_panel_title)

	_panel_sub = Label.new()
	_panel_sub.text = "Single-blade Temple Guardian configuration  •  Right Stick or Drag to rotate"
	_panel_sub.add_theme_font_size_override("font_size", 11)
	_panel_sub.add_theme_color_override("font_color", COL_MUTED)
	outer.add_child(_panel_sub)

	outer.add_child(_make_divider())

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	scroll.follow_focus = true
	outer.add_child(scroll)

	var scroll_stack := VBoxContainer.new()
	scroll_stack.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(scroll_stack)

	# --- JEDI APPEARANCE FIELDS ---
	_jedi_fields = VBoxContainer.new()
	_jedi_fields.name = "JediFields"
	_jedi_fields.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_jedi_fields.add_theme_constant_override("separation", 12)
	scroll_stack.add_child(_jedi_fields)

	# 1. Body selector
	var body_row := _add_cycle_selector(_jedi_fields, "BODY TYPE (%d)" % GameConfig.BODY_CATALOG.size(), func(dir: int): _cycle_catalog("body", GameConfig.BODY_CATALOG, dir))
	_lbl_body_val = body_row["label"]
	_first_focus_btn = body_row["next_btn"]

	# 2. Jedi Head selector (4 canon + 6 CC0 MakeHuman heads)
	var head_row := _add_cycle_selector(_jedi_fields, "JEDI HEAD (%d)" % GameConfig.HEAD_CATALOG.size(), func(dir: int): _cycle_catalog("head", GameConfig.HEAD_CATALOG, dir))
	_lbl_head_val = head_row["label"]
	_lbl_head_species = Label.new()
	_lbl_head_species.add_theme_font_size_override("font_size", 11)
	_lbl_head_species.add_theme_color_override("font_color", COL_CYAN)
	_jedi_fields.add_child(_lbl_head_species)

	# 2b. Modular Hairstyle selector (8 options) & 6 Hair Color swatches
	var hair_row := _add_cycle_selector(_jedi_fields, "HAIRSTYLE (%d)" % GameConfig.HAIR_CATALOG.size(), func(dir: int): _cycle_catalog("hair", GameConfig.HAIR_CATALOG, dir))
	_lbl_hair_val = hair_row["label"]
	_btn_hair_prev = hair_row["prev_btn"]
	_btn_hair_next = hair_row["next_btn"]
	_lbl_hair_hint = Label.new()
	_lbl_hair_hint.add_theme_font_size_override("font_size", 11)
	_lbl_hair_hint.add_theme_color_override("font_color", COL_MUTED)
	_jedi_fields.add_child(_lbl_hair_hint)

	var hair_col_row := HBoxContainer.new()
	hair_col_row.add_theme_constant_override("separation", 6)
	_jedi_fields.add_child(hair_col_row)
	_hair_swatch_btns.clear()
	for hi in GameConfig.HAIR_COLORS.size():
		var hcol: Color = GameConfig.HAIR_COLORS[hi]
		var hsw := Button.new()
		hsw.custom_minimum_size = Vector2(0, 26)
		hsw.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		hsw.focus_mode = Control.FOCUS_ALL
		hsw.tooltip_text = str(GameConfig.HAIR_COLOR_NAMES[hi]) if hi < GameConfig.HAIR_COLOR_NAMES.size() else ("Hair Color %d" % (hi + 1))
		hsw.pressed.connect(func(): _select_hair_color(hi))
		_style_swatch_button(hsw, hcol, false)
		hair_col_row.add_child(hsw)
		_hair_swatch_btns.append(hsw)

	# 3. Outer Robe (Full Cloak / Tunic Only)
	var robe_mode_row := _add_cycle_selector(_jedi_fields, "OUTER ROBE", func(_dir: int): _toggle_wear_robe())
	_lbl_robe_val = robe_mode_row["label"]

	# 4. Hood Up / Down / No Hood
	var hood_row := _add_cycle_selector(_jedi_fields, "JEDI HOOD", func(dir: int): _cycle_catalog("hood", GameConfig.HOOD_CATALOG, dir))
	_lbl_hood_val = hood_row["label"]
	_btn_hood_prev = hood_row["prev_btn"]
	_btn_hood_next = hood_row["next_btn"]

	# 5. Robe & Tunic Shade Swatches (5 browns)
	var robe_lbl := Label.new()
	robe_lbl.text = "ROBE & TUNIC SHADE"
	robe_lbl.add_theme_font_size_override("font_size", 11)
	robe_lbl.add_theme_color_override("font_color", COL_MUTED)
	_jedi_fields.add_child(robe_lbl)

	var robe_row := HBoxContainer.new()
	robe_row.add_theme_constant_override("separation", 8)
	_jedi_fields.add_child(robe_row)
	_robe_swatch_btns.clear()
	for i in GameConfig.ROBE_TINTS.size():
		var tint: Color = GameConfig.ROBE_TINTS[i]
		var sw := Button.new()
		sw.custom_minimum_size = Vector2(0, 32)
		sw.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		sw.focus_mode = Control.FOCUS_ALL
		sw.tooltip_text = "Robe Shade %d" % (i + 1)
		var display_col := Color(0.32, 0.21, 0.14) * tint
		sw.pressed.connect(func(): _select_robe_tint(i))
		_style_swatch_button(sw, display_col, false)
		robe_row.add_child(sw)
		_robe_swatch_btns.append(sw)

	_jedi_fields.add_child(_make_divider())

	# 5. Lightsaber Hilt selector (4)
	var hilt_row := _add_cycle_selector(_jedi_fields, "LIGHTSABER HILT (4)", func(dir: int): _cycle_catalog("hilt", GameConfig.HILT_CATALOG, dir))
	_lbl_hilt_val = hilt_row["label"]

	# 6. Lightsaber Blade Color selector (5)
	var blade_header := HBoxContainer.new()
	_jedi_fields.add_child(blade_header)
	var blade_title := Label.new()
	blade_title.text = "BLADE COLOR"
	blade_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	blade_title.add_theme_font_size_override("font_size", 11)
	blade_title.add_theme_color_override("font_color", COL_MUTED)
	blade_header.add_child(blade_title)

	_lbl_blade_val = Label.new()
	_lbl_blade_val.add_theme_font_size_override("font_size", 12)
	_lbl_blade_val.add_theme_color_override("font_color", COL_GOLD)
	blade_header.add_child(_lbl_blade_val)

	var blade_grid := HBoxContainer.new()
	blade_grid.add_theme_constant_override("separation", 8)
	_jedi_fields.add_child(blade_grid)
	_blade_color_btns.clear()
	for entry in GameConfig.BLADE_COLOR_WEIGHTS:
		var cid: String = str(entry["id"])
		var col: Color = entry["color"]
		var b_btn := Button.new()
		b_btn.text = cid.capitalize()
		b_btn.custom_minimum_size = Vector2(0, 38)
		b_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		b_btn.focus_mode = Control.FOCUS_ALL
		b_btn.add_theme_font_size_override("font_size", 12)
		b_btn.pressed.connect(func(): _select_blade_color(cid))
		_style_blade_button(b_btn, col, false)
		blade_grid.add_child(b_btn)
		_blade_color_btns.append(b_btn)

	_jedi_fields.add_child(_make_divider())

	_btn_npc_jedi_no_robes = CheckButton.new()
	_btn_npc_jedi_no_robes.name = "NpcJediNoRobesToggle"
	_btn_npc_jedi_no_robes.text = "AI Jedi Wear No Outer Robes"
	_btn_npc_jedi_no_robes.button_pressed = _working_npc_jedi_no_robes
	_btn_npc_jedi_no_robes.custom_minimum_size = Vector2(0, 42)
	_btn_npc_jedi_no_robes.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_btn_npc_jedi_no_robes.focus_mode = Control.FOCUS_ALL
	_btn_npc_jedi_no_robes.add_theme_font_size_override("font_size", 13)
	_btn_npc_jedi_no_robes.add_theme_color_override("font_color", COL_TEXT)
	_btn_npc_jedi_no_robes.add_theme_color_override("font_pressed_color", Color.WHITE)
	_btn_npc_jedi_no_robes.add_theme_color_override("font_focus_color", COL_GOLD)
	_btn_npc_jedi_no_robes.add_theme_stylebox_override("normal", _make_btn_style(COL_CARD, Color(COL_GOLD.r, COL_GOLD.g, COL_GOLD.b, 0.45), 1))
	_btn_npc_jedi_no_robes.add_theme_stylebox_override("hover", _make_btn_style(COL_HOVER, COL_CYAN, 2))
	_btn_npc_jedi_no_robes.add_theme_stylebox_override("pressed", _make_btn_style(Color(0.14, 0.12, 0.06, 0.96), COL_GOLD, 2))
	_btn_npc_jedi_no_robes.add_theme_stylebox_override("focus", _make_btn_style(COL_HOVER, COL_GOLD, 2))
	_btn_npc_jedi_no_robes.toggled.connect(_on_npc_jedi_no_robes_toggled)
	_jedi_fields.add_child(_btn_npc_jedi_no_robes)

	var npc_robe_hint := Label.new()
	npc_robe_hint.text = "When enabled, all AI Jedi fight in tunics without outer cloaks."
	npc_robe_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	npc_robe_hint.add_theme_font_size_override("font_size", 11)
	npc_robe_hint.add_theme_color_override("font_color", COL_MUTED)
	_jedi_fields.add_child(npc_robe_hint)

	# --- 501ST CLONE TROOPER SKIN FIELDS ---
	_trooper_fields = VBoxContainer.new()
	_trooper_fields.name = "TrooperFields"
	_trooper_fields.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_trooper_fields.add_theme_constant_override("separation", 10)
	_trooper_fields.visible = false
	scroll_stack.add_child(_trooper_fields)

	var skin_hdr := HBoxContainer.new()
	_trooper_fields.add_child(skin_hdr)

	var skin_cap := Label.new()
	skin_cap.text = "PHASE II 501ST LEGION SKINS (%d)" % GameConfig.CLONE_SKIN_CATALOG.size()
	skin_cap.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	skin_cap.add_theme_font_size_override("font_size", 11)
	skin_cap.add_theme_color_override("font_color", COL_MUTED)
	skin_hdr.add_child(skin_cap)

	_lbl_trooper_active = Label.new()
	_lbl_trooper_active.add_theme_font_size_override("font_size", 11)
	_lbl_trooper_active.add_theme_color_override("font_color", COL_BLUE_501)
	skin_hdr.add_child(_lbl_trooper_active)

	_trooper_skin_btns.clear()
	_first_trooper_focus_btn = null
	for entry in GameConfig.CLONE_SKIN_CATALOG:
		var sid: String = str(entry["id"])
		var callsign: String = str(entry.get("callsign", "CT-501"))
		var sname: String = str(entry.get("name", sid))
		var label_text := sname if sname.begins_with(callsign) else "%s  •  %s" % [callsign, sname]
		var s_btn := Button.new()
		s_btn.name = "SkinBtn_%s" % sid
		s_btn.text = label_text
		s_btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
		s_btn.custom_minimum_size = Vector2(0, 40)
		s_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		s_btn.focus_mode = Control.FOCUS_ALL
		s_btn.add_theme_font_size_override("font_size", 13)
		s_btn.pressed.connect(func(): _select_trooper_skin(sid))
		_style_trooper_skin_button(s_btn, false)
		_trooper_fields.add_child(s_btn)
		_trooper_skin_btns.append(s_btn)
		if _first_trooper_focus_btn == null:
			_first_trooper_focus_btn = s_btn

	_lbl_trooper_asset_status = Label.new()
	_lbl_trooper_asset_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_lbl_trooper_asset_status.add_theme_font_size_override("font_size", 11)
	_lbl_trooper_asset_status.add_theme_color_override("font_color", COL_CYAN)
	_trooper_fields.add_child(_lbl_trooper_asset_status)

	_trooper_fields.add_child(_make_divider())

	var squad_cap := Label.new()
	squad_cap.text = "SQUAD DEPLOYMENT OPTIONS"
	squad_cap.add_theme_font_size_override("font_size", 11)
	squad_cap.add_theme_color_override("font_color", COL_MUTED)
	_trooper_fields.add_child(squad_cap)

	_btn_randomize_npcs = CheckButton.new()
	_btn_randomize_npcs.name = "RandomizeNpcSkinsToggle"
	_btn_randomize_npcs.text = "Varied 501st NPC Squad Skins"
	_btn_randomize_npcs.button_pressed = _working_randomize_npcs
	_btn_randomize_npcs.custom_minimum_size = Vector2(0, 42)
	_btn_randomize_npcs.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_btn_randomize_npcs.focus_mode = Control.FOCUS_ALL
	_btn_randomize_npcs.add_theme_font_size_override("font_size", 13)
	_btn_randomize_npcs.add_theme_color_override("font_color", COL_TEXT)
	_btn_randomize_npcs.add_theme_color_override("font_pressed_color", Color.WHITE)
	_btn_randomize_npcs.add_theme_color_override("font_focus_color", COL_GOLD)
	_btn_randomize_npcs.add_theme_stylebox_override("normal", _make_btn_style(COL_CARD, Color(COL_BLUE_501.r, COL_BLUE_501.g, COL_BLUE_501.b, 0.55), 1))
	_btn_randomize_npcs.add_theme_stylebox_override("hover", _make_btn_style(COL_HOVER, COL_BLUE_501, 2))
	_btn_randomize_npcs.add_theme_stylebox_override("pressed", _make_btn_style(Color(0.08, 0.14, 0.26, 0.96), COL_BLUE_501, 2))
	_btn_randomize_npcs.add_theme_stylebox_override("focus", _make_btn_style(COL_HOVER, COL_GOLD, 2))
	_btn_randomize_npcs.toggled.connect(_on_randomize_npcs_toggled)
	_trooper_fields.add_child(_btn_randomize_npcs)

	var squad_hint := Label.new()
	squad_hint.text = "When enabled, AI 501st Clone Troopers deploy using varied armor markings from all 6 skins instead of uniform standard 501st armor."
	squad_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	squad_hint.add_theme_font_size_override("font_size", 11)
	squad_hint.add_theme_color_override("font_color", COL_MUTED)
	_trooper_fields.add_child(squad_hint)

	outer.add_child(_make_divider())

	# Saved Loadouts (3 slots)
	var loadout_lbl := Label.new()
	loadout_lbl.text = "SAVED LOADOUTS (L1/R1 SWITCH TABS · R3 RESET CAM)"
	loadout_lbl.add_theme_font_size_override("font_size", 11)
	loadout_lbl.add_theme_color_override("font_color", COL_MUTED)
	outer.add_child(loadout_lbl)

	var slot_row := HBoxContainer.new()
	slot_row.add_theme_constant_override("separation", 6)
	outer.add_child(slot_row)
	for slot_i in GameConfig.LOADOUT_SLOTS:
		var s_load := _make_small_btn("Load %d" % (slot_i + 1), COL_CYAN)
		s_load.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		s_load.pressed.connect(func():
			var saved := GameConfig.get_loadout(slot_i)
			if not saved.is_empty():
				_push_undo()
				_working_profile = saved
				_refresh_ui_values()
				_rebuild_preview()
		)
		slot_row.add_child(s_load)
		var s_save := _make_small_btn("Save %d" % (slot_i + 1), COL_GOLD_DIM)
		s_save.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		s_save.pressed.connect(func():
			GameConfig.save_loadout(slot_i, _working_profile)
			AudioManager.play_2d("flashlight_click", -9.0)
		)
		slot_row.add_child(s_save)

	# Bottom Action Bar: Undo / Reset / Randomize / Cancel / Save
	var util_row := HBoxContainer.new()
	util_row.add_theme_constant_override("separation", 8)
	outer.add_child(util_row)
	var btn_undo := _make_small_btn("Undo", COL_MUTED)
	btn_undo.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn_undo.pressed.connect(_on_undo_pressed)
	util_row.add_child(btn_undo)
	var btn_reset := _make_small_btn("Reset Default", COL_MUTED)
	btn_reset.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn_reset.pressed.connect(_on_reset_default_pressed)
	util_row.add_child(btn_reset)
	var btn_rand := _make_small_btn("Randomize", COL_CYAN)
	btn_rand.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn_rand.pressed.connect(_on_randomize_pressed)
	util_row.add_child(btn_rand)

	var actions := HBoxContainer.new()
	actions.add_theme_constant_override("separation", 10)
	outer.add_child(actions)

	var btn_cancel := _make_action_btn("Cancel", COL_MUTED)
	btn_cancel.pressed.connect(_on_cancel_pressed)
	actions.add_child(btn_cancel)

	_btn_save = _make_action_btn("Save & Apply" if embedded_mode else "Save & Back", COL_GOLD)
	_btn_save.pressed.connect(_on_save_and_back)
	actions.add_child(_btn_save)

	var pad_hint := Label.new()
	pad_hint.text = "X Confirm  ·  O Back  ·  L1 / R1 Switch Tab"
	pad_hint.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	pad_hint.add_theme_font_size_override("font_size", 11)
	pad_hint.add_theme_color_override("font_color", COL_MUTED)
	outer.add_child(pad_hint)


func _add_cycle_selector(parent: VBoxContainer, caption: String, on_step: Callable) -> Dictionary:
	var cap := Label.new()
	cap.text = caption
	cap.add_theme_font_size_override("font_size", 11)
	cap.add_theme_color_override("font_color", COL_MUTED)
	parent.add_child(cap)

	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	parent.add_child(row)

	var btn_prev := _make_small_btn("<", COL_GOLD_DIM)
	btn_prev.custom_minimum_size = Vector2(44, 36)
	btn_prev.pressed.connect(func(): on_step.call(-1))
	row.add_child(btn_prev)

	var val_box := PanelContainer.new()
	val_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	val_box.add_theme_stylebox_override("panel", _make_btn_style(COL_CARD, Color(0.28, 0.35, 0.48, 0.55), 1))
	row.add_child(val_box)

	var lbl := Label.new()
	lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	lbl.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	lbl.add_theme_font_size_override("font_size", 14)
	lbl.add_theme_color_override("font_color", COL_TEXT)
	val_box.add_child(lbl)

	var btn_next := _make_small_btn(">", COL_GOLD_DIM)
	btn_next.custom_minimum_size = Vector2(44, 36)
	btn_next.pressed.connect(func(): on_step.call(1))
	row.add_child(btn_next)

	return {"prev_btn": btn_prev, "label": lbl, "next_btn": btn_next}


# ------------------------------------------------------------------------------
# Selection Logic & Persistence
# ------------------------------------------------------------------------------

func _cycle_catalog(key: String, catalog: Array, step: int) -> void:
	if key == "hood" and not bool(_working_profile.get("wear_robe", true)):
		return
	if key == "hair":
		var h_id := str(_working_profile.get("head", "human_male_a"))
		var hood_blocks := bool(_working_profile.get("wear_robe", true)) and str(_working_profile.get("hood", "up")) == "up"
		if not GameConfig.head_supports_modular_hair(h_id) or hood_blocks:
			return
	_push_undo()
	var current_id := str(_working_profile.get(key, catalog[0]["id"]))
	var idx := 0
	for i in catalog.size():
		if str(catalog[i]["id"]) == current_id:
			idx = i
			break
	var next_idx := (idx + step + catalog.size()) % catalog.size()
	_working_profile[key] = str(catalog[next_idx]["id"])
	if key == "head":
		var next_head: Dictionary = catalog[next_idx]
		if bool(next_head.get("supports_modular_hair", false)) and str(_working_profile.get("hair", "default")) == "default":
			_working_profile["hair_color_index"] = int(next_head.get("default_hair_color_index", 1))
	AudioManager.play_2d("flashlight_click", -10.0)
	_refresh_ui_values()
	_rebuild_preview()


func _select_hair_color(index: int) -> void:
	var h_id := str(_working_profile.get("head", "human_male_a"))
	var hood_blocks := bool(_working_profile.get("wear_robe", true)) and str(_working_profile.get("hood", "up")) == "up"
	if not GameConfig.head_supports_modular_hair(h_id) or hood_blocks:
		return
	_push_undo()
	_working_profile["hair_color_index"] = clampi(index, 0, GameConfig.HAIR_COLORS.size() - 1)
	AudioManager.play_2d("flashlight_click", -10.0)
	_refresh_ui_values()
	_rebuild_preview()


## Public helper (used by capture_views.gd and automated tests) to set head, hairstyle & hair color live.
func set_jedi_head_and_hair(head_id: String, hair_id: String, color_idx: int = -1) -> void:
	_push_undo()
	_working_profile["head"] = head_id
	_working_profile["hair"] = hair_id
	if color_idx >= 0:
		_working_profile["hair_color_index"] = clampi(color_idx, 0, GameConfig.HAIR_COLORS.size() - 1)
	_refresh_ui_values()
	_rebuild_preview()


func _toggle_wear_robe() -> void:
	set_jedi_wear_robe(not bool(_working_profile.get("wear_robe", true)))


## Public helper (also used by capture_views.gd) to toggle the Jedi outer robe live.
func set_jedi_wear_robe(enabled: bool) -> void:
	_push_undo()
	_working_profile["wear_robe"] = enabled
	if not enabled:
		_working_profile["hood"] = "none"
	elif str(_working_profile.get("hood", "up")) == "none":
		_working_profile["hood"] = "up"
	AudioManager.play_2d("flashlight_click", -10.0)
	_refresh_ui_values()
	_rebuild_preview()


func _on_npc_jedi_no_robes_toggled(enabled: bool) -> void:
	_working_npc_jedi_no_robes = enabled
	AudioManager.play_2d("flashlight_click", -10.0)


func _select_robe_tint(index: int) -> void:
	_push_undo()
	_working_profile["robe_tint_index"] = clampi(index, 0, GameConfig.ROBE_TINTS.size() - 1)
	AudioManager.play_2d("flashlight_click", -10.0)
	_refresh_ui_values()
	_rebuild_preview()


func _select_blade_color(color_id: String) -> void:
	_push_undo()
	_working_profile["blade_color"] = color_id
	AudioManager.play_2d("saber_ignite", -9.0)
	_refresh_ui_values()
	if is_instance_valid(_jedi_appearance_node) and _jedi_appearance_node.has_method("apply_profile"):
		_jedi_appearance_node.call("apply_profile", _working_profile)
	_rebuild_lightsaber_preview()


func _on_mode_tab_pressed(mode: String) -> void:
	if _mode == mode:
		var target := _first_trooper_focus_btn if _mode == "trooper" else _first_focus_btn
		if is_instance_valid(target):
			target.grab_focus()
		return
	AudioManager.play_2d("flashlight_click", -9.0)
	set_mode(mode)
	var focus_btn := _first_trooper_focus_btn if _mode == "trooper" else _first_focus_btn
	if is_instance_valid(focus_btn):
		focus_btn.grab_focus()


func _apply_mode_state(move_focus: bool) -> void:
	var is_trooper := (_mode == "trooper")
	if is_instance_valid(_jedi_preview_root):
		_jedi_preview_root.visible = not is_trooper
	if is_instance_valid(_saber_anchor):
		var show_hand_saber := (
			is_instance_valid(_jedi_appearance_node)
			and "show_lightsaber" in _jedi_appearance_node
			and bool(_jedi_appearance_node.get("show_lightsaber"))
			and "using_fallback_body" in _jedi_appearance_node
			and not bool(_jedi_appearance_node.get("using_fallback_body"))
		)
		_saber_anchor.visible = (not is_trooper) and (not show_hand_saber)
	if is_instance_valid(_trooper_preview_root):
		_trooper_preview_root.visible = is_trooper
	if is_instance_valid(_trooper_rim_light):
		_trooper_rim_light.visible = is_trooper
	if is_instance_valid(_jedi_fields):
		_jedi_fields.visible = not is_trooper
	if is_instance_valid(_trooper_fields):
		_trooper_fields.visible = is_trooper
	if is_instance_valid(_stage_title):
		_stage_title.text = "501ST LEGION ARMORY  •  LIVE PREVIEW" if is_trooper else "JEDI KNIGHT ARCHIVES  •  LIVE PREVIEW"
		_stage_title.add_theme_color_override("font_color", COL_BLUE_501 if is_trooper else COL_CYAN)
	if is_instance_valid(_panel_title):
		_panel_title.text = "501ST TROOPER SKIN" if is_trooper else "CUSTOMIZE JEDI"
		_panel_title.add_theme_color_override("font_color", COL_BLUE_501 if is_trooper else COL_GOLD)
	if is_instance_valid(_panel_sub):
		_panel_sub.text = (
			"Phase II 501st Legion armor variants  •  Right Stick or Drag to rotate"
			if is_trooper else
			"Single-blade Temple Guardian configuration  •  Right Stick or Drag to rotate"
		)
	if is_instance_valid(_btn_mode_jedi):
		_style_mode_tab(_btn_mode_jedi, not is_trooper, COL_GOLD)
	if is_instance_valid(_btn_mode_trooper):
		_style_mode_tab(_btn_mode_trooper, is_trooper, COL_BLUE_501)
	if move_focus:
		var target := _first_trooper_focus_btn if is_trooper else _first_focus_btn
		if is_instance_valid(target):
			target.grab_focus()


func _select_trooper_skin(skin_id: String) -> void:
	_working_trooper_skin = skin_id
	AudioManager.play_2d("flashlight_click", -9.0)
	_refresh_ui_values()
	_rebuild_trooper_preview()


func _on_randomize_npcs_toggled(enabled: bool) -> void:
	_working_randomize_npcs = enabled
	AudioManager.play_2d("flashlight_click", -10.0)


func _on_randomize_pressed() -> void:
	if _mode == "trooper":
		var catalog: Array = GameConfig.CLONE_SKIN_CATALOG
		if not catalog.is_empty():
			var next_id := _working_trooper_skin
			for _attempt in 6:
				var pick: Dictionary = catalog[randi() % catalog.size()]
				next_id = str(pick["id"])
				if next_id != _working_trooper_skin or catalog.size() <= 1:
					break
			_working_trooper_skin = next_id
		AudioManager.play_2d("flashlight_click", -8.0)
		_refresh_ui_values()
		_rebuild_trooper_preview()
		return
	_push_undo()
	_working_profile = GameConfig.generate_random_jedi_profile(null, false)
	AudioManager.play_2d("saber_ignite", -8.0)
	_refresh_ui_values()
	_rebuild_preview()


func _on_save_and_back() -> void:
	for k in _working_profile.keys():
		GameConfig.player_jedi_profile[k] = _working_profile[k]
	GameConfig.player_trooper_skin = _working_trooper_skin
	GameConfig.randomize_npc_trooper_skins = _working_randomize_npcs
	GameConfig.npc_jedi_no_robes = _working_npc_jedi_no_robes
	GameConfig.save_profile()
	AudioManager.play_2d("saber_retract", -9.0)
	if embedded_mode:
		closed.emit(true)
	else:
		get_tree().change_scene_to_file(MAIN_MENU_SCENE)


func _rotate_manual(radians: float) -> void:
	if is_instance_valid(_turntable):
		_turntable.rotate_y(radians)


func _toggle_auto_spin() -> void:
	_auto_spin = not _auto_spin
	if is_instance_valid(_btn_auto_spin):
		_btn_auto_spin.text = "Auto-Spin: ON" if _auto_spin else "Auto-Spin: OFF"


func _refresh_ui_values() -> void:
	var body_entry := GameConfig.find_entry(GameConfig.BODY_CATALOG, str(_working_profile.get("body", "male")))
	var head_entry := GameConfig.find_entry(GameConfig.HEAD_CATALOG, str(_working_profile.get("head", "human_male_a")))
	var hood_entry := GameConfig.find_entry(GameConfig.HOOD_CATALOG, str(_working_profile.get("hood", "up")))
	var hilt_entry := GameConfig.find_entry(GameConfig.HILT_CATALOG, str(_working_profile.get("hilt", "guardian")))
	var blade_id := str(_working_profile.get("blade_color", "blue"))
	var blade_entry := GameConfig.find_entry(GameConfig.BLADE_COLOR_WEIGHTS, blade_id)

	_lbl_body_val.text = str(body_entry["name"])
	_lbl_head_val.text = str(head_entry["name"])
	_lbl_head_species.text = "Species: %s  •  Profile Gender: %s" % [
		str(head_entry.get("species", "human")).to_upper(),
		str(head_entry.get("gender", "male")).to_upper(),
	]
	var wear_robe := bool(_working_profile.get("wear_robe", true))
	var head_id := str(_working_profile.get("head", "human_male_a"))
	var supports_hair := GameConfig.head_supports_modular_hair(head_id)
	var hood_hides_hair := wear_robe and str(_working_profile.get("hood", "up")) == "up"
	var hair_enabled := supports_hair and not hood_hides_hair
	var hair_entry := GameConfig.find_entry(GameConfig.HAIR_CATALOG, str(_working_profile.get("hair", "default")))
	var hair_col_idx := clampi(int(_working_profile.get("hair_color_index", 1)), 0, GameConfig.HAIR_COLORS.size() - 1)
	if is_instance_valid(_lbl_hair_val):
		if not supports_hair:
			_lbl_hair_val.text = "Built-in Hair / Helmet"
		elif hood_hides_hair:
			_lbl_hair_val.text = "Hidden Under Hood"
		else:
			_lbl_hair_val.text = str(hair_entry["name"])
	if is_instance_valid(_lbl_hair_hint):
		if not supports_hair:
			_lbl_hair_hint.text = "Select one of the 6 MakeHuman CC0 heads to customize hair."
		elif hood_hides_hair:
			_lbl_hair_hint.text = "Lower hood or remove outer robe to display modular hair."
		else:
			_lbl_hair_hint.text = "Hair Color: %s  •  CC0 MakeHuman" % str(GameConfig.HAIR_COLOR_NAMES[hair_col_idx])
	if is_instance_valid(_btn_hair_prev):
		_btn_hair_prev.disabled = not hair_enabled
	if is_instance_valid(_btn_hair_next):
		_btn_hair_next.disabled = not hair_enabled
	for hi in _hair_swatch_btns.size():
		var hsw := _hair_swatch_btns[hi]
		hsw.disabled = not hair_enabled
		_style_swatch_button(hsw, GameConfig.HAIR_COLORS[hi], hi == hair_col_idx and hair_enabled)
	if is_instance_valid(_lbl_robe_val):
		_lbl_robe_val.text = "Worn (Full Cloak)" if wear_robe else "No Robe (Tunic Only)"
	if wear_robe:
		_lbl_hood_val.text = str(hood_entry["name"])
	else:
		_lbl_hood_val.text = "None (No Robe)"
	if is_instance_valid(_btn_hood_prev):
		_btn_hood_prev.disabled = not wear_robe
	if is_instance_valid(_btn_hood_next):
		_btn_hood_next.disabled = not wear_robe
	if is_instance_valid(_btn_npc_jedi_no_robes) and _btn_npc_jedi_no_robes.button_pressed != _working_npc_jedi_no_robes:
		_btn_npc_jedi_no_robes.set_pressed_no_signal(_working_npc_jedi_no_robes)
	_lbl_hilt_val.text = str(hilt_entry["name"])
	_lbl_blade_val.text = str(blade_entry["name"])

	var active_tint := int(_working_profile.get("robe_tint_index", 0))
	for i in _robe_swatch_btns.size():
		var tint: Color = GameConfig.ROBE_TINTS[i]
		var display_col := Color(0.32, 0.21, 0.14) * tint
		_style_swatch_button(_robe_swatch_btns[i], display_col, i == active_tint)

	for i in _blade_color_btns.size():
		var entry: Dictionary = GameConfig.BLADE_COLOR_WEIGHTS[i]
		_style_blade_button(_blade_color_btns[i], entry["color"], str(entry["id"]) == blade_id)

	var active_skin_entry: Dictionary = GameConfig.get_clone_skin_entry(_working_trooper_skin)
	var active_skin_id: String = str(active_skin_entry.get("id", "standard_501st"))
	var active_callsign: String = str(active_skin_entry.get("callsign", "CT-501"))
	if is_instance_valid(_lbl_trooper_active):
		_lbl_trooper_active.text = "ACTIVE: %s" % active_callsign
	for i in _trooper_skin_btns.size():
		var s_entry: Dictionary = GameConfig.CLONE_SKIN_CATALOG[i]
		_style_trooper_skin_button(_trooper_skin_btns[i], str(s_entry["id"]) == active_skin_id)
	if is_instance_valid(_btn_randomize_npcs) and _btn_randomize_npcs.button_pressed != _working_randomize_npcs:
		_btn_randomize_npcs.set_pressed_no_signal(_working_randomize_npcs)
	if is_instance_valid(_lbl_trooper_asset_status):
		if active_skin_id == "standard_501st":
			_lbl_trooper_asset_status.text = "Standard Phase II 501st Legion armor and DC-15S carbine ready."
			_lbl_trooper_asset_status.add_theme_color_override("font_color", COL_CYAN)
		elif TrooperController.has_custom_skin_assets(active_skin_entry):
			_lbl_trooper_asset_status.text = "Custom %s 501st armor textures/model loaded in live preview." % active_callsign
			_lbl_trooper_asset_status.add_theme_color_override("font_color", COL_CYAN)
		else:
			_lbl_trooper_asset_status.text = "Showing base 501st armor — custom %s texture preview updates automatically once asset lands." % active_callsign
			_lbl_trooper_asset_status.add_theme_color_override("font_color", COL_GOLD)


# ------------------------------------------------------------------------------
# Styling Helpers
# ------------------------------------------------------------------------------

func _make_panel_style(bg: Color, border: Color, left_bar: int = 2) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.border_width_left = left_bar
	sb.border_width_top = 1
	sb.border_width_right = 1
	sb.border_width_bottom = 1
	sb.corner_radius_top_left = 4
	sb.corner_radius_top_right = 4
	sb.corner_radius_bottom_left = 4
	sb.corner_radius_bottom_right = 4
	sb.content_margin_left = 20
	sb.content_margin_right = 20
	sb.content_margin_top = 18
	sb.content_margin_bottom = 18
	return sb


func _make_btn_style(bg: Color, border: Color, border_w: int = 1) -> StyleBoxFlat:
	var key := "%s|%s|%d" % [bg.to_html(), border.to_html(), border_w]
	if _style_cache.has(key):
		return _style_cache[key] as StyleBoxFlat
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.border_width_left = border_w
	sb.border_width_top = border_w
	sb.border_width_right = border_w
	sb.border_width_bottom = border_w
	sb.corner_radius_top_left = 3
	sb.corner_radius_top_right = 3
	sb.corner_radius_bottom_left = 3
	sb.corner_radius_bottom_right = 3
	sb.content_margin_left = 10
	sb.content_margin_right = 10
	sb.content_margin_top = 6
	sb.content_margin_bottom = 6
	_style_cache[key] = sb
	return sb


func _make_small_btn(txt: String, accent: Color) -> Button:
	var btn := Button.new()
	btn.text = txt
	btn.focus_mode = Control.FOCUS_ALL
	btn.add_theme_font_size_override("font_size", 13)
	btn.add_theme_color_override("font_color", COL_TEXT)
	btn.add_theme_color_override("font_focus_color", COL_GOLD)
	btn.add_theme_stylebox_override("normal", _make_btn_style(COL_CARD, accent, 1))
	btn.add_theme_stylebox_override("hover", _make_btn_style(COL_HOVER, COL_GOLD, 2))
	btn.add_theme_stylebox_override("focus", _make_btn_style(COL_HOVER, COL_GOLD, 2))
	return btn


func _make_action_btn(txt: String, accent: Color) -> Button:
	var btn := Button.new()
	btn.text = txt
	btn.custom_minimum_size = Vector2(0, 42)
	btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn.focus_mode = Control.FOCUS_ALL
	btn.add_theme_font_size_override("font_size", 15)
	btn.add_theme_color_override("font_color", COL_TEXT)
	btn.add_theme_color_override("font_focus_color", COL_GOLD)
	btn.add_theme_stylebox_override("normal", _make_btn_style(COL_CARD, Color(accent.r, accent.g, accent.b, 0.72), 2))
	btn.add_theme_stylebox_override("hover", _make_btn_style(COL_HOVER, accent, 2))
	btn.add_theme_stylebox_override("focus", _make_btn_style(COL_HOVER, COL_GOLD, 2))
	return btn


func _style_swatch_button(btn: Button, swatch_col: Color, active: bool) -> void:
	btn.add_theme_stylebox_override("normal", _make_btn_style(swatch_col, COL_GOLD if active else Color(0.28, 0.30, 0.36, 0.7), 3 if active else 1))
	btn.add_theme_stylebox_override("hover", _make_btn_style(swatch_col.lightened(0.12), COL_GOLD, 2))
	btn.add_theme_stylebox_override("focus", _make_btn_style(swatch_col.lightened(0.12), COL_CYAN, 3))


func _style_blade_button(btn: Button, blade_col: Color, active: bool) -> void:
	var bg := Color(blade_col.r * 0.28, blade_col.g * 0.28, blade_col.b * 0.28, 0.92) if active else COL_CARD
	btn.add_theme_color_override("font_color", Color.WHITE if active else COL_TEXT)
	btn.add_theme_stylebox_override("normal", _make_btn_style(bg, blade_col if active else Color(blade_col.r, blade_col.g, blade_col.b, 0.45), 2 if active else 1))
	btn.add_theme_stylebox_override("hover", _make_btn_style(bg.lightened(0.10), blade_col, 2))
	btn.add_theme_stylebox_override("focus", _make_btn_style(bg.lightened(0.10), COL_GOLD, 2))


func _make_mode_tab_btn(txt: String) -> Button:
	var btn := Button.new()
	btn.text = txt
	btn.custom_minimum_size = Vector2(0, 36)
	btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn.focus_mode = Control.FOCUS_ALL
	btn.add_theme_font_size_override("font_size", 12)
	return btn


func _style_mode_tab(btn: Button, active: bool, accent: Color) -> void:
	var bg := Color(accent.r * 0.22, accent.g * 0.24, accent.b * 0.30, 0.96) if active else COL_CARD
	btn.add_theme_color_override("font_color", Color.WHITE if active else COL_MUTED)
	btn.add_theme_color_override("font_hover_color", Color.WHITE)
	btn.add_theme_color_override("font_focus_color", COL_GOLD)
	btn.add_theme_stylebox_override("normal", _make_btn_style(bg, accent if active else Color(0.28, 0.34, 0.46, 0.50), 2 if active else 1))
	btn.add_theme_stylebox_override("hover", _make_btn_style(COL_HOVER, accent, 2))
	btn.add_theme_stylebox_override("focus", _make_btn_style(COL_HOVER, COL_GOLD, 2))


func _style_trooper_skin_button(btn: Button, active: bool) -> void:
	var bg := Color(0.08, 0.145, 0.275, 0.96) if active else COL_CARD
	var border := COL_GOLD if active else Color(COL_BLUE_501.r, COL_BLUE_501.g, COL_BLUE_501.b, 0.48)
	var normal_sb := _make_btn_style(bg, border, 2 if active else 1)
	if active:
		normal_sb.border_width_left = 4
		normal_sb.border_color = COL_BLUE_501
	btn.add_theme_color_override("font_color", Color.WHITE if active else COL_TEXT)
	btn.add_theme_color_override("font_hover_color", Color.WHITE)
	btn.add_theme_color_override("font_focus_color", COL_GOLD)
	btn.add_theme_stylebox_override("normal", normal_sb)
	btn.add_theme_stylebox_override("hover", _make_btn_style(COL_HOVER, COL_BLUE_501, 2))
	btn.add_theme_stylebox_override("focus", _make_btn_style(COL_HOVER, COL_GOLD, 2))


func _make_divider() -> ColorRect:
	var d := ColorRect.new()
	d.custom_minimum_size = Vector2(0, 1)
	d.color = Color(0.76, 0.62, 0.32, 0.25)
	return d
