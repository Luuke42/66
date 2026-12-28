extends CanvasLayer
## Ultra-minimal, text-free & box-free gameplay HUD for Order 66: Fall of the Temple.
##
## Strictly adheres to the zero-clutter HUD rule:
## - ZERO trick banners, trick-name displays, combo lines, or in-game HUD text/boxes anywhere.
## - Top-center (Battle only, hidden in Explore): 4 gold Jedi-alive pips + sleek 501st blue progress bar (no box, no text).
## - Bottom-left (Battle only): sleek floating GREEN Health bar (+ BLUE Force bar & active-only Push Charge sliver for Jedi), no labels, no numbers, no box.
## - Bottom-right: completely clear (zero Trooper/Explore status boxes or text).
## - Center (Trooper only): crisp graphic aiming reticle that tightens on zoom.
## - Respawn bar overlay (only when dead) & Victory/Defeat Match End screen (only after match end).

const TEMPLE_ARENA_SCENE := "res://scenes/temple_arena.tscn"
const MAIN_MENU_SCENE := "res://scenes/ui/main_menu.tscn"
const CINEMA_FX_SHADER_PATH := "res://assets/shaders/cinema_combat_fx.gdshader"

const COL_BG_DARK := Color(0.020, 0.028, 0.050, 0.92)
const COL_GOLD := Color(0.92, 0.78, 0.42, 1.0)
const COL_GOLD_DEAD := Color(0.28, 0.28, 0.34, 0.45)
const COL_CYAN := Color(0.30, 0.78, 1.0, 1.0)
const COL_FORCE_BLUE := Color(0.18, 0.58, 1.0, 0.96)
const COL_FORCE_LOW := Color(0.14, 0.36, 0.72, 0.90)
const COL_BLUE_501 := Color(0.22, 0.54, 1.0, 1.0)
const COL_HP_GREEN := Color(0.18, 0.84, 0.42, 0.96)
const COL_HP_LOW := Color(0.94, 0.24, 0.18, 0.96)
const COL_TEXT := Color(0.94, 0.96, 0.99, 1.0)
const COL_MUTED := Color(0.54, 0.62, 0.74, 1.0)


class TrooperReticle extends Control:
	var spread_px: float = 11.0
	var bloom_px: float = 0.0
	var aiming_alpha: float = 0.78
	var reticle_color: Color = Color(0.82, 0.94, 1.0, 0.85)

	# Battlefront II (2017) pure-graphic X-Hitmarker / Headshot Double-X / Kill Confirmation pulse
	var hitmarker_t: float = 0.0
	var hitmarker_dur: float = 0.18
	var hitmarker_headshot: bool = false
	var hitmarker_kill: bool = false

	# Battlefront II (2017) curved blaster heat & active-cooling arc state (pure graphic, zero text)
	var weapon_heat: float = 0.0
	var weapon_overheated: bool = false
	var overheat_progress: float = 0.0
	var manual_flushing: bool = false
	var cool_failed: bool = false
	var cool_fail_flash: float = 0.0
	var cool_success_flash: float = 0.0
	var super_cool_ratio: float = 0.0
	var blue_min: float = 0.44
	var blue_max: float = 0.58
	var gold_min: float = 0.18
	var gold_max: float = 0.30

	const ARC_RADIUS := 30.0
	const ARC_START_RAD := deg_to_rad(142.0) # Left end of lower arc (0.0 heat)
	const ARC_END_RAD := deg_to_rad(38.0)    # Right end of lower arc (1.0 heat)

	func trigger_hitmarker(is_headshot: bool, is_kill: bool) -> void:
		hitmarker_headshot = is_headshot
		hitmarker_kill = is_kill
		hitmarker_dur = 0.30 if is_kill else (0.24 if is_headshot else 0.17)
		hitmarker_t = hitmarker_dur
		queue_redraw()

	func _draw_arc_band(center: Vector2, radius: float, t0: float, t1: float, col: Color, width: float) -> void:
		var a0 := lerpf(ARC_START_RAD, ARC_END_RAD, clampf(t0, 0.0, 1.0))
		var a1 := lerpf(ARC_START_RAD, ARC_END_RAD, clampf(t1, 0.0, 1.0))
		if absf(a1 - a0) < 0.004:
			return
		var segs := maxi(6, int(ceilf(absf(a1 - a0) * 18.0)))
		var pts := PackedVector2Array()
		pts.resize(segs + 1)
		for i in segs + 1:
			var ang := lerpf(a0, a1, float(i) / float(segs))
			pts[i] = center + Vector2(cos(ang), sin(ang)) * radius
		draw_polyline(pts, col, width, true)

	func _draw() -> void:
		var c := size * 0.5
		var col := Color(reticle_color.r, reticle_color.g, reticle_color.b, aiming_alpha)
		if super_cool_ratio > 0.01:
			col = Color(1.0, 0.86, 0.34, clampf(aiming_alpha + 0.12, 0.0, 1.0))
		elif weapon_overheated:
			col = Color(1.0, 0.34, 0.18, clampf(aiming_alpha + 0.12, 0.0, 1.0))
		var shadow := Color(0.0, 0.0, 0.0, aiming_alpha * 0.65)
		var tick_len := 7.0
		var gap := spread_px + bloom_px

		# Subtle dark backing for readability against bright blaster bolts/fires
		draw_rect(Rect2(c - Vector2(1.5, 1.5), Vector2(3.0, 3.0)), shadow)
		draw_rect(Rect2(c - Vector2(1.0, 1.0), Vector2(2.0, 2.0)), col)

		var dirs := [Vector2.UP, Vector2.DOWN, Vector2.LEFT, Vector2.RIGHT]
		for d in dirs:
			var p0: Vector2 = c + d * gap
			var p1: Vector2 = c + d * (gap + tick_len)
			draw_line(p0, p1, shadow, 3.0, true)
			draw_line(p0, p1, col, 1.5, true)

		# Battlefront II (2017) crisp diagonal X-Hitmarker / Crimson Headshot Double-X / Kill pulse
		if hitmarker_t > 0.001:
			var hk := clampf(hitmarker_t / maxf(hitmarker_dur, 0.05), 0.0, 1.0)
			var punch := (1.0 - hk) * (5.5 if hitmarker_kill else 3.2)
			var inner_r := 4.5 + punch
			var outer_r := (14.5 if hitmarker_kill else (12.5 if hitmarker_headshot else 10.5)) + punch
			var hm_col: Color
			if hitmarker_kill:
				hm_col = Color(1.0, 0.24, 0.16, hk)
			elif hitmarker_headshot:
				hm_col = Color(1.0, 0.42, 0.16, hk)
			else:
				hm_col = Color(0.98, 0.99, 1.0, hk * 0.95)
			var hm_shadow := Color(0.0, 0.0, 0.0, hk * 0.72)
			var diags := [
				Vector2(-0.7071, -0.7071),
				Vector2(0.7071, -0.7071),
				Vector2(-0.7071, 0.7071),
				Vector2(0.7071, 0.7071),
			]
			var line_w := 2.4 if (hitmarker_headshot or hitmarker_kill) else 1.8
			for diag in diags:
				var hp0: Vector2 = c + diag * inner_r
				var hp1: Vector2 = c + diag * outer_r
				draw_line(hp0, hp1, hm_shadow, line_w + 1.8, true)
				draw_line(hp0, hp1, hm_col, line_w, true)
				if hitmarker_headshot or hitmarker_kill:
					var sp0: Vector2 = c + diag * (outer_r + 3.0)
					var sp1: Vector2 = c + diag * (outer_r + (7.5 if hitmarker_kill else 5.5))
					var crit_col := Color(1.0, 0.86, 0.30, hk * 0.92) if hitmarker_kill else Color(1.0, 0.22, 0.14, hk * 0.90)
					draw_line(sp0, sp1, hm_shadow, 3.0, true)
					draw_line(sp0, sp1, crit_col, 1.6, true)

		# Battlefront II (2017) curved blaster heat / overheat / active-cooling arc below reticle
		var show_arc := (
			weapon_heat > 0.01
			or weapon_overheated
			or super_cool_ratio > 0.01
			or cool_success_flash > 0.01
			or cool_fail_flash > 0.01
		)
		if not show_arc:
			return

		var track_w := 6.0 if (weapon_overheated or super_cool_ratio > 0.01) else 4.2
		_draw_arc_band(c, ARC_RADIUS, 0.0, 1.0, Color(0.0, 0.0, 0.0, 0.62), track_w + 2.4)
		_draw_arc_band(c, ARC_RADIUS, 0.0, 1.0, Color(0.14, 0.17, 0.24, 0.54), track_w)

		if super_cool_ratio > 0.01:
			# Radiant Gold Super-Cooling overcharge arc (zero heat buildup!)
			var gold_bloom := Color(1.0, 0.78, 0.18, 0.32)
			var gold_core := Color(1.0, 0.86, 0.28, 0.98)
			_draw_arc_band(c, ARC_RADIUS, 0.0, super_cool_ratio, gold_bloom, track_w + 3.6)
			_draw_arc_band(c, ARC_RADIUS, 0.0, super_cool_ratio, gold_core, track_w)
		elif weapon_overheated:
			# Overheat sweep (right-to-left 1.0 -> 0.0) with Battlefront II Blue & Gold sweet-spot zones
			var heat_col := Color(0.98, 0.24, 0.14, 0.72) if cool_fail_flash > 0.01 else Color(0.95, 0.36, 0.14, 0.52)
			_draw_arc_band(c, ARC_RADIUS, 0.0, overheat_progress, heat_col, track_w - 0.8)

			var zone_alpha := 0.24 if cool_failed else 0.96
			# Blue Zone: Instant Active-Cooling Flush
			_draw_arc_band(c, ARC_RADIUS, blue_min, blue_max, Color(0.18, 0.78, 1.0, zone_alpha), track_w + 1.0)
			# Gold Zone: Super-Cooling Overcharge (4.5s zero heat)
			_draw_arc_band(c, ARC_RADIUS, gold_min, gold_max, Color(1.0, 0.82, 0.18, zone_alpha), track_w + 1.0)

			# Crisp radial sweep needle moving across the Blue & Gold zones
			var cur_ang := lerpf(ARC_START_RAD, ARC_END_RAD, clampf(overheat_progress, 0.0, 1.0))
			var radial := Vector2(cos(cur_ang), sin(cur_ang))
			var n0 := c + radial * (ARC_RADIUS - 5.5)
			var n1 := c + radial * (ARC_RADIUS + 5.5)
			draw_line(n0, n1, Color(0.0, 0.0, 0.0, 0.85), 4.2, true)
			var needle_col := Color(1.0, 0.22, 0.18, 1.0) if cool_fail_flash > 0.01 else Color(1.0, 0.98, 0.92, 1.0)
			draw_line(n0, n1, needle_col, 2.2, true)
		else:
			# Normal firing heat build-up (left-to-right 0.0 -> 1.0)
			var fill_col: Color
			if manual_flushing:
				fill_col = Color(0.42, 0.86, 1.0, 0.92)
			elif weapon_heat >= 0.82:
				fill_col = Color(1.0, 0.28, 0.14, 0.96)
			elif weapon_heat >= 0.58:
				fill_col = Color(1.0, 0.66, 0.18, 0.94)
			else:
				fill_col = Color(0.92, 0.96, 1.0, 0.88)
			_draw_arc_band(c, ARC_RADIUS, 0.0, weapon_heat, fill_col, track_w)

		if cool_success_flash > 0.01:
			_draw_arc_band(c, ARC_RADIUS, 0.0, 1.0, Color(0.32, 0.88, 1.0, clampf(cool_success_flash, 0.0, 1.0) * 0.85), track_w + 2.5)
		elif cool_fail_flash > 0.01 and not weapon_overheated:
			_draw_arc_band(c, ARC_RADIUS, 0.0, 1.0, Color(1.0, 0.22, 0.16, clampf(cool_fail_flash, 0.0, 1.0) * 0.75), track_w + 1.5)


class TrooperJediRadar extends Control:
	## Text-free, box-free 3-quadrant curved bottom-edge Jedi proximity radar (Left / Straight / Right).
	## Each sector glows translucent crimson-red proportionally when a living Jedi lies in that direction.
	var left_intensity: float = 0.0
	var center_intensity: float = 0.0
	var right_intensity: float = 0.0
	var pulse_time: float = 0.0

	const SECTOR_SPECS := [
		{"key": "left", "a0": -148.0, "a1": -112.0},
		{"key": "center", "a0": -108.0, "a1": -72.0},
		{"key": "right", "a0": -68.0, "a1": -32.0},
	]
	const INNER_R := 44.0
	const OUTER_R := 86.0
	const ARC_SEGS := 18

	func _draw_sector_wedge(origin: Vector2, a0_deg: float, a1_deg: float, intensity: float) -> void:
		var a0 := deg_to_rad(a0_deg)
		var a1 := deg_to_rad(a1_deg)
		var pts := PackedVector2Array()
		pts.resize((ARC_SEGS + 1) * 2)
		var outer_arc := PackedVector2Array()
		outer_arc.resize(ARC_SEGS + 1)
		var inner_arc := PackedVector2Array()
		inner_arc.resize(ARC_SEGS + 1)
		for i in ARC_SEGS + 1:
			var t := float(i) / float(ARC_SEGS)
			var ang := lerpf(a0, a1, t)
			var dir := Vector2(cos(ang), sin(ang))
			outer_arc[i] = origin + dir * OUTER_R
			inner_arc[i] = origin + dir * INNER_R
			pts[i] = outer_arc[i]
		for i in ARC_SEGS + 1:
			pts[ARC_SEGS + 1 + i] = inner_arc[ARC_SEGS - i]

		# Ultra-subtle translucent slate resting wedge (no box, no text)
		var base_col := Color(0.05, 0.08, 0.13, 0.24)
		draw_colored_polygon(pts, base_col)

		if intensity > 0.01:
			var v := clampf(intensity, 0.0, 1.0)
			var pulse := 0.86 + 0.14 * sin(pulse_time * (3.6 + 4.8 * v))
			var fill_alpha := lerpf(0.16, 0.56, v) * pulse
			var glow_col := Color(0.96, 0.12, 0.15, fill_alpha)
			draw_colored_polygon(pts, glow_col)

			# Outer luminous crimson rim highlight
			var rim_alpha := lerpf(0.36, 0.90, v) * pulse
			draw_polyline(outer_arc, Color(1.0, 0.30, 0.26, rim_alpha), 2.4, true)
			if v > 0.45:
				var inner_glow := PackedVector2Array()
				inner_glow.resize(ARC_SEGS + 1)
				for i in ARC_SEGS + 1:
					var t := float(i) / float(ARC_SEGS)
					var ang := lerpf(a0, a1, t)
					inner_glow[i] = origin + Vector2(cos(ang), sin(ang)) * (OUTER_R - 4.0)
				draw_polyline(inner_glow, Color(1.0, 0.48, 0.42, (v - 0.45) * 0.65 * pulse), 2.0, true)
		else:
			draw_polyline(outer_arc, Color(0.76, 0.86, 0.98, 0.18), 1.2, true)
		draw_polyline(inner_arc, Color(0.76, 0.86, 0.98, 0.12), 1.0, true)

	func _draw() -> void:
		var origin := Vector2(size.x * 0.5, size.y + 32.0)
		_draw_sector_wedge(origin, -148.0, -112.0, left_intensity)
		_draw_sector_wedge(origin, -108.0, -72.0, center_intensity)
		_draw_sector_wedge(origin, -68.0, -32.0, right_intensity)


class DamageArcOverlay extends Control:
	## Pure-graphic Battlefront II directional incoming-damage crimson arc around center screen (zero text).
	var angle_rad: float = 0.0 # 0 = top (straight ahead), +PI/2 = right, PI = behind
	var alpha: float = 0.0
	const ARC_R := 66.0
	const HALF_SPAN := deg_to_rad(28.0)

	func trigger(rel_angle_rad: float, strength: float = 1.0) -> void:
		angle_rad = rel_angle_rad
		alpha = clampf(maxf(alpha, strength), 0.35, 1.0)
		queue_redraw()

	func _draw() -> void:
		if alpha <= 0.01:
			return
		var c := size * 0.5
		# Screen angle: -PI/2 is straight UP (forward), +angle_rad rotates clockwise toward right.
		var base_a := -PI * 0.5 + angle_rad
		var segs := 14
		var pts := PackedVector2Array()
		pts.resize(segs + 1)
		for i in segs + 1:
			var a := lerpf(base_a - HALF_SPAN, base_a + HALF_SPAN, float(i) / float(segs))
			pts[i] = c + Vector2(cos(a), sin(a)) * ARC_R
		draw_polyline(pts, Color(0.0, 0.0, 0.0, alpha * 0.45), 7.5, true)
		draw_polyline(pts, Color(0.98, 0.16, 0.14, alpha * 0.88), 4.2, true)


class TrooperTacticalStrip extends Control:
	## Ultra-minimal text-free, box-free Battlefront II Trooper dodge pips & circular ability rings below HP bar.
	var roll_charges: int = 2
	var roll_max_charges: int = 2
	var roll_recharge_ratio: float = 1.0
	var grenade_ready_ratio: float = 1.0
	var scan_ready_ratio: float = 1.0

	func _draw_ring(center: Vector2, radius: float, progress: float, ready_col: Color, charging_col: Color) -> void:
		var segs := 20
		var bg_pts := PackedVector2Array()
		bg_pts.resize(segs + 1)
		for i in segs + 1:
			var a := -PI * 0.5 + TAU * float(i) / float(segs)
			bg_pts[i] = center + Vector2(cos(a), sin(a)) * radius
		draw_polyline(bg_pts, Color(0.02, 0.04, 0.08, 0.58), 3.4, true)
		draw_polyline(bg_pts, Color(0.28, 0.36, 0.48, 0.34), 1.8, true)
		var p := clampf(progress, 0.0, 1.0)
		if p > 0.01:
			var f_segs := maxi(3, int(ceilf(float(segs) * p)))
			var fg_pts := PackedVector2Array()
			fg_pts.resize(f_segs + 1)
			for i in f_segs + 1:
				var a2 := -PI * 0.5 + TAU * p * (float(i) / float(f_segs))
				fg_pts[i] = center + Vector2(cos(a2), sin(a2)) * radius
			var col := ready_col if p >= 0.995 else charging_col
			draw_polyline(fg_pts, col, 2.2, true)

	func _draw() -> void:
		# 2 sleek horizontal Dodge Roll charge bars (zero text, zero card)
		var pip_w := 24.0
		var pip_h := 5.0
		var pip_gap := 6.0
		var y_pip := 7.0
		for i in maxi(1, roll_max_charges):
			var x := float(i) * (pip_w + pip_gap)
			var rect := Rect2(Vector2(x, y_pip), Vector2(pip_w, pip_h))
			draw_rect(rect, Color(0.02, 0.04, 0.08, 0.56))
			if i < roll_charges:
				draw_rect(rect, Color(0.76, 0.92, 1.0, 0.92))
			elif i == roll_charges and roll_recharge_ratio > 0.01:
				draw_rect(Rect2(Vector2(x, y_pip), Vector2(pip_w * clampf(roll_recharge_ratio, 0.0, 1.0), pip_h)), Color(0.32, 0.68, 0.98, 0.58))

		# Thermal Detonator pure-graphic radial pip (crimson orb + ring, zero text)
		var gx := float(maxi(1, roll_max_charges)) * (pip_w + pip_gap) + 18.0
		var cy := 9.5
		_draw_ring(Vector2(gx, cy), 7.5, grenade_ready_ratio, Color(1.0, 0.42, 0.20, 0.96), Color(0.88, 0.34, 0.16, 0.52))
		var g_ready := grenade_ready_ratio >= 0.995
		draw_circle(Vector2(gx, cy), 3.2 if g_ready else 2.2, Color(1.0, 0.24, 0.14, 0.96) if g_ready else Color(0.65, 0.24, 0.18, 0.45))

		# Tactical Scan Pulse pure-graphic radial pip (cyan sonar orb + ring, zero text)
		var sx := gx + 24.0
		_draw_ring(Vector2(sx, cy), 7.5, scan_ready_ratio, Color(0.24, 0.88, 1.0, 0.96), Color(0.18, 0.62, 0.88, 0.52))
		var s_ready := scan_ready_ratio >= 0.995
		draw_circle(Vector2(sx, cy), 2.8 if s_ready else 1.8, Color(0.36, 0.94, 1.0, 0.96) if s_ready else Color(0.22, 0.58, 0.72, 0.45))


var _player: Node3D = null
var _player_team: String = "jedi"
var _respawn_total: float = 0.0
var _respawn_remaining: float = 0.0
var _respawn_prefix: String = ""
var _reticle_spread: float = 11.0
var _last_hp_state: int = -1
var _last_force_low: int = -1
var _last_reticle_vis: int = -1
var _last_reticle_aim: int = -1

var _root: Control
var _top_status_box: HBoxContainer
var _jedi_pips: Array[Panel] = []
var _jedi_pip_styles: Array[StyleBoxFlat] = []
var _jedi_reserve_row: HBoxContainer
var _jedi_reserve_pips: Array[Panel] = []
var _jedi_reserve_styles: Array[StyleBoxFlat] = []
var _trooper_progress_bar: ProgressBar

var _vital_box: VBoxContainer
var _hp_bar: ProgressBar
var _hp_regen_cap_bar: ProgressBar
var _hp_fill_style: StyleBoxFlat

var _jedi_bars_box: VBoxContainer
var _force_bar: ProgressBar
var _force_fill_style: StyleBoxFlat
var _push_charge_bar: ProgressBar
var _trooper_tactical_strip: TrooperTacticalStrip

var _reticle: TrooperReticle
var _damage_arc: DamageArcOverlay
var _jedi_radar: TrooperJediRadar
var _radar_poll_accum: float = 0.0
var _radar_targets: Vector3 = Vector3.ZERO

const RADAR_MAX_RANGE := 48.0
const RADAR_STEALTH_DETECT_RANGE := 12.0
const RADAR_CENTER_HALF_ANGLE_DEG := 32.0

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
var _knightfall_row: HBoxContainer = null
var _knightfall_pips: Array[Panel] = []
var _knightfall_pip_styles: Array[StyleBoxFlat] = []
var _knightfall_prog_bar: ProgressBar = null
var _cinema_fx_rect: ColorRect = null
var _cinema_fx_mat: ShaderMaterial = null
var _cinema_fx_strength: float = 0.0
var _cinema_fx_peak: float = 0.0
var _cinema_fx_elapsed: float = 0.0
var _cinema_fx_duration: float = 0.34
var _cinema_fx_tint: Color = Color(0.30, 0.74, 1.0, 1.0)
var _cinema_fx_pulse_count: int = 0


func _ready() -> void:
	layer = 5
	_build_hud()

	if not MatchManager.state_updated.is_connected(_on_match_state_updated):
		MatchManager.state_updated.connect(_on_match_state_updated)
	if MatchManager.has_signal("knightfall_updated") and not MatchManager.knightfall_updated.is_connected(_on_knightfall_updated):
		MatchManager.knightfall_updated.connect(_on_knightfall_updated)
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
	if MatchManager.has_signal("knightfall_updated") and MatchManager.knightfall_updated.is_connected(_on_knightfall_updated):
		MatchManager.knightfall_updated.disconnect(_on_knightfall_updated)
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
	if is_instance_valid(_player):
		if _player.has_signal("health_changed") and _player.is_connected("health_changed", _on_player_health_changed):
			_player.disconnect("health_changed", _on_player_health_changed)
		if _player.has_signal("hit_confirmed") and _player.is_connected("hit_confirmed", _on_player_hit_confirmed):
			_player.disconnect("hit_confirmed", _on_player_hit_confirmed)
		if _player.has_signal("damage_taken_from") and _player.is_connected("damage_taken_from", _on_player_damage_taken):
			_player.disconnect("damage_taken_from", _on_player_damage_taken)


func _on_player_hit_confirmed(is_headshot: bool, is_kill: bool) -> void:
	if is_instance_valid(_reticle):
		_reticle.trigger_hitmarker(is_headshot, is_kill)


func _on_player_damage_taken(source_pos: Vector3, amount: float) -> void:
	if not is_instance_valid(_damage_arc) or not is_instance_valid(_player):
		return
	var ppos := _player.global_position
	var flat := Vector3(source_pos.x - ppos.x, 0.0, source_pos.z - ppos.z)
	var rel_rad := 0.0
	if flat.length_squared() > 0.01:
		var fwd_xz := Vector3.ZERO
		var rig := _player.get_node_or_null("CameraRig")
		if rig != null and rig.has_method("get_flat_forward"):
			fwd_xz = rig.call("get_flat_forward") as Vector3
		if fwd_xz.length_squared() < 0.001:
			fwd_xz = Vector3(-_player.global_basis.z.x, 0.0, -_player.global_basis.z.z)
		fwd_xz = fwd_xz.normalized() if fwd_xz.length_squared() > 0.0001 else Vector3.FORWARD
		var right_xz := Vector3(-fwd_xz.z, 0.0, fwd_xz.x)
		var d := flat.normalized()
		rel_rad = atan2(right_xz.dot(d), fwd_xz.dot(d))
	_damage_arc.trigger(rel_rad, clampf(0.55 + amount / 45.0, 0.55, 1.0))
	if amount >= 26.0:
		trigger_combat_fx_pulse(clampf(0.38 + amount / 110.0, 0.38, 0.85), Color(1.0, 0.24, 0.16, 1.0), 0.34)


func _on_player_health_changed(current: float, maximum: float) -> void:
	var max_hp := maxf(1.0, maximum)
	_hp_bar.max_value = max_hp
	var hp_state := 0 if (current / max_hp) <= 0.30 else 1
	if hp_state != _last_hp_state:
		_last_hp_state = hp_state
		_hp_fill_style.bg_color = COL_HP_LOW if hp_state == 0 else COL_HP_GREEN


func _process(delta: float) -> void:
	_update_player_vitals(delta)
	_update_trooper_jedi_radar(delta)
	_update_respawn_countdown(delta)
	_update_cinema_combat_fx(delta)


# ------------------------------------------------------------------------------
# Public API (Called by TempleLevel)
# ------------------------------------------------------------------------------

func bind_player(player_node: Node3D, team_name: String) -> void:
	_disconnect_player_signals()
	_player = player_node
	_player_team = team_name
	_last_hp_state = -1
	_last_force_low = -1
	_last_reticle_vis = -1
	_last_reticle_aim = -1
	if is_instance_valid(_player) and _player.has_signal("health_changed"):
		_player.connect("health_changed", _on_player_health_changed)
	if is_instance_valid(_player) and _player.has_signal("hit_confirmed"):
		_player.connect("hit_confirmed", _on_player_hit_confirmed)
	if is_instance_valid(_player) and _player.has_signal("damage_taken_from"):
		_player.connect("damage_taken_from", _on_player_damage_taken)
	var is_jedi := team_name == "jedi"
	var exploring := GameConfig.is_explore_mode()
	var sandbox := GameConfig.is_sandbox_mode()
	var debug_mode := GameConfig.is_debug_mode()

	if is_instance_valid(_top_status_box):
		_top_status_box.visible = not sandbox
	_vital_box.visible = not exploring
	_jedi_bars_box.visible = is_jedi and not exploring
	if is_instance_valid(_trooper_tactical_strip):
		_trooper_tactical_strip.visible = (not is_jedi) and (not exploring)
	if is_instance_valid(_push_charge_bar):
		_push_charge_bar.visible = false
	_reticle.visible = (not is_jedi) and (MatchManager.match_active or sandbox) and not get_tree().paused
	if is_instance_valid(_damage_arc):
		_damage_arc.alpha = 0.0
		_damage_arc.queue_redraw()
	if is_instance_valid(_jedi_radar):
		_jedi_radar.visible = (MatchManager.match_active or debug_mode) and (not exploring) and not get_tree().paused
		_jedi_radar.left_intensity = 0.0
		_jedi_radar.center_intensity = 0.0
		_jedi_radar.right_intensity = 0.0
		_radar_targets = Vector3.ZERO
		_jedi_radar.queue_redraw()
	hide_respawn_countdown()


func get_jedi_radar_state() -> Dictionary:
	if not is_instance_valid(_jedi_radar):
		return {"visible": false, "left": 0.0, "center": 0.0, "right": 0.0}
	return {
		"visible": _jedi_radar.visible,
		"left": _jedi_radar.left_intensity,
		"center": _jedi_radar.center_intensity,
		"right": _jedi_radar.right_intensity,
	}


func get_hitmarker_state() -> Dictionary:
	if not is_instance_valid(_reticle):
		return {"active": false, "headshot": false, "kill": false, "bloom_px": 0.0}
	return {
		"active": _reticle.hitmarker_t > 0.001,
		"headshot": _reticle.hitmarker_headshot,
		"kill": _reticle.hitmarker_kill,
		"bloom_px": _reticle.bloom_px,
	}


func get_tactical_hud_state() -> Dictionary:
	if not is_instance_valid(_trooper_tactical_strip):
		return {"visible": false, "roll_charges": 0, "grenade_ready": 0.0, "scan_ready": 0.0}
	return {
		"visible": _trooper_tactical_strip.visible,
		"roll_charges": _trooper_tactical_strip.roll_charges,
		"grenade_ready": _trooper_tactical_strip.grenade_ready_ratio,
		"scan_ready": _trooper_tactical_strip.scan_ready_ratio,
	}


## Triggers a pure-graphic subtle cinema combat post-FX pulse (zero text, zero boxes — v1.30.0 G4).
func trigger_combat_fx_pulse(strength: float = 0.60, tint: Color = Color(0.32, 0.74, 1.0, 1.0), duration: float = 0.34) -> void:
	var s := clampf(strength, 0.0, 1.0)
	if s <= 0.01:
		return
	_cinema_fx_pulse_count += 1
	_cinema_fx_peak = maxf(_cinema_fx_strength, s)
	_cinema_fx_strength = _cinema_fx_peak
	_cinema_fx_tint = tint
	_cinema_fx_duration = clampf(duration, 0.14, 0.85)
	_cinema_fx_elapsed = 0.0
	if _cinema_fx_mat != null:
		_cinema_fx_mat.set_shader_parameter("pulse_tint", _cinema_fx_tint)
		_cinema_fx_mat.set_shader_parameter("pulse_strength", _cinema_fx_strength)
		_cinema_fx_mat.set_shader_parameter("shock_radius", 0.18)
	if is_instance_valid(_cinema_fx_rect) and not XRManager.is_vr_active():
		_cinema_fx_rect.visible = true


static func trigger_global_combat_fx(tree: SceneTree, strength: float = 0.55, tint: Color = Color(0.32, 0.74, 1.0, 1.0), duration: float = 0.34) -> void:
	if tree == null:
		return
	var lvl := tree.get_first_node_in_group("temple_level")
	if lvl == null:
		return
	var hud := lvl.get_node_or_null("HUD")
	if hud != null and hud.has_method("trigger_combat_fx_pulse"):
		hud.call("trigger_combat_fx_pulse", strength, tint, duration)


func _build_cinema_combat_fx() -> void:
	_cinema_fx_rect = ColorRect.new()
	_cinema_fx_rect.name = "CinemaCombatFxOverlay"
	_cinema_fx_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_cinema_fx_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_cinema_fx_rect.color = Color(0.0, 0.0, 0.0, 0.0)
	_cinema_fx_rect.visible = false
	if DisplayServer.get_name() != "headless" and ResourceLoader.exists(CINEMA_FX_SHADER_PATH):
		var sh := load(CINEMA_FX_SHADER_PATH) as Shader
		if sh != null:
			_cinema_fx_mat = ShaderMaterial.new()
			_cinema_fx_mat.shader = sh
			_cinema_fx_mat.set_shader_parameter("pulse_strength", 0.0)
			_cinema_fx_mat.set_shader_parameter("shock_radius", 0.25)
			_cinema_fx_mat.set_shader_parameter("pulse_tint", _cinema_fx_tint)
			_cinema_fx_rect.material = _cinema_fx_mat
	_root.add_child(_cinema_fx_rect)


func _update_cinema_combat_fx(delta: float) -> void:
	if _cinema_fx_strength <= 0.001:
		if is_instance_valid(_cinema_fx_rect) and _cinema_fx_rect.visible:
			_cinema_fx_rect.visible = false
		return
	_cinema_fx_elapsed += delta
	var u := clampf(_cinema_fx_elapsed / maxf(_cinema_fx_duration, 0.10), 0.0, 1.0)
	_cinema_fx_strength = _cinema_fx_peak * (1.0 - u) * (1.0 - u)
	if _cinema_fx_mat != null:
		_cinema_fx_mat.set_shader_parameter("pulse_strength", _cinema_fx_strength)
		_cinema_fx_mat.set_shader_parameter("shock_radius", lerpf(0.18, 1.05, u))
	if u >= 1.0 or XRManager.is_vr_active():
		_cinema_fx_strength = 0.0
		if _cinema_fx_mat != null:
			_cinema_fx_mat.set_shader_parameter("pulse_strength", 0.0)
		if is_instance_valid(_cinema_fx_rect):
			_cinema_fx_rect.visible = false


func get_cinema_fx_state() -> Dictionary:
	return {
		"mounted": is_instance_valid(_cinema_fx_rect),
		"active": _cinema_fx_strength > 0.001,
		"strength": _cinema_fx_strength,
		"pulse_count": _cinema_fx_pulse_count,
	}


func get_damage_arc_state() -> Dictionary:
	if not is_instance_valid(_damage_arc):
		return {"alpha": 0.0, "angle_rad": 0.0}
	return {"alpha": _damage_arc.alpha, "angle_rad": _damage_arc.angle_rad}


func force_refresh_jedi_radar() -> void:
	_radar_poll_accum = 1.0
	_update_trooper_jedi_radar(0.5)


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
# HUD Construction (Zero In-Game Text, Zero Boxes)
# ------------------------------------------------------------------------------

func _build_hud() -> void:
	_root = get_node_or_null("HudRoot") as Control
	if _root == null:
		_root = Control.new()
		_root.name = "HudRoot"
		_root.set_anchors_preset(Control.PRESET_FULL_RECT)
		_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
		add_child(_root)

	_build_cinema_combat_fx()
	_build_top_status_indicators()
	_build_bottom_left_vitals()
	_build_trooper_reticle()
	_build_trooper_jedi_radar()
	_build_respawn_overlay()
	_build_match_end_overlay()


func _build_top_status_indicators() -> void:
	# Floating text-free, box-free match status: 4 gold Jedi pips + sleek 501st blue progress bar.
	_top_status_box = HBoxContainer.new()
	_top_status_box.name = "TopMatchIndicators"
	_top_status_box.set_anchors_preset(Control.PRESET_TOP_WIDE)
	_top_status_box.offset_top = 20.0
	_top_status_box.offset_bottom = 36.0
	_top_status_box.alignment = BoxContainer.ALIGNMENT_CENTER
	_top_status_box.add_theme_constant_override("separation", 14)
	_top_status_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_top_status_box.visible = not GameConfig.is_sandbox_mode()
	_root.add_child(_top_status_box)

	var pips_row := HBoxContainer.new()
	pips_row.add_theme_constant_override("separation", 6)
	pips_row.alignment = BoxContainer.ALIGNMENT_CENTER
	pips_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_top_status_box.add_child(pips_row)

	_jedi_pips.clear()
	_jedi_pip_styles.clear()
	for i in GameConfig.TOTAL_JEDI_SLOTS:
		var pip := Panel.new()
		pip.name = "JediPip_%d" % i
		pip.custom_minimum_size = Vector2(10, 10)
		pip.size_flags_vertical = Control.SIZE_SHRINK_CENTER
		pip.mouse_filter = Control.MOUSE_FILTER_IGNORE
		var ps := _make_pip_style(COL_GOLD)
		pip.add_theme_stylebox_override("panel", ps)
		pips_row.add_child(pip)
		_jedi_pips.append(pip)
		_jedi_pip_styles.append(ps)

	# Subtle 6x6 Anti-Snowball Jedi Reinforcement reserve dots (pure graphic, zero text/box)
	_jedi_reserve_row = HBoxContainer.new()
	_jedi_reserve_row.name = "JediReservePips"
	_jedi_reserve_row.add_theme_constant_override("separation", 4)
	_jedi_reserve_row.alignment = BoxContainer.ALIGNMENT_CENTER
	_jedi_reserve_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_top_status_box.add_child(_jedi_reserve_row)
	_jedi_reserve_pips.clear()
	_jedi_reserve_styles.clear()
	for r_i in MatchManager.DEFAULT_JEDI_REINFORCEMENTS:
		var rpip := Panel.new()
		rpip.name = "JediReservePip_%d" % r_i
		rpip.custom_minimum_size = Vector2(6, 6)
		rpip.size_flags_vertical = Control.SIZE_SHRINK_CENTER
		rpip.mouse_filter = Control.MOUSE_FILTER_IGNORE
		var rps := _make_pip_style(Color(0.95, 0.85, 0.52, 0.72))
		rps.corner_radius_top_left = 3
		rps.corner_radius_top_right = 3
		rps.corner_radius_bottom_left = 3
		rps.corner_radius_bottom_right = 3
		rpip.add_theme_stylebox_override("panel", rps)
		_jedi_reserve_row.add_child(rpip)
		_jedi_reserve_pips.append(rpip)
		_jedi_reserve_styles.append(rps)

	_trooper_progress_bar = ProgressBar.new()
	_trooper_progress_bar.name = "TrooperGoalBar"
	_trooper_progress_bar.custom_minimum_size = Vector2(132, 6)
	_trooper_progress_bar.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_trooper_progress_bar.show_percentage = false
	_trooper_progress_bar.min_value = 0.0
	_trooper_progress_bar.max_value = float(maxi(1, GameConfig.trooper_kill_target))
	_trooper_progress_bar.value = 0.0
	_trooper_progress_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_trooper_progress_bar.add_theme_stylebox_override("background", _make_bar_bg(3))
	_trooper_progress_bar.add_theme_stylebox_override("fill", _make_bar_fill(COL_BLUE_501, 3))
	_top_status_box.add_child(_trooper_progress_bar)

	# Operation Knightfall 3-sector pure-graphic progress strip (zero text, zero boxes)
	_knightfall_row = HBoxContainer.new()
	_knightfall_row.name = "KnightfallSectorStrip"
	_knightfall_row.add_theme_constant_override("separation", 6)
	_knightfall_row.alignment = BoxContainer.ALIGNMENT_CENTER
	_knightfall_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_knightfall_row.visible = false
	_top_status_box.add_child(_knightfall_row)
	_knightfall_pips.clear()
	_knightfall_pip_styles.clear()
	for s_i in 3:
		var sp := Panel.new()
		sp.name = "KnightfallPip_%d" % s_i
		sp.custom_minimum_size = Vector2(12, 8)
		sp.size_flags_vertical = Control.SIZE_SHRINK_CENTER
		sp.mouse_filter = Control.MOUSE_FILTER_IGNORE
		var sps := _make_pip_style(COL_GOLD)
		sp.add_theme_stylebox_override("panel", sps)
		_knightfall_row.add_child(sp)
		_knightfall_pips.append(sp)
		_knightfall_pip_styles.append(sps)
	_knightfall_prog_bar = ProgressBar.new()
	_knightfall_prog_bar.name = "KnightfallCaptureBar"
	_knightfall_prog_bar.custom_minimum_size = Vector2(88, 6)
	_knightfall_prog_bar.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_knightfall_prog_bar.show_percentage = false
	_knightfall_prog_bar.min_value = 0.0
	_knightfall_prog_bar.max_value = 1.0
	_knightfall_prog_bar.value = 0.0
	_knightfall_prog_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_knightfall_prog_bar.add_theme_stylebox_override("background", _make_bar_bg(3))
	_knightfall_prog_bar.add_theme_stylebox_override("fill", _make_bar_fill(COL_CYAN, 3))
	_knightfall_row.add_child(_knightfall_prog_bar)


func _build_bottom_left_vitals() -> void:
	# Pure floating bars — NO box, NO border card, NO labels, NO numbers.
	_vital_box = VBoxContainer.new()
	_vital_box.name = "VitalsBars"
	_vital_box.set_anchors_preset(Control.PRESET_BOTTOM_LEFT)
	_vital_box.offset_left = 30.0
	_vital_box.offset_top = -98.0
	_vital_box.offset_right = 274.0
	_vital_box.offset_bottom = -26.0
	_vital_box.alignment = BoxContainer.ALIGNMENT_END
	_vital_box.add_theme_constant_override("separation", 8)
	_vital_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(_vital_box)

	# Sleek GREEN Health bar with Battlefront II recoverable-regen-cap preview underneath (zero text, zero box)
	var hp_overlay := Control.new()
	hp_overlay.name = "HealthBarOverlay"
	hp_overlay.custom_minimum_size = Vector2(236, 10)
	hp_overlay.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	hp_overlay.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_vital_box.add_child(hp_overlay)

	_hp_regen_cap_bar = ProgressBar.new()
	_hp_regen_cap_bar.name = "HealthRegenCapBar"
	_hp_regen_cap_bar.set_anchors_preset(Control.PRESET_FULL_RECT)
	_hp_regen_cap_bar.show_percentage = false
	_hp_regen_cap_bar.min_value = 0.0
	_hp_regen_cap_bar.max_value = 100.0
	_hp_regen_cap_bar.value = 100.0
	_hp_regen_cap_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_hp_regen_cap_bar.add_theme_stylebox_override("background", _make_bar_bg(4))
	_hp_regen_cap_bar.add_theme_stylebox_override("fill", _make_bar_fill(Color(0.56, 0.96, 0.68, 0.32), 4))
	hp_overlay.add_child(_hp_regen_cap_bar)

	_hp_bar = ProgressBar.new()
	_hp_bar.name = "HealthBar"
	_hp_bar.set_anchors_preset(Control.PRESET_FULL_RECT)
	_hp_bar.show_percentage = false
	_hp_bar.min_value = 0.0
	_hp_bar.max_value = 100.0
	_hp_bar.value = 100.0
	_hp_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_hp_fill_style = _make_bar_fill(COL_HP_GREEN, 4)
	_hp_bar.add_theme_stylebox_override("background", StyleBoxEmpty.new())
	_hp_bar.add_theme_stylebox_override("fill", _hp_fill_style)
	hp_overlay.add_child(_hp_bar)

	# Sleek BLUE Force bar + active-only Push Charge sliver (Jedi only)
	_jedi_bars_box = VBoxContainer.new()
	_jedi_bars_box.name = "JediForceBars"
	_jedi_bars_box.add_theme_constant_override("separation", 5)
	_jedi_bars_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_vital_box.add_child(_jedi_bars_box)

	_force_bar = ProgressBar.new()
	_force_bar.name = "ForceBar"
	_force_bar.custom_minimum_size = Vector2(204, 8)
	_force_bar.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_force_bar.show_percentage = false
	_force_bar.min_value = 0.0
	_force_bar.max_value = 100.0
	_force_bar.value = 100.0
	_force_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_force_fill_style = _make_bar_fill(COL_FORCE_BLUE, 4)
	_force_bar.add_theme_stylebox_override("background", _make_bar_bg(4))
	_force_bar.add_theme_stylebox_override("fill", _force_fill_style)
	_jedi_bars_box.add_child(_force_bar)

	_push_charge_bar = ProgressBar.new()
	_push_charge_bar.name = "PushChargeBar"
	_push_charge_bar.custom_minimum_size = Vector2(168, 4)
	_push_charge_bar.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_push_charge_bar.show_percentage = false
	_push_charge_bar.min_value = 0.0
	_push_charge_bar.max_value = 100.0
	_push_charge_bar.value = 0.0
	_push_charge_bar.visible = false
	_push_charge_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_push_charge_bar.add_theme_stylebox_override("background", _make_bar_bg(2))
	_push_charge_bar.add_theme_stylebox_override("fill", _make_bar_fill(Color(0.75, 0.94, 1.0, 0.98), 2))
	_jedi_bars_box.add_child(_push_charge_bar)

	# Pure-graphic Battlefront II Trooper tactical strip (2 dodge pips + grenade & scan rings, ZERO text/boxes)
	_trooper_tactical_strip = TrooperTacticalStrip.new()
	_trooper_tactical_strip.name = "TrooperTacticalStrip"
	_trooper_tactical_strip.custom_minimum_size = Vector2(236, 20)
	_trooper_tactical_strip.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_trooper_tactical_strip.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_trooper_tactical_strip.visible = false
	_vital_box.add_child(_trooper_tactical_strip)


func _build_trooper_reticle() -> void:
	_reticle = TrooperReticle.new()
	_reticle.name = "TrooperReticle"
	_reticle.visible = false
	_reticle.set_anchors_preset(Control.PRESET_CENTER)
	_reticle.offset_left = -72.0
	_reticle.offset_top = -72.0
	_reticle.offset_right = 72.0
	_reticle.offset_bottom = 72.0
	_reticle.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(_reticle)

	_damage_arc = DamageArcOverlay.new()
	_damage_arc.name = "DamageArcOverlay"
	_damage_arc.set_anchors_preset(Control.PRESET_CENTER)
	_damage_arc.offset_left = -90.0
	_damage_arc.offset_top = -90.0
	_damage_arc.offset_right = 90.0
	_damage_arc.offset_bottom = 90.0
	_damage_arc.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(_damage_arc)


func _build_trooper_jedi_radar() -> void:
	_jedi_radar = TrooperJediRadar.new()
	_jedi_radar.name = "TrooperJediRadar"
	_jedi_radar.visible = false
	_jedi_radar.set_anchors_preset(Control.PRESET_CENTER_BOTTOM)
	_jedi_radar.offset_left = -132.0
	_jedi_radar.offset_top = -72.0
	_jedi_radar.offset_right = 132.0
	_jedi_radar.offset_bottom = -10.0
	_jedi_radar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(_jedi_radar)


func _build_respawn_overlay() -> void:
	_respawn_panel = PanelContainer.new()
	_respawn_panel.name = "RespawnOverlay"
	_respawn_panel.visible = false
	_respawn_panel.set_anchors_preset(Control.PRESET_CENTER)
	_respawn_panel.offset_left = -160.0
	_respawn_panel.offset_top = 56.0
	_respawn_panel.offset_right = 160.0
	_respawn_panel.offset_bottom = 84.0
	_respawn_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_respawn_panel.add_theme_stylebox_override("panel", StyleBoxEmpty.new())
	_root.add_child(_respawn_panel)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 6)
	vbox.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_respawn_panel.add_child(vbox)

	_lbl_respawn = Label.new()
	_lbl_respawn.visible = false
	vbox.add_child(_lbl_respawn)

	_respawn_bar = ProgressBar.new()
	_respawn_bar.custom_minimum_size = Vector2(260, 6)
	_respawn_bar.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	_respawn_bar.show_percentage = false
	_respawn_bar.min_value = 0.0
	_respawn_bar.max_value = 100.0
	_respawn_bar.value = 100.0
	_respawn_bar.add_theme_stylebox_override("background", _make_bar_bg(3))
	_respawn_bar.add_theme_stylebox_override("fill", _make_bar_fill(COL_BLUE_501, 3))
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

func _update_player_vitals(delta: float) -> void:
	if not is_instance_valid(_player):
		return

	# Health bar (GREEN, turning crimson only when critical <= 30%) + Battlefront II recoverable regen ceiling preview
	var hp := _read_float(_player, ["health", "current_health", "hp"], 100.0)
	var max_hp := maxf(1.0, _read_float(_player, ["max_health", "max_hp"], 100.0))
	var regen_cap := hp
	if _player_team == "jedi" and _player.has_method("get_hp_regen_cap"):
		regen_cap = clampf(float(_player.call("get_hp_regen_cap")), hp, max_hp)
	var hp_ratio := clampf(hp / max_hp, 0.0, 1.0)
	_hp_bar.max_value = max_hp
	_hp_bar.value = lerpf(_hp_bar.value, hp, clampf(delta * 14.0, 0.0, 1.0))
	if is_instance_valid(_hp_regen_cap_bar):
		_hp_regen_cap_bar.max_value = max_hp
		_hp_regen_cap_bar.value = lerpf(_hp_regen_cap_bar.value, regen_cap, clampf(delta * 10.0, 0.0, 1.0))
	var hp_state := 0 if hp_ratio <= 0.30 else 1
	if hp_state != _last_hp_state:
		_last_hp_state = hp_state
		_hp_fill_style.bg_color = COL_HP_LOW if hp_state == 0 else COL_HP_GREEN

	if is_instance_valid(_damage_arc) and _damage_arc.alpha > 0.001:
		_damage_arc.alpha = maxf(0.0, _damage_arc.alpha - delta * 1.45)
		_damage_arc.queue_redraw()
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
		var base_force_col := COL_FORCE_LOW if force_pct < 0.20 else COL_FORCE_BLUE
		if refill_flash > 0.01:
			var flash_col := COL_CYAN.lerp(Color.WHITE, 0.45)
			_force_fill_style.bg_color = base_force_col.lerp(flash_col, refill_flash)
		else:
			var fl_state := 1 if force_pct < 0.20 else 0
			if fl_state != _last_force_low:
				_last_force_low = fl_state
				_force_fill_style.bg_color = base_force_col
		_push_charge_bar.value = lerpf(_push_charge_bar.value, push_pct * 100.0, clampf(delta * 18.0, 0.0, 1.0))
		var show_push := push_pct > 0.02 or _push_charge_bar.value > 2.0
		if _push_charge_bar.visible != show_push:
			_push_charge_bar.visible = show_push
	else:
		if is_instance_valid(_trooper_tactical_strip) and _trooper_tactical_strip.visible and _player.has_method("get_tactical_state"):
			var ts_strip: Dictionary = _player.call("get_tactical_state")
			var rc := int(ts_strip.get("roll_charges", 2))
			var rmax := int(ts_strip.get("roll_max_charges", 2))
			var rrr := float(ts_strip.get("roll_recharge_ratio", 1.0))
			var gr := float(ts_strip.get("grenade_ready_ratio", 1.0))
			var sr := float(ts_strip.get("scan_ready_ratio", 1.0))
			if (
				_trooper_tactical_strip.roll_charges != rc
				or _trooper_tactical_strip.roll_max_charges != rmax
				or absf(_trooper_tactical_strip.roll_recharge_ratio - rrr) > 0.01
				or absf(_trooper_tactical_strip.grenade_ready_ratio - gr) > 0.01
				or absf(_trooper_tactical_strip.scan_ready_ratio - sr) > 0.01
			):
				_trooper_tactical_strip.roll_charges = rc
				_trooper_tactical_strip.roll_max_charges = rmax
				_trooper_tactical_strip.roll_recharge_ratio = rrr
				_trooper_tactical_strip.grenade_ready_ratio = gr
				_trooper_tactical_strip.scan_ready_ratio = sr
				_trooper_tactical_strip.queue_redraw()
		var is_crouch := _read_bool(_player, ["is_crouching", "crouching", "is_crouched"], false)
		var is_aiming := _read_bool(_player, ["is_aiming", "aiming"], false) or (not GameConfig.gameplay_input_blocked and Input.is_action_pressed("trooper_aim"))
		var show_reticle := (MatchManager.match_active or GameConfig.is_sandbox_mode()) and not _respawn_panel.visible and not get_tree().paused and not GameConfig.gameplay_input_blocked
		var rv_i := 1 if show_reticle else 0
		if rv_i != _last_reticle_vis:
			_last_reticle_vis = rv_i
			_reticle.visible = show_reticle
		if show_reticle:
			var pistol_active := _player.has_method("is_using_pistol") and bool(_player.call("is_using_pistol"))
			var target_spread := (3.6 if is_aiming else (6.5 if is_crouch else 9.0)) if pistol_active else (4.5 if is_aiming else (8.0 if is_crouch else 11.5))
			var prev_spread := _reticle_spread
			_reticle_spread = lerpf(_reticle_spread, target_spread, clampf(delta * 16.0, 0.0, 1.0))
			var aim_i := 1 if is_aiming else 0
			var heat_changed := false
			if _reticle.hitmarker_t > 0.0:
				_reticle.hitmarker_t = maxf(0.0, _reticle.hitmarker_t - delta)
				heat_changed = true
			if _player.has_method("get_tactical_state"):
				var ts: Dictionary = _player.call("get_tactical_state")
				var b_px := float(ts.get("bloom_px", 0.0))
				if absf(_reticle.bloom_px - b_px) > 0.05:
					_reticle.bloom_px = b_px
					heat_changed = true
			if _player.has_method("get_weapon_heat_state"):
				var hs: Dictionary = _player.call("get_weapon_heat_state")
				var h_val := float(hs.get("heat", 0.0))
				var h_ov := bool(hs.get("overheated", false))
				var h_prog := float(hs.get("overheat_progress", 0.0))
				var h_man := bool(hs.get("manual_flushing", false))
				var h_fail := bool(hs.get("cool_failed", false))
				var h_ff := float(hs.get("cool_fail_flash", 0.0))
				var h_sf := float(hs.get("cool_success_flash", 0.0))
				var h_sup := float(hs.get("super_cool_ratio", 0.0))
				if (
					absf(_reticle.weapon_heat - h_val) > 0.002
					or _reticle.weapon_overheated != h_ov
					or absf(_reticle.overheat_progress - h_prog) > 0.002
					or _reticle.manual_flushing != h_man
					or _reticle.cool_failed != h_fail
					or absf(_reticle.cool_fail_flash - h_ff) > 0.005
					or absf(_reticle.cool_success_flash - h_sf) > 0.005
					or absf(_reticle.super_cool_ratio - h_sup) > 0.002
				):
					_reticle.weapon_heat = h_val
					_reticle.weapon_overheated = h_ov
					_reticle.overheat_progress = h_prog
					_reticle.manual_flushing = h_man
					_reticle.cool_failed = h_fail
					_reticle.cool_fail_flash = h_ff
					_reticle.cool_success_flash = h_sf
					_reticle.super_cool_ratio = h_sup
					_reticle.blue_min = float(hs.get("blue_min", 0.44))
					_reticle.blue_max = float(hs.get("blue_max", 0.58))
					_reticle.gold_min = float(hs.get("gold_min", 0.18))
					_reticle.gold_max = float(hs.get("gold_max", 0.30))
					heat_changed = true
			if absf(_reticle_spread - prev_spread) > 0.05 or aim_i != _last_reticle_aim or heat_changed:
				_last_reticle_aim = aim_i
				_reticle.spread_px = _reticle_spread
				_reticle.aiming_alpha = 0.96 if is_aiming else 0.72
				_reticle.queue_redraw()


func _update_trooper_jedi_radar(delta: float) -> void:
	if not is_instance_valid(_jedi_radar):
		return
	var show_radar := (
		is_instance_valid(_player)
		and (MatchManager.match_active or GameConfig.is_debug_mode())
		and not GameConfig.is_explore_mode()
		and not _respawn_panel.visible
		and not get_tree().paused
		and not GameConfig.gameplay_input_blocked
	)
	if _jedi_radar.visible != show_radar:
		_jedi_radar.visible = show_radar
	if not show_radar:
		return

	_radar_poll_accum += delta
	if _radar_poll_accum >= 0.08:
		_radar_poll_accum = 0.0
		var ppos := _player.global_position
		var fwd_xz := Vector3.ZERO
		var rig := _player.get_node_or_null("CameraRig")
		if not XRManager.is_vr_active() and rig != null and rig.has_method("get_flat_forward"):
			fwd_xz = rig.call("get_flat_forward") as Vector3
		if fwd_xz.length_squared() < 0.001:
			var cam := get_viewport().get_camera_3d() if get_viewport() != null else null
			if cam != null and is_instance_valid(cam):
				fwd_xz = Vector3(-cam.global_basis.z.x, 0.0, -cam.global_basis.z.z)
		if fwd_xz.length_squared() < 0.001:
			fwd_xz = Vector3(-_player.global_basis.z.x, 0.0, -_player.global_basis.z.z)
		fwd_xz = fwd_xz.normalized() if fwd_xz.length_squared() > 0.0001 else Vector3(0.0, 0.0, -1.0)
		var right_xz := Vector3(-fwd_xz.z, 0.0, fwd_xz.x)

		var tl := 0.0
		var tc := 0.0
		var tr := 0.0
		var is_jedi_player := (_player_team == "jedi")
		var target_group := "trooper" if is_jedi_player else "jedi"
		var level := get_tree().get_first_node_in_group("temple_level")
		for n in get_tree().get_nodes_in_group(target_group):
			var foe := n as Node3D
			if foe == null or not is_instance_valid(foe) or not foe.is_inside_tree() or foe == _player:
				continue
			if "is_dead" in foe and bool(foe.get("is_dead")):
				continue
			var fpos := foe.global_position
			var flat := Vector3(fpos.x - ppos.x, 0.0, fpos.z - ppos.z)
			var dist := flat.length()
			if dist > RADAR_MAX_RANGE:
				continue
			if not is_jedi_player:
				var scan_revealed := VfxManager.has_method("is_actor_scan_revealed") and bool(VfxManager.call("is_actor_scan_revealed", foe))
				# Respect Jedi hiding in dark zones with retracted blades until close proximity (unless revealed by Scan Pulse!).
				var saber_lit := true
				if "lightsaber" in foe:
					var sb: Variant = foe.get("lightsaber")
					if sb != null and is_instance_valid(sb) and "is_ignited" in sb:
						saber_lit = bool(sb.get("is_ignited"))
				if not scan_revealed and not saber_lit and dist > RADAR_STEALTH_DETECT_RANGE and level != null and level.has_method("is_position_in_dark_zone") and bool(level.call("is_position_in_dark_zone", fpos)):
					continue

			var strength := clampf(1.0 - (dist - 4.0) / (RADAR_MAX_RANGE - 4.0), 0.24, 1.0)
			if not is_jedi_player and VfxManager.has_method("is_actor_scan_revealed") and bool(VfxManager.call("is_actor_scan_revealed", foe)):
				strength = maxf(strength, 0.78)
			if is_jedi_player:
				# Boost directional Force-sense warning when a Clone Trooper is aiming/winding up or firing at the Jedi!
				var aiming_threat := ("is_aiming" in foe and bool(foe.get("is_aiming"))) or ("_ai_windup_active" in foe and bool(foe.get("_ai_windup_active")))
				if aiming_threat:
					strength = clampf(strength + 0.22, 0.34, 1.0)
			if dist < 0.05:
				tc = maxf(tc, 1.0)
				continue
			var dir_xz := flat / dist
			var rel_deg := rad_to_deg(atan2(right_xz.dot(dir_xz), fwd_xz.dot(dir_xz)))
			if absf(rel_deg) <= RADAR_CENTER_HALF_ANGLE_DEG:
				tc = maxf(tc, strength)
			elif rel_deg < -RADAR_CENTER_HALF_ANGLE_DEG:
				tl = maxf(tl, strength)
			else:
				tr = maxf(tr, strength)
		_radar_targets = Vector3(tl, tc, tr)

	var k := clampf(delta * 10.0, 0.0, 1.0)
	var prev_l := _jedi_radar.left_intensity
	var prev_c := _jedi_radar.center_intensity
	var prev_r := _jedi_radar.right_intensity
	_jedi_radar.left_intensity = lerpf(prev_l, _radar_targets.x, k)
	_jedi_radar.center_intensity = lerpf(prev_c, _radar_targets.y, k)
	_jedi_radar.right_intensity = lerpf(prev_r, _radar_targets.z, k)
	var any_active := (_jedi_radar.left_intensity > 0.01 or _jedi_radar.center_intensity > 0.01 or _jedi_radar.right_intensity > 0.01)
	if any_active:
		_jedi_radar.pulse_time += delta
	if (
		any_active
		or absf(_jedi_radar.left_intensity - prev_l) > 0.004
		or absf(_jedi_radar.center_intensity - prev_c) > 0.004
		or absf(_jedi_radar.right_intensity - prev_r) > 0.004
	):
		_jedi_radar.queue_redraw()


func _update_respawn_countdown(delta: float) -> void:
	if not _respawn_panel.visible or _respawn_remaining <= 0.0:
		return
	_respawn_remaining = maxf(0.0, _respawn_remaining - delta)
	_update_respawn_label()


func _update_respawn_label() -> void:
	if _respawn_total > 0.0:
		_respawn_bar.value = clampf((_respawn_remaining / _respawn_total) * 100.0, 0.0, 100.0)


# ------------------------------------------------------------------------------
# MatchManager Signal Handlers
# ------------------------------------------------------------------------------

func _on_match_state_updated(jedi_alive: int, _trooper_alive: int, trooper_kills: int, kill_target: int) -> void:
	var sandbox := GameConfig.is_sandbox_mode()
	if is_instance_valid(_top_status_box):
		_top_status_box.visible = not sandbox
	if sandbox:
		return
	var last_stand_tier := MatchManager.get_jedi_last_stand_tier() if MatchManager.has_method("get_jedi_last_stand_tier") else 0
	for i in _jedi_pip_styles.size():
		var alive := i < jedi_alive
		if alive and last_stand_tier > 0:
			_jedi_pip_styles[i].bg_color = Color(1.0, 0.86, 0.36, 1.0) if last_stand_tier >= 2 else Color(0.98, 0.82, 0.42, 1.0)
			_jedi_pip_styles[i].border_color = Color(1.0, 0.42, 0.24, 0.95) if last_stand_tier >= 2 else Color(1.0, 0.94, 0.72, 0.95)
		else:
			_jedi_pip_styles[i].bg_color = COL_GOLD if alive else COL_GOLD_DEAD
			_jedi_pip_styles[i].border_color = Color(1.0, 0.92, 0.65, 0.85) if alive else Color(0.45, 0.48, 0.56, 0.35)
	var jr := int(MatchManager.jedi_reinforcements) if "jedi_reinforcements" in MatchManager else 0
	if is_instance_valid(_jedi_reserve_row):
		_jedi_reserve_row.visible = jr > 0
		for r_i in _jedi_reserve_pips.size():
			_jedi_reserve_pips[r_i].visible = r_i < jr
	if is_instance_valid(_trooper_progress_bar):
		_trooper_progress_bar.max_value = float(maxi(1, kill_target))
		_trooper_progress_bar.value = float(clampi(trooper_kills, 0, maxi(1, kill_target)))
	if MatchManager.has_method("get_knightfall_state"):
		var ks: Dictionary = MatchManager.get_knightfall_state()
		_on_knightfall_updated(int(ks["phase"]), int(ks["sector_count"]), float(ks["progress"]), bool(ks["contested"]), str(ks["sector_name"]))


func _on_knightfall_updated(phase_idx: int, sector_count: int, progress: float, contested: bool, _sector_name: String) -> void:
	if not is_instance_valid(_knightfall_row):
		return
	var show_kf := MatchManager.is_knightfall and not GameConfig.is_sandbox_mode() and sector_count > 0
	_knightfall_row.visible = show_kf
	if not show_kf:
		return
	for i in _knightfall_pip_styles.size():
		if i < phase_idx:
			_knightfall_pip_styles[i].bg_color = COL_BLUE_501
			_knightfall_pip_styles[i].border_color = COL_CYAN
		elif i == phase_idx:
			_knightfall_pip_styles[i].bg_color = Color(1.0, 0.32, 0.20, 1.0) if contested else COL_CYAN
			_knightfall_pip_styles[i].border_color = Color(1.0, 0.95, 0.80, 0.95)
		else:
			_knightfall_pip_styles[i].bg_color = COL_GOLD
			_knightfall_pip_styles[i].border_color = Color(1.0, 0.92, 0.65, 0.85)
	if is_instance_valid(_knightfall_prog_bar):
		_knightfall_prog_bar.value = clampf(progress, 0.0, 1.0)


func get_knightfall_hud_state() -> Dictionary:
	return {
		"visible": is_instance_valid(_knightfall_row) and _knightfall_row.visible,
		"value": _knightfall_prog_bar.value if is_instance_valid(_knightfall_prog_bar) else 0.0,
		"pip_count": _knightfall_pips.size(),
	}


func _on_match_ended(winner: String, reason: String) -> void:
	hide_respawn_countdown()
	_reticle.visible = false
	if is_instance_valid(_jedi_radar):
		_jedi_radar.visible = false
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
	if SceneTransition.is_transitioning():
		return
	GameConfig.clear_gameplay_input_blocks()
	get_tree().paused = false
	NetworkManager.close_session()
	SceneTransition.transition_to_scene(MAIN_MENU_SCENE, "MAIN MENU", "Returning to Coruscant...")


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


func _make_pip_style(col: Color) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = col
	sb.border_color = Color(1.0, 0.92, 0.65, 0.85)
	sb.border_width_left = 1
	sb.border_width_top = 1
	sb.border_width_right = 1
	sb.border_width_bottom = 1
	sb.corner_radius_top_left = 5
	sb.corner_radius_top_right = 5
	sb.corner_radius_bottom_left = 5
	sb.corner_radius_bottom_right = 5
	sb.shadow_color = Color(0.0, 0.0, 0.0, 0.65)
	sb.shadow_size = 3
	return sb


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


func _make_bar_bg(radius: int = 3) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color(0.02, 0.04, 0.07, 0.56)
	sb.corner_radius_top_left = radius
	sb.corner_radius_top_right = radius
	sb.corner_radius_bottom_left = radius
	sb.corner_radius_bottom_right = radius
	sb.shadow_color = Color(0.0, 0.0, 0.0, 0.60)
	sb.shadow_size = 4
	return sb


func _make_bar_fill(col: Color, radius: int = 3) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = col
	sb.corner_radius_top_left = radius
	sb.corner_radius_top_right = radius
	sb.corner_radius_bottom_left = radius
	sb.corner_radius_bottom_right = radius
	return sb


func _make_end_button(txt: String, accent: Color) -> Button:
	var btn := Button.new()
	btn.text = txt
	btn.custom_minimum_size = Vector2(180, 44)
	btn.add_theme_font_size_override("font_size", 15)
	btn.add_theme_color_override("font_color", COL_TEXT)
	btn.add_theme_color_override("font_hover_color", Color.WHITE)
	var normal := _make_pill_style(Color(0.06, 0.08, 0.14, 0.92), accent, 3)
	var hover := _make_pill_style(Color(0.11, 0.15, 0.24, 0.98), Color.WHITE, 4)
	btn.add_theme_stylebox_override("normal", normal)
	btn.add_theme_stylebox_override("hover", hover)
	btn.add_theme_stylebox_override("pressed", hover)
	btn.add_theme_stylebox_override("focus", hover)
	return btn
