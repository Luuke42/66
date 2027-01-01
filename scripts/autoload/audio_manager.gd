extends Node
## Pooled 3D and 2D audio playback manager for procedural SFX (v2.2.0 Runtime Audio Engine).
##
## - 48-voice direct 3D pool with distance culling, audibility-aware priority voice stealing
##   (first idle -> lowest priority [footstep 0 .. force 4] -> least audible) and per-sound caps.
##   A same-priority voice that is closer / more audible than the incoming sound is NEVER stolen.
## - Submix bus architecture (all routed into "Master"):
##     SFX_Direct (generic dry), SFX_Weapons (gentle transient glue), SFX_Foley (unpumped footsteps,
##     cloth, armor, shatter), SFX_Loops (saber hums, ambient beds, beacons), SFX_VO (comms, pain/death),
##     SFX_Force_Sub (25 Hz HPF + -3 dB hard limiter), SFX_Combat_Priority, SFX_Reverb (room returns,
##     early-reflection taps, ducked by SFX_Weapons), Music (+ Music_Score bed sub-bus).
## - Real sidechain ducking: SFX_Force_Sub keys SFX_Weapons / SFX_Direct / SFX_Foley / Music,
##   SFX_Weapons keys SFX_Reverb so blaster tails duck cleanly instead of being muted.
## - Spatial reverb zone presets (`set_reverb_preset("grand_hall" | "venator" | "dojo")`) drive the
##   Area3D room buses (reverb collision layer 1 << 9 = 512, pure wet dry 0 / wet 1).
## - Multi-Ray Occlusion v2 (3-5 parallel rays, continuous occlusion ratio + collider material class)
##   on echoing combat SFX, footsteps, comms, whiz and (10 Hz, smoothed) on registered 3D loops.
## - VR rear-head pinna cue: sources behind the listener glide toward a ~4 kHz attenuation cutoff.
## - Layered battlefield gunfire: muzzle-directivity (emission cone), zone-specific blaster tails
##   (>= 80 ms apart, max 4 concurrent) and a distant pop crossfade beyond 35 m.
## - 16-voice distant echo pool (pause-safe delayed tails) + Master AudioEffectHardLimiter (-0.8 dB).
## - 2D UI player + stinger player (Music bus) + two crossfading music players + adaptive score,
##   all PROCESS_MODE_ALWAYS so UI clicks and music keep working while the tree is paused.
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
	# v2.2.0 Phase 1B runtime stems (each loads only when ResourceLoader.exists() -> graceful fallback otherwise).
	"force_push_charge_loop", "venator_reactor_hum", "venator_hull_groan",
	"blaster_tail_temple", "blaster_tail_venator", "blaster_tail_exterior", "blaster_distant_pop", "blaster_thermal_tick",
	"footstep_trooper_heel_1", "footstep_trooper_heel_2", "footstep_trooper_heel_3", "footstep_trooper_heel_4",
	"footstep_trooper_toe_1", "footstep_trooper_toe_2", "footstep_trooper_toe_3", "footstep_trooper_toe_4",
	"trooper_armor_rattle_1", "trooper_armor_rattle_2",
	"robe_fabric_whoosh_1", "robe_fabric_whoosh_2",
	"dojo_remote_beacon",
	"blaster_thermal_tick",
	"ambient_distant_battle_stereo", "ambient_temple_roomtone_stereo", "ambient_venator_bridge_stereo",
	# v3.0.0 Single-Player Padawan Campaign voice lines & SFX (18 stems)
	"camp_mace_intro", "camp_anakin_holocall", "camp_mace_depart",
	"camp_huyang_welcome", "camp_huyang_complete", "camp_order66_alarm",
	"camp_huyang_venator", "camp_naboo_beacon", "camp_mace_reunion",
	"camp_jarjar_reveal", "camp_jarjar_mace_fall", "camp_jarjar_final_words",
	"camp_part_snap", "camp_crystal_seat", "camp_eta2_cockpit_loop",
	"camp_eta2_laser", "camp_hyperspace_jump", "camp_sith_reveal_drop",
]

const ADAPTIVE_SCORE_LAYERS := ["score_layer_stealth", "score_layer_combat", "score_layer_climax"]

const SABER_CLASH_SFX := ["saber_clash_1", "saber_clash_2", "saber_clash_3", "saber_clash_4"]

## Organic variations for Republic Clone Trooper DC-15S & DC-17 blasters.
const BLASTER_VARIANTS := {
	"blaster_dc15s": ["blaster_dc15s", "blaster_dc15s_2", "blaster_dc15s_3"],
	"blaster_dc17": ["blaster_dc17", "blaster_dc17_2"],
}

## Variant pools across combat, Force, footsteps, sabers & droids. Played as shuffled, non-repeating bags.
const SFX_VARIANTS := {
	"blaster_dc15s": ["blaster_dc15s", "blaster_dc15s_2", "blaster_dc15s_3"],
	"blaster_dc17": ["blaster_dc17", "blaster_dc17_2"],
	"footstep_trooper": ["footstep_trooper", "footstep_trooper_2", "footstep_trooper_3"],
	"footstep_jedi": ["footstep_jedi", "footstep_jedi_2", "footstep_jedi_3"],
	"footstep_metal": ["footstep_metal_1", "footstep_metal_2"],
	"footstep_carpet": ["footstep_carpet_1", "footstep_carpet_2"],
	"footstep_trooper_heel": ["footstep_trooper_heel_1", "footstep_trooper_heel_2", "footstep_trooper_heel_3", "footstep_trooper_heel_4"],
	"footstep_trooper_toe": ["footstep_trooper_toe_1", "footstep_trooper_toe_2", "footstep_trooper_toe_3", "footstep_trooper_toe_4"],
	"trooper_armor_rattle": ["trooper_armor_rattle_1", "trooper_armor_rattle_2"],
	"robe_fabric_whoosh": ["robe_fabric_whoosh_1", "robe_fabric_whoosh_2"],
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

## Graceful fallbacks for Phase 1B stems that may not be imported yet (headless / fresh checkout).
const SFX_FALLBACKS := {
	"force_push_charge_loop": "force_grab_loop",
	"venator_reactor_hum": "saber_hum_deep",
	"venator_hull_groan": "thermal_detonator_explode",
	"footstep_trooper_heel": "footstep_trooper",
}

## Seamless loop stems configured with AudioStreamWAV.LOOP_FORWARD immediately on load.
const LOOPING_SFX_NAMES := [
	"force_crush_build_loop",
	"saber_whoosh_loop",
	"force_grab_loop",
	"saber_scrape_loop",
	"saber_throw_loop",
	"force_push_charge_loop",
	"venator_reactor_hum",
	"dojo_remote_beacon",
	"blaster_thermal_tick",
	"ambient_distant_battle_stereo",
	"ambient_temple_roomtone_stereo",
	"ambient_venator_bridge_stereo",
	"camp_eta2_cockpit_loop",
]

const MUSIC_TRACKS := {
	"beethoven_7_allegretto": "res://assets/audio/beethoven_7_allegretto.mp3",
	"temple_ambient_theme": "res://assets/audio/temple_ambient_theme.wav",
}

const ACOUSTIC_BUS_NAMES := [
	"Music",
	"Music_Score",
	"SFX_Direct",
	"SFX_Weapons",
	"SFX_Foley",
	"SFX_Loops",
	"SFX_VO",
	"SFX_Force_Sub",
	"SFX_Combat_Priority",
	"SFX_Reverb",
	"SFX_Cathedral_Hall",
	"SFX_Cloister",
	"SFX_Exterior",
	"SFX_Distant_Echo",
]

## Buses fed exclusively by Area3D reverb sends (pure wet). They all return through "SFX_Reverb".
const REVERB_BUS_NAMES := ["SFX_Cathedral_Hall", "SFX_Cloister", "SFX_Exterior"]
## Dry submix buses that share the combat focus duck + warm low-pass.
const DRY_SUBMIX_BUSES := ["SFX_Direct", "SFX_Weapons", "SFX_Foley", "SFX_Loops", "SFX_VO"]
## Buses scaled by the user's SFX volume slider (room buses send into SFX_Reverb so they carry trim only).
const SFX_VOLUME_BUSES := [
	"SFX_Direct",
	"SFX_Weapons",
	"SFX_Foley",
	"SFX_Loops",
	"SFX_VO",
	"SFX_Force_Sub",
	"SFX_Combat_Priority",
	"SFX_Reverb",
	"SFX_Distant_Echo",
]
## Default per-bus trim offsets (dB). Room buses are overridden by the active reverb preset.
const SFX_BUS_TRIM_DB := {
	"SFX_Cathedral_Hall": -11.5,
	"SFX_Cloister": -10.0,
	"SFX_Exterior": -12.0,
	"SFX_Distant_Echo": -9.0,
}

## Spatial reverb zone presets. `er_taps` = [tap1_ms, tap1_db, tap1_pan, tap2_ms, tap2_db, tap2_pan]
## for the early-reflection AudioEffectDelay on SFX_Reverb.
const REVERB_PRESETS := {
	"grand_hall": {
		"SFX_Cathedral_Hall": {"room_size": 0.75, "damping": 0.55, "predelay_msec": 45.0, "hipass": 0.25, "spread": 0.72, "trim_db": -6.0},
		"SFX_Cloister": {"room_size": 0.58, "damping": 0.60, "predelay_msec": 28.0, "hipass": 0.26, "spread": 0.62, "trim_db": -7.0},
		"SFX_Exterior": {"room_size": 0.46, "damping": 0.70, "predelay_msec": 62.0, "hipass": 0.32, "spread": 0.80, "trim_db": -9.0},
		"er_taps": [38.0, -15.0, -0.30, 61.0, -18.0, 0.34],
	},
	"venator": {
		"SFX_Cathedral_Hall": {"room_size": 0.50, "damping": 0.35, "predelay_msec": 24.0, "hipass": 0.22, "spread": 0.60, "trim_db": -6.5},
		"SFX_Cloister": {"room_size": 0.40, "damping": 0.40, "predelay_msec": 16.0, "hipass": 0.24, "spread": 0.55, "trim_db": -7.5},
		"SFX_Exterior": {"room_size": 0.40, "damping": 0.45, "predelay_msec": 20.0, "hipass": 0.26, "spread": 0.60, "trim_db": -9.0},
		"er_taps": [14.0, -14.0, -0.35, 23.0, -17.0, 0.40],
	},
	"dojo": {
		"SFX_Cathedral_Hall": {"room_size": 0.58, "damping": 0.48, "predelay_msec": 30.0, "hipass": 0.22, "spread": 0.66, "trim_db": -6.5},
		"SFX_Cloister": {"room_size": 0.58, "damping": 0.48, "predelay_msec": 30.0, "hipass": 0.22, "spread": 0.66, "trim_db": -6.5},
		"SFX_Exterior": {"room_size": 0.46, "damping": 0.60, "predelay_msec": 40.0, "hipass": 0.30, "spread": 0.70, "trim_db": -9.0},
		"er_taps": [21.0, -15.0, -0.28, 34.0, -18.0, 0.30],
	},
}

## Multi-Ray Occlusion v2 collider material classes (attenuation dB / low-pass cutoff Hz at full occlusion).
const OCCLUSION_MATERIALS := {
	"column": {"db": -3.0, "hz": 3000.0, "rank": 1},
	"stone": {"db": -9.0, "hz": 900.0, "rank": 2},
	"metal": {"db": -14.0, "hz": 450.0, "rank": 3},
}
const OCCLUSION_RAY_OFFSET := 0.35
const OPEN_CUTOFF_HZ := 5200.0
const REAR_HEAD_CUTOFF_HZ := 4000.0
const REAR_HEAD_DOT := -0.15
const LOOP_OCCLUSION_INTERVAL := 0.1
const LOOP_OCCLUSION_MAX_PER_TICK := 24

const ECHOING_COMBAT_SFX := [
	"blaster_dc15s",
	"blaster_dc15s_2",
	"blaster_dc15s_3",
	"blaster_dc17",
	"blaster_dc17_2",
	"blaster_deflect",
	"blaster_deflect_perfect",
	"force_push_release",
	"force_push_release_2",
	"force_pull",
	"saber_hit",
	"saber_clash",
	"saber_clash_1",
	"saber_clash_2",
	"saber_clash_3",
	"saber_clash_4",
	"melee_bash",
	"melee_bash_2",
	"laat_flyby",
	"laat_laser_cannon",
	"thermal_detonator_explode",
	"thermal_explode",
	"force_slam_boom",
	"force_whip_throw",
	"force_wall_splat",
	"saber_parry_golden",
	"saber_guard_break",
	"saber_ground_stab",
	"armor_plate_break",
	"prop_shatter",
	"prop_shatter_1",
	"prop_shatter_2",
	"scan_dart_ping",
	"dojo_remote_shot",
	"dojo_wave_gong",
]

const STINGER_SFX := ["victory_jedi", "victory_trooper"]

const COMBAT_PRIORITY_SFX := [
	"saber_parry_golden", "saber_guard_break", "saber_unblockable_warn",
	"armor_plate_break", "hitmarker_body", "hitmarker_headshot", "kill_confirm",
	"dojo_remote_charge", "dojo_wave_gong", "dojo_star_chime",
]

## Dedicated physics layer used by Area3D acoustic reverb zones (bit 10, value 512).
const REVERB_AREA_LAYER := 1 << 9

const DIRECT_POOL_SIZE := 48
const ECHO_POOL_SIZE := 16
const TAIL_POOL_SIZE := 4
const FORCE_SUB_POOL_SIZE := 3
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
const FORCE_SUB_CEILING_DB := -3.0
const MUSIC_CROSSFADE_SEC := 1.5
const MUSIC_SILENT_DB := -60.0
const STINGER_DUCK_DB := -10.0
const FORCE_MIN_PITCH := 0.85

## Layered battlefield gunfire.
const MUZZLE_EMISSION_DEGREES := 55.0
const MUZZLE_EMISSION_FILTER_DB := -5.5
const MUZZLE_EMISSION_MIN_DIST := 4.0
const MUZZLE_HINT_MAX := 12
const MUZZLE_HINT_TTL_MSEC := 150
const BLASTER_TAIL_MIN_INTERVAL_MSEC := 80
const BLASTER_TAIL_REL_DB := -7.0
const BLASTER_DISTANT_POP_MIN_DIST := 35.0
const BLASTER_DISTANT_POP_FULL_DIST := 80.0

const ROBE_WHOOSH_COOLDOWN_MSEC := 160
const FRIENDLY_COMM_COOLDOWN_MSEC := 650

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
	"footstep_trooper_heel": 6,
	"footstep_trooper_toe": 6,
	"trooper_armor_rattle": 3,
	"robe_fabric_whoosh": 3,
	"prop_shatter": 4,
	"blaster_dc15s": 12,
	"blaster_dc17": 12,
	"blaster_distant_pop": 6,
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
var _bus_cache: Dictionary = {}
var _blaster_rr_idx: Dictionary = {}
var _variant_avail: Dictionary = {}
var _shuffle_bags: Dictionary = {}
var _shuffle_last: Dictionary = {}
var _pool_3d: Array[AudioStreamPlayer3D] = []
var _voice_name: PackedStringArray = PackedStringArray()
var _voice_prio: PackedInt32Array = PackedInt32Array()
var _voice_vol: PackedFloat32Array = PackedFloat32Array()
var _voice_unit: PackedFloat32Array = PackedFloat32Array()
var _pool_idx: int = 0
var _pool_echo: Array[AudioStreamPlayer3D] = []
var _echo_idx: int = 0
var _last_echo_msec: int = 0
var _tail_pool: Array[AudioStreamPlayer3D] = []
var _last_tail_msec: int = -100000
var _muzzle_hints: Array = []
var _player_2d: AudioStreamPlayer
var _player_2d_priority: AudioStreamPlayer
var _player_2d_force: AudioStreamPlayer
var _player_2d_vo: AudioStreamPlayer
var _force_sub_pool: Array[AudioStreamPlayer] = []
var _force_sub_idx: int = 0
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
var _music_hpf: AudioEffectHighPassFilter = null
var _music_hpf_idx: int = -1
var _music_hpf_on: bool = false
var _duck_tween: Tween
var _duck_db: float = 0.0
var _focus_duck_timer: float = 0.0
var _focus_duck_duration: float = 0.0
var _focus_duck_target_db: float = 0.0
var _focus_duck_cur_db: float = 0.0
var _focus_duck_target_lpf: float = 20000.0
var _focus_lpf_effect: AudioEffectLowPassFilter = null
var _focus_lpf_idx: int = -1
var _focus_lpfs: Dictionary = {}
var _occlusion_query: PhysicsRayQueryParameters3D
var _room_reverbs: Dictionary = {}
var _er_delay: AudioEffectDelay = null
var _reverb_trim_db: Dictionary = {}
var _reverb_preset: String = ""
var _spatial_loops: Dictionary = {}
var _loop_occ_accum: float = 0.0
var _trooper_step_count: int = 0
var _next_rattle_step: int = 3
var _last_robe_whoosh_msec: int = -100000
var _last_comm_msec: Dictionary = {}

var master_volume_linear: float = 1.0
var music_volume_linear: float = 1.0
var sfx_volume_linear: float = 1.0


func _ready() -> void:
	_setup_acoustic_buses()
	for sfx in SFX_NAMES:
		var path := "res://assets/audio/%s.wav" % sfx
		if ResourceLoader.exists(path):
			var loaded_stream: AudioStream = load(path) as AudioStream
			if loaded_stream == null:
				continue
			if LOOPING_SFX_NAMES.has(sfx) and loaded_stream is AudioStreamWAV:
				var unlooped_copy: AudioStreamWAV = _make_unlooped_wav_copy(loaded_stream as AudioStreamWAV)
				loaded_stream = _make_looped_wav_copy(loaded_stream as AudioStreamWAV)
				if loaded_stream != null and unlooped_copy != null:
					_oneshot_streams[loaded_stream.get_instance_id()] = unlooped_copy
			_streams[sfx] = loaded_stream
		_priority_map[sfx] = _compute_priority(str(sfx))
	_rebuild_variant_availability()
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
	_voice_vol.resize(DIRECT_POOL_SIZE)
	_voice_unit.resize(DIRECT_POOL_SIZE)
	for i in DIRECT_POOL_SIZE:
		var p := AudioStreamPlayer3D.new()
		p.name = "Pool3D_%d" % i
		p.max_distance = DIRECT_MAX_DISTANCE
		p.unit_size = 11.5
		p.attenuation_filter_cutoff_hz = OPEN_CUTOFF_HZ
		p.attenuation_filter_db = -14.0
		p.area_mask = REVERB_AREA_LAYER
		p.bus = "SFX_Direct"
		add_child(p)
		_pool_3d.append(p)
		_voice_name[i] = ""
		_voice_prio[i] = 0
		_voice_vol[i] = 0.0
		_voice_unit[i] = 11.5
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
	for i in TAIL_POOL_SIZE:
		var tp := AudioStreamPlayer3D.new()
		tp.name = "BlasterTail3D_%d" % i
		tp.max_distance = 150.0
		tp.unit_size = 16.0
		tp.attenuation_filter_cutoff_hz = 3800.0
		tp.attenuation_filter_db = -12.0
		tp.area_mask = 0
		tp.bus = "SFX_Reverb"
		add_child(tp)
		_tail_pool.append(tp)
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
	for i in FORCE_SUB_POOL_SIZE:
		var fp := AudioStreamPlayer.new()
		fp.name = "ForceSubLayer2D_%d" % i
		fp.bus = "SFX_Force_Sub"
		add_child(fp)
		_force_sub_pool.append(fp)
	_player_2d_vo = AudioStreamPlayer.new()
	_player_2d_vo.name = "HelmetRadioVO2D"
	_player_2d_vo.bus = "SFX_VO"
	_player_2d_vo.max_polyphony = 3
	add_child(_player_2d_vo)
	_stinger_player = AudioStreamPlayer.new()
	_stinger_player.name = "StingerPlayer"
	# Victory / defeat stingers are score: Music bus (user music slider), never SFX_Direct.
	_stinger_player.bus = "Music"
	_stinger_player.process_mode = Node.PROCESS_MODE_ALWAYS
	add_child(_stinger_player)
	for i in 2:
		var mp := AudioStreamPlayer.new()
		mp.name = "MusicPlayer_%d" % i
		mp.bus = "Music_Score"
		mp.process_mode = Node.PROCESS_MODE_ALWAYS
		mp.volume_db = MUSIC_SILENT_DB
		var idx := i
		mp.finished.connect(func():
			_on_music_finished(idx)
		)
		add_child(mp)
		_music_players.append(mp)
	_init_adaptive_score_players()
	set_reverb_preset("grand_hall")
	_init_volume_from_config()


func _init_adaptive_score_players() -> void:
	_adaptive_players.clear()
	for i in ADAPTIVE_SCORE_LAYERS.size():
		var layer_name := str(ADAPTIVE_SCORE_LAYERS[i])
		var ap := AudioStreamPlayer.new()
		ap.name = "AdaptiveScore_%d" % i
		ap.bus = "Music_Score"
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
	if sfx_name.begins_with("footstep") or sfx_name.begins_with("trooper_armor_rattle") or sfx_name.begins_with("robe_fabric_whoosh"):
		return PRIORITY_FOOTSTEP
	if sfx_name.begins_with("clone_comm_") or sfx_name.begins_with("ambient_") or sfx_name.begins_with("venator_") or sfx_name in ["fire_crackle", "night_wind", "flashlight_click", "weapon_swap", "blaster_cool_fail", "cable_spark", "vault_climb", "saber_hum", "droid_r2_chirp", "droid_r5_chirp", "droid_astromech", "cover_snap_armor", "dojo_remote_beacon", "blaster_thermal_tick"]:
		return PRIORITY_AMBIENT
	if sfx_name == "thermal_detonator_explode" or sfx_name == "dojo_wave_gong" or sfx_name.begins_with("force") or sfx_name.begins_with("victory") or sfx_name in ["camp_sith_reveal_drop", "camp_hyperspace_jump"]:
		return PRIORITY_FORCE
	if sfx_name == "camp_eta2_cockpit_loop":
		return PRIORITY_AMBIENT
	if sfx_name.begins_with("camp_"):
		return PRIORITY_SABER
	if sfx_name in ["saber_parry_golden", "saber_guard_break", "saber_unblockable_warn", "saber_ground_stab", "saber_whoosh_loop", "dodge_roll", "armor_plate_break", "dojo_remote_charge", "dojo_star_chime"]:
		return PRIORITY_SABER
	if sfx_name.begins_with("hitmarker_") or sfx_name == "kill_confirm" or sfx_name.begins_with("thermal_detonator_") or sfx_name == "scan_dart_ping" or sfx_name.begins_with("clone_pain") or sfx_name.begins_with("clone_death") or sfx_name.begins_with("blaster_whiz") or sfx_name.begins_with("bolt_impact") or sfx_name == "grenade_pin_pull" or sfx_name in ["blaster_dc15s", "blaster_dc15s_2", "blaster_dc15s_3", "blaster_dc17", "blaster_dc17_2", "blaster_overheat", "blaster_cool_success", "blaster_super_cool", "melee_bash", "melee_bash_2", "laat_laser_cannon", "dojo_remote_shot", "blaster_distant_pop"]:
		return PRIORITY_WEAPON
	if sfx_name.begins_with("saber") or sfx_name.begins_with("blaster_deflect") or sfx_name.begins_with("laat_") or sfx_name.begins_with("armor_impact"):
		return PRIORITY_SABER
	return PRIORITY_WEAPON


## Routes every SFX key to its submix bus (cached).
func _resolve_bus_for_sfx(sfx_name: String) -> String:
	var cached: Variant = _bus_cache.get(sfx_name, null)
	if cached != null:
		return str(cached)
	var bus := _compute_bus_for_sfx(sfx_name)
	_bus_cache[sfx_name] = bus
	return bus


func _compute_bus_for_sfx(sfx_name: String) -> String:
	if sfx_name == "camp_sith_reveal_drop":
		return "SFX_Force_Sub"
	if sfx_name == "camp_eta2_cockpit_loop":
		return "SFX_Loops"
	if sfx_name in ["camp_eta2_laser", "camp_hyperspace_jump"]:
		return "SFX_Weapons"
	if sfx_name in ["camp_part_snap", "camp_crystal_seat"]:
		return "SFX_Foley"
	if sfx_name.begins_with("camp_"):
		return "SFX_VO"
	if sfx_name in STINGER_SFX:
		return "Music"
	if sfx_name.begins_with("force_"):
		# Sustained Force loops (grab / crush / push charge) must never hold the sidechain duck open.
		if sfx_name.ends_with("_loop"):
			return "SFX_Loops"
		return "SFX_Force_Sub"
	if sfx_name in COMBAT_PRIORITY_SFX:
		return "SFX_Combat_Priority"
	if sfx_name.begins_with("blaster_tail_"):
		return "SFX_Reverb"
	if sfx_name.begins_with("blaster_dc") or sfx_name.begins_with("bolt_impact") or sfx_name in [
		"blaster_distant_pop", "laat_laser_cannon", "dojo_remote_shot", "thermal_detonator_explode", "thermal_explode",
	]:
		return "SFX_Weapons"
	if sfx_name.begins_with("footstep") or sfx_name.begins_with("trooper_armor_rattle") or sfx_name.begins_with("robe_fabric_whoosh") \
			or sfx_name.begins_with("armor_impact") or sfx_name.begins_with("prop_shatter") \
			or sfx_name in ["cover_snap_armor", "dodge_roll", "vault_climb", "blaster_thermal_tick"]:
		return "SFX_Foley"
	if sfx_name.begins_with("clone_comm_") or sfx_name.begins_with("clone_pain") or sfx_name.begins_with("clone_death"):
		return "SFX_VO"
	if sfx_name.begins_with("saber_hum") or sfx_name.ends_with("_loop") or sfx_name.begins_with("ambient_") \
			or sfx_name.begins_with("venator_") or sfx_name in ["night_wind", "fire_crackle", "dojo_remote_beacon"]:
		return "SFX_Loops"
	return "SFX_Direct"


func get_bus_for_sfx(sfx_name: String) -> String:
	return _resolve_bus_for_sfx(sfx_name)


func get_sound_priority(sfx_name: String) -> int:
	return int(_priority_map.get(sfx_name, _compute_priority(sfx_name)))


# ==============================================================================
# BUS ARCHITECTURE, SIDECHAIN DUCKING & REVERB PRESETS
# ==============================================================================

func _ensure_bus(bus_name: String, send_to: String = "Master") -> int:
	var idx := AudioServer.get_bus_index(bus_name)
	if idx < 0:
		AudioServer.add_bus()
		idx = AudioServer.bus_count - 1
		AudioServer.set_bus_name(idx, bus_name)
	AudioServer.set_bus_send(idx, send_to)
	return idx


## Buses must send to a LOWER index (AudioServer mixes from the last bus to the first).
func _ensure_send_order(child: String, parent: String) -> void:
	var ci := AudioServer.get_bus_index(child)
	var pi := AudioServer.get_bus_index(parent)
	if ci < 0 or pi < 0 or pi < ci:
		return
	AudioServer.move_bus(pi, ci)


func _clear_bus_effects(idx: int) -> void:
	if idx < 0:
		return
	for i in range(AudioServer.get_bus_effect_count(idx) - 1, -1, -1):
		AudioServer.remove_bus_effect(idx, i)


func _make_compressor(threshold: float, ratio: float, attack_us: float, release_ms: float, gain: float, sidechain: StringName = &"") -> AudioEffectCompressor:
	var c := AudioEffectCompressor.new()
	c.threshold = threshold
	c.ratio = ratio
	c.attack_us = attack_us
	c.release_ms = release_ms
	c.gain = gain
	c.mix = 1.0
	if sidechain != &"":
		c.sidechain = sidechain
	return c


## Force-Sub sidechain ducker shared by SFX_Weapons / SFX_Direct / SFX_Foley.
func _make_force_sidechain_ducker() -> AudioEffectCompressor:
	return _make_compressor(-18.0, 3.0, 5000.0, 250.0, 0.0, &"SFX_Force_Sub")


func _add_focus_lpf(bus_name: String) -> void:
	var idx := AudioServer.get_bus_index(bus_name)
	if idx < 0:
		return
	var lpf := AudioEffectLowPassFilter.new()
	lpf.cutoff_hz = 20000.0
	lpf.resonance = 0.5
	AudioServer.add_bus_effect(idx, lpf)
	var fx_idx := AudioServer.get_bus_effect_count(idx) - 1
	AudioServer.set_bus_effect_enabled(idx, fx_idx, false)
	_focus_lpfs[bus_name] = [lpf, fx_idx]
	if bus_name == "SFX_Direct":
		_focus_lpf_effect = lpf
		_focus_lpf_idx = fx_idx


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

	# Creation order == mix order safety (AudioServer mixes from highest bus index down to 0):
	# - Every send goes to a strictly LOWER index.
	# - Every sidechain reads from a strictly HIGHER (already-processed) index:
	#     SFX_Force_Sub -> keys SFX_Weapons / SFX_Foley / SFX_Direct / Music
	#     SFX_Weapons   -> keys SFX_Reverb
	_ensure_bus("Music", "Master")
	_ensure_bus("Music_Score", "Music")
	_ensure_bus("SFX_Direct", "Master")
	_ensure_bus("SFX_Foley", "Master")
	_ensure_bus("SFX_Loops", "Master")
	_ensure_bus("SFX_VO", "Master")
	_ensure_bus("SFX_Combat_Priority", "Master")
	_ensure_bus("SFX_Reverb", "Master")
	for room in REVERB_BUS_NAMES:
		_ensure_bus(str(room), "SFX_Reverb")
	_ensure_bus("SFX_Weapons", "Master")
	_ensure_bus("SFX_Force_Sub", "Master")
	_ensure_bus("SFX_Distant_Echo", "Master")
	_ensure_send_order("Music_Score", "Music")
	for room in REVERB_BUS_NAMES:
		_ensure_send_order(str(room), "SFX_Reverb")

	# --- Music: gentle orchestral leveling + subtle (~-4 dB) duck keyed by Force sub-bass impacts.
	var music_idx := AudioServer.get_bus_index("Music")
	_clear_bus_effects(music_idx)
	AudioServer.add_bus_effect(music_idx, _make_compressor(-24.0, 2.4, 25000.0, 260.0, 3.5))
	AudioServer.add_bus_effect(music_idx, _make_compressor(-16.0, 2.0, 5000.0, 320.0, 0.0, &"SFX_Force_Sub"))

	# --- Music_Score (score bed): stinger duck target + dynamic 80 Hz HPF in combat (intensity > 1).
	var score_idx := AudioServer.get_bus_index("Music_Score")
	_clear_bus_effects(score_idx)
	_music_hpf = AudioEffectHighPassFilter.new()
	_music_hpf.cutoff_hz = 80.0
	_music_hpf.resonance = 0.5
	AudioServer.add_bus_effect(score_idx, _music_hpf)
	_music_hpf_idx = AudioServer.get_bus_effect_count(score_idx) - 1
	AudioServer.set_bus_effect_enabled(score_idx, _music_hpf_idx, false)
	_music_hpf_on = false

	# --- SFX_Direct: blanket glue compressor REMOVED (it pumped hums/ambience/footsteps).
	#     Only the Force-Sub sidechain ducker + focus LPF remain.
	_focus_lpfs.clear()
	var direct_idx := AudioServer.get_bus_index("SFX_Direct")
	_clear_bus_effects(direct_idx)
	AudioServer.add_bus_effect(direct_idx, _make_force_sidechain_ducker())
	_add_focus_lpf("SFX_Direct")

	# --- SFX_Weapons: gentle transient-preserving compressor (slow-ish attack keeps blaster snap).
	var weapons_idx := AudioServer.get_bus_index("SFX_Weapons")
	_clear_bus_effects(weapons_idx)
	AudioServer.add_bus_effect(weapons_idx, _make_compressor(-14.0, 2.2, 6000.0, 90.0, 1.0))
	AudioServer.add_bus_effect(weapons_idx, _make_force_sidechain_ducker())
	_add_focus_lpf("SFX_Weapons")

	# --- SFX_Foley: completely unpumped by gunfire, only Force-Sub ducking.
	var foley_idx := AudioServer.get_bus_index("SFX_Foley")
	_clear_bus_effects(foley_idx)
	AudioServer.add_bus_effect(foley_idx, _make_force_sidechain_ducker())
	_add_focus_lpf("SFX_Foley")

	# --- SFX_Loops / SFX_VO: clean, never pumped by blasters.
	_clear_bus_effects(AudioServer.get_bus_index("SFX_Loops"))
	_add_focus_lpf("SFX_Loops")
	_clear_bus_effects(AudioServer.get_bus_index("SFX_VO"))
	_add_focus_lpf("SFX_VO")

	# --- SFX_Force_Sub: 25 Hz rumble HPF + gentle glue + -3 dB brickwall (hits hard, never clips).
	var force_sub_idx := AudioServer.get_bus_index("SFX_Force_Sub")
	_clear_bus_effects(force_sub_idx)
	var fhpf := AudioEffectHighPassFilter.new()
	fhpf.cutoff_hz = 25.0
	fhpf.resonance = 0.5
	AudioServer.add_bus_effect(force_sub_idx, fhpf)
	AudioServer.add_bus_effect(force_sub_idx, _make_compressor(-8.0, 1.6, 20000.0, 180.0, 0.0))
	var flim := AudioEffectHardLimiter.new()
	flim.ceiling_db = FORCE_SUB_CEILING_DB
	flim.pre_gain_db = 0.0
	flim.release = 0.1
	AudioServer.add_bus_effect(force_sub_idx, flim)

	# --- SFX_Combat_Priority: unpumped Golden Parry / Guard-Break / Hitmarkers.
	var prio_idx := AudioServer.get_bus_index("SFX_Combat_Priority")
	_clear_bus_effects(prio_idx)
	AudioServer.add_bus_effect(prio_idx, _make_compressor(-4.0, 1.4, 12000.0, 120.0, 0.0))

	# --- SFX_Reverb: room return submix, ducked by SFX_Weapons + musical early-reflection taps.
	var reverb_idx := AudioServer.get_bus_index("SFX_Reverb")
	_clear_bus_effects(reverb_idx)
	AudioServer.add_bus_effect(reverb_idx, _make_compressor(-14.0, 2.5, 5000.0, 180.0, 0.0, &"SFX_Weapons"))
	_er_delay = AudioEffectDelay.new()
	_er_delay.dry = 1.0
	_er_delay.tap1_active = true
	_er_delay.tap1_delay_ms = 38.0
	_er_delay.tap1_level_db = -15.0
	_er_delay.tap1_pan = -0.30
	_er_delay.tap2_active = true
	_er_delay.tap2_delay_ms = 61.0
	_er_delay.tap2_level_db = -18.0
	_er_delay.tap2_pan = 0.34
	_er_delay.feedback_active = false
	AudioServer.add_bus_effect(reverb_idx, _er_delay)

	# --- Room reverb buses (pure wet). Parameters are driven by `set_reverb_preset()`.
	_room_reverbs.clear()
	for room in REVERB_BUS_NAMES:
		var room_name := str(room)
		var ri := AudioServer.get_bus_index(room_name)
		_clear_bus_effects(ri)
		var rev := AudioEffectReverb.new()
		rev.room_size = 0.5
		rev.damping = 0.6
		rev.spread = 0.6
		rev.predelay_msec = 24.0
		rev.predelay_feedback = 0.0
		rev.hipass = 0.25
		rev.dry = 0.0
		rev.wet = 1.0
		AudioServer.add_bus_effect(ri, rev)
		_room_reverbs[room_name] = rev
		if room_name != "SFX_Cloister":
			# Per-room slap-back stays OFF: early reflections live on SFX_Reverb instead.
			var slap := AudioEffectDelay.new()
			slap.tap1_active = false
			slap.tap1_delay_ms = 95.0 if room_name == "SFX_Cathedral_Hall" else 160.0
			slap.tap1_level_db = -60.0
			slap.tap2_active = false
			slap.feedback_active = false
			AudioServer.add_bus_effect(ri, slap)

	# --- Soft distant atmospheric wash (zero dry slap-back, heavy air absorption, no feedback loop).
	var dist_idx := AudioServer.get_bus_index("SFX_Distant_Echo")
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


## Applies a spatial reverb zone preset ("grand_hall" / "temple", "venator", "dojo") to the room buses,
## their trims and the SFX_Reverb early-reflection taps. Returns false for unknown presets.
func set_reverb_preset(preset_name: String) -> bool:
	var key := preset_name.strip_edges().to_lower()
	if key == "temple" or key == "coruscant_temple":
		key = "grand_hall"
	if not REVERB_PRESETS.has(key):
		return false
	var preset: Dictionary = REVERB_PRESETS[key]
	for room in REVERB_BUS_NAMES:
		var room_name := str(room)
		if not preset.has(room_name):
			continue
		var cfg: Dictionary = preset[room_name]
		var rv: AudioEffectReverb = _room_reverbs.get(room_name, null) as AudioEffectReverb
		if rv != null:
			rv.room_size = float(cfg.get("room_size", rv.room_size))
			rv.damping = float(cfg.get("damping", rv.damping))
			rv.predelay_msec = float(cfg.get("predelay_msec", rv.predelay_msec))
			rv.hipass = float(cfg.get("hipass", rv.hipass))
			rv.spread = float(cfg.get("spread", rv.spread))
			rv.predelay_feedback = 0.0
			rv.dry = 0.0
			rv.wet = 1.0
		_reverb_trim_db[room_name] = float(cfg.get("trim_db", SFX_BUS_TRIM_DB.get(room_name, 0.0)))
		_apply_room_reverb_bus_trim(room_name)
	var taps: Array = preset.get("er_taps", []) as Array
	if _er_delay != null and taps.size() >= 6:
		_er_delay.tap1_active = true
		_er_delay.tap1_delay_ms = float(taps[0])
		_er_delay.tap1_level_db = float(taps[1])
		_er_delay.tap1_pan = float(taps[2])
		_er_delay.tap2_active = true
		_er_delay.tap2_delay_ms = float(taps[3])
		_er_delay.tap2_level_db = float(taps[4])
		_er_delay.tap2_pan = float(taps[5])
		_er_delay.feedback_active = false
	_reverb_preset = key
	return true


func get_reverb_preset() -> String:
	return _reverb_preset


func get_reverb_preset_names() -> PackedStringArray:
	return PackedStringArray(REVERB_PRESETS.keys())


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


## Returns the sidechain keys (StringName) of every compressor on `bus_name`.
func get_bus_sidechains(bus_name: String) -> PackedStringArray:
	var out := PackedStringArray()
	var idx := AudioServer.get_bus_index(bus_name)
	if idx < 0:
		return out
	for i in AudioServer.get_bus_effect_count(idx):
		var c := AudioServer.get_bus_effect(idx, i) as AudioEffectCompressor
		if c != null and c.sidechain != &"":
			out.append(String(c.sidechain))
	return out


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


func _bus_trim_db(bus_name: String) -> float:
	if _reverb_trim_db.has(bus_name):
		return float(_reverb_trim_db[bus_name])
	return float(SFX_BUS_TRIM_DB.get(bus_name, 0.0))


## Applies linear 0..1 user volumes to Master / Music / all SFX buses.
func apply_volume_settings(master: float, music: float, sfx: float) -> void:
	master_volume_linear = clampf(master, 0.0, 1.0)
	music_volume_linear = clampf(music, 0.0, 1.0)
	sfx_volume_linear = clampf(sfx, 0.0, 1.0)
	_set_bus_linear("Master", master_volume_linear, 0.0)
	_apply_music_bus_volume()
	for bus_name in SFX_VOLUME_BUSES:
		_set_bus_linear(bus_name, sfx_volume_linear, _bus_trim_db(bus_name))
	for room in REVERB_BUS_NAMES:
		_apply_room_reverb_bus_trim(str(room))


## Room reverb buses send into SFX_Reverb (which already carries `sfx_volume_linear`), so they carry
## only their preset trim dB + mute state to avoid double SFX-slider attenuation.
func _apply_room_reverb_bus_trim(room_name: String) -> void:
	var idx := AudioServer.get_bus_index(room_name)
	if idx < 0:
		return
	if sfx_volume_linear <= 0.001:
		AudioServer.set_bus_mute(idx, true)
		return
	AudioServer.set_bus_mute(idx, false)
	AudioServer.set_bus_volume_db(idx, _bus_trim_db(room_name))


func _apply_music_bus_volume() -> void:
	_set_bus_linear("Music", music_volume_linear, _focus_duck_cur_db * 0.65)
	var score_idx := AudioServer.get_bus_index("Music_Score")
	if score_idx >= 0:
		AudioServer.set_bus_volume_db(score_idx, _duck_db)


func _process(delta: float) -> void:
	_loop_occ_accum += delta
	if _loop_occ_accum >= LOOP_OCCLUSION_INTERVAL:
		_loop_occ_accum = fmod(_loop_occ_accum, LOOP_OCCLUSION_INTERVAL)
		_tick_spatial_loops()
	if _focus_duck_timer <= 0.0 and absf(_focus_duck_cur_db) < 0.05:
		return
	var dt: float = clampf(delta, 0.0, 0.05)
	if _focus_duck_timer > 0.0:
		_focus_duck_timer = maxf(0.0, _focus_duck_timer - dt)
		_focus_duck_cur_db = lerpf(_focus_duck_cur_db, _focus_duck_target_db, 1.0 - exp(-22.0 * dt))
	else:
		_focus_duck_cur_db = move_toward(_focus_duck_cur_db, 0.0, 18.0 * dt)
	var k: float = clampf(absf(_focus_duck_cur_db) / maxf(absf(_focus_duck_target_db), 0.5), 0.0, 1.0)
	var active_lpf: bool = k > 0.02
	var cutoff: float = lerpf(20000.0, _focus_duck_target_lpf, k)
	for bus_name in DRY_SUBMIX_BUSES:
		var bi: int = AudioServer.get_bus_index(bus_name)
		if bi < 0:
			continue
		_set_bus_linear(bus_name, sfx_volume_linear, _focus_duck_cur_db + _bus_trim_db(bus_name))
		var entry: Variant = _focus_lpfs.get(bus_name, null)
		if entry is Array and (entry as Array).size() == 2:
			var lpf := (entry as Array)[0] as AudioEffectLowPassFilter
			var fx_idx := int((entry as Array)[1])
			if lpf != null and fx_idx >= 0 and fx_idx < AudioServer.get_bus_effect_count(bi):
				AudioServer.set_bus_effect_enabled(bi, fx_idx, active_lpf)
				if active_lpf:
					lpf.cutoff_hz = cutoff
	_apply_music_bus_volume()


## Momentarily ducks the dry submixes + Music with a warm low-pass filter while keeping SFX_Force_Sub and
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
	_update_music_hpf(_adaptive_intensity)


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
	_update_music_hpf(_adaptive_intensity)


## Dynamic score high-pass: above combat intensity 1.0 the score bed glides up to an 80 Hz HPF so the
## stealth layer's sub-bass never masks Force impacts & footsteps.
func _update_music_hpf(intensity: float) -> void:
	if _music_hpf == null or _music_hpf_idx < 0:
		return
	var score_idx := AudioServer.get_bus_index("Music_Score")
	if score_idx < 0 or _music_hpf_idx >= AudioServer.get_bus_effect_count(score_idx):
		return
	var k := clampf((intensity - 1.0) / 0.5, 0.0, 1.0)
	var want := _adaptive_active and k > 0.01
	if want != _music_hpf_on:
		AudioServer.set_bus_effect_enabled(score_idx, _music_hpf_idx, want)
		_music_hpf_on = want
	if want:
		_music_hpf.cutoff_hz = lerpf(30.0, 80.0, k)


func is_music_hpf_active() -> bool:
	return _music_hpf_on


func stop_adaptive_score(fade_sec: float = 0.0) -> void:
	_adaptive_active = false
	_update_music_hpf(0.0)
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
# STREAM RESOLUTION (shuffled non-repeating variant bags + Phase 1B fallbacks)
# ==============================================================================

func get_stream(sfx_name: String) -> AudioStream:
	return _streams.get(sfx_name, null)


## True when `sfx_name` (or at least one variant of the alias pool) is loaded (no fallback).
func has_sfx(sfx_name: String) -> bool:
	if _streams.has(sfx_name):
		return true
	var avail: Variant = _variant_avail.get(sfx_name, null)
	return avail is PackedStringArray and not (avail as PackedStringArray).is_empty()


## Returns a guaranteed one-shot (LOOP_DISABLED) stream for pool playback without mutating `_streams`.
func get_oneshot_stream(sfx_name: String) -> AudioStream:
	return _resolve_oneshot_stream(_resolve_playback_stream(sfx_name))


## Shuffled non-repeating saber clash variant name ("saber_clash_1".."saber_clash_4").
func pick_saber_clash_sfx() -> String:
	var v := _next_shuffled_variant("saber_clash")
	return v if v != "" else str(SABER_CLASH_SFX[randi() % SABER_CLASH_SFX.size()])


func _rebuild_variant_availability() -> void:
	_variant_avail.clear()
	for key in SFX_VARIANTS.keys():
		var avail := PackedStringArray()
		for v in (SFX_VARIANTS[key] as Array):
			if _streams.has(str(v)):
				avail.append(str(v))
		_variant_avail[str(key)] = avail
	_shuffle_bags.clear()


## Shuffle-bag selection: every variant plays once per cycle in random order, never twice in a row.
func _next_shuffled_variant(pool_key: String) -> String:
	var avail_v: Variant = _variant_avail.get(pool_key, null)
	if not (avail_v is PackedStringArray):
		return ""
	var avail := avail_v as PackedStringArray
	if avail.is_empty():
		return ""
	_blaster_rr_idx[pool_key] = int(_blaster_rr_idx.get(pool_key, 0)) + 1
	if avail.size() == 1:
		return avail[0]
	var bag: Array = _shuffle_bags.get(pool_key, []) as Array
	var last := str(_shuffle_last.get(pool_key, ""))
	if bag.is_empty():
		for v in avail:
			bag.append(v)
		bag.shuffle()
		# We pop from the back: never let a new cycle start with the variant that just played.
		if str(bag[bag.size() - 1]) == last:
			var tmp: Variant = bag[0]
			bag[0] = bag[bag.size() - 1]
			bag[bag.size() - 1] = tmp
	var pick := str(bag.pop_back())
	_shuffle_bags[pool_key] = bag
	_shuffle_last[pool_key] = pick
	return pick


func _resolve_playback_stream(sfx_name: String) -> AudioStream:
	if SFX_VARIANTS.has(sfx_name):
		var vname := _next_shuffled_variant(sfx_name)
		if vname != "":
			var vstream: AudioStream = _streams.get(vname, null)
			if vstream != null:
				return vstream
	var direct: AudioStream = _streams.get(sfx_name, null)
	if direct == null and SFX_FALLBACKS.has(sfx_name):
		var fb := str(SFX_FALLBACKS[sfx_name])
		if fb != sfx_name:
			return _resolve_playback_stream(fb)
	return direct


func _get_loop_source_wav(sfx_name: String) -> AudioStreamWAV:
	var wav := _streams.get(sfx_name, null) as AudioStreamWAV
	if wav == null and SFX_FALLBACKS.has(sfx_name):
		wav = _streams.get(str(SFX_FALLBACKS[sfx_name]), null) as AudioStreamWAV
	return wav


# ==============================================================================
# MULTI-RAY OCCLUSION v2 + VR REAR-HEAD SPATIAL CUE
# ==============================================================================

func _active_map_is_venator() -> bool:
	var cfg: Node = get_node_or_null("/root/GameConfig")
	return cfg != null and ("active_map_id" in cfg) and str(cfg.get("active_map_id")) == "venator_hangar"


## Collider material class for occlusion ("column" / "stone" / "metal").
func _classify_occluder(col: Object) -> String:
	if col != null and col is Node:
		var n := col as Node
		for probe: Node in [n, n.get_parent()]:
			if probe == null:
				continue
			if probe.has_meta("acoustic_material"):
				var m := str(probe.get_meta("acoustic_material")).to_lower()
				if m == "marble":
					m = "stone"
				elif m == "bulkhead":
					m = "metal"
				elif m == "pillar":
					m = "column"
				if OCCLUSION_MATERIALS.has(m):
					return m
			if probe.is_in_group("acoustic_metal"):
				return "metal"
			if probe.is_in_group("acoustic_column"):
				return "column"
			var nm := String(probe.name).to_lower()
			if nm.contains("column") or nm.contains("pillar") or nm.contains("pilaster") or nm.contains("statue") \
					or nm.contains("balustrade") or nm.contains("railing") or nm.contains("colonnade"):
				return "column"
			if nm.contains("bulkhead") or nm.contains("hull") or nm.contains("metal") or nm.contains("steel") \
					or nm.contains("hatch") or nm.contains("blast_door") or nm.contains("blastdoor") or nm.contains("venator"):
				return "metal"
	if _active_map_is_venator():
		return "metal"
	return "stone"


## Casts 3-5 parallel rays (center + horizontal/vertical +-0.35 m) between listener and source.
## Returns {"ratio": 0..1, "db": attenuation, "cutoff_hz": low-pass, "material": class}.
func compute_occlusion(listener_pos: Vector3, src_pos: Vector3, ray_count: int = 5) -> Dictionary:
	var res := {"ratio": 0.0, "db": 0.0, "cutoff_hz": OPEN_CUTOFF_HZ, "material": "open"}
	var vp := get_viewport()
	if vp == null or _occlusion_query == null:
		return res
	var world := vp.find_world_3d()
	if world == null or world.direct_space_state == null:
		return res
	var to_src := src_pos - listener_pos
	if to_src.length_squared() < 0.01:
		return res
	var dir := to_src.normalized()
	var right := dir.cross(Vector3.UP)
	if right.length_squared() < 0.0001:
		right = Vector3.RIGHT
	right = right.normalized()
	var up := right.cross(dir).normalized()
	var offsets: Array[Vector3] = [Vector3.ZERO, right * OCCLUSION_RAY_OFFSET, -right * OCCLUSION_RAY_OFFSET, up * OCCLUSION_RAY_OFFSET, -up * OCCLUSION_RAY_OFFSET]
	var n := clampi(ray_count, 1, offsets.size())
	var space := world.direct_space_state
	var hits := 0
	var worst_rank := 0
	var worst_mat := "open"
	for i in n:
		var off: Vector3 = offsets[i]
		_occlusion_query.from = listener_pos + off
		_occlusion_query.to = src_pos + off
		var hit := space.intersect_ray(_occlusion_query)
		if hit.is_empty():
			continue
		hits += 1
		var col_v: Variant = hit.get("collider", null)
		var col: Object = col_v as Object if is_instance_valid(col_v) else null
		var mat := _classify_occluder(col)
		var rank := int((OCCLUSION_MATERIALS[mat] as Dictionary).get("rank", 2))
		if rank > worst_rank:
			worst_rank = rank
			worst_mat = mat
	if hits == 0:
		return res
	var ratio := float(hits) / float(n)
	var mat_cfg: Dictionary = OCCLUSION_MATERIALS[worst_mat]
	res["ratio"] = ratio
	res["material"] = worst_mat
	res["db"] = float(mat_cfg["db"]) * ratio
	res["cutoff_hz"] = exp(lerpf(log(OPEN_CUTOFF_HZ), log(float(mat_cfg["hz"])), ratio))
	return res


## 0..1 factor for sources behind the listener (cam_fwd . to_src < -0.15), smoothstepped.
func _rear_head_factor(cam: Camera3D, src_pos: Vector3) -> float:
	if cam == null:
		return 0.0
	var to_src := src_pos - cam.global_position
	if to_src.length_squared() < 0.25:
		return 0.0
	var d := (-cam.global_basis.z).dot(to_src.normalized())
	if d >= REAR_HEAD_DOT:
		return 0.0
	var t := clampf((REAR_HEAD_DOT - d) / 0.6, 0.0, 1.0)
	return t * t * (3.0 - 2.0 * t)


func _apply_rear_head_cutoff(cutoff_hz: float, behind_k: float) -> float:
	if behind_k <= 0.0:
		return cutoff_hz
	return lerpf(cutoff_hz, minf(cutoff_hz, REAR_HEAD_CUTOFF_HZ), behind_k)


## Public helper: applies the VR rear-head 4 kHz low-pass cue for an arbitrary 3D world emitter
## (e.g. moving Doppler BlasterBolt whiz-by players).
func apply_rear_head_cutoff_for_pos(base_cutoff_hz: float, src_pos: Vector3) -> float:
	var cam := _get_listener_camera()
	if cam == null:
		return base_cutoff_hz
	return _apply_rear_head_cutoff(base_cutoff_hz, _rear_head_factor(cam, src_pos))


func _get_listener_camera() -> Camera3D:
	var vp := get_viewport()
	var cam := vp.get_camera_3d() if vp != null else null
	if cam != null and cam.is_inside_tree():
		return cam
	return null


## Registers a looping 3D player for smoothed 10 Hz occlusion + rear-head filtering.
## `self_managed_volume` = the owner writes volume_db every frame and adds
## `get_spatial_loop_occlusion_db(player)` itself (e.g. lightsaber hums).
func register_spatial_loop(player: AudioStreamPlayer3D, self_managed_volume: bool = false) -> void:
	if player == null or not is_instance_valid(player) or DisplayServer.get_name() == "headless":
		return
	_spatial_loops[player.get_instance_id()] = {
		"player": player,
		"self_managed": self_managed_volume,
		"base_cut": player.attenuation_filter_cutoff_hz,
		"cur_db": 0.0,
		"cur_cut": player.attenuation_filter_cutoff_hz,
		"applied": 0.0,
		"expected": player.volume_db,
	}


func unregister_spatial_loop(player: AudioStreamPlayer3D) -> void:
	if player == null:
		return
	_spatial_loops.erase(player.get_instance_id())


func get_spatial_loop_occlusion_db(player: AudioStreamPlayer3D) -> float:
	if player == null:
		return 0.0
	var st: Variant = _spatial_loops.get(player.get_instance_id(), null)
	if st is Dictionary:
		return float((st as Dictionary).get("cur_db", 0.0))
	return 0.0


func _tick_spatial_loops() -> void:
	if _spatial_loops.is_empty() or DisplayServer.get_name() == "headless":
		return
	var cam := _get_listener_camera()
	var lpos := cam.global_position if cam != null else Vector3.ZERO
	var processed := 0
	for id in _spatial_loops.keys():
		var st: Dictionary = _spatial_loops[id]
		var p_v: Variant = st.get("player", null)
		if not is_instance_valid(p_v):
			_spatial_loops.erase(id)
			continue
		var p := p_v as AudioStreamPlayer3D
		if p == null or not p.is_inside_tree() or not p.playing:
			continue
		if processed >= LOOP_OCCLUSION_MAX_PER_TICK:
			break
		var target_db := 0.0
		var base_cut := float(st["base_cut"])
		var target_cut := base_cut
		if cam != null:
			var spos := p.global_position
			var d := lpos.distance_to(spos)
			if d > p.max_distance + 2.0:
				continue
			processed += 1
			if d > 1.5:
				var occ := compute_occlusion(lpos, spos, 3)
				target_db = float(occ["db"])
				if float(occ["ratio"]) > 0.0:
					target_cut = minf(base_cut, float(occ["cutoff_hz"]))
			target_cut = _apply_rear_head_cutoff(target_cut, _rear_head_factor(cam, spos))
		var cur_db := lerpf(float(st["cur_db"]), target_db, 0.45)
		var cur_cut := exp(lerpf(log(maxf(float(st["cur_cut"]), 20.0)), log(maxf(target_cut, 20.0)), 0.45))
		st["cur_db"] = cur_db
		st["cur_cut"] = cur_cut
		p.attenuation_filter_cutoff_hz = cur_cut
		if not bool(st["self_managed"]):
			var vol_now := p.volume_db
			var base_vol := vol_now - float(st["applied"]) if absf(vol_now - float(st["expected"])) < 0.001 else vol_now
			p.volume_db = base_vol + cur_db
			st["applied"] = cur_db
			st["expected"] = p.volume_db


# ==============================================================================
# 3D PLAYBACK
# ==============================================================================

func _is_blaster_shot(sfx_name: String) -> bool:
	return BLASTER_VARIANTS.has(sfx_name) or sfx_name.begins_with("blaster_dc")


func _is_footstep_like(sfx_name: String) -> bool:
	return sfx_name.begins_with("footstep") or sfx_name.begins_with("trooper_armor_rattle") or sfx_name.begins_with("robe_fabric_whoosh")


func _dist_atten_db(d: float, unit: float) -> float:
	if d <= 0.0:
		return 0.0
	return linear_to_db(1.0 + d / maxf(unit, 0.1))


func _voice_audibility(i: int, d: float) -> float:
	return _voice_vol[i] - _dist_atten_db(d, _voice_unit[i])


func play_sfx_3d(sfx_name: String, world_pos: Vector3, volume_db: float = 0.0, pitch_var: float = 0.06, pitch_scale: float = 1.0) -> void:
	play_3d(sfx_name, world_pos, volume_db, pitch_var, pitch_scale)


func play_3d(sfx_name: String, world_pos: Vector3, volume_db: float = 0.0, pitch_var: float = 0.06, pitch_scale: float = 1.0) -> void:
	_play_3d_ex(sfx_name, world_pos, volume_db, pitch_var, pitch_scale, "", Vector3.ZERO)


## Explicit directional weapon shot (muzzle forward = `muzzle_dir`) for callers that know their aim.
func play_weapon_shot(sfx_name: String, muzzle_pos: Vector3, muzzle_dir: Vector3, volume_db: float = -3.0, pitch_var: float = 0.025, pitch_scale: float = 1.0) -> void:
	_play_3d_ex(sfx_name, muzzle_pos, volume_db, pitch_var, pitch_scale, "", muzzle_dir)


## Registers a fresh bolt's muzzle origin + direction so the matching shot SFX (played right after the
## bolt spawns) gets real emission-cone directivity without touching character scripts.
func register_muzzle_hint(origin: Vector3, dir: Vector3) -> void:
	if DisplayServer.get_name() == "headless" or dir.length_squared() < 0.0001:
		return
	_muzzle_hints.append([origin, dir.normalized(), Time.get_ticks_msec()])
	while _muzzle_hints.size() > MUZZLE_HINT_MAX:
		_muzzle_hints.pop_front()


func _consume_muzzle_hint(pos: Vector3) -> Vector3:
	var now := Time.get_ticks_msec()
	for i in range(_muzzle_hints.size() - 1, -1, -1):
		var h: Array = _muzzle_hints[i]
		if now - int(h[2]) > MUZZLE_HINT_TTL_MSEC:
			continue
		if (h[0] as Vector3).distance_squared_to(pos) <= 0.36:
			_muzzle_hints.remove_at(i)
			return h[1] as Vector3
	return Vector3.ZERO


## Core pooled 3D playback. Returns the voice index or -1 when dropped/culled.
func _play_3d_ex(sfx_name: String, world_pos: Vector3, volume_db: float, pitch_var: float, pitch_scale: float, bus_override: String, emit_dir: Vector3) -> int:
	if DisplayServer.get_name() == "headless" or _pool_3d.is_empty():
		return -1
	var stream: AudioStream = _resolve_oneshot_stream(_resolve_playback_stream(sfx_name))
	if stream == null:
		return -1
	var is_blaster: bool = _is_blaster_shot(sfx_name)
	var is_echoing: bool = ECHOING_COMBAT_SFX.has(sfx_name) or is_blaster
	var is_footstep: bool = _is_footstep_like(sfx_name)
	var is_comm: bool = sfx_name.begins_with("clone_comm_") or sfx_name.begins_with("clone_pain") or sfx_name.begins_with("clone_death")
	var is_whiz: bool = sfx_name.begins_with("blaster_whiz")
	var is_pop: bool = sfx_name == "blaster_distant_pop"
	var max_d := DIRECT_MAX_DISTANCE if (is_echoing or is_pop) else (FOOTSTEP_MAX_DISTANCE if is_footstep else LOCAL_MAX_DISTANCE)
	var dist := 0.0
	var has_listener := false
	var listener_pos := Vector3.ZERO
	var occ_ratio := 0.0
	var occ_db := 0.0
	var occ_cut := OPEN_CUTOFF_HZ
	var behind_k := 0.0
	var cam := _get_listener_camera()
	if cam != null:
		has_listener = true
		listener_pos = cam.global_position
		dist = listener_pos.distance_to(world_pos)
		# Distance culling: never burn a voice on a sound nobody can hear.
		if dist > max_d:
			return -1
		if dist > 1.5 and (is_echoing or is_footstep or is_comm or is_whiz):
			var occ := compute_occlusion(listener_pos, world_pos, 5 if is_echoing else 3)
			occ_ratio = float(occ["ratio"])
			occ_db = float(occ["db"])
			occ_cut = float(occ["cutoff_hz"])
		behind_k = _rear_head_factor(cam, world_pos)

	var target_bus: String = bus_override if bus_override != "" else _resolve_bus_for_sfx(sfx_name)
	var unit := 11.5 if (is_echoing or is_pop) else (FOOTSTEP_UNIT_SIZE if is_footstep else 6.0)
	var eff_vol := volume_db + occ_db
	# Distant battlefield crossfade: far shots thin out while the dedicated distant pop takes over.
	var pop_k := 0.0
	if is_blaster and has_listener and dist > BLASTER_DISTANT_POP_MIN_DIST and _streams.has("blaster_distant_pop"):
		pop_k = clampf((dist - BLASTER_DISTANT_POP_MIN_DIST) / (BLASTER_DISTANT_POP_FULL_DIST - BLASTER_DISTANT_POP_MIN_DIST), 0.0, 1.0)
		eff_vol -= lerpf(1.5, 7.0, pop_k)
	var new_score := eff_vol - _dist_atten_db(dist, unit)

	var prio := get_sound_priority(sfx_name)
	var idx := _acquire_voice(sfx_name, prio, dist, listener_pos, has_listener, new_score)
	if idx < 0:
		return -1
	var p: AudioStreamPlayer3D = _pool_3d[idx]
	p.stop()
	p.global_position = world_pos
	p.stream = stream
	p.bus = target_bus
	# Muzzle directivity for gunfire (never on the listener's own weapon: < 4 m).
	var shot_dir := emit_dir
	if is_blaster and shot_dir == Vector3.ZERO:
		shot_dir = _consume_muzzle_hint(world_pos)
	if shot_dir.length_squared() > 0.0001 and (not has_listener or dist > MUZZLE_EMISSION_MIN_DIST):
		var fwd := shot_dir.normalized()
		var up_ref := Vector3.UP if absf(fwd.y) < 0.98 else Vector3.RIGHT
		p.global_transform = Transform3D(Basis.looking_at(fwd, up_ref), world_pos)
		p.emission_angle_enabled = true
		p.emission_angle_degrees = MUZZLE_EMISSION_DEGREES
		p.emission_angle_filter_attenuation_db = MUZZLE_EMISSION_FILTER_DB
	else:
		p.emission_angle_enabled = false
	# Reverb sends: echoing combat SFX incl. blasters (re-enabled); never the Force sub-bass bus.
	p.area_mask = REVERB_AREA_LAYER if (is_echoing and target_bus != "SFX_Force_Sub") else 0
	p.max_distance = max_d
	p.unit_size = unit
	p.volume_db = eff_vol
	var cut := OPEN_CUTOFF_HZ if occ_ratio <= 0.0 else occ_cut
	p.attenuation_filter_cutoff_hz = _apply_rear_head_cutoff(cut, behind_k)
	p.attenuation_filter_db = -22.0 if (occ_ratio > 0.0 or behind_k > 0.05) else -14.0
	var eff_pitch_var := minf(pitch_var, 0.025) if is_blaster else pitch_var
	var min_pitch := FORCE_MIN_PITCH if sfx_name.begins_with("force_") else 0.05
	p.pitch_scale = maxf(min_pitch, pitch_scale * (1.0 + randf_range(-eff_pitch_var, eff_pitch_var)))
	_voice_name[idx] = sfx_name
	_voice_prio[idx] = prio
	_voice_vol[idx] = eff_vol
	_voice_unit[idx] = unit
	p.play()

	if is_blaster:
		_layer_blaster_tail(world_pos, volume_db, occ_db)
		if pop_k > 0.0:
			_play_3d_ex("blaster_distant_pop", world_pos, volume_db + lerpf(-8.0, -1.0, pop_k) + occ_db * 0.5, 0.04, pitch_scale, "", Vector3.ZERO)

	var occluded := occ_ratio >= 0.5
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
	return idx


## Zone-specific blaster tail key for a shot position ("blaster_tail_temple" / "_venator" / "_exterior").
func get_blaster_tail_key(world_pos: Vector3) -> String:
	if _reverb_preset == "venator" or _active_map_is_venator():
		return "blaster_tail_venator"
	if _reverb_preset == "grand_hall" and get_acoustic_bus_for_position(world_pos) == "SFX_Exterior":
		return "blaster_tail_exterior"
	return "blaster_tail_temple"


func _layer_blaster_tail(world_pos: Vector3, shot_db: float, occ_db: float) -> void:
	if _tail_pool.is_empty():
		return
	var now := Time.get_ticks_msec()
	if now - _last_tail_msec < BLASTER_TAIL_MIN_INTERVAL_MSEC:
		return
	var st: AudioStream = _resolve_oneshot_stream(_streams.get(get_blaster_tail_key(world_pos), null) as AudioStream)
	if st == null:
		return
	var tp: AudioStreamPlayer3D = null
	for cand in _tail_pool:
		if not cand.playing:
			tp = cand
			break
	if tp == null:
		return # max 4 concurrent tails
	_last_tail_msec = now
	tp.global_position = world_pos
	tp.stream = st
	tp.bus = "SFX_Reverb"
	# Room tails diffract around occluders: only a third of the direct occlusion applies.
	tp.volume_db = shot_db + BLASTER_TAIL_REL_DB + occ_db * 0.35
	tp.pitch_scale = randf_range(0.97, 1.03)
	tp.play()


func get_active_blaster_tail_count() -> int:
	var c := 0
	for tp in _tail_pool:
		if tp.playing:
			c += 1
	return c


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
## Variant pools are shuffled non-repeating bags (no fixed cyclic round-robin).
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


## Layered Clone Trooper footstep on SFX_Foley: shuffled heel strike + 25-45 ms delayed toe roll +
## subtle armor rattle every ~3rd step. Falls back to `play_surface_footstep` if the stems are missing.
func play_trooper_footstep_layered(pos: Vector3, surface: String = "", is_sprinting: bool = false, is_player: bool = false) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var surf := surface if surface != "" else detect_floor_surface(pos)
	var base := -16.0 + FOOTSTEP_GLOBAL_ATTEN_DB + (2.5 if is_sprinting else 0.0) - (1.5 if is_player else 0.0)
	if surf == "water" or not has_sfx("footstep_trooper_heel"):
		play_surface_footstep("trooper", pos, surf, -16.0 + (2.5 if is_sprinting else 0.0) - (1.5 if is_player else 0.0), 0.08)
		return
	if surf == "carpet":
		base -= 2.5
	var pitch := randf_range(0.97, 1.03) * (1.03 if is_sprinting else 1.0)
	play_3d("footstep_trooper_heel", pos, base, 0.035, pitch)
	if surf == "metal":
		play_3d("footstep_metal", pos, base - 5.0, 0.05, 0.96)
	if has_sfx("footstep_trooper_toe"):
		var tree := get_tree()
		if tree != null:
			var delay := randf_range(0.025, 0.045) * (0.8 if is_sprinting else 1.0)
			var toe_db := base - (2.0 if surf == "carpet" else 3.0)
			tree.create_timer(delay, false).timeout.connect(func():
				play_3d("footstep_trooper_toe", pos, toe_db, 0.045, pitch)
			)
	_trooper_step_count += 1
	if _trooper_step_count >= _next_rattle_step:
		_trooper_step_count = 0
		_next_rattle_step = randi_range(2, 4)
		if has_sfx("trooper_armor_rattle"):
			play_3d("trooper_armor_rattle", pos + Vector3(0.0, 0.9, 0.0), base - (2.0 if is_sprinting else 4.0), 0.06, randf_range(0.96, 1.04))


## Jedi robe fabric whoosh on SFX_Foley (velocity-scaled, cooldown-limited). Intended caller:
## RobeClothModifier (Phase 2) with intensity = normalized cloth/limb velocity 0..1.
func play_robe_whoosh(pos: Vector3, intensity: float) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var k := clampf(intensity, 0.0, 1.0)
	if k < 0.08 or not has_sfx("robe_fabric_whoosh"):
		return
	var now := Time.get_ticks_msec()
	if now - _last_robe_whoosh_msec < ROBE_WHOOSH_COOLDOWN_MSEC:
		return
	_last_robe_whoosh_msec = now
	play_3d("robe_fabric_whoosh", pos, lerpf(-26.0, -13.0, k), 0.05, lerpf(0.95, 1.07, k))


## Clone comms on SFX_VO: friendly = crisp 2D helmet radio, enemy = 3D directional (occluded) speech.
## `key` accepts "spotted" or the full "clone_comm_spotted" (also "clone_pain" / "clone_death" pools).
func play_clone_comm(key: String, pos: Vector3, is_friendly: bool) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var k := key.strip_edges()
	if not k.begins_with("clone_"):
		k = "clone_comm_%s" % k
	if not has_sfx(k):
		return
	if is_friendly:
		var now := Time.get_ticks_msec()
		if now - int(_last_comm_msec.get(k, -100000)) < FRIENDLY_COMM_COOLDOWN_MSEC:
			return
		_last_comm_msec[k] = now
		var stream: AudioStream = _resolve_oneshot_stream(_resolve_playback_stream(k))
		if stream == null or _player_2d_vo == null:
			return
		_player_2d_vo.stream = stream
		_player_2d_vo.volume_db = -6.0
		_player_2d_vo.pitch_scale = randf_range(0.985, 1.015)
		_player_2d_vo.play()
	else:
		play_3d(k, pos, -3.0, 0.04)


## Subtle mechanical post-overheat thermal tick loop (no chimes) attached to `parent_node`.
## Returns the looping player (auto-fades & frees) or null when the tick stem is missing (soft click fallback).
func play_thermal_cooling_ticks(parent_node: Node3D, duration_sec: float = 1.6, volume_db: float = -17.0) -> AudioStreamPlayer3D:
	if DisplayServer.get_name() == "headless" or parent_node == null or not is_instance_valid(parent_node):
		return null
	var dur := maxf(duration_sec, 0.3)
	var p := create_looping_player_3d("blaster_thermal_tick", parent_node, volume_db, 2.2, 14.0)
	if p != null:
		p.play()
		var p_id := p.get_instance_id()
		var tw := p.create_tween()
		tw.tween_interval(dur * 0.55)
		tw.tween_property(p, "volume_db", -48.0, dur * 0.45)
		tw.tween_callback(func():
			var obj := instance_from_id(p_id)
			if obj != null and is_instance_valid(obj) and obj is AudioStreamPlayer3D:
				unregister_spatial_loop(obj as AudioStreamPlayer3D)
				(obj as AudioStreamPlayer3D).queue_free()
		)
		return p
	var tree := get_tree()
	if tree == null:
		return null
	var parent_id := parent_node.get_instance_id()
	var delays := [0.0, 0.24, 0.52, 0.88]
	for i in delays.size():
		var step_db := volume_db - 4.0 - float(i) * 1.5
		tree.create_timer(float(delays[i]) * dur / 1.6, false).timeout.connect(func():
			var pobj := instance_from_id(parent_id)
			if pobj != null and is_instance_valid(pobj) and pobj is Node3D and (pobj as Node3D).is_inside_tree():
				play_3d("flashlight_click", (pobj as Node3D).global_position, step_db, 0.05, 0.9)
		)
	return null


## Force power playback: remote users play a normal 3D impact (pitch clamped >= 0.85).
## For the LOCAL player, the 3D world layer keeps spatial presence on SFX_Direct while the deep
## sub-bass weight plays 2D mono on SFX_Force_Sub (triggering the sidechain ducking).
func play_force_layered(sfx_name: String, world_pos: Vector3, volume_db: float = -2.0, pitch_var: float = 0.05, pitch_scale: float = 1.0, is_local_player: bool = false) -> void:
	var pitch := maxf(pitch_scale, FORCE_MIN_PITCH)
	if not is_local_player or not sfx_name.begins_with("force_"):
		play_3d(sfx_name, world_pos, volume_db, pitch_var, pitch)
		return
	_play_3d_ex(sfx_name, world_pos, volume_db - 4.5, pitch_var, pitch, "SFX_Direct", Vector3.ZERO)
	play_force_sub_2d(sfx_name, volume_db - 1.5, pitch)


## 2D mono Force sub-bass layer on SFX_Force_Sub (round-robin over 3 players).
func play_force_sub_2d(sfx_name: String, volume_db: float = -3.0, pitch_scale: float = 1.0) -> void:
	if DisplayServer.get_name() == "headless" or _force_sub_pool.is_empty():
		return
	var stream: AudioStream = _resolve_oneshot_stream(_resolve_playback_stream(sfx_name))
	if stream == null:
		return
	var fp := _force_sub_pool[_force_sub_idx]
	_force_sub_idx = (_force_sub_idx + 1) % _force_sub_pool.size()
	fp.stop()
	fp.stream = stream
	fp.volume_db = volume_db
	fp.pitch_scale = maxf(pitch_scale, FORCE_MIN_PITCH)
	fp.play()


## Voice allocation: per-sound cap -> first idle -> lowest priority -> least audible.
## A same-priority voice is only stolen when it is farther AND less audible than the incoming sound
## (audibility = effective_db - distance_atten_db - occlusion_db). Returns -1 to drop the new sound.
func _acquire_voice(sfx_name: String, prio: int, new_dist: float, listener_pos: Vector3, has_listener: bool, new_score: float = 0.0) -> int:
	var n := _pool_3d.size()
	var cap := int(SOUND_CAPS.get(sfx_name, 0))
	if cap > 0:
		var same := 0
		var weak_idx := -1
		var weak_score := INF
		var weak_d := 0.0
		for i in n:
			var vp3 := _pool_3d[i]
			if not vp3.playing or _voice_name[i] != sfx_name:
				continue
			same += 1
			var d := vp3.global_position.distance_to(listener_pos) if has_listener else 0.0
			var sc := _voice_audibility(i, d)
			if sc < weak_score:
				weak_score = sc
				weak_idx = i
				weak_d = d
		if same >= cap:
			if weak_idx >= 0 and (not has_listener or (weak_d >= new_dist and weak_score <= new_score)):
				return weak_idx
			return -1
	for k in n:
		var j := (_pool_idx + k) % n
		if not _pool_3d[j].playing:
			_pool_idx = (j + 1) % n
			return j
	var best := -1
	var best_p := 1 << 30
	var best_score := INF
	var best_d := -1.0
	for i in n:
		var pr := _voice_prio[i]
		if pr > prio:
			continue
		var d2 := _pool_3d[i].global_position.distance_to(listener_pos) if has_listener else 0.0
		var sc2 := _voice_audibility(i, d2) if has_listener else -d2
		if pr < best_p or (pr == best_p and sc2 < best_score):
			best = i
			best_p = pr
			best_score = sc2
			best_d = d2
	if best < 0:
		return -1
	if best_p < prio or not has_listener:
		return best
	# Same priority: NEVER steal a voice that is closer or more audible than the incoming sound.
	if best_d > new_dist and best_score < new_score:
		return best
	return -1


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


func _make_loop_from_wav(wav: AudioStreamWAV) -> AudioStreamWAV:
	if wav == null:
		return null
	var looped := wav.duplicate() as AudioStreamWAV
	if looped == null:
		return null
	var bytes_per_sample := 2 if looped.format == AudioStreamWAV.FORMAT_16_BITS else 1
	var channels := 2 if looped.stereo else 1
	var frames := looped.data.size() / maxi(1, bytes_per_sample * channels)
	if frames <= 0:
		return null
	looped.loop_mode = AudioStreamWAV.LOOP_FORWARD
	looped.loop_begin = 0
	looped.loop_end = frames
	return looped


## Creates a looping 3D player for a registered SFX (saber hum / scrape, Force loops, ambient emitters)
## parented to `parent`, routed by name (loops -> SFX_Loops) and registered for 10 Hz occlusion.
## Missing Phase 1B stems transparently use `SFX_FALLBACKS`. Returns null in headless mode or if missing.
func create_looping_player_3d(sfx_name: String, parent: Node, volume_db: float = 0.0, unit_size: float = 5.0, max_distance: float = 38.0) -> AudioStreamPlayer3D:
	if DisplayServer.get_name() == "headless" or parent == null:
		return null
	var looped := _make_loop_from_wav(_get_loop_source_wav(sfx_name))
	if looped == null:
		return null
	var p := AudioStreamPlayer3D.new()
	p.name = "Loop_%s" % sfx_name
	p.stream = looped
	p.volume_db = volume_db
	p.unit_size = unit_size
	p.max_distance = max_distance
	p.bus = _resolve_bus_for_sfx(sfx_name)
	p.area_mask = 0
	parent.add_child(p)
	register_spatial_loop(p, false)
	return p


## Creates a sample-accurate looping 2D ambient player (stereo beds / room tone) routed by name
## (ambient -> SFX_Loops, respects the user SFX volume slider).
func create_looping_player_2d(sfx_name: String, parent: Node, volume_db: float = -16.0) -> AudioStreamPlayer:
	if DisplayServer.get_name() == "headless" or parent == null:
		return null
	var looped := _make_loop_from_wav(_get_loop_source_wav(sfx_name))
	if looped == null:
		return null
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
	elif target_bus == "SFX_VO" and _player_2d_vo != null:
		pl = _player_2d_vo
	pl.stream = stream
	pl.volume_db = volume_db
	var ui_pitch := pitch_scale
	if sfx_name == "flashlight_click" and absf(pitch_scale - 1.0) < 0.001:
		ui_pitch = randf_range(0.975, 1.025)
	var min_p := FORCE_MIN_PITCH if sfx_name.begins_with("force_") else 0.25
	pl.pitch_scale = maxf(min_p, ui_pitch)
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


## Plays a victory/event stinger on its own player (Music bus) and ducks the score bed
## (Music_Score) by 10 dB underneath it.
func play_stinger(sfx_name: String, volume_db: float = 0.0) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var stream: AudioStream = _resolve_oneshot_stream(_streams.get(sfx_name, null) as AudioStream)
	if stream == null:
		return
	_stinger_player.stop()
	_stinger_player.stream = stream
	_stinger_player.bus = "Music"
	_stinger_player.volume_db = volume_db
	_stinger_player.play()
	var hold := maxf(0.2, stream.get_length() - 0.4)
	if _duck_tween != null and _duck_tween.is_valid():
		_duck_tween.kill()
	_duck_tween = _make_unpausable_tween()
	_duck_tween.tween_method(_set_duck_db, _duck_db, STINGER_DUCK_DB, 0.12)
	_duck_tween.tween_interval(hold)
	_duck_tween.tween_method(_set_duck_db, STINGER_DUCK_DB, 0.0, 0.8)


## Alias kept for audit naming.
func play_victory_stinger(sfx_name: String = "victory_jedi", volume_db: float = 0.0) -> void:
	play_stinger(sfx_name, volume_db)


# ==============================================================================
# AI HEARING
# ==============================================================================

## Broadcasts a gameplay noise event (AI hearing). `source_team` = team that made the noise.
func report_noise(pos: Vector3, radius: float, source_team: String = "") -> void:
	if radius <= 0.0:
		return
	noise_reported.emit(pos, radius, source_team)
