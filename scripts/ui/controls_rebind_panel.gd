class_name ControlsRebindPanel
extends VBoxContainer
## Complete Interactive Controls & Keybindings Panel (Desktop KB/M + Gamepad + OpenXR VR) (v1.24.0).
##
## Shared by both Main Menu -> Controls and Pause Menu -> Controls (including VRSpatialUI laser pointer!).
## Supports:
## - Live Key / Mouse / Gamepad Button & Analog Trigger capture per action (separate KB/M & Gamepad slots)
## - Full OpenXR VR action remapping (Hand Role + Button/Axis cyclers AND live VR controller button capture!)
## - Quick VR Hold Mode (Persistent No-Button Saber Hold vs Hold Grip), 2-Hand Mode, and Hand Collision toggles
## - Atomic persistence via GameConfig.save_settings() + 1-click Reset All Defaults.

const COL_CARD := Color(0.055, 0.074, 0.122, 0.92)
const COL_HOVER := Color(0.115, 0.165, 0.270, 0.96)
const COL_ACTIVE := Color(0.18, 0.14, 0.06, 0.96)
const COL_GOLD := Color(0.92, 0.78, 0.42, 1.0)
const COL_CYAN := Color(0.30, 0.78, 1.0, 1.0)
const COL_BLUE_501 := Color(0.24, 0.56, 1.0, 1.0)
const COL_TEXT := Color(0.93, 0.95, 0.98, 1.0)
const COL_MUTED := Color(0.60, 0.68, 0.80, 1.0)

var _active_tab: String = "shared" # "shared", "jedi", "trooper", "vr"
var _tab_buttons: Dictionary = {}
var _rows_box: VBoxContainer = null
var _status_lbl: Label = null
var _capturing_action: String = ""
var _capturing_gamepad: bool = false
var _capturing_vr_action: String = ""
var _vr_capture_arm_t: float = 0.0
var _style_cache: Dictionary = {}


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	add_theme_constant_override("separation", 10)
	_build()
	select_tab("vr" if XRManager.is_vr_active() else "shared")


func is_capturing() -> bool:
	return not _capturing_action.is_empty() or not _capturing_vr_action.is_empty()


func cancel_capture() -> void:
	_capturing_action = ""
	_capturing_vr_action = ""
	_refresh_status()
	_rebuild_rows()


func refresh() -> void:
	_rebuild_rows()
	_refresh_status()


func select_tab(tab_id: String) -> void:
	_active_tab = tab_id
	cancel_capture()
	for tid in _tab_buttons.keys():
		var b := _tab_buttons[tid] as Button
		if b == null:
			continue
		var sel: bool = (tid == _active_tab)
		b.add_theme_stylebox_override("normal", _make_btn_style(COL_ACTIVE if sel else COL_CARD, COL_GOLD if sel else Color(0.30, 0.78, 1.0, 0.45), 3 if sel else 1))
		b.add_theme_color_override("font_color", COL_GOLD if sel else COL_TEXT)
	_rebuild_rows()


func _build() -> void:
	var tab_row := HBoxContainer.new()
	tab_row.add_theme_constant_override("separation", 8)
	add_child(tab_row)
	for spec in [
		["shared", "SHARED"],
		["jedi", "JEDI"],
		["trooper", "CLONE TROOPER"],
		["vr", "VR (OPENXR)"],
	]:
		var tid := str(spec[0])
		var btn := _make_btn(str(spec[1]), COL_CYAN, 34)
		btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		btn.pressed.connect(func(): select_tab(tid))
		tab_row.add_child(btn)
		_tab_buttons[tid] = btn

	_status_lbl = Label.new()
	_status_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_status_lbl.add_theme_font_size_override("font_size", 12)
	_status_lbl.add_theme_color_override("font_color", COL_MUTED)
	add_child(_status_lbl)

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	add_child(scroll)

	_rows_box = VBoxContainer.new()
	_rows_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_rows_box.add_theme_constant_override("separation", 6)
	scroll.add_child(_rows_box)

	var footer := HBoxContainer.new()
	footer.add_theme_constant_override("separation", 10)
	add_child(footer)

	var hint := Label.new()
	hint.text = "Click any slot to rebind  ·  Esc cancels capture  ·  Saved automatically"
	hint.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hint.add_theme_font_size_override("font_size", 11)
	hint.add_theme_color_override("font_color", COL_MUTED)
	footer.add_child(hint)

	var btn_reset := _make_btn("Reset Defaults", COL_GOLD, 34)
	btn_reset.custom_minimum_size = Vector2(160, 34)
	btn_reset.pressed.connect(_on_reset_defaults)
	footer.add_child(btn_reset)


func _on_reset_defaults() -> void:
	cancel_capture()
	if _active_tab == "vr":
		GameConfig.vr_saber_grip_mode = "persistent"
		GameConfig.vr_two_hand_mode = "hold"
		GameConfig.vr_hand_collision_enabled = true
		GameConfig.reset_vr_bindings()
	else:
		var inp := get_node_or_null("/root/InputSetup")
		if inp != null and inp.has_method("reset_all_bindings_to_defaults"):
			inp.call("reset_all_bindings_to_defaults")
	_rebuild_rows()
	_refresh_status()


func _refresh_status() -> void:
	if _status_lbl == null:
		return
	if not _capturing_action.is_empty():
		var dev := "GAMEPAD BUTTON OR TRIGGER" if _capturing_gamepad else "KEY OR MOUSE BUTTON"
		_status_lbl.text = "PRESS ANY %s FOR '%s'  (ESC TO CANCEL)..." % [dev, _capturing_action.to_upper()]
		_status_lbl.add_theme_color_override("font_color", COL_GOLD)
	elif not _capturing_vr_action.is_empty():
		_status_lbl.text = "PRESS ANY VR CONTROLLER BUTTON / TRIGGER / GRIP FOR '%s'..." % _capturing_vr_action.to_upper()
		_status_lbl.add_theme_color_override("font_color", COL_GOLD)
	else:
		if _active_tab == "vr":
			_status_lbl.text = "Customize every OpenXR VR hand & button binding, saber grip persistence, and hand physics"
		else:
			_status_lbl.text = "Click a Keyboard/Mouse or Gamepad button slot to capture a custom binding"
		_status_lbl.add_theme_color_override("font_color", COL_MUTED)


func _rebuild_rows() -> void:
	if _rows_box == null:
		return
	for c in _rows_box.get_children():
		_rows_box.remove_child(c)
		c.queue_free()

	if _active_tab == "vr":
		_build_vr_tab_rows()
	else:
		_build_desktop_tab_rows(_active_tab)


func _build_desktop_tab_rows(category: String) -> void:
	var inp := get_node_or_null("/root/InputSetup")
	# Column header
	var hdr := HBoxContainer.new()
	hdr.add_theme_constant_override("separation", 8)
	_rows_box.add_child(hdr)
	for pair in [["ACTION", 0, HORIZONTAL_ALIGNMENT_LEFT], ["KEYBOARD / MOUSE", 175, HORIZONTAL_ALIGNMENT_CENTER], ["GAMEPAD (DS4 / XBOX)", 175, HORIZONTAL_ALIGNMENT_CENTER]]:
		var l := Label.new()
		l.text = str(pair[0])
		if int(pair[1]) == 0:
			l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		else:
			l.custom_minimum_size = Vector2(int(pair[1]), 0)
		l.horizontal_alignment = pair[2]
		l.add_theme_font_size_override("font_size", 11)
		l.add_theme_color_override("font_color", COL_MUTED)
		hdr.add_child(l)

	for spec in InputSetup.REBINDABLE_ACTIONS:
		if str(spec["category"]) != category:
			continue
		var act := str(spec["action"])
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 8)
		_rows_box.add_child(row)

		var lbl := Label.new()
		lbl.text = str(spec["label"])
		lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		lbl.add_theme_font_size_override("font_size", 13)
		lbl.add_theme_color_override("font_color", COL_TEXT)
		row.add_child(lbl)

		var kb_cap := (_capturing_action == act and not _capturing_gamepad)
		var kb_txt := "PRESS KEY..." if kb_cap else (str(inp.call("get_action_binding_label", act, false)) if inp != null else "—")
		var btn_kb := _make_btn(kb_txt, COL_GOLD if kb_cap else COL_CYAN, 30)
		btn_kb.custom_minimum_size = Vector2(175, 30)
		btn_kb.pressed.connect(func(): _begin_desktop_capture(act, false))
		row.add_child(btn_kb)

		var pad_cap := (_capturing_action == act and _capturing_gamepad)
		var pad_txt := "PRESS PAD..." if pad_cap else (str(inp.call("get_action_binding_label", act, true)) if inp != null else "—")
		var btn_pad := _make_btn(pad_txt, COL_GOLD if pad_cap else COL_BLUE_501, 30)
		btn_pad.custom_minimum_size = Vector2(175, 30)
		btn_pad.pressed.connect(func(): _begin_desktop_capture(act, true))
		row.add_child(btn_pad)


func _build_vr_tab_rows() -> void:
	# Top VR ergonomics quick-row (Persistent Saber Hold, 2-Hand Mode, Hand Collision)
	var mode_row := HBoxContainer.new()
	mode_row.add_theme_constant_override("separation", 8)
	_rows_box.add_child(mode_row)

	var btn_grip_mode := _make_btn("Saber Hold: %s" % ("NO-HOLD (PERSISTENT)" if GameConfig.vr_saber_grip_mode == "persistent" else "HOLD GRIP"), COL_GOLD, 32)
	btn_grip_mode.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn_grip_mode.pressed.connect(func():
		GameConfig.vr_saber_grip_mode = "hold_grip" if GameConfig.vr_saber_grip_mode == "persistent" else "persistent"
		GameConfig.save_settings()
		_rebuild_rows())
	mode_row.add_child(btn_grip_mode)

	var btn_2h_mode := _make_btn("2H Saber: %s" % ("TOGGLE" if GameConfig.vr_two_hand_mode == "toggle" else "HOLD OFF-GRIP"), COL_CYAN, 32)
	btn_2h_mode.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn_2h_mode.pressed.connect(func():
		GameConfig.vr_two_hand_mode = "toggle" if GameConfig.vr_two_hand_mode == "hold" else "hold"
		GameConfig.save_settings()
		_rebuild_rows())
	mode_row.add_child(btn_2h_mode)

	var btn_col := _make_btn("Hand Collision: %s" % ("ON" if GameConfig.vr_hand_collision_enabled else "OFF"), COL_BLUE_501, 32)
	btn_col.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn_col.pressed.connect(func():
		GameConfig.vr_hand_collision_enabled = not GameConfig.vr_hand_collision_enabled
		GameConfig.save_settings()
		_rebuild_rows())
	mode_row.add_child(btn_col)

	var hdr := HBoxContainer.new()
	hdr.add_theme_constant_override("separation", 8)
	_rows_box.add_child(hdr)
	for pair in [["VR ACTION", 0, HORIZONTAL_ALIGNMENT_LEFT], ["HAND", 115, HORIZONTAL_ALIGNMENT_CENTER], ["BUTTON / AXIS", 145, HORIZONTAL_ALIGNMENT_CENTER], ["LIVE", 92, HORIZONTAL_ALIGNMENT_CENTER]]:
		var l := Label.new()
		l.text = str(pair[0])
		if int(pair[1]) == 0:
			l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		else:
			l.custom_minimum_size = Vector2(int(pair[1]), 0)
		l.horizontal_alignment = pair[2]
		l.add_theme_font_size_override("font_size", 11)
		l.add_theme_color_override("font_color", COL_MUTED)
		hdr.add_child(l)

	for spec in GameConfig.VR_BINDABLE_ACTIONS:
		var aid := str(spec["id"])
		var b := GameConfig.get_vr_binding(aid)
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 8)
		_rows_box.add_child(row)

		var lbl := Label.new()
		lbl.text = str(spec["label"])
		lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		lbl.add_theme_font_size_override("font_size", 13)
		lbl.add_theme_color_override("font_color", COL_TEXT)
		row.add_child(lbl)

		var h_str := str(b["hand"])
		var btn_h := _make_btn(h_str.capitalize(), COL_CYAN, 30)
		btn_h.custom_minimum_size = Vector2(115, 30)
		btn_h.pressed.connect(func():
			var cur := GameConfig.get_vr_binding(aid)
			var idx := GameConfig.VR_HAND_CHOICES.find(str(cur["hand"]))
			var nxt := str(GameConfig.VR_HAND_CHOICES[(idx + 1) % GameConfig.VR_HAND_CHOICES.size()])
			GameConfig.set_vr_binding(aid, nxt, str(cur["input"]))
			_rebuild_rows())
		row.add_child(btn_h)

		var i_str := str(b["input"])
		var i_lbl := _format_vr_input_only(i_str)
		var btn_i := _make_btn(i_lbl, COL_GOLD, 30)
		btn_i.custom_minimum_size = Vector2(145, 30)
		btn_i.pressed.connect(func():
			var cur := GameConfig.get_vr_binding(aid)
			var idx := GameConfig.VR_INPUT_CHOICES.find(str(cur["input"]))
			var nxt := str(GameConfig.VR_INPUT_CHOICES[(idx + 1) % GameConfig.VR_INPUT_CHOICES.size()])
			GameConfig.set_vr_binding(aid, str(cur["hand"]), nxt)
			_rebuild_rows())
		row.add_child(btn_i)

		var cap_now := (_capturing_vr_action == aid)
		var btn_cap := _make_btn("LISTENING" if cap_now else "Bind VR", COL_GOLD if cap_now else COL_BLUE_501, 30)
		btn_cap.custom_minimum_size = Vector2(92, 30)
		btn_cap.pressed.connect(func(): _begin_vr_capture(aid))
		row.add_child(btn_cap)


func _format_vr_input_only(inp: String) -> String:
	match inp:
		"trigger": return "Trigger"
		"grip": return "Grip"
		"ax_button": return "A / X"
		"by_button": return "B / Y"
		"primary_click": return "Stick Click"
		"menu_button": return "Menu"
		_: return inp


func _begin_desktop_capture(action_name: String, gamepad_slot: bool) -> void:
	_capturing_vr_action = ""
	_capturing_action = action_name
	_capturing_gamepad = gamepad_slot
	_refresh_status()
	_rebuild_rows()


func _begin_vr_capture(vr_action_id: String) -> void:
	_capturing_action = ""
	_capturing_vr_action = vr_action_id
	_vr_capture_arm_t = 0.25 # brief grace so pointer click trigger doesn't self-capture!
	_refresh_status()
	_rebuild_rows()


func _input(event: InputEvent) -> void:
	if _capturing_action.is_empty():
		return
	if event is InputEventKey:
		var k := event as InputEventKey
		if not k.pressed or k.echo:
			return
		var code := k.physical_keycode if k.physical_keycode != KEY_NONE else k.keycode
		if code == KEY_ESCAPE:
			cancel_capture()
			get_viewport().set_input_as_handled()
			return
		if not _capturing_gamepad:
			var clean_k := InputEventKey.new()
			clean_k.physical_keycode = code
			_finish_desktop_capture(clean_k)
			get_viewport().set_input_as_handled()
	elif event is InputEventMouseButton and not _capturing_gamepad:
		var mb := event as InputEventMouseButton
		if not mb.pressed:
			return
		var clean_m := InputEventMouseButton.new()
		clean_m.button_index = mb.button_index
		_finish_desktop_capture(clean_m)
		get_viewport().set_input_as_handled()
	elif event is InputEventJoypadButton and _capturing_gamepad:
		var jb := event as InputEventJoypadButton
		if not jb.pressed:
			return
		var clean_j := InputEventJoypadButton.new()
		clean_j.button_index = jb.button_index
		_finish_desktop_capture(clean_j)
		get_viewport().set_input_as_handled()
	elif event is InputEventJoypadMotion and _capturing_gamepad:
		var jm := event as InputEventJoypadMotion
		if absf(jm.axis_value) < 0.72:
			return
		var clean_a := InputEventJoypadMotion.new()
		clean_a.axis = jm.axis
		clean_a.axis_value = 1.0 if jm.axis_value >= 0.0 else -1.0
		_finish_desktop_capture(clean_a)
		get_viewport().set_input_as_handled()


func _finish_desktop_capture(ev: InputEvent) -> void:
	var act := _capturing_action
	var pad := _capturing_gamepad
	_capturing_action = ""
	var inp := get_node_or_null("/root/InputSetup")
	if inp != null and inp.has_method("rebind_action"):
		inp.call("rebind_action", act, ev, pad)
	_refresh_status()
	_rebuild_rows()


func _process(delta: float) -> void:
	if _capturing_vr_action.is_empty():
		return
	if _vr_capture_arm_t > 0.0:
		_vr_capture_arm_t = maxf(0.0, _vr_capture_arm_t - delta)
		return
	var left_c: XRController3D = XRManager.get("_left_controller") as XRController3D if "_left_controller" in XRManager else null
	var right_c: XRController3D = XRManager.get("_right_controller") as XRController3D if "_right_controller" in XRManager else null
	var dom := GameConfig.vr_dominant_hand
	for pair in [["left", left_c], ["right", right_c]]:
		var side := str(pair[0])
		var ctrl := pair[1] as XRController3D
		if ctrl == null or not is_instance_valid(ctrl):
			continue
		var detected := ""
		if ctrl.has_method("get_float") and ctrl.get_float("trigger") >= 0.78:
			detected = "trigger"
		elif ctrl.has_method("get_float") and ctrl.get_float("grip") >= 0.78:
			detected = "grip"
		else:
			for bname in ["ax_button", "by_button", "primary_click", "menu_button"]:
				if ctrl.has_method("is_button_pressed") and ctrl.is_button_pressed(bname):
					detected = bname
					break
		if not detected.is_empty():
			var role := "dominant" if side == dom else "off"
			GameConfig.set_vr_binding(_capturing_vr_action, role, detected)
			_capturing_vr_action = ""
			XRManager.trigger_haptic(side, 0.45, 0.06, 190.0)
			_refresh_status()
			_rebuild_rows()
			return


func _make_btn(txt: String, accent: Color, h: int) -> Button:
	var btn := Button.new()
	btn.text = txt
	btn.custom_minimum_size = Vector2(0, h)
	btn.focus_mode = Control.FOCUS_ALL
	btn.add_theme_font_size_override("font_size", 12)
	btn.add_theme_color_override("font_color", COL_TEXT)
	btn.add_theme_color_override("font_hover_color", Color.WHITE)
	btn.add_theme_color_override("font_focus_color", COL_GOLD)
	btn.add_theme_stylebox_override("normal", _make_btn_style(COL_CARD, Color(accent.r, accent.g, accent.b, 0.62), 2))
	btn.add_theme_stylebox_override("hover", _make_btn_style(COL_HOVER, accent, 3))
	btn.add_theme_stylebox_override("focus", _make_btn_style(COL_HOVER, COL_GOLD, 3))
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
	sb.set_corner_radius_all(3)
	sb.content_margin_left = 10
	sb.content_margin_right = 10
	sb.content_margin_top = 4
	sb.content_margin_bottom = 4
	_style_cache[key] = sb
	return sb
