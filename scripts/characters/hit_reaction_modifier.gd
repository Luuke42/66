class_name HitReactionModifier
extends SkeletonModifier3D
## Physics-driven directional hit-reaction SkeletonModifier3D (v2.0.0).
##
## Drives 4 coupled zero-GC in-place second-order spring-damper chains directly over live animation:
##   1. Progressive Spine S-curve (`Spine` -> `Spine1` -> `Spine2`) whipping & twisting along
##      the EXACT 3D slash / knockback vector.
##   2. Inertial Head/Neck whiplash (`Neck` + `Head`) lagging behind torso recoil and snapping
##      violently on helmet/upper-chest strikes.
##   3. Struck-side & off-side Arm guard-break flail (`LeftArm`/`LeftForeArm`, `RightArm`/`RightForeArm`)
##      that knocks the character's weapon visibly off-line.
##   4. Weighty Hips vertical buckle + knee flex (`Hips`, `LeftUpLeg`/`LeftLeg`, `RightUpLeg`/`RightLeg`)
##      so Troopers and Jedi visibly fight to stay upright on every slash, armor crack, parry, or guard-break.
##   5. Continuous Synapse Telekinetic Force-Crush inward-crumpling chest/shoulder/head spasm scaled
##      by live `crush_progress`, plus crisp hitstop peak-pose freeze while `owner_body.hitstop_timer > 0.0`.
##
## Mount BEFORE PistolStanceModifier (Trooper) and BEFORE RobeClothModifier (Jedi) on Skeleton3D.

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
const CATCH_STEP_MAX_DIST := 0.25
const CATCH_STEP_DURATION := 0.35

var owner_body: Node3D = null
var _owner_resolved: bool = false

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

# Per-kind dynamic spring profile & peak-stagger hold window (v2.0.0)
var _cur_spine_k: float = SPINE_STIFFNESS
var _cur_spine_c: float = SPINE_DAMPING
var _cur_head_k: float = HEAD_STIFFNESS
var _cur_head_c: float = HEAD_DAMPING
var _cur_arm_k: float = ARM_STIFFNESS
var _cur_arm_c: float = ARM_DAMPING
var _cur_hips_k: float = HIPS_STIFFNESS
var _cur_hips_c: float = HIPS_DAMPING
var _hold_timer: float = 0.0
var _hitstop_frozen: bool = false

# Continuous Synapse Telekinetic Force-Crush spasm state (v2.0.0)
var _force_crush_explicit_active: bool = false
var _force_crush_explicit_progress: float = 0.0
var _force_crush_impulse_timer: float = 0.0
var _force_crush_impulse_progress: float = 0.0
var _cur_crush_blend: float = 0.0
var _crush_phase: float = 0.0

var _active_react: bool = false
var _combo_count: int = 0
var _combo_timer: float = 0.0
var _last_hit_zone: String = ""
var _last_hit_kind: String = ""
var _peak_torso_deg: float = 0.0
var _peak_hips_drop: float = 0.0
# v2.2.0 A4: Procedural foot-IK catch-step bracing offset (up to 0.25 m decaying smoothly over 0.35 s)
var _catch_step_dir_world: Vector3 = Vector3.ZERO
var _catch_step_offset_world: Vector3 = Vector3.ZERO
var _catch_step_lift_y: float = 0.0
var _catch_step_timer: float = 0.0
var _catch_step_duration: float = CATCH_STEP_DURATION
var _catch_step_foot_side: int = 1 # +1 = left foot, -1 = right foot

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
var _r_upleg_idx: int = -1
var _r_leg_idx: int = -1


func setup(body: Node3D) -> void:
	owner_body = body
	_owner_resolved = body != null


func _resolve_owner_body() -> Node3D:
	if owner_body != null and is_instance_valid(owner_body):
		return owner_body
	if _owner_resolved:
		owner_body = null
		return null
	_owner_resolved = true
	var cur: Node = get_parent()
	var hops := 0
	while is_instance_valid(cur) and hops < 10:
		if cur is CharacterBody3D:
			owner_body = cur as Node3D
			return owner_body
		cur = cur.get_parent()
		hops += 1
	return null


func _is_owner_in_hitstop() -> bool:
	var body := _resolve_owner_body()
	if body == null:
		return false
	if body.has_method("is_in_hitstop") and body.call("is_in_hitstop") == true:
		return true
	var ht_pub: Variant = body.get("hitstop_timer")
	if (ht_pub is float or ht_pub is int) and float(ht_pub) > 0.0:
		return true
	var ht_priv: Variant = body.get("_hitstop_timer")
	if (ht_priv is float or ht_priv is int) and float(ht_priv) > 0.0:
		return true
	return false


func _read_owner_force_crush_progress() -> float:
	var body := _resolve_owner_body()
	if body == null:
		return 0.0
	if body.get("_force_crush_active") == true:
		var prog_v: Variant = body.get("_force_crush_progress")
		if prog_v is float or prog_v is int:
			return clampf(float(prog_v), 0.0, 1.0)
	if body.get("force_crush_active") == true:
		var prog_pub: Variant = body.get("crush_progress")
		if prog_pub is float or prog_pub is int:
			return clampf(float(prog_pub), 0.0, 1.0)
	return 0.0


## Continuously drives Synapse Telekinetic Force-Crush inward-crumpling spasm scaled by crush_progress [0..1].
func set_force_crush(p_active: bool, crush_progress: float = 0.0) -> void:
	_force_crush_explicit_active = p_active and crush_progress > 0.01
	_force_crush_explicit_progress = clampf(crush_progress, 0.0, 1.0) if _force_crush_explicit_active else 0.0
	if _force_crush_explicit_active:
		_last_hit_kind = "force_crush"
		active = true
		influence = 1.0


## Alias matching Audit #10 naming (`set_force_spasm`).
func set_force_spasm(p_active: bool, crush_ratio: float = 0.0) -> void:
	set_force_crush(p_active, crush_ratio)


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
	_r_upleg_idx = skel.find_bone("RightUpLeg")
	_r_leg_idx = skel.find_bone("RightLeg")


func _set_spring_profile(sk: float, sc: float, hk: float, hc: float, ak: float, ac: float, hpk: float, hpc: float, hold_sec: float = 0.0) -> void:
	_cur_spine_k = sk
	_cur_spine_c = sc
	_cur_head_k = hk
	_cur_head_c = hc
	_cur_arm_k = ak
	_cur_arm_c = ac
	_cur_hips_k = hpk
	_cur_hips_c = hpc
	_hold_timer = maxf(_hold_timer, hold_sec)


## Injects an immediate directional impact impulse from world-space strike data.
## Supported `kind`: "light", "combo_finisher", "heavy", "stab", "melee", "headshot", "deflect",
## "blaster", "armor_hit", "armor_break", "parry_recoil", "guard_break", "force_crush".
func apply_hit_impulse(
	owner_node: Node3D,
	world_hit_pos: Vector3,
	world_knockback: Vector3,
	world_slash_dir: Vector3 = Vector3.ZERO,
	kind: String = "light",
	damage: float = 34.0
) -> void:
	var skel := get_skeleton()
	if not is_instance_valid(skel) or not is_instance_valid(owner_node):
		return
	owner_body = owner_node
	_owner_resolved = true
	_cache_bones(skel)

	# Smart kind refinement for live Wave B callers passing generic "blaster" / "heavy" alongside CharacterBase state
	var eff_kind: String = kind
	if eff_kind == "blaster":
		var lhk_v: Variant = owner_node.get("last_hit_kind")
		if lhk_v is String:
			var lhk_s: String = String(lhk_v)
			if lhk_s == "armor_break":
				eff_kind = "armor_break"
			elif lhk_s == "armor":
				eff_kind = "armor_hit"
	elif eff_kind == "heavy":
		var lhk_v2: Variant = owner_node.get("last_hit_kind")
		if lhk_v2 is String and String(lhk_v2) == "guard_break" and owner_node.get("is_guard_broken") == true:
			eff_kind = "guard_break"

	# Combo stacking: repeated hits within COMBO_WINDOW_SEC escalate stagger dramatism!
	if _combo_timer > 0.0 and eff_kind in ["light", "combo_finisher", "heavy", "melee", "armor_hit", "armor_break", "parry_recoil"]:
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
	_last_hit_kind = eff_kind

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

	# Strength & spring-profile selection by hit kind & damage
	var dmg_scale := clampf(damage / 34.0, 0.55, 1.65)
	var strength := 1.0
	match eff_kind:
		"guard_break":
			strength = 1.55
			_set_spring_profile(58.0, 10.8, 66.0, 10.2, 54.0, 10.0, 72.0, 11.4, 0.22)
		"armor_break":
			strength = 1.45
			_set_spring_profile(72.0, 11.8, 76.0, 10.6, 68.0, 11.0, 80.0, 12.0, 0.14)
		"parry_recoil":
			strength = 1.32
			_set_spring_profile(86.0, 12.6, 92.0, 11.2, 78.0, 11.8, 98.0, 13.0, 0.09)
		"armor_hit":
			strength = 0.68
			_set_spring_profile(215.0, 20.5, 165.0, 16.0, 195.0, 19.0, 190.0, 18.5, 0.0)
		"force_crush":
			strength = 0.95
			_set_spring_profile(145.0, 15.0, 130.0, 12.5, 120.0, 13.5, 135.0, 15.0, 0.0)
			_force_crush_impulse_timer = 0.24
			_force_crush_impulse_progress = maxf(_force_crush_impulse_progress, clampf(damage / 50.0, 0.28, 1.0))
		"heavy":
			strength = 1.55
			_set_spring_profile(SPINE_STIFFNESS, SPINE_DAMPING, HEAD_STIFFNESS, HEAD_DAMPING, ARM_STIFFNESS, ARM_DAMPING, HIPS_STIFFNESS, HIPS_DAMPING, 0.0)
		"combo_finisher":
			strength = 1.42
			_set_spring_profile(SPINE_STIFFNESS, SPINE_DAMPING, HEAD_STIFFNESS, HEAD_DAMPING, ARM_STIFFNESS, ARM_DAMPING, HIPS_STIFFNESS, HIPS_DAMPING, 0.0)
		"stab":
			strength = 1.38
			_set_spring_profile(98.0, 13.0, 96.0, 11.0, 105.0, 13.0, 110.0, 13.8, 0.05)
		"melee":
			strength = 1.25
			_set_spring_profile(SPINE_STIFFNESS, SPINE_DAMPING, HEAD_STIFFNESS, HEAD_DAMPING, ARM_STIFFNESS, ARM_DAMPING, HIPS_STIFFNESS, HIPS_DAMPING, 0.0)
		"light":
			strength = 1.12
			_set_spring_profile(SPINE_STIFFNESS, SPINE_DAMPING, HEAD_STIFFNESS, HEAD_DAMPING, ARM_STIFFNESS, ARM_DAMPING, HIPS_STIFFNESS, HIPS_DAMPING, 0.0)
		"deflect":
			strength = 0.82
			_set_spring_profile(168.0, 17.5, 140.0, 14.0, 155.0, 16.5, 160.0, 16.8, 0.0)
		"headshot":
			strength = 0.78
			_set_spring_profile(160.0, 16.5, 115.0, 12.0, 145.0, 15.5, 150.0, 16.0, 0.0)
		"blaster":
			strength = 0.42
			_set_spring_profile(185.0, 18.5, 150.0, 15.0, 170.0, 17.5, 170.0, 17.5, 0.0)
		_:
			strength = 0.85
			_set_spring_profile(SPINE_STIFFNESS, SPINE_DAMPING, HEAD_STIFFNESS, HEAD_DAMPING, ARM_STIFFNESS, ARM_DAMPING, HIPS_STIFFNESS, HIPS_DAMPING, 0.0)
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

	match eff_kind:
		"armor_hit":
			# Sharp tight plastoid chest/shoulder pop with crisp high-stiffness snap-back!
			add_torso_vel = Vector3(
				deg_to_rad(185.0) * pitch_dir * strength,
				deg_to_rad(235.0) * clampf(sweep_x, -1.0, 1.0) * strength,
				deg_to_rad(-115.0) * clampf(sweep_x, -1.0, 1.0) * strength
			)
			add_head_vel = Vector3(deg_to_rad(210.0) * pitch_dir * strength, deg_to_rad(195.0) * sweep_x * strength, deg_to_rad(-105.0) * sweep_x * strength)
			if zone == "arm_l" or zone == "chest_l":
				add_arm_l = Vector3(deg_to_rad(-190.0), deg_to_rad(150.0), deg_to_rad(-240.0)) * strength
			elif zone == "arm_r" or zone == "chest_r":
				add_arm_r = Vector3(deg_to_rad(-190.0), deg_to_rad(-150.0), deg_to_rad(240.0)) * strength
			else:
				add_arm_r = Vector3(deg_to_rad(-120.0), deg_to_rad(-95.0), deg_to_rad(145.0)) * strength
			add_hips_drop = -0.46 * strength
			add_hips_shift = Vector2(push_dir.x, push_dir.z) * (0.55 * strength)
			k_l = 0.14 * strength
			k_r = 0.14 * strength
		"armor_break":
			# Division plastoid plate shatter: heavy staggered torso buckle + wide shoulder flare!
			add_torso_vel = Vector3(
				deg_to_rad(295.0) * strength,
				deg_to_rad(345.0) * clampf(sweep_x, -1.0, 1.0) * strength,
				deg_to_rad(-235.0) * clampf(sweep_x, -1.0, 1.0) * strength
			)
			add_head_vel = Vector3(deg_to_rad(-360.0) * strength, deg_to_rad(320.0) * sweep_x * strength, deg_to_rad(-190.0) * sweep_x * strength)
			add_arm_l = Vector3(deg_to_rad(-255.0), deg_to_rad(245.0), deg_to_rad(-395.0)) * strength
			add_arm_r = Vector3(deg_to_rad(-255.0), deg_to_rad(-245.0), deg_to_rad(395.0)) * strength
			add_hips_drop = -1.95 * strength
			add_hips_shift = Vector2(push_dir.x, push_dir.z) * (1.18 * strength)
			k_l = 0.52 * strength
			k_r = 0.48 * strength
		"parry_recoil":
			# Fallen Order crisp high-impact saber deflection kickback wrenching the attacker off-line!
			add_torso_vel = Vector3(
				deg_to_rad(-315.0) * strength,
				deg_to_rad(395.0) * clampf(sweep_x, -1.0, 1.0) * strength,
				deg_to_rad(-220.0) * clampf(sweep_x, -1.0, 1.0) * strength
			)
			add_head_vel = Vector3(deg_to_rad(-340.0) * strength, deg_to_rad(360.0) * sweep_x * strength, deg_to_rad(-190.0) * sweep_x * strength)
			add_arm_r = Vector3(deg_to_rad(-320.0), deg_to_rad(-270.0), deg_to_rad(385.0)) * strength
			add_arm_l = Vector3(deg_to_rad(-225.0), deg_to_rad(195.0), deg_to_rad(-290.0)) * strength
			add_hips_drop = -1.25 * strength
			add_hips_shift = Vector2(push_dir.x, push_dir.z) * (1.15 * strength)
			k_l = 0.36 * strength
			k_r = 0.30 * strength
		"guard_break":
			# Fallen Order wide staggered open-chest recoil held briefly so the riposte opening reads unmistakably!
			add_torso_vel = Vector3(
				deg_to_rad(-365.0) * strength,
				deg_to_rad(285.0) * clampf(sweep_x, -1.0, 1.0) * strength,
				deg_to_rad(-195.0) * clampf(sweep_x, -1.0, 1.0) * strength
			)
			add_head_vel = Vector3(deg_to_rad(-415.0) * strength, deg_to_rad(260.0) * sweep_x * strength, deg_to_rad(-175.0) * sweep_x * strength)
			add_arm_l = Vector3(deg_to_rad(-245.0), deg_to_rad(315.0), deg_to_rad(-440.0)) * strength
			add_arm_r = Vector3(deg_to_rad(-265.0), deg_to_rad(-315.0), deg_to_rad(440.0)) * strength
			add_hips_drop = -1.80 * strength
			add_hips_shift = Vector2(push_dir.x, push_dir.z) * (1.35 * strength)
			k_l = 0.50 * strength
			k_r = 0.44 * strength
		"force_crush":
			# Synapse inward-crumpling chest/shoulder/head kinetic spasm impulse
			add_torso_vel = Vector3(
				deg_to_rad(250.0) * strength,
				deg_to_rad(190.0) * clampf(sweep_x, -1.0, 1.0) * strength,
				deg_to_rad(-140.0) * clampf(sweep_x, -1.0, 1.0) * strength
			)
			add_head_vel = Vector3(deg_to_rad(260.0) * strength, deg_to_rad(-210.0) * sweep_x * strength, deg_to_rad(145.0) * sweep_x * strength)
			add_arm_l = Vector3(deg_to_rad(210.0), deg_to_rad(-190.0), deg_to_rad(235.0)) * strength
			add_arm_r = Vector3(deg_to_rad(210.0), deg_to_rad(190.0), deg_to_rad(-235.0)) * strength
			add_hips_drop = -0.75 * strength
			k_l = 0.28 * strength
			k_r = 0.28 * strength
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

	# Inject angular velocities + instant 1-frame snap impulse so Frame 1 during/after hitstop already shows peak impact deformation!
	var snap_t := 0.028 if (eff_kind == "guard_break" or eff_kind == "armor_break") else 0.022
	_torso_vel += add_torso_vel
	_torso_ang += add_torso_vel * snap_t
	_head_vel += add_head_vel
	_head_ang += add_head_vel * 0.018
	_arm_l_vel += add_arm_l
	_arm_l_ang += add_arm_l * snap_t
	_arm_r_vel += add_arm_r
	_arm_r_ang += add_arm_r * snap_t
	_hips_drop_vel += add_hips_drop
	_hips_drop += add_hips_drop * 0.020
	_hips_shift_vel += add_hips_shift
	_knee_l = clampf(_knee_l + k_l, 0.0, 0.78)
	_knee_r = clampf(_knee_r + k_r, 0.0, 0.78)

	# v2.2.0 A4: Procedural catch-step foot-IK impulse offset in horizontal hit direction (up to 0.25 m over 0.35 s)
	var h_imp := Vector3(world_knockback.x, 0.0, world_knockback.z)
	if h_imp.length_squared() < 0.01:
		var world_push := skel.global_basis.orthonormalized() * push_dir
		h_imp = Vector3(world_push.x, 0.0, world_push.z)
	if h_imp.length_squared() > 0.0004:
		var step_dist := clampf(0.11 + strength * 0.11, 0.09, CATCH_STEP_MAX_DIST)
		if eff_kind in ["heavy", "guard_break", "armor_break", "parry_recoil", "combo_finisher", "melee"]:
			step_dist = CATCH_STEP_MAX_DIST
		_catch_step_dir_world = h_imp.normalized() * step_dist
		_catch_step_duration = CATCH_STEP_DURATION
		_catch_step_timer = CATCH_STEP_DURATION
		_catch_step_foot_side = 1 if push_dir.x >= 0.0 else -1
		_catch_step_offset_world = _catch_step_dir_world * 0.35
		_catch_step_lift_y = 0.035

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
	_cur_spine_k = SPINE_STIFFNESS
	_cur_spine_c = SPINE_DAMPING
	_cur_head_k = HEAD_STIFFNESS
	_cur_head_c = HEAD_DAMPING
	_cur_arm_k = ARM_STIFFNESS
	_cur_arm_c = ARM_DAMPING
	_cur_hips_k = HIPS_STIFFNESS
	_cur_hips_c = HIPS_DAMPING
	_hold_timer = 0.0
	_hitstop_frozen = false
	_force_crush_explicit_active = false
	_force_crush_explicit_progress = 0.0
	_force_crush_impulse_timer = 0.0
	_force_crush_impulse_progress = 0.0
	_cur_crush_blend = 0.0
	_combo_count = 0
	_combo_timer = 0.0
	_catch_step_dir_world = Vector3.ZERO
	_catch_step_offset_world = Vector3.ZERO
	_catch_step_lift_y = 0.0
	_catch_step_timer = 0.0
	_active_react = false


func is_reacting() -> bool:
	return _active_react or _cur_crush_blend > 0.01


## Returns current world-space horizontal catch-step foot-IK offset (decays smoothly over 0.35 s).
func get_catch_step_offset() -> Vector3:
	return _catch_step_offset_world


## Exposes full procedural catch-step state for CharacterIKModifier & headless telemetry.
func get_catch_step_state() -> Dictionary:
	return {
		"active": _catch_step_timer > 0.0 and _catch_step_offset_world.length_squared() > 0.00001,
		"offset_world": _catch_step_offset_world,
		"dist_m": _catch_step_offset_world.length(),
		"lift_y": _catch_step_lift_y,
		"foot_side": _catch_step_foot_side,
		"remaining_sec": _catch_step_timer,
	}


## Normalized [0..1] severity of the active hit reaction (used by TrooperController to relax aim stance).
func get_reaction_intensity() -> float:
	if not _active_react and _cur_crush_blend <= 0.01:
		return 0.0
	var ang_mag := _torso_ang.length() + _head_ang.length() * 0.45 + absf(_hips_drop) * 4.0
	return clampf(maxf(ang_mag / 0.85, _cur_crush_blend), 0.0, 1.0)


func get_debug_telemetry() -> Dictionary:
	return {
		"active": is_reacting(),
		"torso_deg": Vector3(rad_to_deg(_torso_ang.x), rad_to_deg(_torso_ang.y), rad_to_deg(_torso_ang.z)),
		"head_deg": Vector3(rad_to_deg(_head_ang.x), rad_to_deg(_head_ang.y), rad_to_deg(_head_ang.z)),
		"hips_drop_m": _hips_drop,
		"peak_torso_deg": _peak_torso_deg,
		"peak_hips_drop_m": _peak_hips_drop,
		"combo_count": _combo_count,
		"last_zone": _last_hit_zone,
		"last_kind": _last_hit_kind,
		"hitstop_frozen": _hitstop_frozen,
		"hold_timer": _hold_timer,
		"force_crush_progress": _cur_crush_blend,
		"catch_step_dist_m": _catch_step_offset_world.length(),
		"catch_step_remaining": _catch_step_timer,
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


func _integrate_springs_in_place(dt: float) -> void:
	# Strictly zero-GC IN-PLACE semi-implicit Euler integration (zero Array allocations per frame!).
	# Sub-step once on slower frames so stiff "armor_hit" pops remain 100% crisp and unconditionally stable.
	var steps: int = 2 if dt > 0.017 else 1
	var sub_dt: float = dt / float(steps)
	for _s in steps:
		if _hold_timer > 0.0:
			# Peak-stagger hold window ("guard_break" / "armor_break"): let outward momentum settle into peak
			# without pulling the chest shut until the vulnerability window releases!
			_hold_timer = maxf(0.0, _hold_timer - sub_dt)
			var hold_damp := exp(-11.5 * sub_dt)
			_torso_ang += _torso_vel * (sub_dt * 0.40)
			_torso_vel *= hold_damp
			_head_ang += _head_vel * (sub_dt * 0.35)
			_head_vel *= hold_damp
			_arm_l_ang += _arm_l_vel * (sub_dt * 0.42)
			_arm_l_vel *= hold_damp
			_arm_r_ang += _arm_r_vel * (sub_dt * 0.42)
			_arm_r_vel *= hold_damp
			_hips_drop += _hips_drop_vel * (sub_dt * 0.35)
			_hips_drop_vel *= hold_damp
			_hips_shift += _hips_shift_vel * (sub_dt * 0.35)
			_hips_shift_vel *= hold_damp
		else:
			var prev_t_vel := _torso_vel
			var t_acc := -_cur_spine_k * _torso_ang - _cur_spine_c * _torso_vel
			_torso_vel += t_acc * sub_dt
			_torso_ang += _torso_vel * sub_dt

			# Inertial coupling: abrupt torso whip induces lagged head whiplash
			var torso_acc := (_torso_vel - prev_t_vel) / maxf(sub_dt, 0.001)
			_head_vel += (-torso_acc * 0.12).limit_length(12.0) * sub_dt

			var h_acc := -_cur_head_k * _head_ang - _cur_head_c * _head_vel
			_head_vel += h_acc * sub_dt
			_head_ang += _head_vel * sub_dt

			var al_acc := -_cur_arm_k * _arm_l_ang - _cur_arm_c * _arm_l_vel
			_arm_l_vel += al_acc * sub_dt
			_arm_l_ang += _arm_l_vel * sub_dt

			var ar_acc := -_cur_arm_k * _arm_r_ang - _cur_arm_c * _arm_r_vel
			_arm_r_vel += ar_acc * sub_dt
			_arm_r_ang += _arm_r_vel * sub_dt

			var hd_acc := -_cur_hips_k * _hips_drop - _cur_hips_c * _hips_drop_vel
			_hips_drop_vel += hd_acc * sub_dt
			_hips_drop += _hips_drop_vel * sub_dt

			var hs_acc := -_cur_hips_k * _hips_shift - _cur_hips_c * _hips_shift_vel
			_hips_shift_vel += hs_acc * sub_dt
			_hips_shift += _hips_shift_vel * sub_dt

			var knee_decay := 1.0 - exp(-8.5 * sub_dt)
			_knee_l = lerpf(_knee_l, 0.0, knee_decay)
			_knee_r = lerpf(_knee_r, 0.0, knee_decay)
	_clamp_state()


func _apply_force_crush_spasm(skel: Skeleton3D, p: float) -> void:
	# Continuous Synapse Telekinetic Force-Crush trembling inward-crumpling chest/shoulder/head spasm!
	var trem_a := sin(_crush_phase * TAU) * p
	var trem_b := cos(_crush_phase * 1.37 * TAU + 0.8) * p
	var writhe := sin(_crush_phase * 0.29 * TAU) * p
	var curl_x := deg_to_rad(18.0) * p
	if _hips_idx >= 0:
		_apply_skel_space_delta_rot(skel, _hips_idx, _euler_to_quat(Vector3(
			deg_to_rad(7.0) * p + deg_to_rad(2.5) * trem_b,
			deg_to_rad(8.0) * writhe,
			deg_to_rad(6.0) * writhe
		)))
	if _spine_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine_idx, _euler_to_quat(Vector3(
			curl_x * 0.85 + deg_to_rad(4.2) * trem_a,
			deg_to_rad(10.0) * writhe + deg_to_rad(3.8) * trem_b,
			deg_to_rad(-8.5) * writhe + deg_to_rad(3.2) * trem_a
		)))
	if _spine1_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(Vector3(
			curl_x * 1.15 + deg_to_rad(5.0) * trem_b,
			deg_to_rad(-9.0) * writhe + deg_to_rad(4.5) * trem_a,
			deg_to_rad(7.5) * writhe + deg_to_rad(4.0) * trem_b
		)))
	if _spine2_idx >= 0:
		_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(Vector3(
			curl_x * 1.05 + deg_to_rad(5.4) * trem_a,
			deg_to_rad(7.5) * writhe + deg_to_rad(4.8) * trem_b,
			deg_to_rad(-6.5) * writhe
		)))
	# Shoulders & arms collapse inward trembling tightly around the crushed ribcage
	if _l_shoulder_idx >= 0:
		_apply_skel_space_delta_rot(skel, _l_shoulder_idx, _euler_to_quat(Vector3(deg_to_rad(17.0) * p + deg_to_rad(4.5) * trem_a, deg_to_rad(-12.0) * p, deg_to_rad(16.0) * p)))
	if _r_shoulder_idx >= 0:
		_apply_skel_space_delta_rot(skel, _r_shoulder_idx, _euler_to_quat(Vector3(deg_to_rad(17.0) * p + deg_to_rad(4.5) * trem_b, deg_to_rad(12.0) * p, deg_to_rad(-16.0) * p)))
	if _l_arm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _l_arm_idx, _euler_to_quat(Vector3(
			deg_to_rad(24.0) * p + deg_to_rad(8.5) * trem_b,
			deg_to_rad(-24.0) * p + deg_to_rad(6.0) * trem_a,
			deg_to_rad(22.0) * p + deg_to_rad(7.0) * trem_a
		)))
	if _r_arm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _r_arm_idx, _euler_to_quat(Vector3(
			deg_to_rad(24.0) * p + deg_to_rad(8.5) * trem_a,
			deg_to_rad(24.0) * p - deg_to_rad(6.0) * trem_b,
			deg_to_rad(-22.0) * p - deg_to_rad(7.0) * trem_b
		)))
	if _l_forearm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _l_forearm_idx, _euler_to_quat(Vector3(deg_to_rad(-34.0) * p + deg_to_rad(7.0) * trem_a, deg_to_rad(-14.0) * p, 0.0)))
	if _r_forearm_idx >= 0:
		_apply_skel_space_delta_rot(skel, _r_forearm_idx, _euler_to_quat(Vector3(deg_to_rad(-34.0) * p + deg_to_rad(7.0) * trem_b, deg_to_rad(14.0) * p, 0.0)))
	# Agonized head & neck spasm tremor
	if _neck_idx >= 0:
		_apply_skel_space_delta_rot(skel, _neck_idx, _euler_to_quat(Vector3(deg_to_rad(14.0) * p + deg_to_rad(7.5) * trem_b, deg_to_rad(12.0) * writhe, deg_to_rad(9.0) * trem_a)))
	if _head_idx >= 0:
		_apply_skel_space_delta_rot(skel, _head_idx, _euler_to_quat(Vector3(deg_to_rad(12.0) * p + deg_to_rad(9.5) * trem_a, deg_to_rad(-14.0) * writhe + deg_to_rad(8.0) * trem_b, deg_to_rad(-10.0) * trem_b)))
	# Suspended fetal leg curl while held aloft in Force Crush
	if _l_upleg_idx >= 0 and _l_leg_idx >= 0:
		_apply_skel_space_delta_rot(skel, _l_upleg_idx, _euler_to_quat(Vector3(deg_to_rad(-20.0) * p + deg_to_rad(4.0) * trem_a, 0.0, deg_to_rad(6.0) * p)))
		_apply_skel_space_delta_rot(skel, _l_leg_idx, _euler_to_quat(Vector3(deg_to_rad(34.0) * p, 0.0, 0.0)))
	if _r_upleg_idx >= 0 and _r_leg_idx >= 0:
		_apply_skel_space_delta_rot(skel, _r_upleg_idx, _euler_to_quat(Vector3(deg_to_rad(-18.0) * p + deg_to_rad(4.0) * trem_b, 0.0, deg_to_rad(-6.0) * p)))
		_apply_skel_space_delta_rot(skel, _r_leg_idx, _euler_to_quat(Vector3(deg_to_rad(32.0) * p, 0.0, 0.0)))


func _process_modification_with_delta(delta: float) -> void:
	var owner := _resolve_owner_body()
	if owner != null and owner.has_method("is_ragdoll_active") and owner.call("is_ragdoll_active") == true:
		if _active_react or _cur_crush_blend > 0.0:
			reset_reaction()
		return

	var dt := clampf(delta, 0.0, 0.033)
	var in_hitstop: bool = _is_owner_in_hitstop()
	_hitstop_frozen = in_hitstop

	# Sync continuous Force-Crush target (explicit API, impulse decay, or live CharacterBase._force_crush_progress)
	if not in_hitstop and _force_crush_impulse_timer > 0.0:
		_force_crush_impulse_timer = maxf(0.0, _force_crush_impulse_timer - dt)
		if _force_crush_impulse_timer <= 0.0:
			_force_crush_impulse_progress = 0.0
	var owner_crush_p: float = _read_owner_force_crush_progress()
	var target_crush_p: float = maxf(
		owner_crush_p,
		maxf(_force_crush_explicit_progress if _force_crush_explicit_active else 0.0, _force_crush_impulse_progress)
	)
	if not in_hitstop:
		var k_crush := 1.0 - exp((-16.0 if target_crush_p > _cur_crush_blend else -9.0) * dt) if dt > 0.0 else 1.0
		_cur_crush_blend = lerpf(_cur_crush_blend, target_crush_p, k_crush)
		if _cur_crush_blend < 0.004 and target_crush_p <= 0.004:
			_cur_crush_blend = 0.0
		elif _cur_crush_blend > 0.004:
			_crush_phase += dt * lerpf(15.0, 32.0, _cur_crush_blend)
			if _crush_phase > 1000.0:
				_crush_phase = fmod(_crush_phase, 100.0)

	if not in_hitstop and _combo_timer > 0.0:
		_combo_timer = maxf(0.0, _combo_timer - maxf(delta, 0.0))
		if _combo_timer <= 0.0:
			_combo_count = 0

	if not in_hitstop and _catch_step_timer > 0.0:
		_catch_step_timer = maxf(0.0, _catch_step_timer - dt)
		var cs_u := 1.0 - clampf(_catch_step_timer / maxf(_catch_step_duration, 0.01), 0.0, 1.0)
		if _catch_step_timer <= 0.0:
			_catch_step_offset_world = Vector3.ZERO
			_catch_step_lift_y = 0.0
		else:
			var cs_env := sin(clampf(cs_u / 0.25, 0.0, 1.0) * PI * 0.5) if cs_u < 0.25 else pow(1.0 - clampf((cs_u - 0.25) / 0.75, 0.0, 1.0), 1.35)
			_catch_step_offset_world = _catch_step_dir_world * cs_env
			_catch_step_lift_y = sin(clampf(cs_u / 0.30, 0.0, 1.0) * PI) * 0.055 if cs_u < 0.30 else 0.0

	if not _active_react and _cur_crush_blend <= 0.004:
		return
	var skel := get_skeleton()
	if not is_instance_valid(skel):
		return
	_cache_bones(skel)

	# Freeze spring decay cleanly during 40-55 ms hitstop so impacts hold razor-sharp at peak pose!
	if _active_react and not in_hitstop and dt > 0.0:
		_integrate_springs_in_place(dt)

	if _active_react:
		_peak_torso_deg = maxf(_peak_torso_deg, rad_to_deg(_torso_ang.length()))
		_peak_hips_drop = minf(_peak_hips_drop, _hips_drop)

		# Check settle threshold (never sleep during hitstop freeze or peak-stagger hold!)
		if not in_hitstop and _hold_timer <= 0.0:
			var energy := _torso_ang.length() + _torso_vel.length() * 0.08 \
				+ _head_ang.length() + _head_vel.length() * 0.08 \
				+ _arm_l_ang.length() + _arm_r_ang.length() \
				+ absf(_hips_drop) * 4.0 + absf(_hips_drop_vel) * 0.3 \
				+ _knee_l + _knee_r
			if energy < SLEEP_EPS:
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
				_active_react = false
				if _cur_crush_blend <= 0.004:
					return

	if _active_react:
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

		# 2. Progressive S-curve spine chain (Spine 24%, Spine1 36%, Spine2 42%)
		if _spine_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine_idx, _euler_to_quat(_torso_ang * 0.24))
		if _spine1_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine1_idx, _euler_to_quat(_torso_ang * 0.36))
		if _spine2_idx >= 0:
			_apply_skel_space_delta_rot(skel, _spine2_idx, _euler_to_quat(_torso_ang * 0.42))

		# 3. Inertial helmet/head whiplash (Neck 38% + Head 62%)
		if _neck_idx >= 0:
			_apply_skel_space_delta_rot(skel, _neck_idx, _euler_to_quat(_head_ang * 0.38))
		if _head_idx >= 0:
			_apply_skel_space_delta_rot(skel, _head_idx, _euler_to_quat(_head_ang * 0.62))

		# 4. Arm guard-break flail (upper arm 72%, forearm follow-through 32%)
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
			_apply_skel_space_delta_rot(skel, _l_upleg_idx, _euler_to_quat(Vector3(-kl * 0.68, 0.0, -kl * 0.14)))
			_apply_skel_space_delta_rot(skel, _l_leg_idx, _euler_to_quat(Vector3(kl * 1.18, 0.0, 0.0)))
		if kr > 0.01 and _r_upleg_idx >= 0 and _r_leg_idx >= 0:
			_apply_skel_space_delta_rot(skel, _r_upleg_idx, _euler_to_quat(Vector3(-kr * 0.68, 0.0, kr * 0.14)))
			_apply_skel_space_delta_rot(skel, _r_leg_idx, _euler_to_quat(Vector3(kr * 1.18, 0.0, 0.0)))

	# 6. Continuous Synapse Force-Crush inward-crumpling spasm overlay
	if _cur_crush_blend > 0.004:
		_apply_force_crush_spasm(skel, _cur_crush_blend)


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
