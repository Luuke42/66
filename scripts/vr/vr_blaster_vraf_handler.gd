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
const TWO_HAND_EXIT_SLAP_GRACE_SEC := 0.25
const HEAT_SHAKE_MIN_SPEED := 2.25
const HEAT_SHAKE_COOLDOWN := 0.45
const OVERHEAT_SHAKE_GRACE_SEC := 0.38
const HEAT_SHAKE_REVERSAL_DOT := -0.45
const HEAT_SHAKE_REVERSAL_WINDOW_SEC := 0.24
const HEAT_SHAKE_MIN_STROKE_SEC := 0.032
const HEAT_SHAKE_MIN_STROKE_DISP := 0.055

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
var _vent_shroud_pivot: Node3D = null
var _vent_glow_mat: StandardMaterial3D = null
var _vent_shroud_angle_deg: float = 0.0
var _vent_slap_slam_t: float = 0.0

# Physical handheld Thermal Detonator
var _holding_detonator: bool = false
var _detonator_armed: bool = false
var _detonator_vis: Node3D = null
var _detonator_led_mat: StandardMaterial3D = null
var _detonator_light: OmniLight3D = null
var _detonator_arm_clock: float = 0.0
var _detonator_tick_cd: float = 0.0

# Tracking, overheat grace, bidirectional shake & mechanical detent state
var _prev_off_local: Vector3 = Vector3.ZERO
var _prev_dom_local: Vector3 = Vector3.ZERO
var _smoothed_dom_vel_local: Vector3 = Vector3.ZERO
var _dom_shake_sustained_t: float = 0.0
var _dom_shake_stroke_disp: float = 0.0
var _has_prev_hands: bool = false
var _off_vel_samples: Array[Dictionary] = []
var _dom_vel_samples: Array[Dictionary] = []
var _sample_clock: float = 0.0
var _vent_slap_cd: float = 0.0
var _heat_shake_cd: float = 0.0
var _overheat_grace_t: float = 0.0
var _was_overheated: bool = false
var _was_two_handed: bool = false
var _two_hand_exit_grace_t: float = 0.0
var _prev_in_blue: bool = false
var _prev_in_gold: bool = false
var _heat_tick_cd: float = 0.0
var _holster_swap_cd: float = 0.0
var _temple_scan_cd: float = 0.0
var _dom_grip_prev: bool = false
var _off_grip_prev: bool = false
var _off_trig_prev: bool = false
var _last_holster_zone: String = "none"
var _last_pouch_hover: bool = false
var _resolved_off_hand_pos: Vector3 = Vector3.ZERO
var _use_resolved_off_hand: bool = false

static var _detonator_scene_cache: PackedScene = null
static var _gauge_frame_mat: StandardMaterial3D = null
static var _gauge_bezel_mat: StandardMaterial3D = null
static var _gauge_bolt_mat: StandardMaterial3D = null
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
	_smoothed_dom_vel_local = Vector3.ZERO
	_dom_shake_sustained_t = 0.0
	_dom_shake_stroke_disp = 0.0
	_off_vel_samples.clear()
	_dom_vel_samples.clear()
	_overheat_grace_t = 0.0
	_was_overheated = false
	_was_two_handed = false
	_two_hand_exit_grace_t = 0.0
	_prev_in_blue = false
	_prev_in_gold = false
	_heat_tick_cd = 0.0
	_vent_shroud_angle_deg = 0.0
	_vent_slap_slam_t = 0.0
	_use_resolved_off_hand = false
	_build_diegetic_heat_gauge()


func set_resolved_off_hand_pos(world_pos: Vector3) -> void:
	_resolved_off_hand_pos = world_pos
	_use_resolved_off_hand = true


func get_overheat_grace_remaining() -> float:
	return _overheat_grace_t


func teardown() -> void:
	_clear_held_detonator()
	if _gauge_root != null and is_instance_valid(_gauge_root):
		if _gauge_root.get_parent() != null:
			_gauge_root.get_parent().remove_child(_gauge_root)
		_gauge_root.queue_free()
	_gauge_root = null
	_vent_shroud_pivot = null
	_vent_glow_mat = null
	_dom_vel_samples.clear()
	_smoothed_dom_vel_local = Vector3.ZERO
	_dom_shake_sustained_t = 0.0
	_dom_shake_stroke_disp = 0.0
	_was_two_handed = false
	_two_hand_exit_grace_t = 0.0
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

## True when the open off-hand physically slaps into the blaster's thermal cooling shroud at speed.
## Optional `is_two_handed`, `off_grip_held`, and `grace_remaining` prevent 2H rifle forend aiming
## or immediate post-overheat/post-2H-exit motion from accidentally jamming active cooling!
static func evaluate_vent_slap(
	off_hand_pos: Vector3,
	vent_pos: Vector3,
	off_hand_vel: Vector3,
	weapon_hot_or_overheated: bool,
	is_two_handed: bool = false,
	off_grip_held: bool = false,
	grace_remaining: float = 0.0
) -> bool:
	if not weapon_hot_or_overheated or is_two_handed or off_grip_held or grace_remaining > 0.0:
		return false
	var dist: float = off_hand_pos.distance_to(vent_pos)
	if dist > VENT_SLAP_RADIUS:
		return false
	var speed: float = off_hand_vel.length()
	if speed < VENT_SLAP_MIN_SPEED:
		return false
	var to_vent: Vector3 = vent_pos - off_hand_pos
	if to_vent.length_squared() > 0.0004:
		var closing: float = off_hand_vel.dot(to_vent.normalized())
		return closing >= VENT_SLAP_MIN_SPEED * 0.55
	return true


## True when the player performs a true bidirectional wrist-shake reversal to vent heat one-handed.
## When velocity vectors are provided, requires opposite-direction reversal (dot < -0.45) and zero overheat
## grace window so raising the blaster or turning smoothly NEVER jams active cooling!
## Preserves 2-arg legacy compatibility when velocity vectors are omitted.
static func evaluate_heat_shake(
	dom_hand_speed: float,
	weapon_hot_or_overheated: bool,
	current_vel: Vector3 = Vector3.ZERO,
	recent_peak_vel: Vector3 = Vector3.ZERO,
	overheat_grace_remaining: float = 0.0
) -> bool:
	if not weapon_hot_or_overheated or overheat_grace_remaining > 0.0:
		return false
	if dom_hand_speed < HEAT_SHAKE_MIN_SPEED:
		return false
	if current_vel.length_squared() > 0.0001:
		var cur_spd: float = current_vel.length()
		var prev_spd: float = recent_peak_vel.length()
		if cur_spd < HEAT_SHAKE_MIN_SPEED or prev_spd < HEAT_SHAKE_MIN_SPEED * 0.72:
			return false
		var rev_dot: float = (current_vel / cur_spd).dot(recent_peak_vel / prev_spd)
		return rev_dot < HEAT_SHAKE_REVERSAL_DOT
	return true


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
	var pivot_raw: Variant = trooper.get("_weapon_pivot") if "_weapon_pivot" in trooper else null
	var pivot: Node3D = pivot_raw as Node3D if is_instance_valid(pivot_raw) else null
	if pivot == null:
		return
	if _gauge_root != null and is_instance_valid(_gauge_root):
		return

	if _gauge_frame_mat == null:
		_gauge_frame_mat = StandardMaterial3D.new()
		_gauge_frame_mat.albedo_color = Color(0.085, 0.098, 0.122, 1.0)
		_gauge_frame_mat.metallic = 0.88
		_gauge_frame_mat.roughness = 0.26
	if _gauge_bezel_mat == null:
		_gauge_bezel_mat = StandardMaterial3D.new()
		_gauge_bezel_mat.albedo_color = Color(0.22, 0.245, 0.285, 1.0)
		_gauge_bezel_mat.metallic = 0.92
		_gauge_bezel_mat.roughness = 0.22
	if _gauge_bolt_mat == null:
		_gauge_bolt_mat = StandardMaterial3D.new()
		_gauge_bolt_mat.albedo_color = Color(0.62, 0.66, 0.72, 1.0)
		_gauge_bolt_mat.metallic = 0.95
		_gauge_bolt_mat.roughness = 0.18
	if _gauge_track_mat == null:
		_gauge_track_mat = StandardMaterial3D.new()
		_gauge_track_mat.albedo_color = Color(0.020, 0.028, 0.042, 1.0)
		_gauge_track_mat.metallic = 0.32
		_gauge_track_mat.roughness = 0.16

	_gauge_root = Node3D.new()
	_gauge_root.name = "VRDiegeticHeatGauge"
	_gauge_root.add_to_group("fpv_visible")
	# Mounted flush above rear receiver rail, tilted 22 deg toward the VR player's eyes!
	_gauge_root.position = Vector3(0.0, 0.134, -0.105)
	_gauge_root.rotation_degrees = Vector3(-22.0, 0.0, 0.0)
	pivot.add_child(_gauge_root)

	# Film-reference multi-layer beveled titanium rail housing (NO bare flat BoxMesh!)
	var frame := MeshInstance3D.new()
	frame.name = "GaugeHousing"
	frame.mesh = VRHandVisual._make_rounded_housing_mesh(Vector3(0.094, 0.0168, 0.0108), 0.0028)
	frame.material_override = _gauge_frame_mat
	frame.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	frame.add_to_group("fpv_visible")
	_gauge_root.add_child(frame)

	# Stepped brushed-steel upper/lower protective glare hoods + machined side cheek guards
	var upper_lip := MeshInstance3D.new()
	upper_lip.name = "GaugeGlareHoodTop"
	upper_lip.mesh = VRHandVisual._make_rounded_housing_mesh(Vector3(0.088, 0.0028, 0.0096), 0.0009)
	upper_lip.position = Vector3(0.0, 0.0078, 0.0026)
	upper_lip.material_override = _gauge_bezel_mat
	upper_lip.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	upper_lip.add_to_group("fpv_visible")
	_gauge_root.add_child(upper_lip)

	var lower_lip := MeshInstance3D.new()
	lower_lip.name = "GaugeRailClampBottom"
	lower_lip.mesh = VRHandVisual._make_rounded_housing_mesh(Vector3(0.084, 0.0032, 0.0124), 0.0010)
	lower_lip.position = Vector3(0.0, -0.0080, -0.0008)
	lower_lip.material_override = _gauge_bezel_mat
	lower_lip.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	lower_lip.add_to_group("fpv_visible")
	_gauge_root.add_child(lower_lip)

	for sx: float in [-1.0, 1.0]:
		var guard := MeshInstance3D.new()
		guard.name = "GaugeSideCheek_%s" % ("L" if sx < 0.0 else "R")
		guard.mesh = VRHandVisual._make_rounded_housing_mesh(Vector3(0.0056, 0.0148, 0.0126), 0.0014)
		guard.position = Vector3(sx * 0.0458, 0.0, 0.0010)
		guard.material_override = _gauge_bezel_mat
		guard.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		guard.add_to_group("fpv_visible")
		_gauge_root.add_child(guard)

	# Four 24-segment machined hex mounting bolts anchoring the shroud to the picatinny rail
	var bolt_cyl := CylinderMesh.new()
	bolt_cyl.top_radius = 0.0014
	bolt_cyl.bottom_radius = 0.0014
	bolt_cyl.height = 0.0022
	bolt_cyl.radial_segments = 24
	for bx: float in [-0.0435, 0.0435]:
		for by: float in [-0.0054, 0.0054]:
			var bolt := MeshInstance3D.new()
			bolt.mesh = bolt_cyl
			bolt.rotation_degrees = Vector3(90.0, 0.0, 0.0)
			bolt.position = Vector3(bx, by, 0.0054)
			bolt.material_override = _gauge_bolt_mat
			bolt.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			bolt.add_to_group("fpv_visible")
			_gauge_root.add_child(bolt)

	# Animated physical mechanical cooling-vent shroud flap behind the rail (pops open on overheat, slams shut on vent-slap!)
	_vent_shroud_pivot = Node3D.new()
	_vent_shroud_pivot.name = "CoolingVentShroudPivot"
	_vent_shroud_pivot.position = Vector3(0.0, 0.0068, -0.0052)
	_vent_shroud_pivot.add_to_group("fpv_visible")
	_gauge_root.add_child(_vent_shroud_pivot)

	var shroud_flap := MeshInstance3D.new()
	shroud_flap.name = "CoolingVentShroudFlap"
	shroud_flap.mesh = VRHandVisual._make_rounded_housing_mesh(Vector3(0.068, 0.0036, 0.022), 0.0011)
	shroud_flap.position = Vector3(0.0, 0.0016, -0.011)
	shroud_flap.material_override = _gauge_bezel_mat
	shroud_flap.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	shroud_flap.add_to_group("fpv_visible")
	_vent_shroud_pivot.add_child(shroud_flap)

	for rib_i in 3:
		var rib := MeshInstance3D.new()
		rib.mesh = VRHandVisual._make_rounded_housing_mesh(Vector3(0.062, 0.0018, 0.0024), 0.0005)
		rib.position = Vector3(0.0, 0.0036, -0.0055 - float(rib_i) * 0.0055)
		rib.material_override = _gauge_frame_mat
		rib.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		rib.add_to_group("fpv_visible")
		_vent_shroud_pivot.add_child(rib)

	# Recessed glowing radiator core visible beneath the popped vent shroud during overheat
	var vent_glow := MeshInstance3D.new()
	vent_glow.name = "CoolingVentCoreGlow"
	vent_glow.mesh = VRHandVisual._make_rounded_housing_mesh(Vector3(0.060, 0.0022, 0.014), 0.0006)
	vent_glow.position = Vector3(0.0, 0.0054, -0.013)
	_vent_glow_mat = StandardMaterial3D.new()
	_vent_glow_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_vent_glow_mat.albedo_color = Color(0.12, 0.04, 0.02, 1.0)
	vent_glow.material_override = _vent_glow_mat
	vent_glow.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	vent_glow.add_to_group("fpv_visible")
	_gauge_root.add_child(vent_glow)

	# Dark recessed beveled optical bar channel
	var track := MeshInstance3D.new()
	track.name = "GaugeTrack"
	track.mesh = VRHandVisual._make_rounded_housing_mesh(Vector3(0.077, 0.0086, 0.0028), 0.0009)
	track.position = Vector3(0.0, 0.0, 0.0046)
	track.material_override = _gauge_track_mat
	track.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	track.add_to_group("fpv_visible")
	_gauge_root.add_child(track)

	# Crisp quartile reticle tick notches along upper track edge for instant peripheral heat reading
	var tick_mesh := VRHandVisual._make_rounded_housing_mesh(Vector3(0.0010, 0.0024, 0.0014), 0.0003)
	for qt: float in [0.25, 0.50, 0.75]:
		var tick := MeshInstance3D.new()
		tick.mesh = tick_mesh
		tick.position = Vector3(-0.037 + qt * 0.074, 0.0044, 0.0062)
		tick.material_override = _gauge_bolt_mat
		tick.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		tick.add_to_group("fpv_visible")
		_gauge_root.add_child(tick)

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
	_gauge_fill.position = Vector3(-0.037, 0.0, 0.0058)
	_gauge_fill.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_gauge_fill.add_to_group("fpv_visible")
	_gauge_root.add_child(_gauge_fill)

	# Blue Active-Cooling target zone (revealed cleanly during overheat!)
	_gauge_blue_zone = MeshInstance3D.new()
	_gauge_blue_zone.name = "BlueCoolZone"
	var blue_w: float = (TrooperController.COOL_BLUE_MAX - TrooperController.COOL_BLUE_MIN) * 0.074
	var blue_mid: float = (TrooperController.COOL_BLUE_MIN + TrooperController.COOL_BLUE_MAX) * 0.5
	_gauge_blue_zone.mesh = VRHandVisual._make_rounded_housing_mesh(Vector3(blue_w, 0.0076, 0.0022), 0.0006)
	var bmat := StandardMaterial3D.new()
	bmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	bmat.albedo_color = Color(0.20, 0.90, 1.0, 1.0)
	_gauge_blue_zone.material_override = bmat
	_gauge_blue_zone.position = Vector3(-0.037 + blue_mid * 0.074, 0.0, 0.0062)
	_gauge_blue_zone.visible = false
	_gauge_blue_zone.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_gauge_blue_zone.add_to_group("fpv_visible")
	_gauge_root.add_child(_gauge_blue_zone)

	# Gold Super-Cooling target zone (revealed cleanly during overheat!)
	_gauge_gold_zone = MeshInstance3D.new()
	_gauge_gold_zone.name = "GoldCoolZone"
	var gold_w: float = (TrooperController.COOL_GOLD_MAX - TrooperController.COOL_GOLD_MIN) * 0.074
	var gold_mid: float = (TrooperController.COOL_GOLD_MIN + TrooperController.COOL_GOLD_MAX) * 0.5
	_gauge_gold_zone.mesh = VRHandVisual._make_rounded_housing_mesh(Vector3(gold_w, 0.0076, 0.0022), 0.0006)
	var gmat := StandardMaterial3D.new()
	gmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	gmat.albedo_color = Color(1.0, 0.84, 0.16, 1.0)
	_gauge_gold_zone.material_override = gmat
	_gauge_gold_zone.position = Vector3(-0.037 + gold_mid * 0.074, 0.0, 0.0062)
	_gauge_gold_zone.visible = false
	_gauge_gold_zone.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_gauge_gold_zone.add_to_group("fpv_visible")
	_gauge_root.add_child(_gauge_gold_zone)

	# Crisp beveled mechanical-framed optical active-cooling needle
	_gauge_needle = MeshInstance3D.new()
	_gauge_needle.name = "CoolNeedle"
	_gauge_needle.mesh = VRHandVisual._make_rounded_housing_mesh(Vector3(0.0026, 0.0124, 0.0034), 0.0007)
	_gauge_needle_mat = StandardMaterial3D.new()
	_gauge_needle_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_gauge_needle_mat.albedo_color = Color(1.0, 1.0, 1.0, 1.0)
	_gauge_needle.material_override = _gauge_needle_mat
	_gauge_needle.position = Vector3(0.0, 0.0, 0.0074)
	_gauge_needle.visible = false
	_gauge_needle.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_gauge_needle.add_to_group("fpv_visible")
	_gauge_root.add_child(_gauge_needle)

	# Twin flanking pure-graphic micro-LED status domes seated in 24-segment metallic bezels
	var grommet_mesh := CylinderMesh.new()
	grommet_mesh.top_radius = 0.0034
	grommet_mesh.bottom_radius = 0.0038
	grommet_mesh.height = 0.0022
	grommet_mesh.radial_segments = 24
	for gx: float in [-0.0412, 0.0412]:
		var grom := MeshInstance3D.new()
		grom.mesh = grommet_mesh
		grom.rotation_degrees = Vector3(90.0, 0.0, 0.0)
		grom.position = Vector3(gx, 0.0, 0.0052)
		grom.material_override = _gauge_bezel_mat
		grom.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		grom.add_to_group("fpv_visible")
		_gauge_root.add_child(grom)

	_gauge_pip_grenade = MeshInstance3D.new()
	_gauge_pip_grenade.name = "DetonatorReadyPip"
	var pm1 := SphereMesh.new()
	pm1.radius = 0.0025
	pm1.height = 0.0050
	pm1.radial_segments = 24
	pm1.rings = 12
	_gauge_pip_grenade.mesh = pm1
	_gauge_pip_grenade_mat = StandardMaterial3D.new()
	_gauge_pip_grenade_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_gauge_pip_grenade_mat.albedo_color = Color(1.0, 0.28, 0.16, 1.0)
	_gauge_pip_grenade.material_override = _gauge_pip_grenade_mat
	_gauge_pip_grenade.position = Vector3(-0.0412, 0.0, 0.0058)
	_gauge_pip_grenade.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_gauge_pip_grenade.add_to_group("fpv_visible")
	_gauge_root.add_child(_gauge_pip_grenade)

	_gauge_pip_scan = MeshInstance3D.new()
	_gauge_pip_scan.name = "ScanReadyPip"
	var pm2 := SphereMesh.new()
	pm2.radius = 0.0025
	pm2.height = 0.0050
	pm2.radial_segments = 24
	pm2.rings = 12
	_gauge_pip_scan.mesh = pm2
	_gauge_pip_scan_mat = StandardMaterial3D.new()
	_gauge_pip_scan_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_gauge_pip_scan_mat.albedo_color = Color(0.22, 0.88, 1.0, 1.0)
	_gauge_pip_scan.material_override = _gauge_pip_scan_mat
	_gauge_pip_scan.position = Vector3(0.0412, 0.0, 0.0058)
	_gauge_pip_scan.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_gauge_pip_scan.add_to_group("fpv_visible")
	_gauge_root.add_child(_gauge_pip_scan)


func _play_haptic_stages(hand: String, stages: Array, fallback_amp: float, fallback_dur: float, fallback_freq: float) -> void:
	if XRManager.has_method("play_haptic_pattern"):
		XRManager.call("play_haptic_pattern", hand, stages)
	else:
		XRManager.trigger_haptic(hand, fallback_amp, fallback_dur, fallback_freq)


func _update_diegetic_gauge(delta: float = 0.016) -> void:
	if _gauge_root == null or not is_instance_valid(_gauge_root) or trooper == null or not is_instance_valid(trooper):
		return
	var pistol: bool = trooper.is_using_pistol()
	_gauge_root.visible = not trooper.is_dead
	# Adapt cleanly to DC-17 rear slide vs DC-15S upper receiver rail
	_gauge_root.position = Vector3(0.0, 0.118, -0.055) if pistol else Vector3(0.0, 0.136, -0.112)
	_gauge_root.scale = Vector3.ONE * (0.78 if pistol else 1.0)

	var hst: Dictionary = trooper.get_weapon_heat_state()
	var heat_v: float = clampf(float(hst.get("heat", 0.0)), 0.0, 1.0)
	var overheated: bool = bool(hst.get("overheated", false))
	var prog: float = clampf(float(hst.get("overheat_progress", 0.0)), 0.0, 1.0)
	var sup_ratio: float = clampf(float(hst.get("super_cool_ratio", 0.0)), 0.0, 1.0)
	var failed: bool = bool(hst.get("cool_failed", false))
	var fail_flash: float = float(hst.get("cool_fail_flash", 0.0))

	# Animate physical cooling-vent shroud flap (pops open on overheat, slams shut on vent-slap!)
	_vent_slap_slam_t = maxf(0.0, _vent_slap_slam_t - delta)
	var target_vent_deg: float = 0.0
	if _vent_slap_slam_t > 0.0:
		target_vent_deg = -3.0
	elif overheated:
		target_vent_deg = 28.0
	elif heat_v > 0.65:
		target_vent_deg = lerpf(0.0, 11.0, (heat_v - 0.65) / 0.35)
	_vent_shroud_angle_deg = lerpf(_vent_shroud_angle_deg, target_vent_deg, 1.0 - exp(-22.0 * maxf(delta, 0.004)))
	if _vent_shroud_pivot != null and is_instance_valid(_vent_shroud_pivot):
		_vent_shroud_pivot.rotation_degrees.x = _vent_shroud_angle_deg
	if _vent_glow_mat != null:
		if sup_ratio > 0.01:
			_vent_glow_mat.albedo_color = Color(1.0, 0.84, 0.20, 1.0)
		elif overheated:
			_vent_glow_mat.albedo_color = Color(1.0, 0.26, 0.06, 1.0)
		else:
			var hot_t: float = clampf((heat_v - 0.45) / 0.55, 0.0, 1.0)
			_vent_glow_mat.albedo_color = Color(0.08, 0.04, 0.03, 1.0).lerp(Color(1.0, 0.38, 0.08, 1.0), hot_t)

	if is_instance_valid(_gauge_fill) and _gauge_fill_mat != null:
		var ratio: float = sup_ratio if sup_ratio > 0.001 else (prog if overheated else heat_v)
		var w_scale: float = maxf(ratio, 0.001)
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

	if is_instance_valid(_gauge_blue_zone):
		_gauge_blue_zone.visible = overheated and not failed
	if is_instance_valid(_gauge_gold_zone):
		_gauge_gold_zone.visible = overheated and not failed
	if is_instance_valid(_gauge_needle) and _gauge_needle_mat != null:
		_gauge_needle.visible = overheated
		_gauge_needle.position.x = -0.037 + prog * 0.074
		var in_gold: bool = overheated and (not failed) and prog >= TrooperController.COOL_GOLD_MIN and prog <= TrooperController.COOL_GOLD_MAX
		var in_blue: bool = overheated and (not failed) and prog >= TrooperController.COOL_BLUE_MIN and prog <= TrooperController.COOL_BLUE_MAX
		if in_gold:
			_gauge_needle_mat.albedo_color = Color(1.0, 0.96, 0.42, 1.0)
			_gauge_needle.scale = Vector3(1.25, 1.15, 1.15)
		elif in_blue:
			_gauge_needle_mat.albedo_color = Color(0.65, 0.98, 1.0, 1.0)
			_gauge_needle.scale = Vector3(1.18, 1.10, 1.10)
		else:
			_gauge_needle_mat.albedo_color = Color(1.0, 1.0, 1.0, 1.0)
			_gauge_needle.scale = Vector3.ONE

		# Crisp 100% MECHANICAL zone-entry tactile detents + dry steel latch click (ZERO musical chimes!)
		if not trooper.is_dead:
			var vent_pos: Vector3 = _get_vent_world_pos()
			if in_gold and not _prev_in_gold:
				_play_haptic_stages(dom_side, [
					{"amp_start": 0.44, "amp_end": 0.36, "freq_start": 125.0, "freq_end": 125.0, "duration": 0.018, "amplitude": 0.42, "frequency": 125.0},
					{"amp_start": 0.0, "amp_end": 0.0, "freq_start": 0.0, "freq_end": 0.0, "duration": 0.022, "amplitude": 0.0, "frequency": 0.0},
					{"amp_start": 0.50, "amp_end": 0.40, "freq_start": 145.0, "freq_end": 145.0, "duration": 0.020, "amplitude": 0.46, "frequency": 145.0},
				], 0.44, 0.020, 140.0)
				if DisplayServer.get_name() != "headless":
					AudioManager.play_3d("flashlight_click", vent_pos, -12.0, 0.02, 0.94)
			elif in_blue and not _prev_in_blue:
				_play_haptic_stages(dom_side, [
					{"amp_start": 0.30, "amp_end": 0.24, "freq_start": 110.0, "freq_end": 110.0, "duration": 0.018, "amplitude": 0.28, "frequency": 110.0},
				], 0.28, 0.018, 110.0)
				if DisplayServer.get_name() != "headless":
					AudioManager.play_3d("flashlight_click", vent_pos, -13.5, 0.02, 1.12)
		_prev_in_blue = in_blue
		_prev_in_gold = in_gold

	# Subtle escalating mechanical heat-vent micro-ticks as barrel nears overheat (0.68..0.99)
	_heat_tick_cd = maxf(0.0, _heat_tick_cd - delta)
	if not overheated and not trooper.is_dead and heat_v >= 0.68 and _heat_tick_cd <= 0.0:
		var hot_f: float = clampf((heat_v - 0.68) / 0.31, 0.0, 1.0)
		_heat_tick_cd = lerpf(0.24, 0.095, hot_f)
		XRManager.trigger_haptic(dom_side, lerpf(0.07, 0.17, hot_f), 0.016, lerpf(88.0, 108.0, hot_f))

	var tact: Dictionary = trooper.get_tactical_state()
	var g_ratio: float = clampf(float(tact.get("grenade_ready_ratio", 1.0)), 0.0, 1.0)
	var s_ratio: float = clampf(float(tact.get("scan_ready_ratio", 1.0)), 0.0, 1.0)
	var g_ready: bool = g_ratio >= 0.999
	var s_ready: bool = s_ratio >= 0.999
	if _gauge_pip_grenade_mat != null:
		_gauge_pip_grenade_mat.albedo_color = Color(1.0, 0.32, 0.18, 1.0) if g_ready else Color(0.18, 0.07, 0.05, 1.0).lerp(Color(0.85, 0.42, 0.12, 1.0), g_ratio * 0.72)
	if _gauge_pip_scan_mat != null:
		_gauge_pip_scan_mat.albedo_color = Color(0.24, 0.90, 1.0, 1.0) if s_ready else Color(0.06, 0.16, 0.22, 1.0).lerp(Color(0.18, 0.62, 0.80, 1.0), s_ratio * 0.72)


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
		if AudioManager.has_method("get_stream") and AudioManager.call("get_stream", "grenade_pin_pull") != null:
			AudioManager.play_3d("grenade_pin_pull", off_ctrl.global_position, -3.5, 0.03)
		else:
			AudioManager.play_3d("flashlight_click", off_ctrl.global_position, -4.0, 0.02, 0.88)
	_play_haptic_stages(off_side, [
		{"amp_start": 0.46, "amp_end": 0.32, "freq_start": 125.0, "freq_end": 115.0, "duration": 0.026, "amplitude": 0.44, "frequency": 125.0},
		{"amp_start": 0.56, "amp_end": 0.22, "freq_start": 175.0, "freq_end": 150.0, "duration": 0.036, "amplitude": 0.50, "frequency": 165.0},
	], 0.48, 0.065, 165.0)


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
	var origin := _detonator_vis.global_position if (is_instance_valid(_detonator_vis) and _detonator_vis.is_inside_tree()) else (off_ctrl.global_position if is_instance_valid(off_ctrl) else Vector3.ZERO)
	var ob := xr_origin.global_basis if is_instance_valid(xr_origin) else Basis.IDENTITY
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
		var fwd := (-xr_cam.global_basis.z).normalized() if (is_instance_valid(xr_cam) and xr_cam.is_inside_tree()) else trooper.get_facing_direction()
		launch_vel = (fwd + Vector3.UP * 0.24).normalized() * 11.5 + trooper.velocity * 0.25
	var det := trooper.throw_thermal_detonator_physical(origin, launch_vel)
	if is_instance_valid(det):
		XRManager.trigger_haptic(off_side, 0.62, 0.09, 175.0)


func force_showcase_held_detonator(armed: bool = true) -> void:
	_spawn_held_detonator()
	if armed:
		_detonator_armed = true
		if _detonator_led_mat != null:
			_detonator_led_mat.albedo_color = Color(1.0, 0.12, 0.06, 1.0)
		if is_instance_valid(_detonator_light):
			_detonator_light.visible = true
			_detonator_light.light_energy = 1.6


# ==============================================================================
# RUNTIME PHYSICS TICK
# ==============================================================================

func _input_blocked() -> bool:
	return (get_tree() != null and get_tree().paused) or (GameConfig.get("gameplay_input_blocked") == true if "gameplay_input_blocked" in GameConfig else false)


func _physics_process(delta: float) -> void:
	if trooper == null or not is_instance_valid(trooper):
		return
	_update_diegetic_gauge(delta)
	if trooper.is_dead or _input_blocked() or not is_instance_valid(dom_ctrl) or not is_instance_valid(off_ctrl):
		if _holding_detonator:
			_clear_held_detonator()
		return

	_sample_clock += delta
	_vent_slap_cd = maxf(0.0, _vent_slap_cd - delta)
	_heat_shake_cd = maxf(0.0, _heat_shake_cd - delta)
	_overheat_grace_t = maxf(0.0, _overheat_grace_t - delta)
	_two_hand_exit_grace_t = maxf(0.0, _two_hand_exit_grace_t - delta)
	_holster_swap_cd = maxf(0.0, _holster_swap_cd - delta)
	_temple_scan_cd = maxf(0.0, _temple_scan_cd - delta)

	var dom_loc: Vector3 = xr_origin.to_local(dom_ctrl.global_position) if (is_instance_valid(xr_origin) and xr_origin.is_inside_tree()) else dom_ctrl.position
	var off_loc: Vector3 = xr_origin.to_local(off_ctrl.global_position) if (is_instance_valid(xr_origin) and xr_origin.is_inside_tree()) else off_ctrl.position
	var ob: Basis = xr_origin.global_basis if (is_instance_valid(xr_origin) and xr_origin.is_inside_tree()) else Basis.IDENTITY
	var dom_vel_local_raw: Vector3 = Vector3.ZERO
	var dom_vel_world: Vector3 = Vector3.ZERO
	var off_vel_world: Vector3 = Vector3.ZERO
	if _has_prev_hands and delta > 0.0001:
		dom_vel_local_raw = (dom_loc - _prev_dom_local) / delta
		dom_vel_world = ob * dom_vel_local_raw
		off_vel_world = ob * ((off_loc - _prev_off_local) / delta)
	var vel_lp_k: float = 1.0 - exp(-18.0 * maxf(delta, 0.004))
	_smoothed_dom_vel_local = _smoothed_dom_vel_local.lerp(dom_vel_local_raw, vel_lp_k)
	_prev_dom_local = dom_loc
	_prev_off_local = off_loc
	_has_prev_hands = true
	_record_off_sample(off_loc, _sample_clock)
	# Store rig-local low-pass smoothed velocity so snap/smooth turning NEVER rotates prior samples into false reversals!
	_record_dom_vel_sample(_smoothed_dom_vel_local, _sample_clock)

	var dom_grip: bool = (dom_ctrl.get_float("grip") if dom_ctrl.has_method("get_float") else 0.0) >= GRIP_THRESHOLD
	var off_grip: bool = (off_ctrl.get_float("grip") if off_ctrl.has_method("get_float") else 0.0) >= GRIP_THRESHOLD
	var all_l := off_aim_ctrl if off_side == "left" else dom_ctrl
	var all_r := dom_ctrl if dom_side == "right" else off_aim_ctrl
	var off_trig: bool = GameConfig.is_vr_action_down("vr_grenade_arm", all_l, all_r, dom_side, TRIGGER_THRESHOLD)

	var dom_sign := 1.0 if dom_side == "right" else -1.0
	var head_pos := xr_cam.global_position if (is_instance_valid(xr_cam) and xr_cam.is_inside_tree()) else trooper.global_position + Vector3.UP * 1.62
	var head_fwd := (-xr_cam.global_basis.z) if (is_instance_valid(xr_cam) and xr_cam.is_inside_tree()) else trooper.get_facing_direction()
	var head_right := xr_cam.global_basis.x if (is_instance_valid(xr_cam) and xr_cam.is_inside_tree()) else head_fwd.cross(Vector3.UP).normalized()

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
			if is_instance_valid(_detonator_light):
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

	# 2. Physical HK-Slap Vent Cooling & Bidirectional Wrist-Shake Cooling (with post-overheat & post-2H-exit grace!)
	var hst_cool: Dictionary = trooper.get_weapon_heat_state()
	var is_ov: bool = hst_cool.get("overheated", false) == true
	var ov_prog: float = clampf(float(hst_cool.get("overheat_progress", 0.0)), 0.0, 1.0)
	if is_ov and not _was_overheated:
		_overheat_grace_t = OVERHEAT_SHAKE_GRACE_SEC
		_dom_vel_samples.clear()
		_dom_shake_sustained_t = 0.0
		_dom_shake_stroke_disp = 0.0
	_was_overheated = is_ov
	var is_2h: bool = trooper.is_vr_two_handed()
	if _was_two_handed and not is_2h:
		_two_hand_exit_grace_t = TWO_HAND_EXIT_SLAP_GRACE_SEC
	_was_two_handed = is_2h
	if not _holding_detonator:
		var heat_v: float = float(hst_cool.get("heat", 0.0))
		var hot_for_slap: bool = is_ov or heat_v >= 0.25
		var hot_for_shake: bool = is_ov or heat_v >= 0.35
		var slap_hand_pos: Vector3 = _resolved_off_hand_pos if _use_resolved_off_hand else off_ctrl.global_position
		var rel_slap_vel: Vector3 = off_vel_world - dom_vel_world
		var slap_grace: float = maxf(_overheat_grace_t, _two_hand_exit_grace_t)
		var from_forend: bool = false
		if not trooper.is_using_pistol() and "_weapon_pivot" in trooper:
			var w_piv: Variant = trooper.get("_weapon_pivot")
			if is_instance_valid(w_piv) and w_piv is Node3D and (w_piv as Node3D).is_inside_tree():
				if (w_piv as Node3D).to_local(slap_hand_pos).z < -0.19:
					from_forend = true
		if _vent_slap_cd <= 0.0 and not from_forend and evaluate_vent_slap(slap_hand_pos, _get_vent_world_pos(), rel_slap_vel, hot_for_slap, is_2h, off_grip, slap_grace):
			var cool_res: String = trooper.try_cooling_flush()
			if cool_res != "none":
				_vent_slap_cd = VENT_SLAP_COOLDOWN
				_vent_slap_slam_t = 0.16
				_trigger_cool_haptics(cool_res, true)
		elif _heat_shake_cd <= 0.0:
			var dom_loc_spd: float = _smoothed_dom_vel_local.length()
			var recent_opp_vel_loc: Vector3 = _find_recent_opposite_dom_vel(_smoothed_dom_vel_local, _sample_clock)
			if recent_opp_vel_loc != Vector3.ZERO and dom_loc_spd >= HEAT_SHAKE_MIN_SPEED:
				_dom_shake_sustained_t += delta
				_dom_shake_stroke_disp += dom_loc_spd * delta
			else:
				_dom_shake_sustained_t = 0.0
				_dom_shake_stroke_disp = 0.0
			var sustained_stroke: bool = _dom_shake_sustained_t >= HEAT_SHAKE_MIN_STROKE_SEC and _dom_shake_stroke_disp >= HEAT_SHAKE_MIN_STROKE_DISP
			# Suppress shake-to-fail while overheated until needle nears the Blue Active-Cool window!
			var shake_ov_locked: bool = is_ov and ov_prog > (TrooperController.COOL_BLUE_MAX + 0.06)
			var eff_shake_grace: float = maxf(_overheat_grace_t, 0.05 if shake_ov_locked else 0.0)
			if sustained_stroke and evaluate_heat_shake(dom_loc_spd, hot_for_shake, _smoothed_dom_vel_local, recent_opp_vel_loc, eff_shake_grace):
				var cool_res2: String = trooper.try_cooling_flush()
				if cool_res2 != "none":
					_heat_shake_cd = HEAT_SHAKE_COOLDOWN
					_vent_slap_slam_t = 0.14
					_dom_vel_samples.clear()
					_dom_shake_sustained_t = 0.0
					_dom_shake_stroke_disp = 0.0
					_trigger_cool_haptics(cool_res2, false)
	else:
		_dom_shake_sustained_t = 0.0
		_dom_shake_stroke_disp = 0.0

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
	# 100% mechanical latch / bolt-lock multi-tap haptic patterns (NO prolonged high-pitched electronic buzzes!)
	match cool_res:
		"gold":
			var gold_stages: Array = [
				{"amp_start": 0.62, "amp_end": 0.50, "freq_start": 125.0, "freq_end": 125.0, "duration": 0.022, "amplitude": 0.60, "frequency": 125.0},
				{"amp_start": 0.0, "amp_end": 0.0, "freq_start": 0.0, "freq_end": 0.0, "duration": 0.024, "amplitude": 0.0, "frequency": 0.0},
				{"amp_start": 0.72, "amp_end": 0.56, "freq_start": 150.0, "freq_end": 150.0, "duration": 0.022, "amplitude": 0.68, "frequency": 150.0},
				{"amp_start": 0.0, "amp_end": 0.0, "freq_start": 0.0, "freq_end": 0.0, "duration": 0.022, "amplitude": 0.0, "frequency": 0.0},
				{"amp_start": 0.84, "amp_end": 0.44, "freq_start": 168.0, "freq_end": 135.0, "duration": 0.030, "amplitude": 0.78, "frequency": 165.0},
			]
			_play_haptic_stages(dom_side, gold_stages, 0.74, 0.06, 155.0)
			if dual_hand:
				_play_haptic_stages(off_side, gold_stages, 0.64, 0.055, 145.0)
		"blue":
			var blue_stages: Array = [
				{"amp_start": 0.56, "amp_end": 0.42, "freq_start": 115.0, "freq_end": 115.0, "duration": 0.024, "amplitude": 0.52, "frequency": 115.0},
				{"amp_start": 0.0, "amp_end": 0.0, "freq_start": 0.0, "freq_end": 0.0, "duration": 0.030, "amplitude": 0.0, "frequency": 0.0},
				{"amp_start": 0.66, "amp_end": 0.36, "freq_start": 148.0, "freq_end": 132.0, "duration": 0.028, "amplitude": 0.60, "frequency": 145.0},
			]
			_play_haptic_stages(dom_side, blue_stages, 0.56, 0.055, 140.0)
			if dual_hand:
				_play_haptic_stages(off_side, blue_stages, 0.48, 0.05, 135.0)
		"manual":
			_play_haptic_stages(dom_side, [
				{"amp_start": 0.38, "amp_end": 0.16, "freq_start": 108.0, "freq_end": 90.0, "duration": 0.032, "amplitude": 0.34, "frequency": 105.0},
			], 0.34, 0.035, 105.0)
			if dual_hand:
				XRManager.trigger_haptic(off_side, 0.30, 0.032, 102.0)
		"fail":
			var jam_stages: Array = [
				{"amp_start": 0.72, "amp_end": 0.48, "freq_start": 74.0, "freq_end": 62.0, "duration": 0.075, "amplitude": 0.68, "frequency": 72.0},
				{"amp_start": 0.44, "amp_end": 0.14, "freq_start": 60.0, "freq_end": 52.0, "duration": 0.055, "amplitude": 0.38, "frequency": 58.0},
			]
			_play_haptic_stages(dom_side, jam_stages, 0.68, 0.12, 72.0)
			if dual_hand:
				_play_haptic_stages(off_side, jam_stages, 0.54, 0.10, 72.0)


func _get_vent_world_pos() -> Vector3:
	if _vent_shroud_pivot != null and is_instance_valid(_vent_shroud_pivot) and _vent_shroud_pivot.is_inside_tree():
		return _vent_shroud_pivot.global_position
	if _gauge_root != null and is_instance_valid(_gauge_root) and _gauge_root.is_inside_tree():
		return _gauge_root.global_position
	var pivot_raw: Variant = trooper.get("_weapon_pivot") if (is_instance_valid(trooper) and "_weapon_pivot" in trooper) else null
	var pivot: Node3D = pivot_raw as Node3D if is_instance_valid(pivot_raw) else null
	if pivot != null and pivot.is_inside_tree():
		var off: Vector3 = Vector3(0.0, 0.10, -0.10) if trooper.is_using_pistol() else Vector3(0.0, 0.12, -0.18)
		return pivot.global_transform * off
	return dom_ctrl.global_position if is_instance_valid(dom_ctrl) else Vector3.ZERO


func _record_dom_vel_sample(vel_local: Vector3, t: float) -> void:
	_dom_vel_samples.append({"t": t, "vel": vel_local})
	while _dom_vel_samples.size() > 2 and (t - float(_dom_vel_samples[0]["t"])) > HEAT_SHAKE_REVERSAL_WINDOW_SEC:
		_dom_vel_samples.remove_at(0)


func _find_recent_opposite_dom_vel(cur_vel: Vector3, t_now: float) -> Vector3:
	var cur_spd: float = cur_vel.length()
	if cur_spd < HEAT_SHAKE_MIN_SPEED:
		return Vector3.ZERO
	var cur_dir: Vector3 = cur_vel / cur_spd
	var best_vel: Vector3 = Vector3.ZERO
	var best_spd: float = 0.0
	for s in _dom_vel_samples:
		var age: float = t_now - float(s["t"])
		if age < 0.024 or age > HEAT_SHAKE_REVERSAL_WINDOW_SEC:
			continue
		var v: Vector3 = s["vel"] as Vector3
		var spd: float = v.length()
		if spd < HEAT_SHAKE_MIN_SPEED * 0.72:
			continue
		if (v / spd).dot(cur_dir) < HEAT_SHAKE_REVERSAL_DOT and spd > best_spd:
			best_spd = spd
			best_vel = v
	return best_vel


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
	if not is_instance_valid(node):
		return
	node.add_to_group("fpv_visible")
	if node is GeometryInstance3D:
		(node as GeometryInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	for raw_ch: Variant in node.get_children():
		if is_instance_valid(raw_ch) and raw_ch is Node:
			_mark_fpv_no_shadow(raw_ch as Node)
