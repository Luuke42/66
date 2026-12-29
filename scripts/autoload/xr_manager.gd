extends Node
## OpenXR VR session manager for Order 66: Fall of the Temple (v1.4.0).
##
## Supports:
## - PCVR (Windows OpenXR: SteamVR, Meta Quest Link / Air Link, Virtual Desktop, WMR)
## - Standalone Meta Quest 3 (Android ARM64 Mobile Vulkan + OpenXR)
## - Desktop Flatscreen fallback (zero OpenXR popups when started with --xr-mode off)

signal vr_state_changed(active: bool)
signal vr_platform_detected(platform: String)
signal recenter_requested()

const PLATFORM_DESKTOP := "desktop"
const PLATFORM_PCVR := "pcvr"
const PLATFORM_QUEST3 := "quest3_standalone"

var xr_interface: OpenXRInterface = null
var active_platform: String = PLATFORM_DESKTOP
var _vr_active: bool = false
var _xr_mode_forced_on: bool = false
var _xr_mode_forced_off: bool = false
var _left_controller: XRController3D = null
var _right_controller: XRController3D = null
var _xr_camera: XRCamera3D = null
var _xr_origin: XROrigin3D = null
var _vignette_amount: float = 0.0

## Per-hand progressive haptic envelope sequencer state (v2.0.0).
## Supports priority preemption and smooth ramp interpolation (amp_start -> amp_end, freq_start -> freq_end).
const HAPTIC_SLICE_SEC := 0.022
var _haptic_channels: Dictionary = {
	"left": {"active": false, "priority": 0, "stages": [], "stage_idx": 0, "stage_elapsed": 0.0, "slice_cd": 0.0},
	"right": {"active": false, "priority": 0, "stages": [], "stage_idx": 0, "stage_elapsed": 0.0, "slice_cd": 0.0},
}


func _ready() -> void:
	_parse_cmdline_flags()
	if OS.has_feature("android") or OS.has_feature("quest3"):
		active_platform = PLATFORM_QUEST3
	else:
		active_platform = PLATFORM_DESKTOP
	vr_platform_detected.emit(active_platform)

	# Auto-initialize OpenXR on standalone Quest 3 OR when explicitly launched with --xr-mode on.
	# Never pop up SteamVR / Oculus runtimes when running headless or with --xr-mode off.
	if DisplayServer.get_name() == "headless":
		return
	if OS.has_feature("android") or OS.has_feature("quest3") or _xr_mode_forced_on:
		if not _xr_mode_forced_off:
			call_deferred("try_enter_vr")


func _parse_cmdline_flags() -> void:
	var all_args: PackedStringArray = OS.get_cmdline_args()
	var user_args: PackedStringArray = OS.get_cmdline_user_args()
	var combined: Array[String] = []
	for a in all_args:
		combined.append(str(a))
	for a in user_args:
		combined.append(str(a))
	for i in combined.size():
		var arg := combined[i].to_lower()
		if arg == "--xr-mode=on" or arg == "--vr":
			_xr_mode_forced_on = true
		elif arg == "--xr-mode=off":
			_xr_mode_forced_off = true
		elif arg == "--xr-mode" and i + 1 < combined.size():
			var val := combined[i + 1].to_lower()
			if val == "on":
				_xr_mode_forced_on = true
			elif val == "off":
				_xr_mode_forced_off = true


func is_vr_active() -> bool:
	return _vr_active


func is_quest_standalone() -> bool:
	return OS.has_feature("android") or OS.has_feature("quest3")


func is_openxr_available() -> bool:
	if DisplayServer.get_name() == "headless":
		return false
	return XRServer.find_interface("OpenXR") != null


func is_xr_mode_forced_off() -> bool:
	return _xr_mode_forced_off


func get_platform() -> String:
	return active_platform


func try_enter_vr() -> bool:
	if _vr_active:
		return true
	if DisplayServer.get_name() == "headless":
		return false
	var iface: XRInterface = XRServer.find_interface("OpenXR")
	if iface == null:
		return false
	xr_interface = iface as OpenXRInterface
	if not iface.is_initialized():
		if not iface.initialize():
			return false
	var vp := get_viewport()
	if vp == null:
		return false
	vp.use_xr = true
	if not is_quest_standalone():
		DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	else:
		_configure_quest3_refresh_rate()
		if xr_interface != null:
			xr_interface.set("foveation_level", 2)
			xr_interface.set("foveation_dynamic", true)
	var target_hz := 72.0 if is_quest_standalone() else 90.0
	if xr_interface != null and xr_interface.display_refresh_rate >= 59.0:
		target_hz = xr_interface.display_refresh_rate
	Engine.physics_ticks_per_second = clampi(int(round(target_hz)), 60, 120)
	_vr_active = true
	active_platform = PLATFORM_QUEST3 if is_quest_standalone() else PLATFORM_PCVR
	vr_platform_detected.emit(active_platform)
	vr_state_changed.emit(true)
	return true


func _configure_quest3_refresh_rate() -> void:
	if xr_interface == null:
		return
	if not xr_interface.has_method("get_available_display_refresh_rates"):
		return
	var rates: Array = xr_interface.get_available_display_refresh_rates()
	if rates.is_empty():
		return
	var chosen := 0.0
	# Default Quest 3 standalone to 72 Hz for stable thermal & frame-time headroom.
	for r_v in rates:
		var r := float(r_v)
		if absf(r - 72.0) < 2.0:
			chosen = r
			break
	if chosen <= 0.0:
		for r_v in rates:
			var r := float(r_v)
			if absf(r - 90.0) < 2.0:
				chosen = r
				break
	if chosen <= 0.0:
		chosen = float(rates[0])
	xr_interface.display_refresh_rate = chosen


func exit_vr() -> void:
	if not _vr_active:
		return
	var vp := get_viewport()
	if vp != null:
		vp.use_xr = false
	if xr_interface != null and xr_interface.is_initialized():
		xr_interface.uninitialize()
	if not is_quest_standalone():
		DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_ENABLED)
	Engine.physics_ticks_per_second = 60
	_vr_active = false
	stop_haptic_pattern("both")
	_xr_origin = null
	_xr_camera = null
	_left_controller = null
	_right_controller = null
	active_platform = PLATFORM_DESKTOP
	vr_platform_detected.emit(active_platform)
	vr_state_changed.emit(false)


## Relaunches the desktop binary with --xr-mode on so OpenXR initializes cleanly on Windows.
func relaunch_in_vr_mode() -> bool:
	if is_quest_standalone():
		return try_enter_vr()
	if DisplayServer.get_name() == "headless":
		return false
	var exe := OS.get_executable_path()
	if exe.is_empty():
		return false
	var args := PackedStringArray(["--xr-mode", "on"])
	if OS.has_feature("editor"):
		args = PackedStringArray(["--path", ProjectSettings.globalize_path("res://"), "--xr-mode", "on"])
	var pid := OS.create_process(exe, args)
	if pid > 0:
		get_tree().quit()
		return true
	return false


func register_rig_nodes(origin: XROrigin3D, cam: XRCamera3D, left_ctrl: XRController3D, right_ctrl: XRController3D) -> void:
	_xr_origin = origin
	_xr_camera = cam
	_left_controller = left_ctrl
	_right_controller = right_ctrl


func clear_rig_nodes(origin: XROrigin3D) -> void:
	if _xr_origin == origin:
		stop_haptic_pattern("both")
		_xr_origin = null
		_xr_camera = null
		_left_controller = null
		_right_controller = null


func recenter_view() -> void:
	if _vr_active:
		XRServer.center_on_hmd(XRServer.RESET_BUT_KEEP_TILT, true)
	recenter_requested.emit()


func _get_haptic_strength_mult() -> float:
	var cfg: Node = get_node_or_null("/root/GameConfig")
	if cfg != null and "vr_haptic_strength" in cfg:
		return clampf(float(cfg.get("vr_haptic_strength")), 0.0, 1.5)
	return 1.0


func trigger_haptic(hand: String, amplitude: float, duration: float, frequency: float = 0.0) -> void:
	if not _vr_active:
		return
	var strength: float = _get_haptic_strength_mult()
	if strength <= 0.001:
		return
	var ctrl: XRController3D = _right_controller if hand == "right" else _left_controller
	if ctrl == null or not is_instance_valid(ctrl):
		return
	var amp: float = clampf(amplitude * strength, 0.0, 1.0)
	if amp <= 0.001:
		return
	var dur: float = maxf(0.01, duration)
	ctrl.trigger_haptic_pulse("haptic", maxf(0.0, frequency), amp, dur, 0.0)


## Normalizes either a Dictionary stage ({amp_start, amp_end, freq_start, freq_end, duration, delay})
## or an Array stage ([amp, duration, freq] / [amp_start, amp_end, duration, freq_start, freq_end]).
static func parse_haptic_stage(raw_stage: Variant) -> Dictionary:
	var amp_start: float = 0.5
	var amp_end: float = 0.5
	var freq_start: float = 0.0
	var freq_end: float = 0.0
	var duration: float = 0.05
	var delay: float = 0.0
	if raw_stage is Dictionary:
		var d: Dictionary = raw_stage as Dictionary
		var base_amp: float = float(d.get("amp", d.get("amplitude", 0.5)))
		amp_start = float(d.get("amp_start", base_amp))
		amp_end = float(d.get("amp_end", amp_start))
		var base_freq: float = float(d.get("freq", d.get("frequency", 0.0)))
		freq_start = float(d.get("freq_start", base_freq))
		freq_end = float(d.get("freq_end", freq_start))
		duration = float(d.get("duration", d.get("dur", 0.05)))
		delay = float(d.get("delay", 0.0))
	elif raw_stage is Array:
		var arr: Array = raw_stage as Array
		var n: int = arr.size()
		if n >= 5:
			amp_start = float(arr[0])
			amp_end = float(arr[1])
			duration = float(arr[2])
			freq_start = float(arr[3])
			freq_end = float(arr[4])
		elif n == 4:
			amp_start = float(arr[0])
			amp_end = float(arr[1])
			duration = float(arr[2])
			freq_start = float(arr[3])
			freq_end = freq_start
		elif n == 3:
			amp_start = float(arr[0])
			amp_end = amp_start
			duration = float(arr[1])
			freq_start = float(arr[2])
			freq_end = freq_start
		elif n == 2:
			amp_start = float(arr[0])
			amp_end = amp_start
			duration = float(arr[1])
		elif n == 1:
			amp_start = float(arr[0])
			amp_end = amp_start
	return {
		"amp_start": clampf(amp_start, 0.0, 1.0),
		"amp_end": clampf(amp_end, 0.0, 1.0),
		"freq_start": maxf(0.0, freq_start),
		"freq_end": maxf(0.0, freq_end),
		"duration": maxf(0.005, duration),
		"delay": maxf(0.0, delay),
	}


## Plays a multi-stage progressive haptic envelope pattern on `hand` ("left", "right", or "both").
## Supports priority preemption, ramp interpolation (amp_start -> amp_end, freq_start -> freq_end),
## and scaling via GameConfig.vr_haptic_strength (0.0..1.5).
func play_haptic_pattern(hand: String, stages: Array, priority: int = 0) -> void:
	if stages == null or stages.is_empty():
		return
	if not _vr_active:
		return
	if _get_haptic_strength_mult() <= 0.001:
		return
	var parsed: Array[Dictionary] = []
	for raw in stages:
		var st: Dictionary = parse_haptic_stage(raw)
		var gap: float = float(st["delay"])
		if gap > 0.002:
			parsed.append({
				"amp_start": 0.0,
				"amp_end": 0.0,
				"freq_start": 0.0,
				"freq_end": 0.0,
				"duration": gap,
				"delay": 0.0,
			})
		parsed.append(st)
	if parsed.is_empty():
		return
	var targets: PackedStringArray = PackedStringArray(["left", "right"]) if hand == "both" else PackedStringArray(["right" if hand == "right" else "left"])
	for side in targets:
		var ch: Dictionary = _haptic_channels[side]
		if bool(ch["active"]) and int(ch["priority"]) > priority:
			continue
		ch["active"] = true
		ch["priority"] = priority
		ch["stages"] = parsed.duplicate(true) if targets.size() > 1 else parsed
		ch["stage_idx"] = 0
		ch["stage_elapsed"] = 0.0
		ch["slice_cd"] = 0.0


func stop_haptic_pattern(hand: String = "both") -> void:
	var targets: PackedStringArray = PackedStringArray(["left", "right"]) if hand == "both" else PackedStringArray(["right" if hand == "right" else "left"])
	for side in targets:
		if _haptic_channels.has(side):
			var ch: Dictionary = _haptic_channels[side]
			ch["active"] = false
			ch["priority"] = 0
			ch["stages"] = []
			ch["stage_idx"] = 0
			ch["stage_elapsed"] = 0.0
			ch["slice_cd"] = 0.0


func is_haptic_pattern_active(hand: String) -> bool:
	var side: String = "right" if hand == "right" else "left"
	if not _haptic_channels.has(side):
		return false
	return bool((_haptic_channels[side] as Dictionary)["active"])


func _process(delta: float) -> void:
	if not _vr_active:
		return
	var dt: float = clampf(delta, 0.0, 0.05)
	if dt <= 0.0:
		return
	var strength: float = _get_haptic_strength_mult()
	for side in ["left", "right"]:
		var ch: Dictionary = _haptic_channels[side]
		if not bool(ch["active"]):
			continue
		if strength <= 0.001:
			stop_haptic_pattern(side)
			continue
		var stages: Array = ch["stages"]
		var idx: int = int(ch["stage_idx"])
		if idx < 0 or idx >= stages.size():
			ch["active"] = false
			continue
		var ctrl: XRController3D = _right_controller if side == "right" else _left_controller
		if ctrl == null or not is_instance_valid(ctrl):
			ch["active"] = false
			continue
		var st: Dictionary = stages[idx]
		var dur: float = maxf(0.005, float(st["duration"]))
		var elapsed: float = float(ch["stage_elapsed"])
		var slice_cd: float = float(ch["slice_cd"]) - dt
		if slice_cd <= 0.0:
			var t: float = clampf(elapsed / dur, 0.0, 1.0)
			var raw_amp: float = lerpf(float(st["amp_start"]), float(st["amp_end"]), t)
			var scaled_amp: float = clampf(raw_amp * strength, 0.0, 1.0)
			var cur_freq: float = maxf(0.0, lerpf(float(st["freq_start"]), float(st["freq_end"]), t))
			var rem_stage: float = maxf(0.005, dur - elapsed)
			var pulse_dur: float = minf(rem_stage, HAPTIC_SLICE_SEC + 0.006)
			if scaled_amp > 0.001:
				ctrl.trigger_haptic_pulse("haptic", cur_freq, scaled_amp, maxf(0.01, pulse_dur), 0.0)
			slice_cd = minf(rem_stage, HAPTIC_SLICE_SEC)
		elapsed += dt
		if elapsed >= dur:
			idx += 1
			elapsed = 0.0
			slice_cd = 0.0
			if idx >= stages.size():
				ch["active"] = false
				ch["priority"] = 0
				ch["stages"] = []
				ch["stage_idx"] = 0
				ch["stage_elapsed"] = 0.0
				ch["slice_cd"] = 0.0
				continue
		ch["stage_idx"] = idx
		ch["stage_elapsed"] = elapsed
		ch["slice_cd"] = slice_cd


func get_head_position() -> Vector3:
	if _xr_camera != null and is_instance_valid(_xr_camera) and _xr_camera.is_inside_tree():
		return _xr_camera.global_position
	return Vector3(0.0, 1.62, 0.0)


func get_head_basis() -> Basis:
	if _xr_camera != null and is_instance_valid(_xr_camera) and _xr_camera.is_inside_tree():
		return _xr_camera.global_basis
	return Basis.IDENTITY


func get_head_forward() -> Vector3:
	return (-get_head_basis().z).normalized()


func get_vignette_amount() -> float:
	return _vignette_amount


func set_vignette_amount(amount: float) -> void:
	_vignette_amount = clampf(amount, 0.0, 1.0)
