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
	_ensure_button_action("camera_center", [KEY_Z],     [JOY_BUTTON_RIGHT_STICK])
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
	_ensure_button_action("jedi_force_pull",   [KEY_R],     [JOY_BUTTON_RIGHT_SHOULDER])# R1
	_ensure_button_action("jedi_toggle_saber", [KEY_T],     [JOY_BUTTON_DPAD_UP])

	# Clone Trooper DualShock 4 controls
	_ensure_button_action("trooper_toggle_fpv",  [KEY_V],      [JOY_BUTTON_DPAD_DOWN])
	_ensure_trigger_action("trooper_aim",        KEY_NONE,     JOY_AXIS_TRIGGER_LEFT, MOUSE_BUTTON_RIGHT) # L2
	_ensure_trigger_action("trooper_shoot",      KEY_NONE,     JOY_AXIS_TRIGGER_RIGHT, MOUSE_BUTTON_LEFT) # R2
	_ensure_button_action("trooper_cover",       [KEY_E],      [JOY_BUTTON_RIGHT_SHOULDER]) # R1
	_ensure_button_action("trooper_vault_climb", [KEY_SPACE],  [JOY_BUTTON_A])              # Cross (X)
	_ensure_button_action("trooper_roll_crouch", [KEY_ALT],    [JOY_BUTTON_B])              # Circle tap=roll, hold=crouch
	_ensure_button_action("trooper_crouch_kb",   [KEY_CTRL],   [])
	_ensure_button_action("trooper_melee",        [KEY_F],      [JOY_BUTTON_X])              # Square
	_ensure_button_action("trooper_flashlight",   [KEY_T],      [JOY_BUTTON_Y])              # Triangle
	_ensure_button_action("trooper_swap_weapon",  [KEY_Q],      [JOY_BUTTON_LEFT_SHOULDER, JOY_BUTTON_DPAD_RIGHT]) # L1 / D-Pad Right
	_ensure_button_action("trooper_select_rifle", [KEY_1],      [])
	_ensure_button_action("trooper_select_pistol",[KEY_2],      [])
	_ensure_button_action("trooper_cool_flush",   [KEY_R],      [JOY_BUTTON_DPAD_UP])        # R / D-Pad Up (also Square while overheated)
	_ensure_button_action("trooper_grenade",      [KEY_G, KEY_4], [])                        # Thermal Detonator (Battlefront II)
	_ensure_button_action("trooper_scan_dart",    [KEY_X, KEY_3], [])                        # Tactical Scan Pulse (Battlefront II)

	# Debug Hangar Sandbox controls (instant Jedi <-> Clone Trooper possession switch)
	_ensure_button_action("debug_swap_team",      [KEY_TAB],    [JOY_BUTTON_DPAD_LEFT, JOY_BUTTON_BACK])

	_configure_ui_gamepad_actions()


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
