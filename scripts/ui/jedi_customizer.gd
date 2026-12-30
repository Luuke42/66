extends Control
## Minimalist Episode III / Battlefront II (2017) Live 3D Character Customizer
## for Order 66: Fall of the Temple.
##
## Features:
## - Live Coruscant night skyline overlooking the burning Jedi Temple (animated smoke & embers)
## - Grounded 3D turntable standing flush (Y = 0.000) on the sculpted Temple terrace dais
## - Modular Battlefront II Clone Trooper Armory: independent Helmet, Torso, and Legs markings
##   & 9 Legion/Shiny colors + film-grade 3D Visor, Backpack, Rigged Kama Cape & Pauldrons
## - Minimalist Jedi Knight Archives (Body, Head, Hair, Robe/Hood, Hilt & Blade Color)
## - Smooth per-part camera focus framing + Mouse Drag / Right Stick orbit + Gamepad X/O navigation

signal closed(saved: bool)

const MAIN_MENU_SCENE := "res://scenes/ui/main_menu.tscn"
const JEDI_APPEARANCE_SCRIPT := "res://scripts/characters/jedi_appearance.gd"
const BLADE_SHADER_PATH := "res://assets/shaders/lightsaber_blade.gdshader"
const KYBER_CRYSTAL_SHADER_PATH := "res://assets/shaders/kyber_crystal.gdshader"
const CLONE_BASE_GLB_PATH := "res://assets/characters/clone_501st.glb"
const DC15S_GLB_PATH := "res://assets/weapons/dc15s_blaster.glb"
const JEDI_ANIM_LIB_PATH := "res://assets/animations/jedi_anim_lib.glb"
const TROOPER_ANIM_LIB_PATH := "res://assets/animations/trooper_anim_lib.glb"
const MENU_BG_IMAGE_PATH := "res://assets/ui/menu_bg_coruscant_temple.png"
const MENU_SMOKE_SHADER_PATH := "res://assets/shaders/menu_temple_smoke.gdshader"
const CORUSCANT_PANORAMA_PATH := "res://assets/environment/coruscant_skybox_360.jpg"
const CINZEL_FONT_PATH := "res://assets/fonts/Cinzel-Variable.ttf"

static var _preview_anim_cache: Dictionary = {}

# Episode III / Battlefront II minimalist palette
const COL_IVORY := Color(0.92, 0.85, 0.76, 1.0)
const COL_BRONZE := Color(0.79, 0.65, 0.51, 1.0)
const COL_BRONZE_DIM := Color(0.76, 0.62, 0.48, 0.42)
const COL_GOLD := Color(0.95, 0.82, 0.52, 1.0)
const COL_CYAN := Color(0.38, 0.78, 1.0, 1.0)
const COL_BLUE_501 := Color(0.28, 0.58, 0.98, 1.0)
const COL_TEXT := Color(0.94, 0.95, 0.97, 1.0)
const COL_MUTED := Color(0.68, 0.66, 0.64, 0.88)
const COL_GLASS := Color(0.03, 0.035, 0.048, 0.52)
const COL_GLASS_HOVER := Color(0.10, 0.12, 0.17, 0.74)

## When true (opened inside PauseMenu), Save & Apply emits `closed` instead of changing scene.
var embedded_mode: bool = false

var _mode: String = "jedi" # "jedi" | "saber" | "trooper"
var _saber_subtab: String = "parts" # "parts" | "materials" | "blade"
var _saber_workbench_ignited: bool = true
var _working_profile: Dictionary = {}
var _working_clone_profile: Dictionary = {}
var _working_trooper_skin: String = "standard_501st"
var _working_npc_jedi_no_robes: bool = false
var _initial_profile: Dictionary = {}
var _initial_clone_profile: Dictionary = {}
var _initial_trooper_skin: String = "standard_501st"
var _initial_npc_jedi_no_robes: bool = false
var _undo_stack: Array[Dictionary] = []

var _auto_spin: bool = false
var _dragging_turntable: bool = false
var _last_drag_pos: Vector2 = Vector2.ZERO
var _orbit_yaw: float = 0.24
var _target_orbit_yaw: float = 0.24
var _orbit_pitch_deg: float = 4.0
var _target_pitch_deg: float = 4.0
var _orbit_dist: float = 3.25
var _target_orbit_dist: float = 3.25
var _cam_target_y: float = 0.96
var _target_cam_y: float = 0.96
var _cam_target_x: float = 0.42
var _target_cam_x: float = 0.42
var _flicker_time: float = 0.0

var _vr_stage: Node3D = null
var _reparenting_to_vr: bool = false
var _prev_world_camera: Camera3D = null
var _style_cache: Dictionary = {}
var _font_title: Font = null
var _font_ui: Font = null

var _backdrop_layer: Control = null
var _menu_embers: CPUParticles2D = null
var _turntable: Node3D = null
var _jedi_preview_root: Node3D = null
var _jedi_appearance_node: Node3D = null
var _fallback_character_root: Node3D = null
var _saber_anchor: Node3D = null
var _saber_workbench_root: Node3D = null
var _saber_workbench_holder: Node3D = null
var _saber_workbench_saber: Lightsaber = null
var _saber_crystal_holder: Node3D = null
var _saber_crystal_outer_mat: ShaderMaterial = null
var _saber_crystal_core_mat: StandardMaterial3D = null
var _saber_crystal_light: OmniLight3D = null
var _saber_macro_light: OmniLight3D = null
var _saber_kicker_light: OmniLight3D = null
var _saber_rim_light: OmniLight3D = null
var _trooper_preview_root: Node3D = null
var _trooper_model_node: Node3D = null
var _trooper_preview_rifle: Node3D = null
var _trooper_preview_skel: Skeleton3D = null
var _trooper_blaster_anchor: Node3D = null
var _warm_fire_rim: OmniLight3D = null
var _blade_material: ShaderMaterial = null
var _blade_light: OmniLight3D = null
var _holo_ring: Node3D = null
var _studio_camera: Camera3D = null

var _btn_mode_jedi: Button = null
var _btn_mode_saber: Button = null
var _btn_mode_trooper: Button = null
var _mode_bar_wrap: PanelContainer = null
var _scroll_container: ScrollContainer = null
var _jedi_fields: VBoxContainer = null
var _saber_fields: VBoxContainer = null
var _trooper_fields: VBoxContainer = null
var _lbl_missing_asset: Label = null
var _preview_loading_pill: PanelContainer = null
var _preview_loading_lbl: Label = null
var _pending_tab_rebuild: bool = false
var _pending_tab_frames: int = 0
var _btn_auto_spin: Button = null
var _btn_toggle_saber_blade: Button = null
var _btn_rand: Button = null
var _btn_reset: Button = null
var _btn_cancel: Button = null
var _btn_save: Button = null
var _util_row_wrap: PanelContainer = null
var _actions_row_wrap: PanelContainer = null
var _first_focus_btn: Button = null
var _first_trooper_focus_btn: Button = null

# Row-based Up/Down (select) + Left/Right (change value) navigation state
var _nav_rows: Array[Dictionary] = []
var _selected_row_idx: int = 1
var _footer_util_col: int = 0   # 0 = Randomize, 1 = Default
var _footer_action_col: int = 1 # 0 = Back, 1 = Save/Apply

# Jedi UI refs
var _row_wraps: Dictionary = {} # row_id -> {"panel": PanelContainer, "title": Label}
var _lbl_body_val: Label = null
var _lbl_head_val: Label = null
var _lbl_hair_val: Label = null
var _btn_hair_prev: Button = null
var _btn_hair_next: Button = null
var _hair_swatch_btns: Array = []
var _lbl_beard_val: Label = null
var _lbl_scar_val: Label = null
var _lbl_skin_tone_val: Label = null
var _lbl_braid_val: Label = null
var _lbl_robe_val: Label = null
var _lbl_hood_val: Label = null
var _btn_hood_prev: Button = null
var _btn_hood_next: Button = null
var _lbl_hilt_val: Label = null
var _lbl_blade_val: Label = null
var _btn_npc_jedi_no_robes: CheckButton = null
var _lbl_robe_tint_val: Label = null
var _robe_swatch_btns: Array = []
var _lbl_tunic_tint_val: Label = null
var _tunic_swatch_btns: Array = []
var _blade_color_btns: Array = []

# Modular Fallen Order Lightsaber Forge UI refs
var _lbl_saber_preset_val: Label = null
var _saber_subtab_btns: Dictionary = {} # tab_id -> Button
var _saber_parts_box: VBoxContainer = null
var _saber_mats_box: VBoxContainer = null
var _saber_blade_box: VBoxContainer = null
var _lbl_saber_emitter_val: Label = null
var _lbl_saber_switch_val: Label = null
var _lbl_saber_sleeve_val: Label = null
var _lbl_saber_pommel_val: Label = null
var _lbl_saber_pmat_val: Label = null
var _lbl_saber_smat_val: Label = null
var _lbl_saber_gmat_val: Label = null
var _lbl_saber_wear_val: Label = null
var _saber_pmat_btns: Array = []
var _saber_smat_btns: Array = []
var _saber_gmat_btns: Array = []
var _lbl_saber_blade_col_val: Label = null
var _saber_blade_col_btns: Array = []
var _lbl_saber_blade_style_val: Label = null
var _btn_saber_ignite_toggle: Button = null

# Modular Clone UI refs (flat single-list layout)
var _lbl_legion_color_val: Label = null
var _clone_color_btns: Array = []
var _lbl_helmet_marking_val: Label = null
var _lbl_torso_marking_val: Label = null
var _lbl_legs_marking_val: Label = null
var _lbl_visor_val: Label = null
var _lbl_backpack_val: Label = null
var _lbl_kama_val: Label = null
var _lbl_pauldron_val: Label = null
var _lbl_chest_rig_val: Label = null
var _lbl_armor_wear_val: Label = null
var _btn_clone_rex_preset: Button = null


func _ready() -> void:
	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	_init_fonts()
	_working_profile = GameConfig.sanitize_jedi_profile(GameConfig.player_jedi_profile)
	_working_clone_profile = GameConfig.sanitize_clone_profile(GameConfig.player_clone_profile)
	_working_trooper_skin = GameConfig.player_trooper_skin
	_working_npc_jedi_no_robes = GameConfig.npc_jedi_no_robes
	_initial_profile = _working_profile.duplicate(true)
	_initial_clone_profile = _working_clone_profile.duplicate(true)
	_initial_trooper_skin = _working_trooper_skin
	_initial_npc_jedi_no_robes = _working_npc_jedi_no_robes

	GameConfig.set_gameplay_input_blocked(true, "customizer")
	if embedded_mode and not XRManager.is_vr_active() and get_viewport() != null:
		var wc := get_viewport().get_camera_3d()
		if wc != null and wc != _studio_camera:
			_prev_world_camera = wc
			_prev_world_camera.current = false

	_build_coruscant_backdrop()
	_build_3d_studio()
	_build_ui()
	_apply_mode_state(false)
	_refresh_ui_values()
	_rebuild_active_preview()
	_snap_camera_to_target()

	if not embedded_mode and not XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.connect(_on_vr_state_changed)
	var init_row := "body"
	if _mode == "saber":
		init_row = "saber_preset"
	elif _mode == "trooper":
		init_row = "clone_color"
	_rebuild_nav_rows(init_row)
	call_deferred("_ensure_vr_stage")
	# Silently background-prewarm the secondary tab's 3D assets so switching Jedi <-> Trooper is instant
	if DisplayServer.get_name() != "headless":
		if _mode != "trooper":
			SceneTransition.queue_background_prewarm(SceneTransition.get_trooper_customizer_preload_paths())
		else:
			SceneTransition.queue_background_prewarm(SceneTransition.get_customizer_preload_paths(false))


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


func _init_fonts() -> void:
	var base: Font = null
	if ResourceLoader.exists(CINZEL_FONT_PATH):
		base = load(CINZEL_FONT_PATH) as Font
	elif FileAccess.file_exists(CINZEL_FONT_PATH):
		var ff := FontFile.new()
		if ff.load_dynamic_font(ProjectSettings.globalize_path(CINZEL_FONT_PATH)) == OK:
			base = ff
	if base != null:
		var ft := FontVariation.new()
		ft.base_font = base
		ft.spacing_glyph = 4
		if base is FontFile:
			ft.variation_opentype = {"wght": 500}
		_font_title = ft
		var fu := FontVariation.new()
		fu.base_font = base
		fu.spacing_glyph = 2
		if base is FontFile:
			fu.variation_opentype = {"wght": 500}
		_font_ui = fu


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


func _mark_input_handled() -> void:
	var _vp := get_viewport()
	if is_inside_tree() and _vp != null:
		_vp.set_input_as_handled()


func _ensure_vr_stage() -> void:
	if embedded_mode or not XRManager.is_vr_active():
		return
	var cur_parent := get_parent()
	if is_instance_valid(cur_parent) and cur_parent is SubViewport:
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


## Switches the live customizer between "jedi", "saber", and "trooper" modes.
## Safe to call before or after _ready() (also used by capture_views.gd).
func set_mode(mode: String) -> void:
	var low := mode.strip_edges().to_lower()
	var target := "jedi"
	if low == "trooper" or low == "clone":
		target = "trooper"
	elif low == "saber" or low == "lightsaber":
		target = "saber"
	if _mode == target and is_node_ready():
		return
	_mode = target
	if not is_node_ready():
		return
	_apply_mode_state(true)
	_refresh_ui_values()
	var needs_cold_trooper := (_mode == "trooper" and (_trooper_model_node == null or not is_instance_valid(_trooper_model_node)))
	var needs_cold_jedi := (_mode == "jedi" and (not is_instance_valid(_jedi_appearance_node) or not _has_any_mesh(_jedi_appearance_node)))
	if DisplayServer.get_name() != "headless" and (needs_cold_trooper or needs_cold_jedi):
		_show_preview_loading_pill("Loading 501st Armory..." if _mode == "trooper" else "Loading Jedi Archives...")
		_pending_tab_rebuild = true
		_pending_tab_frames = 1
	else:
		_pending_tab_rebuild = false
		_hide_preview_loading_pill()
		_rebuild_active_preview()


## Public helper (for tests and capture scripts) to set a full Jedi / Lightsaber profile live.
func set_jedi_profile(profile: Dictionary) -> void:
	_working_profile = GameConfig.sanitize_jedi_profile(profile)
	if is_node_ready():
		_refresh_ui_values()
		_rebuild_active_preview()


## Public helper to load one of the 8 iconic Star Wars saber presets live.
func set_saber_preset(preset_id: String) -> void:
	_working_profile = GameConfig.apply_saber_preset(_working_profile, preset_id)
	if is_node_ready():
		_refresh_ui_values()
		_rebuild_active_preview()


func set_saber_subtab(subtab: String) -> void:
	if subtab in ["parts", "materials", "blade"]:
		_select_saber_subtab(subtab, is_node_ready())


func set_saber_blade_ignited(ignited: bool) -> void:
	_saber_workbench_ignited = ignited
	if is_instance_valid(_saber_workbench_saber):
		if _saber_workbench_ignited:
			_saber_workbench_saber.ignite(false)
		else:
			_saber_workbench_saber.retract(false)
	if is_node_ready():
		if _mode == "saber":
			_frame_camera_for_focus("saber_blade" if _saber_workbench_ignited else "saber_full")
		_refresh_ui_values()


func apply_captain_rex_loadout() -> void:
	_working_clone_profile = GameConfig.get_captain_rex_clone_profile()
	if is_node_ready():
		AudioManager.play_2d("flashlight_click", -8.0)
		_frame_camera_for_focus("full")
		_refresh_ui_values()
		if _mode == "trooper":
			_rebuild_trooper_preview()


func get_workbench_lightsaber() -> Lightsaber:
	return _saber_workbench_saber


## Public helper (for tests and capture scripts) to set Clone Trooper modular loadout live.
func set_clone_profile(profile: Dictionary, subtab: String = "") -> void:
	_working_clone_profile = GameConfig.sanitize_clone_profile(profile)
	if is_node_ready():
		if not subtab.is_empty():
			var st := subtab.strip_edges().to_lower()
			if st in ["helmet", "torso", "legs", "back"]:
				_frame_camera_for_focus(st)
			else:
				_frame_camera_for_focus("full")
		_refresh_ui_values()
		if _mode == "trooper":
			_rebuild_trooper_preview()


func set_camera_yaw(yaw_rad: float, instant: bool = true) -> void:
	_target_orbit_yaw = yaw_rad
	if instant:
		_orbit_yaw = yaw_rad
		if is_instance_valid(_turntable):
			_turntable.rotation.y = _orbit_yaw


func _process(delta: float) -> void:
	_flicker_time += delta
	if _pending_tab_rebuild:
		if _pending_tab_frames > 0:
			_pending_tab_frames -= 1
		else:
			_pending_tab_rebuild = false
			_rebuild_active_preview()
			_hide_preview_loading_pill()
	if is_instance_valid(_warm_fire_rim):
		_warm_fire_rim.light_energy = 3.15 + sin(_flicker_time * 5.8) * 0.28 + cos(_flicker_time * 11.3) * 0.14

	if is_instance_valid(_turntable):
		var stick_x := Input.get_axis("look_left", "look_right")
		var stick_y := Input.get_axis("look_up", "look_down")
		if absf(stick_x) > 0.12:
			_target_orbit_yaw += stick_x * 2.1 * delta
			_orbit_yaw = _target_orbit_yaw
		elif _auto_spin and not _dragging_turntable:
			_target_orbit_yaw += 0.30 * delta
			_orbit_yaw = _target_orbit_yaw
		else:
			_orbit_yaw = lerp_angle(_orbit_yaw, _target_orbit_yaw, 1.0 - exp(-8.0 * delta))
		_turntable.rotation.y = _orbit_yaw

		if absf(stick_y) > 0.15:
			_target_pitch_deg = clampf(_target_pitch_deg - stick_y * 26.0 * delta, -8.0, 22.0)
		var zoom_in := Input.get_action_strength("trooper_aim") if InputMap.has_action("trooper_aim") else 0.0
		var zoom_out := Input.get_action_strength("trooper_shoot") if InputMap.has_action("trooper_shoot") else 0.0
		var min_dist := 0.42 if _mode == "saber" else 1.25
		if zoom_in > 0.25 or zoom_out > 0.25:
			_target_orbit_dist = clampf(_target_orbit_dist + (zoom_out - zoom_in) * (1.2 if _mode == "saber" else 1.8) * delta, min_dist, 4.0)

		var k := 1.0 - exp(-7.5 * delta)
		_orbit_dist = lerpf(_orbit_dist, _target_orbit_dist, k)
		_orbit_pitch_deg = lerpf(_orbit_pitch_deg, _target_pitch_deg, k)
		_cam_target_y = lerpf(_cam_target_y, _target_cam_y, k)
		_cam_target_x = lerpf(_cam_target_x, _target_cam_x, k)
		_update_studio_camera()

	if is_instance_valid(_holo_ring):
		_holo_ring.rotate_y(-0.16 * delta)

	if _mode == "saber" and is_instance_valid(_saber_workbench_holder):
		# Gentle Force-suspended workbench levitation (Jedi: Fallen Order feel)
		_saber_workbench_holder.position.y = 1.02 + sin(_flicker_time * 1.85) * 0.010
		if is_instance_valid(_saber_crystal_holder) and _saber_crystal_holder.visible:
			_saber_crystal_holder.position.y = 1.09 + sin(_flicker_time * 2.35 + 1.1) * 0.014
			_saber_crystal_holder.rotation.y += 0.65 * delta

	if _mode == "trooper":
		_sync_trooper_preview_rifle()
		_ground_preview_character(_trooper_preview_root, _trooper_preview_skel)


func _gui_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_LEFT:
			if mb.pressed and mb.position.x < size.x * 0.68:
				_dragging_turntable = true
				_last_drag_pos = mb.position
				accept_event()
			elif not mb.pressed:
				_dragging_turntable = false
		elif mb.button_index == MOUSE_BUTTON_WHEEL_UP and mb.pressed:
			var min_d := 0.42 if _mode == "saber" else 1.25
			var step_d := 0.12 if _mode == "saber" else 0.24
			_target_orbit_dist = clampf(_target_orbit_dist - step_d, min_d, 4.0)
			accept_event()
		elif mb.button_index == MOUSE_BUTTON_WHEEL_DOWN and mb.pressed:
			var min_d := 0.42 if _mode == "saber" else 1.25
			var step_d := 0.12 if _mode == "saber" else 0.24
			_target_orbit_dist = clampf(_target_orbit_dist + step_d, min_d, 4.0)
			accept_event()
	elif event is InputEventMouseMotion and _dragging_turntable:
		var mm := event as InputEventMouseMotion
		var d := mm.position - _last_drag_pos
		_last_drag_pos = mm.position
		_target_orbit_yaw += d.x * 0.011
		_orbit_yaw = _target_orbit_yaw
		_target_pitch_deg = clampf(_target_pitch_deg + d.y * 0.14, -8.0, 22.0)
		if is_instance_valid(_turntable):
			_turntable.rotation.y = _orbit_yaw
		accept_event()


func _input(event: InputEvent) -> void:
	if not visible or not is_inside_tree():
		return
	if event.is_action_pressed("ui_up"):
		nav_move(-1)
		_mark_input_handled()
		return
	if event.is_action_pressed("ui_down"):
		nav_move(1)
		_mark_input_handled()
		return
	if event.is_action_pressed("ui_left"):
		nav_adjust(-1)
		_mark_input_handled()
		return
	if event.is_action_pressed("ui_right"):
		nav_adjust(1)
		_mark_input_handled()
		return
	if event.is_action_pressed("ui_accept"):
		nav_confirm()
		_mark_input_handled()
		return


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventJoypadButton and event.pressed:
		var jb := event as InputEventJoypadButton
		if jb.button_index == JOY_BUTTON_LEFT_SHOULDER:
			_step_top_mode(-1)
			_mark_input_handled()
			return
		elif jb.button_index == JOY_BUTTON_RIGHT_SHOULDER:
			_step_top_mode(1)
			_mark_input_handled()
			return
		elif jb.button_index == JOY_BUTTON_RIGHT_STICK:
			_reset_camera_view()
			_mark_input_handled()
			return
	if event.is_action_pressed("ui_cancel") or event.is_action_pressed("pause"):
		_on_cancel_pressed()
		_mark_input_handled()


func _update_studio_camera() -> void:
	if not is_instance_valid(_studio_camera):
		return
	var target := Vector3(_cam_target_x, _cam_target_y, 0.0)
	var pitch_rad := deg_to_rad(_orbit_pitch_deg)
	var cam_y := target.y + sin(pitch_rad) * _orbit_dist
	var cam_z := cos(pitch_rad) * _orbit_dist
	var x_off := minf(0.12, _orbit_dist * 0.055)
	_studio_camera.position = Vector3(_cam_target_x + x_off, cam_y, cam_z)
	_studio_camera.look_at(target, Vector3.UP)


func _snap_camera_to_target() -> void:
	_orbit_yaw = _target_orbit_yaw
	_orbit_pitch_deg = _target_pitch_deg
	_orbit_dist = _target_orbit_dist
	_cam_target_y = _target_cam_y
	_cam_target_x = _target_cam_x
	if is_instance_valid(_turntable):
		_turntable.rotation.y = _orbit_yaw
	_update_studio_camera()


func _frame_camera_for_focus(focus_id: String, turn_rear: bool = false) -> void:
	var front_yaw := 0.08 if _mode == "trooper" else 0.16
	match focus_id:
		"helmet":
			_target_cam_y = 1.60
			_target_cam_x = 0.22
			_target_orbit_dist = 1.48
			_target_pitch_deg = 2.5
			if not _dragging_turntable:
				_target_orbit_yaw = front_yaw
		"torso":
			_target_cam_y = 1.24
			_target_cam_x = 0.30
			_target_orbit_dist = 2.08
			_target_pitch_deg = 4.0
			if not _dragging_turntable:
				_target_orbit_yaw = front_yaw
		"legs":
			_target_cam_y = 0.62
			_target_cam_x = 0.34
			_target_orbit_dist = 2.35
			_target_pitch_deg = 4.5
			if not _dragging_turntable:
				_target_orbit_yaw = front_yaw
		"back":
			_target_cam_y = 1.18
			_target_cam_x = 0.34
			_target_orbit_dist = 2.38
			_target_pitch_deg = 5.0
			_target_orbit_yaw = 2.55 # 3/4 rear view showcasing the Republic Backpack / Comms Pack!
		"saber_blade":
			_target_cam_y = 1.38
			_target_cam_x = 0.34
			_target_orbit_dist = 1.96
			_target_pitch_deg = 3.5
			if not _dragging_turntable:
				_target_orbit_yaw = 0.22
		"saber_full":
			_target_cam_y = 1.03
			_target_cam_x = 0.16
			_target_orbit_dist = 0.78
			_target_pitch_deg = 4.0
			if not _dragging_turntable:
				_target_orbit_yaw = 0.28
		"saber_emitter":
			_target_cam_y = 1.16
			_target_cam_x = 0.13
			_target_orbit_dist = 0.58
			_target_pitch_deg = 5.0
			if not _dragging_turntable:
				_target_orbit_yaw = 0.30
		"saber_switch":
			_target_cam_y = 1.07
			_target_cam_x = 0.12
			_target_orbit_dist = 0.54
			_target_pitch_deg = 3.5
			if not _dragging_turntable:
				_target_orbit_yaw = 0.35
		"saber_sleeve":
			_target_cam_y = 0.99
			_target_cam_x = 0.12
			_target_orbit_dist = 0.56
			_target_pitch_deg = 2.5
			if not _dragging_turntable:
				_target_orbit_yaw = 0.30
		"saber_pommel":
			_target_cam_y = 0.91
			_target_cam_x = 0.12
			_target_orbit_dist = 0.54
			_target_pitch_deg = -1.5
			if not _dragging_turntable:
				_target_orbit_yaw = 0.32
		"saber_materials":
			_target_cam_y = 1.04
			_target_cam_x = 0.15
			_target_orbit_dist = 0.68
			_target_pitch_deg = 4.0
			if not _dragging_turntable:
				_target_orbit_yaw = 0.34
		_: # "full" / "gear"
			_target_cam_y = 0.96
			_target_cam_x = 0.44
			_target_orbit_dist = 3.25
			_target_pitch_deg = 4.0
			if turn_rear:
				_target_orbit_yaw = 2.55
			elif not _dragging_turntable:
				_target_orbit_yaw = front_yaw


func _reset_camera_view() -> void:
	if _mode == "saber":
		_frame_camera_for_focus("saber_blade" if _saber_workbench_ignited else "saber_full")
		_target_orbit_yaw = 0.26
	else:
		_frame_camera_for_focus("full")
		_target_orbit_yaw = 0.08 if _mode == "trooper" else 0.16
	_snap_camera_to_target()


# ------------------------------------------------------------------------------
# Coruscant Burning Jedi Temple Backdrop (with animated smoke & drifting embers)
# ------------------------------------------------------------------------------

func _build_coruscant_backdrop() -> void:
	_backdrop_layer = Control.new()
	_backdrop_layer.name = "CoruscantBackdropLayer"
	_backdrop_layer.set_anchors_preset(Control.PRESET_FULL_RECT)
	_backdrop_layer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_backdrop_layer)
	move_child(_backdrop_layer, 0)

	var bg_tex_rect := TextureRect.new()
	bg_tex_rect.name = "CoruscantTempleImage"
	bg_tex_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	bg_tex_rect.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	bg_tex_rect.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
	bg_tex_rect.modulate = Color(0.86, 0.86, 0.90, 1.0)
	bg_tex_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	if ResourceLoader.exists(MENU_BG_IMAGE_PATH):
		bg_tex_rect.texture = load(MENU_BG_IMAGE_PATH) as Texture2D
	elif FileAccess.file_exists(MENU_BG_IMAGE_PATH):
		var img := Image.load_from_file(ProjectSettings.globalize_path(MENU_BG_IMAGE_PATH))
		if img != null and not img.is_empty():
			bg_tex_rect.texture = ImageTexture.create_from_image(img)
	_backdrop_layer.add_child(bg_tex_rect)

	# Animated burning Jedi Temple volumetric smoke & ember glow shader
	if ResourceLoader.exists(MENU_SMOKE_SHADER_PATH):
		var smoke_rect := ColorRect.new()
		smoke_rect.name = "TempleSmokeOverlay"
		smoke_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
		smoke_rect.color = Color.WHITE
		smoke_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
		var sm := ShaderMaterial.new()
		sm.shader = load(MENU_SMOKE_SHADER_PATH) as Shader
		sm.set_shader_parameter("plume_a", Vector2(0.441, 0.520))
		sm.set_shader_parameter("plume_b", Vector2(0.548, 0.474))
		sm.set_shader_parameter("plume_c", Vector2(0.652, 0.526))
		sm.set_shader_parameter("wind_velocity", Vector2(0.036, -0.145))
		sm.set_shader_parameter("smoke_density", 0.95)
		sm.set_shader_parameter("fire_glow_strength", 1.22)
		sm.set_shader_parameter("time_scale", 0.95)
		smoke_rect.material = sm
		_backdrop_layer.add_child(smoke_rect)

	# Subtle warm drifting embers rising behind the 3D character
	if DisplayServer.get_name() != "headless":
		_menu_embers = CPUParticles2D.new()
		_menu_embers.name = "TempleCustomizerEmbers"
		_menu_embers.texture = _create_ember_spark_texture()
		_menu_embers.amount = 48
		_menu_embers.lifetime = 5.5
		_menu_embers.preprocess = 3.5
		_menu_embers.position = Vector2(760.0, 480.0)
		_menu_embers.emission_shape = CPUParticles2D.EMISSION_SHAPE_RECTANGLE
		_menu_embers.emission_rect_extents = Vector2(260.0, 40.0)
		_menu_embers.direction = Vector2(0.24, -1.0)
		_menu_embers.spread = 28.0
		_menu_embers.gravity = Vector2(10.0, -16.0)
		_menu_embers.initial_velocity_min = 22.0
		_menu_embers.initial_velocity_max = 62.0
		_menu_embers.scale_amount_min = 0.12
		_menu_embers.scale_amount_max = 0.30
		var eg := Gradient.new()
		eg.offsets = PackedFloat32Array([0.0, 0.2, 0.7, 1.0])
		eg.colors = PackedColorArray([
			Color(1.0, 0.85, 0.42, 0.0),
			Color(1.0, 0.65, 0.22, 0.88),
			Color(0.95, 0.36, 0.08, 0.55),
			Color(0.55, 0.14, 0.03, 0.0),
		])
		_menu_embers.color_ramp = eg
		_backdrop_layer.add_child(_menu_embers)
		resized.connect(_reposition_backdrop_embers)
		call_deferred("_reposition_backdrop_embers")

	# Soft lower vignette so the sculpted terrace floor blends seamlessly with Coruscant twilight
	var bot_grad := TextureRect.new()
	bot_grad.name = "FloorDepthVignette"
	bot_grad.set_anchors_preset(Control.PRESET_FULL_RECT)
	bot_grad.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	bot_grad.stretch_mode = TextureRect.STRETCH_SCALE
	bot_grad.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var vg := Gradient.new()
	vg.offsets = PackedFloat32Array([0.0, 0.62, 1.0])
	vg.colors = PackedColorArray([
		Color(0.01, 0.012, 0.020, 0.14),
		Color(0.01, 0.012, 0.020, 0.08),
		Color(0.008, 0.010, 0.016, 0.58),
	])
	var vtex := GradientTexture2D.new()
	vtex.gradient = vg
	vtex.fill_from = Vector2(0.5, 0.0)
	vtex.fill_to = Vector2(0.5, 1.0)
	vtex.width = 4
	vtex.height = 128
	bot_grad.texture = vtex
	_backdrop_layer.add_child(bot_grad)


func _create_ember_spark_texture() -> ImageTexture:
	var sz := 28
	var img := Image.create(sz, sz, false, Image.FORMAT_RGBA8)
	var center := Vector2(sz * 0.5, sz * 0.5)
	var max_r := sz * 0.48
	for y in sz:
		for x in sz:
			var dist := center.distance_to(Vector2(x + 0.5, y + 0.5)) / max_r
			var glow := pow(clampf(1.0 - dist, 0.0, 1.0), 2.2)
			var core := pow(clampf(1.0 - dist * 2.1, 0.0, 1.0), 2.0)
			img.set_pixel(x, y, Color(1.0, clampf(0.68 + core * 0.32, 0.0, 1.0), clampf(0.24 + core * 0.62, 0.0, 1.0), glow))
	return ImageTexture.create_from_image(img)


func _reposition_backdrop_embers() -> void:
	if not is_instance_valid(_menu_embers):
		return
	var s := size if size.x > 10.0 else Vector2(1600.0, 900.0)
	_menu_embers.position = Vector2(s.x * 0.52, s.y * 0.52)
	_menu_embers.emission_rect_extents = Vector2(s.x * 0.16, s.y * 0.04)


# ------------------------------------------------------------------------------
# Live 3D Grounded Studio Stage (Transparent BG over Burning Coruscant Skyline)
# ------------------------------------------------------------------------------

func _build_3d_studio() -> void:
	var vp_container := get_node_or_null("StudioViewportContainer") as SubViewportContainer
	var vp := get_node_or_null("StudioViewportContainer/StudioViewport") as SubViewport
	var mobile_studio := GameConfig.is_mobile_renderer()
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
		vp.transparent_bg = true
		vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
		vp_container.add_child(vp)
	else:
		vp.transparent_bg = true
	if not mobile_studio:
		vp.msaa_3d = Viewport.MSAA_4X
		vp.screen_space_aa = Viewport.SCREEN_SPACE_AA_FXAA
		vp.scaling_3d_scale = 1.25
	else:
		vp.msaa_3d = Viewport.MSAA_2X

	var studio := Node3D.new()
	studio.name = "Studio3D"
	vp.add_child(studio)

	# Coruscant Panoramic Sky Reflections (AgX + crisp PBR reflections on Battlefront II plastoid!)
	var world_env := WorldEnvironment.new()
	var env := Environment.new()
	var sky := Sky.new()
	var sky_shader_path := "res://assets/shaders/coruscant_night_sky.gdshader"
	if ResourceLoader.exists(sky_shader_path):
		var sky_sm := ShaderMaterial.new()
		sky_sm.shader = load(sky_shader_path) as Shader
		if ResourceLoader.exists(CORUSCANT_PANORAMA_PATH):
			sky_sm.set_shader_parameter("use_panorama", true)
			sky_sm.set_shader_parameter("panorama_tex", load(CORUSCANT_PANORAMA_PATH))
			sky_sm.set_shader_parameter("panorama_exposure", 1.15)
		sky.sky_material = sky_sm
	else:
		var sky_mat := ProceduralSkyMaterial.new()
		sky_mat.sky_top_color = Color(0.022, 0.032, 0.068)
		sky_mat.sky_horizon_color = Color(0.18, 0.095, 0.055)
		sky.sky_material = sky_mat
	# BG_CLEAR_COLOR + transparent SubViewport lets the Burning Jedi Temple backdrop shine through
	# while AMBIENT_SOURCE_SKY + REFLECTION_SOURCE_SKY still feed Coruscant 360 IBL reflections!
	env.background_mode = Environment.BG_CLEAR_COLOR
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_energy = 0.62
	env.reflected_light_source = Environment.REFLECTION_SOURCE_SKY
	env.tonemap_mode = Environment.TONE_MAPPER_AGX
	env.tonemap_exposure = 1.06
	env.tonemap_white = 8.0
	env.ssao_enabled = not mobile_studio
	env.ssao_radius = 0.85
	env.ssao_intensity = 1.65
	env.glow_enabled = true
	env.glow_normalized = true
	env.glow_intensity = 0.52
	env.glow_strength = 0.92
	env.glow_bloom = 0.10
	env.glow_hdr_threshold = 1.25
	env.glow_blend_mode = Environment.GLOW_BLEND_MODE_SCREEN
	world_env.environment = env
	studio.add_child(world_env)

	# Cinematic Battlefront II 3-point lighting harmonized with the Burning Jedi Temple backdrop
	var key_light := DirectionalLight3D.new()
	key_light.light_color = Color(0.92, 0.95, 1.0)
	key_light.light_energy = 1.28
	key_light.light_specular = 0.78
	key_light.shadow_enabled = not mobile_studio
	key_light.directional_shadow_blend_splits = true
	key_light.shadow_blur = 1.5
	key_light.rotation_degrees = Vector3(-34.0, 26.0, 0.0)
	studio.add_child(key_light)

	# Warm amber firelight rim matching the burning Jedi Temple skyline behind
	_warm_fire_rim = OmniLight3D.new()
	_warm_fire_rim.name = "BurningTempleFireRim"
	_warm_fire_rim.light_color = Color(1.0, 0.52, 0.18)
	_warm_fire_rim.light_energy = 3.15
	_warm_fire_rim.light_specular = 0.85
	_warm_fire_rim.omni_range = 9.0
	_warm_fire_rim.position = Vector3(-1.85, 2.05, -1.85)
	_warm_fire_rim.shadow_enabled = false
	studio.add_child(_warm_fire_rim)

	var cool_fill := OmniLight3D.new()
	cool_fill.light_color = Color(0.52, 0.72, 1.0)
	cool_fill.light_energy = 1.35
	cool_fill.light_specular = 0.55
	cool_fill.omni_range = 8.5
	cool_fill.position = Vector3(2.35, 1.55, 1.85)
	cool_fill.shadow_enabled = false
	studio.add_child(cool_fill)

	# Soft upward bounce light off the stone platform so armor undersides & helmet chin read crisply
	var floor_bounce := OmniLight3D.new()
	floor_bounce.light_color = Color(0.95, 0.78, 0.62)
	floor_bounce.light_energy = 0.55
	floor_bounce.omni_range = 4.5
	floor_bounce.position = Vector3(0.0, 0.35, 1.35)
	floor_bounce.shadow_enabled = false
	studio.add_child(floor_bounce)

	_studio_camera = Camera3D.new()
	_studio_camera.name = "StudioCamera"
	_studio_camera.fov = 36.0
	_studio_camera.near = 0.03
	_studio_camera.far = 120.0
	studio.add_child(_studio_camera)
	_studio_camera.make_current()

	# Grounded sculpted Temple platform dais: TopSurface sits at EXACTLY Y = 0.000!
	_build_studio_pedestal(studio)

	# Turntable at Y = 0.000 so character boots plant 100% FLUSH on the stone floor!
	_turntable = Node3D.new()
	_turntable.name = "Turntable"
	_turntable.position = Vector3(0.0, 0.0, 0.0)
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

	_saber_anchor = Node3D.new()
	_saber_anchor.name = "SaberPreviewAnchor"
	_saber_anchor.position = Vector3(-0.56, 0.98, 0.24)
	_saber_anchor.rotation_degrees = Vector3(14.0, 6.0, 22.0)
	_turntable.add_child(_saber_anchor)

	# Dedicated Jedi: Fallen Order Macro Lightsaber Workbench Stage
	_saber_workbench_root = Node3D.new()
	_saber_workbench_root.name = "SaberWorkbenchRoot"
	_saber_workbench_root.visible = false
	_turntable.add_child(_saber_workbench_root)

	_saber_workbench_holder = Node3D.new()
	_saber_workbench_holder.name = "SaberWorkbenchHolder"
	_saber_workbench_holder.position = Vector3(0.0, 1.02, 0.0)
	_saber_workbench_holder.rotation_degrees = Vector3(6.0, 0.0, -24.0)
	_saber_workbench_root.add_child(_saber_workbench_holder)

	_saber_workbench_saber = Lightsaber.new()
	_saber_workbench_saber.name = "WorkbenchLightsaber"
	_saber_workbench_saber.hero_detail_mode = true
	_saber_workbench_saber.start_ignited = false
	_saber_workbench_holder.add_child(_saber_workbench_saber)

	# Levitating 3D sculpted Ilum Kyber Crystal showcased beside the hilt on the BLADE sub-tab
	_saber_crystal_holder = Node3D.new()
	_saber_crystal_holder.name = "WorkbenchKyberCrystal"
	_saber_crystal_holder.position = Vector3(-0.26, 1.09, 0.08)
	_saber_crystal_holder.rotation_degrees = Vector3(8.0, 18.0, -14.0)
	_saber_crystal_holder.scale = Vector3.ONE * 1.65
	_saber_crystal_holder.visible = false
	_saber_workbench_root.add_child(_saber_crystal_holder)
	_build_workbench_kyber_crystal()

	# Museum-grade Jedi: Survivor macro watch-photography 3-point saber showcase rig:
	# 1) Overhead cool-ivory softbox key
	_saber_macro_light = OmniLight3D.new()
	_saber_macro_light.name = "SaberMacroStudioLight"
	_saber_macro_light.light_color = Color(0.96, 0.98, 1.0)
	_saber_macro_light.light_energy = 1.65
	_saber_macro_light.light_specular = 1.0
	_saber_macro_light.omni_range = 3.5
	_saber_macro_light.position = Vector3(-0.52, 1.48, 0.72)
	_saber_macro_light.shadow_enabled = false
	_saber_macro_light.visible = false
	studio.add_child(_saber_macro_light)

	# 2) Warm amber chamfer kicker catching machined bevels, brass collars & electrum accents
	_saber_kicker_light = OmniLight3D.new()
	_saber_kicker_light.name = "SaberAmberKickerLight"
	_saber_kicker_light.light_color = Color(1.0, 0.78, 0.46)
	_saber_kicker_light.light_energy = 1.45
	_saber_kicker_light.light_specular = 1.0
	_saber_kicker_light.omni_range = 3.2
	_saber_kicker_light.position = Vector3(0.68, 1.18, -0.45)
	_saber_kicker_light.shadow_enabled = false
	_saber_kicker_light.visible = false
	studio.add_child(_saber_kicker_light)

	# 3) Subtle under-rim chrome reflection fill illuminating pommel ribs & underside greebles
	_saber_rim_light = OmniLight3D.new()
	_saber_rim_light.name = "SaberUnderRimLight"
	_saber_rim_light.light_color = Color(0.66, 0.82, 1.0)
	_saber_rim_light.light_energy = 0.95
	_saber_rim_light.light_specular = 0.92
	_saber_rim_light.omni_range = 2.8
	_saber_rim_light.position = Vector3(0.28, 0.52, 0.62)
	_saber_rim_light.shadow_enabled = false
	_saber_rim_light.visible = false
	studio.add_child(_saber_rim_light)

	_trooper_preview_root = Node3D.new()
	_trooper_preview_root.name = "TrooperPreviewRoot"
	_trooper_preview_root.visible = false
	_turntable.add_child(_trooper_preview_root)

	_trooper_blaster_anchor = Node3D.new()
	_trooper_blaster_anchor.name = "DC15SPreviewAnchor"
	_trooper_blaster_anchor.position = Vector3(-0.42, 1.02, 0.24)
	_trooper_blaster_anchor.rotation_degrees = Vector3(22.0, 142.0, -10.0)
	_trooper_preview_root.add_child(_trooper_blaster_anchor)


func _build_studio_pedestal(parent: Node3D) -> void:
	var dais_path := "res://assets/environment/props/customizer_dais.glb"
	if ResourceLoader.exists(dais_path):
		var dais := _try_instance_glb(dais_path, parent)
		if dais != null:
			dais.name = "CustomizerDais"
			var top_node := dais.find_child("TopSurface", true, false) as Node3D
			# Align TopSurface strictly to Y = 0.000 so character feet plant flush on the stone floor!
			dais.position.y = -top_node.position.y if top_node != null else -0.22
			var ring := dais.find_child("*Holo*", true, false) as Node3D
			if ring != null:
				_holo_ring = ring
			return
	push_warning("JediCustomizer: %s missing." % dais_path)


## Ensures the animated Clone Trooper stands strictly grounded on Y = 0.000 (zero hovering, zero sinking).
func _ground_preview_character(char_root: Node3D, skel: Skeleton3D) -> void:
	if char_root == null or not is_instance_valid(char_root) or skel == null or not is_instance_valid(skel):
		return
	var min_foot_y := 999.0
	var found := false
	for bname in ["LeftToeBase", "RightToeBase", "LeftFoot", "RightFoot"]:
		var bi := skel.find_bone(bname)
		if bi < 0:
			continue
		var bp := skel.get_bone_global_pose(bi).origin
		# ToeBase bone sits ~2.5 cm above the rubber boot sole; Foot ankle sits ~8.8 cm above sole.
		var sole_off := 0.025 if bname.contains("Toe") else 0.088
		min_foot_y = minf(min_foot_y, bp.y - sole_off)
		found = true
	if found and min_foot_y < 50.0:
		char_root.position.y = clampf(-min_foot_y, -0.06, 0.06)


# ------------------------------------------------------------------------------
# Preview Rebuilding (Jedi + Lightsaber OR Battlefront II Modular Clone Trooper)
# ------------------------------------------------------------------------------

func _rebuild_active_preview() -> void:
	if _mode == "trooper":
		_rebuild_trooper_preview()
	elif _mode == "saber":
		_rebuild_saber_workbench_preview()
	else:
		_rebuild_preview()


func _build_workbench_kyber_crystal() -> void:
	if not is_instance_valid(_saber_crystal_holder):
		return
	var crystal_node: Node3D = null
	if ResourceLoader.exists(GameConfig.KYBER_CRYSTAL_GLB_PATH):
		crystal_node = _try_instance_glb(GameConfig.KYBER_CRYSTAL_GLB_PATH, _saber_crystal_holder)
	if crystal_node == null:
		return
	crystal_node.name = "KyberCrystalMesh"
	if ResourceLoader.exists(KYBER_CRYSTAL_SHADER_PATH):
		_saber_crystal_outer_mat = ShaderMaterial.new()
		_saber_crystal_outer_mat.shader = load(KYBER_CRYSTAL_SHADER_PATH) as Shader
	_saber_crystal_core_mat = StandardMaterial3D.new()
	_saber_crystal_core_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_saber_crystal_core_mat.albedo_color = Color(1.0, 1.0, 1.0)
	_saber_crystal_core_mat.emission_enabled = true
	_saber_crystal_core_mat.emission_energy_multiplier = 7.5
	for mi_raw: Variant in crystal_node.find_children("*", "MeshInstance3D", true, false):
		if not is_instance_valid(mi_raw) or not (mi_raw is MeshInstance3D):
			continue
		var mi := mi_raw as MeshInstance3D
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var nlow := String(mi.name).to_lower()
		if nlow.contains("core"):
			mi.material_override = _saber_crystal_core_mat
		elif _saber_crystal_outer_mat != null:
			mi.material_override = _saber_crystal_outer_mat
	_saber_crystal_light = OmniLight3D.new()
	_saber_crystal_light.name = "WorkbenchCrystalGlow"
	_saber_crystal_light.shadow_enabled = false
	_saber_crystal_light.omni_range = 1.8
	_saber_crystal_light.light_energy = 1.65
	_saber_crystal_light.light_specular = 0.9
	_saber_crystal_holder.add_child(_saber_crystal_light)


func _update_workbench_kyber_crystal() -> void:
	if not is_instance_valid(_saber_crystal_holder):
		return
	var show_crystal := (_mode == "saber" and _saber_subtab == "blade")
	_saber_crystal_holder.visible = show_crystal
	var col_id := str(_working_profile.get("blade_color", "blue"))
	var col := GameConfig.get_blade_color(col_id)
	var style_id := str(_working_profile.get("blade_style", "standard"))
	var unstable := 1.0 if (style_id == "unstable" or style_id == "darksaber") else (0.35 if col_id == "red" else 0.0)
	if _saber_crystal_outer_mat != null:
		_saber_crystal_outer_mat.set_shader_parameter("crystal_color", col)
		_saber_crystal_outer_mat.set_shader_parameter("unstable_amount", unstable)
	if _saber_crystal_core_mat != null:
		var hc := col.lerp(Color(1.0, 1.0, 1.0), 0.62)
		_saber_crystal_core_mat.albedo_color = hc
		_saber_crystal_core_mat.emission = hc
	if is_instance_valid(_saber_crystal_light):
		_saber_crystal_light.light_color = col
		_saber_crystal_light.visible = show_crystal


func _rebuild_saber_workbench_preview() -> void:
	if not is_instance_valid(_saber_workbench_saber):
		return
	_saber_workbench_saber.apply_profile(_working_profile)
	_update_workbench_kyber_crystal()
	if _saber_workbench_ignited:
		if not _saber_workbench_saber.is_ignited:
			_saber_workbench_saber.ignite(true)
	else:
		if _saber_workbench_saber.is_ignited:
			_saber_workbench_saber.retract(true)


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

	if _trooper_model_node == null or not is_instance_valid(_trooper_model_node):
		var model: Node3D = TrooperController.instantiate_clone_skin_model(CLONE_BASE_GLB_PATH)
		if model != null:
			model.name = "CloneTrooperPreview"
			_trooper_preview_root.add_child(model)
			_trooper_model_node = model
			_trooper_preview_skel = _find_first_skeleton_in(model)
			_apply_trooper_straight_armory_idle(_trooper_model_node)

	var mounted_in_hand := false
	if _trooper_model_node != null and is_instance_valid(_trooper_model_node):
		CloneAppearance.apply_to_model(_trooper_model_node, _trooper_preview_skel, _working_clone_profile)
		mounted_in_hand = _mount_trooper_preview_rifle(_trooper_model_node)
		_ground_preview_character(_trooper_preview_root, _trooper_preview_skel)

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
	if not is_instance_valid(node):
		return null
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
	for raw_p: Variant in players:
		if not is_instance_valid(raw_p) or not (raw_p is AnimationPlayer):
			continue
		var ap := raw_p as AnimationPlayer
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
	var ap := root_node.get_node_or_null("PreviewAnimPlayer") as AnimationPlayer
	if ap != null and ap.is_playing() and ap.current_animation == clip_name and int(ap.get_meta("target_skel_id", -1)) == skel.get_instance_id():
		return true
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

	if ap == null:
		ap = AnimationPlayer.new()
		ap.name = "PreviewAnimPlayer"
		root_node.add_child(ap)
		ap.root_node = NodePath("..")
	ap.set_meta("target_skel_id", skel.get_instance_id())
	var lib: AnimationLibrary = ap.get_animation_library("") if ap.has_animation_library("") else AnimationLibrary.new()
	if not ap.has_animation_library(""):
		ap.add_animation_library("", lib)
	if lib.has_animation(clip_name):
		lib.remove_animation(clip_name)
	lib.add_animation(clip_name, retargeted)
	ap.play(clip_name)
	ap.advance(0.18)
	return true


## Plays the rebuilt v1.14.0 dead-straight forward-facing Battlefront II Armory breathing idle
## (`trooper_idle_rifle`, |head_yaw| <= 1.3 deg, 0.000m foot drift, exact 0.266m DC-15S palm grip)
## with real-time analytical 2-bone arm-vs-torso self-collision guard attached.
func _apply_trooper_straight_armory_idle(root_node: Node3D) -> bool:
	if not _apply_preview_idle_pose(root_node, TROOPER_ANIM_LIB_PATH, "trooper_idle_rifle"):
		return false
	var skel := _find_first_skeleton_in(root_node)
	if skel == null:
		return false
	var clr_mod := skel.get_node_or_null("ArmClearanceModifier") as TrooperController.PistolStanceModifier
	if clr_mod == null:
		clr_mod = TrooperController.PistolStanceModifier.new()
		clr_mod.name = "ArmClearanceModifier"
		clr_mod.pistol_weight = 0.0
		clr_mod.aim_weight = 0.0
		clr_mod.vent_weight = 0.0
		clr_mod.arm_clearance_enabled = true
		clr_mod.on_modified = Callable(self, "_sync_trooper_preview_rifle")
		skel.add_child(clr_mod)
	skel.force_update_all_bone_transforms()
	TrooperController.PistolStanceModifier.enforce_both_arms_clearance(skel)
	return true


func _mount_trooper_preview_rifle(model_root: Node3D) -> bool:
	var skel := _find_first_skeleton_in(model_root)
	if skel == null or skel.find_bone("RightHand") < 0:
		return false
	_trooper_preview_skel = skel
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
	var tunic_idx := clampi(int(_working_profile.get("tunic_tint_index", 0)), 0, GameConfig.TUNIC_TINTS.size() - 1)
	var tunic_tint: Color = GameConfig.TUNIC_TINTS[tunic_idx]
	var loaded_body := _try_instance_glb(str(body_entry["path"]), _fallback_character_root)
	var loaded_head := _try_instance_glb(str(head_entry["path"]), _fallback_character_root)
	var hood_path := str(hood_entry.get("path", ""))
	if wear_robe and not hood_path.is_empty():
		var loaded_hood := _try_instance_glb(hood_path, _fallback_character_root)
		if loaded_hood != null:
			_apply_tint_to_meshes(loaded_hood, robe_tint)
	if loaded_body != null:
		_apply_tint_to_meshes(loaded_body, robe_tint if wear_robe else tunic_tint)
	if loaded_body == null and loaded_head == null and is_instance_valid(_lbl_missing_asset):
		_lbl_missing_asset.text = "Missing Jedi character GLB asset."
		_lbl_missing_asset.visible = true
	elif is_instance_valid(_lbl_missing_asset):
		_lbl_missing_asset.visible = false


func _rebuild_lightsaber_preview() -> void:
	_clear_children(_saber_anchor)
	var hilt_entry := GameConfig.find_entry(GameConfig.HILT_CATALOG, str(_working_profile.get("hilt", "guardian")))
	var blade_col: Color = GameConfig.get_blade_color(str(_working_profile.get("blade_color", "blue")))
	var hilt_root := _try_instance_glb(str(hilt_entry["path"]), _saber_anchor)
	if hilt_root == null:
		return
	var emitter_pos := Vector3(0.0, 0.136, 0.0)
	var em := hilt_root.find_child("Emitter", true, false) as Node3D
	if em != null:
		emitter_pos = em.position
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
	_saber_anchor.add_child(blade_mi)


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
	if not is_instance_valid(root):
		return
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


func _has_any_mesh(node: Node) -> bool:
	if not is_instance_valid(node):
		return false
	if node is MeshInstance3D and (node as MeshInstance3D).mesh != null:
		return true
	for child in node.get_children():
		if _has_any_mesh(child):
			return true
	return false


func _clear_children(node: Node) -> void:
	if not is_instance_valid(node):
		return
	for child in node.get_children():
		child.queue_free()


# ------------------------------------------------------------------------------
# Minimalist Frameless Episode III / Battlefront II Sidebar UI
# ------------------------------------------------------------------------------

func _build_ui() -> void:
	# Feathered right-edge scrim (keeps left 66% completely open over the Burning Temple!)
	var right_scrim := TextureRect.new()
	right_scrim.name = "RightFeatheredScrim"
	right_scrim.set_anchors_preset(Control.PRESET_FULL_RECT)
	right_scrim.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	right_scrim.stretch_mode = TextureRect.STRETCH_SCALE
	right_scrim.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var rg := Gradient.new()
	rg.offsets = PackedFloat32Array([0.0, 0.54, 0.72, 1.0])
	rg.colors = PackedColorArray([
		Color(0.012, 0.014, 0.022, 0.0),
		Color(0.012, 0.014, 0.022, 0.0),
		Color(0.012, 0.014, 0.022, 0.62),
		Color(0.010, 0.012, 0.020, 0.86),
	])
	var rtex := GradientTexture2D.new()
	rtex.gradient = rg
	rtex.fill_from = Vector2(0.0, 0.5)
	rtex.fill_to = Vector2(1.0, 0.5)
	rtex.width = 256
	rtex.height = 4
	right_scrim.texture = rtex
	add_child(right_scrim)

	_lbl_missing_asset = Label.new()
	_lbl_missing_asset.visible = false
	_lbl_missing_asset.set_anchors_preset(Control.PRESET_TOP_LEFT)
	_lbl_missing_asset.offset_left = 36.0
	_lbl_missing_asset.offset_top = 36.0
	_lbl_missing_asset.add_theme_font_size_override("font_size", 13)
	_lbl_missing_asset.add_theme_color_override("font_color", Color(1.0, 0.45, 0.35))
	add_child(_lbl_missing_asset)

	# Ultra-minimal bottom-left camera orbit control pills
	var spin_bar := HBoxContainer.new()
	spin_bar.set_anchors_preset(Control.PRESET_BOTTOM_LEFT)
	spin_bar.offset_left = 34.0
	spin_bar.offset_top = -54.0
	spin_bar.offset_right = 460.0
	spin_bar.offset_bottom = -22.0
	spin_bar.add_theme_constant_override("separation", 6)
	add_child(spin_bar)

	var btn_rot_l := _make_ghost_btn("<")
	btn_rot_l.custom_minimum_size = Vector2(34, 30)
	btn_rot_l.pressed.connect(func(): _rotate_manual(-0.55))
	spin_bar.add_child(btn_rot_l)

	_btn_auto_spin = _make_ghost_btn("Spin")
	_btn_auto_spin.custom_minimum_size = Vector2(70, 30)
	_btn_auto_spin.pressed.connect(_toggle_auto_spin)
	spin_bar.add_child(_btn_auto_spin)

	var btn_rot_r := _make_ghost_btn(">")
	btn_rot_r.custom_minimum_size = Vector2(34, 30)
	btn_rot_r.pressed.connect(func(): _rotate_manual(0.55))
	spin_bar.add_child(btn_rot_r)

	var btn_cam_rst := _make_ghost_btn("Reset View")
	btn_cam_rst.custom_minimum_size = Vector2(96, 30)
	btn_cam_rst.pressed.connect(_reset_camera_view)
	spin_bar.add_child(btn_cam_rst)

	_btn_toggle_saber_blade = _make_ghost_btn("Blade: ON")
	_btn_toggle_saber_blade.custom_minimum_size = Vector2(96, 30)
	_btn_toggle_saber_blade.visible = false
	_btn_toggle_saber_blade.pressed.connect(func(): set_saber_blade_ignited(not _saber_workbench_ignited))
	spin_bar.add_child(_btn_toggle_saber_blade)

	# Frameless Minimalist Right Column (390 px wide — no bulky box border!)
	var outer := VBoxContainer.new()
	outer.name = "CustomizerPanel"
	outer.set_anchors_preset(Control.PRESET_RIGHT_WIDE)
	outer.offset_left = -418.0
	outer.offset_top = 34.0
	outer.offset_right = -30.0
	outer.offset_bottom = -28.0
	outer.add_theme_constant_override("separation", 14)
	add_child(outer)

	# Top Mode Tabs: JEDI  |  LIGHTSABER  |  CLONE
	_mode_bar_wrap = _wrap_nav_row("mode", outer, null)
	var mode_bar := HBoxContainer.new()
	mode_bar.name = "ModeSwitcher"
	mode_bar.add_theme_constant_override("separation", 10)
	_mode_bar_wrap.add_child(mode_bar)

	_btn_mode_jedi = _make_underline_tab("JEDI")
	_btn_mode_jedi.add_theme_font_size_override("font_size", 14)
	_btn_mode_jedi.pressed.connect(func():
		_select_nav_row_by_id("mode")
		_on_mode_tab_pressed("jedi")
	)
	mode_bar.add_child(_btn_mode_jedi)

	_btn_mode_saber = _make_underline_tab("LIGHTSABER")
	_btn_mode_saber.add_theme_font_size_override("font_size", 14)
	_btn_mode_saber.pressed.connect(func():
		_select_nav_row_by_id("mode")
		_on_mode_tab_pressed("saber")
	)
	mode_bar.add_child(_btn_mode_saber)

	_btn_mode_trooper = _make_underline_tab("CLONE")
	_btn_mode_trooper.add_theme_font_size_override("font_size", 14)
	_btn_mode_trooper.pressed.connect(func():
		_select_nav_row_by_id("mode")
		_on_mode_tab_pressed("trooper")
	)
	mode_bar.add_child(_btn_mode_trooper)

	outer.add_child(_make_hairline())

	_scroll_container = ScrollContainer.new()
	_scroll_container.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_scroll_container.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_scroll_container.follow_focus = false
	outer.add_child(_scroll_container)

	var scroll_stack := VBoxContainer.new()
	scroll_stack.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_scroll_container.add_child(scroll_stack)

	_build_jedi_fields(scroll_stack)
	_build_saber_forge_fields(scroll_stack)
	_build_trooper_modular_fields(scroll_stack)

	outer.add_child(_make_hairline())

	# Compact Minimal Footer (Random · Reset / Back · Save)
	_util_row_wrap = _wrap_nav_row("footer_util", outer, null)
	var util_row := HBoxContainer.new()
	util_row.add_theme_constant_override("separation", 10)
	_util_row_wrap.add_child(util_row)

	_btn_rand = _make_ghost_btn("Randomize")
	_btn_rand.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_btn_rand.pressed.connect(func():
		_footer_util_col = 0
		_select_nav_row_by_id("footer_util")
		_on_randomize_pressed()
	)
	util_row.add_child(_btn_rand)

	_btn_reset = _make_ghost_btn("Default")
	_btn_reset.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_btn_reset.pressed.connect(func():
		_footer_util_col = 1
		_select_nav_row_by_id("footer_util")
		_on_reset_default_pressed()
	)
	util_row.add_child(_btn_reset)

	_actions_row_wrap = _wrap_nav_row("footer_actions", outer, null)
	var actions := HBoxContainer.new()
	actions.add_theme_constant_override("separation", 12)
	_actions_row_wrap.add_child(actions)

	_btn_cancel = _make_action_btn("Back", COL_MUTED)
	_btn_cancel.pressed.connect(func():
		_footer_action_col = 0
		_select_nav_row_by_id("footer_actions")
		_on_cancel_pressed()
	)
	actions.add_child(_btn_cancel)

	_btn_save = _make_action_btn("Apply" if embedded_mode else "Save", COL_IVORY)
	_btn_save.pressed.connect(func():
		_footer_action_col = 1
		_select_nav_row_by_id("footer_actions")
		_on_save_and_back()
	)
	actions.add_child(_btn_save)


func _build_jedi_fields(parent: VBoxContainer) -> void:
	_jedi_fields = VBoxContainer.new()
	_jedi_fields.name = "JediFields"
	_jedi_fields.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_jedi_fields.add_theme_constant_override("separation", 8)
	parent.add_child(_jedi_fields)

	var body_row := _add_minimal_cycle(_jedi_fields, "body", "BODY", func(d: int): _cycle_catalog("body", GameConfig.BODY_CATALOG, d))
	_lbl_body_val = body_row["label"]
	_first_focus_btn = body_row["next_btn"]

	var head_row := _add_minimal_cycle(_jedi_fields, "head", "HEAD", func(d: int): _cycle_catalog("head", GameConfig.HEAD_CATALOG, d))
	_lbl_head_val = head_row["label"]

	var hair_row := _add_minimal_cycle(_jedi_fields, "hair", "HAIR", func(d: int): _cycle_catalog("hair", GameConfig.HAIR_CATALOG, d))
	_lbl_hair_val = hair_row["label"]
	_btn_hair_prev = hair_row["prev_btn"]
	_btn_hair_next = hair_row["next_btn"]

	var beard_row := _add_minimal_cycle(_jedi_fields, "beard", "BEARD", func(d: int): _cycle_catalog("beard", GameConfig.JEDI_BEARD_CATALOG, d))
	_lbl_beard_val = beard_row["label"]

	var scar_row := _add_minimal_cycle(_jedi_fields, "scar", "FACIAL SCAR", func(d: int): _cycle_catalog("scar", GameConfig.JEDI_SCAR_CATALOG, d))
	_lbl_scar_val = scar_row["label"]

	var skin_row := _add_minimal_cycle(_jedi_fields, "skin_tone", "SKIN TONE", func(d: int): _cycle_catalog("skin_tone", GameConfig.JEDI_SKIN_TONES, d))
	_lbl_skin_tone_val = skin_row["label"]

	var braid_row := _add_minimal_cycle(_jedi_fields, "padawan_braid", "PADAWAN BRAID", func(d: int): _cycle_catalog("padawan_braid", GameConfig.JEDI_BRAID_CATALOG, d))
	_lbl_braid_val = braid_row["label"]

	var hair_col_cap := _make_section_label("HAIR COLOR")
	var hair_col_wrap := _wrap_nav_row("hair_color", _jedi_fields, hair_col_cap)
	var hair_col_vbox := VBoxContainer.new()
	hair_col_vbox.add_theme_constant_override("separation", 4)
	hair_col_wrap.add_child(hair_col_vbox)
	hair_col_vbox.add_child(hair_col_cap)
	var hair_col_row := HBoxContainer.new()
	hair_col_row.add_theme_constant_override("separation", 8)
	hair_col_vbox.add_child(hair_col_row)
	_hair_swatch_btns.clear()
	for hi in GameConfig.HAIR_COLORS.size():
		var sw := _make_swatch_btn(GameConfig.HAIR_COLORS[hi], str(GameConfig.HAIR_COLOR_NAMES[hi]))
		sw.pressed.connect(func():
			_select_nav_row_by_id("hair_color")
			_select_hair_color(hi)
		)
		hair_col_row.add_child(sw)
		_hair_swatch_btns.append(sw)

	var robe_row := _add_minimal_cycle(_jedi_fields, "robe", "ROBE", func(_d: int): _toggle_wear_robe())
	_lbl_robe_val = robe_row["label"]

	var hood_row := _add_minimal_cycle(_jedi_fields, "hood", "HOOD", func(d: int): _cycle_catalog("hood", GameConfig.HOOD_CATALOG, d))
	_lbl_hood_val = hood_row["label"]
	_btn_hood_prev = hood_row["prev_btn"]
	_btn_hood_next = hood_row["next_btn"]

	var robe_col_cap := _make_section_label("OUTER ROBE COLOR")
	robe_col_cap.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var robe_sw_wrap := _wrap_nav_row("robe_tint", _jedi_fields, robe_col_cap)
	var robe_sw_vbox := VBoxContainer.new()
	robe_sw_vbox.add_theme_constant_override("separation", 4)
	robe_sw_wrap.add_child(robe_sw_vbox)
	var robe_hdr := HBoxContainer.new()
	robe_sw_vbox.add_child(robe_hdr)
	robe_hdr.add_child(robe_col_cap)
	_lbl_robe_tint_val = Label.new()
	_lbl_robe_tint_val.add_theme_font_size_override("font_size", 11)
	_lbl_robe_tint_val.add_theme_color_override("font_color", COL_IVORY)
	robe_hdr.add_child(_lbl_robe_tint_val)
	var robe_sw_row := HBoxContainer.new()
	robe_sw_row.add_theme_constant_override("separation", 8)
	robe_sw_vbox.add_child(robe_sw_row)
	_robe_swatch_btns.clear()
	for i in GameConfig.ROBE_TINTS.size():
		var col: Color = Color(0.32, 0.21, 0.14) * GameConfig.ROBE_TINTS[i]
		var sw := _make_swatch_btn(col, str(GameConfig.ROBE_TINT_NAMES[i]))
		sw.pressed.connect(func():
			_select_nav_row_by_id("robe_tint")
			_select_robe_tint(i)
		)
		robe_sw_row.add_child(sw)
		_robe_swatch_btns.append(sw)

	var tunic_col_cap := _make_section_label("INNER TUNIC COLOR")
	tunic_col_cap.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var tunic_sw_wrap := _wrap_nav_row("tunic_tint", _jedi_fields, tunic_col_cap)
	var tunic_sw_vbox := VBoxContainer.new()
	tunic_sw_vbox.add_theme_constant_override("separation", 4)
	tunic_sw_wrap.add_child(tunic_sw_vbox)
	var tunic_hdr := HBoxContainer.new()
	tunic_sw_vbox.add_child(tunic_hdr)
	tunic_hdr.add_child(tunic_col_cap)
	_lbl_tunic_tint_val = Label.new()
	_lbl_tunic_tint_val.add_theme_font_size_override("font_size", 11)
	_lbl_tunic_tint_val.add_theme_color_override("font_color", COL_IVORY)
	tunic_hdr.add_child(_lbl_tunic_tint_val)
	var tunic_sw_row := HBoxContainer.new()
	tunic_sw_row.add_theme_constant_override("separation", 6)
	tunic_sw_vbox.add_child(tunic_sw_row)
	_tunic_swatch_btns.clear()
	for ti in GameConfig.TUNIC_TINTS.size():
		var tcol: Color = Color(0.88, 0.80, 0.70) * GameConfig.TUNIC_TINTS[ti]
		var tsw := _make_swatch_btn(tcol, str(GameConfig.TUNIC_TINT_NAMES[ti]))
		tsw.pressed.connect(func():
			_select_nav_row_by_id("tunic_tint")
			_select_tunic_tint(ti)
		)
		tunic_sw_row.add_child(tsw)
		_tunic_swatch_btns.append(tsw)

	var hilt_row := _add_minimal_cycle(_jedi_fields, "hilt", "LIGHTSABER", func(d: int): _cycle_saber_preset(d))
	_lbl_hilt_val = hilt_row["label"]

	var blade_hdr := _make_section_label("KYBER BLADE")
	_lbl_blade_val = blade_hdr
	var blade_wrap := _wrap_nav_row("blade_color", _jedi_fields, blade_hdr)
	var blade_vbox := VBoxContainer.new()
	blade_vbox.add_theme_constant_override("separation", 5)
	blade_wrap.add_child(blade_vbox)
	blade_vbox.add_child(blade_hdr)

	var blade_grid := GridContainer.new()
	blade_grid.columns = 5
	blade_grid.add_theme_constant_override("h_separation", 6)
	blade_grid.add_theme_constant_override("v_separation", 6)
	blade_vbox.add_child(blade_grid)
	_blade_color_btns.clear()
	for ci in GameConfig.BLADE_COLOR_WEIGHTS.size():
		var entry: Dictionary = GameConfig.BLADE_COLOR_WEIGHTS[ci]
		var cid := str(entry["id"])
		var sw := _make_kyber_crystal_btn(cid, entry["color"], str(entry["name"]), ci, 50)
		sw.pressed.connect(func():
			_select_nav_row_by_id("blade_color")
			_select_blade_color(cid)
		)
		blade_grid.add_child(sw)
		_blade_color_btns.append(sw)

	var npc_wrap := _wrap_nav_row("npc_no_robes", _jedi_fields, null)
	_btn_npc_jedi_no_robes = CheckButton.new()
	_btn_npc_jedi_no_robes.name = "NpcJediNoRobesToggle"
	_btn_npc_jedi_no_robes.text = "AI Jedi Without Robes"
	_btn_npc_jedi_no_robes.button_pressed = _working_npc_jedi_no_robes
	_btn_npc_jedi_no_robes.focus_mode = Control.FOCUS_NONE
	_btn_npc_jedi_no_robes.add_theme_font_size_override("font_size", 12)
	_btn_npc_jedi_no_robes.add_theme_color_override("font_color", COL_MUTED)
	_btn_npc_jedi_no_robes.add_theme_color_override("font_pressed_color", COL_IVORY)
	_btn_npc_jedi_no_robes.add_theme_color_override("font_focus_color", COL_GOLD)
	_btn_npc_jedi_no_robes.toggled.connect(func(v: bool):
		_select_nav_row_by_id("npc_no_robes")
		_working_npc_jedi_no_robes = v
	)
	npc_wrap.add_child(_btn_npc_jedi_no_robes)


func _build_saber_forge_fields(parent: VBoxContainer) -> void:
	_saber_fields = VBoxContainer.new()
	_saber_fields.name = "SaberForgeFields"
	_saber_fields.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_saber_fields.add_theme_constant_override("separation", 10)
	_saber_fields.visible = false
	parent.add_child(_saber_fields)

	# Iconic One-Click Star Wars Presets (Anakin, Obi-Wan, Luke, Mace, Rey, Kylo, Kanan, Temple Guard)
	var preset_row := _add_minimal_cycle(_saber_fields, "saber_preset", "CANON PRESET", func(d: int): _cycle_saber_preset(d))
	_lbl_saber_preset_val = preset_row["label"]

	# 3 Minimalist Fallen Order Sub-Tabs: PARTS · MATERIALS · BLADE
	var sub_wrap := _wrap_nav_row("saber_subtab", _saber_fields, null)
	var sub_bar := HBoxContainer.new()
	sub_bar.name = "SaberSubTabs"
	sub_bar.add_theme_constant_override("separation", 6)
	sub_wrap.add_child(sub_bar)

	_saber_subtab_btns.clear()
	for pair in [["parts", "PARTS"], ["materials", "MATERIALS"], ["blade", "BLADE"]]:
		var tid: String = pair[0]
		var lbl: String = pair[1]
		var tb := _make_subtab_btn(lbl)
		tb.name = "SaberSubTab_%s" % tid
		tb.pressed.connect(func():
			_select_nav_row_by_id("saber_subtab")
			_select_saber_subtab(tid, true)
		)
		sub_bar.add_child(tb)
		_saber_subtab_btns[tid] = tb

	# --- PARTS SUB-TAB (Emitter, Switch, Sleeve/Grip, Pommel) ---
	_saber_parts_box = VBoxContainer.new()
	_saber_parts_box.name = "SaberPartsBox"
	_saber_parts_box.add_theme_constant_override("separation", 8)
	_saber_fields.add_child(_saber_parts_box)

	var em_row := _add_minimal_cycle(_saber_parts_box, "saber_emitter", "EMITTER", func(d: int): _cycle_saber_part("saber_emitter", GameConfig.SABER_EMITTER_CATALOG, d, "saber_emitter"))
	_lbl_saber_emitter_val = em_row["label"]

	var sw_row := _add_minimal_cycle(_saber_parts_box, "saber_switch", "SWITCH", func(d: int): _cycle_saber_part("saber_switch", GameConfig.SABER_SWITCH_CATALOG, d, "saber_switch"))
	_lbl_saber_switch_val = sw_row["label"]

	var sl_row := _add_minimal_cycle(_saber_parts_box, "saber_sleeve", "SLEEVE / GRIP", func(d: int): _cycle_saber_part("saber_sleeve", GameConfig.SABER_SLEEVE_CATALOG, d, "saber_sleeve"))
	_lbl_saber_sleeve_val = sl_row["label"]

	var pm_row := _add_minimal_cycle(_saber_parts_box, "saber_pommel", "POMMEL", func(d: int): _cycle_saber_part("saber_pommel", GameConfig.SABER_POMMEL_CATALOG, d, "saber_pommel"))
	_lbl_saber_pommel_val = pm_row["label"]

	# --- MATERIALS SUB-TAB (Primary Metal, Secondary Metal, Grip Material, Surface Wear) ---
	_saber_mats_box = VBoxContainer.new()
	_saber_mats_box.name = "SaberMaterialsBox"
	_saber_mats_box.add_theme_constant_override("separation", 8)
	_saber_mats_box.visible = false
	_saber_fields.add_child(_saber_mats_box)

	# Primary Metal (12 swatches in 6x2 grid)
	var pmat_cap := _make_section_label("PRIMARY METAL")
	pmat_cap.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var pmat_wrap := _wrap_nav_row("saber_primary_mat", _saber_mats_box, pmat_cap)
	var pmat_vbox := VBoxContainer.new()
	pmat_vbox.add_theme_constant_override("separation", 5)
	pmat_wrap.add_child(pmat_vbox)
	var pmat_hdr := HBoxContainer.new()
	pmat_vbox.add_child(pmat_hdr)
	pmat_hdr.add_child(pmat_cap)
	_lbl_saber_pmat_val = Label.new()
	_lbl_saber_pmat_val.add_theme_font_size_override("font_size", 11)
	_lbl_saber_pmat_val.add_theme_color_override("font_color", COL_IVORY)
	pmat_hdr.add_child(_lbl_saber_pmat_val)
	var pmat_grid := GridContainer.new()
	pmat_grid.columns = 6
	pmat_grid.add_theme_constant_override("h_separation", 6)
	pmat_grid.add_theme_constant_override("v_separation", 6)
	pmat_vbox.add_child(pmat_grid)
	_saber_pmat_btns.clear()
	for entry in GameConfig.SABER_METAL_CATALOG:
		var mid := str(entry["id"])
		var sw := _make_swatch_btn(entry["color"], str(entry["name"]))
		sw.custom_minimum_size = Vector2(0, 26)
		sw.pressed.connect(func():
			_select_nav_row_by_id("saber_primary_mat")
			_select_saber_material("saber_primary_mat", mid)
		)
		pmat_grid.add_child(sw)
		_saber_pmat_btns.append(sw)

	# Secondary Metal (12 swatches in 6x2 grid)
	var smat_cap := _make_section_label("SECONDARY / ACCENT")
	smat_cap.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var smat_wrap := _wrap_nav_row("saber_secondary_mat", _saber_mats_box, smat_cap)
	var smat_vbox := VBoxContainer.new()
	smat_vbox.add_theme_constant_override("separation", 5)
	smat_wrap.add_child(smat_vbox)
	var smat_hdr := HBoxContainer.new()
	smat_vbox.add_child(smat_hdr)
	smat_hdr.add_child(smat_cap)
	_lbl_saber_smat_val = Label.new()
	_lbl_saber_smat_val.add_theme_font_size_override("font_size", 11)
	_lbl_saber_smat_val.add_theme_color_override("font_color", COL_IVORY)
	smat_hdr.add_child(_lbl_saber_smat_val)
	var smat_grid := GridContainer.new()
	smat_grid.columns = 6
	smat_grid.add_theme_constant_override("h_separation", 6)
	smat_grid.add_theme_constant_override("v_separation", 6)
	smat_vbox.add_child(smat_grid)
	_saber_smat_btns.clear()
	for entry in GameConfig.SABER_METAL_CATALOG:
		var mid := str(entry["id"])
		var sw := _make_swatch_btn(entry["color"], str(entry["name"]))
		sw.custom_minimum_size = Vector2(0, 26)
		sw.pressed.connect(func():
			_select_nav_row_by_id("saber_secondary_mat")
			_select_saber_material("saber_secondary_mat", mid)
		)
		smat_grid.add_child(sw)
		_saber_smat_btns.append(sw)

	# Grip Material (8 swatches in 4x2 grid)
	var gmat_cap := _make_section_label("GRIP FINISH")
	gmat_cap.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var gmat_wrap := _wrap_nav_row("saber_grip_mat", _saber_mats_box, gmat_cap)
	var gmat_vbox := VBoxContainer.new()
	gmat_vbox.add_theme_constant_override("separation", 5)
	gmat_wrap.add_child(gmat_vbox)
	var gmat_hdr := HBoxContainer.new()
	gmat_vbox.add_child(gmat_hdr)
	gmat_hdr.add_child(gmat_cap)
	_lbl_saber_gmat_val = Label.new()
	_lbl_saber_gmat_val.add_theme_font_size_override("font_size", 11)
	_lbl_saber_gmat_val.add_theme_color_override("font_color", COL_IVORY)
	gmat_hdr.add_child(_lbl_saber_gmat_val)
	var gmat_grid := GridContainer.new()
	gmat_grid.columns = 4
	gmat_grid.add_theme_constant_override("h_separation", 6)
	gmat_grid.add_theme_constant_override("v_separation", 6)
	gmat_vbox.add_child(gmat_grid)
	_saber_gmat_btns.clear()
	for entry in GameConfig.SABER_GRIP_CATALOG:
		var gid := str(entry["id"])
		var sw := _make_swatch_btn(entry["color"], str(entry["name"]))
		sw.custom_minimum_size = Vector2(0, 26)
		sw.pressed.connect(func():
			_select_nav_row_by_id("saber_grip_mat")
			_select_saber_material("saber_grip_mat", gid)
		)
		gmat_grid.add_child(sw)
		_saber_gmat_btns.append(sw)

	# Surface Wear Condition
	var wear_row := _add_minimal_cycle(_saber_mats_box, "saber_wear", "SURFACE CONDITION", func(d: int): _cycle_saber_part("saber_wear", GameConfig.SABER_WEAR_CATALOG, d, "saber_materials"))
	_lbl_saber_wear_val = wear_row["label"]

	# --- BLADE SUB-TAB (10 Kyber Crystals, Blade Style, Ignite/Retract) ---
	_saber_blade_box = VBoxContainer.new()
	_saber_blade_box.name = "SaberBladeBox"
	_saber_blade_box.add_theme_constant_override("separation", 10)
	_saber_blade_box.visible = false
	_saber_fields.add_child(_saber_blade_box)

	var sb_cap := _make_section_label("KYBER CRYSTAL")
	sb_cap.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var sb_wrap := _wrap_nav_row("saber_blade_color", _saber_blade_box, sb_cap)
	var sb_vbox := VBoxContainer.new()
	sb_vbox.add_theme_constant_override("separation", 6)
	sb_wrap.add_child(sb_vbox)
	var sb_hdr := HBoxContainer.new()
	sb_vbox.add_child(sb_hdr)
	sb_hdr.add_child(sb_cap)
	_lbl_saber_blade_col_val = Label.new()
	_lbl_saber_blade_col_val.add_theme_font_size_override("font_size", 12)
	_lbl_saber_blade_col_val.add_theme_color_override("font_color", COL_IVORY)
	sb_hdr.add_child(_lbl_saber_blade_col_val)

	var sb_grid := GridContainer.new()
	sb_grid.name = "KyberCrystalGrid"
	sb_grid.columns = 5
	sb_grid.add_theme_constant_override("h_separation", 7)
	sb_grid.add_theme_constant_override("v_separation", 8)
	sb_vbox.add_child(sb_grid)
	_saber_blade_col_btns.clear()
	for ci in GameConfig.BLADE_COLOR_WEIGHTS.size():
		var entry: Dictionary = GameConfig.BLADE_COLOR_WEIGHTS[ci]
		var cid := str(entry["id"])
		var sw := _make_kyber_crystal_btn(cid, entry["color"], str(entry["name"]), ci, 64)
		sw.pressed.connect(func():
			_select_nav_row_by_id("saber_blade_color")
			_select_blade_color(cid)
		)
		sb_grid.add_child(sw)
		_saber_blade_col_btns.append(sw)

	var bs_row := _add_minimal_cycle(_saber_blade_box, "saber_blade_style", "PLASMA STYLE", func(d: int): _cycle_saber_part("blade_style", GameConfig.SABER_BLADE_STYLE_CATALOG, d, "saber_blade"))
	_lbl_saber_blade_style_val = bs_row["label"]

	var ign_wrap := _wrap_nav_row("saber_ignite", _saber_blade_box, null)
	_btn_saber_ignite_toggle = _make_ghost_btn("Retract Blade (Inspect Hilt)")
	_btn_saber_ignite_toggle.pressed.connect(func():
		_select_nav_row_by_id("saber_ignite")
		set_saber_blade_ignited(not _saber_workbench_ignited)
	)
	ign_wrap.add_child(_btn_saber_ignite_toggle)


func _build_trooper_modular_fields(parent: VBoxContainer) -> void:
	_trooper_fields = VBoxContainer.new()
	_trooper_fields.name = "TrooperFields"
	_trooper_fields.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_trooper_fields.add_theme_constant_override("separation", 8)
	_trooper_fields.visible = false
	parent.add_child(_trooper_fields)

	# 1. LEGION COLOR (single unified color swatch grid applying simultaneously to Helmet, Torso & Legs!)
	var col_cap := _make_section_label("LEGION COLOR")
	col_cap.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var col_wrap := _wrap_nav_row("clone_color", _trooper_fields, col_cap)
	var col_vbox := VBoxContainer.new()
	col_vbox.add_theme_constant_override("separation", 6)
	col_wrap.add_child(col_vbox)

	var col_hdr := HBoxContainer.new()
	col_vbox.add_child(col_hdr)
	col_hdr.add_child(col_cap)
	_lbl_legion_color_val = Label.new()
	_lbl_legion_color_val.add_theme_font_size_override("font_size", 12)
	_lbl_legion_color_val.add_theme_color_override("font_color", COL_IVORY)
	col_hdr.add_child(_lbl_legion_color_val)

	var swatch_grid := GridContainer.new()
	swatch_grid.columns = 5
	swatch_grid.add_theme_constant_override("h_separation", 8)
	swatch_grid.add_theme_constant_override("v_separation", 8)
	col_vbox.add_child(swatch_grid)

	_clone_color_btns.clear()
	_first_trooper_focus_btn = null
	for entry in GameConfig.CLONE_LEGION_COLORS:
		var cid := str(entry["id"])
		var sw := _make_swatch_btn(entry["color"], str(entry["name"]))
		sw.name = "LegionColor_%s" % cid
		sw.custom_minimum_size = Vector2(0, 32)
		sw.pressed.connect(func():
			_select_nav_row_by_id("clone_color")
			_select_legion_color(cid)
		)
		swatch_grid.add_child(sw)
		_clone_color_btns.append(sw)
		if _first_trooper_focus_btn == null:
			_first_trooper_focus_btn = sw

	# 2-4. Per-part Markings (13 iconic Battlefront II / Clone Wars patterns each)
	var hm_row := _add_minimal_cycle(_trooper_fields, "clone_helmet_marking", "HELMET MARKING", func(d: int): _cycle_clone_marking("helmet_marking", GameConfig.CLONE_HELMET_MARKINGS, d, "helmet"))
	_lbl_helmet_marking_val = hm_row["label"]

	var tm_row := _add_minimal_cycle(_trooper_fields, "clone_torso_marking", "TORSO MARKING", func(d: int): _cycle_clone_marking("torso_marking", GameConfig.CLONE_TORSO_MARKINGS, d, "torso"))
	_lbl_torso_marking_val = tm_row["label"]

	var lm_row := _add_minimal_cycle(_trooper_fields, "clone_legs_marking", "LEGS MARKING", func(d: int): _cycle_clone_marking("legs_marking", GameConfig.CLONE_LEGS_MARKINGS, d, "legs"))
	_lbl_legs_marking_val = lm_row["label"]

	# 5-8. Film-grade 3D Tactical Gear
	var vis_row := _add_minimal_cycle(_trooper_fields, "clone_visor", "VISOR", func(d: int): _cycle_clone_gear("visor", GameConfig.CLONE_VISOR_CATALOG, d, "helmet"))
	_lbl_visor_val = vis_row["label"]

	var bp_row := _add_minimal_cycle(_trooper_fields, "clone_backpack", "BACKPACK", func(d: int): _cycle_clone_gear("backpack", GameConfig.CLONE_BACKPACK_CATALOG, d, "back"))
	_lbl_backpack_val = bp_row["label"]

	var kama_row := _add_minimal_cycle(_trooper_fields, "clone_kama", "KAMA CAPE", func(d: int): _cycle_clone_gear("kama", GameConfig.CLONE_KAMA_CATALOG, d, "legs"))
	_lbl_kama_val = kama_row["label"]

	var pld_row := _add_minimal_cycle(_trooper_fields, "clone_pauldron", "PAULDRON", func(d: int): _cycle_clone_gear("pauldron", GameConfig.CLONE_PAULDRON_CATALOG, d, "torso"))
	_lbl_pauldron_val = pld_row["label"]

	var cr_row := _add_minimal_cycle(_trooper_fields, "clone_chest_rig", "CHEST RIG", func(d: int): _cycle_clone_gear("chest_rig", GameConfig.CLONE_CHEST_RIG_CATALOG, d, "torso"))
	_lbl_chest_rig_val = cr_row["label"]

	var aw_row := _add_minimal_cycle(_trooper_fields, "clone_armor_wear", "ARMOR WEAR", func(d: int): _cycle_clone_gear("armor_wear", GameConfig.CLONE_WEAR_CATALOG, d, "torso"))
	_lbl_armor_wear_val = aw_row["label"]

	# 9. Iconic Captain Rex Preset
	var rex_wrap := _wrap_nav_row("clone_rex_preset", _trooper_fields, null)
	_btn_clone_rex_preset = _make_ghost_btn("Equip Captain Rex (CT-7567)")
	_btn_clone_rex_preset.pressed.connect(func():
		_select_nav_row_by_id("clone_rex_preset")
		apply_captain_rex_loadout()
	)
	rex_wrap.add_child(_btn_clone_rex_preset)


func _wrap_nav_row(row_id: String, parent: Control, title_lbl: Label) -> PanelContainer:
	var pc := PanelContainer.new()
	pc.name = "NavRow_%s" % row_id
	pc.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	pc.add_theme_stylebox_override("panel", _make_nav_row_style(false))
	parent.add_child(pc)
	_row_wraps[row_id] = {"panel": pc, "title": title_lbl}
	return pc


func _make_nav_row_style(selected: bool) -> StyleBoxFlat:
	var key := "nav_row_%d" % (1 if selected else 0)
	if _style_cache.has(key):
		return _style_cache[key] as StyleBoxFlat
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color(0.95, 0.82, 0.52, 0.11) if selected else Color(0.0, 0.0, 0.0, 0.0)
	sb.border_color = COL_GOLD if selected else Color(0.0, 0.0, 0.0, 0.0)
	sb.border_width_left = 3
	sb.set_corner_radius_all(2)
	sb.content_margin_left = 8
	sb.content_margin_right = 6
	sb.content_margin_top = 4
	sb.content_margin_bottom = 4
	_style_cache[key] = sb
	return sb


func _add_minimal_cycle(parent: VBoxContainer, row_id: String, caption: String, on_step: Callable) -> Dictionary:
	var cap := _make_section_label(caption)
	var pc := _wrap_nav_row(row_id, parent, cap)
	var wrap := VBoxContainer.new()
	wrap.add_theme_constant_override("separation", 4)
	pc.add_child(wrap)
	wrap.add_child(cap)

	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 6)
	wrap.add_child(row)

	var btn_prev := _make_ghost_btn("<")
	btn_prev.custom_minimum_size = Vector2(36, 32)
	btn_prev.pressed.connect(func():
		_select_nav_row_by_id(row_id)
		on_step.call(-1)
	)
	row.add_child(btn_prev)

	var lbl := Label.new()
	lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	lbl.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	lbl.add_theme_font_size_override("font_size", 14)
	lbl.add_theme_color_override("font_color", COL_TEXT)
	if _font_ui != null:
		lbl.add_theme_font_override("font", _font_ui)
	row.add_child(lbl)

	var btn_next := _make_ghost_btn(">")
	btn_next.custom_minimum_size = Vector2(36, 32)
	btn_next.pressed.connect(func():
		_select_nav_row_by_id(row_id)
		on_step.call(1)
	)
	row.add_child(btn_next)

	return {"title": cap, "prev_btn": btn_prev, "label": lbl, "next_btn": btn_next, "panel": pc}


# ------------------------------------------------------------------------------
# Selection Logic & Persistence
# ------------------------------------------------------------------------------

func _select_saber_subtab(tab_id: String, move_camera: bool = true) -> void:
	_saber_subtab = tab_id
	if is_instance_valid(_saber_parts_box):
		_saber_parts_box.visible = (tab_id == "parts")
	if is_instance_valid(_saber_mats_box):
		_saber_mats_box.visible = (tab_id == "materials")
	if is_instance_valid(_saber_blade_box):
		_saber_blade_box.visible = (tab_id == "blade")
	if move_camera:
		AudioManager.play_2d("flashlight_click", -11.0)
		if tab_id == "blade":
			if not _saber_workbench_ignited:
				set_saber_blade_ignited(true)
			_frame_camera_for_focus("saber_blade")
		elif tab_id == "materials":
			_frame_camera_for_focus("saber_materials")
		else:
			_frame_camera_for_focus("saber_blade" if _saber_workbench_ignited else "saber_full")
	_update_workbench_kyber_crystal()
	_rebuild_nav_rows(get_selected_row_id())
	_refresh_ui_values()


func _frame_camera_for_clone_row(row_id: String) -> void:
	match row_id:
		"clone_helmet_marking", "clone_visor":
			_frame_camera_for_focus("helmet")
		"clone_torso_marking", "clone_pauldron":
			_frame_camera_for_focus("torso")
		"clone_legs_marking", "clone_kama":
			_frame_camera_for_focus("legs")
		"clone_backpack":
			_frame_camera_for_focus("back")
		"clone_color", "clone_rex_preset":
			_frame_camera_for_focus("full")


# ------------------------------------------------------------------------------
# Row-Based Up/Down (Select) & Left/Right (Change Value) Navigation
# ------------------------------------------------------------------------------

func get_selected_row_id() -> String:
	if _selected_row_idx >= 0 and _selected_row_idx < _nav_rows.size():
		return str(_nav_rows[_selected_row_idx]["id"])
	return ""


func _select_nav_row_by_id(row_id: String) -> void:
	for i in _nav_rows.size():
		if str(_nav_rows[i]["id"]) == row_id:
			_selected_row_idx = i
			_refresh_nav_highlight()
			return


func _rebuild_nav_rows(keep_id: String = "") -> void:
	var prev_id := keep_id if not keep_id.is_empty() else get_selected_row_id()
	_nav_rows.clear()
	_nav_rows.append({
		"id": "mode",
		"step": func(d: int): _step_top_mode(d),
		"confirm": func(): _step_top_mode(1),
		"enabled": func() -> bool: return true,
	})
	if _mode == "jedi":
		_nav_rows.append({"id": "body", "step": func(d: int): _cycle_catalog("body", GameConfig.BODY_CATALOG, d), "confirm": func(): _cycle_catalog("body", GameConfig.BODY_CATALOG, 1), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "head", "step": func(d: int): _cycle_catalog("head", GameConfig.HEAD_CATALOG, d), "confirm": func(): _cycle_catalog("head", GameConfig.HEAD_CATALOG, 1), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "hair", "step": func(d: int): _cycle_catalog("hair", GameConfig.HAIR_CATALOG, d), "confirm": func(): _cycle_catalog("hair", GameConfig.HAIR_CATALOG, 1), "enabled": func() -> bool: return GameConfig.head_supports_modular_hair(str(_working_profile.get("head", "human_male_a")))})
		_nav_rows.append({"id": "beard", "step": func(d: int): _cycle_catalog("beard", GameConfig.JEDI_BEARD_CATALOG, d), "confirm": func(): _cycle_catalog("beard", GameConfig.JEDI_BEARD_CATALOG, 1), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "scar", "step": func(d: int): _cycle_catalog("scar", GameConfig.JEDI_SCAR_CATALOG, d), "confirm": func(): _cycle_catalog("scar", GameConfig.JEDI_SCAR_CATALOG, 1), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "skin_tone", "step": func(d: int): _cycle_catalog("skin_tone", GameConfig.JEDI_SKIN_TONES, d), "confirm": func(): _cycle_catalog("skin_tone", GameConfig.JEDI_SKIN_TONES, 1), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "padawan_braid", "step": func(d: int): _cycle_catalog("padawan_braid", GameConfig.JEDI_BRAID_CATALOG, d), "confirm": func(): _cycle_catalog("padawan_braid", GameConfig.JEDI_BRAID_CATALOG, 1), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "hair_color", "step": func(d: int): _step_hair_color(d), "confirm": func(): _step_hair_color(1), "enabled": func() -> bool: return GameConfig.head_supports_modular_hair(str(_working_profile.get("head", "human_male_a")))})
		_nav_rows.append({"id": "robe", "step": func(_d: int): _toggle_wear_robe(), "confirm": func(): _toggle_wear_robe(), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "hood", "step": func(d: int): _cycle_catalog("hood", GameConfig.HOOD_CATALOG, d), "confirm": func(): _cycle_catalog("hood", GameConfig.HOOD_CATALOG, 1), "enabled": func() -> bool: return bool(_working_profile.get("wear_robe", true))})
		_nav_rows.append({"id": "robe_tint", "step": func(d: int): _step_robe_tint(d), "confirm": func(): _step_robe_tint(1), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "tunic_tint", "step": func(d: int): _step_tunic_tint(d), "confirm": func(): _step_tunic_tint(1), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "hilt", "step": func(d: int): _cycle_saber_preset(d), "confirm": func(): _cycle_saber_preset(1), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "blade_color", "step": func(d: int): _step_blade_color(d), "confirm": func(): _step_blade_color(1), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "npc_no_robes", "step": func(_d: int): _toggle_npc_no_robes(), "confirm": func(): _toggle_npc_no_robes(), "enabled": func() -> bool: return true})
	elif _mode == "saber":
		_nav_rows.append({"id": "saber_preset", "step": func(d: int): _cycle_saber_preset(d), "confirm": func(): _cycle_saber_preset(1), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "saber_subtab", "step": func(d: int): _step_saber_subtab(d), "confirm": func(): _step_saber_subtab(1), "enabled": func() -> bool: return true})
		if _saber_subtab == "parts":
			_nav_rows.append({"id": "saber_emitter", "step": func(d: int): _cycle_saber_part("saber_emitter", GameConfig.SABER_EMITTER_CATALOG, d, "saber_emitter"), "confirm": func(): _cycle_saber_part("saber_emitter", GameConfig.SABER_EMITTER_CATALOG, 1, "saber_emitter"), "enabled": func() -> bool: return true})
			_nav_rows.append({"id": "saber_switch", "step": func(d: int): _cycle_saber_part("saber_switch", GameConfig.SABER_SWITCH_CATALOG, d, "saber_switch"), "confirm": func(): _cycle_saber_part("saber_switch", GameConfig.SABER_SWITCH_CATALOG, 1, "saber_switch"), "enabled": func() -> bool: return true})
			_nav_rows.append({"id": "saber_sleeve", "step": func(d: int): _cycle_saber_part("saber_sleeve", GameConfig.SABER_SLEEVE_CATALOG, d, "saber_sleeve"), "confirm": func(): _cycle_saber_part("saber_sleeve", GameConfig.SABER_SLEEVE_CATALOG, 1, "saber_sleeve"), "enabled": func() -> bool: return true})
			_nav_rows.append({"id": "saber_pommel", "step": func(d: int): _cycle_saber_part("saber_pommel", GameConfig.SABER_POMMEL_CATALOG, d, "saber_pommel"), "confirm": func(): _cycle_saber_part("saber_pommel", GameConfig.SABER_POMMEL_CATALOG, 1, "saber_pommel"), "enabled": func() -> bool: return true})
		elif _saber_subtab == "materials":
			_nav_rows.append({"id": "saber_primary_mat", "step": func(d: int): _step_saber_material("saber_primary_mat", GameConfig.SABER_METAL_CATALOG, d), "confirm": func(): _step_saber_material("saber_primary_mat", GameConfig.SABER_METAL_CATALOG, 1), "enabled": func() -> bool: return true})
			_nav_rows.append({"id": "saber_secondary_mat", "step": func(d: int): _step_saber_material("saber_secondary_mat", GameConfig.SABER_METAL_CATALOG, d), "confirm": func(): _step_saber_material("saber_secondary_mat", GameConfig.SABER_METAL_CATALOG, 1), "enabled": func() -> bool: return true})
			_nav_rows.append({"id": "saber_grip_mat", "step": func(d: int): _step_saber_material("saber_grip_mat", GameConfig.SABER_GRIP_CATALOG, d), "confirm": func(): _step_saber_material("saber_grip_mat", GameConfig.SABER_GRIP_CATALOG, 1), "enabled": func() -> bool: return true})
			_nav_rows.append({"id": "saber_wear", "step": func(d: int): _cycle_saber_part("saber_wear", GameConfig.SABER_WEAR_CATALOG, d, "saber_materials"), "confirm": func(): _cycle_saber_part("saber_wear", GameConfig.SABER_WEAR_CATALOG, 1, "saber_materials"), "enabled": func() -> bool: return true})
		else:
			_nav_rows.append({"id": "saber_blade_color", "step": func(d: int): _step_blade_color(d), "confirm": func(): _step_blade_color(1), "enabled": func() -> bool: return true})
			_nav_rows.append({"id": "saber_blade_style", "step": func(d: int): _cycle_saber_part("blade_style", GameConfig.SABER_BLADE_STYLE_CATALOG, d, "saber_blade"), "confirm": func(): _cycle_saber_part("blade_style", GameConfig.SABER_BLADE_STYLE_CATALOG, 1, "saber_blade"), "enabled": func() -> bool: return true})
			_nav_rows.append({"id": "saber_ignite", "step": func(_d: int): set_saber_blade_ignited(not _saber_workbench_ignited), "confirm": func(): set_saber_blade_ignited(not _saber_workbench_ignited), "enabled": func() -> bool: return true})
	else:
		_nav_rows.append({"id": "clone_color", "step": func(d: int): _step_legion_color(d), "confirm": func(): _step_legion_color(1), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "clone_helmet_marking", "step": func(d: int): _cycle_clone_marking("helmet_marking", GameConfig.CLONE_HELMET_MARKINGS, d, "helmet"), "confirm": func(): _cycle_clone_marking("helmet_marking", GameConfig.CLONE_HELMET_MARKINGS, 1, "helmet"), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "clone_torso_marking", "step": func(d: int): _cycle_clone_marking("torso_marking", GameConfig.CLONE_TORSO_MARKINGS, d, "torso"), "confirm": func(): _cycle_clone_marking("torso_marking", GameConfig.CLONE_TORSO_MARKINGS, 1, "torso"), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "clone_legs_marking", "step": func(d: int): _cycle_clone_marking("legs_marking", GameConfig.CLONE_LEGS_MARKINGS, d, "legs"), "confirm": func(): _cycle_clone_marking("legs_marking", GameConfig.CLONE_LEGS_MARKINGS, 1, "legs"), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "clone_visor", "step": func(d: int): _cycle_clone_gear("visor", GameConfig.CLONE_VISOR_CATALOG, d, "helmet"), "confirm": func(): _cycle_clone_gear("visor", GameConfig.CLONE_VISOR_CATALOG, 1, "helmet"), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "clone_backpack", "step": func(d: int): _cycle_clone_gear("backpack", GameConfig.CLONE_BACKPACK_CATALOG, d, "back"), "confirm": func(): _cycle_clone_gear("backpack", GameConfig.CLONE_BACKPACK_CATALOG, 1, "back"), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "clone_kama", "step": func(d: int): _cycle_clone_gear("kama", GameConfig.CLONE_KAMA_CATALOG, d, "legs"), "confirm": func(): _cycle_clone_gear("kama", GameConfig.CLONE_KAMA_CATALOG, 1, "legs"), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "clone_pauldron", "step": func(d: int): _cycle_clone_gear("pauldron", GameConfig.CLONE_PAULDRON_CATALOG, d, "torso"), "confirm": func(): _cycle_clone_gear("pauldron", GameConfig.CLONE_PAULDRON_CATALOG, 1, "torso"), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "clone_chest_rig", "step": func(d: int): _cycle_clone_gear("chest_rig", GameConfig.CLONE_CHEST_RIG_CATALOG, d, "torso"), "confirm": func(): _cycle_clone_gear("chest_rig", GameConfig.CLONE_CHEST_RIG_CATALOG, 1, "torso"), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "clone_armor_wear", "step": func(d: int): _cycle_clone_gear("armor_wear", GameConfig.CLONE_WEAR_CATALOG, d, "torso"), "confirm": func(): _cycle_clone_gear("armor_wear", GameConfig.CLONE_WEAR_CATALOG, 1, "torso"), "enabled": func() -> bool: return true})
		_nav_rows.append({"id": "clone_rex_preset", "step": func(_d: int): apply_captain_rex_loadout(), "confirm": func(): apply_captain_rex_loadout(), "enabled": func() -> bool: return true})
	_nav_rows.append({
		"id": "footer_util",
		"step": func(d: int):
			_footer_util_col = (_footer_util_col + (1 if d >= 0 else 1)) % 2
			AudioManager.play_2d("flashlight_click", -13.0)
			_refresh_nav_highlight(),
		"confirm": func():
			if _footer_util_col == 0:
				_on_randomize_pressed()
			else:
				_on_reset_default_pressed(),
		"enabled": func() -> bool: return true,
	})
	_nav_rows.append({
		"id": "footer_actions",
		"step": func(d: int):
			_footer_action_col = (_footer_action_col + (1 if d >= 0 else 1)) % 2
			AudioManager.play_2d("flashlight_click", -13.0)
			_refresh_nav_highlight(),
		"confirm": func():
			if _footer_action_col == 0:
				_on_cancel_pressed()
			else:
				_on_save_and_back(),
		"enabled": func() -> bool: return true,
	})

	var found := -1
	for i in _nav_rows.size():
		if str(_nav_rows[i]["id"]) == prev_id and bool((_nav_rows[i]["enabled"] as Callable).call()):
			found = i
			break
	if found < 0:
		found = mini(1, _nav_rows.size() - 1)
	_selected_row_idx = found
	_refresh_nav_highlight()


func nav_move(dir: int) -> void:
	if _nav_rows.is_empty():
		return
	var step := 1 if dir >= 0 else -1
	var count := _nav_rows.size()
	for offset in range(1, count + 1):
		var cand := (_selected_row_idx + step * offset + count * 4) % count
		var en_cb: Callable = _nav_rows[cand]["enabled"]
		if bool(en_cb.call()):
			_selected_row_idx = cand
			AudioManager.play_2d("flashlight_click", -14.0)
			_refresh_nav_highlight()
			if _mode == "trooper":
				_frame_camera_for_clone_row(get_selected_row_id())
			return


func nav_adjust(dir: int) -> void:
	if _selected_row_idx < 0 or _selected_row_idx >= _nav_rows.size():
		return
	var row: Dictionary = _nav_rows[_selected_row_idx]
	if not bool((row["enabled"] as Callable).call()):
		return
	(row["step"] as Callable).call(1 if dir >= 0 else -1)


func nav_confirm() -> void:
	if _selected_row_idx < 0 or _selected_row_idx >= _nav_rows.size():
		return
	var row: Dictionary = _nav_rows[_selected_row_idx]
	if not bool((row["enabled"] as Callable).call()):
		return
	(row["confirm"] as Callable).call()


func _refresh_nav_highlight() -> void:
	var active_id := get_selected_row_id()
	for rid in _row_wraps.keys():
		var info: Dictionary = _row_wraps[rid]
		var pc_raw: Variant = info.get("panel")
		var tl_raw: Variant = info.get("title")
		var is_sel := (str(rid) == active_id)
		if is_instance_valid(pc_raw) and pc_raw is PanelContainer:
			var pc := pc_raw as PanelContainer
			pc.add_theme_stylebox_override("panel", _make_nav_row_style(is_sel))
			if is_sel and is_instance_valid(_scroll_container) and pc.is_visible_in_tree() and _scroll_container.is_ancestor_of(pc):
				_scroll_container.ensure_control_visible(pc)
		if is_instance_valid(tl_raw) and tl_raw is Label:
			var tl := tl_raw as Label
			tl.add_theme_color_override("font_color", COL_GOLD if is_sel else COL_BRONZE)
	if is_instance_valid(_btn_rand) and is_instance_valid(_btn_reset):
		var util_sel := (active_id == "footer_util")
		_btn_rand.add_theme_stylebox_override("normal", _make_flat_style(COL_GLASS_HOVER if (util_sel and _footer_util_col == 0) else COL_GLASS, COL_GOLD if (util_sel and _footer_util_col == 0) else Color(COL_BRONZE.r, COL_BRONZE.g, COL_BRONZE.b, 0.28), 2 if (util_sel and _footer_util_col == 0) else 1, false, 2))
		_btn_reset.add_theme_stylebox_override("normal", _make_flat_style(COL_GLASS_HOVER if (util_sel and _footer_util_col == 1) else COL_GLASS, COL_GOLD if (util_sel and _footer_util_col == 1) else Color(COL_BRONZE.r, COL_BRONZE.g, COL_BRONZE.b, 0.28), 2 if (util_sel and _footer_util_col == 1) else 1, false, 2))
	if is_instance_valid(_btn_cancel) and is_instance_valid(_btn_save):
		var act_sel := (active_id == "footer_actions")
		_btn_cancel.add_theme_stylebox_override("normal", _make_flat_style(COL_GLASS_HOVER if (act_sel and _footer_action_col == 0) else COL_GLASS, COL_GOLD if (act_sel and _footer_action_col == 0) else Color(COL_MUTED.r, COL_MUTED.g, COL_MUTED.b, 0.55), 2 if (act_sel and _footer_action_col == 0) else 1, false, 2))
		_btn_save.add_theme_stylebox_override("normal", _make_flat_style(COL_GLASS_HOVER if (act_sel and _footer_action_col == 1) else COL_GLASS, COL_GOLD if (act_sel and _footer_action_col == 1) else Color(COL_IVORY.r, COL_IVORY.g, COL_IVORY.b, 0.55), 2 if (act_sel and _footer_action_col == 1) else 1, false, 2))


func _step_top_mode(dir: int) -> void:
	const ORDER := ["jedi", "saber", "trooper"]
	var idx := ORDER.find(_mode)
	if idx < 0:
		idx = 0
	var nxt := (idx + dir + ORDER.size()) % ORDER.size()
	_on_mode_tab_pressed(ORDER[nxt])


func _step_saber_subtab(dir: int) -> void:
	const ORDER := ["parts", "materials", "blade"]
	var idx := ORDER.find(_saber_subtab)
	if idx < 0:
		idx = 0
	var nxt := (idx + dir + ORDER.size()) % ORDER.size()
	_select_saber_subtab(ORDER[nxt], true)


func _cycle_saber_preset(step: int) -> void:
	_push_undo()
	var cat := GameConfig.SABER_PRESET_CATALOG
	var cur := str(_working_profile.get("saber_preset", "anakin"))
	var idx := 0
	for i in cat.size():
		if str(cat[i]["id"]) == cur:
			idx = i
			break
	var nxt := (idx + step + cat.size()) % cat.size()
	var pid := str(cat[nxt]["id"])
	if pid == "custom" and cat.size() > 1:
		nxt = (nxt + (1 if step >= 0 else -1) + cat.size()) % cat.size()
		pid = str(cat[nxt]["id"])
	_working_profile = GameConfig.apply_saber_preset(_working_profile, pid)
	AudioManager.play_kyber_select(str(_working_profile.get("blade_color", "blue")), -8.0)
	if _mode == "saber":
		_frame_camera_for_focus("saber_blade" if _saber_workbench_ignited else "saber_full")
	_refresh_ui_values()
	_rebuild_active_preview()


func _cycle_saber_part(key: String, catalog: Array, step: int, focus_cam: String) -> void:
	_push_undo()
	var cur := str(_working_profile.get(key, catalog[0]["id"]))
	var idx := 0
	for i in catalog.size():
		if str(catalog[i]["id"]) == cur:
			idx = i
			break
	var nxt := (idx + step + catalog.size()) % catalog.size()
	var new_id := str(catalog[nxt]["id"])
	_working_profile[key] = new_id
	_working_profile["saber_preset"] = "custom"
	if key == "saber_emitter" and new_id == "kylo_crossguard":
		_working_profile["blade_style"] = "unstable"
	elif key == "saber_emitter" and new_id == "darksaber":
		_working_profile["blade_style"] = "darksaber"
	AudioManager.play_2d("flashlight_click", -10.0)
	if _mode == "saber":
		_frame_camera_for_focus(focus_cam)
	_refresh_ui_values()
	_rebuild_active_preview()


func _select_saber_material(key: String, mat_id: String) -> void:
	_push_undo()
	_working_profile[key] = mat_id
	_working_profile["saber_preset"] = "custom"
	AudioManager.play_2d("flashlight_click", -10.0)
	if _mode == "saber":
		_frame_camera_for_focus("saber_materials")
	_refresh_ui_values()
	_rebuild_active_preview()


func _step_saber_material(key: String, catalog: Array, dir: int) -> void:
	var cur := str(_working_profile.get(key, catalog[0]["id"]))
	var idx := 0
	for i in catalog.size():
		if str(catalog[i]["id"]) == cur:
			idx = i
			break
	var nxt := (idx + dir + catalog.size()) % catalog.size()
	_select_saber_material(key, str(catalog[nxt]["id"]))


func _step_legion_color(dir: int) -> void:
	var cur := str(_working_clone_profile.get("torso_color", _working_clone_profile.get("helmet_color", "501st")))
	var list := GameConfig.CLONE_LEGION_COLORS
	var idx := 0
	for i in list.size():
		if str(list[i]["id"]) == cur:
			idx = i
			break
	var nxt := (idx + dir + list.size()) % list.size()
	_select_legion_color(str(list[nxt]["id"]))


func _step_hair_color(dir: int) -> void:
	var cur := clampi(int(_working_profile.get("hair_color_index", 1)), 0, GameConfig.HAIR_COLORS.size() - 1)
	var nxt := (cur + dir + GameConfig.HAIR_COLORS.size()) % GameConfig.HAIR_COLORS.size()
	_select_hair_color(nxt)


func _step_robe_tint(dir: int) -> void:
	var cur := clampi(int(_working_profile.get("robe_tint_index", 0)), 0, GameConfig.ROBE_TINTS.size() - 1)
	var nxt := (cur + dir + GameConfig.ROBE_TINTS.size()) % GameConfig.ROBE_TINTS.size()
	_select_robe_tint(nxt)


func _step_tunic_tint(dir: int) -> void:
	var cur := clampi(int(_working_profile.get("tunic_tint_index", 0)), 0, GameConfig.TUNIC_TINTS.size() - 1)
	var nxt := (cur + dir + GameConfig.TUNIC_TINTS.size()) % GameConfig.TUNIC_TINTS.size()
	_select_tunic_tint(nxt)


func _step_blade_color(dir: int) -> void:
	var cur := str(_working_profile.get("blade_color", "blue"))
	var list := GameConfig.BLADE_COLOR_WEIGHTS
	var idx := 0
	for i in list.size():
		if str(list[i]["id"]) == cur:
			idx = i
			break
	var nxt := (idx + dir + list.size()) % list.size()
	_select_blade_color(str(list[nxt]["id"]))


func _toggle_npc_no_robes() -> void:
	_working_npc_jedi_no_robes = not _working_npc_jedi_no_robes
	AudioManager.play_2d("flashlight_click", -10.0)
	_refresh_ui_values()


func _select_legion_color(color_id: String) -> void:
	_working_clone_profile["helmet_color"] = color_id
	_working_clone_profile["torso_color"] = color_id
	_working_clone_profile["legs_color"] = color_id
	# If selecting a painted Legion color while all markings are clean "none", auto-enable 501st Classic so color shows immediately!
	if color_id != "shiny":
		var all_none := (
			str(_working_clone_profile.get("helmet_marking", "none")) == "none"
			and str(_working_clone_profile.get("torso_marking", "none")) == "none"
			and str(_working_clone_profile.get("legs_marking", "none")) == "none"
		)
		if all_none:
			_working_clone_profile["helmet_marking"] = "501st"
			_working_clone_profile["torso_marking"] = "501st"
			_working_clone_profile["legs_marking"] = "501st"
	AudioManager.play_2d("flashlight_click", -9.0)
	_frame_camera_for_focus("full")
	_refresh_ui_values()
	_rebuild_trooper_preview()


func _cycle_clone_marking(key: String, catalog: Array, step: int, focus_cam: String) -> void:
	var cur := str(_working_clone_profile.get(key, catalog[0]["id"]))
	var idx := 0
	for i in catalog.size():
		if str(catalog[i]["id"]) == cur:
			idx = i
			break
	var nxt := (idx + step + catalog.size()) % catalog.size()
	var new_id := str(catalog[nxt]["id"])
	_working_clone_profile[key] = new_id
	# If player picks a visible marking while wearing Shiny White, switch to 501st Blue so the new pattern is immediately visible!
	if new_id != "none" and str(_working_clone_profile.get("torso_color", "501st")) == "shiny":
		_working_clone_profile["helmet_color"] = "501st"
		_working_clone_profile["torso_color"] = "501st"
		_working_clone_profile["legs_color"] = "501st"
	AudioManager.play_2d("flashlight_click", -10.0)
	_frame_camera_for_focus(focus_cam)
	_refresh_ui_values()
	_rebuild_trooper_preview()


func _cycle_clone_gear(key: String, catalog: Array, step: int, focus_cam: String) -> void:
	var cur := str(_working_clone_profile.get(key, catalog[0]["id"]))
	var idx := 0
	for i in catalog.size():
		if str(catalog[i]["id"]) == cur:
			idx = i
			break
	var nxt := (idx + step + catalog.size()) % catalog.size()
	_working_clone_profile[key] = str(catalog[nxt]["id"])
	AudioManager.play_2d("flashlight_click", -10.0)
	_frame_camera_for_focus(focus_cam if str(catalog[nxt]["id"]) != "none" else "full")
	_refresh_ui_values()
	_rebuild_trooper_preview()


func _push_undo() -> void:
	_undo_stack.append(_working_profile.duplicate(true))
	if _undo_stack.size() > 32:
		_undo_stack.pop_front()


func _cycle_catalog(key: String, catalog: Array, step: int) -> void:
	if key == "hood" and not bool(_working_profile.get("wear_robe", true)):
		return
	if key == "hair":
		var h_id := str(_working_profile.get("head", "human_male_a"))
		if not GameConfig.head_supports_modular_hair(h_id):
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
	if not GameConfig.head_supports_modular_hair(h_id):
		return
	_push_undo()
	_working_profile["hair_color_index"] = clampi(index, 0, GameConfig.HAIR_COLORS.size() - 1)
	AudioManager.play_2d("flashlight_click", -10.0)
	_refresh_ui_values()
	_rebuild_preview()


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


func _select_robe_tint(index: int) -> void:
	_push_undo()
	_working_profile["robe_tint_index"] = clampi(index, 0, GameConfig.ROBE_TINTS.size() - 1)
	AudioManager.play_2d("flashlight_click", -10.0)
	_refresh_ui_values()
	_rebuild_preview()


func _select_tunic_tint(index: int) -> void:
	_push_undo()
	_working_profile["tunic_tint_index"] = clampi(index, 0, GameConfig.TUNIC_TINTS.size() - 1)
	AudioManager.play_2d("flashlight_click", -10.0)
	_refresh_ui_values()
	_rebuild_preview()


func _select_blade_color(color_id: String) -> void:
	_push_undo()
	_working_profile["blade_color"] = color_id
	AudioManager.play_kyber_select(color_id, -7.5)
	_refresh_ui_values()
	if _mode == "saber":
		if not _saber_workbench_ignited:
			_saber_workbench_ignited = true
		_rebuild_saber_workbench_preview()
		return
	if is_instance_valid(_jedi_appearance_node) and _jedi_appearance_node.has_method("apply_profile"):
		_jedi_appearance_node.call("apply_profile", _working_profile)
	_rebuild_lightsaber_preview()


func _on_mode_tab_pressed(mode: String) -> void:
	if _mode == mode:
		return
	AudioManager.play_2d("flashlight_click", -9.0)
	set_mode(mode)


func _apply_mode_state(move_focus: bool) -> void:
	var is_jedi := (_mode == "jedi")
	var is_saber := (_mode == "saber")
	var is_trooper := (_mode == "trooper")
	if is_instance_valid(_jedi_preview_root):
		_jedi_preview_root.visible = is_jedi
	if is_instance_valid(_saber_workbench_root):
		_saber_workbench_root.visible = is_saber
	if is_instance_valid(_saber_macro_light):
		_saber_macro_light.visible = is_saber
	if is_instance_valid(_saber_kicker_light):
		_saber_kicker_light.visible = is_saber
	if is_instance_valid(_saber_rim_light):
		_saber_rim_light.visible = is_saber
	if is_instance_valid(_btn_toggle_saber_blade):
		_btn_toggle_saber_blade.visible = is_saber
	if is_instance_valid(_saber_anchor):
		var show_hand_saber := (
			is_instance_valid(_jedi_appearance_node)
			and "show_lightsaber" in _jedi_appearance_node
			and bool(_jedi_appearance_node.get("show_lightsaber"))
			and "using_fallback_body" in _jedi_appearance_node
			and not bool(_jedi_appearance_node.get("using_fallback_body"))
		)
		_saber_anchor.visible = is_jedi and (not show_hand_saber)
	if is_instance_valid(_trooper_preview_root):
		_trooper_preview_root.visible = is_trooper
	if is_instance_valid(_jedi_fields):
		_jedi_fields.visible = is_jedi
	if is_instance_valid(_saber_fields):
		_saber_fields.visible = is_saber
	if is_instance_valid(_trooper_fields):
		_trooper_fields.visible = is_trooper
	if is_instance_valid(_btn_mode_jedi):
		_style_underline_tab(_btn_mode_jedi, is_jedi, COL_IVORY)
	if is_instance_valid(_btn_mode_saber):
		_style_underline_tab(_btn_mode_saber, is_saber, COL_GOLD)
	if is_instance_valid(_btn_mode_trooper):
		_style_underline_tab(_btn_mode_trooper, is_trooper, COL_IVORY)
	if is_saber:
		_frame_camera_for_focus("saber_blade" if _saber_workbench_ignited else "saber_full")
		_update_workbench_kyber_crystal()
	else:
		_frame_camera_for_focus("full")
		if is_instance_valid(_saber_crystal_holder):
			_saber_crystal_holder.visible = false
	if move_focus:
		_rebuild_nav_rows("mode")
	else:
		var def_row := "body"
		if is_saber:
			def_row = "saber_preset"
		elif is_trooper:
			def_row = "clone_color"
		_rebuild_nav_rows(def_row)


func _on_reset_default_pressed() -> void:
	AudioManager.play_2d("flashlight_click", -9.0)
	if _mode == "trooper":
		_working_clone_profile = GameConfig.DEFAULT_CLONE_PROFILE.duplicate(true)
		_frame_camera_for_focus("full")
		_refresh_ui_values()
		_rebuild_trooper_preview()
		return
	if _mode == "saber":
		_push_undo()
		_working_profile = GameConfig.apply_saber_preset(_working_profile, "anakin")
		_frame_camera_for_focus("saber_blade" if _saber_workbench_ignited else "saber_full")
		_refresh_ui_values()
		_rebuild_saber_workbench_preview()
		return
	_push_undo()
	_working_profile = GameConfig.DEFAULT_JEDI_PROFILE.duplicate(true)
	_refresh_ui_values()
	_rebuild_preview()


func _on_randomize_pressed() -> void:
	if _mode == "trooper":
		_working_clone_profile = GameConfig.generate_random_clone_profile()
		AudioManager.play_2d("flashlight_click", -8.0)
		_frame_camera_for_focus("full")
		_refresh_ui_values()
		_rebuild_trooper_preview()
		return
	if _mode == "saber":
		_push_undo()
		var sf: Dictionary = GameConfig.generate_random_saber_fields(null, true)
		for k in sf.keys():
			_working_profile[k] = sf[k]
		var bcols: Array = GameConfig.BLADE_COLOR_WEIGHTS
		_working_profile["blade_color"] = str(bcols[randi_range(0, bcols.size() - 1)]["id"])
		AudioManager.play_kyber_select(str(_working_profile["blade_color"]), -8.0)
		_frame_camera_for_focus("saber_blade" if _saber_workbench_ignited else "saber_full")
		_refresh_ui_values()
		_rebuild_saber_workbench_preview()
		return
	_push_undo()
	_working_profile = GameConfig.generate_random_jedi_profile(null, false)
	AudioManager.play_2d("saber_ignite", -8.0)
	_refresh_ui_values()
	_rebuild_preview()


func _on_cancel_pressed() -> void:
	_working_profile = _initial_profile.duplicate(true)
	_working_clone_profile = _initial_clone_profile.duplicate(true)
	_working_trooper_skin = _initial_trooper_skin
	_working_npc_jedi_no_robes = _initial_npc_jedi_no_robes
	if embedded_mode:
		closed.emit(false)
	else:
		SceneTransition.transition_to_scene(MAIN_MENU_SCENE, "MAIN MENU", "Returning to Coruscant...")


func _on_save_and_back() -> void:
	for k in _working_profile.keys():
		GameConfig.player_jedi_profile[k] = _working_profile[k]
	GameConfig.player_clone_profile = GameConfig.sanitize_clone_profile(_working_clone_profile)
	GameConfig.player_trooper_skin = "standard_501st"
	GameConfig.npc_jedi_no_robes = _working_npc_jedi_no_robes
	GameConfig.save_profile()
	AudioManager.play_2d("saber_retract", -9.0)
	if embedded_mode:
		closed.emit(true)
	else:
		SceneTransition.transition_to_scene(MAIN_MENU_SCENE, "MAIN MENU", "Returning to Coruscant...")


func _show_preview_loading_pill(msg: String) -> void:
	if not is_instance_valid(_preview_loading_pill):
		_preview_loading_pill = PanelContainer.new()
		_preview_loading_pill.name = "PreviewLoadingPill"
		_preview_loading_pill.set_anchors_preset(Control.PRESET_BOTTOM_LEFT)
		_preview_loading_pill.offset_left = 44.0
		_preview_loading_pill.offset_top = -98.0
		_preview_loading_pill.offset_right = 330.0
		_preview_loading_pill.offset_bottom = -56.0
		_preview_loading_pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
		var sb := StyleBoxFlat.new()
		sb.bg_color = Color(0.028, 0.036, 0.058, 0.90)
		sb.border_color = COL_GOLD
		sb.border_width_left = 3
		sb.border_width_top = 1
		sb.border_width_right = 1
		sb.border_width_bottom = 1
		sb.corner_radius_top_left = 3
		sb.corner_radius_top_right = 3
		sb.corner_radius_bottom_left = 3
		sb.corner_radius_bottom_right = 3
		sb.content_margin_left = 14
		sb.content_margin_right = 14
		sb.content_margin_top = 8
		sb.content_margin_bottom = 8
		_preview_loading_pill.add_theme_stylebox_override("panel", sb)
		add_child(_preview_loading_pill)

		_preview_loading_lbl = Label.new()
		_preview_loading_lbl.name = "PreviewLoadingLabel"
		_preview_loading_lbl.add_theme_font_size_override("font_size", 13)
		_preview_loading_lbl.add_theme_color_override("font_color", COL_GOLD)
		_preview_loading_pill.add_child(_preview_loading_lbl)
	if is_instance_valid(_preview_loading_lbl):
		_preview_loading_lbl.text = msg
	_preview_loading_pill.visible = true


func _hide_preview_loading_pill() -> void:
	if is_instance_valid(_preview_loading_pill):
		_preview_loading_pill.visible = false


func _rotate_manual(radians: float) -> void:
	_target_orbit_yaw += radians


func _toggle_auto_spin() -> void:
	_auto_spin = not _auto_spin
	if is_instance_valid(_btn_auto_spin):
		_btn_auto_spin.text = "Spin: ON" if _auto_spin else "Spin"


func _refresh_ui_values() -> void:
	# Jedi fields
	if is_instance_valid(_lbl_body_val):
		_lbl_body_val.text = str(GameConfig.find_entry(GameConfig.BODY_CATALOG, str(_working_profile.get("body", "male")))["name"])
	if is_instance_valid(_lbl_head_val):
		_lbl_head_val.text = str(GameConfig.find_entry(GameConfig.HEAD_CATALOG, str(_working_profile.get("head", "human_male_a")))["name"])
	var wear_robe := bool(_working_profile.get("wear_robe", true))
	var head_id := str(_working_profile.get("head", "human_male_a"))
	var supports_hair := GameConfig.head_supports_modular_hair(head_id)
	var hair_enabled := supports_hair
	var hair_col_idx := clampi(int(_working_profile.get("hair_color_index", 1)), 0, GameConfig.HAIR_COLORS.size() - 1)
	if is_instance_valid(_lbl_hair_val):
		if not supports_hair:
			_lbl_hair_val.text = "Built-in"
		else:
			_lbl_hair_val.text = str(GameConfig.find_entry(GameConfig.HAIR_CATALOG, str(_working_profile.get("hair", "default")))["name"])
	if is_instance_valid(_lbl_beard_val):
		_lbl_beard_val.text = str(GameConfig.find_entry(GameConfig.JEDI_BEARD_CATALOG, str(_working_profile.get("beard", "none")))["name"])
	if is_instance_valid(_lbl_scar_val):
		_lbl_scar_val.text = str(GameConfig.find_entry(GameConfig.JEDI_SCAR_CATALOG, str(_working_profile.get("scar", "none")))["name"])
	if is_instance_valid(_lbl_skin_tone_val):
		_lbl_skin_tone_val.text = str(GameConfig.find_entry(GameConfig.JEDI_SKIN_TONES, str(_working_profile.get("skin_tone", "default")))["name"])
	if is_instance_valid(_lbl_braid_val):
		_lbl_braid_val.text = str(GameConfig.find_entry(GameConfig.JEDI_BRAID_CATALOG, str(_working_profile.get("padawan_braid", "none")))["name"])
	if is_instance_valid(_btn_hair_prev):
		_btn_hair_prev.disabled = not hair_enabled
	if is_instance_valid(_btn_hair_next):
		_btn_hair_next.disabled = not hair_enabled
	for hi in _hair_swatch_btns.size():
		var raw_hb: Variant = _hair_swatch_btns[hi]
		if not is_instance_valid(raw_hb) or not (raw_hb is Button):
			continue
		var hb := raw_hb as Button
		hb.disabled = not hair_enabled
		_style_swatch_button(hb, GameConfig.HAIR_COLORS[hi], hi == hair_col_idx and hair_enabled)
	if is_instance_valid(_lbl_robe_val):
		_lbl_robe_val.text = "Cloak" if wear_robe else "Tunic Only"
	if is_instance_valid(_lbl_hood_val):
		_lbl_hood_val.text = str(GameConfig.find_entry(GameConfig.HOOD_CATALOG, str(_working_profile.get("hood", "up")))["name"]) if wear_robe else "None"
	if is_instance_valid(_btn_hood_prev):
		_btn_hood_prev.disabled = not wear_robe
	if is_instance_valid(_btn_hood_next):
		_btn_hood_next.disabled = not wear_robe
	var active_tint := clampi(int(_working_profile.get("robe_tint_index", 0)), 0, GameConfig.ROBE_TINTS.size() - 1)
	if is_instance_valid(_lbl_robe_tint_val):
		_lbl_robe_tint_val.text = str(GameConfig.ROBE_TINT_NAMES[active_tint])
	for i in _robe_swatch_btns.size():
		var raw_rb: Variant = _robe_swatch_btns[i]
		if is_instance_valid(raw_rb) and raw_rb is Button:
			_style_swatch_button(raw_rb as Button, Color(0.32, 0.21, 0.14) * GameConfig.ROBE_TINTS[i], i == active_tint)
	var active_tunic := clampi(int(_working_profile.get("tunic_tint_index", 0)), 0, GameConfig.TUNIC_TINTS.size() - 1)
	if is_instance_valid(_lbl_tunic_tint_val):
		_lbl_tunic_tint_val.text = str(GameConfig.TUNIC_TINT_NAMES[active_tunic])
	for ti in _tunic_swatch_btns.size():
		var raw_tb: Variant = _tunic_swatch_btns[ti]
		if is_instance_valid(raw_tb) and raw_tb is Button:
			_style_swatch_button(raw_tb as Button, Color(0.88, 0.80, 0.70) * GameConfig.TUNIC_TINTS[ti], ti == active_tunic)
	var s_preset_id := str(_working_profile.get("saber_preset", "anakin"))
	var s_preset_name := str(GameConfig.find_entry(GameConfig.SABER_PRESET_CATALOG, s_preset_id)["name"])
	if is_instance_valid(_lbl_hilt_val):
		_lbl_hilt_val.text = s_preset_name
	var blade_id := str(_working_profile.get("blade_color", "blue"))
	var blade_name := str(GameConfig.find_entry(GameConfig.BLADE_COLOR_WEIGHTS, blade_id)["name"])
	if is_instance_valid(_lbl_blade_val):
		_lbl_blade_val.text = "KYBER BLADE  ·  %s" % blade_name.to_upper()
	for i in _blade_color_btns.size():
		var e: Dictionary = GameConfig.BLADE_COLOR_WEIGHTS[i]
		var raw_bb: Variant = _blade_color_btns[i]
		if is_instance_valid(raw_bb) and raw_bb is Button:
			_style_kyber_crystal_btn(raw_bb as Button, str(e["id"]) == blade_id)
	if is_instance_valid(_btn_npc_jedi_no_robes) and _btn_npc_jedi_no_robes.button_pressed != _working_npc_jedi_no_robes:
		_btn_npc_jedi_no_robes.set_pressed_no_signal(_working_npc_jedi_no_robes)

	# Modular Fallen Order Lightsaber Forge fields
	if is_instance_valid(_lbl_saber_preset_val):
		_lbl_saber_preset_val.text = s_preset_name
	for stid in _saber_subtab_btns.keys():
		var raw_stb: Variant = _saber_subtab_btns[stid]
		if is_instance_valid(raw_stb) and raw_stb is Button:
			_style_subtab_btn(raw_stb as Button, str(stid) == _saber_subtab)
	if is_instance_valid(_lbl_saber_emitter_val):
		_lbl_saber_emitter_val.text = str(GameConfig.find_entry(GameConfig.SABER_EMITTER_CATALOG, str(_working_profile.get("saber_emitter", "anakin_graflex")))["name"])
	if is_instance_valid(_lbl_saber_switch_val):
		_lbl_saber_switch_val.text = str(GameConfig.find_entry(GameConfig.SABER_SWITCH_CATALOG, str(_working_profile.get("saber_switch", "graflex_clamp")))["name"])
	if is_instance_valid(_lbl_saber_sleeve_val):
		_lbl_saber_sleeve_val.text = str(GameConfig.find_entry(GameConfig.SABER_SLEEVE_CATALOG, str(_working_profile.get("saber_sleeve", "t_track_grips")))["name"])
	if is_instance_valid(_lbl_saber_pommel_val):
		_lbl_saber_pommel_val.text = str(GameConfig.find_entry(GameConfig.SABER_POMMEL_CATALOG, str(_working_profile.get("saber_pommel", "graflex_dring")))["name"])
	var pmat_id := str(_working_profile.get("saber_primary_mat", "alloy_chrome"))
	var smat_id := str(_working_profile.get("saber_secondary_mat", "bronzed_copper"))
	var gmat_id := str(_working_profile.get("saber_grip_mat", "matte_rubber"))
	if is_instance_valid(_lbl_saber_pmat_val):
		_lbl_saber_pmat_val.text = str(GameConfig.find_entry(GameConfig.SABER_METAL_CATALOG, pmat_id)["name"])
	if is_instance_valid(_lbl_saber_smat_val):
		_lbl_saber_smat_val.text = str(GameConfig.find_entry(GameConfig.SABER_METAL_CATALOG, smat_id)["name"])
	if is_instance_valid(_lbl_saber_gmat_val):
		_lbl_saber_gmat_val.text = str(GameConfig.find_entry(GameConfig.SABER_GRIP_CATALOG, gmat_id)["name"])
	for i in _saber_pmat_btns.size():
		var me: Dictionary = GameConfig.SABER_METAL_CATALOG[i]
		var raw_pb: Variant = _saber_pmat_btns[i]
		if is_instance_valid(raw_pb) and raw_pb is Button:
			_style_swatch_button(raw_pb as Button, me["color"], str(me["id"]) == pmat_id)
	for i in _saber_smat_btns.size():
		var me: Dictionary = GameConfig.SABER_METAL_CATALOG[i]
		var raw_sb: Variant = _saber_smat_btns[i]
		if is_instance_valid(raw_sb) and raw_sb is Button:
			_style_swatch_button(raw_sb as Button, me["color"], str(me["id"]) == smat_id)
	for i in _saber_gmat_btns.size():
		var ge: Dictionary = GameConfig.SABER_GRIP_CATALOG[i]
		var raw_gb: Variant = _saber_gmat_btns[i]
		if is_instance_valid(raw_gb) and raw_gb is Button:
			_style_swatch_button(raw_gb as Button, ge["color"], str(ge["id"]) == gmat_id)
	if is_instance_valid(_lbl_saber_wear_val):
		_lbl_saber_wear_val.text = str(GameConfig.find_entry(GameConfig.SABER_WEAR_CATALOG, str(_working_profile.get("saber_wear", "well_kept")))["name"])
	if is_instance_valid(_lbl_saber_blade_col_val):
		_lbl_saber_blade_col_val.text = blade_name
	for i in _saber_blade_col_btns.size():
		var be: Dictionary = GameConfig.BLADE_COLOR_WEIGHTS[i]
		var raw_sbb: Variant = _saber_blade_col_btns[i]
		if is_instance_valid(raw_sbb) and raw_sbb is Button:
			_style_kyber_crystal_btn(raw_sbb as Button, str(be["id"]) == blade_id)
	if is_instance_valid(_lbl_saber_blade_style_val):
		_lbl_saber_blade_style_val.text = str(GameConfig.find_entry(GameConfig.SABER_BLADE_STYLE_CATALOG, str(_working_profile.get("blade_style", "standard")))["name"])
	if is_instance_valid(_btn_toggle_saber_blade):
		_btn_toggle_saber_blade.text = "Blade: ON" if _saber_workbench_ignited else "Blade: OFF"
	if is_instance_valid(_btn_saber_ignite_toggle):
		_btn_saber_ignite_toggle.text = "Retract Blade (Inspect Hilt)" if _saber_workbench_ignited else "Ignite Blade"

	# Modular Clone fields (flat single-list layout)
	var legion_col_id := str(_working_clone_profile.get("torso_color", _working_clone_profile.get("helmet_color", "501st")))
	if is_instance_valid(_lbl_legion_color_val):
		_lbl_legion_color_val.text = str(GameConfig.get_clone_legion_color_entry(legion_col_id)["name"])
	for i in _clone_color_btns.size():
		var ce: Dictionary = GameConfig.CLONE_LEGION_COLORS[i]
		var raw_cb: Variant = _clone_color_btns[i]
		if is_instance_valid(raw_cb) and raw_cb is Button:
			_style_swatch_button(raw_cb as Button, ce["color"], str(ce["id"]) == legion_col_id)
	if is_instance_valid(_lbl_helmet_marking_val):
		_lbl_helmet_marking_val.text = str(GameConfig.find_entry(GameConfig.CLONE_HELMET_MARKINGS, str(_working_clone_profile.get("helmet_marking", "501st")))["name"])
	if is_instance_valid(_lbl_torso_marking_val):
		_lbl_torso_marking_val.text = str(GameConfig.find_entry(GameConfig.CLONE_TORSO_MARKINGS, str(_working_clone_profile.get("torso_marking", "501st")))["name"])
	if is_instance_valid(_lbl_legs_marking_val):
		_lbl_legs_marking_val.text = str(GameConfig.find_entry(GameConfig.CLONE_LEGS_MARKINGS, str(_working_clone_profile.get("legs_marking", "501st")))["name"])
	if is_instance_valid(_lbl_visor_val):
		_lbl_visor_val.text = str(GameConfig.find_entry(GameConfig.CLONE_VISOR_CATALOG, str(_working_clone_profile.get("visor", "none")))["name"])
	if is_instance_valid(_lbl_backpack_val):
		_lbl_backpack_val.text = str(GameConfig.find_entry(GameConfig.CLONE_BACKPACK_CATALOG, str(_working_clone_profile.get("backpack", "none")))["name"])
	if is_instance_valid(_lbl_kama_val):
		_lbl_kama_val.text = str(GameConfig.find_entry(GameConfig.CLONE_KAMA_CATALOG, str(_working_clone_profile.get("kama", "none")))["name"])
	if is_instance_valid(_lbl_pauldron_val):
		_lbl_pauldron_val.text = str(GameConfig.find_entry(GameConfig.CLONE_PAULDRON_CATALOG, str(_working_clone_profile.get("pauldron", "none")))["name"])
	if is_instance_valid(_lbl_chest_rig_val):
		_lbl_chest_rig_val.text = str(GameConfig.find_entry(GameConfig.CLONE_CHEST_RIG_CATALOG, str(_working_clone_profile.get("chest_rig", "none")))["name"])
	if is_instance_valid(_lbl_armor_wear_val):
		_lbl_armor_wear_val.text = str(GameConfig.find_entry(GameConfig.CLONE_WEAR_CATALOG, str(_working_clone_profile.get("armor_wear", "field_worn")))["name"])


# ------------------------------------------------------------------------------
# Minimalist Episode III Styling Helpers
# ------------------------------------------------------------------------------

func _make_section_label(txt: String) -> Label:
	var l := Label.new()
	l.text = txt
	l.add_theme_font_size_override("font_size", 11)
	l.add_theme_color_override("font_color", COL_BRONZE)
	if _font_ui != null:
		l.add_theme_font_override("font", _font_ui)
	return l


func _make_hairline() -> ColorRect:
	var d := ColorRect.new()
	d.custom_minimum_size = Vector2(0, 1)
	d.color = Color(COL_BRONZE.r, COL_BRONZE.g, COL_BRONZE.b, 0.28)
	return d


func _make_flat_style(bg: Color, border: Color, bw: int = 1, bottom_only: bool = false, radius: int = 2) -> StyleBoxFlat:
	var key := "%s|%s|%d|%d|%d" % [bg.to_html(), border.to_html(), bw, int(bottom_only), radius]
	if _style_cache.has(key):
		return _style_cache[key] as StyleBoxFlat
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	if bottom_only:
		sb.border_width_bottom = bw
	else:
		sb.set_border_width_all(bw)
	sb.set_corner_radius_all(radius)
	sb.content_margin_left = 10
	sb.content_margin_right = 10
	sb.content_margin_top = 6
	sb.content_margin_bottom = 6
	_style_cache[key] = sb
	return sb


func _make_underline_tab(txt: String) -> Button:
	var b := Button.new()
	b.text = txt
	b.custom_minimum_size = Vector2(0, 36)
	b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b.focus_mode = Control.FOCUS_NONE
	b.add_theme_font_size_override("font_size", 16)
	if _font_title != null:
		b.add_theme_font_override("font", _font_title)
	return b


func _style_underline_tab(b: Button, active: bool, accent: Color) -> void:
	b.add_theme_color_override("font_color", accent if active else COL_MUTED)
	b.add_theme_color_override("font_hover_color", Color.WHITE)
	b.add_theme_color_override("font_focus_color", COL_GOLD)
	var trans := Color(0.0, 0.0, 0.0, 0.0)
	b.add_theme_stylebox_override("normal", _make_flat_style(trans, accent if active else trans, 2 if active else 0, true, 0))
	b.add_theme_stylebox_override("hover", _make_flat_style(Color(1, 1, 1, 0.05), COL_BRONZE, 2, true, 0))
	b.add_theme_stylebox_override("focus", _make_flat_style(Color(1, 1, 1, 0.06), COL_GOLD, 2, true, 0))


func _make_subtab_btn(txt: String) -> Button:
	var b := Button.new()
	b.text = txt
	b.custom_minimum_size = Vector2(0, 30)
	b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b.focus_mode = Control.FOCUS_NONE
	b.add_theme_font_size_override("font_size", 11)
	if _font_ui != null:
		b.add_theme_font_override("font", _font_ui)
	return b


func _style_subtab_btn(b: Button, active: bool) -> void:
	b.add_theme_color_override("font_color", COL_IVORY if active else COL_MUTED)
	b.add_theme_color_override("font_hover_color", Color.WHITE)
	b.add_theme_color_override("font_focus_color", COL_IVORY if active else COL_TEXT)
	var bg := Color(0.82, 0.68, 0.50, 0.14) if active else Color(0.0, 0.0, 0.0, 0.0)
	var line_col := COL_IVORY if active else Color(1, 1, 1, 0.12)
	b.add_theme_stylebox_override("normal", _make_flat_style(bg, line_col, 2 if active else 1, true, 0))
	b.add_theme_stylebox_override("hover", _make_flat_style(COL_GLASS_HOVER, COL_BRONZE, 2, true, 0))
	b.add_theme_stylebox_override("focus", _make_flat_style(bg, COL_IVORY if active else COL_BRONZE, 2 if active else 1, true, 0))


func _make_ghost_btn(txt: String) -> Button:
	var b := Button.new()
	b.text = txt
	b.focus_mode = Control.FOCUS_NONE
	b.add_theme_font_size_override("font_size", 12)
	b.add_theme_color_override("font_color", COL_TEXT)
	b.add_theme_color_override("font_hover_color", COL_IVORY)
	b.add_theme_color_override("font_focus_color", COL_GOLD)
	b.add_theme_stylebox_override("normal", _make_flat_style(COL_GLASS, Color(COL_BRONZE.r, COL_BRONZE.g, COL_BRONZE.b, 0.28), 1, false, 2))
	b.add_theme_stylebox_override("hover", _make_flat_style(COL_GLASS_HOVER, COL_IVORY, 1, false, 2))
	b.add_theme_stylebox_override("focus", _make_flat_style(COL_GLASS_HOVER, COL_GOLD, 2, false, 2))
	return b


func _make_action_btn(txt: String, accent: Color) -> Button:
	var b := Button.new()
	b.text = txt
	b.custom_minimum_size = Vector2(0, 40)
	b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b.focus_mode = Control.FOCUS_NONE
	b.add_theme_font_size_override("font_size", 14)
	if _font_ui != null:
		b.add_theme_font_override("font", _font_ui)
	b.add_theme_color_override("font_color", accent)
	b.add_theme_color_override("font_hover_color", Color.WHITE)
	b.add_theme_color_override("font_focus_color", COL_GOLD)
	b.add_theme_stylebox_override("normal", _make_flat_style(COL_GLASS, Color(accent.r, accent.g, accent.b, 0.55), 1, false, 2))
	b.add_theme_stylebox_override("hover", _make_flat_style(COL_GLASS_HOVER, accent, 2, false, 2))
	b.add_theme_stylebox_override("focus", _make_flat_style(COL_GLASS_HOVER, COL_GOLD, 2, false, 2))
	return b


func _make_swatch_btn(col: Color, tooltip: String) -> Button:
	var b := Button.new()
	b.custom_minimum_size = Vector2(0, 28)
	b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b.focus_mode = Control.FOCUS_NONE
	b.tooltip_text = tooltip
	_style_swatch_button(b, col, false)
	return b


func _style_swatch_button(b: Button, swatch_col: Color, active: bool) -> void:
	var border := COL_GOLD if active else Color(0.85, 0.85, 0.88, 0.32)
	b.add_theme_stylebox_override("normal", _make_flat_style(swatch_col, border, 3 if active else 1, false, 14))
	b.add_theme_stylebox_override("hover", _make_flat_style(swatch_col.lightened(0.12), COL_IVORY, 2, false, 14))
	b.add_theme_stylebox_override("focus", _make_flat_style(swatch_col.lightened(0.12), COL_GOLD, 3, false, 14))


func _make_kyber_crystal_btn(crystal_id: String, col: Color, tooltip: String, variant_idx: int, min_h: int = 62) -> Button:
	var b := KyberCrystalButton.new()
	b.name = "KyberCrystal_%s" % crystal_id
	b.crystal_id = crystal_id
	b.crystal_color = col
	b.variant_index = variant_idx
	b.custom_minimum_size = Vector2(54, min_h)
	b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b.focus_mode = Control.FOCUS_NONE
	b.tooltip_text = tooltip
	var empty_sb := StyleBoxEmpty.new()
	b.add_theme_stylebox_override("normal", empty_sb)
	b.add_theme_stylebox_override("hover", empty_sb)
	b.add_theme_stylebox_override("pressed", empty_sb)
	b.add_theme_stylebox_override("focus", empty_sb)
	return b


func _style_kyber_crystal_btn(b: Button, active: bool) -> void:
	if is_instance_valid(b) and b is KyberCrystalButton:
		(b as KyberCrystalButton).set_selected(active)


## Sculpted multi-faceted Ilum Kyber Crystal button widget (replaces flat color circles in the Forge).
class KyberCrystalButton extends Button:
	var crystal_id: String = "blue"
	var crystal_color: Color = Color(0.18, 0.56, 1.0)
	var variant_index: int = 0
	var is_selected: bool = false
	var _pulse_t: float = 0.0
	var _hovered: bool = false

	func _ready() -> void:
		mouse_entered.connect(func():
			_hovered = true
			queue_redraw()
		)
		mouse_exited.connect(func():
			_hovered = false
			queue_redraw()
		)

	func set_selected(sel: bool) -> void:
		if is_selected == sel:
			return
		is_selected = sel
		queue_redraw()

	func _process(delta: float) -> void:
		if is_selected or _hovered:
			_pulse_t += delta
			queue_redraw()

	func _xform_pts(pts: PackedVector2Array, ctr: Vector2, rot_rad: float, sc: Vector2) -> PackedVector2Array:
		var out := PackedVector2Array()
		out.resize(pts.size())
		var c := cos(rot_rad)
		var s := sin(rot_rad)
		for i in pts.size():
			var p := Vector2(pts[i].x * sc.x, pts[i].y * sc.y)
			out[i] = ctr + Vector2(p.x * c - p.y * s, p.x * s + p.y * c)
		return out

	func _draw() -> void:
		var r := Rect2(Vector2.ZERO, size)
		var ctr := r.size * 0.5
		var c := crystal_color
		var beat := 0.88 + 0.12 * sin(_pulse_t * 3.4 + float(variant_index)) if is_selected else 1.0

		# 1. Dark frosted obsidian cradle cell with chamfered rim
		var bg_col := Color(0.035, 0.042, 0.058, 0.72) if is_selected else (Color(0.06, 0.072, 0.095, 0.58) if _hovered else Color(0.025, 0.030, 0.042, 0.44))
		draw_rect(r.grow(-1.0), bg_col, true)
		var border_col := Color(0.96, 0.83, 0.52, 0.95) if is_selected else (Color(c.r, c.g, c.b, 0.62) if _hovered else Color(0.76, 0.64, 0.48, 0.24))
		draw_rect(r.grow(-1.0), border_col, false, 2.0 if is_selected else 1.0)

		# 2. Layered radial Kyber energy aura behind the sculpted gem
		var aura_r := minf(r.size.x, r.size.y) * (0.46 if is_selected else (0.39 if _hovered else 0.34))
		for ring in 4:
			var k := 1.0 - float(ring) / 4.0
			var rad := aura_r * (0.45 + 0.68 * k)
			var alpha := (0.20 if is_selected else (0.12 if _hovered else 0.07)) * (1.0 - k * 0.65) * beat
			draw_circle(ctr, rad, Color(c.r, c.g, c.b, alpha))

		# Natural organic crystal orientation & aspect variation per Kyber crystal
		const TILTS := [-0.20, 0.16, -0.11, 0.18, -0.22, 0.12, -0.15, 0.21, -0.08, 0.19]
		var tilt := float(TILTS[variant_index % TILTS.size()])
		var h_unit := minf(r.size.x, r.size.y) * (0.44 if is_selected else 0.40)
		var sc := Vector2(h_unit * 0.66, h_unit * 1.06)

		# 3. Optional small flanking mineral crystal side-shard (authentic harvested Ilum cluster silhouette!)
		var shard_side := 1.0 if (variant_index % 2 == 0) else -1.0
		var shard_poly := _xform_pts(PackedVector2Array([
			Vector2(shard_side * 0.56, 0.48),
			Vector2(shard_side * 0.92, 0.14),
			Vector2(shard_side * 0.84, -0.24),
			Vector2(shard_side * 0.52, -0.08),
		]), ctr, tilt, sc)
		var deep_col := Color(c.r * 0.36, c.g * 0.36, c.b * 0.36, 0.92)
		var mid_col := Color(c.r * 0.78, c.g * 0.78, c.b * 0.78, 0.96)
		var bright_col := c.lerp(Color(1.0, 1.0, 1.0), 0.42)
		var core_col := c.lerp(Color(1.0, 1.0, 1.0), 0.82)
		draw_colored_polygon(shard_poly, mid_col.lerp(deep_col, 0.35))

		# 4. Main doubly-terminated 7-facet hexagonal Ilum Kyber Crystal
		var top_tip := Vector2(0.0, -1.00)
		var bot_tip := Vector2(0.0, 1.00)
		var tl := Vector2(-0.56, -0.44)
		var tr := Vector2(0.56, -0.40)
		var bl := Vector2(-0.52, 0.44)
		var br := Vector2(0.54, 0.40)
		var c_tl := Vector2(-0.20, -0.40)
		var c_tr := Vector2(0.20, -0.37)
		var c_bl := Vector2(-0.18, 0.40)
		var c_br := Vector2(0.18, 0.37)

		# Left sunlit bevel & top-left crown facet
		draw_colored_polygon(_xform_pts(PackedVector2Array([top_tip, c_tl, tl]), ctr, tilt, sc), bright_col)
		draw_colored_polygon(_xform_pts(PackedVector2Array([tl, c_tl, c_bl, bl]), ctr, tilt, sc), c.lerp(bright_col, 0.55))
		draw_colored_polygon(_xform_pts(PackedVector2Array([bl, c_bl, bot_tip]), ctr, tilt, sc), mid_col)

		# Right shadow bevel & right-crown facet (strong 3D volumetric contrast!)
		draw_colored_polygon(_xform_pts(PackedVector2Array([top_tip, tr, c_tr]), ctr, tilt, sc), mid_col)
		draw_colored_polygon(_xform_pts(PackedVector2Array([c_tr, tr, br, c_br]), ctr, tilt, sc), deep_col)
		draw_colored_polygon(_xform_pts(PackedVector2Array([c_br, br, bot_tip]), ctr, tilt, sc), deep_col.darkened(0.25))

		# Center luminous prism crown, front table & lower termination
		draw_colored_polygon(_xform_pts(PackedVector2Array([top_tip, c_tr, c_tl]), ctr, tilt, sc), core_col)
		draw_colored_polygon(_xform_pts(PackedVector2Array([c_tl, c_tr, c_br, c_bl]), ctr, tilt, sc), c.lerp(core_col, 0.52 * beat))
		draw_colored_polygon(_xform_pts(PackedVector2Array([c_bl, c_br, bot_tip]), ctr, tilt, sc), c.lerp(mid_col, 0.45))

		# Inner incandescent Kyber heart spine
		var heart := _xform_pts(PackedVector2Array([
			Vector2(0.0, -0.64),
			Vector2(0.11, -0.18),
			Vector2(0.08, 0.36),
			Vector2(0.0, 0.62),
			Vector2(-0.08, 0.34),
			Vector2(-0.11, -0.18),
		]), ctr, tilt, sc)
		draw_colored_polygon(heart, Color(1.0, 0.99, 0.98, 0.85 * beat))

		# Crisp specular crystal facet ridge lines
		var outline := _xform_pts(PackedVector2Array([top_tip, tr, br, bot_tip, bl, tl, top_tip]), ctr, tilt, sc)
		draw_polyline(outline, Color(1.0, 0.99, 0.96, 0.82 if is_selected else 0.55), 1.35, true)
		var ridge_l := _xform_pts(PackedVector2Array([top_tip, c_tl, c_bl, bot_tip]), ctr, tilt, sc)
		draw_polyline(ridge_l, Color(1.0, 1.0, 1.0, 0.72), 1.05, true)
		var ridge_r := _xform_pts(PackedVector2Array([top_tip, c_tr, c_br, bot_tip]), ctr, tilt, sc)
		draw_polyline(ridge_r, Color(c.r * 0.45 + 0.55, c.g * 0.45 + 0.55, c.b * 0.45 + 0.55, 0.48), 0.95, true)

		# Bled crimson crystal internal fracture vein accent
		if crystal_id == "red":
			var crack := _xform_pts(PackedVector2Array([
				Vector2(-0.28, -0.22), Vector2(0.06, -0.02), Vector2(-0.12, 0.22), Vector2(0.24, 0.34),
			]), ctr, tilt, sc)
			draw_polyline(crack, Color(1.0, 0.88, 0.72, 0.85), 1.2, true)

		# Subtle crystal sparkle glint on top-left crown facet
		var glint_pos := _xform_pts(PackedVector2Array([Vector2(-0.18, -0.44)]), ctr, tilt, sc)[0]
		draw_circle(glint_pos, 2.0 if is_selected else 1.5, Color(1.0, 1.0, 1.0, 0.92 * beat))
