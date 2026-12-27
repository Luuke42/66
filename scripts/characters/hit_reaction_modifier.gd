class_name HitReactionModifier
extends SkeletonModifier3D
## Physics-driven directional hit-reaction SkeletonModifier3D (v1.25.0).
##
## Drives 4 coupled second-order spring-damper chains directly over live animation:
##   1. Progressive Spine S-curve (`Spine` -> `Spine1` -> `Spine2`) whipping & twisting along
##      the EXACT 3D slash / knockback vector.
##   2. Inertial Head/Neck whiplash (`Neck` + `Head`) lagging behind torso recoil and snapping
##      violently on helmet/upper-chest strikes.
##   3. Struck-side & off-side Arm guard-break flail (`LeftArm`/`LeftForeArm`, `RightArm`/`RightForeArm`)
##      that knocks the trooper's blaster visibly off-line while PistolStanceModifier keeps the
##      rifle firmly gripped without torso clipping.
##   4. Weighty Hips vertical buckle + knee flex (`Hips`, `LeftUpLeg`/`LeftLeg`, `RightUpLeg`/`RightLeg`)
##      so the trooper visibly fights to stay upright on every slash, heavy cleave, stab, or bash.
##
## Mount BEFORE PistolStanceModifier on Skeleton3D so arm-torso clearance and two-hand weapon sync
## run cleanly on top of the staggered pose.

const SPINE_STIFFNESS := 128.0
const SPINE_DAMPING := 14.2
const HEAD_STIFFNESS := 105.0
const HEAD_DAMPING := 11.4
const ARM_STIFFNESS := 112.0
const ARM_DAMPING := 13.8
const HIPS_STIFFNESS := 125.0
const HIPS_DAMPING := 14.6

const COMBO_WINDOW_SEC := 0.90
const SLEEP_EPS := 0.0025

# Coupled spring states in canonical Skeleton3D space (+X = Left, +Y = Up, +Z = Forward).
# Euler angles (radians): x = pitch (+ forward / - backward), y = yaw (+ turn left / - turn right), z = roll (+ lean right / - lean left).
var _torso_ang: Vector3 = Vector3.ZERO
var _torso_vel: Vector3 = Vector3.ZERO
var _head_ang: Vector3 = Vector3.ZERO
var _head_vel: Vector3 = Vector3.ZERO
var _arm_l_ang: Vector3 = Vector3.ZERO
var _arm_l_vel: Vector3 = Vector3.ZERO
var _arm_r_ang: Vector3 = Vector3.ZERO
var _arm_r_vel: Vector3 = Vector3.ZERO
var _hips_drop: float = 0.0
var _hips_drop_vel: float = 0.0
var _hips_shift: Vector2 = Vector2.ZERO
var _hips_shift_vel: Vector2 = Vector2.ZERO
var _knee_l: float = 0.0
var _knee_r: float = 0.0

var _active_react: bool = false
var _combo_count: int = 0
var _combo_timer: float = 0.0
var _last_hit_zone: String = ""
var _last_hit_kind: String = ""
var _peak_torso_deg: float = 0.0
var _peak_hips_drop: float = 0.0

var _cached_skel_id: int = 0
var _hips_idx: int = -1
var _spine_idx: int = -1
var _spine1_idx: int = -1
var _spine2_idx: int = -1
var _neck_idx: int = -1
var _head_idx: int = -1
var _l_arm_idx: int = -1
var _l_forearm_idx: int = -1
var _r_arm_idx: int = -1
var _r_forearm_idx: int = -1
var _l_upleg_idx: int = -1
var _l_leg_idx: int = -1
var _r_upleg_idx: int = -1
var _r_leg_idx: int = -1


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
	_l_arm_idx = skel.find_bone("LeftArm")
	_l_forearm_idx = skel.find_bone("LeftForeArm")
	_r_arm_idx = skel.find_bone("RightArm")
	_r_forearm_idx = skel.find_bone("RightForeArm")
	_l_upleg_idx = skel.find_bone("LeftUpLeg")
	_l_leg_idx = skel.find_bone("LeftLeg")
	_r_upleg_idx = skel.find_bone("RightUpLeg")
	_r_leg_idx = skel.find_bone("RightLeg")


## Injects an immediate directional impact impulse from world-space strike data.
## `kind`: "light", "combo_finisher", "heavy", "stab", "melee", "headshot", "deflect", "blaster".
func apply_hit_impulse(
	owner_node: Node3D,
	world_hit_pos: Vector3,
	world_knockback: Vector3,
	world_slash_dir: Vector3 = Vector3.ZERO,
	kind: String = "light",
	damage: float = 34.0
) -> void:
	var skel := get_skeleton()
	if skel == null or owner_node == null or not is_instance_valid(owner_node):
		return
	_cache_bones(skel)

	# Combo stacking: repeated hits within COMBO_WINDOW_SEC escalate stagger dramatism!
	if _combo_timer > 0.0 and kind in ["light", "combo_finisher", "heavy", "melee"]:
		_combo_count = mini(_combo_count + 1, 4)
	else:
		_combo_count = 1
	_combo_timer = COMBO_WINDOW_SEC
	var combo_mult := 1.0 + 0.16 * float(_combo_count - 1)

	# Convert world vectors into Skeleton3D canonical local space (+X = Left, +Y = Up, +Z = Forward).
	var skel_inv := skel.global_transform.affine_inverse()
	var skel_basis_inv := skel.global_basis.orthonormalized().transposed()
	var hit_loc := skel_inv * world_hit_pos if world_hit_pos.length_squared() > 0.0001 else Vector3(0.0, 1.24, 0.14)
	var kb_loc := skel_basis_inv * world_knockback
	var slash_loc := skel_basis_inv * world_slash_dir

	# Determine anatomical hit zone from local hit coordinates
	var zone := _classify_hit_zone(hit_loc)
	_last_hit_zone = zone
	_last_hit_kind = kind

	# Compute push direction in Skeleton3D space (+Z forward, -Z backward, +X left, -X right)
	var push_dir := kb_loc
	if push_dir.length_squared() < 0.01:
		push_dir = Vector3(0.0, 0.0, -1.0)
	else:
		push_dir = push_dir.normalized()

	var slash_n := slash_loc.normalized() if slash_loc.length_squared() > 0.001 else Vector3.ZERO
	# Horizontal sweep sign (+1 = sweeping toward character's Left (+X), -1 = sweeping toward Right (-X))
	var sweep_x := slash_n.x if slash_n.length_squared() > 0.01 else push_dir.x
	if absf(sweep_x) < 0.12:
		# Fallback to hit lateral offset or alternating combo twist so straight hits still have organic twist
		if absf(hit_loc.x) > 0.05:
			sweep_x = -signf(hit_loc.x) * 0.75
		else:
			sweep_x = 0.75 if (_combo_count % 2 == 1) else -0.75

	# Strength scaling by hit kind & damage
	var dmg_scale := clampf(damage / 34.0, 0.55, 1.65)
	var strength := 1.0
	match kind:
		"heavy":
			strength = 1.55
		"combo_finisher":
			strength = 1.42
		"stab":
			strength = 1.38
		"melee":
			strength = 1.25
		"light":
			strength = 1.12
		"deflect":
			strength = 0.82
		"headshot":
			strength = 0.78
		"blaster":
			strength = 0.42
		_:
			strength = 0.85
	strength *= combo_mult * lerpf(0.85, 1.18, clampf((dmg_scale - 0.55) / 1.1, 0.0, 1.0))

	# Front (+Z push means hit from behind -> pitch forward +X) vs Back (-Z push means hit from front -> snap backward -X)
	var front_hit := push_dir.z <= 0.15
	var pitch_dir := -1.0 if front_hit else 1.0

	var add_torso_vel := Vector3.ZERO
	var add_head_vel := Vector3.ZERO
	var add_arm_l := Vector3.ZERO
	var add_arm_r := Vector3.ZERO
	var add_hips_drop := 0.0
	var add_hips_shift := Vector2.ZERO
	var k_l := 0.0
	var k_r := 0.0

	match kind:
		"heavy":
			# Crushing downward cleave: violent forward crunch + twist along cut + deep knee buckle!
			add_torso_vel = Vector3(
				deg_to_rad(320.0) * strength * (1.0 if slash_n.y < -0.25 else pitch_dir * 0.95),
				deg_to_rad(460.0) * clampf(sweep_x, -1.0, 1.0) * strength,
				deg_to_rad(-270.0) * clampf(sweep_x, -1.0, 1.0) * strength
			)
			add_head_vel = Vector3(deg_to_rad(-390.0) * strength, deg_to_rad(420.0) * sweep_x * strength, deg_to_rad(-220.0) * sweep_x * strength)
			add_arm_l = Vector3(deg_to_rad(-280.0), deg_to_rad(220.0), deg_to_rad(-360.0)) * strength
			add_arm_r = Vector3(deg_to_rad(-260.0), deg_to_rad(-240.0), deg_to_rad(380.0)) * strength
			add_hips_drop = -2.15 * strength
			add_hips_shift = Vector2(push_dir.x, push_dir.z) * (1.35 * strength)
			k_l = 0.52 * strength
			k_r = 0.46 * strength
		"stab":
			# Hollow gut-fold inward around the impaling blade + arms clutching/splaying + head drop
			add_torso_vel = Vector3(deg_to_rad(380.0) * strength, deg_to_rad(140.0 * sweep_x) * strength, deg_to_rad(-110.0 * sweep_x) * strength)
			add_head_vel = Vector3(deg_to_rad(310.0) * strength, deg_to_rad(-120.0 * sweep_x) * strength, 0.0)
			add_arm_l = Vector3(deg_to_rad(240.0), deg_to_rad(-160.0), deg_to_rad(220.0)) * strength
			add_arm_r = Vector3(deg_to_rad(240.0), deg_to_rad(160.0), deg_to_rad(-220.0)) * strength
			add_hips_drop = -1.65 * strength
			add_hips_shift = Vector2(0.0, -0.85 * strength)
			k_l = 0.40 * strength
			k_r = 0.40 * strength
		"combo_finisher":
			# Massive spinning cross-chest whip across the torso!
			add_torso_vel = Vector3(
				deg_to_rad(310.0) * pitch_dir * strength,
				deg_to_rad(540.0) * clampf(sweep_x, -1.0, 1.0) * strength,
				deg_to_rad(-310.0) * clampf(sweep_x, -1.0, 1.0) * strength
			)
			add_head_vel = Vector3(deg_to_rad(360.0) * pitch_dir * strength, deg_to_rad(520.0) * sweep_x * strength, deg_to_rad(-260.0) * sweep_x * strength)
			add_arm_l = Vector3(deg_to_rad(-250.0), deg_to_rad(210.0), deg_to_rad(-340.0)) * strength
			add_arm_r = Vector3(deg_to_rad(-280.0), deg_to_rad(-240.0), deg_to_rad(360.0)) * strength
			add_hips_drop = -1.75 * strength
			add_hips_shift = Vector2(push_dir.x, push_dir.z) * (1.20 * strength)
			k_l = 0.44 * strength
			k_r = 0.36 * strength
		"melee":
			# Heavy kinetic rifle-butt smash backward + snapping chin up!
			add_torso_vel = Vector3(
				deg_to_rad(330.0) * pitch_dir * strength,
				deg_to_rad(340.0) * clampf(sweep_x, -1.0, 1.0) * strength,
				deg_to_rad(-210.0) * clampf(sweep_x, -1.0, 1.0) * strength
			)
			add_head_vel = Vector3(deg_to_rad(420.0) * pitch_dir * strength, deg_to_rad(320.0) * sweep_x * strength, deg_to_rad(-180.0) * sweep_x * strength)
			add_arm_l = Vector3(deg_to_rad(-220.0), deg_to_rad(180.0), deg_to_rad(-280.0)) * strength
			add_arm_r = Vector3(deg_to_rad(-240.0), deg_to_rad(-200.0), deg_to_rad(290.0)) * strength
			add_hips_drop = -1.35 * strength
			add_hips_shift = Vector2(push_dir.x, push_dir.z) * (1.05 * strength)
			k_l = 0.34 * strength
			k_r = 0.30 * strength
		"headshot":
			# Sharp Phase II helmet snap-back + subtle chest recoil
			add_torso_vel = Vector3(deg_to_rad(145.0) * pitch_dir * strength, deg_to_rad(165.0) * sweep_x * strength, deg_to_rad(-95.0) * sweep_x * strength)
			add_head_vel = Vector3(deg_to_rad(490.0) * pitch_dir * strength, deg_to_rad(390.0) * sweep_x * strength, deg_to_rad(-240.0) * sweep_x * strength)
			add_hips_drop = -0.45 * strength
			k_l = 0.14 * strength
			k_r = 0.14 * strength
		"blaster", "deflect":
			# Crisp localized Battlefront II armor bolt flinch on exact struck shoulder/chest/head
			add_torso_vel = Vector3(deg_to_rad(135.0) * pitch_dir * strength, deg_to_rad(210.0) * sweep_x * strength, deg_to_rad(-110.0) * sweep_x * strength)
			add_head_vel = Vector3(deg_to_rad(180.0) * pitch_dir * strength, deg_to_rad(190.0) * sweep_x * strength, deg_to_rad(-110.0) * sweep_x * strength)
			if zone == "arm_l" or zone == "chest_l":
				add_arm_l = Vector3(deg_to_rad(-160.0), deg_to_rad(120.0), deg_to_rad(-210.0)) * strength
			elif zone == "arm_r" or zone == "chest_r":
				add_arm_r = Vector3(deg_to_rad(-160.0), deg_to_rad(-120.0), deg_to_rad(210.0)) * strength
			add_hips_drop = -0.35 * strength
			add_hips_shift = Vector2(push_dir.x, push_dir.z) * (0.45 * strength)
		_:
			# "light" lightsaber slash: crisp directional slash-whip, helmet lag-snap, struck-arm guard break, knee buckle!
			add_torso_vel = Vector3(
				deg_to_rad(275.0) * pitch_dir * strength,
				deg_to_rad(475.0) * clampf(sweep_x, -1.0, 1.0) * strength,
				deg_to_rad(-255.0) * clampf(sweep_x, -1.0, 1.0) * strength
			)
			add_head_vel = Vector3(
				deg_to_rad(350.0) * pitch_dir * strength,
				deg_to_rad(440.0) * clampf(sweep_x, -1.0, 1.0) * strength,
				deg_to_rad(-210.0) * clampf(sweep_x, -1.0, 1.0) * strength
			)
			if sweep_x > 0.0:
				# Sweeping Right -> Left: right shoulder & arm knocked wide back, left arm recoils across
				add_arm_r = Vector3(deg_to_rad(-260.0), deg_to_rad(-220.0), deg_to_rad(330.0)) * strength
				add_arm_l = Vector3(deg_to_rad(-130.0), deg_to_rad(110.0), deg_to_rad(-180.0)) * strength
			else:
				# Sweeping Left -> Right: left shoulder & arm flung wide, right rifle hand wrenches right
				add_arm_l = Vector3(deg_to_rad(-270.0), deg_to_rad(220.0), deg_to_rad(-340.0)) * strength
				add_arm_r = Vector3(deg_to_rad(-160.0), deg_to_rad(-140.0), deg_to_rad(220.0)) * strength
			add_hips_drop = -1.25 * strength
			add_hips_shift = Vector2(push_dir.x, push_dir.z) * (0.95 * strength)
			k_l = 0.32 * strength
			k_r = 0.24 * strength

	# Anatomical zone accents (head whip boost, leg buckle boost, shoulder twist boost!)
	match zone:
		"head":
			add_head_vel *= 1.42
		"leg_l":
			add_hips_drop *= 1.35
			k_l = maxf(k_l, 0.56 * strength)
			add_torso_vel.z -= deg_to_rad(140.0) * strength
		"leg_r":
			add_hips_drop *= 1.35
			k_r = maxf(k_r, 0.56 * strength)
			add_torso_vel.z += deg_to_rad(140.0) * strength
		"arm_l", "chest_l":
			add_arm_l *= 1.25
		"arm_r", "chest_r":
			add_arm_r *= 1.25

	# Inject angular velocities + instant 1-frame snap impulse so Frame 1 after hitstop already shows impact deformation!
	_torso_vel += add_torso_vel
	_torso_ang += add_torso_vel * 0.022
	_head_vel += add_head_vel
	_head_ang += add_head_vel * 0.016
	_arm_l_vel += add_arm_l
	_arm_l_ang += add_arm_l * 0.020
	_arm_r_vel += add_arm_r
	_arm_r_ang += add_arm_r * 0.020
	_hips_drop_vel += add_hips_drop
	_hips_drop += add_hips_drop * 0.018
	_hips_shift_vel += add_hips_shift
	_knee_l = clampf(_knee_l + k_l, 0.0, 0.78)
	_knee_r = clampf(_knee_r + k_r, 0.0, 0.78)

	_clamp_state()
	_active_react = true
	active = true
	influence = 1.0


func reset_reaction() -> void:
	_torso_ang = Vector3.ZERO
	_torso_vel = Vector3.ZERO
	_head_ang = Vector3.ZERO
	_head_vel = Vector3.ZERO
	_arm_l_ang = Vector3.ZERO
	_arm_l_vel = Vector3.ZERO
	_arm_r_ang = Vector3.ZERO
	_arm_r_vel = Vector3.ZERO
	_hips_drop = 0.0
	_hips_drop_vel = 0.0
	_hips_shift = Vector2.ZERO
	_hips_shift_vel = Vector2.ZERO
	_knee_l = 0.0
	_knee_r = 0.0
	_combo_count = 0
	_combo_timer = 0.0
	_active_react = false


func is_reacting() -> bool:
	return _active_react


## Normalized [0..1] severity of the active hit reaction (used by TrooperController to relax aim stance).
func get_reaction_intensity() -> float:
	if not _active_react:
		return 0.0
	var ang_mag := _torso_ang.length() + _head_ang.length() * 0.45 + absf(_hips_drop) * 4.0
	return clampf(ang_mag / 0.85, 0.0, 1.0)


func get_debug_telemetry() -> Dictionary:
	return {
		"active": _active_react,
		"torso_deg": Vector3(rad_to_deg(_torso_ang.x), rad_to_deg(_torso_ang.y), rad_to_deg(_torso_ang.z)),
		"head_deg": Vector3(rad_to_deg(_head_ang.x), rad_to_deg(_head_ang.y), rad_to_deg(_head_ang.z)),
		"hips_drop_m": _hips_drop,
		"peak_torso_deg": _peak_torso_deg,
		"peak_hips_drop_m": _peak_hips_drop,
		"combo_count": _combo_count,
		"last_zone": _last_hit_zone,
		"last_kind": _last_hit_kind,
	}


func _classify_hit_zone(hit_loc: Vector3) -> String:
	if hit_loc.y >= 1.52:
		return "head"
	if hit_loc.y <= 0.86:
		return "leg_l" if hit_loc.x >= 0.0 else "leg_r"
	if hit_loc.z < -0.10:
		return "back"
	if hit_loc.x > 0.16:
		return "arm_l"
	if hit_loc.x < -0.16:
		return "arm_r"
	if hit_loc.x > 0.05:
		return "chest_l"
	if hit_loc.x < -0.05:
		return "chest_r"
	return "chest_c"


func _clamp_state() -> void:
	_torso_ang = Vector3(
		clampf(_torso_ang.x, deg_to_rad(-44.0), deg_to_rad(42.0)),
		clampf(_torso_ang.y, deg_to_rad(-54.0), deg_to_rad(54.0)),
		clampf(_torso_ang.z, deg_to_rad(-30.0), deg_to_rad(30.0))
	)
	_head_ang = Vector3(
		clampf(_head_ang.x, deg_to_rad(-48.0), deg_to_rad(44.0)),
		clampf(_head_ang.y, deg_to_rad(-56.0), deg_to_rad(56.0)),
		clampf(_head_ang.z, deg_to_rad(-28.0), deg_to_rad(28.0))
	)
	_arm_l_ang = Vector3(
		clampf(_arm_l_ang.x, deg_to_rad(-58.0), deg_to_rad(48.0)),
		clampf(_arm_l_ang.y, deg_to_rad(-48.0), deg_to_rad(52.0)),
		clampf(_arm_l_ang.z, deg_to_rad(-65.0), deg_to_rad(42.0))
	)
	_arm_r_ang = Vector3(
		clampf(_arm_r_ang.x, deg_to_rad(-58.0), deg_to_rad(48.0)),
		clampf(_arm_r_ang.y, deg_to_rad(-52.0), deg_to_rad(48.0)),
		clampf(_arm_r_ang.z, deg_to_rad(-42.0), deg_to_rad(65.0))
	)
	_hips_drop = clampf(_hips_drop, -0.22, 0.04)
	_hips_shift = Vector2(clampf(_hips_shift.x, -0.12, 0.12), clampf(_hips_shift.y, -0.14, 0.12))


func _step_spring_v3(pos: Vector3, vel: Vector3, k: float, c: float, dt: float) -> Array:
	var acc := -k * pos - c * vel
	var new_vel := vel + acc * dt
	var new_pos := pos + new_vel * dt
	return [new_pos, new_vel]


func _process_modification_with_delta(delta: float) -> void:
	if _combo_timer > 0.0:
		_combo_timer = maxf(0.0, _combo_timer - maxf(delta, 0.0))
		if _combo_timer <= 0.0:
			_combo_count = 0
	if not _active_react:
		return
	var skel := get_skeleton()
	if skel == null:
		return
	_cache_bones(skel)

	# Integrate coupled spring-damper chains (clamped dt for rock-solid stability at any FPS / hitstop resume)
	var dt := clampf(delta, 0.0, 0.033)
	if dt > 0.0:
		var t_res := _step_spring_v3(_torso_ang, _torso_vel, SPINE_STIFFNESS, SPINE_DAMPING, dt)
		var prev_t_vel := _torso_vel
		_torso_ang = t_res[0]
		_torso_vel = t_res[1]
		# Inertial coupling: abrupt torso whip induces lagged head whiplash
		var torso_acc := (_torso_vel - prev_t_vel) / maxf(dt, 0.001)
		_head_vel += (-torso_acc * 0.12).limit_length(12.0) * dt

		var h_res := _step_spring_v3(_head_ang, _head_vel, HEAD_STIFFNESS, HEAD_DAMPING, dt)
		_head_ang = h_res[0]
		_head_vel = h_res[1]

		var al_res := _step_spring_v3(_arm_l_ang, _arm_l_vel, ARM_STIFFNESS, ARM_DAMPING, dt)
		_arm_l_ang = al_res[0]
		_arm_l_vel = al_res[1]

		var ar_res := _step_spring_v3(_arm_r_ang, _arm_r_vel, ARM_STIFFNESS, ARM_DAMPING, dt)
		_arm_r_ang = ar_res[0]
		_arm_r_vel = ar_res[1]

		var hd_acc := -HIPS_STIFFNESS * _hips_drop - HIPS_DAMPING * _hips_drop_vel
		_hips_drop_vel += hd_acc * dt
		_hips_drop += _hips_drop_vel * dt

		var hs_acc := -HIPS_STIFFNESS * _hips_shift - HIPS_DAMPING * _hips_shift_vel
		_hips_shift_vel += hs_acc * dt
		_hips_shift += _hips_shift_vel * dt

		_knee_l = lerpf(_knee_l, 0.0, 1.0 - exp(-8.5 * dt))
		_knee_r = lerpf(_knee_r, 0.0, 1.0 - exp(-8.5 * dt))
		_clamp_state()

	_peak_torso_deg = maxf(_peak_torso_deg, rad_to_deg(_torso_ang.length()))
	_peak_hips_drop = minf(_peak_hips_drop, _hips_drop)

	# Check settle threshold so idle troopers spend 0.00 ms in bone math
	var energy := _torso_ang.length() + _torso_vel.length() * 0.08 \
		+ _head_ang.length() + _head_vel.length() * 0.08 \
		+ _arm_l_ang.length() + _arm_r_ang.length() \
		+ absf(_hips_drop) * 4.0 + absf(_hips_drop_vel) * 0.3 \
		+ _knee_l + _knee_r
	if energy < SLEEP_EPS:
		reset_reaction()
		return

	# 1. Hips vertical weight drop + horizontal impact shift + slight pelvic tilt
	if _hips_idx >= 0:
		var h_pos := skel.get_bone_pose_position(_hips_idx)
		var skel_off := Vector3(_hips_shift.x, _hips_drop, _hips_shift.y)
		var hips_parent := skel.get_bone_parent(_hips_idx)
		var local_off := skel_off
		if hips_parent >= 0:
			local_off = skel.get_bone_global_pose(hips_parent).basis.orthonormalized().transposed() * skel_off
		skel.set_bone_pose_position(_hips_idx, h_pos + local_off)
		var hips_q := _euler_to_quat(Vector3(_torso_ang.x * 0.14, _torso_ang.y * 0.18, _torso_ang.z * 0.16))
		_apply_skel_space_delta_rot(skel, _hips_idx, hips_q)

	# 2. Progressive S-curve spine chain (Spine 22%, Spine1 36%, Spine2 42%)
	if _spine_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine_idx, _euler_to_quat(_torso_ang * 0.24))
	if _spine1_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(_torso_ang * 0.36))
	if _spine2_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(_torso_ang * 0.42))

	# 3. Inertial helmet whiplash (Neck 38% + Head 62%)
	if _neck_idx >= 0:
		_apply_skel_space_delta_rot(skel, _neck_idx, _euler_to_quat(_head_ang * 0.38))
	if _head_idx >= 0:
		_apply_skel_space_delta_rot(skel, _head_idx, _euler_to_quat(_head_ang * 0.62))

	# 4. Arm guard-break flail (upper arm 70%, forearm follow-through 35%)
	if _l_arm_idx >= 0 and _arm_l_ang.length_squared() > 0.00001:
		_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(_arm_l_ang * 0.72))
	if _l_forearm_idx >= 0 and _arm_l_ang.length_squared() > 0.00001:
		_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(_arm_l_ang * 0.32))
	if _r_arm_idx >= 0 and _arm_r_ang.length_squared() > 0.00001:
		_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(_arm_r_ang * 0.72))
	if _r_forearm_idx >= 0 and _arm_r_ang.length_squared() > 0.00001:
		_apply_skel_space_delta_rot(skel, _r_forearm_idx, _euler_to_quat(_arm_r_ang * 0.32))

	# 5. Knee buckle & stagger brace (keeps boots visually grounded while Hips dip down!)
	var base_knee := clampf(-_hips_drop * 3.1, 0.0, 0.55)
	var kl := clampf(maxf(base_knee, _knee_l), 0.0, 0.75)
	var kr := clampf(maxf(base_knee, _knee_r), 0.0, 0.75)
	if kl > 0.01 and _l_upleg_idx >= 0 and _l_leg_idx >= 0:
		# Thigh pitches forward (-X rotates -Y leg forward toward +Z!), knee bends backward (+X rotates -Y shin toward -Z!)
		_apply_skel_space_delta_rot(skel, _l_upleg_idx, _euler_to_quat(Vector3(-kl * 0.68, 0.0, -kl * 0.14)))
		_apply_skel_space_delta_rot(skel, _l_leg_idx, _euler_to_quat(Vector3(kl * 1.18, 0.0, 0.0)))
	if kr > 0.01 and _r_upleg_idx >= 0 and _r_leg_idx >= 0:
		_apply_skel_space_delta_rot(skel, _r_upleg_idx, _euler_to_quat(Vector3(-kr * 0.68, 0.0, kr * 0.14)))
		_apply_skel_space_delta_rot(skel, _r_leg_idx, _euler_to_quat(Vector3(kr * 1.18, 0.0, 0.0)))


static func _euler_to_quat(e: Vector3) -> Quaternion:
	# Apply yaw (Y), pitch (X), roll (Z) cleanly in canonical Skeleton3D space.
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
