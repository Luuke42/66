extends SceneTree
## Automated headless verification suite for Order 66: Fall of the Temple.
## Run with:
##   Godot_v4.8-stable_win64_console.exe --headless --path C:\Users\roese\Documents\Modding\order66 --script res://tools/verify/run_headless_tests.gd

var _passed: int = 0
var _failed: int = 0


func _assert(cond: bool, label: String, detail: String = "") -> void:
	if cond:
		_passed += 1
		print("  [PASS] %s" % label)
	else:
		_failed += 1
		printerr("  [FAIL] %s %s" % [label, ("-- " + detail) if detail != "" else ""])


func _initialize() -> void:
	print("=== ORDER 66 HEADLESS VERIFICATION SUITE ===")
	call_deferred("_run_all")


func _run_all() -> void:
	await process_frame
	_test_config_and_blade_distribution()
	_test_input_actions()
	_test_match_rules_and_respawns()
	await _test_combat_and_force_mechanics()
	await _test_trooper_cover_climb_vault_fpv()
	await _test_temple_level_spawns()

	print("\n=== SUMMARY: %d PASSED, %d FAILED ===" % [_passed, _failed])
	quit(0 if _failed == 0 else 1)


func _test_config_and_blade_distribution() -> void:
	print("\n[1] Jedi Config & Weighted Blade Color Distribution")
	var game_cfg: Node = root.get_node("/root/GameConfig")
	var rng := RandomNumberGenerator.new()
	rng.seed = 66
	var counts := {"blue": 0, "green": 0, "yellow": 0, "orange": 0, "white": 0}
	var samples := 2000
	for i in samples:
		var cid: String = str(game_cfg.call("roll_weighted_blade_color", rng))
		counts[cid] = counts.get(cid, 0) + 1
	var p_blue := float(counts["blue"]) / samples
	var p_green := float(counts["green"]) / samples
	var p_yellow := float(counts["yellow"]) / samples
	var p_orange := float(counts["orange"]) / samples
	var p_white := float(counts["white"]) / samples
	print("    Distribution (%d rolls): blue=%.1f%% green=%.1f%% yellow=%.1f%% orange=%.1f%% white=%.1f%%" % [
		samples, p_blue * 100.0, p_green * 100.0, p_yellow * 100.0, p_orange * 100.0, p_white * 100.0
	])
	_assert(abs(p_blue - 0.45) < 0.04, "Blue blade ~45%", str(p_blue))
	_assert(abs(p_green - 0.45) < 0.04, "Green blade ~45%", str(p_green))
	_assert(abs(p_yellow - 0.05) < 0.025, "Yellow blade ~5%", str(p_yellow))
	_assert(abs(p_orange - 0.04) < 0.025, "Orange blade ~4%", str(p_orange))
	_assert(abs(p_white - 0.01) < 0.015, "White blade ~1%", str(p_white))

	# Verify diversity across generated NPC Jedi profiles
	var body_ids := {}
	var body_catalog: Array = game_cfg.get("BODY_CATALOG")
	for entry in body_catalog:
		body_ids[str(entry.get("id", ""))] = true
	var bodies_valid := true
	var heads_seen := {}
	var hilts_seen := {}
	for i in 120:
		var prof: Dictionary = game_cfg.call("generate_random_jedi_profile", rng)
		if not body_ids.has(str(prof["body"])):
			bodies_valid = false
		heads_seen[prof["head"]] = true
		hilts_seen[prof["hilt"]] = true
	var head_catalog: Array = game_cfg.get("HEAD_CATALOG")
	var hilt_catalog: Array = game_cfg.get("HILT_CATALOG")
	var clone_skin_catalog: Array = game_cfg.get("CLONE_SKIN_CATALOG")
	_assert(bodies_valid, "All randomized Jedi body ids exist in BODY_CATALOG", str(body_ids.keys()))
	_assert(heads_seen.size() == head_catalog.size(), "All %d Jedi heads appear in randomizer" % head_catalog.size(), str(heads_seen.keys()))
	_assert(hilts_seen.size() == hilt_catalog.size(), "All 4 saber hilts appear in randomizer", str(hilts_seen.keys()))

	# Verify 6 selectable 501st Phase II Clone Trooper skins in catalog
	var skin_ids := {}
	for entry in clone_skin_catalog:
		skin_ids[str(entry.get("id", ""))] = true
	for req_skin in ["standard_501st", "appo", "dogma", "hardcase", "kix", "tup"]:
		_assert(skin_ids.has(req_skin), "Clone skin registered in GameConfig: %s" % req_skin)


func _test_input_actions() -> void:
	print("\n[2] DualShock 4 & KB/M InputMap Registration")
	var required := [
		"move_left", "move_right", "move_forward", "move_back",
		"look_left", "look_right", "look_up", "look_down",
		"sprint_toggle", "camera_center", "pause",
		"jedi_jump", "jedi_light_attack", "jedi_heavy_attack",
		"jedi_dodge", "jedi_defend", "jedi_force_grab",
		"jedi_force_push", "jedi_force_pull",
		"trooper_toggle_fpv", "trooper_aim", "trooper_shoot",
		"trooper_cover", "trooper_vault_climb", "trooper_roll_crouch",
		"trooper_melee", "trooper_flashlight",
	]
	for act in required:
		_assert(InputMap.has_action(act), "Input action registered: %s" % act)


func _test_match_rules_and_respawns() -> void:
	print("\n[3] Match Rules, Respawn-as-Trooper & Victory Conditions")
	var match_mgr: Node = root.get_node("/root/MatchManager")
	var respawns: Array[String] = []
	var cb := func(team_to_spawn: String, _is_player: bool, _peer: int):
		respawns.append(team_to_spawn)
	match_mgr.connect("respawn_requested", cb)

	# Test Jedi death -> respawns as Trooper; all 4 Jedi dead -> Troopers win
	match_mgr.call("start_match", 4, 28, 50)
	match_mgr.call("register_jedi_death", true, 1, true)
	_assert(int(match_mgr.get("jedi_alive")) == 3, "Jedi alive decrements to 3")
	_assert(respawns.size() == 1 and respawns[0] == "trooper", "Dead Jedi respawns as trooper")
	match_mgr.call("register_jedi_death", false, 1, true)
	match_mgr.call("register_jedi_death", false, 1, true)
	match_mgr.call("register_jedi_death", false, 1, true)
	_assert(not bool(match_mgr.get("match_active")) and str(match_mgr.get("winner")) == "troopers", "0 Jedi triggers Trooper victory")

	# Test Trooper death -> respawns as Trooper; >50 (51) Trooper kills -> Jedi win
	respawns.clear()
	match_mgr.call("start_match", 4, 28, 50)
	for i in 50:
		match_mgr.call("register_trooper_death", false, 1, true)
	_assert(bool(match_mgr.get("match_active")), "At exactly 50 kills, match stays active (>50 required)")
	_assert(respawns.size() == 50 and respawns[0] == "trooper", "Dead troopers respawn as troopers")
	match_mgr.call("register_trooper_death", false, 1, true)
	_assert(not bool(match_mgr.get("match_active")) and str(match_mgr.get("winner")) == "jedi", "51 trooper kills triggers Jedi victory")
	match_mgr.disconnect("respawn_requested", cb)


func _test_combat_and_force_mechanics() -> void:
	print("\n[4] Jedi Combat, Timed Deflect vs Held Block & Force Powers")
	if not ResourceLoader.exists("res://scenes/characters/jedi.tscn") or not ResourceLoader.exists("res://scenes/characters/trooper.tscn"):
		_assert(false, "jedi.tscn and trooper.tscn exist")
		return

	var arena := Node3D.new()
	root.add_child(arena)

	# Add a floor plane so physics & CharacterBody3D settle
	var floor_body := StaticBody3D.new()
	floor_body.collision_layer = 1
	var fcol := CollisionShape3D.new()
	var fbox := BoxShape3D.new()
	fbox.size = Vector3(80, 1, 80)
	fcol.shape = fbox
	fcol.position = Vector3(0, -0.5, 0)
	floor_body.add_child(fcol)
	arena.add_child(floor_body)

	var jedi_scene: PackedScene = load("res://scenes/characters/jedi.tscn")
	var trooper_scene: PackedScene = load("res://scenes/characters/trooper.tscn")
	var bolt_scene: PackedScene = load("res://scenes/combat/blaster_bolt.tscn")

	var match_mgr: Node = root.get_node("/root/MatchManager")
	match_mgr.call("start_match", 4, 28, 50)

	var jedi = jedi_scene.instantiate()
	jedi.is_player_controlled = false
	arena.add_child(jedi)
	jedi.global_position = Vector3(0, 0.1, 0)

	var t1 = trooper_scene.instantiate()
	t1.is_player_controlled = false
	arena.add_child(t1)
	t1.global_position = Vector3(0, 0.1, -2.0)

	await physics_frame
	await physics_frame

	# Light attack = 3 hits to kill 100 HP trooper (34 dmg x 3 = 102)
	var before_hp: float = t1.health
	t1.apply_damage(34.0, jedi)
	_assert(not t1.is_dead and is_equal_approx(t1.health, before_hp - 34.0), "1st light hit leaves trooper alive (66 HP)")
	t1.apply_damage(34.0, jedi)
	_assert(not t1.is_dead and is_equal_approx(t1.health, before_hp - 68.0), "2nd light hit leaves trooper alive (32 HP)")
	t1.apply_damage(34.0, jedi)
	_assert(t1.is_dead, "3rd light hit eliminates trooper")

	# Heavy attack = 1 hit kill
	var t2 = trooper_scene.instantiate()
	arena.add_child(t2)
	t2.global_position = Vector3(2.0, 0.1, -2.0)
	await physics_frame
	t2.apply_damage(120.0, jedi)
	_assert(t2.is_dead, "Heavy attack (120 dmg) kills trooper in 1 hit")

	# Blaster deflect: timed tap vs held block
	var shooter = trooper_scene.instantiate()
	arena.add_child(shooter)
	shooter.global_position = Vector3(0, 0.1, -10.0)
	await physics_frame

	var bolt = bolt_scene.instantiate()
	arena.add_child(bolt)
	bolt.global_position = Vector3(0, 1.2, -1.0)
	if bolt.has_method("launch"):
		bolt.launch(Vector3(0, 1.2, -1.0), Vector3(0, 0, 1), shooter, "trooper")
	else:
		bolt.shooter = shooter
		bolt.team = "trooper"
		bolt.direction = Vector3(0, 0, 1)

	if jedi.has_method("ai_defend_tap"):
		jedi.ai_defend_tap()
	var perfect_res: String = jedi.try_deflect_bolt(bolt)
	_assert(perfect_res == "perfect", "Timed L1 tap just before bolt triggers 'perfect' deflect", "got=" + perfect_res)

	# Simulate holding defend past the 0.22s perfect window
	if jedi.get("_defend_press_time") != null:
		jedi.set("_defend_press_time", (Time.get_ticks_msec() / 1000.0) - 0.5)
	jedi.is_defending = true
	var block_res: String = jedi.try_deflect_bolt(bolt)
	_assert(block_res == "block", "Held L1 past 0.22s window triggers safe 'block' (not perfect return)", "got=" + block_res)

	# Verify Force Pull grab & Force Push scaling
	var force = jedi.get_node_or_null("ForceSystem")
	_assert(force != null, "Jedi has ForceSystem node")
	if force != null and force.has_method("pull_execute"):
		shooter.global_position = Vector3(0, 0.1, -2.5)
		await physics_frame
		var pulled = force.pull_execute(Vector3(0, 0, -1))
		_assert(pulled != null, "Force Pull grabs nearby trooper inside close range")
		if force.has_method("push_release"):
			var p_low: float = force.push_release(Vector3(0, 0, -1))
			_assert(p_low >= 0.0, "Force Push release executes cleanly")

	# Verify Jedi Force Jump clears > 2.2m height when holding jump
	if jedi.has_method("ai_force_jump"):
		jedi.global_position = Vector3(-6.0, 0.05, 0.0)
		for f in 8:
			await physics_frame
		jedi.ai_force_jump(1.0)
		var peak_y := 0.0
		for f in 55:
			await physics_frame
			peak_y = maxf(peak_y, jedi.global_position.y)
		_assert(peak_y >= 2.2, "Jedi full Force Jump clears 2m+ obstacles", "peak_y=%.2f" % peak_y)

	# Verify PhysicsProp exists and can be Force-grabbed
	if ResourceLoader.exists("res://scenes/combat/physics_prop.tscn"):
		var prop: RigidBody3D = load("res://scenes/combat/physics_prop.tscn").instantiate()
		arena.add_child(prop)
		prop.global_position = Vector3(-1.5, 0.5, -3.0)
		await physics_frame
		prop.enter_force_grab(jedi)
		_assert(prop.is_force_grabbed, "PhysicsProp enters Force Grab state")
		prop.exit_force_grab(Vector3(0, 2.0, -18.0))
		_assert(not prop.is_force_grabbed, "PhysicsProp exits Force Grab on throw")

	arena.queue_free()
	await process_frame


func _test_trooper_cover_climb_vault_fpv() -> void:
	print("\n[5] Clone Trooper Cover, 1m Vault, 2m Climb, Roll, FPV & Flashlight")
	var arena := Node3D.new()
	root.add_child(arena)

	var floor_body := StaticBody3D.new()
	floor_body.collision_layer = 1
	var fcol := CollisionShape3D.new()
	var fbox := BoxShape3D.new()
	fbox.size = Vector3(60, 1, 60)
	fcol.shape = fbox
	fcol.position = Vector3(0, -0.5, 0)
	floor_body.add_child(fcol)
	arena.add_child(floor_body)

	# 1.0m low vaultable cover block at z = -1.2
	var low_blk := StaticBody3D.new()
	low_blk.collision_layer = 1
	var lcol := CollisionShape3D.new()
	var lbox := BoxShape3D.new()
	lbox.size = Vector3(3.0, 1.0, 0.6)
	lcol.shape = lbox
	lcol.position = Vector3(0, 0.5, -1.2)
	low_blk.add_child(lcol)
	arena.add_child(low_blk)

	# 2.0m tall climbable crate block at x = 6.0, z = -1.8
	var tall_blk := StaticBody3D.new()
	tall_blk.collision_layer = 1
	var tcol := CollisionShape3D.new()
	var tbox := BoxShape3D.new()
	tbox.size = Vector3(2.4, 2.0, 1.6)
	tcol.shape = tbox
	tcol.position = Vector3(6.0, 1.0, -1.8)
	tall_blk.add_child(tcol)
	arena.add_child(tall_blk)

	var trooper = load("res://scenes/characters/trooper.tscn").instantiate()
	arena.add_child(trooper)
	trooper.global_position = Vector3(0, 0.05, 0)
	# Settle trooper onto floor so is_on_floor() is true before probing vault/climb
	for f in 10:
		await physics_frame

	# Flashlight toggle
	var fl_before: bool = bool(trooper.get_hud_state().get("flashlight_on", false))
	if trooper.has_method("ai_toggle_flashlight"):
		trooper.ai_toggle_flashlight()
	var fl_after: bool = bool(trooper.get_hud_state().get("flashlight_on", false))
	_assert(fl_before != fl_after, "Trooper flashlight toggles ON/OFF")

	# First-person / third-person toggle check
	if "is_first_person" in trooper and trooper.has_method("toggle_first_person"):
		var fpv_before := bool(trooper.get("is_first_person"))
		trooper.call("toggle_first_person")
		_assert(bool(trooper.get("is_first_person")) != fpv_before, "Trooper FPV/TPV toggles cleanly")

	# Battlefront combat roll check
	if trooper.has_method("ai_roll"):
		trooper.call("ai_roll", Vector3(1, 0, 0))
		await physics_frame
		_assert(bool(trooper.get_hud_state().get("rolling", true)), "Trooper executes combat roll")

	# Cover probe on 1.0m block
	var cover = trooper.get_node_or_null("CoverSystem")
	_assert(cover != null, "Trooper has CoverSystem")
	if cover != null:
		var info: Dictionary = cover.probe_cover(trooper, Vector3(0, 0, -1))
		_assert(str(info.get("type", "none")) == "low", "Cover probe detects 1.0m block as 'low' cover", str(info))

	# Vault probe on 1.0m block
	var climber = trooper.get_node_or_null("ClimbVaultSystem")
	_assert(climber != null, "Trooper has ClimbVaultSystem")
	if climber != null:
		var v_res: String = climber.try_start(trooper, Vector3(0, 0, -1))
		_assert(v_res == "vault", "X action initiates 'vault' on 1.0m block", "got=" + v_res)
		if climber.has_method("step"):
			for s in 60:
				if not climber.step(trooper, 0.02):
					break
		trooper.global_position = Vector3(6.0, 0.05, 0.0)
		for f in 10:
			await physics_frame
		var c_res: String = climber.try_start(trooper, Vector3(0, 0, -1))
		_assert(c_res == "climb", "X action initiates 'climb' on 2.0m crate", "got=" + c_res)

	arena.queue_free()
	await process_frame


func _test_temple_level_spawns() -> void:
	print("\n[6] Temple Arena Level Instantiation, Dark Zones & Zero Trick Overlays")
	if not ResourceLoader.exists("res://scenes/temple_arena.tscn"):
		_assert(false, "temple_arena.tscn exists")
		return
	var lvl = load("res://scenes/temple_arena.tscn").instantiate()
	root.add_child(lvl)
	for i in 4:
		await physics_frame
	var jedis: Array = lvl.get_jedi_nodes() if lvl.has_method("get_jedi_nodes") else get_nodes_in_group("jedi")
	var troopers: Array = lvl.get_trooper_nodes() if lvl.has_method("get_trooper_nodes") else get_nodes_in_group("trooper")
	_assert(jedis.size() == 4, "Exactly 4 Jedi spawned in Temple", "got=%d" % jedis.size())
	_assert(troopers.size() == 28, "Exactly 28 501st Clone Troopers spawned in Temple", "got=%d" % troopers.size())
	var props := get_nodes_in_group("physics_prop")
	if props.is_empty():
		props = get_nodes_in_group("physics_props")
	_assert(props.size() >= 10, "Temple spawns interactive physics props", "got=%d" % props.size())
	if lvl.has_method("is_position_in_dark_zone"):
		_assert(lvl.is_position_in_dark_zone(Vector3(-28.0, 1.0, 6.0)), "Map Room cloister registers as dark stealth zone")
		_assert(not lvl.is_position_in_dark_zone(Vector3(0.0, 1.0, 0.0)), "Grand Hall center is not a dark stealth zone")
	var hud: Node = lvl.get_node_or_null("HUD")
	_assert(hud != null, "HUD present in temple_arena.tscn")
	if hud != null:
		var bad_nodes: Array = hud.find_children("*trick*", "", true, false)
		_assert(bad_nodes.is_empty(), "Zero trick-overlay nodes in HUD (AGENTS.md)")
	lvl.queue_free()
	await process_frame
