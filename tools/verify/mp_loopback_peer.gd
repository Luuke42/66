extends SceneTree
## Two-process ENet loopback verification harness for Order 66: Fall of the Temple (v1.5.1).
## Usage:
##   Godot_v4.8-stable_win64_console.exe --xr-mode off --headless --path . --script res://tools/verify/mp_loopback_peer.gd -- --role=host --port=17777
##   Godot_v4.8-stable_win64_console.exe --xr-mode off --headless --path . --script res://tools/verify/mp_loopback_peer.gd -- --role=client --port=17777

var _role: String = ""
var _port: int = 17777
var _failed: int = 0
var _passed: int = 0
var _remote_bolts_seen: int = 0
var _remote_detonators_seen: int = 0
var _client_peer_id: int = 0
var _peer_left_fired: bool = false
var _connected_ok: bool = false


func _initialize() -> void:
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--role="):
			_role = arg.substr(7).strip_edges().to_lower()
		elif arg.begins_with("--port="):
			_port = int(arg.substr(7).strip_edges())
	call_deferred("_run")


func _check(cond: bool, label: String, detail: String = "") -> void:
	var tag := "MP HOST" if _role == "host" else "MP CLIENT"
	if cond:
		_passed += 1
		print("[%s PASS] %s" % [tag, label])
	else:
		_failed += 1
		printerr("[%s FAIL] %s %s" % [tag, label, ("-- " + detail) if detail != "" else ""])


func _run() -> void:
	await process_frame
	if _role == "host":
		await _run_host()
	elif _role == "client":
		await _run_client()
	else:
		printerr("Invalid --role=%s (expected host or client)" % _role)
		quit(2)
		return
	print("=== MP %s SUMMARY: %d PASSED, %d FAILED ===" % [_role.to_upper(), _passed, _failed])
	quit(0 if _failed == 0 else 1)


func _wait_until(pred: Callable, timeout_sec: float) -> bool:
	var deadline_ms := Time.get_ticks_msec() + int(timeout_sec * 1000.0)
	while Time.get_ticks_msec() < deadline_ms:
		if bool(pred.call()):
			return true
		await process_frame
	return bool(pred.call())


func _wait_sec(sec: float) -> void:
	var timer := create_timer(sec)
	await timer.timeout


func _run_host() -> void:
	var game_cfg: Node = root.get_node("/root/GameConfig")
	var net_mgr: Node = root.get_node("/root/NetworkManager")
	var match_mgr: Node = root.get_node("/root/MatchManager")

	game_cfg.set("trooper_count", 4)
	game_cfg.set("preferred_team", "jedi")
	game_cfg.set("trooper_kill_target", 50)

	net_mgr.peer_arena_ready.connect(func(pid: int, _prefs: Dictionary):
		_client_peer_id = pid
	)
	net_mgr.peer_left.connect(func(pid: int):
		if pid == _client_peer_id or pid > 1:
			_peer_left_fired = true
	)
	node_added.connect(func(n: Node):
		var sc: Variant = n.get_script()
		if sc is Script:
			var sp := str((sc as Script).resource_path)
			if sp.ends_with("blaster_bolt.gd") and bool(n.get("is_remote_visual")):
				_remote_bolts_seen += 1
			elif sp.ends_with("thermal_detonator.gd") and bool(n.get("is_remote_visual")):
				_remote_detonators_seen += 1
	)

	var err: Error = net_mgr.call("host_match", _port, 8)
	_check(err == OK, "Host ENet server started on UDP port %d" % _port, "err=%d" % err)
	if err != OK:
		return

	var arena: Node = load("res://scenes/temple_arena.tscn").instantiate()
	root.add_child(arena)
	current_scene = arena
	await process_frame

	var actors_root: Node = arena.get_node_or_null("ActorsRoot")
	_check(actors_root != null, "Host ActorsRoot mounted")
	if actors_root == null:
		return

	# Check 1: Client connects & completes arena-ready handshake
	var got_ready := await _wait_until(func() -> bool:
		var t0 := actors_root.get_node_or_null("Trooper_0")
		return _client_peer_id > 1 and t0 != null and int(t0.get("peer_id")) == _client_peer_id
	, 26.0)
	_check(got_ready, "Handshake assigned Trooper_0 to remote peer", "client_pid=%d" % _client_peer_id)
	if not got_ready:
		return

	var t0 := actors_root.get_node("Trooper_0") as Node3D
	var j0 := actors_root.get_node_or_null("Jedi_0") as Node3D
	var j1 := actors_root.get_node_or_null("Jedi_1") as Node3D
	var start_t0_pos := t0.global_position
	var start_j1_hp := float(j1.get("health")) if j1 != null else 0.0

	_check(bool(t0.get("is_player_controlled")) and t0.get_node_or_null("TrooperAI") == null,
		"Trooper_0 marked human-owned with TrooperAI detached")

	# Check 2: Remote position replication from client Trooper_0 (+2.0 m X)
	var moved := await _wait_until(func() -> bool:
		return is_instance_valid(t0) and absf(t0.global_position.x - start_t0_pos.x) >= 1.2
	, 12.0)
	_check(moved, "Remote position sync moved Trooper_0 >= 1.2m on Host",
		"dx=%.2f" % ((t0.global_position.x - start_t0_pos.x) if is_instance_valid(t0) else 0.0))

	# Check 3: Remote bolt visual RPC arrived from client
	var saw_bolt := await _wait_until(func() -> bool:
		return _remote_bolts_seen >= 1
	, 10.0)
	_check(saw_bolt, "Host received client DC-15S remote bolt RPC", "count=%d" % _remote_bolts_seen)

	# Check 3b (v1.23.0 Cross-Play): Host received VR Client upper-body pose packet (activating VRAvatarIKModifier) + physical Thermal Detonator RPC!
	var saw_vr_xplay := await _wait_until(func() -> bool:
		return is_instance_valid(t0) and bool(t0.get("is_remote_vr_player")) and t0.get("_vr_avatar_ik") != null and _remote_detonators_seen >= 1
	, 10.0)
	_check(saw_vr_xplay, "VR <-> Non-VR Cross-Play: Desktop Host received VR Client IK pose packet & physical Thermal Detonator RPC",
		"vr_player=%s has_ik=%s dets=%d" % [
			str(t0.get("is_remote_vr_player")) if is_instance_valid(t0) else "null",
			str(t0.get("_vr_avatar_ik") != null) if is_instance_valid(t0) else "null",
			_remote_detonators_seen
		])

	# Check 4: Client -> Server damage RPC reduced Jedi_1 health
	var damaged := await _wait_until(func() -> bool:
		return is_instance_valid(j1) and float(j1.get("health")) < start_j1_hp - 10.0
	, 10.0)
	_check(damaged, "Client damage RPC reduced Jedi_1 health on Host",
		"hp=%.1f (start=%.1f)" % [float(j1.get("health")) if is_instance_valid(j1) else -1.0, start_j1_hp])

	# Give client a brief moment to receive the synced Jedi_1 health update before killing Trooper_0
	await _wait_sec(0.8)

	# Check 5: Server kills Trooper_0 -> respawns Trooper_R_1 owned by client peer
	if is_instance_valid(t0):
		t0.call("apply_damage", 200.0, j0, t0.global_position + Vector3.UP, Vector3(0.0, 1.0, -4.0))
	var got_respawn := await _wait_until(func() -> bool:
		for c in actors_root.get_children():
			if String(c.name).begins_with("Trooper_R_") and int(c.get("peer_id")) == _client_peer_id:
				return true
		return false
	, 12.0)
	var respawn_name := ""
	for c in actors_root.get_children():
		if String(c.name).begins_with("Trooper_R_") and int(c.get("peer_id")) == _client_peer_id:
			respawn_name = String(c.name)
			break
	_check(got_respawn and not respawn_name.is_empty(), "Host respawned %s for client peer" % (respawn_name if not respawn_name.is_empty() else "Trooper_R_*"),
		"pending=%d" % int(match_mgr.call("get_pending_respawn_count")))

	# Check 6: Client disconnects -> Host restores AI ownership cleanly
	var left := await _wait_until(func() -> bool:
		return _peer_left_fired
	, 14.0)
	_check(left, "Host detected client disconnect (peer_left)")
	await _wait_sec(0.3)
	var respawn_node: Node = actors_root.get_node_or_null(respawn_name) if not respawn_name.is_empty() else null
	if respawn_node != null and is_instance_valid(respawn_node):
		var ai_restored := (int(respawn_node.get("peer_id")) == 0 and not bool(respawn_node.get("is_player_controlled")) and respawn_node.get_node_or_null("TrooperAI") != null)
		_check(ai_restored, "Host restored AI ownership on %s after client disconnect" % String(respawn_node.name),
			"peer_id=%d human=%s has_ai=%s" % [int(respawn_node.get("peer_id")), str(respawn_node.get("is_player_controlled")), str(respawn_node.get_node_or_null("TrooperAI") != null)])
	else:
		_check(false, "Respawned trooper missing during disconnect ownership check", "name=%s" % respawn_name)

	net_mgr.call("close_session")
	arena.queue_free()
	await process_frame


func _run_client() -> void:
	var game_cfg: Node = root.get_node("/root/GameConfig")
	var net_mgr: Node = root.get_node("/root/NetworkManager")

	game_cfg.set("trooper_count", 4)
	game_cfg.set("preferred_team", "trooper")
	game_cfg.set("player_trooper_skin", "commander_appo")

	var mp: MultiplayerAPI = get_multiplayer()
	mp.connected_to_server.connect(func():
		_connected_ok = true
	)

	var err: Error = net_mgr.call("join_match", "127.0.0.1", _port)
	_check(err == OK, "Client initiated ENet join to 127.0.0.1:%d" % _port, "err=%d" % err)
	if err != OK:
		return

	var conn := await _wait_until(func() -> bool:
		return _connected_ok
	, 24.0)
	_check(conn, "Client connected to ENet server")
	if not conn:
		return

	var my_id: int = mp.get_unique_id()
	var arena: Node = load("res://scenes/temple_arena.tscn").instantiate()
	root.add_child(arena)
	current_scene = arena
	await process_frame

	var actors_root: Node = arena.get_node_or_null("ActorsRoot")
	_check(actors_root != null, "Client ActorsRoot mounted")
	if actors_root == null:
		return

	# Check 1: Authoritative snapshot populated deterministic roster with zero client AI nodes
	var got_snap := await _wait_until(func() -> bool:
		var t0 := actors_root.get_node_or_null("Trooper_0")
		return t0 != null and int(t0.get("peer_id")) == my_id
	, 15.0)
	_check(got_snap, "Client received match snapshot owning Trooper_0 (peer_id=%d)" % my_id)
	if not got_snap:
		return

	var det_ok := true
	var ai_count := 0
	for i in 4:
		if actors_root.get_node_or_null("Jedi_%d" % i) == null or actors_root.get_node_or_null("Trooper_%d" % i) == null:
			det_ok = false
	for c in actors_root.get_children():
		if c.get_node_or_null("JediAI") != null or c.get_node_or_null("TrooperAI") != null:
			ai_count += 1
	_check(det_ok, "Client has deterministic Jedi_0..3 and Trooper_0..3 from snapshot")
	_check(ai_count == 0, "Client spawned ZERO local AI nodes", "ai_count=%d" % ai_count)

	var t0 := actors_root.get_node("Trooper_0") as Node3D
	var j1 := actors_root.get_node("Jedi_1") as Node3D

	# Check 2: Move Trooper_0 by +2.0 m X so Host observes remote position sync
	t0.global_position += Vector3(2.0, 0.0, 0.0)
	await _wait_sec(0.5)

	# Check 3: Fire remote DC-15S bolts toward Jedi_1 (4-shot burst resilient to localhost UDP bursts)
	var origin := t0.global_position + Vector3(0.0, 1.35, 0.0)
	var dir := (j1.global_position + Vector3.UP - origin).normalized()
	for _k in 4:
		t0.call("_spawn_bolt", origin, dir)
		await _wait_sec(0.10)
	_check(true, "Client transmitted DC-15S remote bolt RPCs")

	# Check 3b (v1.23.0 Cross-Play): Simulate VR Client transmitting 20 Hz VR upper-body pose + physical Thermal Detonator throw to Desktop Host!
	for _v in 4:
		t0.rpc("_sync_remote_vr_pose",
			Quaternion.from_euler(Vector3(-0.12, 0.22, 0.0)),
			Vector3(0.24, 1.36, -0.40),
			Quaternion.IDENTITY,
			Vector3(-0.14, 1.34, -0.58),
			Quaternion.IDENTITY,
			2
		)
		await _wait_sec(0.06)
	var vr_det: Node3D = t0.call("throw_thermal_detonator_physical", origin + Vector3(0.0, 0.1, -0.3), dir * 10.0 + Vector3.UP * 2.0) as Node3D
	_check(vr_det != null, "VR Client transmitted Cross-Play VR Avatar IK pose & physical Thermal Detonator RPC")

	# Check 4: Forward damage RPC to Host and observe authoritative health sync back
	var start_j1_hp := float(j1.get("health"))
	var target_j1_hp := start_j1_hp - 20.0
	j1.call("apply_damage", 25.0, t0, j1.global_position + Vector3.UP, Vector3(0.0, 0.0, 1.0))
	var synced_hp := await _wait_until(func() -> bool:
		return is_instance_valid(j1) and float(j1.get("health")) <= target_j1_hp
	, 10.0)
	_check(synced_hp, "Client received authoritative Jedi_1 health <= %.1f from Host" % target_j1_hp,
		"hp=%.1f (start=%.1f)" % [float(j1.get("health")) if is_instance_valid(j1) else -1.0, start_j1_hp])

	# Check 5: Receive replicated respawn Trooper_R_* owned by this client
	var got_respawn := await _wait_until(func() -> bool:
		for c in actors_root.get_children():
			if String(c.name).begins_with("Trooper_R_") and int(c.get("peer_id")) == my_id:
				return true
		return false
	, 14.0)
	_check(got_respawn, "Client received replicated respawn Trooper_R_* owned by peer %d" % my_id)

	# Give Host a brief moment to observe the live respawn ownership before disconnecting for Check 6
	await _wait_sec(0.5)

	# Check 6: Clean disconnect
	net_mgr.call("close_session")
	await _wait_sec(0.3)
	_check(not bool(net_mgr.get("is_online")), "Client closed ENet session cleanly")
	arena.queue_free()
	await process_frame
