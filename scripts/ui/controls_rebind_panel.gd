class_name ControlsRebindPanel
extends VBoxContainer
## Complete Interactive Controls & Keybindings Panel (Desktop KB/M + Gamepad + OpenXR VR) (v2.0.0).
##
## Shared by both Main Menu -> Controls and Pause Menu -> Controls (including VRSpatialUI laser pointer!).
## Supports:
## - Live Key / Mouse / Gamepad Button & Analog Trigger capture per action (separate KB/M & Gamepad slots)
## - LMB capture-arm grace timer (0.15s) & UI chrome button hit-testing (Back / Cancel / Tabs / Reset)
## - Esc / Options cancel, Delete / Backspace / Clear button slot clearing, and thumbstick-drift filtering
## - Context-aware conflict detection & inline Swap / Clear resolution via InputSetup.find_binding_conflicts()
## - Per-category defaults reset via InputSetup.reset_category_to_defaults() + Reset All option
## - DualShock 4 / Gamepad focus persistence across row rebuilds & class-aware tab selection
## - Full OpenXR VR action remapping (Hand Role + Button/Axis cyclers AND live VR controller button capture!)

const COL_CARD := Color(0.055, 0.074, 0.122, 0.92)
const COL_HOVER := Color(0.115, 0.165, 0.270, 0.96)
const COL_ACTIVE := Color(0.18, 0.14, 0.06, 0.96)
const COL_GOLD := Color(0.92, 0.78, 0.42, 1.0)
const COL_AMBER := Color(1.00, 0.68, 0.20, 1.0)
const COL_AMBER_BG := Color(0.19, 0.12, 0.04, 0.95)
const COL_CYAN := Color(0.30, 0.78, 1.0, 1.0)
const COL_BLUE_501 := Color(0.24, 0.56, 1.0, 1.0)
const COL_DANGER := Color(0.86, 0.34, 0.26, 0.92)
const COL_TEXT := Color(0.93, 0.95, 0.98, 1.0)
const COL_MUTED := Color(0.60, 0.68, 0.80, 1.0)

const DESKTOP_CAPTURE_ARM_SEC := 0.15
const VR_CAPTURE_ARM_SEC := 0.25

const TAB_SPECS := [
	{"id": "shared",  "label": "GENERAL",       "reset_label": "Reset General"},
	{"id": "jedi",    "label": "JEDI",          "reset_label": "Reset Jedi"},
	{"id": "trooper", "label": "CLONE TROOPER", "reset_label": "Reset Trooper"},
	{"id": "vr",      "label": "VR (OPENXR)",   "reset_label": "Reset VR"},
]

const ACTION_SUBLABELS := {
	"target_lock": "Tap = Lock-On / Recenter  ·  R-Stick Flick = Cycle Target",
	"shoulder_swap": "Also L3 while Aiming / in Cover",
	"debug_swap_team": "Debug Hangar & Explore Sandbox only",
	"jedi_dodge": "Tap at impact for Precision Evade",
	"jedi_force_grab": "Hold to suspend  ·  Flick or release to Fling",
	"jedi_force_crush": "Hold while Force Gripping target (contextual)",
	"trooper_grenade": "Hold to aim parabolic arc  ·  Release to throw",
	"trooper_cover_move": "Hold while aiming distant cover  ·  Tap = Vault",
	"trooper_roll_crouch": "Tap = Combat Roll  ·  Hold = Crouch",
}

var _active_tab: String = "shared" # "shared", "jedi", "trooper", "vr"
var _tab_buttons: Dictionary = {}
var _scroll: ScrollContainer = null
var _rows_box: VBoxContainer = null
var _status_lbl: Label = null
var _btn_cancel_capture: Button = null
var _btn_reset_tab: Button = null
var _btn_reset_all: Button = null

var _conflict_bar: PanelContainer = null
var _conflict_lbl: Label = null
var _btn_conflict_swap: Button = null
var _btn_conflict_clear: Button = null
var _btn_conflict_keep: Button = null
var _conflict_info: Dictionary = {}

var _capturing_action: String = ""
var _capturing_gamepad: bool = false
var _desktop_capture_arm_t: float = 0.0
var _capturing_vr_action: String = ""
var _vr_capture_arm_t: float = 0.0
var _status_notice: String = ""

var _focus_targets: Dictionary = {}
var _last_edited_focus_key: String = ""
var _pending_focus_key: String = ""
var _external_protected_controls: Array = []
var _style_cache: Dictionary = {}


func _mark_input_handled() -> void:
	var _vp := get_viewport()
	if is_inside_tree() and _vp != null:
		_vp.set_input_as_handled()


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	add_theme_constant_override("separation", 8)
	_build()
	select_tab("vr" if XRManager.is_vr_active() else "shared")


func is_capturing() -> bool:
	return not _capturing_action.is_empty() or not _capturing_vr_action.is_empty()


func get_active_tab() -> String:
	return _active_tab


func register_protected_control(ctrl: Control) -> void:
	if ctrl == null or not is_instance_valid(ctrl):
		return
	if not _external_protected_controls.has(ctrl):
		_external_protected_controls.append(ctrl)


func get_last_conflicts() -> Array[String]:
	var out: Array[String] = []
	var raw: Variant = _conflict_info.get("conflicts", [])
	if raw is Array:
		for item in (raw as Array):
			out.append(str(item))
	return out


func cancel_capture(restore_focus: bool = true) -> void:
	var was_capturing: bool = is_capturing()
	_capturing_action = ""
	_capturing_vr_action = ""
	_desktop_capture_arm_t = 0.0
	_vr_capture_arm_t = 0.0
	if restore_focus and was_capturing and not _last_edited_focus_key.is_empty():
		_pending_focus_key = _last_edited_focus_key
	elif not restore_focus:
		_pending_focus_key = ""
	_refresh_status()
	_rebuild_rows()


func refresh() -> void:
	_refresh_conflict_bar()
	_rebuild_rows()
	_refresh_status()


func select_tab_for_class(actor_class: String) -> void:
	var key := actor_class.strip_edges().to_lower()
	if key == "vr" or key == "xr" or key.contains("openxr"):
		select_tab("vr")
	elif key.contains("trooper") or key.contains("clone") or key == "501st":
		select_tab("trooper")
	elif key.contains("jedi"):
		select_tab("jedi")
	else:
		select_tab("shared")


func select_tab(tab_id: String) -> void:
	var norm := tab_id.strip_edges().to_lower()
	if norm == "general":
		norm = "shared"
	if not _tab_buttons.has(norm):
		norm = "shared"
	_active_tab = norm
	_status_notice = ""
	_conflict_info.clear()
	_last_edited_focus_key = ""
	_pending_focus_key = ""
	_capturing_action = ""
	_capturing_vr_action = ""
	_desktop_capture_arm_t = 0.0
	_vr_capture_arm_t = 0.0
	for tid in _tab_buttons.keys():
		var b_raw: Variant = _tab_buttons[tid]
		if not is_instance_valid(b_raw) or not (b_raw is Button):
			continue
		var b := b_raw as Button
		var sel: bool = (str(tid) == _active_tab)
		b.add_theme_stylebox_override("normal", _make_btn_style(COL_ACTIVE if sel else COL_CARD, COL_GOLD if sel else Color(0.30, 0.78, 1.0, 0.45), 3 if sel else 1))
		b.add_theme_color_override("font_color", COL_GOLD if sel else COL_TEXT)
	if is_instance_valid(_btn_reset_tab):
		_btn_reset_tab.text = _get_tab_reset_label(_active_tab)
	_refresh_conflict_bar()
	_refresh_status()
	_rebuild_rows()


func _build() -> void:
	var tab_row := HBoxContainer.new()
	tab_row.name = "TabRow"
	tab_row.add_theme_constant_override("separation", 8)
	add_child(tab_row)
	for spec_raw in TAB_SPECS:
		var spec: Dictionary = spec_raw
		var tid: String = str(spec["id"])
		var btn := _make_btn(str(spec["label"]), COL_CYAN, 34)
		btn.name = "Tab_%s" % tid
		btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		btn.pressed.connect(func(): select_tab(tid))
		tab_row.add_child(btn)
		_tab_buttons[tid] = btn

	var status_row := HBoxContainer.new()
	status_row.name = "StatusRow"
	status_row.add_theme_constant_override("separation", 8)
	add_child(status_row)

	_status_lbl = Label.new()
	_status_lbl.name = "StatusLabel"
	_status_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_status_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_status_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status_lbl.add_theme_font_size_override("font_size", 12)
	_status_lbl.add_theme_color_override("font_color", COL_MUTED)
	status_row.add_child(_status_lbl)

	_btn_cancel_capture = _make_btn("Cancel", COL_DANGER, 28)
	_btn_cancel_capture.name = "CancelCaptureButton"
	_btn_cancel_capture.custom_minimum_size = Vector2(96, 28)
	_btn_cancel_capture.visible = false
	_btn_cancel_capture.pressed.connect(func(): cancel_capture(true))
	status_row.add_child(_btn_cancel_capture)

	_conflict_bar = PanelContainer.new()
	_conflict_bar.name = "ConflictBanner"
	_conflict_bar.visible = false
	_conflict_bar.add_theme_stylebox_override("panel", _make_btn_style(COL_AMBER_BG, COL_AMBER, 3))
	add_child(_conflict_bar)

	var conflict_row := HBoxContainer.new()
	conflict_row.add_theme_constant_override("separation", 8)
	_conflict_bar.add_child(conflict_row)

	_conflict_lbl = Label.new()
	_conflict_lbl.name = "ConflictLabel"
	_conflict_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_conflict_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_conflict_lbl.add_theme_font_size_override("font_size", 12)
	_conflict_lbl.add_theme_color_override("font_color", COL_AMBER)
	conflict_row.add_child(_conflict_lbl)

	_btn_conflict_swap = _make_btn("Swap", COL_GOLD, 28)
	_btn_conflict_swap.name = "ConflictSwapButton"
	_btn_conflict_swap.custom_minimum_size = Vector2(84, 28)
	_btn_conflict_swap.pressed.connect(resolve_conflict_swap)
	conflict_row.add_child(_btn_conflict_swap)

	_btn_conflict_clear = _make_btn("Clear Other", COL_DANGER, 28)
	_btn_conflict_clear.name = "ConflictClearButton"
	_btn_conflict_clear.custom_minimum_size = Vector2(104, 28)
	_btn_conflict_clear.pressed.connect(resolve_conflict_clear)
	conflict_row.add_child(_btn_conflict_clear)

	_btn_conflict_keep = _make_btn("Keep Both", COL_MUTED, 28)
	_btn_conflict_keep.name = "ConflictKeepButton"
	_btn_conflict_keep.custom_minimum_size = Vector2(92, 28)
	_btn_conflict_keep.pressed.connect(_dismiss_conflict)
	conflict_row.add_child(_btn_conflict_keep)

	_scroll = ScrollContainer.new()
	_scroll.name = "BindingsScroll"
	_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_scroll.follow_focus = true
	add_child(_scroll)

	_rows_box = VBoxContainer.new()
	_rows_box.name = "BindingsRows"
	_rows_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_rows_box.add_theme_constant_override("separation", 6)
	_scroll.add_child(_rows_box)

	var footer := HBoxContainer.new()
	footer.name = "FooterRow"
	footer.add_theme_constant_override("separation", 8)
	add_child(footer)

	var hint := Label.new()
	hint.text = "Click a slot to rebind  ·  Esc / Options cancels  ·  Del / Backspace or × clears  ·  Saved automatically"
	hint.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	hint.add_theme_font_size_override("font_size", 11)
	hint.add_theme_color_override("font_color", COL_MUTED)
	footer.add_child(hint)

	_btn_reset_tab = _make_btn("Reset General", COL_GOLD, 34)
	_btn_reset_tab.name = "ResetTabButton"
	_btn_reset_tab.custom_minimum_size = Vector2(148, 34)
	_btn_reset_tab.pressed.connect(_on_reset_tab_defaults)
	footer.add_child(_btn_reset_tab)

	_btn_reset_all = _make_btn("Reset All", COL_MUTED, 34)
	_btn_reset_all.name = "ResetAllButton"
	_btn_reset_all.custom_minimum_size = Vector2(106, 34)
	_btn_reset_all.pressed.connect(_on_reset_all_defaults)
	footer.add_child(_btn_reset_all)


func _on_reset_tab_defaults() -> void:
	_conflict_info.clear()
	_capturing_action = ""
	_capturing_vr_action = ""
	_desktop_capture_arm_t = 0.0
	_vr_capture_arm_t = 0.0
	_pending_focus_key = ""
	if _active_tab == "vr":
		GameConfig.vr_saber_grip_mode = "persistent"
		GameConfig.vr_two_hand_mode = "hold"
		GameConfig.vr_hand_collision_enabled = true
		GameConfig.vr_haptic_strength = 1.0
		GameConfig.reset_vr_bindings()
		_status_notice = "Reset VR bindings & ergonomics to defaults"
	else:
		var inp := get_node_or_null("/root/InputSetup")
		if inp != null and inp.has_method("reset_category_to_defaults"):
			inp.call("reset_category_to_defaults", _active_tab)
		elif inp != null and inp.has_method("reset_all_bindings_to_defaults"):
			inp.call("reset_all_bindings_to_defaults")
		_status_notice = "Reset %s bindings to defaults" % _get_tab_display_name(_active_tab)
	_refresh_conflict_bar()
	_rebuild_rows()
	_refresh_status()


func _on_reset_all_defaults() -> void:
	_conflict_info.clear()
	_capturing_action = ""
	_capturing_vr_action = ""
	_desktop_capture_arm_t = 0.0
	_vr_capture_arm_t = 0.0
	_pending_focus_key = ""
	var inp := get_node_or_null("/root/InputSetup")
	if inp != null and inp.has_method("reset_all_bindings_to_defaults"):
		inp.call("reset_all_bindings_to_defaults")
	GameConfig.vr_saber_grip_mode = "persistent"
	GameConfig.vr_two_hand_mode = "hold"
	GameConfig.vr_hand_collision_enabled = true
	GameConfig.vr_haptic_strength = 1.0
	GameConfig.reset_vr_bindings()
	_status_notice = "Reset all desktop, gamepad & VR bindings to defaults"
	_refresh_conflict_bar()
	_rebuild_rows()
	_refresh_status()


func _refresh_status() -> void:
	if _status_lbl == null:
		return
	var capturing: bool = is_capturing()
	if is_instance_valid(_btn_cancel_capture):
		_btn_cancel_capture.visible = capturing
	if not _capturing_action.is_empty():
		var dev := "GAMEPAD BUTTON OR TRIGGER" if _capturing_gamepad else "KEY OR MOUSE BUTTON"
		var cancel_hint := "ESC / OPTIONS TO CANCEL  ·  DEL / BACKSPACE TO CLEAR" if _capturing_gamepad else "ESC TO CANCEL  ·  DEL / BACKSPACE TO CLEAR"
		_status_lbl.text = "PRESS ANY %s FOR '%s'  (%s)..." % [dev, _get_action_display_label(_capturing_action).to_upper(), cancel_hint]
		_status_lbl.add_theme_color_override("font_color", COL_GOLD)
	elif not _capturing_vr_action.is_empty():
		_status_lbl.text = "PRESS ANY VR CONTROLLER BUTTON / TRIGGER / GRIP FOR '%s'..." % _capturing_vr_action.to_upper()
		_status_lbl.add_theme_color_override("font_color", COL_GOLD)
	elif not _status_notice.is_empty():
		_status_lbl.text = _status_notice
		_status_lbl.add_theme_color_override("font_color", COL_CYAN)
	else:
		if _active_tab == "vr":
			_status_lbl.text = "Customize every OpenXR VR hand & button binding, saber grip persistence, and hand physics"
		else:
			_status_lbl.text = "Click a Keyboard/Mouse or Gamepad slot to rebind  ·  Press Del / Backspace or × to clear a slot"
		_status_lbl.add_theme_color_override("font_color", COL_MUTED)


func _refresh_conflict_bar() -> void:
	if _conflict_bar == null or not is_instance_valid(_conflict_bar):
		return
	var conflicts := get_last_conflicts()
	if _conflict_info.is_empty() or conflicts.is_empty():
		_conflict_bar.visible = false
		return
	var ev: InputEvent = _conflict_info.get("new_event") as InputEvent
	var prev_ev: InputEvent = _conflict_info.get("prev_event") as InputEvent
	var ev_lbl: String = InputSetup.format_input_event(ev) if ev != null else "Input"
	var names := PackedStringArray()
	for c_act in conflicts:
		names.append(_get_action_display_label(c_act))
	_conflict_lbl.text = "Conflict: %s is already bound to %s." % [ev_lbl, ", ".join(names)]
	if is_instance_valid(_btn_conflict_swap):
		_btn_conflict_swap.visible = (prev_ev != null)
	_conflict_bar.visible = true


func resolve_conflict_swap() -> bool:
	var conflicts := get_last_conflicts()
	if _conflict_info.is_empty() or conflicts.is_empty():
		return false
	var prev_ev: InputEvent = _conflict_info.get("prev_event") as InputEvent
	var act: String = str(_conflict_info.get("action", ""))
	var pad: bool = (_conflict_info.get("gamepad", false) == true)
	var inp := get_node_or_null("/root/InputSetup")
	if inp == null or prev_ev == null:
		return false
	var primary_other: String = conflicts[0]
	var swapped: bool = false
	if inp.has_method("rebind_action"):
		swapped = (inp.call("rebind_action", primary_other, prev_ev, pad) == true)
	for i in range(1, conflicts.size()):
		if inp.has_method("clear_action_slot"):
			inp.call("clear_action_slot", conflicts[i], pad)
	_conflict_info.clear()
	_status_notice = "Swapped bindings between '%s' and '%s'" % [_get_action_display_label(act), _get_action_display_label(primary_other)]
	if not act.is_empty():
		_pending_focus_key = _slot_focus_key(act, pad)
	_refresh_conflict_bar()
	_refresh_status()
	_rebuild_rows()
	return swapped


func resolve_conflict_clear() -> void:
	var conflicts := get_last_conflicts()
	if _conflict_info.is_empty() or conflicts.is_empty():
		return
	var act: String = str(_conflict_info.get("action", ""))
	var pad: bool = (_conflict_info.get("gamepad", false) == true)
	var inp := get_node_or_null("/root/InputSetup")
	if inp != null and inp.has_method("clear_action_slot"):
		for c_act in conflicts:
			inp.call("clear_action_slot", c_act, pad)
	_conflict_info.clear()
	_status_notice = "Cleared conflicting binding(s) for '%s'" % _get_action_display_label(act)
	if not act.is_empty():
		_pending_focus_key = _slot_focus_key(act, pad)
	_refresh_conflict_bar()
	_refresh_status()
	_rebuild_rows()


func _dismiss_conflict() -> void:
	var act: String = str(_conflict_info.get("action", ""))
	var pad: bool = (_conflict_info.get("gamepad", false) == true)
	_conflict_info.clear()
	if not act.is_empty():
		_pending_focus_key = _slot_focus_key(act, pad)
	_refresh_conflict_bar()
	_refresh_status()
	if not _pending_focus_key.is_empty():
		call_deferred("_apply_pending_focus", _pending_focus_key)


func _rebuild_rows() -> void:
	if _rows_box == null:
		return
	_focus_targets.clear()
	for c in _rows_box.get_children():
		_rows_box.remove_child(c)
		c.queue_free()

	if _active_tab == "vr":
		_build_vr_tab_rows()
	else:
		_build_desktop_tab_rows(_active_tab)

	if not _pending_focus_key.is_empty() and _focus_targets.has(_pending_focus_key):
		var target_key := _pending_focus_key
		_pending_focus_key = ""
		var ctrl_raw: Variant = _focus_targets[target_key]
		if is_instance_valid(ctrl_raw) and ctrl_raw is Control and is_visible_in_tree():
			(ctrl_raw as Control).grab_focus()
		call_deferred("_apply_pending_focus", target_key)


func _apply_pending_focus(target_key: String) -> void:
	if not is_inside_tree() or not is_visible_in_tree():
		return
	if not _focus_targets.has(target_key):
		return
	var ctrl_raw: Variant = _focus_targets[target_key]
	if is_instance_valid(ctrl_raw) and ctrl_raw is Control and (ctrl_raw as Control).is_visible_in_tree():
		(ctrl_raw as Control).grab_focus()


func _build_desktop_tab_rows(category: String) -> void:
	var inp := get_node_or_null("/root/InputSetup")
	# Column header
	var hdr := HBoxContainer.new()
	hdr.add_theme_constant_override("separation", 8)
	_rows_box.add_child(hdr)
	for pair in [["ACTION", 0, HORIZONTAL_ALIGNMENT_LEFT], ["KEYBOARD / MOUSE", 186, HORIZONTAL_ALIGNMENT_CENTER], ["GAMEPAD (DS4 / XBOX)", 186, HORIZONTAL_ALIGNMENT_CENTER]]:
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

	var conflicts := get_last_conflicts()
	var conflict_pad: bool = (_conflict_info.get("gamepad", false) == true)

	for spec_raw in InputSetup.REBINDABLE_ACTIONS:
		var spec: Dictionary = spec_raw
		if str(spec["category"]) != category:
			continue
		var act: String = str(spec["action"])
		var row := HBoxContainer.new()
		row.name = "Row_%s" % act
		row.add_theme_constant_override("separation", 6)
		_rows_box.add_child(row)

		var label_box := VBoxContainer.new()
		label_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		label_box.size_flags_vertical = Control.SIZE_SHRINK_CENTER
		label_box.add_theme_constant_override("separation", 1)
		row.add_child(label_box)

		var lbl := Label.new()
		lbl.text = str(spec["label"])
		lbl.add_theme_font_size_override("font_size", 13)
		lbl.add_theme_color_override("font_color", COL_TEXT)
		label_box.add_child(lbl)

		if ACTION_SUBLABELS.has(act):
			var sub := Label.new()
			sub.text = str(ACTION_SUBLABELS[act])
			sub.add_theme_font_size_override("font_size", 10)
			sub.add_theme_color_override("font_color", COL_MUTED)
			label_box.add_child(sub)

		var kb_cap: bool = (_capturing_action == act and not _capturing_gamepad)
		var kb_bound: String = str(inp.call("get_action_binding_label", act, false)) if inp != null else "—"
		var kb_txt: String = "PRESS KEY..." if kb_cap else kb_bound
		var kb_is_conflict: bool = (not conflict_pad and conflicts.has(act))
		var kb_accent: Color = COL_GOLD if kb_cap else (COL_AMBER if kb_is_conflict else COL_CYAN)
		var btn_kb := _make_btn(kb_txt, kb_accent, 30)
		btn_kb.name = "BindKB_%s" % act
		btn_kb.custom_minimum_size = Vector2(154, 30)
		btn_kb.pressed.connect(func(): _begin_desktop_capture(act, false))
		btn_kb.gui_input.connect(func(ev: InputEvent): _on_slot_btn_gui_input(ev, act, false))
		row.add_child(btn_kb)
		_focus_targets[_slot_focus_key(act, false)] = btn_kb

		var btn_kb_clr := _make_btn("×", COL_MUTED, 30)
		btn_kb_clr.name = "ClearKB_%s" % act
		btn_kb_clr.custom_minimum_size = Vector2(28, 30)
		btn_kb_clr.tooltip_text = "Clear Keyboard/Mouse binding"
		btn_kb_clr.disabled = (kb_bound == "Unbound" or kb_cap)
		btn_kb_clr.pressed.connect(func(): _clear_desktop_slot(act, false, false))
		row.add_child(btn_kb_clr)
		_focus_targets["kb_clr|%s" % act] = btn_kb_clr

		var pad_cap: bool = (_capturing_action == act and _capturing_gamepad)
		var pad_bound: String = str(inp.call("get_action_binding_label", act, true)) if inp != null else "—"
		var pad_txt: String = "PRESS PAD..." if pad_cap else pad_bound
		var pad_is_conflict: bool = (conflict_pad and conflicts.has(act))
		var pad_accent: Color = COL_GOLD if pad_cap else (COL_AMBER if pad_is_conflict else COL_BLUE_501)
		var btn_pad := _make_btn(pad_txt, pad_accent, 30)
		btn_pad.name = "BindPad_%s" % act
		btn_pad.custom_minimum_size = Vector2(154, 30)
		btn_pad.pressed.connect(func(): _begin_desktop_capture(act, true))
		btn_pad.gui_input.connect(func(ev: InputEvent): _on_slot_btn_gui_input(ev, act, true))
		row.add_child(btn_pad)
		_focus_targets[_slot_focus_key(act, true)] = btn_pad

		var btn_pad_clr := _make_btn("×", COL_MUTED, 30)
		btn_pad_clr.name = "ClearPad_%s" % act
		btn_pad_clr.custom_minimum_size = Vector2(28, 30)
		btn_pad_clr.tooltip_text = "Clear Gamepad binding"
		btn_pad_clr.disabled = (pad_bound == "Unbound" or pad_cap)
		btn_pad_clr.pressed.connect(func(): _clear_desktop_slot(act, true, false))
		row.add_child(btn_pad_clr)
		_focus_targets["pad_clr|%s" % act] = btn_pad_clr


func _build_vr_tab_rows() -> void:
	# Top VR ergonomics quick-row (Persistent Saber Hold, 2-Hand Mode, Hand Collision)
	var mode_row := HBoxContainer.new()
	mode_row.add_theme_constant_override("separation", 8)
	_rows_box.add_child(mode_row)

	var btn_grip_mode := _make_btn("Saber Hold: %s" % ("NO-HOLD (PERSISTENT)" if GameConfig.vr_saber_grip_mode == "persistent" else "HOLD GRIP"), COL_GOLD, 32)
	btn_grip_mode.name = "VRGripModeButton"
	btn_grip_mode.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn_grip_mode.pressed.connect(func():
		GameConfig.vr_saber_grip_mode = "hold_grip" if GameConfig.vr_saber_grip_mode == "persistent" else "persistent"
		GameConfig.save_settings()
		_pending_focus_key = "vr_mode|grip"
		_rebuild_rows())
	mode_row.add_child(btn_grip_mode)
	_focus_targets["vr_mode|grip"] = btn_grip_mode

	var btn_2h_mode := _make_btn("2H Saber: %s" % ("TOGGLE" if GameConfig.vr_two_hand_mode == "toggle" else "HOLD OFF-GRIP"), COL_CYAN, 32)
	btn_2h_mode.name = "VRTwoHandModeButton"
	btn_2h_mode.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn_2h_mode.pressed.connect(func():
		GameConfig.vr_two_hand_mode = "toggle" if GameConfig.vr_two_hand_mode == "hold" else "hold"
		GameConfig.save_settings()
		_pending_focus_key = "vr_mode|2h"
		_rebuild_rows())
	mode_row.add_child(btn_2h_mode)
	_focus_targets["vr_mode|2h"] = btn_2h_mode

	var btn_col := _make_btn("Hand Collision: %s" % ("ON" if GameConfig.vr_hand_collision_enabled else "OFF"), COL_BLUE_501, 32)
	btn_col.name = "VRHandCollisionButton"
	btn_col.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn_col.pressed.connect(func():
		GameConfig.vr_hand_collision_enabled = not GameConfig.vr_hand_collision_enabled
		GameConfig.save_settings()
		_pending_focus_key = "vr_mode|col"
		_rebuild_rows())
	mode_row.add_child(btn_col)
	_focus_targets["vr_mode|col"] = btn_col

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

	for spec_raw in GameConfig.VR_BINDABLE_ACTIONS:
		var spec: Dictionary = spec_raw
		var aid: String = str(spec["id"])
		var b: Dictionary = GameConfig.get_vr_binding(aid)
		var row := HBoxContainer.new()
		row.name = "VRRow_%s" % aid
		row.add_theme_constant_override("separation", 8)
		_rows_box.add_child(row)

		var lbl := Label.new()
		lbl.text = str(spec["label"])
		lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		lbl.add_theme_font_size_override("font_size", 13)
		lbl.add_theme_color_override("font_color", COL_TEXT)
		row.add_child(lbl)

		var h_str: String = str(b["hand"])
		var btn_h := _make_btn(h_str.capitalize(), COL_CYAN, 30)
		btn_h.name = "VRHand_%s" % aid
		btn_h.custom_minimum_size = Vector2(115, 30)
		btn_h.pressed.connect(func():
			var cur: Dictionary = GameConfig.get_vr_binding(aid)
			var idx: int = GameConfig.VR_HAND_CHOICES.find(str(cur["hand"]))
			var nxt: String = str(GameConfig.VR_HAND_CHOICES[(idx + 1) % GameConfig.VR_HAND_CHOICES.size()])
			GameConfig.set_vr_binding(aid, nxt, str(cur["input"]))
			_pending_focus_key = "vr_hand|%s" % aid
			_rebuild_rows())
		row.add_child(btn_h)
		_focus_targets["vr_hand|%s" % aid] = btn_h

		var i_str: String = str(b["input"])
		var i_lbl: String = _format_vr_input_only(i_str)
		var btn_i := _make_btn(i_lbl, COL_GOLD, 30)
		btn_i.name = "VRInput_%s" % aid
		btn_i.custom_minimum_size = Vector2(145, 30)
		btn_i.pressed.connect(func():
			var cur: Dictionary = GameConfig.get_vr_binding(aid)
			var idx: int = GameConfig.VR_INPUT_CHOICES.find(str(cur["input"]))
			var nxt: String = str(GameConfig.VR_INPUT_CHOICES[(idx + 1) % GameConfig.VR_INPUT_CHOICES.size()])
			GameConfig.set_vr_binding(aid, str(cur["hand"]), nxt)
			_pending_focus_key = "vr_inp|%s" % aid
			_rebuild_rows())
		row.add_child(btn_i)
		_focus_targets["vr_inp|%s" % aid] = btn_i

		var cap_now: bool = (_capturing_vr_action == aid)
		var btn_cap := _make_btn("LISTENING" if cap_now else "Bind VR", COL_GOLD if cap_now else COL_BLUE_501, 30)
		btn_cap.name = "VRCap_%s" % aid
		btn_cap.custom_minimum_size = Vector2(92, 30)
		btn_cap.pressed.connect(func(): _begin_vr_capture(aid))
		row.add_child(btn_cap)
		_focus_targets["vr_cap|%s" % aid] = btn_cap


func _format_vr_input_only(inp: String) -> String:
	match inp:
		"trigger": return "Trigger"
		"grip": return "Grip"
		"ax_button": return "A / X"
		"by_button": return "B / Y"
		"primary_click": return "Stick Click"
		"menu_button": return "Menu"
		_: return inp


func _slot_focus_key(action_name: String, gamepad_slot: bool) -> String:
	return "%s|%s" % ["pad" if gamepad_slot else "kb", action_name]


func _get_action_display_label(action_name: String) -> String:
	for spec_raw in InputSetup.REBINDABLE_ACTIONS:
		var spec: Dictionary = spec_raw
		if str(spec["action"]) == action_name:
			return str(spec["label"])
	return action_name


func _get_tab_display_name(tab_id: String) -> String:
	for spec_raw in TAB_SPECS:
		var spec: Dictionary = spec_raw
		if str(spec["id"]) == tab_id:
			return str(spec["label"]).capitalize()
	return tab_id.capitalize()


func _get_tab_reset_label(tab_id: String) -> String:
	for spec_raw in TAB_SPECS:
		var spec: Dictionary = spec_raw
		if str(spec["id"]) == tab_id:
			return str(spec["reset_label"])
	return "Reset Defaults"


func _on_slot_btn_gui_input(event: InputEvent, action_name: String, gamepad_slot: bool) -> void:
	if is_capturing():
		return
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.pressed and mb.button_index == MOUSE_BUTTON_RIGHT:
			_clear_desktop_slot(action_name, gamepad_slot, false)
			_mark_input_handled()
	elif event is InputEventKey:
		var k := event as InputEventKey
		if k.pressed and not k.echo:
			var code := k.physical_keycode if k.physical_keycode != KEY_NONE else k.keycode
			if code == KEY_DELETE or code == KEY_BACKSPACE:
				_clear_desktop_slot(action_name, gamepad_slot, false)
				_mark_input_handled()


func _begin_desktop_capture(action_name: String, gamepad_slot: bool) -> void:
	_capturing_vr_action = ""
	_capturing_action = action_name
	_capturing_gamepad = gamepad_slot
	_desktop_capture_arm_t = DESKTOP_CAPTURE_ARM_SEC
	_status_notice = ""
	_last_edited_focus_key = _slot_focus_key(action_name, gamepad_slot)
	_pending_focus_key = _last_edited_focus_key
	_refresh_status()
	_rebuild_rows()


func _begin_vr_capture(vr_action_id: String) -> void:
	_capturing_action = ""
	_capturing_vr_action = vr_action_id
	_vr_capture_arm_t = VR_CAPTURE_ARM_SEC # brief grace so pointer click trigger doesn't self-capture!
	_status_notice = ""
	_last_edited_focus_key = "vr_cap|%s" % vr_action_id
	_pending_focus_key = _last_edited_focus_key
	_refresh_status()
	_rebuild_rows()


func _clear_desktop_slot(action_name: String, gamepad_slot: bool, from_capture: bool) -> void:
	if from_capture:
		_capturing_action = ""
		_desktop_capture_arm_t = 0.0
	_conflict_info.clear()
	var inp := get_node_or_null("/root/InputSetup")
	if inp != null and inp.has_method("clear_action_slot"):
		inp.call("clear_action_slot", action_name, gamepad_slot)
	_status_notice = "Cleared %s binding for '%s'" % ["Gamepad" if gamepad_slot else "Keyboard/Mouse", _get_action_display_label(action_name)]
	_last_edited_focus_key = _slot_focus_key(action_name, gamepad_slot)
	_pending_focus_key = _last_edited_focus_key
	_refresh_conflict_bar()
	_refresh_status()
	_rebuild_rows()


func _get_first_slot_event(action_name: String, gamepad_slot: bool) -> InputEvent:
	if not InputMap.has_action(action_name):
		return null
	for existing_ev in InputMap.action_get_events(action_name):
		if InputSetup.is_gamepad_event(existing_ev) == gamepad_slot:
			return existing_ev
	return null


func _is_point_over_protected_button(point: Vector2) -> bool:
	for b_raw: Variant in _tab_buttons.values():
		if is_instance_valid(b_raw) and b_raw is Control:
			var b := b_raw as Control
			if b.is_visible_in_tree() and b.get_global_rect().has_point(point):
				return true
	for ctrl_raw: Variant in [_btn_cancel_capture, _btn_reset_tab, _btn_reset_all, _btn_conflict_swap, _btn_conflict_clear, _btn_conflict_keep]:
		if is_instance_valid(ctrl_raw) and ctrl_raw is Control:
			var ctrl := ctrl_raw as Control
			if ctrl.is_visible_in_tree() and ctrl.get_global_rect().has_point(point):
				return true
	for ext_raw: Variant in _external_protected_controls:
		if is_instance_valid(ext_raw) and ext_raw is Control:
			var ext := ext_raw as Control
			if ext.is_visible_in_tree() and ext.get_global_rect().has_point(point):
				return true
	# Protect scrollbars & other row buttons inside _rows_box so scrolling or clicking another row
	# switches/clears cleanly instead of binding LMB to the currently capturing action.
	if _scroll != null and is_instance_valid(_scroll):
		var vbar: VScrollBar = _scroll.get_v_scroll_bar()
		if vbar != null and is_instance_valid(vbar) and vbar.is_visible_in_tree() and vbar.get_global_rect().has_point(point):
			return true
		var hbar: HScrollBar = _scroll.get_h_scroll_bar()
		if hbar != null and is_instance_valid(hbar) and hbar.is_visible_in_tree() and hbar.get_global_rect().has_point(point):
			return true
	if _rows_box != null and is_instance_valid(_rows_box):
		var active_btn: Control = null
		if not _capturing_action.is_empty():
			var act_v: Variant = _focus_targets.get(_slot_focus_key(_capturing_action, _capturing_gamepad), null)
			if is_instance_valid(act_v) and act_v is Control:
				active_btn = act_v as Control
		var clip_by_scroll: bool = (_scroll != null and is_instance_valid(_scroll) and _scroll.is_visible_in_tree())
		if not clip_by_scroll or _scroll.get_global_rect().has_point(point):
			for node_raw: Variant in _rows_box.find_children("*", "BaseButton", true, false):
				if not is_instance_valid(node_raw) or not (node_raw is Control):
					continue
				var rb := node_raw as Control
				if rb == active_btn:
					continue
				if rb.is_visible_in_tree() and rb.get_global_rect().has_point(point):
					return true
	# Also protect sibling header buttons in the hosting card (e.g. PauseMenu Back / MainMenu CLOSE).
	var host := get_parent()
	if is_instance_valid(host) and host is Control:
		var siblings := host.find_children("*", "BaseButton", true, false)
		for node_raw: Variant in siblings:
			if not is_instance_valid(node_raw) or not (node_raw is Control):
				continue
			var sb := node_raw as Control
			if sb == self or is_ancestor_of(sb):
				continue
			if sb.is_visible_in_tree() and sb.get_global_rect().has_point(point):
				return true
	return false


func _input(event: InputEvent) -> void:
	if _capturing_action.is_empty() or not is_visible_in_tree():
		return
	if event is InputEventKey:
		var k := event as InputEventKey
		if not k.pressed or k.echo:
			return
		var code := k.physical_keycode if k.physical_keycode != KEY_NONE else k.keycode
		if code == KEY_ESCAPE:
			cancel_capture(true)
			_mark_input_handled()
			return
		if code == KEY_DELETE or code == KEY_BACKSPACE:
			_clear_desktop_slot(_capturing_action, _capturing_gamepad, true)
			_mark_input_handled()
			return
		if _desktop_capture_arm_t > 0.0 and (code == KEY_ENTER or code == KEY_KP_ENTER or code == KEY_SPACE):
			_mark_input_handled()
			return
		if not _capturing_gamepad:
			var clean_k := InputEventKey.new()
			clean_k.physical_keycode = code
			_finish_desktop_capture(clean_k)
			_mark_input_handled()
	elif event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if not mb.pressed:
			return
		if mb.button_index == MOUSE_BUTTON_WHEEL_UP or mb.button_index == MOUSE_BUTTON_WHEEL_DOWN or mb.button_index == MOUSE_BUTTON_WHEEL_LEFT or mb.button_index == MOUSE_BUTTON_WHEEL_RIGHT:
			return
		if mb.button_index == MOUSE_BUTTON_LEFT:
			var hit_chrome: bool = _is_point_over_protected_button(mb.global_position)
			if not hit_chrome and mb.position != mb.global_position:
				hit_chrome = _is_point_over_protected_button(mb.position)
			if hit_chrome:
				# Let Back / Cancel / Tab / Reset / Conflict buttons receive the click without binding LMB.
				return
			if _desktop_capture_arm_t > 0.0:
				# Grace period after clicking a row button prevents instantaneous self-capture of LMB.
				_mark_input_handled()
				return
		if not _capturing_gamepad:
			var clean_m := InputEventMouseButton.new()
			clean_m.button_index = mb.button_index
			_finish_desktop_capture(clean_m)
			_mark_input_handled()
	elif event is InputEventJoypadButton and _capturing_gamepad:
		var jb := event as InputEventJoypadButton
		if not jb.pressed:
			return
		if _desktop_capture_arm_t > 0.0:
			_mark_input_handled()
			return
		if (jb.button_index == JOY_BUTTON_START and _capturing_action != "pause") or (jb.button_index == JOY_BUTTON_BACK and _capturing_action == "pause"):
			cancel_capture(true)
			_mark_input_handled()
			return
		var clean_j := InputEventJoypadButton.new()
		clean_j.button_index = jb.button_index
		_finish_desktop_capture(clean_j)
		_mark_input_handled()
	elif event is InputEventJoypadMotion and _capturing_gamepad:
		var jm := event as InputEventJoypadMotion
		if _desktop_capture_arm_t > 0.0:
			return
		var is_axis_action: bool = _capturing_action.begins_with("move_") or _capturing_action.begins_with("look_")
		var is_trigger_axis: bool = (jm.axis == JOY_AXIS_TRIGGER_LEFT or jm.axis == JOY_AXIS_TRIGGER_RIGHT)
		if not is_axis_action and not is_trigger_axis:
			return
		if is_trigger_axis:
			if jm.axis_value < 0.72:
				return
		elif absf(jm.axis_value) < 0.72:
			return
		var clean_a := InputEventJoypadMotion.new()
		clean_a.axis = jm.axis
		clean_a.axis_value = 1.0 if jm.axis_value >= 0.0 else -1.0
		_finish_desktop_capture(clean_a)
		_mark_input_handled()


func _finish_desktop_capture(ev: InputEvent) -> void:
	var act: String = _capturing_action
	var pad: bool = _capturing_gamepad
	_capturing_action = ""
	_desktop_capture_arm_t = 0.0
	var prev_ev: InputEvent = _get_first_slot_event(act, pad)
	var conflicts: Array[String] = []
	var inp := get_node_or_null("/root/InputSetup")
	if inp != null and inp.has_method("find_binding_conflicts"):
		var raw_conflicts: Variant = inp.call("find_binding_conflicts", act, ev, pad)
		if raw_conflicts is Array:
			for c_item in (raw_conflicts as Array):
				conflicts.append(str(c_item))
	if inp != null and inp.has_method("rebind_action"):
		inp.call("rebind_action", act, ev, pad)
	if conflicts.is_empty():
		_conflict_info.clear()
		_status_notice = "Bound '%s' to %s" % [_get_action_display_label(act), InputSetup.format_input_event(ev)]
	else:
		_conflict_info = {
			"action": act,
			"gamepad": pad,
			"new_event": ev,
			"prev_event": prev_ev,
			"conflicts": conflicts,
		}
		_status_notice = ""
	_last_edited_focus_key = _slot_focus_key(act, pad)
	_pending_focus_key = _last_edited_focus_key
	_refresh_conflict_bar()
	_refresh_status()
	_rebuild_rows()


func _process(delta: float) -> void:
	if _desktop_capture_arm_t > 0.0:
		_desktop_capture_arm_t = maxf(0.0, _desktop_capture_arm_t - delta)
	if _capturing_vr_action.is_empty():
		return
	if _vr_capture_arm_t > 0.0:
		_vr_capture_arm_t = maxf(0.0, _vr_capture_arm_t - delta)
		return
	var left_raw: Variant = XRManager.get("_left_controller") if "_left_controller" in XRManager else null
	var right_raw: Variant = XRManager.get("_right_controller") if "_right_controller" in XRManager else null
	var left_c: XRController3D = (left_raw as XRController3D) if (is_instance_valid(left_raw) and left_raw is XRController3D) else null
	var right_c: XRController3D = (right_raw as XRController3D) if (is_instance_valid(right_raw) and right_raw is XRController3D) else null
	var dom := GameConfig.vr_dominant_hand
	for pair in [["left", left_c], ["right", right_c]]:
		var side := str(pair[0])
		var ctrl_raw: Variant = pair[1]
		if not is_instance_valid(ctrl_raw) or not (ctrl_raw is XRController3D):
			continue
		var ctrl := ctrl_raw as XRController3D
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
			var vr_aid := _capturing_vr_action
			var role := "dominant" if side == dom else "off"
			GameConfig.set_vr_binding(vr_aid, role, detected)
			_capturing_vr_action = ""
			_pending_focus_key = "vr_cap|%s" % vr_aid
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
