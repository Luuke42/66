class_name JediAI
extends Node
## Tactical Jedi brain. Attach as a child of a non-player JediController.
##
## State machine:
##   HUNT          -> path toward the best trooper target (closest, isolated, low HP preferred),
##                    zig-zagging while under fire; Force Jump onto balconies / over obstacles.
##   MELEE         -> Ghost of Tsushima style 3-hit light chains (3 hits kill) with occasional
##                    heavy cleaves (1-hit kill), brief recovery pauses.
##   PUSH_CHARGE   -> >= 3 troopers clustered within 10 m: plant, charge, release Force Push.
##   PULL_FOLLOWUP -> isolated trooper at 7..13 m: Force Pull, then close in for a Saber Stab.
##   FORCE_LIFT    -> lift a Clone Trooper (entrenched in cover) OR nearby PhysicsProp debris/crate
##                    with Force Grip aura and hurl directly into enemy clusters or walls.
##   HIGH_GROUND   -> leap onto elevated gallery / balcony perches under heavy crossfire, recover
##                    briefly, then dive down with an Aerial Heavy Drop attack onto passing troopers.
##   RESCUE_ALLY   -> sprint to a wounded (< 45% HP) surrounded ally Jedi, Force-Push attackers away.
##   HIDE_AMBUSH   -> retract saber, rotate across Archives / Black Vault / Dark Cloister sanctuaries
##                    without repeating, and explosively ambush approaching troopers or flashlight beams.
##   RETREAT       -> HP < threshold: break off into dark corridors away from the troopers.
##   FLANK         -> after retreating: re-engage from a perpendicular approach.
##
## Personalities are coupled directly to lightsaber blade color:
##   blue / orange / red / magenta -> GUARDIAN (aggressive frontline saber duelist)
##   green                         -> CONSULAR (Force & PhysicsProp telekinesis master; Archives stealth)
##   yellow                        -> SENTINEL (highest Perfect Deflect + smart flanker bolt redirect + high ground)
##   white                         -> SHADOW_LURKER (stealth shadow ambusher, non-repeating sanctuaries)

enum State { HUNT, MELEE, PUSH_CHARGE, PULL_FOLLOWUP, FORCE_LIFT, HIGH_GROUND, RESCUE_ALLY, HIDE_AMBUSH, RETREAT, FLANK }
enum Personality { GUARDIAN, CONSULAR, SENTINEL, ARCHIVIST_STALKER, SHADOW_LURKER }

const SENSE_RANGE := 55.0
const MELEE_RANGE := 2.3
const MELEE_EXIT_RANGE := 3.4
const PUSH_CLUSTER_RADIUS := 10.0
const PUSH_CLUSTER_COUNT := 3
const PUSH_CHARGE_TIME := 0.6
const PUSH_COOLDOWN := 7.0
const PULL_MIN_RANGE := 7.0
const PULL_MAX_RANGE := 13.0
const PULL_ISOLATION_RADIUS := 6.0
const PULL_COOLDOWN := 8.0
const PULL_FOLLOWUP_TIME := 1.8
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
const HIGH_GROUND_COOLDOWN := 14.0
const HIGH_GROUND_HOLD_MAX := 2.5
const HIGH_GROUND_DROP_RANGE := 6.5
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
const LIGHT_GAP := 0.42
const COMBO_PAUSE := 0.7
const HEAVY_CHANCE := 0.18
const HEAVY_COOLDOWN := 3.5
const THINK_INTERVAL := 0.12
const LOS_MASK := 1 | 4
const DEFAULT_BOLT_SPEED := 46.0
const MAX_BLOCK_HOLD := 0.6
const BLOCK_ATTACK_WINDOW := 0.5
const BattleDirectorScript := preload("res://scripts/ai/battle_director.gd")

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
var _push_cd: float = 0.0
var _pull_cd: float = 0.0
var _lift_cd: float = 0.0
var _high_ground_cd: float = 0.0
var _rescue_cd: float = 0.0
var _hide_cd: float = 0.0
var _jump_cd: float = 0.0
var _heavy_cd: float = 0.0
var _retreat_cd: float = 0.0
var _combo_t: float = 0.0
var _combo_count: int = 0
var _dodge_cd: float = 0.0
var _push_dir: Vector3 = Vector3.FORWARD
var _push_released: bool = false
var _lift_target: Node3D = null
var _lift_early_throw: bool = false
var _damaged_during_lift: bool = false
var _perch_spot: Dictionary = {}
var _perch_arrived: bool = false
var _perch_hold_t: float = 0.0
var _pending_drop_heavy: bool = false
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
var _cached_troopers: Array[Node3D] = []
var _bolt_plans: Dictionary = {} # instance_id -> {"choice": String, "done": bool, "expire": float}
var _recent_threats: float = 0.0
var _threat_point: Vector3 = Vector3.ZERO
var _threat_face_until: float = -1.0
var _stuck_ref: Vector3 = Vector3.ZERO
var _stuck_t: float = 0.0
var _moving: bool = false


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


## Returns per-personality + blade-color tuning parameters driving melee, Force, deflect, and high-ground style.
func get_personality_profile() -> Dictionary:
	var cid := blade_color_id
	match personality:
		Personality.CONSULAR:
			return {
				"perfect_deflect": 0.34,
				"block_chance": 0.56,
				"redirect_chance": 0.38,
				"heavy_chance": 0.14,
				"heavy_cd_scale": 1.10,
				"force_cd_scale": 0.62,
				"prop_throw_bias": 0.90,
				"high_ground_bias": 0.55,
				"retreat_hp": 0.48,
				"combo_pause": 0.72,
				"sprint_dist": 5.5,
			}
		Personality.SENTINEL:
			return {
				"perfect_deflect": 0.54,
				"block_chance": 0.40,
				"redirect_chance": 0.84,
				"heavy_chance": 0.22,
				"heavy_cd_scale": 0.88,
				"force_cd_scale": 0.85,
				"prop_throw_bias": 0.55,
				"high_ground_bias": 0.92,
				"retreat_hp": 0.40,
				"combo_pause": 0.60,
				"sprint_dist": 4.2,
			}
		Personality.ARCHIVIST_STALKER:
			return {
				"perfect_deflect": 0.36,
				"block_chance": 0.54,
				"redirect_chance": 0.42,
				"heavy_chance": 0.18,
				"heavy_cd_scale": 0.95,
				"force_cd_scale": 0.72,
				"prop_throw_bias": 0.75,
				"high_ground_bias": 0.65,
				"retreat_hp": 0.52,
				"combo_pause": 0.68,
				"sprint_dist": 4.8,
			}
		Personality.SHADOW_LURKER:
			return {
				"perfect_deflect": 0.48,
				"block_chance": 0.44,
				"redirect_chance": 0.62,
				"heavy_chance": 0.28,
				"heavy_cd_scale": 0.78,
				"force_cd_scale": 0.82,
				"prop_throw_bias": 0.45,
				"high_ground_bias": 0.82,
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
				"heavy_chance": 0.38 if ruthless else 0.30,
				"heavy_cd_scale": 0.66 if ruthless else 0.75,
				"force_cd_scale": 0.92 if ruthless else 1.10,
				"prop_throw_bias": 0.32,
				"high_ground_bias": 0.42,
				"retreat_hp": 0.28 if ruthless else 0.34,
				"combo_pause": 0.48 if ruthless else 0.54,
				"sprint_dist": 3.0,
			}


func on_damaged(attacker: Node = null) -> void:
	if state == State.FORCE_LIFT:
		_damaged_during_lift = true
	if state == State.HIDE_AMBUSH:
		if attacker is Node3D and is_instance_valid(attacker) and not _is_dead(attacker):
			_ambush_intruder = attacker as Node3D
		else:
			var troopers := _get_troopers()
			if not troopers.is_empty():
				_ambush_intruder = troopers[0]


func on_flashlight_spotted(spotter: Node3D) -> void:
	if state == State.HIDE_AMBUSH and spotter != null and is_instance_valid(spotter) and not _is_dead(spotter):
		_flashlight_spotted_by = spotter


func _exit_tree() -> void:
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
		_cmd("ai_stop", [])
		return
	_time += delta
	_tick_cooldowns(delta)
	if jedi.is_force_grabbed or jedi.is_force_held or jedi.is_thrown() or jedi.stun_timer > 0.0:
		_set_block(false)
		return

	_scan_bolts(delta)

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
	_rescue_cd = maxf(_rescue_cd - delta, 0.0)
	_hide_cd = maxf(_hide_cd - delta, 0.0)
	_jump_cd = maxf(_jump_cd - delta, 0.0)
	_heavy_cd = maxf(_heavy_cd - delta, 0.0)
	_retreat_cd = maxf(_retreat_cd - delta, 0.0)
	_combo_t = maxf(_combo_t - delta, 0.0)
	_dodge_cd = maxf(_dodge_cd - delta, 0.0)
	_block_cd = maxf(_block_cd - delta, 0.0)
	if _holding_block:
		_block_hold_elapsed += delta
		if _block_hold_elapsed >= MAX_BLOCK_HOLD:
			_set_block(false)
			_block_cd = BLOCK_ATTACK_WINDOW
	else:
		_block_hold_elapsed = 0.0
	_recent_threats = maxf(_recent_threats - delta * 1.5, 0.0)


# -----------------------------------------------------------------------------
# Bolt defense (Perfect Deflect / guard block)
# -----------------------------------------------------------------------------

func _scan_bolts(delta: float) -> void:
	var chest := jedi.global_position + Vector3.UP * 1.2
	var r2 := BOLT_SCAN_RADIUS * BOLT_SCAN_RADIUS
	var threatened := false
	var seen := {}
	for group_name in ["projectiles", "blaster_bolt", "blaster_bolts"]:
		for n in get_tree().get_nodes_in_group(group_name):
			var bolt := n as Node3D
			if bolt == null or not is_instance_valid(bolt) or seen.has(bolt.get_instance_id()):
				continue
			seen[bolt.get_instance_id()] = true
			if bolt.global_position.distance_squared_to(chest) > r2:
				continue
			var bteam = bolt.get("team")
			if bteam != null and str(bteam) == "jedi":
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
	var d = bolt.get("direction")
	if d is Vector3 and (d as Vector3).length_squared() > 0.0001:
		dir = (d as Vector3).normalized()
	else:
		dir = -bolt.global_transform.basis.z
	var spd := DEFAULT_BOLT_SPEED
	var s = bolt.get("speed")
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
	if not _bolt_plans.has(id):
		var prof := get_personality_profile()
		var p_deflect := float(prof["perfect_deflect"])
		var p_block := float(prof["block_chance"])
		var r := _rng.randf()
		var choice := "none"
		if r < p_deflect:
			choice = "tap"
		elif r < p_deflect + p_block:
			choice = "hold"
		_bolt_plans[id] = {"choice": choice, "done": false, "expire": _time + 3.0}
		_recent_threats += 1.0
	var plan: Dictionary = _bolt_plans[id]
	if bool(plan["done"]):
		return
	if str(plan["choice"]) != "none":
		# Square up to the incoming bolt so it lands inside the saber deflect cone.
		_threat_point = bolt.global_position
		_threat_face_until = _time + tti + 0.15
	match str(plan["choice"]):
		"tap":
			# Time the tap so the deflect window opens just before impact.
			if tti <= DEFLECT_LEAD_TIME + delta:
				_face(_threat_point)
				_set_block(false)
				_cmd("ai_defend_tap", [])
				plan["done"] = true
		"hold":
			if _block_cd <= 0.0:
				_block_until = maxf(_block_until, _time + tti + BLOCK_LINGER)
				_set_block(true)
				_face(_threat_point)
			if tti <= delta * 2.0:
				plan["done"] = true
		_:
			# Unguarded: occasionally sidestep a bolt that is still far enough away.
			if _dodge_cd <= 0.0 and tti > 0.18 and _rng.randf() < 0.5:
				var side := Vector3.UP.cross(_flat(chest_to(bolt))).normalized() * (1.0 if _rng.randf() < 0.5 else -1.0)
				_cmd("ai_dodge", [side])
				_dodge_cd = 1.4
			plan["done"] = true


## Smart Perfect-Deflect target redirect: bends deflected bolts into uncovered or flanking Clones!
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
	for t in _scan_troopers():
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
	if active == _holding_block:
		return
	_holding_block = active
	_cmd("ai_defend_hold", [active])


# -----------------------------------------------------------------------------
# Thinking
# -----------------------------------------------------------------------------

func _think() -> void:
	_cached_troopers = _scan_troopers()
	target = _choose_target()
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
		State.PUSH_CHARGE, State.PULL_FOLLOWUP, State.FORCE_LIFT:
			return # Committed actions finish in _act.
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
			_high_ground_cd = HIGH_GROUND_COOLDOWN
			_set_state(State.HIGH_GROUND)
			return

	var retreat_thresh := float(prof["retreat_hp"])
	if hp_ratio < retreat_thresh and _retreat_cd <= 0.0 and target != null and nearest_d < 18.0:
		_retreat_goal = _pick_retreat_point()
		_retreat_cd = RETREAT_COOLDOWN
		_set_state(State.RETREAT)
		return
	var push_min_cluster := 2 if (personality == Personality.CONSULAR) else PUSH_CLUSTER_COUNT
	if _cluster_count >= push_min_cluster and _push_cd <= 0.0:
		_push_dir = _flat(_cluster_center - jedi.global_position)
		_push_released = false
		_set_state(State.PUSH_CHARGE)
		return

	# Force-Lift & Object Telekinesis: Consulars aggressively hurl PhysicsProp crates/debris & entrenched Clones!
	var lift_cand := _pick_force_lift_or_prop_target(float(prof["prop_throw_bias"]))
	if lift_cand != null:
		_start_force_lift(lift_cand, cd_scale)
		return

	if target == null:
		_set_state(State.HUNT)
		return
	var d := _dist(target)
	if _pull_cd <= 0.0 and d >= PULL_MIN_RANGE and d <= PULL_MAX_RANGE and _is_isolated(target) and _has_los(target):
		var aim := _aim_dir_to(target)
		_set_aim_dir(aim)
		var pulled = null
		if _argc("ai_force_pull") >= 1:
			pulled = jedi.call("ai_force_pull", aim)
		elif jedi.has_method("ai_force_pull"):
			pulled = jedi.call("ai_force_pull")
		if pulled is Node3D:
			target = pulled
		_pull_cd = PULL_COOLDOWN * cd_scale
		_set_state(State.PULL_FOLLOWUP)
		return
	if d <= MELEE_RANGE:
		_set_state(State.MELEE)
	elif state == State.MELEE and d <= MELEE_EXIT_RANGE:
		return
	else:
		_set_state(State.HUNT)


func _set_state(s: State) -> void:
	if s == state:
		return
	state = s
	_state_t = 0.0
	if s == State.MELEE:
		_combo_count = 0
	if s == State.FLANK:
		_flank_side = -_flank_side
	if s == State.HIDE_AMBUSH:
		_set_block(false)
		_set_saber(false)
	elif s == State.MELEE or s == State.HUNT or s == State.PULL_FOLLOWUP or s == State.PUSH_CHARGE or s == State.FORCE_LIFT or s == State.RESCUE_ALLY or s == State.HIGH_GROUND:
		_set_saber(true)


func _count_troopers_within(radius: float) -> int:
	var r2 := radius * radius
	var my_pos := jedi.global_position
	var n := 0
	for t in _get_troopers():
		if t.global_position.distance_squared_to(my_pos) <= r2:
			n += 1
	return n


## Picks either a throwable PhysicsProp (object telekinesis) or a Clone Trooper to Force-Lift.
func _pick_force_lift_or_prop_target(prop_bias: float) -> Node3D:
	if _lift_cd > 0.0:
		return null
	var force_sys = jedi.get("force")
	if force_sys == null or not is_instance_valid(force_sys):
		return null
	if float(force_sys.get("force_energy")) < FORCE_LIFT_MIN_ENERGY:
		return null
	if force_sys.has_method("is_grabbing") and bool(force_sys.call("is_grabbing")):
		return null
	if force_sys.has_method("is_holding") and bool(force_sys.call("is_holding")):
		return null
	var trooper_cand := _pick_force_lift_target()
	var prop_cand := _pick_prop_throw_target()
	if prop_cand != null:
		if trooper_cand == null:
			return prop_cand
		# Prefer throwing a nearby prop into entrenched / clustered Troopers weighted by blade personality (Green Consular loves props!).
		var prefer_prop := _rng.randf() < (prop_bias * 0.65)
		if prefer_prop:
			return prop_cand
	return trooper_cand


## Finds a nearby throwable PhysicsProp with a living Clone Trooper target in hurling range.
func _pick_prop_throw_target() -> Node3D:
	var troopers := _get_troopers()
	if troopers.is_empty():
		return null
	var my_pos := jedi.global_position
	var best_prop: Node3D = null
	var best_score := INF
	for n in get_tree().get_nodes_in_group("physics_prop"):
		var p := n as Node3D
		if p == null or not is_instance_valid(p) or not p.is_inside_tree():
			continue
		if not ("is_force_throwable" in p and bool(p.get("is_force_throwable"))):
			continue
		if "is_force_grabbed" in p and bool(p.get("is_force_grabbed")):
			continue
		if "mass" in p and float(p.get("mass")) > PROP_THROW_MAX_MASS:
			continue
		var d := my_pos.distance_to(p.global_position)
		if d < PROP_THROW_MIN_RANGE or d > PROP_THROW_MAX_RANGE:
			continue
		if not _has_los(p):
			continue
		# Ensure there is a viable Clone Trooper within throw distance of the prop.
		var best_t_dist := INF
		var has_covered_t := false
		for t in troopers:
			var td := p.global_position.distance_to(t.global_position)
			if td <= PROP_THROW_TARGET_RANGE and td >= 2.2:
				if td < best_t_dist:
					best_t_dist = td
				if t.has_method("is_in_cover") and bool(t.call("is_in_cover")):
					has_covered_t = true
		if best_t_dist == INF:
			continue
		var score := d + best_t_dist * 0.35 - (5.5 if has_covered_t else 0.0)
		if score < best_score:
			best_score = score
			best_prop = p
	return best_prop


## Finds a nearby elevated gallery / balcony perch to break crossfire and set up an Aerial Heavy Drop.
func _pick_high_ground_perch() -> Dictionary:
	if level == null or not level.has_method("get_high_ground_perches"):
		return {}
	var perches: Array = level.call("get_high_ground_perches")
	if perches.is_empty():
		return {}
	var my_pos := jedi.global_position
	var troopers := _get_troopers()
	var best: Dictionary = {}
	var best_score := INF
	for raw in perches:
		if not (raw is Dictionary):
			continue
		var p: Dictionary = raw
		var ppos: Vector3 = p.get("pos", Vector3.ZERO)
		if _is_in_laat_zone(ppos):
			continue
		var dy := ppos.y - my_pos.y
		var flat_d := _flat_dist(my_pos, ppos)
		if dy < 1.1 or dy > 5.5 or flat_d > 16.0:
			continue
		var occupied := false
		for t in troopers:
			if t.global_position.distance_squared_to(ppos) < 9.0:
				occupied = true
				break
		if occupied:
			continue
		var score := flat_d + absf(dy - 3.6) * 0.8
		if score < best_score:
			best_score = score
			best = p
	return best


## Partner Synergy: finds a wounded (< 45% HP) ally Jedi surrounded by >= 2 Clone Troopers.
func _find_distressed_ally_jedi(my_hp_ratio: float) -> Node3D:
	if _rescue_cd > 0.0 or my_hp_ratio < RESCUE_ALLY_MIN_SELF_HP:
		return null
	var my_pos := jedi.global_position
	var troopers := _get_troopers()
	var best_ally: Node3D = null
	var best_d := RESCUE_ALLY_RANGE
	for other in get_tree().get_nodes_in_group("jedi"):
		var ally := other as CharacterBase
		if ally == null or ally == jedi or not is_instance_valid(ally) or ally.is_dead:
			continue
		var ally_hp := ally.health / maxf(ally.max_health, 1.0)
		if ally_hp >= RESCUE_ALLY_HP_RATIO:
			continue
		var d := my_pos.distance_to(ally.global_position)
		if d > best_d or _is_in_laat_zone(ally.global_position):
			continue
		var threat_count := 0
		for t in troopers:
			if t.global_position.distance_squared_to(ally.global_position) <= RESCUE_ALLY_THREAT_RADIUS * RESCUE_ALLY_THREAT_RADIUS:
				threat_count += 1
		if threat_count >= 2:
			best_d = d
			best_ally = ally
	return best_ally


func _pick_force_lift_target() -> Node3D:
	if _lift_cd > 0.0:
		return null
	var force_sys = jedi.get("force")
	if force_sys == null or not is_instance_valid(force_sys):
		return null
	if float(force_sys.get("force_energy")) < FORCE_LIFT_MIN_ENERGY:
		return null
	if force_sys.has_method("is_grabbing") and bool(force_sys.call("is_grabbing")):
		return null
	if force_sys.has_method("is_holding") and bool(force_sys.call("is_holding")):
		return null

	var best: Node3D = null
	var best_score := INF
	var troopers := _get_troopers()
	for t in troopers:
		var d := _dist(t)
		if d < FORCE_LIFT_MIN_RANGE or d > FORCE_LIFT_MAX_RANGE:
			continue
		if bool(t.get("is_force_grabbed")) or bool(t.get("is_force_held")):
			continue
		if t.has_method("is_thrown") and bool(t.call("is_thrown")):
			continue
		if not _has_los(t):
			continue
		var score := absf(d - 9.0)
		# Strongly prioritize lifting troopers entrenched in cover straight out of cover!
		if t.has_method("is_in_cover") and bool(t.call("is_in_cover")):
			score -= 14.0
		if t == target:
			score -= 2.5
		if t.get("is_player_controlled") == true:
			score -= 1.5
		# Bonus if another trooper is nearby to bowl into.
		for other in troopers:
			if other != t and other.global_position.distance_squared_to(t.global_position) <= 14.0 * 14.0:
				score -= 2.0
				break
		if score < best_score:
			best_score = score
			best = t
	return best


func _start_force_lift(lift_cand: Node3D, cd_scale: float = 1.0) -> bool:
	var hold_t := _rng.randf_range(FORCE_LIFT_HOLD_MIN, FORCE_LIFT_HOLD_MAX)
	var lift_h := _rng.randf_range(FORCE_LIFT_HEIGHT_MIN, FORCE_LIFT_HEIGHT_MAX)
	var is_prop := lift_cand.is_in_group("physics_prop")
	if is_prop:
		hold_t = _rng.randf_range(0.55, 0.95)
		lift_h = 2.0
	_lift_target = lift_cand
	_lift_early_throw = false
	_damaged_during_lift = false
	if not is_prop:
		target = lift_cand
	var aim := _aim_dir_to(lift_cand)
	_set_aim_dir(aim)
	_face(lift_cand.global_position, false)
	var argc := _argc("ai_force_grab")
	var grabbed = null
	if argc >= 4:
		grabbed = jedi.call("ai_force_grab", hold_t, true, lift_cand, lift_h)
	elif argc >= 3:
		grabbed = jedi.call("ai_force_grab", hold_t, true, lift_cand)
	elif jedi.has_method("ai_force_grab"):
		grabbed = jedi.call("ai_force_grab", hold_t, true)
	if grabbed == null:
		var force_sys = jedi.get("force")
		if force_sys == null or not (force_sys.has_method("is_grabbing") and bool(force_sys.call("is_grabbing"))):
			_lift_cd = 1.5
			_lift_target = null
			return false
	_lift_cd = _rng.randf_range(FORCE_LIFT_CD_MIN, FORCE_LIFT_CD_MAX) * cd_scale
	_set_state(State.FORCE_LIFT)
	return true


func _pick_hiding_spot() -> Dictionary:
	if level == null or not level.has_method("get_jedi_hiding_spots"):
		return {}
	var spots: Array = level.call("get_jedi_hiding_spots")
	if spots.is_empty():
		return {}
	var my_pos := jedi.global_position
	var troopers := _get_troopers()
	var claimed_ids := {}
	for other_j in get_tree().get_nodes_in_group("jedi"):
		if other_j == jedi or not is_instance_valid(other_j):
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
		var spos: Vector3 = spot.get("pos", Vector3.ZERO)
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
		# Avoid sanctuaries where a clone trooper is already standing right inside.
		for t in troopers:
			if t.global_position.distance_squared_to(spos) < 10.0 * 10.0:
				score += 45.0
		if score < best_score:
			best_score = score
			best_spot = spot
	return best_spot


## Retracting the blade in dark corridors makes the Jedi nearly invisible to troopers (9 m detection).
func _set_saber(lit: bool) -> void:
	var saber = jedi.get("lightsaber")
	if saber == null or not is_instance_valid(saber):
		return
	var cur = saber.get("is_ignited")
	if cur != null and bool(cur) == lit:
		return
	if lit and saber.has_method("ignite"):
		saber.call("ignite")
	elif not lit and saber.has_method("retract"):
		saber.call("retract")


func _choose_target() -> Node3D:
	var best: Node3D = null
	var best_score := INF
	for t in _get_troopers():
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
		var hp = t.get("health")
		if hp != null and float(hp) < 50.0:
			score -= 1.5
		if t.get("is_player_controlled") == true:
			score -= 1.0
		# Spread 4 Jedi across different troopers instead of dogpiling one target.
		for other_j in get_tree().get_nodes_in_group("jedi"):
			if other_j == jedi or not is_instance_valid(other_j):
				continue
			var other_ai := other_j.get_node_or_null("JediAI") as JediAI
			if other_ai != null and other_ai.target == t:
				score += 3.0
		if score < best_score:
			best_score = score
			best = t
	return best


func _update_cluster() -> void:
	_cluster_count = 0
	var sum := Vector3.ZERO
	var my_pos := jedi.global_position
	for t in _get_troopers():
		if t.global_position.distance_to(my_pos) <= PUSH_CLUSTER_RADIUS:
			_cluster_count += 1
			sum += t.global_position
	if _cluster_count > 0:
		_cluster_center = sum / float(_cluster_count)


func _is_isolated(t: Node3D) -> bool:
	for o in _get_troopers():
		if o != t and o.global_position.distance_to(t.global_position) < PULL_ISOLATION_RADIUS:
			return false
	return true


func _pick_retreat_point() -> Vector3:
	var my_pos := jedi.global_position
	var away := Vector3.ZERO
	for t in _get_troopers():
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


func _act_hunt(_delta: float) -> void:
	if target == null or not is_instance_valid(target) or _is_in_laat_zone(target.global_position):
		return
	var d := _dist(target)
	_try_force_jump_to(target)
	var goal := target.global_position
	# Zig-zag approach while bolts are flying.
	if d > 6.0 and _recent_threats > 1.0:
		var to_t := _flat(goal - jedi.global_position)
		var zig := goal + Vector3.UP.cross(to_t).normalized() * sin(_time * 2.4) * 3.0
		if not _is_in_laat_zone(zig):
			goal = zig
	# Composed, cautious Jedi stalking by default; only sprint when charging across open fire in HECTIC_ASSAULT.
	var phase := BattleDirectorScript.get_phase()
	if d > 9.5 and _recent_threats < 0.8:
		_move_to_scaled(goal, false, 0.48)
	elif d > 14.0 and _recent_threats >= 1.8 and phase == BattleDirectorScript.Phase.HECTIC_ASSAULT:
		_move_to_scaled(goal, true, 0.92)
	else:
		_move_to_scaled(goal, false, 0.72)


func _act_melee(_delta: float) -> void:
	if target == null or not is_instance_valid(target) or _is_dead(target):
		_set_state(State.HUNT)
		return
	var d := _dist(target)
	if d > MELEE_EXIT_RANGE:
		_set_state(State.HUNT)
		return
	_face(target.global_position, false)
	if d > MELEE_RANGE * 0.8:
		_move_dir(_flat(target.global_position - jedi.global_position), false, 0.5)
	if _holding_block or _combo_t > 0.0:
		return
	var prof := get_personality_profile()
	var heavy_ch := float(prof["heavy_chance"])
	var heavy_cd_s := float(prof["heavy_cd_scale"])
	var combo_pause := float(prof["combo_pause"])
	if _combo_count == 0 and _heavy_cd <= 0.0 and _rng.randf() < heavy_ch:
		_cmd("ai_heavy_attack", [])
		_heavy_cd = HEAVY_COOLDOWN * heavy_cd_s
		_combo_t = 0.82
		return
	_cmd("ai_light_attack", [])
	_combo_count += 1
	if _combo_count >= 3:
		_combo_count = 0
		_combo_t = combo_pause + _rng.randf_range(0.0, 0.22)
	else:
		_combo_t = LIGHT_GAP + _rng.randf_range(0.0, 0.06)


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


func _act_force_lift(_delta: float) -> void:
	var force_sys: Variant = jedi.get("force")
	var still_grabbing: bool = force_sys != null and force_sys.has_method("is_grabbing") and bool(force_sys.call("is_grabbing"))
	if not still_grabbing:
		if _state_t > 0.25:
			_lift_target = null
			_set_state(State.HUNT)
		return
	var grabbed: Node3D = force_sys.get("grabbed_target") as Node3D
	if grabbed == null or not is_instance_valid(grabbed):
		_lift_target = null
		_set_state(State.HUNT)
		return
	var throw_dir := _compute_lift_throw_dir(grabbed)
	_set_aim_dir(throw_dir)
	# Under heavy incoming blaster fire or hit during lift: early protective throw to resume saber defense.
	if not _lift_early_throw and _state_t >= 0.45 and (_recent_threats >= 2.0 or _damaged_during_lift):
		_lift_early_throw = true
		_cmd("ai_force_throw", [])
		return
	if _state_t >= 2.6:
		_cmd("ai_force_throw", [])
		_lift_target = null
		_set_state(State.HUNT)


func _compute_lift_throw_dir(grabbed: Node3D) -> Vector3:
	var gpos := grabbed.global_position
	var best_cluster_dir := Vector3.ZERO
	var best_cluster_score := INF
	# 1) Prefer hurling the lifted clone directly into another trooper or trooper cluster within 18 m.
	for other in _get_troopers():
		if other == grabbed or not is_instance_valid(other):
			continue
		var d := gpos.distance_to(other.global_position)
		if d < 2.0 or d > 18.0:
			continue
		var score := d
		for neighbor in _get_troopers():
			if neighbor != grabbed and neighbor != other and neighbor.global_position.distance_squared_to(other.global_position) <= 16.0:
				score -= 4.0
		if score < best_cluster_score:
			best_cluster_score = score
			best_cluster_dir = ((other.global_position + Vector3.UP * 1.1) - gpos).normalized()
	if best_cluster_dir.length_squared() > 0.001:
		return best_cluster_dir
	# 2) Otherwise hurl violently into the nearest solid wall or pillar!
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
	var ppos: Vector3 = _perch_spot.get("pos", jedi.global_position)
	var flat_d := _flat_dist(jedi.global_position, ppos)
	var dy := ppos.y - jedi.global_position.y
	if _pending_drop_heavy:
		if target != null and is_instance_valid(target) and not _is_dead(target):
			_face(target.global_position, false)
			_move_dir(_flat(target.global_position - jedi.global_position), true, 1.0)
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
	# Perched on high ground: recover briefly while watching for a Clone Trooper below for an Aerial Heavy Drop!
	_perch_hold_t += delta
	var drop_target: Node3D = null
	var best_d := HIGH_GROUND_DROP_RANGE
	for t in _get_troopers():
		var fd := _flat_dist(jedi.global_position, t.global_position)
		if fd <= best_d and t.global_position.y < jedi.global_position.y - 0.8:
			best_d = fd
			drop_target = t
	if drop_target != null and _perch_hold_t >= 0.45:
		target = drop_target
		_face(drop_target.global_position, false)
		_move_dir(_flat(drop_target.global_position - jedi.global_position), true, 1.0)
		if jedi.is_on_floor() and _jump_cd <= 0.0:
			_force_jump(0.35)
		_pending_drop_heavy = true
		return
	if target != null and is_instance_valid(target):
		_face(target.global_position)
	if _perch_hold_t >= HIGH_GROUND_HOLD_MAX:
		_perch_spot = {}
		_set_state(State.HUNT)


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
	for t in _get_troopers():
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
		# Unleash Force Push to blast Troopers off the wounded partner Jedi!
		_push_dir = _flat(center - jedi.global_position)
		_push_released = false
		_rescue_ally = null
		_set_state(State.PUSH_CHARGE)
		return
	if nearest_d <= MELEE_RANGE:
		_rescue_ally = null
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
	var spos: Vector3 = _hide_spot.get("pos", jedi.global_position)
	var flat_d := _flat_dist(jedi.global_position, spos)
	var dy := absf(jedi.global_position.y - spos.y)
	if flat_d > 1.8 or dy > 1.5:
		_hide_arrived = false
		_move_to_scaled(spos, false, 0.42)
	else:
		_hide_arrived = true
		var ambush_dir: Vector3 = _hide_spot.get("ambush_dir", Vector3.FORWARD)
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
	for t in _get_troopers():
		var d := my_pos.distance_to(t.global_position)
		# Trigger if trooper / player enters ambush range (8.5 m with LOS, or 5.5 m hearing).
		if d <= STEALTH_AMBUSH_RANGE and (d <= 5.5 or _has_los(t)):
			if d < closest_d:
				closest_d = d
				closest_intruder = t
			continue
		# Also trigger if a trooper (including human player) sweeps a flashlight beam across us!
		if d < STEALTH_FLASHLIGHT_RANGE and t.get("flashlight_on") == true:
			var fpos: Vector3 = t.call("get_flashlight_position") if t.has_method("get_flashlight_position") else (t.global_position + Vector3.UP * 1.4)
			var fdir: Vector3 = t.call("get_flashlight_direction") if t.has_method("get_flashlight_direction") else (-t.global_transform.basis.z)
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
	# Snap-hiss lightsaber ignition + explosive Force opener!
	_set_saber(true)
	BattleDirectorScript.report_event("ambush", jedi.global_position)
	var d := _dist(intruder)
	var cd_scale := float(BattleDirectorScript.get_phase_params().get("force_cd_scale", 1.0)) * float(get_personality_profile()["force_cd_scale"])
	_face(intruder.global_position, false)
	_set_aim_dir(_aim_dir_to(intruder))
	if d >= FORCE_LIFT_MIN_RANGE and d <= FORCE_LIFT_MAX_RANGE and _lift_cd <= 0.0:
		var force_sys = jedi.get("force")
		if force_sys != null and float(force_sys.get("force_energy")) >= FORCE_LIFT_MIN_ENERGY:
			if _start_force_lift(intruder, cd_scale):
				return
	if d <= 7.5 and _push_cd <= 0.0:
		_push_dir = _flat(intruder.global_position - jedi.global_position)
		_push_released = false
		_set_state(State.PUSH_CHARGE)
		return
	if d >= PULL_MIN_RANGE and d <= PULL_MAX_RANGE and _pull_cd <= 0.0 and _has_los(intruder):
		var aim := _aim_dir_to(intruder)
		if _argc("ai_force_pull") >= 1:
			jedi.call("ai_force_pull", aim)
		elif jedi.has_method("ai_force_pull"):
			jedi.call("ai_force_pull")
		_pull_cd = PULL_COOLDOWN * cd_scale
		_set_state(State.PULL_FOLLOWUP)
		return
	if d <= MELEE_RANGE:
		_set_state(State.MELEE)
	else:
		_set_state(State.HUNT)


func _act_pull_followup(_delta: float) -> void:
	if target == null or not is_instance_valid(target) or _is_dead(target) or _state_t > PULL_FOLLOWUP_TIME:
		_set_state(State.HUNT)
		return
	var d := _dist(target)
	_face(target.global_position)
	var held = target.get("is_force_held")
	if d <= STAB_RANGE or (held != null and bool(held) and _state_t > 0.45):
		if jedi.has_method("ai_force_stab"):
			_cmd("ai_force_stab", [])
		elif jedi.has_method("ai_saber_stab"):
			_cmd("ai_saber_stab", [])
		else:
			_cmd("ai_heavy_attack", [])
		_heavy_cd = HEAVY_COOLDOWN
		_set_state(State.MELEE)
		_combo_t = 0.6
		return
	if _state_t > 0.35:
		_move_to_scaled(target.global_position, false, 0.78)


func _act_flank(_delta: float) -> void:
	if target == null or not is_instance_valid(target) or _is_in_laat_zone(target.global_position):
		_set_state(State.HUNT)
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
	if dir.length_squared() < 0.0001:
		return
	_moving = true
	_ai_move(dir, speed_scale, sprint)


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


func _update_stuck(delta: float) -> void:
	if not _moving:
		_stuck_t = 0.0
		_stuck_ref = jedi.global_position
		return
	_stuck_t += delta
	if _stuck_t < 1.4:
		return
	var moved := jedi.global_position.distance_to(_stuck_ref)
	_stuck_t = 0.0
	_stuck_ref = jedi.global_position
	if moved < 0.4 and _jump_cd <= 0.0 and jedi.is_on_floor():
		_force_jump(0.7)


func _path_clear(a: Vector3, b: Vector3) -> bool:
	var space := jedi.get_world_3d().direct_space_state
	var q := PhysicsRayQueryParameters3D.create(a + Vector3.UP * 1.0, b + Vector3.UP * 1.0, LOS_MASK, [jedi.get_rid()])
	return space.intersect_ray(q).is_empty()


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------

func _cmd(method: String, args: Array) -> void:
	if jedi != null and jedi.has_method(method):
		jedi.callv(method, args)


func _argc(method: String) -> int:
	if jedi == null or not jedi.has_method(method):
		return -1
	return jedi.get_method_argument_count(method)


func _get_troopers() -> Array[Node3D]:
	if not _cached_troopers.is_empty():
		var valid: Array[Node3D] = []
		for t in _cached_troopers:
			if is_instance_valid(t) and not _is_dead(t):
				valid.append(t)
		return valid
	return _scan_troopers()


func _scan_troopers() -> Array[Node3D]:
	var out: Array[Node3D] = []
	for n in get_tree().get_nodes_in_group("trooper"):
		if n is Node3D and not _is_dead(n):
			out.append(n)
	return out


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
	var dead = n.get("is_dead")
	return dead is bool and dead


## Debug/HUD helper: current state name.
func get_state_name() -> String:
	return State.keys()[state]
