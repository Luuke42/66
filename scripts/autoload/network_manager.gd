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
signal host_rules_synced(map_id: String, match_mode: String, arena_size: String)
signal siege_state_synced(siege_state: Dictionary)
signal prop_telekinesis_state_received(prop_path: String, op: String, state: Dictionary)
signal combat_event_received(event_kind: String, payload: Dictionary)
signal actor_combat_state_synced(actor_name: String, combat_state: Dictionary)

const LAN_DISCOVERY_PORT := 7778
const LAN_MAGIC := "O66_LAN_V1"
const LAN_BROADCAST_INTERVAL := 1.0
const LAN_SERVER_TTL := 4.5
const TEMPLE_ARENA_SCENE := "res://scenes/temple_arena.tscn"

## v2.0.0 AAA Netcode constants: quantized combat meter sync & reliable event relays.
const COMBAT_SYNC_INTERVAL := 0.10
const COMBAT_FLAG_GUARD_BROKEN := 1
const COMBAT_FLAG_UNBLOCKABLE := 2
const COMBAT_FLAG_SUPPRESSED := 4
const COMBAT_FLAG_ARMOR_CRACKED := 8
const COMBAT_FLAG_IN_COVER := 16
const COMBAT_FLAG_COVER_HIGH := 32
const COMBAT_FLAG_COVER_DASH := 64
const MAX_RELAY_EXTRA_KEYS := 12
const MAX_PROP_TK_RANGE := 28.0
const MAX_COMBAT_EVENT_ORIGIN_DIST := 32.0
const PROP_TK_OPS := [
	"grab", "hold_target", "crush", "throw", "push", "release", "cover_rip", "shatter", "explode",
]
const COMBAT_EVENT_KINDS := [
	"guard_break", "unblockable_telegraph", "parry_golden", "armor_break",
	"precision_evade", "force_crush", "force_throw", "force_slam",
	"force_repulse", "cover_ripped", "cover_dash", "saber_throw",
]

var peer: ENetMultiplayerPeer = null
var connected_peers: Array[int] = []
var peer_is_vr: Dictionary = {}
var is_online: bool = false
var is_connecting: bool = false
var host_port: int = 7777
var host_map_id: String = "coruscant_temple"
var host_match_mode: String = "skirmish"
var host_arena_size: String = "full"
var last_disconnect_reason: String = ""
var lan_discovery_enabled_in_headless: bool = false

var _pending_arena_peers: Dictionary = {}
var _lan_tx: PacketPeerUDP = null
var _lan_rx: PacketPeerUDP = null
var _lan_tx_timer: float = 0.0
var _lan_servers: Dictionary = {}
var _actor_combat_packed_cache: Dictionary = {}
var _combat_sync_timer: float = 0.0
var _replicated_prop_states: Dictionary = {}
var _applying_replicated_prop_event: bool = false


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
	if is_online and multiplayer.is_server() and connected_peers.size() > 1:
		_tick_server_combat_state_sync(delta)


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
	host_match_mode = GameConfig.match_mode
	host_arena_size = GameConfig.temple_arena_size
	connected_peers = [1]
	_pending_arena_peers.clear()
	clear_match_replication_caches()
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
	clear_match_replication_caches()
	Engine.time_scale = 1.0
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
		"version": str(ProjectSettings.get_setting("application/config/version", "2.0.0")),
		"port": host_port,
		"players": maxi(1, connected_peers.size()),
		"troopers": GameConfig.trooper_count,
		"map_id": GameConfig.active_map_id,
		"match_mode": GameConfig.match_mode,
		"arena_size": GameConfig.temple_arena_size,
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
			"match_mode": str(d.get("match_mode", "skirmish")),
			"arena_size": str(d.get("arena_size", "full")),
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
	call_deferred("_push_late_join_state_to_peer", cid)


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
	Engine.time_scale = 1.0
	clear_match_replication_caches()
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
	host_map_id = GameConfig.active_map_id
	host_match_mode = GameConfig.match_mode
	host_arena_size = GameConfig.temple_arena_size
	rpc("_rpc_reload_arena", GameConfig.active_map_id, GameConfig.match_mode, GameConfig.temple_arena_size)
	await get_tree().process_frame
	GameConfig.clear_gameplay_input_blocks()
	get_tree().paused = false
	SceneTransition.transition_to_scene(scene_path, str(meta.get("title", "REDEPLOYING")), "Restarting match...", meta.get("preloads", PackedStringArray()) as PackedStringArray)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_reload_arena(map_id: String, match_mode: String = "", arena_size: String = "") -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	Engine.time_scale = 1.0
	clear_match_replication_caches()
	if MapRegistry.has_map(map_id):
		GameConfig.active_map_id = map_id
		host_map_id = map_id
	if not match_mode.is_empty() and GameConfig.MATCH_MODES.has(match_mode):
		GameConfig.match_mode = match_mode
		host_match_mode = match_mode
	if not arena_size.is_empty() and GameConfig.TEMPLE_ARENA_SIZES.has(arena_size):
		GameConfig.temple_arena_size = arena_size
		host_arena_size = arena_size
	GameConfig.clear_gameplay_input_blocks()
	get_tree().paused = false
	var target_path := _resolve_active_arena_scene(GameConfig.active_map_id)
	var meta: Dictionary = SceneTransition.get_map_transition_meta(GameConfig.active_map_id)
	SceneTransition.transition_to_scene(target_path, str(meta.get("title", "REDEPLOYING")), "Syncing with Host...", meta.get("preloads", PackedStringArray()) as PackedStringArray)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_reload_temple_arena() -> void:
	_rpc_reload_arena(GameConfig.active_map_id, GameConfig.match_mode, GameConfig.temple_arena_size)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_sync_host_map(map_id: String, match_mode: String = "", arena_size: String = "") -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	if not MapRegistry.has_map(map_id):
		return
	var changed := GameConfig.active_map_id != map_id
	GameConfig.active_map_id = map_id
	host_map_id = map_id
	if not match_mode.is_empty() and GameConfig.MATCH_MODES.has(match_mode):
		GameConfig.match_mode = match_mode
		host_match_mode = match_mode
	if not arena_size.is_empty() and GameConfig.TEMPLE_ARENA_SIZES.has(arena_size):
		GameConfig.temple_arena_size = arena_size
		host_arena_size = arena_size
	host_map_synced.emit(map_id)
	host_rules_synced.emit(map_id, host_match_mode, host_arena_size)
	# If the client already loaded a mismatched arena scene while joining, seamlessly switch to the host's map.
	var cur := get_tree().current_scene
	if changed and cur != null and is_instance_valid(cur) and cur.is_in_group("temple_level"):
		var want_path := _resolve_active_arena_scene(map_id)
		if cur.scene_file_path != want_path:
			var meta: Dictionary = SceneTransition.get_map_transition_meta(map_id)
			SceneTransition.transition_to_scene(want_path, str(meta.get("title", "SYNCING MAP")), "Matching Host theater...", meta.get("preloads", PackedStringArray()) as PackedStringArray)


func _on_peer_connected(id: int) -> void:
	if not connected_peers.has(id):
		connected_peers.append(id)
	if multiplayer.is_server():
		host_map_id = GameConfig.active_map_id
		host_match_mode = GameConfig.match_mode
		host_arena_size = GameConfig.temple_arena_size
		rpc_id(id, "_rpc_sync_host_map", GameConfig.active_map_id, GameConfig.match_mode, GameConfig.temple_arena_size)
		sync_siege_state_to_peer(id)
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


# ==============================================================================
# v2.0.0 QUANTIZED ACTOR COMBAT METERS & SNAPSHOT PARITY
# ==============================================================================

func clear_match_replication_caches() -> void:
	_actor_combat_packed_cache.clear()
	_replicated_prop_states.clear()
	_combat_sync_timer = 0.0


func _read_actor_float(actor: Variant, prop: String, fallback: float) -> float:
	if actor == null:
		return fallback
	if actor is Dictionary:
		var d: Dictionary = actor
		if d.has(prop):
			var dv: Variant = d[prop]
			if dv is float or dv is int:
				return float(dv)
		return fallback
	if is_instance_valid(actor):
		var obj: Object = actor as Object
		if prop in obj:
			var v: Variant = obj.get(prop)
			if v is float or v is int:
				return float(v)
	return fallback


func _read_actor_bool(actor: Variant, prop: String) -> bool:
	if actor == null:
		return false
	if actor is Dictionary:
		var d: Dictionary = actor
		return d.get(prop, false) == true
	if is_instance_valid(actor):
		var obj: Object = actor as Object
		if prop in obj:
			return obj.get(prop) == true
	return false


## Packs quantized posture, armor, suppression & combat state flags into a single 31-bit non-negative int:
## bits 0..7 = posture_u8, bits 8..15 = armor_u8, bits 16..23 = suppression_u8, bits 24..30 = COMBAT_FLAG_*
func pack_actor_combat_state(actor: Variant) -> int:
	var max_post: float = maxf(_read_actor_float(actor, "max_posture", 100.0), 1.0)
	var cur_post: float = clampf(_read_actor_float(actor, "posture", max_post), 0.0, max_post)
	var post_q: int = clampi(int(roundf((cur_post / max_post) * 255.0)), 0, 255)

	var max_arm: float = maxf(_read_actor_float(actor, "max_armor", 0.0), 0.0)
	var cur_arm: float = clampf(_read_actor_float(actor, "armor", 0.0), 0.0, maxf(max_arm, 0.0))
	var arm_q: int = clampi(int(roundf((cur_arm / max_arm) * 255.0)), 0, 255) if max_arm > 0.001 else 0

	var cur_supp: float = clampf(_read_actor_float(actor, "suppression", 0.0), 0.0, 100.0)
	var supp_q: int = clampi(int(roundf((cur_supp / 100.0) * 255.0)), 0, 255)

	var flags: int = 0
	if _read_actor_bool(actor, "is_guard_broken"):
		flags |= COMBAT_FLAG_GUARD_BROKEN
	if _read_actor_bool(actor, "is_unblockable_attacking"):
		flags |= COMBAT_FLAG_UNBLOCKABLE
	if cur_supp >= 25.0:
		flags |= COMBAT_FLAG_SUPPRESSED
	if _read_actor_bool(actor, "armor_cracked"):
		flags |= COMBAT_FLAG_ARMOR_CRACKED
	if _read_actor_bool(actor, "in_cover"):
		flags |= COMBAT_FLAG_IN_COVER
	if _read_actor_bool(actor, "_remote_cover_high"):
		flags |= COMBAT_FLAG_COVER_HIGH
	if _read_actor_bool(actor, "_remote_cover_dashing"):
		flags |= COMBAT_FLAG_COVER_DASH

	return (post_q & 0xFF) | ((arm_q & 0xFF) << 8) | ((supp_q & 0xFF) << 16) | ((flags & 0x7F) << 24)


func unpack_actor_combat_state(packed: int) -> Dictionary:
	var post_q: int = packed & 0xFF
	var arm_q: int = (packed >> 8) & 0xFF
	var supp_q: int = (packed >> 16) & 0xFF
	var flags: int = (packed >> 24) & 0x7F
	return {
		"packed": packed,
		"posture_q": post_q,
		"armor_q": arm_q,
		"suppression_q": supp_q,
		"posture_ratio": float(post_q) / 255.0,
		"armor_ratio": float(arm_q) / 255.0,
		"suppression": (float(supp_q) / 255.0) * 100.0,
		"is_guard_broken": (flags & COMBAT_FLAG_GUARD_BROKEN) != 0,
		"is_unblockable_attacking": (flags & COMBAT_FLAG_UNBLOCKABLE) != 0,
		"is_suppressed": (flags & COMBAT_FLAG_SUPPRESSED) != 0,
		"armor_cracked": (flags & COMBAT_FLAG_ARMOR_CRACKED) != 0,
		"in_cover": (flags & COMBAT_FLAG_IN_COVER) != 0,
		"cover_high": (flags & COMBAT_FLAG_COVER_HIGH) != 0,
		"cover_dash": (flags & COMBAT_FLAG_COVER_DASH) != 0,
		"flags": flags,
	}


## Serializes quantized v2.0.0 combat meters for inclusion in actor snapshots (100% additive / backward-compatible).
func serialize_actor_combat_snapshot(actor: Node) -> Dictionary:
	if actor == null or not is_instance_valid(actor):
		return {}
	var packed: int = pack_actor_combat_state(actor)
	var decoded: Dictionary = unpack_actor_combat_state(packed)
	var max_post: float = maxf(_read_actor_float(actor, "max_posture", 100.0), 1.0)
	var max_arm: float = maxf(_read_actor_float(actor, "max_armor", 0.0), 0.0)
	return {
		"combat_packed": packed,
		"posture": float(decoded["posture_ratio"]) * max_post,
		"max_posture": max_post,
		"posture_q": int(decoded["posture_q"]),
		"armor": float(decoded["armor_ratio"]) * max_arm,
		"max_armor": max_arm,
		"armor_q": int(decoded["armor_q"]),
		"armor_cracked": decoded["armor_cracked"] == true,
		"suppression": float(decoded["suppression"]),
		"suppression_q": int(decoded["suppression_q"]),
		"is_guard_broken": decoded["is_guard_broken"] == true,
		"is_unblockable_attacking": decoded["is_unblockable_attacking"] == true,
	}


## Applies quantized packed combat meters onto an actor node safely without breaking legacy snapshots.
func apply_packed_combat_state(actor: Node, packed: int, respect_local_attack: bool = false) -> void:
	if actor == null or not is_instance_valid(actor):
		return
	var st: Dictionary = unpack_actor_combat_state(packed)
	if "posture" in actor:
		var max_post: float = maxf(_read_actor_float(actor, "max_posture", 100.0), 1.0)
		var prev_post: float = _read_actor_float(actor, "posture", max_post)
		var next_post: float = clampf(float(st["posture_ratio"]) * max_post, 0.0, max_post)
		actor.set("posture", next_post)
		if absf(next_post - prev_post) > 0.25 and actor.has_signal("posture_changed"):
			actor.emit_signal("posture_changed", next_post, max_post)
	if "armor" in actor:
		var max_arm: float = maxf(_read_actor_float(actor, "max_armor", 0.0), 0.0)
		var prev_arm: float = _read_actor_float(actor, "armor", 0.0)
		var next_arm: float = clampf(float(st["armor_ratio"]) * max_arm, 0.0, max_arm)
		actor.set("armor", next_arm)
		if absf(next_arm - prev_arm) > 0.25 and actor.has_signal("armor_changed"):
			actor.emit_signal("armor_changed", next_arm, max_arm)
	if "armor_cracked" in actor:
		actor.set("armor_cracked", st["armor_cracked"] == true)
	if "suppression" in actor:
		var prev_supp: float = _read_actor_float(actor, "suppression", 0.0)
		var next_supp: float = clampf(float(st["suppression"]), 0.0, 100.0)
		actor.set("suppression", next_supp)
		if absf(next_supp - prev_supp) > 0.5 and actor.has_signal("suppression_changed"):
			actor.emit_signal("suppression_changed", next_supp)
	if "is_guard_broken" in actor:
		var prev_gb: bool = _read_actor_bool(actor, "is_guard_broken")
		var next_gb: bool = st["is_guard_broken"] == true
		actor.set("is_guard_broken", next_gb)
		if next_gb and "is_defending" in actor:
			actor.set("is_defending", false)
		if prev_gb != next_gb and actor.has_signal("guard_broken_changed"):
			actor.emit_signal("guard_broken_changed", next_gb)
	if "is_unblockable_attacking" in actor:
		var next_unb: bool = st["is_unblockable_attacking"] == true
		if not respect_local_attack or _read_actor_bool(actor, "is_guard_broken"):
			actor.set("is_unblockable_attacking", next_unb)
			if "lightsaber" in actor:
				var saber_v: Variant = actor.get("lightsaber")
				if is_instance_valid(saber_v) and (saber_v as Object).has_method("set_unblockable_glow"):
					(saber_v as Object).call("set_unblockable_glow", 1.0 if next_unb else 0.0)


## Applies either packed or explicit combat snapshot fields onto an actor (no-op on legacy dicts).
func apply_actor_combat_snapshot(actor: Node, data: Dictionary, respect_local_attack: bool = false) -> void:
	if actor == null or not is_instance_valid(actor) or data.is_empty():
		return
	if data.has("combat_packed"):
		apply_packed_combat_state(actor, int(data["combat_packed"]), respect_local_attack)
		return
	var has_any := false
	for k in ["posture", "armor", "suppression", "is_guard_broken", "is_unblockable_attacking", "armor_cracked"]:
		if data.has(k):
			has_any = true
			break
	if not has_any:
		return
	var merged: Dictionary = {
		"posture": float(data.get("posture", _read_actor_float(actor, "posture", 100.0))),
		"max_posture": float(data.get("max_posture", _read_actor_float(actor, "max_posture", 100.0))),
		"armor": float(data.get("armor", _read_actor_float(actor, "armor", 0.0))),
		"max_armor": float(data.get("max_armor", _read_actor_float(actor, "max_armor", 0.0))),
		"suppression": float(data.get("suppression", _read_actor_float(actor, "suppression", 0.0))),
		"is_guard_broken": data.get("is_guard_broken", _read_actor_bool(actor, "is_guard_broken")) == true,
		"is_unblockable_attacking": data.get("is_unblockable_attacking", _read_actor_bool(actor, "is_unblockable_attacking")) == true,
		"armor_cracked": data.get("armor_cracked", _read_actor_bool(actor, "armor_cracked")) == true,
		"in_cover": data.get("in_cover", _read_actor_bool(actor, "in_cover")) == true,
	}
	apply_packed_combat_state(actor, pack_actor_combat_state(merged), respect_local_attack)


func broadcast_actor_combat_state(actor: Node, reliable: bool = false) -> void:
	if actor == null or not is_instance_valid(actor) or not is_inside_tree():
		return
	var aname: String = String(actor.name)
	if aname.is_empty():
		return
	var packed: int = pack_actor_combat_state(actor)
	_actor_combat_packed_cache[aname] = packed
	if not is_online or not multiplayer.is_server():
		return
	if reliable:
		rpc("_rpc_sync_actor_combat_state_reliable", aname, packed)
	else:
		rpc("_rpc_sync_actor_combat_batch", {aname: packed})


func _tick_server_combat_state_sync(delta: float) -> void:
	_combat_sync_timer -= delta
	if _combat_sync_timer > 0.0:
		return
	_combat_sync_timer = COMBAT_SYNC_INTERVAL
	if not is_inside_tree():
		return
	var chars: Array = get_tree().get_nodes_in_group("character")
	if chars.is_empty():
		return
	var batch: Dictionary = {}
	var live_names: Dictionary = {}
	for raw_c: Variant in chars:
		if not is_instance_valid(raw_c) or not (raw_c is Node):
			continue
		var c := raw_c as Node
		if c.is_queued_for_deletion():
			continue
		var aname: String = String(c.name)
		if aname.is_empty():
			continue
		live_names[aname] = true
		var packed: int = pack_actor_combat_state(c)
		var prev_v: Variant = _actor_combat_packed_cache.get(aname, -1)
		var prev: int = int(prev_v) if (prev_v is int or prev_v is float) else -1
		if prev != packed:
			_actor_combat_packed_cache[aname] = packed
			batch[aname] = packed
	# Prune stale despawned actor cache keys.
	if _actor_combat_packed_cache.size() > live_names.size() + 8:
		for k in _actor_combat_packed_cache.keys():
			if not live_names.has(k):
				_actor_combat_packed_cache.erase(k)
	if not batch.is_empty():
		rpc("_rpc_sync_actor_combat_batch", batch)


func _apply_remote_combat_entry(actor_name: String, packed: int) -> void:
	var actor: Node = _resolve_node_from_path(actor_name)
	if actor == null or not is_instance_valid(actor):
		return
	var is_local_sim := false
	if actor.has_method("get_simulation_peer_id") and is_online:
		is_local_sim = int(actor.call("get_simulation_peer_id")) == multiplayer.get_unique_id()
	apply_packed_combat_state(actor, packed, is_local_sim)
	actor_combat_state_synced.emit(actor_name, unpack_actor_combat_state(packed))


func _apply_remote_combat_batch(batch: Dictionary) -> void:
	for raw_name in batch.keys():
		var aname: String = str(raw_name)
		var val: Variant = batch[raw_name]
		if val is int or val is float:
			_apply_remote_combat_entry(aname, int(val))


@rpc("any_peer", "call_remote", "unreliable_ordered")
func _rpc_sync_actor_combat_batch(batch: Dictionary) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	_apply_remote_combat_batch(batch)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_sync_actor_combat_batch_reliable(batch: Dictionary) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	_apply_remote_combat_batch(batch)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_sync_actor_combat_state_reliable(actor_name: String, packed: int) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	_apply_remote_combat_entry(actor_name, packed)


# ==============================================================================
# v2.0.0 RELIABLE TELEKINESIS, COVER-RIP & COMBAT EVENT RELAYS
# ==============================================================================

func _resolve_scene_node_path(node_or_path: Variant) -> String:
	if node_or_path == null:
		return ""
	if node_or_path is String:
		return (node_or_path as String).strip_edges()
	if node_or_path is NodePath:
		return str(node_or_path as NodePath).strip_edges()
	if is_instance_valid(node_or_path) and node_or_path is Node:
		var n: Node = node_or_path as Node
		var cur: Node = get_tree().current_scene if is_inside_tree() else null
		if cur != null and is_instance_valid(cur) and n.is_inside_tree():
			if cur.is_ancestor_of(n):
				return str(cur.get_path_to(n))
		return String(n.name)
	return ""


func _resolve_node_from_path(path_str: String) -> Node:
	if path_str.is_empty() or not is_inside_tree():
		return null
	var cur: Node = get_tree().current_scene
	if cur != null and is_instance_valid(cur):
		var direct: Node = cur.get_node_or_null(NodePath(path_str))
		if direct != null and is_instance_valid(direct):
			return direct
		var actors_root: Node = cur.get_node_or_null("ActorsRoot")
		if actors_root != null:
			var by_actor: Node = actors_root.get_node_or_null(NodePath(path_str))
			if by_actor != null and is_instance_valid(by_actor):
				return by_actor
		var props_root: Node = cur.get_node_or_null("PropsRoot")
		if props_root != null:
			var by_prop: Node = props_root.get_node_or_null(NodePath(path_str))
			if by_prop != null and is_instance_valid(by_prop):
				return by_prop
	var leaf_name: String = path_str.get_file()
	if leaf_name.is_empty():
		leaf_name = path_str
	for raw_c: Variant in get_tree().get_nodes_in_group("character"):
		if is_instance_valid(raw_c) and raw_c is Node:
			var c := raw_c as Node
			if String(c.name) == leaf_name:
				return c
	for raw_p: Variant in get_tree().get_nodes_in_group("physics_prop"):
		if is_instance_valid(raw_p) and raw_p is Node:
			var p := raw_p as Node
			if String(p.name) == leaf_name:
				return p
	return null


func _sanitize_relay_dict(raw: Dictionary) -> Dictionary:
	var clean: Dictionary = {}
	var count := 0
	for k in raw.keys():
		if count >= MAX_RELAY_EXTRA_KEYS:
			break
		var ks: String = str(k).left(40)
		var v: Variant = raw[k]
		match typeof(v):
			TYPE_BOOL, TYPE_INT, TYPE_FLOAT, TYPE_VECTOR2, TYPE_VECTOR3, TYPE_COLOR:
				clean[ks] = v
				count += 1
			TYPE_STRING:
				clean[ks] = (v as String).left(96)
				count += 1
	return clean


func get_replicated_prop_state(prop_path: String) -> Dictionary:
	if _replicated_prop_states.has(prop_path):
		return (_replicated_prop_states[prop_path] as Dictionary).duplicate(true)
	return {}


## Reliable Server->All (and Client->Server->All) relay for PhysicsProp Force Grab, Force Crush,
## Force Throw, Force Push, Cover-Rip, Shatter, and Power-Cell Detonation events.
func broadcast_prop_telekinesis_state(
	prop: Variant,
	op: String,
	holder: Variant = null,
	pos: Vector3 = Vector3.ZERO,
	vel: Vector3 = Vector3.ZERO,
	rot: Vector3 = Vector3.ZERO,
	crush_progress: float = 0.0,
	extra: Dictionary = {}
) -> bool:
	if _applying_replicated_prop_event:
		return false
	var clean_op: String = op.strip_edges().to_lower()
	if not PROP_TK_OPS.has(clean_op):
		return false
	var prop_path: String = _resolve_scene_node_path(prop)
	if prop_path.is_empty():
		return false
	var holder_path: String = _resolve_scene_node_path(holder)
	var eff_pos: Vector3 = pos
	var eff_rot: Vector3 = rot
	var eff_vel: Vector3 = vel
	if is_instance_valid(prop) and prop is Node3D:
		var p3: Node3D = prop as Node3D
		if eff_pos == Vector3.ZERO and p3.is_inside_tree():
			eff_pos = p3.global_position
		if eff_rot == Vector3.ZERO and p3.is_inside_tree():
			eff_rot = p3.global_rotation
		if eff_vel == Vector3.ZERO and p3 is RigidBody3D:
			eff_vel = (p3 as RigidBody3D).linear_velocity
	var safe_vel: Vector3 = eff_vel.limit_length(42.0)
	var safe_crush: float = clampf(crush_progress, 0.0, 1.0)
	var safe_extra: Dictionary = _sanitize_relay_dict(extra)

	var state_record: Dictionary = {
		"prop_path": prop_path,
		"op": clean_op,
		"holder_path": holder_path,
		"pos": eff_pos,
		"vel": safe_vel,
		"rot": eff_rot,
		"crush_progress": safe_crush,
		"extra": safe_extra,
		"is_remote": false,
	}
	_replicated_prop_states[prop_path] = state_record
	if not is_online or not is_inside_tree():
		prop_telekinesis_state_received.emit(prop_path, clean_op, state_record)
		return true
	if multiplayer.is_server():
		rpc("_rpc_apply_prop_telekinesis_state", prop_path, clean_op, holder_path, eff_pos, safe_vel, eff_rot, safe_crush, safe_extra)
		prop_telekinesis_state_received.emit(prop_path, clean_op, state_record)
		return true
	rpc_id(1, "_rpc_request_prop_telekinesis_state", prop_path, clean_op, holder_path, eff_pos, safe_vel, eff_rot, safe_crush, safe_extra)
	return true


@rpc("any_peer", "call_remote", "reliable")
func _rpc_request_prop_telekinesis_state(
	prop_path: String,
	op: String,
	holder_path: String,
	pos: Vector3,
	vel: Vector3,
	rot: Vector3,
	crush_progress: float,
	extra: Dictionary = {}
) -> void:
	if not multiplayer.is_server():
		return
	var clean_op: String = op.strip_edges().to_lower()
	if not PROP_TK_OPS.has(clean_op) or prop_path.is_empty():
		return
	var sender_id: int = multiplayer.get_remote_sender_id()
	var holder_node: Node = _resolve_node_from_path(holder_path)
	if holder_node == null or not holder_node.has_method("get_simulation_peer_id"):
		return
	if int(holder_node.call("get_simulation_peer_id")) != sender_id:
		return
	var prop_node: Node = _resolve_node_from_path(prop_path)
	if is_instance_valid(prop_node) and prop_node is Node3D and is_instance_valid(holder_node) and holder_node is Node3D:
		if clean_op == "grab" or clean_op == "push" or clean_op == "cover_rip":
			if (prop_node as Node3D).global_position.distance_to((holder_node as Node3D).global_position) > MAX_PROP_TK_RANGE:
				return
	var safe_vel: Vector3 = vel.limit_length(42.0)
	var safe_crush: float = clampf(crush_progress, 0.0, 1.0)
	var safe_extra: Dictionary = _sanitize_relay_dict(extra)
	_apply_prop_telekinesis_local(prop_path, clean_op, holder_path, pos, safe_vel, rot, safe_crush, safe_extra)
	for cid in connected_peers:
		if cid != 1 and cid != sender_id:
			rpc_id(cid, "_rpc_apply_prop_telekinesis_state", prop_path, clean_op, holder_path, pos, safe_vel, rot, safe_crush, safe_extra)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_apply_prop_telekinesis_state(
	prop_path: String,
	op: String,
	holder_path: String,
	pos: Vector3,
	vel: Vector3,
	rot: Vector3,
	crush_progress: float,
	extra: Dictionary = {}
) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	var clean_op: String = op.strip_edges().to_lower()
	if not PROP_TK_OPS.has(clean_op) or prop_path.is_empty():
		return
	_apply_prop_telekinesis_local(prop_path, clean_op, holder_path, pos, vel.limit_length(42.0), rot, clampf(crush_progress, 0.0, 1.0), _sanitize_relay_dict(extra))


func _apply_prop_telekinesis_local(
	prop_path: String,
	op: String,
	holder_path: String,
	pos: Vector3,
	vel: Vector3,
	rot: Vector3,
	crush_progress: float,
	extra: Dictionary
) -> void:
	_applying_replicated_prop_event = true
	var state_record: Dictionary = {
		"prop_path": prop_path,
		"op": op,
		"holder_path": holder_path,
		"pos": pos,
		"vel": vel,
		"rot": rot,
		"crush_progress": crush_progress,
		"extra": extra,
		"is_remote": true,
	}
	_replicated_prop_states[prop_path] = state_record
	var prop_node: Node = _resolve_node_from_path(prop_path)
	var holder_raw: Node = _resolve_node_from_path(holder_path)
	var holder_node: Node3D = holder_raw as Node3D if (is_instance_valid(holder_raw) and holder_raw is Node3D) else null
	if prop_node != null and is_instance_valid(prop_node):
		var prop_3d: Node3D = prop_node as Node3D if prop_node is Node3D else null
		match op:
			"grab":
				if prop_3d != null and pos != Vector3.ZERO and prop_3d.global_position.distance_to(pos) > 0.75:
					prop_3d.global_position = pos
				if prop_node.has_method("enter_force_grab") and not (prop_node.get("is_force_grabbed") == true):
					prop_node.call("enter_force_grab", holder_node)
				if prop_3d != null and is_instance_valid(prop_3d) and VfxManager.has_method("set_tk_highlight"):
					VfxManager.call("set_tk_highlight", prop_3d, "grab", 0.0)
			"hold_target":
				if prop_node.has_method("set_force_target_position"):
					prop_node.call("set_force_target_position", pos)
				elif prop_3d != null and pos != Vector3.ZERO:
					prop_3d.global_position = pos
			"crush":
				if prop_node.has_method("apply_crush_progress"):
					prop_node.call("apply_crush_progress", crush_progress, holder_node, 0.05)
				if prop_3d != null and is_instance_valid(prop_3d) and VfxManager.has_method("set_tk_highlight"):
					VfxManager.call("set_tk_highlight", prop_3d, "crush" if crush_progress > 0.04 else "grab", crush_progress)
			"throw":
				if prop_3d != null and pos != Vector3.ZERO and prop_3d.global_position.distance_to(pos) > 0.75:
					prop_3d.global_position = pos
				if prop_node.has_method("exit_force_grab"):
					prop_node.call("exit_force_grab", vel)
				if prop_3d != null and is_instance_valid(prop_3d) and VfxManager.has_method("clear_tk_highlight"):
					VfxManager.call("clear_tk_highlight", prop_3d)
				if DisplayServer.get_name() != "headless" and AudioManager.has_method("play_sfx_3d"):
					var fx_p: Vector3 = pos if pos != Vector3.ZERO else (prop_3d.global_position if (prop_3d != null and is_instance_valid(prop_3d)) else Vector3.ZERO)
					AudioManager.call("play_sfx_3d", "force_whip_throw", fx_p, -2.5)
			"push":
				if prop_node.has_method("apply_force_push"):
					prop_node.call("apply_force_push", vel, holder_node)
			"release":
				if prop_node.has_method("exit_force_grab"):
					prop_node.call("exit_force_grab", Vector3.ZERO)
				if prop_3d != null and is_instance_valid(prop_3d) and VfxManager.has_method("clear_tk_highlight"):
					VfxManager.call("clear_tk_highlight", prop_3d)
			"cover_rip":
				if prop_node.has_method("notify_cover_ripped"):
					prop_node.call("notify_cover_ripped", holder_node, vel)
			"shatter":
				if prop_node.has_method("shatter_prop") and not (prop_node.get("is_shattered") == true):
					prop_node.call("shatter_prop", pos, vel)
			"explode":
				if prop_node.has_method("detonate_power_cell") and not (prop_node.get("is_exploded") == true):
					prop_node.call("detonate_power_cell", pos, holder_node)
	prop_telekinesis_state_received.emit(prop_path, op, state_record)
	_applying_replicated_prop_event = false


## Reliable Server->All (and Client->Server->All) relay for discrete v2.0.0 combat events:
## guard_break, unblockable_telegraph, parry_golden, armor_break, precision_evade,
## force_crush, force_throw, force_slam, force_repulse, cover_ripped, cover_dash, saber_throw.
func broadcast_combat_event(
	event_kind: String,
	actor: Variant = null,
	target: Variant = null,
	origin: Vector3 = Vector3.ZERO,
	direction: Vector3 = Vector3.ZERO,
	intensity: float = 1.0,
	extra: Dictionary = {}
) -> bool:
	var clean_kind: String = event_kind.strip_edges().to_lower()
	if not COMBAT_EVENT_KINDS.has(clean_kind):
		return false
	var actor_path: String = _resolve_scene_node_path(actor)
	var target_path: String = _resolve_scene_node_path(target)
	var eff_origin: Vector3 = origin
	if eff_origin == Vector3.ZERO:
		if is_instance_valid(actor) and actor is Node3D and (actor as Node3D).is_inside_tree():
			eff_origin = (actor as Node3D).global_position
		elif is_instance_valid(target) and target is Node3D and (target as Node3D).is_inside_tree():
			eff_origin = (target as Node3D).global_position
	var safe_dir: Vector3 = direction.limit_length(42.0)
	var safe_intensity: float = clampf(intensity, 0.0, 40.0)
	var safe_extra: Dictionary = _sanitize_relay_dict(extra)
	var payload: Dictionary = {
		"event_kind": clean_kind,
		"actor_path": actor_path,
		"target_path": target_path,
		"origin": eff_origin,
		"direction": safe_dir,
		"intensity": safe_intensity,
		"extra": safe_extra,
		"is_remote": false,
	}
	if not is_online or not is_inside_tree():
		combat_event_received.emit(clean_kind, payload)
		return true
	if multiplayer.is_server():
		rpc("_rpc_apply_combat_event", clean_kind, actor_path, target_path, eff_origin, safe_dir, safe_intensity, safe_extra)
		combat_event_received.emit(clean_kind, payload)
		return true
	rpc_id(1, "_rpc_request_combat_event", clean_kind, actor_path, target_path, eff_origin, safe_dir, safe_intensity, safe_extra)
	return true


@rpc("any_peer", "call_remote", "reliable")
func _rpc_request_combat_event(
	event_kind: String,
	actor_path: String,
	target_path: String,
	origin: Vector3,
	direction: Vector3,
	intensity: float,
	extra: Dictionary = {}
) -> void:
	if not multiplayer.is_server():
		return
	var clean_kind: String = event_kind.strip_edges().to_lower()
	if not COMBAT_EVENT_KINDS.has(clean_kind):
		return
	var sender_id: int = multiplayer.get_remote_sender_id()
	var actor_node: Node = _resolve_node_from_path(actor_path)
	if actor_node == null or not actor_node.has_method("get_simulation_peer_id"):
		return
	if int(actor_node.call("get_simulation_peer_id")) != sender_id:
		return
	if is_instance_valid(actor_node) and actor_node is Node3D and origin != Vector3.ZERO:
		if (actor_node as Node3D).global_position.distance_to(origin) > MAX_COMBAT_EVENT_ORIGIN_DIST:
			return
	var safe_dir: Vector3 = direction.limit_length(42.0)
	var safe_intensity: float = clampf(intensity, 0.0, 40.0)
	var safe_extra: Dictionary = _sanitize_relay_dict(extra)
	_apply_combat_event_local(clean_kind, actor_path, target_path, origin, safe_dir, safe_intensity, safe_extra)
	for cid in connected_peers:
		if cid != 1 and cid != sender_id:
			rpc_id(cid, "_rpc_apply_combat_event", clean_kind, actor_path, target_path, origin, safe_dir, safe_intensity, safe_extra)


@rpc("any_peer", "call_remote", "reliable")
func _rpc_apply_combat_event(
	event_kind: String,
	actor_path: String,
	target_path: String,
	origin: Vector3,
	direction: Vector3,
	intensity: float,
	extra: Dictionary = {}
) -> void:
	if multiplayer.get_remote_sender_id() != 1:
		return
	var clean_kind: String = event_kind.strip_edges().to_lower()
	if not COMBAT_EVENT_KINDS.has(clean_kind):
		return
	_apply_combat_event_local(clean_kind, actor_path, target_path, origin, direction.limit_length(42.0), clampf(intensity, 0.0, 40.0), _sanitize_relay_dict(extra))


func _apply_combat_event_local(
	event_kind: String,
	actor_path: String,
	target_path: String,
	origin: Vector3,
	direction: Vector3,
	intensity: float,
	extra: Dictionary
) -> void:
	var actor_node: Node = _resolve_node_from_path(actor_path)
	var target_node: Node = _resolve_node_from_path(target_path)
	var actor_3d: Node3D = actor_node as Node3D if (is_instance_valid(actor_node) and actor_node is Node3D) else null
	var target_3d: Node3D = target_node as Node3D if (is_instance_valid(target_node) and target_node is Node3D) else null
	var fx_pos: Vector3 = origin
	if fx_pos == Vector3.ZERO:
		if target_3d != null and is_instance_valid(target_3d):
			fx_pos = target_3d.global_position + Vector3.UP * 1.1
		elif actor_3d != null and is_instance_valid(actor_3d):
			fx_pos = actor_3d.global_position + Vector3.UP * 1.1
	var safe_nrm: Vector3 = direction.normalized() if direction.length_squared() > 0.0001 else Vector3.UP
	var headless: bool = DisplayServer.get_name() == "headless"

	match event_kind:
		"guard_break":
			var victim: Node = target_node if target_node != null else actor_node
			if victim != null and is_instance_valid(victim):
				var was_gb: bool = _read_actor_bool(victim, "is_guard_broken")
				if "is_guard_broken" in victim:
					victim.set("is_guard_broken", true)
				if "is_defending" in victim:
					victim.set("is_defending", false)
				if "posture" in victim:
					victim.set("posture", 0.0)
				if not was_gb and victim.has_signal("guard_broken_changed"):
					victim.emit_signal("guard_broken_changed", true)
			if not headless:
				if VfxManager.has_method("spawn_guard_break_burst"):
					VfxManager.call("spawn_guard_break_burst", fx_pos)
				if AudioManager.has_method("play_sfx_3d"):
					AudioManager.call("play_sfx_3d", "saber_guard_break", fx_pos, -1.0)
		"unblockable_telegraph":
			var dur: float = clampf(float(extra.get("duration", intensity if intensity > 0.1 else 0.60)), 0.15, 2.0)
			if actor_node != null and is_instance_valid(actor_node):
				if "is_unblockable_attacking" in actor_node:
					actor_node.set("is_unblockable_attacking", true)
				if "lightsaber" in actor_node:
					var saber_v: Variant = actor_node.get("lightsaber")
					if is_instance_valid(saber_v) and (saber_v as Object).has_method("set_unblockable_glow"):
						(saber_v as Object).call("set_unblockable_glow", 1.0)
				if not headless and actor_3d != null and VfxManager.has_method("apply_unblockable_telegraph"):
					VfxManager.call("apply_unblockable_telegraph", actor_3d, dur, fx_pos)
			if not headless and AudioManager.has_method("play_sfx_3d"):
				AudioManager.call("play_sfx_3d", "saber_unblockable_warn", fx_pos, -1.5)
		"parry_golden":
			if not headless:
				if VfxManager.has_method("spawn_parry_golden_burst"):
					VfxManager.call("spawn_parry_golden_burst", fx_pos, safe_nrm)
				if AudioManager.has_method("play_sfx_3d"):
					AudioManager.call("play_sfx_3d", "saber_parry_golden", fx_pos, -1.0)
		"armor_break":
			var arm_victim: Node = target_node if target_node != null else actor_node
			if arm_victim != null and is_instance_valid(arm_victim) and extra.get("cracked", false) == true and "armor_cracked" in arm_victim:
				arm_victim.set("armor_cracked", true)
			if not headless:
				if VfxManager.has_method("spawn_armor_break_burst"):
					VfxManager.call("spawn_armor_break_burst", fx_pos, safe_nrm, direction)
				if AudioManager.has_method("play_sfx_3d"):
					AudioManager.call("play_sfx_3d", "armor_plate_break", fx_pos, -1.5)
		"precision_evade":
			if not headless:
				if actor_3d != null and is_instance_valid(actor_3d) and VfxManager.has_method("spawn_evade_afterimage"):
					var ev_dur: float = clampf(float(extra.get("duration", 0.34)), 0.15, 0.8)
					VfxManager.call("spawn_evade_afterimage", actor_3d, Color(0.28, 0.88, 1.0), ev_dur)
				if AudioManager.has_method("play_sfx_3d"):
					AudioManager.call("play_sfx_3d", "force_precision_evade", fx_pos, -2.0)
		"force_crush":
			var crush_target: Node = target_node if target_node != null else actor_node
			var p: float = clampf(float(extra.get("progress", intensity)), 0.0, 1.0)
			if crush_target != null and is_instance_valid(crush_target):
				if crush_target.has_method("apply_crush_progress"):
					crush_target.call("apply_crush_progress", p, actor_3d, 0.05)
				elif crush_target is Node3D and not headless and VfxManager.has_method("set_tk_highlight"):
					VfxManager.call("set_tk_highlight", crush_target as Node3D, "crush" if p > 0.04 else "none", p)
			if not headless and extra.get("detonated", false) == true:
				if VfxManager.has_method("spawn_surface_shockwave"):
					VfxManager.call("spawn_surface_shockwave", fx_pos, Vector3.UP, 3.4, Color(0.58, 0.88, 1.0))
				if AudioManager.has_method("play_sfx_3d"):
					AudioManager.call("play_sfx_3d", "force_wall_splat", fx_pos, -1.0)
		"force_throw":
			if not headless:
				if extra.get("wall_splat", false) == true:
					if VfxManager.has_method("spawn_wall_splat_burst"):
						VfxManager.call("spawn_wall_splat_burst", fx_pos, safe_nrm, clampf(intensity, 6.0, 28.0))
					if AudioManager.has_method("play_sfx_3d"):
						AudioManager.call("play_sfx_3d", "force_wall_splat", fx_pos, -1.5)
				elif AudioManager.has_method("play_sfx_3d"):
					AudioManager.call("play_sfx_3d", "force_whip_throw", fx_pos, -2.0)
		"force_slam":
			if not headless:
				if VfxManager.has_method("spawn_surface_shockwave"):
					VfxManager.call("spawn_surface_shockwave", fx_pos, Vector3.UP, clampf(float(extra.get("radius", 4.5)), 1.5, 8.0), Color(0.45, 0.82, 1.0))
				if AudioManager.has_method("play_sfx_3d"):
					AudioManager.call("play_sfx_3d", "saber_ground_stab", fx_pos, -1.0)
		"force_repulse":
			if not headless:
				if VfxManager.has_method("spawn_surface_shockwave"):
					VfxManager.call("spawn_surface_shockwave", fx_pos, Vector3.UP, clampf(float(extra.get("radius", 5.5)), 2.0, 10.0), Color(0.55, 0.88, 1.0))
				if AudioManager.has_method("play_sfx_3d"):
					AudioManager.call("play_sfx_3d", "force_push_blast", fx_pos, -1.0)
		"cover_ripped":
			if target_node != null and is_instance_valid(target_node) and "cover_system" in target_node:
				var cs_v: Variant = target_node.get("cover_system")
				if is_instance_valid(cs_v):
					var cs_obj: Object = cs_v as Object
					if cs_obj.get("in_cover") == true and cs_obj.has_method("exit_cover"):
						cs_obj.call("exit_cover", "cover_ripped")
			if not headless:
				if VfxManager.has_method("spawn_surface_shockwave"):
					VfxManager.call("spawn_surface_shockwave", fx_pos + Vector3.UP * 0.3, Vector3.UP, 2.2, Color(0.42, 0.84, 1.0))
				if AudioManager.has_method("play_sfx_3d"):
					AudioManager.call("play_sfx_3d", "force_pull", fx_pos, -2.5)
		"cover_dash":
			if actor_node != null and is_instance_valid(actor_node) and "_remote_cover_dashing" in actor_node:
				actor_node.set("_remote_cover_dashing", extra.get("active", true) == true)
			if not headless and AudioManager.has_method("play_sfx_3d"):
				AudioManager.call("play_sfx_3d", "cover_snap_armor", fx_pos, -4.0)
		"saber_throw":
			if not headless and AudioManager.has_method("play_sfx_3d"):
				AudioManager.call("play_sfx_3d", "saber_swing", fx_pos, -2.5)

	var payload: Dictionary = {
		"event_kind": event_kind,
		"actor_path": actor_path,
		"target_path": target_path,
		"origin": fx_pos,
		"direction": direction,
		"intensity": intensity,
		"extra": extra,
		"is_remote": true,
	}
	combat_event_received.emit(event_kind, payload)


# ==============================================================================
# v2.0.0 OPERATION KNIGHTFALL SIEGE & LATE-JOIN STATE SYNC
# ==============================================================================

## Broadcasts authoritative Operation Knightfall Siege phase, capture progress & ticket state
## to all connected clients (target_peer_id <= 0) or a specific late-joining client.
func broadcast_siege_state(target_peer_id: int = 0) -> void:
	if not is_online or not multiplayer.is_server() or not is_inside_tree():
		return
	var mm: Node = get_node_or_null("/root/MatchManager")
	if mm != null and mm.has_method("sync_siege_state"):
		mm.call("sync_siege_state", target_peer_id)


func sync_siege_state_to_peer(peer_id: int) -> void:
	if peer_id <= 1:
		return
	broadcast_siege_state(peer_id)


## Pushes full Operation Knightfall Siege state, quantized actor combat meters, and replicated prop
## telekinesis states to a late-joining client immediately after its arena snapshot handshake.
func _push_late_join_state_to_peer(cid: int) -> void:
	if not is_online or not multiplayer.is_server() or not is_inside_tree() or cid <= 1:
		return
	if not connected_peers.has(cid):
		return
	rpc_id(cid, "_rpc_sync_host_map", GameConfig.active_map_id, GameConfig.match_mode, GameConfig.temple_arena_size)
	broadcast_siege_state(cid)
	var full_batch: Dictionary = {}
	for raw_c: Variant in get_tree().get_nodes_in_group("character"):
		if not is_instance_valid(raw_c) or not (raw_c is Node):
			continue
		var c := raw_c as Node
		if c.is_queued_for_deletion():
			continue
		var aname: String = String(c.name)
		if not aname.is_empty():
			var packed: int = pack_actor_combat_state(c)
			if not _actor_combat_packed_cache.has(aname):
				_actor_combat_packed_cache[aname] = packed
			full_batch[aname] = packed
	if not full_batch.is_empty():
		rpc_id(cid, "_rpc_sync_actor_combat_batch_reliable", full_batch)
	for p_path in _replicated_prop_states.keys():
		var rec: Dictionary = _replicated_prop_states[p_path]
		var rec_op: String = str(rec.get("op", ""))
		if rec_op == "shatter" or rec_op == "explode" or rec_op == "grab" or rec_op == "crush":
			rpc_id(
				cid,
				"_rpc_apply_prop_telekinesis_state",
				str(rec.get("prop_path", p_path)),
				rec_op,
				str(rec.get("holder_path", "")),
				rec.get("pos", Vector3.ZERO) as Vector3,
				rec.get("vel", Vector3.ZERO) as Vector3,
				rec.get("rot", Vector3.ZERO) as Vector3,
				float(rec.get("crush_progress", 0.0)),
				rec.get("extra", {}) as Dictionary
			)
