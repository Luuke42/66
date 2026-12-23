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

const MUSIC_TRACKS := {
	"beethoven_7_allegretto": "res://assets/audio/beethoven_7_allegretto.mp3",
	"temple_ambient_theme": "res://assets/audio/temple_ambient_theme.wav",
}

const ACOUSTIC_BUS_NAMES := [
	"Music",
	"SFX_Direct",
	"SFX_Cathedral_Hall",
	"SFX_Cloister",
	"SFX_Exterior",
	"SFX_Distant_Echo",
]

const ECHOING_COMBAT_SFX := [
	"blaster_dc15s",
	"blaster_deflect",
	"blaster_deflect_perfect",
	"force_push_release",
	"force_pull",
	"saber_ignite",
	"saber_hit",
	"saber_swing_heavy",
	"melee_bash",
]

const DIRECT_POOL_SIZE := 48
const ECHO_POOL_SIZE := 16
const SPEED_OF_SOUND := 343.0
const ECHO_COOLDOWN_MSEC := 65

var _streams: Dictionary = {}
var _pool_3d: Array[AudioStreamPlayer3D] = []
var _pool_idx: int = 0
var _pool_echo: Array[AudioStreamPlayer3D] = []
var _echo_idx: int = 0
var _last_echo_msec: int = 0
var _player_2d: AudioStreamPlayer
var _music_player: AudioStreamPlayer


func _ready() -> void:
	_setup_acoustic_buses()
	for sfx in SFX_NAMES:
		var path := "res://assets/audio/%s.wav" % sfx
		if ResourceLoader.exists(path):
			_streams[sfx] = load(path)
	for track_name in MUSIC_TRACKS.keys():
		var mpath: String = MUSIC_TRACKS[track_name]
		if ResourceLoader.exists(mpath):
			var mstream := load(mpath) as AudioStream
			if mstream is AudioStreamMP3:
				(mstream as AudioStreamMP3).loop = true
			if mstream != null:
				_streams[track_name] = mstream
	for i in DIRECT_POOL_SIZE:
		var p := AudioStreamPlayer3D.new()
		p.name = "Pool3D_%d" % i
		p.max_distance = 140.0
		p.unit_size = 11.5
		p.attenuation_filter_cutoff_hz = 3200.0
		p.attenuation_filter_db = -14.0
		p.area_mask = 1
		p.bus = "SFX_Cathedral_Hall"
		add_child(p)
		_pool_3d.append(p)
	for i in ECHO_POOL_SIZE:
		var ep := AudioStreamPlayer3D.new()
		ep.name = "Echo3D_%d" % i
		ep.max_distance = 170.0
		ep.unit_size = 24.0
		ep.attenuation_filter_cutoff_hz = 1800.0
		ep.attenuation_filter_db = -10.0
		ep.area_mask = 0
		ep.bus = "SFX_Distant_Echo"
		add_child(ep)
		_pool_echo.append(ep)
	_player_2d = AudioStreamPlayer.new()
	_player_2d.bus = "SFX_Direct"
	add_child(_player_2d)
	_music_player = AudioStreamPlayer.new()
	_music_player.bus = "Music"
	_music_player.finished.connect(func():
		if is_instance_valid(_music_player) and _music_player.stream != null and DisplayServer.get_name() != "headless":
			_music_player.play()
	)
	add_child(_music_player)


func _ensure_bus(bus_name: String, send_to: String = "Master") -> int:
	var idx := AudioServer.get_bus_index(bus_name)
	if idx < 0:
		AudioServer.add_bus()
		idx = AudioServer.bus_count - 1
		AudioServer.set_bus_name(idx, bus_name)
	AudioServer.set_bus_send(idx, send_to)
	return idx


func _setup_acoustic_buses() -> void:
	# Gentle master limiter so 28 echoing blasters + Force pushes never clip.
	var master_idx := AudioServer.get_bus_index("Master")
	if master_idx >= 0 and AudioServer.get_bus_effect_count(master_idx) == 0:
		var lim := AudioEffectLimiter.new()
		lim.ceiling_db = -0.8
		lim.threshold_db = -2.0
		AudioServer.add_bus_effect(master_idx, lim)

	# Clean un-reverbed music bus for Beethoven 7 Allegretto.
	_ensure_bus("Music", "Master")
	# Punchy dry bus for close-range transients & UI SFX.
	_ensure_bus("SFX_Direct", "Master")

	# Grand Hall / Archives / High Council cavernous marble acoustics.
	var hall_idx := _ensure_bus("SFX_Cathedral_Hall", "Master")
	if AudioServer.get_bus_effect_count(hall_idx) == 0:
		var rev := AudioEffectReverb.new()
		rev.room_size = 0.88
		rev.damping = 0.28
		rev.spread = 0.92
		rev.wet = 0.46
		rev.dry = 0.74
		rev.predelay_msec = 38.0
		rev.predelay_feedback = 0.35
		rev.hipass = 0.08
		AudioServer.add_bus_effect(hall_idx, rev)
		var del := AudioEffectDelay.new()
		del.tap1_active = true
		del.tap1_delay_ms = 145.0
		del.tap1_level_db = -11.5
		del.tap1_pan = -0.35
		del.tap2_active = true
		del.tap2_delay_ms = 285.0
		del.tap2_level_db = -17.5
		del.tap2_pan = 0.35
		del.feedback_active = false
		AudioServer.add_bus_effect(hall_idx, del)

	# Map Room & Dark Cloisters resonant stone chamber.
	var cloister_idx := _ensure_bus("SFX_Cloister", "Master")
	if AudioServer.get_bus_effect_count(cloister_idx) == 0:
		var crev := AudioEffectReverb.new()
		crev.room_size = 0.64
		crev.damping = 0.48
		crev.spread = 0.80
		crev.wet = 0.42
		crev.dry = 0.78
		crev.predelay_msec = 24.0
		crev.predelay_feedback = 0.25
		AudioServer.add_bus_effect(cloister_idx, crev)

	# Exterior Terrace & Coruscant skyline canyon slap-back.
	var ext_idx := _ensure_bus("SFX_Exterior", "Master")
	if AudioServer.get_bus_effect_count(ext_idx) == 0:
		var erev := AudioEffectReverb.new()
		erev.room_size = 0.72
		erev.damping = 0.22
		erev.spread = 0.95
		erev.wet = 0.30
		erev.dry = 0.85
		erev.predelay_msec = 92.0
		erev.predelay_feedback = 0.24
		AudioServer.add_bus_effect(ext_idx, erev)
		var edel := AudioEffectDelay.new()
		edel.tap1_active = true
		edel.tap1_delay_ms = 260.0
		edel.tap1_level_db = -14.0
		edel.tap1_pan = 0.25
		edel.tap2_active = false
		AudioServer.add_bus_effect(ext_idx, edel)

	# Dedicated multi-room cross-hall booming echo tail.
	var dist_idx := _ensure_bus("SFX_Distant_Echo", "Master")
	if AudioServer.get_bus_effect_count(dist_idx) == 0:
		var lpf := AudioEffectLowPassFilter.new()
		lpf.cutoff_hz = 1250.0
		lpf.resonance = 0.32
		AudioServer.add_bus_effect(dist_idx, lpf)
		var drev := AudioEffectReverb.new()
		drev.room_size = 0.96
		drev.damping = 0.40
		drev.spread = 1.0
		drev.wet = 0.84
		drev.dry = 0.22
		drev.predelay_msec = 68.0
		drev.predelay_feedback = 0.48
		AudioServer.add_bus_effect(dist_idx, drev)
		var ddel := AudioEffectDelay.new()
		ddel.tap1_active = true
		ddel.tap1_delay_ms = 210.0
		ddel.tap1_level_db = -7.5
		ddel.tap1_pan = -0.45
		ddel.tap2_active = true
		ddel.tap2_delay_ms = 410.0
		ddel.tap2_level_db = -13.5
		ddel.tap2_pan = 0.45
		ddel.feedback_active = true
		ddel.feedback_delay_ms = 320.0
		ddel.feedback_level_db = -15.0
		AudioServer.add_bus_effect(dist_idx, ddel)


func get_acoustic_bus_for_position(pos: Vector3) -> String:
	if pos.z >= 28.0:
		return "SFX_Exterior"
	if pos.x <= -14.0:
		return "SFX_Cloister"
	return "SFX_Cathedral_Hall"


func compute_echo_delay_sec(distance_m: float) -> float:
	return clampf(distance_m / SPEED_OF_SOUND, 0.045, 0.22)


func get_acoustic_bus_names() -> PackedStringArray:
	return PackedStringArray(ACOUSTIC_BUS_NAMES)


func get_direct_pool_size() -> int:
	return _pool_3d.size()


func get_echo_pool_size() -> int:
	return _pool_echo.size()


func play_music(track_name: String = "beethoven_7_allegretto", volume_db: float = -12.0) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var stream: AudioStream = _streams.get(track_name, null)
	if stream == null and track_name != "temple_ambient_theme":
		stream = _streams.get("temple_ambient_theme", null)
	if stream == null:
		return
	if _music_player.stream == stream and _music_player.playing:
		_music_player.volume_db = volume_db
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
	var is_echoing: bool = ECHOING_COMBAT_SFX.has(sfx_name)
	var dist := 0.0
	var occluded := false
	var vp := get_viewport()
	var cam := vp.get_camera_3d() if vp != null else null
	if cam != null and cam.is_inside_tree():
		var cam_pos := cam.global_position
		dist = cam_pos.distance_to(world_pos)
		if is_echoing and dist > 4.0:
			var world := cam.get_world_3d()
			if world != null and world.direct_space_state != null:
				var q := PhysicsRayQueryParameters3D.create(cam_pos, world_pos, 1)
				var hit := world.direct_space_state.intersect_ray(q)
				occluded = not hit.is_empty()

	var p: AudioStreamPlayer3D = _pool_3d[_pool_idx]
	_pool_idx = (_pool_idx + 1) % _pool_3d.size()
	p.global_position = world_pos
	p.stream = stream
	p.bus = get_acoustic_bus_for_position(world_pos)
	p.max_distance = 140.0 if is_echoing else 52.0
	p.unit_size = 11.5 if is_echoing else 6.0
	if occluded:
		p.volume_db = volume_db - 5.5
		p.attenuation_filter_cutoff_hz = 1400.0
	else:
		p.volume_db = volume_db
		p.attenuation_filter_cutoff_hz = 3200.0
	p.pitch_scale = 1.0 + randf_range(-pitch_var, pitch_var)
	p.play()

	if is_echoing and (occluded or dist > 13.0):
		var now_ms := Time.get_ticks_msec()
		if now_ms - _last_echo_msec >= ECHO_COOLDOWN_MSEC:
			_last_echo_msec = now_ms
			var delay_sec := compute_echo_delay_sec(dist)
			var echo_vol := volume_db - (3.5 if occluded else 5.5) - clampf(dist * 0.04, 0.0, 5.0)
			var tree := get_tree()
			if tree != null:
				tree.create_timer(delay_sec).timeout.connect(func():
					_spawn_echo_tail(stream, world_pos, echo_vol)
				)


func play_distant_siege_echo(sfx_name: String, world_pos: Vector3, volume_db: float = -13.0) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var stream: AudioStream = _streams.get(sfx_name, null)
	if stream == null:
		return
	_spawn_echo_tail(stream, world_pos, volume_db)


func _spawn_echo_tail(stream: AudioStream, world_pos: Vector3, volume_db: float) -> void:
	if DisplayServer.get_name() == "headless" or _pool_echo.is_empty():
		return
	var ep: AudioStreamPlayer3D = _pool_echo[_echo_idx]
	_echo_idx = (_echo_idx + 1) % _pool_echo.size()
	ep.global_position = world_pos
	ep.stream = stream
	ep.bus = "SFX_Distant_Echo"
	ep.volume_db = volume_db
	ep.pitch_scale = randf_range(0.93, 0.98)
	ep.play()


func play_2d(sfx_name: String, volume_db: float = 0.0) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var stream: AudioStream = _streams.get(sfx_name, null)
	if stream == null:
		return
	_player_2d.stream = stream
	_player_2d.volume_db = volume_db
	_player_2d.play()
