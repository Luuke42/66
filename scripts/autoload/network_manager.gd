extends Node
## Godot 4 ENetMultiplayerPeer session manager supporting Solo, Host, and Join modes.

signal peer_joined(peer_id: int)
signal peer_left(peer_id: int)
signal connection_status_changed(status_text: String)

var peer: ENetMultiplayerPeer = null
var connected_peers: Array[int] = []
var is_online: bool = false


func _ready() -> void:
	multiplayer.peer_connected.connect(_on_peer_connected)
	multiplayer.peer_disconnected.connect(_on_peer_disconnected)
	multiplayer.connected_to_server.connect(_on_connected_to_server)
	multiplayer.connection_failed.connect(_on_connection_failed)
	multiplayer.server_disconnected.connect(_on_server_disconnected)


func start_solo() -> void:
	close_session()
	is_online = false
	GameConfig.network_mode = "solo"
	connection_status_changed.emit("Solo Mode (Local Authority)")


func host_match(port: int = 7777, max_clients: int = 31) -> Error:
	close_session()
	peer = ENetMultiplayerPeer.new()
	var err := peer.create_server(port, max_clients)
	if err != OK:
		connection_status_changed.emit("Host failed (error %d)" % err)
		return err
	multiplayer.multiplayer_peer = peer
	is_online = true
	GameConfig.network_mode = "host"
	connected_peers = [1]
	connection_status_changed.emit("Hosting on UDP port %d" % port)
	return OK


func join_match(ip: String, port: int = 7777) -> Error:
	close_session()
	peer = ENetMultiplayerPeer.new()
	var err := peer.create_client(ip, port)
	if err != OK:
		connection_status_changed.emit("Join failed (error %d)" % err)
		return err
	multiplayer.multiplayer_peer = peer
	is_online = true
	GameConfig.network_mode = "join"
	connection_status_changed.emit("Connecting to %s:%d..." % [ip, port])
	return OK


func close_session() -> void:
	if peer != null:
		peer.close()
		peer = null
	multiplayer.multiplayer_peer = OfflineMultiplayerPeer.new()
	connected_peers.clear()
	is_online = false


func is_authority() -> bool:
	return not is_online or multiplayer.is_server()


func _on_peer_connected(id: int) -> void:
	if not connected_peers.has(id):
		connected_peers.append(id)
	peer_joined.emit(id)


func _on_peer_disconnected(id: int) -> void:
	connected_peers.erase(id)
	peer_left.emit(id)


func _on_connected_to_server() -> void:
	connection_status_changed.emit("Connected to host")


func _on_connection_failed() -> void:
	close_session()
	connection_status_changed.emit("Connection failed")


func _on_server_disconnected() -> void:
	close_session()
	connection_status_changed.emit("Disconnected from server")
