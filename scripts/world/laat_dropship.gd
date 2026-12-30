class_name LaatDropship
extends Node3D
## Republic LAAT/i Gunship dropship controller for Order 66: Fall of the Temple (v1.12.0).
##
## Self-contained cinematic insertion controller with cubic Hermite spline flight,
## curvature-driven banking, sliding troop-bay doors, twin volumetric nose searchlights,
## repulsor downdraft ash/dust ring, warm amber cabin light, immediate diagonal blast-off
## extraction (with optional overwatch cover fire), dynamic 3D turbine audio, and proximity rumble.
##
## Strictly HUD-free, zero per-frame heap allocations in _process, Quest 3 mobile-ready,
## and 100% deterministic in headless verification mode.

signal phase_changed(new_phase: int)
signal trooper_deploy_requested(world_pos: Vector3, launch_vel: Vector3, yaw: float, slot_index: int, side: String)
signal mission_completed(dropship: Node3D)

enum Phase {
	IDLE_PARKED,
	APPROACH,
	FLARE_HOVER,
	DOORS_OPEN_AND_DROP,
	OVERWATCH_COVER_FIRE,
	EXTRACT_ASCENT,
	FINISHED,
}

# ==============================================================================
# ASSET & CONTRACT CONSTANTS
# ==============================================================================

const LAAT_GLB_PATH: String = "res://assets/environment/props/laat_gunship.glb"
const BLASTER_BOLT_SCRIPT_PATH: String = "res://scripts/combat/blaster_bolt.gd"
const SMOKE_SHADER_PATH: String = "res://assets/shaders/volumetric_smoke_particle.gdshader"

const DOOR_SLIDE_BACK_Z: float = 2.65
const DOOR_SLIDE_OUT_X: float = 0.32

# Phase timing constants (seconds)
const APPROACH_DURATION: float = 3.5
const FLARE_HOVER_DURATION: float = 1.35
const DOOR_OPEN_DURATION: float = 0.70
const TROOPER_DROP_INTERVAL: float = 0.34
const DOOR_DROP_CLEAR_TAIL: float = 0.30
const OVERWATCH_DURATION: float = 2.05
const OVERWATCH_BURST_COUNT: int = 3
const OVERWATCH_FIRST_BURST_TIME: float = 0.72
const OVERWATCH_BURST_INTERVAL: float = 0.38
const OVERWATCH_LIFT_Y: float = 3.6
const EXTRACT_DURATION: float = 3.00
const DOOR_CLOSE_DURATION: float = 0.55

# Flight dynamics
const APPROACH_ENTRY_Y_OFFSET: float = 2.4
const MAX_BANK_DEG: float = 24.0
const FLARE_PITCH_DEG: float = 13.0
const HOVER_BASE_PITCH_DEG: float = -1.5
const SHOWCASE_HOVER_PITCH_DEG: float = -1.5
const HOVER_BOB_AMP: float = 0.14
const HOVER_ATTITUDE_DEG: float = 1.8
const APPROACH_FLYBY_SFX_T: float = 0.42
const EXTRACT_FLYBY_SFX_T: float = 0.15
const EXTRACT_THRUST_DIP_PITCH_DEG: float = -9.5
const EXTRACT_CLIMB_PITCH_MIN_DEG: float = 10.5
const EXTRACT_CLIMB_PITCH_MAX_DEG: float = 14.5
const EARLY_EXTRACT_SAMPLE_SEC: float = 0.60
const MAX_SIM_SUBSTEP: float = 0.05

# Trooper egress vector components (GLB nose = -Z, port = -X, starboard = +X)
const DEPLOY_LATERAL_SPEED: float = 5.2
const DEPLOY_FORWARD_SPEED: float = 0.55
const DEPLOY_BOTH_FORWARD_SPEED: float = 1.4
const DEPLOY_VERTICAL_SPEED: float = -0.45
const DEPLOY_DOOR_Z_STAGGER := [-1.55, -0.95, -0.35, 0.25, 0.85, 1.45]

# Cover fire parameters
const COVER_FIRE_MAX_RANGE: float = 65.0
const COVER_FIRE_TERRACE_MIN_Z: float = 22.0
const COVER_FIRE_FALLBACK_L: Vector3 = Vector3(-3.5, 1.8, 37.0)
const COVER_FIRE_FALLBACK_R: Vector3 = Vector3(3.5, 1.8, 37.0)
const LAAT_LASER_COLOR: Color = Color(0.24, 1.0, 0.36)
const LAAT_BOLT_SPEED: float = 54.0
const LAAT_BOLT_DAMAGE: float = 14.0
const LAAT_BOLT_LIFETIME: float = 2.4
const MUZZLE_FLASH_DURATION: float = 0.15

# Lighting, VFX, audio & camera trauma
const SEARCHLIGHT_COLOR: Color = Color(0.90, 0.96, 1.0)
const SEARCHLIGHT_RANGE: float = 54.0
const SEARCHLIGHT_ANGLE_DEG: float = 21.0
const SEARCHLIGHT_ENERGY_PC: float = 24.0
const SEARCHLIGHT_ENERGY_MOBILE: float = 13.0
const SEARCHLIGHT_CONE_LENGTH: float = 26.0
const SEARCHLIGHT_CONE_NEAR_R: float = 0.14
const SEARCHLIGHT_CONE_FAR_R: float = 3.2

const CABIN_LIGHT_COLOR: Color = Color(1.0, 0.68, 0.32)
const CABIN_LIGHT_RANGE: float = 8.5
const CABIN_LIGHT_MAX_ENERGY: float = 4.2

const REPULSOR_ACTIVE_ALTITUDE: float = 12.0
const REPULSOR_PARTICLES_PC: int = 36
const REPULSOR_PARTICLES_MOBILE: int = 16
const DROP_PUFF_PARTICLES_PC: int = 16
const DROP_PUFF_PARTICLES_MOBILE: int = 8

const CAMERA_RUMBLE_RADIUS: float = 26.0
const CAMERA_RUMBLE_PULSE_INTERVAL: float = 0.11

const ENGINE_PITCH_MIN: float = 0.88
const ENGINE_PITCH_MAX: float = 1.36
const ENGINE_ACTIVE_VOLUME_DB: float = -3.0
const ENGINE_PARKED_VOLUME_DB: float = -18.0
const ENGINE_UNIT_SIZE: float = 22.0
const ENGINE_MAX_DISTANCE: float = 180.0

# Fallback local offsets if any marker node is missing from the GLB (nose = -Z)
const FALLBACK_DOOR_LEFT: Vector3 = Vector3(-1.95, 1.65, 0.25)
const FALLBACK_DOOR_RIGHT: Vector3 = Vector3(1.95, 1.65, 0.25)
const FALLBACK_ENGINE_L: Vector3 = Vector3(-1.45, 3.85, 3.20)
const FALLBACK_ENGINE_R: Vector3 = Vector3(1.45, 3.85, 3.20)
const FALLBACK_SEARCHLIGHT_L: Vector3 = Vector3(-1.15, 1.55, -5.60)
const FALLBACK_SEARCHLIGHT_R: Vector3 = Vector3(1.15, 1.55, -5.60)
const FALLBACK_TURRET_L: Vector3 = Vector3(-1.65, 1.25, -6.10)
const FALLBACK_TURRET_R: Vector3 = Vector3(1.65, 1.25, -6.10)
const FALLBACK_BAY_DROP_LEFT: Vector3 = Vector3(-2.15, 0.85, 0.20)
const FALLBACK_BAY_DROP_RIGHT: Vector3 = Vector3(2.15, 0.85, 0.20)
const FALLBACK_CABIN_LIGHT: Vector3 = Vector3(0.0, 2.35, 0.20)
const FALLBACK_REPULSOR_CENTER: Vector3 = Vector3(0.0, 0.35, 0.0)

const VOLUMETRIC_BEAM_SHADER_CODE: String = """
shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_disabled, shadows_disabled;

uniform sampler2D depth_tex : hint_depth_texture, filter_linear;
uniform vec4 beam_color : source_color = vec4(0.90, 0.96, 1.0, 1.0);
uniform float intensity : hint_range(0.0, 2.5) = 0.14;

void fragment() {
	float v = clamp(UV.y, 0.0, 1.0);
	float ndotv = abs(dot(normalize(NORMAL), normalize(VIEW)));
	float edge_fade = pow(clamp(ndotv, 0.0, 1.0), 2.5);
	float near_fade = smoothstep(0.0, 0.055, v);
	float far_fade = pow(1.0 - v, 2.0);
	float dust = 0.88 + 0.12 * sin(UV.x * 18.84955 + TIME * 0.65) * sin(v * 11.0 - TIME * 1.35);
	float lens_hot = exp(-v * 18.0) * 0.25;
	// Soft-depth fade prevents hard geometric intersection lines against the wet stone Terrace.
	float raw_d = texture(depth_tex, SCREEN_UV).r;
	vec3 ndc_scene = vec3(SCREEN_UV * 2.0 - 1.0, raw_d);
	vec4 view_scene = INV_PROJECTION_MATRIX * vec4(ndc_scene, 1.0);
	view_scene.xyz /= view_scene.w;
	float linear_scene = -view_scene.z;
	float linear_frag = -VERTEX.z;
	float soft_depth = clamp((linear_scene - linear_frag) * 0.42, 0.0, 1.0);
	float alpha = (near_fade * far_fade * edge_fade * dust + lens_hot * edge_fade) * intensity * soft_depth;
	ALBEDO = beam_color.rgb * (1.20 + lens_hot * 1.3);
	ALPHA = clamp(alpha, 0.0, 0.65);
}
"""

# ==============================================================================
# STATIC SHARED CACHES
# ==============================================================================

static var _cached_scene: PackedScene = null
static var _cached_bolt_script: Script = null
static var _cached_smoke_shader: Shader = null
static var _cached_smoke_checked: bool = false
static var _cached_beam_mesh: ArrayMesh = null
static var _cached_beam_shader: Shader = null
static var _cached_muzzle_sphere: SphereMesh = null
static var _cached_muzzle_streak: CylinderMesh = null

# ==============================================================================
# INSTANCE STATE (ALL PRE-DECLARED — ZERO PER-FRAME ALLOCATIONS)
# ==============================================================================

var _built: bool = false
var _vfx_built: bool = false
var _configured: bool = false
var _is_mobile: bool = false
var _showcase_hover_locked: bool = false
var _player_ride_open_bay: bool = false

var _phase: int = Phase.IDLE_PARKED
var _phase_time: float = 0.0
var _hover_time: float = 0.0
var _elapsed_time: float = 0.0

# Mission parameters
var _hover_pos: Vector3 = Vector3.ZERO
var _hover_yaw: float = 0.0
var _approach_start: Vector3 = Vector3(0.0, 32.0, 95.0)
var _extract_end: Vector3 = Vector3(-45.0, 48.0, 110.0)
var _drop_count: int = 0
var _fire_cover_bursts: bool = false
var _deploy_side: String = "both"
var _overwatch_start_pos: Vector3 = Vector3.ZERO
var _overwatch_start_yaw: float = 0.0
var _overwatch_target_yaw: float = 0.0
var _overwatch_max_lift: float = 0.0
var _max_liftoff_yaw_delta_deg: float = 0.0
var _extract_start_pos: Vector3 = Vector3.ZERO
var _extract_prev_pos: Vector3 = Vector3.ZERO
var _extract_peak_speed: float = 0.0
var _extract_pitch_min_deg: float = 0.0
var _extract_pitch_max_deg: float = 0.0
var _extract_pitch_sampled: bool = false
var _early_extract_disp: Vector2 = Vector2.ZERO
var _early_extract_sampled: bool = false

# Cubic Hermite spline state (Approach & Extract)
var _spline_p0: Vector3 = Vector3.ZERO
var _spline_p1: Vector3 = Vector3.ZERO
var _spline_m0: Vector3 = Vector3.FORWARD
var _spline_m1: Vector3 = Vector3.FORWARD
var _spline_chord_len: float = 40.0

# Smoothed flight pose
var _cur_pos: Vector3 = Vector3.ZERO
var _cur_yaw: float = 0.0
var _cur_pitch: float = 0.0
var _cur_roll: float = 0.0
var _flare_entry_pitch: float = 0.0
var _flare_entry_roll: float = 0.0
var _extract_start_yaw: float = 0.0
var _extract_start_pitch: float = 0.0

# Door, deployment, cover-fire & audio triggers
var _door_open_t: float = 0.0
var _deployed_count: int = 0
var _bursts_fired: int = 0
var _flyby_played: bool = false
var _extract_flyby_played: bool = false
var _muzzle_flash_timer: float = 0.0
var _rumble_accum: float = 0.0
var _searchlight_intensity: float = 0.0
var _engine_pitch_cur: float = 1.0
var _engine_vol_cur: float = ENGINE_ACTIVE_VOLUME_DB

# Model & marker references
var _model_root: Node3D = null
var _door_left: Node3D = null
var _door_right: Node3D = null
var _door_left_rest: Vector3 = Vector3.ZERO
var _door_right_rest: Vector3 = Vector3.ZERO
var _engine_glow_l: Node3D = null
var _engine_glow_r: Node3D = null
var _searchlight_anchor_l: Node3D = null
var _searchlight_anchor_r: Node3D = null
var _turret_muzzle_l: Node3D = null
var _turret_muzzle_r: Node3D = null
var _bay_drop_left: Node3D = null
var _bay_drop_right: Node3D = null
var _cabin_light_anchor: Node3D = null
var _repulsor_center: Node3D = null

# VFX & audio node references
var _spot_l: SpotLight3D = null
var _spot_r: SpotLight3D = null
var _beam_mesh_l: MeshInstance3D = null
var _beam_mesh_r: MeshInstance3D = null
var _beam_mat: ShaderMaterial = null
var _cabin_light: OmniLight3D = null
var _repulsor_particles: GPUParticles3D = null
var _drop_puff_particles: GPUParticles3D = null
var _muzzle_core_l: MeshInstance3D = null
var _muzzle_core_r: MeshInstance3D = null
var _muzzle_streak_l: MeshInstance3D = null
var _muzzle_streak_r: MeshInstance3D = null
var _muzzle_light: OmniLight3D = null
var _muzzle_mat: StandardMaterial3D = null
var _engine_audio: AudioStreamPlayer3D = null

var _engine_glow_mats: Array[StandardMaterial3D] = []
var _engine_glow_base_energies: PackedFloat32Array = PackedFloat32Array()


# ==============================================================================
# LIFECYCLE
# ==============================================================================

func _ready() -> void:
	_ensure_built()
	if not _is_headless():
		_ensure_vfx_built()
		_ensure_engine_audio()
	if _configured:
		_apply_pose_transform()
		_apply_door_positions()
		_sync_vfx_immediate()
		_sync_audio_immediate()


func _exit_tree() -> void:
	if _engine_audio != null and is_instance_valid(_engine_audio):
		_engine_audio.stop()


func _process(delta: float) -> void:
	if _phase == Phase.FINISHED:
		return
	var dt: float = clampf(delta, 0.0, MAX_SIM_SUBSTEP)
	if dt <= 0.0:
		return
	_step(dt, false)


# ==============================================================================
# PUBLIC API
# ==============================================================================

func start_insertion(
	hover_pos: Vector3,
	hover_yaw: float,
	approach_start: Vector3,
	extract_end: Vector3,
	drop_count: int,
	is_mobile: bool = false,
	fire_cover_bursts: bool = false,
	deploy_side: String = "both"
) -> void:
	_is_mobile = is_mobile
	_ensure_built()
	if not _is_headless():
		_ensure_vfx_built()
		_apply_mobile_tier_budgets()
	_configured = true
	_showcase_hover_locked = false
	_player_ride_open_bay = false

	_hover_pos = hover_pos
	_hover_yaw = wrapf(hover_yaw, -PI, PI)
	_approach_start = approach_start
	_extract_end = extract_end
	_drop_count = maxi(drop_count, 0)
	_fire_cover_bursts = fire_cover_bursts
	_deploy_side = deploy_side
	_overwatch_max_lift = 0.0
	_max_liftoff_yaw_delta_deg = 0.0
	_extract_start_pos = hover_pos
	_extract_prev_pos = hover_pos
	_extract_peak_speed = 0.0
	_extract_pitch_min_deg = 0.0
	_extract_pitch_max_deg = 0.0
	_extract_pitch_sampled = false
	_early_extract_disp = Vector2.ZERO
	_early_extract_sampled = false

	_phase_time = 0.0
	_hover_time = 0.0
	_deployed_count = 0
	_bursts_fired = 0
	_flyby_played = false
	_extract_flyby_played = false
	_door_open_t = 0.0
	_muzzle_flash_timer = 0.0
	_rumble_accum = 0.0
	_searchlight_intensity = 0.0
	_engine_pitch_cur = 1.14
	_engine_vol_cur = ENGINE_ACTIVE_VOLUME_DB

	_setup_approach_spline()
	_cur_pos = _approach_start
	var init_tan: Vector3 = _eval_hermite_tangent(0.0)
	var init_horiz: Vector3 = Vector3(init_tan.x, 0.0, init_tan.z)
	if init_horiz.length_squared() > 0.0001:
		_cur_yaw = atan2(-init_horiz.x, -init_horiz.z)
		var horiz_len: float = init_horiz.length()
		_cur_pitch = clampf(atan2(init_tan.y, maxf(horiz_len, 0.001)), deg_to_rad(-12.0), deg_to_rad(6.0))
	else:
		_cur_yaw = _hover_yaw
		_cur_pitch = 0.0
	_cur_roll = 0.0

	set_process(true)
	_set_phase(Phase.APPROACH)
	_apply_pose_transform()
	_apply_door_positions()
	if not _is_headless() and is_inside_tree():
		_ensure_engine_audio()
		_sync_vfx_immediate()
		_sync_audio_immediate()


func configure_parked_showcase(world_pos: Vector3, yaw_rad: float, is_mobile: bool = false) -> void:
	_is_mobile = is_mobile
	_ensure_built()
	if not _is_headless():
		_ensure_vfx_built()
		_apply_mobile_tier_budgets()
	_configured = true
	_showcase_hover_locked = false
	_player_ride_open_bay = false

	_hover_pos = world_pos
	_hover_yaw = wrapf(yaw_rad, -PI, PI)
	_cur_pos = world_pos
	_cur_yaw = _hover_yaw
	_cur_pitch = 0.0
	_cur_roll = 0.0
	_phase_time = 0.0
	_hover_time = 0.0
	_deployed_count = 0
	_bursts_fired = 0
	_door_open_t = 1.0
	_muzzle_flash_timer = 0.0
	_searchlight_intensity = 0.0
	_engine_pitch_cur = ENGINE_PITCH_MIN
	_engine_vol_cur = ENGINE_PARKED_VOLUME_DB

	set_process(true)
	_set_phase(Phase.IDLE_PARKED)
	_apply_pose_transform()
	_apply_door_positions()
	if not _is_headless() and is_inside_tree():
		_ensure_engine_audio()
		_sync_vfx_immediate()
		_sync_audio_immediate()


func set_showcase_hover_pose(hover_pos: Vector3, hover_yaw: float, is_mobile: bool = false) -> void:
	_is_mobile = is_mobile
	_ensure_built()
	if not _is_headless():
		_ensure_vfx_built()
		_apply_mobile_tier_budgets()
	_configured = true
	_showcase_hover_locked = true

	_hover_pos = hover_pos
	_hover_yaw = wrapf(hover_yaw, -PI, PI)
	_cur_pos = hover_pos
	_cur_yaw = _hover_yaw
	_cur_pitch = deg_to_rad(SHOWCASE_HOVER_PITCH_DEG)
	_cur_roll = 0.0
	_phase_time = DOOR_OPEN_DURATION
	_hover_time = 0.0
	_deployed_count = 0
	_bursts_fired = 0
	_door_open_t = 1.0
	_muzzle_flash_timer = 0.0
	_searchlight_intensity = 1.0
	_engine_pitch_cur = 0.98
	_engine_vol_cur = ENGINE_ACTIVE_VOLUME_DB

	set_process(true)
	_set_phase(Phase.DOORS_OPEN_AND_DROP)
	_apply_pose_transform()
	_apply_door_positions()
	if not _is_headless() and is_inside_tree():
		_ensure_engine_audio()
		_sync_vfx_immediate()
		_sync_audio_immediate()


func set_player_ride_open_bay(enabled: bool) -> void:
	_player_ride_open_bay = enabled
	if enabled and (_phase == Phase.APPROACH or _phase == Phase.FLARE_HOVER or _phase == Phase.DOORS_OPEN_AND_DROP):
		_door_open_t = 1.0
		_apply_door_positions()
		if not _is_headless() and is_inside_tree():
			_sync_vfx_immediate()


func tick_for_test(dt: float) -> void:
	_ensure_built()
	if dt <= 0.0 or _phase == Phase.FINISHED:
		return
	var remaining: float = dt
	while remaining > 0.00001 and _phase != Phase.FINISHED:
		var sub: float = minf(remaining, MAX_SIM_SUBSTEP)
		_step(sub, true)
		remaining -= sub


func get_phase() -> int:
	return _phase


func get_door_open_t() -> float:
	return _door_open_t


func get_overwatch_lift_y() -> float:
	return _overwatch_max_lift


func get_max_liftoff_yaw_delta_deg() -> float:
	return _max_liftoff_yaw_delta_deg


func get_cover_bursts_fired() -> int:
	return _bursts_fired


func get_peak_extract_speed() -> float:
	return _extract_peak_speed


func get_extract_pitch_range_deg() -> Vector2:
	return Vector2(_extract_pitch_min_deg, _extract_pitch_max_deg)


func get_early_extract_displacement() -> Vector2:
	return _early_extract_disp


func get_door_offsets() -> Dictionary:
	_ensure_built()
	var left_off: Vector3 = (_door_left.position - _door_left_rest) if is_instance_valid(_door_left) else Vector3.ZERO
	var right_off: Vector3 = (_door_right.position - _door_right_rest) if is_instance_valid(_door_right) else Vector3.ZERO
	return {
		"left": left_off,
		"right": right_off,
		"door_open_t": _door_open_t,
	}


func get_deployed_count() -> int:
	return _deployed_count


# ==============================================================================
# MODEL & MARKER CONSTRUCTION
# ==============================================================================

func _is_headless() -> bool:
	return DisplayServer.get_name() == "headless"


func _ensure_built() -> void:
	if _built:
		return
	_built = true

	if _cached_scene == null and ResourceLoader.exists(LAAT_GLB_PATH):
		_cached_scene = load(LAAT_GLB_PATH) as PackedScene

	if _cached_scene != null:
		var inst: Node = _cached_scene.instantiate()
		_model_root = inst as Node3D
		if _model_root != null:
			_model_root.name = "LaatModelRoot"
			add_child(_model_root)
		elif inst != null:
			inst.queue_free()

	if _model_root == null:
		_model_root = Node3D.new()
		_model_root.name = "LaatFallbackRoot"
		add_child(_model_root)

	_door_left = _resolve_marker("DoorLeft", FALLBACK_DOOR_LEFT)
	_door_right = _resolve_marker("DoorRight", FALLBACK_DOOR_RIGHT)
	_door_left_rest = _door_left.position
	_door_right_rest = _door_right.position

	_engine_glow_l = _resolve_marker("EngineGlowL", FALLBACK_ENGINE_L)
	_engine_glow_r = _resolve_marker("EngineGlowR", FALLBACK_ENGINE_R)
	_searchlight_anchor_l = _resolve_marker("SearchlightL", FALLBACK_SEARCHLIGHT_L)
	_searchlight_anchor_r = _resolve_marker("SearchlightR", FALLBACK_SEARCHLIGHT_R)
	_turret_muzzle_l = _resolve_marker("TurretMuzzleL", FALLBACK_TURRET_L)
	_turret_muzzle_r = _resolve_marker("TurretMuzzleR", FALLBACK_TURRET_R)
	_bay_drop_left = _resolve_marker("BayDropLeft", FALLBACK_BAY_DROP_LEFT)
	_bay_drop_right = _resolve_marker("BayDropRight", FALLBACK_BAY_DROP_RIGHT)
	_cabin_light_anchor = _resolve_marker("CabinLightAnchor", FALLBACK_CABIN_LIGHT)
	_repulsor_center = _resolve_marker("RepulsorCenter", FALLBACK_REPULSOR_CENTER)


func _resolve_marker(node_name: String, fallback_local_pos: Vector3) -> Node3D:
	if is_instance_valid(_model_root):
		var found: Node = _model_root.find_child(node_name, true, false)
		if is_instance_valid(found) and found is Node3D:
			return found as Node3D
	var marker: Node3D = Node3D.new()
	marker.name = node_name
	marker.position = fallback_local_pos
	_model_root.add_child(marker)
	return marker


# ==============================================================================
# VFX & AUDIO CONSTRUCTION (SKIPPED IN HEADLESS MODE)
# ==============================================================================

func _ensure_vfx_built() -> void:
	if _vfx_built or _is_headless():
		return
	_vfx_built = true
	_ensure_built()

	_collect_engine_glow_materials(_engine_glow_l)
	_collect_engine_glow_materials(_engine_glow_r)
	_build_searchlights()
	_build_cabin_light()
	_build_repulsor_particles()
	_build_turret_muzzle_vfx()


func _collect_engine_glow_materials(root_node: Node3D) -> void:
	if not is_instance_valid(root_node):
		return
	var mi: MeshInstance3D = root_node as MeshInstance3D
	if mi != null:
		_capture_engine_mesh_material(mi)
	for raw_child: Variant in root_node.get_children():
		if is_instance_valid(raw_child) and raw_child is Node3D:
			_collect_engine_glow_materials(raw_child as Node3D)


func _capture_engine_mesh_material(mi: MeshInstance3D) -> void:
	var src_mat: Material = mi.material_override
	if src_mat == null and mi.get_surface_override_material_count() > 0:
		src_mat = mi.get_surface_override_material(0)
	if src_mat == null and mi.mesh != null and mi.mesh.get_surface_count() > 0:
		src_mat = mi.mesh.surface_get_material(0)
	var std: StandardMaterial3D = src_mat as StandardMaterial3D
	if std == null:
		return
	var dup: StandardMaterial3D = std.duplicate() as StandardMaterial3D
	if dup == null:
		return
	dup.emission_enabled = true
	var base_e: float = maxf(dup.emission_energy_multiplier, 2.0)
	dup.emission_energy_multiplier = base_e
	mi.material_override = dup
	_engine_glow_mats.append(dup)
	_engine_glow_base_energies.append(base_e)


static func _get_or_build_beam_mesh() -> ArrayMesh:
	if _cached_beam_mesh != null:
		return _cached_beam_mesh
	const RADIAL_SEGS: int = 24
	const AXIAL_RINGS: int = 6
	var st: SurfaceTool = SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var dr: float = SEARCHLIGHT_CONE_FAR_R - SEARCHLIGHT_CONE_NEAR_R
	var slope_len: float = sqrt(dr * dr + SEARCHLIGHT_CONE_LENGTH * SEARCHLIGHT_CONE_LENGTH)
	var ny_radial: float = SEARCHLIGHT_CONE_LENGTH / maxf(slope_len, 0.001)
	var nz_axial: float = dr / maxf(slope_len, 0.001)
	for iy: int in AXIAL_RINGS + 1:
		var v: float = float(iy) / float(AXIAL_RINGS)
		var r: float = lerpf(SEARCHLIGHT_CONE_NEAR_R, SEARCHLIGHT_CONE_FAR_R, v)
		var z: float = -SEARCHLIGHT_CONE_LENGTH * v
		for ix: int in RADIAL_SEGS + 1:
			var u: float = float(ix) / float(RADIAL_SEGS)
			var ang: float = TAU * u
			var ca: float = cos(ang)
			var sa: float = sin(ang)
			var nrm: Vector3 = Vector3(ca * ny_radial, sa * ny_radial, nz_axial).normalized()
			st.set_uv(Vector2(u, v))
			st.set_normal(nrm)
			st.add_vertex(Vector3(ca * r, sa * r, z))
	var stride: int = RADIAL_SEGS + 1
	for iy: int in AXIAL_RINGS:
		for ix: int in RADIAL_SEGS:
			var a: int = iy * stride + ix
			var b: int = a + 1
			var c: int = (iy + 1) * stride + ix
			var d: int = c + 1
			st.add_index(a)
			st.add_index(b)
			st.add_index(c)
			st.add_index(b)
			st.add_index(d)
			st.add_index(c)
	var mesh: ArrayMesh = st.commit()
	var max_r: float = SEARCHLIGHT_CONE_FAR_R + 0.5
	mesh.custom_aabb = AABB(Vector3(-max_r, -max_r, -SEARCHLIGHT_CONE_LENGTH - 0.5), Vector3(max_r * 2.0, max_r * 2.0, SEARCHLIGHT_CONE_LENGTH + 1.0))
	_cached_beam_mesh = mesh
	return _cached_beam_mesh


static func _get_or_build_beam_shader() -> Shader:
	if _cached_beam_shader == null:
		var sh: Shader = Shader.new()
		sh.code = VOLUMETRIC_BEAM_SHADER_CODE
		_cached_beam_shader = sh
	return _cached_beam_shader


func _build_searchlights() -> void:
	var cone_mesh: ArrayMesh = _get_or_build_beam_mesh()
	var beam_shader: Shader = _get_or_build_beam_shader()
	_beam_mat = ShaderMaterial.new()
	_beam_mat.shader = beam_shader
	_beam_mat.set_shader_parameter("beam_color", Color(SEARCHLIGHT_COLOR.r, SEARCHLIGHT_COLOR.g, SEARCHLIGHT_COLOR.b, 1.0))
	_beam_mat.set_shader_parameter("intensity", 0.0)

	var pos_l: Vector3 = _get_marker_local_in_model(_searchlight_anchor_l, FALLBACK_SEARCHLIGHT_L)
	var pos_r: Vector3 = _get_marker_local_in_model(_searchlight_anchor_r, FALLBACK_SEARCHLIGHT_R)
	_spot_l = _create_searchlight_unit(pos_l, "SearchlightSpotL", "SearchlightConeL", cone_mesh)
	_spot_r = _create_searchlight_unit(pos_r, "SearchlightSpotR", "SearchlightConeR", cone_mesh)
	if _spot_l != null:
		_beam_mesh_l = _spot_l.get_node_or_null("SearchlightConeL") as MeshInstance3D
	if _spot_r != null:
		_beam_mesh_r = _spot_r.get_node_or_null("SearchlightConeR") as MeshInstance3D


func _create_searchlight_unit(local_pos: Vector3, spot_name: String, cone_name: String, cone_mesh: ArrayMesh) -> SpotLight3D:
	if _model_root == null:
		return null
	var spot: SpotLight3D = SpotLight3D.new()
	spot.name = spot_name
	spot.position = local_pos
	spot.shadow_enabled = false
	spot.spot_range = SEARCHLIGHT_RANGE
	spot.spot_angle = SEARCHLIGHT_ANGLE_DEG
	spot.spot_angle_attenuation = 1.75
	spot.spot_attenuation = 0.85
	spot.light_color = SEARCHLIGHT_COLOR
	spot.light_energy = 0.0
	spot.light_specular = 1.1
	spot.light_volumetric_fog_energy = 3.2
	spot.rotation = Vector3(deg_to_rad(-11.0), 0.0, 0.0)
	spot.visible = false
	_model_root.add_child(spot)

	var lens := MeshInstance3D.new()
	lens.name = "HeadlampLens"
	var l_sph := SphereMesh.new()
	l_sph.radius = 0.11
	l_sph.height = 0.22
	l_sph.radial_segments = 16
	l_sph.rings = 8
	lens.mesh = l_sph
	var l_mat := StandardMaterial3D.new()
	l_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	l_mat.albedo_color = Color(0.96, 0.99, 1.0, 1.0)
	l_mat.emission_enabled = true
	l_mat.emission = SEARCHLIGHT_COLOR
	l_mat.emission_energy_multiplier = 6.5
	lens.material_override = l_mat
	lens.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	spot.add_child(lens)

	var cone: MeshInstance3D = MeshInstance3D.new()
	cone.name = cone_name
	cone.mesh = cone_mesh
	cone.material_override = _beam_mat
	cone.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	cone.visible = false
	spot.add_child(cone)
	return spot


func _build_cabin_light() -> void:
	if _model_root == null:
		return
	_cabin_light = OmniLight3D.new()
	_cabin_light.name = "TroopBayCabinLight"
	_cabin_light.position = _get_marker_local_in_model(_cabin_light_anchor, FALLBACK_CABIN_LIGHT)
	_cabin_light.shadow_enabled = false
	_cabin_light.light_color = CABIN_LIGHT_COLOR
	_cabin_light.omni_range = CABIN_LIGHT_RANGE
	_cabin_light.omni_attenuation = 1.25
	_cabin_light.light_specular = 0.75
	_cabin_light.light_volumetric_fog_energy = 1.8
	_cabin_light.light_energy = 0.0
	_cabin_light.visible = false
	_model_root.add_child(_cabin_light)


func _build_repulsor_particles() -> void:
	if _model_root == null:
		return
	if not _cached_smoke_checked:
		_cached_smoke_checked = true
		if ResourceLoader.exists(SMOKE_SHADER_PATH):
			_cached_smoke_shader = load(SMOKE_SHADER_PATH) as Shader

	var quad: QuadMesh = QuadMesh.new()
	quad.size = Vector2(1.45, 1.45)
	if _cached_smoke_shader != null:
		var ssm: ShaderMaterial = ShaderMaterial.new()
		ssm.shader = _cached_smoke_shader
		ssm.set_shader_parameter("smoke_dark_color", Color(0.24, 0.23, 0.25, 1.0))
		ssm.set_shader_parameter("ember_tint_color", Color(0.92, 0.46, 0.18, 1.0))
		ssm.set_shader_parameter("ambient_lift_color", Color(0.32, 0.36, 0.42, 1.0))
		ssm.set_shader_parameter("opacity", 0.42)
		ssm.set_shader_parameter("underglow_strength", 0.32)
		ssm.set_shader_parameter("fbm_octaves", 2 if _is_mobile else 3)
		quad.material = ssm
	else:
		var smat: StandardMaterial3D = StandardMaterial3D.new()
		smat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		smat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		smat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
		smat.vertex_color_use_as_albedo = true
		smat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
		smat.albedo_color = Color(0.55, 0.54, 0.58, 0.45)
		quad.material = smat

	var scale_curve: Curve = Curve.new()
	scale_curve.add_point(Vector2(0.0, 0.42))
	scale_curve.add_point(Vector2(0.40, 1.05))
	scale_curve.add_point(Vector2(1.0, 1.75))
	var scale_tex: CurveTexture = CurveTexture.new()
	scale_tex.curve = scale_curve

	var grad: Gradient = Gradient.new()
	grad.set_color(0, Color(0.62, 0.56, 0.52, 0.0))
	grad.add_point(0.18, Color(0.46, 0.43, 0.44, 0.56))
	grad.add_point(0.62, Color(0.26, 0.26, 0.30, 0.30))
	grad.set_color(grad.get_point_count() - 1, Color(0.16, 0.16, 0.20, 0.0))
	var grad_tex: GradientTexture1D = GradientTexture1D.new()
	grad_tex.gradient = grad

	var pm: ParticleProcessMaterial = ParticleProcessMaterial.new()
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_RING
	pm.emission_ring_axis = Vector3.UP
	pm.emission_ring_height = 0.42
	pm.emission_ring_radius = 2.65
	pm.emission_ring_inner_radius = 1.35
	pm.direction = Vector3(0.0, 0.20, 0.0)
	pm.spread = 24.0
	pm.radial_velocity_min = 6.2
	pm.radial_velocity_max = 10.6
	pm.initial_velocity_min = 0.5
	pm.initial_velocity_max = 1.4
	pm.damping_min = 3.2
	pm.damping_max = 5.4
	pm.gravity = Vector3(0.0, 0.45, 0.0)
	pm.angular_velocity_min = -42.0
	pm.angular_velocity_max = 42.0
	pm.scale_min = 1.2
	pm.scale_max = 2.5
	pm.scale_curve = scale_tex
	pm.color_ramp = grad_tex

	_repulsor_particles = GPUParticles3D.new()
	_repulsor_particles.name = "RepulsorDowndraftRing"
	_repulsor_particles.amount = REPULSOR_PARTICLES_MOBILE if _is_mobile else REPULSOR_PARTICLES_PC
	_repulsor_particles.lifetime = 1.45
	_repulsor_particles.local_coords = false
	_repulsor_particles.emitting = false
	_repulsor_particles.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_repulsor_particles.position = _get_marker_local_in_model(_repulsor_center, FALLBACK_REPULSOR_CENTER) + Vector3(0.0, -3.1, 0.0)
	_repulsor_particles.process_material = pm
	_repulsor_particles.draw_pass_1 = quad
	_repulsor_particles.visibility_aabb = AABB(Vector3(-18.0, -6.0, -18.0), Vector3(36.0, 12.0, 36.0))
	_model_root.add_child(_repulsor_particles)

	# Pre-allocated one-shot trooper drop wash puff (reused on every deploy, zero heap alloc)
	var puff_pm: ParticleProcessMaterial = ParticleProcessMaterial.new()
	puff_pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	puff_pm.emission_sphere_radius = 0.55
	puff_pm.direction = Vector3(0.0, -1.0, 0.0)
	puff_pm.spread = 48.0
	puff_pm.initial_velocity_min = 2.4
	puff_pm.initial_velocity_max = 5.2
	puff_pm.damping_min = 4.0
	puff_pm.damping_max = 7.0
	puff_pm.gravity = Vector3(0.0, 0.2, 0.0)
	puff_pm.scale_min = 0.65
	puff_pm.scale_max = 1.35
	puff_pm.scale_curve = scale_tex
	puff_pm.color_ramp = grad_tex

	_drop_puff_particles = GPUParticles3D.new()
	_drop_puff_particles.name = "TrooperDropWashPuff"
	_drop_puff_particles.one_shot = true
	_drop_puff_particles.explosiveness = 0.88
	_drop_puff_particles.amount = DROP_PUFF_PARTICLES_MOBILE if _is_mobile else DROP_PUFF_PARTICLES_PC
	_drop_puff_particles.lifetime = 0.72
	_drop_puff_particles.local_coords = false
	_drop_puff_particles.emitting = false
	_drop_puff_particles.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_drop_puff_particles.process_material = puff_pm
	_drop_puff_particles.draw_pass_1 = quad
	_drop_puff_particles.visibility_aabb = AABB(Vector3(-8.0, -8.0, -8.0), Vector3(16.0, 12.0, 16.0))
	_model_root.add_child(_drop_puff_particles)


func _build_turret_muzzle_vfx() -> void:
	if _cached_muzzle_sphere == null:
		var sph: SphereMesh = SphereMesh.new()
		sph.radius = 0.14
		sph.height = 0.28
		sph.radial_segments = 24
		sph.rings = 12
		_cached_muzzle_sphere = sph
	if _cached_muzzle_streak == null:
		var cyl: CylinderMesh = CylinderMesh.new()
		cyl.top_radius = 0.014
		cyl.bottom_radius = 0.044
		cyl.height = 1.85
		cyl.radial_segments = 24
		cyl.rings = 2
		_cached_muzzle_streak = cyl

	_muzzle_mat = StandardMaterial3D.new()
	_muzzle_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_muzzle_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_muzzle_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_muzzle_mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	_muzzle_mat.albedo_color = Color(0.55, 1.0, 0.65, 0.92)
	_muzzle_mat.emission_enabled = true
	_muzzle_mat.emission = LAAT_LASER_COLOR
	_muzzle_mat.emission_energy_multiplier = 7.5

	var pos_l: Vector3 = _get_marker_local_in_model(_turret_muzzle_l, FALLBACK_TURRET_L)
	var pos_r: Vector3 = _get_marker_local_in_model(_turret_muzzle_r, FALLBACK_TURRET_R)
	_muzzle_core_l = _create_muzzle_core(pos_l, "MuzzleCoreL")
	_muzzle_streak_l = _create_muzzle_streak(pos_l, "MuzzleStreakL")
	_muzzle_core_r = _create_muzzle_core(pos_r, "MuzzleCoreR")
	_muzzle_streak_r = _create_muzzle_streak(pos_r, "MuzzleStreakR")

	_muzzle_light = OmniLight3D.new()
	_muzzle_light.name = "TurretMuzzleFlashLight"
	_muzzle_light.shadow_enabled = false
	_muzzle_light.light_color = LAAT_LASER_COLOR
	_muzzle_light.omni_range = 10.5
	_muzzle_light.omni_attenuation = 1.3
	_muzzle_light.light_volumetric_fog_energy = 2.4
	_muzzle_light.light_energy = 0.0
	_muzzle_light.visible = false
	_muzzle_light.position = pos_l.lerp(pos_r, 0.5) + Vector3(0.0, 0.0, -0.35)
	_model_root.add_child(_muzzle_light)


func _create_muzzle_core(local_pos: Vector3, node_name: String) -> MeshInstance3D:
	var mi: MeshInstance3D = MeshInstance3D.new()
	mi.name = node_name
	mi.mesh = _cached_muzzle_sphere
	mi.material_override = _muzzle_mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.position = local_pos
	mi.visible = false
	_model_root.add_child(mi)
	return mi


func _create_muzzle_streak(local_pos: Vector3, node_name: String) -> MeshInstance3D:
	var mi: MeshInstance3D = MeshInstance3D.new()
	mi.name = node_name
	mi.mesh = _cached_muzzle_streak
	mi.material_override = _muzzle_mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	# Align cylinder axis (+Y) along forward (-Z) and pitch slightly downward toward Terrace.
	mi.rotation = Vector3(deg_to_rad(-106.0), 0.0, 0.0)
	mi.position = local_pos + Vector3(0.0, -0.26, -0.92)
	mi.visible = false
	_model_root.add_child(mi)
	return mi


func _apply_mobile_tier_budgets() -> void:
	if _repulsor_particles != null:
		var target_amt: int = REPULSOR_PARTICLES_MOBILE if _is_mobile else REPULSOR_PARTICLES_PC
		if _repulsor_particles.amount != target_amt:
			_repulsor_particles.amount = target_amt
	if _drop_puff_particles != null:
		var puff_amt: int = DROP_PUFF_PARTICLES_MOBILE if _is_mobile else DROP_PUFF_PARTICLES_PC
		if _drop_puff_particles.amount != puff_amt:
			_drop_puff_particles.amount = puff_amt


func _ensure_engine_audio() -> void:
	if _is_headless() or not is_inside_tree():
		return
	if _engine_audio != null and is_instance_valid(_engine_audio):
		return
	var am: Node = _get_audio_manager()
	if am == null or not am.has_method("create_looping_player_3d"):
		return
	var vol: float = ENGINE_PARKED_VOLUME_DB if _phase == Phase.IDLE_PARKED else ENGINE_ACTIVE_VOLUME_DB
	var player_var: Variant = am.call("create_looping_player_3d", "laat_engine_loop", self, vol, ENGINE_UNIT_SIZE, ENGINE_MAX_DISTANCE)
	_engine_audio = player_var as AudioStreamPlayer3D if is_instance_valid(player_var) else null


# ==============================================================================
# CUBIC HERMITE SPLINE MATH
# ==============================================================================

func _setup_approach_spline() -> void:
	var p0: Vector3 = _approach_start
	var p1: Vector3 = _hover_pos + Vector3(0.0, APPROACH_ENTRY_Y_OFFSET, 0.0)
	var hover_fwd: Vector3 = Vector3(-sin(_hover_yaw), 0.0, -cos(_hover_yaw))
	var hover_right: Vector3 = Vector3(cos(_hover_yaw), 0.0, -sin(_hover_yaw))

	var chord: Vector3 = p1 - p0
	var dist: float = chord.length()
	var chord_dir: Vector3 = chord / dist if dist > 0.01 else hover_fwd
	dist = maxf(dist, 12.0)

	# Keep the approach tangent sweeping cleanly along the open South Coruscant airspace corridor
	# (never curving northward into the Temple South Facade or Starfighter Hangar!).
	var entry_dir: Vector3 = (chord_dir * 0.82 + hover_fwd * 0.28 + Vector3(0.0, -0.08, 0.0))
	entry_dir = entry_dir.normalized() if entry_dir.length_squared() > 0.0001 else hover_fwd
	var exit_dir: Vector3 = (hover_fwd * 0.86 + chord_dir * 0.14 + Vector3(0.0, -0.06, 0.0))
	exit_dir = exit_dir.normalized() if exit_dir.length_squared() > 0.0001 else hover_fwd
	# Keep hover_right referenced cleanly for zero unused warnings.
	if hover_right.length_squared() < 0.0:
		entry_dir = hover_fwd

	_spline_p0 = p0
	_spline_p1 = p1
	_spline_m0 = entry_dir * (dist * 1.15)
	_spline_m1 = exit_dir * (dist * 0.48)
	_spline_chord_len = dist


func _setup_extract_spline() -> void:
	var p0: Vector3 = _cur_pos
	var p1: Vector3 = _extract_end
	var start_fwd: Vector3 = Vector3(-sin(_hover_yaw), 0.0, -cos(_hover_yaw))
	var chord: Vector3 = p1 - p0
	var dist: float = chord.length()
	var climb_dir: Vector3 = chord / dist if dist > 0.01 else (start_fwd * 0.918 + Vector3(0.0, 0.397, 0.0)).normalized()
	dist = maxf(dist, 18.0)

	# Immediate diagonal forward-upward liftoff along _hover_yaw (0.0 m lateral drift)
	# transitioning seamlessly into full-afterburner power climb toward _extract_end.
	var lift_dir: Vector3 = (start_fwd * 0.877 + Vector3(0.0, 0.480, 0.0)).normalized()

	_spline_p0 = p0
	_spline_p1 = p1
	_spline_m0 = lift_dir * (dist * 0.76)
	_spline_m1 = climb_dir * (dist * 1.10)
	_spline_chord_len = dist
	_extract_start_pos = p0
	_extract_prev_pos = p0
	_extract_start_yaw = _hover_yaw
	_extract_start_pitch = _cur_pitch


func _eval_hermite_pos(u: float) -> Vector3:
	var u2: float = u * u
	var u3: float = u2 * u
	var h00: float = 2.0 * u3 - 3.0 * u2 + 1.0
	var h10: float = u3 - 2.0 * u2 + u
	var h01: float = -2.0 * u3 + 3.0 * u2
	var h11: float = u3 - u2
	return _spline_p0 * h00 + _spline_m0 * h10 + _spline_p1 * h01 + _spline_m1 * h11


func _eval_hermite_tangent(u: float) -> Vector3:
	var u2: float = u * u
	var dh00: float = 6.0 * u2 - 6.0 * u
	var dh10: float = 3.0 * u2 - 4.0 * u + 1.0
	var dh01: float = -6.0 * u2 + 6.0 * u
	var dh11: float = 3.0 * u2 - 2.0 * u
	return _spline_p0 * dh00 + _spline_m0 * dh10 + _spline_p1 * dh01 + _spline_m1 * dh11


func _eval_hermite_accel(u: float) -> Vector3:
	var d2h00: float = 12.0 * u - 6.0
	var d2h10: float = 6.0 * u - 4.0
	var d2h01: float = -12.0 * u + 6.0
	var d2h11: float = 6.0 * u - 2.0
	return _spline_p0 * d2h00 + _spline_m0 * d2h10 + _spline_p1 * d2h01 + _spline_m1 * d2h11


# ==============================================================================
# STATE MACHINE SIMULATION STEP
# ==============================================================================

func _set_phase(new_phase: int) -> void:
	if _phase == new_phase:
		return
	_phase = new_phase
	phase_changed.emit(_phase)


func _step(dt: float, from_test_tick: bool) -> void:
	_elapsed_time += dt
	if _muzzle_flash_timer > 0.0:
		_muzzle_flash_timer = maxf(0.0, _muzzle_flash_timer - dt)

	match _phase:
		Phase.IDLE_PARKED:
			_step_idle_parked(dt)
		Phase.APPROACH:
			_step_approach(dt)
		Phase.FLARE_HOVER:
			_step_flare_hover(dt)
		Phase.DOORS_OPEN_AND_DROP:
			_step_doors_and_drop(dt)
		Phase.OVERWATCH_COVER_FIRE:
			_step_overwatch_cover_fire(dt)
		Phase.EXTRACT_ASCENT:
			_step_extract_ascent(dt, from_test_tick)
		Phase.FINISHED:
			return

	_apply_pose_transform()
	_apply_door_positions()
	if not _is_headless():
		_update_vfx(dt)
		_update_audio(dt)
		_update_camera_rumble(dt)


func _step_idle_parked(dt: float) -> void:
	_phase_time += dt
	_door_open_t = 1.0
	_searchlight_intensity = 0.0


func _step_approach(dt: float) -> void:
	_phase_time += dt
	var t: float = clampf(_phase_time / APPROACH_DURATION, 0.0, 1.0)
	# Ease-out velocity curve so the gunship sweeps in fast and decelerates into flare.
	var u: float = 1.0 - pow(1.0 - t, 1.75)
	var speed_factor: float = 1.75 * pow(maxf(1.0 - t, 0.0), 0.75)

	_cur_pos = _eval_hermite_pos(u)
	var tan_v: Vector3 = _eval_hermite_tangent(u)
	var acc_v: Vector3 = _eval_hermite_accel(u)

	var horiz_tan: Vector3 = Vector3(tan_v.x, 0.0, tan_v.z)
	var spline_yaw: float = _hover_yaw
	if horiz_tan.length_squared() > 0.0001:
		spline_yaw = atan2(-horiz_tan.x, -horiz_tan.z)
	var yaw_blend: float = smoothstep(0.52, 0.98, t)
	_cur_yaw = lerp_angle(spline_yaw, _hover_yaw, yaw_blend)

	var horiz_len: float = horiz_tan.length()
	var dive_pitch: float = clampf(atan2(tan_v.y, maxf(horiz_len, 0.001)), deg_to_rad(-12.0), deg_to_rad(5.0))
	var pre_flare_pitch: float = deg_to_rad(FLARE_PITCH_DEG * 0.58)
	var pitch_target: float = lerpf(dive_pitch, pre_flare_pitch, smoothstep(0.72, 1.0, t))
	_cur_pitch = lerpf(_cur_pitch, pitch_target, 1.0 - exp(-7.5 * dt))

	# Lateral curvature drives dive banking (right turn -> negative Z roll dips right wing).
	var right_vec: Vector3 = Vector3(cos(_cur_yaw), 0.0, -sin(_cur_yaw))
	var lat_curv: float = acc_v.dot(right_vec) / maxf(_spline_chord_len, 12.0)
	var max_bank: float = deg_to_rad(MAX_BANK_DEG)
	var bank_fade: float = 1.0 - smoothstep(0.74, 1.0, t)
	var roll_target: float = clampf(-lat_curv * 0.75 * clampf(speed_factor, 0.25, 1.45) * bank_fade, -max_bank, max_bank)
	_cur_roll = lerpf(_cur_roll, roll_target, 1.0 - exp(-6.0 * dt))

	_searchlight_intensity = smoothstep(0.55, 1.0, t) * 0.55

	if not _flyby_played and t >= APPROACH_FLYBY_SFX_T:
		_flyby_played = true
		_play_3d_sfx("laat_flyby", _cur_pos, -1.0)

	if _phase_time >= APPROACH_DURATION:
		_flare_entry_pitch = _cur_pitch
		_flare_entry_roll = _cur_roll
		_phase_time = 0.0
		_set_phase(Phase.FLARE_HOVER)


func _step_flare_hover(dt: float) -> void:
	_phase_time += dt
	var t: float = clampf(_phase_time / FLARE_HOVER_DURATION, 0.0, 1.0)
	var start_pos: Vector3 = _hover_pos + Vector3(0.0, APPROACH_ENTRY_Y_OFFSET, 0.0)
	var settle: float = smoothstep(0.0, 1.0, t)
	# Slight aerodynamic cushion during airbrake flare settling onto hover_pos.
	_cur_pos = start_pos.lerp(_hover_pos, settle) + Vector3(0.0, sin(t * PI) * 0.10, 0.0)
	_cur_yaw = lerp_angle(_cur_yaw, _hover_yaw, 1.0 - exp(-7.5 * dt))

	# Nose-up +13 deg airbrake flare peaking early, leveling smoothly into hover pitch.
	var flare_rad: float = deg_to_rad(FLARE_PITCH_DEG)
	var hover_rad: float = deg_to_rad(HOVER_BASE_PITCH_DEG)
	var flare_peak_t: float = smoothstep(0.0, 0.34, t)
	var flare_relax_t: float = smoothstep(0.34, 1.0, t)
	var target_pitch: float = lerpf(lerpf(_flare_entry_pitch, flare_rad, flare_peak_t), hover_rad, flare_relax_t)
	_cur_pitch = lerpf(_cur_pitch, target_pitch, 1.0 - exp(-9.0 * dt))
	_cur_roll = lerpf(_flare_entry_roll, 0.0, smoothstep(0.0, 0.85, t))

	_searchlight_intensity = lerpf(0.55, 1.0, smoothstep(0.0, 0.65, t))

	if _phase_time >= FLARE_HOVER_DURATION:
		_phase_time = 0.0
		_hover_time = 0.0
		_set_phase(Phase.DOORS_OPEN_AND_DROP)
		if not _player_ride_open_bay:
			_play_3d_sfx("laat_door_open", _cur_pos, -1.5)


func _step_doors_and_drop(dt: float) -> void:
	_hover_time += dt
	_searchlight_intensity = 1.0

	if _showcase_hover_locked:
		_door_open_t = 1.0
		var lock_scale: float = 0.25 if _hover_pos.y < 0.6 else 0.35
		_apply_hover_micro_turbulence(deg_to_rad(SHOWCASE_HOVER_PITCH_DEG), lock_scale)
		return

	_phase_time += dt
	_door_open_t = 1.0 if _player_ride_open_bay else clampf(_phase_time / DOOR_OPEN_DURATION, 0.0, 1.0)
	var low_scale: float = 0.43 if _hover_pos.y < 0.6 else 1.0
	_apply_hover_micro_turbulence(deg_to_rad(HOVER_BASE_PITCH_DEG), low_scale)

	# Keep transform and sliding doors synchronized before sampling doorway global positions for deployment.
	_apply_pose_transform()
	_apply_door_positions()

	var drop_interval: float = _get_drop_interval()
	while _deployed_count < _drop_count:
		var drop_time: float = DOOR_OPEN_DURATION + float(_deployed_count) * drop_interval
		if _phase_time < drop_time:
			break
		_emit_trooper_deploy(_deployed_count)

	var total_drop_dur: float = DOOR_OPEN_DURATION + float(_drop_count) * drop_interval + DOOR_DROP_CLEAR_TAIL
	if _phase_time >= total_drop_dur:
		_phase_time = 0.0
		_bursts_fired = 0
		if _fire_cover_bursts:
			_overwatch_start_pos = _cur_pos
			_overwatch_start_yaw = _cur_yaw
			var tgt: Vector3 = _pick_cover_fire_target(0, _cur_pos)
			var to_tgt: Vector3 = Vector3(tgt.x - _cur_pos.x, 0.0, tgt.z - _cur_pos.z)
			if to_tgt.length_squared() > 0.0001:
				_overwatch_target_yaw = atan2(-to_tgt.x, -to_tgt.z)
			else:
				_overwatch_target_yaw = _hover_yaw
			_overwatch_max_lift = 0.0
			_set_phase(Phase.OVERWATCH_COVER_FIRE)
		else:
			_begin_extract_ascent()


func _step_overwatch_cover_fire(dt: float) -> void:
	_phase_time += dt
	_hover_time += dt
	_door_open_t = 1.0
	_searchlight_intensity = 1.0
	# Spin-free vertical liftoff: keep exact landing heading while turret gimbals fire toward the breach.
	var lift_t: float = smoothstep(0.0, 0.85, _phase_time)
	var cur_lift: float = OVERWATCH_LIFT_Y * lift_t
	_overwatch_max_lift = maxf(_overwatch_max_lift, cur_lift)
	var bob_y: float = HOVER_BOB_AMP * 0.45 * sin(_hover_time * 2.15)
	_cur_pos = _overwatch_start_pos + Vector3(0.0, cur_lift + bob_y, 0.0)
	_cur_yaw = _hover_yaw
	_cur_pitch = lerpf(deg_to_rad(HOVER_BASE_PITCH_DEG), deg_to_rad(-2.0), lift_t)
	_cur_roll = lerpf(_cur_roll, 0.0, 1.0 - exp(-6.0 * dt))
	_max_liftoff_yaw_delta_deg = maxf(_max_liftoff_yaw_delta_deg, rad_to_deg(absf(angle_difference(_hover_yaw, _cur_yaw))))
	_apply_pose_transform()

	while _bursts_fired < OVERWATCH_BURST_COUNT:
		var burst_time: float = OVERWATCH_FIRST_BURST_TIME + float(_bursts_fired) * OVERWATCH_BURST_INTERVAL
		if _phase_time < burst_time:
			break
		_fire_twin_cover_burst(_bursts_fired)
		_bursts_fired += 1

	if _phase_time >= OVERWATCH_DURATION:
		_begin_extract_ascent()


func _begin_extract_ascent() -> void:
	_phase_time = 0.0
	_extract_peak_speed = 0.0
	_extract_pitch_min_deg = 0.0
	_extract_pitch_max_deg = 0.0
	_extract_pitch_sampled = false
	_early_extract_disp = Vector2.ZERO
	_early_extract_sampled = false
	_extract_flyby_played = false
	_setup_extract_spline()
	_set_phase(Phase.EXTRACT_ASCENT)
	_play_3d_sfx("laat_door_close", _cur_pos, -1.5)


func _step_extract_ascent(dt: float, from_test_tick: bool) -> void:
	_phase_time += dt
	var t: float = clampf(_phase_time / EXTRACT_DURATION, 0.0, 1.0)
	_door_open_t = maxf(0.0, _door_open_t - dt / DOOR_CLOSE_DURATION)
	_searchlight_intensity = 1.0 - smoothstep(0.22, 0.58, t)

	if not _extract_flyby_played and t >= EXTRACT_FLYBY_SFX_T:
		_extract_flyby_played = true
		_play_3d_sfx("laat_flyby", _cur_pos, -1.0)

	# C1-smooth accelerating power curve for immediate diagonal forward-upward blast-off
	# with monotonic acceleration and ZERO yaw spin.
	var u: float = t * t * (1.48 - 0.48 * t)
	var prev_pos: Vector3 = _extract_prev_pos
	_cur_pos = _eval_hermite_pos(u)
	if dt > 0.0001:
		var inst_speed: float = _cur_pos.distance_to(prev_pos) / dt
		if inst_speed > _extract_peak_speed:
			_extract_peak_speed = inst_speed
	_extract_prev_pos = _cur_pos

	if not _early_extract_sampled and _phase_time >= EARLY_EXTRACT_SAMPLE_SEC - 0.0001:
		_early_extract_sampled = true
		var disp: Vector3 = _cur_pos - _extract_start_pos
		var fwd_vec: Vector3 = Vector3(-sin(_hover_yaw), 0.0, -cos(_hover_yaw))
		_early_extract_disp = Vector2(disp.dot(fwd_vec), disp.y)

	var tan_v: Vector3 = _eval_hermite_tangent(u)
	var horiz_tan: Vector3 = Vector3(tan_v.x, 0.0, tan_v.z)
	_cur_yaw = _hover_yaw
	_max_liftoff_yaw_delta_deg = maxf(_max_liftoff_yaw_delta_deg, rad_to_deg(absf(angle_difference(_hover_yaw, _cur_yaw))))

	# Aggressive nose-down thrust dip on liftoff (negative pitch = nose DOWN in Godot)
	# transitioning smoothly through level into a dramatic diagonal climb-out attitude.
	var horiz_len: float = horiz_tan.length()
	var climb_angle_rad: float = atan2(tan_v.y, maxf(horiz_len, 0.001))
	var climb_pitch: float = clampf(climb_angle_rad * 0.56, deg_to_rad(EXTRACT_CLIMB_PITCH_MIN_DEG), deg_to_rad(EXTRACT_CLIMB_PITCH_MAX_DEG))
	var dip_rad: float = deg_to_rad(EXTRACT_THRUST_DIP_PITCH_DEG)
	var dip_in: float = smoothstep(0.0, 0.06, t)
	var pull_up: float = smoothstep(0.18, 0.62, t)
	var thrust_pitch: float = lerpf(_extract_start_pitch, dip_rad, dip_in)
	var pitch_target: float = lerpf(thrust_pitch, climb_pitch, pull_up)
	var pitch_rate: float = 14.0 if t < 0.24 else 7.5
	_cur_pitch = lerpf(_cur_pitch, pitch_target, 1.0 - exp(-pitch_rate * dt))
	_cur_roll = lerpf(_cur_roll, 0.0, 1.0 - exp(-8.0 * dt))

	var pitch_deg: float = rad_to_deg(_cur_pitch)
	if not _extract_pitch_sampled:
		_extract_pitch_sampled = true
		_extract_pitch_min_deg = pitch_deg
		_extract_pitch_max_deg = pitch_deg
	else:
		_extract_pitch_min_deg = minf(_extract_pitch_min_deg, pitch_deg)
		_extract_pitch_max_deg = maxf(_extract_pitch_max_deg, pitch_deg)

	if _phase_time >= EXTRACT_DURATION:
		_finish_mission(from_test_tick)


func _finish_mission(from_test_tick: bool) -> void:
	_door_open_t = 0.0
	_searchlight_intensity = 0.0
	_cur_pos = _extract_end
	_apply_pose_transform()
	_apply_door_positions()
	if not _is_headless():
		_shutdown_vfx_and_audio()
	_set_phase(Phase.FINISHED)
	mission_completed.emit(self)
	set_process(false)
	if not from_test_tick and is_inside_tree():
		queue_free()


func _apply_hover_micro_turbulence(base_pitch_rad: float, amp_scale: float) -> void:
	var t: float = _hover_time
	var bob_y: float = (HOVER_BOB_AMP * sin(t * 2.15) + 0.035 * sin(t * 4.70 + 0.9)) * amp_scale
	var sway_x: float = 0.08 * sin(t * 1.15) * amp_scale
	var right_vec: Vector3 = Vector3(cos(_hover_yaw), 0.0, -sin(_hover_yaw))
	_cur_pos = _hover_pos + Vector3(0.0, bob_y, 0.0) + right_vec * sway_x
	_cur_yaw = _hover_yaw
	var att_rad: float = deg_to_rad(HOVER_ATTITUDE_DEG) * amp_scale
	_cur_pitch = base_pitch_rad + att_rad * sin(t * 1.65 + 0.4)
	_cur_roll = att_rad * sin(t * 1.35 + 1.9)


# ==============================================================================
# TROOPER DEPLOYMENT & OVERWATCH COVER FIRE
# ==============================================================================

func _get_drop_interval() -> float:
	if _drop_count <= 4:
		return TROOPER_DROP_INTERVAL
	return clampf(1.85 / float(_drop_count), 0.10, TROOPER_DROP_INTERVAL)


func _emit_trooper_deploy(slot_index: int) -> void:
	var is_left: bool = (slot_index % 2 == 0)
	var single_side: bool = false
	if _deploy_side == "left":
		is_left = true
		single_side = true
	elif _deploy_side == "right":
		is_left = false
		single_side = true
	var side: String = "left" if is_left else "right"
	var drop_pos: Vector3 = _get_marker_world_pos(_bay_drop_left, FALLBACK_BAY_DROP_LEFT) if is_left else _get_marker_world_pos(_bay_drop_right, FALLBACK_BAY_DROP_RIGHT)

	var b: Basis = _get_world_basis()
	var fwd: Vector3 = Vector3(-b.z.x, 0.0, -b.z.z)
	fwd = fwd.normalized() if fwd.length_squared() > 0.0001 else Vector3(-sin(_hover_yaw), 0.0, -cos(_hover_yaw))
	var right_h: Vector3 = Vector3(b.x.x, 0.0, b.x.z)
	right_h = right_h.normalized() if right_h.length_squared() > 0.0001 else Vector3(cos(_hover_yaw), 0.0, -sin(_hover_yaw))

	var side_sign: float = -1.0 if is_left else 1.0
	var fwd_spd: float = DEPLOY_FORWARD_SPEED if single_side else DEPLOY_BOTH_FORWARD_SPEED
	var lat_spd: float = DEPLOY_LATERAL_SPEED
	if single_side:
		# Spread clones organically across the wide open doorway so they charge out in a squad line.
		var lane_count: int = DEPLOY_DOOR_Z_STAGGER.size()
		var z_off: float = float(DEPLOY_DOOR_Z_STAGGER[slot_index % lane_count])
		drop_pos += Vector3(b.z.x, 0.0, b.z.z) * z_off
		if _drop_count > 4:
			var row: int = int(slot_index / lane_count)
			var row_mod: int = row % 3
			drop_pos += right_h * (side_sign * (0.28 * float(row_mod)))
			fwd_spd += (float((slot_index * 37) % 5) - 2.0) * 0.28
			lat_spd += 0.35 * float(row_mod)

	var horiz_vel: Vector3 = right_h * (side_sign * lat_spd) + fwd * fwd_spd
	var launch_vel: Vector3 = horiz_vel + Vector3(0.0, DEPLOY_VERTICAL_SPEED, 0.0)
	var deploy_yaw: float = atan2(-horiz_vel.x, -horiz_vel.z) if horiz_vel.length_squared() > 0.0001 else _hover_yaw

	_deployed_count += 1
	_trigger_drop_wash_puff(drop_pos)
	trooper_deploy_requested.emit(drop_pos, launch_vel, deploy_yaw, slot_index, side)


func _trigger_drop_wash_puff(world_pos: Vector3) -> void:
	if _is_headless() or not is_instance_valid(_drop_puff_particles) or not is_inside_tree():
		return
	_drop_puff_particles.global_position = world_pos + Vector3(0.0, -0.35, 0.0)
	_drop_puff_particles.restart()
	_drop_puff_particles.emitting = true


func _pick_cover_fire_target(burst_index: int, origin: Vector3) -> Vector3:
	if is_inside_tree():
		var tree: SceneTree = get_tree()
		if tree != null:
			var best_pos: Vector3 = Vector3.ZERO
			var best_dist_sq: float = COVER_FIRE_MAX_RANGE * COVER_FIRE_MAX_RANGE
			var found: bool = false
			for raw_n: Variant in tree.get_nodes_in_group("jedi"):
				if not is_instance_valid(raw_n):
					continue
				var j: Node3D = raw_n as Node3D
				if j == null or not j.is_inside_tree():
					continue
				var dead_val: Variant = j.get("is_dead")
				if dead_val is bool and bool(dead_val):
					continue
				var jpos: Vector3 = j.global_position
				if jpos.z < COVER_FIRE_TERRACE_MIN_Z:
					continue
				var dsq: float = origin.distance_squared_to(jpos)
				if dsq <= best_dist_sq:
					best_dist_sq = dsq
					best_pos = jpos + Vector3(0.0, 1.15, 0.0)
					found = true
			if found:
				return best_pos
	return COVER_FIRE_FALLBACK_L if (burst_index % 2 == 0) else COVER_FIRE_FALLBACK_R


func _fire_twin_cover_burst(burst_index: int) -> void:
	var muzzle_l: Vector3 = _get_marker_world_pos(_turret_muzzle_l, FALLBACK_TURRET_L)
	var muzzle_r: Vector3 = _get_marker_world_pos(_turret_muzzle_r, FALLBACK_TURRET_R)
	var mid_pos: Vector3 = muzzle_l.lerp(muzzle_r, 0.5)
	var target_pos: Vector3 = _pick_cover_fire_target(burst_index, mid_pos)

	# Slight alternating lateral offset across twin barrels for realistic dispersion.
	var lateral_spread: float = 0.45 if (burst_index % 2 == 0) else -0.45
	var b: Basis = _get_world_basis()
	var spread_vec: Vector3 = b.x * lateral_spread

	var dir_l: Vector3 = target_pos - spread_vec * 0.5 - muzzle_l
	var dir_r: Vector3 = target_pos + spread_vec * 0.5 - muzzle_r
	var fallback_fwd: Vector3 = (-b.z + Vector3(0.0, -0.35, 0.0)).normalized()
	dir_l = dir_l.normalized() if dir_l.length_squared() > 0.0001 else fallback_fwd
	dir_r = dir_r.normalized() if dir_r.length_squared() > 0.0001 else fallback_fwd

	_spawn_green_laser_bolt(muzzle_l, dir_l)
	_spawn_green_laser_bolt(muzzle_r, dir_r)

	_muzzle_flash_timer = MUZZLE_FLASH_DURATION
	_play_3d_sfx("laat_laser_cannon", mid_pos, -1.0)


func _spawn_green_laser_bolt(origin: Vector3, dir: Vector3) -> void:
	if not is_inside_tree():
		return
	var tree: SceneTree = get_tree()
	var bolt_parent: Node = tree.current_scene if tree != null and tree.current_scene != null else get_parent()
	if bolt_parent == null:
		return
	if _cached_bolt_script == null and ResourceLoader.exists(BLASTER_BOLT_SCRIPT_PATH):
		_cached_bolt_script = load(BLASTER_BOLT_SCRIPT_PATH) as Script
	if _cached_bolt_script == null:
		return
	# Configure color/speed/damage before add_child() so BlasterBolt._ready() builds green shader & light directly.
	var bolt_obj: Variant = _cached_bolt_script.call("new")
	var bolt: Node3D = bolt_obj as Node3D if is_instance_valid(bolt_obj) else null
	if bolt == null:
		return
	bolt.set("bolt_color", LAAT_LASER_COLOR)
	bolt.set("speed", LAAT_BOLT_SPEED)
	bolt.set("damage", LAAT_BOLT_DAMAGE)
	bolt.set("lifetime", LAAT_BOLT_LIFETIME)
	bolt_parent.add_child(bolt)
	if bolt.has_method("launch"):
		bolt.call("launch", origin, dir, self, "trooper")


# ==============================================================================
# POSE, DOOR & VFX UPDATES (ZERO PER-FRAME ALLOCATIONS)
# ==============================================================================

func _compute_pose_basis() -> Basis:
	return Basis(Vector3.UP, _cur_yaw) * Basis(Vector3.RIGHT, _cur_pitch) * Basis(Vector3.BACK, _cur_roll)


func _apply_pose_transform() -> void:
	var b: Basis = _compute_pose_basis()
	if is_inside_tree():
		global_transform = Transform3D(b, _cur_pos)
	else:
		transform = Transform3D(b, _cur_pos)


func _get_world_pos() -> Vector3:
	return global_position if is_inside_tree() else _cur_pos


func _get_world_basis() -> Basis:
	return global_basis if is_inside_tree() else _compute_pose_basis()


func _get_marker_local_in_model(marker: Node3D, fallback_local: Vector3) -> Vector3:
	if not is_instance_valid(marker):
		return fallback_local
	var p: Vector3 = Vector3.ZERO
	var mi: MeshInstance3D = marker as MeshInstance3D
	if mi != null and mi.mesh != null:
		p = mi.mesh.get_aabb().get_center()
	var cur: Node = marker
	while is_instance_valid(cur) and cur != _model_root and cur != self:
		var c3d: Node3D = cur as Node3D
		if c3d != null:
			p = c3d.transform * p
		cur = cur.get_parent()
	return p


func _get_marker_world_pos(marker: Node3D, fallback_local: Vector3) -> Vector3:
	var local_p: Vector3 = _get_marker_local_in_model(marker, fallback_local)
	if is_inside_tree() and is_instance_valid(_model_root) and _model_root.is_inside_tree():
		return _model_root.to_global(local_p)
	return _cur_pos + _compute_pose_basis() * local_p


func _apply_door_positions() -> void:
	var s: float = smoothstep(0.0, 1.0, clampf(_door_open_t, 0.0, 1.0))
	if is_instance_valid(_door_left):
		_door_left.position = _door_left_rest + Vector3(-DOOR_SLIDE_OUT_X * s, 0.0, DOOR_SLIDE_BACK_Z * s)
	if is_instance_valid(_door_right):
		_door_right.position = _door_right_rest + Vector3(DOOR_SLIDE_OUT_X * s, 0.0, DOOR_SLIDE_BACK_Z * s)


func _sync_vfx_immediate() -> void:
	if _is_headless():
		return
	_ensure_vfx_built()
	_update_vfx(0.0)
	# Pre-warm repulsor downdraft dust ring in showcase hover so frame 1 is immediately rich.
	if _showcase_hover_locked and is_instance_valid(_repulsor_particles):
		_repulsor_particles.preprocess = 1.6
		_repulsor_particles.emitting = true
		_repulsor_particles.restart()


func _update_vfx(dt: float) -> void:
	if not _vfx_built:
		return

	# 1. Warm amber troop-bay cabin light
	if is_instance_valid(_cabin_light):
		var door_s: float = smoothstep(0.0, 1.0, clampf(_door_open_t, 0.0, 1.0))
		var cabin_e: float = door_s * CABIN_LIGHT_MAX_ENERGY
		_cabin_light.light_energy = cabin_e
		_cabin_light.visible = cabin_e > 0.02

	# 2. Twin nose searchlights with altitude-aware pitch & soft atmospheric shafts
	var sl_max_e: float = SEARCHLIGHT_ENERGY_MOBILE if _is_mobile else SEARCHLIGHT_ENERGY_PC
	var sl_active: bool = _searchlight_intensity > 0.01 and _phase != Phase.IDLE_PARKED and _phase != Phase.FINISHED
	var alt: float = maxf(_cur_pos.y, 0.0)
	var high_t: float = smoothstep(0.8, 12.0, alt)
	var base_pitch_deg: float = lerpf(-9.5, -28.0, high_t)
	var sweep_yaw_l: float = deg_to_rad(-5.0 + 7.5 * sin(_elapsed_time * 0.75))
	var sweep_yaw_r: float = deg_to_rad(5.0 + 7.5 * sin(_elapsed_time * 0.75 + 1.2))
	var sweep_pitch: float = deg_to_rad(base_pitch_deg + 2.2 * sin(_elapsed_time * 0.55))
	if _showcase_hover_locked:
		sweep_yaw_l = deg_to_rad(-4.5)
		sweep_yaw_r = deg_to_rad(4.5)
		sweep_pitch = deg_to_rad(base_pitch_deg)

	if is_instance_valid(_spot_l):
		_spot_l.visible = sl_active
		_spot_l.light_energy = sl_max_e * _searchlight_intensity
		_spot_l.rotation = Vector3(sweep_pitch, sweep_yaw_l, 0.0)
	if is_instance_valid(_spot_r):
		_spot_r.visible = sl_active
		_spot_r.light_energy = sl_max_e * _searchlight_intensity
		_spot_r.rotation = Vector3(sweep_pitch, sweep_yaw_r, 0.0)
	if is_instance_valid(_beam_mesh_l):
		_beam_mesh_l.visible = sl_active
	if is_instance_valid(_beam_mesh_r):
		_beam_mesh_r.visible = sl_active
	if _beam_mat != null:
		var beam_amp: float = (0.09 if _is_mobile else 0.14) * _searchlight_intensity
		_beam_mat.set_shader_parameter("intensity", beam_amp if sl_active else 0.0)

	# 3. Repulsor downdraft dust/ash ring
	if is_instance_valid(_repulsor_particles):
		var alt_above_hover: float = _cur_pos.y - _hover_pos.y
		var flight_active: bool = _phase != Phase.IDLE_PARKED and _phase != Phase.FINISHED
		var want_emit: bool = _showcase_hover_locked or (flight_active and alt_above_hover < REPULSOR_ACTIVE_ALTITUDE)
		if _repulsor_particles.emitting != want_emit:
			_repulsor_particles.emitting = want_emit

	# 4. Green chin-turret muzzle flash (strictly active only while firing)
	var flash_k: float = clampf(_muzzle_flash_timer / MUZZLE_FLASH_DURATION, 0.0, 1.0)
	var showcase_turret_glow: bool = false
	var show_muzzle: bool = (flash_k > 0.01) or showcase_turret_glow
	if _muzzle_mat != null and show_muzzle:
		var m_alpha: float = flash_k * flash_k if flash_k > 0.01 else (0.58 + 0.14 * sin(_elapsed_time * 5.2))
		_muzzle_mat.albedo_color = Color(0.55, 1.0, 0.65, clampf(m_alpha, 0.0, 0.95))
		_muzzle_mat.emission_energy_multiplier = 9.0 * flash_k if flash_k > 0.01 else 5.4
	if is_instance_valid(_muzzle_core_l):
		_muzzle_core_l.visible = show_muzzle
		if show_muzzle:
			var sc: float = lerpf(0.65, 1.45, flash_k) if flash_k > 0.01 else 0.85
			_muzzle_core_l.scale = Vector3(sc, sc, sc)
	if is_instance_valid(_muzzle_core_r):
		_muzzle_core_r.visible = show_muzzle
		if show_muzzle:
			var sc_r: float = lerpf(0.65, 1.45, flash_k) if flash_k > 0.01 else 0.85
			_muzzle_core_r.scale = Vector3(sc_r, sc_r, sc_r)
	if is_instance_valid(_muzzle_streak_l):
		_muzzle_streak_l.visible = show_muzzle
	if is_instance_valid(_muzzle_streak_r):
		_muzzle_streak_r.visible = show_muzzle
	if is_instance_valid(_muzzle_light):
		_muzzle_light.visible = show_muzzle
		if flash_k > 0.01:
			_muzzle_light.light_energy = 7.5 * flash_k * flash_k
		elif showcase_turret_glow:
			_muzzle_light.light_energy = 3.2 + 0.45 * sin(_elapsed_time * 5.2)
		else:
			_muzzle_light.light_energy = 0.0

	# 5. Engine glow emission modulation
	if not _engine_glow_mats.is_empty():
		var mult: float = _compute_engine_glow_multiplier()
		var n_mats: int = _engine_glow_mats.size()
		for i: int in n_mats:
			var mat: StandardMaterial3D = _engine_glow_mats[i]
			if mat != null:
				mat.emission_energy_multiplier = _engine_glow_base_energies[i] * mult

	# Suppress unused parameter warning when dt is 0.0 in immediate sync
	if dt < 0.0:
		return


func _compute_engine_glow_multiplier() -> float:
	match _phase:
		Phase.IDLE_PARKED:
			return 0.55 + 0.10 * sin(_elapsed_time * 2.4)
		Phase.APPROACH:
			return 1.38 + 0.16 * sin(_elapsed_time * 11.0)
		Phase.FLARE_HOVER:
			return 1.88 + 0.22 * sin(_elapsed_time * 15.5)
		Phase.DOORS_OPEN_AND_DROP, Phase.OVERWATCH_COVER_FIRE:
			return 1.45 if _showcase_hover_locked else (1.32 + 0.14 * sin(_elapsed_time * 9.2))
		Phase.EXTRACT_ASCENT:
			var surge_t: float = clampf(_phase_time / EXTRACT_DURATION, 0.0, 1.0)
			return lerpf(1.45, 2.85, smoothstep(0.0, 0.42, surge_t)) + 0.22 * sin(_elapsed_time * 22.0)
		_:
			return 0.0


func _shutdown_vfx_and_audio() -> void:
	if is_instance_valid(_spot_l):
		_spot_l.visible = false
		_spot_l.light_energy = 0.0
	if is_instance_valid(_spot_r):
		_spot_r.visible = false
		_spot_r.light_energy = 0.0
	if is_instance_valid(_beam_mesh_l):
		_beam_mesh_l.visible = false
	if is_instance_valid(_beam_mesh_r):
		_beam_mesh_r.visible = false
	if is_instance_valid(_cabin_light):
		_cabin_light.visible = false
		_cabin_light.light_energy = 0.0
	if is_instance_valid(_repulsor_particles):
		_repulsor_particles.emitting = false
	if is_instance_valid(_muzzle_core_l):
		_muzzle_core_l.visible = false
	if is_instance_valid(_muzzle_core_r):
		_muzzle_core_r.visible = false
	if is_instance_valid(_muzzle_streak_l):
		_muzzle_streak_l.visible = false
	if is_instance_valid(_muzzle_streak_r):
		_muzzle_streak_r.visible = false
	if is_instance_valid(_muzzle_light):
		_muzzle_light.visible = false
		_muzzle_light.light_energy = 0.0
	if _engine_audio != null and is_instance_valid(_engine_audio):
		_engine_audio.stop()


# ==============================================================================
# AUDIO & PROXIMITY CAMERA RUMBLE
# ==============================================================================

func _get_audio_manager() -> Node:
	if not is_inside_tree():
		return null
	return get_node_or_null("/root/AudioManager")


func _play_3d_sfx(sfx_name: String, world_pos: Vector3, volume_db: float = 0.0) -> void:
	if _is_headless() or not is_inside_tree():
		return
	var am: Node = _get_audio_manager()
	if am != null and am.has_method("play_3d"):
		am.call("play_3d", sfx_name, world_pos, volume_db)


func _sync_audio_immediate() -> void:
	if _is_headless() or not is_inside_tree():
		return
	_ensure_engine_audio()
	if _engine_audio == null or not is_instance_valid(_engine_audio):
		return
	_engine_audio.pitch_scale = clampf(_engine_pitch_cur, ENGINE_PITCH_MIN, ENGINE_PITCH_MAX)
	_engine_audio.volume_db = _engine_vol_cur
	if _phase != Phase.FINISHED and not _engine_audio.playing:
		_engine_audio.play()


func _update_audio(dt: float) -> void:
	if _engine_audio == null or not is_instance_valid(_engine_audio):
		return
	if _phase == Phase.FINISHED:
		if _engine_audio.playing:
			_engine_audio.stop()
		return
	if not _engine_audio.playing:
		_engine_audio.play()

	var target_pitch: float = 0.96
	var target_vol: float = ENGINE_ACTIVE_VOLUME_DB
	match _phase:
		Phase.IDLE_PARKED:
			target_pitch = ENGINE_PITCH_MIN
			target_vol = ENGINE_PARKED_VOLUME_DB
		Phase.APPROACH:
			var at: float = clampf(_phase_time / APPROACH_DURATION, 0.0, 1.0)
			target_pitch = lerpf(1.18, 1.02, at)
			target_vol = ENGINE_ACTIVE_VOLUME_DB
		Phase.FLARE_HOVER:
			var ft: float = clampf(_phase_time / FLARE_HOVER_DURATION, 0.0, 1.0)
			target_pitch = lerpf(1.12, 0.98, ft)
			target_vol = -1.5
		Phase.DOORS_OPEN_AND_DROP, Phase.OVERWATCH_COVER_FIRE:
			target_pitch = 0.96 + 0.02 * sin(_hover_time * 1.9)
			target_vol = ENGINE_ACTIVE_VOLUME_DB
		Phase.EXTRACT_ASCENT:
			var et: float = clampf(_phase_time / EXTRACT_DURATION, 0.0, 1.0)
			target_pitch = lerpf(1.04, ENGINE_PITCH_MAX, smoothstep(0.0, 0.42, et))
			target_vol = lerpf(0.0, -16.0, smoothstep(0.68, 1.0, et))

	var k_rate: float = 9.0 if _phase == Phase.EXTRACT_ASCENT else 5.0
	var k: float = 1.0 - exp(-k_rate * dt)
	_engine_pitch_cur = lerpf(_engine_pitch_cur, clampf(target_pitch, ENGINE_PITCH_MIN, ENGINE_PITCH_MAX), k)
	_engine_vol_cur = lerpf(_engine_vol_cur, target_vol, k)
	_engine_audio.pitch_scale = _engine_pitch_cur
	_engine_audio.volume_db = _engine_vol_cur


func _update_camera_rumble(dt: float) -> void:
	if not is_inside_tree() or _phase == Phase.IDLE_PARKED or _phase == Phase.FINISHED:
		return
	var alt_above_hover: float = _cur_pos.y - _hover_pos.y
	if not _showcase_hover_locked and _phase == Phase.APPROACH and alt_above_hover > REPULSOR_ACTIVE_ALTITUDE:
		return
	if _phase == Phase.EXTRACT_ASCENT and alt_above_hover > REPULSOR_ACTIVE_ALTITUDE:
		return

	var vp: Viewport = get_viewport()
	if vp == null:
		return
	var cam: Camera3D = vp.get_camera_3d()
	if not is_instance_valid(cam) or not cam.is_inside_tree():
		return
	var dist: float = _cur_pos.distance_to(cam.global_position)
	if dist >= CAMERA_RUMBLE_RADIUS:
		return

	var lin: float = clampf(1.0 - dist / CAMERA_RUMBLE_RADIUS, 0.0, 1.0)
	var falloff: float = lin * lin
	var rig: Node = _find_camera_rig(cam)
	if not is_instance_valid(rig):
		return

	if rig.has_method("add_trauma"):
		rig.call("add_trauma", 0.10 * falloff * dt * 4.0)
	elif rig.has_method("add_shake"):
		var xrm: Node = get_node_or_null("/root/XRManager")
		if is_instance_valid(xrm) and xrm.has_method("is_vr_active") and bool(xrm.call("is_vr_active")):
			return
		_rumble_accum += dt
		if _rumble_accum >= CAMERA_RUMBLE_PULSE_INTERVAL:
			_rumble_accum = 0.0
			rig.call("add_shake", clampf(0.15 * falloff, 0.0, 0.16))


func _find_camera_rig(cam: Camera3D) -> Node:
	if not is_instance_valid(cam):
		return null
	var cur: Node = cam.get_parent()
	for _depth: int in 4:
		if not is_instance_valid(cur):
			break
		if cur.has_method("add_trauma") or cur.has_method("add_shake"):
			return cur
		cur = cur.get_parent()
	var root_rig: Node = get_node_or_null("/root/CameraRig")
	if is_instance_valid(root_rig) and (root_rig.has_method("add_trauma") or root_rig.has_method("add_shake")):
		return root_rig
	return null
