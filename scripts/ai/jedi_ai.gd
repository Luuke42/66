class_name JediAI
extends Node
## Tactical Jedi Fallen Order duelist brain. Attach as a child of a non-player JediController.
##
## State machine:
##   HUNT            -> path toward best hostile target (Troopers & hostile Jedi), zig-zagging under
##                      fire; Force Jump onto balconies; secondary Jedi orbit cinematically via tokens.
##   MELEE           -> Ghost of Tsushima / Fallen Order saber dueling: 3-hit light chains, heavy
##                      cleaves, Crimson-Glint Unblockable strikes, active Duel Footsies & parrying.
##   PUSH_CHARGE     -> >= 3 enemies clustered within 10 m: plant, charge, release Force Push.
##   PULL_FOLLOWUP   -> Force Pull with reel-in synchronization (waits for is_hold_pulling == false /
##                      can_stab()) branching into Pull-Stab, Smash-Throw (explosives/walls), or
##                      Kinetic Crush squeeze -> cluster fling.
##   FORCE_LIFT      -> lift an enemy (acquired through cover via World-only Force LOS) OR nearby
##                      PhysicsProp (2.4x explosive power cell chain priority, barricade cover-ripping)
##                      and hurl directly into enemy clusters or walls.
##   HIGH_GROUND     -> leap onto elevated gallery / balcony perches under crossfire, throw boomerang
##                      saber at distant snipers, or plunge down with an Aerial Force Slam.
##   RESCUE_ALLY     -> sprint to a wounded (< 45% HP) surrounded ally Jedi, Force-Push attackers away.
##   HIDE_AMBUSH     -> retract saber, rotate across Archives / Black Vault / Dark Cloister sanctuaries
##                      without repeating, and explosively ambush approaching enemies or flashlights.
##   RETREAT         -> HP < threshold: break off into dark corridors away from enemies.
##   FLANK           -> after retreating: re-engage from a perpendicular approach.
##   DASH_STRIKE     -> Fallen Order gap-closing lunge strike across 4.5..9.5 m clear lanes.
##   FORCE_TELEGRAPH -> 0.34 s readable diegetic pre-Force anticipation stance before Force Pull / Lift
##                      against human players & hostile Jedi (whiffs cleanly if rolled/dodged/LOS lost).
##
## Personalities are coupled directly to lightsaber blade color:
##   blue / orange / red / magenta -> GUARDIAN (aggressive frontline saber duelist, Unblockable & Dash focus)
##   green                         -> CONSULAR (Force, Cover-Rip, Crush & explosive prop telekinesis master)
##   yellow                        -> SENTINEL (highest Parry / Perfect Deflect + Boomerang Saber + High Ground)
##   white                         -> SHADOW_LURKER (stealth ambusher, Dash Strike & Unblockable pressure)

enum State {
	HUNT,
	MELEE,
	PUSH_CHARGE,
	PULL_FOLLOWUP,
	FORCE_LIFT,
	HIGH_GROUND,
	RESCUE_ALLY,
	HIDE_AMBUSH,
	RETREAT,
	FLANK,
	DASH_STRIKE,
	FORCE_TELEGRAPH,
}
enum Personality { GUARDIAN, CONSULAR, SENTINEL, ARCHIVIST_STALKER, SHADOW_LURKER }

const SENSE_RANGE := 55.0
const MELEE_RANGE := 2.3
const MELEE_EXIT_RANGE := 3.4
const PUSH_CLUSTER_RADIUS := 10.0
const PUSH_CLUSTER_COUNT := 3
const PUSH_CHARGE_TIME := 0.6
const PUSH_COOLDOWN := 7.0
const PULL_MIN_RANGE := 6.5
const PULL_MAX_RANGE := 13.5
const PULL_ISOLATION_RADIUS := 6.0
const PULL_COOLDOWN := 8.0
const PULL_FOLLOWUP_TIME := 2.35
const PULL_CRUSH_DURATION := 0.55
const FORCE_LIFT_MIN_RANGE := 4.5
const FORCE_LIFT_MAX_RANGE := 14.5
const FORCE_LIFT_MIN_ENERGY := 32.0
const FORCE_LIFT_CD_MIN := 8.5
const FORCE_LIFT_CD_MAX := 12.0
const FORCE_LIFT_HOLD_MIN := 1.1
const FORCE_LIFT_HOLD_MAX := 1.9
const FORCE_LIFT_HEIGHT_MIN := 2.2
const FORCE_LIFT_HEIGHT_MAX := 2.6
const PROP_THROW_MIN_RANGE := 1.8
const PROP_THROW_MAX_RANGE := 12.5
const PROP_THROW_MAX_MASS := 95.0
const PROP_THROW_TARGET_RANGE := 20.0
const EXPLOSIVE_CHAIN_RADIUS := 6.2
const EXPLOSIVE_CLUSTER_PRIORITY_MULT := 2.4
const HIGH_GROUND_COOLDOWN := 14.0
const HIGH_GROUND_HOLD_MAX := 2.5
const HIGH_GROUND_DROP_RANGE := 6.5
const FORCE_SLAM_MIN_HEIGHT_DIFF := 2.2
const FORCE_SLAM_COOLDOWN := 8.5
const DASH_STRIKE_MIN_RANGE := 4.5
const DASH_STRIKE_MAX_RANGE := 9.5
const DASH_STRIKE_CD_MIN := 6.0
const DASH_STRIKE_CD_MAX := 9.0
const DASH_STRIKE_DURATION := 0.95
const SABER_THROW_MIN_RANGE := 8.5
const SABER_THROW_MAX_RANGE := 18.0
const SABER_THROW_MIN_ENERGY := 42.0
const SABER_THROW_CD_MIN := 7.5
const SABER_THROW_CD_MAX := 11.5
const UNBLOCKABLE_CD_MIN := 6.5
const UNBLOCKABLE_CD_MAX := 10.5
const RESCUE_ALLY_HP_RATIO := 0.45
const RESCUE_ALLY_MIN_SELF_HP := 0.52
const RESCUE_ALLY_RANGE := 26.0
const RESCUE_ALLY_THREAT_RADIUS := 8.5
const RESCUE_ALLY_COOLDOWN := 16.0
const DEFLECT_REDIRECT_RANGE := 28.0
const DEFLECT_REDIRECT_CONE_COS := 0.52 # ~58 deg cone around forward facing
const STEALTH_AMBUSH_RANGE := 8.5
const STEALTH_DETECTION_RANGE := 9.0
const STEALTH_FLASHLIGHT_RANGE := 22.0
const STEALTH_FLASHLIGHT_DOT := 0.85
const STEALTH_HP_THRESHOLD := 0.55
const HIDE_AMBUSH_COOLDOWN := 14.0
const STAB_RANGE := 2.5
const JUMP_COOLDOWN := 2.6
const RETREAT_HP_RATIO := 0.4
const RETREAT_TIME := 4.5
const RETREAT_COOLDOWN := 16.0
const FLANK_TIME := 4.0
## Bolts fly at 46 m/s, so a 10 m threat arrives in ~0.22 s, exactly the controller's perfect-deflect
## window. Scanning out to 16 m lets the held block start early enough to read as a block, not a parry.
const BOLT_SCAN_RADIUS := 16.0
const BOLT_THREAT_RADIUS := 1.0
const PERFECT_DEFLECT_CHANCE := 0.35
const BLOCK_CHANCE := 0.55
const DEFLECT_LEAD_TIME := 0.1 # JediController perfect window is 0.22 s from the tap.
const BLOCK_LINGER := 0.3
const POSTURE_BLOCK_ABORT_RATIO := 0.22
const POSTURE_LOW_CAUTION_RATIO := 0.30
const POSTURE_GUARD_FOOTSIES_RATIO := 0.35
const MELEE_THREAT_SCAN_RANGE := 3.6
const MELEE_PARRY_RANGE := 3.2
const THERMAL_PUSH_RANGE := 5.5
const THERMAL_BLAST_RADIUS := 6.2
const FORCE_TELEGRAPH_TIME := 0.34
const FORCE_TELEGRAPH_EVADE_WINDOW := 0.20
const FOOTSIES_MIN_DIST := 1.9
const FOOTSIES_MAX_DIST := 2.6
const SUPPORT_ORBIT_MIN := 4.5
const SUPPORT_ORBIT_MAX := 7.0
const LIGHT_GAP := 0.42
const COMBO_PAUSE := 0.7
const HEAVY_CHANCE := 0.18
const HEAVY_COOLDOWN := 3.5
const THINK_INTERVAL := 0.12
const WORLD_ONLY_MASK := 1
const LOS_MASK := 1 | 4
const DEFAULT_BOLT_SPEED := 46.0
const MAX_BLOCK_HOLD := 0.6
const BLOCK_ATTACK_WINDOW := 0.5
const BattleDirectorScript := preload("res://scripts/ai/battle_director.gd")

## Lightweight cross-Jedi engagement token coordinator (prevents multi-Jedi dogpiling / simultaneous stunlocks).
static var _melee_tokens: Dictionary = {} # target_id: int -> Array[int] (jedi instance_ids)
static var _force_tokens: Dictionary = {} # target_id: int -> int (jedi instance_id)
static var _force_token_expire: Dictionary = {} # target_id: int -> float (monotonic seconds)

var jedi: CharacterBase = null
var level: Node = null
var agent: NavigationAgent3D = null
var state: State = State.HUNT
var personality: Personality = Personality.GUARDIAN
var blade_color_id: String = "blue"
var slot_idx: int = -1
var target: Node3D = null

var _rng := RandomNumberGenerator.new()
var _time: float = 0.0
var _think_t: float = 0.0
var _state_t: float = 0.0
var _air_time: float = 0.0
var _push_cd: float = 0.0
var _pull_cd: float = 0.0
var _lift_cd: float = 0.0
var _high_ground_cd: float = 0.0
var _force_slam_cd: float = 0.0
var _dash_strike_cd: float = 0.0
var _saber_throw_cd: float = 0.0
var _unblockable_cd: float = 0.0
var _detonator_push_cd: float = 0.0
var _rescue_cd: float = 0.0
var _hide_cd: float = 0.0
var _jump_cd: float = 0.0
var _heavy_cd: float = 0.0
var _retreat_cd: float = 0.0
var _combo_t: float = 0.0
var _combo_count: int = 0
var _dodge_cd: float = 0.0
var _footsies_flip_t: float = 2.2
var _pending_post_chain_step: bool = false
var _push_dir: Vector3 = Vector3.FORWARD
var _push_released: bool = false
var _pull_branch: String = ""
var _pull_crush_t: float = 0.0
var _pull_align_t: float = 0.0
var _pull_smash_dir: Vector3 = Vector3.ZERO
var _pull_crush_audio_played: bool = false
var _pull_executed_finish: bool = false
var _pull_finish_wait: float = 0.0
var _pull_throw_aim: Vector3 = Vector3.ZERO
var _lift_target: Node3D = null
var _lift_early_throw: bool = false
var _damaged_during_lift: bool = false
var _lift_is_explosive: bool = false
var _lift_is_cover_rip: bool = false
var _lift_cover_victim: Node3D = null
var _dash_strike_fired: bool = false
var _dash_uses_native: bool = false
var _dash_slash_sent: bool = false
var _dash_lunge_dodged: bool = false
var _telegraph_kind: String = ""
var _telegraph_target: Node3D = null
var _telegraph_cd_scale: float = 1.0
var _telegraph_evaded: bool = false
var _perch_spot: Dictionary = {}
var _perch_arrived: bool = false
var _perch_hold_t: float = 0.0
var _pending_drop_heavy: bool = false
var _slam_launch_y: float = 0.0
var _rescue_ally: Node3D = null
var _hide_spot: Dictionary = {}
var _last_hide_spot_id: String = ""
var _hide_arrived: bool = false
var _wants_initial_stealth: bool = false
var _archives_stealth_affinity: bool = false
var _ambush_intruder: Node3D = null
var _flashlight_spotted_by: Node3D = null
var _retreat_goal: Vector3 = Vector3.ZERO
var _flank_side: float = 1.0
var _cluster_count: int = 0
var _cluster_center: Vector3 = Vector3.ZERO
var _holding_block: bool = false
var _block_until: float = 0.0
var _block_hold_elapsed: float = 0.0
var _block_cd: float = 0.0
var _cached_troopers: Array = []
var _cached_enemies: Array = []
var _bolt_plans: Dictionary = {} # instance_id -> {"choice": String, "done": bool, "expire": float}
var _melee_plans: Dictionary = {} # attacker_id -> float (next allowed reaction time)
var _counter_punish_target: Node3D = null
var _counter_punish_until: float = -1.0
var _recent_threats: float = 0.0
var _threat_point: Vector3 = Vector3.ZERO
var _threat_face_until: float = -1.0
var _stuck_ref: Vector3 = Vector3.ZERO
var _stuck_t: float = 0.0
var _stuck_streak: int = 0
var _sidestep_dir: Vector3 = Vector3.ZERO
var _sidestep_t: float = 0.0
var _moving: bool = false


## Resets static multi-Jedi engagement tokens cleanly between matches.
static func reset_engagement_tokens() -> void:
	_melee_tokens.clear()
	_force_tokens.clear()
	_force_token_expire.clear()


func _ready() -> void:
	_rng.randomize()
	jedi = get_parent() as CharacterBase
	if jedi == null:
		push_warning("JediAI must be a child of a JediController.")
		set_physics_process(false)
		return
	if "jedi_ai_override" in jedi:
		jedi.set("jedi_ai_override", true)
	agent = jedi.get_node_or_null("NavigationAgent3D") as NavigationAgent3D
	if agent == null:
		agent = NavigationAgent3D.new()
		agent.name = "NavigationAgent3D"
		agent.path_desired_distance = 0.7
		agent.target_desired_distance = 0.9
		agent.radius = 0.4
		agent.height = 1.8
		jedi.add_child.call_deferred(agent)
	_think_t = _rng.randf_range(0.0, THINK_INTERVAL)
	_flank_side = 1.0 if _rng.randf() < 0.5 else -1.0
	_footsies_flip_t = _rng.randf_range(1.6, 3.0)
	_unblockable_cd = _rng.randf_range(1.5, 3.5)
	_dash_strike_cd = _rng.randf_range(1.0, 2.8)
	_saber_throw_cd = _rng.randf_range(2.0, 4.0)
	_stuck_ref = jedi.global_position
	if slot_idx < 0:
		_infer_slot_from_name()


func _infer_slot_from_name() -> void:
	if jedi == null:
		return
	var jname := String(jedi.name)
	if jname.begins_with("Jedi_"):
		var suffix := jname.substr(5)
		if suffix.is_valid_int():
			configure_slot(int(suffix))
			return
	configure_slot(0)


## Canonical lightsaber blade color -> Jedi tactical archetype mapping.
static func personality_for_blade_color(color_id: String) -> Personality:
	match color_id.strip_edges().to_lower():
		"green":
			return Personality.CONSULAR
		"yellow":
			return Personality.SENTINEL
		"white":
			return Personality.SHADOW_LURKER
		_:
			# blue (Guardian), orange (Heavy Guardian), red / magenta (Relentless Duelist)
			return Personality.GUARDIAN


## Couples this Jedi's AI personality directly to their lightsaber blade color (+ optional slot stealth affinity).
func configure_from_blade_color(color_id: String, idx: int = -1) -> void:
	if idx >= 0:
		slot_idx = idx
	blade_color_id = color_id.strip_edges().to_lower()
	if blade_color_id.is_empty():
		blade_color_id = "blue"
	_archives_stealth_affinity = false
	var resolved := personality_for_blade_color(blade_color_id)
	set_personality(resolved)
	if resolved == Personality.CONSULAR and slot_idx >= 0 and posmod(slot_idx, 4) == 1:
		_archives_stealth_affinity = true
		_wants_initial_stealth = true
		if jedi != null and is_instance_valid(jedi) and "ignite_on_spawn" in jedi:
			jedi.set("ignite_on_spawn", false)


## Assigns tactical personality from blade color when present, or canon Temple slot defaults (0..3).
func configure_slot(idx: int) -> void:
	slot_idx = idx
	var detected_color := _read_jedi_blade_color()
	if not detected_color.is_empty():
		configure_from_blade_color(detected_color, idx)
		return
	match posmod(idx, 4):
		1:
			blade_color_id = "green"
			set_personality(Personality.ARCHIVIST_STALKER)
		2:
			blade_color_id = "yellow"
			set_personality(Personality.SENTINEL)
		3:
			blade_color_id = "white"
			set_personality(Personality.SHADOW_LURKER)
		_:
			blade_color_id = "blue"
			set_personality(Personality.GUARDIAN)


func _read_jedi_blade_color() -> String:
	if jedi == null or not is_instance_valid(jedi):
		return ""
	if "jedi_profile" in jedi:
		var prof: Variant = jedi.get("jedi_profile")
		if prof is Dictionary and not (prof as Dictionary).is_empty() and (prof as Dictionary).has("blade_color"):
			return str((prof as Dictionary).get("blade_color", "")).strip_edges().to_lower()
	var saber: Variant = jedi.get("lightsaber")
	if saber != null and is_instance_valid(saber) and "blade_color_id" in saber:
		var cid := str(saber.get("blade_color_id")).strip_edges().to_lower()
		if not cid.is_empty() and cid != "blue":
			return cid
	return ""


func set_personality(p: int) -> void:
	personality = clampi(p, Personality.GUARDIAN, Personality.SHADOW_LURKER) as Personality
	if personality == Personality.ARCHIVIST_STALKER or personality == Personality.SHADOW_LURKER:
		_wants_initial_stealth = true
		if jedi != null and is_instance_valid(jedi) and "ignite_on_spawn" in jedi:
			jedi.set("ignite_on_spawn", false)


func get_personality_name() -> String:
	return Personality.keys()[personality]


## Returns per-personality + blade-color tuning parameters driving melee, Force, deflect, dueling & high-ground style.
func get_personality_profile() -> Dictionary:
	var cid := blade_color_id
	match personality:
		Personality.CONSULAR:
			return {
				"perfect_deflect": 0.34,
				"block_chance": 0.56,
				"redirect_chance": 0.38,
				"melee_parry": 0.36,
				"heavy_chance": 0.14,
				"heavy_cd_scale": 1.10,
				"unblockable_chance": 0.18,
				"unblockable_cd_scale": 1.14,
				"force_cd_scale": 0.62,
				"prop_throw_bias": 0.90,
				"high_ground_bias": 0.55,
				"dash_strike_bias": 0.28,
				"dash_cd_scale": 1.15,
				"saber_throw_bias": 0.42,
				"retreat_hp": 0.48,
				"combo_pause": 0.72,
				"sprint_dist": 5.5,
			}
		Personality.SENTINEL:
			return {
				"perfect_deflect": 0.54,
				"block_chance": 0.40,
				"redirect_chance": 0.84,
				"melee_parry": 0.56,
				"heavy_chance": 0.22,
				"heavy_cd_scale": 0.88,
				"unblockable_chance": 0.24,
				"unblockable_cd_scale": 0.96,
				"force_cd_scale": 0.85,
				"prop_throw_bias": 0.55,
				"high_ground_bias": 0.92,
				"dash_strike_bias": 0.46,
				"dash_cd_scale": 0.96,
				"saber_throw_bias": 0.72,
				"retreat_hp": 0.40,
				"combo_pause": 0.60,
				"sprint_dist": 4.2,
			}
		Personality.ARCHIVIST_STALKER:
			return {
				"perfect_deflect": 0.36,
				"block_chance": 0.54,
				"redirect_chance": 0.42,
				"melee_parry": 0.38,
				"heavy_chance": 0.18,
				"heavy_cd_scale": 0.95,
				"unblockable_chance": 0.20,
				"unblockable_cd_scale": 1.04,
				"force_cd_scale": 0.72,
				"prop_throw_bias": 0.75,
				"high_ground_bias": 0.65,
				"dash_strike_bias": 0.38,
				"dash_cd_scale": 1.04,
				"saber_throw_bias": 0.48,
				"retreat_hp": 0.52,
				"combo_pause": 0.68,
				"sprint_dist": 4.8,
			}
		Personality.SHADOW_LURKER:
			return {
				"perfect_deflect": 0.48,
				"block_chance": 0.44,
				"redirect_chance": 0.62,
				"melee_parry": 0.48,
				"heavy_chance": 0.28,
				"heavy_cd_scale": 0.78,
				"unblockable_chance": 0.30,
				"unblockable_cd_scale": 0.88,
				"force_cd_scale": 0.82,
				"prop_throw_bias": 0.45,
				"high_ground_bias": 0.82,
				"dash_strike_bias": 0.66,
				"dash_cd_scale": 0.84,
				"saber_throw_bias": 0.52,
				"retreat_hp": 0.46,
				"combo_pause": 0.54,
				"sprint_dist": 3.8,
			}
		_:
			# GUARDIAN (Blue / Orange / Red / Magenta)
			var ruthless := (cid == "red" or cid == "magenta" or cid == "orange")
			return {
				"perfect_deflect": 0.40 if ruthless else 0.38,
				"block_chance": 0.52,
				"redirect_chance": 0.52 if ruthless else 0.45,
				"melee_parry": 0.48 if ruthless else 0.44,
				"heavy_chance": 0.38 if ruthless else 0.30,
				"heavy_cd_scale": 0.66 if ruthless else 0.75,
				"unblockable_chance": 0.34 if ruthless else 0.28,
				"unblockable_cd_scale": 0.78 if ruthless else 0.86,
				"force_cd_scale": 0.92 if ruthless else 1.10,
				"prop_throw_bias": 0.32,
				"high_ground_bias": 0.42,
				"dash_strike_bias": 0.68 if ruthless else 0.58,
				"dash_cd_scale": 0.80 if ruthless else 0.88,
				"saber_throw_bias": 0.62 if ruthless else 0.56,
				"retreat_hp": 0.28 if ruthless else 0.34,
				"combo_pause": 0.48 if ruthless else 0.54,
				"sprint_dist": 3.0,
			}


func on_damaged(attacker: Node = null) -> void:
	if state == State.FORCE_LIFT:
		_damaged_during_lift = true
	if state == State.HIDE_AMBUSH:
		if is_instance_valid(attacker) and attacker is Node3D and not _is_dead(attacker):
			_ambush_intruder = attacker as Node3D
		else:
			var enemies := _get_enemies()
			if not enemies.is_empty():
				_ambush_intruder = enemies[0]


func on_flashlight_spotted(spotter: Node3D) -> void:
	if state == State.HIDE_AMBUSH and spotter != null and is_instance_valid(spotter) and not _is_dead(spotter):
		_flashlight_spotted_by = spotter


## True while executing a readable pre-Force telegraph stance (for TrooperAI / Wave B reactions).
func is_telegraphing_force() -> bool:
	return state == State.FORCE_TELEGRAPH and _telegraph_target != null and is_instance_valid(_telegraph_target)


func get_telegraph_target() -> Node3D:
	return _telegraph_target if is_telegraphing_force() else null


## Unified defensive posture ratio [0..1] across Wave-B CharacterBase.posture and ForceSystem fallback.
func get_posture_ratio() -> float:
	if jedi == null or not is_instance_valid(jedi):
		return 1.0
	var max_p_v: Variant = jedi.get("max_posture")
	var cur_p_v: Variant = jedi.get("posture")
	if max_p_v != null and cur_p_v != null and float(max_p_v) > 0.0:
		return clampf(float(cur_p_v) / float(max_p_v), 0.0, 1.0)
	var force_sys: Variant = jedi.get("force")
	if force_sys != null and is_instance_valid(force_sys):
		if force_sys.has_method("get_posture_ratio"):
			return clampf(float(force_sys.call("get_posture_ratio")), 0.0, 1.0)
		var max_e_v: Variant = force_sys.get("max_force_energy")
		var cur_e_v: Variant = force_sys.get("force_energy")
		var max_e: float = float(max_e_v) if (max_e_v != null and float(max_e_v) > 0.0) else 100.0
		if cur_e_v != null:
			return clampf(float(cur_e_v) / max_e, 0.0, 1.0)
	return 1.0


## Returns "primary" when this AI Jedi holds the active close-melee token on its target, else "support".
func get_duel_role() -> String:
	if target != null and is_instance_valid(target) and _holds_melee_token(target):
		return "primary"
	return "support"


func _exit_tree() -> void:
	_clear_tk_highlight_safe(_telegraph_target)
	_clear_tk_highlight_safe(_lift_target)
	_release_melee_token()
	_release_force_token()
	if jedi != null and is_instance_valid(jedi) and "jedi_ai_override" in jedi:
		jedi.set("jedi_ai_override", false)


func _physics_process(delta: float) -> void:
	if not NetworkManager.is_authority():
		return
	if jedi == null or not is_instance_valid(jedi):
		return
	if jedi.is_player_controlled:
		if "jedi_ai_override" in jedi and bool(jedi.get("jedi_ai_override")):
			jedi.set("jedi_ai_override", false)
		return
	if "jedi_ai_override" in jedi and not bool(jedi.get("jedi_ai_override")):
		jedi.set("jedi_ai_override", true)
	if jedi.is_dead or not MatchManager.match_active:
		_set_block(false)
		_clear_tk_highlight_safe(_telegraph_target)
		_clear_tk_highlight_safe(_lift_target)
		_release_melee_token()
		_release_force_token()
		_cmd("ai_stop", [])
		return
	_time += delta
	if jedi.is_on_floor():
		_air_time = 0.0
	else:
		_air_time += delta
	_tick_cooldowns(delta)
	if jedi.is_force_grabbed or jedi.is_force_held or jedi.is_thrown() or jedi.stun_timer > 0.0:
		_set_block(false)
		if state == State.FORCE_TELEGRAPH or state == State.DASH_STRIKE:
			_clear_tk_highlight_safe(_telegraph_target)
			_telegraph_target = null
			_set_state(State.HUNT)
		return

	_scan_thermal_detonators(delta)
	_scan_bolts(delta)
	_scan_melee_threats(delta)

	_think_t -= delta
	if _think_t <= 0.0:
		_think_t = THINK_INTERVAL + _rng.randf_range(0.0, 0.04)
		if level == null or not is_instance_valid(level):
			level = get_tree().get_first_node_in_group("temple_level")
		_think()

	_moving = false
	_act(delta)
	if not _moving:
		if jedi.has_method("ai_stop"):
			_cmd("ai_stop", [])
		else:
			_ai_move(Vector3.ZERO, 0.0, false)
	_update_stuck(delta)


func _tick_cooldowns(delta: float) -> void:
	_state_t += delta
	_push_cd = maxf(_push_cd - delta, 0.0)
	_pull_cd = maxf(_pull_cd - delta, 0.0)
	_lift_cd = maxf(_lift_cd - delta, 0.0)
	_high_ground_cd = maxf(_high_ground_cd - delta, 0.0)
	_force_slam_cd = maxf(_force_slam_cd - delta, 0.0)
	_dash_strike_cd = maxf(_dash_strike_cd - delta, 0.0)
	_saber_throw_cd = maxf(_saber_throw_cd - delta, 0.0)
	_unblockable_cd = maxf(_unblockable_cd - delta, 0.0)
	_detonator_push_cd = maxf(_detonator_push_cd - delta, 0.0)
	_rescue_cd = maxf(_rescue_cd - delta, 0.0)
	_hide_cd = maxf(_hide_cd - delta, 0.0)
	_jump_cd = maxf(_jump_cd - delta, 0.0)
	_heavy_cd = maxf(_heavy_cd - delta, 0.0)
	_retreat_cd = maxf(_retreat_cd - delta, 0.0)
	_combo_t = maxf(_combo_t - delta, 0.0)
	_dodge_cd = maxf(_dodge_cd - delta, 0.0)
	_block_cd = maxf(_block_cd - delta, 0.0)
	_sidestep_t = maxf(_sidestep_t - delta, 0.0)
	_footsies_flip_t -= delta
	if _footsies_flip_t <= 0.0:
		_footsies_flip_t = _rng.randf_range(1.8, 3.2)
		_flank_side = -_flank_side
	# Posture-aware block budget management: NEVER hold block below 22% posture into self-guard-break!
	var posture_ratio := get_posture_ratio()
	var is_gb := _get_bool(jedi, &"is_guard_broken")
	if _holding_block:
		_block_hold_elapsed += delta
		if posture_ratio < POSTURE_BLOCK_ABORT_RATIO or is_gb or _is_saber_thrown():
			_set_block(false)
			_block_cd = maxf(_block_cd, 0.80)
			if not is_gb and not _is_saber_thrown():
				_evade_to_recover_posture()
		else:
			var dyn_max_hold := 0.76 if posture_ratio > 0.55 else (MAX_BLOCK_HOLD if posture_ratio > 0.35 else 0.30)
			if _block_hold_elapsed >= dyn_max_hold:
				_set_block(false)
				_block_cd = BLOCK_ATTACK_WINDOW
	else:
		_block_hold_elapsed = 0.0
	_recent_threats = maxf(_recent_threats - delta * 1.5, 0.0)


# -----------------------------------------------------------------------------
# Thermal Detonator counterplay, Bolt defense & Melee Parrying
# -----------------------------------------------------------------------------

## Scans live hostile Thermal Detonators within 5.5 m and Force-Pushes them right back at enemy squads!
func _scan_thermal_detonators(_delta: float) -> bool:
	if state == State.HIDE_AMBUSH and _ambush_intruder == null and _flashlight_spotted_by == null:
		return false
	var my_pos := jedi.global_position
	var chest := my_pos + Vector3.UP * 1.2
	var best_det: Node3D = null
	var best_d := THERMAL_PUSH_RANGE + 1.0
	for raw_n: Variant in get_tree().get_nodes_in_group("thermal_detonators"):
		if not is_instance_valid(raw_n):
			continue
		var det := raw_n as Node3D
		if det == null or not det.is_inside_tree():
			continue
		if _get_bool(det, &"_detonated") or _get_bool(det, &"is_force_grabbed"):
			continue
		var d_team := _get_str(det, &"team")
		if not d_team.is_empty() and d_team == jedi.team:
			continue
		var dpos := det.global_position
		var d := my_pos.distance_to(dpos)
		var vel_v: Variant = det.get("velocity")
		var pred_pos := dpos + (vel_v as Vector3) * 0.24 if (vel_v is Vector3) else dpos
		var pred_d := my_pos.distance_to(pred_pos)
		var eff_d := minf(d, pred_d)
		if eff_d <= THERMAL_PUSH_RANGE and eff_d < best_d:
			best_d = eff_d
			best_det = det
	if best_det == null:
		return false
	var dpos := best_det.global_position
	var force_sys: Variant = jedi.get("force")
	var has_push_energy: bool = is_instance_valid(force_sys) and force_sys is Object and _get_float(force_sys as Object, &"force_energy") >= 18.0
	if _detonator_push_cd <= 0.0 and has_push_energy:
		var to_det := dpos - chest
		var det_dir := to_det.normalized() if to_det.length_squared() > 0.0025 else jedi.get_facing_direction()
		# Steer the deflected grenade back toward the thrower / enemy clone squad while keeping it inside the Force Push funnel!
		var return_dir := det_dir
		var thrower_v: Variant = best_det.get("thrower")
		var squad_goal := Vector3.ZERO
		var has_squad_goal := false
		if is_instance_valid(thrower_v) and thrower_v is Node3D and not _is_dead(thrower_v as Node):
			var th := thrower_v as Node3D
			var to_th := ((th.global_position + Vector3.UP * 0.9) - chest).normalized()
			if to_th.dot(det_dir) > 0.50:
				squad_goal = to_th
				has_squad_goal = true
		if not has_squad_goal:
			var best_ed := 22.0
			for e in _get_enemies():
				var ed := dpos.distance_to(e.global_position)
				if ed > 1.5 and ed < best_ed:
					var to_e := ((e.global_position + Vector3.UP * 0.9) - chest).normalized()
					if to_e.dot(det_dir) > 0.55:
						best_ed = ed
						squad_goal = to_e
						has_squad_goal = true
		if has_squad_goal:
			# Blending 35% toward enemy keeps the detonator within ~16 deg of funnel center (half-angle is >= 30 deg).
			return_dir = det_dir.lerp(squad_goal, 0.35).normalized()
		if return_dir.y < 0.06:
			return_dir = Vector3(return_dir.x, 0.10, return_dir.z).normalized()
		_set_block(false)
		_face(dpos, false)
		_set_aim_dir(return_dir)
		if _argc("ai_force_push") >= 2:
			jedi.call("ai_force_push", return_dir, 0.35)
		elif jedi.has_method("ai_force_push"):
			jedi.call("ai_force_push", 0.35)
		_detonator_push_cd = 1.65
		_push_cd = maxf(_push_cd, 2.2)
		if state == State.FORCE_TELEGRAPH:
			_clear_tk_highlight_safe(_telegraph_target)
			_telegraph_target = null
			_set_state(State.HUNT)
		return true
	# Low Force or push on cooldown: Force-Dodge clean out of the 6.2 m blast radius!
	if _dodge_cd <= 0.0 and best_d <= THERMAL_BLAST_RADIUS:
		_set_block(false)
		var away := _flat(my_pos - dpos)
		if away == Vector3.ZERO:
			away = -jedi.get_facing_direction()
		var esc := _pick_clear_evade_dir(away)
		_cmd("ai_dodge", [esc])
		_dodge_cd = 0.90
		return true
	return false


func _scan_bolts(delta: float) -> void:
	var chest := jedi.global_position + Vector3.UP * 1.2
	var r2 := BOLT_SCAN_RADIUS * BOLT_SCAN_RADIUS
	var threatened := false
	var seen := {}
	for group_name in ["projectiles", "blaster_bolt", "blaster_bolts"]:
		for raw_n: Variant in get_tree().get_nodes_in_group(group_name):
			if not is_instance_valid(raw_n):
				continue
			var bolt := raw_n as Node3D
			if bolt == null or seen.has(bolt.get_instance_id()):
				continue
			seen[bolt.get_instance_id()] = true
			# Thermal Detonators are unblockable explosions — handled by _scan_thermal_detonators(), NEVER saber-block them!
			if bolt.is_in_group("thermal_detonators") or bolt is ThermalDetonator:
				continue
			if bolt.global_position.distance_squared_to(chest) > r2:
				continue
			var bteam: Variant = bolt.get("team")
			if bteam != null and str(bteam) == jedi.team:
				continue
			if bolt.get("shooter") == jedi:
				continue
			var tti := _time_to_impact(bolt, chest)
			if tti < 0.0:
				continue
			threatened = true
			_handle_threat(bolt, tti, delta)
	if _holding_block and _time > _block_until and not threatened:
		_set_block(false)
	# Expire stale plans.
	if Engine.get_physics_frames() % 30 == 0:
		for id in _bolt_plans.keys():
			if float(_bolt_plans[id]["expire"]) < _time:
				_bolt_plans.erase(id)


## Seconds until the bolt passes within BOLT_THREAT_RADIUS of `chest`, or -1 if it will miss.
func _time_to_impact(bolt: Node3D, chest: Vector3) -> float:
	var dir := Vector3.ZERO
	var d: Variant = bolt.get("direction")
	if d is Vector3 and (d as Vector3).length_squared() > 0.0001:
		dir = (d as Vector3).normalized()
	else:
		dir = -bolt.global_transform.basis.z
	var spd := DEFAULT_BOLT_SPEED
	var s: Variant = bolt.get("speed")
	if s != null and float(s) > 0.0:
		spd = float(s)
	var rel := chest - bolt.global_position
	var along := rel.dot(dir)
	if along <= 0.0:
		return -1.0
	var miss := (rel - dir * along).length()
	if miss > BOLT_THREAT_RADIUS:
		return -1.0
	return along / spd


func _handle_threat(bolt: Node3D, tti: float, delta: float) -> void:
	var id := bolt.get_instance_id()
	var posture_ratio := get_posture_ratio()
	var saber_away := _is_saber_thrown()
	if not _bolt_plans.has(id):
		var prof := get_personality_profile()
		var p_deflect := float(prof["perfect_deflect"]) * _get_difficulty_deflect_mult()
		var p_block := float(prof["block_chance"])
		var choice := "none"
		if saber_away:
			choice = "none"
		elif posture_ratio < POSTURE_BLOCK_ABORT_RATIO:
			# Below 22% posture: NEVER hold block into self-guard-break; rely on 0-cost Perfect Deflect or evade!
			choice = "tap" if _rng.randf() < minf(p_deflect * 1.15, 0.78) else "evade"
		else:
			if posture_ratio < POSTURE_LOW_CAUTION_RATIO:
				p_block *= 0.40
			var r := _rng.randf()
			if r < p_deflect:
				choice = "tap"
			elif r < p_deflect + p_block:
				choice = "hold"
		_bolt_plans[id] = {"choice": choice, "done": false, "expire": _time + 3.0}
		_recent_threats += 1.0
	var plan: Dictionary = _bolt_plans[id]
	if bool(plan["done"]):
		return
	var plan_choice := str(plan["choice"])
	# Never cancel an active committed swing (especially Unblockable/Heavy windup) or Force telegraph just to hold block.
	var ctrl_s := _get_jedi_ctrl_state()
	var mid_committed_attack := (ctrl_s == "ATTACK" and _combo_t > 0.45) or ctrl_s == "FORCE_STAB" or ctrl_s == "FORCE_SLAM" or state == State.FORCE_TELEGRAPH or state == State.DASH_STRIKE
	if plan_choice == "hold" and (posture_ratio < POSTURE_BLOCK_ABORT_RATIO or saber_away or mid_committed_attack):
		plan_choice = "evade" if not mid_committed_attack else "none"
		plan["choice"] = plan_choice
	if plan_choice == "tap" and mid_committed_attack:
		plan["done"] = true
		return
	if plan_choice == "tap" or plan_choice == "hold":
		# Square up to the incoming bolt so it lands inside the saber deflect cone.
		_threat_point = bolt.global_position
		_threat_face_until = _time + tti + 0.15
	match plan_choice:
		"tap":
			# Time the tap so the deflect window opens just before impact.
			if tti <= DEFLECT_LEAD_TIME + delta:
				_face(_threat_point)
				_set_block(false)
				_cmd("ai_defend_tap", [])
				plan["done"] = true
		"hold":
			if _block_cd <= 0.0 and posture_ratio >= POSTURE_BLOCK_ABORT_RATIO:
				_block_until = maxf(_block_until, _time + tti + BLOCK_LINGER)
				_set_block(true)
				_face(_threat_point)
			if tti <= delta * 2.0:
				plan["done"] = true
		"evade":
			if _dodge_cd <= 0.0 and tti > 0.10:
				var side := Vector3.UP.cross(_flat(chest_to(bolt))).normalized() * (1.0 if _rng.randf() < 0.5 else -1.0)
				_set_block(false)
				_cmd("ai_dodge", [_pick_clear_evade_dir(side)])
				_dodge_cd = 1.1
			plan["done"] = true
		_:
			# Unguarded: occasionally sidestep a bolt that is still far enough away.
			if _dodge_cd <= 0.0 and tti > 0.18 and _rng.randf() < 0.5:
				var side := Vector3.UP.cross(_flat(chest_to(bolt))).normalized() * (1.0 if _rng.randf() < 0.5 else -1.0)
				_cmd("ai_dodge", [_pick_clear_evade_dir(side)])
				_dodge_cd = 1.4
			plan["done"] = true


## Detects incoming enemy saber swings, unblockable heavy telegraphs & rifle bashes within 3.2..3.6 m.
func _scan_melee_threats(_delta: float) -> void:
	if state == State.HIDE_AMBUSH and _ambush_intruder == null and _flashlight_spotted_by == null:
		return
	var ctrl_state := _get_jedi_ctrl_state()
	if ctrl_state == "DODGE" or ctrl_state == "FORCE_SLAM" or ctrl_state == "FORCE_STAB":
		return
	var my_pos := jedi.global_position
	var posture_ratio := get_posture_ratio()
	var saber_away := _is_saber_thrown()
	var prof := get_personality_profile()
	var diff_mult := _get_difficulty_parry_mult()
	var parry_prob := clampf(float(prof["melee_parry"]) * diff_mult, 0.14, 0.84)
	var block_prob := float(prof["block_chance"]) * 0.72
	for e in _get_enemies():
		var d := my_pos.distance_to(e.global_position)
		if d > MELEE_THREAT_SCAN_RANGE or absf(e.global_position.y - my_pos.y) > 2.0:
			continue
		var is_unb := _is_enemy_unblockable(e)
		var is_swing := is_unb or _is_enemy_melee_swinging(e, d)
		if not is_swing:
			continue
		# Check rough threat direction so we don't react to someone swinging the complete opposite way.
		var to_me := _flat(my_pos - e.global_position)
		var e_fwd := _get_actor_forward(e)
		if d > 1.75 and to_me != Vector3.ZERO and e_fwd != Vector3.ZERO and to_me.dot(e_fwd) < 0.18:
			continue
		var eid := e.get_instance_id()
		if _melee_plans.has(eid) and float(_melee_plans[eid]) > _time:
			continue
		_threat_point = e.global_position
		_threat_face_until = _time + 0.35
		_recent_threats += 0.9
		# Case 1: Incoming Crimson-Glint Unblockable Strike -> NEVER block; execute Precision Evade / lateral dodge!
		if is_unb:
			_melee_plans[eid] = _time + 0.75
			_set_block(false)
			var to_e := _flat(e.global_position - my_pos)
			var side := Vector3.UP.cross(to_e).normalized() * _flank_side
			var evade_dir := _pick_clear_evade_dir((side * 0.85 - to_e * 0.35).normalized())
			if _dodge_cd <= 0.0:
				_cmd("ai_dodge", [evade_dir])
				_dodge_cd = 0.85
			_counter_punish_target = e
			_counter_punish_until = _time + 1.20
			return
		# Case 2: Standard melee / lightsaber swing within 3.2 m -> timed parry, posture-safe block, or evade!
		if d > MELEE_PARRY_RANGE:
			continue
		_melee_plans[eid] = _time + 0.52
		if saber_away:
			if _dodge_cd <= 0.0:
				var away := _flat(my_pos - e.global_position)
				_cmd("ai_dodge", [_pick_clear_evade_dir(away)])
				_dodge_cd = 0.95
			return
		if posture_ratio < POSTURE_BLOCK_ABORT_RATIO:
			# Critical posture (< 22%): never hold block! Attempt 0-cost timed parry or evade / counter-push.
			if _rng.randf() < parry_prob * 0.72:
				_face(e.global_position, false)
				_set_block(false)
				_cmd("ai_defend_tap", [0.24])
				_counter_punish_target = e
				_counter_punish_until = _time + 0.95
			else:
				_set_block(false)
				_evade_to_recover_posture(e)
			return
		var roll := _rng.randf()
		if roll < parry_prob:
			# Timed Fallen Order Parry (opens 0.22 s Perfect Deflect / Parry window).
			_face(e.global_position, false)
			_set_block(false)
			_cmd("ai_defend_tap", [0.26])
			_counter_punish_target = e
			_counter_punish_until = _time + 0.95
			return
		if roll < parry_prob + block_prob and posture_ratio >= POSTURE_LOW_CAUTION_RATIO and _block_cd <= 0.0:
			_face(e.global_position, false)
			_block_until = maxf(_block_until, _time + 0.34)
			_set_block(true)
			return
		if _dodge_cd <= 0.0:
			var to_e2 := _flat(e.global_position - my_pos)
			var side2 := Vector3.UP.cross(to_e2).normalized() * _flank_side
			_set_block(false)
			_cmd("ai_dodge", [_pick_clear_evade_dir(side2)])
			_dodge_cd = 1.05
			return
	if Engine.get_physics_frames() % 30 == 0 and not _melee_plans.is_empty():
		for mid in _melee_plans.keys():
			if float(_melee_plans[mid]) < _time - 0.5:
				_melee_plans.erase(mid)


## Breaks off from low posture via crisp sidestep/backstep evade or quick counter-push to create recovery room.
func _evade_to_recover_posture(threat: Node3D = null) -> void:
	var ref_node := threat if (threat != null and is_instance_valid(threat)) else target
	var force_sys: Variant = jedi.get("force")
	var has_push: bool = force_sys is Object and is_instance_valid(force_sys) and _get_float(force_sys as Object, &"force_energy") >= 20.0
	if ref_node != null and is_instance_valid(ref_node):
		var d := _dist(ref_node)
		# If an attacker is right in our face and Force Push is ready, blast breathing room to recover posture!
		if d <= 4.2 and _push_cd <= 0.0 and has_push and _rng.randf() < 0.45:
			var aim := _aim_dir_to(ref_node)
			_face(ref_node.global_position, false)
			_set_aim_dir(aim)
			if _argc("ai_force_push") >= 2:
				jedi.call("ai_force_push", aim, 0.25)
			elif jedi.has_method("ai_force_push"):
				jedi.call("ai_force_push", 0.25)
			_push_cd = 4.5
			return
		if _dodge_cd <= 0.0:
			var away := _flat(jedi.global_position - ref_node.global_position)
			var side := Vector3.UP.cross(-away).normalized() * _flank_side
			var dir := _pick_clear_evade_dir((away * 0.72 + side * 0.68).normalized())
			_cmd("ai_dodge", [dir])
			_dodge_cd = 1.05
			return
	elif _dodge_cd <= 0.0:
		var back := _pick_clear_evade_dir(-jedi.get_facing_direction())
		_cmd("ai_dodge", [back])
		_dodge_cd = 1.05


## Smart Perfect-Deflect target redirect: bends deflected bolts into uncovered or flanking enemies!
func pick_deflect_redirect_target(bolt: Node3D, force_redirect: bool = false) -> Node3D:
	if jedi == null or not is_instance_valid(jedi):
		return null
	var orig_shooter: Node = null
	if bolt != null and is_instance_valid(bolt):
		var os: Variant = bolt.get("original_shooter")
		orig_shooter = os as Node if (os is Node and is_instance_valid(os)) else (bolt.get("shooter") as Node)
	var orig_covered := orig_shooter != null and orig_shooter.has_method("is_in_cover") and bool(orig_shooter.call("is_in_cover"))
	var prof := get_personality_profile()
	var chance := float(prof["redirect_chance"])
	if orig_covered:
		chance = minf(1.0, chance + 0.25)
	if not force_redirect and _rng.randf() > chance:
		return null
	var my_pos := jedi.global_position
	var fwd := jedi.get_facing_direction()
	if fwd.length_squared() < 0.001:
		fwd = Vector3.FORWARD
	var best: Node3D = null
	var best_score := -INF
	for t in _scan_enemies():
		if t == orig_shooter and not orig_covered:
			continue
		var d := my_pos.distance_to(t.global_position)
		if d < 1.5 or d > DEFLECT_REDIRECT_RANGE:
			continue
		var to_t := _flat(t.global_position - my_pos)
		if to_t == Vector3.ZERO or to_t.dot(fwd) < DEFLECT_REDIRECT_CONE_COS:
			continue
		if not _has_los(t):
			continue
		var in_cov := t.has_method("is_in_cover") and bool(t.call("is_in_cover"))
		var score := 25.0 - d * 0.45
		if not in_cov:
			score += 18.0 # Strongly punish exposed / flanking Troopers!
		else:
			score -= 12.0
		var t_ai := t.get_node_or_null("TrooperAI")
		if t_ai != null and t_ai.has_method("get_squad_role_name") and str(t_ai.call("get_squad_role_name")) == "FLANKER":
			score += 8.0
		var hp_v: Variant = t.get("health")
		if hp_v != null and float(hp_v) < 60.0:
			score += 4.0
		if score > best_score:
			best_score = score
			best = t
	return best


func chest_to(n: Node3D) -> Vector3:
	return n.global_position - (jedi.global_position + Vector3.UP * 1.2)


func _set_block(active: bool) -> void:
	if active and (_is_saber_thrown() or get_posture_ratio() < POSTURE_BLOCK_ABORT_RATIO):
		active = false
	if active == _holding_block:
		return
	_holding_block = active
	_cmd("ai_defend_hold", [active])


# -----------------------------------------------------------------------------
# Thinking
# -----------------------------------------------------------------------------

func _think() -> void:
	_cached_enemies = _scan_enemies()
	_cached_troopers = _cached_enemies
	var prev_target := target
	target = _choose_target()
	if target != prev_target:
		_release_melee_token()
	_update_cluster()
	var hp_ratio := jedi.health / maxf(jedi.max_health, 1.0)
	var phase := BattleDirectorScript.get_phase()
	var prof := get_personality_profile()
	var cd_scale := float(BattleDirectorScript.get_phase_params().get("force_cd_scale", 1.0)) * float(prof["force_cd_scale"])

	# Hard exclusion: AI Jedi never enter or linger on the LAAT Landing Pad / active dropship LZs.
	if _is_in_laat_zone(jedi.global_position):
		_retreat_goal = Vector3(0.0, 0.1, 32.0)
		_set_state(State.RETREAT)
		return

	# Stealth Jedi personalities slip into Archives / Black Vault sanctuaries at match start.
	if _wants_initial_stealth and state != State.HIDE_AMBUSH:
		var init_spot := _pick_hiding_spot()
		if not init_spot.is_empty():
			_wants_initial_stealth = false
			_hide_spot = init_spot
			_hide_arrived = false
			_set_state(State.HIDE_AMBUSH)
			return
		elif level != null:
			_wants_initial_stealth = false

	match state:
		State.PUSH_CHARGE, State.PULL_FOLLOWUP, State.FORCE_LIFT, State.DASH_STRIKE, State.FORCE_TELEGRAPH:
			return # Committed actions finish cleanly in _act.
		State.HIGH_GROUND:
			if _state_t < HIGH_GROUND_HOLD_MAX + 2.4:
				return
			_set_state(State.HUNT)
		State.RESCUE_ALLY:
			if _rescue_ally != null and is_instance_valid(_rescue_ally) and not _is_dead(_rescue_ally) and _state_t < 4.5:
				return
			_rescue_ally = null
			_set_state(State.HUNT)
		State.HIDE_AMBUSH:
			return # Ambush detection and triggers run every frame in _act_hide_ambush.
		State.RETREAT:
			if _state_t < RETREAT_TIME:
				return
			# Wounded Jedi can slip into a dark sanctuary instead of charging straight back in.
			if hp_ratio < STEALTH_HP_THRESHOLD and _hide_cd <= 0.0:
				var sanctuary := _pick_hiding_spot()
				if not sanctuary.is_empty():
					_hide_spot = sanctuary
					_hide_arrived = false
					_set_state(State.HIDE_AMBUSH)
					return
			_set_state(State.FLANK)
			return
		State.FLANK:
			if _state_t < FLANK_TIME and target != null and _dist(target) > MELEE_RANGE + 1.5:
				return

	# Jedi Partner Synergy: rush to rescue a wounded (< 45% HP) surrounded ally Jedi!
	var distressed := _find_distressed_ally_jedi(hp_ratio)
	if distressed != null:
		_rescue_ally = distressed
		_rescue_cd = RESCUE_ALLY_COOLDOWN
		_set_state(State.RESCUE_ALLY)
		return

	# During QUIET_HUNT or when wounded (< 55% HP) with space to disengage, slip into stealth ambush.
	var nearest_d := _dist(target) if target != null else INF
	var is_stealth_type := (personality == Personality.ARCHIVIST_STALKER or personality == Personality.SHADOW_LURKER or _archives_stealth_affinity)
	var want_hide := false
	if _hide_cd <= 0.0:
		if is_stealth_type and (target == null or nearest_d > 16.0 or (phase == BattleDirectorScript.Phase.QUIET_HUNT and nearest_d > 10.5)):
			want_hide = true
		elif phase == BattleDirectorScript.Phase.QUIET_HUNT and personality != Personality.GUARDIAN and nearest_d > 15.0:
			want_hide = true
		elif hp_ratio < STEALTH_HP_THRESHOLD and personality != Personality.GUARDIAN and nearest_d > 10.0:
			want_hide = true
		elif hp_ratio < 0.35 and nearest_d > 12.0:
			want_hide = true
	if want_hide:
		var spot := _pick_hiding_spot()
		if not spot.is_empty():
			_hide_spot = spot
			_hide_arrived = false
			_set_state(State.HIDE_AMBUSH)
			return

	# Vertical Acrobatics: leap onto an elevated gallery / balcony perch under heavy crossfire!
	if _high_ground_cd <= 0.0 and (_recent_threats >= 2.6 or _count_troopers_within(22.0) >= 3):
		var perch := _pick_high_ground_perch()
		if not perch.is_empty() and _rng.randf() < float(prof["high_ground_bias"]):
			_perch_spot = perch
			_perch_arrived = false
			_perch_hold_t = 0.0
			_pending_drop_heavy = false
			_slam_launch_y = jedi.global_position.y
			_high_ground_cd = HIGH_GROUND_COOLDOWN
			_set_state(State.HIGH_GROUND)
			return

	var retreat_thresh := float(prof["retreat_hp"])
	if hp_ratio < retreat_thresh and _retreat_cd <= 0.0 and target != null and nearest_d < 18.0:
		_retreat_goal = _pick_retreat_point()
		_retreat_cd = RETREAT_COOLDOWN
		_set_state(State.RETREAT)
		return

	# Environmental Trap Mastery: snap hanging Temple chandeliers / Venator crane loads onto enemy clusters!
	if _try_drop_overhead_hazard(cd_scale):
		return

	var push_min_cluster := 2 if (personality == Personality.CONSULAR) else PUSH_CLUSTER_COUNT
	if _cluster_count >= push_min_cluster and _push_cd <= 0.0:
		_push_dir = _flat(_cluster_center - jedi.global_position)
		_push_released = false
		_set_state(State.PUSH_CHARGE)
		return

	# Force-Lift, Explosive Power Cell Chains & Cover-Ripping Barricades!
	var lift_cand := _pick_force_lift_or_prop_target(float(prof["prop_throw_bias"]))
	if lift_cand != null:
		if _initiate_force_lift(lift_cand, cd_scale):
			return

	if target == null:
		_set_state(State.HUNT)
		return

	var d := _dist(target)

	# Force Pull (uses World-only Force LOS so entrenched/peeking troopers behind crates can be yanked out!).
	var can_pull_target := _is_isolated(target) or (target.has_method("is_in_cover") and bool(target.call("is_in_cover"))) or (personality == Personality.CONSULAR and _count_enemies_near(target, PULL_ISOLATION_RADIUS) <= 1)
	if _pull_cd <= 0.0 and d >= PULL_MIN_RANGE and d <= PULL_MAX_RANGE and can_pull_target and _has_force_los(target):
		if _has_force_energy(15.0) and _acquire_force_token(target, 2.4):
			if _needs_force_telegraph(target):
				_begin_force_telegraph("pull", target, cd_scale)
			else:
				_execute_force_pull(target, cd_scale)
			return

	# Boomerang Saber Throw against retreating targets or elevated snipers at 8.5..18.0 m!
	if _try_saber_throw(target, d, cd_scale, prof):
		return

	# Fallen Order Dash Strike gap-closer across 4.5..9.5 m with clear path!
	if _try_start_dash_strike(target, d, prof):
		return

	if d <= MELEE_RANGE:
		if _acquire_melee_token(target):
			_set_state(State.MELEE)
		else:
			_set_state(State.HUNT)
	elif state == State.MELEE and d <= MELEE_EXIT_RANGE:
		if not _holds_melee_token(target) and not _acquire_melee_token(target):
			_set_state(State.HUNT)
		return
	else:
		_set_state(State.HUNT)


func _set_state(s: State) -> void:
	if s == state:
		return
	var prev := state
	state = s
	_state_t = 0.0
	if prev == State.FORCE_TELEGRAPH and s != State.FORCE_LIFT and s != State.PULL_FOLLOWUP:
		_clear_tk_highlight_safe(_telegraph_target)
		_telegraph_target = null
	if prev == State.FORCE_LIFT:
		_clear_tk_highlight_safe(_lift_target)
		_lift_is_explosive = false
		_lift_is_cover_rip = false
		_lift_cover_victim = null
	if s == State.MELEE:
		_combo_count = 0
		_pending_post_chain_step = false
	if s == State.DASH_STRIKE:
		_dash_strike_fired = false
		_dash_uses_native = false
		_dash_slash_sent = false
		_dash_lunge_dodged = false
		_set_block(false)
	if s == State.FLANK:
		_flank_side = -_flank_side
	if s == State.RETREAT or s == State.HIDE_AMBUSH or s == State.RESCUE_ALLY:
		_release_melee_token()
		_release_force_token()
	if s == State.HIDE_AMBUSH:
		_set_block(false)
		_set_saber(false)
	elif s in [State.MELEE, State.HUNT, State.PULL_FOLLOWUP, State.PUSH_CHARGE, State.FORCE_LIFT, State.RESCUE_ALLY, State.HIGH_GROUND, State.DASH_STRIKE, State.FORCE_TELEGRAPH]:
		_set_saber(true)


func _count_troopers_within(radius: float) -> int:
	var r2 := radius * radius
	var my_pos := jedi.global_position
	var n := 0
	for t in _get_enemies():
		if t.global_position.distance_squared_to(my_pos) <= r2:
			n += 1
	return n


func _count_enemies_near(origin_node: Node3D, radius: float) -> int:
	var r2 := radius * radius
	var opos := origin_node.global_position
	var n := 0
	for o in _get_enemies():
		if o != origin_node and o.global_position.distance_squared_to(opos) <= r2:
			n += 1
	return n


# -----------------------------------------------------------------------------
# Multi-Jedi Engagement Tokens (prevents unfair simultaneous dogpiling)
# -----------------------------------------------------------------------------

func _max_melee_jedi_for(t: Node3D) -> int:
	var phase := BattleDirectorScript.get_phase()
	var diff := int(GameConfig.difficulty) if GameConfig != null else 1
	var is_player := _get_bool(t, &"is_player_controlled")
	if phase == BattleDirectorScript.Phase.HECTIC_ASSAULT and diff >= 2:
		if is_player:
			var hp_v: Variant = t.get("health")
			var max_hp_v: Variant = t.get("max_health")
			if hp_v != null and max_hp_v != null and float(max_hp_v) > 0.0 and (float(hp_v) / float(max_hp_v)) < 0.35:
				return 1
		return 2
	return 1


func _prune_melee_token_list(t: Node3D) -> Array:
	var tkey := t.get_instance_id()
	var list: Array = _melee_tokens.get(tkey, [])
	var i := list.size() - 1
	while i >= 0:
		var holder_id: int = int(list[i])
		if not is_instance_id_valid(holder_id):
			list.remove_at(i)
			i -= 1
			continue
		var holder := instance_from_id(holder_id)
		if holder == null or not is_instance_valid(holder) or _is_dead(holder as Node):
			list.remove_at(i)
		elif holder is Node3D and (holder as Node3D).global_position.distance_squared_to(t.global_position) > 13.5 * 13.5:
			list.remove_at(i)
		i -= 1
	_melee_tokens[tkey] = list
	return list


func _holds_melee_token(t: Node3D) -> bool:
	if jedi == null or t == null or not is_instance_valid(t):
		return false
	var list := _prune_melee_token_list(t)
	return list.has(jedi.get_instance_id())


func _has_other_melee_holder(t: Node3D) -> bool:
	if jedi == null or t == null or not is_instance_valid(t):
		return false
	var list := _prune_melee_token_list(t)
	var my_id := jedi.get_instance_id()
	for id_v in list:
		if int(id_v) != my_id:
			return true
	return false


func _acquire_melee_token(t: Node3D) -> bool:
	if jedi == null or t == null or not is_instance_valid(t):
		return false
	var list := _prune_melee_token_list(t)
	var my_id := jedi.get_instance_id()
	if list.has(my_id):
		return true
	if list.size() < _max_melee_jedi_for(t):
		_release_melee_token()
		list.append(my_id)
		_melee_tokens[t.get_instance_id()] = list
		return true
	return false


func _release_melee_token() -> void:
	if jedi == null:
		return
	var my_id := jedi.get_instance_id()
	for k in _melee_tokens.keys():
		var list: Array = _melee_tokens[k]
		list.erase(my_id)
		if list.is_empty():
			_melee_tokens.erase(k)


func _acquire_force_token(t: Node3D, duration: float = 2.4) -> bool:
	if jedi == null or t == null or not is_instance_valid(t):
		return false
	var now_s := float(Time.get_ticks_msec()) * 0.001
	var tkey := t.get_instance_id()
	var my_id := jedi.get_instance_id()
	if _force_tokens.has(tkey):
		var holder_id := int(_force_tokens[tkey])
		var exp_s := float(_force_token_expire.get(tkey, 0.0))
		if holder_id != my_id and exp_s > now_s and is_instance_id_valid(holder_id):
			var holder := instance_from_id(holder_id)
			if holder != null and is_instance_valid(holder) and not _is_dead(holder as Node):
				return false
	_force_tokens[tkey] = my_id
	_force_token_expire[tkey] = now_s + duration
	return true


func _release_force_token() -> void:
	if jedi == null:
		return
	var my_id := jedi.get_instance_id()
	for k in _force_tokens.keys():
		if int(_force_tokens[k]) == my_id:
			_force_tokens.erase(k)
			_force_token_expire.erase(k)


# -----------------------------------------------------------------------------
# Telekinesis, Cover-Ripping, Explosive Chains & Overhead Drop Traps
# -----------------------------------------------------------------------------

## Picks either a throwable PhysicsProp (object telekinesis / cover-rip / explosive cell) or an enemy to Force-Lift.
func _pick_force_lift_or_prop_target(prop_bias: float) -> Node3D:
	if _lift_cd > 0.0:
		return null
	var force_sys: Variant = jedi.get("force")
	if not is_instance_valid(force_sys) or not (force_sys is Object):
		return null
	if _get_float(force_sys as Object, &"force_energy") < FORCE_LIFT_MIN_ENERGY:
		return null
	if force_sys.has_method("is_grabbing") and bool(force_sys.call("is_grabbing")):
		return null
	if force_sys.has_method("is_holding") and bool(force_sys.call("is_holding")):
		return null
	var trooper_cand := _pick_force_lift_target()
	var prop_info := _pick_prop_throw_candidate()
	var prop_raw: Variant = prop_info.get("prop", null)
	var prop_cand: Node3D = prop_raw as Node3D if is_instance_valid(prop_raw) else null
	if prop_cand != null:
		if trooper_cand == null:
			return prop_cand
		# High-value explosive chain cluster OR active barricade cover-rip ALWAYS beats generic lift!
		var is_expl := bool(prop_info.get("is_explosive", false))
		var is_rip := bool(prop_info.get("is_cover_rip", false))
		if is_expl or is_rip:
			if _rng.randf() < clampf(prop_bias + 0.35, 0.55, 0.96):
				return prop_cand
		# Prefer throwing a nearby prop into entrenched / clustered enemies weighted by blade personality (Green Consular loves props!).
		var prefer_prop := _rng.randf() < (prop_bias * 0.65)
		if prefer_prop:
			return prop_cand
	return trooper_cand


## Backward-compatible wrapper returning the highest-priority throwable PhysicsProp.
func _pick_prop_throw_target() -> Node3D:
	var info := _pick_prop_throw_candidate()
	var p_raw: Variant = info.get("prop", null)
	return p_raw as Node3D if is_instance_valid(p_raw) else null


## Scores nearby throwable PhysicsProps: awards 2.4x priority to explosive_power_cell when >= 2 enemies
## cluster within 6.2 m, and aggressively rips clone_field_barricade props shielding dug-in troopers!
func _pick_prop_throw_candidate() -> Dictionary:
	var enemies := _get_enemies()
	if enemies.is_empty():
		return {}
	var my_pos := jedi.global_position
	# Map every active cover prop shielding an entrenched trooper (cover_system.cover_collider + proximity fallback).
	var active_cover_victims: Dictionary = {} # prop_instance_id -> Node3D (covered trooper)
	for t in enemies:
		var in_cov := t.has_method("is_in_cover") and bool(t.call("is_in_cover"))
		if not in_cov:
			continue
		var cs: Variant = t.get("cover_system")
		if is_instance_valid(cs):
			var col: Variant = cs.get("cover_collider")
			if is_instance_valid(col) and col is Node3D and (col as Node3D).is_in_group("physics_prop"):
				active_cover_victims[(col as Node3D).get_instance_id()] = t

	# Cache live explosive props for chain-reaction scoring.
	var explosive_positions: Array[Vector3] = []
	for raw_en: Variant in get_tree().get_nodes_in_group("explosive_power_cell"):
		if not is_instance_valid(raw_en):
			continue
		var ep := raw_en as Node3D
		if ep != null and not _get_bool(ep, &"is_exploded") and not _get_bool(ep, &"is_shattered"):
			explosive_positions.append(ep.global_position)

	var best_prop: Node3D = null
	var best_priority := -INF
	var best_is_expl := false
	var best_is_rip := false
	var best_rip_victim: Node3D = null
	var r_blast2 := EXPLOSIVE_CHAIN_RADIUS * EXPLOSIVE_CHAIN_RADIUS

	for raw_n: Variant in get_tree().get_nodes_in_group("physics_prop"):
		if not is_instance_valid(raw_n):
			continue
		var p := raw_n as Node3D
		if p == null or not p.is_inside_tree():
			continue
		if not _get_bool(p, &"is_force_throwable"):
			continue
		if _get_bool(p, &"is_force_grabbed"):
			continue
		if _get_bool(p, &"is_shattered") or _get_bool(p, &"is_exploded"):
			continue
		if _get_float(p, &"mass", 0.0) > PROP_THROW_MAX_MASS:
			continue
		var d := my_pos.distance_to(p.global_position)
		if d < PROP_THROW_MIN_RANGE or d > PROP_THROW_MAX_RANGE:
			continue
		if not _has_force_los(p) and not _has_los(p):
			continue

		var pid := _get_str(p, &"prop_id")
		var is_explosive := _get_bool(p, &"is_explosive") or p.is_in_group("explosive_power_cell") or pid == "explosive_power_cell"
		var is_barricade := (pid == "clone_field_barricade") or p.is_in_group("clone_field_barricade")
		var rv_raw: Variant = active_cover_victims.get(p.get_instance_id(), null)
		var rip_victim: Node3D = rv_raw as Node3D if is_instance_valid(rv_raw) else null
		if rip_victim == null and is_barricade:
			# Proximity fallback in case a trooper crouched behind a clone_field_barricade without collider ref.
			for t in enemies:
				if t.has_method("is_in_cover") and bool(t.call("is_in_cover")) and p.global_position.distance_squared_to(t.global_position) <= 2.3 * 2.3:
					rip_victim = t
					break
		var is_cover_rip := rip_victim != null

		# Ensure there is a viable living enemy within throw distance of the prop (or the cover victim itself).
		var best_t_dist := INF
		var has_covered_t := is_cover_rip
		var max_cluster_in_blast := 0
		var has_chain_cell := false
		for t in enemies:
			var td := p.global_position.distance_to(t.global_position)
			var min_td := 0.4 if (t == rip_victim) else 2.2
			if td <= PROP_THROW_TARGET_RANGE and td >= min_td:
				if td < best_t_dist:
					best_t_dist = td
				if t.has_method("is_in_cover") and bool(t.call("is_in_cover")):
					has_covered_t = true
				if is_explosive:
					var cluster_n := 1
					for other in enemies:
						if other != t and other.global_position.distance_squared_to(t.global_position) <= r_blast2:
							cluster_n += 1
					if cluster_n > max_cluster_in_blast:
						max_cluster_in_blast = cluster_n
					if not has_chain_cell:
						for epos in explosive_positions:
							if epos.distance_squared_to(p.global_position) > 0.5 and epos.distance_squared_to(t.global_position) <= r_blast2:
								has_chain_cell = true
								break
		if best_t_dist == INF:
			continue

		# Higher priority is better so 2.4x explosive cluster weight is mathematically exact.
		var priority := maxf(2.0, 28.0 - d * 0.95 - best_t_dist * 0.40 + (6.0 if has_covered_t else 0.0))
		if is_explosive:
			if max_cluster_in_blast >= 2:
				priority *= EXPLOSIVE_CLUSTER_PRIORITY_MULT # Exact 2.4x priority for explosive cells into >= 2 clustered enemies!
			else:
				priority *= 1.45
			if has_chain_cell:
				priority *= 1.30
		if is_cover_rip:
			priority += 24.0
			if is_barricade:
				priority *= 1.60 # Actively rip clone_field_barricade shielding dug-in troopers!
		if priority > best_priority:
			best_priority = priority
			best_prop = p
			best_is_expl = is_explosive
			best_is_rip = is_cover_rip
			best_rip_victim = rip_victim
	if best_prop == null:
		return {}
	return {
		"prop": best_prop,
		"is_explosive": best_is_expl,
		"is_cover_rip": best_is_rip,
		"rip_victim": best_rip_victim,
	}


## Consular / Sentinel (or any Jedi on big cluster) snaps overhead Temple chandeliers / Venator crane loads onto enemies!
func _try_drop_overhead_hazard(cd_scale: float) -> bool:
	if _pull_cd > 0.0 or not _has_force_energy(15.0):
		return false
	var my_pos := jedi.global_position
	var enemies := _get_enemies()
	if enemies.size() < 2:
		return false
	var seen := {}
	for group_name in ["temple_chandelier", "force_pull_hazard"]:
		for raw_n: Variant in get_tree().get_nodes_in_group(group_name):
			if not is_instance_valid(raw_n):
				continue
			var hz := raw_n as Node3D
			if hz == null or seen.has(hz.get_instance_id()):
				continue
			seen[hz.get_instance_id()] = true
			if hz.has_method("is_hanging") and not bool(hz.call("is_hanging")):
				continue
			var d := my_pos.distance_to(hz.global_position)
			if d < 2.5 or d > 21.0:
				continue
			# Count enemies standing underneath the hanging hazard's 5.6 m crash zone.
			var under_n := 0
			for e in enemies:
				if _flat_dist(e.global_position, hz.global_position) <= 5.6 and e.global_position.y < hz.global_position.y - 1.8:
					under_n += 1
			var min_under := 2 if (personality == Personality.CONSULAR or personality == Personality.SENTINEL) else 3
			if under_n >= min_under and _has_force_los(hz):
				var aim := (hz.global_position - (my_pos + Vector3.UP * 1.3)).normalized()
				_face(hz.global_position, false)
				_set_aim_dir(aim)
				if _argc("ai_force_pull") >= 1:
					jedi.call("ai_force_pull", aim)
				elif jedi.has_method("ai_force_pull"):
					jedi.call("ai_force_pull")
				_pull_cd = PULL_COOLDOWN * cd_scale
				return true
	return false


## Finds a nearby elevated gallery / balcony perch to break crossfire and set up an Aerial Force Slam.
func _pick_high_ground_perch() -> Dictionary:
	if level == null or not level.has_method("get_high_ground_perches"):
		return {}
	var perches: Array = level.call("get_high_ground_perches")
	if perches.is_empty():
		return {}
	var my_pos := jedi.global_position
	var enemies := _get_enemies()
	var best: Dictionary = {}
	var best_score := INF
	for raw in perches:
		if not (raw is Dictionary):
			continue
		var p: Dictionary = raw
		var ppos: Vector3 = p.get("pos", Vector3.ZERO) as Vector3
		if _is_in_laat_zone(ppos):
			continue
		var dy := ppos.y - my_pos.y
		var flat_d := _flat_dist(my_pos, ppos)
		if dy < 1.1 or dy > 5.8 or flat_d > 16.0:
			continue
		var occupied := false
		for t in enemies:
			if t.global_position.distance_squared_to(ppos) < 9.0:
				occupied = true
				break
		if occupied:
			continue
		var score := flat_d + absf(dy - 3.8) * 0.8
		if score < best_score:
			best_score = score
			best = p
	return best


## Partner Synergy: finds a wounded (< 45% HP) friendly ally Jedi surrounded by >= 2 enemies.
func _find_distressed_ally_jedi(my_hp_ratio: float) -> Node3D:
	if _rescue_cd > 0.0 or my_hp_ratio < RESCUE_ALLY_MIN_SELF_HP:
		return null
	var my_pos := jedi.global_position
	var enemies := _get_enemies()
	var best_ally: Node3D = null
	var best_d := RESCUE_ALLY_RANGE
	for raw_other: Variant in get_tree().get_nodes_in_group("jedi"):
		if not is_instance_valid(raw_other):
			continue
		var ally := raw_other as CharacterBase
		if ally == null or ally == jedi or ally.is_dead:
			continue
		if ally.team != jedi.team:
			continue
		var ally_hp := ally.health / maxf(ally.max_health, 1.0)
		if ally_hp >= RESCUE_ALLY_HP_RATIO:
			continue
		var d := my_pos.distance_to(ally.global_position)
		if d > best_d or _is_in_laat_zone(ally.global_position):
			continue
		var threat_count := 0
		for t in enemies:
			if t.global_position.distance_squared_to(ally.global_position) <= RESCUE_ALLY_THREAT_RADIUS * RESCUE_ALLY_THREAT_RADIUS:
				threat_count += 1
		if threat_count >= 2:
			best_d = d
			best_ally = ally
	return best_ally


func _pick_force_lift_target() -> Node3D:
	if _lift_cd > 0.0:
		return null
	var force_sys: Variant = jedi.get("force")
	if not is_instance_valid(force_sys) or not (force_sys is Object):
		return null
	if _get_float(force_sys as Object, &"force_energy") < FORCE_LIFT_MIN_ENERGY:
		return null
	if force_sys.has_method("is_grabbing") and bool(force_sys.call("is_grabbing")):
		return null
	if force_sys.has_method("is_holding") and bool(force_sys.call("is_holding")):
		return null

	var best: Node3D = null
	var best_score := INF
	var enemies := _get_enemies()
	for t in enemies:
		var d := _dist(t)
		if d < FORCE_LIFT_MIN_RANGE or d > FORCE_LIFT_MAX_RANGE:
			continue
		if _get_bool(t, &"is_force_grabbed") or _get_bool(t, &"is_force_held"):
			continue
		if t.has_method("is_thrown") and bool(t.call("is_thrown")):
			continue
		# World-only Layer 1 Force LOS at head/peek height (Y + 1.55) acquires troopers hunkered behind Layer-4 crates/barricades!
		if not _has_force_los(t):
			continue
		var score := absf(d - 9.0)
		# Strongly prioritize lifting troopers entrenched in cover straight out of cover!
		if t.has_method("is_in_cover") and bool(t.call("is_in_cover")):
			score -= 14.0
		if t == target:
			score -= 2.5
		if t.get("is_player_controlled") == true:
			score -= 1.5
		# Bonus if another enemy is nearby to bowl into.
		for other in enemies:
			if other != t and other.global_position.distance_squared_to(t.global_position) <= 14.0 * 14.0:
				score -= 2.0
				break
		if score < best_score:
			best_score = score
			best = t
	return best


## Routes Force Lift through pre-Force telegraph for human players / hostile Jedi, or grabs props & AI troopers immediately.
func _initiate_force_lift(lift_cand: Node3D, cd_scale: float = 1.0) -> bool:
	var is_prop := lift_cand.is_in_group("physics_prop")
	if not is_prop:
		if not _acquire_force_token(lift_cand, 2.6):
			return false
		if _needs_force_telegraph(lift_cand):
			_begin_force_telegraph("lift", lift_cand, cd_scale)
			return true
	return _start_force_lift(lift_cand, cd_scale)


func _start_force_lift(lift_cand: Node3D, cd_scale: float = 1.0) -> bool:
	var hold_t := _rng.randf_range(FORCE_LIFT_HOLD_MIN, FORCE_LIFT_HOLD_MAX)
	var lift_h := _rng.randf_range(FORCE_LIFT_HEIGHT_MIN, FORCE_LIFT_HEIGHT_MAX)
	var is_prop := lift_cand.is_in_group("physics_prop")
	_lift_is_explosive = false
	_lift_is_cover_rip = false
	_lift_cover_victim = null
	if is_prop:
		hold_t = _rng.randf_range(0.45, 0.85)
		lift_h = 2.0
		var pid := _get_str(lift_cand, &"prop_id")
		_lift_is_explosive = _get_bool(lift_cand, &"is_explosive") or lift_cand.is_in_group("explosive_power_cell") or pid == "explosive_power_cell"
		# Check if this prop was actively shielding a covered trooper so we slam their cover right back into them!
		for t in _get_enemies():
			if not (t.has_method("is_in_cover") and bool(t.call("is_in_cover"))):
				continue
			var cs: Variant = t.get("cover_system")
			var matched := false
			if cs != null and is_instance_valid(cs) and cs.get("cover_collider") == lift_cand:
				matched = true
			elif pid == "clone_field_barricade" and lift_cand.global_position.distance_squared_to(t.global_position) <= 2.3 * 2.3:
				matched = true
			if matched:
				_lift_is_cover_rip = true
				_lift_cover_victim = t
				break
	_lift_target = lift_cand
	_lift_early_throw = false
	_damaged_during_lift = false
	if not is_prop:
		target = lift_cand
	var aim := _aim_dir_to(lift_cand)
	_set_aim_dir(aim)
	_face(lift_cand.global_position, false)
	var argc := _argc("ai_force_grab")
	var grabbed: Variant = null
	if argc >= 4:
		grabbed = jedi.call("ai_force_grab", hold_t, true, lift_cand, lift_h)
	elif argc >= 3:
		grabbed = jedi.call("ai_force_grab", hold_t, true, lift_cand)
	elif jedi.has_method("ai_force_grab"):
		grabbed = jedi.call("ai_force_grab", hold_t, true)
	if grabbed == null:
		var force_sys: Variant = jedi.get("force")
		if force_sys == null or not (force_sys.has_method("is_grabbing") and bool(force_sys.call("is_grabbing"))):
			_lift_cd = 1.5
			_lift_target = null
			_release_force_token()
			return false
	if VfxManager != null and VfxManager.has_method("set_tk_highlight"):
		VfxManager.call("set_tk_highlight", lift_cand, "hold", 0.0)
	_lift_cd = _rng.randf_range(FORCE_LIFT_CD_MIN, FORCE_LIFT_CD_MAX) * cd_scale
	_set_state(State.FORCE_LIFT)
	return true


## Executes Force Pull and enters synchronized PULL_FOLLOWUP (waits for reel-in before combo branch!).
func _execute_force_pull(pull_target: Node3D, cd_scale: float) -> void:
	var aim := _aim_dir_to(pull_target)
	_face(pull_target.global_position, false)
	_set_aim_dir(aim)
	var pulled: Variant = null
	if _argc("ai_force_pull") >= 1:
		pulled = jedi.call("ai_force_pull", aim)
	elif jedi.has_method("ai_force_pull"):
		pulled = jedi.call("ai_force_pull")
	if is_instance_valid(pulled) and pulled is Node3D:
		target = pulled as Node3D
	else:
		target = pull_target
	_pull_branch = ""
	_pull_crush_t = 0.0
	_pull_align_t = 0.0
	_pull_smash_dir = Vector3.ZERO
	_pull_crush_audio_played = false
	_pull_executed_finish = false
	_pull_finish_wait = 0.0
	_pull_throw_aim = Vector3.ZERO
	_pull_cd = PULL_COOLDOWN * cd_scale
	_set_state(State.PULL_FOLLOWUP)


## Readable 0.34 s pre-Force telegraph stance before Force Pull / Lift on human players & hostile Jedi.
func _begin_force_telegraph(kind: String, cand: Node3D, cd_scale: float) -> void:
	_telegraph_kind = kind
	_telegraph_target = cand
	_telegraph_cd_scale = cd_scale
	_telegraph_evaded = false
	target = cand
	_set_block(false)
	var aim := _aim_dir_to(cand)
	_face(cand.global_position, false)
	_set_aim_dir(aim)
	# Strictly deep sub-bass anticipation cue (ZERO shrill frequencies, ZERO text popups!).
	var hand_pos := jedi.global_position + Vector3.UP * 1.25 + aim * 0.55
	_play_3d_sfx_with_fallback("force_tk_lock", "force_pull", hand_pos, -5.0, 0.04, 0.92, 0.66)
	if VfxManager != null and VfxManager.has_method("set_tk_highlight"):
		VfxManager.call("set_tk_highlight", cand, "lock", 0.0)
	elif VfxManager != null and VfxManager.has_method("spawn_force_ring"):
		VfxManager.call("spawn_force_ring", hand_pos, aim, 0.95)
	_set_state(State.FORCE_TELEGRAPH)


func _needs_force_telegraph(cand: Node3D) -> bool:
	if cand == null or not is_instance_valid(cand):
		return false
	return _get_bool(cand, &"is_player_controlled") or _is_jedi_actor(cand)


## Attempts a Fallen Order Dash Strike across 4.5..9.5 m with clear path.
func _try_start_dash_strike(t: Node3D, d: float, prof: Dictionary) -> bool:
	if _dash_strike_cd > 0.0 or _is_saber_thrown():
		return false
	if not _has_force_energy(14.0):
		return false
	if d < DASH_STRIKE_MIN_RANGE or d > DASH_STRIKE_MAX_RANGE:
		return false
	if not jedi.is_on_floor():
		return false
	if absf(t.global_position.y - jedi.global_position.y) > 1.6:
		return false
	if _is_in_laat_zone(t.global_position) or not _path_clear(jedi.global_position, t.global_position):
		return false
	var bias := float(prof["dash_strike_bias"])
	# Strong punish priority if target is overheated, retreating, or guard-broken!
	if _is_target_overheated(t) or _is_target_retreating(t) or _is_target_guard_broken(t):
		bias = minf(0.92, bias + 0.34)
	if _rng.randf() > bias:
		return false
	if not _acquire_melee_token(t):
		return false
	_dash_strike_cd = _rng.randf_range(DASH_STRIKE_CD_MIN, DASH_STRIKE_CD_MAX) * float(prof["dash_cd_scale"])
	_set_state(State.DASH_STRIKE)
	return true


## Attempts a Boomerang Saber Throw at 8.5..18.0 m against retreating targets or elevated snipers!
func _try_saber_throw(t: Node3D, d: float, cd_scale: float, prof: Dictionary) -> bool:
	if _saber_throw_cd > 0.0 or _is_saber_thrown():
		return false
	if d < SABER_THROW_MIN_RANGE or d > SABER_THROW_MAX_RANGE:
		return false
	if not _has_force_energy(SABER_THROW_MIN_ENERGY) or get_posture_ratio() < 0.38:
		return false
	if not _has_los(t) and not _has_force_los(t):
		return false
	var elevated := (t.global_position.y - jedi.global_position.y) >= 1.45 or absf(t.global_position.y - jedi.global_position.y) >= 2.0
	var retreating := _is_target_retreating(t)
	var exposed_sniper := elevated or retreating or (t.has_method("is_in_cover") and bool(t.call("is_in_cover")) and d >= 11.0)
	var chance := float(prof["saber_throw_bias"]) * (1.25 if exposed_sniper else 0.42)
	if _rng.randf() > clampf(chance, 0.08, 0.90):
		return false
	var aim_pos := t.global_position + Vector3.UP * 1.05
	var aim_dir := (aim_pos - (jedi.global_position + Vector3.UP * 1.32)).normalized()
	_set_block(false)
	_set_saber(true)
	_face(t.global_position, false)
	_set_aim_dir(aim_dir)
	var fired := false
	if jedi.has_method("ai_saber_throw"):
		fired = jedi.call("ai_saber_throw", t.global_position) == true
	elif jedi.has_method("start_saber_throw"):
		fired = jedi.call("start_saber_throw", aim_dir) == true
	if fired:
		_saber_throw_cd = _rng.randf_range(SABER_THROW_CD_MIN, SABER_THROW_CD_MAX) * cd_scale
	return fired


func _pick_hiding_spot() -> Dictionary:
	if level == null or not level.has_method("get_jedi_hiding_spots"):
		return {}
	var spots: Array = level.call("get_jedi_hiding_spots")
	if spots.is_empty():
		return {}
	var my_pos := jedi.global_position
	var enemies := _get_enemies()
	var claimed_ids := {}
	for other_j in get_tree().get_nodes_in_group("jedi"):
		if other_j == jedi or not is_instance_valid(other_j):
			continue
		if str(other_j.get("team")) != jedi.team:
			continue
		var other_ai := other_j.get_node_or_null("JediAI") as JediAI
		if other_ai != null and not other_ai._hide_spot.is_empty():
			claimed_ids[str(other_ai._hide_spot.get("id", ""))] = true

	var best_spot: Dictionary = {}
	var best_score := INF
	for raw in spots:
		if not (raw is Dictionary):
			continue
		var spot: Dictionary = raw
		var sid := str(spot.get("id", ""))
		var zone := str(spot.get("zone", ""))
		var spos: Vector3 = spot.get("pos", Vector3.ZERO) as Vector3
		var score := my_pos.distance_to(spos)
		match personality:
			Personality.ARCHIVIST_STALKER, Personality.CONSULAR:
				if zone == "archives":
					score -= 60.0
					if absf(spos.y - my_pos.y) < 1.5:
						score -= 10.0
			Personality.SHADOW_LURKER:
				if zone == "black_vault":
					score -= 65.0
				elif zone == "map_room" or zone == "west_sanctum":
					score -= 42.0
			_:
				if zone == "archives" or zone == "map_room" or zone == "west_sanctum":
					score -= 8.0
		if not _last_hide_spot_id.is_empty() and sid == _last_hide_spot_id:
			score += 85.0 # Never reuse the exact same hiding spot back-to-back!
		if claimed_ids.has(sid):
			score += 50.0
		# Avoid sanctuaries where an enemy is already standing right inside.
		for t in enemies:
			if t.global_position.distance_squared_to(spos) < 10.0 * 10.0:
				score += 45.0
		if score < best_score:
			best_score = score
			best_spot = spot
	return best_spot


## Retracting the blade in dark corridors makes the Jedi nearly invisible to troopers (9 m detection).
func _set_saber(lit: bool) -> void:
	var saber: Variant = jedi.get("lightsaber")
	if saber == null or not is_instance_valid(saber):
		return
	var cur: Variant = saber.get("is_ignited")
	if cur != null and bool(cur) == lit:
		return
	if lit and saber.has_method("ignite"):
		saber.call("ignite")
	elif not lit and saber.has_method("retract"):
		saber.call("retract")


func _choose_target() -> Node3D:
	var best: Node3D = null
	var best_score := INF
	for t in _get_enemies():
		if _is_in_laat_zone(t.global_position):
			continue
		var d := _dist(t)
		if d > SENSE_RANGE:
			continue
		var score := d
		if t == target:
			score -= 2.5
		if _is_isolated(t):
			var is_stealth_hunter := (personality == Personality.SHADOW_LURKER or personality == Personality.ARCHIVIST_STALKER or _archives_stealth_affinity)
			score -= 6.0 if is_stealth_hunter else 2.0
		var hp: Variant = t.get("health")
		if hp != null and float(hp) < 50.0:
			score -= 1.5
		if _is_target_guard_broken(t):
			score -= 4.5
		if _is_jedi_actor(t) and (personality == Personality.GUARDIAN or personality == Personality.SENTINEL):
			score -= 3.2
		if t.get("is_player_controlled") == true:
			score -= 1.0
		# Strong anti-dogpile separation: respect active melee engagement tokens held by friendly Jedi!
		if _has_other_melee_holder(t) and not _holds_melee_token(t):
			score += 9.5
		for other_j in get_tree().get_nodes_in_group("jedi"):
			if other_j == jedi or not is_instance_valid(other_j):
				continue
			if str(other_j.get("team")) != jedi.team:
				continue
			var other_ai := other_j.get_node_or_null("JediAI") as JediAI
			if other_ai != null and other_ai.target == t:
				score += 3.5
		if score < best_score:
			best_score = score
			best = t
	return best


func _update_cluster() -> void:
	_cluster_count = 0
	var sum := Vector3.ZERO
	var my_pos := jedi.global_position
	for t in _get_enemies():
		if t.global_position.distance_to(my_pos) <= PUSH_CLUSTER_RADIUS:
			_cluster_count += 1
			sum += t.global_position
	if _cluster_count > 0:
		_cluster_center = sum / float(_cluster_count)


func _is_isolated(t: Node3D) -> bool:
	for o in _get_enemies():
		if o != t and o.global_position.distance_to(t.global_position) < PULL_ISOLATION_RADIUS:
			return false
	return true


func _pick_retreat_point() -> Vector3:
	var my_pos := jedi.global_position
	var away := Vector3.ZERO
	for t in _get_enemies():
		var off := my_pos - t.global_position
		off.y = 0.0
		var d := off.length()
		if d > 0.01 and d < 25.0:
			away += off / d * (1.0 - d / 25.0)
	away = away.normalized() if away.length_squared() > 0.0001 else -jedi.get_facing_direction()
	var best := my_pos + away * 10.0
	var best_score := -INF
	for i in 12:
		var ang := TAU * float(i) / 12.0
		var dir := Vector3(cos(ang), 0.0, sin(ang))
		for dist in [8.0, 13.0, 18.0]:
			var p: Vector3 = my_pos + dir * float(dist)
			if _is_in_laat_zone(p):
				continue
			var score := dir.dot(away) * 4.0
			if level != null and level.has_method("is_position_in_dark_zone") and bool(level.call("is_position_in_dark_zone", p + Vector3.UP)):
				score += 10.0
			if not _path_clear(my_pos, p):
				score -= 6.0
			if score > best_score:
				best_score = score
				best = p
	if _nav_ready():
		best = NavigationServer3D.map_get_closest_point(agent.get_navigation_map(), best)
	return best


# -----------------------------------------------------------------------------
# Acting
# -----------------------------------------------------------------------------

func _act(delta: float) -> void:
	match state:
		State.HUNT:
			_act_hunt(delta)
		State.MELEE:
			_act_melee(delta)
		State.PUSH_CHARGE:
			_act_push(delta)
		State.PULL_FOLLOWUP:
			_act_pull_followup(delta)
		State.FORCE_LIFT:
			_act_force_lift(delta)
		State.HIGH_GROUND:
			_act_high_ground(delta)
		State.RESCUE_ALLY:
			_act_rescue_ally(delta)
		State.HIDE_AMBUSH:
			_act_hide_ambush(delta)
		State.RETREAT:
			_move_to(_retreat_goal, true)
			if _in_dark(jedi.global_position):
				_set_saber(false)
		State.FLANK:
			_act_flank(delta)
		State.DASH_STRIKE:
			_act_dash_strike(delta)
		State.FORCE_TELEGRAPH:
			_act_force_telegraph(delta)


func _act_hunt(delta: float) -> void:
	if target == null or not is_instance_valid(target) or _is_in_laat_zone(target.global_position):
		return
	# Opportunistic Aerial Force Slam if diving off stairs/balconies onto an enemy cluster!
	if _try_opportunistic_aerial_slam():
		return
	var d := _dist(target)
	# Multi-Jedi engagement choreography: if another friendly Jedi already holds close-melee pressure on target,
	# orbit cleanly at 4.5..7.0 m in defensive duelist stance instead of dogpiling!
	if d <= SUPPORT_ORBIT_MAX + 1.5 and _has_other_melee_holder(target) and not _holds_melee_token(target):
		if not _acquire_melee_token(target):
			_act_support_orbit(delta, d)
			return
	_try_force_jump_to(target)
	var goal := target.global_position
	# Zig-zag approach while bolts are flying.
	if d > 6.0 and _recent_threats > 1.0:
		var to_t := _flat(goal - jedi.global_position)
		var zig := goal + Vector3.UP.cross(to_t).normalized() * sin(_time * 2.4) * 3.0
		if not _is_in_laat_zone(zig):
			goal = zig
	# Composed, cautious Jedi stalking by default; sprint when charging across open fire in HECTIC_ASSAULT.
	var phase := BattleDirectorScript.get_phase()
	if d > 9.5 and _recent_threats < 0.8:
		_move_to_scaled(goal, false, 0.48)
	elif d > 14.0 and _recent_threats >= 1.8 and phase == BattleDirectorScript.Phase.HECTIC_ASSAULT:
		_move_to_scaled(goal, true, 0.92)
	else:
		_move_to_scaled(goal, false, 0.72)


## Secondary Jedi support orbit at 4.5..7.0 m when another friendly Jedi holds primary melee engagement.
func _act_support_orbit(_delta: float, d: float) -> void:
	_face(target.global_position, true)
	var to_t := _flat(target.global_position - jedi.global_position)
	if to_t == Vector3.ZERO:
		return
	var side := Vector3.UP.cross(to_t).normalized() * _flank_side
	var radial := Vector3.ZERO
	if d < SUPPORT_ORBIT_MIN:
		radial = -to_t * 0.72
	elif d > SUPPORT_ORBIT_MAX:
		radial = to_t * 0.55
	var wish := (side * 0.85 + radial).normalized()
	_move_dir(_avoid_obstacles(wish), false, 0.46)
	if get_posture_ratio() > 0.42 and _recent_threats > 0.35 and _block_cd <= 0.0 and not _is_saber_thrown():
		_block_until = maxf(_block_until, _time + 0.18)
		_set_block(true)


func _act_melee(delta: float) -> void:
	if target == null or not is_instance_valid(target) or _is_dead(target):
		_release_melee_token()
		_set_state(State.HUNT)
		return
	var d := _dist(target)
	if d > MELEE_EXIT_RANGE:
		_set_state(State.HUNT)
		return
	if not _holds_melee_token(target) and not _acquire_melee_token(target):
		_set_state(State.HUNT)
		return
	_face(target.global_position, false)

	# If boomerang saber is currently mid-flight, circle defensively at mid-range until it returns!
	if _is_saber_thrown():
		_act_melee_footsies(delta, d, false)
		return

	# Never interrupt our own active attack / unblockable windup / Force stab / Force slam with footsies guard!
	var ctrl_state := _get_jedi_ctrl_state()
	if ctrl_state != "" and ctrl_state != "LOCOMOTION":
		return

	# Active Fallen Order Duel Footsies during recovery/combo pause (replaces frozen mannequin wait!).
	if _combo_t > 0.0 or (_holding_block and _time < _block_until - 0.08):
		_act_melee_footsies(delta, d, true)
		return

	# Ready to launch next strike: drop footsies guard and close slightly if at edge of reach.
	_set_block(false)
	if d > MELEE_RANGE * 0.86:
		_move_dir(_flat(target.global_position - jedi.global_position), false, 0.56)

	var prof := get_personality_profile()
	var heavy_ch := float(prof["heavy_chance"])
	var heavy_cd_s := float(prof["heavy_cd_scale"])
	var combo_pause := float(prof["combo_pause"])

	# Immediate Punish Window: enemy is guard-broken or just whiffed / got parried!
	var target_gb := _is_target_guard_broken(target)
	var is_counter := (target == _counter_punish_target and _time <= _counter_punish_until)
	if target_gb or is_counter:
		_counter_punish_target = null
		if _unblockable_cd <= 0.0 and _rng.randf() < (0.62 if target_gb else 0.40):
			_execute_unblockable_strike(prof, heavy_cd_s)
			return
		if _heavy_cd <= 0.0:
			_cmd("ai_heavy_attack", [])
			_heavy_cd = HEAVY_COOLDOWN * heavy_cd_s
			_combo_t = 0.84
			return

	# Crimson-Glint Unblockable Heavy Strike — especially against blocking Jedi or dug-in targets!
	var target_blocking := _get_bool(target, &"is_defending")
	var target_dug_in := target.has_method("is_in_cover") and bool(target.call("is_in_cover"))
	if _unblockable_cd <= 0.0 and (_combo_count == 0 or target_blocking):
		var unb_ch := float(prof["unblockable_chance"])
		if target_blocking or target_dug_in:
			unb_ch = minf(0.76, unb_ch + 0.30)
		if _rng.randf() < unb_ch:
			_execute_unblockable_strike(prof, heavy_cd_s)
			return

	# Standard Heavy Cleave opener.
	if _combo_count == 0 and _heavy_cd <= 0.0 and _rng.randf() < heavy_ch:
		_cmd("ai_heavy_attack", [])
		_heavy_cd = HEAVY_COOLDOWN * heavy_cd_s
		_combo_t = 0.82
		return

	# 3-hit light saber chain.
	_cmd("ai_light_attack", [])
	_combo_count += 1
	if _combo_count >= 3:
		_combo_count = 0
		_combo_t = combo_pause + _rng.randf_range(0.0, 0.22)
		_pending_post_chain_step = (_rng.randf() < 0.36)
	else:
		_combo_t = LIGHT_GAP + _rng.randf_range(0.0, 0.06)


## Active Duel Footsies: smooth lateral circling at 1.9..2.6 m, posture-safe guard, occasional post-chain step.
func _act_melee_footsies(_delta: float, d: float, allow_guard: bool) -> void:
	# Crisp backstep disengage after completing a 3-hit chain so duels breathe cinematically!
	if _pending_post_chain_step and _combo_t > 0.25 and _dodge_cd <= 0.0 and d < 2.35:
		_pending_post_chain_step = false
		var away := _flat(jedi.global_position - target.global_position)
		var side_step := Vector3.UP.cross(-away).normalized() * _flank_side
		_set_block(false)
		_cmd("ai_dodge", [_pick_clear_evade_dir((away * 0.78 + side_step * 0.55).normalized())])
		_dodge_cd = 1.25
		return
	var to_t := _flat(target.global_position - jedi.global_position)
	if to_t == Vector3.ZERO:
		return
	var side := Vector3.UP.cross(to_t).normalized() * _flank_side
	var radial := Vector3.ZERO
	if d < FOOTSIES_MIN_DIST:
		radial = -to_t * 0.62
	elif d > FOOTSIES_MAX_DIST:
		radial = to_t * 0.58
	var wish := (side * 0.86 + radial).normalized()
	var safe_dir := _avoid_obstacles(wish)
	# If boxed into a wall laterally, flip circling direction cleanly.
	if safe_dir.dot(side) < -0.25:
		_flank_side = -_flank_side
	_move_dir(safe_dir, false, 0.42)
	var posture_ratio := get_posture_ratio()
	if allow_guard and posture_ratio > POSTURE_GUARD_FOOTSIES_RATIO and _block_cd <= 0.0 and _combo_t > 0.14:
		var enemy_facing_us := _get_actor_forward(target).dot(-to_t) > 0.30
		if enemy_facing_us or _is_jedi_actor(target) or _recent_threats > 0.4:
			_block_until = maxf(_block_until, _time + 0.16)
			_set_block(true)
	elif posture_ratio <= POSTURE_GUARD_FOOTSIES_RATIO:
		_set_block(false)


## Fires Crimson-Glint Unblockable Heavy Strike defensively (Wave-B ai_unblockable_attack -> fallback heavy + diegetic cue).
func _execute_unblockable_strike(prof: Dictionary, heavy_cd_s: float) -> void:
	_set_block(false)
	if jedi.has_method("ai_unblockable_attack"):
		_cmd("ai_unblockable_attack", [])
	else:
		# Graceful pre-Wave-B fallback: diegetic 3D crimson glint + deep sub-bass surge (ZERO HUD text!) + heavy cleave.
		var emitter_pos := jedi.global_position + Vector3.UP * 1.28 + jedi.get_facing_direction() * 0.48
		if VfxManager != null and VfxManager.has_method("apply_unblockable_telegraph"):
			VfxManager.call("apply_unblockable_telegraph", jedi, 0.62, emitter_pos)
		elif VfxManager != null and VfxManager.has_method("spawn_impact_flash"):
			VfxManager.call("spawn_impact_flash", emitter_pos, Color(1.0, 0.10, 0.08), 6.2, 4.5, 0.34)
		_play_3d_sfx_with_fallback("saber_unblockable_warn", "force_push_charge", emitter_pos, -2.5, 0.04, 0.94, 0.62)
		_cmd("ai_heavy_attack", [])
	_unblockable_cd = _rng.randf_range(UNBLOCKABLE_CD_MIN, UNBLOCKABLE_CD_MAX) * float(prof["unblockable_cd_scale"])
	_heavy_cd = maxf(_heavy_cd, HEAVY_COOLDOWN * heavy_cd_s)
	_combo_count = 0
	_combo_t = 1.18


func _act_dash_strike(_delta: float) -> void:
	if target == null or not is_instance_valid(target) or _is_dead(target):
		_set_state(State.HUNT)
		return
	var d := _dist(target)
	_face(target.global_position, false)
	if not _dash_strike_fired:
		_dash_strike_fired = true
		_set_aim_dir(_aim_dir_to(target))
		if jedi.has_method("ai_dash_strike"):
			_dash_uses_native = true
			if jedi.call("ai_dash_strike", target.global_position) != true:
				_set_state(State.HUNT)
				return
		else:
			_dash_uses_native = false
			_play_3d_sfx_with_fallback("force_whip_throw", "force_push_charge", jedi.global_position + Vector3.UP * 1.1, -4.0, 0.05, 0.88, 0.64)
		return
	if _dash_uses_native:
		var ctrl_s := _get_jedi_ctrl_state()
		if _state_t >= DASH_STRIKE_DURATION or (_state_t >= 0.40 and ctrl_s == "LOCOMOTION"):
			_set_state(State.MELEE if d <= MELEE_EXIT_RANGE else State.HUNT)
		return
	# Graceful pre-Wave-B fallback: 0.24 s readable coil -> explosive sprint lunge -> Sprint-Slash!
	if _state_t < 0.24:
		return
	var to_t := _flat(target.global_position - jedi.global_position)
	if not _dash_slash_sent:
		if not _dash_lunge_dodged and d > 4.2 and _dodge_cd <= 0.0:
			_dash_lunge_dodged = true
			_cmd("ai_dodge", [to_t])
			_dodge_cd = 1.1
		_move_dir(to_t, true, 1.0)
		if d <= 2.55:
			_dash_slash_sent = true
			_cmd("ai_light_attack", [])
			_combo_t = 0.56
			_set_state(State.MELEE)
			return
	if _state_t >= DASH_STRIKE_DURATION:
		_set_state(State.MELEE if d <= MELEE_EXIT_RANGE else State.HUNT)


func _act_force_telegraph(_delta: float) -> void:
	if _telegraph_target == null or not is_instance_valid(_telegraph_target) or _is_dead(_telegraph_target):
		_clear_tk_highlight_safe(_telegraph_target)
		_telegraph_target = null
		_release_force_token()
		_set_state(State.HUNT)
		return
	var d := _dist(_telegraph_target)
	if d > FORCE_LIFT_MAX_RANGE + 3.0:
		_clear_tk_highlight_safe(_telegraph_target)
		_telegraph_target = null
		_release_force_token()
		_set_state(State.HUNT)
		return
	_face(_telegraph_target.global_position, false)
	_set_aim_dir(_aim_dir_to(_telegraph_target))
	# Fair counterplay: rolling, dodging, or active i-frames during the final 0.20 s cleanly evade the Force grab/pull!
	if _state_t >= FORCE_TELEGRAPH_TIME - FORCE_TELEGRAPH_EVADE_WINDOW:
		if _is_target_evading(_telegraph_target):
			_telegraph_evaded = true
	if _state_t < FORCE_TELEGRAPH_TIME:
		return
	var cand := _telegraph_target
	var kind := _telegraph_kind
	var cd_scale := _telegraph_cd_scale
	_telegraph_target = null
	if _telegraph_evaded or not _has_force_los(cand):
		# Clean whiff! Target read the 0.34 s anticipation stance and dodged or broke hard-world LOS.
		_clear_tk_highlight_safe(cand)
		_play_3d_sfx_with_fallback("force_tk_lock", "force_pull", jedi.global_position + Vector3.UP * 1.2, -9.0, 0.05, 0.62, 0.58)
		if kind == "lift":
			_lift_cd = maxf(_lift_cd, 3.5)
		else:
			_pull_cd = maxf(_pull_cd, 3.5)
		_release_force_token()
		_set_state(State.HUNT)
		return
	if kind == "lift":
		if not _start_force_lift(cand, cd_scale):
			_clear_tk_highlight_safe(cand)
			_release_force_token()
			_set_state(State.HUNT)
	else:
		_clear_tk_highlight_safe(cand)
		_execute_force_pull(cand, cd_scale)


func _act_push(_delta: float) -> void:
	var aim := _push_dir
	if _cluster_count > 0:
		aim = ((_cluster_center + Vector3.UP * 1.0) - (jedi.global_position + Vector3.UP * 1.2)).normalized()
	_face(jedi.global_position + _push_dir)
	_set_aim_dir(aim)
	var cd_scale := float(BattleDirectorScript.get_phase_params().get("force_cd_scale", 1.0)) * float(get_personality_profile()["force_cd_scale"])
	if jedi.has_method("ai_force_push_charged"):
		if not _push_released:
			_push_released = true
			jedi.call("ai_force_push_charged", aim, PUSH_CHARGE_TIME)
			_push_cd = PUSH_COOLDOWN * cd_scale
		if _state_t >= PUSH_CHARGE_TIME + 0.45:
			_set_state(State.HUNT)
		return
	if _argc("ai_force_push") >= 2:
		if _state_t >= PUSH_CHARGE_TIME:
			jedi.call("ai_force_push", aim, 1.0)
			_push_cd = PUSH_COOLDOWN * cd_scale
			_set_state(State.HUNT)
		return
	# JediController variant: ai_force_push(charge_time) charges internally, then releases.
	if not _push_released:
		_push_released = true
		_cmd("ai_force_push", [PUSH_CHARGE_TIME])
		_push_cd = PUSH_COOLDOWN * cd_scale
	if _state_t >= PUSH_CHARGE_TIME + 0.45:
		_set_state(State.HUNT)


func _act_force_lift(delta: float) -> void:
	var force_sys: Variant = jedi.get("force")
	var still_grabbing: bool = force_sys != null and force_sys.has_method("is_grabbing") and bool(force_sys.call("is_grabbing"))
	if not still_grabbing:
		if _state_t > 0.25:
			_clear_tk_highlight_safe(_lift_target)
			_lift_target = null
			_release_force_token()
			_set_state(State.HUNT)
		return
	var grabbed_raw: Variant = force_sys.get("grabbed_target")
	var grabbed: Node3D = grabbed_raw as Node3D if is_instance_valid(grabbed_raw) else null
	if grabbed == null:
		_clear_tk_highlight_safe(_lift_target)
		_lift_target = null
		_release_force_token()
		_set_state(State.HUNT)
		return
	var throw_dir := _compute_lift_throw_dir(grabbed)
	_set_aim_dir(throw_dir)
	# Consulars briefly apply Force Crush pressure to grabbed troopers before flinging them!
	if not grabbed.is_in_group("physics_prop") and personality == Personality.CONSULAR and _state_t >= 0.35 and _state_t < 1.05:
		var prog := clampf((_state_t - 0.35) / 0.70, 0.0, 1.0)
		if grabbed.has_method("apply_force_crush_tick"):
			grabbed.call("apply_force_crush_tick", jedi, prog, delta)
		if VfxManager != null and VfxManager.has_method("set_tk_highlight"):
			VfxManager.call("set_tk_highlight", grabbed, "crush", prog)
	# Explosive power cells & ripped barricades get thrown briskly once clear of the ground for snappy Synapse tempo!
	if not _lift_early_throw and (_lift_is_explosive or _lift_is_cover_rip) and _state_t >= 0.52:
		_lift_early_throw = true
		_clear_tk_highlight_safe(grabbed)
		_play_3d_sfx_with_fallback("force_whip_throw", "force_push_release", grabbed.global_position, -2.5, 0.05, 1.0, 0.96)
		_cmd("ai_force_throw", [])
		return
	# Under heavy incoming blaster fire or hit during lift: early protective throw to resume saber defense.
	if not _lift_early_throw and _state_t >= 0.45 and (_recent_threats >= 2.0 or _damaged_during_lift):
		_lift_early_throw = true
		_clear_tk_highlight_safe(grabbed)
		_cmd("ai_force_throw", [])
		return
	if _state_t >= 2.6:
		_clear_tk_highlight_safe(grabbed)
		_cmd("ai_force_throw", [])
		_lift_target = null
		_release_force_token()
		_set_state(State.HUNT)


func _compute_lift_throw_dir(grabbed: Node3D) -> Vector3:
	var gpos := grabbed.global_position
	var enemies := _get_enemies()
	# 0) If this was a ripped cover barricade, slam it straight back into the newly exposed trooper!
	if _lift_is_cover_rip and _lift_cover_victim != null and is_instance_valid(_lift_cover_victim) and not _is_dead(_lift_cover_victim):
		var vd := gpos.distance_to(_lift_cover_victim.global_position)
		if vd >= 1.2 and vd <= 18.0:
			return ((_lift_cover_victim.global_position + Vector3.UP * 1.05) - gpos).normalized()
	# 1) If throwing an explosive power cell, target the densest enemy cluster within 6.2 m blast radius!
	if _lift_is_explosive:
		var best_expl_dir := Vector3.ZERO
		var best_expl_score := -INF
		var r2 := EXPLOSIVE_CHAIN_RADIUS * EXPLOSIVE_CHAIN_RADIUS
		for other in enemies:
			var d := gpos.distance_to(other.global_position)
			if d < 2.4 or d > 22.0:
				continue
			var hit_n := 1
			for neighbor in enemies:
				if neighbor != other and neighbor.global_position.distance_squared_to(other.global_position) <= r2:
					hit_n += 1
			var escore := float(hit_n) * 14.0 - d * 0.45
			if escore > best_expl_score:
				best_expl_score = escore
				best_expl_dir = ((other.global_position + Vector3.UP * 0.95) - gpos).normalized()
		if best_expl_dir.length_squared() > 0.001:
			return best_expl_dir
	# 2) Prefer hurling the lifted target directly into another enemy or cluster within 18 m.
	var best_cluster_dir := Vector3.ZERO
	var best_cluster_score := INF
	for other in enemies:
		if other == grabbed or not is_instance_valid(other):
			continue
		var d := gpos.distance_to(other.global_position)
		if d < 2.0 or d > 18.0:
			continue
		var score := d
		for neighbor in enemies:
			if neighbor != grabbed and neighbor != other and neighbor.global_position.distance_squared_to(other.global_position) <= 16.0:
				score -= 4.0
		if score < best_cluster_score:
			best_cluster_score = score
			best_cluster_dir = ((other.global_position + Vector3.UP * 1.1) - gpos).normalized()
	if best_cluster_dir.length_squared() > 0.001:
		return best_cluster_dir
	# 3) Otherwise hurl violently into the nearest solid wall or pillar!
	var space := jedi.get_world_3d().direct_space_state
	var excl: Array[RID] = [jedi.get_rid()]
	if grabbed is CollisionObject3D:
		excl.append((grabbed as CollisionObject3D).get_rid())
	var fwd := _flat(gpos - jedi.global_position)
	if fwd == Vector3.ZERO:
		fwd = jedi.get_facing_direction()
	var best_wall_dir := (fwd + Vector3.UP * 0.08).normalized()
	var best_wall_dist := INF
	var origin := gpos + Vector3.UP * 0.9
	for ang in [0.0, 45.0, -45.0, 90.0, -90.0, 135.0, -135.0]:
		var ray_dir := fwd.rotated(Vector3.UP, deg_to_rad(ang)).normalized()
		var hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(origin, origin + ray_dir * 12.0, LOS_MASK, excl))
		if hit.is_empty():
			continue
		var d := origin.distance_to(hit["position"] as Vector3)
		if d > 1.5 and d < best_wall_dist:
			best_wall_dist = d
			best_wall_dir = ((hit["position"] as Vector3) - origin).normalized()
	return best_wall_dir


func _act_high_ground(delta: float) -> void:
	if _perch_spot.is_empty():
		_set_state(State.HUNT)
		return
	var ppos: Vector3 = _perch_spot.get("pos", jedi.global_position) as Vector3
	var flat_d := _flat_dist(jedi.global_position, ppos)
	var dy := ppos.y - jedi.global_position.y
	if _pending_drop_heavy:
		if target != null and is_instance_valid(target) and not _is_dead(target):
			_face(target.global_position, false)
			_move_dir(_flat(target.global_position - jedi.global_position), true, 1.0)
			var drop_flat := _flat_dist(jedi.global_position, target.global_position)
			var drop_h := maxf(_slam_launch_y, jedi.global_position.y) - target.global_position.y
			# Aerial Force Slam while diving from high ground (height_diff >= 2.2 m) onto enemy cluster / target!
			if not jedi.is_on_floor() and _air_time >= 0.20 and jedi.velocity.y <= 1.5 and drop_flat <= 4.6 and drop_h >= FORCE_SLAM_MIN_HEIGHT_DIFF and _force_slam_cd <= 0.0:
				_trigger_aerial_force_slam(target)
				_pending_drop_heavy = false
				_perch_spot = {}
				_set_state(State.MELEE if _dist(target) <= MELEE_EXIT_RANGE else State.HUNT)
				return
			if _dist(target) <= 3.2 or jedi.is_on_floor():
				_cmd("ai_heavy_attack", [])
				_heavy_cd = HEAVY_COOLDOWN * float(get_personality_profile()["heavy_cd_scale"])
				_pending_drop_heavy = false
				_perch_spot = {}
				_set_state(State.MELEE if _dist(target) <= MELEE_EXIT_RANGE else State.HUNT)
				return
		elif jedi.is_on_floor():
			_pending_drop_heavy = false
			_perch_spot = {}
			_set_state(State.HUNT)
			return
		return
	if not _perch_arrived:
		if absf(dy) <= 1.25 and flat_d <= 2.4:
			_perch_arrived = true
			_perch_hold_t = 0.0
		else:
			if dy > 1.0 and flat_d <= 9.0 and _jump_cd <= 0.0 and jedi.is_on_floor():
				_force_jump(clampf((dy + 1.2) / 4.8, 0.55, 1.0))
			_move_to(ppos, true)
			if _state_t > 2.6:
				_perch_spot = {}
				_set_state(State.HUNT)
		return
	# Perched on high ground: look for an enemy cluster below for an Aerial Force Slam plunge!
	_perch_hold_t += delta
	var drop_target: Node3D = null
	var best_drop_score := -INF
	var enemies := _get_enemies()
	for t in enemies:
		var fd := _flat_dist(jedi.global_position, t.global_position)
		var hdiff := jedi.global_position.y - t.global_position.y
		if fd <= HIGH_GROUND_DROP_RANGE and hdiff >= 0.8:
			var cluster_n := 1
			for o in enemies:
				if o != t and o.global_position.distance_squared_to(t.global_position) <= 5.2 * 5.2:
					cluster_n += 1
			var dscore := float(cluster_n) * 8.0 + (4.0 if hdiff >= FORCE_SLAM_MIN_HEIGHT_DIFF else 0.0) - fd
			if dscore > best_drop_score:
				best_drop_score = dscore
				drop_target = t
	if drop_target != null and _perch_hold_t >= 0.45:
		target = drop_target
		_slam_launch_y = jedi.global_position.y
		_face(drop_target.global_position, false)
		_move_dir(_flat(drop_target.global_position - jedi.global_position), true, 1.0)
		if jedi.is_on_floor() and _jump_cd <= 0.0:
			_force_jump(0.38)
		_pending_drop_heavy = true
		return
	# While waiting on perch, punish distant snipers / retreating troopers with a Boomerang Saber Throw!
	if target != null and is_instance_valid(target):
		_face(target.global_position)
		if _perch_hold_t >= 0.40:
			var prof := get_personality_profile()
			var cd_scale := float(BattleDirectorScript.get_phase_params().get("force_cd_scale", 1.0)) * float(prof["force_cd_scale"])
			_try_saber_throw(target, _dist(target), cd_scale, prof)
	if _perch_hold_t >= HIGH_GROUND_HOLD_MAX:
		_perch_spot = {}
		_set_state(State.HUNT)


## Opportunistic Aerial Force Slam when jumping off balconies/ledges above an enemy cluster (>= 2.2 m drop).
func _try_opportunistic_aerial_slam() -> bool:
	if _force_slam_cd > 0.0 or jedi.is_on_floor() or _air_time < 0.22 or jedi.velocity.y > -0.4:
		return false
	var my_pos := jedi.global_position
	var enemies := _get_enemies()
	var best_t: Node3D = null
	var best_cluster := 0
	for t in enemies:
		var hdiff := my_pos.y - t.global_position.y
		if hdiff < FORCE_SLAM_MIN_HEIGHT_DIFF:
			continue
		if _flat_dist(my_pos, t.global_position) > 4.6:
			continue
		var c_n := 1
		for o in enemies:
			if o != t and o.global_position.distance_squared_to(t.global_position) <= 5.2 * 5.2:
				c_n += 1
		if c_n >= 2 and c_n > best_cluster:
			best_cluster = c_n
			best_t = t
	if best_t != null:
		_trigger_aerial_force_slam(best_t)
		return true
	return false


func _trigger_aerial_force_slam(slam_target: Node3D) -> void:
	_set_block(false)
	_set_saber(true)
	if slam_target != null and is_instance_valid(slam_target):
		_face(slam_target.global_position, false)
		_set_aim_dir(_aim_dir_to(slam_target))
	if jedi.has_method("ai_force_slam"):
		_cmd("ai_force_slam", [])
	elif jedi.has_method("_start_force_slam"):
		_cmd("_start_force_slam", [])
	else:
		_cmd("ai_heavy_attack", [])
	_force_slam_cd = FORCE_SLAM_COOLDOWN
	_combo_t = 0.60


func _act_rescue_ally(_delta: float) -> void:
	if _rescue_ally == null or not is_instance_valid(_rescue_ally) or _is_dead(_rescue_ally):
		_rescue_ally = null
		_set_state(State.HUNT)
		return
	var ally_pos := _rescue_ally.global_position
	var threat_sum := Vector3.ZERO
	var threat_n := 0
	var nearest_attacker: Node3D = null
	var nearest_d := INF
	for t in _get_enemies():
		if t.global_position.distance_squared_to(ally_pos) <= RESCUE_ALLY_THREAT_RADIUS * RESCUE_ALLY_THREAT_RADIUS:
			threat_sum += t.global_position
			threat_n += 1
			var d := _dist(t)
			if d < nearest_d:
				nearest_d = d
				nearest_attacker = t
	if threat_n == 0 or nearest_attacker == null:
		_rescue_ally = null
		_set_state(State.HUNT)
		return
	target = nearest_attacker
	var center := threat_sum / float(threat_n)
	var dist_to_cluster := jedi.global_position.distance_to(center)
	if dist_to_cluster <= 9.0 and _push_cd <= 2.5:
		# Unleash Force Push to blast attackers off the wounded partner Jedi!
		_push_dir = _flat(center - jedi.global_position)
		_push_released = false
		_rescue_ally = null
		_set_state(State.PUSH_CHARGE)
		return
	if nearest_d <= MELEE_RANGE:
		_rescue_ally = null
		_acquire_melee_token(nearest_attacker)
		_set_state(State.MELEE)
		return
	_move_to(center, true)


func _act_hide_ambush(_delta: float) -> void:
	# Keep blade extinguished in shadows until the explosive ambush moment.
	_set_saber(false)
	var intruder := _check_ambush_trigger()
	if intruder != null:
		_trigger_ambush(intruder)
		return
	if _hide_spot.is_empty():
		_hide_spot = _pick_hiding_spot()
		if _hide_spot.is_empty():
			_set_state(State.HUNT)
			return
	var spos: Vector3 = _hide_spot.get("pos", jedi.global_position) as Vector3
	var flat_d := _flat_dist(jedi.global_position, spos)
	var dy := absf(jedi.global_position.y - spos.y)
	if flat_d > 1.8 or dy > 1.5:
		_hide_arrived = false
		_move_to_scaled(spos, false, 0.42)
	else:
		_hide_arrived = true
		var ambush_dir: Vector3 = _hide_spot.get("ambush_dir", Vector3.FORWARD) as Vector3
		if ambush_dir.length_squared() > 0.001:
			_cmd("ai_face", [ambush_dir.normalized()])


func _check_ambush_trigger() -> Node3D:
	if _ambush_intruder != null and is_instance_valid(_ambush_intruder) and not _is_dead(_ambush_intruder):
		return _ambush_intruder
	if _flashlight_spotted_by != null and is_instance_valid(_flashlight_spotted_by) and not _is_dead(_flashlight_spotted_by):
		return _flashlight_spotted_by
	var my_pos := jedi.global_position
	var closest_intruder: Node3D = null
	var closest_d := INF
	for t in _get_enemies():
		var d := my_pos.distance_to(t.global_position)
		# Trigger if enemy / player enters ambush range (8.5 m with LOS, or 5.5 m hearing).
		if d <= STEALTH_AMBUSH_RANGE and (d <= 5.5 or _has_los(t)):
			if d < closest_d:
				closest_d = d
				closest_intruder = t
			continue
		# Also trigger if a trooper (including human player) sweeps a flashlight beam across us!
		if d < STEALTH_FLASHLIGHT_RANGE and t.get("flashlight_on") == true:
			var fpos: Vector3 = (t.call("get_flashlight_position") as Vector3) if t.has_method("get_flashlight_position") else (t.global_position + Vector3.UP * 1.4)
			var fdir: Vector3 = (t.call("get_flashlight_direction") as Vector3) if t.has_method("get_flashlight_direction") else (-t.global_transform.basis.z)
			var to_me := (my_pos + Vector3.UP * 1.1) - fpos
			if to_me.length_squared() > 0.001 and fdir.dot(to_me.normalized()) > STEALTH_FLASHLIGHT_DOT and _has_los(t):
				if d < closest_d:
					closest_d = d
					closest_intruder = t
	return closest_intruder


func _trigger_ambush(intruder: Node3D) -> void:
	_ambush_intruder = null
	_flashlight_spotted_by = null
	_hide_arrived = false
	if not _hide_spot.is_empty():
		_last_hide_spot_id = str(_hide_spot.get("id", ""))
	_hide_cd = HIDE_AMBUSH_COOLDOWN
	target = intruder
	# Snap-hiss lightsaber ignition + explosive Fallen Order ambush opener!
	_set_saber(true)
	BattleDirectorScript.report_event("ambush", jedi.global_position)
	var d := _dist(intruder)
	var prof := get_personality_profile()
	var cd_scale := float(BattleDirectorScript.get_phase_params().get("force_cd_scale", 1.0)) * float(prof["force_cd_scale"])
	_face(intruder.global_position, false)
	_set_aim_dir(_aim_dir_to(intruder))
	if d >= DASH_STRIKE_MIN_RANGE and d <= DASH_STRIKE_MAX_RANGE and _dash_strike_cd <= 0.0 and _has_force_energy(14.0) and jedi.is_on_floor() and _path_clear(jedi.global_position, intruder.global_position) and (personality == Personality.SHADOW_LURKER or personality == Personality.GUARDIAN):
		_acquire_melee_token(intruder)
		_dash_strike_cd = _rng.randf_range(DASH_STRIKE_CD_MIN, DASH_STRIKE_CD_MAX) * float(prof["dash_cd_scale"])
		_set_state(State.DASH_STRIKE)
		return
	if d >= FORCE_LIFT_MIN_RANGE and d <= FORCE_LIFT_MAX_RANGE and _lift_cd <= 0.0:
		if _has_force_energy(FORCE_LIFT_MIN_ENERGY) and _initiate_force_lift(intruder, cd_scale):
			return
	if d <= 7.5 and _push_cd <= 0.0:
		_push_dir = _flat(intruder.global_position - jedi.global_position)
		_push_released = false
		_set_state(State.PUSH_CHARGE)
		return
	if d >= PULL_MIN_RANGE and d <= PULL_MAX_RANGE and _pull_cd <= 0.0 and _has_force_los(intruder) and _has_force_energy(15.0):
		if _acquire_force_token(intruder, 2.4):
			if _needs_force_telegraph(intruder):
				_begin_force_telegraph("pull", intruder, cd_scale)
			else:
				_execute_force_pull(intruder, cd_scale)
			return
	if d <= MELEE_RANGE:
		_acquire_melee_token(intruder)
		_set_state(State.MELEE)
	else:
		_set_state(State.HUNT)


## Synchronized Force-Pull Follow-up: NEVER triggers stab/exit while ForceSystem.is_hold_pulling is reeling!
## Branches dynamically on arrival into:
##   (a) Clean Pull-Stab / Saber Slash finish
##   (b) Smash-Throw into nearby explosive power cell or solid wall
##   (c) Brief Kinetic Crush squeeze -> fling straight into an enemy trooper cluster
func _act_pull_followup(delta: float) -> void:
	if target == null or not is_instance_valid(target) or _is_dead(target) or _state_t > PULL_FOLLOWUP_TIME:
		_clear_tk_highlight_safe(target)
		_release_force_token()
		_set_state(State.HUNT)
		return
	var force_sys: Variant = jedi.get("force")
	var is_holding: bool = is_instance_valid(force_sys) and force_sys.has_method("is_holding") and bool(force_sys.call("is_holding"))
	var is_reeling: bool = is_instance_valid(force_sys) and force_sys is Object and _get_bool(force_sys as Object, &"is_hold_pulling")
	var can_stab_now: bool = is_instance_valid(force_sys) and force_sys.has_method("can_stab") and bool(force_sys.call("can_stab"))
	if is_holding and force_sys.has_method("get_held_trooper"):
		var held_v: Variant = force_sys.call("get_held_trooper")
		if is_instance_valid(held_v) and held_v is Node3D:
			target = held_v as Node3D

	# CRITICAL TIMING FIX: While ForceSystem is actively reeling the victim inward (is_hold_pulling == true),
	# stay locked on and NEVER trigger ai_force_stab or exit early!
	if is_reeling:
		_face(target.global_position, false)
		_set_aim_dir(_aim_dir_to(target))
		return

	var d := _dist(target)
	if not is_holding:
		if _state_t < 0.34:
			# Pull command may still be executing/buffering on the controller.
			_face(target.global_position, false)
			_set_aim_dir(_aim_dir_to(target))
			return
		# Pull finished without prolonged hold (e.g. sparring Jedi broke hold or pulled close): follow up cleanly!
		_clear_tk_highlight_safe(target)
		_release_force_token()
		if d <= MELEE_EXIT_RANGE:
			_acquire_melee_token(target)
			_face(target.global_position, false)
			if _is_jedi_actor(target):
				_cmd("ai_heavy_attack", [])
				_combo_t = 0.72
			_set_state(State.MELEE)
		else:
			_set_state(State.HUNT)
		return

	# Victim has arrived in Close Force Hold (`can_stab()` is true and `is_hold_pulling` is false)!
	if _pull_executed_finish:
		_pull_finish_wait += delta
		if _pull_throw_aim.length_squared() > 0.001:
			_set_aim_dir(_pull_throw_aim)
		var ctrl_s := _get_jedi_ctrl_state()
		if not is_holding or ctrl_s == "FORCE_STAB" or ctrl_s == "FORCE_CAST" or ctrl_s == "ATTACK" or _pull_finish_wait >= 0.22:
			_release_force_token()
			if _pull_branch == "stab" and target != null and is_instance_valid(target) and not _is_dead(target):
				_acquire_melee_token(target)
				_set_state(State.MELEE)
				_combo_t = 0.56
			else:
				_set_state(State.HUNT)
		return

	if not can_stab_now and d > STAB_RANGE + 0.75:
		_face(target.global_position, false)
		return

	if _pull_branch.is_empty():
		_pull_branch = _choose_pull_combo_branch(target)

	match _pull_branch:
		"smash_throw":
			# Branch (b): Aim toward nearby explosive power cell / solid wall and violently Smash-Throw!
			if _pull_smash_dir.length_squared() < 0.001:
				_pull_smash_dir = _find_pull_smash_dir(target)
			_face(target.global_position + _pull_smash_dir * 4.0, false)
			_set_aim_dir(_pull_smash_dir)
			_pull_align_t += delta
			var facing_dot := jedi.get_facing_direction().dot(_flat(_pull_smash_dir))
			if _pull_align_t >= 0.16 or facing_dot >= 0.88:
				_play_3d_sfx_with_fallback("force_whip_throw", "force_push_release", target.global_position, -2.0, 0.05, 1.0, 0.94)
				_pull_throw_aim = _pull_smash_dir
				_cmd("ai_force_throw", [])
				_pull_executed_finish = true
				_pull_finish_wait = 0.0
			return
		"crush_fling":
			# Branch (c): Brief Kinetic Crush squeeze before flinging victim through a trooper cluster!
			_pull_crush_t += delta
			var crush_prog := clampf(_pull_crush_t / PULL_CRUSH_DURATION, 0.0, 1.0)
			if not _pull_crush_audio_played:
				_pull_crush_audio_played = true
				_play_3d_sfx_with_fallback("force_push_charge", "force_pull", target.global_position, -3.5, 0.04, 0.58, 0.64)
			if target.has_method("apply_force_crush_tick"):
				target.call("apply_force_crush_tick", jedi, crush_prog, delta)
			if VfxManager != null and VfxManager.has_method("set_tk_highlight"):
				VfxManager.call("set_tk_highlight", target, "crush", crush_prog)
			var fling_dir := _find_enemy_cluster_throw_dir(target)
			if fling_dir.length_squared() < 0.001:
				fling_dir = _compute_lift_throw_dir(target)
			_face(target.global_position + fling_dir * 4.0, false)
			_set_aim_dir(fling_dir)
			if _pull_crush_t >= PULL_CRUSH_DURATION or _recent_threats >= 2.2:
				_clear_tk_highlight_safe(target)
				_play_3d_sfx_with_fallback("force_whip_throw", "force_push_release", target.global_position, -2.0, 0.05, 1.0, 0.94)
				_pull_throw_aim = fling_dir
				_cmd("ai_force_throw", [])
				_pull_executed_finish = true
				_pull_finish_wait = 0.0
			return
		_:
			# Branch (a): Clean Fallen Order Pull-Stab / Saber Slash finish!
			var stab_aim := _aim_dir_to(target)
			_face(target.global_position, false)
			_set_aim_dir(stab_aim)
			if _is_jedi_actor(target):
				var prof := get_personality_profile()
				if _unblockable_cd <= 0.0 and _rng.randf() < 0.40:
					_execute_unblockable_strike(prof, float(prof["heavy_cd_scale"]))
				else:
					_cmd("ai_heavy_attack", [])
					_heavy_cd = HEAVY_COOLDOWN * float(prof["heavy_cd_scale"])
			else:
				if jedi.has_method("ai_force_stab"):
					_cmd("ai_force_stab", [])
				elif jedi.has_method("ai_saber_stab"):
					_cmd("ai_saber_stab", [])
				else:
					_cmd("ai_heavy_attack", [])
				_heavy_cd = maxf(_heavy_cd, HEAVY_COOLDOWN * 0.75)
			_pull_throw_aim = stab_aim
			_pull_executed_finish = true
			_pull_finish_wait = 0.0
			return


func _choose_pull_combo_branch(victim: Node3D) -> String:
	if _is_jedi_actor(victim):
		return "stab"
	# Check for nearby explosive power cell smash first (highest spectacle & multi-kill value!).
	var expl_dir := _find_nearby_explosive_smash_dir(victim)
	if expl_dir.length_squared() > 0.001:
		var expl_ch := 0.88 if personality == Personality.CONSULAR else 0.68
		if _rng.randf() < expl_ch:
			_pull_smash_dir = expl_dir
			return "smash_throw"
	# Check for trooper cluster to bowl into after a brief Kinetic Crush squeeze!
	var cluster_dir := _find_enemy_cluster_throw_dir(victim)
	if cluster_dir.length_squared() > 0.001:
		var crush_ch := 0.82 if (personality == Personality.CONSULAR or personality == Personality.SHADOW_LURKER) else 0.54
		if _rng.randf() < crush_ch:
			return "crush_fling"
	# Check for nearby solid wall smash-throw (especially for full-HP targets or Consulars).
	var wall_dir := _find_pull_smash_dir(victim)
	if wall_dir.length_squared() > 0.001:
		var wall_ch := 0.50 if personality == Personality.CONSULAR else 0.24
		if _rng.randf() < wall_ch:
			_pull_smash_dir = wall_dir
			return "smash_throw"
	return "stab"


func _find_nearby_explosive_smash_dir(victim: Node3D) -> Vector3:
	var vpos := victim.global_position + Vector3.UP * 0.9
	var best_dir := Vector3.ZERO
	var best_d := 16.0
	for raw_n: Variant in get_tree().get_nodes_in_group("explosive_power_cell"):
		if not is_instance_valid(raw_n):
			continue
		var ep := raw_n as Node3D
		if ep == null or _get_bool(ep, &"is_exploded") or _get_bool(ep, &"is_shattered"):
			continue
		var d := vpos.distance_to(ep.global_position)
		if d >= 2.2 and d < best_d and _has_force_los(ep):
			best_d = d
			best_dir = ((ep.global_position + Vector3.UP * 0.6) - vpos).normalized()
	return best_dir


func _find_pull_smash_dir(victim: Node3D) -> Vector3:
	var expl := _find_nearby_explosive_smash_dir(victim)
	if expl.length_squared() > 0.001:
		return expl
	var space := jedi.get_world_3d().direct_space_state
	var excl: Array[RID] = [jedi.get_rid()]
	if victim is CollisionObject3D:
		excl.append((victim as CollisionObject3D).get_rid())
	var origin := victim.global_position + Vector3.UP * 0.95
	var fwd := jedi.get_facing_direction()
	var best_dir := Vector3.ZERO
	var best_d := 8.5
	for ang in [0.0, 40.0, -40.0, 80.0, -80.0, 125.0, -125.0]:
		var ray_dir := fwd.rotated(Vector3.UP, deg_to_rad(ang)).normalized()
		var hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(origin, origin + ray_dir * 8.5, WORLD_ONLY_MASK, excl))
		if hit.is_empty():
			continue
		var d := origin.distance_to(hit["position"] as Vector3)
		if d >= 2.2 and d < best_d:
			best_d = d
			best_dir = ((hit["position"] as Vector3) - origin).normalized()
	return best_dir


func _find_enemy_cluster_throw_dir(victim: Node3D) -> Vector3:
	var vpos := victim.global_position
	var enemies := _get_enemies()
	var best_dir := Vector3.ZERO
	var best_score := -INF
	for other in enemies:
		if other == victim or not is_instance_valid(other):
			continue
		var d := vpos.distance_to(other.global_position)
		if d < 2.2 or d > 16.5:
			continue
		var nearby := 1
		for n2 in enemies:
			if n2 != victim and n2 != other and n2.global_position.distance_squared_to(other.global_position) <= 5.0 * 5.0:
				nearby += 1
		if nearby < 2:
			continue
		var score := float(nearby) * 10.0 - d * 0.5
		if score > best_score:
			best_score = score
			best_dir = ((other.global_position + Vector3.UP * 1.05) - (vpos + Vector3.UP * 0.9)).normalized()
	return best_dir


func _act_flank(_delta: float) -> void:
	if target == null or not is_instance_valid(target) or _is_in_laat_zone(target.global_position):
		_set_state(State.HUNT)
		return
	if _try_opportunistic_aerial_slam():
		return
	var to_t := _flat(target.global_position - jedi.global_position)
	var side := Vector3.UP.cross(to_t).normalized() * _flank_side
	var goal := target.global_position + side * 7.0
	if _is_in_laat_zone(goal):
		goal = target.global_position - side * 7.0
	if _is_in_laat_zone(goal):
		goal = Vector3(0.0, 0.1, 32.0)
	if _dist(target) < 8.0:
		_set_saber(true)
	elif _in_dark(jedi.global_position) and (personality == Personality.SHADOW_LURKER or personality == Personality.ARCHIVIST_STALKER or _archives_stealth_affinity):
		_set_saber(false)
	if jedi.global_position.distance_to(goal) < 2.0 or _dist(target) < 6.0:
		_move_to_scaled(target.global_position, false, 0.62)
	else:
		_move_to_scaled(goal, false, 0.50)


func _try_force_jump_to(t: Node3D) -> void:
	if _jump_cd > 0.0 or not jedi.is_on_floor():
		return
	var dy := t.global_position.y - jedi.global_position.y
	var flat_d := _flat_dist(t.global_position, jedi.global_position)
	if dy > 1.5 and flat_d < 9.0:
		_force_jump(clampf((dy + 1.0) / 5.0, 0.4, 1.0))


# -----------------------------------------------------------------------------
# Movement
# -----------------------------------------------------------------------------

func _move_to(goal: Vector3, sprint: bool) -> void:
	_move_to_scaled(goal, sprint, 1.0)


func _move_to_scaled(goal: Vector3, sprint: bool, speed_scale: float) -> void:
	var pos := jedi.global_position
	var next := goal
	if _nav_ready():
		if agent.target_position.distance_squared_to(goal) > 0.5:
			agent.target_position = goal
		if not agent.is_navigation_finished():
			var np := agent.get_next_path_position()
			if _flat_dist(np, pos) > 0.08:
				next = np
	var dir := _flat(next - pos)
	if dir == Vector3.ZERO:
		return
	_move_dir(_avoid_obstacles(dir), sprint, speed_scale)


func _move_dir(dir: Vector3, sprint: bool, speed_scale: float = 1.0) -> void:
	var use_dir := dir
	if _sidestep_t > 0.0 and _sidestep_dir.length_squared() > 0.001:
		use_dir = (_sidestep_dir + dir * 0.25).normalized()
	if use_dir.length_squared() < 0.0001:
		return
	_moving = true
	_ai_move(use_dir, speed_scale, sprint)


## Calls JediController.ai_move(world_dir, sprint, speed_scale).
func _ai_move(dir: Vector3, speed_scale: float, sprint: bool) -> void:
	var argc := _argc("ai_move")
	if argc >= 3:
		jedi.call("ai_move", dir, sprint, speed_scale)
	elif argc >= 0:
		jedi.call("ai_move", dir * speed_scale, sprint)


## strength 0..1 maps directly to JediController.ai_force_jump(strength) (no double scaling).
func _force_jump(hold_factor: float) -> void:
	_cmd("ai_force_jump", [clampf(hold_factor, 0.0, 1.0)])
	_jump_cd = JUMP_COOLDOWN


func _set_aim_dir(dir: Vector3) -> void:
	if dir.length_squared() < 0.0001:
		return
	if jedi.has_method("ai_set_aim"):
		_cmd("ai_set_aim", [dir.normalized()])
	else:
		jedi.aim_direction_override = dir.normalized()


func _face(point: Vector3, allow_threat: bool = true) -> void:
	if allow_threat and _time < _threat_face_until:
		point = _threat_point
	var dir := _flat(point - jedi.global_position)
	if dir == Vector3.ZERO:
		return
	if jedi.has_method("ai_look_at"):
		_cmd("ai_look_at", [point + Vector3.UP * 1.1])
	else:
		jedi.face_direction(dir, get_physics_process_delta_time(), 14.0)
		jedi.aim_direction_override = (point + Vector3.UP * 1.1 - jedi.get_aim_origin()).normalized()


func _nav_ready() -> bool:
	if agent == null or not agent.is_inside_tree():
		return false
	var map := agent.get_navigation_map()
	if not map.is_valid() or NavigationServer3D.map_get_iteration_id(map) == 0:
		return false
	return not NavigationServer3D.map_get_regions(map).is_empty()


func _avoid_obstacles(dir: Vector3) -> Vector3:
	var space := jedi.get_world_3d().direct_space_state
	var from := jedi.global_position + Vector3.UP * 0.5
	var excl: Array[RID] = [jedi.get_rid()]
	var q := PhysicsRayQueryParameters3D.create(from, from + dir * 1.2, LOS_MASK, excl)
	if space.intersect_ray(q).is_empty():
		return dir
	# Something low in the way: Force Jump over it if the chest line is clear.
	var chest_from := jedi.global_position + Vector3.UP * 2.2
	var q_high := PhysicsRayQueryParameters3D.create(chest_from, chest_from + dir * 1.6, LOS_MASK, excl)
	if _jump_cd <= 0.0 and jedi.is_on_floor() and space.intersect_ray(q_high).is_empty():
		_force_jump(0.55)
		return dir
	for ang in [35.0, -35.0, 70.0, -70.0, 110.0, -110.0]:
		var alt := dir.rotated(Vector3.UP, deg_to_rad(ang))
		var q2 := PhysicsRayQueryParameters3D.create(from, from + alt * 1.2, LOS_MASK, excl)
		if space.intersect_ray(q2).is_empty():
			return alt
	return -dir


func _pick_clear_evade_dir(preferred: Vector3) -> Vector3:
	var base := _flat(preferred)
	if base == Vector3.ZERO:
		base = -jedi.get_facing_direction()
	var my_pos := jedi.global_position
	for ang in [0.0, 35.0, -35.0, 75.0, -75.0, 135.0, -135.0]:
		var cand := base.rotated(Vector3.UP, deg_to_rad(ang)).normalized()
		if not _is_in_laat_zone(my_pos + cand * 3.0) and _path_clear(my_pos, my_pos + cand * 2.6):
			return cand
	return base


func _update_stuck(delta: float) -> void:
	if not _moving:
		_stuck_t = 0.0
		_stuck_streak = 0
		_stuck_ref = jedi.global_position
		return
	_stuck_t += delta
	if _stuck_t < 1.1:
		return
	var moved := jedi.global_position.distance_to(_stuck_ref)
	_stuck_t = 0.0
	_stuck_ref = jedi.global_position
	if moved >= 0.4:
		_stuck_streak = 0
		return
	_stuck_streak += 1
	if agent != null and is_instance_valid(agent):
		agent.target_position = jedi.global_position
	var fwd := _flat(jedi.get_facing_direction())
	if fwd == Vector3.ZERO:
		fwd = Vector3.FORWARD
	var space := jedi.get_world_3d().direct_space_state
	var from := jedi.global_position + Vector3.UP * 0.70
	var excl: Array[RID] = [jedi.get_rid()]
	# First try a ray-verified lateral/backwards detour around the shelf/pedestal/doorjamb!
	var esc_dir := Vector3.ZERO
	var pref_sign := 1.0 if (_stuck_streak % 2 == 1) else -1.0
	for deg_base in [60.0, 100.0, 140.0, 180.0]:
		for sgn in [pref_sign, -pref_sign]:
			var cand := fwd.rotated(Vector3.UP, deg_to_rad(deg_base * sgn)).normalized()
			if not _is_in_laat_zone(jedi.global_position + cand * 2.5):
				var q := PhysicsRayQueryParameters3D.create(from, from + cand * 2.2, LOS_MASK, excl)
				if space.intersect_ray(q).is_empty():
					esc_dir = cand
					break
		if esc_dir != Vector3.ZERO:
			break
	if esc_dir != Vector3.ZERO:
		_sidestep_dir = esc_dir
		_sidestep_t = 0.90
	else:
		_sidestep_dir = fwd.rotated(Vector3.UP, deg_to_rad(125.0 * pref_sign)).normalized()
		_sidestep_t = 0.85
	# Only Force-Jump when chest-level clearance ahead is actually open (no more mindless hopping against walls!)
	if _stuck_streak >= 2 and _jump_cd <= 0.0 and jedi.is_on_floor():
		var chest_from := jedi.global_position + Vector3.UP * 2.2
		var q_hi := PhysicsRayQueryParameters3D.create(chest_from, chest_from + _sidestep_dir * 2.0, LOS_MASK, excl)
		if space.intersect_ray(q_hi).is_empty():
			_force_jump(0.65)
			_stuck_streak = 0


func _path_clear(a: Vector3, b: Vector3) -> bool:
	var space := jedi.get_world_3d().direct_space_state
	var q := PhysicsRayQueryParameters3D.create(a + Vector3.UP * 1.0, b + Vector3.UP * 1.0, LOS_MASK, [jedi.get_rid()])
	return space.intersect_ray(q).is_empty()


# -----------------------------------------------------------------------------
# Helpers & Defensive Wave-B Guards
# -----------------------------------------------------------------------------

func _cmd(method: String, args: Array) -> void:
	if jedi != null and jedi.has_method(method):
		jedi.callv(method, args)


func _argc(method: String) -> int:
	if jedi == null or not jedi.has_method(method):
		return -1
	return jedi.get_method_argument_count(method)


func _get_jedi_ctrl_state() -> String:
	if jedi == null or not is_instance_valid(jedi):
		return ""
	if jedi.has_method("ai_get_state"):
		return str(jedi.call("ai_get_state")).to_upper()
	if jedi.has_method("get_state_name"):
		return str(jedi.call("get_state_name")).to_upper()
	return ""


func _is_saber_thrown() -> bool:
	return jedi != null and is_instance_valid(jedi) and jedi.has_method("is_saber_thrown") and bool(jedi.call("is_saber_thrown"))


func _has_force_energy(amount: float) -> bool:
	var force_sys: Variant = jedi.get("force")
	if not is_instance_valid(force_sys) or not (force_sys is Object):
		return false
	return _get_float(force_sys as Object, &"force_energy") >= amount


func _get_difficulty_parry_mult() -> float:
	var diff := int(GameConfig.difficulty) if GameConfig != null else 1
	match diff:
		0:
			return 0.62 # Easy
		2:
			return 1.32 # Hard
		_:
			return 1.00 # Normal


func _get_difficulty_deflect_mult() -> float:
	var diff := int(GameConfig.difficulty) if GameConfig != null else 1
	match diff:
		0:
			return 0.78
		2:
			return 1.18
		_:
			return 1.00


func _is_jedi_actor(n: Node) -> bool:
	if n == null or not is_instance_valid(n):
		return false
	return n.is_in_group("jedi") or (n.get("lightsaber") != null)


func _is_enemy_unblockable(e: Node3D) -> bool:
	if e == null or not is_instance_valid(e):
		return false
	if _get_bool(e, &"is_unblockable_attacking"):
		return true
	if e.has_method("is_unblockable_attacking") and bool(e.call("is_unblockable_attacking")):
		return true
	return _get_str(e, &"_attack_kind") == "unblockable"


func _is_enemy_melee_swinging(e: Node3D, dist: float) -> bool:
	if e == null or not is_instance_valid(e):
		return false
	if _is_jedi_actor(e):
		var esaber: Variant = e.get("lightsaber")
		if esaber != null and is_instance_valid(esaber) and esaber.has_method("is_swinging") and bool(esaber.call("is_swinging")):
			return true
		if e.has_method("get_state_name"):
			var st := str(e.call("get_state_name")).to_upper()
			if st == "ATTACK" or st == "FORCE_STAB" or st == "FINISHER" or st == "DASH_STRIKE" or st == "FORCE_SLAM":
				return true
		return false
	# Clone Trooper rifle-butt melee bash check.
	if dist <= 2.6:
		var mt: Variant = e.get("_melee_t")
		if mt != null and float(mt) > 0.0:
			return true
		if e.has_method("is_meleeing") and bool(e.call("is_meleeing")):
			return true
	return false


func _is_target_guard_broken(t: Node3D) -> bool:
	if t == null or not is_instance_valid(t):
		return false
	if _get_bool(t, &"is_guard_broken"):
		return true
	return _get_float(t, &"stun_timer") >= 0.45


func _is_target_evading(t: Node3D) -> bool:
	if t == null or not is_instance_valid(t):
		return false
	if _get_bool(t, &"is_rolling") or _get_bool(t, &"is_sliding"):
		return true
	if _get_float(t, &"invulnerable_timer") > 0.0:
		return true
	if t.has_method("get_state_name") and str(t.call("get_state_name")).to_upper() == "DODGE":
		return true
	return false


func _is_target_overheated(t: Node3D) -> bool:
	if t == null or not is_instance_valid(t):
		return false
	if t.has_method("is_overheated") and bool(t.call("is_overheated")):
		return true
	if _get_bool(t, &"is_overheated"):
		return true
	var heat_v: Variant = t.get("heat_system")
	if is_instance_valid(heat_v) and heat_v is Object and _get_bool(heat_v as Object, &"is_overheated"):
		return true
	return false


func _is_target_retreating(t: Node3D) -> bool:
	if t == null or not is_instance_valid(t):
		return false
	var vel_v: Variant = t.get("velocity")
	if not (vel_v is Vector3):
		return false
	var v_flat := Vector3((vel_v as Vector3).x, 0.0, (vel_v as Vector3).z)
	if v_flat.length_squared() < 4.0:
		return false
	var away_from_me := _flat(t.global_position - jedi.global_position)
	return away_from_me != Vector3.ZERO and v_flat.normalized().dot(away_from_me) > 0.55


func _get_actor_forward(n: Node3D) -> Vector3:
	if n == null or not is_instance_valid(n):
		return Vector3.ZERO
	if n.has_method("get_facing_direction"):
		var f: Variant = n.call("get_facing_direction")
		if f is Vector3:
			return _flat(f as Vector3)
	return _flat(-n.global_transform.basis.z)


func _clear_tk_highlight_safe(n: Node3D) -> void:
	if n != null and is_instance_valid(n) and VfxManager != null and VfxManager.has_method("set_tk_highlight"):
		VfxManager.call("set_tk_highlight", n, "none", 0.0)


func _play_3d_sfx_with_fallback(
	primary_key: String,
	fallback_key: String,
	world_pos: Vector3,
	volume_db: float = -3.0,
	pitch_var: float = 0.05,
	pitch_scale: float = 1.0,
	fallback_pitch: float = 0.66
) -> void:
	if AudioManager == null or not AudioManager.has_method("play_3d"):
		return
	var has_primary := false
	if AudioManager.has_method("has_sfx"):
		has_primary = bool(AudioManager.call("has_sfx", primary_key))
	else:
		var streams_v: Variant = AudioManager.get("_streams")
		if streams_v is Dictionary:
			has_primary = (streams_v as Dictionary).has(primary_key)
	if has_primary:
		AudioManager.play_3d(primary_key, world_pos, volume_db, pitch_var, pitch_scale)
	elif not fallback_key.is_empty():
		AudioManager.play_3d(fallback_key, world_pos, volume_db, pitch_var, fallback_pitch)


## Returns all living hostile enemies (BOTH hostile Troopers AND hostile Jedi for sandbox/duel/MP parity!).
func _get_enemies() -> Array[Node3D]:
	if not _cached_enemies.is_empty():
		var valid: Array[Node3D] = []
		for raw_e: Variant in _cached_enemies:
			if is_instance_valid(raw_e) and raw_e is Node3D and not _is_dead(raw_e as Node):
				valid.append(raw_e as Node3D)
		return valid
	return _scan_enemies()


func _scan_enemies() -> Array[Node3D]:
	var out: Array[Node3D] = []
	if not is_inside_tree():
		return out
	var seen: Dictionary = {}
	var my_team := jedi.team if (jedi != null and is_instance_valid(jedi)) else "jedi"
	for group_name in ["character", "trooper"]:
		for raw_n: Variant in get_tree().get_nodes_in_group(group_name):
			if not is_instance_valid(raw_n):
				continue
			var n3 := raw_n as Node3D
			if n3 == null or n3 == jedi or _is_dead(n3):
				continue
			var nid := n3.get_instance_id()
			if seen.has(nid):
				continue
			if _get_bool(n3, &"is_peaceful_npc"):
				continue
			var other_team := _get_str(n3, &"team")
			if other_team == my_team:
				continue
			if other_team.is_empty() and not n3.is_in_group("trooper"):
				continue
			seen[nid] = true
			out.append(n3)
	return out


## Backward-compatible aliases (now transparently include hostile Jedi as well as hostile Troopers).
func _get_troopers() -> Array[Node3D]:
	return _get_enemies()


func _scan_troopers() -> Array[Node3D]:
	return _scan_enemies()


func _in_dark(p: Vector3) -> bool:
	return level != null and level.has_method("is_position_in_dark_zone") and bool(level.call("is_position_in_dark_zone", p + Vector3.UP))


func _is_in_laat_zone(p: Vector3) -> bool:
	if level != null and level.has_method("is_position_in_laat_landing_zone"):
		return bool(level.call("is_position_in_laat_landing_zone", p))
	# Fallback East LAAT Circular Landing Pad + skybridge approach exclusion.
	return p.x >= 42.0 and p.z >= 46.0


func _has_los(t: Node3D) -> bool:
	var space := jedi.get_world_3d().direct_space_state
	var excl: Array[RID] = [jedi.get_rid()]
	if t is CollisionObject3D:
		excl.append((t as CollisionObject3D).get_rid())
	var q := PhysicsRayQueryParameters3D.create(jedi.global_position + Vector3.UP * 1.5, t.global_position + Vector3.UP * 1.2, LOS_MASK, excl)
	return space.intersect_ray(q).is_empty()


## World-only (Layer 1) Force Line-of-Sight at head/peek height (Y + 1.55) so Force Lift & Force Pull
## acquire troopers hiding behind Layer-4 crates & barricades while still respecting solid stone walls!
func _has_force_los(t: Node3D) -> bool:
	var space := jedi.get_world_3d().direct_space_state
	var excl: Array[RID] = [jedi.get_rid()]
	if t is CollisionObject3D:
		excl.append((t as CollisionObject3D).get_rid())
	var from := jedi.global_position + Vector3.UP * 1.55
	var is_char := (t is CharacterBase) or t.is_in_group("character") or t.is_in_group("trooper")
	if is_char:
		var to_head := t.global_position + Vector3.UP * 1.55
		if space.intersect_ray(PhysicsRayQueryParameters3D.create(from, to_head, WORLD_ONLY_MASK, excl)).is_empty():
			return true
		# Secondary clearance check just above waist-high stone ledges (top-clearance Force arc).
		var to_crest := t.global_position + Vector3.UP * 2.20
		return space.intersect_ray(PhysicsRayQueryParameters3D.create(from, to_crest, WORLD_ONLY_MASK, excl)).is_empty()
	if t.is_in_group("physics_prop"):
		var to_prop := t.global_position + Vector3.UP * 0.55
		if space.intersect_ray(PhysicsRayQueryParameters3D.create(from, to_prop, WORLD_ONLY_MASK, excl)).is_empty():
			return true
		return space.intersect_ray(PhysicsRayQueryParameters3D.create(from, t.global_position + Vector3.UP * 1.35, WORLD_ONLY_MASK, excl)).is_empty()
	# Hanging overhead hazards (chandeliers / crane slings): test directly to node origin.
	return space.intersect_ray(PhysicsRayQueryParameters3D.create(from, t.global_position, WORLD_ONLY_MASK, excl)).is_empty()


func _aim_dir_to(t: Node3D) -> Vector3:
	return ((t.global_position + Vector3.UP * 1.1) - (jedi.global_position + Vector3.UP * 1.3)).normalized()


func _dist(t: Node3D) -> float:
	return jedi.global_position.distance_to(t.global_position)


static func _flat_dist(a: Vector3, b: Vector3) -> float:
	return Vector2(a.x - b.x, a.z - b.z).length()


static func _flat(v: Vector3) -> Vector3:
	var f := Vector3(v.x, 0.0, v.z)
	return f.normalized() if f.length_squared() > 0.000001 else Vector3.ZERO


static func _is_dead(n: Node) -> bool:
	if not is_instance_valid(n) or not n.is_inside_tree():
		return true
	return _get_bool(n, &"is_dead")


static func _get_bool(obj: Object, prop: StringName, default_val: bool = false) -> bool:
	if obj == null or not is_instance_valid(obj):
		return default_val
	var v: Variant = obj.get(prop)
	if v is bool:
		return v
	return default_val


static func _get_float(obj: Object, prop: StringName, default_val: float = 0.0) -> float:
	if obj == null or not is_instance_valid(obj):
		return default_val
	var v: Variant = obj.get(prop)
	if v is float or v is int:
		return float(v)
	return default_val


static func _get_str(obj: Object, prop: StringName, default_val: String = "") -> String:
	if obj == null or not is_instance_valid(obj):
		return default_val
	var v: Variant = obj.get(prop)
	if v is String or v is StringName:
		return str(v)
	return default_val


## Debug/HUD helper: current state name.
func get_state_name() -> String:
	return State.keys()[state]
