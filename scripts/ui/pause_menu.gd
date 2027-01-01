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
var _settings_card: PanelContainer
var _explore_debug_card: PanelContainer
var _dojo_trials_card: PanelContainer
var _customizer_overlay: Control = null

var _btn_resume: Button
var _btn_campaign_restart: Button
var _btn_dojo_trials: Button
var _btn_explore_debug: Button
var _btn_dojo_back: Button
var _btn_dojo_restart: Button
var _btn_dojo_prev: Button
var _btn_dojo_next: Button
var _btn_dojo_launch: Button
var _btn_dojo_endless: Button
var _btn_dojo_jarjar_boss: Button
var _lbl_dojo_status: Label
var _lbl_dojo_selected: Label
var _dojo_selected_stage: int = 1
var _btn_customize: Button
var _btn_settings: Button
var _btn_controls: Button
var _btn_main_menu: Button
var _btn_quit: Button
var _btn_controls_back: Button
var _btn_settings_back: Button
var _btn_debug_back: Button
var _btn_dbg_switch_team: Button
var _btn_dbg_spawn_dummy: Button
var _btn_dbg_spawn_combat: Button
var _btn_dbg_spawn_jedi: Button
var _btn_dbg_toggle_immortal: Button
var _btn_dbg_refill: Button
var _btn_dbg_clear: Button
var _lbl_dbg_status: Label
var _explore_infinite_hp: bool = true
var _lbl_controls_match_note: Label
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
var _set_chk_auto_shoulder_cover: CheckButton
var _set_chk_shoulder_memory: CheckButton
var _set_chk_target_lock_auto: CheckButton
var _set_opt_target_lock_mode: OptionButton
var _set_opt_cover_move_mode: OptionButton
var _set_chk_precision_evade_slowmo: CheckButton
var _set_sld_vr_haptic: HSlider
var _set_lbl_vr_haptic: Label
var _controls_rebind_panel: ControlsRebindPanel = null
var _btn_vr_saber_hold: Button
var _btn_vr_two_hand: Button
var _style_cache: Dictionary = {}
var _vr_box: VBoxContainer
var _mp_info_lbl: Label
var _btn_vr_loco: Button
var _btn_vr_seated: Button
var _btn_vr_turn: Button
var _btn_vr_snap: Button
var _btn_vr_hand: Button
var _btn_vr_swap_sticks: Button
var _btn_vr_vig: Button
var _sld_vr_height: HSlider
var _lbl_vr_height: Label
var _sld_vr_pitch: HSlider
var _lbl_vr_pitch: Label
var _sld_vr_haptic: HSlider
var _lbl_vr_haptic: Label
var _btn_vr_recenter: Button
var _btn_vr_exit: Button
var _spatial_ui: VRSpatialUI = null


func _ready() -> void:
	layer = 20
	process_mode = Node.PROCESS_MODE_ALWAYS
	add_to_group("pause_menu")
	_build_ui()
	_backdrop.visible = false
	if not MatchManager.match_ended.is_connected(_on_match_ended_close):
		MatchManager.match_ended.connect(_on_match_ended_close)
	if not XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.connect(_on_vr_state_changed)


func _exit_tree() -> void:
	GameConfig.set_gameplay_input_blocked(false, "pause_menu")
	if MatchManager.match_ended.is_connected(_on_match_ended_close):
		MatchManager.match_ended.disconnect(_on_match_ended_close)
	if XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.disconnect(_on_vr_state_changed)
	_teardown_vr_pause_panel()


func _on_vr_state_changed(active: bool) -> void:
	if _vr_box != null and is_instance_valid(_vr_box):
		_vr_box.visible = active
	if not active:
		_teardown_vr_pause_panel()
	elif _is_open:
		_show_vr_pause_panel()


func _teardown_vr_pause_panel() -> void:
	if _spatial_ui != null and is_instance_valid(_spatial_ui):
		_spatial_ui.visible = false
	if is_instance_valid(_backdrop) and _backdrop.get_parent() != self:
		if _backdrop.get_parent() != null:
			_backdrop.get_parent().remove_child(_backdrop)
		add_child(_backdrop)
		_backdrop.set_anchors_preset(Control.PRESET_FULL_RECT)
		_backdrop.offset_left = 0.0
		_backdrop.offset_top = 0.0
		_backdrop.offset_right = 0.0
		_backdrop.offset_bottom = 0.0
	if _spatial_ui != null and is_instance_valid(_spatial_ui):
		_spatial_ui.queue_free()
		_spatial_ui = null


func _on_exit_vr_pressed() -> void:
	_teardown_vr_pause_panel()
	XRManager.exit_vr()
	if _vr_box != null and is_instance_valid(_vr_box):
		_vr_box.visible = false


func _on_match_ended_close(_w: String, _r: String) -> void:
	if _is_open:
		close_pause()


func _notification(what: int) -> void:
	if what == NOTIFICATION_APPLICATION_FOCUS_OUT and not _is_open:
		if DisplayServer.get_name() != "headless" and not NetworkManager.is_online and not XRManager.is_vr_active() and (MatchManager.match_active or GameConfig.is_sandbox_mode() or GameConfig.is_dojo_mode() or GameConfig.is_campaign_mode()):
			open_pause()


func _unhandled_input(event: InputEvent) -> void:
	if not (event.is_action_pressed("pause") or event.is_action_pressed("ui_cancel")):
		return
	# Do not open pause menu over the Match End Victory/Defeat screen
	if not MatchManager.match_active and not MatchManager.winner.is_empty():
		return

	if is_instance_valid(_customizer_overlay):
		# Let customizer handle Escape/Options save-and-close
		return

	if _is_open and ((is_instance_valid(_controls_card) and _controls_card.visible) or (is_instance_valid(_settings_card) and _settings_card.visible) or (is_instance_valid(_explore_debug_card) and _explore_debug_card.visible) or (is_instance_valid(_dojo_trials_card) and _dojo_trials_card.visible)):
		if is_instance_valid(_controls_card) and _controls_card.visible and is_instance_valid(_controls_rebind_panel) and _controls_rebind_panel.is_capturing():
			_controls_rebind_panel.cancel_capture()
			_mark_input_handled()
			return
		if is_instance_valid(_settings_card) and _settings_card.visible:
			GameConfig.save_settings()
		_show_main_pause_card()
		_mark_input_handled()
		return

	if event.is_action_pressed("ui_cancel") and not _is_open:
		return

	toggle_pause()
	_mark_input_handled()


func _mark_input_handled() -> void:
	var _vp := get_viewport()
	if is_inside_tree() and _vp != null:
		_vp.set_input_as_handled()


func toggle_pause() -> void:
	if _is_open:
		close_pause()
	else:
		open_pause()


func open_pause() -> void:
	_is_open = true
	Engine.time_scale = 1.0
	_backdrop.visible = true
	GameConfig.set_gameplay_input_blocked(true, "pause_menu")
	_refresh_mp_info()
	if is_instance_valid(_lbl_controls_match_note):
		_lbl_controls_match_note.text = _format_controls_match_note()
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
	if is_instance_valid(_controls_rebind_panel) and _controls_rebind_panel.is_capturing():
		_controls_rebind_panel.cancel_capture(false)
	_close_customizer_overlay()
	_hide_vr_pause_panel()
	_backdrop.visible = false
	GameConfig.set_gameplay_input_blocked(false, "pause_menu")
	get_tree().paused = false
	if DisplayServer.get_name() != "headless" and (MatchManager.match_active or GameConfig.is_sandbox_mode() or GameConfig.is_dojo_mode() or GameConfig.is_campaign_mode()):
		var keep_cursor := false
		var camp_lvl := get_tree().get_first_node_in_group("campaign_level") if get_tree() != null else null
		if is_instance_valid(camp_lvl) and camp_lvl.has_method("get_forge_state"):
			var fs: Dictionary = camp_lvl.call("get_forge_state") as Dictionary
			if str(fs.get("phase", "")) == "FORGE_ACTIVE":
				keep_cursor = true
		Input.mouse_mode = Input.MOUSE_MODE_VISIBLE if keep_cursor else Input.MOUSE_MODE_CAPTURED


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
	var rig := lvl2.get_node_or_null("VRPlayerRig") as Node3D if is_instance_valid(lvl2) else null
	if is_instance_valid(rig) and rig.has_method("get_left_controller") and rig.has_method("get_right_controller"):
		var lc_raw: Variant = rig.call("get_left_controller")
		var rc_raw: Variant = rig.call("get_right_controller")
		var lc: XRController3D = (lc_raw as XRController3D) if (is_instance_valid(lc_raw) and lc_raw is XRController3D) else null
		var rc: XRController3D = (rc_raw as XRController3D) if (is_instance_valid(rc_raw) and rc_raw is XRController3D) else null
		_spatial_ui.set_controllers(lc, rc)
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
	_backdrop.mouse_filter = Control.MOUSE_FILTER_STOP

	_build_pause_card()
	_build_explore_debug_card()
	_build_dojo_trials_card()
	_build_settings_card()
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

	_mp_info_lbl = Label.new()
	_mp_info_lbl.name = "MultiplayerInfoLabel"
	_mp_info_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_mp_info_lbl.add_theme_font_size_override("font_size", 11)
	_mp_info_lbl.add_theme_color_override("font_color", COL_CYAN)
	_mp_info_lbl.visible = false
	vbox.add_child(_mp_info_lbl)

	vbox.add_child(_make_divider())

	_btn_resume = _make_menu_btn("Resume", COL_GOLD)
	_btn_resume.pressed.connect(close_pause)
	vbox.add_child(_btn_resume)

	_btn_campaign_restart = _make_menu_btn("Restart Campaign Chapter", COL_GOLD)
	_btn_campaign_restart.name = "CampaignRestartButton"
	_btn_campaign_restart.visible = false
	_btn_campaign_restart.pressed.connect(_on_campaign_restart_pressed)
	vbox.add_child(_btn_campaign_restart)

	_btn_dojo_trials = _make_menu_btn("Dojo Trials & Endless", COL_GOLD)
	_btn_dojo_trials.name = "DojoTrialsButton"
	_btn_dojo_trials.visible = false
	_btn_dojo_trials.pressed.connect(_show_dojo_trials_card)
	vbox.add_child(_btn_dojo_trials)

	_btn_explore_debug = _make_menu_btn("Spawn & Debug Sandbox", COL_GOLD)
	_btn_explore_debug.name = "ExploreDebugButton"
	_btn_explore_debug.visible = false
	_btn_explore_debug.pressed.connect(_show_explore_debug_card)
	vbox.add_child(_btn_explore_debug)

	_btn_customize = _make_menu_btn("Customize Appearance", COL_CYAN)
	_btn_customize.pressed.connect(_on_customize_pressed)
	vbox.add_child(_btn_customize)

	_btn_settings = _make_menu_btn("Settings", COL_CYAN)
	_btn_settings.pressed.connect(_show_settings_card)
	vbox.add_child(_btn_settings)

	_btn_controls = _make_menu_btn("Controls & Keybindings", COL_BLUE_501)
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

	var vr_scroll := ScrollContainer.new()
	vr_scroll.name = "VRSettingsScroll"
	vr_scroll.custom_minimum_size = Vector2(0, 210)
	vr_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	vr_scroll.follow_focus = true
	_vr_box.add_child(vr_scroll)

	var vr_list := VBoxContainer.new()
	vr_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vr_list.add_theme_constant_override("separation", 6)
	vr_scroll.add_child(vr_list)

	_btn_vr_loco = _make_menu_btn("Locomotion: %s" % GameConfig.vr_locomotion_mode.to_upper(), COL_GOLD)
	_btn_vr_loco.pressed.connect(_on_cycle_vr_locomotion)
	vr_list.add_child(_btn_vr_loco)

	_btn_vr_turn = _make_menu_btn("Turn Mode: %s" % GameConfig.vr_turn_mode.to_upper(), COL_CYAN)
	_btn_vr_turn.pressed.connect(_on_toggle_vr_turn)
	vr_list.add_child(_btn_vr_turn)

	_btn_vr_snap = _make_menu_btn("Snap Angle: %d°" % int(roundf(GameConfig.vr_snap_angle_deg)), COL_CYAN)
	_btn_vr_snap.pressed.connect(_on_cycle_vr_snap_angle)
	vr_list.add_child(_btn_vr_snap)

	_btn_vr_seated = _make_menu_btn("Seated Mode: %s" % ("ON (+0.38m)" if GameConfig.vr_seated_mode else "OFF"), COL_CYAN)
	_btn_vr_seated.pressed.connect(_on_toggle_vr_seated)
	vr_list.add_child(_btn_vr_seated)

	_btn_vr_hand = _make_menu_btn("Dominant Hand: %s" % ("LEFT" if GameConfig.is_left_handed() else "RIGHT"), COL_CYAN)
	_btn_vr_hand.name = "VRDominantHandButton"
	_btn_vr_hand.pressed.connect(_on_toggle_vr_hand)
	vr_list.add_child(_btn_vr_hand)

	_btn_vr_swap_sticks = _make_menu_btn("VR Sticks: %s" % ("SWAPPED (R-Move)" if GameConfig.vr_swap_sticks else "STANDARD (L-Move)"), COL_CYAN)
	_btn_vr_swap_sticks.name = "VRSwapSticksButton"
	_btn_vr_swap_sticks.pressed.connect(_on_toggle_vr_swap_sticks)
	vr_list.add_child(_btn_vr_swap_sticks)

	var h_row := _add_slider_value_row(vr_list, "Height Offset", -0.40, 0.60, 0.02, func(v: float):
		GameConfig.vr_height_offset = v
		if is_instance_valid(_lbl_vr_height):
			_lbl_vr_height.text = "%+.2f" % v
		GameConfig.save_profile())
	_sld_vr_height = h_row["slider"] as HSlider
	_lbl_vr_height = h_row["label"] as Label

	var p_row := _add_slider_value_row(vr_list, "Saber Pitch", -45.0, 45.0, 1.0, func(v: float):
		GameConfig.vr_saber_pitch_deg = v
		if is_instance_valid(_lbl_vr_pitch):
			_lbl_vr_pitch.text = "%+.0f°" % v
		GameConfig.save_profile())
	_sld_vr_pitch = p_row["slider"] as HSlider
	_lbl_vr_pitch = p_row["label"] as Label

	var hap_row := _add_slider_value_row(vr_list, "Haptic Strength", GameConfig.VR_HAPTIC_STRENGTH_RANGE.x, GameConfig.VR_HAPTIC_STRENGTH_RANGE.y, 0.05, func(v: float):
		GameConfig.vr_haptic_strength = v
		if is_instance_valid(_lbl_vr_haptic):
			_lbl_vr_haptic.text = "%d%%" % int(roundf(v * 100.0))
		GameConfig.apply_settings()
		GameConfig.save_settings()
		_refresh_settings_ui())
	_sld_vr_haptic = hap_row["slider"] as HSlider
	_sld_vr_haptic.name = "VRQuickHapticStrengthSlider"
	_lbl_vr_haptic = hap_row["label"] as Label

	_btn_vr_vig = _make_menu_btn("Comfort Vignette: %s" % GameConfig.vr_vignette_strength.to_upper(), COL_CYAN)
	_btn_vr_vig.pressed.connect(_on_toggle_vr_vignette)
	vr_list.add_child(_btn_vr_vig)

	_btn_vr_saber_hold = _make_menu_btn("Saber Hold: %s" % ("PERSISTENT" if GameConfig.vr_saber_grip_mode == "persistent" else "HOLD GRIP"), COL_GOLD)
	_btn_vr_saber_hold.pressed.connect(_on_toggle_vr_saber_hold)
	vr_list.add_child(_btn_vr_saber_hold)

	_btn_vr_two_hand = _make_menu_btn("2H Saber: %s" % ("TOGGLE" if GameConfig.vr_two_hand_mode == "toggle" else "HOLD OFF-GRIP"), COL_CYAN)
	_btn_vr_two_hand.pressed.connect(_on_toggle_vr_two_hand)
	vr_list.add_child(_btn_vr_two_hand)

	_btn_vr_recenter = _make_menu_btn("Recenter View", COL_GOLD_DIM)
	_btn_vr_recenter.pressed.connect(func(): XRManager.recenter_view())
	vr_list.add_child(_btn_vr_recenter)

	_btn_vr_exit = _make_menu_btn("Exit VR Mode", COL_GOLD_DIM)
	_btn_vr_exit.pressed.connect(_on_exit_vr_pressed)
	vr_list.add_child(_btn_vr_exit)

	vbox.add_child(_make_divider())

	_btn_main_menu = _make_menu_btn("Return to Main Menu", COL_GOLD_DIM)
	_btn_main_menu.pressed.connect(_on_main_menu_pressed)
	vbox.add_child(_btn_main_menu)

	_btn_quit = _make_menu_btn("Quit", Color(0.86, 0.30, 0.22, 0.90))
	_btn_quit.pressed.connect(_on_quit_pressed)
	vbox.add_child(_btn_quit)

	var pad_hint := Label.new()
	pad_hint.text = "X / Enter: Confirm   ·   O / Esc: Back"
	pad_hint.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	pad_hint.add_theme_font_size_override("font_size", 11)
	pad_hint.add_theme_color_override("font_color", COL_MUTED)
	vbox.add_child(pad_hint)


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
	title.text = "CONTROLS & KEYBINDINGS  —  KB/MOUSE · GAMEPAD · VR"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.add_theme_font_size_override("font_size", 18)
	title.add_theme_color_override("font_color", COL_GOLD)
	head.add_child(title)

	_btn_controls_back = _make_menu_btn("Back", COL_CYAN)
	_btn_controls_back.custom_minimum_size = Vector2(120, 34)
	_btn_controls_back.pressed.connect(_show_main_pause_card)
	head.add_child(_btn_controls_back)

	outer.add_child(_make_divider())

	_controls_rebind_panel = ControlsRebindPanel.new()
	_controls_rebind_panel.name = "ControlsRebindPanel"
	_controls_rebind_panel.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_controls_rebind_panel.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	outer.add_child(_controls_rebind_panel)
	_controls_rebind_panel.register_protected_control(_btn_controls_back)

	_lbl_controls_match_note = Label.new()
	_lbl_controls_match_note.name = "ControlsMatchNoteLabel"
	_lbl_controls_match_note.text = _format_controls_match_note()
	_lbl_controls_match_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_lbl_controls_match_note.add_theme_font_size_override("font_size", 11)
	_lbl_controls_match_note.add_theme_color_override("font_color", COL_MUTED)
	outer.add_child(_lbl_controls_match_note)


func _get_match_constant_float(const_name: String, fallback: float) -> float:
	if MatchManager == null:
		return fallback
	var scr: Script = MatchManager.get_script() as Script
	if scr != null:
		var cmap: Dictionary = scr.get_script_constant_map()
		if cmap.has(const_name):
			var raw: Variant = cmap[const_name]
			if typeof(raw) == TYPE_FLOAT or typeof(raw) == TYPE_INT:
				return float(raw)
	return fallback


func _get_match_constant_int(const_name: String, fallback: int) -> int:
	if MatchManager == null:
		return fallback
	var scr: Script = MatchManager.get_script() as Script
	if scr != null:
		var cmap: Dictionary = scr.get_script_constant_map()
		if cmap.has(const_name):
			var raw: Variant = cmap[const_name]
			if typeof(raw) == TYPE_INT or typeof(raw) == TYPE_FLOAT:
				return int(raw)
	return fallback


func _get_live_jedi_respawn_time() -> float:
	if MatchManager != null and MatchManager.has_method("get_jedi_respawn_time"):
		return float(MatchManager.call("get_jedi_respawn_time"))
	return _get_match_constant_float("JEDI_RESPAWN_DELAY", 1.5)


func _get_live_jedi_reinforce_respawn_time() -> float:
	if MatchManager != null and MatchManager.has_method("get_jedi_reinforce_respawn_time"):
		return float(MatchManager.call("get_jedi_reinforce_respawn_time"))
	return _get_match_constant_float("JEDI_REINFORCE_RESPAWN_DELAY", 5.0)


func _get_live_trooper_respawn_time() -> float:
	if MatchManager != null and MatchManager.has_method("get_trooper_respawn_time"):
		return float(MatchManager.call("get_trooper_respawn_time"))
	return _get_match_constant_float("TROOPER_RESPAWN_DELAY", 1.5)


func _format_dual_binding(action_name: String, fallback: String) -> String:
	var inp := get_node_or_null("/root/InputSetup")
	if inp == null or not inp.has_method("get_action_binding_label"):
		return fallback
	var kb: String = str(inp.call("get_action_binding_label", action_name, false))
	var pad: String = str(inp.call("get_action_binding_label", action_name, true))
	var parts := PackedStringArray()
	if not kb.is_empty() and kb != "Unbound":
		parts.append(kb)
	if not pad.is_empty() and pad != "Unbound":
		parts.append(pad)
	return " / ".join(parts) if not parts.is_empty() else "Unbound"


func _format_controls_match_note() -> String:
	if GameConfig.is_campaign_mode():
		return "Single-Player Padawan Campaign (VR & Desktop): Forge your lightsaber with Professor Huyang, survive Order 66 in the burning Temple, pilot the Eta-2 Interceptor, escape the Venator in an ARC-170, and confront the Sith shadow on Naboo."
	if GameConfig.is_dojo_mode():
		return "Lightsaber Dojo Sanctuary: Deflect Marksman-H Training Remote bolts back at the orbs, clash blades with Sparring Duelists, and hurl perimeter Power Cells with Telekinesis. Tap the floating Holocron with your lightsaber or hand (E / Enter on Desktop) to start each Trial, or select any Trial / Endless Mode in 'Dojo Trials & Endless'."
	if GameConfig.is_debug_mode():
		var swap_bind := _format_dual_binding("debug_swap_team", "F6 / Share / Back")
		return "Debug Hangar Sandbox: Starfighter Hangar test bay with 3 infinite-health 501st Clones + 1 sparring Jedi. Press %s anytime to switch between Jedi and Clone Trooper." % swap_bind
	if GameConfig.is_explore_mode():
		var swap_bind := _format_dual_binding("debug_swap_team", "F6 / Share / Back")
		return "Explore Sandbox Mode: Open 'Spawn & Debug Sandbox' in the Pause Menu to switch teams, spawn dummy/combat Troopers or sparring Jedi, toggle infinite HP, or clear spawns. Press %s anytime to swap teams live." % swap_bind
	var jedi_conv_sec: float = _get_live_jedi_respawn_time()
	var jedi_reinf_sec: float = _get_live_jedi_reinforce_respawn_time()
	var trooper_sec: float = _get_live_trooper_respawn_time()
	var reinf_pool: int = MatchManager.jedi_max_reinforcements if (MatchManager != null and MatchManager.match_active) else _get_match_constant_int("DEFAULT_JEDI_REINFORCEMENTS", 4)
	var kill_tgt: int = MatchManager.kill_target if (MatchManager != null and MatchManager.match_active and MatchManager.kill_target > 0) else GameConfig.trooper_kill_target
	var is_knightfall: bool = (MatchManager != null and MatchManager.is_knightfall) or GameConfig.is_knightfall_mode()
	if is_knightfall:
		var sec_count: int = MatchManager.knightfall_sectors.size() if (MatchManager != null and not MatchManager.knightfall_sectors.is_empty()) else 3
		var sec_detail: String = ""
		if MatchManager != null and MatchManager.match_active and MatchManager.is_knightfall:
			var active_sec: Dictionary = MatchManager.get_active_knightfall_sector()
			var sec_name: String = str(active_sec.get("name", ""))
			if not sec_name.is_empty():
				sec_detail = " · Sector %d/%d: %s" % [mini(MatchManager.knightfall_phase + 1, sec_count), sec_count, sec_name]
		return "Operation Knightfall (%d-Sector Siege%s): 4 Jedi (+%d shared reinforcements, %.1fs Jedi respawn) vs %d 501st Clones (%.1fs respawn). Once reinforcements are spent, fallen Jedi convert to Troopers (%.1fs). 501st wins by seizing all sectors or eliminating all Jedi; Jedi win at %d eliminations." % [
			sec_count,
			sec_detail,
			reinf_pool,
			jedi_reinf_sec,
			GameConfig.trooper_count,
			trooper_sec,
			jedi_conv_sec,
			kill_tgt,
		]
	return "Match Rules: 4 Jedi (+%d shared reinforcements, %.1fs Jedi respawn) vs %d 501st Phase II Clones (%.1fs respawn). Once reinforcements are spent, fallen Jedi convert to Troopers (%.1fs). 501st wins when all Jedi fall; Jedi win at %d Trooper eliminations." % [
		reinf_pool,
		jedi_reinf_sec,
		GameConfig.trooper_count,
		trooper_sec,
		jedi_conv_sec,
		kill_tgt,
	]


# ------------------------------------------------------------------------------
# Actions & Sub-Panels
# ------------------------------------------------------------------------------

func _refresh_mp_info() -> void:
	if not is_instance_valid(_mp_info_lbl):
		return
	if not NetworkManager.is_online:
		_mp_info_lbl.visible = false
		return
	_mp_info_lbl.visible = true
	var pcount := maxi(1, NetworkManager.connected_peers.size())
	if multiplayer.is_server():
		var ips := NetworkManager.get_local_ipv4_addresses()
		var ip_txt := ips[0] if not ips.is_empty() else "127.0.0.1"
		_mp_info_lbl.text = "HOSTING  ·  LAN %s:%d  ·  %d Player(s)" % [ip_txt, NetworkManager.host_port, pcount]
	else:
		_mp_info_lbl.text = "CONNECTED TO HOST  ·  %d Player(s)" % pcount


func _show_main_pause_card() -> void:
	if is_instance_valid(_controls_rebind_panel) and _controls_rebind_panel.is_capturing():
		_controls_rebind_panel.cancel_capture(false)
	_menu_card.visible = true
	_controls_card.visible = false
	if is_instance_valid(_settings_card):
		_settings_card.visible = false
	if is_instance_valid(_explore_debug_card):
		_explore_debug_card.visible = false
	if is_instance_valid(_dojo_trials_card):
		_dojo_trials_card.visible = false
	if is_instance_valid(_btn_campaign_restart):
		var in_camp: bool = GameConfig.is_campaign_mode() or (get_tree() != null and get_tree().get_first_node_in_group("campaign_level") != null)
		_btn_campaign_restart.visible = in_camp
	if is_instance_valid(_btn_dojo_trials):
		_btn_dojo_trials.visible = GameConfig.is_dojo_mode()
	if is_instance_valid(_btn_explore_debug):
		_btn_explore_debug.visible = GameConfig.is_explore_mode() or GameConfig.is_debug_mode()
	if _vr_box != null:
		_vr_box.visible = XRManager.is_vr_active()
		_refresh_vr_settings_ui()
	if is_instance_valid(_btn_resume):
		_btn_resume.grab_focus()


func show_explore_debug_card() -> void:
	_show_explore_debug_card()


func _show_explore_debug_card() -> void:
	_menu_card.visible = false
	_controls_card.visible = false
	if is_instance_valid(_settings_card):
		_settings_card.visible = false
	if is_instance_valid(_dojo_trials_card):
		_dojo_trials_card.visible = false
	if is_instance_valid(_explore_debug_card):
		_refresh_explore_debug_ui()
		_explore_debug_card.visible = true
	if is_instance_valid(_btn_dbg_switch_team):
		_btn_dbg_switch_team.grab_focus()


func show_dojo_trials_card() -> void:
	_show_dojo_trials_card()


func _show_dojo_trials_card() -> void:
	_menu_card.visible = false
	_controls_card.visible = false
	if is_instance_valid(_settings_card):
		_settings_card.visible = false
	if is_instance_valid(_explore_debug_card):
		_explore_debug_card.visible = false
	_dojo_selected_stage = clampi(GameConfig.dojo_stage, 1, GameConfig.DOJO_TOTAL_STAGES)
	if is_instance_valid(_dojo_trials_card):
		_refresh_dojo_trials_ui()
		_dojo_trials_card.visible = true
	if is_instance_valid(_btn_dojo_launch):
		_btn_dojo_launch.grab_focus()


func _refresh_dojo_trials_ui() -> void:
	var total_stars: int = GameConfig.get_dojo_total_stars()
	var best_wave: int = int(GameConfig.dojo_progress.get("endless_best_wave", 0))
	var unlocked: int = int(GameConfig.dojo_progress.get("highest_unlocked", 1))
	if is_instance_valid(_lbl_dojo_status):
		_lbl_dojo_status.text = "Mastery Stars: %d / %d   ·   Unlocked: %d / %d   ·   Endless Best: Wave %d" % [
			total_stars,
			GameConfig.DOJO_TOTAL_STAGES * 3,
			unlocked,
			GameConfig.DOJO_TOTAL_STAGES,
			best_wave,
		]
	var cfg := DojoStageCatalog.get_stage_config(_dojo_selected_stage, false, 1)
	var earned := GameConfig.get_dojo_stage_stars(_dojo_selected_stage)
	var star_str := ""
	for i in 3:
		star_str += "★ " if i < earned else "☆ "
	if is_instance_valid(_lbl_dojo_selected):
		_lbl_dojo_selected.text = "%s\n%s  ·  %s" % [
			str(cfg.get("title", "TRIAL %d" % _dojo_selected_stage)),
			str(cfg.get("tier", "INITIATE")),
			star_str.strip_edges(),
		]
	if is_instance_valid(_btn_dojo_launch):
		_btn_dojo_launch.text = "Start Trial %d Now" % _dojo_selected_stage
	if is_instance_valid(_btn_dojo_endless):
		_btn_dojo_endless.text = "Endless Mastery Mode  (Best: Wave %d)" % best_wave
	if is_instance_valid(_btn_dojo_jarjar_boss):
		_btn_dojo_jarjar_boss.visible = CampaignManager.is_jarjar_dojo_trial_unlocked()


func _build_dojo_trials_card() -> void:
	_dojo_trials_card = PanelContainer.new()
	_dojo_trials_card.name = "DojoTrialsCard"
	_dojo_trials_card.visible = false
	_dojo_trials_card.set_anchors_preset(Control.PRESET_CENTER)
	_dojo_trials_card.offset_left = -265.0
	_dojo_trials_card.offset_right = 265.0
	_dojo_trials_card.offset_top = -230.0
	_dojo_trials_card.offset_bottom = 230.0
	_dojo_trials_card.add_theme_stylebox_override("panel", _make_panel_style(COL_PANEL, COL_GOLD, 3))
	_backdrop.add_child(_dojo_trials_card)

	var outer := VBoxContainer.new()
	outer.add_theme_constant_override("separation", 10)
	_dojo_trials_card.add_child(outer)

	var head := HBoxContainer.new()
	outer.add_child(head)
	var title := Label.new()
	title.text = "LIGHTSABER DOJO  ·  TRIAL SELECT"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.add_theme_font_size_override("font_size", 16)
	title.add_theme_color_override("font_color", COL_GOLD)
	head.add_child(title)
	_btn_dojo_back = _make_menu_btn("Back", COL_CYAN)
	_btn_dojo_back.custom_minimum_size = Vector2(96, 32)
	_btn_dojo_back.pressed.connect(_show_main_pause_card)
	head.add_child(_btn_dojo_back)

	_lbl_dojo_status = Label.new()
	_lbl_dojo_status.name = "DojoTrialsStatusLabel"
	_lbl_dojo_status.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_lbl_dojo_status.add_theme_font_size_override("font_size", 12)
	_lbl_dojo_status.add_theme_color_override("font_color", COL_CYAN)
	outer.add_child(_lbl_dojo_status)

	outer.add_child(_make_divider())

	var nav_row := HBoxContainer.new()
	nav_row.add_theme_constant_override("separation", 8)
	outer.add_child(nav_row)

	_btn_dojo_prev = _make_menu_btn("◀ Prev", COL_CYAN)
	_btn_dojo_prev.custom_minimum_size = Vector2(105, 42)
	_btn_dojo_prev.pressed.connect(func():
		_dojo_selected_stage = GameConfig.DOJO_TOTAL_STAGES if _dojo_selected_stage <= 1 else (_dojo_selected_stage - 1)
		_refresh_dojo_trials_ui()
	)
	nav_row.add_child(_btn_dojo_prev)

	_lbl_dojo_selected = Label.new()
	_lbl_dojo_selected.name = "DojoSelectedTrialLabel"
	_lbl_dojo_selected.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_lbl_dojo_selected.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_lbl_dojo_selected.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_lbl_dojo_selected.add_theme_font_size_override("font_size", 14)
	_lbl_dojo_selected.add_theme_color_override("font_color", COL_GOLD)
	nav_row.add_child(_lbl_dojo_selected)

	_btn_dojo_next = _make_menu_btn("Next ▶", COL_CYAN)
	_btn_dojo_next.custom_minimum_size = Vector2(105, 42)
	_btn_dojo_next.pressed.connect(func():
		_dojo_selected_stage = 1 if _dojo_selected_stage >= GameConfig.DOJO_TOTAL_STAGES else (_dojo_selected_stage + 1)
		_refresh_dojo_trials_ui()
	)
	nav_row.add_child(_btn_dojo_next)

	_btn_dojo_launch = _make_menu_btn("Start Trial 1 Now", COL_GOLD)
	_btn_dojo_launch.name = "DojoLaunchTrialButton"
	_btn_dojo_launch.pressed.connect(func():
		var lvl := _get_active_level()
		close_pause()
		if is_instance_valid(lvl) and lvl.has_method("dojo_start_stage"):
			lvl.call("dojo_start_stage", _dojo_selected_stage, false)
	)
	outer.add_child(_btn_dojo_launch)

	_btn_dojo_restart = _make_menu_btn("Restart Current Trial", COL_CYAN)
	_btn_dojo_restart.name = "DojoRestartTrialButton"
	_btn_dojo_restart.pressed.connect(func():
		var lvl := _get_active_level()
		close_pause()
		if is_instance_valid(lvl) and lvl.has_method("dojo_restart_stage"):
			lvl.call("dojo_restart_stage")
	)
	outer.add_child(_btn_dojo_restart)

	_btn_dojo_endless = _make_menu_btn("Endless Mastery Mode", COL_BLUE_501)
	_btn_dojo_endless.name = "DojoEndlessButton"
	_btn_dojo_endless.pressed.connect(func():
		var lvl := _get_active_level()
		close_pause()
		if is_instance_valid(lvl) and lvl.has_method("dojo_start_stage"):
			lvl.call("dojo_start_stage", 1, true)
	)
	outer.add_child(_btn_dojo_endless)

	_btn_dojo_jarjar_boss = _make_menu_btn("★ SECRET BOSS: DARTH JAR JAR", Color(0.95, 0.22, 0.24, 1.0))
	_btn_dojo_jarjar_boss.name = "DojoDarthJarJarButton"
	_btn_dojo_jarjar_boss.visible = CampaignManager.is_jarjar_dojo_trial_unlocked()
	_btn_dojo_jarjar_boss.pressed.connect(func():
		var lvl := _get_active_level()
		close_pause()
		if is_instance_valid(lvl) and lvl.has_method("dojo_start_boss_trial"):
			lvl.call("dojo_start_boss_trial", "darth_jar_jar")
	)
	outer.add_child(_btn_dojo_jarjar_boss)


func _on_campaign_restart_pressed() -> void:
	var tree := get_tree()
	var lvl_idx := 1
	if tree != null:
		var camp_lvl := tree.get_first_node_in_group("campaign_level")
		if is_instance_valid(camp_lvl):
			if "campaign_level_index" in camp_lvl:
				lvl_idx = int(camp_lvl.get("campaign_level_index"))
			elif camp_lvl.is_in_group("level2_temple_escape"):
				lvl_idx = 2
			elif camp_lvl.is_in_group("level3_eta2_flight"):
				lvl_idx = 3
			elif camp_lvl.is_in_group("level4_venator_escape"):
				lvl_idx = 4
			elif camp_lvl.is_in_group("level5_naboo_finale"):
				lvl_idx = 5
	close_pause()
	if tree != null:
		CampaignManager.transition_to_level(tree, lvl_idx)


func _get_active_level() -> Node:
	var tree := get_tree()
	return tree.get_first_node_in_group("temple_level") if tree != null else null


func _refresh_explore_debug_ui(status_msg: String = "") -> void:
	var lvl := _get_active_level()
	var team := str(lvl.get("_player_team")) if (lvl != null and "_player_team" in lvl) else GameConfig.preferred_team
	var spawn_cnt := int(lvl.call("get_explore_spawned_count")) if (lvl != null and lvl.has_method("get_explore_spawned_count")) else 0
	if is_instance_valid(_btn_dbg_switch_team):
		_btn_dbg_switch_team.text = "Switch Team  →  Clone Trooper" if team == "jedi" else "Switch Team  →  Jedi Knight"
	if is_instance_valid(_btn_dbg_toggle_immortal):
		_btn_dbg_toggle_immortal.text = "Target Health:  %s" % ("INFINITE HP" if _explore_infinite_hp else "NORMAL HP")
	if is_instance_valid(_btn_dbg_clear):
		_btn_dbg_clear.text = "Clear Spawned Units (%d)" % spawn_cnt
	if is_instance_valid(_lbl_dbg_status):
		if not status_msg.is_empty():
			_lbl_dbg_status.text = status_msg
		else:
			_lbl_dbg_status.text = "Playing as %s   ·   %d sandbox unit(s) spawned" % [
				"Jedi Knight" if team == "jedi" else "Clone Trooper",
				spawn_cnt,
			]


func _build_explore_debug_card() -> void:
	_explore_debug_card = PanelContainer.new()
	_explore_debug_card.name = "ExploreDebugCard"
	_explore_debug_card.visible = false
	_explore_debug_card.set_anchors_preset(Control.PRESET_CENTER)
	_explore_debug_card.offset_left = -265.0
	_explore_debug_card.offset_right = 265.0
	_explore_debug_card.offset_top = -280.0
	_explore_debug_card.offset_bottom = 280.0
	_explore_debug_card.add_theme_stylebox_override("panel", _make_panel_style(COL_PANEL, COL_GOLD, 3))
	_backdrop.add_child(_explore_debug_card)

	var outer := VBoxContainer.new()
	outer.add_theme_constant_override("separation", 9)
	_explore_debug_card.add_child(outer)

	var head := HBoxContainer.new()
	outer.add_child(head)
	var title := Label.new()
	title.text = "EXPLORE SANDBOX  ·  SPAWN & DEBUG"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.add_theme_font_size_override("font_size", 16)
	title.add_theme_color_override("font_color", COL_GOLD)
	head.add_child(title)
	_btn_debug_back = _make_menu_btn("Back", COL_CYAN)
	_btn_debug_back.custom_minimum_size = Vector2(96, 32)
	_btn_debug_back.pressed.connect(_show_main_pause_card)
	head.add_child(_btn_debug_back)

	_lbl_dbg_status = Label.new()
	_lbl_dbg_status.name = "ExploreDebugStatusLabel"
	_lbl_dbg_status.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_lbl_dbg_status.add_theme_font_size_override("font_size", 12)
	_lbl_dbg_status.add_theme_color_override("font_color", COL_CYAN)
	outer.add_child(_lbl_dbg_status)

	outer.add_child(_make_divider())

	_btn_dbg_switch_team = _make_menu_btn("Switch Team  →  Clone Trooper", COL_GOLD)
	_btn_dbg_switch_team.name = "DebugSwitchTeamButton"
	_btn_dbg_switch_team.pressed.connect(func():
		var lvl := _get_active_level()
		if lvl != null and lvl.has_method("explore_switch_player_team"):
			var nt := str(lvl.call("explore_switch_player_team"))
			_refresh_explore_debug_ui("Switched to %s" % ("Clone Trooper" if nt == "trooper" else "Jedi Knight"))
	)
	outer.add_child(_btn_dbg_switch_team)

	_btn_dbg_spawn_dummy = _make_menu_btn("+ Spawn Dummy Trooper (Force / Combo Target)", COL_CYAN)
	_btn_dbg_spawn_dummy.name = "DebugSpawnDummyTrooperButton"
	_btn_dbg_spawn_dummy.pressed.connect(func():
		var lvl := _get_active_level()
		if is_instance_valid(lvl) and lvl.has_method("explore_spawn_trooper"):
			var u_raw: Variant = lvl.call("explore_spawn_trooper", false, _explore_infinite_hp)
			var u: Node3D = (u_raw as Node3D) if (is_instance_valid(u_raw) and u_raw is Node3D) else null
			_refresh_explore_debug_ui("Spawned Dummy Clone Trooper ahead" if u != null else "Spawn failed")
	)
	outer.add_child(_btn_dbg_spawn_dummy)

	_btn_dbg_spawn_combat = _make_menu_btn("+ Spawn Combat Trooper (Fires Blasters)", COL_BLUE_501)
	_btn_dbg_spawn_combat.name = "DebugSpawnCombatTrooperButton"
	_btn_dbg_spawn_combat.pressed.connect(func():
		var lvl := _get_active_level()
		if is_instance_valid(lvl) and lvl.has_method("explore_spawn_trooper"):
			var u_raw: Variant = lvl.call("explore_spawn_trooper", true, _explore_infinite_hp)
			var u: Node3D = (u_raw as Node3D) if (is_instance_valid(u_raw) and u_raw is Node3D) else null
			_refresh_explore_debug_ui("Spawned Active Combat Trooper ahead" if u != null else "Spawn failed")
	)
	outer.add_child(_btn_dbg_spawn_combat)

	_btn_dbg_spawn_jedi = _make_menu_btn("+ Spawn Sparring Jedi", COL_CYAN)
	_btn_dbg_spawn_jedi.name = "DebugSpawnJediButton"
	_btn_dbg_spawn_jedi.pressed.connect(func():
		var lvl := _get_active_level()
		if is_instance_valid(lvl) and lvl.has_method("explore_spawn_jedi"):
			var u_raw: Variant = lvl.call("explore_spawn_jedi", _explore_infinite_hp)
			var u: Node3D = (u_raw as Node3D) if (is_instance_valid(u_raw) and u_raw is Node3D) else null
			_refresh_explore_debug_ui("Spawned Sparring Jedi ahead" if u != null else "Spawn failed")
	)
	outer.add_child(_btn_dbg_spawn_jedi)

	outer.add_child(_make_divider())

	_btn_dbg_toggle_immortal = _make_menu_btn("Target Health:  INFINITE HP", COL_GOLD_DIM)
	_btn_dbg_toggle_immortal.name = "DebugToggleImmortalButton"
	_btn_dbg_toggle_immortal.pressed.connect(func():
		_explore_infinite_hp = not _explore_infinite_hp
		var lvl := _get_active_level()
		if lvl != null and lvl.has_method("explore_set_spawned_infinite_hp"):
			lvl.call("explore_set_spawned_infinite_hp", _explore_infinite_hp)
		_refresh_explore_debug_ui("Spawned targets set to %s" % ("Infinite HP" if _explore_infinite_hp else "Normal HP"))
	)
	outer.add_child(_btn_dbg_toggle_immortal)

	_btn_dbg_refill = _make_menu_btn("Refill Player HP & Force", COL_CYAN)
	_btn_dbg_refill.name = "DebugRefillButton"
	_btn_dbg_refill.pressed.connect(func():
		var lvl := _get_active_level()
		if lvl != null and lvl.has_method("explore_refill_player"):
			lvl.call("explore_refill_player")
		_refresh_explore_debug_ui("Restored full HP & Force energy")
	)
	outer.add_child(_btn_dbg_refill)

	_btn_dbg_clear = _make_menu_btn("Clear Spawned Units (0)", Color(0.86, 0.34, 0.24, 0.92))
	_btn_dbg_clear.name = "DebugClearSpawnedButton"
	_btn_dbg_clear.pressed.connect(func():
		var lvl := _get_active_level()
		if lvl != null and lvl.has_method("explore_clear_spawned_units"):
			var removed := int(lvl.call("explore_clear_spawned_units"))
			_refresh_explore_debug_ui("Cleared %d sandbox unit(s)" % removed)
	)
	outer.add_child(_btn_dbg_clear)

	var resume_btn := _make_menu_btn("Resume Game", COL_GOLD)
	resume_btn.pressed.connect(close_pause)
	outer.add_child(resume_btn)


func _show_settings_card() -> void:
	_menu_card.visible = false
	_controls_card.visible = false
	if is_instance_valid(_explore_debug_card):
		_explore_debug_card.visible = false
	if is_instance_valid(_dojo_trials_card):
		_dojo_trials_card.visible = false
	if is_instance_valid(_settings_card):
		_refresh_settings_ui()
		_settings_card.visible = true
	if is_instance_valid(_set_opt_diff):
		_set_opt_diff.grab_focus()
	elif is_instance_valid(_btn_settings_back):
		_btn_settings_back.grab_focus()


func _build_settings_card() -> void:
	_settings_card = PanelContainer.new()
	_settings_card.name = "SettingsCard"
	_settings_card.visible = false
	_settings_card.set_anchors_preset(Control.PRESET_CENTER)
	_settings_card.offset_left = -330.0
	_settings_card.offset_right = 330.0
	_settings_card.offset_top = -290.0
	_settings_card.offset_bottom = 290.0
	_settings_card.add_theme_stylebox_override("panel", _make_panel_style(COL_PANEL, COL_CYAN, 3))
	_backdrop.add_child(_settings_card)

	var outer := VBoxContainer.new()
	outer.add_theme_constant_override("separation", 10)
	_settings_card.add_child(outer)

	var head := HBoxContainer.new()
	outer.add_child(head)
	var title := Label.new()
	title.text = "SETTINGS"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.add_theme_font_size_override("font_size", 20)
	title.add_theme_color_override("font_color", COL_GOLD)
	head.add_child(title)
	_btn_settings_back = _make_menu_btn("Back", COL_CYAN)
	_btn_settings_back.custom_minimum_size = Vector2(110, 34)
	_btn_settings_back.pressed.connect(func(): GameConfig.save_settings(); _show_main_pause_card())
	head.add_child(_btn_settings_back)
	outer.add_child(_make_divider())

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.follow_focus = true
	outer.add_child(scroll)
	var list := VBoxContainer.new()
	list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	list.add_theme_constant_override("separation", 8)
	scroll.add_child(list)

	_set_opt_diff = _add_option_row(list, "AI Difficulty", GameConfig.DIFFICULTY_NAMES, func(idx: int):
		GameConfig.difficulty = idx; GameConfig.apply_settings(); GameConfig.save_settings())
	var trooper_row := _add_slider_value_row(list, "501st Troopers", float(GameConfig.MIN_TROOPER_COUNT), float(GameConfig.MAX_TROOPER_COUNT), 2.0, func(v: float):
		GameConfig.trooper_count = int(roundf(v))
		if is_instance_valid(_set_lbl_troopers):
			_set_lbl_troopers.text = "%d" % GameConfig.trooper_count
		GameConfig.apply_settings()
		GameConfig.save_settings())
	_set_sld_troopers = trooper_row["slider"] as HSlider
	_set_lbl_troopers = trooper_row["label"] as Label
	_set_opt_qual = _add_option_row(list, "Graphics Preset", GameConfig.QUALITY_PRESETS, func(idx: int):
		GameConfig.quality_preset = GameConfig.QUALITY_PRESETS[idx]; GameConfig.apply_settings(); GameConfig.save_settings())
	_set_opt_win = _add_option_row(list, "Window Mode", ["Windowed", "Borderless", "Fullscreen"], func(idx: int):
		GameConfig.window_mode = GameConfig.WINDOW_MODES[idx]; GameConfig.apply_settings(); GameConfig.save_settings())

	_set_sld_master = _add_slider_row(list, "Master Volume", 0.0, 1.0, 0.05, func(v: float):
		GameConfig.master_volume = v; GameConfig.apply_settings())
	_set_sld_music = _add_slider_row(list, "Music Volume", 0.0, 1.0, 0.05, func(v: float):
		GameConfig.music_volume = v; GameConfig.apply_settings())
	_set_sld_sfx = _add_slider_row(list, "SFX Volume", 0.0, 1.0, 0.05, func(v: float):
		GameConfig.sfx_volume = v; GameConfig.apply_settings())
	_set_sld_mouse = _add_slider_row(list, "Mouse Sensitivity", GameConfig.MOUSE_SENS_RANGE.x, GameConfig.MOUSE_SENS_RANGE.y, 0.0002, func(v: float):
		GameConfig.mouse_sensitivity = v; GameConfig.apply_settings())
	_set_sld_stick = _add_slider_row(list, "Stick Sensitivity", GameConfig.STICK_SENS_RANGE.x, GameConfig.STICK_SENS_RANGE.y, 0.1, func(v: float):
		GameConfig.stick_sensitivity = v; GameConfig.apply_settings())
	_set_sld_fov = _add_slider_row(list, "Camera FOV", GameConfig.FOV_RANGE.x, GameConfig.FOV_RANGE.y, 1.0, func(v: float):
		GameConfig.camera_fov = v; GameConfig.apply_settings())
	_set_sld_scale = _add_slider_row(list, "UI Scale", GameConfig.UI_SCALE_RANGE.x, GameConfig.UI_SCALE_RANGE.y, 0.05, func(v: float):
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
	_set_chk_trooper_fpv.text = "Trooper First-Person Mode (%s)" % _format_dual_binding("trooper_toggle_fpv", "V / D-Pad Down")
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
	var combat_hdr := Label.new()
	combat_hdr.text = "COMBAT ERGONOMICS"
	combat_hdr.add_theme_font_size_override("font_size", 12)
	combat_hdr.add_theme_color_override("font_color", COL_GOLD)
	list.add_child(combat_hdr)

	_set_chk_auto_shoulder_cover = CheckButton.new()
	_set_chk_auto_shoulder_cover.name = "AutoShoulderCoverToggle"
	_set_chk_auto_shoulder_cover.text = "Auto-Shoulder in Cover"
	_set_chk_auto_shoulder_cover.toggled.connect(func(on: bool): GameConfig.auto_shoulder_cover = on; GameConfig.apply_settings(); GameConfig.save_settings())
	list.add_child(_set_chk_auto_shoulder_cover)

	_set_chk_shoulder_memory = CheckButton.new()
	_set_chk_shoulder_memory.name = "ShoulderSwapMemoryToggle"
	_set_chk_shoulder_memory.text = "Remember Camera Shoulder After Aiming"
	_set_chk_shoulder_memory.toggled.connect(func(on: bool): GameConfig.shoulder_swap_memory = on; GameConfig.apply_settings(); GameConfig.save_settings())
	list.add_child(_set_chk_shoulder_memory)

	_set_chk_target_lock_auto = CheckButton.new()
	_set_chk_target_lock_auto.name = "TargetLockAutoSwitchToggle"
	_set_chk_target_lock_auto.text = "Target Lock Auto-Switch"
	_set_chk_target_lock_auto.toggled.connect(func(on: bool): GameConfig.target_lock_auto_switch = on; GameConfig.apply_settings(); GameConfig.save_settings())
	list.add_child(_set_chk_target_lock_auto)

	_set_opt_target_lock_mode = _add_option_row(list, "Target Lock Mode", ["Toggle", "Hold"], func(idx: int):
		GameConfig.target_lock_mode = GameConfig.TARGET_LOCK_MODES[clampi(idx, 0, GameConfig.TARGET_LOCK_MODES.size() - 1)]
		GameConfig.apply_settings(); GameConfig.save_settings())
	_set_opt_target_lock_mode.name = "TargetLockModeOption"

	_set_opt_cover_move_mode = _add_option_row(list, "Cover-to-Cover Input", ["Hold Jump/Vault", "Dedicated Key Only"], func(idx: int):
		GameConfig.cover_move_mode = GameConfig.COVER_MOVE_MODES[clampi(idx, 0, GameConfig.COVER_MOVE_MODES.size() - 1)]
		GameConfig.apply_settings(); GameConfig.save_settings())
	_set_opt_cover_move_mode.name = "CoverMoveModeOption"

	_set_chk_precision_evade_slowmo = CheckButton.new()
	_set_chk_precision_evade_slowmo.name = "PrecisionEvadeSlowMoToggle"
	_set_chk_precision_evade_slowmo.text = "Precision Evade Slow-Mo"
	_set_chk_precision_evade_slowmo.toggled.connect(func(on: bool): GameConfig.precision_evade_slowmo = on; GameConfig.apply_settings(); GameConfig.save_settings())
	list.add_child(_set_chk_precision_evade_slowmo)

	list.add_child(_make_divider())
	var acc_hdr := Label.new()
	acc_hdr.text = "ACCESSIBILITY & VR COMFORT"
	acc_hdr.add_theme_font_size_override("font_size", 12)
	acc_hdr.add_theme_color_override("font_color", COL_GOLD)
	list.add_child(acc_hdr)

	_set_chk_left_handed = CheckButton.new()
	_set_chk_left_handed.name = "LeftHandedModeToggle"
	_set_chk_left_handed.text = "Left-Handed Mode (Jedi, Trooper FPV, Camera & VR)"
	_set_chk_left_handed.toggled.connect(func(on: bool):
		GameConfig.set_left_handed_mode(on)
		GameConfig.apply_settings()
		GameConfig.save_settings()
		GameConfig.save_profile()
		_refresh_vr_settings_ui())
	list.add_child(_set_chk_left_handed)

	_set_chk_vr_swap_sticks = CheckButton.new()
	_set_chk_vr_swap_sticks.name = "VRSwapSticksToggle"
	_set_chk_vr_swap_sticks.text = "VR Swap Thumbsticks (Right = Move, Left = Turn)"
	_set_chk_vr_swap_sticks.toggled.connect(func(on: bool):
		GameConfig.set_vr_swap_sticks(on)
		GameConfig.apply_settings()
		GameConfig.save_settings()
		GameConfig.save_profile()
		_refresh_vr_settings_ui())
	list.add_child(_set_chk_vr_swap_sticks)

	_set_opt_vr_loco = _add_option_row(list, "VR Movement Mode", ["Smooth Stick", "Teleport Arc", "Hybrid (Stick + Teleport)"], func(idx: int):
		GameConfig.vr_locomotion_mode = GameConfig.VR_LOCOMOTION_MODES[clampi(idx, 0, GameConfig.VR_LOCOMOTION_MODES.size() - 1)]
		GameConfig.apply_settings(); GameConfig.save_settings(); GameConfig.save_profile(); _refresh_vr_settings_ui())
	_set_opt_vr_vig = _add_option_row(list, "VR Comfort Vignette", ["Off", "Low", "Medium", "Strong"], func(idx: int):
		GameConfig.set_vr_vignette_strength(GameConfig.VR_VIGNETTE_LEVELS[clampi(idx, 0, GameConfig.VR_VIGNETTE_LEVELS.size() - 1)])
		GameConfig.apply_settings(); GameConfig.save_settings(); GameConfig.save_profile(); _refresh_vr_settings_ui())

	var vr_hap_row := _add_slider_value_row(list, "VR Haptic Strength", GameConfig.VR_HAPTIC_STRENGTH_RANGE.x, GameConfig.VR_HAPTIC_STRENGTH_RANGE.y, 0.05, func(v: float):
		GameConfig.vr_haptic_strength = v
		if is_instance_valid(_set_lbl_vr_haptic):
			_set_lbl_vr_haptic.text = "%d%%" % int(roundf(v * 100.0))
		GameConfig.apply_settings()
		GameConfig.save_settings()
		_refresh_vr_settings_ui())
	_set_sld_vr_haptic = vr_hap_row["slider"] as HSlider
	_set_sld_vr_haptic.name = "VRHapticStrengthSlider"
	_set_lbl_vr_haptic = vr_hap_row["label"] as Label

	_set_chk_vr_seated = CheckButton.new()
	_set_chk_vr_seated.text = "VR Seated Mode (+0.38m Eye Height)"
	_set_chk_vr_seated.toggled.connect(func(on: bool): GameConfig.vr_seated_mode = on; GameConfig.apply_settings(); GameConfig.save_settings(); GameConfig.save_profile(); _refresh_vr_settings_ui())
	list.add_child(_set_chk_vr_seated)

	_set_chk_reduced_shake = CheckButton.new()
	_set_chk_reduced_shake.text = "Reduced Camera Shake & Head-Bob"
	_set_chk_reduced_shake.toggled.connect(func(on: bool): GameConfig.reduced_camera_shake = on; GameConfig.apply_settings(); GameConfig.save_settings())
	list.add_child(_set_chk_reduced_shake)

	_set_chk_auto_sprint = CheckButton.new()
	_set_chk_auto_sprint.text = "Auto-Sprint (No %s Press)" % _format_dual_binding("sprint_toggle", "Shift / L3")
	_set_chk_auto_sprint.toggled.connect(func(on: bool): GameConfig.auto_sprint_enabled = on; GameConfig.apply_settings(); GameConfig.save_settings())
	list.add_child(_set_chk_auto_sprint)

	var btn_reset := _make_menu_btn("Reset Defaults", COL_GOLD_DIM)
	btn_reset.pressed.connect(func():
		GameConfig.reset_settings_to_defaults(); GameConfig.apply_settings(); GameConfig.save_settings(); _refresh_settings_ui(); _refresh_vr_settings_ui())
	outer.add_child(btn_reset)


func _add_option_row(parent: VBoxContainer, label_text: String, items: Array, on_selected: Callable) -> OptionButton:
	var row := HBoxContainer.new()
	var lbl := Label.new()
	lbl.text = label_text
	lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	lbl.add_theme_font_size_override("font_size", 14)
	lbl.add_theme_color_override("font_color", COL_TEXT)
	row.add_child(lbl)
	var opt := OptionButton.new()
	opt.custom_minimum_size = Vector2(190, 34)
	for it in items:
		opt.add_item(str(it))
	opt.item_selected.connect(on_selected)
	row.add_child(opt)
	parent.add_child(row)
	return opt


func _add_slider_row(parent: VBoxContainer, label_text: String, lo: float, hi: float, step: float, on_changed: Callable) -> HSlider:
	var row := HBoxContainer.new()
	var lbl := Label.new()
	lbl.text = label_text
	lbl.custom_minimum_size = Vector2(180, 0)
	lbl.add_theme_font_size_override("font_size", 14)
	lbl.add_theme_color_override("font_color", COL_TEXT)
	row.add_child(lbl)
	var sld := HSlider.new()
	sld.min_value = lo
	sld.max_value = hi
	sld.step = step
	sld.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sld.value_changed.connect(on_changed)
	row.add_child(sld)
	parent.add_child(row)
	return sld


func _add_slider_value_row(parent: VBoxContainer, label_text: String, lo: float, hi: float, step: float, on_changed: Callable) -> Dictionary:
	var row := HBoxContainer.new()
	var lbl := Label.new()
	lbl.text = label_text
	lbl.custom_minimum_size = Vector2(180, 0)
	lbl.add_theme_font_size_override("font_size", 14)
	lbl.add_theme_color_override("font_color", COL_TEXT)
	row.add_child(lbl)
	var sld := HSlider.new()
	sld.min_value = lo
	sld.max_value = hi
	sld.step = step
	sld.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sld.value_changed.connect(on_changed)
	row.add_child(sld)
	var val_lbl := Label.new()
	val_lbl.custom_minimum_size = Vector2(42, 0)
	val_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	val_lbl.add_theme_font_size_override("font_size", 14)
	val_lbl.add_theme_color_override("font_color", COL_GOLD)
	row.add_child(val_lbl)
	parent.add_child(row)
	return {"slider": sld, "label": val_lbl}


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
		_set_chk_trooper_fpv.text = "Trooper First-Person Mode (%s)" % _format_dual_binding("trooper_toggle_fpv", "V / D-Pad Down")
		_set_chk_trooper_fpv.set_pressed_no_signal(GameConfig.trooper_first_person)
	if is_instance_valid(_set_chk_dismember):
		_set_chk_dismember.set_pressed_no_signal(GameConfig.dismemberment_enabled)
	if is_instance_valid(_set_chk_adaptive_music):
		_set_chk_adaptive_music.set_pressed_no_signal(GameConfig.adaptive_music_enabled)
	if is_instance_valid(_set_chk_vr_hand_col):
		_set_chk_vr_hand_col.set_pressed_no_signal(GameConfig.vr_hand_collision_enabled)
	if is_instance_valid(_set_chk_auto_shoulder_cover):
		_set_chk_auto_shoulder_cover.set_pressed_no_signal(GameConfig.auto_shoulder_cover)
	if is_instance_valid(_set_chk_shoulder_memory):
		_set_chk_shoulder_memory.set_pressed_no_signal(GameConfig.shoulder_swap_memory)
	if is_instance_valid(_set_chk_target_lock_auto):
		_set_chk_target_lock_auto.set_pressed_no_signal(GameConfig.target_lock_auto_switch)
	if is_instance_valid(_set_opt_target_lock_mode):
		var tli := GameConfig.TARGET_LOCK_MODES.find(GameConfig.target_lock_mode)
		_set_opt_target_lock_mode.selected = tli if tli >= 0 else 0
	if is_instance_valid(_set_opt_cover_move_mode):
		var cmi := GameConfig.COVER_MOVE_MODES.find(GameConfig.cover_move_mode)
		_set_opt_cover_move_mode.selected = cmi if cmi >= 0 else 0
	if is_instance_valid(_set_chk_precision_evade_slowmo):
		_set_chk_precision_evade_slowmo.set_pressed_no_signal(GameConfig.precision_evade_slowmo)
	if is_instance_valid(_set_opt_vr_loco):
		var li := GameConfig.VR_LOCOMOTION_MODES.find(GameConfig.vr_locomotion_mode)
		_set_opt_vr_loco.selected = li if li >= 0 else 0
	if is_instance_valid(_set_opt_vr_vig):
		var vi := GameConfig.VR_VIGNETTE_LEVELS.find(GameConfig.vr_vignette_strength)
		_set_opt_vr_vig.selected = vi if vi >= 0 else 2
	if is_instance_valid(_set_sld_vr_haptic):
		_set_sld_vr_haptic.set_value_no_signal(GameConfig.vr_haptic_strength)
	if is_instance_valid(_set_lbl_vr_haptic):
		_set_lbl_vr_haptic.text = "%d%%" % int(roundf(GameConfig.vr_haptic_strength * 100.0))
	if is_instance_valid(_set_chk_left_handed):
		_set_chk_left_handed.set_pressed_no_signal(GameConfig.is_left_handed())
	if is_instance_valid(_set_chk_vr_swap_sticks):
		_set_chk_vr_swap_sticks.set_pressed_no_signal(GameConfig.vr_swap_sticks)
	if is_instance_valid(_set_chk_vr_seated):
		_set_chk_vr_seated.set_pressed_no_signal(GameConfig.vr_seated_mode)
	if is_instance_valid(_set_chk_reduced_shake):
		_set_chk_reduced_shake.set_pressed_no_signal(GameConfig.reduced_camera_shake)
	if is_instance_valid(_set_chk_auto_sprint):
		_set_chk_auto_sprint.text = "Auto-Sprint (No %s Press)" % _format_dual_binding("sprint_toggle", "Shift / L3")
		_set_chk_auto_sprint.set_pressed_no_signal(GameConfig.auto_sprint_enabled)


func _refresh_vr_settings_ui() -> void:
	if is_instance_valid(_btn_vr_loco):
		_btn_vr_loco.text = "Locomotion: %s" % GameConfig.vr_locomotion_mode.to_upper()
	if is_instance_valid(_btn_vr_seated):
		_btn_vr_seated.text = "Seated Mode: %s" % ("ON (+0.38m)" if GameConfig.vr_seated_mode else "OFF")
	if is_instance_valid(_btn_vr_turn):
		_btn_vr_turn.text = "Turn Mode: %s" % GameConfig.vr_turn_mode.to_upper()
	if is_instance_valid(_btn_vr_snap):
		_btn_vr_snap.text = "Snap Angle: %d°" % int(roundf(GameConfig.vr_snap_angle_deg))
	if is_instance_valid(_btn_vr_hand):
		_btn_vr_hand.text = "Dominant Hand: %s" % ("LEFT" if GameConfig.is_left_handed() else "RIGHT")
	if is_instance_valid(_btn_vr_swap_sticks):
		_btn_vr_swap_sticks.text = "VR Sticks: %s" % ("SWAPPED (R-Move)" if GameConfig.vr_swap_sticks else "STANDARD (L-Move)")
	if is_instance_valid(_btn_vr_vig):
		_btn_vr_vig.text = "Comfort Vignette: %s" % GameConfig.vr_vignette_strength.to_upper()
	if is_instance_valid(_btn_vr_saber_hold):
		_btn_vr_saber_hold.text = "Saber Hold: %s" % ("PERSISTENT" if GameConfig.vr_saber_grip_mode == "persistent" else "HOLD GRIP")
	if is_instance_valid(_btn_vr_two_hand):
		_btn_vr_two_hand.text = "2H Saber: %s" % ("TOGGLE" if GameConfig.vr_two_hand_mode == "toggle" else "HOLD OFF-GRIP")
	if is_instance_valid(_sld_vr_height):
		_sld_vr_height.set_value_no_signal(GameConfig.vr_height_offset)
	if is_instance_valid(_lbl_vr_height):
		_lbl_vr_height.text = "%+.2f" % GameConfig.vr_height_offset
	if is_instance_valid(_sld_vr_pitch):
		_sld_vr_pitch.set_value_no_signal(GameConfig.vr_saber_pitch_deg)
	if is_instance_valid(_lbl_vr_pitch):
		_lbl_vr_pitch.text = "%+.0f°" % GameConfig.vr_saber_pitch_deg
	if is_instance_valid(_sld_vr_haptic):
		_sld_vr_haptic.set_value_no_signal(GameConfig.vr_haptic_strength)
	if is_instance_valid(_lbl_vr_haptic):
		_lbl_vr_haptic.text = "%d%%" % int(roundf(GameConfig.vr_haptic_strength * 100.0))


func _on_cycle_vr_locomotion() -> void:
	var idx := GameConfig.VR_LOCOMOTION_MODES.find(GameConfig.vr_locomotion_mode)
	GameConfig.vr_locomotion_mode = GameConfig.VR_LOCOMOTION_MODES[(idx + 1) % GameConfig.VR_LOCOMOTION_MODES.size()]
	GameConfig.save_settings()
	GameConfig.save_profile()
	_refresh_vr_settings_ui()
	_refresh_settings_ui()


func _on_toggle_vr_seated() -> void:
	GameConfig.vr_seated_mode = not GameConfig.vr_seated_mode
	GameConfig.save_settings()
	GameConfig.save_profile()
	_refresh_vr_settings_ui()
	_refresh_settings_ui()


func _on_toggle_vr_turn() -> void:
	GameConfig.vr_turn_mode = "smooth" if GameConfig.vr_turn_mode == "snap" else "snap"
	GameConfig.save_profile()
	_refresh_vr_settings_ui()


func _on_cycle_vr_snap_angle() -> void:
	var cur := int(roundf(GameConfig.vr_snap_angle_deg))
	GameConfig.vr_snap_angle_deg = 45.0 if cur < 40 else (60.0 if cur < 55 else 30.0)
	GameConfig.save_profile()
	_refresh_vr_settings_ui()


func _on_toggle_vr_hand() -> void:
	GameConfig.set_left_handed_mode(not GameConfig.is_left_handed())
	GameConfig.apply_settings()
	GameConfig.save_settings()
	GameConfig.save_profile()
	_refresh_vr_settings_ui()
	_refresh_settings_ui()


func _on_toggle_vr_swap_sticks() -> void:
	GameConfig.set_vr_swap_sticks(not GameConfig.vr_swap_sticks)
	GameConfig.apply_settings()
	GameConfig.save_settings()
	GameConfig.save_profile()
	_refresh_vr_settings_ui()
	_refresh_settings_ui()


func _on_toggle_vr_vignette() -> void:
	var idx := GameConfig.VR_VIGNETTE_LEVELS.find(GameConfig.vr_vignette_strength)
	var next_lv: String = GameConfig.VR_VIGNETTE_LEVELS[(idx + 1) % GameConfig.VR_VIGNETTE_LEVELS.size()]
	GameConfig.set_vr_vignette_strength(next_lv)
	GameConfig.save_settings()
	GameConfig.save_profile()
	_refresh_vr_settings_ui()
	_refresh_settings_ui()


func _on_toggle_vr_saber_hold() -> void:
	GameConfig.vr_saber_grip_mode = "hold_grip" if GameConfig.vr_saber_grip_mode == "persistent" else "persistent"
	GameConfig.save_settings()
	_refresh_vr_settings_ui()


func _on_toggle_vr_two_hand() -> void:
	GameConfig.vr_two_hand_mode = "toggle" if GameConfig.vr_two_hand_mode == "hold" else "hold"
	GameConfig.save_settings()
	_refresh_vr_settings_ui()


func _show_controls_card() -> void:
	_menu_card.visible = false
	if is_instance_valid(_settings_card):
		_settings_card.visible = false
	if is_instance_valid(_explore_debug_card):
		_explore_debug_card.visible = false
	if is_instance_valid(_dojo_trials_card):
		_dojo_trials_card.visible = false
	if is_instance_valid(_lbl_controls_match_note):
		_lbl_controls_match_note.text = _format_controls_match_note()
	_controls_card.visible = true
	if is_instance_valid(_controls_rebind_panel):
		if XRManager.is_vr_active():
			_controls_rebind_panel.select_tab_for_class("vr")
		else:
			_controls_rebind_panel.select_tab_for_class("trooper" if _is_live_player_trooper() else "jedi")
	if is_instance_valid(_btn_controls_back):
		_btn_controls_back.grab_focus()


func _on_customize_pressed() -> void:
	if not ResourceLoader.exists(CUSTOMIZER_SCENE) or SceneTransition.is_transitioning():
		return
	var want_trooper := _is_live_player_trooper()
	var preload_paths := SceneTransition.get_customizer_preload_paths(want_trooper)
	SceneTransition.run_with_overlay(
		"CHARACTER CUSTOMIZER",
		"Loading 3D Armory Studio...",
		func():
			if not is_inside_tree():
				return
			var packed := load(CUSTOMIZER_SCENE) as PackedScene
			if packed == null:
				return
			_close_customizer_overlay()
			_menu_card.visible = false
			_controls_card.visible = false
			if is_instance_valid(_settings_card):
				_settings_card.visible = false
			if is_instance_valid(_explore_debug_card):
				_explore_debug_card.visible = false
			if is_instance_valid(_dojo_trials_card):
				_dojo_trials_card.visible = false

			_customizer_overlay = packed.instantiate() as Control
			_customizer_overlay.process_mode = Node.PROCESS_MODE_ALWAYS
			if "embedded_mode" in _customizer_overlay:
				_customizer_overlay.set("embedded_mode", true)
			if _customizer_overlay.has_method("set_mode") and want_trooper:
				_customizer_overlay.call("set_mode", "trooper")
			if _customizer_overlay.has_signal("closed"):
				_customizer_overlay.connect("closed", _on_customizer_closed)
			_backdrop.add_child(_customizer_overlay),
		preload_paths
	)


func _is_live_player_trooper() -> bool:
	for raw_lvl: Variant in get_tree().get_nodes_in_group("temple_level"):
		if not is_instance_valid(raw_lvl):
			continue
		if raw_lvl.has_method("get_player_node"):
			var p: Variant = raw_lvl.call("get_player_node")
			if is_instance_valid(p) and p is Node:
				return (p as Node).is_in_group("trooper")
	return GameConfig.preferred_team == "trooper"


func _on_customizer_closed(_saved: bool) -> void:
	_close_customizer_overlay()
	var levels := get_tree().get_nodes_in_group("temple_level")
	for raw_lvl: Variant in levels:
		if not is_instance_valid(raw_lvl):
			continue
		if raw_lvl.has_method("refresh_player_jedi_appearance"):
			raw_lvl.call("refresh_player_jedi_appearance")
		if raw_lvl.has_method("refresh_player_trooper_appearance"):
			raw_lvl.call("refresh_player_trooper_appearance")
	_show_main_pause_card()


func _close_customizer_overlay() -> void:
	if is_instance_valid(_customizer_overlay):
		_customizer_overlay.queue_free()
		_customizer_overlay = null


func _on_main_menu_pressed() -> void:
	if SceneTransition.is_transitioning():
		return
	get_tree().paused = false
	NetworkManager.close_session()
	SceneTransition.transition_to_scene(MAIN_MENU_SCENE, "MAIN MENU", "Returning to Coruscant...")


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
	var key := "%s|%s|%d" % [bg.to_html(), border.to_html(), left_bar]
	if _style_cache.has(key):
		return _style_cache[key] as StyleBoxFlat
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
	_style_cache[key] = sb
	return sb


func _make_divider() -> ColorRect:
	var d := ColorRect.new()
	d.custom_minimum_size = Vector2(0, 1)
	d.color = Color(0.76, 0.62, 0.32, 0.25)
	return d
