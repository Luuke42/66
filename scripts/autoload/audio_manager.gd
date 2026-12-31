extends Node
## Pooled 3D and 2D audio playback manager for procedural SFX (v1.4.0).
##
## - 48-voice direct 3D pool with distance culling, priority voice stealing
##   (first idle -> lowest priority [footstep 0 .. force 4] -> farthest) and per-sound caps
##   (trooper footsteps <= 6, DC-15S blasters <= 12).
## - 3D voices play DRY on "SFX_Direct"; room reverb is added by Area3D acoustic zones on the
##   dedicated reverb collision layer (1 << 9 = 512) whose buses are pure wet (dry 0 / wet 1).
## - 16-voice distant echo pool (pause-safe delayed tails).
## - Master AudioEffectHardLimiter (-0.8 dB ceiling).
## - 2D UI player (max_polyphony 8) + stinger player + two crossfading music players, all
##   PROCESS_MODE_ALWAYS so UI clicks and music keep working while the tree is paused.
## - 1.5 s music crossfade, 10 dB music ducking under stingers, user volume settings.
## - `noise_reported` signal for AI hearing (blaster fire, saber hits/clashes, Force push).

signal noise_reported(pos: Vector3, radius: float, source_team: String)

const SFX_NAMES := [
	"saber_hum", "saber_hum_bright", "saber_hum_deep", "saber_hum_unstable",
	"saber_ignite", "saber_ignite_2", "saber_retract", "saber_retract_2",
	"saber_swing_light", "saber_swing_light_2", "saber_swing_heavy", "saber_swing_heavy_2",
	"saber_hit", "saber_burn_sizzle",
	"saber_clash_1", "saber_clash_2", "saber_clash_3", "saber_clash_4", "saber_scrape_loop",
	"saber_parry_golden", "saber_guard_break", "saber_unblockable_warn", "saber_whoosh_loop", "saber_ground_stab",
	"kyber_select_blue", "kyber_select_cyan", "kyber_select_green", "kyber_select_yellow",
	"kyber_select_orange", "kyber_select_purple", "kyber_select_indigo", "kyber_select_magenta",
	"kyber_select_white", "kyber_select_red",
	"blaster_dc15s", "blaster_dc15s_2", "blaster_dc15s_3",
	"blaster_dc17", "blaster_dc17_2", "weapon_swap",
	"blaster_overheat", "blaster_cool_success", "blaster_super_cool", "blaster_cool_fail",
	"blaster_deflect", "blaster_deflect_perfect",
	"blaster_whiz_near_1", "blaster_whiz_near_2", "bolt_impact_stone_1", "bolt_impact_stone_2",
	"force_push_charge", "force_push_release", "force_push_release_2", "force_pull", "force_grab_loop",
	"force_tk_lock", "force_crush_build_loop", "force_whip_throw", "force_wall_splat", "force_precision_evade",
	"footstep_jedi", "footstep_jedi_2", "footstep_jedi_3",
	"footstep_trooper", "footstep_trooper_2", "footstep_trooper_3",
	"footstep_metal_1", "footstep_metal_2", "footstep_carpet_1", "footstep_carpet_2",
	"dodge_roll", "vault_climb",
	"melee_bash", "melee_bash_2", "armor_impact_1", "armor_impact_2", "armor_impact_3", "armor_plate_break",
	"cover_snap_armor", "grenade_pin_pull",
	"prop_shatter_1", "prop_shatter_2", "saber_throw_loop", "force_slam_boom",
	"fire_crackle", "night_wind", "flashlight_click", "cable_spark",
	"droid_r2_chirp", "droid_r5_chirp", "droid_gonk", "droid_mouse_chirp", "droid_jn66_scan",
	"laat_engine_loop", "laat_flyby", "laat_door_open", "laat_door_close", "laat_laser_cannon",
	"hitmarker_body", "hitmarker_headshot", "kill_confirm",
	"thermal_detonator_throw", "thermal_detonator_bounce", "thermal_detonator_beep", "thermal_detonator_explode",
	"scan_dart_ping",
	"clone_comm_spotted", "clone_comm_grenade", "clone_comm_overheat", "clone_comm_kill",
	"clone_comm_flank", "clone_comm_down", "clone_comm_breach", "clone_comm_retreat",
	"clone_pain_1", "clone_pain_2", "clone_pain_3", "clone_death_1", "clone_death_2",
	"score_layer_stealth", "score_layer_combat", "score_layer_climax",
	"victory_jedi", "victory_trooper", "temple_ambient_theme",
	"dojo_remote_charge", "dojo_remote_shot", "dojo_wave_gong", "dojo_star_chime",
]

const ADAPTIVE_SCORE_LAYERS := ["score_layer_stealth", "score_layer_combat", "score_layer_climax"]

const SABER_CLASH_SFX := ["saber_clash_1", "saber_clash_2", "saber_clash_3", "saber_clash_4"]

## Organic round-robin variations for Republic Clone Trooper DC-15S & DC-17 blasters.
const BLASTER_VARIANTS := {
	"blaster_dc15s": ["blaster_dc15s", "blaster_dc15s_2", "blaster_dc15s_3"],
	"blaster_dc17": ["blaster_dc17", "blaster_dc17_2"],
}

## Full cinema round-robin variant pools across combat, Force, footsteps, sabers & droids (v1.19.0).
const SFX_VARIANTS := {
	"blaster_dc15s": ["blaster_dc15s", "blaster_dc15s_2", "blaster_dc15s_3"],
	"blaster_dc17": ["blaster_dc17", "blaster_dc17_2"],
	"footstep_trooper": ["footstep_trooper", "footstep_trooper_2", "footstep_trooper_3"],
	"footstep_jedi": ["footstep_jedi", "footstep_jedi_2", "footstep_jedi_3"],
	"footstep_metal": ["footstep_metal_1", "footstep_metal_2"],
	"footstep_carpet": ["footstep_carpet_1", "footstep_carpet_2"],
	"prop_shatter": ["prop_shatter_1", "prop_shatter_2"],
	"force_push_release": ["force_push_release", "force_push_release_2"],
	"melee_bash": ["melee_bash", "melee_bash_2"],
	"armor_impact": ["armor_impact_1", "armor_impact_2", "armor_impact_3"],
	"clone_pain": ["clone_pain_1", "clone_pain_2", "clone_pain_3"],
	"clone_death": ["clone_death_1", "clone_death_2"],
	"saber_ignite": ["saber_ignite", "saber_ignite_2"],
	"saber_retract": ["saber_retract", "saber_retract_2"],
	"saber_swing_light": ["saber_swing_light", "saber_swing_light_2"],
	"saber_swing_heavy": ["saber_swing_heavy", "saber_swing_heavy_2"],
	"saber_clash": ["saber_clash_1", "saber_clash_2", "saber_clash_3", "saber_clash_4"],
	"thermal_explode": ["thermal_detonator_explode"],
	"droid_astromech": ["droid_r2_chirp", "droid_r5_chirp"],
	"droid_gonk": ["droid_gonk"],
	"droid_mouse": ["droid_mouse_chirp"],
	"droid_jn66": ["droid_jn66_scan"],
	"blaster_whiz_near": ["blaster_whiz_near_1", "blaster_whiz_near_2"],
	"bolt_impact_stone": ["bolt_impact_stone_1", "bolt_impact_stone_2"],
}

## Seamless loop stems configured with AudioStreamWAV.LOOP_FORWARD immediately on load.
const LOOPING_SFX_NAMES := [
	"force_crush_build_loop",
	"saber_whoosh_loop",
	"force_grab_loop",
	"saber_scrape_loop",
	"saber_throw_loop",
]

const MUSIC_TRACKS := {
	"beethoven_7_allegretto": "res://assets/audio/beethoven_7_allegretto.mp3",
	"temple_ambient_theme": "res://assets/audio/temple_ambient_theme.wav",
}

const ACOUSTIC_BUS_NAMES := [
	"Music",
	"SFX_Direct",
	"SFX_Force_Sub",
	"SFX_Combat_Priority",
	"SFX_Cathedral_Hall",
	"SFX_Cloister",
	"SFX_Exterior",
	"SFX_Distant_Echo",
]

## Buses fed exclusively by Area3D reverb sends (pure wet).
const REVERB_BUS_NAMES := ["SFX_Cathedral_Hall", "SFX_Cloister", "SFX_Exterior"]
## Buses scaled by the user's SFX volume slider.
const SFX_VOLUME_BUSES := [
	"SFX_Direct",
	"SFX_Force_Sub",
	"SFX_Combat_Priority",
	"SFX_Cathedral_Hall",
	"SFX_Cloister",
	"SFX_Exterior",
	"SFX_Distant_Echo",
]
## Per-bus trim offsets (dB) so room reverb sends stay subtle and never drown firefights in Grand Hall echo.
const SFX_BUS_TRIM_DB := {
	"SFX_Cathedral_Hall": -11.5,
	"SFX_Cloister": -10.0,
	"SFX_Exterior": -12.0,
	"SFX_Distant_Echo": -9.0,
}

const ECHOING_COMBAT_SFX := [
	"blaster_dc15s",
	"blaster_dc17",
	"blaster_deflect",
	"blaster_deflect_perfect",
	"force_push_release",
	"force_pull",
	"saber_hit",
	"saber_clash_1",
	"saber_clash_2",
	"saber_clash_3",
	"saber_clash_4",
	"melee_bash",
	"laat_flyby",
	"laat_laser_cannon",
	"thermal_detonator_explode",
	"force_slam_boom",
	"force_whip_throw",
	"force_wall_splat",
	"saber_parry_golden",
	"saber_guard_break",
	"saber_ground_stab",
	"armor_plate_break",
	"prop_shatter",
	"scan_dart_ping",
	"dojo_remote_shot",
	"dojo_wave_gong",
]

const STINGER_SFX := ["victory_jedi", "victory_trooper"]

## Dedicated physics layer used by Area3D acoustic reverb zones (bit 10, value 512).
const REVERB_AREA_LAYER := 1 << 9

const DIRECT_POOL_SIZE := 48
const ECHO_POOL_SIZE := 16
const SPEED_OF_SOUND := 343.0
const ECHO_COOLDOWN_MSEC := 450
const ECHO_UNIT_SIZE := 10.5
const ECHO_MIN_DIST_OPEN := 46.0
const ECHO_MIN_DIST_OCCLUDED := 32.0
const BLASTER_ECHO_EXTRA_ATTEN_DB := 8.0
const ECHO_MAX_DISTANCE := 170.0
const DIRECT_MAX_DISTANCE := 140.0
const LOCAL_MAX_DISTANCE := 52.0
const FOOTSTEP_GLOBAL_ATTEN_DB := -10.5
const FOOTSTEP_MAX_DISTANCE := 22.0
const FOOTSTEP_UNIT_SIZE := 2.6
const MASTER_CEILING_DB := -0.8
const MUSIC_CROSSFADE_SEC := 1.5
const MUSIC_SILENT_DB := -60.0
const STINGER_DUCK_DB := -10.0

const PRIORITY_FOOTSTEP := 0
const PRIORITY_AMBIENT := 1
const PRIORITY_WEAPON := 2
const PRIORITY_SABER := 3
const PRIORITY_FORCE := 4

## Per-sound simultaneous voice caps (0 / missing = uncapped).
const SOUND_CAPS := {
	"footstep_trooper": 6,
	"footstep_jedi": 6,
	"footstep_metal": 6,
	"footstep_carpet": 6,
	"prop_shatter": 4,
	"blaster_dc15s": 12,
	"blaster_dc17": 12,
	"clone_comm_spotted": 2,
	"clone_comm_grenade": 2,
	"clone_comm_overheat": 2,
	"clone_comm_kill": 2,
	"clone_comm_flank": 2,
	"clone_comm_down": 2,
	"clone_comm_breach": 2,
	"clone_comm_retreat": 2,
	"armor_impact": 6,
	"clone_pain": 3,
	"clone_death": 3,
	"thermal_detonator_beep": 3,
	"thermal_detonator_bounce": 4,
	"blaster_whiz_near_1": 3,
	"blaster_whiz_near_2": 3,
	"blaster_whiz_near": 3,
	"bolt_impact_stone_1": 4,
	"bolt_impact_stone_2": 4,
	"bolt_impact_stone": 4,
	"armor_plate_break": 4,
	"cover_snap_armor": 4,
}

var _streams: Dictionary = {}
var _oneshot_streams: Dictionary = {}
var _priority_map: Dictionary = {}
var _blaster_rr_idx: Dictionary = {}
var _pool_3d: Array[AudioStreamPlayer3D] = []
var _voice_name: PackedStringArray = PackedStringArray()
var _voice_prio: PackedInt32Array = PackedInt32Array()
var _pool_idx: int = 0
var _pool_echo: Array[AudioStreamPlayer3D] = []
var _echo_idx: int = 0
var _last_echo_msec: int = 0
var _player_2d: AudioStreamPlayer
var _player_2d_priority: AudioStreamPlayer
var _player_2d_force: AudioStreamPlayer
var _stinger_player: AudioStreamPlayer
var _music_players: Array[AudioStreamPlayer] = []
var _music_active: int = 0
var _music_target_db: float = -12.0
var _music_tween: Tween
var _adaptive_players: Array[AudioStreamPlayer] = []
var _adaptive_active: bool = false
var _adaptive_base_db: float = -13.5
var _adaptive_intensity: float = 0.0
var _adaptive_layer_dbs: PackedFloat32Array = PackedFloat32Array([MUSIC_SILENT_DB, MUSIC_SILENT_DB, MUSIC_SILENT_DB])
var _duck_tween: Tween
var _duck_db: float = 0.0
var _focus_duck_timer: float = 0.0
var _focus_duck_duration: float = 0.0
var _focus_duck_target_db: float = 0.0
var _focus_duck_cur_db: float = 0.0
var _focus_duck_target_lpf: float = 20000.0
var _focus_lpf_effect: AudioEffectLowPassFilter = null
var _focus_lpf_idx: int = -1
var _occlusion_query: PhysicsRayQueryParameters3D

var master_volume_linear: float = 1.0
var music_volume_linear: float = 1.0
var sfx_volume_linear: float = 1.0


func _ready() -> void:
	_setup_acoustic_buses()
	for sfx in SFX_NAMES:
		var path := "res://assets/audio/%s.wav" % sfx
		if ResourceLoader.exists(path):
			var loaded_stream: AudioStream = load(path) as AudioStream
			if LOOPING_SFX_NAMES.has(sfx) and loaded_stream is AudioStreamWAV:
				var unlooped_copy: AudioStreamWAV = _make_unlooped_wav_copy(loaded_stream as AudioStreamWAV)
				loaded_stream = _make_looped_wav_copy(loaded_stream as AudioStreamWAV)
				if loaded_stream != null and unlooped_copy != null:
					_oneshot_streams[loaded_stream.get_instance_id()] = unlooped_copy
			_streams[sfx] = loaded_stream
		_priority_map[sfx] = _compute_priority(str(sfx))
	for track_name in MUSIC_TRACKS.keys():
		var mpath: String = MUSIC_TRACKS[track_name]
		if ResourceLoader.exists(mpath):
			var mstream := load(mpath) as AudioStream
			if mstream is AudioStreamMP3:
				(mstream as AudioStreamMP3).loop = true
			if mstream != null:
				_streams[track_name] = mstream
	_occlusion_query = PhysicsRayQueryParameters3D.new()
	_occlusion_query.collision_mask = 1
	_occlusion_query.collide_with_areas = false
	_voice_name.resize(DIRECT_POOL_SIZE)
	_voice_prio.resize(DIRECT_POOL_SIZE)
	for i in DIRECT_POOL_SIZE:
		var p := AudioStreamPlayer3D.new()
		p.name = "Pool3D_%d" % i
		p.max_distance = DIRECT_MAX_DISTANCE
		p.unit_size = 11.5
		p.attenuation_filter_cutoff_hz = 5200.0
		p.attenuation_filter_db = -14.0
		p.area_mask = REVERB_AREA_LAYER
		p.bus = "SFX_Direct"
		add_child(p)
		_pool_3d.append(p)
		_voice_name[i] = ""
		_voice_prio[i] = 0
	for i in ECHO_POOL_SIZE:
		var ep := AudioStreamPlayer3D.new()
		ep.name = "Echo3D_%d" % i
		ep.max_distance = ECHO_MAX_DISTANCE
		ep.unit_size = ECHO_UNIT_SIZE
		ep.attenuation_filter_cutoff_hz = 1050.0
		ep.attenuation_filter_db = -18.0
		ep.area_mask = 0
		ep.bus = "SFX_Distant_Echo"
		add_child(ep)
		_pool_echo.append(ep)
	_player_2d = AudioStreamPlayer.new()
	_player_2d.name = "UIPlayer2D"
	_player_2d.bus = "SFX_Direct"
	_player_2d.max_polyphony = 8
	_player_2d.process_mode = Node.PROCESS_MODE_ALWAYS
	add_child(_player_2d)
	_player_2d_priority = AudioStreamPlayer.new()
	_player_2d_priority.name = "CombatPriorityPlayer2D"
	_player_2d_priority.bus = "SFX_Combat_Priority"
	_player_2d_priority.max_polyphony = 6
	_player_2d_priority.process_mode = Node.PROCESS_MODE_ALWAYS
	add_child(_player_2d_priority)
	_player_2d_force = AudioStreamPlayer.new()
	_player_2d_force.name = "ForceSubPlayer2D"
	_player_2d_force.bus = "SFX_Force_Sub"
	_player_2d_force.max_polyphony = 4
	_player_2d_force.process_mode = Node.PROCESS_MODE_ALWAYS
	add_child(_player_2d_force)
	_stinger_player = AudioStreamPlayer.new()
	_stinger_player.name = "StingerPlayer"
	_stinger_player.bus = "SFX_Direct"
	_stinger_player.process_mode = Node.PROCESS_MODE_ALWAYS
	add_child(_stinger_player)
	for i in 2:
		var mp := AudioStreamPlayer.new()
		mp.name = "MusicPlayer_%d" % i
		mp.bus = "Music"
		mp.process_mode = Node.PROCESS_MODE_ALWAYS
		mp.volume_db = MUSIC_SILENT_DB
		var idx := i
		mp.finished.connect(func():
			_on_music_finished(idx)
		)
		add_child(mp)
		_music_players.append(mp)
	_init_adaptive_score_players()
	_init_volume_from_config()


func _init_adaptive_score_players() -> void:
	_adaptive_players.clear()
	for i in ADAPTIVE_SCORE_LAYERS.size():
		var layer_name := str(ADAPTIVE_SCORE_LAYERS[i])
		var ap := AudioStreamPlayer.new()
		ap.name = "AdaptiveScore_%d" % i
		ap.bus = "Music"
		ap.process_mode = Node.PROCESS_MODE_ALWAYS
		ap.volume_db = MUSIC_SILENT_DB
		var wav := _streams.get(layer_name, null) as AudioStreamWAV
		if wav != null:
			var looped := wav.duplicate() as AudioStreamWAV
			var bps := 2 if looped.format == AudioStreamWAV.FORMAT_16_BITS else 1
			var ch := 2 if looped.stereo else 1
			var frames := looped.data.size() / maxi(1, bps * ch)
			if frames > 0:
				looped.loop_mode = AudioStreamWAV.LOOP_FORWARD
				looped.loop_begin = 0
				looped.loop_end = frames
			ap.stream = looped
		add_child(ap)
		_adaptive_players.append(ap)


func _make_looped_wav_copy(wav: AudioStreamWAV) -> AudioStreamWAV:
	if wav == null:
		return null
	var looped := wav.duplicate() as AudioStreamWAV
	if looped == null:
		return wav
	var bytes_per_sample := 2 if looped.format == AudioStreamWAV.FORMAT_16_BITS else 1
	var channels := 2 if looped.stereo else 1
	var frames := looped.data.size() / maxi(1, bytes_per_sample * channels)
	if frames > 0:
		looped.loop_mode = AudioStreamWAV.LOOP_FORWARD
		looped.loop_begin = 0
		looped.loop_end = frames
	return looped


func _make_unlooped_wav_copy(wav: AudioStreamWAV) -> AudioStreamWAV:
	if wav == null:
		return null
	var unlooped: AudioStreamWAV = wav.duplicate() as AudioStreamWAV
	if unlooped == null:
		return wav
	unlooped.loop_mode = AudioStreamWAV.LOOP_DISABLED
	unlooped.loop_begin = 0
	unlooped.loop_end = 0
	return unlooped


func _resolve_oneshot_stream(stream: AudioStream) -> AudioStream:
	if stream == null:
		return null
	if stream is AudioStreamWAV:
		var wav: AudioStreamWAV = stream as AudioStreamWAV
		if wav.loop_mode != AudioStreamWAV.LOOP_DISABLED:
			var sid: int = wav.get_instance_id()
			var cached: Variant = _oneshot_streams.get(sid, null)
			if cached is AudioStreamWAV and (cached as AudioStreamWAV).loop_mode == AudioStreamWAV.LOOP_DISABLED:
				return cached as AudioStreamWAV
			var unlooped: AudioStreamWAV = _make_unlooped_wav_copy(wav)
			_oneshot_streams[sid] = unlooped
			return unlooped
	return stream


func _compute_priority(sfx_name: String) -> int:
	if sfx_name.begins_with("footstep"):
		return PRIORITY_FOOTSTEP
	if sfx_name.begins_with("clone_comm_") or sfx_name in ["fire_crackle", "night_wind", "flashlight_click", "weapon_swap", "blaster_cool_fail", "cable_spark", "vault_climb", "saber_hum", "droid_r2_chirp", "droid_r5_chirp", "droid_astromech", "cover_snap_armor"]:
		return PRIORITY_AMBIENT
	if sfx_name == "thermal_detonator_explode" or sfx_name == "dojo_wave_gong" or sfx_name.begins_with("force") or sfx_name.begins_with("victory"):
		return PRIORITY_FORCE
	if sfx_name in ["saber_parry_golden", "saber_guard_break", "saber_unblockable_warn", "saber_ground_stab", "saber_whoosh_loop", "dodge_roll", "armor_plate_break", "dojo_remote_charge", "dojo_star_chime"]:
		return PRIORITY_SABER
	if sfx_name.begins_with("hitmarker_") or sfx_name == "kill_confirm" or sfx_name.begins_with("thermal_detonator_") or sfx_name == "scan_dart_ping" or sfx_name.begins_with("clone_pain") or sfx_name.begins_with("clone_death") or sfx_name.begins_with("blaster_whiz") or sfx_name.begins_with("bolt_impact") or sfx_name == "grenade_pin_pull" or sfx_name in ["blaster_dc15s", "blaster_dc15s_2", "blaster_dc15s_3", "blaster_dc17", "blaster_dc17_2", "blaster_overheat", "blaster_cool_success", "blaster_super_cool", "melee_bash", "melee_bash_2", "laat_laser_cannon", "dojo_remote_shot"]:
		return PRIORITY_WEAPON
	if sfx_name.begins_with("saber") or sfx_name.begins_with("blaster_deflect") or sfx_name.begins_with("laat_") or sfx_name.begins_with("armor_impact"):
		return PRIORITY_SABER
	return PRIORITY_WEAPON


func _resolve_bus_for_sfx(sfx_name: String) -> String:
	if sfx_name.begins_with("force_"):
		return "SFX_Force_Sub"
	if sfx_name in [
		"saber_parry_golden", "saber_guard_break", "saber_unblockable_warn",
		"armor_plate_break", "hitmarker_body", "hitmarker_headshot", "kill_confirm",
		"dojo_remote_charge", "dojo_wave_gong", "dojo_star_chime",
	]:
		return "SFX_Combat_Priority"
	return "SFX_Direct"


func get_sound_priority(sfx_name: String) -> int:
	return int(_priority_map.get(sfx_name, _compute_priority(sfx_name)))


func _ensure_bus(bus_name: String, send_to: String = "Master") -> int:
	var idx := AudioServer.get_bus_index(bus_name)
	if idx < 0:
		AudioServer.add_bus()
		idx = AudioServer.bus_count - 1
		AudioServer.set_bus_name(idx, bus_name)
	AudioServer.set_bus_send(idx, send_to)
	return idx


func _setup_master_limiter() -> void:
	var master_idx := AudioServer.get_bus_index("Master")
	if master_idx < 0:
		return
	var has_hard := false
	for i in range(AudioServer.get_bus_effect_count(master_idx) - 1, -1, -1):
		var fx := AudioServer.get_bus_effect(master_idx, i)
		if fx == null:
			continue
		# Remove the deprecated soft limiter (compare by class name: no deprecated type reference).
		if fx.get_class() == "AudioEffectLimiter":
			AudioServer.remove_bus_effect(master_idx, i)
			continue
		var hl := fx as AudioEffectHardLimiter
		if hl != null:
			hl.ceiling_db = MASTER_CEILING_DB
			has_hard = true
	if not has_hard:
		var lim := AudioEffectHardLimiter.new()
		lim.ceiling_db = MASTER_CEILING_DB
		lim.pre_gain_db = 0.0
		lim.release = 0.12
		AudioServer.add_bus_effect(master_idx, lim)


func _setup_acoustic_buses() -> void:
	# Transparent master brickwall so 28 echoing blasters + Force pushes never clip.
	_setup_master_limiter()

	# Clean un-reverbed music bus for Beethoven 7 Allegretto with gentle orchestral leveling
	# so quiet string openings stay audible while fortissimo crescendos never drown out combat SFX.
	var music_idx := _ensure_bus("Music", "Master")
	if not _bus_has_compressor(music_idx):
		var mcomp := AudioEffectCompressor.new()
		mcomp.threshold = -24.0
		mcomp.ratio = 2.4
		mcomp.attack_us = 25000.0
		mcomp.release_ms = 260.0
		mcomp.gain = 3.5
		mcomp.mix = 1.0
		AudioServer.add_bus_effect(music_idx, mcomp)

	# Dry bus for direct 3D voices + UI, glued by a transparent mastering compressor so
	# rapid 28-trooper blaster volleys, saber clashes, and explosions stay evenly balanced.
	var sfx_direct_idx := _ensure_bus("SFX_Direct", "Master")
	if not _bus_has_compressor(sfx_direct_idx):
		var scomp := AudioEffectCompressor.new()
		scomp.threshold = -11.0
		scomp.ratio = 2.6
		scomp.attack_us = 8000.0
		scomp.release_ms = 95.0
		scomp.gain = 0.0
		scomp.mix = 1.0
		AudioServer.add_bus_effect(sfx_direct_idx, scomp)
	_focus_lpf_effect = null
	_focus_lpf_idx = -1
	for fi in AudioServer.get_bus_effect_count(sfx_direct_idx):
		var fx_lpf := AudioServer.get_bus_effect(sfx_direct_idx, fi) as AudioEffectLowPassFilter
		if fx_lpf != null:
			_focus_lpf_effect = fx_lpf
			_focus_lpf_idx = fi
			break
	if _focus_lpf_effect == null:
		_focus_lpf_effect = AudioEffectLowPassFilter.new()
		_focus_lpf_effect.cutoff_hz = 20000.0
		_focus_lpf_effect.resonance = 0.5
		AudioServer.add_bus_effect(sfx_direct_idx, _focus_lpf_effect)
		_focus_lpf_idx = AudioServer.get_bus_effect_count(sfx_direct_idx) - 1
	AudioServer.set_bus_effect_enabled(sfx_direct_idx, _focus_lpf_idx, false)

	# Dedicated sub-bass headroom bus for deep 28-340 Hz Force powers so blaster volleys NEVER pump Force bass.
	var force_sub_idx := _ensure_bus("SFX_Force_Sub", "Master")
	if not _bus_has_compressor(force_sub_idx):
		var fcomp := AudioEffectCompressor.new()
		fcomp.threshold = -8.0
		fcomp.ratio = 1.6
		fcomp.attack_us = 20000.0
		fcomp.release_ms = 180.0
		fcomp.gain = 0.0
		fcomp.mix = 1.0
		AudioServer.add_bus_effect(force_sub_idx, fcomp)

	# Unpumped priority bus for Golden Parry, Guard-Break, Unblockable Warning, Armor Break & Hitmarkers.
	var prio_idx := _ensure_bus("SFX_Combat_Priority", "Master")
	if not _bus_has_compressor(prio_idx):
		var pcomp := AudioEffectCompressor.new()
		pcomp.threshold = -4.0
		pcomp.ratio = 1.4
		pcomp.attack_us = 12000.0
		pcomp.release_ms = 120.0
		pcomp.gain = 0.0
		pcomp.mix = 1.0
		AudioServer.add_bus_effect(prio_idx, pcomp)

	# Grand Hall / Archives / High Council subtle marble room acoustics (pure wet send bus, tightly damped).
	var hall_idx := _ensure_bus("SFX_Cathedral_Hall", "Master")
	if AudioServer.get_bus_effect_count(hall_idx) == 0:
		var rev := AudioEffectReverb.new()
		rev.room_size = 0.22
		rev.damping = 0.90
		rev.spread = 0.55
		rev.predelay_msec = 12.0
		rev.predelay_feedback = 0.0
		rev.hipass = 0.34
		AudioServer.add_bus_effect(hall_idx, rev)
		var del := AudioEffectDelay.new()
		del.tap1_active = false
		del.tap1_delay_ms = 95.0
		del.tap1_level_db = -60.0
		del.tap1_pan = -0.25
		del.tap2_active = false
		del.feedback_active = false
		AudioServer.add_bus_effect(hall_idx, del)

	# Map Room & Dark Cloisters tight stone chamber.
	var cloister_idx := _ensure_bus("SFX_Cloister", "Master")
	if AudioServer.get_bus_effect_count(cloister_idx) == 0:
		var crev := AudioEffectReverb.new()
		crev.room_size = 0.20
		crev.damping = 0.88
		crev.spread = 0.55
		crev.predelay_msec = 10.0
		crev.predelay_feedback = 0.0
		crev.hipass = 0.30
		AudioServer.add_bus_effect(cloister_idx, crev)

	# Exterior Terrace & Coruscant skyline canyon subtle air decay.
	var ext_idx := _ensure_bus("SFX_Exterior", "Master")
	if AudioServer.get_bus_effect_count(ext_idx) == 0:
		var erev := AudioEffectReverb.new()
		erev.room_size = 0.20
		erev.damping = 0.88
		erev.spread = 0.60
		erev.predelay_msec = 24.0
		erev.predelay_feedback = 0.0
		erev.hipass = 0.30
		AudioServer.add_bus_effect(ext_idx, erev)
		var edel := AudioEffectDelay.new()
		edel.tap1_active = false
		edel.tap1_delay_ms = 160.0
		edel.tap1_level_db = -60.0
		edel.tap1_pan = 0.20
		edel.tap2_active = false
		edel.feedback_active = false
		AudioServer.add_bus_effect(ext_idx, edel)

	# Enforce pure-wet reverb on every room send bus (also fixes buses from older layouts).
	for bus_name in REVERB_BUS_NAMES:
		var bi := AudioServer.get_bus_index(bus_name)
		if bi < 0:
			continue
		for e in AudioServer.get_bus_effect_count(bi):
			var rv := AudioServer.get_bus_effect(bi, e) as AudioEffectReverb
			if rv != null:
				rv.dry = 0.0
				rv.wet = 1.0

	# Soft distant atmospheric wash (zero dry slap-back, heavy air absorption, no feedback loop).
	var dist_idx := _ensure_bus("SFX_Distant_Echo", "Master")
	if AudioServer.get_bus_effect_count(dist_idx) == 0:
		var lpf := AudioEffectLowPassFilter.new()
		lpf.cutoff_hz = 680.0
		lpf.resonance = 0.12
		AudioServer.add_bus_effect(dist_idx, lpf)
		var drev := AudioEffectReverb.new()
		drev.room_size = 0.26
		drev.damping = 0.92
		drev.spread = 0.70
		drev.wet = 0.16
		drev.dry = 0.0
		drev.predelay_msec = 18.0
		drev.predelay_feedback = 0.0
		AudioServer.add_bus_effect(dist_idx, drev)
		var ddel := AudioEffectDelay.new()
		ddel.tap1_active = false
		ddel.tap1_delay_ms = 120.0
		ddel.tap1_level_db = -54.0
		ddel.tap1_pan = -0.30
		ddel.tap2_active = false
		ddel.feedback_active = false
		AudioServer.add_bus_effect(dist_idx, ddel)


## Room reverb bus that covers `pos` (used by Area3D acoustic zones / tests).
func get_acoustic_bus_for_position(pos: Vector3) -> String:
	if pos.y < -1.5:
		return "SFX_Cloister"
	if pos.z >= 28.0:
		return "SFX_Exterior"
	if pos.x <= -14.0:
		return "SFX_Cloister"
	return "SFX_Cathedral_Hall"


func get_reverb_area_layer() -> int:
	return REVERB_AREA_LAYER


func compute_echo_delay_sec(distance_m: float) -> float:
	return clampf(distance_m / SPEED_OF_SOUND, 0.045, 0.22)


func get_acoustic_bus_names() -> PackedStringArray:
	return PackedStringArray(ACOUSTIC_BUS_NAMES)


func get_direct_pool_size() -> int:
	return _pool_3d.size()


func get_echo_pool_size() -> int:
	return _pool_echo.size()


func _bus_has_compressor(bus_idx: int) -> bool:
	if bus_idx < 0:
		return false
	for i in AudioServer.get_bus_effect_count(bus_idx):
		if AudioServer.get_bus_effect(bus_idx, i) is AudioEffectCompressor:
			return true
	return false


func has_sfx_bus_compressor() -> bool:
	return _bus_has_compressor(AudioServer.get_bus_index("SFX_Direct"))


func has_music_bus_compressor() -> bool:
	return _bus_has_compressor(AudioServer.get_bus_index("Music"))


# ==============================================================================
# VOLUME SETTINGS
# ==============================================================================

func _init_volume_from_config() -> void:
	var m := 1.0
	var mu := 1.0
	var s := 1.0
	var cfg: Node = get_node_or_null("/root/GameConfig")
	if cfg != null:
		if "master_volume" in cfg:
			m = float(cfg.get("master_volume"))
		if "music_volume" in cfg:
			mu = float(cfg.get("music_volume"))
		if "sfx_volume" in cfg:
			s = float(cfg.get("sfx_volume"))
	apply_volume_settings(m, mu, s)


## Applies linear 0..1 user volumes to Master / Music / all SFX buses.
func apply_volume_settings(master: float, music: float, sfx: float) -> void:
	master_volume_linear = clampf(master, 0.0, 1.0)
	music_volume_linear = clampf(music, 0.0, 1.0)
	sfx_volume_linear = clampf(sfx, 0.0, 1.0)
	_set_bus_linear("Master", master_volume_linear, 0.0)
	_apply_music_bus_volume()
	for bus_name in SFX_VOLUME_BUSES:
		_set_bus_linear(bus_name, sfx_volume_linear, float(SFX_BUS_TRIM_DB.get(bus_name, 0.0)))


func _apply_music_bus_volume() -> void:
	_set_bus_linear("Music", music_volume_linear, _duck_db + _focus_duck_cur_db * 0.65)


func _process(delta: float) -> void:
	if _focus_duck_timer <= 0.0 and absf(_focus_duck_cur_db) < 0.05:
		return
	var dt: float = clampf(delta, 0.0, 0.05)
	if _focus_duck_timer > 0.0:
		_focus_duck_timer = maxf(0.0, _focus_duck_timer - dt)
		_focus_duck_cur_db = lerpf(_focus_duck_cur_db, _focus_duck_target_db, 1.0 - exp(-22.0 * dt))
	else:
		_focus_duck_cur_db = move_toward(_focus_duck_cur_db, 0.0, 18.0 * dt)
	var direct_idx: int = AudioServer.get_bus_index("SFX_Direct")
	if direct_idx >= 0:
		_set_bus_linear("SFX_Direct", sfx_volume_linear, _focus_duck_cur_db)
		if _focus_lpf_effect != null and _focus_lpf_idx >= 0:
			var k: float = clampf(absf(_focus_duck_cur_db) / maxf(absf(_focus_duck_target_db), 0.5), 0.0, 1.0)
			var active_lpf: bool = k > 0.02
			AudioServer.set_bus_effect_enabled(direct_idx, _focus_lpf_idx, active_lpf)
			if active_lpf:
				_focus_lpf_effect.cutoff_hz = lerpf(20000.0, _focus_duck_target_lpf, k)
	_apply_music_bus_volume()


## Momentarily ducks SFX_Direct + Music with a warm low-pass filter while keeping SFX_Force_Sub and
## SFX_Combat_Priority crystal clear (Precision Evade, Golden Parry, Guard Break, Force Crush).
func trigger_combat_focus_duck(duration_sec: float = 0.28, duck_db: float = -5.5, lpf_hz: float = 1200.0) -> void:
	if DisplayServer.get_name() == "headless":
		return
	_focus_duck_duration = maxf(duration_sec, 0.08)
	_focus_duck_timer = maxf(_focus_duck_timer, _focus_duck_duration)
	_focus_duck_target_db = clampf(duck_db, -14.0, 0.0)
	_focus_duck_target_lpf = clampf(lpf_hz, 420.0, 18000.0)


func _set_bus_linear(bus_name: String, linear: float, extra_db: float) -> void:
	var idx := AudioServer.get_bus_index(bus_name)
	if idx < 0:
		return
	if linear <= 0.001:
		AudioServer.set_bus_mute(idx, true)
		return
	AudioServer.set_bus_mute(idx, false)
	AudioServer.set_bus_volume_db(idx, linear_to_db(linear) + extra_db)


func _set_duck_db(v: float) -> void:
	_duck_db = v
	_apply_music_bus_volume()


# ==============================================================================
# MUSIC (1.5 s two-player crossfade)
# ==============================================================================

func play_music(track_name: String = "beethoven_7_allegretto", volume_db: float = -9.5) -> void:
	if _adaptive_active:
		stop_adaptive_score(0.4)
	if DisplayServer.get_name() == "headless" or _music_players.is_empty():
		return
	var stream: AudioStream = _streams.get(track_name, null)
	if stream == null and track_name != "temple_ambient_theme":
		stream = _streams.get("temple_ambient_theme", null)
	if stream == null:
		return
	_music_target_db = volume_db
	var cur := _music_players[_music_active]
	if cur.stream == stream and cur.playing:
		_kill_music_tween()
		_music_tween = _make_unpausable_tween()
		_music_tween.tween_property(cur, "volume_db", volume_db, 0.35)
		return
	var nxt_idx := 1 - _music_active
	var nxt := _music_players[nxt_idx]
	nxt.stream = stream
	nxt.volume_db = MUSIC_SILENT_DB if cur.playing else volume_db
	nxt.play()
	var old := cur
	_music_active = nxt_idx
	_kill_music_tween()
	if not old.playing:
		return
	_music_tween = _make_unpausable_tween()
	_music_tween.set_parallel(true)
	_music_tween.tween_property(nxt, "volume_db", volume_db, MUSIC_CROSSFADE_SEC).set_trans(Tween.TRANS_SINE).set_ease(Tween.EASE_OUT)
	_music_tween.tween_property(old, "volume_db", MUSIC_SILENT_DB, MUSIC_CROSSFADE_SEC).set_trans(Tween.TRANS_SINE).set_ease(Tween.EASE_IN)
	_music_tween.chain().tween_callback(old.stop)


func stop_music(fade_sec: float = 0.0) -> void:
	if _adaptive_active:
		stop_adaptive_score(fade_sec)
	_kill_music_tween()
	if fade_sec <= 0.0 or not is_inside_tree():
		for mp in _music_players:
			if is_instance_valid(mp):
				mp.stop()
		return
	_music_tween = _make_unpausable_tween()
	_music_tween.set_parallel(true)
	for mp in _music_players:
		if is_instance_valid(mp) and mp.playing:
			_music_tween.tween_property(mp, "volume_db", MUSIC_SILENT_DB, fade_sec)
	_music_tween.chain().tween_callback(func():
		for mp2 in _music_players:
			if is_instance_valid(mp2):
				mp2.stop()
	)


func _on_music_finished(idx: int) -> void:
	if idx != _music_active or idx >= _music_players.size():
		return
	var mp := _music_players[idx]
	if is_instance_valid(mp) and mp.stream != null and DisplayServer.get_name() != "headless":
		mp.play()


func _kill_music_tween() -> void:
	if _music_tween != null and _music_tween.is_valid():
		_music_tween.kill()
	_music_tween = null


func _make_unpausable_tween() -> Tween:
	var tw := create_tween()
	tw.set_pause_mode(Tween.TWEEN_PAUSE_PROCESS)
	return tw


# ==============================================================================
# ADAPTIVE 3-LAYER ORCHESTRAL SCORE (v1.26.0)
# ==============================================================================

## Starts all 3 phase-locked 108 BPM D-minor orchestral stems (stealth / combat / climax)
## simultaneously so live intensity crossfades happen seamlessly on the beat.
func start_adaptive_score(base_volume_db: float = -13.5, initial_intensity: float = 0.0) -> void:
	_kill_music_tween()
	for mp in _music_players:
		if is_instance_valid(mp) and mp.playing:
			mp.stop()
	_adaptive_base_db = base_volume_db
	_adaptive_intensity = clampf(initial_intensity, 0.0, 2.0)
	_adaptive_active = true
	var targets := _compute_adaptive_layer_targets(_adaptive_intensity)
	for i in range(mini(3, _adaptive_players.size())):
		_adaptive_layer_dbs[i] = targets[i]
		var ap := _adaptive_players[i]
		if not is_instance_valid(ap):
			continue
		ap.volume_db = targets[i]
		if DisplayServer.get_name() != "headless" and ap.stream != null:
			if not ap.playing:
				ap.play(0.0)


## Smoothly crossfades the 3 orchestral layers according to live combat intensity in [0.0 .. 2.0]:
## 0.0 = Quiet Hunt (stealth), 1.0 = Firefight (combat), 2.0 = High Council Siege / Last Stand (climax).
func update_adaptive_score(intensity_0_to_2: float, delta: float) -> void:
	if not _adaptive_active:
		return
	var target_i := clampf(intensity_0_to_2, 0.0, 2.0)
	var k := clampf(delta * 1.35, 0.0, 1.0)
	_adaptive_intensity = lerpf(_adaptive_intensity, target_i, k) if delta > 0.0 else target_i
	var targets := _compute_adaptive_layer_targets(_adaptive_intensity)
	var db_k := clampf(delta * 2.4, 0.0, 1.0)
	for i in range(mini(3, _adaptive_players.size())):
		_adaptive_layer_dbs[i] = lerpf(_adaptive_layer_dbs[i], targets[i], db_k) if delta > 0.0 else targets[i]
		var ap := _adaptive_players[i]
		if is_instance_valid(ap):
			ap.volume_db = _adaptive_layer_dbs[i]


func stop_adaptive_score(fade_sec: float = 0.0) -> void:
	_adaptive_active = false
	for i in range(mini(3, _adaptive_players.size())):
		_adaptive_layer_dbs[i] = MUSIC_SILENT_DB
	if fade_sec <= 0.0 or not is_inside_tree() or DisplayServer.get_name() == "headless":
		for ap in _adaptive_players:
			if is_instance_valid(ap):
				ap.stop()
				ap.volume_db = MUSIC_SILENT_DB
		return
	var tw := _make_unpausable_tween()
	tw.set_parallel(true)
	for ap in _adaptive_players:
		if is_instance_valid(ap) and ap.playing:
			tw.tween_property(ap, "volume_db", MUSIC_SILENT_DB, fade_sec)
	tw.chain().tween_callback(func():
		if _adaptive_active:
			return
		for ap2 in _adaptive_players:
			if is_instance_valid(ap2):
				ap2.stop()
	)


func is_adaptive_score_active() -> bool:
	return _adaptive_active


func get_adaptive_score_intensity() -> float:
	return _adaptive_intensity


func get_adaptive_layer_dbs() -> PackedFloat32Array:
	return _adaptive_layer_dbs.duplicate()


func _compute_adaptive_layer_targets(intensity: float) -> PackedFloat32Array:
	var x := clampf(intensity, 0.0, 2.0)
	# Stealth bed dominates quiet moments, tucks gently underneath brass/ostinato in battle.
	var stealth_rel := lerpf(0.0, -5.0, clampf(x, 0.0, 1.0)) + lerpf(0.0, -3.5, clampf(x - 1.0, 0.0, 1.0))
	var combat_gain := clampf(x, 0.0, 1.0)
	var combat_db := MUSIC_SILENT_DB if combat_gain <= 0.02 else (_adaptive_base_db + linear_to_db(combat_gain) - lerpf(0.0, 1.2, clampf(x - 1.0, 0.0, 1.0)))
	var climax_gain := clampf(x - 0.85, 0.0, 1.15) / 1.15
	var climax_db := MUSIC_SILENT_DB if climax_gain <= 0.02 else (_adaptive_base_db + 1.0 + linear_to_db(climax_gain))
	return PackedFloat32Array([
		clampf(_adaptive_base_db + stealth_rel, MUSIC_SILENT_DB, 0.0),
		clampf(combat_db, MUSIC_SILENT_DB, 0.0),
		clampf(climax_db, MUSIC_SILENT_DB, 0.0),
	])


# ==============================================================================
# 3D PLAYBACK
# ==============================================================================

func get_stream(sfx_name: String) -> AudioStream:
	return _streams.get(sfx_name, null)


## Returns a guaranteed one-shot (LOOP_DISABLED) stream for pool playback without mutating `_streams`.
func get_oneshot_stream(sfx_name: String) -> AudioStream:
	return _resolve_oneshot_stream(_resolve_playback_stream(sfx_name))


## Random saber clash variant name ("saber_clash_1".."saber_clash_4").
func pick_saber_clash_sfx() -> String:
	return str(SABER_CLASH_SFX[randi() % SABER_CLASH_SFX.size()])


func _resolve_playback_stream(sfx_name: String) -> AudioStream:
	if SFX_VARIANTS.has(sfx_name):
		var variants: Array = SFX_VARIANTS[sfx_name]
		var rr := int(_blaster_rr_idx.get(sfx_name, 0)) % variants.size()
		_blaster_rr_idx[sfx_name] = (rr + 1) % variants.size()
		var vstream: AudioStream = _streams.get(str(variants[rr]), null)
		if vstream != null:
			return vstream
	return _streams.get(sfx_name, null)


func play_sfx_3d(sfx_name: String, world_pos: Vector3, volume_db: float = 0.0, pitch_var: float = 0.06, pitch_scale: float = 1.0) -> void:
	play_3d(sfx_name, world_pos, volume_db, pitch_var, pitch_scale)


func play_3d(sfx_name: String, world_pos: Vector3, volume_db: float = 0.0, pitch_var: float = 0.06, pitch_scale: float = 1.0) -> void:
	if DisplayServer.get_name() == "headless" or _pool_3d.is_empty():
		return
	var stream: AudioStream = _resolve_oneshot_stream(_resolve_playback_stream(sfx_name))
	if stream == null:
		return
	var is_echoing: bool = ECHOING_COMBAT_SFX.has(sfx_name)
	var is_footstep: bool = sfx_name.begins_with("footstep")
	var max_d := DIRECT_MAX_DISTANCE if is_echoing else (FOOTSTEP_MAX_DISTANCE if is_footstep else LOCAL_MAX_DISTANCE)
	var dist := 0.0
	var occluded := false
	var has_listener := false
	var listener_pos := Vector3.ZERO
	var vp := get_viewport()
	var cam := vp.get_camera_3d() if vp != null else null
	if cam != null and cam.is_inside_tree():
		has_listener = true
		listener_pos = cam.global_position
		dist = listener_pos.distance_to(world_pos)
		# Distance culling: never burn a voice on a sound nobody can hear.
		if dist > max_d:
			return
		if is_echoing and dist > 4.0:
			var world := cam.get_world_3d()
			if world != null and world.direct_space_state != null:
				_occlusion_query.from = listener_pos
				_occlusion_query.to = world_pos
				var hit := world.direct_space_state.intersect_ray(_occlusion_query)
				occluded = not hit.is_empty()

	var prio := get_sound_priority(sfx_name)
	var idx := _acquire_voice(sfx_name, prio, dist, listener_pos, has_listener)
	if idx < 0:
		return
	var p: AudioStreamPlayer3D = _pool_3d[idx]
	var target_bus: String = _resolve_bus_for_sfx(sfx_name)
	p.stop()
	p.global_position = world_pos
	p.stream = stream
	p.bus = target_bus
	var is_blaster: bool = BLASTER_VARIANTS.has(sfx_name) or sfx_name.begins_with("blaster_dc")
	# Keep rapid blaster fire and deep 28-340 Hz Force sub-bass crisp, punchy, and free of Grand Hall echo wash.
	p.area_mask = REVERB_AREA_LAYER if (is_echoing and not is_blaster and target_bus != "SFX_Force_Sub") else 0
	p.max_distance = max_d
	p.unit_size = 11.5 if is_echoing else (FOOTSTEP_UNIT_SIZE if is_footstep else 6.0)
	if occluded:
		p.volume_db = volume_db - 5.5
		p.attenuation_filter_cutoff_hz = 1600.0
	else:
		p.volume_db = volume_db
		p.attenuation_filter_cutoff_hz = 5200.0
	var eff_pitch_var := minf(pitch_var, 0.025) if is_blaster else pitch_var
	p.pitch_scale = maxf(0.05, pitch_scale * (1.0 + randf_range(-eff_pitch_var, eff_pitch_var)))
	_voice_name[idx] = sfx_name
	_voice_prio[idx] = prio
	p.play()

	if is_echoing and not is_blaster and ((occluded and dist > ECHO_MIN_DIST_OCCLUDED) or dist > ECHO_MIN_DIST_OPEN):
		var now_ms := Time.get_ticks_msec()
		if now_ms - _last_echo_msec >= ECHO_COOLDOWN_MSEC:
			_last_echo_msec = now_ms
			var delay_sec := compute_echo_delay_sec(dist)
			var blaster_cut := BLASTER_ECHO_EXTRA_ATTEN_DB if BLASTER_VARIANTS.has(sfx_name) else 0.0
			var echo_vol := volume_db - (19.0 if occluded else 21.0) - blaster_cut - clampf(dist * 0.08, 0.0, 10.0)
			var tree := get_tree()
			if tree != null:
				# process_always = false: echoes pause with the game instead of firing over the menu.
				tree.create_timer(delay_sec, false).timeout.connect(func():
					_spawn_echo_tail(stream, world_pos, echo_vol)
				)


## Detects floor surface acoustic material at a Temple or Venator world position ("water" / "metal" / "carpet" / "stone").
func detect_floor_surface(world_pos: Vector3) -> String:
	if GameConfig != null and str(GameConfig.active_map_id) == "venator_hangar":
		# Venator Command Bridge central ceremonial crimson deck runner vs gunmetal hull plating everywhere else
		if absf(world_pos.x) <= 2.35 and world_pos.z <= -34.0 and world_pos.y >= 4.8:
			return "carpet"
		return "metal"
	# Room of a Thousand Fountains shallow sanctuary basins & NW Reflection Rotunda reflecting pool (v1.30.0 W3).
	if world_pos.y >= -0.45 and world_pos.y <= 1.15:
		var d_rotunda := Vector2(world_pos.x - (-40.0), world_pos.z - (-31.5)).length()
		if d_rotunda <= 5.35:
			return "water"
		var d_f1 := Vector2(world_pos.x - 31.5, world_pos.z - (-26.0)).length()
		var d_f2 := Vector2(world_pos.x - 48.5, world_pos.z - (-26.0)).length()
		if d_f1 <= 4.75 or d_f2 <= 4.75:
			return "water"
	# Starfighter Hangar steel deck grating (East Hangar X>=78, West deck, or Exterior LAAT pad).
	if world_pos.x >= 78.0 and absf(world_pos.z) <= 26.0:
		return "metal"
	if world_pos.x <= -17.0 and world_pos.z >= 10.0 and world_pos.z <= 48.0:
		return "metal"
	if world_pos.z >= 46.0 and absf(world_pos.x) <= 18.0:
		return "metal"
	# Grand Hall central ceremonial crimson carpet runner.
	if absf(world_pos.x) <= 4.35 and world_pos.z >= -34.0 and world_pos.z <= 34.0 and absf(world_pos.y) <= 1.2:
		return "carpet"
	return "stone"


## Plays a surface-aware footstep SFX (sanctuary water splash, metal deck grating, carpet runner, or marble/stone).
func play_surface_footstep(team: String, world_pos: Vector3, surface_kind: String, volume_db: float = -16.0, pitch_var: float = 0.1) -> void:
	var eff_vol := volume_db + FOOTSTEP_GLOBAL_ATTEN_DB
	match surface_kind:
		"water":
			# Crisp wet-marble splash acoustics + visual concentric ripple/splash droplets in sanctuary pools
			play_3d("footstep_carpet", world_pos, eff_vol - 1.5, pitch_var + 0.06, 1.48 if team == "jedi" else 1.32)
			play_3d("footstep_jedi" if team == "jedi" else "footstep_trooper", world_pos, eff_vol - 4.5, pitch_var, 1.18)
			if VfxManager != null and VfxManager.has_method("spawn_water_splash"):
				VfxManager.call("spawn_water_splash", world_pos, 0.85 if team == "jedi" else 1.05)
			var tree := get_tree()
			if tree != null:
				var lvl := tree.get_first_node_in_group("temple_level")
				if lvl != null and lvl.has_method("register_water_ripple_impact"):
					lvl.call("register_water_ripple_impact", world_pos, 0.9 if team == "jedi" else 1.1)
		"metal":
			var adj_db := eff_vol - (2.0 if team == "jedi" else 0.0)
			play_3d("footstep_metal", world_pos, adj_db, pitch_var, 1.06 if team == "jedi" else 0.96)
		"carpet":
			play_3d("footstep_carpet", world_pos, eff_vol - 2.2, pitch_var, 1.04 if team == "jedi" else 0.95)
		_:
			play_3d("footstep_jedi" if team == "jedi" else "footstep_trooper", world_pos, eff_vol, pitch_var)


## Footstep helper routing automatically through surface material detection.
func play_footstep(team: String, world_pos: Vector3, volume_db: float = -16.0, pitch_var: float = 0.1) -> void:
	play_surface_footstep(team, world_pos, detect_floor_surface(world_pos), volume_db, pitch_var)


## Voice allocation: per-sound cap -> first idle -> lowest priority -> farthest.
## Returns -1 when the new sound should be dropped.
func _acquire_voice(sfx_name: String, prio: int, new_dist: float, listener_pos: Vector3, has_listener: bool) -> int:
	var n := _pool_3d.size()
	var cap := int(SOUND_CAPS.get(sfx_name, 0))
	if cap > 0:
		var same := 0
		var far_idx := -1
		var far_d := -1.0
		for i in n:
			var vp3 := _pool_3d[i]
			if not vp3.playing or _voice_name[i] != sfx_name:
				continue
			same += 1
			var d := vp3.global_position.distance_to(listener_pos) if has_listener else 0.0
			if d > far_d:
				far_d = d
				far_idx = i
		if same >= cap:
			if far_idx >= 0 and (not has_listener or far_d >= new_dist):
				return far_idx
			return -1
	for k in n:
		var j := (_pool_idx + k) % n
		if not _pool_3d[j].playing:
			_pool_idx = (j + 1) % n
			return j
	var best := -1
	var best_p := 1 << 30
	var best_d := -1.0
	for i in n:
		var pr := _voice_prio[i]
		var d2 := _pool_3d[i].global_position.distance_to(listener_pos) if has_listener else 0.0
		if pr < best_p or (pr == best_p and d2 > best_d):
			best = i
			best_p = pr
			best_d = d2
	if best < 0 or best_p > prio:
		return -1
	return best


func play_distant_siege_echo(sfx_name: String, world_pos: Vector3, volume_db: float = -21.0) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var stream: AudioStream = _resolve_oneshot_stream(_resolve_playback_stream(sfx_name))
	if stream == null:
		return
	_spawn_echo_tail(stream, world_pos, volume_db)


func _spawn_echo_tail(stream: AudioStream, world_pos: Vector3, volume_db: float) -> void:
	if DisplayServer.get_name() == "headless" or _pool_echo.is_empty():
		return
	var safe_stream: AudioStream = _resolve_oneshot_stream(stream)
	if safe_stream == null:
		return
	var ep: AudioStreamPlayer3D = _pool_echo[_echo_idx]
	_echo_idx = (_echo_idx + 1) % _pool_echo.size()
	ep.global_position = world_pos
	ep.stream = safe_stream
	ep.bus = "SFX_Distant_Echo"
	ep.volume_db = volume_db
	ep.pitch_scale = randf_range(0.93, 0.98)
	ep.play()


## Creates a looping 3D player for a registered SFX (saber hum / scrape, Force grab loop) parented to
## `parent`. Dry on SFX_Direct with reverb-area sends. Returns null in headless mode or if missing.
func create_looping_player_3d(sfx_name: String, parent: Node, volume_db: float = 0.0, unit_size: float = 5.0, max_distance: float = 38.0) -> AudioStreamPlayer3D:
	if DisplayServer.get_name() == "headless" or parent == null:
		return null
	var wav := _streams.get(sfx_name, null) as AudioStreamWAV
	if wav == null:
		return null
	var looped := wav.duplicate() as AudioStreamWAV
	var bytes_per_sample := 2 if looped.format == AudioStreamWAV.FORMAT_16_BITS else 1
	var channels := 2 if looped.stereo else 1
	var frames := looped.data.size() / maxi(1, bytes_per_sample * channels)
	if frames <= 0:
		return null
	looped.loop_mode = AudioStreamWAV.LOOP_FORWARD
	looped.loop_begin = 0
	looped.loop_end = frames
	var p := AudioStreamPlayer3D.new()
	p.name = "Loop_%s" % sfx_name
	p.stream = looped
	p.volume_db = volume_db
	p.unit_size = unit_size
	p.max_distance = max_distance
	p.bus = _resolve_bus_for_sfx(sfx_name)
	p.area_mask = 0
	parent.add_child(p)
	return p


## Creates a sample-accurate looping 2D ambient player routed on SFX_Direct (respects user SFX volume slider).
func create_looping_player_2d(sfx_name: String, parent: Node, volume_db: float = -16.0) -> AudioStreamPlayer:
	if DisplayServer.get_name() == "headless" or parent == null:
		return null
	var wav := _streams.get(sfx_name, null) as AudioStreamWAV
	if wav == null:
		return null
	var looped := wav.duplicate() as AudioStreamWAV
	var bytes_per_sample := 2 if looped.format == AudioStreamWAV.FORMAT_16_BITS else 1
	var channels := 2 if looped.stereo else 1
	var frames := looped.data.size() / maxi(1, bytes_per_sample * channels)
	if frames <= 0:
		return null
	looped.loop_mode = AudioStreamWAV.LOOP_FORWARD
	looped.loop_begin = 0
	looped.loop_end = frames
	var p := AudioStreamPlayer.new()
	p.name = "Ambient_%s" % sfx_name
	p.stream = looped
	p.volume_db = volume_db
	p.bus = _resolve_bus_for_sfx(sfx_name)
	parent.add_child(p)
	return p


# ==============================================================================
# 2D / UI / STINGERS
# ==============================================================================

func play_2d(sfx_name: String, volume_db: float = 0.0, pitch_scale: float = 1.0) -> void:
	if DisplayServer.get_name() == "headless":
		return
	if STINGER_SFX.has(sfx_name):
		play_stinger(sfx_name, volume_db)
		return
	var stream: AudioStream = _resolve_oneshot_stream(_resolve_playback_stream(sfx_name))
	if stream == null:
		return
	var target_bus: String = _resolve_bus_for_sfx(sfx_name)
	var pl: AudioStreamPlayer = _player_2d
	if target_bus == "SFX_Combat_Priority" and _player_2d_priority != null:
		pl = _player_2d_priority
	elif target_bus == "SFX_Force_Sub" and _player_2d_force != null:
		pl = _player_2d_force
	pl.stream = stream
	pl.volume_db = volume_db
	var ui_pitch := pitch_scale
	if sfx_name == "flashlight_click" and absf(pitch_scale - 1.0) < 0.001:
		ui_pitch = randf_range(0.975, 1.025)
	pl.pitch_scale = maxf(0.25, ui_pitch)
	pl.play()


## Plays the crystal-specific Ilum resonance chime & snap-hiss preview in the Lightsaber Forge.
func play_kyber_select(color_id: String, volume_db: float = -7.0) -> void:
	var cid := color_id.strip_edges().to_lower()
	var sfx := "kyber_select_%s" % cid
	if _streams.has(sfx):
		play_2d(sfx, volume_db, 1.0)
	else:
		var prof: Dictionary = GameConfig.get_kyber_acoustic_profile(cid) if GameConfig.has_method("get_kyber_acoustic_profile") else {}
		play_2d("saber_ignite", volume_db, float(prof.get("ignite_pitch", 1.0)))


## Plays a victory/event stinger on its own player and ducks the music by 10 dB underneath it.
func play_stinger(sfx_name: String, volume_db: float = 0.0) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var stream: AudioStream = _resolve_oneshot_stream(_streams.get(sfx_name, null) as AudioStream)
	if stream == null:
		return
	_stinger_player.stop()
	_stinger_player.stream = stream
	_stinger_player.volume_db = volume_db
	_stinger_player.play()
	var hold := maxf(0.2, stream.get_length() - 0.4)
	if _duck_tween != null and _duck_tween.is_valid():
		_duck_tween.kill()
	_duck_tween = _make_unpausable_tween()
	_duck_tween.tween_method(_set_duck_db, _duck_db, STINGER_DUCK_DB, 0.12)
	_duck_tween.tween_interval(hold)
	_duck_tween.tween_method(_set_duck_db, STINGER_DUCK_DB, 0.0, 0.8)


# ==============================================================================
# AI HEARING
# ==============================================================================

## Broadcasts a gameplay noise event (AI hearing). `source_team` = team that made the noise.
func report_noise(pos: Vector3, radius: float, source_team: String = "") -> void:
	if radius <= 0.0:
		return
	noise_reported.emit(pos, radius, source_team)
