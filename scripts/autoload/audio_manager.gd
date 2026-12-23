extends Node
## Pooled 3D and 2D audio playback manager for procedural SFX.

const SFX_NAMES := [
	"saber_hum", "saber_ignite", "saber_retract",
	"saber_swing_light", "saber_swing_heavy", "saber_hit",
	"blaster_dc15s", "blaster_deflect", "blaster_deflect_perfect",
	"force_push_charge", "force_push_release", "force_pull", "force_grab_loop",
	"footstep_jedi", "footstep_trooper", "dodge_roll", "vault_climb",
	"melee_bash", "fire_crackle", "night_wind", "flashlight_click",
	"victory_jedi", "victory_trooper", "temple_ambient_theme",
]

var _streams: Dictionary = {}
var _pool_3d: Array[AudioStreamPlayer3D] = []
var _pool_idx: int = 0
var _player_2d: AudioStreamPlayer
var _music_player: AudioStreamPlayer


func _ready() -> void:
	for sfx in SFX_NAMES:
		var path := "res://assets/audio/%s.wav" % sfx
		if ResourceLoader.exists(path):
			_streams[sfx] = load(path)
	for i in 24:
		var p := AudioStreamPlayer3D.new()
		p.max_distance = 55.0
		p.unit_size = 6.0
		add_child(p)
		_pool_3d.append(p)
	_player_2d = AudioStreamPlayer.new()
	add_child(_player_2d)
	_music_player = AudioStreamPlayer.new()
	_music_player.finished.connect(func():
		if is_instance_valid(_music_player) and _music_player.stream != null and DisplayServer.get_name() != "headless":
			_music_player.play()
	)
	add_child(_music_player)


func play_music(track_name: String = "temple_ambient_theme", volume_db: float = -18.0) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var stream: AudioStream = _streams.get(track_name, null)
	if stream == null:
		return
	if _music_player.stream == stream and _music_player.playing:
		return
	_music_player.stream = stream
	_music_player.volume_db = volume_db
	_music_player.play()


func stop_music() -> void:
	if is_instance_valid(_music_player):
		_music_player.stop()


func get_stream(sfx_name: String) -> AudioStream:
	return _streams.get(sfx_name, null)


func play_3d(sfx_name: String, world_pos: Vector3, volume_db: float = 0.0, pitch_var: float = 0.06) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var stream: AudioStream = _streams.get(sfx_name, null)
	if stream == null:
		return
	var p: AudioStreamPlayer3D = _pool_3d[_pool_idx]
	_pool_idx = (_pool_idx + 1) % _pool_3d.size()
	p.global_position = world_pos
	p.stream = stream
	p.volume_db = volume_db
	p.pitch_scale = 1.0 + randf_range(-pitch_var, pitch_var)
	p.play()


func play_2d(sfx_name: String, volume_db: float = 0.0) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var stream: AudioStream = _streams.get(sfx_name, null)
	if stream == null:
		return
	_player_2d.stream = stream
	_player_2d.volume_db = volume_db
	_player_2d.play()
