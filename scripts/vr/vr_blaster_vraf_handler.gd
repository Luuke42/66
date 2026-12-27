class_name VRBlasterVRAFHandler
extends Node3D
## VRAF ("VR As F***") physical diegetic Clone Trooper weapon & gear handler (v1.23.0).
##
## - Diegetic 3D Receiver Heat & Active-Cooling Gauge mounted directly on the DC-15S / DC-17
##   (pure-graphic luminous bar: heat fill, Blue Active-Cool zone, Gold Super-Cool zone, live needle,
##   and ready status pips for Thermal Detonator & Scan Pulse — ZERO 2D HUD text!).
## - Physical HK-Slap Vent Cooling: slap off-hand onto the hot/overheated receiver vent to flush
##   or nail Battlefront II Blue Active-Cooling / Gold Super-Cooling with dual-hand haptics!
## - Physical Heat-Flick Shake: briskly flick/shake the blaster to vent heat one-handed.
## - Physical Holster Weapon Swap: reach dominant hand to hip holster (DC-17) or over-shoulder
##   back-sling (DC-15S) + Grip to physically swap weapons with tactile magnetic haptics.
## - Physical Chest-Pouch Thermal Detonator: reach off-hand to chest pouch + Grip to pull a live
##   3D thermal_detonator.glb into your hand, press Trigger to arm (blinking LED + beep + palm tick),
##   then throw with real 1:1 arm velocity (peak-velocity buffer) — replicates over ENet!
## - Physical Helmet-Temple Tap Scan Pulse: bring off-hand to helmet temple + Trigger to trigger
##   the Battlefront II Recon Scan Pulse wave with circular sonar haptics.

const VENT_SLAP_RADIUS := 0.175
const VENT_SLAP_MIN_SPEED := 0.85
const VENT_SLAP_COOLDOWN := 0.38
const HEAT_SHAKE_MIN_SPEED := 2.25
const HEAT_SHAKE_COOLDOWN := 0.45

const HIP_HOLSTER_RADIUS := 0.25
const SHOULDER_SLING_RADIUS := 0.29
const CHEST_POUCH_RADIUS := 0.25
const TEMPLE_TAP_RADIUS := 0.25

const GRIP_THRESHOLD := 0.68
const TRIGGER_THRESHOLD := 0.55

const THROW_WINDOW_SEC := 0.12
const THROW_PEAK_WINDOW_SEC := 0.095
const THROW_RELEASE_TAIL_SEC := 0.016
const THROW_VELOCITY_SCALE := 2.35
const THROW_MIN_RELEASE_SPEED := 1.15
const THROW_MAX_SPEED := 22.0
const DETONATOR_GLB_PATH := "res://assets/weapons/thermal_detonator.glb"

var trooper: TrooperController = null
var dom_ctrl: XRController3D = null
var off_ctrl: XRController3D = null
var off_aim_ctrl: XRController3D = null
var xr_cam: XRCamera3D = null
var xr_origin: XROrigin3D = null
var dom_side: String = "right"
var off_side: String = "left"
var off_hand_vis: VRHandVisual = null

# Diegetic 3D Receiver Heat Gauge nodes
var _gauge_root: Node3D = null
var _gauge_fill: MeshInstance3D = null
var _gauge_fill_mat: StandardMaterial3D = null
var _gauge_blue_zone: MeshInstance3D = null
var _gauge_gold_zone: MeshInstance3D = null
var _gauge_needle: MeshInstance3D = null
var _gauge_needle_mat: StandardMaterial3D = null
var _gauge_pip_grenade: MeshInstance3D = null
var _gauge_pip_grenade_mat: StandardMaterial3D = null
var _gauge_pip_scan: MeshInstance3D = null
var _gauge_pip_scan_mat: StandardMaterial3D = null

# Physical handheld Thermal Detonator
var _holding_detonator: bool = false
var _detonator_armed: bool = false
var _detonator_vis: Node3D = null
var _detonator_led_mat: StandardMaterial3D = null
var _detonator_light: OmniLight3D = null
var _detonator_arm_clock: float = 0.0
var _detonator_tick_cd: float = 0.0

# Tracking & gesture cooldowns
var _prev_off_local: Vector3 = Vector3.ZERO
var _prev_dom_local: Vector3 = Vector3.ZERO
var _has_prev_hands: bool = false
var _off_vel_samples: Array[Dictionary] = []
var _sample_clock: float = 0.0
var _vent_slap_cd: float = 0.0
var _heat_shake_cd: float = 0.0
var _holster_swap_cd: float = 0.0
var _temple_scan_cd: float = 0.0
var _dom_grip_prev: bool = false
var _off_grip_prev: bool = false
var _off_trig_prev: bool = false
var _last_holster_zone: String = "none"
var _last_pouch_hover: bool = false

static var _detonator_scene_cache: PackedScene = null
static var _gauge_frame_mat: StandardMaterial3D = null
static var _gauge_track_mat: StandardMaterial3D = null


func setup(
	trooper_node: TrooperController,
	dom_grip_c: XRController3D,
	off_grip_c: XRController3D,
	off_aim_c: XRController3D,
	cam: XRCamera3D,
	origin: XROrigin3D,
	dominant_side: String = "right",
	off_vis: VRHandVisual = null
) -> void:
	trooper = trooper_node
	dom_ctrl = dom_grip_c
	off_ctrl = off_grip_c
	off_aim_ctrl = off_aim_c if off_aim_c != null else off_grip_c
	xr_cam = cam
	xr_origin = origin
	dom_side = dominant_side if dominant_side in ["left", "right"] else "right"
	off_side = "left" if dom_side == "right" else "right"
	off_hand_vis = off_vis
	_has_prev_hands = false
	_off_vel_samples.clear()
	_build_diegetic_heat_gauge()


func teardown() -> void:
	_clear_held_detonator()
	if _gauge_root != null and is_instance_valid(_gauge_root):
		if _gauge_root.get_parent() != null:
			_gauge_root.get_parent().remove_child(_gauge_root)
		_gauge_root.queue_free()
	_gauge_root = null
	if off_hand_vis != null and is_instance_valid(off_hand_vis) and off_hand_vis.has_method("set_force_pose"):
		off_hand_vis.call("set_force_pose", "none")


func get_diegetic_gauge_node() -> Node3D:
	return _gauge_root


func is_holding_detonator() -> bool:
	return _holding_detonator


func is_detonator_armed() -> bool:
	return _holding_detonator and _detonator_armed


func get_held_detonator_visual() -> Node3D:
	return _detonator_vis


# ==============================================================================
# PURE TESTABLE VRAF GESTURE EVALUATORS
# ==============================================================================

## True when the off-hand physically slaps into the blaster's thermal vent at speed.
static func evaluate_vent_slap(
	off_hand_pos: Vector3,
	vent_pos: Vector3,
	off_hand_vel: Vector3,
	weapon_hot_or_overheated: bool
) -> bool:
	if not weapon_hot_or_overheated:
		return false
	var dist := off_hand_pos.distance_to(vent_pos)
	if dist > VENT_SLAP_RADIUS:
		return false
	var speed := off_hand_vel.length()
	if speed < VENT_SLAP_MIN_SPEED:
		return false
	var to_vent := vent_pos - off_hand_pos
	if to_vent.length_squared() > 0.0004:
		var closing := off_hand_vel.dot(to_vent.normalized())
		return closing >= VENT_SLAP_MIN_SPEED * 0.45 or speed >= VENT_SLAP_MIN_SPEED * 1.35
	return true


## True when the player sharply shakes/flicks the hot blaster to vent heat one-handed.
static func evaluate_heat_shake(dom_hand_speed: float, weapon_hot_or_overheated: bool) -> bool:
	return weapon_hot_or_overheated and dom_hand_speed >= HEAT_SHAKE_MIN_SPEED


## Detects body-relative physical holster zones from HMD head pose.
## Returns "hip_pistol", "shoulder_rifle", or "none".
static func detect_holster_zone(
	head_pos: Vector3,
	head_fwd: Vector3,
	head_right: Vector3,
	hand_pos: Vector3,
	dom_side_sign: float = 1.0
) -> String:
	var fwd := Vector3(head_fwd.x, 0.0, head_fwd.z)
	fwd = fwd.normalized() if fwd.length_squared() > 0.0001 else Vector3.FORWARD
	var right := Vector3(head_right.x, 0.0, head_right.z)
	right = right.normalized() if right.length_squared() > 0.0001 else fwd.cross(Vector3.UP).normalized()
	var side := 1.0 if dom_side_sign >= 0.0 else -1.0
	var hip_anchor := head_pos + Vector3(0.0, -0.70, 0.0) + right * (0.22 * side) + fwd * 0.04
	if hand_pos.distance_to(hip_anchor) <= HIP_HOLSTER_RADIUS:
		return "hip_pistol"
	var shoulder_anchor := head_pos + Vector3(0.0, 0.06, 0.0) + right * (0.21 * side) - fwd * 0.20
	if hand_pos.distance_to(shoulder_anchor) <= SHOULDER_SLING_RADIUS:
		return "shoulder_rifle"
	return "none"


## True when off-hand is inside the chest Thermal Detonator pouch.
static func is_in_chest_pouch(
	head_pos: Vector3,
	head_fwd: Vector3,
	head_right: Vector3,
	off_hand_pos: Vector3,
	dom_side_sign: float = 1.0
) -> bool:
	var fwd := Vector3(head_fwd.x, 0.0, head_fwd.z)
	fwd = fwd.normalized() if fwd.length_squared() > 0.0001 else Vector3.FORWARD
	var right := Vector3(head_right.x, 0.0, head_right.z)
	right = right.normalized() if right.length_squared() > 0.0001 else fwd.cross(Vector3.UP).normalized()
	var off_sign := -1.0 if dom_side_sign >= 0.0 else 1.0
	var pouch_anchor := head_pos + Vector3(0.0, -0.34, 0.0) + right * (0.16 * off_sign) + fwd * 0.14
	return off_hand_pos.distance_to(pouch_anchor) <= CHEST_POUCH_RADIUS


## True when off-hand is tapping the helmet temple (Recon Scan Pulse gesture).
static func is_near_helmet_temple(head_pos: Vector3, off_hand_pos: Vector3) -> bool:
	return off_hand_pos.distance_to(head_pos) <= TEMPLE_TAP_RADIUS


# ==============================================================================
# DIEGETIC 3D RECEIVER HEAT & ACTIVE-COOLING GAUGE (ZERO 2D HUD TEXT!)
# ==============================================================================

func _build_diegetic_heat_gauge() -> void:
	if trooper == null or not is_instance_valid(trooper):
		return
	var pivot: Node3D = trooper.get("_weapon_pivot") as Node3D if "_weapon_pivot" in trooper else null
	if pivot == null or not is_instance_valid(pivot):
		return
	if _gauge_root != null and is_instance_valid(_gauge_root):
		return

	if _gauge_frame_mat == null:
		_gauge_frame_mat = StandardMaterial3D.new()
		_gauge_frame_mat.albedo_color = Color(0.09, 0.105, 0.13, 1.0)
		_gauge_frame_mat.metallic = 0.86
		_gauge_frame_mat.roughness = 0.28
	if _gauge_track_mat == null:
		_gauge_track_mat = StandardMaterial3D.new()
		_gauge_track_mat.albedo_color = Color(0.025, 0.032, 0.048, 1.0)
		_gauge_track_mat.metallic = 0.35
		_gauge_track_mat.roughness = 0.18

	_gauge_root = Node3D.new()
	_gauge_root.name = "VRDiegeticHeatGauge"
	_gauge_root.add_to_group("fpv_visible")
	# Mounted flush above rear receiver rail, tilted 22 deg toward the VR player's eyes!
	_gauge_root.position = Vector3(0.0, 0.134, -0.105)
	_gauge_root.rotation_degrees = Vector3(-22.0, 0.0, 0.0)
	pivot.add_child(_gauge_root)

	# Sleek chamfered titanium rail housing
	var frame := MeshInstance3D.new()
	frame.name = "GaugeHousing"
	var fm := BoxMesh.new()
	fm.size = Vector3(0.088, 0.013, 0.008)
	frame.mesh = fm
	frame.material_override = _gauge_frame_mat
	frame.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	frame.add_to_group("fpv_visible")
	_gauge_root.add_child(frame)

	# Dark recessed optical bar track
	var track := MeshInstance3D.new()
	track.name = "GaugeTrack"
	var tm := BoxMesh.new()
	tm.size = Vector3(0.076, 0.0075, 0.002)
	track.mesh = tm
	track.position = Vector3(0.0, 0.0, 0.0042)
	track.material_override = _gauge_track_mat
	track.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	track.add_to_group("fpv_visible")
	_gauge_root.add_child(track)

	# Live glowing heat fill bar (scales smoothly 0..1 across track width 0.074 m)
	_gauge_fill = MeshInstance3D.new()
	_gauge_fill.name = "HeatFillBar"
	var hbm := BoxMesh.new()
	hbm.size = Vector3(0.074, 0.0056, 0.0018)
	_gauge_fill.mesh = hbm
	_gauge_fill_mat = StandardMaterial3D.new()
	_gauge_fill_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_gauge_fill_mat.albedo_color = Color(0.24, 0.80, 1.0, 1.0)
	_gauge_fill.material_override = _gauge_fill_mat
	_gauge_fill.position = Vector3(-0.037, 0.0, 0.0054)
	_gauge_fill.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_gauge_fill.add_to_group("fpv_visible")
	_gauge_root.add_child(_gauge_fill)

	# Blue Active-Cooling target zone (revealed cleanly during overheat!)
	_gauge_blue_zone = MeshInstance3D.new()
	_gauge_blue_zone.name = "BlueCoolZone"
	var blue_w := (TrooperController.COOL_BLUE_MAX - TrooperController.COOL_BLUE_MIN) * 0.074
	var blue_mid := (TrooperController.COOL_BLUE_MIN + TrooperController.COOL_BLUE_MAX) * 0.5
	var bzm := BoxMesh.new()
	bzm.size = Vector3(blue_w, 0.0074, 0.0022)
	_gauge_blue_zone.mesh = bzm
	var bmat := StandardMaterial3D.new()
	bmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	bmat.albedo_color = Color(0.20, 0.90, 1.0, 1.0)
	_gauge_blue_zone.material_override = bmat
	_gauge_blue_zone.position = Vector3(-0.037 + blue_mid * 0.074, 0.0, 0.0058)
	_gauge_blue_zone.visible = false
	_gauge_blue_zone.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_gauge_blue_zone.add_to_group("fpv_visible")
	_gauge_root.add_child(_gauge_blue_zone)

	# Gold Super-Cooling target zone (revealed cleanly during overheat!)
	_gauge_gold_zone = MeshInstance3D.new()
	_gauge_gold_zone.name = "GoldCoolZone"
	var gold_w := (TrooperController.COOL_GOLD_MAX - TrooperController.COOL_GOLD_MIN) * 0.074
	var gold_mid := (TrooperController.COOL_GOLD_MIN + TrooperController.COOL_GOLD_MAX) * 0.5
	var gzm := BoxMesh.new()
	gzm.size = Vector3(gold_w, 0.0074, 0.0022)
	_gauge_gold_zone.mesh = gzm
	var gmat := StandardMaterial3D.new()
	gmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	gmat.albedo_color = Color(1.0, 0.84, 0.16, 1.0)
	_gauge_gold_zone.material_override = gmat
	_gauge_gold_zone.position = Vector3(-0.037 + gold_mid * 0.074, 0.0, 0.0058)
	_gauge_gold_zone.visible = false
	_gauge_gold_zone.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_gauge_gold_zone.add_to_group("fpv_visible")
	_gauge_root.add_child(_gauge_gold_zone)

	# Razor-bright white sweeping active-cooling indicator needle
	_gauge_needle = MeshInstance3D.new()
	_gauge_needle.name = "CoolNeedle"
	var nm := BoxMesh.new()
	nm.size = Vector3(0.0024, 0.0112, 0.0030)
	_gauge_needle.mesh = nm
	_gauge_needle_mat = StandardMaterial3D.new()
	_gauge_needle_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_gauge_needle_mat.albedo_color = Color(1.0, 1.0, 1.0, 1.0)
	_gauge_needle.material_override = _gauge_needle_mat
	_gauge_needle.position = Vector3(0.0, 0.0, 0.0068)
	_gauge_needle.visible = false
	_gauge_needle.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_gauge_needle.add_to_group("fpv_visible")
	_gauge_root.add_child(_gauge_needle)

	# Twin flanking pure-graphic micro-LED status pips (Left: Thermal Detonator, Right: Scan Pulse)
	_gauge_pip_grenade = MeshInstance3D.new()
	_gauge_pip_grenade.name = "DetonatorReadyPip"
	var pm1 := SphereMesh.new()
	pm1.radius = 0.0026
	pm1.height = 0.0052
	pm1.radial_segments = 16
	pm1.rings = 8
	_gauge_pip_grenade.mesh = pm1
	_gauge_pip_grenade_mat = StandardMaterial3D.new()
	_gauge_pip_grenade_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_gauge_pip_grenade_mat.albedo_color = Color(1.0, 0.28, 0.16, 1.0)
	_gauge_pip_grenade.material_override = _gauge_pip_grenade_mat
	_gauge_pip_grenade.position = Vector3(-0.0412, 0.0, 0.0046)
	_gauge_pip_grenade.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_gauge_pip_grenade.add_to_group("fpv_visible")
	_gauge_root.add_child(_gauge_pip_grenade)

	_gauge_pip_scan = MeshInstance3D.new()
	_gauge_pip_scan.name = "ScanReadyPip"
	var pm2 := SphereMesh.new()
	pm2.radius = 0.0026
	pm2.height = 0.0052
	pm2.radial_segments = 16
	pm2.rings = 8
	_gauge_pip_scan.mesh = pm2
	_gauge_pip_scan_mat = StandardMaterial3D.new()
	_gauge_pip_scan_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_gauge_pip_scan_mat.albedo_color = Color(0.22, 0.88, 1.0, 1.0)
	_gauge_pip_scan.material_override = _gauge_pip_scan_mat
	_gauge_pip_scan.position = Vector3(0.0412, 0.0, 0.0046)
	_gauge_pip_scan.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_gauge_pip_scan.add_to_group("fpv_visible")
	_gauge_root.add_child(_gauge_pip_scan)


func _update_diegetic_gauge() -> void:
	if _gauge_root == null or not is_instance_valid(_gauge_root) or trooper == null or not is_instance_valid(trooper):
		return
	var pistol := trooper.is_using_pistol()
	_gauge_root.visible = not trooper.is_dead
	# Adapt cleanly to DC-17 rear slide vs DC-15S upper receiver rail
	_gauge_root.position = Vector3(0.0, 0.118, -0.055) if pistol else Vector3(0.0, 0.136, -0.112)
	_gauge_root.scale = Vector3.ONE * (0.78 if pistol else 1.0)

	var hst := trooper.get_weapon_heat_state()
	var heat_v := clampf(float(hst.get("heat", 0.0)), 0.0, 1.0)
	var overheated := bool(hst.get("overheated", false))
	var prog := clampf(float(hst.get("overheat_progress", 0.0)), 0.0, 1.0)
	var sup_ratio := clampf(float(hst.get("super_cool_ratio", 0.0)), 0.0, 1.0)
	var failed := bool(hst.get("cool_failed", false))
	var fail_flash := float(hst.get("cool_fail_flash", 0.0))

	if _gauge_fill != null and _gauge_fill_mat != null:
		var ratio := sup_ratio if sup_ratio > 0.001 else (prog if overheated else heat_v)
		var w_scale := maxf(ratio, 0.001)
		_gauge_fill.visible = ratio > 0.01
		_gauge_fill.scale = Vector3(w_scale, 1.0, 1.0)
		_gauge_fill.position.x = -0.037 + 0.037 * ratio
		if sup_ratio > 0.001:
			_gauge_fill_mat.albedo_color = Color(1.0, 0.84, 0.18, 1.0)
		elif overheated:
			_gauge_fill_mat.albedo_color = Color(1.0, 0.16, 0.10, 1.0) if (failed or fail_flash > 0.02) else Color(1.0, 0.36, 0.08, 1.0)
		elif heat_v > 0.78:
			_gauge_fill_mat.albedo_color = Color(1.0, 0.38, 0.12, 1.0)
		elif heat_v > 0.45:
			_gauge_fill_mat.albedo_color = Color(1.0, 0.74, 0.18, 1.0)
		else:
			_gauge_fill_mat.albedo_color = Color(0.24, 0.84, 1.0, 1.0)

	if _gauge_blue_zone != null:
		_gauge_blue_zone.visible = overheated and not failed
	if _gauge_gold_zone != null:
		_gauge_gold_zone.visible = overheated and not failed
	if _gauge_needle != null and _gauge_needle_mat != null:
		_gauge_needle.visible = overheated
		_gauge_needle.position.x = -0.037 + prog * 0.074
		var in_gold := (not failed) and prog >= TrooperController.COOL_GOLD_MIN and prog <= TrooperController.COOL_GOLD_MAX
		var in_blue := (not failed) and prog >= TrooperController.COOL_BLUE_MIN and prog <= TrooperController.COOL_BLUE_MAX
		if in_gold:
			_gauge_needle_mat.albedo_color = Color(1.0, 0.96, 0.42, 1.0)
		elif in_blue:
			_gauge_needle_mat.albedo_color = Color(0.65, 0.98, 1.0, 1.0)
		else:
			_gauge_needle_mat.albedo_color = Color(1.0, 1.0, 1.0, 1.0)

	var tact := trooper.get_tactical_state()
	var g_ready := float(tact.get("grenade_ready_ratio", 1.0)) >= 0.999
	var s_ready := float(tact.get("scan_ready_ratio", 1.0)) >= 0.999
	if _gauge_pip_grenade_mat != null:
		_gauge_pip_grenade_mat.albedo_color = Color(1.0, 0.32, 0.18, 1.0) if g_ready else Color(0.22, 0.14, 0.14, 1.0)
	if _gauge_pip_scan_mat != null:
		_gauge_pip_scan_mat.albedo_color = Color(0.24, 0.90, 1.0, 1.0) if s_ready else Color(0.14, 0.22, 0.28, 1.0)


# ==============================================================================
# PHYSICAL THERMAL DETONATOR IN HAND (GRAB -> ARM -> 1:1 THROW)
# ==============================================================================

func _spawn_held_detonator() -> void:
	if off_ctrl == null or not is_instance_valid(off_ctrl):
		return
	_clear_held_detonator()
	_holding_detonator = true
	_detonator_armed = false
	_detonator_arm_clock = 0.0
	_detonator_tick_cd = 0.0

	_detonator_vis = Node3D.new()
	_detonator_vis.name = "VRHeldThermalDetonator"
	_detonator_vis.add_to_group("fpv_visible")
	# Nested right inside the cupped off-hand palm at 15-25 cm stereo inspection quality!
	var palm_sign := 1.0 if off_side == "left" else -1.0
	_detonator_vis.position = Vector3(0.018 * palm_sign, 0.008, -0.022)
	off_ctrl.add_child(_detonator_vis)

	var model: Node3D = null
	if _detonator_scene_cache == null and ResourceLoader.exists(DETONATOR_GLB_PATH):
		_detonator_scene_cache = load(DETONATOR_GLB_PATH) as PackedScene
	if _detonator_scene_cache != null:
		model = _detonator_scene_cache.instantiate() as Node3D
	if model != null:
		model.scale = Vector3.ONE * 0.72
		_mark_fpv_no_shadow(model)
		_detonator_vis.add_child(model)
	else:
		var fallback := MeshInstance3D.new()
		var sph := SphereMesh.new()
		sph.radius = 0.036
		sph.height = 0.072
		sph.radial_segments = 24
		sph.rings = 14
		fallback.mesh = sph
		var sm := StandardMaterial3D.new()
		sm.albedo_color = Color(0.42, 0.44, 0.48)
		sm.metallic = 0.85
		sm.roughness = 0.30
		fallback.material_override = sm
		fallback.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		fallback.add_to_group("fpv_visible")
		_detonator_vis.add_child(fallback)

	var led := MeshInstance3D.new()
	led.name = "ArmedLED"
	var lmesh := SphereMesh.new()
	lmesh.radius = 0.007
	lmesh.height = 0.014
	lmesh.radial_segments = 16
	lmesh.rings = 8
	led.mesh = lmesh
	led.position = Vector3(0.0, 0.032, 0.0)
	_detonator_led_mat = StandardMaterial3D.new()
	_detonator_led_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_detonator_led_mat.albedo_color = Color(0.28, 0.08, 0.06, 1.0)
	led.material_override = _detonator_led_mat
	led.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	led.add_to_group("fpv_visible")
	_detonator_vis.add_child(led)

	_detonator_light = OmniLight3D.new()
	_detonator_light.name = "ArmedGlow"
	_detonator_light.position = Vector3(0.0, 0.052, 0.0)
	_detonator_light.light_color = Color(1.0, 0.16, 0.08)
	_detonator_light.omni_range = 1.4
	_detonator_light.light_energy = 0.0
	_detonator_light.visible = false
	_detonator_vis.add_child(_detonator_light)

	if off_hand_vis != null and is_instance_valid(off_hand_vis) and off_hand_vis.has_method("set_force_pose"):
		off_hand_vis.call("set_force_pose", "grenade_hold")
	AudioManager.play_3d("weapon_swap", off_ctrl.global_position, -7.0)
	XRManager.trigger_haptic(off_side, 0.38, 0.055, 170.0)


func _arm_held_detonator() -> void:
	if not _holding_detonator or _detonator_armed:
		return
	_detonator_armed = true
	_detonator_arm_clock = 0.0
	_detonator_tick_cd = 0.0
	if off_ctrl != null and is_instance_valid(off_ctrl):
		AudioManager.play_3d("thermal_detonator_beep", off_ctrl.global_position, -4.0, 0.03)
	XRManager.trigger_haptic(off_side, 0.48, 0.075, 220.0)


func _clear_held_detonator() -> void:
	_holding_detonator = false
	_detonator_armed = false
	_detonator_arm_clock = 0.0
	_detonator_tick_cd = 0.0
	if _detonator_vis != null and is_instance_valid(_detonator_vis):
		if _detonator_vis.get_parent() != null:
			_detonator_vis.get_parent().remove_child(_detonator_vis)
		_detonator_vis.queue_free()
	_detonator_vis = null
	_detonator_led_mat = null
	_detonator_light = null
	if off_hand_vis != null and is_instance_valid(off_hand_vis) and off_hand_vis.has_method("set_force_pose"):
		off_hand_vis.call("set_force_pose", "none")


func _release_held_detonator() -> void:
	if not _holding_detonator:
		return
	var origin := _detonator_vis.global_position if (_detonator_vis != null and is_instance_valid(_detonator_vis) and _detonator_vis.is_inside_tree()) else off_ctrl.global_position
	var ob := xr_origin.global_basis if xr_origin != null else Basis.IDENTITY
	var peak_vel_local := compute_off_throw_velocity()
	var peak_vel_world := ob * peak_vel_local
	var throw_spd := peak_vel_world.length()
	var was_armed := _detonator_armed
	_clear_held_detonator()

	if trooper == null or not is_instance_valid(trooper) or trooper.is_dead:
		return
	# If never armed and gently lowered (< 1.15 m/s), cleanly re-stow on chest pouch!
	if not was_armed and throw_spd < THROW_MIN_RELEASE_SPEED:
		AudioManager.play_3d("weapon_swap", origin, -9.0)
		XRManager.trigger_haptic(off_side, 0.18, 0.035, 140.0)
		return
	var launch_vel: Vector3
	if throw_spd >= THROW_MIN_RELEASE_SPEED:
		launch_vel = (peak_vel_world * THROW_VELOCITY_SCALE + Vector3.UP * 1.4).limit_length(THROW_MAX_SPEED) + trooper.velocity * 0.25
	else:
		var fwd := (-xr_cam.global_basis.z).normalized() if (xr_cam != null and xr_cam.is_inside_tree()) else trooper.get_facing_direction()
		launch_vel = (fwd + Vector3.UP * 0.24).normalized() * 11.5 + trooper.velocity * 0.25
	var det := trooper.throw_thermal_detonator_physical(origin, launch_vel)
	if det != null:
		XRManager.trigger_haptic(off_side, 0.62, 0.09, 175.0)


func force_showcase_held_detonator(armed: bool = true) -> void:
	_spawn_held_detonator()
	if armed:
		_detonator_armed = true
		if _detonator_led_mat != null:
			_detonator_led_mat.albedo_color = Color(1.0, 0.12, 0.06, 1.0)
		if _detonator_light != null:
			_detonator_light.visible = true
			_detonator_light.light_energy = 1.6


# ==============================================================================
# RUNTIME PHYSICS TICK
# ==============================================================================

func _input_blocked() -> bool:
	return (get_tree() != null and get_tree().paused) or (bool(GameConfig.get("gameplay_input_blocked")) if "gameplay_input_blocked" in GameConfig else false)


func _physics_process(delta: float) -> void:
	if trooper == null or not is_instance_valid(trooper):
		return
	_update_diegetic_gauge()
	if trooper.is_dead or _input_blocked() or dom_ctrl == null or off_ctrl == null:
		if _holding_detonator:
			_clear_held_detonator()
		return

	_sample_clock += delta
	_vent_slap_cd = maxf(0.0, _vent_slap_cd - delta)
	_heat_shake_cd = maxf(0.0, _heat_shake_cd - delta)
	_holster_swap_cd = maxf(0.0, _holster_swap_cd - delta)
	_temple_scan_cd = maxf(0.0, _temple_scan_cd - delta)

	var dom_loc := xr_origin.to_local(dom_ctrl.global_position) if (xr_origin != null and xr_origin.is_inside_tree()) else dom_ctrl.position
	var off_loc := xr_origin.to_local(off_ctrl.global_position) if (xr_origin != null and xr_origin.is_inside_tree()) else off_ctrl.position
	var ob := xr_origin.global_basis if (xr_origin != null and xr_origin.is_inside_tree()) else Basis.IDENTITY
	var dom_vel_world := Vector3.ZERO
	var off_vel_world := Vector3.ZERO
	if _has_prev_hands and delta > 0.0001:
		dom_vel_world = ob * ((dom_loc - _prev_dom_local) / delta)
		off_vel_world = ob * ((off_loc - _prev_off_local) / delta)
	_prev_dom_local = dom_loc
	_prev_off_local = off_loc
	_has_prev_hands = true
	_record_off_sample(off_loc, _sample_clock)

	var dom_grip: bool = (dom_ctrl.get_float("grip") if dom_ctrl.has_method("get_float") else 0.0) >= GRIP_THRESHOLD
	var off_grip: bool = (off_ctrl.get_float("grip") if off_ctrl.has_method("get_float") else 0.0) >= GRIP_THRESHOLD
	var all_l := off_aim_ctrl if off_side == "left" else dom_ctrl
	var all_r := dom_ctrl if dom_side == "right" else off_aim_ctrl
	var off_trig: bool = GameConfig.is_vr_action_down("vr_grenade_arm", all_l, all_r, dom_side, TRIGGER_THRESHOLD)

	var dom_sign := 1.0 if dom_side == "right" else -1.0
	var head_pos := xr_cam.global_position if (xr_cam != null and xr_cam.is_inside_tree()) else trooper.global_position + Vector3.UP * 1.62
	var head_fwd := (-xr_cam.global_basis.z) if (xr_cam != null and xr_cam.is_inside_tree()) else trooper.get_facing_direction()
	var head_right := xr_cam.global_basis.x if (xr_cam != null and xr_cam.is_inside_tree()) else head_fwd.cross(Vector3.UP).normalized()

	# 1. Physical Thermal Detonator Grab / Arm / Real-Velocity Throw
	if _holding_detonator:
		if off_trig and not _off_trig_prev:
			_arm_held_detonator()
		if _detonator_armed:
			_detonator_arm_clock += delta
			_detonator_tick_cd -= delta
			var blink_on := fmod(_detonator_arm_clock, 0.24) < 0.12
			if _detonator_led_mat != null:
				_detonator_led_mat.albedo_color = Color(1.0, 0.12, 0.06, 1.0) if blink_on else Color(0.24, 0.04, 0.03, 1.0)
			if _detonator_light != null:
				_detonator_light.visible = blink_on
				_detonator_light.light_energy = 1.6 if blink_on else 0.0
			if _detonator_tick_cd <= 0.0:
				_detonator_tick_cd = 0.24
				XRManager.trigger_haptic(off_side, 0.20, 0.025, 220.0)
		if not off_grip and _off_grip_prev:
			_release_held_detonator()
	else:
		var tact := trooper.get_tactical_state()
		var grenade_ready := float(tact.get("grenade_ready_ratio", 1.0)) >= 0.999
		var in_pouch := grenade_ready and (not trooper.is_vr_two_handed()) and is_in_chest_pouch(head_pos, head_fwd, head_right, off_ctrl.global_position, dom_sign)
		if in_pouch and not _last_pouch_hover:
			XRManager.trigger_haptic(off_side, 0.12, 0.02, 180.0)
		_last_pouch_hover = in_pouch
		if in_pouch and off_grip and not _off_grip_prev:
			_spawn_held_detonator()

	# 2. Physical HK-Slap Vent Cooling & One-Handed Heat-Flick Shake
	if not _holding_detonator:
		var hst := trooper.get_weapon_heat_state()
		var is_ov := bool(hst.get("overheated", false))
		var heat_v := float(hst.get("heat", 0.0))
		var hot_for_slap := is_ov or heat_v >= 0.25
		var hot_for_shake := is_ov or heat_v >= 0.35
		if _vent_slap_cd <= 0.0 and evaluate_vent_slap(off_ctrl.global_position, _get_vent_world_pos(), off_vel_world, hot_for_slap):
			var cool_res := trooper.try_cooling_flush()
			if cool_res != "none":
				_vent_slap_cd = VENT_SLAP_COOLDOWN
				_trigger_cool_haptics(cool_res, true)
		elif _heat_shake_cd <= 0.0 and evaluate_heat_shake(dom_vel_world.length(), hot_for_shake):
			var cool_res2 := trooper.try_cooling_flush()
			if cool_res2 != "none":
				_heat_shake_cd = HEAT_SHAKE_COOLDOWN
				_trigger_cool_haptics(cool_res2, false)

	# 3. Physical Hip-Holster (DC-17) & Over-Shoulder Sling (DC-15S) Swap
	var zone := detect_holster_zone(head_pos, head_fwd, head_right, dom_ctrl.global_position, dom_sign)
	var zone_valid := (zone == "hip_pistol" and not trooper.is_using_pistol()) or (zone == "shoulder_rifle" and trooper.is_using_pistol())
	if zone_valid and zone != _last_holster_zone:
		XRManager.trigger_haptic(dom_side, 0.12, 0.02, 175.0)
	_last_holster_zone = zone if zone_valid else "none"
	if zone_valid and _holster_swap_cd <= 0.0 and dom_grip and not _dom_grip_prev:
		var target_wpn := TrooperController.WEAPON_PISTOL if zone == "hip_pistol" else TrooperController.WEAPON_RIFLE
		if trooper.equip_weapon(target_wpn, true):
			_holster_swap_cd = 0.45
			XRManager.trigger_haptic(dom_side, 0.42, 0.06, 185.0)

	# 4. Physical Helmet-Temple Tap Recon Scan Pulse
	if not _holding_detonator and _temple_scan_cd <= 0.0 and off_trig and not _off_trig_prev:
		if is_near_helmet_temple(head_pos, off_ctrl.global_position):
			var tact2 := trooper.get_tactical_state()
			if float(tact2.get("scan_ready_ratio", 0.0)) >= 0.999:
				trooper.trigger_scan_pulse()
				_temple_scan_cd = 0.60
				XRManager.trigger_haptic(off_side, 0.48, 0.11, 210.0)
				XRManager.trigger_haptic(dom_side, 0.22, 0.08, 190.0)

	_dom_grip_prev = dom_grip
	_off_grip_prev = off_grip
	_off_trig_prev = off_trig


func _trigger_cool_haptics(cool_res: String, dual_hand: bool) -> void:
	match cool_res:
		"gold":
			XRManager.trigger_haptic(dom_side, 0.78, 0.14, 240.0)
			if dual_hand:
				XRManager.trigger_haptic(off_side, 0.72, 0.12, 230.0)
		"blue":
			XRManager.trigger_haptic(dom_side, 0.56, 0.09, 200.0)
			if dual_hand:
				XRManager.trigger_haptic(off_side, 0.52, 0.08, 195.0)
		"manual":
			XRManager.trigger_haptic(dom_side, 0.34, 0.06, 165.0)
			if dual_hand:
				XRManager.trigger_haptic(off_side, 0.30, 0.055, 165.0)
		"fail":
			XRManager.trigger_haptic(dom_side, 0.68, 0.14, 92.0)
			if dual_hand:
				XRManager.trigger_haptic(off_side, 0.56, 0.12, 92.0)


func _get_vent_world_pos() -> Vector3:
	if _gauge_root != null and is_instance_valid(_gauge_root) and _gauge_root.is_inside_tree():
		return _gauge_root.global_position
	var pivot: Node3D = trooper.get("_weapon_pivot") as Node3D if (trooper != null and "_weapon_pivot" in trooper) else null
	if pivot != null and is_instance_valid(pivot) and pivot.is_inside_tree():
		var off := Vector3(0.0, 0.10, -0.10) if trooper.is_using_pistol() else Vector3(0.0, 0.12, -0.18)
		return pivot.global_transform * off
	return dom_ctrl.global_position if dom_ctrl != null else Vector3.ZERO


func _record_off_sample(local_pos: Vector3, t: float) -> void:
	_off_vel_samples.append({"t": t, "pos": local_pos})
	while _off_vel_samples.size() > 1 and (t - float(_off_vel_samples[0]["t"])) > THROW_WINDOW_SEC:
		_off_vel_samples.remove_at(0)


func compute_off_throw_velocity() -> Vector3:
	if _off_vel_samples.size() < 2:
		return Vector3.ZERO
	var latest_t := float(_off_vel_samples[_off_vel_samples.size() - 1]["t"])
	var best_vel := Vector3.ZERO
	var best_spd := 0.0
	if _off_vel_samples.size() >= 3:
		for i in range(1, _off_vel_samples.size()):
			var a: Dictionary = _off_vel_samples[i - 1]
			var b: Dictionary = _off_vel_samples[i]
			var ta := float(a["t"])
			var tb := float(b["t"])
			var age := latest_t - tb
			if age > THROW_PEAK_WINDOW_SEC or age < THROW_RELEASE_TAIL_SEC:
				continue
			var dt := tb - ta
			if dt < 0.005:
				continue
			var v := ((b["pos"] as Vector3) - (a["pos"] as Vector3)) / dt
			var sp := v.length()
			if sp > best_spd:
				best_spd = sp
				best_vel = v
		if best_spd > 0.01:
			return best_vel
	var oldest: Dictionary = _off_vel_samples[0]
	var newest: Dictionary = _off_vel_samples[_off_vel_samples.size() - 1]
	var full_dt := float(newest["t"]) - float(oldest["t"])
	if full_dt < 0.01:
		return Vector3.ZERO
	return ((newest["pos"] as Vector3) - (oldest["pos"] as Vector3)) / full_dt


static func _mark_fpv_no_shadow(node: Node) -> void:
	node.add_to_group("fpv_visible")
	if node is GeometryInstance3D:
		(node as GeometryInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	for ch in node.get_children():
		_mark_fpv_no_shadow(ch)
