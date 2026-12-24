extends CanvasLayer
## Minimal, clean tactical HUD for Order 66: Fall of the Temple.
##
## Strictly adheres to the zero-clutter HUD rule:
## - ZERO trick banners, trick-name displays, or combo-line overlays anywhere.
## - Top compact obsidian pill: JEDI ALIVE: X | 501ST FALLEN: Y / 50
## - Bottom-left: thin Health bar (+ Force / Push Charge bar for Jedi)
## - Bottom-right (Trooper only): FPV/TPV, COVER, FLASHLIGHT ON/OFF, stance indicator
## - Center (Trooper only): crisp aiming reticle that tightens on zoom
## - Respawn Countdown overlay & Victory/Defeat Match End screen.

const TEMPLE_ARENA_SCENE := "res://scenes/temple_arena.tscn"
const MAIN_MENU_SCENE := "res://scenes/ui/main_menu.tscn"

const COL_BG := Color(0.030, 0.040, 0.068, 0.80)
const COL_BG_DARK := Color(0.020, 0.028, 0.050, 0.94)
const COL_GOLD := Color(0.92, 0.78, 0.42, 1.0)
const COL_GOLD_DIM := Color(0.76, 0.62, 0.32, 0.50)
const COL_CYAN := Color(0.30, 0.78, 1.0, 1.0)
const COL_BLUE_501 := Color(0.22, 0.54, 1.0, 1.0)
const COL_HP_OK := Color(0.28, 0.82, 0.58, 1.0)
const COL_HP_LOW := Color(0.95, 0.28, 0.20, 1.0)
const COL_TEXT := Color(0.94, 0.96, 0.99, 1.0)
const COL_MUTED := Color(0.54, 0.62, 0.74, 1.0)


class TrooperReticle extends Control:
	var spread_px: float = 11.0
	var aiming_alpha: float = 0.78
	var reticle_color: Color = Color(0.82, 0.94, 1.0, 0.85)

	func _draw() -> void:
		var c := size * 0.5
		var col := Color(reticle_color.r, reticle_color.g, reticle_color.b, aiming_alpha)
		var shadow := Color(0.0, 0.0, 0.0, aiming_alpha * 0.65)
		var tick_len := 7.0
		var gap := spread_px

		# Subtle dark backing for readability against bright blaster bolts/fires
		draw_rect(Rect2(c - Vector2(1.5, 1.5), Vector2(3.0, 3.0)), shadow)
		draw_rect(Rect2(c - Vector2(1.0, 1.0), Vector2(2.0, 2.0)), col)

		var dirs := [Vector2.UP, Vector2.DOWN, Vector2.LEFT, Vector2.RIGHT]
		for d in dirs:
			var p0: Vector2 = c + d * gap
			var p1: Vector2 = c + d * (gap + tick_len)
			draw_line(p0, p1, shadow, 3.0, true)
			draw_line(p0, p1, col, 1.5, true)


var _player: Node3D = null
var _player_team: String = "jedi"
var _respawn_total: float = 0.0
var _respawn_remaining: float = 0.0
var _respawn_prefix: String = ""
var _reticle_spread: float = 11.0
var _last_hp_int: int = -1
var _last_hp_state: int = -1
var _last_force_low: int = -1
var _last_push_active: int = -1
var _last_fpv: int = -1
var _last_cover: int = -1
var _last_light: int = -1
var _last_crouch: int = -1
var _last_reticle_vis: int = -1
var _last_reticle_aim: int = -1
var _explore_zone_timer: float = 0.0
var _explore_saber_chip: Label = null
var _explore_jedi_panel: PanelContainer = null

var _root: Control
var _lbl_jedi_alive: Label
var _lbl_troopers_fallen: Label

var _vital_panel: PanelContainer
var _lbl_role: Label
var _hp_bar: ProgressBar
var _hp_fill_style: StyleBoxFlat
var _lbl_hp_num: Label

var _jedi_bars_box: VBoxContainer
var _force_bar: ProgressBar
var _force_fill_style: StyleBoxFlat
var _push_charge_bar: ProgressBar
var _lbl_push_charge: Label

var _trooper_status_panel: PanelContainer
var _chip_view: Label
var _chip_cover: Label
var _chip_light: Label
var _chip_stance: Label

var _reticle: TrooperReticle

var _respawn_panel: PanelContainer
var _lbl_respawn: Label
var _respawn_bar: ProgressBar

var _end_overlay: ColorRect
var _lbl_end_title: Label
var _lbl_end_reason: Label
var _lbl_end_stats: Label
var _btn_rematch: Button
var _btn_main_menu: Button
var _vr_overlay_ui: VRSpatialUI = null
var _vr_hosted_panel: Control = null
var _vr_saved_offsets: Dictionary = {}


func _ready() -> void:
	layer = 5
	_build_hud()

	if not MatchManager.state_updated.is_connected(_on_match_state_updated):
		MatchManager.state_updated.connect(_on_match_state_updated)
	if not MatchManager.match_ended.is_connected(_on_match_ended):
		MatchManager.match_ended.connect(_on_match_ended)
	if not XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.connect(_on_vr_state_changed)

	_on_match_state_updated(
		MatchManager.jedi_alive,
		MatchManager.trooper_alive,
		MatchManager.trooper_kills,
		MatchManager.kill_target
	)


func _exit_tree() -> void:
	_disconnect_player_signals()
	if MatchManager.state_updated.is_connected(_on_match_state_updated):
		MatchManager.state_updated.disconnect(_on_match_state_updated)
	if MatchManager.match_ended.is_connected(_on_match_ended):
		MatchManager.match_ended.disconnect(_on_match_ended)
	if XRManager.vr_state_changed.is_connected(_on_vr_state_changed):
		XRManager.vr_state_changed.disconnect(_on_vr_state_changed)
	_sync_vr_overlay(null, false)
	if _vr_overlay_ui != null and is_instance_valid(_vr_overlay_ui):
		_vr_overlay_ui.queue_free()
		_vr_overlay_ui = null


func _on_vr_state_changed(active: bool) -> void:
	if not active:
		_sync_vr_overlay(null, false)
		if _vr_overlay_ui != null and is_instance_valid(_vr_overlay_ui):
			_vr_overlay_ui.queue_free()
			_vr_overlay_ui = null
	elif is_instance_valid(_end_overlay) and _end_overlay.visible:
		_sync_vr_overlay(_end_overlay, true)
	elif is_instance_valid(_respawn_panel) and _respawn_panel.visible:
		_sync_vr_overlay(_respawn_panel, true)


func _sync_vr_overlay(panel: Control, show_panel: bool) -> void:
	if not show_panel or panel == null or not is_instance_valid(panel):
		if _vr_hosted_panel != null and is_instance_valid(_vr_hosted_panel) and (panel == null or _vr_hosted_panel == panel):
			var prev := _vr_hosted_panel
			if _vr_overlay_ui != null and is_instance_valid(_vr_overlay_ui):
				_vr_overlay_ui.visible = false
			if is_instance_valid(_root) and prev.get_parent() != _root:
				if prev.get_parent() != null:
					prev.get_parent().remove_child(prev)
				_root.add_child(prev)
				if _vr_saved_offsets.has(prev.get_instance_id()):
					var s: Dictionary = _vr_saved_offsets[prev.get_instance_id()]
					prev.anchor_left = float(s["al"])
					prev.anchor_top = float(s["at"])
					prev.anchor_right = float(s["ar"])
					prev.anchor_bottom = float(s["ab"])
					prev.offset_left = float(s["ol"])
					prev.offset_top = float(s["ot"])
					prev.offset_right = float(s["or"])
					prev.offset_bottom = float(s["ob"])
			_vr_hosted_panel = null
		return
	if not XRManager.is_vr_active():
		return
	if _vr_hosted_panel != null and _vr_hosted_panel != panel:
		_sync_vr_overlay(_vr_hosted_panel, false)
	if not _vr_saved_offsets.has(panel.get_instance_id()):
		_vr_saved_offsets[panel.get_instance_id()] = {
			"al": panel.anchor_left, "at": panel.anchor_top,
			"ar": panel.anchor_right, "ab": panel.anchor_bottom,
			"ol": panel.offset_left, "ot": panel.offset_top,
			"or": panel.offset_right, "ob": panel.offset_bottom,
		}
	if _vr_overlay_ui == null or not is_instance_valid(_vr_overlay_ui):
		_vr_overlay_ui = VRSpatialUI.new()
		_vr_overlay_ui.name = "VRHudOverlay"
		var lvl := get_tree().get_first_node_in_group("temple_level")
		if lvl != null:
			lvl.add_child(_vr_overlay_ui)
		else:
			get_tree().root.add_child(_vr_overlay_ui)
	_vr_overlay_ui.host_control(panel)
	_vr_hosted_panel = panel
	var lvl2 := get_tree().get_first_node_in_group("temple_level")
	var rig := lvl2.get_node_or_null("VRPlayerRig") as Node3D if lvl2 != null else null
	if rig != null and rig.has_method("get_left_controller") and rig.has_method("get_right_controller"):
		_vr_overlay_ui.set_controllers(rig.call("get_left_controller") as XRController3D, rig.call("get_right_controller") as XRController3D)
		var cam := rig.get_node_or_null("XROrigin3D/XRCamera3D") as Node3D
		_vr_overlay_ui.place_in_front_of(cam)
	_vr_overlay_ui.visible = true


func _unhandled_input(event: InputEvent) -> void:
	if is_instance_valid(_end_overlay) and _end_overlay.visible:
		if event.is_action_pressed("ui_cancel"):
			_on_main_menu_pressed()
			get_viewport().set_input_as_handled()


func _disconnect_player_signals() -> void:
	if is_instance_valid(_player) and _player.has_signal("health_changed") and _player.is_connected("health_changed", _on_player_health_changed):
		_player.disconnect("health_changed", _on_player_health_changed)


func _on_player_health_changed(current: float, maximum: float) -> void:
	var max_hp := maxf(1.0, maximum)
	_hp_bar.max_value = max_hp
	var hp_int := int(roundf(maxf(0.0, current)))
	if hp_int != _last_hp_int:
		_last_hp_int = hp_int
		_lbl_hp_num.text = "%d" % hp_int
	var hp_state := 0 if (current / max_hp) <= 0.30 else (1 if _player_team == "jedi" else 2)
	if hp_state != _last_hp_state:
		_last_hp_state = hp_state
		_hp_fill_style.bg_color = COL_HP_LOW if hp_state == 0 else (COL_GOLD if hp_state == 1 else COL_HP_OK)


func _process(delta: float) -> void:
	if GameConfig.is_explore_mode():
		_update_explore_hud(delta)
	_update_player_vitals(delta)
	_update_respawn_countdown(delta)


# ------------------------------------------------------------------------------
# Public API (Called by TempleLevel)
# ------------------------------------------------------------------------------

func bind_player(player_node: Node3D, team_name: String) -> void:
	_disconnect_player_signals()
	_player = player_node
	_player_team = team_name
	_last_hp_int = -1
	_last_hp_state = -1
	_last_force_low = -1
	_last_push_active = -1
	_last_fpv = -1
	_last_cover = -1
	_last_light = -1
	_last_crouch = -1
	_last_reticle_vis = -1
	_last_reticle_aim = -1
	if is_instance_valid(_player) and _player.has_signal("health_changed"):
		_player.connect("health_changed", _on_player_health_changed)
	var is_jedi := team_name == "jedi"
	var exploring := GameConfig.is_explore_mode()

	_lbl_role.text = "JEDI KNIGHT" if is_jedi else "501ST CLONE TROOPER"
	_lbl_role.add_theme_color_override("font_color", COL_GOLD if is_jedi else COL_BLUE_501)

	_vital_panel.visible = not exploring
	_jedi_bars_box.visible = is_jedi and not exploring
	_trooper_status_panel.visible = not is_jedi
	if is_instance_valid(_explore_jedi_panel):
		_explore_jedi_panel.visible = exploring and is_jedi
	_reticle.visible = (not is_jedi) and (MatchManager.match_active or exploring) and not get_tree().paused
	if exploring:
		_explore_zone_timer = 0.0
		_update_explore_hud(0.0)
	hide_respawn_countdown()


func show_respawn_countdown(delay_seconds: float, prefix_text: String = "") -> void:
	_respawn_total = maxf(0.5, delay_seconds)
	_respawn_remaining = _respawn_total
	_respawn_prefix = prefix_text
	_respawn_panel.visible = true
	_reticle.visible = false
	_update_respawn_label()
	_sync_vr_overlay(_respawn_panel, true)


func hide_respawn_countdown() -> void:
	_respawn_remaining = 0.0
	_respawn_total = 0.0
	_respawn_prefix = ""
	if is_instance_valid(_respawn_panel):
		_respawn_panel.visible = false
	if _vr_hosted_panel == _respawn_panel:
		_sync_vr_overlay(_respawn_panel, false)


# ------------------------------------------------------------------------------
# HUD Construction
# ------------------------------------------------------------------------------

func _build_hud() -> void:
	_root = get_node_or_null("HudRoot") as Control
	if _root == null:
		_root = Control.new()
		_root.name = "HudRoot"
		_root.set_anchors_preset(Control.PRESET_FULL_RECT)
		_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
		add_child(_root)

	_build_top_counter_pill()
	_build_bottom_left_vitals()
	_build_bottom_right_trooper_chips()
	_build_trooper_reticle()
	_build_respawn_overlay()
	_build_match_end_overlay()


func _build_top_counter_pill() -> void:
	var center_top := HBoxContainer.new()
	center_top.set_anchors_preset(Control.PRESET_TOP_WIDE)
	center_top.offset_top = 18.0
	center_top.offset_bottom = 54.0
	center_top.alignment = BoxContainer.ALIGNMENT_CENTER
	center_top.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(center_top)

	var pill := PanelContainer.new()
	pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	pill.add_theme_stylebox_override("panel", _make_pill_style(COL_BG, COL_GOLD_DIM, 2))
	center_top.add_child(pill)

	var hbox := HBoxContainer.new()
	hbox.add_theme_constant_override("separation", 18)
	hbox.mouse_filter = Control.MOUSE_FILTER_IGNORE
	pill.add_child(hbox)

	_lbl_jedi_alive = Label.new()
	_lbl_jedi_alive.text = "JEDI ALIVE: 4"
	_lbl_jedi_alive.add_theme_font_size_override("font_size", 14)
	_lbl_jedi_alive.add_theme_color_override("font_color", COL_GOLD)
	hbox.add_child(_lbl_jedi_alive)

	var sep := Label.new()
	sep.text = "|"
	sep.add_theme_font_size_override("font_size", 14)
	sep.add_theme_color_override("font_color", Color(0.55, 0.62, 0.74, 0.45))
	hbox.add_child(sep)

	_lbl_troopers_fallen = Label.new()
	_lbl_troopers_fallen.text = "501ST FALLEN: 0 / %d" % GameConfig.trooper_kill_target
	_lbl_troopers_fallen.add_theme_font_size_override("font_size", 14)
	_lbl_troopers_fallen.add_theme_color_override("font_color", COL_BLUE_501)
	hbox.add_child(_lbl_troopers_fallen)


func _build_bottom_left_vitals() -> void:
	_vital_panel = PanelContainer.new()
	_vital_panel.name = "VitalsPanel"
	_vital_panel.set_anchors_preset(Control.PRESET_BOTTOM_LEFT)
	_vital_panel.offset_left = 26.0
	_vital_panel.offset_top = -126.0
	_vital_panel.offset_right = 304.0
	_vital_panel.offset_bottom = -24.0
	_vital_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_vital_panel.add_theme_stylebox_override("panel", _make_pill_style(COL_BG, COL_GOLD_DIM, 3))
	_root.add_child(_vital_panel)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 7)
	vbox.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_vital_panel.add_child(vbox)

	var top_row := HBoxContainer.new()
	top_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vbox.add_child(top_row)

	_lbl_role = Label.new()
	_lbl_role.text = "JEDI KNIGHT"
	_lbl_role.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_lbl_role.add_theme_font_size_override("font_size", 13)
	_lbl_role.add_theme_color_override("font_color", COL_GOLD)
	top_row.add_child(_lbl_role)

	_lbl_hp_num = Label.new()
	_lbl_hp_num.text = "100"
	_lbl_hp_num.add_theme_font_size_override("font_size", 14)
	_lbl_hp_num.add_theme_color_override("font_color", COL_TEXT)
	top_row.add_child(_lbl_hp_num)

	_hp_bar = ProgressBar.new()
	_hp_bar.custom_minimum_size = Vector2(0, 8)
	_hp_bar.show_percentage = false
	_hp_bar.min_value = 0.0
	_hp_bar.max_value = 100.0
	_hp_bar.value = 100.0
	_hp_fill_style = _make_bar_fill(COL_HP_OK)
	_hp_bar.add_theme_stylebox_override("background", _make_bar_bg())
	_hp_bar.add_theme_stylebox_override("fill", _hp_fill_style)
	vbox.add_child(_hp_bar)

	# Subtle Jedi Force Energy & Push Charge Bars
	_jedi_bars_box = VBoxContainer.new()
	_jedi_bars_box.add_theme_constant_override("separation", 5)
	_jedi_bars_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vbox.add_child(_jedi_bars_box)

	var f_lbl := Label.new()
	f_lbl.text = "FORCE"
	f_lbl.add_theme_font_size_override("font_size", 13)
	f_lbl.add_theme_color_override("font_color", COL_CYAN)
	_jedi_bars_box.add_child(f_lbl)

	_force_bar = ProgressBar.new()
	_force_bar.custom_minimum_size = Vector2(0, 5)
	_force_bar.show_percentage = false
	_force_bar.min_value = 0.0
	_force_bar.max_value = 100.0
	_force_bar.value = 100.0
	_force_fill_style = _make_bar_fill(COL_CYAN)
	_force_bar.add_theme_stylebox_override("background", _make_bar_bg())
	_force_bar.add_theme_stylebox_override("fill", _force_fill_style)
	_jedi_bars_box.add_child(_force_bar)

	_lbl_push_charge = Label.new()
	_lbl_push_charge.text = "PUSH CHARGE"
	_lbl_push_charge.add_theme_font_size_override("font_size", 13)
	_lbl_push_charge.add_theme_color_override("font_color", COL_MUTED)
	_jedi_bars_box.add_child(_lbl_push_charge)

	_push_charge_bar = ProgressBar.new()
	_push_charge_bar.custom_minimum_size = Vector2(0, 4)
	_push_charge_bar.show_percentage = false
	_push_charge_bar.min_value = 0.0
	_push_charge_bar.max_value = 100.0
	_push_charge_bar.value = 0.0
	_push_charge_bar.add_theme_stylebox_override("background", _make_bar_bg())
	_push_charge_bar.add_theme_stylebox_override("fill", _make_bar_fill(Color(0.75, 0.92, 1.0, 1.0)))
	_jedi_bars_box.add_child(_push_charge_bar)


func _build_bottom_right_trooper_chips() -> void:
	_trooper_status_panel = PanelContainer.new()
	_trooper_status_panel.name = "TrooperTacticalPanel"
	_trooper_status_panel.visible = false
	_trooper_status_panel.set_anchors_preset(Control.PRESET_BOTTOM_RIGHT)
	_trooper_status_panel.offset_left = -384.0
	_trooper_status_panel.offset_top = -68.0
	_trooper_status_panel.offset_right = -26.0
	_trooper_status_panel.offset_bottom = -24.0
	_trooper_status_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_trooper_status_panel.add_theme_stylebox_override("panel", _make_pill_style(COL_BG, Color(0.22, 0.54, 1.0, 0.55), 3))
	_root.add_child(_trooper_status_panel)

	var hbox := HBoxContainer.new()
	hbox.add_theme_constant_override("separation", 14)
	hbox.alignment = BoxContainer.ALIGNMENT_CENTER
	hbox.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_trooper_status_panel.add_child(hbox)

	_chip_view = _make_status_chip("TPV", COL_CYAN)
	hbox.add_child(_chip_view)

	_chip_cover = _make_status_chip("COVER", COL_MUTED)
	hbox.add_child(_chip_cover)

	_chip_light = _make_status_chip("FLASHLIGHT OFF", COL_MUTED)
	hbox.add_child(_chip_light)

	_chip_stance = _make_status_chip("READY", COL_TEXT)
	hbox.add_child(_chip_stance)

	_explore_jedi_panel = PanelContainer.new()
	_explore_jedi_panel.name = "ExploreJediLightPanel"
	_explore_jedi_panel.visible = false
	_explore_jedi_panel.set_anchors_preset(Control.PRESET_BOTTOM_RIGHT)
	_explore_jedi_panel.offset_left = -228.0
	_explore_jedi_panel.offset_top = -68.0
	_explore_jedi_panel.offset_right = -26.0
	_explore_jedi_panel.offset_bottom = -24.0
	_explore_jedi_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_explore_jedi_panel.add_theme_stylebox_override("panel", _make_pill_style(COL_BG, COL_GOLD_DIM, 3))
	_root.add_child(_explore_jedi_panel)
	_explore_saber_chip = _make_status_chip("T: LIGHTSABER OFF", COL_MUTED)
	_explore_saber_chip.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_explore_jedi_panel.add_child(_explore_saber_chip)


func _build_trooper_reticle() -> void:
	_reticle = TrooperReticle.new()
	_reticle.name = "TrooperReticle"
	_reticle.visible = false
	_reticle.set_anchors_preset(Control.PRESET_CENTER)
	_reticle.offset_left = -36.0
	_reticle.offset_top = -36.0
	_reticle.offset_right = 36.0
	_reticle.offset_bottom = 36.0
	_reticle.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(_reticle)


func _build_respawn_overlay() -> void:
	_respawn_panel = PanelContainer.new()
	_respawn_panel.name = "RespawnOverlay"
	_respawn_panel.visible = false
	_respawn_panel.set_anchors_preset(Control.PRESET_CENTER)
	_respawn_panel.offset_left = -240.0
	_respawn_panel.offset_top = 48.0
	_respawn_panel.offset_right = 240.0
	_respawn_panel.offset_bottom = 114.0
	_respawn_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_respawn_panel.add_theme_stylebox_override("panel", _make_pill_style(COL_BG_DARK, COL_BLUE_501, 3))
	_root.add_child(_respawn_panel)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 8)
	vbox.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_respawn_panel.add_child(vbox)

	_lbl_respawn = Label.new()
	_lbl_respawn.text = "Respawning as 501st Clone Trooper in 3..."
	_lbl_respawn.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_lbl_respawn.add_theme_font_size_override("font_size", 14)
	_lbl_respawn.add_theme_color_override("font_color", COL_TEXT)
	vbox.add_child(_lbl_respawn)

	_respawn_bar = ProgressBar.new()
	_respawn_bar.custom_minimum_size = Vector2(0, 5)
	_respawn_bar.show_percentage = false
	_respawn_bar.min_value = 0.0
	_respawn_bar.max_value = 100.0
	_respawn_bar.value = 100.0
	_respawn_bar.add_theme_stylebox_override("background", _make_bar_bg())
	_respawn_bar.add_theme_stylebox_override("fill", _make_bar_fill(COL_BLUE_501))
	vbox.add_child(_respawn_bar)


func _build_match_end_overlay() -> void:
	_end_overlay = ColorRect.new()
	_end_overlay.name = "MatchEndOverlay"
	_end_overlay.visible = false
	_end_overlay.set_anchors_preset(Control.PRESET_FULL_RECT)
	_end_overlay.color = Color(0.012, 0.016, 0.032, 0.78)
	_root.add_child(_end_overlay)

	var center := CenterContainer.new()
	center.set_anchors_preset(Control.PRESET_FULL_RECT)
	_end_overlay.add_child(center)

	var card := PanelContainer.new()
	card.custom_minimum_size = Vector2(540, 0)
	card.add_theme_stylebox_override("panel", _make_pill_style(COL_BG_DARK, COL_GOLD, 3))
	center.add_child(card)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 14)
	card.add_child(vbox)

	_lbl_end_title = Label.new()
	_lbl_end_title.text = "JEDI VICTORY"
	_lbl_end_title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_lbl_end_title.add_theme_font_size_override("font_size", 36)
	_lbl_end_title.add_theme_color_override("font_color", COL_GOLD)
	vbox.add_child(_lbl_end_title)

	_lbl_end_reason = Label.new()
	_lbl_end_reason.text = ""
	_lbl_end_reason.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_lbl_end_reason.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_lbl_end_reason.add_theme_font_size_override("font_size", 14)
	_lbl_end_reason.add_theme_color_override("font_color", COL_TEXT)
	vbox.add_child(_lbl_end_reason)

	_lbl_end_stats = Label.new()
	_lbl_end_stats.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_lbl_end_stats.add_theme_font_size_override("font_size", 13)
	_lbl_end_stats.add_theme_color_override("font_color", COL_MUTED)
	vbox.add_child(_lbl_end_stats)

	var btn_row := HBoxContainer.new()
	btn_row.add_theme_constant_override("separation", 12)
	btn_row.alignment = BoxContainer.ALIGNMENT_CENTER
	vbox.add_child(btn_row)

	_btn_rematch = _make_end_button("Rematch", COL_GOLD)
	_btn_rematch.pressed.connect(_on_rematch_pressed)
	btn_row.add_child(_btn_rematch)

	_btn_main_menu = _make_end_button("Main Menu", COL_CYAN)
	_btn_main_menu.pressed.connect(_on_main_menu_pressed)
	btn_row.add_child(_btn_main_menu)


# ------------------------------------------------------------------------------
# Live State Polling
# ------------------------------------------------------------------------------

func _update_explore_hud(delta: float) -> void:
	_explore_zone_timer -= delta
	if _explore_zone_timer <= 0.0:
		_explore_zone_timer = 0.25
		if is_instance_valid(_lbl_jedi_alive):
			_lbl_jedi_alive.text = "EXPLORE MODE"
			_lbl_jedi_alive.add_theme_color_override("font_color", COL_GOLD)
		var zone_name := "GRAND PROCESSIONAL HALL"
		if is_instance_valid(_player):
			var lvl := get_tree().get_first_node_in_group("temple_level")
			if lvl != null and lvl.has_method("get_zone_display_name"):
				zone_name = str(lvl.call("get_zone_display_name", _player.global_position))
		if is_instance_valid(_lbl_troopers_fallen):
			_lbl_troopers_fallen.text = zone_name
			_lbl_troopers_fallen.add_theme_color_override("font_color", COL_CYAN)
	if _player_team == "jedi" and is_instance_valid(_explore_saber_chip) and is_instance_valid(_player):
		var s: Node = (_player.get("lightsaber") as Node) if "lightsaber" in _player else _player.find_child("Lightsaber", true, false)
		var lit := s != null and "is_ignited" in s and bool(s.get("is_ignited"))
		var key_lbl := "A" if XRManager.is_vr_active() else "T"
		_explore_saber_chip.text = ("%s: LIGHTSABER ON" % key_lbl) if lit else ("%s: LIGHTSABER OFF" % key_lbl)
		_explore_saber_chip.add_theme_color_override("font_color", COL_CYAN if lit else COL_MUTED)


func _update_player_vitals(delta: float) -> void:
	if not is_instance_valid(_player):
		return

	# Health readout (defensively checks common CharacterBase property names)
	var hp := _read_float(_player, ["health", "current_health", "hp"], 100.0)
	var max_hp := maxf(1.0, _read_float(_player, ["max_health", "max_hp"], 100.0))
	var hp_ratio := clampf(hp / max_hp, 0.0, 1.0)
	_hp_bar.max_value = max_hp
	_hp_bar.value = lerpf(_hp_bar.value, hp, clampf(delta * 14.0, 0.0, 1.0))
	var hp_int := int(roundf(maxf(0.0, hp)))
	if hp_int != _last_hp_int:
		_last_hp_int = hp_int
		_lbl_hp_num.text = "%d" % hp_int
	var hp_state := 0 if hp_ratio <= 0.30 else (1 if _player_team == "jedi" else 2)
	if hp_state != _last_hp_state:
		_last_hp_state = hp_state
		_hp_fill_style.bg_color = COL_HP_LOW if hp_state == 0 else (COL_GOLD if hp_state == 1 else COL_HP_OK)

	if _player_team == "jedi":
		var force_sys := _player.get_node_or_null("ForceSystem")
		var force_pct := 1.0
		var push_pct := 0.0
		var refill_flash := 0.0
		if force_sys != null:
			var f_cur := _read_float(force_sys, ["force_energy", "force_power", "energy", "stamina"], 100.0)
			var f_max := maxf(1.0, _read_float(force_sys, ["max_force_energy", "max_force_power", "max_energy", "max_stamina"], 100.0))
			force_pct = clampf(f_cur / f_max, 0.0, 1.0)

			if force_sys.has_method("get_push_charge_ratio"):
				push_pct = clampf(float(force_sys.call("get_push_charge_ratio")), 0.0, 1.0)
			else:
				push_pct = clampf(_read_float(force_sys, ["push_charge_ratio", "charge_ratio", "push_charge", "charge_progress"], 0.0), 0.0, 1.0)

			if force_sys.has_method("get_refill_flash_ratio"):
				refill_flash = clampf(float(force_sys.call("get_refill_flash_ratio")), 0.0, 1.0)

		_force_bar.value = lerpf(_force_bar.value, force_pct * 100.0, clampf(delta * 12.0, 0.0, 1.0))
		var base_force_col := Color(0.96, 0.56, 0.18, 1.0) if force_pct < 0.20 else COL_CYAN
		if refill_flash > 0.01:
			var flash_col := COL_GOLD.lerp(Color.WHITE, 0.35)
			_force_fill_style.bg_color = base_force_col.lerp(flash_col, refill_flash)
		else:
			var fl_state := 1 if force_pct < 0.20 else 0
			if fl_state != _last_force_low:
				_last_force_low = fl_state
				_force_fill_style.bg_color = base_force_col
		_push_charge_bar.value = lerpf(_push_charge_bar.value, push_pct * 100.0, clampf(delta * 18.0, 0.0, 1.0))
		var push_active := 1 if push_pct > 0.05 else 0
		if push_active != _last_push_active:
			_last_push_active = push_active
			_lbl_push_charge.add_theme_color_override("font_color", COL_CYAN if push_active == 1 else COL_MUTED)
	else:
		# Trooper tactical indicators (cached so theme overrides only run on state changes)
		var cam_rig := _player.get_node_or_null("CameraRig")
		var is_fpv := _read_bool(_player, ["is_first_person", "is_fpv", "fpv_mode"], false)
		if not is_fpv and cam_rig != null:
			is_fpv = _read_bool(cam_rig, ["is_first_person", "is_fpv", "fpv_mode"], false)
		var fpv_i := 1 if is_fpv else 0
		if fpv_i != _last_fpv:
			_last_fpv = fpv_i
			_chip_view.text = "FPV" if is_fpv else "TPV"
			_chip_view.add_theme_color_override("font_color", COL_GOLD if is_fpv else COL_CYAN)

		var cover_sys := _player.get_node_or_null("CoverSystem")
		var in_cover := _read_bool(_player, ["in_cover", "is_in_cover"], false)
		if not in_cover and cover_sys != null:
			in_cover = _read_bool(cover_sys, ["in_cover", "is_in_cover", "active"], false)
		var cov_i := 1 if in_cover else 0
		if cov_i != _last_cover:
			_last_cover = cov_i
			_chip_cover.add_theme_color_override("font_color", COL_GOLD if in_cover else COL_MUTED)

		var light_on := _read_bool(_player, ["flashlight_on", "is_flashlight_on"], false)
		var lit_i := (2 if XRManager.is_vr_active() else 0) + (1 if light_on else 0)
		if lit_i != _last_light:
			_last_light = lit_i
			var l_pfx := "A: " if (GameConfig.is_explore_mode() and XRManager.is_vr_active()) else ""
			_chip_light.text = ("%sFLASHLIGHT ON" % l_pfx) if light_on else ("%sFLASHLIGHT OFF" % l_pfx)
			_chip_light.add_theme_color_override("font_color", COL_CYAN if light_on else COL_MUTED)

		var is_crouch := _read_bool(_player, ["is_crouching", "crouching", "is_crouched"], false)
		var cr_i := 1 if is_crouch else 0
		if cr_i != _last_crouch:
			_last_crouch = cr_i
			_chip_stance.text = "CROUCH" if is_crouch else "READY"
			_chip_stance.add_theme_color_override("font_color", COL_GOLD if is_crouch else COL_TEXT)

		var is_aiming := _read_bool(_player, ["is_aiming", "aiming"], false) or (not GameConfig.gameplay_input_blocked and Input.is_action_pressed("trooper_aim"))
		var show_reticle := (MatchManager.match_active or GameConfig.is_explore_mode()) and not _respawn_panel.visible and not get_tree().paused and not GameConfig.gameplay_input_blocked
		var rv_i := 1 if show_reticle else 0
		if rv_i != _last_reticle_vis:
			_last_reticle_vis = rv_i
			_reticle.visible = show_reticle
		if show_reticle:
			var target_spread := 4.5 if is_aiming else (8.0 if is_crouch else 11.5)
			var prev_spread := _reticle_spread
			_reticle_spread = lerpf(_reticle_spread, target_spread, clampf(delta * 16.0, 0.0, 1.0))
			var aim_i := 1 if is_aiming else 0
			if absf(_reticle_spread - prev_spread) > 0.05 or aim_i != _last_reticle_aim:
				_last_reticle_aim = aim_i
				_reticle.spread_px = _reticle_spread
				_reticle.aiming_alpha = 0.96 if is_aiming else 0.72
				_reticle.queue_redraw()


func _update_respawn_countdown(delta: float) -> void:
	if not _respawn_panel.visible or _respawn_remaining <= 0.0:
		return
	_respawn_remaining = maxf(0.0, _respawn_remaining - delta)
	_update_respawn_label()


func _update_respawn_label() -> void:
	var secs := maxi(1, int(ceili(_respawn_remaining)))
	if not _respawn_prefix.is_empty():
		if _respawn_prefix.contains("%d"):
			_lbl_respawn.text = _respawn_prefix % secs
		else:
			_lbl_respawn.text = "%s (%ds)" % [_respawn_prefix, secs]
	else:
		_lbl_respawn.text = "Respawning as 501st Clone Trooper in %d..." % secs
	if _respawn_total > 0.0:
		_respawn_bar.value = clampf((_respawn_remaining / _respawn_total) * 100.0, 0.0, 100.0)


# ------------------------------------------------------------------------------
# MatchManager Signal Handlers
# ------------------------------------------------------------------------------

func _on_match_state_updated(jedi_alive: int, _trooper_alive: int, trooper_kills: int, kill_target: int) -> void:
	if GameConfig.is_explore_mode():
		return
	if is_instance_valid(_lbl_jedi_alive):
		_lbl_jedi_alive.text = "JEDI ALIVE: %d" % jedi_alive
		_lbl_jedi_alive.add_theme_color_override("font_color", COL_GOLD)
	if is_instance_valid(_lbl_troopers_fallen):
		_lbl_troopers_fallen.text = "501ST FALLEN: %d / %d" % [trooper_kills, kill_target]
		_lbl_troopers_fallen.add_theme_color_override("font_color", COL_BLUE_501)


func _on_match_ended(winner: String, reason: String) -> void:
	hide_respawn_countdown()
	_reticle.visible = false
	_end_overlay.visible = true
	_sync_vr_overlay(_end_overlay, true)

	var jedi_won := (winner == "jedi")
	_lbl_end_title.text = "JEDI VICTORY" if jedi_won else "501ST VICTORY"
	_lbl_end_title.add_theme_color_override("font_color", COL_GOLD if jedi_won else COL_BLUE_501)
	_lbl_end_reason.text = reason

	var mins := int(MatchManager.elapsed_time) / 60
	var secs := int(MatchManager.elapsed_time) % 60
	_lbl_end_stats.text = "Jedi Surviving: %d   •   501st Fallen: %d / %d   •   Duration: %02d:%02d" % [
		MatchManager.jedi_alive,
		MatchManager.trooper_kills,
		MatchManager.kill_target,
		mins,
		secs,
	]

	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	if is_instance_valid(_btn_rematch):
		var client_online := NetworkManager.is_online and not multiplayer.is_server()
		_btn_rematch.disabled = client_online
		_btn_rematch.text = "Host Controls Rematch" if client_online else "Rematch"
		if not client_online:
			_btn_rematch.grab_focus()
		elif is_instance_valid(_btn_main_menu):
			_btn_main_menu.grab_focus()


func _on_rematch_pressed() -> void:
	if NetworkManager.is_online and not multiplayer.is_server():
		return
	_sync_vr_overlay(null, false)
	NetworkManager.broadcast_rematch()


func _on_main_menu_pressed() -> void:
	GameConfig.clear_gameplay_input_blocks()
	get_tree().paused = false
	NetworkManager.close_session()
	get_tree().change_scene_to_file(MAIN_MENU_SCENE)


# ------------------------------------------------------------------------------
# Defensive Property Readers & Styling Helpers
# ------------------------------------------------------------------------------

func _read_float(obj: Object, names: Array[String], fallback: float) -> float:
	for n in names:
		if n in obj:
			return float(obj.get(n))
	return fallback


func _read_bool(obj: Object, names: Array[String], fallback: bool) -> bool:
	for n in names:
		if n in obj:
			return bool(obj.get(n))
	return fallback


func _make_status_chip(txt: String, col: Color) -> Label:
	var lbl := Label.new()
	lbl.text = txt
	lbl.add_theme_font_size_override("font_size", 13)
	lbl.add_theme_color_override("font_color", col)
	return lbl


func _make_pill_style(bg: Color, border: Color, left_bar: int) -> StyleBoxFlat:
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
	sb.content_margin_left = 16
	sb.content_margin_right = 16
	sb.content_margin_top = 10
	sb.content_margin_bottom = 10
	return sb


func _make_bar_bg() -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color(0.08, 0.10, 0.16, 0.85)
	sb.corner_radius_top_left = 2
	sb.corner_radius_top_right = 2
	sb.corner_radius_bottom_left = 2
	sb.corner_radius_bottom_right = 2
	return sb


func _make_bar_fill(col: Color) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = col
	sb.corner_radius_top_left = 2
	sb.corner_radius_top_right = 2
	sb.corner_radius_bottom_left = 2
	sb.corner_radius_bottom_right = 2
	return sb


func _make_end_button(txt: String, accent: Color) -> Button:
	var btn := Button.new()
	btn.text = txt
	btn.custom_minimum_size = Vector2(180, 42)
	btn.focus_mode = Control.FOCUS_ALL
	btn.add_theme_font_size_override("font_size", 15)
	btn.add_theme_color_override("font_color", COL_TEXT)
	btn.add_theme_color_override("font_focus_color", COL_GOLD)
	btn.add_theme_stylebox_override("normal", _make_pill_style(Color(0.055, 0.075, 0.125, 0.92), Color(accent.r, accent.g, accent.b, 0.65), 3))
	btn.add_theme_stylebox_override("hover", _make_pill_style(Color(0.11, 0.155, 0.245, 0.96), accent, 4))
	btn.add_theme_stylebox_override("focus", _make_pill_style(Color(0.11, 0.155, 0.245, 0.96), COL_GOLD, 4))
	return btn
