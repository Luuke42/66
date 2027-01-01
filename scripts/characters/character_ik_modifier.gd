class_name CharacterIKModifier
extends SkeletonModifier3D
## Triple-A Procedural Character IK, Locomotion Dynamics & Combat Stance Modifier (v2.0.0).
##
## Runs cleanly between RagdollRecoverBlend and HitReactionModifier/PistolStanceModifier/RobeClothModifier:
##   1. Analytical 2-Bone Foot-IK on World + PhysicsProp layers (1 | 4) with cached ray query & LOD throttling.
##   2. Procedural Look-At across Spine2 / Neck / Head tracking combat targets or camera look point
##      (clamped +/-52 deg yaw, +/-28 deg pitch, zero owl-neck twist behind back).
##   3. Upper-Body Aim Pitch (+/-32 deg for Troopers tracking vertical threats) & Athletic Turn/Strafe Lean.
##   4. Start Launch-Lean, Braking Stop-Plant, 180 deg Banked Cut-Pivot, and Stationary Turn-in-Place Foot-Shuffle.
##   5. Organic Chest & Shoulder Breathing Motion (0.22 Hz calm -> 0.55 Hz combat).
##   6. Canon Lightsaber Form Stances (Soresu, Djem So, Ataru, Niman), Coherent Two-Handed Clash-Lockup
##      Struggle (in-phase 18 Hz tremor + symmetric -0.08 m hips/knee brace, zero grip drift) & Parry Clash Stance.
##   7. Fallen Order Combat & Traversal IK: Precision Evade Slip, Aerial Plunge Slam & Jedi Wall-Run Bank.
##   8. The Division 2 Tactical IK: Left/Right/Top Cover-Peek Torso Lean, Suppression Hunch (> 20.0),
##      Bilateral Wall-Touch (suppressed on 2H rifle Troopers) & 8 Squad Leader Hand Signals.

const FOOT_RAY_UP := 0.46
const FOOT_RAY_DOWN := 0.42
const FOOT_GROUND_MASK := 1 | 4 # World (1) + PhysicsProp (4) so boots plant cleanly on crates & barricades
const FOOT_SOLE_HEIGHT := 0.085
const MAX_HIPS_DROP := 0.28
const MAX_FOOT_LIFT := 0.30
const MAX_ANKLE_TILT_RAD := 0.42 # ~24 deg
const AI_FOOT_RAY_INTERVAL := 1.0 / 30.0 # 30 Hz throttled Foot-IK probes for LOD0 AI bots

const MAX_LOOK_YAW_RAD := 0.907   # 52 deg
const MAX_LOOK_PITCH_RAD := 0.488 # 28 deg
const MAX_AIM_PITCH_RAD := 0.558  # 32 deg
const MAX_LEAN_ROLL_RAD := 0.175  # 10 deg
const MAX_LEAN_PITCH_RAD := 0.122 # 7 deg

const TIP_STEP_THRESHOLD_RAD := 1.0471975 # 60 deg before triggering Turn-in-Place clip
const TIP_STEP_DURATION := 0.4833
const ORIENT_WARP_MAX_RAD := 0.7853982 # +/-45 deg procedural hips orientation warp
const FOOT_LOCK_DURATION := 0.25 # 0.22..0.28 s stance foot pinning during stops/turns
const FOOT_LOCK_MAX_DIST := 0.28
const FOOT_LOCK_PLANT_HEIGHT := 0.14
const FOOT_LOCK_RELEASE_HEIGHT := 0.19
const CLASH_SHUDDER_FREQ_A := 7.3  # Strictly < 12 Hz (no 36 Hz Nyquist aliasing at 60 Hz physics!)
const CLASH_SHUDDER_FREQ_B := 11.1 # Strictly < 12 Hz organic secondary harmonic
const WALL_RUN_BANK_RAD := 0.314159 # 18 deg lateral body bank away from wall normal
const SUPPRESSION_HUNCH_THRESHOLD := 20.0
const SIGNAL_RIFLE_CLEAR_MIN_DIST := 0.38 # Exceeds DC15S_TWO_HAND_MAX_DIST (0.34 m) to prevent rifle-twist glitches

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
var _foot_probe_valid: bool = false
var _cached_foot_l_y: float = 0.0
var _cached_foot_r_y: float = 0.0
var _cached_foot_l_n: Vector3 = Vector3.UP
var _cached_foot_r_n: Vector3 = Vector3.UP
var _foot_ray_q: PhysicsRayQueryParameters3D = null
var _wall_ray_q: PhysicsRayQueryParameters3D = null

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
var _tip_clip_active: bool = false
var _last_turn_in_place_clip: String = ""

# v2.2.0 A2 — Procedural Orientation Warping (+/-45 deg hips/legs + spine counter-rotation) & Foot-Locking
var _target_orient_warp_yaw: float = 0.0
var _cur_orient_warp_yaw: float = 0.0
var _foot_lock_l_active: bool = false
var _foot_lock_l_pos_world: Vector3 = Vector3.ZERO
var _foot_lock_l_timer: float = 0.0
var _foot_lock_l_weight: float = 0.0
var _foot_lock_r_active: bool = false
var _foot_lock_r_pos_world: Vector3 = Vector3.ZERO
var _foot_lock_r_timer: float = 0.0
var _foot_lock_r_weight: float = 0.0
var _foot_lock_engagements: int = 0
var _hit_react_ref: HitReactionModifier = null
var _hit_react_resolved: bool = false
var _pending_bone_deltas: Dictionary = {}
var _topo_upper_bones: PackedInt32Array = PackedInt32Array()
var _last_flush_call_count: int = 0
var _mirror_partner: Dictionary = {}
var _mirror_center_set: Dictionary = {}
var _mirror_topo_order: PackedInt32Array = PackedInt32Array()
var _last_left_handed_mirrored: bool = false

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
var _clash_contact_world: Vector3 = Vector3.ZERO
var _has_clash_contact: bool = false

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

# v2.0.0 AAA — Fallen Order Parry Clash, Precision Evade Slip, Aerial Plunge Slam & Wall-Run Bank IK
var _parry_clash_t: float = 0.0
var _parry_clash_dur: float = 0.30
var _parry_clash_side: float = 0.0
var _parry_clash_elev: float = 0.0
var _parry_clash_perfect: bool = false
var _evade_slip_t: float = 0.0
var _evade_slip_dur: float = 0.22
var _evade_slip_side: float = 1.0
var _plunge_descending: bool = false
var _plunge_impact_target: float = 0.0
var _cur_plunge_descend: float = 0.0
var _cur_plunge_impact: float = 0.0
var _wall_run_active: bool = false
var _wall_run_side: int = 1 # +1 = wall on left (+X), -1 = wall on right (-X)
var _wall_run_progress: float = 0.0
var _cur_wall_run_weight: float = 0.0

# v2.0.0 AAA — Division 2 Cover-Peek Torso Lean & Suppression Hunch IK
var _cover_peek_state: String = "none"
var _last_active_peek_state: String = "none"
var _cover_peek_blend_target: float = 0.0
var _cur_cover_peek_blend: float = 0.0
var _cover_shoulder_side: float = 1.0
var _explicit_cover_stance_used: bool = false
var _suppression_value: float = 0.0
var _explicit_suppression_used: bool = false
var _cur_suppression_weight: float = 0.0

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
var _l_hand_idx: int = -1
var _r_shoulder_idx: int = -1
var _r_arm_idx: int = -1
var _r_forearm_idx: int = -1
var _r_hand_idx: int = -1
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
		_tip_clip_active = false
		_tip_step_t = 0.0
		_tip_hips_counter_yaw = lerpf(_tip_hips_counter_yaw, 0.0, minf(1.0, dt * 12.0))
		_target_orient_warp_yaw = 0.0
	elif hs > 0.25:
		_tip_anchor_yaw = body_yaw
		_tip_step_active = false
		_tip_clip_active = false
		_tip_step_t = 0.0
		_tip_hips_counter_yaw = lerpf(_tip_hips_counter_yaw, 0.0, minf(1.0, dt * 14.0))
		var vel_dir := h_vel / hs
		var oppose := vel_dir.dot(fwd)
		# v2.2.0 A2: Procedural Orientation Warping (+/-45 deg hips/legs aligned to velocity, spine counter-rotated)
		var fwd_v := h_vel.dot(fwd)
		var left_v := h_vel.dot(-right)
		var raw_warp := atan2(left_v, maxf(fwd_v, 0.08)) if fwd_v >= -0.15 else atan2(-left_v, maxf(-fwd_v, 0.08))
		var warp_fade := clampf((hs - 0.30) / 0.85, 0.0, 1.0)
		if _cur_cover_brace_weight > 0.20 or _cur_cover_peek_blend > 0.20 or _cur_wall_run_weight > 0.10:
			warp_fade = 0.0
		_target_orient_warp_yaw = clampf(raw_warp, -ORIENT_WARP_MAX_RAD, ORIENT_WARP_MAX_RAD) * warp_fade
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
		# Stationary (speed < 0.25 m/s): detect braking settle tail OR Turn-in-Place (>= 60 deg yaw delta)
		_target_orient_warp_yaw = 0.0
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
					_tip_clip_active = false
					_tip_step_t = 0.0
					_tip_anchor_yaw = body_yaw
			else:
				if absf(yaw_diff) >= TIP_STEP_THRESHOLD_RAD:
					_tip_step_active = true
					_tip_step_t = 0.0
					_tip_step_right = yaw_diff < 0.0
					_tip_step_count += 1
					_dyn_mode = "turn_in_place"
					_tip_clip_active = _trigger_turn_in_place_clip(_tip_step_right)
				else:
					_tip_hips_counter_yaw = lerpf(_tip_hips_counter_yaw, clampf(-yaw_diff, -0.58, 0.58), minf(1.0, dt * 10.0))
					_dyn_mode = "turn_in_place" if absf(yaw_diff) > 0.12 else "idle"

	_dyn_start_lean = lerpf(_dyn_start_lean, target_start, minf(1.0, dt * (12.0 if target_start > _dyn_start_lean else 6.5)))
	_dyn_stop_brace = lerpf(_dyn_stop_brace, target_stop, minf(1.0, dt * (13.0 if target_stop > _dyn_stop_brace else 5.5)))
	_dyn_pivot_weight = lerpf(_dyn_pivot_weight, target_pivot, minf(1.0, dt * (14.0 if target_pivot > _dyn_pivot_weight else 6.0)))


func _trigger_turn_in_place_clip(turn_right: bool) -> bool:
	if owner_body == null or not is_instance_valid(owner_body):
		return false
	var team_v: Variant = owner_body.get("team")
	if not (team_v is String) or String(team_v).is_empty():
		return false
	var clip_name := "%s_turn_90_%s" % [String(team_v), "r" if turn_right else "l"]
	_last_turn_in_place_clip = clip_name
	if owner_body.has_method("play_turn_in_place"):
		return owner_body.call("play_turn_in_place", clip_name) == true
	return false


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


## v1.30.0 A4 / v2.2.0 A3: Sets active Jedi Lightsaber Form stance, Clash-Lockup intensity & world contact point.
func update_jedi_combat_pose(form_id: String, form_weight: float, clash_lockup_ratio: float, clash_contact_world: Vector3 = Vector3.ZERO) -> void:
	_saber_form = form_id
	_saber_form_weight = clampf(form_weight, 0.0, 1.0)
	_clash_lockup_ratio = clampf(clash_lockup_ratio, 0.0, 1.0)
	_clash_contact_world = clash_contact_world
	_has_clash_contact = clash_contact_world.length_squared() > 0.0001


## v1.31.0 N1: Clone cover shoulder-brace lean (backward-compatible entrypoint).
func update_cover_brace(in_cover: bool, lateral_sign: float = 1.0, low_cover: bool = false) -> void:
	_cover_brace_target = 1.0 if in_cover else 0.0
	_cover_brace_side = 1.0 if lateral_sign >= 0.0 else -1.0
	_cover_brace_low = low_cover


## v2.0.0 AAA: Full Division 2 cover stance (hug brace + Left/Right/Top Cover-Peek Torso Lean + Suppression Hunch).
func update_cover_stance(
	in_cover: bool,
	peek_state: String = "none",
	peek_blend: float = 0.0,
	lateral_sign: float = 1.0,
	low_cover: bool = false,
	shoulder_side: float = 1.0,
	suppression_val: float = -1.0
) -> void:
	_explicit_cover_stance_used = true
	var norm_peek: String = peek_state.strip_edges().to_lower()
	var is_peeking: bool = in_cover and norm_peek in ["left_peek", "right_peek", "top_peek"] and peek_blend > 0.005
	_cover_brace_target = 1.0 if (in_cover and not is_peeking) else 0.0
	_cover_brace_side = 1.0 if lateral_sign >= 0.0 else -1.0
	_cover_brace_low = low_cover
	_cover_peek_state = norm_peek if in_cover else "none"
	_cover_peek_blend_target = clampf(peek_blend, 0.0, 1.0) if is_peeking else 0.0
	if is_peeking:
		_last_active_peek_state = norm_peek
	_cover_shoulder_side = 1.0 if shoulder_side >= 0.0 else -1.0
	if suppression_val >= 0.0:
		_suppression_value = clampf(suppression_val, 0.0, 100.0)
		_explicit_suppression_used = true


## v2.0.0 AAA: Drives Division 2 Suppression Hunch IK directly (also auto-sampled from owner_body.suppression).
func update_suppression(suppression_val: float) -> void:
	_suppression_value = clampf(suppression_val, 0.0, 100.0)
	_explicit_suppression_used = true


## v2.0.0 AAA: Fallen Order Parry Clash Stance (coherent two-handed cross-guard recoil & riposte coil).
func trigger_parry_clash(incoming_world_dir: Vector3, is_perfect: bool = false) -> void:
	var skel := get_skeleton()
	var local_dir := incoming_world_dir.normalized() if incoming_world_dir.length_squared() > 0.0001 else Vector3.FORWARD
	if is_instance_valid(skel) and skel.is_inside_tree():
		local_dir = (skel.global_basis.orthonormalized().transposed() * local_dir).normalized()
	_parry_clash_side = clampf(local_dir.x, -1.0, 1.0)
	_parry_clash_elev = clampf(local_dir.y, -0.65, 0.75)
	_parry_clash_perfect = is_perfect
	_parry_clash_dur = 0.34 if is_perfect else 0.24
	_parry_clash_t = _parry_clash_dur
	_flourish_t = 0.0


## v2.0.0 AAA: Fallen Order Precision Evade Slip IK (crisp low athletic shoulder dip & torso twist into evade dir).
func trigger_precision_evade_slip(side_sign: float = 1.0, duration: float = 0.22) -> void:
	_evade_slip_side = 1.0 if side_sign >= 0.0 else -1.0
	_evade_slip_dur = clampf(duration, 0.14, 0.45)
	_evade_slip_t = _evade_slip_dur
	_flourish_t = 0.0


## v2.0.0 AAA: Fallen Order Aerial Plunge Slam IK (forward diving torso tuck + raised two-hand plunge anticipation).
func update_aerial_plunge(descending: bool, impact_ratio: float = 0.0) -> void:
	_plunge_descending = descending
	_plunge_impact_target = clampf(impact_ratio, 0.0, 1.0)


## v2.0.0 AAA: Fallen Order Jedi Wall-Run Bank IK (+/-18 deg lateral body bank away from wall + trailing off-arm flare).
func update_wall_run_pose(active: bool, wall_side: int = 0, progress: float = 0.0) -> void:
	_wall_run_active = active
	if wall_side != 0:
		_wall_run_side = 1 if wall_side > 0 else -1
	_wall_run_progress = clampf(progress, 0.0, 1.0)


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


## v2.0.0 AAA: Division 2 AI Squad Leader tactical hand-signals:
## "advance", "take_cover", "jedi_spotted", "flank_left", "flank_right", "suppress", "grenade_out", "cover_blown".
func trigger_squad_signal(signal_kind: String) -> void:
	var norm := signal_kind.strip_edges().to_lower()
	var valid_signals := [
		"advance", "take_cover", "jedi_spotted",
		"flank_left", "flank_right", "suppress", "grenade_out", "cover_blown",
	]
	if not (norm in valid_signals):
		norm = "advance"
	_squad_signal = norm
	match norm:
		"grenade_out":
			_squad_signal_dur = 0.92
		"cover_blown":
			_squad_signal_dur = 0.88
		"flank_left", "flank_right":
			_squad_signal_dur = 0.96
		"suppress":
			_squad_signal_dur = 1.02
		_:
			_squad_signal_dur = 1.05
	_squad_signal_t = _squad_signal_dur


func is_squad_signaling() -> bool:
	return _squad_signal_t > 0.0


## v1.31.0 N3: Directional IK Blade Deflect rotating saber arms toward incoming bolt elevation & side!
func trigger_directional_deflect(incoming_world_dir: Vector3, is_perfect: bool = false) -> void:
	var skel := get_skeleton()
	var local_dir := incoming_world_dir.normalized() if incoming_world_dir.length_squared() > 0.0001 else Vector3.FORWARD
	if is_instance_valid(skel) and skel.is_inside_tree():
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


func get_v200_ik_state() -> Dictionary:
	return {
		"parry_clash_t": _parry_clash_t,
		"parry_clash_perfect": _parry_clash_perfect,
		"evade_slip_t": _evade_slip_t,
		"evade_slip_side": _evade_slip_side,
		"plunge_descend_weight": _cur_plunge_descend,
		"plunge_impact_weight": _cur_plunge_impact,
		"wall_run_weight": _cur_wall_run_weight,
		"wall_run_side": _wall_run_side,
		"cover_peek_state": _last_active_peek_state if _cur_cover_peek_blend > 0.01 else "none",
		"cover_peek_blend": _cur_cover_peek_blend,
		"suppression_weight": _cur_suppression_weight,
		"squad_signaling": is_squad_signaling(),
		"squad_signal": _squad_signal,
		"foot_ground_mask": FOOT_GROUND_MASK,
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
		"turn_in_place_clip": _last_turn_in_place_clip,
		"hips_counter_yaw_deg": rad_to_deg(_tip_hips_counter_yaw),
		"orientation_warp_deg": rad_to_deg(_cur_orient_warp_yaw),
		"breath_rate_hz": _breath_rate_hz,
	}


func get_orientation_warp_deg() -> float:
	return rad_to_deg(_cur_orient_warp_yaw)


func get_foot_lock_state() -> Dictionary:
	return {
		"left_active": _foot_lock_l_active,
		"left_weight": _foot_lock_l_weight,
		"right_active": _foot_lock_r_active,
		"right_weight": _foot_lock_r_weight,
		"engagements": _foot_lock_engagements,
	}


func get_ik_perf_telemetry() -> Dictionary:
	return {
		"last_flush_calls": _last_flush_call_count,
		"clash_shudder_hz_a": CLASH_SHUDDER_FREQ_A,
		"clash_shudder_hz_b": CLASH_SHUDDER_FREQ_B,
		"uses_analytical_2bone_ik": true,
	}


func get_jedi_combat_pose_state() -> Dictionary:
	return {
		"form": _saber_form,
		"form_weight": _cur_saber_form_weight,
		"clash_weight": _cur_clash_weight,
		"has_clash_contact": _has_clash_contact,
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
	_l_hand_idx = skel.find_bone("LeftHand")
	_r_shoulder_idx = skel.find_bone("RightShoulder")
	_r_arm_idx = skel.find_bone("RightArm")
	_r_forearm_idx = skel.find_bone("RightForeArm")
	_r_hand_idx = skel.find_bone("RightHand")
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
	# Pre-order topological list for single-pass batched upper-body & stance rotation flush
	var ordered := PackedInt32Array()
	for bi in [
		_hips_idx, _spine_idx, _spine1_idx, _spine2_idx, _neck_idx, _head_idx,
		_l_shoulder_idx, _l_arm_idx, _l_forearm_idx, _l_hand_idx,
		_r_shoulder_idx, _r_arm_idx, _r_forearm_idx, _r_hand_idx,
		_l_upleg_idx, _l_leg_idx, _l_foot_idx,
		_r_upleg_idx, _r_leg_idx, _r_foot_idx,
	]:
		if bi >= 0 and not ordered.has(bi):
			ordered.append(bi)
	_topo_upper_bones = ordered
	_build_mirror_tables(skel)


func _build_mirror_tables(skel: Skeleton3D) -> void:
	_mirror_partner.clear()
	_mirror_center_set.clear()
	var center_names := ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head"]
	for cn in center_names:
		var ci := skel.find_bone(cn)
		if ci >= 0:
			_mirror_center_set[ci] = true
	var bc := skel.get_bone_count()
	for i in bc:
		var bn := skel.get_bone_name(i)
		var low := bn.to_lower()
		if low.contains("robe") or low.contains("cloth") or low.contains("skirt") or low.contains("cape") or low.contains("lekku") or low.contains("braid"):
			continue
		if bn.begins_with("Left"):
			var counterpart := "Right" + bn.substr(4)
			var ri := skel.find_bone(counterpart)
			if ri >= 0 and ri != i:
				_mirror_partner[i] = ri
				_mirror_partner[ri] = i
	# Build strict parent-before-child topological order across all center + mirrored paired bones
	var include_set: Dictionary = {}
	for k in _mirror_center_set.keys():
		include_set[int(k)] = true
	for k in _mirror_partner.keys():
		include_set[int(k)] = true
	var depth_buckets: Dictionary = {}
	var max_depth := 0
	for k in include_set.keys():
		var idx := int(k)
		var d := 0
		var cur := skel.get_bone_parent(idx)
		var guard := 0
		while cur >= 0 and guard < 64:
			d += 1
			cur = skel.get_bone_parent(cur)
			guard += 1
		max_depth = maxi(max_depth, d)
		if not depth_buckets.has(d):
			depth_buckets[d] = []
		(depth_buckets[d] as Array).append(idx)
	var topo := PackedInt32Array()
	for d in range(max_depth + 1):
		if depth_buckets.has(d):
			for bi in (depth_buckets[d] as Array):
				topo.append(int(bi))
	_mirror_topo_order = topo


func _is_owner_left_handed_jedi() -> bool:
	if owner_body == null or not is_instance_valid(owner_body):
		return false
	if owner_body.has_method("is_desktop_left_handed"):
		return bool(owner_body.call("is_desktop_left_handed"))
	return false


func is_left_handed_pose_mirrored() -> bool:
	return _last_left_handed_mirrored


static func mirror_quat_x(q: Quaternion) -> Quaternion:
	return Quaternion(q.x, -q.y, -q.z, q.w).normalized()


## Exact X-plane (sagittal) skeleton pose mirror for Left-Handed Desktop Player Jedi (v3.2.0):
## Reflects every animated humanoid bone rotation from rest via M_x * d * M_x and swaps Left<->Right
## chains (shoulders, arms, forearms, hands, all 15 finger phalanges & legs) while keeping det=+1
## and leaving cloth/robe bones strictly for RobeClothModifier downstream.
func _apply_left_handed_pose_mirror(skel: Skeleton3D) -> void:
	if _mirror_topo_order.is_empty():
		return
	var delta_skel: Dictionary = {}
	var rest_g: Dictionary = {}
	for bi in _mirror_topo_order:
		var og := skel.get_bone_global_pose(bi).basis.orthonormalized().get_rotation_quaternion()
		var rg := skel.get_bone_global_rest(bi).basis.orthonormalized().get_rotation_quaternion()
		rest_g[bi] = rg
		delta_skel[bi] = (og * rg.inverse()).normalized()
	var new_g: Dictionary = {}
	for bi in _mirror_topo_order:
		var rg_i: Quaternion = rest_g[bi] as Quaternion
		var src_delta: Quaternion
		if _mirror_partner.has(bi):
			var partner := int(_mirror_partner[bi])
			src_delta = delta_skel.get(partner, Quaternion.IDENTITY) as Quaternion
		else:
			src_delta = delta_skel.get(bi, Quaternion.IDENTITY) as Quaternion
		var mir_d := mirror_quat_x(src_delta)
		new_g[bi] = (mir_d * rg_i).normalized()
	for bi in _mirror_topo_order:
		var parent_idx := skel.get_bone_parent(bi)
		var parent_q: Quaternion = Quaternion.IDENTITY
		if parent_idx >= 0:
			if new_g.has(parent_idx):
				parent_q = new_g[parent_idx] as Quaternion
			else:
				parent_q = skel.get_bone_global_pose(parent_idx).basis.orthonormalized().get_rotation_quaternion()
		var local_q := (parent_q.inverse() * (new_g[bi] as Quaternion)).normalized()
		if local_q.is_finite():
			skel.set_bone_pose_rotation(bi, local_q)
	if _hips_idx >= 0:
		var rest_hp := skel.get_bone_rest(_hips_idx).origin
		var cur_hp := skel.get_bone_pose_position(_hips_idx)
		skel.set_bone_pose_position(_hips_idx, Vector3(rest_hp.x - (cur_hp.x - rest_hp.x), cur_hp.y, cur_hp.z))
		skel.force_update_bone_child_transform(_hips_idx)


func _sync_owner_tactical_state() -> void:
	if owner_body == null or not is_instance_valid(owner_body):
		return
	# Auto-sync Division 2 cover peek state directly from TrooperController.cover_system (and remote cover flags)
	# whenever update_cover_stance() wasn't invoked explicitly, so L/R/Top peek IK stays live on all clones!
	if not _explicit_cover_stance_used:
		var peek_st: String = "none"
		var peek_b: float = 0.0
		var cov_v: Variant = owner_body.get("cover_system")
		var in_cov_body: bool = owner_body.get("in_cover") == true
		var is_local_sim: bool = true
		if owner_body.has_method("is_locally_simulated"):
			is_local_sim = owner_body.call("is_locally_simulated") == true
		if not is_local_sim and in_cov_body:
			var rem_dash: bool = owner_body.get("_remote_cover_dashing") == true
			if not rem_dash:
				var rem_peek_v: Variant = owner_body.get("_remote_cover_peek")
				if rem_peek_v is String:
					peek_st = String(rem_peek_v)
					if peek_st in ["left_peek", "right_peek", "top_peek"]:
						peek_b = 1.0
		elif is_instance_valid(cov_v) and cov_v is Object:
			var cov_obj: Object = cov_v as Object
			if cov_obj.get("in_cover") == true:
				var dashing: bool = cov_obj.get("is_c2c_dashing") == true or cov_obj.get("is_approaching_cover") == true
				if not dashing:
					var ps_v: Variant = cov_obj.get("peek_state")
					var pb_v: Variant = cov_obj.get("peek_blend")
					if ps_v is String:
						peek_st = String(ps_v)
					if pb_v is float or pb_v is int:
						peek_b = clampf(float(pb_v), 0.0, 1.0)
					var sh_v: Variant = cov_obj.get("preferred_shoulder_side")
					if sh_v is float or sh_v is int:
						_cover_shoulder_side = 1.0 if float(sh_v) >= 0.0 else -1.0
		_cover_peek_state = peek_st
		if peek_st in ["left_peek", "right_peek", "top_peek"] and peek_b > 0.005:
			_cover_peek_blend_target = peek_b
			_last_active_peek_state = peek_st
		else:
			_cover_peek_blend_target = 0.0
	_explicit_cover_stance_used = false

	# Auto-sync Trooper suppression level (0..100) for Division 2 Suppression Hunch IK (> 20.0)
	if not _explicit_suppression_used:
		var sup_v: Variant = owner_body.get("suppression")
		if sup_v is float or sup_v is int:
			_suppression_value = clampf(float(sup_v), 0.0, 100.0)
		else:
			_suppression_value = 0.0
	_explicit_suppression_used = false


func _is_trooper_holding_two_hand_rifle() -> bool:
	if owner_body == null or not is_instance_valid(owner_body):
		return false
	var team_v: Variant = owner_body.get("team")
	if not (team_v is String) or String(team_v) != "trooper":
		return false
	if owner_body.has_method("is_using_pistol") and owner_body.call("is_using_pistol") == true:
		return false
	return true


func _process_modification_with_delta(delta: float) -> void:
	var skel := get_skeleton()
	if not is_instance_valid(skel):
		return
	if owner_body != null and is_instance_valid(owner_body):
		if owner_body.get("is_dead") == true or (owner_body.has_method("is_ragdoll_active") and owner_body.call("is_ragdoll_active") == true):
			return
	_cache_bones(skel)
	_last_left_handed_mirrored = _is_owner_left_handed_jedi()
	if _last_left_handed_mirrored:
		_apply_left_handed_pose_mirror(skel)
	_sync_owner_tactical_state()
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
	_parry_clash_t = maxf(0.0, _parry_clash_t - dt)
	_evade_slip_t = maxf(0.0, _evade_slip_t - dt)
	_cur_wounded_weight = lerpf(_cur_wounded_weight, 0.0 if _suppressed else _wounded_target, k_med)
	_cur_cover_brace_weight = lerpf(_cur_cover_brace_weight, 0.0 if _suppressed else _cover_brace_target, k_med)
	_cur_cover_peek_blend = lerpf(_cur_cover_peek_blend, 0.0 if _suppressed else _cover_peek_blend_target, k_fast)
	if _cur_cover_peek_blend < 0.004 and _cover_peek_blend_target <= 0.004:
		_cur_cover_peek_blend = 0.0
		_last_active_peek_state = "none"
	var sup_target: float = 0.0
	if not _suppressed and _suppression_value > SUPPRESSION_HUNCH_THRESHOLD:
		sup_target = clampf((_suppression_value - SUPPRESSION_HUNCH_THRESHOLD) / 65.0, 0.0, 1.0)
	_cur_suppression_weight = lerpf(_cur_suppression_weight, sup_target, k_med)
	_cur_plunge_descend = lerpf(_cur_plunge_descend, 1.0 if (_plunge_descending and not _suppressed) else 0.0, k_fast)
	_cur_plunge_impact = lerpf(_cur_plunge_impact, 0.0 if _suppressed else _plunge_impact_target, k_fast)
	_cur_wall_run_weight = lerpf(_cur_wall_run_weight, 1.0 if (_wall_run_active and not _suppressed) else 0.0, k_fast)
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
	_cur_orient_warp_yaw = lerpf(_cur_orient_warp_yaw, 0.0 if _suppressed else _target_orient_warp_yaw, k_med)
	_pending_bone_deltas.clear()
	_last_flush_call_count = 0

	# 1. Analytical 2-Bone Foot-IK (World Layer 1 + PhysicsProp Layer 4) with Foot-Locking & Catch-Step
	var foot_active := foot_ik_enabled and not _suppressed and _is_grounded and lod_tier == 0 and owner_body != null and is_instance_valid(owner_body)
	var target_l_y := 0.0
	var target_r_y := 0.0
	var target_l_n := Vector3.UP
	var target_r_n := Vector3.UP
	if foot_active and _l_foot_idx >= 0 and _r_foot_idx >= 0:
		var is_player_owner: bool = owner_body.get("is_player_controlled") == true
		_foot_ray_accum -= dt
		if is_player_owner or not _foot_probe_valid or _foot_ray_accum <= 0.0:
			_foot_ray_accum = 0.0 if is_player_owner else AI_FOOT_RAY_INTERVAL
			var world := skel.get_world_3d()
			if world != null and world.direct_space_state != null:
				var l_res := _probe_foot_ground(skel, world.direct_space_state, _l_foot_idx)
				var r_res := _probe_foot_ground(skel, world.direct_space_state, _r_foot_idx)
				_cached_foot_l_y = float(l_res["offset_y"])
				_cached_foot_r_y = float(r_res["offset_y"])
				_cached_foot_l_n = l_res["normal"] as Vector3
				_cached_foot_r_n = r_res["normal"] as Vector3
				_foot_probe_valid = true
		if _foot_probe_valid:
			target_l_y = _cached_foot_l_y
			target_r_y = _cached_foot_r_y
			target_l_n = _cached_foot_l_n
			target_r_n = _cached_foot_r_n
	else:
		_foot_probe_valid = false
		_cached_foot_l_y = 0.0
		_cached_foot_r_y = 0.0
		_cached_foot_l_n = Vector3.UP
		_cached_foot_r_n = Vector3.UP

	_cur_foot_l_y = lerpf(_cur_foot_l_y, target_l_y, k_fast)
	_cur_foot_r_y = lerpf(_cur_foot_r_y, target_r_y, k_fast)
	_cur_foot_l_normal = _cur_foot_l_normal.lerp(target_l_n, k_med).normalized()
	_cur_foot_r_normal = _cur_foot_r_normal.lerp(target_r_n, k_med).normalized()

	var dyn_hips_dip := -(0.025 * _dyn_start_lean + 0.032 * _dyn_stop_brace + 0.042 * _dyn_pivot_weight)
	if _saber_form == "ataru" and _cur_saber_form_weight > 0.02:
		dyn_hips_dip -= 0.032 * _cur_saber_form_weight
	if _cur_clash_weight > 0.02:
		# Symmetric -0.08 m hips drop & knee brace during lightsaber Clash-Lockup struggle!
		dyn_hips_dip -= 0.08 * _cur_clash_weight
	if _parry_clash_t > 0.0 and not _suppressed:
		var pc_u := clampf(_parry_clash_t / maxf(_parry_clash_dur, 0.01), 0.0, 1.0)
		dyn_hips_dip -= sin(pc_u * PI) * (0.062 if _parry_clash_perfect else 0.042)
	if _evade_slip_t > 0.0 and not _suppressed:
		var es_u := 1.0 - clampf(_evade_slip_t / maxf(_evade_slip_dur, 0.01), 0.0, 1.0)
		dyn_hips_dip -= sin(pow(es_u, 0.72) * PI) * 0.095
	if _hard_land_t > 0.0 and not _suppressed:
		var hl_u := clampf(_hard_land_t / maxf(_hard_land_dur, 0.01), 0.0, 1.0)
		dyn_hips_dip -= sin(hl_u * PI) * 0.16 * _hard_land_strength
	if _cur_plunge_impact > 0.02 and not _suppressed:
		dyn_hips_dip -= 0.11 * _cur_plunge_impact
	if _cur_wounded_weight > 0.02 and not _suppressed:
		dyn_hips_dip -= 0.055 * _cur_wounded_weight
	if _cur_suppression_weight > 0.02 and not _suppressed:
		var sup_hips_scale := 0.35 if _cur_cover_peek_blend > 0.25 else 1.0
		dyn_hips_dip -= 0.045 * _cur_suppression_weight * sup_hips_scale
	var allow_hips_drop := not _suppressed or _cur_clash_weight > 0.02
	var target_hips_drop := clampf(minf(minf(_cur_foot_l_y, _cur_foot_r_y), 0.0) + (dyn_hips_dip if allow_hips_drop else 0.0), -MAX_HIPS_DROP, 0.0)
	_cur_hips_drop = lerpf(_cur_hips_drop, target_hips_drop, k_fast)

	# Pass A: Apply Hips vertical drop + Orientation Warping yaw + Turn-in-Place hips yaw, then flush Hips ONCE for 2-Bone Foot-IK!
	var hips_dirty := false
	if _hips_idx >= 0:
		if absf(_cur_hips_drop) > 0.002:
			var h_pos := skel.get_bone_pose_position(_hips_idx)
			var skel_off := Vector3(0.0, _cur_hips_drop, 0.0)
			var hips_parent := skel.get_bone_parent(_hips_idx)
			var local_off := skel_off
			if hips_parent >= 0:
				local_off = skel.get_bone_global_pose(hips_parent).basis.orthonormalized().transposed() * skel_off
			skel.set_bone_pose_position(_hips_idx, h_pos + local_off)
			hips_dirty = true
		var hips_yaw_total := 0.0
		if not _suppressed and absf(_tip_hips_counter_yaw) > 0.015:
			hips_yaw_total += _tip_hips_counter_yaw * 0.65
		if not _suppressed and absf(_cur_orient_warp_yaw) > 0.005:
			hips_yaw_total += _cur_orient_warp_yaw
		if absf(hips_yaw_total) > 0.004:
			_apply_single_bone_delta_no_flush(skel, _hips_idx, _euler_to_quat(Vector3(0.0, hips_yaw_total, 0.0)))
			hips_dirty = true
		if hips_dirty:
			skel.force_update_bone_child_transform(_hips_idx)
			_last_flush_call_count += 1

	# Foot-Locking (0.22..0.28 s world-space pinning) + HitReactionModifier Procedural Catch-Step offset!
	var lock_off_l := _update_foot_lock(skel, _l_foot_idx, true, foot_active, dt)
	var lock_off_r := _update_foot_lock(skel, _r_foot_idx, false, foot_active, dt)
	var catch_off_l := Vector3.ZERO
	var catch_off_r := Vector3.ZERO
	var catch_lift_l := 0.0
	var catch_lift_r := 0.0
	var hrm := _resolve_hit_reaction_modifier()
	if hrm != null and hrm.has_method("get_catch_step_state"):
		var cs: Dictionary = hrm.call("get_catch_step_state")
		if bool(cs.get("active", false)):
			var cs_world: Vector3 = cs.get("offset_world", Vector3.ZERO) as Vector3
			var cs_skel := skel.global_basis.orthonormalized().transposed() * cs_world
			cs_skel.y = 0.0
			var cs_lift := float(cs.get("lift_y", 0.0))
			if int(cs.get("foot_side", 1)) >= 0:
				catch_off_l = cs_skel
				catch_lift_l = cs_lift
			else:
				catch_off_r = cs_skel
				catch_lift_r = cs_lift

	# True 3D Analytical 2-Bone Foot-IK (hip->knee->ankle plane using animation knee pole; zero Euler-X sideways bend!)
	# Old 0.115 m procedural pivot arc is disabled when real turn_90_l/r clips are active!
	var has_turn_clip: bool = _tip_clip_active or (owner_body != null and is_instance_valid(owner_body) and owner_body.has_method("has_anim") and bool(owner_body.call("has_anim", "%s_turn_90_l" % str(owner_body.get("team")))))
	var step_arc := sin(clampf(_tip_step_t, 0.0, 1.0) * PI) * 0.115 if (_tip_step_active and not _suppressed and not has_turn_clip) else 0.0
	var lift_l := clampf(_cur_foot_l_y - _cur_hips_drop + (step_arc if not _tip_step_right else 0.0) + catch_lift_l, 0.0, MAX_FOOT_LIFT)
	var lift_r := clampf(_cur_foot_r_y - _cur_hips_drop + (step_arc if _tip_step_right else 0.0) + catch_lift_r, 0.0, MAX_FOOT_LIFT)
	var horiz_l := lock_off_l + catch_off_l
	var horiz_r := lock_off_r + catch_off_r
	if (lift_l > 0.008 or horiz_l.length_squared() > 0.00004) and _l_upleg_idx >= 0 and _l_leg_idx >= 0 and _l_foot_idx >= 0:
		var foot_l_anim := skel.get_bone_global_pose(_l_foot_idx).origin
		var target_l := foot_l_anim + Vector3(horiz_l.x, lift_l, horiz_l.z)
		_solve_two_bone_leg_ik(skel, _l_upleg_idx, _l_leg_idx, _l_foot_idx, _l_thigh_len, _l_shin_len, target_l, _cur_foot_l_normal, foot_active)
	elif foot_active and _l_foot_idx >= 0 and _cur_foot_l_normal.dot(Vector3.UP) < 0.996:
		_queue_bone_delta(_l_foot_idx, _compute_ankle_slope_quat(skel, _cur_foot_l_normal))

	if (lift_r > 0.008 or horiz_r.length_squared() > 0.00004) and _r_upleg_idx >= 0 and _r_leg_idx >= 0 and _r_foot_idx >= 0:
		var foot_r_anim := skel.get_bone_global_pose(_r_foot_idx).origin
		var target_r := foot_r_anim + Vector3(horiz_r.x, lift_r, horiz_r.z)
		_solve_two_bone_leg_ik(skel, _r_upleg_idx, _r_leg_idx, _r_foot_idx, _r_thigh_len, _r_shin_len, target_r, _cur_foot_r_normal, foot_active)
	elif foot_active and _r_foot_idx >= 0 and _cur_foot_r_normal.dot(Vector3.UP) < 0.996:
		_queue_bone_delta(_r_foot_idx, _compute_ankle_slope_quat(skel, _cur_foot_r_normal))

	# Pass B: Accumulate ALL upper-body / torso / head / arm deltas into _pending_bone_deltas and flush ONCE!
	# Counter-rotate Spine/Spine1/Spine2 against Hips Orientation Warping so chest & weapon stay dead-forward!
	if not _suppressed and absf(_cur_orient_warp_yaw) > 0.005:
		var counter := -_cur_orient_warp_yaw
		if _spine_idx >= 0:
			_queue_bone_delta(_spine_idx, _euler_to_quat(Vector3(0.0, counter * 0.34, 0.0)))
		if _spine1_idx >= 0:
			_queue_bone_delta(_spine1_idx, _euler_to_quat(Vector3(0.0, counter * 0.36, 0.0)))
		if _spine2_idx >= 0:
			_queue_bone_delta(_spine2_idx, _euler_to_quat(Vector3(0.0, counter * 0.30, 0.0)))

	# 2. Athletic lean (Spine + Spine1), pivot twist & upper-body aim pitch (Spine1 + Spine2)
	var pivot_yaw := _dyn_pivot_weight * _dyn_pivot_sign * 0.24
	if absf(_cur_lean_roll) > 0.002 or absf(_cur_lean_pitch) > 0.002 or absf(pivot_yaw) > 0.003:
		if _spine_idx >= 0:
			_queue_bone_delta(_spine_idx, _euler_to_quat(Vector3(_cur_lean_pitch * 0.45, pivot_yaw * 0.45, _cur_lean_roll * 0.45)))
		if _spine1_idx >= 0:
			_queue_bone_delta(_spine1_idx, _euler_to_quat(Vector3(_cur_lean_pitch * 0.55, pivot_yaw * 0.55, _cur_lean_roll * 0.55)))

	if absf(_cur_aim_pitch) > 0.003:
		if _spine1_idx >= 0:
			_queue_bone_delta(_spine1_idx, _euler_to_quat(Vector3(_cur_aim_pitch * 0.35, 0.0, 0.0)))
		if _spine2_idx >= 0:
			_queue_bone_delta(_spine2_idx, _euler_to_quat(Vector3(_cur_aim_pitch * 0.65, 0.0, 0.0)))

	# 3. Subtle Natural Chest & Shoulder Breathing (amplified when wounded < 25% HP or under suppression!)
	if not _suppressed and lod_tier == 0:
		var breath_s := sin(_breath_phase) * lerpf(0.014, 0.026, _breath_intensity) * (1.0 + 0.42 * _cur_wounded_weight + 0.22 * _cur_suppression_weight)
		if _spine1_idx >= 0:
			_queue_bone_delta(_spine1_idx, _euler_to_quat(Vector3(-breath_s * 0.65, 0.0, 0.0)))
		if _l_shoulder_idx >= 0:
			_queue_bone_delta(_l_shoulder_idx, _euler_to_quat(Vector3(0.0, 0.0, breath_s * 0.85)))
		if _r_shoulder_idx >= 0:
			_queue_bone_delta(_r_shoulder_idx, _euler_to_quat(Vector3(0.0, 0.0, -breath_s * 0.85)))

	# 4. Combat, Traversal & Tactical IK Layers
	if _cur_wounded_weight > 0.02 and not _suppressed:
		_apply_wounded_stance(skel, _cur_wounded_weight)
	if _cur_cover_brace_weight > 0.02 and not _suppressed:
		_apply_cover_brace(skel, _cur_cover_brace_weight)
	if _cur_cover_peek_blend > 0.02 and not _suppressed and _last_active_peek_state != "none":
		_apply_cover_peek_ik(skel, _last_active_peek_state, _cur_cover_peek_blend)
	if _cur_suppression_weight > 0.02 and not _suppressed:
		_apply_suppression_hunch(skel, _cur_suppression_weight)
	if _cur_clash_weight > 0.02:
		_apply_clash_lockup_pose(skel, _cur_clash_weight)
	elif _cur_saber_form_weight > 0.02 and not _saber_form.is_empty():
		_apply_lightsaber_form_stance(skel, _saber_form, _cur_saber_form_weight)
	if _parry_clash_t > 0.0 and not _suppressed:
		_apply_parry_clash_stance(skel)
	if _evade_slip_t > 0.0 and not _suppressed:
		_apply_precision_evade_slip(skel)
	if (_cur_plunge_descend > 0.02 or _cur_plunge_impact > 0.02) and not _suppressed:
		_apply_aerial_plunge_ik(skel)
	if _cur_wall_run_weight > 0.02 and not _suppressed:
		_apply_wall_run_bank_ik(skel, _cur_wall_run_weight)
	if _hard_land_t > 0.0 and not _suppressed:
		_apply_hard_landing_plant(skel)
	if _cur_wall_touch_weight > 0.02 and not _suppressed and _cur_clash_weight <= 0.02 and _hard_land_t <= 0.0 \
			and _cur_wall_run_weight <= 0.05 and _cur_plunge_descend <= 0.05 and _evade_slip_t <= 0.0 \
			and _squad_signal_t <= 0.0 and (not _is_trooper_holding_two_hand_rifle() or _wall_touch_override_w >= 0.0):
		_apply_wall_touch_ik(skel, _cur_wall_touch_weight)
	if _holster_reach_t > 0.0 and not _suppressed:
		_apply_saber_holster_reach(skel)
	elif _flourish_t > 0.0 and not _suppressed and _cur_clash_weight <= 0.02 and _parry_clash_t <= 0.0 and _evade_slip_t <= 0.0:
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
			_queue_bone_delta(_spine2_idx, _euler_to_quat(Vector3(_cur_look_pitch * 0.18, tot_yaw * 0.20, 0.0)))
		if _neck_idx >= 0:
			_queue_bone_delta(_neck_idx, _euler_to_quat(Vector3(_cur_look_pitch * 0.32, tot_yaw * 0.32, 0.0)))
		if _head_idx >= 0:
			_queue_bone_delta(_head_idx, _euler_to_quat(Vector3(_cur_look_pitch * 0.50, tot_yaw * 0.48, 0.0)))

	# Single batched topological rotation flush for all queued upper-body / stance deltas!
	_flush_batched_rotations(skel)
	if _squad_signal_t > 0.0 and not _suppressed:
		_enforce_squad_signal_rifle_clearance(skel)


func _apply_lightsaber_form_stance(skel: Skeleton3D, form: String, w: float) -> void:
	# Apply canon Lightsaber Form personality coherently via Spine1/Spine2 torso posture so BOTH hands
	# stay 100% locked onto the lightsaber hilt (zero divergent LeftArm/RightArm Euler drift!).
	var hs := -1.0 if _last_left_handed_mirrored else 1.0
	match form:
		"soresu":
			# Form III Soresu (Obi-Wan / Plo Koon): poised 3/4 side-angled defensive profile & calm chest lift
			if _spine1_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(-0.02 * w, -0.08 * w * hs, 0.0)))
			if _spine2_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(-0.02 * w, -0.10 * w * hs, 0.0)))
		"djem_so":
			# Form V Djem So (Anakin / Vader): squared assertive forward power posture
			if _spine1_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(0.07 * w, 0.09 * w * hs, 0.0)))
			if _spine2_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(0.04 * w, 0.05 * w, 0.0)))
		"ataru":
			# Form IV Ataru (Qui-Gon / Shaak Ti / Yoda): coiled agile forward-leaning stance ready to spring
			if _spine1_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(0.10 * w, -0.05 * w, 0.0)))
			if _spine2_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(0.04 * w, -0.03 * w, 0.0)))
		"niman":
			# Form VI Niman / Vaapad (Mace Windu): regal balanced upright centered mid-guard
			if _spine1_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(-0.02 * w, 0.04 * w, 0.0)))
			if _spine2_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(-0.03 * w, 0.05 * w, 0.0)))


func _apply_clash_lockup_pose(skel: Skeleton3D, w: float) -> void:
	# v2.2.0 A3: Coherent two-handed lightsaber blade-lock struggle driven strictly through Spine/Spine1/Spine2
	# with organic multi-frequency shudder strictly < 12 Hz (7.3 Hz + 11.1 Hz, ZERO 36 Hz Nyquist aliasing!),
	# plus coherent contact-point hand/chest steering so opposing blades stay physically locked together!
	var tremor_a := sin(_clash_tremor_time * CLASH_SHUDDER_FREQ_A * TAU) * 0.024 * w
	var tremor_b := cos(_clash_tremor_time * CLASH_SHUDDER_FREQ_B * TAU + 0.65) * 0.013 * w
	var struggle_surge := sin(_clash_tremor_time * 3.8 * TAU) * 0.032 * w
	var steer_pitch := 0.0
	var steer_yaw := 0.0
	if _has_clash_contact and _spine2_idx >= 0 and skel.is_inside_tree():
		var chest_world := skel.global_transform * skel.get_bone_global_pose(_spine2_idx).origin
		var to_c := _clash_contact_world - chest_world
		if to_c.length_squared() > 0.0025:
			var loc_c := (skel.global_basis.orthonormalized().transposed() * to_c).normalized()
			steer_yaw = clampf(atan2(loc_c.x, maxf(loc_c.z, 0.15)), -0.34, 0.34) * w
			steer_pitch = clampf(-asin(clampf(loc_c.y, -0.55, 0.55)) * 0.65, -0.28, 0.28) * w
	if _spine_idx >= 0:
		_queue_bone_delta(_spine_idx, _euler_to_quat(Vector3(
			0.11 * w + struggle_surge * 0.45 + tremor_a * 0.30,
			-0.08 * w + steer_yaw * 0.25,
			tremor_a * 0.32 + tremor_b * 0.20
		)))
	if _spine1_idx >= 0:
		_queue_bone_delta(_spine1_idx, _euler_to_quat(Vector3(
			0.13 * w + struggle_surge * 0.55 + tremor_a * 0.45 + steer_pitch * 0.40,
			-0.10 * w + tremor_b * 0.28 + steer_yaw * 0.35,
			tremor_a * 0.42 + tremor_b * 0.25
		)))
	if _spine2_idx >= 0:
		_queue_bone_delta(_spine2_idx, _euler_to_quat(Vector3(
			0.09 * w + tremor_a * 0.60 + steer_pitch * 0.60,
			0.12 * w + tremor_a * 0.32 + steer_yaw * 0.40,
			tremor_a * 0.50 + tremor_b * 0.32
		)))
	# Symmetric shoulder alignment toward the physical blade clash intersection (preserves two-hand grip!)
	if _has_clash_contact:
		if _l_shoulder_idx >= 0:
			_queue_bone_delta(_l_shoulder_idx, _euler_to_quat(Vector3(steer_pitch * 0.35, steer_yaw * 0.25, 0.0)))
		if _r_shoulder_idx >= 0:
			_queue_bone_delta(_r_shoulder_idx, _euler_to_quat(Vector3(steer_pitch * 0.35, steer_yaw * 0.25, 0.0)))
	# Subtle grounded stance splay on hips/knees complementing the -0.08 m Hips drop & 2-bone knee flex
	if _l_upleg_idx >= 0:
		_queue_bone_delta(_l_upleg_idx, _euler_to_quat(Vector3(-0.08 * w, 0.0, -0.06 * w)))
	if _r_upleg_idx >= 0:
		_queue_bone_delta(_r_upleg_idx, _euler_to_quat(Vector3(-0.08 * w, 0.0, 0.06 * w)))


func _apply_parry_clash_stance(skel: Skeleton3D) -> void:
	# Crisp cross-guard saber parry impact recoil & riposte coil — coherent across Spine chain so hilt grip never drifts!
	var p := 1.0 - clampf(_parry_clash_t / maxf(_parry_clash_dur, 0.01), 0.0, 1.0)
	var snap := sin(pow(p, 0.55) * PI)
	var recoil := sin(minf(p * 3.0, 1.0) * PI)
	var gain := 1.25 if _parry_clash_perfect else 0.92
	var sx := _parry_clash_side
	var ey := _parry_clash_elev
	if _spine_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine_idx, _euler_to_quat(Vector3((-0.07 * recoil + 0.05 * snap) * gain, sx * 0.10 * snap * gain, -sx * 0.06 * snap * gain)))
	if _spine1_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3((-0.11 * recoil - ey * 0.08 * snap) * gain, sx * 0.16 * snap * gain, -sx * 0.08 * snap * gain)))
	if _spine2_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3((-0.12 * recoil - ey * 0.14 * snap) * gain, sx * 0.22 * snap * gain, -sx * 0.10 * snap * gain)))


func _apply_precision_evade_slip(skel: Skeleton3D) -> void:
	# Fallen Order Precision Evade Slip: crisp low athletic shoulder dip & torso twist leaning into evade direction!
	var u := 1.0 - clampf(_evade_slip_t / maxf(_evade_slip_dur, 0.01), 0.0, 1.0)
	var env := sin(pow(u, 0.72) * PI)
	var s := _evade_slip_side # +1.0 = slip right (-X -> +Z roll), -1.0 = slip left (+X -> -Z roll)
	if _hips_idx >= 0:
		_apply_skel_space_delta_rot(skel, _hips_idx, _euler_to_quat(Vector3(0.06 * env, s * 0.14 * env, -s * 0.10 * env)))
	if _spine_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine_idx, _euler_to_quat(Vector3(0.11 * env, -s * 0.15 * env, s * 0.13 * env)))
	if _spine1_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(0.10 * env, -s * 0.18 * env, s * 0.14 * env)))
	if _spine2_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(0.06 * env, -s * 0.14 * env, s * 0.09 * env)))
	# Lead shoulder dips smoothly under incoming swing while keeping saber hands coherently tucked
	if _l_shoulder_idx >= 0:
		_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(0.08 * env, 0.0, (0.14 if s < 0.0 else -0.06) * env)))
	if _r_shoulder_idx >= 0:
		_apply_skel_space_delta_rot(skel, _r_shoulder_idx, _euler_to_quat(Vector3(0.08 * env, 0.0, (-0.14 if s > 0.0 else 0.06) * env)))
	if _neck_idx >= 0:
		_apply_skel_space_delta_rot(skel, _neck_idx, _euler_to_quat(Vector3(-0.08 * env, s * 0.16 * env, -s * 0.12 * env)))
	if _head_idx >= 0:
		_apply_skel_space_delta_rot(skel, _head_idx, _euler_to_quat(Vector3(-0.06 * env, s * 0.18 * env, -s * 0.12 * env)))


func _apply_aerial_plunge_ik(skel: Skeleton3D) -> void:
	# Fallen Order Aerial Plunge Slam: forward diving torso tuck + raised two-hand plunge anticipation!
	var dw := _cur_plunge_descend
	if dw > 0.02:
		if _hips_idx >= 0:
			_apply_skel_space_delta_rot(skel, _hips_idx, _euler_to_quat(Vector3(0.12 * dw, 0.0, 0.0)))
		if _spine_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine_idx, _euler_to_quat(Vector3(0.18 * dw, 0.0, 0.0)))
		if _spine1_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(0.22 * dw, 0.0, 0.0)))
		if _spine2_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(0.16 * dw, 0.0, 0.0)))
		# Symmetric overhead two-hand saber spike anticipation
		if _l_shoulder_idx >= 0:
			_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(-0.18 * dw, 0.0, -0.14 * dw)))
		if _r_shoulder_idx >= 0:
			_apply_skel_space_delta_rot(skel, _r_shoulder_idx, _euler_to_quat(Vector3(-0.18 * dw, 0.0, 0.14 * dw)))
		if _l_arm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.72 * dw, 0.14 * dw, -0.16 * dw)))
		if _r_arm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(-0.72 * dw, -0.14 * dw, 0.16 * dw)))
		if _l_forearm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.30 * dw, 0.0, 0.0)))
		if _r_forearm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _r_forearm_idx, _euler_to_quat(Vector3(-0.30 * dw, 0.0, 0.0)))
		# Dynamic tucked plunge knees (staggered athletic diving silhouette)
		if _l_upleg_idx >= 0:
			_apply_skel_space_delta_rot(skel, _l_upleg_idx, _euler_to_quat(Vector3(-0.56 * dw, 0.0, -0.08 * dw)))
		if _l_leg_idx >= 0:
			_apply_skel_space_delta_rot(skel, _l_leg_idx, _euler_to_quat(Vector3(0.94 * dw, 0.0, 0.0)))
		if _r_upleg_idx >= 0:
			_apply_skel_space_delta_rot(skel, _r_upleg_idx, _euler_to_quat(Vector3(-0.42 * dw, 0.0, 0.08 * dw)))
		if _r_leg_idx >= 0:
			_apply_skel_space_delta_rot(skel, _r_leg_idx, _euler_to_quat(Vector3(0.82 * dw, 0.0, 0.0)))
		if _head_idx >= 0:
			_apply_skel_space_delta_rot(skel, _head_idx, _euler_to_quat(Vector3(-0.26 * dw, 0.0, 0.0)))
	var iw := _cur_plunge_impact
	if iw > 0.02:
		if _spine_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine_idx, _euler_to_quat(Vector3(0.24 * iw, 0.0, 0.0)))
		if _spine1_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(0.20 * iw, 0.08 * iw, 0.0)))


func _apply_wall_run_bank_ik(skel: Skeleton3D, w: float) -> void:
	# Fallen Order Jedi Wall-Run Bank IK: readable +/-18 deg lateral body bank away from wall normal
	# + trailing off-arm balance flare + level-horizon head counter-roll!
	var s: float = 1.0 if _wall_run_side >= 0 else -1.0 # +1 = wall on left (+X) -> bank right (+Z roll)
	var bank: float = s * WALL_RUN_BANK_RAD * w
	var drive_pitch: float = lerpf(0.14, 0.08, _wall_run_progress) * w
	if _hips_idx >= 0:
		_apply_skel_space_delta_rot(skel, _hips_idx, _euler_to_quat(Vector3(drive_pitch * 0.35, -s * 0.06 * w, bank * 0.52)))
	if _spine_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine_idx, _euler_to_quat(Vector3(drive_pitch * 0.45, -s * 0.05 * w, bank * 0.28)))
	if _spine1_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(drive_pitch * 0.35, 0.0, bank * 0.20)))
	# Counter-level neck/head so Jedi gaze stays locked straight down the corridor horizon
	if _neck_idx >= 0:
		_apply_skel_space_delta_rot(skel, _neck_idx, _euler_to_quat(Vector3(-drive_pitch * 0.30, s * 0.04 * w, -bank * 0.38)))
	if _head_idx >= 0:
		_apply_skel_space_delta_rot(skel, _head_idx, _euler_to_quat(Vector3(-drive_pitch * 0.25, s * 0.05 * w, -bank * 0.42)))
	# Trailing off-arm balance flare & wall-side clearance
	if s < 0.0:
		# Wall is on RIGHT (-X): Left off-arm is free on the open side -> dramatic trailing balance flare!
		if _l_shoulder_idx >= 0:
			_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(0.10 * w, 0.0, 0.18 * w)))
		if _l_arm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(0.28 * w, -0.22 * w, 0.56 * w)))
		if _l_forearm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.34 * w, 0.0, 0.12 * w)))
	else:
		# Wall is on LEFT (+X): Left arm brushes lightly along wall while Right saber arm sweeps trailing-outward for balance!
		if _l_shoulder_idx >= 0:
			_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(0.0, 0.0, 0.12 * w)))
		if _l_arm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.28 * w, 0.18 * w, 0.44 * w)))
		if _l_forearm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.32 * w, -0.14 * w, 0.10 * w)))
		if _r_shoulder_idx >= 0:
			_apply_skel_space_delta_rot(skel, _r_shoulder_idx, _euler_to_quat(Vector3(0.08 * w, 0.0, -0.14 * w)))
		if _r_arm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(0.22 * w, 0.18 * w, -0.38 * w)))


func _update_wall_touch_probe(skel: Skeleton3D, dt: float) -> void:
	if _wall_touch_override_w >= 0.0:
		_wall_touch_side = _wall_touch_override_side if _wall_touch_override_side != 0 else 1
		_wall_touch_target = clampf(_wall_touch_override_w, 0.0, 1.0)
	else:
		_wall_probe_accum -= dt
		if _wall_probe_accum <= 0.0:
			_wall_probe_accum = 0.12
			_wall_touch_target = 0.0
			var block_wall_touch: bool = _suppressed or not _is_grounded or lod_tier != 0 \
				or owner_body == null or not is_instance_valid(owner_body) \
				or _cur_wall_run_weight > 0.05 or _cur_plunge_descend > 0.05 or _evade_slip_t > 0.0 \
				or _squad_signal_t > 0.0 or _cur_cover_brace_weight > 0.10 or _cur_cover_peek_blend > 0.10 \
				or _is_trooper_holding_two_hand_rifle()
			if not block_wall_touch:
				if owner_body.get("is_defending") == true or owner_body.get("is_aiming") == true or owner_body.get("in_cover") == true:
					block_wall_touch = true
			if not block_wall_touch:
				var hs := Vector2(owner_body.velocity.x, owner_body.velocity.z).length()
				if hs >= 0.35 and hs <= 6.2:
					var world := skel.get_world_3d()
					if world != null and world.direct_space_state != null:
						if _wall_ray_q == null:
							_wall_ray_q = PhysicsRayQueryParameters3D.new()
							_wall_ray_q.collision_mask = 1
							_wall_ray_q.collide_with_areas = false
							_wall_ray_q.collide_with_bodies = true
						_wall_ray_q.exclude = [owner_body.get_rid()]
						var chest := owner_body.global_position + Vector3.UP * 1.24
						var left_dir := -owner_body.global_basis.x.normalized()
						var right_dir := -left_dir
						var best_dist := 99.0
						var best_side := 0
						# Skip wall touch on whichever hand carries an ignited lightsaber!
						var saber_ignited := false
						var ls_v: Variant = owner_body.get("lightsaber")
						if is_instance_valid(ls_v) and ls_v is Object:
							var ls_obj: Object = ls_v as Object
							if ls_obj.get("is_ignited") == true and not (ls_obj.has_method("is_thrown") and ls_obj.call("is_thrown") == true):
								saber_ignited = true
						var saber_in_left := saber_ignited and _last_left_handed_mirrored
						var saber_in_right := saber_ignited and not _last_left_handed_mirrored
						# Probe LEFT wall (+1)
						if not saber_in_left:
							_wall_ray_q.from = chest
							_wall_ray_q.to = chest + left_dir * 0.64
							var hit_l := world.direct_space_state.intersect_ray(_wall_ray_q)
							if not hit_l.is_empty():
								var dl := chest.distance_to(hit_l["position"] as Vector3)
								if dl < best_dist:
									best_dist = dl
									best_side = 1
						# Probe RIGHT wall (-1)
						if not saber_in_right:
							_wall_ray_q.from = chest
							_wall_ray_q.to = chest + right_dir * 0.64
							var hit_r := world.direct_space_state.intersect_ray(_wall_ray_q)
							if not hit_r.is_empty():
								var dr := chest.distance_to(hit_r["position"] as Vector3)
								if dr < best_dist:
									best_dist = dr
									best_side = -1
						if best_side != 0:
							_wall_touch_side = best_side
							_wall_touch_target = clampf(1.0 - (best_dist - 0.30) / 0.34, 0.25, 1.0)
	var k_wt := 1.0 - exp(-9.0 * dt) if dt > 0.0 else 1.0
	var suppress_wt := _suppressed or (_is_trooper_holding_two_hand_rifle() and _wall_touch_override_w < 0.0)
	_cur_wall_touch_weight = lerpf(_cur_wall_touch_weight, 0.0 if suppress_wt else _wall_touch_target, k_wt)


func _apply_wall_touch_ik(skel: Skeleton3D, w: float) -> void:
	# Bilateral wall-touch palm brush: Left arm for left walls (+1), mirrored Right arm for right walls (-1)!
	if _wall_touch_side >= 0:
		if _l_shoulder_idx >= 0:
			_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(0.0, 0.0, 0.14 * w)))
		if _l_arm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.26 * w, 0.22 * w, 0.48 * w)))
		if _l_forearm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.34 * w, -0.18 * w, 0.12 * w)))
	else:
		if _r_shoulder_idx >= 0:
			_apply_skel_space_delta_rot(skel, _r_shoulder_idx, _euler_to_quat(Vector3(0.0, 0.0, -0.14 * w)))
		if _r_arm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(-0.26 * w, -0.22 * w, -0.48 * w)))
		if _r_forearm_idx >= 0:
			_apply_skel_space_delta_rot(skel, _r_forearm_idx, _euler_to_quat(Vector3(-0.34 * w, 0.18 * w, -0.12 * w)))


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


func _apply_cover_peek_ik(skel: Skeleton3D, peek_state: String, blend: float) -> void:
	# The Division 2 tactical Left/Right/Top Cover-Peek Torso Lean synced with CoverSystem.peek_state & peek_blend!
	var b := clampf(blend, 0.0, 1.0)
	match peek_state:
		"right_peek", "left_peek":
			# +1.0 = right peek (-X in skel space -> +Z roll), -1.0 = left peek (+X -> -Z roll)
			var dir_s: float = 1.0 if peek_state == "right_peek" else -1.0
			# Anchor lower body tight behind the pillar while leaning upper torso ~19 deg around the corner!
			if _hips_idx >= 0:
				_apply_skel_space_delta_rot(skel, _hips_idx, _euler_to_quat(Vector3(0.03 * b, dir_s * 0.06 * b, -dir_s * 0.055 * b)))
			if _spine_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine_idx, _euler_to_quat(Vector3(0.06 * b, -dir_s * 0.05 * b, dir_s * 0.11 * b)))
			if _spine1_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(0.05 * b, -dir_s * 0.06 * b, dir_s * 0.12 * b)))
			if _spine2_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(0.03 * b, -dir_s * 0.06 * b, dir_s * 0.10 * b)))
			# Present weapon shoulder cleanly around the corner edge
			if dir_s > 0.0 and _r_shoulder_idx >= 0:
				_apply_skel_space_delta_rot(skel, _r_shoulder_idx, _euler_to_quat(Vector3(0.08 * b, -0.05 * b, -0.07 * b)))
			elif dir_s < 0.0 and _l_shoulder_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(0.08 * b, 0.05 * b, 0.07 * b)))
			# Counter-roll neck & helmet so visor sights stay dead-level on target!
			if _neck_idx >= 0:
				_apply_skel_space_delta_rot(skel, _neck_idx, _euler_to_quat(Vector3(-0.04 * b, dir_s * 0.04 * b, -dir_s * 0.11 * b)))
			if _head_idx >= 0:
				_apply_skel_space_delta_rot(skel, _head_idx, _euler_to_quat(Vector3(-0.03 * b, dir_s * 0.05 * b, -dir_s * 0.12 * b)))
		"top_peek":
			# Smooth tactical rise & forward stock-brace over low cover lip
			if _spine_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine_idx, _euler_to_quat(Vector3(-0.07 * b, 0.0, 0.0)))
			if _spine1_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(0.06 * b, 0.0, 0.0)))
			if _spine2_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(0.05 * b, 0.0, 0.0)))
			if _r_shoulder_idx >= 0:
				_apply_skel_space_delta_rot(skel, _r_shoulder_idx, _euler_to_quat(Vector3(0.06 * b, 0.0, -0.05 * b)))


func _apply_suppression_hunch(skel: Skeleton3D, w: float) -> void:
	# Subtle Division 2 Suppression Hunch when Trooper suppression > 20.0 (tucking chin & shoulders tight behind cover!).
	var peek_damp := lerpf(1.0, 0.35, _cur_cover_peek_blend)
	var cover_boost := 1.15 if _cur_cover_brace_weight > 0.25 else 0.78
	var eff := clampf(w * peek_damp * cover_boost, 0.0, 1.0)
	if eff <= 0.01:
		return
	if _spine_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine_idx, _euler_to_quat(Vector3(0.11 * eff, 0.0, 0.0)))
	if _spine1_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(0.12 * eff, 0.0, 0.0)))
	if _l_shoulder_idx >= 0:
		_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(0.10 * eff, 0.0, 0.14 * eff)))
	if _r_shoulder_idx >= 0:
		_apply_skel_space_delta_rot(skel, _r_shoulder_idx, _euler_to_quat(Vector3(0.10 * eff, 0.0, -0.14 * eff)))
	if _neck_idx >= 0:
		_apply_skel_space_delta_rot(skel, _neck_idx, _euler_to_quat(Vector3(0.14 * eff, 0.0, 0.0)))
	if _head_idx >= 0:
		_apply_skel_space_delta_rot(skel, _head_idx, _euler_to_quat(Vector3(-0.07 * eff, 0.0, 0.0)))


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
	var hs := -1.0 if _last_left_handed_mirrored else 1.0
	var arm_idx := _l_arm_idx if _last_left_handed_mirrored else _r_arm_idx
	var fore_idx := _l_forearm_idx if _last_left_handed_mirrored else _r_forearm_idx
	if _spine2_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(0.08 * arc, 0.22 * arc * cross_dir * hs, 0.0)))
	if arm_idx >= 0:
		_apply_skel_space_delta_rot(skel, arm_idx, _euler_to_quat(Vector3(-0.44 * arc, 0.62 * arc * cross_dir * hs, 0.24 * arc * hs)))
	if fore_idx >= 0:
		_apply_skel_space_delta_rot(skel, fore_idx, _euler_to_quat(Vector3(-0.56 * arc, 0.30 * arc * hs, 0.0)))


func _apply_saber_flourish(skel: Skeleton3D) -> void:
	var p := 1.0 - clampf(_flourish_t / maxf(_flourish_dur, 0.01), 0.0, 1.0)
	var env := sin(p * PI)
	var spin := sin(p * TAU * 1.5) * env
	var lift := sin(p * PI) * env
	var hs := -1.0 if _last_left_handed_mirrored else 1.0
	var arm_idx := _l_arm_idx if _last_left_handed_mirrored else _r_arm_idx
	var fore_idx := _l_forearm_idx if _last_left_handed_mirrored else _r_forearm_idx
	match _flourish_form:
		"djem_so":
			if arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, arm_idx, _euler_to_quat(Vector3(-0.34 * lift, -0.26 * spin * hs, -0.30 * env * hs)))
			if fore_idx >= 0:
				_apply_skel_space_delta_rot(skel, fore_idx, _euler_to_quat(Vector3(-0.28 * lift, 0.45 * spin * hs, 0.55 * spin * hs)))
		"ataru":
			var fast_twirl := sin(p * TAU * 2.5) * env
			if arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, arm_idx, _euler_to_quat(Vector3(-0.22 * lift, 0.34 * fast_twirl * hs, -0.36 * lift * hs)))
			if fore_idx >= 0:
				_apply_skel_space_delta_rot(skel, fore_idx, _euler_to_quat(Vector3(-0.32 * lift, 0.62 * fast_twirl * hs, 0.42 * fast_twirl * hs)))
		"niman":
			if _spine2_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(0.0, 0.14 * spin * hs, 0.0)))
			if arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, arm_idx, _euler_to_quat(Vector3(-0.28 * lift, 0.24 * spin * hs, -0.20 * env * hs)))
			if fore_idx >= 0:
				_apply_skel_space_delta_rot(skel, fore_idx, _euler_to_quat(Vector3(-0.36 * lift, -0.44 * spin * hs, 0.48 * spin * hs)))
		_:
			# Soresu Form III: poised protective figure-8 flourish
			if arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, arm_idx, _euler_to_quat(Vector3(-0.30 * lift, 0.28 * spin * hs, -0.24 * env * hs)))
			if fore_idx >= 0:
				_apply_skel_space_delta_rot(skel, fore_idx, _euler_to_quat(Vector3(-0.34 * lift, 0.52 * spin * hs, -0.38 * spin * hs)))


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
	# Crisp ramp-in/ramp-out so gesturing LeftHand cleanly exits the 2H rifle forend band without rifle-twist glitches!
	var env := clampf(minf(p * 6.5, (1.0 - p) * 5.5), 0.0, 1.0)
	match _squad_signal:
		"advance":
			var wave := sin(p * TAU * 2.0) * env
			if _l_shoulder_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(-0.08 * env, 0.0, 0.16 * env)))
			if _l_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.96 * env + 0.24 * wave, -0.12 * env, 0.42 * env)))
			if _l_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.48 * env + 0.32 * wave, 0.0, 0.0)))
		"take_cover":
			var pat := sin(p * TAU * 2.4) * env
			if _l_shoulder_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(0.0, 0.0, 0.18 * env)))
			if _l_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.44 * env + 0.16 * pat, 0.26 * env, 0.54 * env)))
			if _l_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.24 * env + 0.20 * pat, 0.0, 0.0)))
		"flank_left":
			# Sharp directional horizontal sweep outward LEFT (+X) ordering flankers around left cover!
			var sweep_l := smoothstep(0.10, 0.65, p)
			var accent_l := sin(clampf((p - 0.10) / 0.60, 0.0, 1.0) * PI)
			if _spine2_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(0.0, 0.12 * env, -0.05 * env)))
			if _l_shoulder_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(-0.10 * env, 0.12 * env, 0.22 * env)))
			if _l_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.78 * env, lerpf(-0.18, 0.72, sweep_l) * env, (0.64 + 0.14 * accent_l) * env)))
			if _l_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.16 * env, 0.22 * sweep_l * env, 0.10 * env)))
		"flank_right":
			# Sharp directional overhead-to-right horizontal sweep (-X), kept high above chest clear of the DC-15S grip!
			var sweep_r := smoothstep(0.10, 0.68, p)
			var arc_r := sin(clampf((p - 0.08) / 0.65, 0.0, 1.0) * PI)
			if _spine2_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(0.0, -0.14 * env, 0.05 * env)))
			if _l_shoulder_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(-0.18 * env, -0.10 * env, 0.18 * env)))
			if _l_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3((-1.18 - 0.12 * arc_r) * env, lerpf(0.32, -0.52, sweep_r) * env, (0.34 - 0.12 * sweep_r) * env)))
			if _l_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.24 * env, -0.26 * sweep_r * env, 0.0)))
		"suppress":
			# Division palm-down double lock pump signaling heavy pinning fire!
			var pump := absf(sin(p * TAU * 1.85)) * env
			if _l_shoulder_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(-0.08 * env, 0.0, 0.20 * env)))
			if _l_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.62 * env + 0.28 * pump, 0.18 * env, 0.56 * env)))
			if _l_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.28 * env + 0.34 * pump, -0.08 * env, 0.0)))
		"grenade_out":
			# Raised warning fist high overhead (0..0.44) -> decisive forward-arc launch cue (0.44..1.0)!
			var cue_t := smoothstep(0.42, 0.72, p)
			if _spine2_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(lerpf(-0.06, 0.10, cue_t) * env, -0.08 * env, 0.0)))
			if _l_shoulder_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(-0.22 * env, 0.0, 0.20 * env)))
			if _l_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(lerpf(-1.38, -0.78, cue_t) * env, lerpf(0.14, -0.16, cue_t) * env, lerpf(0.32, 0.44, cue_t) * env)))
			if _l_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(lerpf(-0.64, -0.12, cue_t) * env, 0.0, 0.0)))
		"cover_blown":
			# Urgent pull-back wave signaling compromised/Force-ripped cover!
			var urgent := sin(p * TAU * 3.0) * env
			if _spine2_idx >= 0:
				_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(0.06 * env, 0.12 * env, -0.06 * env)))
			if _l_shoulder_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(-0.10 * env, 0.10 * env, 0.24 * env)))
			if _l_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.82 * env - 0.24 * urgent, 0.34 * env + 0.22 * urgent, 0.58 * env)))
			if _l_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.52 * env - 0.28 * urgent, 0.16 * env, 0.0)))
		_:
			# "jedi_spotted": sharp freeze/point alert gesture
			if _l_shoulder_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(-0.10 * env, 0.0, 0.18 * env)))
			if _l_arm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(-1.08 * env, -0.06 * env, 0.28 * env)))
			if _l_forearm_idx >= 0:
				_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(-0.18 * env, 0.0, 0.0)))

	# Rifle-twist clearance runs post-flush in _enforce_squad_signal_rifle_clearance() so it measures live updated palms!


func _enforce_squad_signal_rifle_clearance(skel: Skeleton3D) -> void:
	var p := 1.0 - clampf(_squad_signal_t / maxf(_squad_signal_dur, 0.01), 0.0, 1.0)
	var env := clampf(minf(p * 6.5, (1.0 - p) * 5.5), 0.0, 1.0)
	if env > 0.22 and _l_hand_idx >= 0 and _r_hand_idx >= 0 and _l_arm_idx >= 0 and _is_trooper_holding_two_hand_rifle():
		var lh_pos := skel.get_bone_global_pose(_l_hand_idx).origin
		var rh_pos := skel.get_bone_global_pose(_r_hand_idx).origin
		var hand_sep := lh_pos.distance_to(rh_pos)
		if hand_sep < SIGNAL_RIFLE_CLEAR_MIN_DIST:
			var push_k := clampf((SIGNAL_RIFLE_CLEAR_MIN_DIST - hand_sep) / 0.20, 0.25, 1.0)
			_apply_single_bone_delta_no_flush(skel, _l_arm_idx, _euler_to_quat(Vector3(-0.32 * push_k, 0.16 * push_k, 0.44 * push_k)))
			skel.force_update_bone_child_transform(_l_arm_idx)
			_last_flush_call_count += 1


func _apply_directional_deflect_ik(skel: Skeleton3D) -> void:
	# Rotate the entire upper torso + shoulders coherently toward incoming bolt elevation & side
	# so both hands & blade track the shot cleanly WITHOUT separating LeftHand from the lightsaber hilt!
	var p := 1.0 - clampf(_dir_deflect_t / maxf(_dir_deflect_dur, 0.01), 0.0, 1.0)
	var env := sin(p * PI) * (1.16 if _dir_deflect_perfect else 0.90)
	var recoil := sin(minf(p * 3.4, 1.0) * PI) * (0.14 if _dir_deflect_perfect else 0.08)
	var sx := _dir_deflect_side
	var ey := _dir_deflect_elev
	if _spine1_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3((-ey * 0.12 + recoil * 0.35) * env, sx * 0.16 * env, -sx * 0.05 * env)))
	if _spine2_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3((-ey * 0.22 + recoil * 0.55) * env, sx * 0.24 * env, -sx * 0.08 * env)))
	if _r_shoulder_idx >= 0:
		_apply_skel_space_delta_rot(skel, _r_shoulder_idx, _euler_to_quat(Vector3(-ey * 0.08 * env, sx * 0.06 * env, -0.05 * env)))
	if _l_shoulder_idx >= 0:
		_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(-ey * 0.08 * env, sx * 0.06 * env, 0.05 * env)))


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
	if _foot_ray_q == null:
		_foot_ray_q = PhysicsRayQueryParameters3D.new()
		_foot_ray_q.collision_mask = FOOT_GROUND_MASK
		_foot_ray_q.collide_with_areas = false
		_foot_ray_q.collide_with_bodies = true
	_foot_ray_q.from = Vector3(foot_world.x, body_y + FOOT_RAY_UP, foot_world.z)
	_foot_ray_q.to = Vector3(foot_world.x, body_y - FOOT_RAY_DOWN, foot_world.z)
	_foot_ray_q.exclude = [owner_body.get_rid()]
	var hit := space.intersect_ray(_foot_ray_q)
	if hit.is_empty():
		return {"offset_y": 0.0, "normal": Vector3.UP}
	var hit_pos: Vector3 = hit["position"] as Vector3
	var hit_n: Vector3 = (hit["normal"] as Vector3).normalized()
	if hit_n.y < 0.58:
		return {"offset_y": 0.0, "normal": Vector3.UP}
	var delta_y := clampf(hit_pos.y - body_y, -MAX_HIPS_DROP, MAX_FOOT_LIFT)
	return {"offset_y": delta_y, "normal": hit_n}


func _resolve_hit_reaction_modifier() -> HitReactionModifier:
	if _hit_react_ref != null and is_instance_valid(_hit_react_ref):
		return _hit_react_ref
	if _hit_react_resolved:
		return null
	_hit_react_resolved = true
	if owner_body != null and is_instance_valid(owner_body) and owner_body.has_method("get_hit_reaction_modifier"):
		var raw: Variant = owner_body.call("get_hit_reaction_modifier")
		if is_instance_valid(raw) and raw is HitReactionModifier:
			_hit_react_ref = raw as HitReactionModifier
	return _hit_react_ref


func _update_foot_lock(skel: Skeleton3D, foot_idx: int, is_left: bool, foot_active: bool, dt: float) -> Vector3:
	if not foot_active or foot_idx < 0 or owner_body == null or not is_instance_valid(owner_body):
		if is_left:
			_foot_lock_l_active = false
			_foot_lock_l_weight = move_toward(_foot_lock_l_weight, 0.0, dt * 8.0)
		else:
			_foot_lock_r_active = false
			_foot_lock_r_weight = move_toward(_foot_lock_r_weight, 0.0, dt * 8.0)
		return Vector3.ZERO
	var foot_world := skel.global_transform * skel.get_bone_global_pose(foot_idx).origin
	var h_above := foot_world.y - owner_body.global_position.y
	var hs := Vector2(owner_body.velocity.x, owner_body.velocity.z).length()
	var want_lock_context := (_dyn_stop_brace > 0.10 or hs < 0.65 or _tip_step_active)
	var is_active := _foot_lock_l_active if is_left else _foot_lock_r_active
	var lock_pos := _foot_lock_l_pos_world if is_left else _foot_lock_r_pos_world
	var lock_t := _foot_lock_l_timer if is_left else _foot_lock_r_timer
	var lock_w := _foot_lock_l_weight if is_left else _foot_lock_r_weight

	if is_active:
		lock_t -= dt
		var flat_dist := Vector2(foot_world.x - lock_pos.x, foot_world.z - lock_pos.z).length()
		if lock_t <= 0.0 or h_above > FOOT_LOCK_RELEASE_HEIGHT or flat_dist > FOOT_LOCK_MAX_DIST or hs > 1.35:
			is_active = false
	elif want_lock_context and h_above < FOOT_LOCK_PLANT_HEIGHT:
		is_active = true
		lock_pos = foot_world
		lock_t = FOOT_LOCK_DURATION
		_foot_lock_engagements += 1

	lock_w = move_toward(lock_w, 1.0 if is_active else 0.0, dt * (14.0 if is_active else 7.5))
	if is_left:
		_foot_lock_l_active = is_active
		_foot_lock_l_pos_world = lock_pos
		_foot_lock_l_timer = lock_t
		_foot_lock_l_weight = lock_w
	else:
		_foot_lock_r_active = is_active
		_foot_lock_r_pos_world = lock_pos
		_foot_lock_r_timer = lock_t
		_foot_lock_r_weight = lock_w
	if lock_w <= 0.01:
		return Vector3.ZERO
	var delta_world := Vector3(lock_pos.x - foot_world.x, 0.0, lock_pos.z - foot_world.z).limit_length(FOOT_LOCK_MAX_DIST)
	var delta_skel := skel.global_basis.orthonormalized().transposed() * delta_world
	delta_skel.y = 0.0
	return delta_skel * lock_w


## True 3D Analytical 2-Bone Foot-IK Solver (v2.2.0 A2):
## Solves hip -> knee -> ankle strictly in the anatomical knee-pole hinge plane derived from the live pose
## (zero Euler-X sideways knee bending when hips are rotated/warped!) with zero redundant C++ child flushes.
func _solve_two_bone_leg_ik(
	skel: Skeleton3D,
	upleg_idx: int,
	leg_idx: int,
	foot_idx: int,
	l1: float,
	l2: float,
	target_foot_skel: Vector3,
	floor_normal: Vector3,
	apply_slope: bool
) -> void:
	var h_pos := skel.get_bone_global_pose(upleg_idx).origin
	var k_pos := skel.get_bone_global_pose(leg_idx).origin
	var a_pos := skel.get_bone_global_pose(foot_idx).origin
	var v1 := k_pos - h_pos
	var v2 := a_pos - k_pos
	var len1 := maxf(v1.length(), l1)
	var len2 := maxf(v2.length(), l2)
	if len1 < 0.05 or len2 < 0.05:
		return

	# Anatomical knee pole from animated hip->knee->ankle plane (fallback to hips forward +Z in skeleton space)
	var hips_fwd := skel.get_bone_global_pose(_hips_idx).basis.z.normalized() if _hips_idx >= 0 else Vector3(0.0, 0.0, 1.0)
	var ha := a_pos - h_pos
	var ha_dir := ha.normalized() if ha.length_squared() > 0.0001 else Vector3.DOWN
	var anim_bend := v1 - ha_dir * v1.dot(ha_dir)
	var pole_dir := anim_bend.normalized() if anim_bend.length_squared() > 0.0009 else hips_fwd
	if pole_dir.dot(hips_fwd) < -0.15:
		pole_dir = hips_fwd

	var ht := target_foot_skel - h_pos
	var ht_len := ht.length()
	if ht_len < 0.01:
		return
	var max_reach := (len1 + len2) * 0.994
	var min_reach := absf(len1 - len2) + 0.04
	var d := clampf(ht_len, min_reach, max_reach)
	var dir_ht := ht / ht_len

	var ortho_pole := pole_dir - dir_ht * pole_dir.dot(dir_ht)
	if ortho_pole.length_squared() < 0.0001:
		ortho_pole = hips_fwd - dir_ht * hips_fwd.dot(dir_ht)
	if ortho_pole.length_squared() < 0.0001:
		ortho_pole = Vector3(0.0, 0.0, 1.0)
	ortho_pole = ortho_pole.normalized()

	var cos_hip := clampf((len1 * len1 + d * d - len2 * len2) / maxf(2.0 * len1 * d, 0.0001), -1.0, 1.0)
	var sin_hip := sqrt(maxf(0.0, 1.0 - cos_hip * cos_hip))
	var k_new := h_pos + (dir_ht * cos_hip + ortho_pole * sin_hip) * len1
	var t_clamped := h_pos + dir_ht * d

	var q_hip := _quat_from_to(v1.normalized(), (k_new - h_pos).normalized())
	var v2_after_hip := q_hip * v2
	var q_knee := _quat_from_to(v2_after_hip.normalized(), (t_clamped - k_new).normalized())

	# Write Hip -> Knee -> Ankle directly in local space using tracked parent global bases (ZERO C++ subtree flushes!)
	var p_up := skel.get_bone_parent(upleg_idx)
	var p_up_b := skel.get_bone_global_pose(p_up).basis.orthonormalized() if p_up >= 0 else Basis.IDENTITY
	var up_g_old := skel.get_bone_global_pose(upleg_idx).basis.orthonormalized()
	var up_g_new := (Basis(q_hip) * up_g_old).orthonormalized()
	var up_local_q := (p_up_b.transposed() * up_g_new).orthonormalized().get_rotation_quaternion()
	if up_local_q.is_finite():
		skel.set_bone_pose_rotation(upleg_idx, up_local_q)

	var leg_g_after_hip := (up_g_new * Basis(skel.get_bone_pose_rotation(leg_idx))).orthonormalized()
	var leg_g_new := (Basis(q_knee) * leg_g_after_hip).orthonormalized()
	var leg_local_q := (up_g_new.transposed() * leg_g_new).orthonormalized().get_rotation_quaternion()
	if leg_local_q.is_finite():
		skel.set_bone_pose_rotation(leg_idx, leg_local_q)

	var foot_g_old := skel.get_bone_global_pose(foot_idx).basis.orthonormalized()
	var slope_q := _compute_ankle_slope_quat(skel, floor_normal) if apply_slope else Quaternion.IDENTITY
	var foot_g_target := (Basis(slope_q) * foot_g_old).orthonormalized()
	var foot_local_q := (leg_g_new.transposed() * foot_g_target).orthonormalized().get_rotation_quaternion()
	if foot_local_q.is_finite():
		skel.set_bone_pose_rotation(foot_idx, foot_local_q)


func _compute_ankle_slope_quat(skel: Skeleton3D, floor_normal: Vector3) -> Quaternion:
	var skel_inv_basis := skel.global_basis.orthonormalized().transposed()
	var n_loc := (skel_inv_basis * floor_normal).normalized()
	var pitch := clampf(atan2(n_loc.z, maxf(n_loc.y, 0.25)), -MAX_ANKLE_TILT_RAD, MAX_ANKLE_TILT_RAD)
	var roll := clampf(-atan2(n_loc.x, maxf(n_loc.y, 0.25)), -MAX_ANKLE_TILT_RAD, MAX_ANKLE_TILT_RAD)
	if absf(pitch) > 0.01 or absf(roll) > 0.01:
		return _euler_to_quat(Vector3(pitch, 0.0, roll))
	return Quaternion.IDENTITY


static func _quat_from_to(from_v: Vector3, to_v: Vector3) -> Quaternion:
	var a := from_v.normalized()
	var b := to_v.normalized()
	var d := clampf(a.dot(b), -1.0, 1.0)
	if d > 0.99999:
		return Quaternion.IDENTITY
	if d < -0.99999:
		var ortho := a.cross(Vector3.RIGHT)
		if ortho.length_squared() < 0.0001:
			ortho = a.cross(Vector3(0.0, 0.0, 1.0))
		return Quaternion(ortho.normalized(), PI)
	return Quaternion(a, b)


static func _euler_to_quat(e: Vector3) -> Quaternion:
	var qy := Quaternion(Vector3.UP, e.y)
	var qx := Quaternion(Vector3.RIGHT, e.x)
	var qz := Quaternion(Vector3.BACK, e.z)
	return (qy * qx * qz).normalized()


## Queues a skeleton-space delta rotation onto `bone_idx` for single-pass batched flush (v2.2.0 Perf).
func _queue_bone_delta(bone_idx: int, skel_delta_q: Quaternion) -> void:
	if bone_idx < 0:
		return
	if _pending_bone_deltas.has(bone_idx):
		var prev_q: Quaternion = _pending_bone_deltas[bone_idx] as Quaternion
		_pending_bone_deltas[bone_idx] = (skel_delta_q * prev_q).normalized()
	else:
		_pending_bone_deltas[bone_idx] = skel_delta_q


## Backward-compatible wrapper routing all layer calls through the batched delta accumulator!
func _apply_skel_space_delta_rot(_skel: Skeleton3D, bone_idx: int, skel_delta_q: Quaternion) -> void:
	_queue_bone_delta(bone_idx, skel_delta_q)


## Single-pass topological rotation flush: propagates parent global bases in GDScript with ZERO per-bone
## `force_update_bone_child_transform` calls, followed by ONE skeleton-wide update for downstream modifiers!
func _flush_batched_rotations(skel: Skeleton3D) -> void:
	if _pending_bone_deltas.is_empty():
		return
	var updated_g: Dictionary = {}
	for bone_idx in _topo_upper_bones:
		var parent_idx := skel.get_bone_parent(bone_idx)
		var has_delta := _pending_bone_deltas.has(bone_idx)
		var parent_updated := parent_idx >= 0 and updated_g.has(parent_idx)
		if not has_delta and not parent_updated:
			continue
		if parent_idx < 0:
			var cur_root := skel.get_bone_pose_rotation(bone_idx)
			var q_d: Quaternion = _pending_bone_deltas[bone_idx] as Quaternion
			var new_root := (q_d * cur_root).normalized()
			skel.set_bone_pose_rotation(bone_idx, new_root)
			updated_g[bone_idx] = Basis(new_root).orthonormalized()
			continue
		var p_b: Basis = (updated_g[parent_idx] as Basis) if parent_updated else skel.get_bone_global_pose(parent_idx).basis.orthonormalized()
		var cur_g := (p_b * Basis(skel.get_bone_pose_rotation(bone_idx))).orthonormalized()
		if has_delta:
			var q_d2: Quaternion = _pending_bone_deltas[bone_idx] as Quaternion
			var new_g := (Basis(q_d2) * cur_g).orthonormalized()
			var new_local_q := (p_b.transposed() * new_g).orthonormalized().get_rotation_quaternion()
			if new_local_q.is_finite():
				skel.set_bone_pose_rotation(bone_idx, new_local_q)
			updated_g[bone_idx] = new_g
		else:
			updated_g[bone_idx] = cur_g
	_pending_bone_deltas.clear()
	if _hips_idx >= 0:
		skel.force_update_bone_child_transform(_hips_idx)
		_last_flush_call_count += 1


static func _apply_single_bone_delta_no_flush(skel: Skeleton3D, bone_idx: int, skel_delta_q: Quaternion) -> void:
	if bone_idx < 0:
		return
	var parent_idx := skel.get_bone_parent(bone_idx)
	if parent_idx < 0:
		var cur_root := skel.get_bone_pose_rotation(bone_idx)
		skel.set_bone_pose_rotation(bone_idx, (skel_delta_q * cur_root).normalized())
		return
	var p_b := skel.get_bone_global_pose(parent_idx).basis.orthonormalized()
	var cur_g := skel.get_bone_global_pose(bone_idx).basis.orthonormalized()
	var new_g := (Basis(skel_delta_q) * cur_g).orthonormalized()
	var new_local_q := (p_b.transposed() * new_g).orthonormalized().get_rotation_quaternion()
	if new_local_q.is_finite():
		skel.set_bone_pose_rotation(bone_idx, new_local_q)
