extends Node
## Godot 4 ENetMultiplayerPeer session manager supporting Solo, Host, and Join modes.

signal peer_joined(peer_id: int)
signal peer_left(peer_id: int)
signal connection_status_changed(status_text: String)
signal connection_failed_signal()
signal server_disconnected_signal()
signal peer_arena_ready(peer_id: int, prefs: Dictionary)
signal lan_servers_updated(servers: Array)
signal host_map_synced(map_id: String)

const LAN_DISCOVERY_PORT := 7778
const LAN_MAGIC := "O66_LAN_V1"
const LAN_BROADCAST_INTERVAL := 1.0
const LAN_SERVER_TTL := 4.5
const TEMPLE_ARENA_SCENE := "res://scenes/temple_arena.tscn"

var peer: ENetMultiplayerPeer = null
var connected_peers: Array[int] = []
var peer_is_vr: Dictionary = {}
var is_online: bool = false
var is_connecting: bool = false
var host_port: int = 7777
var host_map_id: String = "coruscant_temple"
var last_disconnect_reason: String = ""
var lan_discovery_enabled_in_headless: bool = false

var _pending_arena_peers: Dictionary = {}
var _lan_tx: PacketPeerUDP = null
var _lan_rx: PacketPeerUDP = null
var _lan_tx_timer: float = 0.0
var _lan_servers: Dictionary = {}


func _ready() -> void:
	multiplayer.peer_connected.connect(_on_peer_connected)
	multiplayer.peer_disconnected.connect(_on_peer_disconnected)
	multiplayer.connected_to_server.connect(_on_connected_to_server)
	multiplayer.connection_failed.connect(_on_connection_failed)
	multiplayer.server_disconnected.connect(_on_server_disconnected)


func _exit_tree() -> void:
	_stop_lan_broadcast()
	stop_lan_discovery()


func _process(delta: float) -> void:
	if _lan_tx != null and is_online and multiplayer.is_server():
		if DisplayServer.get_name() != "headless" or lan_discovery_enabled_in_headless:
			_lan_tx_timer -= delta
			if _lan_tx_timer <= 0.0:
				_lan_tx_timer = LAN_BROADCAST_INTERVAL
				_send_lan_beacon()
	if _lan_rx != null:
		_poll_lan_packets()


func start_solo() -> void:
	close_session()
	is_online = false
	last_disconnect_reason = ""
	GameConfig.network_mode = "solo"
	connection_status_changed.emit("Solo Mode (Local Authority)")


func host_match(port: int = 7777, max_clients: int = 31) -> Error:
	close_session()
	last_disconnect_reason = ""
	is_connecting = false
	host_port = clampi(port, 1024, 65535)
	peer = ENetMultiplayerPeer.new()
	var err := peer.create_server(host_port, max_clients)
	if err != OK:
		peer = null
		connection_status_changed.emit("Host failed (error %d)" % err)
		return err
	multiplayer.multiplayer_peer = peer
	is_online = true
	GameConfig.network_mode = "host"
	host_map_id = GameConfig.active_map_id
	connected_peers = [1]
	_pending_arena_peers.clear()
	_start_lan_broadcast()
	connection_status_changed.emit("Hosting on UDP port %d" % host_port)
	return OK


func join_match(ip: String, port: int = 7777) -> Error:
	close_session()
	last_disconnect_reason = ""
	host_port = clampi(port, 1024, 65535)
	peer = ENetMultiplayerPeer.new()
	var err := peer.create_client(ip, host_port)
	if err != OK:
		peer = null
		is_connecting = false
		connection_status_changed.emit("Join failed (error %d)" % err)
		return err
	multiplayer.multiplayer_peer = peer
	is_online = true
	is_connecting = true
	GameConfig.network_mode = "join"
	connection_status_changed.emit("Connecting to %s:%d..." % [ip, host_port])
	return OK


func close_session() -> void:
	_stop_lan_broadcast()
	if peer != null:
		peer.close()
		peer = null
	multiplayer.multiplayer_peer = OfflineMultiplayerPeer.new()
	connected_peers.clear()
	peer_is_vr.clear()
	_pending_arena_peers.clear()
	is_online = false
	is_connecting = false


func is_authority() -> bool:
	return not is_online or multiplayer.is_server()


func get_local_ipv4_addresses() -> PackedStringArray:
	var out := PackedStringArray()
	for raw in IP.get_local_addresses():
		var addr := str(raw).strip_edges()
		if addr.contains(":") or addr.begins_with("127.") or addr.begins_with("169.254.") or addr == "0.0.0.0":
			continue
		if addr.count(".") == 3 and not out.has(addr):
			out.append(addr)
	if out.is_empty():
		out.append("127.0.0.1")
	return out


func _start_lan_broadcast() -> void:
	_stop_lan_broadcast()
	if DisplayServer.get_name() == "headless" and not lan_discovery_enabled_in_headless:
		return
	var tx := PacketPeerUDP.new()
	tx.set_broadcast_enabled(true)
	_lan_tx = tx
	_lan_tx_timer = 0.05


func _stop_lan_broadcast() -> void:
	if _lan_tx != null:
		_lan_tx.close()
		_lan_tx = null


func _send_lan_beacon() -> void:
	if _lan_tx == null:
		return
	var host_name := OS.get_environment("COMPUTERNAME")
	if host_name.is_empty():
		host_name = OS.get_environment("HOSTNAME")
	if host_name.is_empty():
		host_name = "Order 66 Host"
	var payload := {
		"magic": LAN_MAGIC,
		"version": str(ProjectSettings.get_setting("application/config/version", "1.5.1")),
		"port": host_port,
		"players": maxi(1, connected_peers.size()),
		"troopers": GameConfig.trooper_count,
		"map_id": GameConfig.active_map_id,
		"host_name": host_name,
	}
	var bytes := JSON.stringify(payload).to_utf8_buffer()
	_lan_tx.set_dest_address("255.255.255.255", LAN_DISCOVERY_PORT)
	_lan_tx.put_packet(bytes)
	_lan_tx.set_dest_address("127.0.0.1", LAN_DISCOVERY_PORT)
	_lan_tx.put_packet(bytes)


func start_lan_discovery() -> void:
	if _lan_rx != null:
		return
	if DisplayServer.get_name() == "headless" and not lan_discovery_enabled_in_headless:
		return
	var rx := PacketPeerUDP.new()
	if rx.bind(LAN_DISCOVERY_PORT, "0.0.0.0") == OK:
		_lan_rx = rx
		_lan_servers.clear()
		lan_servers_updated.emit([])
	else:
		rx.close()


func stop_lan_discovery() -> void:
	if _lan_rx != null:
		_lan_rx.close()
		_lan_rx = null


func get_discovered_lan_servers() -> Array:
	var out: Array = _lan_servers.values()
	out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		return str(a.get("host_name", "")) < str(b.get("host_name", ""))
	)
	return out


func _poll_lan_packets() -> void:
	if _lan_rx == null:
		return
	var now_sec := float(Time.get_ticks_msec()) / 1000.0
	var changed := false
	while _lan_rx.get_available_packet_count() > 0:
		var pkt := _lan_rx.get_packet()
		var sender_ip := _lan_rx.get_packet_ip()
		if sender_ip.is_empty():
			continue
		var parsed: Variant = JSON.parse_string(pkt.get_string_from_utf8())
		if typeof(parsed) != TYPE_DICTIONARY:
			continue
		var d: Dictionary = parsed
		if str(d.get("magic", "")) != LAN_MAGIC:
			continue
		var srv_port := clampi(int(d.get("port", 7777)), 1024, 65535)
		var key := "%s:%d" % [sender_ip, srv_port]
		var entry := {
			"ip": sender_ip,
			"port": srv_port,
			"version": str(d.get("version", "")),
			"players": int(d.get("players", 1)),
			"troopers": int(d.get("troopers", GameConfig.DEFAULT_TROOPER_COUNT)),
			"map_id": str(d.get("map_id", "coruscant_temple")),
			"host_name": str(d.get("host_name", sender_ip)),
			"last_seen": now_sec,
		}
		if not _lan_servers.has(key) or int(_lan_servers[key].get("players", -1)) != entry["players"] or int(_lan_servers[key].get("troopers", -1)) != entry["troopers"]:
			changed = true
		_lan_servers[key] = entry
	for k in _lan_servers.keys():
		if now_sec - float(_lan_servers[k].get("last_seen", 0.0)) > LAN_SERVER_TTL:
			_lan_servers.erase(k)
			changed = true
	if changed:
		lan_servers_updated.emit(get_discovered_lan_servers())


## Autoload reliable arena-ready handshake so late/fast clients never race scene load.
func notify_arena_ready(team: String, jedi_profile: Dictionary, trooper_skin: String, clone_profile: Dictionary = {}, is_vr: bool = false) -> void:
	if not is_online or multiplayer.is_server():
		return
	var cprof := GameConfig.sanitize_clone_profile(clone_profile) if not clone_profile.is_empty() else GameConfig.player_clone_profile.duplicate(true)
	rpc_id(1, "_rpc_peer_arena_ready", team, jedi_profile, trooper_skin, cprof, is_vr)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_peer_arena_ready(team: String, jedi_profile: Dictionary, trooper_skin: String, clone_profile: Dictionary = {}, is_vr: bool = false) -> void:
	if not multiplayer.is_server():
		return
	var cid := multiplayer.get_remote_sender_id()
	if cid <= 1:
		return
	peer_is_vr[cid] = is_vr
	var prefs := {
		"team": "trooper" if team == "trooper" else "jedi",
		"jedi_profile": GameConfig.sanitize_jedi_profile(jedi_profile),
		"trooper_skin": trooper_skin if not trooper_skin.is_empty() else "standard_501st",
		"clone_profile": GameConfig.sanitize_clone_profile(clone_profile),
		"is_vr": is_vr,
	}
	_pending_arena_peers[cid] = prefs
	peer_arena_ready.emit(cid, prefs)


func consume_pending_arena_peer(cid: int) -> Dictionary:
	if _pending_arena_peers.has(cid):
		var p: Dictionary = _pending_arena_peers[cid]
		_pending_arena_peers.erase(cid)
		return p
	return {}


func consume_all_pending_arena_peers() -> Dictionary:
	var copy := _pending_arena_peers.duplicate(true)
	_pending_arena_peers.clear()
	return copy


func _resolve_active_arena_scene(map_id: String = "") -> String:
	var target_id := map_id if not map_id.is_empty() else GameConfig.active_map_id
	return MapRegistry.get_scene_path(target_id)


## Autoload reliable rematch reload so HUD destruction never drops the RPC.
func broadcast_rematch() -> void:
	var scene_path := _resolve_active_arena_scene(GameConfig.active_map_id)
	var meta: Dictionary = SceneTransition.get_map_transition_meta(GameConfig.active_map_id)
	if not is_online:
		GameConfig.clear_gameplay_input_blocks()
		get_tree().paused = false
		SceneTransition.transition_to_scene(scene_path, str(meta.get("title", "REDEPLOYING")), "Restarting match...", meta.get("preloads", PackedStringArray()) as PackedStringArray)
		return
	if not multiplayer.is_server():
		return
	_pending_arena_peers.clear()
	rpc("_rpc_reload_arena", GameConfig.active_map_id)
	await get_tree().process_frame
	GameConfig.clear_gameplay_input_blocks()
	get_tree().paused = false
	SceneTransition.transition_to_scene(scene_path, str(meta.get("title", "REDEPLOYING")), "Restarting match...", meta.get("preloads", PackedStringArray()) as PackedStringArray)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_reload_arena(map_id: String) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	if MapRegistry.has_map(map_id):
		GameConfig.active_map_id = map_id
		host_map_id = map_id
	GameConfig.clear_gameplay_input_blocks()
	get_tree().paused = false
	var target_path := _resolve_active_arena_scene(GameConfig.active_map_id)
	var meta: Dictionary = SceneTransition.get_map_transition_meta(GameConfig.active_map_id)
	SceneTransition.transition_to_scene(target_path, str(meta.get("title", "REDEPLOYING")), "Syncing with Host...", meta.get("preloads", PackedStringArray()) as PackedStringArray)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_reload_temple_arena() -> void:
	_rpc_reload_arena(GameConfig.active_map_id)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_sync_host_map(map_id: String) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	if not MapRegistry.has_map(map_id):
		return
	var changed := GameConfig.active_map_id != map_id
	GameConfig.active_map_id = map_id
	host_map_id = map_id
	host_map_synced.emit(map_id)
	# If the client already loaded a mismatched arena scene while joining, seamlessly switch to the host's map.
	var cur := get_tree().current_scene
	if changed and cur != null and cur.is_in_group("temple_level"):
		var want_path := _resolve_active_arena_scene(map_id)
		if cur.scene_file_path != want_path:
			var meta: Dictionary = SceneTransition.get_map_transition_meta(map_id)
			SceneTransition.transition_to_scene(want_path, str(meta.get("title", "SYNCING MAP")), "Matching Host theater...", meta.get("preloads", PackedStringArray()) as PackedStringArray)


func _on_peer_connected(id: int) -> void:
	if not connected_peers.has(id):
		connected_peers.append(id)
	if multiplayer.is_server():
		rpc_id(id, "_rpc_sync_host_map", GameConfig.active_map_id)
	peer_joined.emit(id)


func _on_peer_disconnected(id: int) -> void:
	connected_peers.erase(id)
	peer_is_vr.erase(id)
	_pending_arena_peers.erase(id)
	peer_left.emit(id)


func _on_connected_to_server() -> void:
	is_connecting = false
	connection_status_changed.emit("Connected to host")


func _on_connection_failed() -> void:
	is_connecting = false
	last_disconnect_reason = "Connection failed. Check Host IP, UDP port & firewall."
	close_session()
	connection_status_changed.emit(last_disconnect_reason)
	connection_failed_signal.emit()


func _on_server_disconnected() -> void:
	is_connecting = false
	last_disconnect_reason = "Disconnected from host."
	close_session()
	connection_status_changed.emit(last_disconnect_reason)
	server_disconnected_signal.emit()
