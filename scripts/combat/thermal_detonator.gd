class_name ThermalDetonator
extends Node3D
## Battlefront II (2017) + The Division 2 + Synapse Republic Class-A Thermal Detonator.
##
## Features:
## - Swept physics parabolic flight with deterministic `simulate_trajectory()` mirror for 3D aim arcs.
## - Sculpted thermal_detonator.glb (fallback brushed titanium sphere) + pulsing red LED & light.
## - Division 3D world ground-projected blast-radius warning ring (`tactical_blast_ring.gdshader` + safe fallback).
## - Warm non-shrill warning beep (0.82 -> 1.05 pitch in final 0.5 s) + mechanical `play_pin_pull()` helper.
## - Unblockable concussive splash blast (110 center dmg, 6.2 m radius, ragdoll scatter) —
##   breaks through held Jedi lightsaber block, AND Jedi can Force-Push / Force-Catch & Return it
##   for direct impact detonation into 501st Clone squads with full kill credit!

signal detonated(pos: Vector3, affected: Array)
signal bounced(pos: Vector3)

const MODEL_PATH := "res://assets/weapons/thermal_detonator.glb"
const BLAST_RING_SHADER_PATH := "res://assets/shaders/tactical_blast_ring.gdshader"
const LAYER_WORLD := 1
const LAYER_CHARACTER := 2
const LAYER_PROP := 4
const WORLD_PROP_MASK := LAYER_WORLD | LAYER_PROP
const FORCE_RETURN_MASK := LAYER_WORLD | LAYER_CHARACTER | LAYER_PROP
const GRAVITY := 14.5
const FUSE_DURATION := 1.65
const BLAST_RADIUS := 6.2
const MAX_DAMAGE := 110.0
const MIN_DAMAGE := 28.0
const BLAST_KNOCKBACK := 15.5
const RADIUS_M := 0.055
const BOUNCE_RESTITUTION := 0.42
const BOUNCE_TANGENT_DAMP := 0.68
const MAX_BOUNCES := 5
const FORCE_RETURN_PROXIMITY_M := 0.72
const RING_RAYCAST_DEPTH := 5.0
const UNBLOCKABLE_WARN_COOLDOWN_MSEC := 900

const RING_COLOR_HOSTILE := Color(1.0, 0.20, 0.10, 1.0)
const RING_COLOR_FORCE := Color(0.24, 0.88, 1.0, 1.0)

var velocity: Vector3 = Vector3.ZERO
var thrower: Node3D = null
var team: String = "trooper"
var is_remote_visual: bool = false
var fuse_remaining: float = FUSE_DURATION
var was_force_pushed: bool = false
var is_force_grabbed: bool = false
var was_force_caught: bool = false
var force_returned: bool = false
var was_force_thrown: bool = false
var force_holder: Node3D = null
var _force_target: Vector3 = Vector3.ZERO
var _has_force_target: bool = false

var _detonated: bool = false
var _settled: bool = false
var _bounces: int = 0
var _beep_timer: float = 0.14
var _beep_count: int = 0
var _spin_axis: Vector3 = Vector3(1.0, 0.35, 0.2).normalized()
var _spin_speed: float = 11.0
var _visual_root: Node3D = null
var _led_mat: StandardMaterial3D = null
var _led_light: OmniLight3D = null
var _led_flash: float = 0.0
var _exclude: Array[RID] = []
var _unblockable_warned: bool = false
var _last_floor_normal: Vector3 = Vector3.UP

## Ground-projected Division tactical blast-radius warning ring.
var _blast_ring_mesh: MeshInstance3D = null
var _blast_ring_shader_mat: ShaderMaterial = null
var _blast_ring_fallback_mat: StandardMaterial3D = null
var _blast_ring_inner_mesh: MeshInstance3D = null
var _blast_ring_inner_mat: StandardMaterial3D = null
var _ballistic_ray_query: PhysicsRayQueryParameters3D = null
var _ring_ray_query: PhysicsRayQueryParameters3D = null

static var _cached_model_scene: PackedScene = null
static var _model_checked: bool = false
static var _cached_ring_shader: Shader = null
static var _ring_shader_checked: bool = false
static var _cached_ring_quad: QuadMesh = null
static var _cached_fallback_outer_ring: ArrayMesh = null
static var _cached_fallback_inner_disc: ArrayMesh = null
static var _last_unblockable_warn_msec: int = 0


func _ready() -> void:
	add_to_group("thermal_detonators")
	add_to_group("projectiles")
	_ensure_ray_queries()
	_build_visual()
	_build_blast_ring()


func _exit_tree() -> void:
	_exclude.clear()
	_ballistic_ray_query = null
	_ring_ray_query = null


static func create(parent: Node, origin: Vector3, init_vel: Vector3, thrower_node: Node3D, team_name: String = "trooper", remote_visual: bool = false) -> ThermalDetonator:
	var det := ThermalDetonator.new()
	det.is_remote_visual = remote_visual
	parent.add_child(det)
	det.launch(origin, init_vel, thrower_node, team_name)
	return det


## Plays the mechanical thumb-slider / pin-pull click cleanly (safe before or after spawning a detonator).
static func play_pin_pull(world_pos: Vector3 = Vector3.ZERO, volume_db: float = -4.5) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var has_pin: bool = AudioManager.has_method("get_stream") and AudioManager.get_stream("grenade_pin_pull") != null
	if world_pos != Vector3.ZERO:
		if has_pin:
			AudioManager.play_3d("grenade_pin_pull", world_pos, volume_db, 0.03, 1.0)
		else:
			AudioManager.play_3d("weapon_swap", world_pos, volume_db - 2.5, 0.04, 1.08)
	else:
		if has_pin:
			AudioManager.play_2d("grenade_pin_pull", volume_db)
		else:
			AudioManager.play_2d("weapon_swap", volume_db - 2.5)


## Deterministic static trajectory simulator mirroring `_step_ballistics()` constants (gravity, radius,
## bounce restitution, tangent damping, settle threshold) so TrooperController renders pixel-accurate
## Division 2 3D parabolic bounce arcs and floor landing rings.
static func simulate_trajectory(
	space: PhysicsDirectSpaceState3D,
	origin: Vector3,
	init_vel: Vector3,
	exclude: Array[RID],
	max_time: float = FUSE_DURATION,
	step: float = 0.04
) -> Dictionary:
	var points: PackedVector3Array = PackedVector3Array()
	var pos: Vector3 = origin
	var vel: Vector3 = init_vel
	var dt_step: float = clampf(step, 0.01, 0.25)
	var total_t: float = maxf(max_time, 0.0)
	var elapsed: float = 0.0
	var bounces: int = 0
	var settled: bool = false
	var has_bounce: bool = false
	var bounce_pos: Vector3 = origin
	var landing_normal: Vector3 = Vector3.UP

	points.append(pos)
	var q: PhysicsRayQueryParameters3D = null
	if space != null:
		q = PhysicsRayQueryParameters3D.new()
		q.collision_mask = WORLD_PROP_MASK
		q.exclude = exclude
		q.collide_with_areas = false
		q.collide_with_bodies = true
		q.hit_from_inside = false

	while elapsed < total_t and not settled:
		var dt: float = minf(dt_step, total_t - elapsed)
		elapsed += dt
		vel.y -= GRAVITY * dt
		var step_vec: Vector3 = vel * dt
		var dist: float = step_vec.length()
		if dist < 0.0001:
			continue
		if space == null or q == null:
			pos += step_vec
			points.append(pos)
			continue
		var dir: Vector3 = step_vec / dist
		q.from = pos
		q.to = pos + dir * (dist + RADIUS_M)
		var hit: Dictionary = space.intersect_ray(q)
		if hit.is_empty():
			pos += step_vec
			points.append(pos)
			continue
		var hit_pos: Vector3 = hit["position"]
		var hit_nrm: Vector3 = hit["normal"]
		if hit_nrm.length_squared() < 0.0001:
			hit_nrm = Vector3.UP
		else:
			hit_nrm = hit_nrm.normalized()
		pos = hit_pos + hit_nrm * (RADIUS_M + 0.006)
		landing_normal = hit_nrm
		if not has_bounce:
			has_bounce = true
			bounce_pos = pos
		points.append(pos)
		var vn: float = vel.dot(hit_nrm)
		var v_normal: Vector3 = hit_nrm * vn
		var v_tangent: Vector3 = vel - v_normal
		bounces += 1
		vel = v_tangent * BOUNCE_TANGENT_DAMP - v_normal * BOUNCE_RESTITUTION
		if bounces >= MAX_BOUNCES or (hit_nrm.y > 0.72 and vel.length() < 1.35):
			vel = Vector3.ZERO
			settled = true

	var landing_pos: Vector3 = pos
	if not has_bounce:
		bounce_pos = landing_pos
	# If airborne at fuse expiration near a floor, sample floor normal cleanly for preview ring alignment.
	if not settled and space != null and q != null:
		q.from = landing_pos + Vector3(0.0, 0.08, 0.0)
		q.to = landing_pos - Vector3(0.0, 0.65, 0.0)
		var floor_hit: Dictionary = space.intersect_ray(q)
		if not floor_hit.is_empty():
			var fn: Vector3 = floor_hit["normal"]
			if fn.length_squared() > 0.0001:
				landing_normal = fn.normalized()

	return {
		"points": points,
		"landing_pos": landing_pos,
		"landing_normal": landing_normal,
		"bounce_pos": bounce_pos,
		"has_bounce": has_bounce,
		"bounces": bounces,
		"settled": settled,
	}


func is_force_returned() -> bool:
	return force_returned or was_force_thrown or was_force_pushed


func launch(origin: Vector3, init_vel: Vector3, thrower_node: Node3D, team_name: String = "trooper") -> void:
	if is_inside_tree():
		global_position = origin
	else:
		position = origin
	var safe_thrower: Node3D = thrower_node if is_instance_valid(thrower_node) else null
	velocity = init_vel
	thrower = safe_thrower
	team = team_name
	fuse_remaining = FUSE_DURATION
	was_force_pushed = false
	is_force_grabbed = false
	was_force_caught = false
	force_returned = false
	was_force_thrown = false
	force_holder = null
	_has_force_target = false
	_detonated = false
	_settled = false
	_bounces = 0
	_beep_timer = 0.12
	_beep_count = 0
	_unblockable_warned = false
	_last_floor_normal = Vector3.UP
	_exclude.clear()
	if safe_thrower != null and safe_thrower is CollisionObject3D:
		_exclude.append((safe_thrower as CollisionObject3D).get_rid())
	if is_inside_tree():
		_update_blast_ring()
	if AudioManager.has_method("report_noise"):
		AudioManager.report_noise(origin, 18.0, team_name)


## Jedi Force Push counterplay: blasts an incoming enemy Thermal Detonator straight back at the clones!
func apply_force_push_deflect(new_vel: Vector3, pusher: Node3D) -> void:
	if _detonated:
		return
	velocity = new_vel
	_settled = false
	_bounces = 0
	was_force_pushed = true
	force_returned = true
	is_force_grabbed = false
	force_holder = null
	_has_force_target = false
	if pusher != null and is_instance_valid(pusher):
		thrower = pusher
		var p_team: Variant = pusher.get("team")
		if p_team != null and str(p_team) != "":
			team = str(p_team)
		else:
			team = "jedi"
		_exclude.clear()
		var p_col := pusher as CollisionObject3D
		if p_col != null:
			_exclude.append(p_col.get_rid())
	fuse_remaining = maxf(fuse_remaining, 0.95)
	_spin_speed = 18.0
	VfxManager.spawn_spark_burst(global_position, Color(0.45, 0.90, 1.0), 12)
	VfxManager.spawn_impact_flash(global_position, Color(0.45, 0.88, 1.0), 6.0, 8.0, 0.16)
	if AudioManager.has_method("get_stream") and AudioManager.get_stream("force_whip_throw") != null:
		AudioManager.play_3d("force_whip_throw", global_position, -2.5, 0.04, 0.92)
	else:
		AudioManager.play_3d("force_push_release", global_position, -2.5, 0.04, 0.86)


## v1.31.0 I3 + Synapse: Jedi mid-air Telekinetic Force-Grab/Catch on an enemy Thermal Detonator!
## Pauses/extends the fuse and flips ownership to the Jedi so it can be hurled straight back at the Clones!
func enter_force_grab(grabber: Node3D) -> void:
	if _detonated:
		return
	is_force_grabbed = true
	was_force_caught = true
	force_holder = grabber if is_instance_valid(grabber) else null
	_settled = false
	_bounces = 0
	velocity = Vector3.ZERO
	_has_force_target = false
	fuse_remaining = maxf(fuse_remaining, 2.2)
	if grabber != null and is_instance_valid(grabber):
		thrower = grabber
		var p_team: Variant = grabber.get("team")
		team = str(p_team) if (p_team != null and str(p_team) != "") else "jedi"
		_exclude.clear()
		var p_col := grabber as CollisionObject3D
		if p_col != null:
			_exclude.append(p_col.get_rid())
	if _led_mat != null:
		_led_mat.emission = Color(0.26, 0.84, 1.0)
	if _led_light != null and is_instance_valid(_led_light):
		_led_light.light_color = Color(0.26, 0.84, 1.0)
	VfxManager.spawn_force_ring(global_position, Vector3.UP, 1.15)
	# Deep sub-bass catch pulse (strictly <=340 Hz character; zero shrill 1.25x pitch!).
	AudioManager.play_3d("force_pull", global_position, -3.5, 0.04, 0.82)
	if AudioManager.has_method("get_stream") and AudioManager.get_stream("force_tk_lock") != null:
		AudioManager.play_3d("force_tk_lock", global_position, -3.0, 0.03, 0.96)


func set_force_target_position(pos: Vector3) -> void:
	_force_target = pos
	_has_force_target = true


func exit_force_grab(throw_vel: Vector3 = Vector3.ZERO) -> void:
	if not is_force_grabbed:
		return
	is_force_grabbed = false
	force_holder = null
	_has_force_target = false
	_settled = false
	_bounces = 0
	velocity = throw_vel
	var is_thrown: bool = throw_vel.length() > 2.0
	was_force_pushed = is_thrown
	was_force_thrown = is_thrown
	force_returned = is_thrown
	fuse_remaining = maxf(fuse_remaining, 1.05)
	_spin_speed = 18.0 if is_thrown else 8.0
	if _led_mat != null:
		_led_mat.emission = Color(0.28, 0.88, 1.0) if is_thrown else Color(1.0, 0.14, 0.08)
	if _led_light != null and is_instance_valid(_led_light):
		_led_light.light_color = Color(0.28, 0.88, 1.0) if is_thrown else Color(1.0, 0.18, 0.10)


func _ensure_ray_queries() -> void:
	if _ballistic_ray_query == null:
		_ballistic_ray_query = PhysicsRayQueryParameters3D.new()
		_ballistic_ray_query.collide_with_areas = false
		_ballistic_ray_query.collide_with_bodies = true
		_ballistic_ray_query.hit_from_inside = false
	if _ring_ray_query == null:
		_ring_ray_query = PhysicsRayQueryParameters3D.new()
		_ring_ray_query.collision_mask = WORLD_PROP_MASK
		_ring_ray_query.collide_with_areas = false
		_ring_ray_query.collide_with_bodies = true
		_ring_ray_query.hit_from_inside = false


func _build_visual() -> void:
	_visual_root = Node3D.new()
	_visual_root.name = "DetonatorVisual"
	add_child(_visual_root)

	if not _model_checked:
		_model_checked = true
		if ResourceLoader.exists(MODEL_PATH):
			_cached_model_scene = load(MODEL_PATH) as PackedScene

	var loaded_ok: bool = false
	if _cached_model_scene != null:
		var inst := _cached_model_scene.instantiate() as Node3D
		if inst != null:
			inst.name = "ThermalDetonatorModel"
			_visual_root.add_child(inst)
			loaded_ok = true
			var led_node := inst.find_child("LedGlow", true, false) as MeshInstance3D
			if led_node != null:
				_led_mat = StandardMaterial3D.new()
				_led_mat.albedo_color = Color(1.0, 0.16, 0.10)
				_led_mat.emission_enabled = true
				_led_mat.emission = Color(1.0, 0.14, 0.08)
				_led_mat.emission_energy_multiplier = 4.0
				_led_mat.roughness = 0.18
				led_node.material_override = _led_mat

	if not loaded_ok:
		# Clean fallback sphere if GLB not yet imported
		var body_mi := MeshInstance3D.new()
		body_mi.name = "FallbackSphere"
		var sph := SphereMesh.new()
		sph.radius = 0.048
		sph.height = 0.096
		sph.radial_segments = 24
		sph.rings = 14
		body_mi.mesh = sph
		var body_mat := StandardMaterial3D.new()
		body_mat.albedo_color = Color(0.62, 0.65, 0.69)
		body_mat.metallic = 0.85
		body_mat.roughness = 0.28
		body_mi.material_override = body_mat
		_visual_root.add_child(body_mi)

		var led_mi := MeshInstance3D.new()
		led_mi.name = "LedGlow"
		var led_sph := SphereMesh.new()
		led_sph.radius = 0.014
		led_sph.height = 0.028
		led_mi.mesh = led_sph
		led_mi.position = Vector3(0.0, 0.042, 0.0)
		_led_mat = StandardMaterial3D.new()
		_led_mat.albedo_color = Color(1.0, 0.18, 0.10)
		_led_mat.emission_enabled = true
		_led_mat.emission = Color(1.0, 0.14, 0.08)
		_led_mat.emission_energy_multiplier = 5.0
		led_mi.material_override = _led_mat
		_visual_root.add_child(led_mi)

	if DisplayServer.get_name() != "headless":
		_led_light = OmniLight3D.new()
		_led_light.name = "DetonatorLedLight"
		_led_light.light_color = Color(1.0, 0.18, 0.10)
		_led_light.light_energy = 1.6
		_led_light.omni_range = 3.2
		_led_light.omni_attenuation = 1.5
		_led_light.shadow_enabled = false
		add_child(_led_light)


## Builds the Division 2 ground-projected 3D blast-radius warning ring (pure graphic, zero text).
## Uses `res://assets/shaders/tactical_blast_ring.gdshader` on a shared `QuadMesh` when present,
## or a clean 48-segment additive circular perimeter ring + expanding inner fuse disc fallback.
func _build_blast_ring() -> void:
	if not _ring_shader_checked:
		_ring_shader_checked = true
		if ResourceLoader.exists(BLAST_RING_SHADER_PATH):
			_cached_ring_shader = load(BLAST_RING_SHADER_PATH) as Shader

	_blast_ring_mesh = MeshInstance3D.new()
	_blast_ring_mesh.name = "BlastWarningRing"
	_blast_ring_mesh.add_to_group("vfx_no_overlay")
	_blast_ring_mesh.top_level = true
	_blast_ring_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_blast_ring_mesh.visible = false

	if _cached_ring_shader != null:
		if _cached_ring_quad == null:
			_cached_ring_quad = QuadMesh.new()
			_cached_ring_quad.size = Vector2(BLAST_RADIUS * 2.0, BLAST_RADIUS * 2.0)
		_blast_ring_mesh.mesh = _cached_ring_quad
		_blast_ring_shader_mat = ShaderMaterial.new()
		_blast_ring_shader_mat.shader = _cached_ring_shader
		_blast_ring_shader_mat.set_shader_parameter("fuse_progress", 0.0)
		_blast_ring_shader_mat.set_shader_parameter("ring_color", RING_COLOR_HOSTILE)
		_blast_ring_shader_mat.set_shader_parameter("inner_alpha", 0.16)
		_blast_ring_shader_mat.set_shader_parameter("pulse_rate", 2.5)
		_blast_ring_mesh.material_override = _blast_ring_shader_mat
		add_child(_blast_ring_mesh)
	else:
		_blast_ring_mesh.mesh = _get_fallback_outer_ring_mesh()
		_blast_ring_fallback_mat = StandardMaterial3D.new()
		_blast_ring_fallback_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_blast_ring_fallback_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		_blast_ring_fallback_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		_blast_ring_fallback_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
		_blast_ring_fallback_mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
		_blast_ring_fallback_mat.albedo_color = Color(RING_COLOR_HOSTILE.r, RING_COLOR_HOSTILE.g, RING_COLOR_HOSTILE.b, 0.72)
		_blast_ring_mesh.material_override = _blast_ring_fallback_mat
		add_child(_blast_ring_mesh)

		_blast_ring_inner_mesh = MeshInstance3D.new()
		_blast_ring_inner_mesh.name = "BlastFuseFill"
		_blast_ring_inner_mesh.add_to_group("vfx_no_overlay")
		_blast_ring_inner_mesh.mesh = _get_fallback_inner_disc_mesh()
		_blast_ring_inner_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_blast_ring_inner_mat = StandardMaterial3D.new()
		_blast_ring_inner_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_blast_ring_inner_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		_blast_ring_inner_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		_blast_ring_inner_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
		_blast_ring_inner_mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
		_blast_ring_inner_mat.albedo_color = Color(RING_COLOR_HOSTILE.r, RING_COLOR_HOSTILE.g, RING_COLOR_HOSTILE.b, 0.16)
		_blast_ring_inner_mesh.material_override = _blast_ring_inner_mat
		_blast_ring_inner_mesh.scale = Vector3(0.05, 0.05, 1.0)
		_blast_ring_mesh.add_child(_blast_ring_inner_mesh)


static func _get_fallback_outer_ring_mesh() -> ArrayMesh:
	if _cached_fallback_outer_ring != null:
		return _cached_fallback_outer_ring
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var segs: int = 48
	var r_out: float = BLAST_RADIUS
	var r_in: float = BLAST_RADIUS - 0.14
	for i in segs:
		var a0: float = (float(i) / float(segs)) * TAU
		var a1: float = (float(i + 1) / float(segs)) * TAU
		var c0: float = cos(a0)
		var s0: float = sin(a0)
		var c1: float = cos(a1)
		var s1: float = sin(a1)
		var p_in0 := Vector3(c0 * r_in, s0 * r_in, 0.0)
		var p_out0 := Vector3(c0 * r_out, s0 * r_out, 0.0)
		var p_in1 := Vector3(c1 * r_in, s1 * r_in, 0.0)
		var p_out1 := Vector3(c1 * r_out, s1 * r_out, 0.0)
		st.add_vertex(p_in0)
		st.add_vertex(p_out0)
		st.add_vertex(p_out1)
		st.add_vertex(p_in0)
		st.add_vertex(p_out1)
		st.add_vertex(p_in1)
	_cached_fallback_outer_ring = st.commit()
	return _cached_fallback_outer_ring


static func _get_fallback_inner_disc_mesh() -> ArrayMesh:
	if _cached_fallback_inner_disc != null:
		return _cached_fallback_inner_disc
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var segs: int = 48
	var center := Vector3.ZERO
	for i in segs:
		var a0: float = (float(i) / float(segs)) * TAU
		var a1: float = (float(i + 1) / float(segs)) * TAU
		var p0 := Vector3(cos(a0) * BLAST_RADIUS, sin(a0) * BLAST_RADIUS, 0.0)
		var p1 := Vector3(cos(a1) * BLAST_RADIUS, sin(a1) * BLAST_RADIUS, 0.0)
		st.add_vertex(center)
		st.add_vertex(p0)
		st.add_vertex(p1)
	_cached_fallback_inner_disc = st.commit()
	return _cached_fallback_inner_disc


func _update_blast_ring() -> void:
	if _blast_ring_mesh == null or not is_instance_valid(_blast_ring_mesh) or _detonated or not is_inside_tree():
		return
	var world := get_world_3d()
	if world == null or world.direct_space_state == null:
		_blast_ring_mesh.visible = false
		return
	_ensure_ray_queries()
	_ring_ray_query.from = global_position + Vector3(0.0, 0.08, 0.0)
	_ring_ray_query.to = global_position - Vector3(0.0, RING_RAYCAST_DEPTH, 0.0)
	_ring_ray_query.collision_mask = WORLD_PROP_MASK
	_ring_ray_query.exclude = _exclude
	var hit: Dictionary = world.direct_space_state.intersect_ray(_ring_ray_query)
	if hit.is_empty():
		_blast_ring_mesh.visible = false
		return
	var floor_pos: Vector3 = hit["position"]
	var floor_nrm: Vector3 = hit["normal"]
	if floor_nrm.length_squared() < 0.0001:
		floor_nrm = Vector3.UP
	else:
		floor_nrm = floor_nrm.normalized()
	_last_floor_normal = floor_nrm
	var alt: float = maxf(0.0, global_position.y - floor_pos.y)
	var alt_alpha: float = clampf(1.0 - (alt / (RING_RAYCAST_DEPTH - 0.35)), 0.0, 1.0)
	if alt_alpha <= 0.02:
		_blast_ring_mesh.visible = false
		return

	# Right-handed orthonormal basis whose local +Z aligns with floor_nrm (so XY QuadMesh lies flat on floor!).
	var ref_axis: Vector3 = Vector3.FORWARD if absf(floor_nrm.dot(Vector3.FORWARD)) < 0.95 else Vector3.RIGHT
	var x_axis: Vector3 = ref_axis.cross(floor_nrm).normalized()
	var y_axis: Vector3 = floor_nrm.cross(x_axis).normalized()
	_blast_ring_mesh.global_basis = Basis(x_axis, y_axis, floor_nrm)
	_blast_ring_mesh.global_position = floor_pos + floor_nrm * 0.035
	_blast_ring_mesh.visible = true

	var fuse_progress: float = 0.14 if is_force_grabbed else clampf(1.0 - (fuse_remaining / FUSE_DURATION), 0.0, 1.0)
	var is_force_owned: bool = is_force_grabbed or is_force_returned()
	var base_col: Color = RING_COLOR_FORCE if is_force_owned else RING_COLOR_HOSTILE
	var inner_a: float = lerpf(0.14, 0.42, fuse_progress) * alt_alpha
	var pulse_hz: float = 1.8 if is_force_grabbed else lerpf(2.2, 6.0, fuse_progress)

	if _blast_ring_shader_mat != null:
		_blast_ring_shader_mat.set_shader_parameter("fuse_progress", fuse_progress)
		_blast_ring_shader_mat.set_shader_parameter("ring_color", Color(base_col.r, base_col.g, base_col.b, alt_alpha))
		_blast_ring_shader_mat.set_shader_parameter("inner_alpha", inner_a)
		_blast_ring_shader_mat.set_shader_parameter("pulse_rate", pulse_hz)
	else:
		var flash_boost: float = 0.58 + 0.36 * _led_flash
		if _blast_ring_fallback_mat != null:
			_blast_ring_fallback_mat.albedo_color = Color(base_col.r, base_col.g, base_col.b, flash_boost * alt_alpha)
		if _blast_ring_inner_mesh != null and is_instance_valid(_blast_ring_inner_mesh):
			var fill_s: float = clampf(fuse_progress, 0.04, 1.0)
			_blast_ring_inner_mesh.scale = Vector3(fill_s, fill_s, 1.0)
		if _blast_ring_inner_mat != null:
			_blast_ring_inner_mat.albedo_color = Color(base_col.r, base_col.g, base_col.b, inner_a)


func _check_local_unblockable_warning() -> void:
	if _unblockable_warned or is_force_grabbed or _detonated or not is_inside_tree():
		return
	if DisplayServer.get_name() == "headless":
		return
	if not (AudioManager.has_method("get_stream") and AudioManager.get_stream("saber_unblockable_warn") != null):
		return
	var now_ms: int = Time.get_ticks_msec()
	if now_ms - _last_unblockable_warn_msec < UNBLOCKABLE_WARN_COOLDOWN_MSEC:
		return
	var warn_r_sq: float = (BLAST_RADIUS * 1.15) * (BLAST_RADIUS * 1.15)
	var valid_thrower: Node3D = thrower if is_instance_valid(thrower) else null
	for grp in ["jedi", "trooper"]:
		for raw_n: Variant in get_tree().get_nodes_in_group(grp):
			if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
				continue
			var c := raw_n as CharacterBase
			if c.is_dead:
				continue
			if not (c.is_player_controlled and c.is_locally_simulated()):
				continue
			if c.team == team and c != valid_thrower:
				continue
			if c.global_position.distance_squared_to(global_position) <= warn_r_sq:
				_unblockable_warned = true
				_last_unblockable_warn_msec = now_ms
				AudioManager.play_3d("saber_unblockable_warn", global_position, -5.0, 0.02, 1.0)
				return


func _physics_process(delta: float) -> void:
	if _detonated:
		return
	if is_force_grabbed:
		# Pause/stabilize fuse while telekinetically suspended in Force Grip!
		fuse_remaining = maxf(fuse_remaining, 1.35)
		if _has_force_target:
			global_position = global_position.lerp(_force_target, 1.0 - exp(-14.0 * delta))
		if _visual_root != null and is_instance_valid(_visual_root):
			_visual_root.rotate(_spin_axis, 4.5 * delta)
		_update_blast_ring()
		if typeof(force_holder) != TYPE_NIL and not is_instance_valid(force_holder):
			exit_force_grab(Vector3.ZERO)
		return
	fuse_remaining -= delta
	_step_beep(delta)
	if not _settled:
		_step_ballistics(delta)
		if _detonated:
			return
	_update_blast_ring()
	_check_local_unblockable_warning()
	if fuse_remaining <= 0.0:
		detonate()


func _step_beep(delta: float) -> void:
	_led_flash = maxf(0.0, _led_flash - delta * 6.5)
	_beep_timer -= delta
	if _beep_timer <= 0.0:
		_beep_count += 1
		var urgency: float = 1.0 - clampf(fuse_remaining / FUSE_DURATION, 0.0, 1.0)
		_beep_timer = lerpf(0.36, 0.095, urgency * urgency)
		_led_flash = 1.0
		# Warm non-shrill warning tone: starts at 0.82, ascends smoothly to 0.90, then 0.90 -> 1.05 in final 0.5 s.
		var pitch_scale: float = 0.82
		if fuse_remaining <= 0.5:
			var final_t: float = 1.0 - clampf(fuse_remaining / 0.5, 0.0, 1.0)
			pitch_scale = lerpf(0.90, 1.05, final_t)
		else:
			var early_span: float = maxf(FUSE_DURATION - 0.5, 0.1)
			var early_t: float = clampf(1.0 - ((fuse_remaining - 0.5) / early_span), 0.0, 1.0)
			pitch_scale = lerpf(0.82, 0.90, early_t)
		AudioManager.play_3d("thermal_detonator_beep", global_position, -6.5, 0.015, pitch_scale)
	if _led_mat != null:
		_led_mat.emission_energy_multiplier = 2.2 + 8.5 * _led_flash
	if _led_light != null and is_instance_valid(_led_light):
		_led_light.light_energy = 0.8 + 4.2 * _led_flash


func _check_force_return_proximity(seg_from: Vector3, seg_to: Vector3) -> bool:
	if not is_inside_tree() or _detonated:
		return false
	var seg: Vector3 = seg_to - seg_from
	var seg_len_sq: float = seg.length_squared()
	var prox_sq: float = FORCE_RETURN_PROXIMITY_M * FORCE_RETURN_PROXIMITY_M
	var valid_thrower: Node3D = thrower if is_instance_valid(thrower) else null
	var target_groups: PackedStringArray = PackedStringArray(["trooper"]) if team == "jedi" else PackedStringArray(["jedi", "trooper"])
	for grp in target_groups:
		for raw_n: Variant in get_tree().get_nodes_in_group(grp):
			if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
				continue
			var c := raw_n as CharacterBase
			if c.is_dead:
				continue
			if c.team == team or c == valid_thrower:
				continue
			var chest: Vector3 = c.get_chest_position()
			var t_seg: float = clampf((chest - seg_from).dot(seg) / seg_len_sq, 0.0, 1.0) if seg_len_sq > 0.00001 else 0.0
			var closest: Vector3 = seg_from + seg * t_seg
			if closest.distance_squared_to(chest) <= prox_sq:
				global_position = closest
				detonate()
				return true
			var torso_mid: Vector3 = c.global_position + Vector3(0.0, 0.85, 0.0)
			var t_m: float = clampf((torso_mid - seg_from).dot(seg) / seg_len_sq, 0.0, 1.0) if seg_len_sq > 0.00001 else 0.0
			var closest_m: Vector3 = seg_from + seg * t_m
			if closest_m.distance_squared_to(torso_mid) <= prox_sq:
				global_position = closest_m
				detonate()
				return true
	return false


func _step_ballistics(delta: float) -> void:
	velocity.y -= GRAVITY * delta
	var from: Vector3 = global_position
	var step: Vector3 = velocity * delta
	var dist: float = step.length()
	if _visual_root != null and is_instance_valid(_visual_root) and _spin_speed > 0.1:
		_visual_root.rotate(_spin_axis, _spin_speed * delta)
	if dist < 0.0001:
		return
	var is_returned: bool = is_force_returned()
	var world := get_world_3d()
	if world == null or world.direct_space_state == null:
		var next_no_world: Vector3 = from + step
		if is_returned and _check_force_return_proximity(from, next_no_world):
			return
		global_position = next_no_world
		return

	var dir: Vector3 = step / dist
	var to: Vector3 = from + dir * (dist + RADIUS_M)
	_ensure_ray_queries()
	_ballistic_ray_query.from = from
	_ballistic_ray_query.to = to
	_ballistic_ray_query.collision_mask = FORCE_RETURN_MASK if is_returned else WORLD_PROP_MASK
	_ballistic_ray_query.exclude = _exclude
	var hit: Dictionary = world.direct_space_state.intersect_ray(_ballistic_ray_query)
	if hit.is_empty():
		var next_pos: Vector3 = from + step
		if is_returned and _check_force_return_proximity(from, next_pos):
			return
		global_position = next_pos
		return

	var hit_col_v: Variant = hit.get("collider", null)
	var hit_col: Object = hit_col_v as Object if (hit_col_v != null and is_instance_valid(hit_col_v)) else null
	var hit_pos: Vector3 = hit["position"]
	var hit_nrm: Vector3 = hit["normal"]
	if hit_nrm.length_squared() < 0.0001:
		hit_nrm = Vector3.UP
	else:
		hit_nrm = hit_nrm.normalized()

	# Synapse Force-Return Direct Impact Detonation: striking an enemy Trooper or explosive cell
	# detonates immediately on contact with full kill credit to the Jedi!
	if is_returned:
		var valid_thrower_b: Node3D = thrower if is_instance_valid(thrower) else null
		var hit_char: CharacterBase = hit_col as CharacterBase if (hit_col != null and hit_col is CharacterBase) else null
		if hit_char != null:
			if not hit_char.is_dead and hit_char.team != team and hit_char != valid_thrower_b:
				global_position = hit_pos
				detonate()
				return
			# Ignore dead bodies or friendly allies cleanly without bouncing off them.
			var h_rid: RID = hit["rid"]
			if not _exclude.has(h_rid):
				_exclude.append(h_rid)
			var pass_pos: Vector3 = from + step
			if _check_force_return_proximity(from, pass_pos):
				return
			global_position = pass_pos
			return
		var hit_prop: PhysicsProp = hit_col as PhysicsProp if (hit_col != null and hit_col is PhysicsProp) else null
		if hit_prop != null and hit_prop.is_explosive and not hit_prop.is_exploded:
			hit_prop.thrower = valid_thrower_b
			global_position = hit_pos
			detonate()
			return
		# Also check proximity along the segment up to wall impact so throwing near a squad detonates!
		if _check_force_return_proximity(from, hit_pos):
			return

	global_position = hit_pos + hit_nrm * (RADIUS_M + 0.006)
	var vn: float = velocity.dot(hit_nrm)
	var v_normal: Vector3 = hit_nrm * vn
	var v_tangent: Vector3 = velocity - v_normal
	var impact_spd: float = absf(vn)
	if impact_spd > 0.75:
		AudioManager.play_3d("thermal_detonator_bounce", hit_pos, clampf(-12.0 + impact_spd * 0.9, -12.0, -3.5), 0.10)
		bounced.emit(hit_pos)
	_bounces += 1
	velocity = v_tangent * BOUNCE_TANGENT_DAMP - v_normal * BOUNCE_RESTITUTION
	_spin_speed *= 0.62
	if _bounces >= MAX_BOUNCES or (hit_nrm.y > 0.72 and velocity.length() < 1.35):
		velocity = Vector3.ZERO
		_spin_speed = 0.0
		_settled = true


func detonate() -> Array:
	if _detonated:
		return []
	_detonated = true
	if _blast_ring_mesh != null and is_instance_valid(_blast_ring_mesh):
		_blast_ring_mesh.visible = false
	var blast_pos: Vector3 = global_position if is_inside_tree() else position
	var affected: Array = []

	if not is_remote_visual and is_inside_tree():
		var world := get_world_3d()
		var space := world.direct_space_state if world != null else null
		var any_hit: bool = false
		var any_kill: bool = false
		var valid_thrower: Node = thrower if is_instance_valid(thrower) else null
		for grp in ["jedi", "trooper"]:
			for raw_n: Variant in get_tree().get_nodes_in_group(grp):
				if not is_instance_valid(raw_n) or not (raw_n is CharacterBase):
					continue
				var c := raw_n as CharacterBase
				if c.is_dead:
					continue
				# Friendly fire immunity (except self-splash at point blank is reduced; allies immune)
				if c.team == team and c != valid_thrower:
					continue
				var target_pos: Vector3 = c.get_chest_position()
				var to_c: Vector3 = target_pos - blast_pos
				var d: float = to_c.length()
				if d > BLAST_RADIUS:
					continue
				# Wall occlusion check so solid pillars/walls shelter characters cleanly
				if space != null and d > 0.35:
					var wq := PhysicsRayQueryParameters3D.create(blast_pos + Vector3.UP * 0.12, target_pos, LAYER_WORLD, [c.get_rid()])
					wq.collide_with_areas = false
					wq.collide_with_bodies = true
					if not space.intersect_ray(wq).is_empty():
						continue
				# Allow timed Precision Evade slips right on blast frame to trigger Fallen Order evade!
				if c.invulnerable_timer > 0.0:
					if c.has_method("try_trigger_precision_evade"):
						c.call("try_trigger_precision_evade", blast_pos, self)
					continue
				var t: float = 1.0 - clampf(d / BLAST_RADIUS, 0.0, 1.0)
				var falloff: float = t * (0.45 + 0.55 * t)
				var dmg: float = lerpf(MIN_DAMAGE, MAX_DAMAGE, falloff)
				if c == valid_thrower:
					dmg *= 0.38 # Self-splash cap so throwing near cover isn't frustrating instant suicide
				var dir_out: Vector3 = to_c.normalized() if d > 0.05 else Vector3.UP
				var kb_horiz: Vector3 = Vector3(dir_out.x, 0.0, dir_out.z)
				var kb_dir: Vector3 = kb_horiz.normalized() if kb_horiz.length_squared() > 0.0001 else Vector3.FORWARD
				var kb: Vector3 = kb_dir * (BLAST_KNOCKBACK * (0.45 + 0.55 * falloff)) + Vector3.UP * (4.2 + 3.8 * falloff)
				var was_alive: bool = not c.is_dead
				c.set_pending_damage_kind("explosive")
				var cur_thrower: Node = valid_thrower if is_instance_valid(valid_thrower) else null
				c.apply_damage(dmg, cur_thrower, target_pos, kb)
				if is_instance_valid(c):
					if not c.is_dead:
						if c.has_method("apply_posture_damage"):
							c.call("apply_posture_damage", 100.0, cur_thrower, target_pos)
						if c.has_method("apply_stagger"):
							c.call("apply_stagger", 2, 0.85, dir_out)
					if c != cur_thrower:
						any_hit = true
						if was_alive and c.is_dead:
							any_kill = true
					affected.append(c)

		# Scatter nearby physics props dramatically (preserving thrower credit on explosive chain reactions!).
		for raw_p: Variant in get_tree().get_nodes_in_group("physics_prop"):
			if not is_instance_valid(raw_p) or not (raw_p is PhysicsProp):
				continue
			var prop := raw_p as PhysicsProp
			var dp: Vector3 = prop.global_position - blast_pos
			var d: float = dp.length()
			if d > BLAST_RADIUS * 1.15 or d < 0.05:
				continue
			var fall: float = 1.0 - clampf(d / (BLAST_RADIUS * 1.15), 0.0, 1.0)
			var imp: Vector3 = ((dp / d) + Vector3.UP * 0.65).normalized() * 14.0 * fall
			if prop.has_method("take_prop_damage") and prop.destructible and fall >= 0.35:
				if is_instance_valid(thrower):
					prop.thrower = thrower
				prop.call("take_prop_damage", 130.0 * fall, prop.global_position, imp)
			else:
				prop.apply_central_impulse(imp)

		if any_hit and thrower != null and is_instance_valid(thrower) and thrower.has_method("notify_hit_confirmed"):
			if thrower.get_method_argument_count(&"notify_hit_confirmed") >= 4:
				thrower.call("notify_hit_confirmed", false, any_kill, blast_pos, "explosive")
			else:
				thrower.call("notify_hit_confirmed", false, any_kill, blast_pos)

		# Dramatic shockwave camera shake for nearby local players
		for grp_p in ["jedi", "trooper"]:
			for raw_np: Variant in get_tree().get_nodes_in_group(grp_p):
				if not is_instance_valid(raw_np) or not (raw_np is CharacterBase):
					continue
				var cp := raw_np as CharacterBase
				if cp.is_player_controlled and cp.camera_rig != null and is_instance_valid(cp.camera_rig):
					var dp_cam: float = cp.global_position.distance_to(blast_pos)
					if dp_cam < 18.0:
						var shake_k: float = clampf(1.0 - dp_cam / 18.0, 0.0, 1.0)
						cp.camera_rig.add_shake(0.18 + 0.45 * shake_k * shake_k)

	# Multi-layer Battlefront II detonation VFX + surface shockwave + carbon blast scorch + 3D seismic boom
	if VfxManager.has_method("spawn_thermal_detonator_blast"):
		VfxManager.call("spawn_thermal_detonator_blast", blast_pos, BLAST_RADIUS)
	else:
		VfxManager.spawn_spark_burst(blast_pos, Color(1.0, 0.62, 0.22), 14, Vector3.UP, 110.0)
		VfxManager.spawn_impact_flash(blast_pos + Vector3.UP * 0.4, Color(1.0, 0.56, 0.18), 12.0, 16.0, 0.35)
	if VfxManager.has_method("spawn_surface_shockwave"):
		var wave_tint: Color = Color(0.32, 0.86, 1.0) if is_force_returned() else Color(1.0, 0.48, 0.18)
		VfxManager.call("spawn_surface_shockwave", blast_pos + _last_floor_normal * 0.05, _last_floor_normal, BLAST_RADIUS * 0.95, wave_tint)
	if VfxManager.has_method("spawn_blaster_scorch_mark"):
		VfxManager.call("spawn_blaster_scorch_mark", blast_pos, _last_floor_normal, 1.45, null)
	AudioManager.play_3d("thermal_detonator_explode", blast_pos, 0.0, 0.04)
	if AudioManager.has_method("report_noise"):
		AudioManager.report_noise(blast_pos, 60.0, team)
	detonated.emit(blast_pos, affected)
	queue_free()
	return affected
