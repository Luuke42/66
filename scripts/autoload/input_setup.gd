extends Node
## Programmatic DualShock 4 + Xbox + Keyboard/Mouse InputMap registration.

func _ready() -> void:
	register_all_actions()


func register_all_actions() -> void:
	# Shared movement & camera
	_ensure_axis_action("move_left",    KEY_A, JOY_AXIS_LEFT_X, -1.0)
	_ensure_axis_action("move_right",   KEY_D, JOY_AXIS_LEFT_X,  1.0)
	_ensure_axis_action("move_forward", KEY_W, JOY_AXIS_LEFT_Y, -1.0)
	_ensure_axis_action("move_back",    KEY_S, JOY_AXIS_LEFT_Y,  1.0)

	_ensure_axis_action("look_left",    KEY_LEFT,  JOY_AXIS_RIGHT_X, -1.0)
	_ensure_axis_action("look_right",   KEY_RIGHT, JOY_AXIS_RIGHT_X,  1.0)
	_ensure_axis_action("look_up",      KEY_UP,    JOY_AXIS_RIGHT_Y, -1.0)
	_ensure_axis_action("look_down",    KEY_DOWN,  JOY_AXIS_RIGHT_Y,  1.0)

	_ensure_button_action("sprint_toggle", [KEY_SHIFT], [JOY_BUTTON_LEFT_STICK])
	_ensure_button_action("camera_center", [KEY_Z],     [])
	_ensure_button_action("target_lock",   [KEY_TAB],   [JOY_BUTTON_RIGHT_STICK], [MOUSE_BUTTON_MIDDLE])
	_ensure_button_action("shoulder_swap", [KEY_C],     [])
	_ensure_button_action("pause",         [KEY_ESCAPE],[JOY_BUTTON_START])

	# Jedi DualShock 4 controls
	_ensure_button_action("jedi_jump",         [KEY_SPACE], [JOY_BUTTON_A])             # Cross (X)
	_ensure_button_action("jedi_light_attack", [],          [JOY_BUTTON_X], [MOUSE_BUTTON_LEFT])   # Square
	_ensure_button_action("jedi_heavy_attack", [KEY_Q],     [JOY_BUTTON_Y])             # Triangle (non-conflicting heavy)
	_ensure_button_action("jedi_dodge",        [KEY_ALT],   [JOY_BUTTON_B])             # Circle
	_ensure_trigger_action("jedi_defend",      KEY_E,       JOY_AXIS_TRIGGER_LEFT, MOUSE_BUTTON_RIGHT) # L2
	_ensure_button_action("jedi_force_grab",   [KEY_F],     [JOY_BUTTON_LEFT_SHOULDER])                # L1
	_ensure_trigger_action("jedi_force_push",  KEY_G,       JOY_AXIS_TRIGGER_RIGHT)     # R2
	_ensure_trigger_action("jedi_force_crush", KEY_NONE,    JOY_AXIS_TRIGGER_RIGHT, MOUSE_BUTTON_LEFT) # Contextual while gripping
	_ensure_button_action("jedi_force_pull",   [KEY_R],     [JOY_BUTTON_RIGHT_SHOULDER])# R1
	_ensure_button_action("jedi_toggle_saber", [KEY_T],     [JOY_BUTTON_DPAD_UP])
	_ensure_button_action("jedi_saber_throw",  [KEY_X],     [JOY_BUTTON_DPAD_DOWN], [MOUSE_BUTTON_XBUTTON1])

	# Clone Trooper DualShock 4 controls
	_ensure_button_action("trooper_toggle_fpv",  [KEY_V],      [JOY_BUTTON_DPAD_DOWN])
	_ensure_trigger_action("trooper_aim",        KEY_NONE,     JOY_AXIS_TRIGGER_LEFT, MOUSE_BUTTON_RIGHT) # L2
	_ensure_trigger_action("trooper_shoot",      KEY_NONE,     JOY_AXIS_TRIGGER_RIGHT, MOUSE_BUTTON_LEFT) # R2
	_ensure_button_action("trooper_cover",       [KEY_E],      [JOY_BUTTON_RIGHT_SHOULDER]) # R1
	_ensure_button_action("trooper_vault_climb", [KEY_SPACE],  [JOY_BUTTON_A])              # Cross (X)
	_ensure_button_action("trooper_cover_move",  [KEY_SPACE],  [JOY_BUTTON_A])              # Hold while aiming cover -> Cover-to-Cover Dash
	_ensure_button_action("trooper_roll_crouch", [KEY_ALT],    [JOY_BUTTON_B])              # Circle tap=roll, hold=crouch
	_ensure_button_action("trooper_crouch_kb",   [KEY_CTRL],   [])
	_ensure_button_action("trooper_melee",        [KEY_F],      [JOY_BUTTON_X])              # Square
	_ensure_button_action("trooper_flashlight",   [KEY_T],      [JOY_BUTTON_Y])              # Triangle
	_ensure_button_action("trooper_swap_weapon",  [KEY_Q],      [JOY_BUTTON_LEFT_SHOULDER])  # L1
	_ensure_button_action("trooper_select_rifle", [KEY_1],      [])
	_ensure_button_action("trooper_select_pistol",[KEY_2],      [])
	_ensure_button_action("trooper_cool_flush",   [KEY_R],      [JOY_BUTTON_DPAD_UP])        # R / D-Pad Up (also Square while overheated)
	_ensure_button_action("trooper_grenade",      [KEY_G, KEY_4], [JOY_BUTTON_DPAD_LEFT])    # Thermal Detonator (conflict-free DS4 + KB/M)
	_ensure_button_action("trooper_scan_dart",    [KEY_X, KEY_3], [JOY_BUTTON_DPAD_RIGHT])   # Tactical Scan Pulse (conflict-free DS4 + KB/M)

	# Debug Hangar Sandbox controls (instant Jedi <-> Clone Trooper possession switch)
	_ensure_button_action("debug_swap_team",      [KEY_F6],     [JOY_BUTTON_BACK])

	_configure_ui_gamepad_actions()
	if GameConfig != null and not GameConfig.custom_input_bindings.is_empty():
		apply_custom_bindings(GameConfig.custom_input_bindings)


const REBINDABLE_ACTIONS := [
	# Shared / Movement
	{"action": "move_forward",        "label": "Move Forward",                  "category": "shared",  "context_group": "locomotion"},
	{"action": "move_back",           "label": "Move Backward",                 "category": "shared",  "context_group": "locomotion"},
	{"action": "move_left",           "label": "Strafe Left",                   "category": "shared",  "context_group": "locomotion"},
	{"action": "move_right",          "label": "Strafe Right",                  "category": "shared",  "context_group": "locomotion"},
	{"action": "sprint_toggle",       "label": "Sprint Toggle",                 "category": "shared",  "context_group": "locomotion"},
	{"action": "target_lock",         "label": "Target Lock / Recenter",        "category": "shared",  "context_group": "camera"},
	{"action": "camera_center",       "label": "Center Camera",                 "category": "shared",  "context_group": "camera"},
	{"action": "shoulder_swap",       "label": "Swap Camera Shoulder",          "category": "shared",  "context_group": "camera_ads"},
	{"action": "debug_swap_team",     "label": "Swap Jedi / Clone (Debug Bay)", "category": "shared",  "context_group": "sandbox"},
	{"action": "pause",               "label": "Pause Menu",                    "category": "shared",  "context_group": "system"},
	# Jedi Combat & Force
	{"action": "jedi_light_attack",   "label": "Light Lightsaber Strike",       "category": "jedi",    "context_group": "jedi_combat"},
	{"action": "jedi_heavy_attack",   "label": "Heavy Lightsaber Strike",       "category": "jedi",    "context_group": "jedi_combat"},
	{"action": "jedi_defend",         "label": "Defend / Perfect Deflect",      "category": "jedi",    "context_group": "jedi_combat"},
	{"action": "jedi_dodge",          "label": "Dodge / Precision Evade",       "category": "jedi",    "context_group": "jedi_combat"},
	{"action": "jedi_jump",           "label": "Force Jump / Wall-Kick",        "category": "jedi",    "context_group": "jedi_combat"},
	{"action": "jedi_force_push",     "label": "Force Push (Hold to Charge)",   "category": "jedi",    "context_group": "jedi_combat"},
	{"action": "jedi_force_pull",     "label": "Force Pull",                    "category": "jedi",    "context_group": "jedi_combat"},
	{"action": "jedi_force_grab",     "label": "Force Grab / Fling",            "category": "jedi",    "context_group": "jedi_combat"},
	{"action": "jedi_force_crush",    "label": "Force Crush (Hold w/ Grab)",    "category": "jedi",    "context_group": "jedi_grab_ctx"},
	{"action": "jedi_saber_throw",    "label": "Lightsaber Throw (Boomerang)",  "category": "jedi",    "context_group": "jedi_combat"},
	{"action": "jedi_toggle_saber",   "label": "Ignite / Retract Lightsaber",   "category": "jedi",    "context_group": "jedi_combat"},
	# Clone Trooper Combat & Gear
	{"action": "trooper_shoot",       "label": "Fire Blaster",                  "category": "trooper", "context_group": "trooper_combat"},
	{"action": "trooper_aim",         "label": "Aim / Zoom (ADS)",              "category": "trooper", "context_group": "trooper_combat"},
	{"action": "trooper_cool_flush",  "label": "Vent / Active Cooling",         "category": "trooper", "context_group": "trooper_combat"},
	{"action": "trooper_swap_weapon", "label": "Swap Rifle / Sidearm",          "category": "trooper", "context_group": "trooper_combat"},
	{"action": "trooper_select_rifle","label": "Select DC-15S Carbine",         "category": "trooper", "context_group": "trooper_combat"},
	{"action": "trooper_select_pistol","label": "Select DC-17 Sidearm",         "category": "trooper", "context_group": "trooper_combat"},
	{"action": "trooper_grenade",     "label": "Aim / Throw Thermal Detonator", "category": "trooper", "context_group": "trooper_combat"},
	{"action": "trooper_scan_dart",   "label": "Tactical Scan Pulse",           "category": "trooper", "context_group": "trooper_combat"},
	{"action": "trooper_cover",       "label": "Take / Leave Cover",            "category": "trooper", "context_group": "trooper_combat"},
	{"action": "trooper_vault_climb", "label": "Vault / Climb / Hop",           "category": "trooper", "context_group": "trooper_combat"},
	{"action": "trooper_cover_move",  "label": "Cover-to-Cover Dash (Hold)",    "category": "trooper", "context_group": "trooper_cover_ctx"},
	{"action": "trooper_roll_crouch", "label": "Combat Roll / Hold Crouch",     "category": "trooper", "context_group": "trooper_combat"},
	{"action": "trooper_crouch_kb",   "label": "Crouch Toggle (Keyboard)",      "category": "trooper", "context_group": "trooper_combat"},
	{"action": "trooper_melee",       "label": "Rifle-Butt Melee Bash",         "category": "trooper", "context_group": "trooper_combat"},
	{"action": "trooper_flashlight",  "label": "Toggle Tactical Flashlight",    "category": "trooper", "context_group": "trooper_combat"},
	{"action": "trooper_toggle_fpv",  "label": "First / Third Person Toggle",   "category": "trooper", "context_group": "trooper_combat"},
]


static func is_gamepad_event(ev: InputEvent) -> bool:
	return ev is InputEventJoypadButton or ev is InputEventJoypadMotion


static func serialize_input_event(ev: InputEvent) -> Dictionary:
	if ev is InputEventKey:
		var k := ev as InputEventKey
		var code := k.physical_keycode if k.physical_keycode != KEY_NONE else k.keycode
		return {"type": "key", "code": int(code)}
	if ev is InputEventMouseButton:
		return {"type": "mouse", "button": int((ev as InputEventMouseButton).button_index)}
	if ev is InputEventJoypadButton:
		return {"type": "joy_btn", "button": int((ev as InputEventJoypadButton).button_index)}
	if ev is InputEventJoypadMotion:
		var jm := ev as InputEventJoypadMotion
		return {"type": "joy_axis", "axis": int(jm.axis), "value": 1.0 if jm.axis_value >= 0.0 else -1.0}
	return {}


static func deserialize_input_event(d: Dictionary) -> InputEvent:
	var t := str(d.get("type", ""))
	match t:
		"key":
			var ek := InputEventKey.new()
			ek.physical_keycode = int(d.get("code", KEY_NONE)) as Key
			return ek if ek.physical_keycode != KEY_NONE else null
		"mouse":
			var em := InputEventMouseButton.new()
			em.button_index = int(d.get("button", MOUSE_BUTTON_NONE)) as MouseButton
			return em if em.button_index != MOUSE_BUTTON_NONE else null
		"joy_btn":
			var ej := InputEventJoypadButton.new()
			ej.button_index = int(d.get("button", 0)) as JoyButton
			return ej
		"joy_axis":
			var ea := InputEventJoypadMotion.new()
			ea.axis = int(d.get("axis", 0)) as JoyAxis
			ea.axis_value = float(d.get("value", 1.0))
			return ea
	return null


static func format_input_event(ev: InputEvent) -> String:
	if ev == null:
		return "Unbound"
	if ev is InputEventKey:
		var k := ev as InputEventKey
		var code := k.physical_keycode if k.physical_keycode != KEY_NONE else k.keycode
		return OS.get_keycode_string(code)
	if ev is InputEventMouseButton:
		match (ev as InputEventMouseButton).button_index:
			MOUSE_BUTTON_LEFT: return "LMB"
			MOUSE_BUTTON_RIGHT: return "RMB"
			MOUSE_BUTTON_MIDDLE: return "MMB"
			MOUSE_BUTTON_WHEEL_UP: return "Wheel Up"
			MOUSE_BUTTON_WHEEL_DOWN: return "Wheel Down"
			MOUSE_BUTTON_XBUTTON1: return "Mouse 4"
			MOUSE_BUTTON_XBUTTON2: return "Mouse 5"
			_: return "Mouse %d" % int((ev as InputEventMouseButton).button_index)
	if ev is InputEventJoypadButton:
		match (ev as InputEventJoypadButton).button_index:
			JOY_BUTTON_A: return "Cross / A"
			JOY_BUTTON_B: return "Circle / B"
			JOY_BUTTON_X: return "Square / X"
			JOY_BUTTON_Y: return "Triangle / Y"
			JOY_BUTTON_LEFT_SHOULDER: return "L1 / LB"
			JOY_BUTTON_RIGHT_SHOULDER: return "R1 / RB"
			JOY_BUTTON_LEFT_STICK: return "L3"
			JOY_BUTTON_RIGHT_STICK: return "R3"
			JOY_BUTTON_DPAD_UP: return "D-Pad Up"
			JOY_BUTTON_DPAD_DOWN: return "D-Pad Down"
			JOY_BUTTON_DPAD_LEFT: return "D-Pad Left"
			JOY_BUTTON_DPAD_RIGHT: return "D-Pad Right"
			JOY_BUTTON_START: return "Options / Start"
			JOY_BUTTON_BACK: return "Share / Back"
			_: return "Pad %d" % int((ev as InputEventJoypadButton).button_index)
	if ev is InputEventJoypadMotion:
		var jm := ev as InputEventJoypadMotion
		if jm.axis == JOY_AXIS_TRIGGER_LEFT:
			return "L2 / LT"
		if jm.axis == JOY_AXIS_TRIGGER_RIGHT:
			return "R2 / RT"
		if jm.axis == JOY_AXIS_LEFT_X:
			return "L-Stick Right" if jm.axis_value > 0.0 else "L-Stick Left"
		if jm.axis == JOY_AXIS_LEFT_Y:
			return "L-Stick Down" if jm.axis_value > 0.0 else "L-Stick Up"
		if jm.axis == JOY_AXIS_RIGHT_X:
			return "R-Stick Right" if jm.axis_value > 0.0 else "R-Stick Left"
		if jm.axis == JOY_AXIS_RIGHT_Y:
			return "R-Stick Down" if jm.axis_value > 0.0 else "R-Stick Up"
		return "Axis %d %s" % [int(jm.axis), "+" if jm.axis_value >= 0.0 else "-"]
	return "Bound"


func get_action_binding_label(action_name: String, gamepad_slot: bool) -> String:
	if not InputMap.has_action(action_name):
		return "Unbound"
	var parts: PackedStringArray = PackedStringArray()
	for ev in InputMap.action_get_events(action_name):
		if is_gamepad_event(ev) == gamepad_slot:
			parts.append(format_input_event(ev))
	return " / ".join(parts) if not parts.is_empty() else "Unbound"


## Replaces either the Keyboard/Mouse slot (gamepad_slot=false) or Gamepad slot (gamepad_slot=true)
## for `action_name`, preserving the opposite device's bindings and persisting to GameConfig.
func rebind_action(action_name: String, new_event: InputEvent, gamepad_slot: bool) -> bool:
	if not InputMap.has_action(action_name) or new_event == null:
		return false
	if is_gamepad_event(new_event) != gamepad_slot:
		return false
	var keep: Array[InputEvent] = []
	for ev in InputMap.action_get_events(action_name):
		if is_gamepad_event(ev) != gamepad_slot:
			keep.append(ev)
	InputMap.action_erase_events(action_name)
	for kev in keep:
		InputMap.action_add_event(action_name, kev)
	InputMap.action_add_event(action_name, new_event)
	_persist_action_to_config(action_name)
	return true


func clear_action_slot(action_name: String, gamepad_slot: bool) -> void:
	if not InputMap.has_action(action_name):
		return
	var keep: Array[InputEvent] = []
	for ev in InputMap.action_get_events(action_name):
		if is_gamepad_event(ev) != gamepad_slot:
			keep.append(ev)
	InputMap.action_erase_events(action_name)
	for kev in keep:
		InputMap.action_add_event(action_name, kev)
	_persist_action_to_config(action_name)


func _persist_action_to_config(action_name: String) -> void:
	if GameConfig == null:
		return
	var serialized: Array = []
	for ev in InputMap.action_get_events(action_name):
		var d := serialize_input_event(ev)
		if not d.is_empty():
			serialized.append(d)
	GameConfig.custom_input_bindings[action_name] = serialized
	GameConfig.save_settings()


func apply_custom_bindings(bindings: Dictionary) -> void:
	if bindings == null or bindings.is_empty():
		return
	for action_name in bindings.keys():
		var act := str(action_name)
		if not InputMap.has_action(act):
			continue
		var arr = bindings[action_name]
		if typeof(arr) != TYPE_ARRAY:
			continue
		InputMap.action_erase_events(act)
		for item in (arr as Array):
			if typeof(item) == TYPE_DICTIONARY:
				var ev := deserialize_input_event(item as Dictionary)
				if ev != null:
					InputMap.action_add_event(act, ev)


func reset_all_bindings_to_defaults() -> void:
	if GameConfig != null:
		GameConfig.custom_input_bindings.clear()
	register_all_actions()
	if GameConfig != null:
		GameConfig.save_settings()
		GameConfig.settings_changed.emit()


## Resets only custom bindings belonging to `category` ("shared", "jedi", or "trooper").
func reset_category_to_defaults(category: String) -> void:
	if GameConfig != null:
		for spec in REBINDABLE_ACTIONS:
			if str(spec["category"]) == category:
				GameConfig.custom_input_bindings.erase(str(spec["action"]))
	register_all_actions()
	if GameConfig != null:
		GameConfig.save_settings()
		GameConfig.settings_changed.emit()


## Context-aware conflict detector for ControlsRebindPanel.
## Returns action names in overlapping categories that share `ev` on the same device slot
## (ignoring intentional contextual chords such as jedi_force_crush while gripping or trooper_cover_move hold).
func find_binding_conflicts(action_name: String, ev: InputEvent, gamepad_slot: bool) -> Array[String]:
	var conflicts: Array[String] = []
	if ev == null:
		return conflicts
	var target_cat: String = ""
	var target_ctx: String = ""
	for spec in REBINDABLE_ACTIONS:
		if str(spec["action"]) == action_name:
			target_cat = str(spec["category"])
			target_ctx = str(spec.get("context_group", ""))
			break
	if target_cat.is_empty():
		return conflicts
	var cand_ser: Dictionary = serialize_input_event(ev)
	if cand_ser.is_empty():
		return conflicts
	for spec in REBINDABLE_ACTIONS:
		var other_act: String = str(spec["action"])
		if other_act == action_name or not InputMap.has_action(other_act):
			continue
		var other_cat: String = str(spec["category"])
		var other_ctx: String = str(spec.get("context_group", ""))
		# Disjoint character classes never conflict with each other.
		if (target_cat == "jedi" and other_cat == "trooper") or (target_cat == "trooper" and other_cat == "jedi"):
			continue
		# Contextual chords deliberately share inputs with base combat actions.
		if target_ctx == "jedi_grab_ctx" or other_ctx == "jedi_grab_ctx":
			continue
		if target_ctx == "trooper_cover_ctx" or other_ctx == "trooper_cover_ctx":
			continue
		if (action_name == "shoulder_swap" and other_act == "sprint_toggle") or (action_name == "sprint_toggle" and other_act == "shoulder_swap"):
			continue
		for existing_ev in InputMap.action_get_events(other_act):
			if is_gamepad_event(existing_ev) != gamepad_slot:
				continue
			if serialize_input_event(existing_ev) == cand_ser:
				conflicts.append(other_act)
				break
	return conflicts


func _configure_ui_gamepad_actions() -> void:
	# Preserve existing keyboard ui_* bindings and ensure DualShock/DualSense/Xbox menu navigation works cleanly.
	_add_joy_button_if_missing("ui_accept", JOY_BUTTON_A) # Cross (X) / Xbox A
	_add_joy_button_if_missing("ui_select", JOY_BUTTON_A) # Toggle CheckButton / OptionButton
	_add_joy_button_if_missing("ui_cancel", JOY_BUTTON_B) # Circle (O) / Xbox B
	_add_joy_button_if_missing("ui_up", JOY_BUTTON_DPAD_UP)
	_add_joy_button_if_missing("ui_down", JOY_BUTTON_DPAD_DOWN)
	_add_joy_button_if_missing("ui_left", JOY_BUTTON_DPAD_LEFT)
	_add_joy_button_if_missing("ui_right", JOY_BUTTON_DPAD_RIGHT)
	_add_joy_axis_if_missing("ui_up", JOY_AXIS_LEFT_Y, -1.0, 0.55)
	_add_joy_axis_if_missing("ui_down", JOY_AXIS_LEFT_Y, 1.0, 0.55)
	_add_joy_axis_if_missing("ui_left", JOY_AXIS_LEFT_X, -1.0, 0.55)
	_add_joy_axis_if_missing("ui_right", JOY_AXIS_LEFT_X, 1.0, 0.55)


func _add_joy_button_if_missing(action_name: String, btn: JoyButton) -> void:
	if not InputMap.has_action(action_name):
		InputMap.add_action(action_name, 0.25)
	for ev in InputMap.action_get_events(action_name):
		if ev is InputEventJoypadButton and (ev as InputEventJoypadButton).button_index == btn:
			return
	var jb := InputEventJoypadButton.new()
	jb.button_index = btn
	InputMap.action_add_event(action_name, jb)


func _add_joy_axis_if_missing(action_name: String, axis: JoyAxis, axis_val: float, deadzone: float = 0.55) -> void:
	if not InputMap.has_action(action_name):
		InputMap.add_action(action_name, deadzone)
	else:
		InputMap.action_set_deadzone(action_name, maxf(InputMap.action_get_deadzone(action_name), deadzone))
	for ev in InputMap.action_get_events(action_name):
		if ev is InputEventJoypadMotion:
			var jm := ev as InputEventJoypadMotion
			if jm.axis == axis and signf(jm.axis_value) == signf(axis_val):
				return
	var ev_j := InputEventJoypadMotion.new()
	ev_j.axis = axis
	ev_j.axis_value = axis_val
	InputMap.action_add_event(action_name, ev_j)


func _ensure_action(action_name: String, deadzone: float = 0.18) -> void:
	if InputMap.has_action(action_name):
		InputMap.erase_action(action_name)
	InputMap.add_action(action_name, deadzone)


func _ensure_axis_action(action_name: String, key: Key, axis: JoyAxis, axis_val: float) -> void:
	_ensure_action(action_name, 0.16)
	if key != KEY_NONE:
		var ev_k := InputEventKey.new()
		ev_k.physical_keycode = key
		InputMap.action_add_event(action_name, ev_k)
	var ev_j := InputEventJoypadMotion.new()
	ev_j.axis = axis
	ev_j.axis_value = axis_val
	InputMap.action_add_event(action_name, ev_j)


func _ensure_button_action(action_name: String, keys: Array, joy_btns: Array, mouse_btns: Array = []) -> void:
	_ensure_action(action_name, 0.25)
	for k in keys:
		var ev_k := InputEventKey.new()
		ev_k.physical_keycode = k
		InputMap.action_add_event(action_name, ev_k)
	for b in joy_btns:
		var ev_b := InputEventJoypadButton.new()
		ev_b.button_index = b
		InputMap.action_add_event(action_name, ev_b)
	for m in mouse_btns:
		var ev_m := InputEventMouseButton.new()
		ev_m.button_index = m
		InputMap.action_add_event(action_name, ev_m)


func _ensure_trigger_action(action_name: String, key: Key, axis: JoyAxis, mouse_btn: MouseButton = MOUSE_BUTTON_NONE) -> void:
	_ensure_action(action_name, 0.25)
	if key != KEY_NONE:
		var ev_k := InputEventKey.new()
		ev_k.physical_keycode = key
		InputMap.action_add_event(action_name, ev_k)
	var ev_j := InputEventJoypadMotion.new()
	ev_j.axis = axis
	ev_j.axis_value = 1.0
	InputMap.action_add_event(action_name, ev_j)
	if mouse_btn != MOUSE_BUTTON_NONE:
		var ev_m := InputEventMouseButton.new()
		ev_m.button_index = mouse_btn
		InputMap.action_add_event(action_name, ev_m)
