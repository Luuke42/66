extends CanvasLayer
## Global Episode III Async Scene Transition, Loading Overlay & Background Prewarmer (v1.37.0).
##
## Guarantees every heavy menu or level transition (Main Menu <-> Customizer, Pause Menu ->
## Embedded Customizer, Coruscant Jedi Temple, Venator Star Destroyer, Multiplayer rematches)
## either displays a sleek, smooth 60 FPS loading screen backed by Godot 4.8 threaded loading
## (`ResourceLoader.load_threaded_request`) or transitions seamlessly from background-prewarmed RAM.

signal transition_started(target: String)
signal transition_finished(target: String)

enum State { IDLE, FADING_IN, LOADING, APPLYING, FADING_OUT }

const CINZEL_FONT_PATH := "res://assets/fonts/Cinzel-Variable.ttf"
const CUSTOMIZER_SCENE_PATH := "res://scenes/ui/jedi_customizer.tscn"
const CUSTOMIZER_DAIS_PATH := "res://assets/environment/props/customizer_dais.glb"
const CLONE_BASE_GLB_PATH := "res://assets/characters/clone_501st.glb"
const DC15S_GLB_PATH := "res://assets/weapons/dc15s_blaster.glb"
const JEDI_ANIM_LIB_PATH := "res://assets/animations/jedi_anim_lib.glb"
const TROOPER_ANIM_LIB_PATH := "res://assets/animations/trooper_anim_lib.glb"

const COL_VEIL := Color(0.010, 0.014, 0.024, 0.92)
const COL_PANEL := Color(0.032, 0.044, 0.072, 0.96)
const COL_GOLD := Color(0.95, 0.80, 0.44, 1.0)
const COL_GOLD_DIM := Color(0.76, 0.62, 0.34, 0.42)
const COL_CYAN := Color(0.42, 0.82, 1.0, 1.0)
const COL_TRACK := Color(0.08, 0.11, 0.18, 0.95)

const FADE_IN_SEC := 0.12
const FADE_OUT_SEC := 0.22
const MAX_PREWARM_CACHE := 16


class _RepublicSpinner extends Control:
	var phase: float = 0.0

	func _init() -> void:
		custom_minimum_size = Vector2(46.0, 46.0)
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func tick(delta: float) -> void:
		phase = fmod(phase + delta * 3.1, TAU)
		queue_redraw()

	func _draw() -> void:
		var c := size * 0.5
		var r_outer := minf(size.x, size.y) * 0.44
		var r_inner := r_outer * 0.64
		# Subtle static bronze guide circle
		draw_arc(c, r_outer, 0.0, TAU, 36, Color(0.76, 0.62, 0.34, 0.20), 2.0, true)
		# Rotating Coruscant gold primary orbital arc
		draw_arc(c, r_outer, phase, phase + PI * 1.28, 32, Color(0.96, 0.82, 0.46, 0.96), 3.0, true)
		# Counter-rotating cyan holo arc
		var p2 := -phase * 1.45
		draw_arc(c, r_inner, p2, p2 + PI * 0.92, 24, Color(0.42, 0.84, 1.0, 0.88), 2.2, true)
		# Center glowing kyber diamond
		var d := r_outer * 0.20
		var pts := PackedVector2Array([
			c + Vector2(0.0, -d),
			c + Vector2(d, 0.0),
			c + Vector2(0.0, d),
			c + Vector2(-d, 0.0),
		])
		draw_colored_polygon(pts, Color(0.98, 0.88, 0.60, 0.92))


## In headless mode transitions execute synchronously for fast deterministic tests unless
## explicitly enabled by unit tests verifying the async state machine.
var allow_async_in_headless: bool = false

var _state: State = State.IDLE
var _target_scene: String = ""
var _work_callable: Callable = Callable()
var _is_overlay_job: bool = false
var _pending_paths: Array[String] = []
var _loaded_paths_count: int = 0
var _total_paths_count: int = 0
var _hold_refs: Array[Resource] = []
var _fade_t: float = 0.0
var _load_frames: int = 0
var _settle_frames: int = 0
var _display_progress: float = 0.0
var _target_progress: float = 0.0
var _preview_capture_active: bool = false

# Silent background prewarmer (1 threaded resource at a time while IDLE)
var _prewarm_queue: Array[String] = []
var _prewarm_active_path: String = ""
var _prewarm_cache: Dictionary = {} # path -> Resource
var _prewarm_order: Array[String] = []

var _root_ctrl: Control = null
var _veil: ColorRect = null
var _card: PanelContainer = null
var _spinner: _RepublicSpinner = null
var _title_lbl: Label = null
var _subtitle_lbl: Label = null
var _progress_bar: ProgressBar = null
var _percent_lbl: Label = null
var _font_title: Font = null


func _ready() -> void:
	layer = 128
	process_mode = Node.PROCESS_MODE_ALWAYS
	_build_overlay()


func _build_overlay() -> void:
	if ResourceLoader.exists(CINZEL_FONT_PATH):
		var base := load(CINZEL_FONT_PATH) as Font
		if base != null:
			var fv := FontVariation.new()
			fv.base_font = base
			fv.spacing_glyph = 4
			_font_title = fv

	_root_ctrl = Control.new()
	_root_ctrl.name = "SceneTransitionRoot"
	_root_ctrl.set_anchors_preset(Control.PRESET_FULL_RECT)
	_root_ctrl.visible = false
	_root_ctrl.modulate.a = 0.0
	_root_ctrl.mouse_filter = Control.MOUSE_FILTER_STOP
	add_child(_root_ctrl)

	_veil = ColorRect.new()
	_veil.name = "LoadingBackdrop"
	_veil.set_anchors_preset(Control.PRESET_FULL_RECT)
	_veil.color = COL_VEIL
	_veil.mouse_filter = Control.MOUSE_FILTER_STOP
	_root_ctrl.add_child(_veil)

	_card = PanelContainer.new()
	_card.name = "LoadingCard"
	_card.set_anchors_preset(Control.PRESET_CENTER)
	_card.offset_left = -250.0
	_card.offset_right = 250.0
	_card.offset_top = -82.0
	_card.offset_bottom = 82.0
	var sb := StyleBoxFlat.new()
	sb.bg_color = COL_PANEL
	sb.border_color = COL_GOLD
	sb.border_width_left = 3
	sb.border_width_top = 1
	sb.border_width_right = 1
	sb.border_width_bottom = 1
	sb.corner_radius_top_left = 4
	sb.corner_radius_top_right = 4
	sb.corner_radius_bottom_left = 4
	sb.corner_radius_bottom_right = 4
	sb.content_margin_left = 24
	sb.content_margin_right = 24
	sb.content_margin_top = 20
	sb.content_margin_bottom = 20
	sb.shadow_color = Color(0.0, 0.0, 0.0, 0.55)
	sb.shadow_size = 18
	_card.add_theme_stylebox_override("panel", sb)
	_root_ctrl.add_child(_card)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 14)
	_card.add_child(vbox)

	var top_row := HBoxContainer.new()
	top_row.add_theme_constant_override("separation", 18)
	top_row.alignment = BoxContainer.ALIGNMENT_CENTER
	vbox.add_child(top_row)

	_spinner = _RepublicSpinner.new()
	_spinner.name = "LoadingSpinner"
	top_row.add_child(_spinner)

	var text_col := VBoxContainer.new()
	text_col.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	text_col.add_theme_constant_override("separation", 4)
	top_row.add_child(text_col)

	_title_lbl = Label.new()
	_title_lbl.name = "LoadingTitleLabel"
	_title_lbl.text = "LOADING"
	if _font_title != null:
		_title_lbl.add_theme_font_override("font", _font_title)
	_title_lbl.add_theme_font_size_override("font_size", 18)
	_title_lbl.add_theme_color_override("font_color", COL_GOLD)
	text_col.add_child(_title_lbl)

	_subtitle_lbl = Label.new()
	_subtitle_lbl.name = "LoadingSubtitleLabel"
	_subtitle_lbl.text = "Preparing scene..."
	_subtitle_lbl.add_theme_font_size_override("font_size", 13)
	_subtitle_lbl.add_theme_color_override("font_color", COL_CYAN)
	text_col.add_child(_subtitle_lbl)

	var div := ColorRect.new()
	div.custom_minimum_size = Vector2(0.0, 1.0)
	div.color = COL_GOLD_DIM
	vbox.add_child(div)

	var prog_row := HBoxContainer.new()
	prog_row.add_theme_constant_override("separation", 12)
	prog_row.alignment = BoxContainer.ALIGNMENT_CENTER
	vbox.add_child(prog_row)

	_progress_bar = ProgressBar.new()
	_progress_bar.name = "LoadingProgressBar"
	_progress_bar.min_value = 0.0
	_progress_bar.max_value = 100.0
	_progress_bar.value = 0.0
	_progress_bar.show_percentage = false
	_progress_bar.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_progress_bar.custom_minimum_size = Vector2(0.0, 10.0)
	var bg_sb := StyleBoxFlat.new()
	bg_sb.bg_color = COL_TRACK
	bg_sb.corner_radius_top_left = 3
	bg_sb.corner_radius_top_right = 3
	bg_sb.corner_radius_bottom_left = 3
	bg_sb.corner_radius_bottom_right = 3
	var fill_sb := StyleBoxFlat.new()
	fill_sb.bg_color = COL_GOLD
	fill_sb.corner_radius_top_left = 3
	fill_sb.corner_radius_top_right = 3
	fill_sb.corner_radius_bottom_left = 3
	fill_sb.corner_radius_bottom_right = 3
	_progress_bar.add_theme_stylebox_override("background", bg_sb)
	_progress_bar.add_theme_stylebox_override("fill", fill_sb)
	prog_row.add_child(_progress_bar)

	_percent_lbl = Label.new()
	_percent_lbl.name = "LoadingPercentLabel"
	_percent_lbl.text = "0%"
	_percent_lbl.custom_minimum_size = Vector2(44.0, 0.0)
	_percent_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_percent_lbl.add_theme_font_size_override("font_size", 12)
	_percent_lbl.add_theme_color_override("font_color", COL_GOLD)
	prog_row.add_child(_percent_lbl)


# ------------------------------------------------------------------------------
# Public Helpers & Transition API
# ------------------------------------------------------------------------------

func is_transitioning() -> bool:
	return _state != State.IDLE


func get_state_name() -> String:
	match _state:
		State.IDLE: return "IDLE"
		State.FADING_IN: return "FADING_IN"
		State.LOADING: return "LOADING"
		State.APPLYING: return "APPLYING"
		State.FADING_OUT: return "FADING_OUT"
	return "IDLE"


func get_progress() -> float:
	return _display_progress


func get_prewarm_cached_count() -> int:
	return _prewarm_cache.size()


func get_prewarm_pending_count() -> int:
	return _prewarm_queue.size() + (0 if _prewarm_active_path.is_empty() else 1)


func is_asset_prewarmed(path: String) -> bool:
	return _prewarm_cache.has(path) or ResourceLoader.has_cached(path)


func clear_prewarm_cache() -> void:
	_prewarm_queue.clear()
	_prewarm_active_path = ""
	_prewarm_cache.clear()
	_prewarm_order.clear()


## Returns the active player's heavy Customizer assets so threaded preloading / background
## prewarming makes opening the Character Archives & 501st Armory near-instant.
func get_customizer_preload_paths(include_trooper: bool = false) -> PackedStringArray:
	var out := PackedStringArray()
	var seen := {}
	var add_if_exists := func(p: String):
		if p.is_empty() or seen.has(p):
			return
		if ResourceLoader.exists(p):
			seen[p] = true
			out.append(p)

	add_if_exists.call(CUSTOMIZER_SCENE_PATH)
	add_if_exists.call(CUSTOMIZER_DAIS_PATH)
	add_if_exists.call(GameConfig.KYBER_CRYSTAL_GLB_PATH)

	var jprof := GameConfig.sanitize_jedi_profile(GameConfig.player_jedi_profile)
	var body_e := GameConfig.find_entry(GameConfig.BODY_CATALOG, str(jprof.get("body", "male")))
	var head_e := GameConfig.find_entry(GameConfig.HEAD_CATALOG, str(jprof.get("head", "human_male_a")))
	var hair_e := GameConfig.find_entry(GameConfig.HAIR_CATALOG, str(jprof.get("hair", "short_knight")))
	var hood_e := GameConfig.find_entry(GameConfig.HOOD_CATALOG, str(jprof.get("hood", "up")))
	add_if_exists.call(str(body_e.get("path", "")))
	add_if_exists.call(str(head_e.get("path", "")))
	add_if_exists.call(str(hair_e.get("path", "")))
	if bool(jprof.get("wear_robe", true)):
		add_if_exists.call(str(hood_e.get("path", "")))
	add_if_exists.call(JEDI_ANIM_LIB_PATH)

	if include_trooper:
		add_if_exists.call(CLONE_BASE_GLB_PATH)
		add_if_exists.call(DC15S_GLB_PATH)
		add_if_exists.call(TROOPER_ANIM_LIB_PATH)

	return out


func get_trooper_customizer_preload_paths() -> PackedStringArray:
	var out := PackedStringArray()
	for p in [CLONE_BASE_GLB_PATH, DC15S_GLB_PATH, TROOPER_ANIM_LIB_PATH]:
		if ResourceLoader.exists(p):
			out.append(p)
	return out


func get_dojo_transition_meta() -> Dictionary:
	var preloads := PackedStringArray()
	for p in [
		"res://assets/environment/temple_lightsaber_dojo.glb",
		"res://assets/environment/props/dojo_training_remote.glb",
		"res://assets/environment/props/dojo_holocron_pedestal.glb",
		"res://assets/weapons/saber_parts/kyber_crystal.glb",
		JEDI_ANIM_LIB_PATH,
	]:
		if ResourceLoader.exists(p):
			preloads.append(p)
	return {
		"title": "JEDI TEMPLE — LIGHTSABER DOJO",
		"subtitle": "Entering the Lightsaber Training Sanctuary...",
		"preloads": preloads,
	}


func get_map_transition_meta(map_id: String = "") -> Dictionary:
	var mid := map_id if not map_id.is_empty() else GameConfig.active_map_id
	var is_explore := GameConfig.is_explore_mode()
	var is_siege := (not is_explore) and (GameConfig.match_mode == "siege")
	var preloads := PackedStringArray()
	if mid == "venator_hangar":
		for p in [
			"res://assets/environment/venator_main_hangar.glb",
			"res://assets/environment/venator_bridge_command.glb",
		]:
			if ResourceLoader.exists(p):
				preloads.append(p)
		return {
			"title": "VENATOR-CLASS STAR DESTROYER",
			"subtitle": "Entering Explore Sandbox..." if is_explore else ("Deploying Deck Lockdown Siege..." if is_siege else "Deploying to Main Starfighter Hangar..."),
			"preloads": preloads,
		}
	for p in [
		"res://assets/environment/temple_grand_hall.glb",
		"res://assets/environment/temple_terrace_skyline.glb",
	]:
		if ResourceLoader.exists(p):
			preloads.append(p)
	return {
		"title": "CORUSCANT — JEDI TEMPLE",
		"subtitle": "Entering Explore Sandbox..." if is_explore else ("Deploying Operation Knightfall Siege..." if is_siege else "Deploying to the Grand Processional Hall..."),
		"preloads": preloads,
	}


## Queues heavy resources for silent, zero-hitch background decoding on worker threads while IDLE.
func queue_background_prewarm(paths: PackedStringArray) -> void:
	if DisplayServer.get_name() == "headless" and not allow_async_in_headless:
		return
	for raw in paths:
		var p := str(raw).strip_edges()
		if p.is_empty() or _prewarm_cache.has(p) or p == _prewarm_active_path or _prewarm_queue.has(p):
			continue
		if ResourceLoader.exists(p):
			_prewarm_queue.append(p)


## Transitions to `scene_path` with an animated loading screen & threaded resource preloading.
func transition_to_scene(scene_path: String, title: String = "", subtitle: String = "", preload_paths: PackedStringArray = PackedStringArray()) -> void:
	if scene_path.is_empty():
		return
	if _state != State.IDLE:
		return

	var use_sync := (DisplayServer.get_name() == "headless" and not allow_async_in_headless)
	if use_sync:
		transition_started.emit(scene_path)
		if get_tree() != null:
			get_tree().change_scene_to_file(scene_path)
		transition_finished.emit(scene_path)
		return

	# Reclaim prewarm cache on Quest 3 standalone before loading a full battle theater
	if XRManager.is_quest_standalone() and scene_path.contains("_arena"):
		clear_prewarm_cache()

	_begin_transition(scene_path, Callable(), false, title, subtitle, preload_paths)


## Runs a heavy in-place UI build (e.g. PauseMenu -> Embedded Customizer) behind the animated
## loading overlay after threaded-preloading `preload_paths`. Preserves SceneTree pause state.
func run_with_overlay(title: String, subtitle: String, work_callable: Callable, preload_paths: PackedStringArray = PackedStringArray()) -> void:
	if not work_callable.is_valid():
		return
	if _state != State.IDLE:
		return

	var use_sync := (DisplayServer.get_name() == "headless" and not allow_async_in_headless)
	if use_sync:
		transition_started.emit("overlay")
		work_callable.call()
		transition_finished.emit("overlay")
		return

	_begin_transition("", work_callable, true, title, subtitle, preload_paths)


## Helper for live Vulkan visual verification screenshots.
func show_preview_for_capture(title: String, subtitle: String, progress_01: float = 0.64) -> void:
	_preview_capture_active = true
	if is_instance_valid(_title_lbl):
		_title_lbl.text = title
	if is_instance_valid(_subtitle_lbl):
		_subtitle_lbl.text = subtitle
	_set_visual_progress(clampf(progress_01, 0.0, 1.0))
	if is_instance_valid(_root_ctrl):
		_root_ctrl.visible = true
		_root_ctrl.modulate.a = 1.0
	if is_instance_valid(_spinner):
		_spinner.tick(0.35)


func hide_preview_for_capture() -> void:
	_preview_capture_active = false
	if _state == State.IDLE and is_instance_valid(_root_ctrl):
		_root_ctrl.visible = false
		_root_ctrl.modulate.a = 0.0


# ------------------------------------------------------------------------------
# Internal State Machine & Threaded Resource Polling
# ------------------------------------------------------------------------------

func _begin_transition(scene_path: String, work_cb: Callable, is_overlay: bool, title: String, subtitle: String, preload_paths: PackedStringArray) -> void:
	_preview_capture_active = false
	_target_scene = scene_path
	_work_callable = work_cb
	_is_overlay_job = is_overlay
	_hold_refs.clear()
	_pending_paths.clear()
	_loaded_paths_count = 0
	_fade_t = 0.0
	_load_frames = 0
	_settle_frames = 0
	_display_progress = 0.05
	_target_progress = 0.08

	var seen := {}
	for p in preload_paths:
		var sp := str(p).strip_edges()
		if sp.is_empty() or seen.has(sp):
			continue
		if ResourceLoader.exists(sp):
			seen[sp] = true
			_pending_paths.append(sp)
	if not is_overlay and not scene_path.is_empty() and not seen.has(scene_path) and ResourceLoader.exists(scene_path):
		seen[scene_path] = true
		_pending_paths.append(scene_path)
	_total_paths_count = maxi(1, _pending_paths.size())

	var resolved_title := title if not title.is_empty() else _default_title_for(scene_path)
	var resolved_sub := subtitle if not subtitle.is_empty() else "Loading assets..."
	if is_instance_valid(_title_lbl):
		_title_lbl.text = resolved_title
	if is_instance_valid(_subtitle_lbl):
		_subtitle_lbl.text = resolved_sub
	_set_visual_progress(_display_progress)

	if is_instance_valid(_root_ctrl):
		_root_ctrl.visible = true
		_root_ctrl.modulate.a = 0.0
		_root_ctrl.mouse_filter = Control.MOUSE_FILTER_STOP
	GameConfig.set_gameplay_input_blocked(true, "scene_transition")

	# Kick off worker-thread loading immediately so it overlaps with the 0.12s fade-in!
	for p in _pending_paths:
		if not _prewarm_cache.has(p) and not ResourceLoader.has_cached(p):
			ResourceLoader.load_threaded_request(p, "", true)

	_state = State.FADING_IN
	transition_started.emit(scene_path if not is_overlay else "overlay")


func _default_title_for(scene_path: String) -> String:
	if scene_path.contains("jedi_customizer"):
		return "CHARACTER ARCHIVES"
	if scene_path.contains("venator_arena"):
		return "VENATOR-CLASS STAR DESTROYER"
	if scene_path.contains("temple_arena"):
		return "CORUSCANT — JEDI TEMPLE"
	if scene_path.contains("main_menu"):
		return "MAIN MENU"
	return "LOADING"


func _set_visual_progress(p: float) -> void:
	_display_progress = clampf(p, 0.0, 1.0)
	if is_instance_valid(_progress_bar):
		_progress_bar.value = _display_progress * 100.0
	if is_instance_valid(_percent_lbl):
		_percent_lbl.text = "%d%%" % int(roundf(_display_progress * 100.0))


func _process(delta: float) -> void:
	var dt := clampf(delta, 0.001, 0.1)
	if _preview_capture_active and _state == State.IDLE:
		if is_instance_valid(_spinner):
			_spinner.tick(dt)
		return

	if _state == State.IDLE:
		_tick_background_prewarm()
		return

	if is_instance_valid(_spinner):
		_spinner.tick(dt)

	match _state:
		State.FADING_IN:
			_fade_t += dt
			var a := clampf(_fade_t / FADE_IN_SEC, 0.0, 1.0)
			if is_instance_valid(_root_ctrl):
				_root_ctrl.modulate.a = a
			_poll_threaded_batch(dt)
			if a >= 1.0:
				_state = State.LOADING
				_load_frames = 0
		State.LOADING:
			_load_frames += 1
			var all_done := _poll_threaded_batch(dt)
			# Always paint at least 2 full frames at full opacity so the loading screen is visibly legible
			if all_done and _load_frames >= 2:
				_set_visual_progress(maxf(_display_progress, 0.92))
				_execute_apply_step()
				_state = State.APPLYING
				_settle_frames = 0
		State.APPLYING:
			_settle_frames += 1
			_set_visual_progress(lerpf(_display_progress, 1.0, clampf(dt * 14.0, 0.15, 1.0)))
			if _settle_frames >= 2:
				_set_visual_progress(1.0)
				_fade_t = 0.0
				_state = State.FADING_OUT
		State.FADING_OUT:
			_fade_t += dt
			var a := 1.0 - clampf(_fade_t / FADE_OUT_SEC, 0.0, 1.0)
			if is_instance_valid(_root_ctrl):
				_root_ctrl.modulate.a = a
			if a <= 0.0:
				_finish_transition()


func _poll_threaded_batch(dt: float) -> bool:
	var still_pending: Array[String] = []
	var partial_sum := 0.0
	for p in _pending_paths:
		if _prewarm_cache.has(p):
			_hold_refs.append(_prewarm_cache[p] as Resource)
			_loaded_paths_count += 1
			continue
		if ResourceLoader.has_cached(p):
			var cached := load(p)
			if cached != null:
				_hold_refs.append(cached)
			_loaded_paths_count += 1
			continue
		var prog := []
		var st := ResourceLoader.load_threaded_get_status(p, prog)
		if st == ResourceLoader.THREAD_LOAD_LOADED:
			var res := ResourceLoader.load_threaded_get(p)
			if res != null:
				_hold_refs.append(res)
			_loaded_paths_count += 1
		elif st == ResourceLoader.THREAD_LOAD_IN_PROGRESS:
			still_pending.append(p)
			partial_sum += float(prog[0]) if not prog.is_empty() else 0.15
		else:
			# Not started or failed: fall back cleanly during APPLYING without stalling forever
			_loaded_paths_count += 1
	_pending_paths = still_pending

	var raw_frac := (float(_loaded_paths_count) + partial_sum) / float(maxi(1, _total_paths_count))
	_target_progress = clampf(0.08 + raw_frac * 0.84, _target_progress, 0.92)
	_set_visual_progress(lerpf(_display_progress, _target_progress, clampf(dt * 12.0, 0.12, 1.0)))
	return _pending_paths.is_empty()


func _execute_apply_step() -> void:
	if is_instance_valid(_subtitle_lbl):
		_subtitle_lbl.text = "Finalizing..."
	if _is_overlay_job:
		if _work_callable.is_valid():
			_work_callable.call()
		return

	if get_tree() == null:
		return
	var packed: PackedScene = null
	for r in _hold_refs:
		if r is PackedScene and (r as Resource).resource_path == _target_scene:
			packed = r as PackedScene
			break
	if packed == null and ResourceLoader.exists(_target_scene):
		packed = load(_target_scene) as PackedScene
	if packed != null:
		get_tree().change_scene_to_packed(packed)
	else:
		get_tree().change_scene_to_file(_target_scene)


func _finish_transition() -> void:
	var finished_target := _target_scene if not _is_overlay_job else "overlay"
	_state = State.IDLE
	_target_scene = ""
	_work_callable = Callable()
	_is_overlay_job = false
	_pending_paths.clear()
	_hold_refs.clear()
	if is_instance_valid(_root_ctrl):
		_root_ctrl.visible = false
		_root_ctrl.modulate.a = 0.0
		_root_ctrl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	GameConfig.set_gameplay_input_blocked(false, "scene_transition")
	transition_finished.emit(finished_target)


func _tick_background_prewarm() -> void:
	if DisplayServer.get_name() == "headless" and not allow_async_in_headless:
		return
	if not _prewarm_active_path.is_empty():
		var st := ResourceLoader.load_threaded_get_status(_prewarm_active_path)
		if st == ResourceLoader.THREAD_LOAD_LOADED:
			var res := ResourceLoader.load_threaded_get(_prewarm_active_path)
			if res != null:
				_store_prewarm_resource(_prewarm_active_path, res)
			_prewarm_active_path = ""
		elif st == ResourceLoader.THREAD_LOAD_IN_PROGRESS:
			return
		else:
			_prewarm_active_path = ""

	while not _prewarm_queue.is_empty():
		var next_path: String = _prewarm_queue.pop_front()
		if next_path.is_empty() or _prewarm_cache.has(next_path):
			continue
		if ResourceLoader.has_cached(next_path):
			var existing := load(next_path)
			if existing != null:
				_store_prewarm_resource(next_path, existing)
			continue
		if ResourceLoader.exists(next_path):
			var err := ResourceLoader.load_threaded_request(next_path, "", true)
			if err == OK:
				_prewarm_active_path = next_path
				return


func _store_prewarm_resource(path: String, res: Resource) -> void:
	if _prewarm_cache.has(path):
		return
	_prewarm_cache[path] = res
	_prewarm_order.append(path)
	while _prewarm_order.size() > MAX_PREWARM_CACHE:
		var evict: String = _prewarm_order.pop_front()
		_prewarm_cache.erase(evict)
