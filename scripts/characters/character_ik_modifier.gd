class_name CharacterIKModifier
extends SkeletonModifier3D
## Triple-A Procedural Character IK, Locomotion Dynamics & Lightsaber Form Modifier (v1.30.0).
##
## Runs cleanly between RagdollRecoverBlend and HitReactionModifier/PistolStanceModifier/RobeClothModifier:
##   1. Analytical 2-Bone Foot-IK on stairs, slopes and rubble (pelvis drop + Law-of-Cosines thigh/knee
##      bend + floor-normal ankle tilt, active when grounded and LOD tier == 0).
##   2. Procedural Look-At across Spine2 / Neck / Head tracking combat targets or camera look point
##      (clamped +/-52 deg yaw, +/-28 deg pitch, zero owl-neck twist behind back).
##   3. Upper-Body Aim Pitch (+/-32 deg for Troopers tracking vertical threats) & Athletic Turn/Strafe Lean.
##   4. (v1.30.0 A2) Start Launch-Lean, Braking Stop-Plant, 180 deg Banked Cut-Pivot, and Stationary
##      Turn-in-Place Foot-Shuffle Step Arc + Hips Counter-Twist.
##   5. (v1.30.0 A3) Organic Chest & Shoulder Breathing Motion (0.22 Hz calm -> 0.55 Hz combat).
##   6. (v1.30.0 A4) 4 Canon Lightsaber Form Stances (Soresu, Djem So, Ataru, Niman) & Active Blade
##      Clash-Lockup Two-Handed Struggle Pose with 18 Hz Plasma Tremor.

const FOOT_RAY_UP := 0.46
const FOOT_RAY_DOWN := 0.42
const FOOT_SOLE_HEIGHT := 0.085
const MAX_HIPS_DROP := 0.28
const MAX_FOOT_LIFT := 0.30
const MAX_ANKLE_TILT_RAD := 0.42 # ~24 deg

const MAX_LOOK_YAW_RAD := 0.907   # 52 deg
const MAX_LOOK_PITCH_RAD := 0.488 # 28 deg
const MAX_AIM_PITCH_RAD := 0.558  # 32 deg
const MAX_LEAN_ROLL_RAD := 0.175  # 10 deg
const MAX_LEAN_PITCH_RAD := 0.122 # 7 deg

const TIP_STEP_THRESHOLD_RAD := 0.663 # ~38 deg before launching foot-shuffle step arc
const TIP_STEP_DURATION := 0.26

@export var foot_ik_enabled: bool = true
@export var look_at_enabled: bool = true
@export var lean_enabled: bool = true

var owner_body: CharacterBody3D = null
var lod_tier: int = 0

var _has_look_target: bool = false
var _look_target_world: Vector3 = Vector3.ZERO
var _target_aim_pitch: float = 0.0
var _target_lean_roll: float = 0.0
var _target_lean_pitch: float = 0.0
var _is_grounded: bool = true
var _suppressed: bool = false

# Smoothed runtime state
var _cur_look_yaw: float = 0.0
var _cur_look_pitch: float = 0.0
var _cur_aim_pitch: float = 0.0
var _cur_lean_roll: float = 0.0
var _cur_lean_pitch: float = 0.0
var _cur_hips_drop: float = 0.0
var _cur_foot_l_y: float = 0.0
var _cur_foot_r_y: float = 0.0
var _cur_foot_l_normal: Vector3 = Vector3.UP
var _cur_foot_r_normal: Vector3 = Vector3.UP
var _foot_ray_accum: float = 0.0

# v1.30.0 A2 — Start / Stop / 180 deg Pivot / Turn-in-Place Locomotion Dynamics
var _prev_horiz_vel: Vector3 = Vector3.ZERO
var _dyn_start_lean: float = 0.0
var _dyn_stop_brace: float = 0.0
var _dyn_pivot_weight: float = 0.0
var _dyn_pivot_sign: float = 1.0
var _dyn_mode: String = "idle"
var _tip_initialized: bool = false
var _tip_anchor_yaw: float = 0.0
var _tip_hips_counter_yaw: float = 0.0
var _tip_step_t: float = 0.0
var _tip_step_active: bool = false
var _tip_step_right: bool = true
var _tip_step_count: int = 0

# v1.30.0 A3 — Organic Chest/Shoulder Breathing
var _breath_phase: float = 0.0
var _breath_rate_hz: float = 0.22
var _breath_intensity: float = 0.0

# v1.30.0 A4 — Canon Lightsaber Form Stances & Active Blade Clash-Lockup Struggle
var _saber_form: String = ""
var _saber_form_weight: float = 0.0
var _cur_saber_form_weight: float = 0.0
var _clash_lockup_ratio: float = 0.0
var _cur_clash_weight: float = 0.0
var _clash_tremor_time: float = 0.0

# v1.31.0 N1 — Contextual Environment & Hand-IK (Wall-Touch, Cover Shoulder-Brace, 3-Point Hard-Landing Plant)
var _wall_probe_accum: float = 0.0
var _wall_touch_side: int = 0 # -1 = right wall, +1 = left wall
var _wall_touch_target: float = 0.0
var _cur_wall_touch_weight: float = 0.0
var _wall_touch_override_side: int = 0
var _wall_touch_override_w: float = -1.0
var _cover_brace_target: float = 0.0
var _cover_brace_side: float = 1.0
var _cover_brace_low: bool = false
var _cur_cover_brace_weight: float = 0.0
var _hard_land_t: float = 0.0
var _hard_land_dur: float = 0.42
var _hard_land_strength: float = 0.0

# v1.31.0 N2 — Holster/Draw Reach Arc, Interruptible Form Flourishes & AI Squad Leader Tactical Hand-Signals
var _holster_reach_t: float = 0.0
var _holster_reach_dur: float = 0.36
var _holster_is_drawing: bool = true
var _flourish_form: String = ""
var _flourish_t: float = 0.0
var _flourish_dur: float = 0.72
var _squad_signal: String = ""
var _squad_signal_t: float = 0.0
var _squad_signal_dur: float = 1.05
var _weapon_swap_reach_t: float = 0.0
var _weapon_swap_to_pistol: bool = false

# v1.31.0 N3 — Directional IK Blade Deflect & Low-HP Wounded Stance (< 25% HP)
var _dir_deflect_t: float = 0.0
var _dir_deflect_dur: float = 0.26
var _dir_deflect_side: float = 0.0
var _dir_deflect_elev: float = 0.0
var _dir_deflect_perfect: bool = false
var _wounded_target: float = 0.0
var _cur_wounded_weight: float = 0.0

var _cached_skel_id: int = 0
var _hips_idx: int = -1
var _spine_idx: int = -1
var _spine1_idx: int = -1
var _spine2_idx: int = -1
var _neck_idx: int = -1
var _head_idx: int = -1
var _l_shoulder_idx: int = -1
var _l_arm_idx: int = -1
var _l_forearm_idx: int = -1
var _r_shoulder_idx: int = -1
var _r_arm_idx: int = -1
var _r_forearm_idx: int = -1
var _l_upleg_idx: int = -1
var _l_leg_idx: int = -1
var _l_foot_idx: int = -1
var _r_upleg_idx: int = -1
var _r_leg_idx: int = -1
var _r_foot_idx: int = -1
var _l_thigh_len: float = 0.42
var _l_shin_len: float = 0.42
var _r_thigh_len: float = 0.42
var _r_shin_len: float = 0.42


func setup(body: CharacterBody3D) -> void:
	owner_body = body
	_tip_initialized = false


func update_ik_inputs(
	look_target_world: Vector3,
	has_look_target: bool,
	aim_pitch_rad: float,
	lean_roll_rad: float,
	lean_pitch_rad: float,
	grounded: bool,
	suppressed: bool = false,
	p_lod_tier: int = 0
) -> void:
	_look_target_world = look_target_world
	_has_look_target = has_look_target
	_target_aim_pitch = clampf(aim_pitch_rad, -MAX_AIM_PITCH_RAD, MAX_AIM_PITCH_RAD)
	_target_lean_roll = clampf(lean_roll_rad, -MAX_LEAN_ROLL_RAD, MAX_LEAN_ROLL_RAD)
	_target_lean_pitch = clampf(lean_pitch_rad, -MAX_LEAN_PITCH_RAD, MAX_LEAN_PITCH_RAD)
	_is_grounded = grounded
	_suppressed = suppressed
	lod_tier = p_lod_tier


## v1.30.0 A2/A3: Feeds ground locomotion velocity, facing & combat intensity for Start/Stop/Pivot/Turn-in-Place & breathing.
func update_locomotion_dynamics(
	velocity_world: Vector3,
	facing_world: Vector3,
	grounded: bool,
	delta: float,
	combat_intensity: float = 0.0
) -> void:
	var dt := clampf(delta, 0.004, 0.05)
	_breath_intensity = clampf(combat_intensity, 0.0, 1.0)
	_breath_rate_hz = lerpf(0.22, 0.55, _breath_intensity)

	var h_vel := Vector3(velocity_world.x, 0.0, velocity_world.z)
	var hs := h_vel.length()
	var prev_hs := _prev_horiz_vel.length()
	var fwd := Vector3(facing_world.x, 0.0, facing_world.z)
	if fwd.length_squared() < 0.0001:
		fwd = Vector3.FORWARD
	else:
		fwd = fwd.normalized()
	var right := fwd.cross(Vector3.UP).normalized()

	var accel_vec := (h_vel - _prev_horiz_vel) / dt
	var accel_fwd := accel_vec.dot(fwd)
	_prev_horiz_vel = h_vel

	var target_start := 0.0
	var target_stop := 0.0
	var target_pivot := 0.0
	var body_yaw := atan2(-fwd.x, -fwd.z)

	if not _tip_initialized:
		_tip_initialized = true
		_tip_anchor_yaw = body_yaw

	if not grounded or _suppressed:
		_dyn_mode = "air" if not grounded else "suppressed"
		_tip_anchor_yaw = body_yaw
		_tip_step_active = false
		_tip_step_t = 0.0
		_tip_hips_counter_yaw = lerpf(_tip_hips_counter_yaw, 0.0, minf(1.0, dt * 12.0))
	elif hs > 0.35:
		_tip_anchor_yaw = body_yaw
		_tip_step_active = false
		_tip_step_t = 0.0
		_tip_hips_counter_yaw = lerpf(_tip_hips_counter_yaw, 0.0, minf(1.0, dt * 14.0))
		var vel_dir := h_vel / hs
		var oppose := vel_dir.dot(fwd)
		if hs > 2.0 and oppose < -0.22:
			# 180 deg athletic cut-pivot banking!
			target_pivot = clampf((-oppose - 0.22) / 0.78, 0.0, 1.0)
			_dyn_pivot_sign = 1.0 if vel_dir.dot(right) >= 0.0 else -1.0
			_dyn_mode = "pivot"
		elif accel_fwd > 2.6 and prev_hs < 2.2:
			# Acceleration launch lean!
			target_start = clampf((accel_fwd - 2.6) / 10.0, 0.0, 1.0)
			_dyn_mode = "start"
		elif accel_fwd < -3.0 and prev_hs > 1.8:
			# Braking stop-plant settle!
			target_stop = clampf((-accel_fwd - 3.0) / 11.0, 0.0, 1.0)
			_dyn_mode = "stop"
		else:
			_dyn_mode = "cruise"
	else:
		# Stationary: detect braking settle tail OR Turn-in-Place foot shuffle choreography
		if prev_hs > 1.2:
			target_stop = clampf(prev_hs / 5.5, 0.25, 1.0)
			_dyn_mode = "stop"
		else:
			var yaw_diff := wrapf(body_yaw - _tip_anchor_yaw, -PI, PI)
			if _tip_step_active:
				_tip_step_t += dt / TIP_STEP_DURATION
				var smooth_u := clampf(_tip_step_t, 0.0, 1.0)
				_tip_anchor_yaw = lerp_angle(_tip_anchor_yaw, body_yaw, minf(1.0, dt * 11.5))
				_tip_hips_counter_yaw = wrapf(_tip_anchor_yaw - body_yaw, -0.65, 0.65)
				_dyn_mode = "turn_in_place"
				if smooth_u >= 1.0:
					_tip_step_active = false
					_tip_step_t = 0.0
					_tip_anchor_yaw = body_yaw
			else:
				if absf(yaw_diff) >= TIP_STEP_THRESHOLD_RAD:
					_tip_step_active = true
					_tip_step_t = 0.0
					_tip_step_right = yaw_diff < 0.0
					_tip_step_count += 1
					_dyn_mode = "turn_in_place"
				else:
					_tip_hips_counter_yaw = lerpf(_tip_hips_counter_yaw, clampf(-yaw_diff, -0.58, 0.58), minf(1.0, dt * 10.0))
					_dyn_mode = "turn_in_place" if absf(yaw_diff) > 0.12 else "idle"

	_dyn_start_lean = lerpf(_dyn_start_lean, target_start, minf(1.0, dt * (12.0 if target_start > _dyn_start_lean else 6.5)))
	_dyn_stop_brace = lerpf(_dyn_stop_brace, target_stop, minf(1.0, dt * (13.0 if target_stop > _dyn_stop_brace else 5.5)))
	_dyn_pivot_weight = lerpf(_dyn_pivot_weight, target_pivot, minf(1.0, dt * (14.0 if target_pivot > _dyn_pivot_weight else 6.0)))


## v1.30.0 A4: Maps canon Jedi blade color to Lightsaber Form ("soresu", "djem_so", "ataru", "niman").
static func resolve_lightsaber_form(blade_color_id: String) -> String:
	var c := blade_color_id.to_lower()
	if c in ["red", "orange", "yellow"]:
		return "djem_so"
	if c == "green":
		return "ataru"
	if c in ["purple", "magenta"]:
		return "niman"
	return "soresu"


## v1.30.0 A4: Sets active Jedi Lightsaber Form stance & blade Clash-Lockup struggle intensity.
func update_jedi_combat_pose(form_id: String, form_weight: float, clash_lockup_ratio: float) -> void:
	_saber_form = form_id
	_saber_form_weight = clampf(form_weight, 0.0, 1.0)
	_clash_lockup_ratio = clampf(clash_lockup_ratio, 0.0, 1.0)


## v1.31.0 N1: Clone cover shoulder-brace lean.
func update_cover_brace(in_cover: bool, lateral_sign: float = 1.0, low_cover: bool = false) -> void:
	_cover_brace_target = 1.0 if in_cover else 0.0
	_cover_brace_side = 1.0 if lateral_sign >= 0.0 else -1.0
	_cover_brace_low = low_cover


## v1.31.0 N1: Jedi high-drop 3-point Hard-Landing Hand-Plant impulse.
func trigger_hard_landing_plant(intensity: float = 1.0) -> void:
	_hard_land_strength = clampf(intensity, 0.35, 1.0)
	_hard_land_dur = lerpf(0.34, 0.48, _hard_land_strength)
	_hard_land_t = _hard_land_dur


## v1.31.0 N1: Deterministic wall-touch override for testing/cinematics (pass weight < 0 to return to live raycast).
func set_wall_touch_override(side: int, weight: float) -> void:
	_wall_touch_override_side = clampi(side, -1, 1)
	_wall_touch_override_w = weight


## v1.31.0 N2: Jedi reach-to-hip lightsaber draw / belt holster arc.
func trigger_saber_holster_reach(drawing: bool) -> void:
	_holster_is_drawing = drawing
	_holster_reach_dur = 0.36
	_holster_reach_t = _holster_reach_dur
	_flourish_t = 0.0


## v1.31.0 N2: Interruptible canon Form-specific lightsaber flourish (Soresu/Djem So/Ataru/Niman).
func trigger_saber_flourish(form_id: String = "soresu") -> void:
	_flourish_form = form_id if not form_id.is_empty() else "soresu"
	_flourish_dur = 0.72
	_flourish_t = _flourish_dur


func cancel_flourish() -> void:
	_flourish_t = 0.0


## v1.31.0 N2: Clone DC-15S back-sling <-> DC-17 hip holster weapon swap reach IK.
func trigger_weapon_swap_reach(to_pistol: bool) -> void:
	_weapon_swap_to_pistol = to_pistol
	_weapon_swap_reach_t = 0.28


## v1.31.0 N2: AI Squad Leader upper-body tactical hand-signals ("advance", "take_cover", "jedi_spotted").
func trigger_squad_signal(signal_kind: String) -> void:
	var norm := signal_kind.strip_edges().to_lower()
	if not (norm in ["advance", "take_cover", "jedi_spotted"]):
		norm = "advance"
	_squad_signal = norm
	_squad_signal_dur = 1.05
	_squad_signal_t = _squad_signal_dur


## v1.31.0 N3: Directional IK Blade Deflect rotating saber arms toward incoming bolt elevation & side!
func trigger_directional_deflect(incoming_world_dir: Vector3, is_perfect: bool = false) -> void:
	var skel := get_skeleton()
	var local_dir := incoming_world_dir.normalized() if incoming_world_dir.length_squared() > 0.0001 else Vector3.FORWARD
	if skel != null and skel.is_inside_tree():
		local_dir = (skel.global_basis.orthonormalized().transposed() * local_dir).normalized()
	_dir_deflect_side = clampf(local_dir.x, -1.0, 1.0)
	_dir_deflect_elev = clampf(local_dir.y, -0.75, 0.85)
	_dir_deflect_perfect = is_perfect
	_dir_deflect_dur = 0.28 if is_perfect else 0.22
	_dir_deflect_t = _dir_deflect_dur
	_flourish_t = 0.0


## v1.31.0 N3: Low-HP Wounded Stance (< 25% HP protective crouch + rib guard + heavier breathing).
func update_wounded_state(hp_ratio: float) -> void:
	if hp_ratio >= 0.25 or hp_ratio <= 0.0:
		_wounded_target = 0.0
	else:
		_wounded_target = clampf((0.25 - hp_ratio) / 0.14, 0.25, 1.0)


func get_v1310_ik_state() -> Dictionary:
	return {
		"wall_touch_weight": _cur_wall_touch_weight,
		"wall_touch_side": _wall_touch_side,
		"cover_brace_weight": _cur_cover_brace_weight,
		"hard_land_t": _hard_land_t,
		"holster_reach_t": _holster_reach_t,
		"flourish_form": _flourish_form,
		"flourish_t": _flourish_t,
		"squad_signal": _squad_signal,
		"squad_signal_t": _squad_signal_t,
		"weapon_swap_reach_t": _weapon_swap_reach_t,
		"directional_deflect_t": _dir_deflect_t,
		"directional_deflect_vec": Vector2(_dir_deflect_side, _dir_deflect_elev),
		"wounded_weight": _cur_wounded_weight,
	}


func get_hips_ik_offset() -> float:
	return _cur_hips_drop


func get_last_foot_offsets() -> Vector2:
	return Vector2(_cur_foot_l_y, _cur_foot_r_y)


func get_look_angles_deg() -> Vector2:
	return Vector2(rad_to_deg(_cur_look_yaw), rad_to_deg(_cur_look_pitch))


func get_lean_deg() -> Vector2:
	return Vector2(rad_to_deg(_cur_lean_roll), rad_to_deg(_cur_lean_pitch))


func get_aim_pitch_deg() -> float:
	return rad_to_deg(_cur_aim_pitch)


func get_locomotion_dynamics_state() -> Dictionary:
	return {
		"mode": _dyn_mode,
		"start_lean": _dyn_start_lean,
		"stop_brace": _dyn_stop_brace,
		"pivot_weight": _dyn_pivot_weight,
		"turn_in_place_step": _tip_step_active,
		"turn_in_place_count": _tip_step_count,
		"hips_counter_yaw_deg": rad_to_deg(_tip_hips_counter_yaw),
		"breath_rate_hz": _breath_rate_hz,
	}


func get_jedi_combat_pose_state() -> Dictionary:
	return {
		"form": _saber_form,
		"form_weight": _cur_saber_form_weight,
		"clash_weight": _cur_clash_weight,
	}


func _cache_bones(skel: Skeleton3D) -> void:
	var sid := skel.get_instance_id()
	if sid == _cached_skel_id:
		return
	_cached_skel_id = sid
	_hips_idx = skel.find_bone("Hips")
	_spine_idx = skel.find_bone("Spine")
	_spine1_idx = skel.find_bone("Spine1")
	_spine2_idx = skel.find_bone("Spine2")
	_neck_idx = skel.find_bone("Neck")
	_head_idx = skel.find_bone("Head")
	_l_shoulder_idx = skel.find_bone("LeftShoulder")
	_l_arm_idx = skel.find_bone("LeftArm")
	_l_forearm_idx = skel.find_bone("LeftForeArm")
	_r_shoulder_idx = skel.find_bone("RightShoulder")
	_r_arm_idx = skel.find_bone("RightArm")
	_r_forearm_idx = skel.find_bone("RightForeArm")
	_l_upleg_idx = skel.find_bone("LeftUpLeg")
	_l_leg_idx = skel.find_bone("LeftLeg")
	_l_foot_idx = skel.find_bone("LeftFoot")
	_r_upleg_idx = skel.find_bone("RightUpLeg")
	_r_leg_idx = skel.find_bone("RightLeg")
	_r_foot_idx = skel.find_bone("RightFoot")
	if _l_upleg_idx >= 0 and _l_leg_idx >= 0 and _l_foot_idx >= 0:
		var lu := skel.get_bone_global_rest(_l_upleg_idx).origin
		var ll := skel.get_bone_global_rest(_l_leg_idx).origin
		var lf := skel.get_bone_global_rest(_l_foot_idx).origin
		_l_thigh_len = maxf(lu.distance_to(ll), 0.25)
		_l_shin_len = maxf(ll.distance_to(lf), 0.25)
	if _r_upleg_idx >= 0 and _r_leg_idx >= 0 and _r_foot_idx >= 0:
		var ru := skel.get_bone_global_rest(_r_upleg_idx).origin
		var rl := skel.get_bone_global_rest(_r_leg_idx).origin
		var rf := skel.get_bone_global_rest(_r_foot_idx).origin
		_r_thigh_len = maxf(ru.distance_to(rl), 0.25)
		_r_shin_len = maxf(rl.distance_to(rf), 0.25)


func _process_modification_with_delta(delta: float) -> void:
	var skel := get_skeleton()
	if skel == null:
		return
	if owner_body != null and is_instance_valid(owner_body):
		if bool(owner_body.get("is_dead")) or (owner_body.has_method("is_ragdoll_active") and bool(owner_body.call("is_ragdoll_active"))):
			return
	_cache_bones(skel)
	var dt := clampf(delta, 0.0, 0.05)
	var k_fast := 1.0 - exp(-13.0 * dt) if dt > 0.0 else 1.0
	var k_med := 1.0 - exp(-9.5 * dt) if dt > 0.0 else 1.0

	_breath_phase = fmod(_breath_phase + dt * (_breath_rate_hz + 0.18 * _cur_wounded_weight) * TAU, TAU)
	_clash_tremor_time += dt
	_hard_land_t = maxf(0.0, _hard_land_t - dt)
	_holster_reach_t = maxf(0.0, _holster_reach_t - dt)
	_flourish_t = maxf(0.0, _flourish_t - dt)
	_squad_signal_t = maxf(0.0, _squad_signal_t - dt)
	_weapon_swap_reach_t = maxf(0.0, _weapon_swap_reach_t - dt)
	_dir_deflect_t = maxf(0.0, _dir_deflect_t - dt)
	_cur_wounded_weight = lerpf(_cur_wounded_weight, 0.0 if _suppressed else _wounded_target, k_med)
	_cur_cover_brace_weight = lerpf(_cur_cover_brace_weight, 0.0 if _suppressed else _cover_brace_target, k_med)
	_update_wall_touch_probe(skel, dt)

	var desired_yaw := 0.0
	var desired_pitch := 0.0
	if not _suppressed and look_at_enabled and _has_look_target and _head_idx >= 0:
		var head_world := skel.global_transform * skel.get_bone_global_pose(_head_idx).origin
		var to_t_world := _look_target_world - head_world
		if to_t_world.length_squared() > 0.04:
			var skel_inv_basis := skel.global_basis.orthonormalized().transposed()
			var local_dir := (skel_inv_basis * to_t_world).normalized()
			if local_dir.z > -0.15:
				var front_fade := clampf((local_dir.z + 0.15) / 0.45, 0.0, 1.0)
				desired_yaw = clampf(atan2(local_dir.x, maxf(local_dir.z, 0.12)), -MAX_LOOK_YAW_RAD, MAX_LOOK_YAW_RAD) * front_fade
				desired_pitch = clampf(asin(clampf(-local_dir.y, -0.75, 0.75)), -MAX_LOOK_PITCH_RAD, MAX_LOOK_PITCH_RAD) * front_fade

	# Fold A2 Start/Stop/Pivot dynamics smoothly into torso lean
	var dyn_pitch := _dyn_start_lean * 0.11 - _dyn_stop_brace * 0.095
	var dyn_roll := _dyn_pivot_weight * _dyn_pivot_sign * 0.14
	var desired_aim := 0.0 if _suppressed else _target_aim_pitch
	var desired_roll := 0.0 if (_suppressed or not lean_enabled) else clampf(_target_lean_roll + dyn_roll, -0.24, 0.24)
	var desired_lpitch := 0.0 if (_suppressed or not lean_enabled) else clampf(_target_lean_pitch + dyn_pitch, -0.18, 0.20)

	_cur_look_yaw = lerpf(_cur_look_yaw, desired_yaw, k_med)
	_cur_look_pitch = lerpf(_cur_look_pitch, desired_pitch, k_med)
	_cur_aim_pitch = lerpf(_cur_aim_pitch, desired_aim, k_fast)
	_cur_lean_roll = lerpf(_cur_lean_roll, desired_roll, k_med)
	_cur_lean_pitch = lerpf(_cur_lean_pitch, desired_lpitch, k_med)
	_cur_saber_form_weight = lerpf(_cur_saber_form_weight, 0.0 if _suppressed else _saber_form_weight, k_med)
	_cur_clash_weight = lerpf(_cur_clash_weight, _clash_lockup_ratio, minf(1.0, dt * 18.0) if dt > 0.0 else 1.0)

	# 1. Analytical 2-Bone Foot-IK (stairs, slopes, rubble) + A2 Start/Stop/Pivot crouch settle
	var foot_active := foot_ik_enabled and not _suppressed and _is_grounded and lod_tier == 0 and owner_body != null and is_instance_valid(owner_body)
	var target_l_y := 0.0
	var target_r_y := 0.0
	var target_l_n := Vector3.UP
	var target_r_n := Vector3.UP
	if foot_active and _l_foot_idx >= 0 and _r_foot_idx >= 0:
		var world := skel.get_world_3d()
		if world != null and world.direct_space_state != null:
			var l_res := _probe_foot_ground(skel, world.direct_space_state, _l_foot_idx)
			var r_res := _probe_foot_ground(skel, world.direct_space_state, _r_foot_idx)
			target_l_y = float(l_res["offset_y"])
			target_r_y = float(r_res["offset_y"])
			target_l_n = l_res["normal"] as Vector3
			target_r_n = r_res["normal"] as Vector3

	_cur_foot_l_y = lerpf(_cur_foot_l_y, target_l_y, k_fast)
	_cur_foot_r_y = lerpf(_cur_foot_r_y, target_r_y, k_fast)
	_cur_foot_l_normal = _cur_foot_l_normal.lerp(target_l_n, k_med).normalized()
	_cur_foot_r_normal = _cur_foot_r_normal.lerp(target_r_n, k_med).normalized()

	var dyn_hips_dip := -(0.025 * _dyn_start_lean + 0.032 * _dyn_stop_brace + 0.042 * _dyn_pivot_weight)
	if _saber_form == "ataru" and _cur_saber_form_weight > 0.02:
		dyn_hips_dip -= 0.032 * _cur_saber_form_weight
	if _hard_land_t > 0.0 and not _suppressed:
		var hl_u := clampf(_hard_land_t / maxf(_hard_land_dur, 0.01), 0.0, 1.0)
		dyn_hips_dip -= sin(hl_u * PI) * 0.16 * _hard_land_strength
	if _cur_wounded_weight > 0.02 and not _suppressed:
		dyn_hips_dip -= 0.055 * _cur_wounded_weight
	var target_hips_drop := clampf(minf(minf(_cur_foot_l_y, _cur_foot_r_y), 0.0) + (0.0 if _suppressed else dyn_hips_dip), -MAX_HIPS_DROP, 0.0)
	_cur_hips_drop = lerpf(_cur_hips_drop, target_hips_drop, k_fast)

	# Apply Hips vertical settle + A2 Turn-in-Place hips counter-twist
	if _hips_idx >= 0:
		if absf(_cur_hips_drop) > 0.002:
			var h_pos := skel.get_bone_pose_position(_hips_idx)
			var skel_off := Vector3(0.0, _cur_hips_drop, 0.0)
			var hips_parent := skel.get_bone_parent(_hips_idx)
			var local_off := skel_off
			if hips_parent >= 0:
				local_off = skel.get_bone_global_pose(hips_parent).basis.orthonormalized().transposed() * skel_off
			skel.set_bone_pose_position(_hips_idx, h_pos + local_off)
			skel.force_update_bone_child_transform(_hips_idx)
		if not _suppressed and absf(_tip_hips_counter_yaw) > 0.015:
			_apply_skel_space_delta_rot(skel, _hips_idx, _euler_to_quat(Vector3(0.0, _tip_hips_counter_yaw * 0.65, 0.0)))

	# Apply 2-bone analytical knee bend for Foot-IK + A2 Turn-in-Place foot-shuffle lift arc!
	var step_arc := sin(clampf(_tip_step_t, 0.0, 1.0) * PI) * 0.115 if (_tip_step_active and not _suppressed) else 0.0
	var lift_l := clampf(_cur_foot_l_y - _cur_hips_drop + (step_arc if not _tip_step_right else 0.0), 0.0, MAX_FOOT_LIFT)
	var lift_r := clampf(_cur_foot_r_y - _cur_hips_drop + (step_arc if _tip_step_right else 0.0), 0.0, MAX_FOOT_LIFT)
	if lift_l > 0.008 and _l_upleg_idx >= 0 and _l_leg_idx >= 0:
		_apply_two_bone_leg_lift(skel, _l_upleg_idx, _l_leg_idx, _l_foot_idx, _l_thigh_len, _l_shin_len, lift_l, _cur_foot_l_normal)
	elif foot_active and _l_foot_idx >= 0 and _cur_foot_l_normal.dot(Vector3.UP) < 0.996:
		_apply_ankle_slope_tilt(skel, _l_foot_idx, _cur_foot_l_normal)

	if lift_r > 0.008 and _r_upleg_idx >= 0 and _r_leg_idx >= 0:
		_apply_two_bone_leg_lift(skel, _r_upleg_idx, _r_leg_idx, _r_foot_idx, _r_thigh_len, _r_shin_len, lift_r, _cur_foot_r_normal)
	elif foot_active and _r_foot_idx >= 0 and _cur_foot_r_normal.dot(Vector3.UP) < 0.996:
		_apply_ankle_slope_tilt(skel, _r_foot_idx, _cur_foot_r_normal)

	# 2. Athletic lean (Spine + Spine1), pivot twist & upper-body aim pitch (Spine1 + Spine2)
	var pivot_yaw := _dyn_pivot_weight * _dyn_pivot_sign * 0.24
	if absf(_cur_lean_roll) > 0.002 or absf(_cur_lean_pitch) > 0.002 or absf(pivot_yaw) > 0.003:
		if _spine_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine_idx, _euler_to_quat(Vector3(_cur_lean_pitch * 0.45, pivot_yaw * 0.45, _cur_lean_roll * 0.45)))
		if _spine1_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(_cur_lean_pitch * 0.55, pivot_yaw * 0.55, _cur_lean_roll * 0.55)))

	if absf(_cur_aim_pitch) > 0.003:
		if _spine1_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(_cur_aim_pitch * 0.35, 0.0, 0.0)))
		if _spine2_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(_cur_aim_pitch * 0.65, 0.0, 0.0)))

	# 3. v1.30.0 A3 — Subtle Natural Chest & Shoulder Breathing (amplified when wounded < 25% HP!)
	if not _suppressed and lod_tier == 0:
		var breath_s := sin(_breath_phase) * lerpf(0.014, 0.026, _breath_intensity) * (1.0 + 0.42 * _cur_wounded_weight)
		if _spine1_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(-breath_s * 0.65, 0.0, 0.0)))
		if _l_shoulder_idx >= 0:
			_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(0.0, 0.0, breath_s * 0.85)))
		if _r_shoulder_idx >= 0:
			_apply_skel_space_delta_rot(skel, _r_shoulder_idx, _euler_to_quat(Vector3(0.0, 0.0, -breath_s * 0.85)))

	# 4. v1.30.0 A4 & v1.31.0 N1-N3 — Form Stances, Clash Lockup, Wounded Guard, Wall-Touch, Cover Brace,
	#    Hard-Landing Plant, Holster/Draw Reach, Flourishes, Squad Hand-Signals & Directional Deflect IK!
	if _cur_wounded_weight > 0.02 and not _suppressed:
		_apply_wounded_stance(skel, _cur_wounded_weight)
	if _cur_cover_brace_weight > 0.02 and not _suppressed:
		_apply_cover_brace(skel, _cur_cover_brace_weight)
	if _cur_clash_weight > 0.02:
		_apply_clash_lockup_pose(skel, _cur_clash_weight)
	elif _cur_saber_form_weight > 0.02 and not _saber_form.is_empty():
		_apply_lightsaber_form_stance(skel, _saber_form, _cur_saber_form_weight)
	if _hard_land_t > 0.0 and not _suppressed:
		_apply_hard_landing_plant(skel)
	if _cur_wall_touch_weight > 0.02 and not _suppressed and _cur_clash_weight <= 0.02 and _hard_land_t <= 0.0:
		_apply_wall_touch_ik(skel, _cur_wall_touch_weight)
	if _holster_reach_t > 0.0 and not _suppressed:
		_apply_saber_holster_reach(skel)
	elif _flourish_t > 0.0 and not _suppressed and _cur_clash_weight <= 0.02:
		_apply_saber_flourish(skel)
	if _weapon_swap_reach_t > 0.0 and not _suppressed:
		_apply_weapon_swap_reach(skel)
	if _squad_signal_t > 0.0 and not _suppressed:
		_apply_squad_hand_signal(skel)
	if _dir_deflect_t > 0.0 and not _suppressed:
		_apply_directional_deflect_ik(skel)

	# 5. Procedural Look-At (Spine2 20% + Neck 32% + Head 48%) + Turn-in-Place upper look lead
	var tip_counter_lead := -_tip_hips_counter_yaw * 0.45 if not _suppressed else 0.0
	var tot_yaw := clampf(_cur_look_yaw + tip_counter_lead, -MAX_LOOK_YAW_RAD, MAX_LOOK_YAW_RAD)
	if absf(tot_yaw) > 0.003 or absf(_cur_look_pitch) > 0.003:
		if _spine2_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(_cur_look_pitch * 0.18, tot_yaw * 0.20, 0.0)))
		if _neck_idx >= 0:
			_apply_skel_space_delta_rot(skel, _neck_idx, _euler_to_quat(Vector3(_cur_look_pitch * 0.32, tot_yaw * 0.32, 0.0)))
		if _head_idx >= 0:
			_apply_skel_space_delta_rot(skel, _head_idx, _euler_to_quat(Vector3(_cur_look_pitch * 0.50, tot_yaw * 0.48, 0.0)))


func _apply_lightsaber_form_stance(skel: Skeleton3D, form: String, w: float) -> void:
	match form:
		"soresu":
			# Form III Soresu (Obi-Wan): poised side-angled defensive stance, off-hand raised forward!
			if _spine2_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(0.03 * w, -0.14 * w, 0.0)))
			if _r_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(-0.18 * w, 0.10 * w, -0.14 * w)))
			if _l_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.24 * w, -0.16 * w, 0.18 * w)))
			if _l_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.20 * w, 0.0, 0.0)))
		"djem_so":
			# Form V Djem So (Anakin/Vader): squared heavy power stance, high dominant saber carriage!
			if _spine1_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(0.08 * w, 0.10 * w, 0.0)))
			if _r_shoulder_idx >= 0:
				_apply_skel_space_delta_rot(skel, _r_shoulder_idx, _euler_to_quat(Vector3(0.0, 0.0, -0.10 * w)))
			if _r_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(-0.26 * w, -0.12 * w, -0.16 * w)))
			if _r_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _r_forearm_idx, _euler_to_quat(Vector3(-0.16 * w, 0.0, 0.0)))
		"ataru":
			# Form IV Ataru (Qui-Gon/Yoda): coiled agile low stance ready to spring & flip!
			if _spine1_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(0.11 * w, -0.06 * w, 0.0)))
			if _r_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(-0.16 * w, 0.18 * w, -0.22 * w)))
			if _l_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.12 * w, 0.12 * w, 0.20 * w)))
		"niman":
			# Form VI Niman / Vaapad (Mace Windu): regal balanced upright mid-guard!
			if _spine2_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(-0.04 * w, 0.08 * w, 0.0)))
			if _r_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(-0.14 * w, -0.08 * w, -0.08 * w)))
			if _l_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.16 * w, 0.14 * w, 0.10 * w)))


func _apply_clash_lockup_pose(skel: Skeleton3D, w: float) -> void:
	# Dramatic two-handed blade-lock struggle with 18 Hz high-frequency plasma tremor!
	var tremor_a := sin(_clash_tremor_time * 18.0 * TAU) * 0.032 * w
	var tremor_b := cos(_clash_tremor_time * 23.0 * TAU) * 0.026 * w
	if _spine1_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(0.14 * w + tremor_b * 0.35, -0.18 * w, tremor_a * 0.45)))
	if _spine2_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(0.10 * w, 0.12 * w, tremor_b * 0.4)))
	if _r_arm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(-0.42 * w + tremor_a, -0.26 * w, -0.22 * w + tremor_b)))
	if _r_forearm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _r_forearm_idx, _euler_to_quat(Vector3(-0.34 * w + tremor_b, 0.14 * w, tremor_a)))
	if _l_arm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.40 * w - tremor_a, 0.28 * w, 0.24 * w - tremor_b)))
	if _l_forearm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.32 * w - tremor_b, -0.14 * w, -tremor_a)))


func _update_wall_touch_probe(skel: Skeleton3D, dt: float) -> void:
	if _wall_touch_override_w >= 0.0:
		_wall_touch_side = _wall_touch_override_side if _wall_touch_override_side != 0 else 1
		_wall_touch_target = clampf(_wall_touch_override_w, 0.0, 1.0)
	else:
		_wall_probe_accum -= dt
		if _wall_probe_accum <= 0.0:
			_wall_probe_accum = 0.12
			_wall_touch_target = 0.0
			if not _suppressed and _is_grounded and lod_tier == 0 and owner_body != null and is_instance_valid(owner_body):
				var hs := Vector2(owner_body.velocity.x, owner_body.velocity.z).length()
				if hs >= 0.35 and hs <= 6.2:
					var world := skel.get_world_3d()
					if world != null and world.direct_space_state != null:
						var chest := owner_body.global_position + Vector3.UP * 1.24
						var left_dir := -owner_body.global_basis.x.normalized()
						var q := PhysicsRayQueryParameters3D.create(chest, chest + left_dir * 0.64, 1, [owner_body.get_rid()])
						q.collide_with_areas = false
						var hit := world.direct_space_state.intersect_ray(q)
						if not hit.is_empty():
							var d := chest.distance_to(hit["position"] as Vector3)
							_wall_touch_side = 1
							_wall_touch_target = clampf(1.0 - (d - 0.30) / 0.34, 0.25, 1.0)
	var k_wt := 1.0 - exp(-9.0 * dt) if dt > 0.0 else 1.0
	_cur_wall_touch_weight = lerpf(_cur_wall_touch_weight, 0.0 if _suppressed else _wall_touch_target, k_wt)


func _apply_wall_touch_ik(skel: Skeleton3D, w: float) -> void:
	# Gentle off-hand (LeftArm/LeftForeArm) extension brushing nearby Temple walls or marble columns!
	if _l_shoulder_idx >= 0:
		_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(0.0, 0.0, 0.14 * w)))
	if _l_arm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.26 * w, 0.22 * w, 0.48 * w)))
	if _l_forearm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.34 * w, -0.18 * w, 0.12 * w)))


func _apply_cover_brace(skel: Skeleton3D, w: float) -> void:
	var s := _cover_brace_side
	var pitch := 0.16 * w if _cover_brace_low else 0.07 * w
	if _spine1_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(pitch, -0.18 * s * w, 0.10 * s * w)))
	if _spine2_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(pitch * 0.6, -0.14 * s * w, 0.08 * s * w)))
	if _l_shoulder_idx >= 0 and s > 0.0:
		_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(0.10 * w, 0.0, 0.14 * w)))
	elif _r_shoulder_idx >= 0 and s < 0.0:
		_apply_skel_space_delta_rot(skel, _r_shoulder_idx, _euler_to_quat(Vector3(0.10 * w, 0.0, -0.14 * w)))


func _apply_hard_landing_plant(skel: Skeleton3D) -> void:
	var u := clampf(_hard_land_t / maxf(_hard_land_dur, 0.01), 0.0, 1.0)
	var env := sin(u * PI) * _hard_land_strength
	if _spine_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine_idx, _euler_to_quat(Vector3(0.32 * env, 0.0, 0.0)))
	if _spine1_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(0.28 * env, 0.14 * env, 0.0)))
	if _l_arm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.68 * env, 0.12 * env, 0.18 * env)))
	if _l_forearm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(0.16 * env, 0.0, 0.0)))
	if _r_arm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(0.24 * env, -0.18 * env, -0.28 * env)))


func _apply_saber_holster_reach(skel: Skeleton3D) -> void:
	var prog := 1.0 - clampf(_holster_reach_t / maxf(_holster_reach_dur, 0.01), 0.0, 1.0)
	var arc := sin(prog * PI)
	var cross_dir := 1.0 if _holster_is_drawing else 0.92
	if _spine2_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(0.08 * arc, 0.22 * arc * cross_dir, 0.0)))
	if _r_arm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(-0.44 * arc, 0.62 * arc * cross_dir, 0.24 * arc)))
	if _r_forearm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _r_forearm_idx, _euler_to_quat(Vector3(-0.56 * arc, 0.30 * arc, 0.0)))


func _apply_saber_flourish(skel: Skeleton3D) -> void:
	var p := 1.0 - clampf(_flourish_t / maxf(_flourish_dur, 0.01), 0.0, 1.0)
	var env := sin(p * PI)
	var spin := sin(p * TAU * 1.5) * env
	var lift := sin(p * PI) * env
	match _flourish_form:
		"djem_so":
			if _r_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(-0.34 * lift, -0.26 * spin, -0.30 * env)))
			if _r_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _r_forearm_idx, _euler_to_quat(Vector3(-0.28 * lift, 0.45 * spin, 0.55 * spin)))
		"ataru":
			var fast_twirl := sin(p * TAU * 2.5) * env
			if _r_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(-0.22 * lift, 0.34 * fast_twirl, -0.36 * lift)))
			if _r_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _r_forearm_idx, _euler_to_quat(Vector3(-0.32 * lift, 0.62 * fast_twirl, 0.42 * fast_twirl)))
		"niman":
			if _spine2_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(0.0, 0.14 * spin, 0.0)))
			if _r_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(-0.28 * lift, 0.24 * spin, -0.20 * env)))
			if _r_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _r_forearm_idx, _euler_to_quat(Vector3(-0.36 * lift, -0.44 * spin, 0.48 * spin)))
		_:
			# Soresu Form III: poised protective figure-8 flourish
			if _r_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(-0.30 * lift, 0.28 * spin, -0.24 * env)))
			if _r_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _r_forearm_idx, _euler_to_quat(Vector3(-0.34 * lift, 0.52 * spin, -0.38 * spin)))


func _apply_weapon_swap_reach(skel: Skeleton3D) -> void:
	var u := clampf(_weapon_swap_reach_t / 0.28, 0.0, 1.0)
	var arc := sin(u * PI)
	if _weapon_swap_to_pistol:
		# Right hand dips quickly to right thigh DC-17 holster while left hand guides DC-15S toward back-sling
		if _r_arm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(0.28 * arc, -0.18 * arc, -0.16 * arc)))
		if _l_arm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.36 * arc, -0.24 * arc, 0.20 * arc)))
	else:
		# Right hand sweeps over right shoulder to un-sling DC-15S
		if _r_arm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(-0.52 * arc, -0.20 * arc, -0.22 * arc)))
		if _r_forearm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _r_forearm_idx, _euler_to_quat(Vector3(-0.48 * arc, 0.0, 0.0)))


func _apply_squad_hand_signal(skel: Skeleton3D) -> void:
	var p := 1.0 - clampf(_squad_signal_t / maxf(_squad_signal_dur, 0.01), 0.0, 1.0)
	var env := clampf(minf(p * 4.5, (1.0 - p) * 4.5), 0.0, 1.0)
	match _squad_signal:
		"advance":
			var wave := sin(p * TAU * 2.0) * env
			if _l_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.92 * env + 0.24 * wave, -0.12 * env, 0.34 * env)))
			if _l_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.48 * env + 0.32 * wave, 0.0, 0.0)))
		"take_cover":
			var pat := sin(p * TAU * 2.4) * env
			if _l_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.38 * env + 0.16 * pat, 0.18 * env, 0.42 * env)))
			if _l_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.22 * env + 0.18 * pat, 0.0, 0.0)))
		_:
			# "jedi_spotted": sharp freeze/point alert gesture
			if _l_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-1.05 * env, -0.06 * env, 0.18 * env)))
			if _l_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.18 * env, 0.0, 0.0)))


func _apply_directional_deflect_ik(skel: Skeleton3D) -> void:
	var p := 1.0 - clampf(_dir_deflect_t / maxf(_dir_deflect_dur, 0.01), 0.0, 1.0)
	var env := sin(p * PI) * (1.18 if _dir_deflect_perfect else 0.92)
	var recoil := sin(minf(p * 3.2, 1.0) * PI) * (0.24 if _dir_deflect_perfect else 0.15)
	var sx := _dir_deflect_side
	var ey := _dir_deflect_elev
	if _spine2_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(-ey * 0.16 * env, sx * 0.24 * env, -sx * 0.08 * env)))
	if _r_arm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3((-0.34 - ey * 0.42) * env, sx * 0.36 * env, (-0.18 - sx * 0.22) * env)))
	if _r_forearm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _r_forearm_idx, _euler_to_quat(Vector3(-0.32 * env - recoil, sx * 0.28 * env, recoil * 0.55)))
	if _l_arm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3((-0.24 - ey * 0.26) * env, sx * 0.22 * env, 0.14 * env)))


func _apply_wounded_stance(skel: Skeleton3D, w: float) -> void:
	# Protective forward rib-guard crouch & shoulder drop under 25% HP!
	if _spine_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine_idx, _euler_to_quat(Vector3(0.16 * w, 0.0, -0.06 * w)))
	if _spine1_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(0.14 * w, 0.08 * w, -0.05 * w)))
	if _l_shoulder_idx >= 0:
		_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(0.12 * w, 0.0, 0.12 * w)))
	if _r_shoulder_idx >= 0:
		_apply_skel_space_delta_rot(skel, _r_shoulder_idx, _euler_to_quat(Vector3(0.10 * w, 0.0, -0.08 * w)))


func _probe_foot_ground(skel: Skeleton3D, space: PhysicsDirectSpaceState3D, foot_idx: int) -> Dictionary:
	var foot_world := skel.global_transform * skel.get_bone_global_pose(foot_idx).origin
	var body_y := owner_body.global_position.y
	var foot_height_above_body := foot_world.y - body_y
	if foot_height_above_body > 0.34:
		return {"offset_y": 0.0, "normal": Vector3.UP}
	var from := Vector3(foot_world.x, body_y + FOOT_RAY_UP, foot_world.z)
	var to := Vector3(foot_world.x, body_y - FOOT_RAY_DOWN, foot_world.z)
	var q := PhysicsRayQueryParameters3D.create(from, to, 1, [owner_body.get_rid()])
	q.collide_with_areas = false
	var hit := space.intersect_ray(q)
	if hit.is_empty():
		return {"offset_y": 0.0, "normal": Vector3.UP}
	var hit_pos: Vector3 = hit["position"]
	var hit_n: Vector3 = (hit["normal"] as Vector3).normalized()
	if hit_n.y < 0.58:
		return {"offset_y": 0.0, "normal": Vector3.UP}
	var delta_y := clampf(hit_pos.y - body_y, -MAX_HIPS_DROP, MAX_FOOT_LIFT)
	return {"offset_y": delta_y, "normal": hit_n}


func _apply_two_bone_leg_lift(
	skel: Skeleton3D,
	upleg_idx: int,
	leg_idx: int,
	foot_idx: int,
	l1: float,
	l2: float,
	lift_y: float,
	floor_normal: Vector3
) -> void:
	var max_reach := (l1 + l2) * 0.992
	var target_dist := clampf(max_reach - lift_y, absf(l1 - l2) + 0.06, max_reach)
	var cos_hip := clampf((l1 * l1 + target_dist * target_dist - l2 * l2) / maxf(2.0 * l1 * target_dist, 0.001), -1.0, 1.0)
	var cos_knee := clampf((l1 * l1 + l2 * l2 - target_dist * target_dist) / maxf(2.0 * l1 * l2, 0.001), -1.0, 1.0)
	var hip_bend := clampf(acos(cos_hip), 0.0, 0.95)
	var knee_bend := clampf(PI - acos(cos_knee), 0.0, 1.55)
	_apply_skel_space_delta_rot(skel, upleg_idx, _euler_to_quat(Vector3(-hip_bend, 0.0, 0.0)))
	_apply_skel_space_delta_rot(skel, leg_idx, _euler_to_quat(Vector3(knee_bend, 0.0, 0.0)))
	if foot_idx >= 0:
		_apply_skel_space_delta_rot(skel, foot_idx, _euler_to_quat(Vector3(-(knee_bend - hip_bend) * 0.72, 0.0, 0.0)))
		_apply_ankle_slope_tilt(skel, foot_idx, floor_normal)


func _apply_ankle_slope_tilt(skel: Skeleton3D, foot_idx: int, floor_normal: Vector3) -> void:
	var skel_inv_basis := skel.global_basis.orthonormalized().transposed()
	var n_loc := (skel_inv_basis * floor_normal).normalized()
	var pitch := clampf(atan2(n_loc.z, maxf(n_loc.y, 0.25)), -MAX_ANKLE_TILT_RAD, MAX_ANKLE_TILT_RAD)
	var roll := clampf(-atan2(n_loc.x, maxf(n_loc.y, 0.25)), -MAX_ANKLE_TILT_RAD, MAX_ANKLE_TILT_RAD)
	if absf(pitch) > 0.01 or absf(roll) > 0.01:
		_apply_skel_space_delta_rot(skel, foot_idx, _euler_to_quat(Vector3(pitch, 0.0, roll)))


static func _euler_to_quat(e: Vector3) -> Quaternion:
	var qy := Quaternion(Vector3.UP, e.y)
	var qx := Quaternion(Vector3.RIGHT, e.x)
	var qz := Quaternion(Vector3.BACK, e.z)
	return (qy * qx * qz).normalized()


static func _apply_skel_space_delta_rot(skel: Skeleton3D, bone_idx: int, skel_delta_q: Quaternion) -> void:
	if bone_idx < 0:
		return
	var parent_idx := skel.get_bone_parent(bone_idx)
	if parent_idx < 0:
		var cur_root := skel.get_bone_pose_rotation(bone_idx)
		skel.set_bone_pose_rotation(bone_idx, (skel_delta_q * cur_root).normalized())
		skel.force_update_bone_child_transform(bone_idx)
		return
	var p_b := skel.get_bone_global_pose(parent_idx).basis.orthonormalized()
	var cur_g := skel.get_bone_global_pose(bone_idx).basis.orthonormalized()
	var new_g := (Basis(skel_delta_q) * cur_g).orthonormalized()
	var new_local_q := (p_b.transposed() * new_g).orthonormalized().get_rotation_quaternion()
	skel.set_bone_pose_rotation(bone_idx, new_local_q)
	skel.force_update_bone_child_transform(bone_idx)
