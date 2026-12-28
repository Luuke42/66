class_name ThermalDetonator
extends Node3D
## Battlefront II (2017) Republic Class-A Thermal Detonator.
##
## Features:
## - Swept physics parabolic flight with realistic marble/stone bounce restitution & spin.
## - Sculpted thermal_detonator.glb (fallback brushed titanium sphere) + pulsing red LED & light.
## - Ascending Star Wars Thermal Detonator warning beep accelerating toward detonation.
## - Unblockable concussive splash blast (110 center dmg, 6.2 m radius, ragdoll scatter) —
##   breaks through held Jedi lightsaber block, BUT Jedi can Force Push it straight back!

signal detonated(pos: Vector3, affected: Array)
signal bounced(pos: Vector3)

const MODEL_PATH := "res://assets/weapons/thermal_detonator.glb"
const WORLD_PROP_MASK := 1 | 4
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

var velocity: Vector3 = Vector3.ZERO
var thrower: Node3D = null
var team: String = "trooper"
var is_remote_visual: bool = false
var fuse_remaining: float = FUSE_DURATION
var was_force_pushed: bool = false
var is_force_grabbed: bool = false
var was_force_caught: bool = false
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

static var _cached_model_scene: PackedScene = null
static var _model_checked: bool = false


func _ready() -> void:
	add_to_group("thermal_detonators")
	add_to_group("projectiles")
	_build_visual()


static func create(parent: Node, origin: Vector3, init_vel: Vector3, thrower_node: Node3D, team_name: String = "trooper", remote_visual: bool = false) -> ThermalDetonator:
	var det := ThermalDetonator.new()
	det.is_remote_visual = remote_visual
	parent.add_child(det)
	det.launch(origin, init_vel, thrower_node, team_name)
	return det


func launch(origin: Vector3, init_vel: Vector3, thrower_node: Node3D, team_name: String = "trooper") -> void:
	if is_inside_tree():
		global_position = origin
	else:
		position = origin
	velocity = init_vel
	thrower = thrower_node
	team = team_name
	fuse_remaining = FUSE_DURATION
	was_force_pushed = false
	_detonated = false
	_settled = false
	_bounces = 0
	_beep_timer = 0.12
	_beep_count = 0
	_exclude.clear()
	var col := thrower_node as CollisionObject3D
	if col != null:
		_exclude.append(col.get_rid())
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
	fuse_remaining = maxf(fuse_remaining, 0.85)
	_spin_speed = 18.0
	VfxManager.spawn_spark_burst(global_position, Color(0.45, 0.90, 1.0), 12)
	VfxManager.spawn_impact_flash(global_position, Color(0.45, 0.88, 1.0), 6.0, 8.0, 0.16)
	AudioManager.play_3d("blaster_deflect_perfect", global_position, -2.5)


## v1.31.0 I3: Jedi mid-air Telekinetic Force-Grab/Catch on an enemy Thermal Detonator!
## Pauses/extends the fuse and flips ownership to the Jedi so it can be hurled straight back at the Clones!
func enter_force_grab(grabber: Node3D) -> void:
	if _detonated:
		return
	is_force_grabbed = true
	was_force_caught = true
	force_holder = grabber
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
	AudioManager.play_3d("force_pull", global_position, -3.5, 0.05, 1.25)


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
	was_force_pushed = throw_vel.length() > 2.0
	fuse_remaining = maxf(fuse_remaining, 1.05)
	_spin_speed = 18.0 if was_force_pushed else 8.0
	if _led_mat != null:
		_led_mat.emission = Color(1.0, 0.14, 0.08)
	if _led_light != null and is_instance_valid(_led_light):
		_led_light.light_color = Color(1.0, 0.18, 0.10)


func _build_visual() -> void:
	_visual_root = Node3D.new()
	_visual_root.name = "DetonatorVisual"
	add_child(_visual_root)

	if not _model_checked:
		_model_checked = true
		if ResourceLoader.exists(MODEL_PATH):
			_cached_model_scene = load(MODEL_PATH) as PackedScene

	var loaded_ok := false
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


func _physics_process(delta: float) -> void:
	if _detonated:
		return
	if is_force_grabbed:
		# Pause/stabilize fuse while telekinetically suspended in Force Grip!
		fuse_remaining = maxf(fuse_remaining, 1.35)
		if _has_force_target:
			global_position = global_position.lerp(_force_target, 1.0 - exp(-14.0 * delta))
		if _visual_root != null:
			_visual_root.rotate(_spin_axis, 4.5 * delta)
		if force_holder != null and not is_instance_valid(force_holder):
			exit_force_grab(Vector3.ZERO)
		return
	fuse_remaining -= delta
	_step_beep(delta)
	if not _settled:
		_step_ballistics(delta)
	if fuse_remaining <= 0.0:
		detonate()


func _step_beep(delta: float) -> void:
	_led_flash = maxf(0.0, _led_flash - delta * 6.5)
	_beep_timer -= delta
	if _beep_timer <= 0.0:
		_beep_count += 1
		var urgency := 1.0 - clampf(fuse_remaining / FUSE_DURATION, 0.0, 1.0)
		_beep_timer = lerpf(0.36, 0.095, urgency * urgency)
		_led_flash = 1.0
		var pitch_var := 0.02
		AudioManager.play_3d("thermal_detonator_beep", global_position, -6.5, pitch_var)
	if _led_mat != null:
		_led_mat.emission_energy_multiplier = 2.2 + 8.5 * _led_flash
	if _led_light != null and is_instance_valid(_led_light):
		_led_light.light_energy = 0.8 + 4.2 * _led_flash


func _step_ballistics(delta: float) -> void:
	velocity.y -= GRAVITY * delta
	var from := global_position
	var step := velocity * delta
	var dist := step.length()
	if _visual_root != null and _spin_speed > 0.1:
		_visual_root.rotate(_spin_axis, _spin_speed * delta)
	if dist < 0.0001:
		return
	var world := get_world_3d()
	if world == null or world.direct_space_state == null:
		global_position = from + step
		return
	var dir := step / dist
	var to := from + dir * (dist + RADIUS_M)
	var q := PhysicsRayQueryParameters3D.create(from, to, WORLD_PROP_MASK, _exclude)
	q.collide_with_areas = false
	q.collide_with_bodies = true
	q.hit_from_inside = false
	var hit := world.direct_space_state.intersect_ray(q)
	if hit.is_empty():
		global_position = from + step
		return

	var hit_pos: Vector3 = hit["position"]
	var hit_nrm: Vector3 = hit["normal"]
	if hit_nrm.length_squared() < 0.0001:
		hit_nrm = Vector3.UP
	hit_nrm = hit_nrm.normalized()
	global_position = hit_pos + hit_nrm * (RADIUS_M + 0.006)

	var vn := velocity.dot(hit_nrm)
	var v_normal := hit_nrm * vn
	var v_tangent := velocity - v_normal
	var impact_spd := absf(vn)
	if impact_spd > 0.75:
		AudioManager.play_3d("thermal_detonator_bounce", hit_pos, clampf(-12.0 + impact_spd * 0.9, -12.0, -3.5), 0.10)
		bounced.emit(hit_pos)
	_bounces += 1
	velocity = v_tangent * BOUNCE_TANGENT_DAMP - v_normal * BOUNCE_RESTITUTION
	_spin_speed *= 0.62
	if (_bounces >= MAX_BOUNCES or (hit_nrm.y > 0.72 and velocity.length() < 1.35)):
		velocity = Vector3.ZERO
		_spin_speed = 0.0
		_settled = true


func detonate() -> Array:
	if _detonated:
		return []
	_detonated = true
	var blast_pos := global_position if is_inside_tree() else position
	var affected: Array = []

	if not is_remote_visual and is_inside_tree():
		var world := get_world_3d()
		var space := world.direct_space_state if world != null else null
		var any_hit := false
		var any_kill := false
		for grp in ["jedi", "trooper"]:
			for n in get_tree().get_nodes_in_group(grp):
				var c := n as CharacterBase
				if c == null or not is_instance_valid(c) or c.is_dead:
					continue
				# Friendly fire immunity (except self-splash at point blank is reduced; allies immune)
				if c.team == team and c != thrower:
					continue
				var target_pos := c.get_chest_position()
				var to_c := target_pos - blast_pos
				var d := to_c.length()
				if d > BLAST_RADIUS:
					continue
				# Wall occlusion check so solid pillars/walls shelter characters cleanly
				if space != null and d > 0.35:
					var wq := PhysicsRayQueryParameters3D.create(blast_pos + Vector3.UP * 0.12, target_pos, 1, [c.get_rid()])
					wq.collide_with_areas = false
					wq.collide_with_bodies = true
					if not space.intersect_ray(wq).is_empty():
						continue
				var t := 1.0 - clampf(d / BLAST_RADIUS, 0.0, 1.0)
				var falloff := t * (0.45 + 0.55 * t)
				var dmg := lerpf(MIN_DAMAGE, MAX_DAMAGE, falloff)
				if c == thrower:
					dmg *= 0.38 # Self-splash cap so throwing near cover isn't frustrating instant suicide
				var dir_out := to_c.normalized() if d > 0.05 else Vector3.UP
				var kb := Vector3(dir_out.x, 0.0, dir_out.z).normalized() * (BLAST_KNOCKBACK * (0.45 + 0.55 * falloff)) + Vector3.UP * (4.2 + 3.8 * falloff)
				var was_alive := not c.is_dead
				c.set_pending_damage_kind("explosive")
				c.apply_damage(dmg, thrower, target_pos, kb)
				if c != thrower:
					any_hit = true
					if was_alive and c.is_dead:
						any_kill = true
				affected.append(c)

		# Scatter nearby physics props dramatically!
		for p_node in get_tree().get_nodes_in_group("physics_prop"):
			var prop := p_node as PhysicsProp
			if prop == null or not is_instance_valid(prop):
				continue
			var dp := prop.global_position - blast_pos
			var d := dp.length()
			if d > BLAST_RADIUS * 1.15 or d < 0.05:
				continue
			var fall := 1.0 - clampf(d / (BLAST_RADIUS * 1.15), 0.0, 1.0)
			var imp := ((dp / d) + Vector3.UP * 0.65).normalized() * 14.0 * fall
			if prop.has_method("take_prop_damage") and prop.destructible and fall >= 0.35:
				prop.call("take_prop_damage", 130.0 * fall, prop.global_position, imp)
			else:
				prop.apply_central_impulse(imp)

		if any_hit and thrower != null and is_instance_valid(thrower) and thrower.has_method("notify_hit_confirmed"):
			thrower.call("notify_hit_confirmed", false, any_kill, blast_pos)

		# Dramatic shockwave camera shake for nearby local players
		for grp_p in ["jedi", "trooper"]:
			for n_p in get_tree().get_nodes_in_group(grp_p):
				var cp := n_p as CharacterBase
				if cp != null and cp.is_player_controlled and cp.camera_rig != null:
					var dp_cam := cp.global_position.distance_to(blast_pos)
					if dp_cam < 18.0:
						var shake_k := clampf(1.0 - dp_cam / 18.0, 0.0, 1.0)
						cp.camera_rig.add_shake(0.18 + 0.45 * shake_k * shake_k)

	# Multi-layer Battlefront II detonation VFX + carbon blast scorch + 3D seismic boom
	if VfxManager.has_method("spawn_thermal_detonator_blast"):
		VfxManager.call("spawn_thermal_detonator_blast", blast_pos, BLAST_RADIUS)
	else:
		VfxManager.spawn_spark_burst(blast_pos, Color(1.0, 0.62, 0.22), 14, Vector3.UP, 110.0)
		VfxManager.spawn_impact_flash(blast_pos + Vector3.UP * 0.4, Color(1.0, 0.56, 0.18), 12.0, 16.0, 0.35)
	if VfxManager.has_method("spawn_blaster_scorch_mark"):
		VfxManager.call("spawn_blaster_scorch_mark", blast_pos, Vector3.UP, 1.45, null)
	AudioManager.play_3d("thermal_detonator_explode", blast_pos, 0.0, 0.04)
	if AudioManager.has_method("report_noise"):
		AudioManager.report_noise(blast_pos, 60.0, team)
	detonated.emit(blast_pos, affected)
	queue_free()
	return affected
