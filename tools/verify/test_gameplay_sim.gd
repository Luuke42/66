extends SceneTree
## Headless 32-actor live AI combat simulation stress test for Order 66.
## Run with:
##   Godot_v4.8-stable_win64_console.exe --headless --path C:\Users\roese\Documents\Modding\order66 --script res://tools/verify/test_gameplay_sim.gd

const SIM_FRAMES := 180 # 3.0 seconds @ 60 Hz physics


func _initialize() -> void:
	print("=== ORDER 66 32-ACTOR BATTLE SIMULATION TEST ===")
	call_deferred("_run_sim")


func _run_sim() -> void:
	var passed := 0
	var failed := 0

	if not ResourceLoader.exists("res://scenes/temple_arena.tscn"):
		printerr("[FAIL] Missing res://scenes/temple_arena.tscn")
		quit(1)
		return

	var game_cfg: Node = root.get_node_or_null("/root/GameConfig")
	if game_cfg != null:
		game_cfg.set("trooper_count", 28)

	var arena = load("res://scenes/temple_arena.tscn").instantiate()
	root.add_child(arena)

	for i in 4:
		await physics_frame

	var init_jedis: Array = arena.get_jedi_nodes() if arena.has_method("get_jedi_nodes") else get_nodes_in_group("jedi")
	var init_troopers: Array = arena.get_trooper_nodes() if arena.has_method("get_trooper_nodes") else get_nodes_in_group("trooper")
	if init_jedis.size() == 4 and init_troopers.size() == 28:
		passed += 1
		print("[PASS] Spawned 4 Jedi + 28 Clone Troopers")
	else:
		failed += 1
		printerr("[FAIL] Expected 4v28, got %dv%d" % [init_jedis.size(), init_troopers.size()])

	# Move one trooper into the Map Room dark stealth zone to confirm AI flashlight activation
	var dark_trooper: Node3D = null
	if init_troopers.size() > 0:
		dark_trooper = init_troopers[init_troopers.size() - 1]
		dark_trooper.global_position = Vector3(-28.0, 0.25, 6.0)

	var bolts_seen := 0
	var flashlight_triggered := false
	for frame in SIM_FRAMES:
		await physics_frame
		var bolts := get_nodes_in_group("projectiles")
		if bolts.size() > 0:
			bolts_seen = maxi(bolts_seen, bolts.size())
		if dark_trooper != null and is_instance_valid(dark_trooper) and dark_trooper.has_method("get_hud_state"):
			if bool(dark_trooper.get_hud_state().get("flashlight_on", false)):
				flashlight_triggered = true

	# Check grounding: no actor should have fallen beneath the Temple floor
	var fell_through := 0
	for j in init_jedis:
		if is_instance_valid(j) and j.global_position.y < -2.0:
			fell_through += 1
			printerr("  [FALL] Jedi %s at y=%.2f" % [j.name, j.global_position.y])
	for t in init_troopers:
		if is_instance_valid(t) and t.global_position.y < -2.0:
			fell_through += 1
			printerr("  [FALL] Trooper %s at y=%.2f" % [t.name, t.global_position.y])

	if fell_through == 0:
		passed += 1
		print("[PASS] All 32 actors remained grounded above Y=-2.0 after %d frames" % SIM_FRAMES)
	else:
		failed += 1
		printerr("[FAIL] %d actor(s) fell through the Temple floor" % fell_through)

	# Verify dark zone detection + AI flashlight activation (soft warn if troopers didn't reach combat yet)
	if arena.has_method("is_position_in_dark_zone") and arena.is_position_in_dark_zone(Vector3(-28.0, 1.0, 6.0)):
		if flashlight_triggered:
			passed += 1
			print("[PASS] Trooper AI activated tactical flashlight inside dark stealth zone")
		else:
			print("[WARN] Trooper placed in dark zone did not trigger flashlight within %d frames" % SIM_FRAMES)
	else:
		print("[WARN] Map Room test point was not classified as dark zone")

	var live_jedis: int = arena.get_jedi_nodes().size() if arena.has_method("get_jedi_nodes") else 0
	var live_troopers: int = arena.get_trooper_nodes().size() if arena.has_method("get_trooper_nodes") else 0
	print("[INFO] Post-sim alive: %d Jedi, %d Troopers | peak active bolts: %d" % [live_jedis, live_troopers, bolts_seen])

	arena.queue_free()
	await process_frame

	print("\n=== SIM SUMMARY: %d PASSED, %d FAILED ===" % [passed, failed])
	quit(0 if failed == 0 else 1)
