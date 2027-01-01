extends Control
## Minimalist Episode III: Revenge of the Sith inspired Main Menu for Order 66: Fall of the Temple.
##
## Features:
## - Unobstructed burning Coruscant Jedi Temple vista with animated volumetric smoke & embers
## - Frameless left-edge Episode III typography lockup (Cinzel OFL Roman Serif, champagne-ivory & bronze)
## - Minimalist sequential navigation: PLAY -> SINGLEPLAYER/MULTIPLAYER/EXPLORE -> CHOOSE SIDE
## - CUSTOMIZE directly below PLAY; OPTIONS holds Settings, Controls, Credits & Licenses, and Updates
## - Full DualShock 4 + KB/M focus navigation and dynamic VERSION readout

const TEMPLE_ARENA_SCENE := "res://scenes/temple_arena.tscn"
const DOJO_ARENA_SCENE := "res://scenes/dojo_arena.tscn"
const CUSTOMIZER_SCENE := "res://scenes/ui/jedi_customizer.tscn"
const VERSION_FILE_PATH := "res://VERSION"
const MENU_BG_IMAGE_PATH := "res://assets/ui/menu_bg_coruscant_temple.png"
const MENU_SMOKE_SHADER_PATH := "res://assets/shaders/menu_temple_smoke.gdshader"
const CINZEL_FONT_PATH := "res://assets/fonts/Cinzel-Variable.ttf"

# Exact Episode III: Revenge of the Sith title-card palette
const COL_ROTS_SILVER := Color(0.91, 0.90, 0.89, 1.0)
const COL_ROTS_TITLE := Color(0.90, 0.81, 0.71, 1.0)    # #E5CEB5 warm champagne-ivory
const COL_ROTS_RULE := Color(0.82, 0.68, 0.56, 0.90)     # #D1AD8F rose-bronze hairline
const COL_ROTS_SUBTITLE := Color(0.79, 0.65, 0.51, 1.0)  # #C9A682 antique bronze
const COL_ROTS_HOVER := Color(0.99, 0.94, 0.88, 1.0)     # luminous warm ivory hover/focus
const COL_ROTS_MUTED := Color(0.72, 0.63, 0.54, 0.84)    # antique bronze muted metadata
const COL_MODAL_BG := Color(0.024, 0.026, 0.036, 0.95)
const COL_MODAL_CARD := Color(0.055, 0.058, 0.075, 0.90)
const COL_BLUE_501 := Color(0.28, 0.56, 0.96, 1.0)
const COL_SHADOW := Color(0.0, 0.0, 0.0, 0.88)

const CREDITS_SCROLL_SPEED := 26.0
const CREDITS_FADE_TOP := 32.0
const CREDITS_FADE_BOTTOM := 54.0
const CREDITS_INITIAL_Y := 44.0
const TROOPER_COUNT_PRESETS := [4, 8, 12, 16, 20, 24, 28]

## Verified asset attributions displayed in the right-edge scrolling marquee.
const CREDITS_SECTIONS := [
	{
		"heading": "501ST CLONE TROOPERS",
		"items": [
			["501st Phase II, Appo, Dogma, Hardcase, Kix, Tup", "Marr Velz  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
		],
	},
	{
		"heading": "JEDI CHARACTERS & HEADS",
		"items": [
			["Jedi Robes (Male / Female)", "A9908244  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["Armored Jedi Knight & Helmet", "photon  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["Jedi Sentinel Coat", "dj256  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["Obi-Wan Kenobi", "nitwit.friends  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["Anakin Skywalker", "rendysix  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["Mace Windu", "Mind Mulch  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["hm08 Human Heads, System Assets & Hair01", "MakeHuman Community  ·  CC0\u00A01.0"],
		],
	},
	{
		"heading": "WEAPONS & LIGHTSABERS",
		"items": [
			["DC-15S Blaster & DC-17 Pistol", "Bucks  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["Obi-Wan Kenobi's Lightsaber", "KimMurzin  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["Luke's Lightsaber (ROTJ)", "LukeMarsh201  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["Jedi Knight Lightsaber Hilt", "JeanStroh  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["Jedi Knight Lightsaber", "DMC_RELAX  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
		],
	},
	{
		"heading": "TEMPLE, VENATOR & FLEET (CC BY 4.0)",
		"items": [
			["Jedi Council (baked)", "Elin  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["Venator Star Destroyer, LAAT/i Gunship & Munificent Frigate", "A308 Digital  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["ARC-170 Starfighter & VR Cockpit", "Fate of the Galaxy / Omega Squadrons (Luuke42/omegasquadrons)"],
			["Eta-2 Actis VR Cockpit", "Rowen Halpern / Omega Squadrons  ·  CC\u00A0BY\u00A04.0"],
			["Eta-2 Actis Interceptor (SWBF2 Custom) & XJ-6 Airspeeder", "Zorg_Sinister  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["GNK Gonk Power Droid", "gazthing  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["MSE-6 Mouse Droid", "Ioana Oprisan  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["JN-66 Jedi Archives Analysis Droid", "Mathilde Beuvin  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["Jedi Holocron", "Decronn  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["Star Wars Computers & Bridge Consoles Pack", "honky  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["R2-D2 low-poly", "IgorLethe  ·  Sketchfab  ·  CC\u00A0BY\u00A04.0"],
			["Jedi Crest Keychain", "Davetheconqueror  ·  CC\u00A0BY\u00A04.0"],
			["LAAT/i Walk-Through Dropship Base", "Omega Squadrons (Luuke42/omegasquadrons)  ·  Fall of the Galaxy"],
			["Temple Halls, Archives, Terrace & Venator Decks", "Order 66 Project  ·  Original"],
		],
	},
	{
		"heading": "ANIMATIONS & AUDIO",
		"items": [
			["Combat & Locomotion Mocap (33 clips)", "Adobe Mixamo  ·  Mixamo License"],
			["56 Combat Animations (60 FPS)", "Order 66 Project  ·  Original"],
			["Symphony No. 7, II. Allegretto", "L. van Beethoven  ·  CC0 / PD"],
			["Combat & Temple SFX", "Order 66 Project  ·  Original"],
			["Lightsaber & Deflect SFX", "Order 42 / FotG Audio  ·  AGPL-3.0"],
			["LAAT Engine, Hydraulic Doors & Laser SFX", "Omega Squadrons / Open Galaxy Audio"],
		],
	},
	{
		"heading": "TYPOGRAPHY & ENGINE",
		"items": [
			["Cinzel Display Font", "Natanael Gama  ·  SIL\u00A0OFL\u00A01.1"],
			["Godot OpenXR Vendors Plugin", "GodotVR  ·  MIT License"],
			["Godot 4.8 & Jolt Physics", "Godot / J. Rouwe  ·  MIT"],
		],
	},
]

var _font_title: Font = null
var _font_subtitle: Font = null
var _font_ui: Font = null
var _font_credits: Font = null

var _backdrop_layer: Control
var _smoke_overlay: ColorRect
var _smoke_material: ShaderMaterial
var _menu_embers: CPUParticles2D
var _orbit_time: float = 0.0

var _menu_page: String = "root"
var _selected_play_mode: String = "single"
var _page_root: VBoxContainer
var _page_play_mode: VBoxContainer
var _page_campaign: VBoxContainer
var _page_choose_side: VBoxContainer
var _page_options: VBoxContainer
var _lbl_choose_side_header: Label

var _btn_play: Button
var _btn_customize: Button
var _btn_launch_vr: Button
var _btn_options: Button
var _btn_quit: Button

var _btn_mode_campaign: Button
var _btn_mode_single: Button
var _btn_mode_multi: Button
var _btn_dojo: Button
var _btn_explore: Button
var _btn_mode_back: Button

var _btn_camp_continue: Button
var _btn_camp_new: Button
var _btn_camp_chapters: Array[Button] = []
var _btn_camp_back: Button

var _btn_side_jedi: Button
var _btn_side_trooper: Button
var _btn_map_select: Button
var _btn_match_mode: Button
var _btn_arena_size: Button
var _btn_trooper_count: Button
var _btn_side_back: Button

var _btn_settings: Button
var _btn_controls: Button
var _btn_credits: Button
var _btn_updates: Button
var _btn_options_back: Button

var _credits_modal: PanelContainer
var _btn_credits_close: Button
var _ver_stamp: Label
var _modal_blocker: ColorRect
var _vr_menu_stage: Node3D = null
var _reparenting_to_vr: bool = false
var _join_connecting: bool = false
var _join_timeout_t: float = 0.0

var _settings_modal: PanelContainer
var _btn_settings_close: Button
var _set_opt_diff: OptionButton
var _set_opt_qual: OptionButton
var _set_opt_win: OptionButton
var _set_sld_troopers: HSlider
var _set_lbl_troopers: Label
var _set_sld_master: HSlider
var _set_sld_music: HSlider
var _set_sld_sfx: HSlider
var _set_sld_mouse: HSlider
var _set_sld_stick: HSlider
var _set_sld_fov: HSlider
var _set_sld_scale: HSlider
var _set_chk_invert: CheckButton
var _set_chk_vsync: CheckButton
var _set_chk_trooper_fpv: CheckButton
var _set_chk_dismember: CheckButton
var _set_chk_adaptive_music: CheckButton
var _set_chk_vr_hand_col: CheckButton
var _set_opt_vr_loco: OptionButton
var _set_opt_vr_vig: OptionButton
var _set_chk_vr_seated: CheckButton
var _set_chk_left_handed: CheckButton
var _set_chk_vr_swap_sticks: CheckButton
var _set_chk_reduced_shake: CheckButton
var _set_chk_auto_sprint: CheckButton
var _controls_rebind_panel: ControlsRebindPanel = null
var _style_cache: Dictionary = {}

var _mp_modal: PanelContainer
var _btn_team_jedi: Button
var _btn_team_trooper: Button
var _btn_host: Button
var _btn_join: Button
var _btn_mp_close: Button
var _ip_input: LineEdit
var _port_input: LineEdit
var _status_label: Label
var _lan_ip_label: Label
var _lan_list_box: VBoxContainer

var _controls_modal: PanelContainer
var _btn_controls_close: Button

var _update_modal: PanelContainer
var _btn_upd_close: Button
var _upd_ver_lbl: Label
var _upd_status_lbl: Label
var _upd_progress: ProgressBar
var _upd_notes_lbl: Label
var _btn_upd_check: Button
var _btn_upd_install: Button
var _btn_upd_open: Button
var _ambient_player: AudioStreamPlayer


func _ready() -> void:
	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	get_tree().paused = false

	_init_fonts()
	_build_3d_backdrop()
	_build_ui()
	if AudioManager.has_method("play_music"):
		AudioManager.play_music("beethoven_7_allegretto", -8.0)
	_setup_ambient_audio()

	if not NetworkManager.connection_status_changed.is_connected(_on_connection_status_changed):
		NetworkManager.connection_status_changed.connect(_on_connection_status_changed)
	if not NetworkManager.connection_failed_signal.is_connected(_on_connection_failed):
		NetworkManager.connection_failed_signal.connect(_on_connection_failed)
	if not NetworkManager.lan_servers_updated.is_connected(_refresh_lan_servers_list):
		NetworkManager.lan_servers_updated.connect(_refresh_lan_servers_list)
	if not multiplayer.connected_to_server.is_connected(_on_connected_to_server):
		multiplayer.connected_to_server.connect(_on_connected_to_server)
	if not UpdateManager.state_changed.is_connected(_on_update_state_changed):
		UpdateManager.state_changed.connect(_on_update_state_changed)
	if not UpdateManager.check_finished.is_connected(_on_update_check_finished):
		UpdateManager.check_finished.connect(_on_update_check_finished)
	if not UpdateManager.download_progress.is_connected(_on_update_download_progress):
		UpdateManager.download_progress.connect(_on_update_download_progress)
	if not UpdateManager.update_failed.is_connected(_on_update_failed):
		UpdateManager.update_failed.connect(_on_update_failed)
	if not GameConfig.settings_changed.is_connected(_refresh_trooper_count_ui):
		GameConfig.settings_changed.connect(_refresh_trooper_count_ui)
	if not XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.connect(_on_vr_state_changed)

	_refresh_trooper_count_ui()
	_refresh_update_ui()
	UpdateManager.check_for_updates(false)
	call_deferred("_ensure_vr_menu_stage")

	if not NetworkManager.last_disconnect_reason.is_empty() and is_instance_valid(_status_label):
		_status_label.text = NetworkManager.last_disconnect_reason

	_show_menu_page("root")
	_schedule_customizer_prewarm()


func _schedule_customizer_prewarm() -> void:
	if DisplayServer.get_name() == "headless":
		return
	var tree := get_tree()
	if tree == null:
		return
	var self_id := get_instance_id()
	tree.create_timer(0.35).timeout.connect(func():
		var me := instance_from_id(self_id) as Node
		if not is_instance_valid(me) or not me.is_inside_tree() or SceneTransition.is_transitioning():
			return
		SceneTransition.queue_background_prewarm(SceneTransition.get_customizer_preload_paths(true))
	)


func _exit_tree() -> void:
	if _reparenting_to_vr:
		return
	NetworkManager.stop_lan_discovery()
	if is_instance_valid(_vr_menu_stage):
		_vr_menu_stage.queue_free()
		_vr_menu_stage = null
	if XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.disconnect(_on_vr_state_changed)
	if NetworkManager.connection_status_changed.is_connected(_on_connection_status_changed):
		NetworkManager.connection_status_changed.disconnect(_on_connection_status_changed)
	if NetworkManager.connection_failed_signal.is_connected(_on_connection_failed):
		NetworkManager.connection_failed_signal.disconnect(_on_connection_failed)
	if NetworkManager.lan_servers_updated.is_connected(_refresh_lan_servers_list):
		NetworkManager.lan_servers_updated.disconnect(_refresh_lan_servers_list)
	if multiplayer.connected_to_server.is_connected(_on_connected_to_server):
		multiplayer.connected_to_server.disconnect(_on_connected_to_server)
	if UpdateManager.state_changed.is_connected(_on_update_state_changed):
		UpdateManager.state_changed.disconnect(_on_update_state_changed)
	if UpdateManager.check_finished.is_connected(_on_update_check_finished):
		UpdateManager.check_finished.disconnect(_on_update_check_finished)
	if UpdateManager.download_progress.is_connected(_on_update_download_progress):
		UpdateManager.download_progress.disconnect(_on_update_download_progress)
	if UpdateManager.update_failed.is_connected(_on_update_failed):
		UpdateManager.update_failed.disconnect(_on_update_failed)
	if GameConfig.settings_changed.is_connected(_refresh_trooper_count_ui):
		GameConfig.settings_changed.disconnect(_refresh_trooper_count_ui)


func _mark_input_handled() -> void:
	var _vp := get_viewport()
	if is_inside_tree() and _vp != null:
		_vp.set_input_as_handled()


func _unhandled_input(event: InputEvent) -> void:
	if event.is_action_pressed("ui_cancel") or event.is_action_pressed("pause"):
		if is_instance_valid(_settings_modal) and _settings_modal.visible:
			_toggle_settings_modal(false)
			_mark_input_handled()
		elif is_instance_valid(_update_modal) and _update_modal.visible:
			if UpdateManager.state != UpdateManager.State.APPLYING:
				_toggle_update_modal(false)
			_mark_input_handled()
		elif is_instance_valid(_controls_modal) and _controls_modal.visible:
			if is_instance_valid(_controls_rebind_panel) and _controls_rebind_panel.is_capturing():
				_controls_rebind_panel.cancel_capture()
			else:
				_toggle_controls_modal(false)
			_mark_input_handled()
		elif is_instance_valid(_credits_modal) and _credits_modal.visible:
			_toggle_credits_modal(false)
			_mark_input_handled()
		elif is_instance_valid(_mp_modal) and _mp_modal.visible:
			_toggle_mp_modal(false)
			_mark_input_handled()
		elif _menu_page == "choose_side" or _menu_page == "campaign":
			_show_menu_page("play_mode")
			_mark_input_handled()
		elif _menu_page == "play_mode" or _menu_page == "options":
			_show_menu_page("root")
			_mark_input_handled()


func _process(delta: float) -> void:
	_orbit_time += delta
	if _join_connecting:
		_join_timeout_t -= delta
		if _join_timeout_t <= 0.0:
			_cancel_join("Connection timed out after 10 s.")
	# Ultra-subtle Ken Burns breathing motion while keeping smoke plumes pixel-locked to the Temple.
	if is_instance_valid(_backdrop_layer):
		var breath := 1.028 + sin(_orbit_time * 0.14) * 0.016
		_backdrop_layer.pivot_offset = _backdrop_layer.size * 0.5
		_backdrop_layer.scale = Vector2(breath, breath)
		_backdrop_layer.position = Vector2(sin(_orbit_time * 0.11) * 8.0, cos(_orbit_time * 0.09) * 4.0)


# ------------------------------------------------------------------------------
# Fonts (Cinzel Roman Serif — SIL OFL 1.1)
# ------------------------------------------------------------------------------

func _init_fonts() -> void:
	var base: Font = null
	if ResourceLoader.exists(CINZEL_FONT_PATH):
		base = load(CINZEL_FONT_PATH) as Font
	elif FileAccess.file_exists(CINZEL_FONT_PATH):
		var ff := FontFile.new()
		if ff.load_dynamic_font(ProjectSettings.globalize_path(CINZEL_FONT_PATH)) == OK:
			base = ff
	if base == null:
		var sys := SystemFont.new()
		sys.font_names = PackedStringArray(["Cinzel", "Palatino Linotype", "Constantia", "Georgia", "Times New Roman"])
		base = sys

	_font_title = _make_font_variation(base, 500, 6)
	_font_subtitle = _make_font_variation(base, 500, 6)
	_font_ui = _make_font_variation(base, 500, 3)
	_font_credits = _make_font_variation(base, 500, 0)


func _make_font_variation(base: Font, wght: int, glyph_spacing: int) -> FontVariation:
	var fv := FontVariation.new()
	fv.base_font = base
	fv.spacing_glyph = glyph_spacing
	if base is FontFile:
		fv.variation_opentype = {"wght": wght}
	return fv


# ------------------------------------------------------------------------------
# AI-Generated Coruscant Burning Jedi Temple Backdrop + Animated Volumetric Smoke
# ------------------------------------------------------------------------------

func _build_3d_backdrop() -> void:
	_backdrop_layer = Control.new()
	_backdrop_layer.name = "CoruscantBackdropLayer"
	_backdrop_layer.set_anchors_preset(Control.PRESET_FULL_RECT)
	_backdrop_layer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_backdrop_layer)

	var bg_tex_rect := TextureRect.new()
	bg_tex_rect.name = "CoruscantTempleImage"
	bg_tex_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	bg_tex_rect.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	bg_tex_rect.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
	bg_tex_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	if ResourceLoader.exists(MENU_BG_IMAGE_PATH):
		bg_tex_rect.texture = load(MENU_BG_IMAGE_PATH) as Texture2D
	elif FileAccess.file_exists(MENU_BG_IMAGE_PATH):
		var img := Image.load_from_file(ProjectSettings.globalize_path(MENU_BG_IMAGE_PATH))
		if img != null and not img.is_empty():
			bg_tex_rect.texture = ImageTexture.create_from_image(img)
	_backdrop_layer.add_child(bg_tex_rect)

	# Full-rect domain-warped animated volumetric smoke & fire under-glow shader overlay
	_smoke_overlay = ColorRect.new()
	_smoke_overlay.name = "TempleSmokeOverlay"
	_smoke_overlay.set_anchors_preset(Control.PRESET_FULL_RECT)
	_smoke_overlay.color = Color(1.0, 1.0, 1.0, 1.0)
	_smoke_overlay.mouse_filter = Control.MOUSE_FILTER_IGNORE
	if ResourceLoader.exists(MENU_SMOKE_SHADER_PATH):
		_smoke_material = ShaderMaterial.new()
		_smoke_material.shader = load(MENU_SMOKE_SHADER_PATH) as Shader
		_smoke_material.set_shader_parameter("plume_a", Vector2(0.441, 0.520))
		_smoke_material.set_shader_parameter("plume_b", Vector2(0.548, 0.474))
		_smoke_material.set_shader_parameter("plume_c", Vector2(0.652, 0.526))
		_smoke_material.set_shader_parameter("wind_velocity", Vector2(0.036, -0.145))
		_smoke_material.set_shader_parameter("smoke_density", 1.08)
		_smoke_material.set_shader_parameter("fire_glow_strength", 1.32)
		_smoke_material.set_shader_parameter("time_scale", 1.0)
		_smoke_overlay.material = _smoke_material
	else:
		_smoke_overlay.visible = false
	_backdrop_layer.add_child(_smoke_overlay)

	# Drifting warm embers rising from the burning Jedi Temple roofline (soft radial sparks, prewarmed)
	_menu_embers = CPUParticles2D.new()
	_menu_embers.name = "TempleMenuEmbers"
	_menu_embers.texture = _create_ember_spark_texture()
	_menu_embers.amount = 72
	_menu_embers.lifetime = 5.5
	_menu_embers.preprocess = 4.0
	_menu_embers.position = Vector2(920.0, 480.0)
	_menu_embers.emission_shape = CPUParticles2D.EMISSION_SHAPE_RECTANGLE
	_menu_embers.emission_rect_extents = Vector2(210.0, 32.0)
	_menu_embers.direction = Vector2(0.28, -1.0)
	_menu_embers.spread = 24.0
	_menu_embers.gravity = Vector2(12.0, -18.0)
	_menu_embers.initial_velocity_min = 24.0
	_menu_embers.initial_velocity_max = 68.0
	_menu_embers.scale_amount_min = 0.14
	_menu_embers.scale_amount_max = 0.36
	var ember_grad := Gradient.new()
	ember_grad.offsets = PackedFloat32Array([0.0, 0.18, 0.65, 1.0])
	ember_grad.colors = PackedColorArray([
		Color(1.0, 0.85, 0.42, 0.0),
		Color(1.0, 0.68, 0.22, 0.95),
		Color(0.95, 0.36, 0.08, 0.65),
		Color(0.55, 0.14, 0.03, 0.0),
	])
	_menu_embers.color_ramp = ember_grad
	_backdrop_layer.add_child(_menu_embers)

	resized.connect(_reposition_menu_embers)
	call_deferred("_reposition_menu_embers")


func _create_ember_spark_texture() -> ImageTexture:
	var sz := 32
	var img := Image.create(sz, sz, false, Image.FORMAT_RGBA8)
	var center := Vector2(sz * 0.5, sz * 0.5)
	var max_r := sz * 0.48
	for y in sz:
		for x in sz:
			var dist := center.distance_to(Vector2(x + 0.5, y + 0.5)) / max_r
			var glow := pow(clampf(1.0 - dist, 0.0, 1.0), 2.2)
			var core := pow(clampf(1.0 - dist * 2.1, 0.0, 1.0), 2.0)
			var col := Color(1.0, clampf(0.68 + core * 0.32, 0.0, 1.0), clampf(0.24 + core * 0.62, 0.0, 1.0), glow)
			img.set_pixel(x, y, col)
	return ImageTexture.create_from_image(img)


func _reposition_menu_embers() -> void:
	if not is_instance_valid(_menu_embers):
		return
	var s := size if size.x > 10.0 else Vector2(1600.0, 900.0)
	_menu_embers.position = Vector2(s.x * 0.56, s.y * 0.50)
	_menu_embers.emission_rect_extents = Vector2(s.x * 0.13, s.y * 0.035)


# ------------------------------------------------------------------------------
# Minimalist Episode III UI Construction
# ------------------------------------------------------------------------------

func _build_ui() -> void:
	_build_edge_scrims()
	_build_left_minimal_menu()
	_modal_blocker = ColorRect.new()
	_modal_blocker.name = "ModalBlocker"
	_modal_blocker.visible = false
	_modal_blocker.set_anchors_preset(Control.PRESET_FULL_RECT)
	_modal_blocker.color = Color(0.0, 0.0, 0.0, 0.42)
	_modal_blocker.mouse_filter = Control.MOUSE_FILTER_STOP
	add_child(_modal_blocker)
	_build_multiplayer_modal()
	_build_settings_modal()
	_build_controls_modal()
	_build_credits_modal()
	_build_update_modal()


func _build_edge_scrims() -> void:
	# Feathered left gradient keeps the burning Temple completely unobstructed.
	var left_scrim := TextureRect.new()
	left_scrim.name = "LeftFeatheredScrim"
	left_scrim.set_anchors_preset(Control.PRESET_FULL_RECT)
	left_scrim.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	left_scrim.stretch_mode = TextureRect.STRETCH_SCALE
	left_scrim.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var lg := Gradient.new()
	lg.offsets = PackedFloat32Array([0.0, 0.24, 0.40, 1.0])
	lg.colors = PackedColorArray([
		Color(0.01, 0.012, 0.018, 0.78),
		Color(0.01, 0.012, 0.018, 0.42),
		Color(0.01, 0.012, 0.018, 0.0),
		Color(0.01, 0.012, 0.018, 0.0),
	])
	var ltex := GradientTexture2D.new()
	ltex.gradient = lg
	ltex.fill_from = Vector2(0.0, 0.5)
	ltex.fill_to = Vector2(1.0, 0.5)
	ltex.width = 256
	ltex.height = 4
	left_scrim.texture = ltex
	add_child(left_scrim)


func _build_left_minimal_menu() -> void:
	# Frameless floating left column (zero opaque boxes/cards).
	var col := VBoxContainer.new()
	col.name = "EpisodeIIIMenuColumn"
	col.anchor_left = 0.0
	col.anchor_right = 0.0
	col.anchor_top = 0.0
	col.anchor_bottom = 1.0
	col.offset_left = 58.0
	col.offset_right = 446.0
	col.offset_top = 0.0
	col.offset_bottom = 0.0
	col.alignment = BoxContainer.ALIGNMENT_CENTER
	col.add_theme_constant_override("separation", 0)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(col)

	# --- Episode III Title Lockup ---
	var lockup := VBoxContainer.new()
	lockup.name = "TitleLockup"
	lockup.add_theme_constant_override("separation", 6)
	lockup.mouse_filter = Control.MOUSE_FILTER_IGNORE
	col.add_child(lockup)

	# Top kicker + crisp silver horizontal rule extending to right edge
	var kicker_row := HBoxContainer.new()
	kicker_row.add_theme_constant_override("separation", 10)
	kicker_row.alignment = BoxContainer.ALIGNMENT_CENTER
	kicker_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	lockup.add_child(kicker_row)

	var kicker := Label.new()
	kicker.text = "CORUSCANT"
	kicker.add_theme_font_override("font", _font_subtitle)
	kicker.add_theme_font_size_override("font_size", 12)
	kicker.add_theme_color_override("font_color", COL_ROTS_SILVER)
	kicker.add_theme_color_override("font_shadow_color", COL_SHADOW)
	kicker.add_theme_constant_override("shadow_offset_x", 0)
	kicker.add_theme_constant_override("shadow_offset_y", 2)
	kicker_row.add_child(kicker)

	var top_rule := ColorRect.new()
	top_rule.custom_minimum_size = Vector2(0, 2)
	top_rule.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top_rule.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	top_rule.color = COL_ROTS_SILVER
	top_rule.mouse_filter = Control.MOUSE_FILTER_IGNORE
	kicker_row.add_child(top_rule)

	var title := Label.new()
	title.text = "ORDER 66"
	title.add_theme_font_override("font", _font_title)
	title.add_theme_font_size_override("font_size", 54)
	title.add_theme_color_override("font_color", COL_ROTS_TITLE)
	title.add_theme_color_override("font_shadow_color", COL_SHADOW)
	title.add_theme_constant_override("shadow_offset_x", 0)
	title.add_theme_constant_override("shadow_offset_y", 3)
	lockup.add_child(title)

	var mid_rule := ColorRect.new()
	mid_rule.custom_minimum_size = Vector2(0, 2)
	mid_rule.color = COL_ROTS_RULE
	mid_rule.mouse_filter = Control.MOUSE_FILTER_IGNORE
	lockup.add_child(mid_rule)

	var subtitle := Label.new()
	subtitle.text = "FALL OF THE TEMPLE"
	subtitle.add_theme_font_override("font", _font_subtitle)
	subtitle.add_theme_font_size_override("font_size", 16)
	subtitle.add_theme_color_override("font_color", COL_ROTS_SUBTITLE)
	subtitle.add_theme_color_override("font_shadow_color", COL_SHADOW)
	subtitle.add_theme_constant_override("shadow_offset_x", 0)
	subtitle.add_theme_constant_override("shadow_offset_y", 2)
	lockup.add_child(subtitle)

	var spacer := Control.new()
	spacer.custom_minimum_size = Vector2(0, 38)
	spacer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	col.add_child(spacer)

	# --- Minimalist Sequential Navigation Pages ---
	var nav := VBoxContainer.new()
	nav.name = "MinimalNavList"
	nav.add_theme_constant_override("separation", 0)
	col.add_child(nav)

	# Page 1: Root (PLAY, CUSTOMIZE directly below, LAUNCH VR, OPTIONS, QUIT)
	_page_root = VBoxContainer.new()
	_page_root.name = "RootMenuPage"
	_page_root.add_theme_constant_override("separation", 6)
	nav.add_child(_page_root)

	_btn_play = _make_minimal_button("PLAY")
	_btn_play.name = "PlayButton"
	_btn_play.pressed.connect(func(): _show_menu_page("play_mode"))
	_page_root.add_child(_btn_play)

	_btn_customize = _make_minimal_button("CUSTOMIZE")
	_btn_customize.name = "CustomizeButton"
	_btn_customize.pressed.connect(_on_customize_pressed)
	_page_root.add_child(_btn_customize)

	_btn_launch_vr = _make_minimal_button("VR MODE ACTIVE" if XRManager.is_vr_active() else "LAUNCH VR", Color(0.56, 0.84, 0.98, 0.96))
	_btn_launch_vr.name = "LaunchVRButton"
	_btn_launch_vr.pressed.connect(_on_launch_vr_pressed)
	_page_root.add_child(_btn_launch_vr)

	_btn_options = _make_minimal_button("OPTIONS")
	_btn_options.name = "OptionsButton"
	_btn_options.pressed.connect(func(): _show_menu_page("options"))
	_page_root.add_child(_btn_options)

	var quit_spacer := Control.new()
	quit_spacer.custom_minimum_size = Vector2(0, 10)
	quit_spacer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_page_root.add_child(quit_spacer)

	_btn_quit = _make_minimal_button("QUIT", Color(0.84, 0.56, 0.48, 0.92))
	_btn_quit.name = "QuitButton"
	_btn_quit.pressed.connect(_on_quit_pressed)
	_page_root.add_child(_btn_quit)

	# Page 2: Play Mode (SINGLEPLAYER / MULTIPLAYER / EXPLORE)
	_page_play_mode = VBoxContainer.new()
	_page_play_mode.name = "PlayModePage"
	_page_play_mode.visible = false
	_page_play_mode.add_theme_constant_override("separation", 6)
	nav.add_child(_page_play_mode)

	_page_play_mode.add_child(_make_page_breadcrumb("PLAY  ·  SELECT MODE"))

	_btn_mode_campaign = _make_minimal_button("CAMPAIGN  ·  PADAWAN", COL_ROTS_TITLE)
	_btn_mode_campaign.name = "CampaignButton"
	_btn_mode_campaign.pressed.connect(func(): _show_menu_page("campaign"))
	_page_play_mode.add_child(_btn_mode_campaign)

	_btn_mode_single = _make_minimal_button("SINGLEPLAYER")
	_btn_mode_single.name = "SingleplayerButton"
	_btn_mode_single.pressed.connect(func():
		_selected_play_mode = "single"
		_show_menu_page("choose_side")
	)
	_page_play_mode.add_child(_btn_mode_single)

	_btn_mode_multi = _make_minimal_button("MULTIPLAYER")
	_btn_mode_multi.name = "MultiplayerButton"
	_btn_mode_multi.pressed.connect(func():
		_selected_play_mode = "multi"
		_show_menu_page("choose_side")
	)
	_page_play_mode.add_child(_btn_mode_multi)

	_btn_dojo = _make_minimal_button("LIGHTSABER DOJO", COL_ROTS_TITLE)
	_btn_dojo.name = "LightsaberDojoButton"
	_btn_dojo.pressed.connect(_on_dojo_pressed)
	_page_play_mode.add_child(_btn_dojo)

	_btn_explore = _make_minimal_button("EXPLORE", Color(0.76, 0.88, 0.96, 0.96))
	_btn_explore.name = "ExploreButton"
	_btn_explore.pressed.connect(func():
		_selected_play_mode = "explore"
		_show_menu_page("choose_side")
	)
	_page_play_mode.add_child(_btn_explore)

	var pm_spacer := Control.new()
	pm_spacer.custom_minimum_size = Vector2(0, 10)
	pm_spacer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_page_play_mode.add_child(pm_spacer)

	_btn_mode_back = _make_minimal_button("◀  BACK", COL_ROTS_MUTED)
	_btn_mode_back.name = "PlayModeBackButton"
	_btn_mode_back.pressed.connect(func(): _show_menu_page("root"))
	_page_play_mode.add_child(_btn_mode_back)

	# Page 2B: Single-Player VR / Non-VR Padawan Campaign (Path of the Padawan — 5 Chapters)
	_page_campaign = VBoxContainer.new()
	_page_campaign.name = "CampaignPage"
	_page_campaign.visible = false
	_page_campaign.add_theme_constant_override("separation", 5)
	nav.add_child(_page_campaign)

	_page_campaign.add_child(_make_page_breadcrumb("CAMPAIGN  ·  PATH OF THE PADAWAN"))

	_btn_camp_continue = _make_minimal_button("START CAMPAIGN  ·  CHAPTER I", COL_ROTS_TITLE)
	_btn_camp_continue.name = "CampaignContinueButton"
	_btn_camp_continue.pressed.connect(func():
		_on_launch_campaign_level(CampaignManager.get_highest_unlocked_level(), false)
	)
	_page_campaign.add_child(_btn_camp_continue)

	_btn_camp_new = _make_minimal_button("NEW CAMPAIGN (RESET)", COL_ROTS_SUBTITLE)
	_btn_camp_new.name = "CampaignNewButton"
	_btn_camp_new.visible = false
	_btn_camp_new.pressed.connect(func(): _on_launch_campaign_level(1, true))
	_page_campaign.add_child(_btn_camp_new)

	_btn_camp_chapters.clear()
	for lvl_info in CampaignManager.CAMPAIGN_LEVELS:
		var l_idx: int = int(lvl_info.get("index", 1))
		var l_title: String = str(lvl_info.get("title", "CHAPTER %d" % l_idx))
		var cbtn := _make_minimal_button(l_title, COL_ROTS_SILVER)
		cbtn.name = "CampaignChapter%dButton" % l_idx
		cbtn.add_theme_font_size_override("font_size", 15)
		cbtn.custom_minimum_size = Vector2(0, 32)
		var captured_lvl := l_idx
		cbtn.pressed.connect(func(): _on_launch_campaign_level(captured_lvl, false))
		_page_campaign.add_child(cbtn)
		_btn_camp_chapters.append(cbtn)

	var camp_spacer := Control.new()
	camp_spacer.custom_minimum_size = Vector2(0, 8)
	camp_spacer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_page_campaign.add_child(camp_spacer)

	_btn_camp_back = _make_minimal_button("◀  BACK", COL_ROTS_MUTED)
	_btn_camp_back.name = "CampaignBackButton"
	_btn_camp_back.pressed.connect(func(): _show_menu_page("play_mode"))
	_page_campaign.add_child(_btn_camp_back)

	# Page 3: Choose Side (JEDI KNIGHT / 501ST CLONE TROOPER + trooper count)
	_page_choose_side = VBoxContainer.new()
	_page_choose_side.name = "ChooseSidePage"
	_page_choose_side.visible = false
	_page_choose_side.add_theme_constant_override("separation", 6)
	nav.add_child(_page_choose_side)

	_lbl_choose_side_header = _make_page_breadcrumb("SINGLEPLAYER  ·  MAP & SIDE")
	_page_choose_side.add_child(_lbl_choose_side_header)

	_btn_map_select = _make_minimal_button("", COL_ROTS_TITLE)
	_btn_map_select.name = "MapSelectButton"
	_btn_map_select.pressed.connect(_cycle_active_map)
	_btn_map_select.gui_input.connect(_on_map_select_gui_input)
	_page_choose_side.add_child(_btn_map_select)

	_btn_side_jedi = _make_minimal_button("JEDI KNIGHT", COL_ROTS_TITLE)
	_btn_side_jedi.name = "ChooseJediButton"
	_btn_side_jedi.pressed.connect(func(): _on_side_chosen("jedi"))
	_page_choose_side.add_child(_btn_side_jedi)

	_btn_side_trooper = _make_minimal_button("501ST CLONE TROOPER", Color(0.68, 0.84, 0.98, 0.96))
	_btn_side_trooper.name = "ChooseTrooperButton"
	_btn_side_trooper.pressed.connect(func(): _on_side_chosen("trooper"))
	_page_choose_side.add_child(_btn_side_trooper)

	_btn_match_mode = _make_minimal_button("", COL_ROTS_SUBTITLE)
	_btn_match_mode.name = "MatchModeButton"
	_btn_match_mode.pressed.connect(_toggle_match_mode)
	_page_choose_side.add_child(_btn_match_mode)

	_btn_arena_size = _make_minimal_button("", COL_ROTS_SUBTITLE)
	_btn_arena_size.name = "ArenaSizeButton"
	_btn_arena_size.pressed.connect(_toggle_arena_size)
	_page_choose_side.add_child(_btn_arena_size)

	_btn_trooper_count = _make_minimal_button("", COL_ROTS_SUBTITLE)
	_btn_trooper_count.name = "TrooperCountButton"
	_btn_trooper_count.pressed.connect(_cycle_trooper_count_preset)
	_btn_trooper_count.gui_input.connect(_on_trooper_count_gui_input)
	_page_choose_side.add_child(_btn_trooper_count)
	_refresh_trooper_count_ui()

	var cs_spacer := Control.new()
	cs_spacer.custom_minimum_size = Vector2(0, 10)
	cs_spacer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_page_choose_side.add_child(cs_spacer)

	_btn_side_back = _make_minimal_button("◀  BACK", COL_ROTS_MUTED)
	_btn_side_back.name = "ChooseSideBackButton"
	_btn_side_back.pressed.connect(func(): _show_menu_page("play_mode"))
	_page_choose_side.add_child(_btn_side_back)

	# Page 4: Options (SETTINGS, CONTROLS, CREDITS & LICENSES, UPDATES)
	_page_options = VBoxContainer.new()
	_page_options.name = "OptionsPage"
	_page_options.visible = false
	_page_options.add_theme_constant_override("separation", 6)
	nav.add_child(_page_options)

	_page_options.add_child(_make_page_breadcrumb("OPTIONS"))

	_btn_settings = _make_minimal_button("SETTINGS")
	_btn_settings.name = "SettingsButton"
	_btn_settings.pressed.connect(func(): _toggle_settings_modal(true))
	_page_options.add_child(_btn_settings)

	_btn_controls = _make_minimal_button("CONTROLS")
	_btn_controls.name = "ControlsButton"
	_btn_controls.pressed.connect(func(): _toggle_controls_modal(true))
	_page_options.add_child(_btn_controls)

	_btn_credits = _make_minimal_button("CREDITS & LICENSES")
	_btn_credits.name = "CreditsButton"
	_btn_credits.pressed.connect(func(): _toggle_credits_modal(true))
	_page_options.add_child(_btn_credits)

	_btn_updates = _make_minimal_button("UPDATES")
	_btn_updates.name = "UpdatesButton"
	_btn_updates.pressed.connect(func(): _toggle_update_modal(true))
	_page_options.add_child(_btn_updates)

	var opt_spacer := Control.new()
	opt_spacer.custom_minimum_size = Vector2(0, 10)
	opt_spacer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_page_options.add_child(opt_spacer)

	_btn_options_back = _make_minimal_button("◀  BACK", COL_ROTS_MUTED)
	_btn_options_back.name = "OptionsBackButton"
	_btn_options_back.pressed.connect(func(): _show_menu_page("root"))
	_page_options.add_child(_btn_options_back)

	var hint_lbl := Label.new()
	hint_lbl.name = "GamepadHintLabel"
	hint_lbl.text = "X / Enter: Confirm   ·   O / Esc: Back"
	hint_lbl.set_anchors_preset(Control.PRESET_BOTTOM_LEFT)
	hint_lbl.offset_left = 58.0
	hint_lbl.offset_top = -56.0
	hint_lbl.offset_right = 560.0
	hint_lbl.offset_bottom = -36.0
	hint_lbl.add_theme_font_override("font", _font_credits)
	hint_lbl.add_theme_font_size_override("font_size", 10)
	hint_lbl.add_theme_color_override("font_color", COL_ROTS_MUTED)
	hint_lbl.add_theme_color_override("font_shadow_color", COL_SHADOW)
	hint_lbl.add_theme_constant_override("shadow_offset_y", 1)
	hint_lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(hint_lbl)

	# Bottom-left discreet version watermark
	_ver_stamp = Label.new()
	_ver_stamp.name = "VersionStamp"
	_ver_stamp.text = "VERSION %s  ·  %d ON FIELD · FIRST TO %d" % [_read_version_string(), GameConfig.trooper_count, GameConfig.trooper_kill_target]
	_ver_stamp.set_anchors_preset(Control.PRESET_BOTTOM_LEFT)
	_ver_stamp.offset_left = 58.0
	_ver_stamp.offset_top = -36.0
	_ver_stamp.offset_right = 560.0
	_ver_stamp.offset_bottom = -14.0
	_ver_stamp.add_theme_font_override("font", _font_credits)
	_ver_stamp.add_theme_font_size_override("font_size", 11)
	_ver_stamp.add_theme_color_override("font_color", COL_ROTS_MUTED)
	_ver_stamp.add_theme_color_override("font_shadow_color", COL_SHADOW)
	_ver_stamp.add_theme_constant_override("shadow_offset_y", 1)
	_ver_stamp.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_ver_stamp)


func _make_page_breadcrumb(txt: String) -> Label:
	var lbl := Label.new()
	lbl.text = txt
	lbl.add_theme_font_override("font", _font_subtitle)
	lbl.add_theme_font_size_override("font_size", 11)
	lbl.add_theme_color_override("font_color", COL_ROTS_SUBTITLE)
	lbl.add_theme_color_override("font_shadow_color", COL_SHADOW)
	lbl.add_theme_constant_override("shadow_offset_y", 1)
	lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	return lbl


func get_menu_page() -> String:
	return _menu_page


func show_menu_page(page: String) -> void:
	_show_menu_page(page)


func _show_menu_page(page: String) -> void:
	_menu_page = page
	if is_instance_valid(_page_root):
		_page_root.visible = (page == "root")
	if is_instance_valid(_page_play_mode):
		_page_play_mode.visible = (page == "play_mode")
	if is_instance_valid(_page_campaign):
		_page_campaign.visible = (page == "campaign")
	if is_instance_valid(_page_choose_side):
		_page_choose_side.visible = (page == "choose_side")
	if is_instance_valid(_page_options):
		_page_options.visible = (page == "options")
	if DisplayServer.get_name() != "headless" and is_inside_tree():
		var active_page: Control = _page_root
		if page == "play_mode":
			active_page = _page_play_mode
		elif page == "campaign":
			active_page = _page_campaign
		elif page == "choose_side":
			active_page = _page_choose_side
		elif page == "options":
			active_page = _page_options
		if is_instance_valid(active_page):
			active_page.modulate.a = 0.0
			var tw := create_tween()
			tw.tween_property(active_page, "modulate:a", 1.0, 0.11).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
	if page == "choose_side":
		if is_instance_valid(_lbl_choose_side_header):
			var mode_lbl := "SINGLEPLAYER" if _selected_play_mode == "single" else ("MULTIPLAYER" if _selected_play_mode == "multi" else "EXPLORE SANDBOX")
			_lbl_choose_side_header.text = "%s  ·  MAP & SIDE" % mode_lbl
		if is_instance_valid(_btn_map_select):
			_btn_map_select.visible = true
		if is_instance_valid(_btn_match_mode):
			_btn_match_mode.visible = (_selected_play_mode != "explore")
		if is_instance_valid(_btn_arena_size):
			_btn_arena_size.visible = (_selected_play_mode != "explore" and GameConfig.match_mode == "skirmish" and GameConfig.active_map_id == "coruscant_temple")
		if is_instance_valid(_btn_trooper_count):
			_btn_trooper_count.visible = (_selected_play_mode != "explore")
		_refresh_trooper_count_ui()
		if is_instance_valid(_btn_map_select):
			_btn_map_select.grab_focus()
	elif page == "campaign":
		_refresh_campaign_page()
		if is_instance_valid(_btn_camp_continue):
			_btn_camp_continue.grab_focus()
	elif page == "play_mode":
		if is_instance_valid(_btn_mode_campaign):
			_btn_mode_campaign.grab_focus()
		elif is_instance_valid(_btn_mode_single):
			_btn_mode_single.grab_focus()
	elif page == "options":
		if is_instance_valid(_btn_settings):
			_btn_settings.grab_focus()
	else:
		if is_instance_valid(_btn_play):
			_btn_play.grab_focus()


func _on_side_chosen(team: String) -> void:
	if _selected_play_mode == "multi":
		_set_preferred_team(team)
		_toggle_mp_modal(true)
	elif _selected_play_mode == "explore":
		GameConfig.game_mode = "explore"
		GameConfig.preferred_team = team
		NetworkManager.start_solo()
		_launch_arena()
	else:
		GameConfig.game_mode = "battle"
		GameConfig.preferred_team = team
		NetworkManager.start_solo()
		_launch_arena()


func _build_multiplayer_modal() -> void:
	_mp_modal = PanelContainer.new()
	_mp_modal.name = "MultiplayerModal"
	_mp_modal.visible = false
	_mp_modal.anchor_left = 0.5
	_mp_modal.anchor_right = 0.5
	_mp_modal.anchor_top = 0.5
	_mp_modal.anchor_bottom = 0.5
	_mp_modal.offset_left = -260.0
	_mp_modal.offset_right = 260.0
	_mp_modal.offset_top = -245.0
	_mp_modal.offset_bottom = 245.0
	_mp_modal.add_theme_stylebox_override("panel", _make_modal_style(COL_MODAL_BG, COL_ROTS_RULE))
	add_child(_mp_modal)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 12)
	_mp_modal.add_child(vbox)

	var head := HBoxContainer.new()
	head.add_theme_constant_override("separation", 16)
	vbox.add_child(head)

	var title := Label.new()
	title.text = "MULTIPLAYER  ·  ENET UDP"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.add_theme_font_override("font", _font_subtitle)
	title.add_theme_font_size_override("font_size", 16)
	title.add_theme_color_override("font_color", COL_ROTS_TITLE)
	head.add_child(title)

	_btn_mp_close = _make_modal_button("CLOSE", COL_ROTS_RULE, 32)
	_btn_mp_close.custom_minimum_size = Vector2(96, 32)
	_btn_mp_close.pressed.connect(func(): _toggle_mp_modal(false))
	head.add_child(_btn_mp_close)

	vbox.add_child(_make_divider())

	var team_row := HBoxContainer.new()
	team_row.add_theme_constant_override("separation", 8)
	vbox.add_child(team_row)

	_btn_team_jedi = _make_modal_button("TEAM: JEDI", COL_ROTS_TITLE, 36)
	_btn_team_jedi.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_btn_team_jedi.pressed.connect(func(): _set_preferred_team("jedi"))
	team_row.add_child(_btn_team_jedi)

	_btn_team_trooper = _make_modal_button("TEAM: 501ST", COL_BLUE_501, 36)
	_btn_team_trooper.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_btn_team_trooper.pressed.connect(func(): _set_preferred_team("trooper"))
	team_row.add_child(_btn_team_trooper)

	var addr_row := HBoxContainer.new()
	addr_row.add_theme_constant_override("separation", 8)
	vbox.add_child(addr_row)

	_ip_input = LineEdit.new()
	_ip_input.text = GameConfig.server_ip
	_ip_input.placeholder_text = "Server IP (127.0.0.1)"
	_ip_input.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_ip_input.custom_minimum_size = Vector2(0, 36)
	_style_line_edit(_ip_input)
	addr_row.add_child(_ip_input)

	_port_input = LineEdit.new()
	_port_input.text = str(GameConfig.server_port)
	_port_input.placeholder_text = "Port"
	_port_input.custom_minimum_size = Vector2(96, 36)
	_style_line_edit(_port_input)
	addr_row.add_child(_port_input)

	var btn_row := HBoxContainer.new()
	btn_row.add_theme_constant_override("separation", 8)
	vbox.add_child(btn_row)

	_btn_host = _make_modal_button("HOST MATCH", COL_ROTS_TITLE, 40)
	_btn_host.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_btn_host.pressed.connect(_on_host_pressed)
	btn_row.add_child(_btn_host)

	_btn_join = _make_modal_button("JOIN MATCH", COL_ROTS_SILVER, 40)
	_btn_join.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_btn_join.pressed.connect(_on_join_pressed)
	btn_row.add_child(_btn_join)

	_status_label = Label.new()
	_status_label.text = "Ready  ·  Host or Join LAN / Online Match"
	_status_label.add_theme_font_override("font", _font_credits)
	_status_label.add_theme_font_size_override("font_size", 12)
	_status_label.add_theme_color_override("font_color", COL_ROTS_MUTED)
	_status_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	vbox.add_child(_status_label)

	_lan_ip_label = Label.new()
	_lan_ip_label.add_theme_font_override("font", _font_credits)
	_lan_ip_label.add_theme_font_size_override("font_size", 11)
	_lan_ip_label.add_theme_color_override("font_color", COL_ROTS_SUBTITLE)
	_lan_ip_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	vbox.add_child(_lan_ip_label)

	vbox.add_child(_make_divider())

	var lan_hdr := Label.new()
	lan_hdr.text = "LAN GAMES (AUTO-DISCOVERY)"
	lan_hdr.add_theme_font_override("font", _font_ui)
	lan_hdr.add_theme_font_size_override("font_size", 11)
	lan_hdr.add_theme_color_override("font_color", COL_ROTS_TITLE)
	vbox.add_child(lan_hdr)

	var lan_scroll := ScrollContainer.new()
	lan_scroll.custom_minimum_size = Vector2(0, 96)
	lan_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	lan_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	vbox.add_child(lan_scroll)

	_lan_list_box = VBoxContainer.new()
	_lan_list_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_lan_list_box.add_theme_constant_override("separation", 4)
	lan_scroll.add_child(_lan_list_box)

	_refresh_lan_ip_label()
	_refresh_lan_servers_list([])
	_refresh_team_toggles()


func _build_controls_modal() -> void:
	_controls_modal = PanelContainer.new()
	_controls_modal.name = "ControlsModal"
	_controls_modal.visible = false
	_controls_modal.set_anchors_preset(Control.PRESET_FULL_RECT)
	_controls_modal.offset_left = 110.0
	_controls_modal.offset_top = 48.0
	_controls_modal.offset_right = -110.0
	_controls_modal.offset_bottom = -48.0
	_controls_modal.add_theme_stylebox_override("panel", _make_modal_style(COL_MODAL_BG, COL_ROTS_RULE))
	add_child(_controls_modal)

	var outer := VBoxContainer.new()
	outer.add_theme_constant_override("separation", 12)
	_controls_modal.add_child(outer)

	var head_row := HBoxContainer.new()
	outer.add_child(head_row)

	var title := Label.new()
	title.text = "CONTROLS & KEYBINDINGS  ·  KB/MOUSE · GAMEPAD · VR"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.add_theme_font_override("font", _font_subtitle)
	title.add_theme_font_size_override("font_size", 17)
	title.add_theme_color_override("font_color", COL_ROTS_TITLE)
	head_row.add_child(title)

	_btn_controls_close = _make_modal_button("CLOSE", COL_ROTS_RULE, 34)
	_btn_controls_close.custom_minimum_size = Vector2(110, 34)
	_btn_controls_close.pressed.connect(func(): _toggle_controls_modal(false))
	head_row.add_child(_btn_controls_close)

	outer.add_child(_make_divider())

	_controls_rebind_panel = ControlsRebindPanel.new()
	_controls_rebind_panel.name = "ControlsRebindPanel"
	_controls_rebind_panel.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_controls_rebind_panel.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	outer.add_child(_controls_rebind_panel)


func _build_credits_modal() -> void:
	_credits_modal = PanelContainer.new()
	_credits_modal.name = "CreditsModal"
	_credits_modal.visible = false
	_credits_modal.anchor_left = 0.5
	_credits_modal.anchor_right = 0.5
	_credits_modal.anchor_top = 0.5
	_credits_modal.anchor_bottom = 0.5
	_credits_modal.offset_left = -350.0
	_credits_modal.offset_right = 350.0
	_credits_modal.offset_top = -270.0
	_credits_modal.offset_bottom = 270.0
	_credits_modal.add_theme_stylebox_override("panel", _make_modal_style(COL_MODAL_BG, COL_ROTS_RULE))
	add_child(_credits_modal)

	var outer := VBoxContainer.new()
	outer.add_theme_constant_override("separation", 12)
	_credits_modal.add_child(outer)

	var head := HBoxContainer.new()
	outer.add_child(head)

	var title := Label.new()
	title.text = "CREDITS & LICENSES"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.add_theme_font_override("font", _font_subtitle)
	title.add_theme_font_size_override("font_size", 17)
	title.add_theme_color_override("font_color", COL_ROTS_TITLE)
	head.add_child(title)

	_btn_credits_close = _make_modal_button("CLOSE", COL_ROTS_RULE, 34)
	_btn_credits_close.custom_minimum_size = Vector2(110, 34)
	_btn_credits_close.pressed.connect(func(): _toggle_credits_modal(false))
	head.add_child(_btn_credits_close)

	outer.add_child(_make_divider())

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	outer.add_child(scroll)

	var list := VBoxContainer.new()
	list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	list.add_theme_constant_override("separation", 12)
	scroll.add_child(list)

	for sec in CREDITS_SECTIONS:
		var sec_box := VBoxContainer.new()
		sec_box.add_theme_constant_override("separation", 5)
		list.add_child(sec_box)

		var sh := Label.new()
		sh.text = str(sec["heading"])
		sh.add_theme_font_override("font", _font_ui)
		sh.add_theme_font_size_override("font_size", 13)
		sh.add_theme_color_override("font_color", COL_ROTS_TITLE)
		sec_box.add_child(sh)

		for item in sec["items"]:
			var row := HBoxContainer.new()
			row.add_theme_constant_override("separation", 12)
			sec_box.add_child(row)

			var l_asset := Label.new()
			l_asset.text = str(item[0])
			l_asset.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			l_asset.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
			l_asset.add_theme_font_override("font", _font_credits)
			l_asset.add_theme_font_size_override("font_size", 12)
			l_asset.add_theme_color_override("font_color", COL_ROTS_SILVER)
			row.add_child(l_asset)

			var l_meta := Label.new()
			l_meta.text = str(item[1])
			l_meta.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
			l_meta.add_theme_font_override("font", _font_credits)
			l_meta.add_theme_font_size_override("font_size", 11)
			l_meta.add_theme_color_override("font_color", COL_ROTS_SUBTITLE)
			row.add_child(l_meta)


func _toggle_credits_modal(show_modal: bool) -> void:
	if _credits_modal == null:
		return
	if show_modal:
		if _mp_modal != null:
			_mp_modal.visible = false
		if _controls_modal != null:
			_controls_modal.visible = false
		if _settings_modal != null:
			_settings_modal.visible = false
		if _update_modal != null:
			_update_modal.visible = false
	_credits_modal.visible = show_modal
	_set_modal_blocker(show_modal)
	if show_modal and is_instance_valid(_btn_credits_close):
		_btn_credits_close.grab_focus()
	elif not show_modal and is_instance_valid(_btn_credits):
		_btn_credits.grab_focus()


func _build_update_modal() -> void:
	_update_modal = PanelContainer.new()
	_update_modal.name = "UpdateModal"
	_update_modal.visible = false
	_update_modal.anchor_left = 0.5
	_update_modal.anchor_right = 0.5
	_update_modal.anchor_top = 0.5
	_update_modal.anchor_bottom = 0.5
	_update_modal.offset_left = -320.0
	_update_modal.offset_right = 320.0
	_update_modal.offset_top = -205.0
	_update_modal.offset_bottom = 205.0
	_update_modal.add_theme_stylebox_override("panel", _make_modal_style(COL_MODAL_BG, COL_ROTS_RULE))
	add_child(_update_modal)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 10)
	_update_modal.add_child(vbox)

	var head := HBoxContainer.new()
	head.add_theme_constant_override("separation", 16)
	vbox.add_child(head)

	var title := Label.new()
	title.text = "SOFTWARE UPDATE  ·  GITHUB RELEASES"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.add_theme_font_override("font", _font_subtitle)
	title.add_theme_font_size_override("font_size", 15)
	title.add_theme_color_override("font_color", COL_ROTS_TITLE)
	head.add_child(title)

	_btn_upd_close = _make_modal_button("CLOSE", COL_ROTS_RULE, 32)
	_btn_upd_close.custom_minimum_size = Vector2(96, 32)
	_btn_upd_close.pressed.connect(func(): _toggle_update_modal(false))
	head.add_child(_btn_upd_close)

	vbox.add_child(_make_divider())

	_upd_ver_lbl = Label.new()
	_upd_ver_lbl.add_theme_font_override("font", _font_ui)
	_upd_ver_lbl.add_theme_font_size_override("font_size", 13)
	_upd_ver_lbl.add_theme_color_override("font_color", COL_ROTS_SILVER)
	vbox.add_child(_upd_ver_lbl)

	_upd_status_lbl = Label.new()
	_upd_status_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_upd_status_lbl.add_theme_font_override("font", _font_credits)
	_upd_status_lbl.add_theme_font_size_override("font_size", 12)
	_upd_status_lbl.add_theme_color_override("font_color", COL_ROTS_SUBTITLE)
	vbox.add_child(_upd_status_lbl)

	_upd_progress = ProgressBar.new()
	_upd_progress.min_value = 0.0
	_upd_progress.max_value = 100.0
	_upd_progress.value = 0.0
	_upd_progress.show_percentage = true
	_upd_progress.custom_minimum_size = Vector2(0, 18)
	_upd_progress.visible = false
	var pb_bg := StyleBoxFlat.new()
	pb_bg.bg_color = Color(0.03, 0.032, 0.044, 0.96)
	pb_bg.border_color = Color(COL_ROTS_RULE.r, COL_ROTS_RULE.g, COL_ROTS_RULE.b, 0.45)
	pb_bg.border_width_left = 1
	pb_bg.border_width_top = 1
	pb_bg.border_width_right = 1
	pb_bg.border_width_bottom = 1
	var pb_fill := StyleBoxFlat.new()
	pb_fill.bg_color = COL_ROTS_RULE
	_upd_progress.add_theme_stylebox_override("background", pb_bg)
	_upd_progress.add_theme_stylebox_override("fill", pb_fill)
	_upd_progress.add_theme_color_override("font_color", COL_ROTS_SILVER)
	_upd_progress.add_theme_font_size_override("font_size", 11)
	vbox.add_child(_upd_progress)

	var notes_box := PanelContainer.new()
	notes_box.size_flags_vertical = Control.SIZE_EXPAND_FILL
	notes_box.add_theme_stylebox_override("panel", _make_modal_btn_style(Color(0.018, 0.020, 0.028, 0.90), Color(COL_ROTS_RULE.r, COL_ROTS_RULE.g, COL_ROTS_RULE.b, 0.28), 1))
	vbox.add_child(notes_box)

	var notes_scroll := ScrollContainer.new()
	notes_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	notes_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	notes_box.add_child(notes_scroll)

	_upd_notes_lbl = Label.new()
	_upd_notes_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_upd_notes_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_upd_notes_lbl.add_theme_font_override("font", _font_credits)
	_upd_notes_lbl.add_theme_font_size_override("font_size", 12)
	_upd_notes_lbl.add_theme_color_override("font_color", COL_ROTS_SILVER)
	notes_scroll.add_child(_upd_notes_lbl)

	var action_row := HBoxContainer.new()
	action_row.add_theme_constant_override("separation", 8)
	vbox.add_child(action_row)

	_btn_upd_check = _make_modal_button("CHECK NOW", COL_ROTS_SILVER, 38)
	_btn_upd_check.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_btn_upd_check.pressed.connect(func(): UpdateManager.check_for_updates(true))
	action_row.add_child(_btn_upd_check)

	_btn_upd_install = _make_modal_button("DOWNLOAD & INSTALL", COL_ROTS_TITLE, 38)
	_btn_upd_install.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_btn_upd_install.pressed.connect(_on_update_install_pressed)
	action_row.add_child(_btn_upd_install)

	_btn_upd_open = _make_modal_button("GITHUB RELEASES", COL_BLUE_501, 38)
	_btn_upd_open.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_btn_upd_open.pressed.connect(func(): UpdateManager.open_releases_page())
	action_row.add_child(_btn_upd_open)


func _populate_controls_section(parent: VBoxContainer, heading: String, accent: Color, rows: Array) -> void:
	var h := Label.new()
	h.text = heading
	h.add_theme_font_override("font", _font_ui)
	h.add_theme_font_size_override("font_size", 13)
	h.add_theme_color_override("font_color", accent)
	parent.add_child(h)

	for row in rows:
		var line := HBoxContainer.new()
		line.add_theme_constant_override("separation", 8)
		parent.add_child(line)

		var l_act := Label.new()
		l_act.text = str(row[0])
		l_act.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		l_act.add_theme_font_size_override("font_size", 12)
		l_act.add_theme_color_override("font_color", COL_ROTS_SILVER)
		line.add_child(l_act)

		var l_ds4 := Label.new()
		l_ds4.text = str(row[1])
		l_ds4.custom_minimum_size = Vector2(140, 0)
		l_ds4.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
		l_ds4.add_theme_font_size_override("font_size", 12)
		l_ds4.add_theme_color_override("font_color", COL_ROTS_TITLE)
		line.add_child(l_ds4)

		var l_kb := Label.new()
		l_kb.text = str(row[2])
		l_kb.custom_minimum_size = Vector2(120, 0)
		l_kb.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
		l_kb.add_theme_font_size_override("font_size", 12)
		l_kb.add_theme_color_override("font_color", COL_ROTS_SUBTITLE)
		line.add_child(l_kb)


# ------------------------------------------------------------------------------
# Button Actions & Navigation
# ------------------------------------------------------------------------------

func _on_play_jedi_pressed() -> void:
	GameConfig.game_mode = "battle"
	GameConfig.preferred_team = "jedi"
	NetworkManager.start_solo()
	_launch_arena()


func _on_play_trooper_pressed() -> void:
	GameConfig.game_mode = "battle"
	GameConfig.preferred_team = "trooper"
	NetworkManager.start_solo()
	_launch_arena()


func _refresh_campaign_page() -> void:
	var prog: Dictionary = CampaignManager.load_progress(true)
	var hi: int = clampi(int(prog.get("highest_unlocked_level", 1)), 1, CampaignManager.get_level_count())
	var completed: bool = bool(prog.get("completed_campaign", false))
	if is_instance_valid(_btn_camp_continue):
		if completed:
			_btn_camp_continue.text = "REPLAY FINALE  ·  CHAPTER V"
		elif hi > 1:
			_btn_camp_continue.text = "CONTINUE  ·  CHAPTER %d" % hi
		else:
			_btn_camp_continue.text = "START CAMPAIGN  ·  CHAPTER I"
	if is_instance_valid(_btn_camp_new):
		_btn_camp_new.visible = (hi > 1 or completed)
	for i in _btn_camp_chapters.size():
		var btn := _btn_camp_chapters[i]
		if not is_instance_valid(btn):
			continue
		var idx := i + 1
		var info := CampaignManager.get_level_info(idx)
		var unlocked := idx <= hi
		btn.disabled = not unlocked
		btn.text = str(info.get("title", "CHAPTER %d" % idx)) if unlocked else ("[LOCKED]  %s" % str(info.get("title", "CHAPTER %d" % idx)))
		btn.modulate.a = 1.0 if unlocked else 0.48


func _on_launch_campaign_level(level_idx: int, reset_first: bool = false) -> void:
	if SceneTransition.is_transitioning():
		return
	AudioManager.play_2d("flashlight_click", -8.0)
	if reset_first:
		CampaignManager.reset_progress()
	NetworkManager.start_solo()
	CampaignManager.transition_to_level(get_tree(), level_idx)


func _on_dojo_pressed() -> void:
	if SceneTransition.is_transitioning():
		return
	AudioManager.play_2d("flashlight_click", -8.0)
	GameConfig.game_mode = "dojo"
	GameConfig.preferred_team = "jedi"
	NetworkManager.start_solo()
	var meta: Dictionary = SceneTransition.get_dojo_transition_meta() if SceneTransition.has_method("get_dojo_transition_meta") else {
		"title": "JEDI TEMPLE — LIGHTSABER DOJO",
		"subtitle": "Entering the Lightsaber Training Sanctuary...",
		"preloads": PackedStringArray(),
	}
	SceneTransition.transition_to_scene(
		DOJO_ARENA_SCENE,
		str(meta.get("title", "LIGHTSABER DOJO")),
		str(meta.get("subtitle", "Entering the Lightsaber Training Sanctuary...")),
		meta.get("preloads", PackedStringArray()) as PackedStringArray
	)


func _on_customize_pressed() -> void:
	if SceneTransition.is_transitioning():
		return
	AudioManager.play_2d("flashlight_click", -8.0)
	SceneTransition.transition_to_scene(
		CUSTOMIZER_SCENE,
		"CHARACTER ARCHIVES",
		"Loading 3D Jedi & 501st Armory...",
		SceneTransition.get_customizer_preload_paths(false)
	)


func _on_host_pressed() -> void:
	GameConfig.game_mode = "battle"
	var port := _parse_port()
	GameConfig.server_port = port
	var err := NetworkManager.host_match(port)
	if err == OK:
		_launch_arena()


func _on_join_pressed() -> void:
	if _join_connecting:
		_cancel_join("Join cancelled.")
		return
	var ip := _ip_input.text.strip_edges()
	if ip.is_empty():
		ip = "127.0.0.1"
	var raw_port := _port_input.text.strip_edges()
	var parsed_port := int(raw_port)
	if raw_port.is_empty() or parsed_port < 1024 or parsed_port > 65535:
		if is_instance_valid(_status_label):
			_status_label.text = "Invalid port — enter 1024..65535."
		return
	GameConfig.game_mode = "battle"
	GameConfig.server_ip = ip
	GameConfig.server_port = parsed_port
	GameConfig.save_profile()
	_join_connecting = true
	_join_timeout_t = 10.0
	if is_instance_valid(_btn_join):
		_btn_join.text = "CANCEL JOIN"
	if is_instance_valid(_btn_host):
		_btn_host.disabled = true
	if is_instance_valid(_status_label):
		_status_label.text = "Connecting to %s:%d..." % [ip, parsed_port]
	NetworkManager.join_match(ip, parsed_port)


func _cancel_join(msg: String) -> void:
	_join_connecting = false
	_join_timeout_t = 0.0
	NetworkManager.close_session()
	if is_instance_valid(_btn_join):
		_btn_join.text = "JOIN MATCH"
	if is_instance_valid(_btn_host):
		_btn_host.disabled = false
	if is_instance_valid(_status_label):
		_status_label.text = msg


func _on_connected_to_server() -> void:
	_join_connecting = false
	NetworkManager.stop_lan_discovery()
	_launch_arena()


func _on_connection_failed() -> void:
	_join_connecting = false
	_join_timeout_t = 0.0
	if is_instance_valid(_btn_join):
		_btn_join.text = "JOIN MATCH"
	if is_instance_valid(_btn_host):
		_btn_host.disabled = false
	if is_instance_valid(_status_label):
		_status_label.text = NetworkManager.last_disconnect_reason if not NetworkManager.last_disconnect_reason.is_empty() else "Connection failed."


func _refresh_lan_ip_label() -> void:
	if not is_instance_valid(_lan_ip_label):
		return
	var ips := NetworkManager.get_local_ipv4_addresses()
	var port_txt := _port_input.text.strip_edges() if is_instance_valid(_port_input) else "7777"
	if port_txt.is_empty():
		port_txt = "7777"
	_lan_ip_label.text = "Your LAN IP: %s  ·  UDP Port %s" % [", ".join(ips), port_txt]


func _refresh_lan_servers_list(servers: Array) -> void:
	if not is_instance_valid(_lan_list_box):
		return
	for c in _lan_list_box.get_children():
		c.queue_free()
	if servers.is_empty():
		var empty_lbl := Label.new()
		empty_lbl.text = "Scanning local network (UDP %d)..." % NetworkManager.LAN_DISCOVERY_PORT
		empty_lbl.add_theme_font_override("font", _font_credits)
		empty_lbl.add_theme_font_size_override("font_size", 11)
		empty_lbl.add_theme_color_override("font_color", COL_ROTS_MUTED)
		_lan_list_box.add_child(empty_lbl)
		return
	for s in servers:
		if not (s is Dictionary):
			continue
		var sip := str(s.get("ip", "127.0.0.1"))
		var sport := int(s.get("port", 7777))
		var hname := str(s.get("host_name", sip))
		var players := int(s.get("players", 1))
		var troopers := int(s.get("troopers", GameConfig.DEFAULT_TROOPER_COUNT))
		var srv_map := str(s.get("map_id", "coruscant_temple"))
		var map_short := "VENATOR" if srv_map == "venator_hangar" else "TEMPLE"
		var btn := _make_modal_button("JOIN  %s  [%s]  (%s:%d  ·  %dp  ·  %dT)" % [hname, map_short, sip, sport, players, troopers], COL_BLUE_501, 30)
		btn.pressed.connect(func():
			if MapRegistry.has_map(srv_map):
				GameConfig.active_map_id = srv_map
			if is_instance_valid(_ip_input):
				_ip_input.text = sip
			if is_instance_valid(_port_input):
				_port_input.text = str(sport)
			_on_join_pressed()
		)
		_lan_list_box.add_child(btn)


func _on_connection_status_changed(status_text: String) -> void:
	if is_instance_valid(_status_label):
		_status_label.text = status_text


func _on_quit_pressed() -> void:
	NetworkManager.close_session()
	get_tree().quit()


func _set_modal_blocker(active: bool) -> void:
	if is_instance_valid(_modal_blocker):
		_modal_blocker.visible = active


func _toggle_mp_modal(show_modal: bool) -> void:
	if _mp_modal == null:
		return
	if show_modal:
		if _controls_modal != null:
			_controls_modal.visible = false
		if _update_modal != null:
			_update_modal.visible = false
		if _settings_modal != null:
			_settings_modal.visible = false
		if _credits_modal != null:
			_credits_modal.visible = false
		_refresh_lan_ip_label()
		if not NetworkManager.last_disconnect_reason.is_empty() and is_instance_valid(_status_label):
			_status_label.text = NetworkManager.last_disconnect_reason
		NetworkManager.start_lan_discovery()
		_refresh_lan_servers_list(NetworkManager.get_discovered_lan_servers())
	else:
		NetworkManager.stop_lan_discovery()
		if _join_connecting:
			_cancel_join("Join cancelled.")
	_mp_modal.visible = show_modal
	_set_modal_blocker(show_modal)
	if show_modal and is_instance_valid(_btn_host):
		_btn_host.grab_focus()
	elif not show_modal and is_instance_valid(_btn_side_jedi):
		_btn_side_jedi.grab_focus()


func _toggle_settings_modal(show_modal: bool) -> void:
	if _settings_modal == null:
		return
	if show_modal:
		if _mp_modal != null:
			_mp_modal.visible = false
		if _controls_modal != null:
			_controls_modal.visible = false
		if _update_modal != null:
			_update_modal.visible = false
		if _credits_modal != null:
			_credits_modal.visible = false
		_refresh_settings_ui()
	else:
		GameConfig.save_settings()
	_settings_modal.visible = show_modal
	_set_modal_blocker(show_modal)
	if show_modal and is_instance_valid(_set_opt_diff):
		_set_opt_diff.grab_focus()
	elif show_modal and is_instance_valid(_btn_settings_close):
		_btn_settings_close.grab_focus()
	elif not show_modal and is_instance_valid(_btn_settings):
		_btn_settings.grab_focus()


func _toggle_controls_modal(show_modal: bool) -> void:
	if _controls_modal == null:
		return
	if show_modal:
		if _mp_modal != null:
			_mp_modal.visible = false
		if _update_modal != null:
			_update_modal.visible = false
		if _settings_modal != null:
			_settings_modal.visible = false
		if _credits_modal != null:
			_credits_modal.visible = false
	_controls_modal.visible = show_modal
	if show_modal and is_instance_valid(_controls_rebind_panel):
		_controls_rebind_panel.refresh()
	elif not show_modal and is_instance_valid(_controls_rebind_panel):
		_controls_rebind_panel.cancel_capture()
	_set_modal_blocker(show_modal)
	if show_modal and is_instance_valid(_btn_controls_close):
		_btn_controls_close.grab_focus()
	elif not show_modal and is_instance_valid(_btn_controls):
		_btn_controls.grab_focus()


## Public helper (also used by capture_views.gd) to open the Update modal.
func open_update_modal() -> void:
	_toggle_update_modal(true)


func _toggle_update_modal(show_modal: bool) -> void:
	if _update_modal == null:
		return
	if show_modal:
		if _mp_modal != null:
			_mp_modal.visible = false
		if _controls_modal != null:
			_controls_modal.visible = false
		if _settings_modal != null:
			_settings_modal.visible = false
		if _credits_modal != null:
			_credits_modal.visible = false
		_refresh_update_ui()
	_update_modal.visible = show_modal
	_set_modal_blocker(show_modal)
	if show_modal and is_instance_valid(_btn_upd_check):
		_btn_upd_check.grab_focus()
	elif not show_modal and is_instance_valid(_btn_updates):
		_btn_updates.grab_focus()


func _build_settings_modal() -> void:
	_settings_modal = PanelContainer.new()
	_settings_modal.name = "SettingsModal"
	_settings_modal.visible = false
	_settings_modal.anchor_left = 0.5
	_settings_modal.anchor_right = 0.5
	_settings_modal.anchor_top = 0.5
	_settings_modal.anchor_bottom = 0.5
	_settings_modal.offset_left = -310.0
	_settings_modal.offset_right = 310.0
	_settings_modal.offset_top = -270.0
	_settings_modal.offset_bottom = 270.0
	_settings_modal.add_theme_stylebox_override("panel", _make_modal_style(COL_MODAL_BG, COL_ROTS_RULE))
	add_child(_settings_modal)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 10)
	_settings_modal.add_child(vbox)
	var head := HBoxContainer.new()
	vbox.add_child(head)
	var title := Label.new()
	title.text = "SETTINGS"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.add_theme_font_override("font", _font_subtitle)
	title.add_theme_font_size_override("font_size", 16)
	title.add_theme_color_override("font_color", COL_ROTS_TITLE)
	head.add_child(title)
	_btn_settings_close = _make_modal_button("CLOSE", COL_ROTS_RULE, 32)
	_btn_settings_close.custom_minimum_size = Vector2(96, 32)
	_btn_settings_close.pressed.connect(func(): _toggle_settings_modal(false))
	head.add_child(_btn_settings_close)
	vbox.add_child(_make_divider())

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vbox.add_child(scroll)
	var list := VBoxContainer.new()
	list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	list.add_theme_constant_override("separation", 8)
	scroll.add_child(list)

	_set_opt_diff = _add_opt_row(list, "AI Difficulty", GameConfig.DIFFICULTY_NAMES, func(idx: int):
		GameConfig.difficulty = idx; GameConfig.apply_settings(); GameConfig.save_settings())
	var trooper_row := _add_sld_value_row(list, "501st Troopers", float(GameConfig.MIN_TROOPER_COUNT), float(GameConfig.MAX_TROOPER_COUNT), 2.0, func(v: float):
		GameConfig.trooper_count = int(roundf(v))
		if is_instance_valid(_set_lbl_troopers):
			_set_lbl_troopers.text = "%d" % GameConfig.trooper_count
		GameConfig.apply_settings()
		GameConfig.save_settings())
	_set_sld_troopers = trooper_row["slider"] as HSlider
	_set_lbl_troopers = trooper_row["label"] as Label
	_set_opt_qual = _add_opt_row(list, "Graphics Preset", GameConfig.QUALITY_PRESETS, func(idx: int):
		GameConfig.quality_preset = GameConfig.QUALITY_PRESETS[idx]; GameConfig.apply_settings(); GameConfig.save_settings())
	_set_opt_win = _add_opt_row(list, "Window Mode", ["Windowed", "Borderless", "Fullscreen"], func(idx: int):
		GameConfig.window_mode = GameConfig.WINDOW_MODES[idx]; GameConfig.apply_settings(); GameConfig.save_settings())
	_set_sld_master = _add_sld_row(list, "Master Volume", 0.0, 1.0, 0.05, func(v: float):
		GameConfig.master_volume = v; GameConfig.apply_settings())
	_set_sld_music = _add_sld_row(list, "Music Volume", 0.0, 1.0, 0.05, func(v: float):
		GameConfig.music_volume = v; GameConfig.apply_settings())
	_set_sld_sfx = _add_sld_row(list, "SFX Volume", 0.0, 1.0, 0.05, func(v: float):
		GameConfig.sfx_volume = v; GameConfig.apply_settings())
	_set_sld_mouse = _add_sld_row(list, "Mouse Sensitivity", GameConfig.MOUSE_SENS_RANGE.x, GameConfig.MOUSE_SENS_RANGE.y, 0.0002, func(v: float):
		GameConfig.mouse_sensitivity = v; GameConfig.apply_settings())
	_set_sld_stick = _add_sld_row(list, "Stick Sensitivity", GameConfig.STICK_SENS_RANGE.x, GameConfig.STICK_SENS_RANGE.y, 0.1, func(v: float):
		GameConfig.stick_sensitivity = v; GameConfig.apply_settings())
	_set_sld_fov = _add_sld_row(list, "Camera FOV", GameConfig.FOV_RANGE.x, GameConfig.FOV_RANGE.y, 1.0, func(v: float):
		GameConfig.camera_fov = v; GameConfig.apply_settings())
	_set_sld_scale = _add_sld_row(list, "UI Scale", GameConfig.UI_SCALE_RANGE.x, GameConfig.UI_SCALE_RANGE.y, 0.05, func(v: float):
		GameConfig.ui_scale = v; GameConfig.apply_settings())

	_set_chk_invert = CheckButton.new()
	_set_chk_invert.text = "Invert Y Axis"
	_set_chk_invert.toggled.connect(func(on: bool): GameConfig.invert_y = on; GameConfig.apply_settings(); GameConfig.save_settings())
	list.add_child(_set_chk_invert)
	_set_chk_vsync = CheckButton.new()
	_set_chk_vsync.text = "VSync"
	_set_chk_vsync.toggled.connect(func(on: bool): GameConfig.vsync_enabled = on; GameConfig.apply_settings(); GameConfig.save_settings())
	list.add_child(_set_chk_vsync)

	_set_chk_trooper_fpv = CheckButton.new()
	_set_chk_trooper_fpv.text = "Trooper First-Person Mode (V / D-Pad Down)"
	_set_chk_trooper_fpv.toggled.connect(func(on: bool): GameConfig.trooper_first_person = on; GameConfig.apply_settings(); GameConfig.save_settings())
	list.add_child(_set_chk_trooper_fpv)

	_set_chk_dismember = CheckButton.new()
	_set_chk_dismember.text = "Lightsaber Dismemberment (Exact Slash Plane)"
	_set_chk_dismember.toggled.connect(func(on: bool): GameConfig.dismemberment_enabled = on; GameConfig.apply_settings(); GameConfig.save_settings())
	list.add_child(_set_chk_dismember)

	_set_chk_adaptive_music = CheckButton.new()
	_set_chk_adaptive_music.text = "Adaptive Synth Score (Off = Beethoven Symphony No. 7)"
	_set_chk_adaptive_music.toggled.connect(func(on: bool): GameConfig.adaptive_music_enabled = on; GameConfig.apply_settings(); GameConfig.save_settings())
	list.add_child(_set_chk_adaptive_music)

	_set_chk_vr_hand_col = CheckButton.new()
	_set_chk_vr_hand_col.text = "VR Physical Hand Wall & Object Collision"
	_set_chk_vr_hand_col.toggled.connect(func(on: bool): GameConfig.vr_hand_collision_enabled = on; GameConfig.apply_settings(); GameConfig.save_settings())
	list.add_child(_set_chk_vr_hand_col)

	list.add_child(_make_divider())
	var acc_hdr := Label.new()
	acc_hdr.text = "ACCESSIBILITY & VR COMFORT"
	acc_hdr.add_theme_font_size_override("font_size", 12)
	acc_hdr.add_theme_color_override("font_color", COL_ROTS_TITLE)
	list.add_child(acc_hdr)

	_set_chk_left_handed = CheckButton.new()
	_set_chk_left_handed.name = "LeftHandedModeToggle"
	_set_chk_left_handed.text = "Left-Handed Mode (Jedi, Trooper FPV, Camera & VR)"
	_set_chk_left_handed.toggled.connect(func(on: bool):
		GameConfig.set_left_handed_mode(on)
		GameConfig.apply_settings()
		GameConfig.save_settings()
		GameConfig.save_profile())
	list.add_child(_set_chk_left_handed)

	_set_chk_vr_swap_sticks = CheckButton.new()
	_set_chk_vr_swap_sticks.name = "VRSwapSticksToggle"
	_set_chk_vr_swap_sticks.text = "VR Swap Thumbsticks (Right = Move, Left = Turn)"
	_set_chk_vr_swap_sticks.toggled.connect(func(on: bool):
		GameConfig.set_vr_swap_sticks(on)
		GameConfig.apply_settings()
		GameConfig.save_settings()
		GameConfig.save_profile())
	list.add_child(_set_chk_vr_swap_sticks)

	_set_opt_vr_loco = _add_opt_row(list, "VR Movement Mode", ["Smooth Stick", "Teleport Arc", "Hybrid (Stick + Teleport)"], func(idx: int):
		GameConfig.vr_locomotion_mode = GameConfig.VR_LOCOMOTION_MODES[clampi(idx, 0, GameConfig.VR_LOCOMOTION_MODES.size() - 1)]
		GameConfig.apply_settings(); GameConfig.save_settings(); GameConfig.save_profile())
	_set_opt_vr_vig = _add_opt_row(list, "VR Comfort Vignette", ["Off", "Low", "Medium", "Strong"], func(idx: int):
		GameConfig.set_vr_vignette_strength(GameConfig.VR_VIGNETTE_LEVELS[clampi(idx, 0, GameConfig.VR_VIGNETTE_LEVELS.size() - 1)])
		GameConfig.apply_settings(); GameConfig.save_settings(); GameConfig.save_profile())

	_set_chk_vr_seated = CheckButton.new()
	_set_chk_vr_seated.text = "VR Seated Mode (+0.38m Eye Height)"
	_set_chk_vr_seated.toggled.connect(func(on: bool): GameConfig.vr_seated_mode = on; GameConfig.apply_settings(); GameConfig.save_settings(); GameConfig.save_profile())
	list.add_child(_set_chk_vr_seated)

	_set_chk_reduced_shake = CheckButton.new()
	_set_chk_reduced_shake.text = "Reduced Camera Shake & Head-Bob"
	_set_chk_reduced_shake.toggled.connect(func(on: bool): GameConfig.reduced_camera_shake = on; GameConfig.apply_settings(); GameConfig.save_settings())
	list.add_child(_set_chk_reduced_shake)

	_set_chk_auto_sprint = CheckButton.new()
	_set_chk_auto_sprint.text = "Auto-Sprint (No L3 / Shift Press)"
	_set_chk_auto_sprint.toggled.connect(func(on: bool): GameConfig.auto_sprint_enabled = on; GameConfig.apply_settings(); GameConfig.save_settings())
	list.add_child(_set_chk_auto_sprint)

	var btn_reset := _make_modal_button("RESET DEFAULTS", COL_ROTS_RULE, 36)
	btn_reset.pressed.connect(func():
		GameConfig.reset_settings_to_defaults(); GameConfig.apply_settings(); GameConfig.save_settings(); _refresh_settings_ui())
	vbox.add_child(btn_reset)


func _add_opt_row(parent: VBoxContainer, txt: String, items: Array, cb: Callable) -> OptionButton:
	var row := HBoxContainer.new()
	var lbl := Label.new()
	lbl.text = txt
	lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	lbl.add_theme_font_size_override("font_size", 13)
	lbl.add_theme_color_override("font_color", COL_ROTS_SILVER)
	row.add_child(lbl)
	var opt := OptionButton.new()
	opt.custom_minimum_size = Vector2(180, 32)
	for it in items:
		opt.add_item(str(it))
	opt.item_selected.connect(cb)
	row.add_child(opt)
	parent.add_child(row)
	return opt


func _add_sld_row(parent: VBoxContainer, txt: String, lo: float, hi: float, step: float, cb: Callable) -> HSlider:
	var row := HBoxContainer.new()
	var lbl := Label.new()
	lbl.text = txt
	lbl.custom_minimum_size = Vector2(170, 0)
	lbl.add_theme_font_size_override("font_size", 13)
	lbl.add_theme_color_override("font_color", COL_ROTS_SILVER)
	row.add_child(lbl)
	var sld := HSlider.new()
	sld.min_value = lo
	sld.max_value = hi
	sld.step = step
	sld.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sld.value_changed.connect(cb)
	row.add_child(sld)
	parent.add_child(row)
	return sld


func _add_sld_value_row(parent: VBoxContainer, txt: String, lo: float, hi: float, step: float, cb: Callable) -> Dictionary:
	var row := HBoxContainer.new()
	var lbl := Label.new()
	lbl.text = txt
	lbl.custom_minimum_size = Vector2(170, 0)
	lbl.add_theme_font_size_override("font_size", 13)
	lbl.add_theme_color_override("font_color", COL_ROTS_SILVER)
	row.add_child(lbl)
	var sld := HSlider.new()
	sld.min_value = lo
	sld.max_value = hi
	sld.step = step
	sld.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sld.value_changed.connect(cb)
	row.add_child(sld)
	var val_lbl := Label.new()
	val_lbl.custom_minimum_size = Vector2(42, 0)
	val_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	val_lbl.add_theme_font_size_override("font_size", 13)
	val_lbl.add_theme_color_override("font_color", COL_ROTS_TITLE)
	row.add_child(val_lbl)
	parent.add_child(row)
	return {"slider": sld, "label": val_lbl}


func _cycle_trooper_count_preset() -> void:
	var cur := GameConfig.trooper_count
	var next_val: int = TROOPER_COUNT_PRESETS[0]
	for p in TROOPER_COUNT_PRESETS:
		if int(p) > cur:
			next_val = int(p)
			break
	GameConfig.trooper_count = next_val
	GameConfig.apply_settings()
	GameConfig.save_settings()
	AudioManager.play_2d("flashlight_click", -12.0)


func _on_trooper_count_gui_input(event: InputEvent) -> void:
	if event.is_action_pressed("ui_left"):
		GameConfig.trooper_count = clampi(GameConfig.trooper_count - 2, GameConfig.MIN_TROOPER_COUNT, GameConfig.MAX_TROOPER_COUNT)
		GameConfig.apply_settings()
		GameConfig.save_settings()
		_btn_trooper_count.accept_event()
	elif event.is_action_pressed("ui_right"):
		GameConfig.trooper_count = clampi(GameConfig.trooper_count + 2, GameConfig.MIN_TROOPER_COUNT, GameConfig.MAX_TROOPER_COUNT)
		GameConfig.apply_settings()
		GameConfig.save_settings()
		_btn_trooper_count.accept_event()


func _cycle_active_map(step: int = 1) -> void:
	var playable := MapRegistry.get_playable_maps()
	if playable.is_empty():
		return
	var cur_idx := 0
	for i in playable.size():
		if str((playable[i] as Dictionary).get("id", "")) == GameConfig.active_map_id:
			cur_idx = i
			break
	var next_idx := posmod(cur_idx + step, playable.size())
	GameConfig.active_map_id = str((playable[next_idx] as Dictionary).get("id", "coruscant_temple"))
	AudioManager.play_2d("flashlight_click", -12.0)
	_refresh_trooper_count_ui()


func _on_map_select_gui_input(event: InputEvent) -> void:
	if event.is_action_pressed("ui_left"):
		_cycle_active_map(-1)
		_btn_map_select.accept_event()
	elif event.is_action_pressed("ui_right"):
		_cycle_active_map(1)
		_btn_map_select.accept_event()


func _toggle_match_mode() -> void:
	GameConfig.match_mode = "knightfall" if GameConfig.match_mode == "skirmish" else "skirmish"
	_refresh_trooper_count_ui()


func _toggle_arena_size() -> void:
	GameConfig.temple_arena_size = "compact" if GameConfig.temple_arena_size == "full" else "full"
	_refresh_trooper_count_ui()


func _refresh_trooper_count_ui() -> void:
	var active_map := MapRegistry.get_map(GameConfig.active_map_id)
	var is_venator := GameConfig.active_map_id == "venator_hangar"
	if is_instance_valid(_btn_map_select):
		var map_lbl := str(active_map.get("name", "Coruscant — Jedi Temple")).to_upper()
		_btn_map_select.text = "MAP:  %s   ◀ ▶" % map_lbl
	if is_instance_valid(_btn_side_trooper):
		_btn_side_trooper.text = "CLONE TROOPER (VENATOR GARRISON)" if is_venator else "501ST CLONE TROOPER"
	if is_instance_valid(_btn_match_mode):
		var siege_title := str(active_map.get("siege_name", "OPERATION KNIGHTFALL")).to_upper()
		var mode_txt := "%s (3-PHASE SIEGE)" % siege_title if GameConfig.match_mode == "knightfall" else "SKIRMISH (DEATHMATCH)"
		_btn_match_mode.text = "MODE:  %s   ◀ ▶" % mode_txt
	if is_instance_valid(_btn_arena_size):
		_btn_arena_size.visible = (_selected_play_mode != "explore" and GameConfig.match_mode == "skirmish" and not is_venator)
		var size_txt := "GRAND HALL SKIRMISH (COMPACT)" if GameConfig.temple_arena_size == "compact" else "FULL JEDI TEMPLE (9 ZONES)"
		_btn_arena_size.text = "ARENA:  %s   ◀ ▶" % size_txt
	if is_instance_valid(_btn_trooper_count):
		_btn_trooper_count.text = "501ST TROOPERS:  %d   ◀ ▶" % GameConfig.trooper_count
	if is_instance_valid(_set_sld_troopers):
		_set_sld_troopers.set_value_no_signal(float(GameConfig.trooper_count))
	if is_instance_valid(_set_lbl_troopers):
		_set_lbl_troopers.text = "%d" % GameConfig.trooper_count
	if is_instance_valid(_ver_stamp):
		var rel: Dictionary = UpdateManager.latest_release
		var has_update := (UpdateManager.state == UpdateManager.State.UPDATE_AVAILABLE) or bool(rel.get("is_newer", false))
		var post_status := str(UpdateManager.last_update_result.get("status", ""))
		if not has_update and post_status != "ok":
			_ver_stamp.text = "VERSION %s  ·  %d ON FIELD · FIRST TO %d" % [UpdateManager.get_local_version(), GameConfig.trooper_count, GameConfig.trooper_kill_target]


func _refresh_settings_ui() -> void:
	if is_instance_valid(_set_opt_diff):
		_set_opt_diff.selected = clampi(GameConfig.difficulty, 0, GameConfig.DIFFICULTY_NAMES.size() - 1)
	if is_instance_valid(_set_sld_troopers):
		_set_sld_troopers.set_value_no_signal(float(GameConfig.trooper_count))
	if is_instance_valid(_set_lbl_troopers):
		_set_lbl_troopers.text = "%d" % GameConfig.trooper_count
	if is_instance_valid(_set_opt_qual):
		var qi := GameConfig.QUALITY_PRESETS.find(GameConfig.quality_preset)
		_set_opt_qual.selected = qi if qi >= 0 else 0
	if is_instance_valid(_set_opt_win):
		var wi := GameConfig.WINDOW_MODES.find(GameConfig.window_mode)
		_set_opt_win.selected = wi if wi >= 0 else 0
	if is_instance_valid(_set_sld_master):
		_set_sld_master.set_value_no_signal(GameConfig.master_volume)
	if is_instance_valid(_set_sld_music):
		_set_sld_music.set_value_no_signal(GameConfig.music_volume)
	if is_instance_valid(_set_sld_sfx):
		_set_sld_sfx.set_value_no_signal(GameConfig.sfx_volume)
	if is_instance_valid(_set_sld_mouse):
		_set_sld_mouse.set_value_no_signal(GameConfig.mouse_sensitivity)
	if is_instance_valid(_set_sld_stick):
		_set_sld_stick.set_value_no_signal(GameConfig.stick_sensitivity)
	if is_instance_valid(_set_sld_fov):
		_set_sld_fov.set_value_no_signal(GameConfig.camera_fov)
	if is_instance_valid(_set_sld_scale):
		_set_sld_scale.set_value_no_signal(GameConfig.ui_scale)
	if is_instance_valid(_set_chk_invert):
		_set_chk_invert.set_pressed_no_signal(GameConfig.invert_y)
	if is_instance_valid(_set_chk_vsync):
		_set_chk_vsync.set_pressed_no_signal(GameConfig.vsync_enabled)
	if is_instance_valid(_set_chk_trooper_fpv):
		_set_chk_trooper_fpv.set_pressed_no_signal(GameConfig.trooper_first_person)
	if is_instance_valid(_set_chk_dismember):
		_set_chk_dismember.set_pressed_no_signal(GameConfig.dismemberment_enabled)
	if is_instance_valid(_set_chk_adaptive_music):
		_set_chk_adaptive_music.set_pressed_no_signal(GameConfig.adaptive_music_enabled)
	if is_instance_valid(_set_chk_vr_hand_col):
		_set_chk_vr_hand_col.set_pressed_no_signal(GameConfig.vr_hand_collision_enabled)
	if is_instance_valid(_set_opt_vr_loco):
		var li := GameConfig.VR_LOCOMOTION_MODES.find(GameConfig.vr_locomotion_mode)
		_set_opt_vr_loco.selected = li if li >= 0 else 0
	if is_instance_valid(_set_opt_vr_vig):
		var vi := GameConfig.VR_VIGNETTE_LEVELS.find(GameConfig.vr_vignette_strength)
		_set_opt_vr_vig.selected = vi if vi >= 0 else 2
	if is_instance_valid(_set_chk_left_handed):
		_set_chk_left_handed.set_pressed_no_signal(GameConfig.is_left_handed())
	if is_instance_valid(_set_chk_vr_swap_sticks):
		_set_chk_vr_swap_sticks.set_pressed_no_signal(GameConfig.vr_swap_sticks)
	if is_instance_valid(_set_chk_vr_seated):
		_set_chk_vr_seated.set_pressed_no_signal(GameConfig.vr_seated_mode)
	if is_instance_valid(_set_chk_reduced_shake):
		_set_chk_reduced_shake.set_pressed_no_signal(GameConfig.reduced_camera_shake)
	if is_instance_valid(_set_chk_auto_sprint):
		_set_chk_auto_sprint.set_pressed_no_signal(GameConfig.auto_sprint_enabled)


func _on_update_install_pressed() -> void:
	if UpdateManager.state == UpdateManager.State.DOWNLOADING:
		UpdateManager.cancel_download()
	else:
		UpdateManager.start_download_and_install()


func _on_update_state_changed(_new_state: int, _msg: String) -> void:
	_refresh_update_ui()


func _on_update_check_finished(_found: bool, _info: Dictionary) -> void:
	_refresh_update_ui()


func _on_update_download_progress(downloaded_bytes: int, total_bytes: int, speed_bps: float) -> void:
	if is_instance_valid(_upd_progress):
		_upd_progress.visible = true
		if total_bytes > 0:
			_upd_progress.value = clampf((float(downloaded_bytes) / float(total_bytes)) * 100.0, 0.0, 100.0)
			var dl_mb := float(downloaded_bytes) / (1024.0 * 1024.0)
			var tot_mb := float(total_bytes) / (1024.0 * 1024.0)
			var spd_mb := speed_bps / (1024.0 * 1024.0)
			if is_instance_valid(_upd_status_lbl):
				_upd_status_lbl.text = "Downloading: %.1f / %.1f MB  (%.2f MB/s)" % [dl_mb, tot_mb, spd_mb]
		else:
			var dl_only_mb := float(downloaded_bytes) / (1024.0 * 1024.0)
			if is_instance_valid(_upd_status_lbl):
				_upd_status_lbl.text = "Downloading: %.1f MB..." % dl_only_mb


func _on_update_failed(_err_msg: String) -> void:
	_refresh_update_ui()


func _refresh_update_ui() -> void:
	var local_ver := UpdateManager.get_local_version()
	var rel: Dictionary = UpdateManager.latest_release
	var remote_ver := str(rel.get("version", ""))
	var has_update := (UpdateManager.state == UpdateManager.State.UPDATE_AVAILABLE) or bool(rel.get("is_newer", false))

	if is_instance_valid(_btn_updates):
		if has_update and not remote_ver.is_empty():
			_btn_updates.text = "UPDATE AVAILABLE  ·  v%s" % remote_ver
			_btn_updates.add_theme_color_override("font_color", Color(0.99, 0.86, 0.56, 1.0))
		else:
			_btn_updates.text = "UPDATES"
			_btn_updates.add_theme_color_override("font_color", COL_ROTS_TITLE)

	if is_instance_valid(_ver_stamp):
		var post_status := str(UpdateManager.last_update_result.get("status", ""))
		if has_update and not remote_ver.is_empty():
			_ver_stamp.text = "VERSION %s  ·  UPDATE v%s AVAILABLE" % [local_ver, remote_ver]
		elif post_status == "ok":
			_ver_stamp.text = "VERSION %s  ·  UPDATED SUCCESSFULLY" % local_ver
		else:
			_ver_stamp.text = "VERSION %s  ·  %d ON FIELD · FIRST TO %d" % [local_ver, GameConfig.trooper_count, GameConfig.trooper_kill_target]

	if is_instance_valid(_upd_ver_lbl):
		var latest_disp := ("v%s" % remote_ver) if not remote_ver.is_empty() else "—"
		_upd_ver_lbl.text = "Installed: v%s  ·  Latest on GitHub: %s" % [local_ver, latest_disp]

	if is_instance_valid(_upd_status_lbl):
		if not UpdateManager.status_message.is_empty():
			_upd_status_lbl.text = UpdateManager.status_message
		elif not UpdateManager.is_standalone_windows_install():
			_upd_status_lbl.text = "Running in Editor/Dev mode. Standalone Windows installs update directly in-app."
		else:
			_upd_status_lbl.text = "Checks github.com/Luuke42/66 for newer Windows releases."

	if is_instance_valid(_upd_progress):
		var show_bar := UpdateManager.state in [UpdateManager.State.DOWNLOADING, UpdateManager.State.VERIFYING, UpdateManager.State.EXTRACTING, UpdateManager.State.APPLYING]
		_upd_progress.visible = show_bar
		if UpdateManager.state in [UpdateManager.State.VERIFYING, UpdateManager.State.EXTRACTING, UpdateManager.State.APPLYING]:
			_upd_progress.value = 100.0

	if is_instance_valid(_upd_notes_lbl):
		var notes := str(rel.get("notes", "")).strip_edges()
		if not notes.is_empty():
			_upd_notes_lbl.text = notes
		elif not UpdateManager.is_standalone_windows_install():
			_upd_notes_lbl.text = "Updates are downloaded from public GitHub Releases (Luuke42/66), verified by SHA-256, extracted safely, and swapped automatically when running the installed PC executable (Order66_Win64.exe)."
		else:
			_upd_notes_lbl.text = "Click CHECK NOW to query github.com/Luuke42/66 for the latest release notes and package."

	if is_instance_valid(_btn_upd_check):
		_btn_upd_check.disabled = UpdateManager.state in [UpdateManager.State.CHECKING, UpdateManager.State.DOWNLOADING, UpdateManager.State.VERIFYING, UpdateManager.State.EXTRACTING, UpdateManager.State.APPLYING]

	if is_instance_valid(_btn_upd_close):
		_btn_upd_close.disabled = (UpdateManager.state == UpdateManager.State.APPLYING)

	if is_instance_valid(_btn_upd_install):
		if UpdateManager.state == UpdateManager.State.DOWNLOADING:
			_btn_upd_install.text = "CANCEL DOWNLOAD"
			_btn_upd_install.disabled = false
		else:
			_btn_upd_install.text = "DOWNLOAD & INSTALL"
			_btn_upd_install.disabled = (UpdateManager.state != UpdateManager.State.UPDATE_AVAILABLE)


func _set_preferred_team(team: String) -> void:
	GameConfig.preferred_team = team
	_refresh_team_toggles()


func _refresh_team_toggles() -> void:
	var is_jedi := GameConfig.preferred_team == "jedi"
	if is_instance_valid(_btn_team_jedi):
		_btn_team_jedi.add_theme_stylebox_override("normal", _make_modal_btn_style(
			Color(0.14, 0.12, 0.10, 0.94) if is_jedi else COL_MODAL_CARD,
			COL_ROTS_TITLE if is_jedi else Color(0.32, 0.28, 0.25, 0.5), 2
		))
	if is_instance_valid(_btn_team_trooper):
		_btn_team_trooper.add_theme_stylebox_override("normal", _make_modal_btn_style(
			Color(0.08, 0.12, 0.20, 0.94) if not is_jedi else COL_MODAL_CARD,
			COL_BLUE_501 if not is_jedi else Color(0.32, 0.28, 0.25, 0.5), 2
		))


func _launch_arena() -> void:
	if SceneTransition.is_transitioning():
		return
	AudioManager.play_2d("saber_ignite", -8.0)
	var target_scene := MapRegistry.get_scene_path(GameConfig.active_map_id)
	if not ResourceLoader.exists(target_scene):
		target_scene = TEMPLE_ARENA_SCENE
	var meta: Dictionary = SceneTransition.get_map_transition_meta(GameConfig.active_map_id)
	SceneTransition.transition_to_scene(
		target_scene,
		str(meta.get("title", "DEPLOYING")),
		str(meta.get("subtitle", "Loading arena...")),
		meta.get("preloads", PackedStringArray()) as PackedStringArray
	)


func _parse_port() -> int:
	var p := int(_port_input.text.strip_edges())
	return clampi(p, 1024, 65535) if p > 0 else 7777


func _read_version_string() -> String:
	if FileAccess.file_exists(VERSION_FILE_PATH):
		var f := FileAccess.open(VERSION_FILE_PATH, FileAccess.READ)
		if f != null:
			var txt := f.get_as_text().strip_edges()
			f.close()
			if not txt.is_empty():
				return txt
	return str(ProjectSettings.get_setting("application/config/version", "1.1.0"))


func _setup_ambient_audio() -> void:
	if DisplayServer.get_name() == "headless":
		return
	if is_instance_valid(_ambient_player):
		return
	_ambient_player = AudioManager.create_looping_player_2d("night_wind", self, -20.0)
	if _ambient_player != null:
		_ambient_player.play()


# ------------------------------------------------------------------------------
# UI Styling Helpers (Episode III Minimalist + Obsidian-Bronze Modals)
# ------------------------------------------------------------------------------

func _make_minimal_button(label_text: String, normal_col: Color = COL_ROTS_TITLE) -> Button:
	var btn := Button.new()
	btn.text = label_text
	btn.custom_minimum_size = Vector2(0, 38)
	btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
	btn.focus_mode = Control.FOCUS_ALL
	btn.add_theme_font_override("font", _font_ui)
	btn.add_theme_font_size_override("font_size", 16)
	btn.add_theme_color_override("font_color", normal_col)
	btn.add_theme_color_override("font_hover_color", COL_ROTS_HOVER)
	btn.add_theme_color_override("font_focus_color", COL_ROTS_HOVER)
	btn.add_theme_color_override("font_pressed_color", COL_ROTS_SILVER)

	var normal_sb := StyleBoxFlat.new()
	normal_sb.bg_color = Color(0.0, 0.0, 0.0, 0.0)
	normal_sb.border_width_left = 2
	normal_sb.border_color = Color(0.0, 0.0, 0.0, 0.0)
	normal_sb.content_margin_left = 12
	normal_sb.content_margin_right = 12
	normal_sb.content_margin_top = 6
	normal_sb.content_margin_bottom = 6

	var hover_sb := StyleBoxFlat.new()
	hover_sb.bg_color = Color(0.90, 0.78, 0.64, 0.10)
	hover_sb.border_width_left = 2
	hover_sb.border_color = COL_ROTS_RULE
	hover_sb.content_margin_left = 12
	hover_sb.content_margin_right = 12
	hover_sb.content_margin_top = 6
	hover_sb.content_margin_bottom = 6

	var press_sb := StyleBoxFlat.new()
	press_sb.bg_color = Color(0.90, 0.78, 0.64, 0.18)
	press_sb.border_width_left = 2
	press_sb.border_color = COL_ROTS_SILVER
	press_sb.content_margin_left = 12
	press_sb.content_margin_right = 12
	press_sb.content_margin_top = 6
	press_sb.content_margin_bottom = 6

	btn.add_theme_stylebox_override("normal", normal_sb)
	btn.add_theme_stylebox_override("hover", hover_sb)
	btn.add_theme_stylebox_override("focus", hover_sb)
	btn.add_theme_stylebox_override("pressed", press_sb)
	return btn


func _make_modal_style(bg: Color, border: Color) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = Color(border.r, border.g, border.b, 0.68)
	sb.border_width_left = 2
	sb.border_width_top = 1
	sb.border_width_right = 1
	sb.border_width_bottom = 1
	sb.corner_radius_top_left = 2
	sb.corner_radius_top_right = 2
	sb.corner_radius_bottom_left = 2
	sb.corner_radius_bottom_right = 2
	sb.content_margin_left = 22
	sb.content_margin_right = 22
	sb.content_margin_top = 18
	sb.content_margin_bottom = 18
	return sb


func _make_modal_btn_style(bg: Color, border: Color, left_accent: int = 2) -> StyleBoxFlat:
	var key := "%s|%s|%d" % [bg.to_html(), border.to_html(), left_accent]
	if _style_cache.has(key):
		return _style_cache[key] as StyleBoxFlat
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.border_width_left = left_accent
	sb.border_width_top = 1
	sb.border_width_right = 1
	sb.border_width_bottom = 1
	sb.corner_radius_top_left = 2
	sb.corner_radius_top_right = 2
	sb.corner_radius_bottom_left = 2
	sb.corner_radius_bottom_right = 2
	sb.content_margin_left = 12
	sb.content_margin_right = 12
	sb.content_margin_top = 6
	sb.content_margin_bottom = 6
	_style_cache[key] = sb
	return sb


func _make_modal_button(label_text: String, accent: Color, height: int = 36) -> Button:
	var btn := Button.new()
	btn.text = label_text
	btn.custom_minimum_size = Vector2(0, height)
	btn.focus_mode = Control.FOCUS_ALL
	btn.add_theme_font_override("font", _font_ui)
	btn.add_theme_font_size_override("font_size", 12)
	btn.add_theme_color_override("font_color", COL_ROTS_TITLE)
	btn.add_theme_color_override("font_hover_color", COL_ROTS_HOVER)
	btn.add_theme_color_override("font_focus_color", COL_ROTS_HOVER)
	btn.add_theme_color_override("font_disabled_color", Color(0.56, 0.50, 0.44, 0.65))
	btn.add_theme_stylebox_override("normal", _make_modal_btn_style(COL_MODAL_CARD, Color(accent.r, accent.g, accent.b, 0.55), 2))
	btn.add_theme_stylebox_override("hover", _make_modal_btn_style(Color(0.14, 0.12, 0.10, 0.94), accent, 3))
	btn.add_theme_stylebox_override("focus", _make_modal_btn_style(Color(0.14, 0.12, 0.10, 0.94), COL_ROTS_SILVER, 3))
	btn.add_theme_stylebox_override("pressed", _make_modal_btn_style(Color(0.18, 0.15, 0.12, 0.98), COL_ROTS_SILVER, 3))
	return btn


func _style_line_edit(le: LineEdit) -> void:
	le.add_theme_font_size_override("font_size", 13)
	le.add_theme_color_override("font_color", COL_ROTS_SILVER)
	le.add_theme_color_override("font_placeholder_color", COL_ROTS_MUTED)
	le.add_theme_stylebox_override("normal", _make_modal_btn_style(Color(0.02, 0.022, 0.030, 0.94), Color(COL_ROTS_RULE.r, COL_ROTS_RULE.g, COL_ROTS_RULE.b, 0.35), 1))
	le.add_theme_stylebox_override("focus", _make_modal_btn_style(Color(0.04, 0.042, 0.056, 0.98), COL_ROTS_RULE, 2))


func _on_launch_vr_pressed() -> void:
	if XRManager.is_vr_active():
		_btn_launch_vr.text = "VR MODE ACTIVE"
		return
	if XRManager.try_enter_vr():
		_btn_launch_vr.text = "VR MODE ACTIVE"
		_ensure_vr_menu_stage()
		return
	XRManager.relaunch_in_vr_mode()


func _on_vr_state_changed(active: bool) -> void:
	if active:
		call_deferred("_ensure_vr_menu_stage")
		if is_instance_valid(_btn_launch_vr):
			_btn_launch_vr.text = "VR MODE ACTIVE"
	else:
		if is_instance_valid(_btn_launch_vr):
			_btn_launch_vr.text = "LAUNCH VR"
		if is_instance_valid(_vr_menu_stage):
			var tree := get_tree()
			if tree != null and tree.root != null and get_parent() != tree.root:
				_reparenting_to_vr = true
				if get_parent() != null:
					get_parent().remove_child(self)
				tree.root.add_child(self)
				tree.current_scene = self
				set_anchors_preset(Control.PRESET_FULL_RECT)
				_reparenting_to_vr = false
			_vr_menu_stage.queue_free()
			_vr_menu_stage = null


func _ensure_vr_menu_stage() -> void:
	if not XRManager.is_vr_active():
		return
	var cur_parent := get_parent()
	if is_instance_valid(cur_parent) and cur_parent is SubViewport:
		return
	var root_parent := get_parent()
	if root_parent == null or root_parent.get_node_or_null("VRMenuStage") != null:
		return
	var stage := Node3D.new()
	stage.name = "VRMenuStage"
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
	lc.name = "LeftController"
	lc.tracker = &"left_hand"
	lc.pose = &"aim"
	origin.add_child(lc)
	var rc := XRController3D.new()
	rc.name = "RightController"
	rc.tracker = &"right_hand"
	rc.pose = &"aim"
	origin.add_child(rc)
	var lvis := VRHandVisual.new()
	lvis.configure("left", "jedi")
	lc.add_child(lvis)
	var rvis := VRHandVisual.new()
	rvis.configure("right", "jedi")
	rc.add_child(rvis)
	var sui := VRSpatialUI.new()
	sui.name = "SpatialMainMenu"
	stage.add_child(sui)
	sui.set_controllers(lc, rc)
	root_parent.add_child(stage)
	_vr_menu_stage = stage
	cam.make_current()
	_reparenting_to_vr = true
	sui.host_control(self)
	_reparenting_to_vr = false
	if get_tree() != null and root_parent == get_tree().root:
		get_tree().current_scene = stage
	sui.place_in_front_of(cam)
	XRManager.register_rig_nodes(origin, cam, lc, rc)


func _make_divider() -> ColorRect:
	var line := ColorRect.new()
	line.custom_minimum_size = Vector2(0, 1)
	line.color = Color(COL_ROTS_RULE.r, COL_ROTS_RULE.g, COL_ROTS_RULE.b, 0.32)
	return line
