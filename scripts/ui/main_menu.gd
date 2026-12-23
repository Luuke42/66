extends Control
## AAA Sleek Dark Sci-Fi Main Menu for Order 66: Fall of the Temple.
##
## Features a live 3D rotating Coruscant Night Jedi Temple camera preview,
## Solo (Jedi / 501st Trooper), Customize Appearance, ENet Host/Join multiplayer,
## full DualShock 4 + KB/M Controls Reference modal, and dynamic VERSION display.

const TEMPLE_ARENA_SCENE := "res://scenes/temple_arena.tscn"
const CUSTOMIZER_SCENE := "res://scenes/ui/jedi_customizer.tscn"
const LAYOUT_JSON_PATH := "res://assets/environment/temple_layout.json"
const VERSION_FILE_PATH := "res://VERSION"
const MENU_BG_IMAGE_PATH := "res://assets/ui/menu_bg_coruscant_temple.png"
const MENU_SMOKE_SHADER_PATH := "res://assets/shaders/menu_temple_smoke.gdshader"

const MENU_GLB_PATHS := [
	"res://assets/environment/temple_grand_hall.glb",
	"res://assets/environment/temple_terrace_skyline.glb",
]
const VENATOR_GLB_PATH := "res://assets/environment/venator_skybox.glb"

const COL_BG_PANEL := Color(0.032, 0.042, 0.072, 0.86)
const COL_BG_CARD := Color(0.055, 0.072, 0.118, 0.90)
const COL_BG_HOVER := Color(0.105, 0.145, 0.235, 0.95)
const COL_BG_PRESS := Color(0.065, 0.095, 0.165, 0.98)
const COL_GOLD := Color(0.92, 0.78, 0.42, 1.0)
const COL_GOLD_DIM := Color(0.76, 0.62, 0.32, 0.55)
const COL_CYAN := Color(0.30, 0.76, 1.0, 1.0)
const COL_BLUE_501 := Color(0.20, 0.50, 0.98, 1.0)
const COL_TEXT := Color(0.93, 0.95, 0.98, 1.0)
const COL_MUTED := Color(0.58, 0.66, 0.78, 1.0)

var _backdrop_layer: Control
var _smoke_overlay: ColorRect
var _smoke_material: ShaderMaterial
var _menu_embers: CPUParticles2D
var _orbit_time: float = 0.0

var _btn_play_jedi: Button
var _btn_play_trooper: Button
var _btn_customize: Button
var _btn_team_jedi: Button
var _btn_team_trooper: Button
var _btn_host: Button
var _btn_join: Button
var _btn_controls: Button
var _btn_quit: Button
var _ip_input: LineEdit
var _port_input: LineEdit
var _status_label: Label
var _version_label: Label
var _controls_modal: PanelContainer
var _btn_controls_close: Button
var _ambient_player: AudioStreamPlayer


func _ready() -> void:
	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	get_tree().paused = false

	_build_3d_backdrop()
	_build_ui()
	if AudioManager.has_method("play_music"):
		AudioManager.play_music("temple_ambient_theme", -18.0)
	_setup_ambient_audio()

	if not NetworkManager.connection_status_changed.is_connected(_on_connection_status_changed):
		NetworkManager.connection_status_changed.connect(_on_connection_status_changed)
	if not multiplayer.connected_to_server.is_connected(_on_connected_to_server):
		multiplayer.connected_to_server.connect(_on_connected_to_server)

	if is_instance_valid(_btn_play_jedi):
		_btn_play_jedi.grab_focus()


func _exit_tree() -> void:
	if NetworkManager.connection_status_changed.is_connected(_on_connection_status_changed):
		NetworkManager.connection_status_changed.disconnect(_on_connection_status_changed)
	if multiplayer.connected_to_server.is_connected(_on_connected_to_server):
		multiplayer.connected_to_server.disconnect(_on_connected_to_server)


func _unhandled_input(event: InputEvent) -> void:
	if _controls_modal != null and _controls_modal.visible:
		if event.is_action_pressed("ui_cancel") or event.is_action_pressed("pause"):
			_toggle_controls_modal(false)
			get_viewport().set_input_as_handled()


func _process(delta: float) -> void:
	_orbit_time += delta
	# Ultra-subtle Ken Burns breathing motion while keeping smoke plumes pixel-locked to the Temple.
	if is_instance_valid(_backdrop_layer):
		var breath := 1.028 + sin(_orbit_time * 0.14) * 0.016
		_backdrop_layer.pivot_offset = _backdrop_layer.size * 0.5
		_backdrop_layer.scale = Vector2(breath, breath)
		_backdrop_layer.position = Vector2(sin(_orbit_time * 0.11) * 8.0, cos(_orbit_time * 0.09) * 4.0)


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

	# Position embers proportionally whenever the viewport resizes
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


func _build_fallback_menu_vista() -> void:
	pass


# ------------------------------------------------------------------------------
# Sleek Dark Sci-Fi UI Construction
# ------------------------------------------------------------------------------

func _build_ui() -> void:
	# Subtle left dark scrim so text stays crystal clear over live 3D fire & skyline
	var scrim := ColorRect.new()
	scrim.name = "LeftScrim"
	scrim.set_anchors_preset(Control.PRESET_LEFT_WIDE)
	scrim.offset_right = 520.0
	scrim.color = Color(0.012, 0.016, 0.030, 0.62)
	scrim.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(scrim)

	var nav_panel := PanelContainer.new()
	nav_panel.name = "CommandColumn"
	nav_panel.set_anchors_preset(Control.PRESET_LEFT_WIDE)
	nav_panel.offset_left = 40.0
	nav_panel.offset_top = 34.0
	nav_panel.offset_right = 472.0
	nav_panel.offset_bottom = -34.0
	nav_panel.add_theme_stylebox_override("panel", _make_panel_style(COL_BG_PANEL, COL_GOLD_DIM, 3))
	add_child(nav_panel)

	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	nav_panel.add_child(scroll)

	var vbox := VBoxContainer.new()
	vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.add_theme_constant_override("separation", 10)
	scroll.add_child(vbox)

	# Title Block
	var kicker := Label.new()
	kicker.text = "CORUSCANT  •  JEDI TEMPLE  •  NIGHT"
	kicker.add_theme_font_size_override("font_size", 11)
	kicker.add_theme_color_override("font_color", COL_CYAN)
	vbox.add_child(kicker)

	var title := Label.new()
	title.text = "ORDER 66"
	title.add_theme_font_size_override("font_size", 42)
	title.add_theme_color_override("font_color", COL_TEXT)
	vbox.add_child(title)

	var subtitle := Label.new()
	subtitle.text = "FALL OF THE TEMPLE"
	subtitle.add_theme_font_size_override("font_size", 16)
	subtitle.add_theme_color_override("font_color", COL_GOLD)
	vbox.add_child(subtitle)

	_version_label = Label.new()
	_version_label.text = "Version %s  •  4 Jedi vs 28 501st Troopers" % _read_version_string()
	_version_label.add_theme_font_size_override("font_size", 12)
	_version_label.add_theme_color_override("font_color", COL_MUTED)
	vbox.add_child(_version_label)

	vbox.add_child(_make_divider())

	# Solo Play Buttons
	_btn_play_jedi = _make_menu_button("Play as Jedi (Solo)", COL_GOLD, 44)
	_btn_play_jedi.pressed.connect(_on_play_jedi_pressed)
	vbox.add_child(_btn_play_jedi)

	_btn_play_trooper = _make_menu_button("Play as 501st Trooper (Solo)", COL_BLUE_501, 44)
	_btn_play_trooper.pressed.connect(_on_play_trooper_pressed)
	vbox.add_child(_btn_play_trooper)

	_btn_customize = _make_menu_button("Customize Appearance", COL_CYAN, 42)
	_btn_customize.pressed.connect(_on_customize_pressed)
	vbox.add_child(_btn_customize)

	vbox.add_child(_make_divider())

	# Multiplayer Section (Host / Join)
	var mp_header := Label.new()
	mp_header.text = "MULTIPLAYER  (ENET UDP)"
	mp_header.add_theme_font_size_override("font_size", 11)
	mp_header.add_theme_color_override("font_color", COL_GOLD)
	vbox.add_child(mp_header)

	var team_row := HBoxContainer.new()
	team_row.add_theme_constant_override("separation", 8)
	vbox.add_child(team_row)

	_btn_team_jedi = _make_compact_toggle("Team: Jedi", COL_GOLD)
	_btn_team_jedi.pressed.connect(func(): _set_preferred_team("jedi"))
	team_row.add_child(_btn_team_jedi)

	_btn_team_trooper = _make_compact_toggle("Team: 501st", COL_BLUE_501)
	_btn_team_trooper.pressed.connect(func(): _set_preferred_team("trooper"))
	team_row.add_child(_btn_team_trooper)

	var addr_row := HBoxContainer.new()
	addr_row.add_theme_constant_override("separation", 8)
	vbox.add_child(addr_row)

	_ip_input = LineEdit.new()
	_ip_input.text = GameConfig.server_ip
	_ip_input.placeholder_text = "Server IP (127.0.0.1)"
	_ip_input.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_ip_input.custom_minimum_size = Vector2(0, 34)
	_style_line_edit(_ip_input)
	addr_row.add_child(_ip_input)

	_port_input = LineEdit.new()
	_port_input.text = str(GameConfig.server_port)
	_port_input.placeholder_text = "Port"
	_port_input.custom_minimum_size = Vector2(92, 34)
	_style_line_edit(_port_input)
	addr_row.add_child(_port_input)

	var mp_btn_row := HBoxContainer.new()
	mp_btn_row.add_theme_constant_override("separation", 8)
	vbox.add_child(mp_btn_row)

	_btn_host = _make_menu_button("Host Match", COL_CYAN, 38)
	_btn_host.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_btn_host.pressed.connect(_on_host_pressed)
	mp_btn_row.add_child(_btn_host)

	_btn_join = _make_menu_button("Join Match", COL_CYAN, 38)
	_btn_join.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_btn_join.pressed.connect(_on_join_pressed)
	mp_btn_row.add_child(_btn_join)

	_status_label = Label.new()
	_status_label.text = "Ready  •  Solo or Online Match"
	_status_label.add_theme_font_size_override("font_size", 12)
	_status_label.add_theme_color_override("font_color", COL_MUTED)
	_status_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	vbox.add_child(_status_label)

	vbox.add_child(_make_divider())

	_btn_controls = _make_menu_button("Controls", COL_GOLD_DIM, 38)
	_btn_controls.pressed.connect(func(): _toggle_controls_modal(true))
	vbox.add_child(_btn_controls)

	_btn_quit = _make_menu_button("Quit", Color(0.85, 0.30, 0.22, 0.85), 38)
	_btn_quit.pressed.connect(_on_quit_pressed)
	vbox.add_child(_btn_quit)

	_refresh_team_toggles()

	# Bottom-right crisp version & navigation watermark
	var footer := Label.new()
	footer.text = "v%s  •  DUALSHOCK 4 & KB/M SUPPORTED" % _read_version_string()
	footer.set_anchors_preset(Control.PRESET_BOTTOM_RIGHT)
	footer.offset_left = -380.0
	footer.offset_top = -36.0
	footer.offset_right = -24.0
	footer.offset_bottom = -12.0
	footer.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	footer.add_theme_font_size_override("font_size", 11)
	footer.add_theme_color_override("font_color", Color(0.68, 0.74, 0.84, 0.78))
	add_child(footer)

	_build_controls_modal()


func _build_controls_modal() -> void:
	_controls_modal = PanelContainer.new()
	_controls_modal.name = "ControlsModal"
	_controls_modal.visible = false
	_controls_modal.set_anchors_preset(Control.PRESET_FULL_RECT)
	_controls_modal.offset_left = 110.0
	_controls_modal.offset_top = 48.0
	_controls_modal.offset_right = -110.0
	_controls_modal.offset_bottom = -48.0
	_controls_modal.add_theme_stylebox_override("panel", _make_panel_style(Color(0.025, 0.035, 0.062, 0.96), COL_GOLD, 2))
	add_child(_controls_modal)

	var outer := VBoxContainer.new()
	outer.add_theme_constant_override("separation", 12)
	_controls_modal.add_child(outer)

	var head_row := HBoxContainer.new()
	outer.add_child(head_row)

	var title := Label.new()
	title.text = "CONTROLS REFERENCE  —  DUALSHOCK 4 & KEYBOARD / MOUSE"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.add_theme_font_size_override("font_size", 18)
	title.add_theme_color_override("font_color", COL_GOLD)
	head_row.add_child(title)

	_btn_controls_close = _make_menu_button("Close", COL_CYAN, 34)
	_btn_controls_close.custom_minimum_size = Vector2(110, 34)
	_btn_controls_close.pressed.connect(func(): _toggle_controls_modal(false))
	head_row.add_child(_btn_controls_close)

	outer.add_child(_make_divider())

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	outer.add_child(scroll)

	var cols := HBoxContainer.new()
	cols.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	cols.add_theme_constant_override("separation", 24)
	scroll.add_child(cols)

	var left_col := VBoxContainer.new()
	left_col.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	left_col.add_theme_constant_override("separation", 6)
	cols.add_child(left_col)

	var right_col := VBoxContainer.new()
	right_col.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	right_col.add_theme_constant_override("separation", 6)
	cols.add_child(right_col)

	_populate_controls_section(left_col, "SHARED CONTROLS", COL_CYAN, [
		["Move", "Left Stick", "WASD"],
		["Look", "Right Stick", "Mouse"],
		["Sprint Toggle", "L3 (Left Stick Click)", "Left Shift"],
		["Center Camera", "R3 (Right Stick Click)", "C"],
		["Pause / Controls", "Options", "Escape"],
	])
	left_col.add_child(_make_divider())
	_populate_controls_section(left_col, "JEDI CONTROLS (THIRD-PERSON)", COL_GOLD, [
		["Force Jump (hold higher)", "X (Cross)", "Space"],
		["Light Attack (3 hits to kill)", "Square", "Left Mouse"],
		["Heavy Attack (1 hit to kill)", "Triangle", "Q"],
		["Dodge (directional i-frames)", "Circle", "Left Alt"],
		["Defend / Timed Perfect Deflect (0.22s)", "L1", "RMB (hold) / E"],
		["Force Grab (hold; both sticks steer)", "L2", "F (hold)"],
		["Force Push (hold to charge)", "R2", "G (hold/release)"],
		["Force Pull (near -> Hold -> Stab/Throw)", "R1", "R"],
	])

	_populate_controls_section(right_col, "501ST CLONE TROOPER CONTROLS (TPV / FPV)", COL_BLUE_501, [
		["Toggle First / Third Person", "D-Pad Down", "V"],
		["Aim / Zoom", "L2", "Right Mouse"],
		["Fire DC-15S Blaster", "R2", "Left Mouse"],
		["Take Cover (Division-style)", "R1", "E"],
		["Vault Low / Climb Tall (up to 2m)", "X (Cross)", "Space"],
		["Dodge Roll (tap) / Crouch (hold >= 0.25s)", "Circle", "Alt / Ctrl"],
		["Melee Bash", "Square", "F"],
		["Toggle Tactical Flashlight", "Triangle", "T"],
	])

	right_col.add_child(_make_divider())
	var note := Label.new()
	note.text = "Deflect Rule: Holding L1 safely deflects frontal bolts away at defensive walk speed. Tapping L1 within 0.22s before impact performs a Perfect Deflect, reflecting the bolt straight back at the firing Trooper."
	note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	note.add_theme_font_size_override("font_size", 12)
	note.add_theme_color_override("font_color", COL_MUTED)
	right_col.add_child(note)


func _populate_controls_section(parent: VBoxContainer, heading: String, accent: Color, rows: Array) -> void:
	var h := Label.new()
	h.text = heading
	h.add_theme_font_size_override("font_size", 14)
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
		l_act.add_theme_color_override("font_color", COL_TEXT)
		line.add_child(l_act)

		var l_ds4 := Label.new()
		l_ds4.text = str(row[1])
		l_ds4.custom_minimum_size = Vector2(140, 0)
		l_ds4.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
		l_ds4.add_theme_font_size_override("font_size", 12)
		l_ds4.add_theme_color_override("font_color", COL_GOLD)
		line.add_child(l_ds4)

		var l_kb := Label.new()
		l_kb.text = str(row[2])
		l_kb.custom_minimum_size = Vector2(120, 0)
		l_kb.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
		l_kb.add_theme_font_size_override("font_size", 12)
		l_kb.add_theme_color_override("font_color", COL_CYAN)
		line.add_child(l_kb)


# ------------------------------------------------------------------------------
# Button Actions & Navigation
# ------------------------------------------------------------------------------

func _on_play_jedi_pressed() -> void:
	GameConfig.preferred_team = "jedi"
	NetworkManager.start_solo()
	_launch_arena()


func _on_play_trooper_pressed() -> void:
	GameConfig.preferred_team = "trooper"
	NetworkManager.start_solo()
	_launch_arena()


func _on_customize_pressed() -> void:
	AudioManager.play_2d("flashlight_click", -8.0)
	get_tree().change_scene_to_file(CUSTOMIZER_SCENE)


func _on_host_pressed() -> void:
	var port := _parse_port()
	GameConfig.server_port = port
	var err := NetworkManager.host_match(port)
	if err == OK:
		_launch_arena()


func _on_join_pressed() -> void:
	var ip := _ip_input.text.strip_edges()
	if ip.is_empty():
		ip = "127.0.0.1"
	var port := _parse_port()
	GameConfig.server_ip = ip
	GameConfig.server_port = port
	NetworkManager.join_match(ip, port)


func _on_connected_to_server() -> void:
	_launch_arena()


func _on_connection_status_changed(status_text: String) -> void:
	if is_instance_valid(_status_label):
		_status_label.text = status_text


func _on_quit_pressed() -> void:
	NetworkManager.close_session()
	get_tree().quit()


func _toggle_controls_modal(show_modal: bool) -> void:
	if _controls_modal == null:
		return
	_controls_modal.visible = show_modal
	if show_modal and is_instance_valid(_btn_controls_close):
		_btn_controls_close.grab_focus()
	elif not show_modal and is_instance_valid(_btn_controls):
		_btn_controls.grab_focus()


func _set_preferred_team(team: String) -> void:
	GameConfig.preferred_team = team
	_refresh_team_toggles()


func _refresh_team_toggles() -> void:
	var is_jedi := GameConfig.preferred_team == "jedi"
	if is_instance_valid(_btn_team_jedi):
		_btn_team_jedi.add_theme_stylebox_override("normal", _make_btn_style(COL_BG_HOVER if is_jedi else COL_BG_CARD, COL_GOLD if is_jedi else Color(0.25, 0.30, 0.40, 0.5), 2))
	if is_instance_valid(_btn_team_trooper):
		_btn_team_trooper.add_theme_stylebox_override("normal", _make_btn_style(COL_BG_HOVER if not is_jedi else COL_BG_CARD, COL_BLUE_501 if not is_jedi else Color(0.25, 0.30, 0.40, 0.5), 2))


func _launch_arena() -> void:
	AudioManager.play_2d("saber_ignite", -8.0)
	get_tree().change_scene_to_file(TEMPLE_ARENA_SCENE)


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
	return str(ProjectSettings.get_setting("application/config/version", "0.1.0"))


func _load_venator_placement() -> Dictionary:
	var result := {
		"pos": Vector3(146.0, 88.0, -28.0),
		"rot_deg": Vector3(9.0, -14.0, 134.0),
		"scale": Vector3.ONE * 1.38,
	}
	if not FileAccess.file_exists(LAYOUT_JSON_PATH):
		return result
	var f := FileAccess.open(LAYOUT_JSON_PATH, FileAccess.READ)
	if f == null:
		return result
	var parsed: Variant = JSON.parse_string(f.get_as_text())
	f.close()
	if not (parsed is Dictionary):
		return result
	var zones: Variant = (parsed as Dictionary).get("zones", null)
	if not (zones is Dictionary):
		return result
	var v_zone: Variant = (zones as Dictionary).get("venator_skybox", null)
	if not (v_zone is Dictionary):
		return result
	var placement: Variant = (v_zone as Dictionary).get("recommended_skybox_placement", null)
	if not (placement is Dictionary):
		return result
	var pdict := placement as Dictionary
	if pdict.has("pos"):
		result["pos"] = _parse_vec3(pdict["pos"], result["pos"])
	if pdict.has("rot_deg"):
		result["rot_deg"] = _parse_vec3(pdict["rot_deg"], result["rot_deg"])
	if pdict.has("scale"):
		var sv: Variant = pdict["scale"]
		if sv is float or sv is int:
			result["scale"] = Vector3.ONE * float(sv)
		else:
			result["scale"] = _parse_vec3(sv, result["scale"])
	return result


func _parse_vec3(raw: Variant, fallback: Vector3) -> Vector3:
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


func _setup_ambient_audio() -> void:
	if DisplayServer.get_name() == "headless":
		return
	if is_instance_valid(_ambient_player):
		return
	var stream := AudioManager.get_stream("night_wind")
	if stream == null:
		return
	_ambient_player = AudioStreamPlayer.new()
	_ambient_player.stream = stream
	_ambient_player.volume_db = -20.0
	_ambient_player.finished.connect(func():
		if is_instance_valid(_ambient_player) and _ambient_player.is_inside_tree():
			_ambient_player.play()
	)
	add_child(_ambient_player)
	_ambient_player.play()


# ------------------------------------------------------------------------------
# UI Styling Helpers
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


func _make_btn_style(bg: Color, border: Color, left_accent: int = 3) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.border_width_left = left_accent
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
	return sb


func _make_menu_button(label_text: String, accent: Color, height: int = 40) -> Button:
	var btn := Button.new()
	btn.text = label_text
	btn.custom_minimum_size = Vector2(0, height)
	btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
	btn.focus_mode = Control.FOCUS_ALL
	btn.add_theme_font_size_override("font_size", 15)
	btn.add_theme_color_override("font_color", COL_TEXT)
	btn.add_theme_color_override("font_hover_color", Color.WHITE)
	btn.add_theme_color_override("font_focus_color", COL_GOLD)
	btn.add_theme_stylebox_override("normal", _make_btn_style(COL_BG_CARD, Color(accent.r, accent.g, accent.b, 0.58), 3))
	btn.add_theme_stylebox_override("hover", _make_btn_style(COL_BG_HOVER, accent, 4))
	btn.add_theme_stylebox_override("pressed", _make_btn_style(COL_BG_PRESS, COL_GOLD, 4))
	btn.add_theme_stylebox_override("focus", _make_btn_style(COL_BG_HOVER, COL_GOLD, 4))
	return btn


func _make_compact_toggle(label_text: String, accent: Color) -> Button:
	var btn := _make_menu_button(label_text, accent, 34)
	btn.alignment = HORIZONTAL_ALIGNMENT_CENTER
	btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn.add_theme_font_size_override("font_size", 13)
	return btn


func _style_line_edit(le: LineEdit) -> void:
	le.add_theme_font_size_override("font_size", 13)
	le.add_theme_color_override("font_color", COL_TEXT)
	le.add_theme_color_override("font_placeholder_color", COL_MUTED)
	le.add_theme_stylebox_override("normal", _make_btn_style(Color(0.025, 0.032, 0.055, 0.92), Color(0.28, 0.36, 0.50, 0.65), 1))
	le.add_theme_stylebox_override("focus", _make_btn_style(Color(0.04, 0.055, 0.095, 0.96), COL_CYAN, 2))


func _make_divider() -> ColorRect:
	var line := ColorRect.new()
	line.custom_minimum_size = Vector2(0, 1)
	line.color = Color(0.76, 0.62, 0.32, 0.25)
	return line
