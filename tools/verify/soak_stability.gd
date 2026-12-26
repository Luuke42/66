extends SceneTree
## Live GPU Vulkan stability & anti-jitter soak test for Order 66: Fall of the Temple (v1.5.0).
## Run WITHOUT --headless (windowed via ORDER66_WINDOWED=1):
##   Godot_v4.8-stable_win64_console.exe --xr-mode off --path <repo> --script res://tools/verify/soak_stability.gd

const TOTAL_FRAMES := 450


func _initialize() -> void:
	OS.set_environment("ORDER66_DISABLE_AUTO_UPDATE", "1")
	OS.set_environment("ORDER66_WINDOWED", "1")
	DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_WINDOWED)
	DisplayServer.window_set_size(Vector2i(1280, 720))
	call_deferred("_run_soak")


func _run_soak() -> void:
	print("=== ORDER 66 LIVE VULKAN STABILITY SOAK & MAX-28 FPS BENCH (%d frames) ===" % TOTAL_FRAMES)
	var game_cfg: Node = root.get_node_or_null("/root/GameConfig")
	if game_cfg != null:
		game_cfg.set("trooper_count", 28)
		game_cfg.set("quality_preset", "Balanced")
		game_cfg.call("apply_settings")
	var arena := (load("res://scenes/temple_arena.tscn") as PackedScene).instantiate() as Node3D
	root.add_child(arena)
	for i in 12:
		await process_frame

	var jedi := arena.call("get_player_node") as Node3D
	if jedi == null:
		printerr("[SOAK FAIL] Missing player Jedi node")
		quit(1)
		return
	var rig: Node3D = jedi.get_node_or_null("CameraRig") as Node3D
	if rig != null:
		rig.set("mouse_look_enabled", false)
		rig.set("stick_look_enabled", false)
	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	var cam: Camera3D = rig.get("camera") as Camera3D if rig != null else null
	var skel := jedi.get("skeleton") as Skeleton3D
	var hips_idx := skel.find_bone("Hips") if skel != null else -1

	var prev_cam_pos := cam.global_position if cam != null else Vector3.ZERO
	var prev_offset := (cam.global_position - jedi.global_position) if cam != null else Vector3.ZERO
	var prev_jedi_pos := jedi.global_position
	var prev_yaw := float(rig.get("yaw")) if rig != null else 0.0
	var prev_hit := -1.0
	var max_cam_offset_step := 0.0
	var min_hips_rel_y := INF
	var killed_count := 0
	var freed_count := 0

	var troopers: Array = arena.call("get_trooper_nodes")
	var killed_refs: Array = []
	var frame_times_ms: Array[float] = []
	var last_usec := Time.get_ticks_usec()
	print("[SOAK] Spawned %d troopers (quality=%s)" % [troopers.size(), str(game_cfg.get("quality_preset")) if game_cfg != null else "?"])

	for f in TOTAL_FRAMES:
		if not is_instance_valid(jedi):
			break
		# Keep the soak benchmark Jedi alive so 28 AAA-AI troopers cannot trigger ragdoll/respawn mid-bench.
		jedi.set("health", float(jedi.get("max_health")))
		# Smooth player motion, camera orbit, attacks, dodges & Force pushes
		var ang := float(f) * 0.025
		jedi.call("ai_move", Vector3(sin(ang), 0.0, cos(ang)), (f % 160) < 40, 0.9)
		if rig != null:
			rig.call("set_yaw_pitch", float(rig.get("yaw")) + 0.012, -0.18 + sin(ang * 0.7) * 0.05)

		if f == 30 or f == 90 or f == 170:
			jedi.call("_start_light_attack")
		elif f == 120 or f == 240:
			jedi.call("_start_heavy_attack")
		elif f == 150 or f == 290:
			jedi.call("_start_dodge")
		elif f == 200 or f == 320:
			jedi.call("ai_force_push", Vector3(0.0, 0.0, 1.0), 0.65)

		# Kill a batch of troopers to exercise Jolt ragdolls + corpse cleanup() + queue_free()
		if f >= 60 and f <= 300 and f % 20 == 0 and killed_count < troopers.size():
			var t := troopers[killed_count] as Node3D
			killed_count += 1
			if t != null and is_instance_valid(t) and not bool(t.get("is_dead")):
				t.call("apply_damage", 200.0, jedi, t.global_position + Vector3.UP * 1.2, Vector3(randf_range(-3.0, 3.0), 2.5, randf_range(-6.0, 6.0)))
				killed_refs.append(t)

		if f >= 180 and f % 25 == 0 and not killed_refs.is_empty():
			var raw_t: Variant = killed_refs.pop_front()
			if raw_t != null and is_instance_valid(raw_t):
				var old_t := raw_t as Node3D
				if old_t != null:
					var rs: Variant = old_t.get("ragdoll_system")
					if rs != null and is_instance_valid(rs):
						rs.call("cleanup")
					old_t.queue_free()
					freed_count += 1

		await process_frame

		var now_usec := Time.get_ticks_usec()
		if f >= 60:
			frame_times_ms.append(float(now_usec - last_usec) / 1000.0)
		last_usec = now_usec

		if cam != null and f > 15:
			var cur_hit := float(rig.get("_cur_arm_len")) if rig != null else -1.0
			var cur_yaw := float(rig.get("yaw")) if rig != null else 0.0
			var cur_offset := cam.global_position - jedi.global_position
			var offset_step := cur_offset.distance_to(prev_offset)
			if offset_step > max_cam_offset_step:
				max_cam_offset_step = offset_step
			if offset_step > 0.30:
				print("[SOAK OFFSET] f=%d offset_step=%.3fm prev_cam=%s cur_cam=%s prev_j=%s cur_j=%s prev_hit=%.2f cur_hit=%.2f prev_yaw=%.2f cur_yaw=%.2f state=%s" % [f, offset_step, str(prev_cam_pos), str(cam.global_position), str(prev_jedi_pos), str(jedi.global_position), prev_hit, cur_hit, prev_yaw, cur_yaw, str(jedi.call("get_state_name"))])
			prev_cam_pos = cam.global_position
			prev_offset = cur_offset
			prev_jedi_pos = jedi.global_position
			prev_yaw = cur_yaw
			prev_hit = cur_hit
		elif cam != null:
			prev_cam_pos = cam.global_position
			prev_offset = cam.global_position - jedi.global_position
			prev_jedi_pos = jedi.global_position
			prev_yaw = float(rig.get("yaw")) if rig != null else 0.0

		if skel != null and hips_idx >= 0 and not bool(jedi.get("is_dead")):
			var hips_world_y := (skel.global_transform * skel.get_bone_global_pose(hips_idx).origin).y
			var rel_y := hips_world_y - jedi.global_position.y
			if rel_y < min_hips_rel_y:
				min_hips_rel_y = rel_y

	frame_times_ms.sort()
	var sum_ms := 0.0
	for ms in frame_times_ms:
		sum_ms += ms
	var avg_ms := sum_ms / maxf(float(frame_times_ms.size()), 1.0)
	var p95_idx := clampi(int(floorf(float(frame_times_ms.size()) * 0.95)), 0, maxi(frame_times_ms.size() - 1, 0))
	var p95_ms := frame_times_ms[p95_idx] if not frame_times_ms.is_empty() else 0.0
	var avg_fps := 1000.0 / maxf(avg_ms, 0.001)
	print("[SOAK] killed=%d freed=%d min_hips_rel_y=%.3fm max_cam_offset_step=%.3fm" % [killed_count, freed_count, min_hips_rel_y, max_cam_offset_step])
	print("[SOAK MON] proc=%.2fms phys=%.2fms draws=%d prims=%d" % [
		Performance.get_monitor(Performance.TIME_PROCESS) * 1000.0,
		Performance.get_monitor(Performance.TIME_PHYSICS_PROCESS) * 1000.0,
		int(Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME)),
		int(Performance.get_monitor(Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME)),
	])
	print("[SOAK PERF] max-28 troopers: avg_ms=%.2f p95_ms=%.2f avg_fps=%.1f (samples=%d)" % [avg_ms, p95_ms, avg_fps, frame_times_ms.size()])
	var ok := true
	if min_hips_rel_y < 0.40:
		printerr("[SOAK FAIL] Jedi Hips dropped below 0.40m (%.3fm)!" % min_hips_rel_y)
		ok = false
	if max_cam_offset_step > 0.45:
		printerr("[SOAK FAIL] Camera relative offset spike %.3fm > 0.45m!" % max_cam_offset_step)
		ok = false
	if avg_fps < 35.0:
		printerr("[SOAK FAIL] Max-28 trooper avg FPS %.1f < 35.0!" % avg_fps)
		ok = false
	arena.queue_free()
	for i in 6:
		await process_frame
	print("[SOAK] RESULT: %s" % ("PASS" if ok else "FAIL"))
	quit(0 if ok else 1)
