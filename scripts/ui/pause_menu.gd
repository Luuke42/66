extends CanvasLayer
## Sleek Dark Sci-Fi Pause Menu & Complete Controls Reference for Order 66: Fall of the Temple.
##
## Actions: Resume, Customize Appearance (inline overlay), Controls Reference (DualShock 4 + KB/M
## matching docs/DESIGN.md verbatim), Return to Main Menu, Quit.

const MAIN_MENU_SCENE := "res://scenes/ui/main_menu.tscn"
const CUSTOMIZER_SCENE := "res://scenes/ui/jedi_customizer.tscn"

const COL_BACKDROP := Color(0.012, 0.016, 0.032, 0.78)
const COL_PANEL := Color(0.030, 0.040, 0.070, 0.94)
const COL_CARD := Color(0.055, 0.074, 0.122, 0.92)
const COL_HOVER := Color(0.105, 0.148, 0.242, 0.96)
const COL_GOLD := Color(0.92, 0.78, 0.42, 1.0)
const COL_GOLD_DIM := Color(0.76, 0.62, 0.32, 0.55)
const COL_CYAN := Color(0.30, 0.78, 1.0, 1.0)
const COL_BLUE_501 := Color(0.22, 0.54, 1.0, 1.0)
const COL_TEXT := Color(0.93, 0.95, 0.98, 1.0)
const COL_MUTED := Color(0.58, 0.66, 0.78, 1.0)

var _is_open: bool = false
var _backdrop: ColorRect
var _menu_card: PanelContainer
var _controls_card: PanelContainer
var _customizer_overlay: Control = null

var _btn_resume: Button
var _btn_customize: Button
var _btn_controls: Button
var _btn_main_menu: Button
var _btn_quit: Button
var _btn_controls_back: Button
var _vr_box: VBoxContainer
var _btn_vr_turn: Button
var _btn_vr_vig: Button
var _btn_vr_recenter: Button
var _btn_vr_exit: Button
var _spatial_ui: VRSpatialUI = null


func _ready() -> void:
	layer = 20
	process_mode = Node.PROCESS_MODE_ALWAYS
	add_to_group("pause_menu")
	_build_ui()
	_backdrop.visible = false


func _unhandled_input(event: InputEvent) -> void:
	if not event.is_action_pressed("pause"):
		return
	# Do not open pause menu over the Match End Victory/Defeat screen
	if not MatchManager.match_active and not MatchManager.winner.is_empty():
		return

	if is_instance_valid(_customizer_overlay):
		# Let customizer handle Escape/Options save-and-close
		return

	if _is_open and _controls_card.visible:
		_show_main_pause_card()
		get_viewport().set_input_as_handled()
		return

	toggle_pause()
	get_viewport().set_input_as_handled()


func toggle_pause() -> void:
	if _is_open:
		close_pause()
	else:
		open_pause()


func open_pause() -> void:
	_is_open = true
	_backdrop.visible = true
	_show_main_pause_card()
	if XRManager.is_vr_active():
		_show_vr_pause_panel()
	if not NetworkManager.is_online:
		get_tree().paused = true
	if DisplayServer.get_name() != "headless":
		Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	if is_instance_valid(_btn_resume):
		_btn_resume.grab_focus()


func close_pause() -> void:
	_is_open = false
	_close_customizer_overlay()
	_hide_vr_pause_panel()
	_backdrop.visible = false
	get_tree().paused = false
	if DisplayServer.get_name() != "headless" and MatchManager.match_active:
		Input.mouse_mode = Input.MOUSE_MODE_CAPTURED


func _show_vr_pause_panel() -> void:
	if _spatial_ui == null or not is_instance_valid(_spatial_ui):
		_spatial_ui = VRSpatialUI.new()
		_spatial_ui.name = "VRPausePanel"
		var lvl := get_tree().get_first_node_in_group("temple_level")
		if lvl != null:
			lvl.add_child(_spatial_ui)
		else:
			get_tree().root.add_child(_spatial_ui)
		_spatial_ui.host_control(_backdrop)
	var lvl2 := get_tree().get_first_node_in_group("temple_level")
	var rig := lvl2.get_node_or_null("VRPlayerRig") as Node3D if lvl2 != null else null
	if rig != null and rig.has_method("get_left_controller") and rig.has_method("get_right_controller"):
		_spatial_ui.set_controllers(rig.call("get_left_controller") as XRController3D, rig.call("get_right_controller") as XRController3D)
		var cam := rig.get_node_or_null("XROrigin3D/XRCamera3D") as Node3D
		_spatial_ui.place_in_front_of(cam)
	_spatial_ui.visible = true


func _hide_vr_pause_panel() -> void:
	if _spatial_ui != null and is_instance_valid(_spatial_ui):
		_spatial_ui.visible = false


# ------------------------------------------------------------------------------
# UI Construction
# ------------------------------------------------------------------------------

func _build_ui() -> void:
	_backdrop = get_node_or_null("PauseBackdrop") as ColorRect
	if _backdrop == null:
		_backdrop = ColorRect.new()
		_backdrop.name = "PauseBackdrop"
		_backdrop.set_anchors_preset(Control.PRESET_FULL_RECT)
		add_child(_backdrop)
	_backdrop.color = COL_BACKDROP

	_build_pause_card()
	_build_controls_reference_card()


func _build_pause_card() -> void:
	var center := CenterContainer.new()
	center.set_anchors_preset(Control.PRESET_FULL_RECT)
	_backdrop.add_child(center)

	_menu_card = PanelContainer.new()
	_menu_card.name = "PauseCard"
	_menu_card.custom_minimum_size = Vector2(390, 0)
	_menu_card.add_theme_stylebox_override("panel", _make_panel_style(COL_PANEL, COL_GOLD_DIM, 3))
	center.add_child(_menu_card)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 10)
	_menu_card.add_child(vbox)

	var kicker := Label.new()
	kicker.text = "ORDER 66  •  FALL OF THE TEMPLE"
	kicker.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	kicker.add_theme_font_size_override("font_size", 11)
	kicker.add_theme_color_override("font_color", COL_CYAN)
	vbox.add_child(kicker)

	var title := Label.new()
	title.text = "PAUSED"
	title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	title.add_theme_font_size_override("font_size", 28)
	title.add_theme_color_override("font_color", COL_GOLD)
	vbox.add_child(title)

	vbox.add_child(_make_divider())

	_btn_resume = _make_menu_btn("Resume", COL_GOLD)
	_btn_resume.pressed.connect(close_pause)
	vbox.add_child(_btn_resume)

	_btn_customize = _make_menu_btn("Customize Appearance", COL_CYAN)
	_btn_customize.pressed.connect(_on_customize_pressed)
	vbox.add_child(_btn_customize)

	_btn_controls = _make_menu_btn("Controls Reference", COL_BLUE_501)
	_btn_controls.pressed.connect(_show_controls_card)
	vbox.add_child(_btn_controls)

	_vr_box = VBoxContainer.new()
	_vr_box.name = "VRSettingsSection"
	_vr_box.add_theme_constant_override("separation", 6)
	_vr_box.visible = XRManager.is_vr_active()
	vbox.add_child(_vr_box)

	_vr_box.add_child(_make_divider())
	var vr_hdr := Label.new()
	vr_hdr.text = "VR SETTINGS"
	vr_hdr.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	vr_hdr.add_theme_font_size_override("font_size", 11)
	vr_hdr.add_theme_color_override("font_color", COL_CYAN)
	_vr_box.add_child(vr_hdr)

	_btn_vr_turn = _make_menu_btn("Turn Mode: %s" % GameConfig.vr_turn_mode.to_upper(), COL_CYAN)
	_btn_vr_turn.pressed.connect(_on_toggle_vr_turn)
	_vr_box.add_child(_btn_vr_turn)

	_btn_vr_vig = _make_menu_btn("Comfort Vignette: %s" % ("ON" if GameConfig.vr_comfort_vignette else "OFF"), COL_CYAN)
	_btn_vr_vig.pressed.connect(_on_toggle_vr_vignette)
	_vr_box.add_child(_btn_vr_vig)

	_btn_vr_recenter = _make_menu_btn("Recenter View", COL_GOLD_DIM)
	_btn_vr_recenter.pressed.connect(func(): XRManager.recenter_view())
	_vr_box.add_child(_btn_vr_recenter)

	_btn_vr_exit = _make_menu_btn("Exit VR Mode", COL_GOLD_DIM)
	_btn_vr_exit.pressed.connect(func(): XRManager.exit_vr(); _vr_box.visible = false)
	_vr_box.add_child(_btn_vr_exit)

	vbox.add_child(_make_divider())

	_btn_main_menu = _make_menu_btn("Return to Main Menu", COL_GOLD_DIM)
	_btn_main_menu.pressed.connect(_on_main_menu_pressed)
	vbox.add_child(_btn_main_menu)

	_btn_quit = _make_menu_btn("Quit", Color(0.86, 0.30, 0.22, 0.90))
	_btn_quit.pressed.connect(_on_quit_pressed)
	vbox.add_child(_btn_quit)


func _build_controls_reference_card() -> void:
	_controls_card = PanelContainer.new()
	_controls_card.name = "ControlsReferenceCard"
	_controls_card.visible = false
	_controls_card.set_anchors_preset(Control.PRESET_FULL_RECT)
	_controls_card.offset_left = 96.0
	_controls_card.offset_top = 42.0
	_controls_card.offset_right = -96.0
	_controls_card.offset_bottom = -42.0
	_controls_card.add_theme_stylebox_override("panel", _make_panel_style(COL_PANEL, COL_GOLD, 3))
	_backdrop.add_child(_controls_card)

	var outer := VBoxContainer.new()
	outer.add_theme_constant_override("separation", 12)
	_controls_card.add_child(outer)

	var head := HBoxContainer.new()
	outer.add_child(head)

	var title := Label.new()
	title.text = "CONTROLS REFERENCE  —  DUALSHOCK 4 & KEYBOARD / MOUSE"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.add_theme_font_size_override("font_size", 18)
	title.add_theme_color_override("font_color", COL_GOLD)
	head.add_child(title)

	_btn_controls_back = _make_menu_btn("Back", COL_CYAN)
	_btn_controls_back.custom_minimum_size = Vector2(120, 34)
	_btn_controls_back.pressed.connect(_show_main_pause_card)
	head.add_child(_btn_controls_back)

	outer.add_child(_make_divider())

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	outer.add_child(scroll)

	var cols := HBoxContainer.new()
	cols.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	cols.add_theme_constant_override("separation", 26)
	scroll.add_child(cols)

	var left_col := VBoxContainer.new()
	left_col.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	left_col.add_theme_constant_override("separation", 6)
	cols.add_child(left_col)

	var right_col := VBoxContainer.new()
	right_col.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	right_col.add_theme_constant_override("separation", 6)
	cols.add_child(right_col)

	_add_control_table(left_col, "SHARED CONTROLS", COL_CYAN, [
		["Move", "Left Stick", "WASD"],
		["Look", "Right Stick", "Mouse"],
		["Sprint Toggle", "L3 (Left Stick Click)", "Left Shift"],
		["Center Camera", "R3 (Right Stick Click)", "C"],
		["Pause / Controls", "Options", "Escape"],
	])

	left_col.add_child(_make_divider())

	_add_control_table(left_col, "JEDI CONTROLS (THIRD-PERSON)", COL_GOLD, [
		["Force Jump (hold higher)", "X (Cross)", "Space"],
		["Light Attack (3 hits to kill)", "Square", "Left Mouse Button"],
		["Heavy Attack (1 hit to kill)", "Triangle", "Q"],
		["Dodge (directional i-frames)", "Circle", "Left Alt"],
		["Defend / Timed Perfect Deflect", "L1", "RMB (hold) / E"],
		["Force Grab (hold; both sticks steer)", "L2", "F (hold)"],
		["Force Push (hold to charge)", "R2", "G (hold/release)"],
		["Force Pull (near -> Hold -> Stab/Throw)", "R1", "R"],
	])

	_add_control_table(right_col, "CLONE TROOPER CONTROLS (TPV / FPV)", COL_BLUE_501, [
		["Toggle First / Third Person", "D-Pad Down", "V"],
		["Aim / Zoom", "L2", "Right Mouse Button"],
		["Fire DC-15S", "R2", "Left Mouse Button"],
		["Take Cover (Division-style)", "R1", "E"],
		["Vault Low / Climb Tall (up to 2m)", "X (Cross)", "Space"],
		["Dodge Roll (tap) / Crouch (hold >= 0.25s)", "Circle", "Alt (roll) / Ctrl (crouch)"],
		["Melee Bash", "Square", "F"],
		["Toggle Tactical Flashlight", "Triangle", "T"],
	])

	right_col.add_child(_make_divider())

	var deflect_note := Label.new()
	deflect_note.text = "Blaster Deflect Rule:\n• Holding L1 forces defensive walk speed and deflects frontal blaster bolts at safe non-lethal angles.\n• Pressing L1 within 0.22s before impact performs a Perfect Deflect, reflecting the bolt straight back at the Trooper who fired it."
	deflect_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	deflect_note.add_theme_font_size_override("font_size", 12)
	deflect_note.add_theme_color_override("font_color", COL_MUTED)
	right_col.add_child(deflect_note)

	var match_note := Label.new()
	match_note.text = "\nMatch Rules:\n• 4 Jedi vs 28 501st Phase II Clone Troopers (6 selectable legion skins).\n• Fallen Jedi respawn as 501st Troopers (3.0s). Fallen Troopers respawn as 501st Troopers (4.0s).\n• 501st wins when all 4 Jedi fall. Jedi win when more than 50 Troopers fall."
	match_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	match_note.add_theme_font_size_override("font_size", 12)
	match_note.add_theme_color_override("font_color", COL_MUTED)
	right_col.add_child(match_note)


func _add_control_table(parent: VBoxContainer, title: String, accent: Color, rows: Array) -> void:
	var header := Label.new()
	header.text = title
	header.add_theme_font_size_override("font_size", 14)
	header.add_theme_color_override("font_color", accent)
	parent.add_child(header)

	var col_hdr := HBoxContainer.new()
	parent.add_child(col_hdr)
	for pair in [["ACTION", 0, HORIZONTAL_ALIGNMENT_LEFT], ["DUALSHOCK 4", 150, HORIZONTAL_ALIGNMENT_RIGHT], ["KB / MOUSE", 145, HORIZONTAL_ALIGNMENT_RIGHT]]:
		var lbl := Label.new()
		lbl.text = str(pair[0])
		if int(pair[1]) == 0:
			lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		else:
			lbl.custom_minimum_size = Vector2(int(pair[1]), 0)
		lbl.horizontal_alignment = pair[2]
		lbl.add_theme_font_size_override("font_size", 10)
		lbl.add_theme_color_override("font_color", COL_MUTED)
		col_hdr.add_child(lbl)

	for r in rows:
		var line := HBoxContainer.new()
		line.add_theme_constant_override("separation", 8)
		parent.add_child(line)

		var l_act := Label.new()
		l_act.text = str(r[0])
		l_act.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		l_act.add_theme_font_size_override("font_size", 12)
		l_act.add_theme_color_override("font_color", COL_TEXT)
		line.add_child(l_act)

		var l_ds4 := Label.new()
		l_ds4.text = str(r[1])
		l_ds4.custom_minimum_size = Vector2(150, 0)
		l_ds4.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
		l_ds4.add_theme_font_size_override("font_size", 12)
		l_ds4.add_theme_color_override("font_color", COL_GOLD)
		line.add_child(l_ds4)

		var l_kb := Label.new()
		l_kb.text = str(r[2])
		l_kb.custom_minimum_size = Vector2(145, 0)
		l_kb.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
		l_kb.add_theme_font_size_override("font_size", 12)
		l_kb.add_theme_color_override("font_color", COL_CYAN)
		line.add_child(l_kb)


# ------------------------------------------------------------------------------
# Actions & Sub-Panels
# ------------------------------------------------------------------------------

func _show_main_pause_card() -> void:
	_menu_card.visible = true
	_controls_card.visible = false
	if _vr_box != null:
		_vr_box.visible = XRManager.is_vr_active()
	if is_instance_valid(_btn_resume):
		_btn_resume.grab_focus()


func _on_toggle_vr_turn() -> void:
	GameConfig.vr_turn_mode = "smooth" if GameConfig.vr_turn_mode == "snap" else "snap"
	GameConfig.save_profile()
	if is_instance_valid(_btn_vr_turn):
		_btn_vr_turn.text = "Turn Mode: %s" % GameConfig.vr_turn_mode.to_upper()


func _on_toggle_vr_vignette() -> void:
	GameConfig.vr_comfort_vignette = not GameConfig.vr_comfort_vignette
	GameConfig.save_profile()
	if is_instance_valid(_btn_vr_vig):
		_btn_vr_vig.text = "Comfort Vignette: %s" % ("ON" if GameConfig.vr_comfort_vignette else "OFF")


func _show_controls_card() -> void:
	_menu_card.visible = false
	_controls_card.visible = true
	if is_instance_valid(_btn_controls_back):
		_btn_controls_back.grab_focus()


func _on_customize_pressed() -> void:
	if not ResourceLoader.exists(CUSTOMIZER_SCENE):
		return
	var packed := load(CUSTOMIZER_SCENE) as PackedScene
	if packed == null:
		return
	_close_customizer_overlay()
	_menu_card.visible = false
	_controls_card.visible = false

	_customizer_overlay = packed.instantiate() as Control
	_customizer_overlay.process_mode = Node.PROCESS_MODE_ALWAYS
	if "embedded_mode" in _customizer_overlay:
		_customizer_overlay.set("embedded_mode", true)
	if _customizer_overlay.has_method("set_mode") and _is_live_player_trooper():
		_customizer_overlay.call("set_mode", "trooper")
	if _customizer_overlay.has_signal("closed"):
		_customizer_overlay.connect("closed", _on_customizer_closed)
	_backdrop.add_child(_customizer_overlay)


func _is_live_player_trooper() -> bool:
	for lvl in get_tree().get_nodes_in_group("temple_level"):
		if lvl.has_method("get_player_node"):
			var p: Variant = lvl.call("get_player_node")
			if p is Node and is_instance_valid(p):
				return (p as Node).is_in_group("trooper")
	return GameConfig.preferred_team == "trooper"


func _on_customizer_closed(_saved: bool) -> void:
	_close_customizer_overlay()
	var levels := get_tree().get_nodes_in_group("temple_level")
	for lvl in levels:
		if lvl.has_method("refresh_player_jedi_appearance"):
			lvl.call("refresh_player_jedi_appearance")
		if lvl.has_method("refresh_player_trooper_appearance"):
			lvl.call("refresh_player_trooper_appearance")
	_show_main_pause_card()


func _close_customizer_overlay() -> void:
	if is_instance_valid(_customizer_overlay):
		_customizer_overlay.queue_free()
		_customizer_overlay = null


func _on_main_menu_pressed() -> void:
	get_tree().paused = false
	NetworkManager.close_session()
	get_tree().change_scene_to_file(MAIN_MENU_SCENE)


func _on_quit_pressed() -> void:
	get_tree().paused = false
	NetworkManager.close_session()
	get_tree().quit()


# ------------------------------------------------------------------------------
# Styling Helpers
# ------------------------------------------------------------------------------

func _make_panel_style(bg: Color, border: Color, left_bar: int) -> StyleBoxFlat:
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
	sb.content_margin_left = 22
	sb.content_margin_right = 22
	sb.content_margin_top = 20
	sb.content_margin_bottom = 20
	return sb


func _make_menu_btn(txt: String, accent: Color) -> Button:
	var btn := Button.new()
	btn.text = txt
	btn.custom_minimum_size = Vector2(0, 42)
	btn.focus_mode = Control.FOCUS_ALL
	btn.add_theme_font_size_override("font_size", 15)
	btn.add_theme_color_override("font_color", COL_TEXT)
	btn.add_theme_color_override("font_hover_color", Color.WHITE)
	btn.add_theme_color_override("font_focus_color", COL_GOLD)
	btn.add_theme_stylebox_override("normal", _make_btn_style(COL_CARD, Color(accent.r, accent.g, accent.b, 0.62), 3))
	btn.add_theme_stylebox_override("hover", _make_btn_style(COL_HOVER, accent, 4))
	btn.add_theme_stylebox_override("focus", _make_btn_style(COL_HOVER, COL_GOLD, 4))
	return btn


func _make_btn_style(bg: Color, border: Color, left_bar: int) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.border_width_left = left_bar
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


func _make_divider() -> ColorRect:
	var d := ColorRect.new()
	d.custom_minimum_size = Vector2(0, 1)
	d.color = Color(0.76, 0.62, 0.32, 0.25)
	return d
