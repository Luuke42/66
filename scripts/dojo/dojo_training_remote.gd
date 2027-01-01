class_name DojoTrainingRemote
extends PhysicsProp
## Marksman-H Jedi Training Remote Sphere Droid (Vader Immortal Lightsaber Dojo, v2.1.0).
##
## Extends PhysicsProp so it seamlessly inherits:
##   - Full VR & Desktop Telekinesis (Force Grab, Pull, Crush, Whip-Throw, Push, Physical Hand Grab!)
##   - Full Lightsaber slicing (VR physical sweeps, Desktop swings, Boomerang Saber Throw!)
##   - Full BlasterBolt collision & deflected-bolt return destruction!
##
## Tiers:
##   "scout"   : Single telegraphed stun-blaster bolts, gentle orbit at comfortable VR height.
##   "striker" : Staggered 2-bolt bursts + brisk strafe/bob between shots.
##   "heavy"   : Energy-shielded marksman remote (2-3 bursts) — shatter shield with Deflect/Saber/Push
##               or instant-destroy via Perfect Deflect return, Saber Throw, or Telekinetic Crush!

signal remote_destroyed(remote: DojoTrainingRemote, cause: String)

const REMOTE_GLB_PATH := "res://assets/environment/props/dojo_training_remote.glb"
const REMOTE_RADIUS := 0.145
const ARENA_MAX_RADIUS := 9.2
const MIN_HOVER_Y := 1.12
const MAX_HOVER_Y := 2.05

var tier: String = "scout"
var shield_hp: float = 0.0
var max_shield_hp: float = 0.0
var target_player: Node3D = null
var is_destroyed: bool = false

var _orbit_angle: float = 0.0
var _orbit_radius: float = 4.6
var _orbit_height: float = 1.48
var _orbit_dir: float = 1.0
var _orbit_speed: float = 0.62
var _bob_phase: float = 0.0
var _hover_anchor: Vector3 = Vector3.ZERO

var _fire_cooldown: float = 1.8
var _is_charging: bool = false
var _charge_timer: float = 0.0
var _charge_duration: float = 0.68
var _burst_remaining: int = 0
var _burst_gap_timer: float = 0.0
var _stun_recover_timer: float = 0.0

var _visual_root: Node3D = null
var _emitter_mats: Array[BaseMaterial3D] = []
var _telegraph_light: OmniLight3D = null
var _telegraph_beam: MeshInstance3D = null
var _telegraph_beam_mat: StandardMaterial3D = null
var _shield_shell: MeshInstance3D = null
var _shield_mat: StandardMaterial3D = null
var _beacon_player: AudioStreamPlayer3D = null
var _rng := RandomNumberGenerator.new()


func configure_remote(remote_tier: String, start_pos: Vector3, player_ref: Node3D, slot_index: int = 0) -> void:
	tier = remote_tier.strip_edges().to_lower()
	if not (tier in ["scout", "striker", "heavy"]):
		tier = "scout"
	target_player = player_ref
	prop_id = "dojo_remote_%s" % tier
	is_force_throwable = true
	destructible = true
	is_explosive = false
	is_debris_chunk = false
	cover_height = 0.3
	mass = 4.2 if tier != "heavy" else 6.8
	gravity_scale = 0.0
	linear_damp = 2.6
	angular_damp = 3.2
	_rng.randomize()

	match tier:
		"scout":
			prop_max_hp = 35.0
			max_shield_hp = 0.0
			_orbit_radius = _rng.randf_range(3.9, 5.4)
			_orbit_height = _rng.randf_range(1.28, 1.66)
			_orbit_speed = _rng.randf_range(0.46, 0.68)
			_charge_duration = 0.72
			_fire_cooldown = 1.45 + float(slot_index) * 0.65
		"striker":
			prop_max_hp = 45.0
			max_shield_hp = 0.0
			_orbit_radius = _rng.randf_range(4.2, 6.1)
			_orbit_height = _rng.randf_range(1.22, 1.78)
			_orbit_speed = _rng.randf_range(0.74, 1.05)
			_charge_duration = 0.62
			_fire_cooldown = 1.15 + float(slot_index) * 0.55
		"heavy":
			prop_max_hp = 60.0
			max_shield_hp = 55.0
			_orbit_radius = _rng.randf_range(5.0, 6.8)
			_orbit_height = _rng.randf_range(1.45, 1.92)
			_orbit_speed = _rng.randf_range(0.38, 0.56)
			_charge_duration = 0.76
			_fire_cooldown = 1.35 + float(slot_index) * 0.60
	prop_hp = prop_max_hp
	shield_hp = max_shield_hp
	_orbit_dir = 1.0 if (slot_index % 2 == 0) else -1.0
	_bob_phase = float(slot_index) * 1.73
	_orbit_angle = atan2(start_pos.x, start_pos.z)
	if is_inside_tree():
		global_position = start_pos
	else:
		position = start_pos


func _ready() -> void:
	super._ready()
	# Remove cover_surface so Troopers never try to crouch behind a floating orb!
	if is_in_group("cover_surface"):
		remove_from_group("cover_surface")
	add_to_group("physics_props")
	add_to_group("dojo_remote")
	add_to_group("dojo_enemy")
	gravity_scale = 0.0
	_saved_gravity_scale = 0.0
	_ensure_collision()
	_build_visual()
	if _shield_shell != null:
		_shield_shell.visible = shield_hp > 0.0
	_start_beacon_audio()


func _exit_tree() -> void:
	_stop_beacon_audio()


## Continuous hovering repulsor beacon on SFX_Loops with physics-step Doppler (orbit fly-bys pitch-shift).
func _start_beacon_audio() -> void:
	if DisplayServer.get_name() == "headless" or AudioManager == null:
		return
	if _beacon_player != null and is_instance_valid(_beacon_player):
		return
	if not AudioManager.has_method("has_sfx") or not AudioManager.has_sfx("dojo_remote_beacon"):
		return
	var p := AudioManager.create_looping_player_3d("dojo_remote_beacon", self, -17.0 if tier != "heavy" else -15.5, 2.4, 16.0)
	if p == null:
		return
	p.bus = "SFX_Loops"
	p.doppler_tracking = AudioStreamPlayer3D.DOPPLER_TRACKING_PHYSICS_STEP
	p.pitch_scale = 1.03 if tier == "striker" else (0.94 if tier == "heavy" else 1.0)
	var len_s := p.stream.get_length() if p.stream != null else 0.0
	p.play(_rng.randf_range(0.0, maxf(0.0, len_s - 0.05)))
	_beacon_player = p


func _stop_beacon_audio() -> void:
	if _beacon_player != null and is_instance_valid(_beacon_player):
		_beacon_player.stop()
		if AudioManager != null and AudioManager.has_method("unregister_spatial_loop"):
			AudioManager.unregister_spatial_loop(_beacon_player)
		_beacon_player.queue_free()
	_beacon_player = null


func _ensure_collision() -> void:
	for c in get_children():
		if c is CollisionShape3D:
			return
	var col := CollisionShape3D.new()
	col.name = "RemoteSphereCollision"
	var sph := SphereShape3D.new()
	# Slightly generous sphere collider (0.21 m) makes VR saber slices & deflected-bolt returns ultra-crisp!
	sph.radius = 0.21
	col.shape = sph
	add_child(col)


func _build_visual() -> void:
	if _visual_root != null and is_instance_valid(_visual_root):
		return
	_visual_root = Node3D.new()
	_visual_root.name = "RemoteVisual"
	add_child(_visual_root)

	var loaded_glb := false
	if ResourceLoader.exists(REMOTE_GLB_PATH):
		var packed := load(REMOTE_GLB_PATH) as PackedScene
		if packed != null:
			var inst := packed.instantiate()
			if inst != null:
				_visual_root.add_child(inst)
				loaded_glb = true
				_collect_emitter_materials(inst)

	if not loaded_glb:
		# Graceful fallback if GLB is not yet imported (never occurs in shipped build)
		var mi := MeshInstance3D.new()
		var sm := SphereMesh.new()
		sm.radius = REMOTE_RADIUS
		sm.height = REMOTE_RADIUS * 2.0
		sm.radial_segments = 28
		sm.rings = 16
		mi.mesh = sm
		var mat := StandardMaterial3D.new()
		mat.albedo_color = Color(0.68, 0.70, 0.74)
		mat.metallic = 0.82
		mat.roughness = 0.28
		mi.material_override = mat
		_visual_root.add_child(mi)

	# Heavy energy shield shell (translucent electric cyan-violet force bubble)
	if max_shield_hp > 0.0:
		_shield_shell = MeshInstance3D.new()
		_shield_shell.name = "RemoteShieldShell"
		_shield_shell.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var ssm := SphereMesh.new()
		ssm.radius = 0.24
		ssm.height = 0.48
		ssm.radial_segments = 24
		ssm.rings = 14
		_shield_shell.mesh = ssm
		_shield_mat = StandardMaterial3D.new()
		_shield_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		_shield_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		_shield_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_shield_mat.albedo_color = Color(0.24, 0.76, 1.0, 0.24)
		_shield_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
		_shield_shell.material_override = _shield_mat
		_visual_root.add_child(_shield_shell)

	if DisplayServer.get_name() == "headless":
		return

	# Telegraph point light (only energizes while charging a shot — zero Quest 3 idle cost)
	_telegraph_light = OmniLight3D.new()
	_telegraph_light.name = "TelegraphLight"
	_telegraph_light.light_color = Color(1.0, 0.42, 0.14)
	_telegraph_light.light_energy = 0.0
	_telegraph_light.omni_range = 2.8
	_telegraph_light.omni_attenuation = 1.8
	_telegraph_light.light_specular = 0.2
	_telegraph_light.shadow_enabled = false
	add_child(_telegraph_light)

	# Subtle laser sight telegraph beam pointing toward target during the 0.65 s charge window!
	_telegraph_beam = MeshInstance3D.new()
	_telegraph_beam.name = "TelegraphLaser"
	_telegraph_beam.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var cyl := CylinderMesh.new()
	cyl.top_radius = 0.005
	cyl.bottom_radius = 0.005
	cyl.height = 1.0
	cyl.radial_segments = 8
	_telegraph_beam.mesh = cyl
	_telegraph_beam_mat = StandardMaterial3D.new()
	_telegraph_beam_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_telegraph_beam_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_telegraph_beam_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_telegraph_beam_mat.albedo_color = Color(1.0, 0.34, 0.12, 0.55)
	_telegraph_beam.material_override = _telegraph_beam_mat
	_telegraph_beam.visible = false
	add_child(_telegraph_beam)


func _collect_emitter_materials(root: Node) -> void:
	if root is MeshInstance3D:
		var mi := root as MeshInstance3D
		var mesh := mi.mesh
		if mesh != null:
			for s in mesh.get_surface_count():
				var m: Material = mi.get_active_material(s)
				if m != null and (m.resource_name.to_lower().contains("emitter") or m.resource_name.to_lower().contains("core")):
					var dup := m.duplicate() as BaseMaterial3D
					if dup != null:
						mi.set_surface_override_material(s, dup)
						_emitter_mats.append(dup)
	for child in root.get_children():
		_collect_emitter_materials(child)


## Exact center target point so BlasterBolt.compute_perfect_return_dir() hits dead-center!
func get_aim_origin() -> Vector3:
	return global_position


func get_chest_position() -> Vector3:
	return global_position


func is_charging_shot() -> bool:
	return _is_charging and not is_destroyed and not is_force_grabbed


func get_charge_ratio() -> float:
	if not _is_charging or _charge_duration <= 0.01:
		return 0.0
	return clampf(_charge_timer / _charge_duration, 0.0, 1.0)


func _physics_process(delta: float) -> void:
	super._physics_process(delta)
	if is_destroyed or is_shattered:
		return

	_bob_phase += delta
	if _stun_recover_timer > 0.0:
		_stun_recover_timer = maxf(0.0, _stun_recover_timer - delta)

	# Keep shield visual synced
	if _shield_shell != null and is_instance_valid(_shield_shell):
		_shield_shell.visible = shield_hp > 0.0
		if _shield_shell.visible and _shield_mat != null:
			var pulse := 0.18 + 0.08 * sin(_bob_phase * 5.0)
			_shield_mat.albedo_color = Color(0.24, 0.78, 1.0, pulse)

	# Pause firing & orbit while Force-Grabbed or actively thrown!
	if is_force_grabbed or _thrown_timer > 0.0 or _stun_recover_timer > 0.0:
		_cancel_charge()
		return

	if not is_instance_valid(target_player) or not target_player.is_inside_tree():
		_cancel_charge()
		return
	if "is_dead" in target_player and bool(target_player.get("is_dead")):
		_cancel_charge()
		return

	_tick_orbit_goal(delta)
	_tick_firing_logic(delta)


func _tick_orbit_goal(delta: float) -> void:
	var center := target_player.global_position
	var spd_mult := 0.25 if _is_charging else 1.0
	_orbit_angle += _orbit_dir * _orbit_speed * spd_mult * delta
	var bob_y := sin(_bob_phase * 2.4) * 0.14
	var desired := Vector3(
		center.x + sin(_orbit_angle) * _orbit_radius,
		clampf(_orbit_height + bob_y, MIN_HOVER_Y, MAX_HOVER_Y),
		center.z + cos(_orbit_angle) * _orbit_radius
	)
	# Clamp inside circular Dojo sanctuary
	var flat := Vector2(desired.x, desired.z)
	if flat.length() > ARENA_MAX_RADIUS:
		flat = flat.normalized() * ARENA_MAX_RADIUS
		desired.x = flat.x
		desired.z = flat.y
	# Gently separate from sibling remotes so orbs never stack
	var tree := get_tree()
	if tree != null:
		for raw_r: Variant in tree.get_nodes_in_group("dojo_remote"):
			if not is_instance_valid(raw_r) or raw_r == self or not (raw_r is Node3D):
				continue
			var other := raw_r as Node3D
			var diff := global_position - other.global_position
			var d := diff.length()
			if d > 0.01 and d < 1.35:
				desired += (diff / d) * (1.35 - d) * 0.85
	_hover_anchor = desired


func _integrate_forces(state: PhysicsDirectBodyState3D) -> void:
	super._integrate_forces(state)
	if is_destroyed or is_shattered:
		return
	if is_force_grabbed or _thrown_timer > 0.0 or _stun_recover_timer > 0.0:
		return
	# Smooth repulsor spring-damper hovering around the player
	var to_goal := _hover_anchor - state.transform.origin
	var desired_vel := (to_goal * 4.4).limit_length(5.8)
	var blend := 1.0 - exp(-6.5 * state.step)
	state.linear_velocity = state.linear_velocity.lerp(desired_vel, blend)
	# Gentle gyroscopic spin while aiming toward player
	if is_instance_valid(target_player):
		var look_t := _get_player_chest() - state.transform.origin
		look_t.y = 0.0
		if look_t.length_squared() > 0.01:
			var target_yaw := atan2(-look_t.x, -look_t.z)
			var cur_yaw := state.transform.basis.get_euler().y
			var diff_y := wrapf(target_yaw - cur_yaw, -PI, PI)
			state.angular_velocity = Vector3(0.0, clampf(diff_y * 4.2, -3.5, 3.5), 0.0)


func _tick_firing_logic(delta: float) -> void:
	if _burst_remaining > 0:
		_burst_gap_timer -= delta
		if _burst_gap_timer <= 0.0:
			_fire_stun_bolt()
			_burst_remaining -= 1
			if _burst_remaining > 0:
				_burst_gap_timer = 0.24 if tier == "striker" else 0.28
			else:
				_schedule_next_shot()
		return

	if _is_charging:
		_charge_timer += delta
		var ratio := clampf(_charge_timer / maxf(_charge_duration, 0.1), 0.0, 1.0)
		_update_telegraph_visuals(ratio)
		if _charge_timer >= _charge_duration:
			_is_charging = false
			_update_telegraph_visuals(0.0)
			_fire_stun_bolt()
			if tier == "striker":
				_burst_remaining = 1
				_burst_gap_timer = 0.26
			elif tier == "heavy":
				_burst_remaining = 2
				_burst_gap_timer = 0.28
			else:
				_schedule_next_shot()
		return

	_fire_cooldown -= delta
	if _fire_cooldown <= 0.0:
		_begin_charge()


func _schedule_next_shot() -> void:
	# Flip orbit direction occasionally so players read dynamic 360 deg angles!
	if _rng.randf() < 0.42:
		_orbit_dir = -_orbit_dir
	match tier:
		"scout":
			_fire_cooldown = _rng.randf_range(2.1, 3.0)
		"striker":
			_fire_cooldown = _rng.randf_range(1.65, 2.35)
		_:
			_fire_cooldown = _rng.randf_range(2.0, 2.75)


func _begin_charge() -> void:
	_is_charging = true
	_charge_timer = 0.0
	if DisplayServer.get_name() != "headless":
		var pitch := 1.08 if tier == "striker" else (0.86 if tier == "heavy" else 1.0)
		if AudioManager.has_method("get_stream") and AudioManager.call("get_stream", "dojo_remote_charge") != null:
			AudioManager.play_3d("dojo_remote_charge", global_position, -3.5, 0.03, pitch)
		else:
			AudioManager.play_3d("scan_dart_ping", global_position, -6.0, 0.04, 1.25)


func _cancel_charge() -> void:
	if _is_charging:
		_is_charging = false
		_charge_timer = 0.0
		_update_telegraph_visuals(0.0)
	_burst_remaining = 0


func _update_telegraph_visuals(ratio: float) -> void:
	if DisplayServer.get_name() == "headless":
		return
	var active := ratio > 0.001
	var col := Color(1.0, 0.56, 0.14).lerp(Color(1.0, 0.16, 0.10), ratio)
	for mat in _emitter_mats:
		if mat != null:
			mat.emission_enabled = true
			mat.emission = col
			mat.emission_energy_multiplier = lerpf(1.2, 6.8, ratio)
	if _telegraph_light != null and is_instance_valid(_telegraph_light):
		_telegraph_light.light_color = col
		_telegraph_light.light_energy = lerpf(0.0, 2.4, ratio)
	if _telegraph_beam != null and is_instance_valid(_telegraph_beam):
		_telegraph_beam.visible = active and is_instance_valid(target_player)
		if _telegraph_beam.visible:
			var aim_pt := _get_player_chest()
			var to_t := aim_pt - global_position
			var dist := clampf(to_t.length() * (0.35 + 0.65 * ratio), 0.2, 8.5)
			var dir := to_t.normalized() if to_t.length_squared() > 0.001 else Vector3.FORWARD
			var mid := global_position + dir * (dist * 0.5)
			var up_y := dir
			var ref_v := Vector3.UP if absf(up_y.dot(Vector3.UP)) < 0.94 else Vector3.RIGHT
			var rx := ref_v.cross(up_y).normalized()
			var rz := rx.cross(up_y).normalized()
			_telegraph_beam.global_transform = Transform3D(Basis(rx, up_y, rz), mid)
			_telegraph_beam.scale = Vector3(1.0 + ratio * 0.7, dist, 1.0 + ratio * 0.7)
			if _telegraph_beam_mat != null:
				_telegraph_beam_mat.albedo_color = Color(col.r, col.g, col.b, lerpf(0.18, 0.72, ratio))


func _get_player_chest() -> Vector3:
	if not is_instance_valid(target_player):
		return Vector3(0.0, 1.25, 0.0)
	if target_player.has_method("get_chest_position"):
		var chest: Vector3 = target_player.call("get_chest_position") as Vector3
		# In VR, aim slightly toward true HMD chest height so standing & seated players both get crisp deflections!
		if XRManager.is_vr_active():
			var vr_rig_v: Variant = target_player.get("vr_rig") if ("vr_rig" in target_player) else null
			if is_instance_valid(vr_rig_v) and vr_rig_v is Node:
				var cam := (vr_rig_v as Node).get_node_or_null("XROrigin3D/XRCamera3D") as Node3D
				if cam != null and cam.is_inside_tree():
					return cam.global_position - Vector3(0.0, 0.34, 0.0)
		return chest
	return target_player.global_position + Vector3(0.0, 1.22, 0.0)


func _fire_stun_bolt() -> void:
	if is_destroyed or not is_inside_tree() or not is_instance_valid(target_player):
		return
	var target_pt := _get_player_chest()
	var spread_rad := deg_to_rad(1.4 if tier == "heavy" else 2.2)
	var raw_dir := (target_pt - global_position)
	var dir := raw_dir.normalized() if raw_dir.length_squared() > 0.001 else Vector3.FORWARD
	dir = dir.rotated(Vector3.UP, _rng.randf_range(-spread_rad, spread_rad)).normalized()
	var spawn_origin := global_position + dir * 0.24

	var lvl := get_tree().get_first_node_in_group("temple_level")
	var parent_node: Node = lvl if lvl != null else get_parent()
	if parent_node == null:
		return

	var bolt := BlasterBolt.new()
	# Tuned slightly slower than DC-15S (28-34 m/s) for ultra-satisfying VR physical deflection timing!
	bolt.speed = 27.0 if tier == "scout" else (31.5 if tier == "striker" else 34.0)
	bolt.damage = 12.0 if tier == "scout" else (14.0 if tier == "striker" else 17.0)
	bolt.bolt_color = Color(1.0, 0.26, 0.16) if tier == "heavy" else Color(1.0, 0.44, 0.18)
	parent_node.add_child(bolt)
	bolt.launch(spawn_origin, dir, self, "dojo_enemy")

	if DisplayServer.get_name() != "headless":
		if AudioManager.has_method("get_stream") and AudioManager.call("get_stream", "dojo_remote_shot") != null:
			AudioManager.play_3d("dojo_remote_shot", spawn_origin, -2.8, 0.05, 1.04 if tier == "striker" else 0.96)
		else:
			# Warm DC-15S fallback (no bright 1.24-pitched DC-17 chirp).
			AudioManager.play_3d("blaster_dc15s", spawn_origin, -4.5, 0.03, 0.95)
		VfxManager.spawn_spark_burst(spawn_origin, bolt.bolt_color, 6, dir, 26.0)


## Called when a deflected BlasterBolt strikes this training remote.
func take_deflected_bolt_hit(dmg: float, is_perfect: bool, deflector: Node3D, hit_pos: Vector3, bolt_dir: Vector3) -> void:
	if is_destroyed:
		return
	# Perfect deflect ALWAYS shatters shield & destroys even Heavy Remotes in one cinematic return!
	if is_perfect:
		shield_hp = 0.0
		_destroy_remote("deflect_perfect", hit_pos, bolt_dir * 7.5, deflector)
		return
	# Standard aimed VR/Desktop deflect instantly destroys Scout/Striker or shatters Heavy shield!
	if shield_hp > 0.0:
		shield_hp = 0.0
		_stun_recover_timer = 0.95
		_cancel_charge()
		VfxManager.spawn_force_ring(hit_pos, -bolt_dir, 0.95)
		VfxManager.spawn_spark_burst(hit_pos, Color(0.35, 0.86, 1.0), 16, -bolt_dir, 52.0)
		AudioManager.play_3d("armor_plate_break", hit_pos, -2.5, 0.04, 1.15)
		return
	if dmg >= 20.0 or tier != "heavy":
		_destroy_remote("deflect", hit_pos, bolt_dir * 6.5, deflector)
	else:
		take_prop_damage(dmg, hit_pos, bolt_dir * 5.0)


func take_prop_damage(amount: float, hit_pos: Vector3 = Vector3.ZERO, impulse: Vector3 = Vector3.ZERO) -> bool:
	if is_destroyed or is_shattered:
		return false
	var eff_pos := hit_pos if hit_pos != Vector3.ZERO else global_position
	if shield_hp > 0.0:
		shield_hp = maxf(0.0, shield_hp - amount)
		_stun_recover_timer = 0.65
		_cancel_charge()
		VfxManager.spawn_spark_burst(eff_pos, Color(0.32, 0.86, 1.0), 14, Vector3.UP, 48.0)
		if shield_hp <= 0.0:
			VfxManager.spawn_force_ring(eff_pos, Vector3.UP, 0.95)
			AudioManager.play_3d("armor_plate_break", eff_pos, -2.5, 0.04, 1.12)
		return false
	prop_hp -= amount
	_stun_recover_timer = 0.45
	_cancel_charge()
	if prop_hp <= 0.0:
		_destroy_remote("saber_or_impact", eff_pos, impulse, thrower)
		return true
	return false


func apply_crush_progress(progress: float, crusher: Node3D, dt: float) -> bool:
	if is_destroyed or is_shattered:
		return true
	crush_progress = clampf(progress, 0.0, 1.0)
	_cancel_charge()
	if shield_hp > 0.0 and crush_progress >= 0.35:
		shield_hp = 0.0
		VfxManager.spawn_force_ring(global_position, Vector3.UP, 0.95)
		AudioManager.play_3d("armor_plate_break", global_position, -2.5, 0.04, 1.15)
	if crush_progress >= 0.95:
		_destroy_remote("force_crush", global_position, Vector3.UP * 5.0, crusher)
		return true
	return super.apply_crush_progress(progress * 0.9, crusher, dt)


func exit_force_grab(throw_vel: Vector3 = Vector3.ZERO) -> void:
	super.exit_force_grab(throw_vel)
	gravity_scale = 0.0
	if throw_vel.length() > 3.0:
		_stun_recover_timer = 1.25


func apply_force_push(vel: Vector3, source: Node = null) -> void:
	if shield_hp > 0.0 and vel.length() >= 10.0:
		shield_hp = 0.0
		VfxManager.spawn_force_ring(global_position, vel.normalized(), 0.95)
		AudioManager.play_3d("armor_plate_break", global_position, -2.5, 0.04, 1.15)
	super.apply_force_push(vel, source)
	gravity_scale = 0.0
	_stun_recover_timer = 1.25
	_cancel_charge()


func _destroy_remote(cause: String, pos: Vector3, _impulse: Vector3, killer: Node) -> void:
	if is_destroyed:
		return
	is_destroyed = true
	is_shattered = true
	_stop_beacon_audio()
	_cancel_charge()
	if is_force_grabbed:
		exit_force_grab(Vector3.ZERO)
	# Refill Jedi Force energy on remote destruction!
	if killer != null and is_instance_valid(killer) and ("force" in killer):
		var f_v: Variant = killer.get("force")
		if is_instance_valid(f_v) and f_v.has_method("grant_kill_refill"):
			var kind := "deflect" if cause.begins_with("deflect") else ("force" if cause.begins_with("force") else "saber")
			f_v.call("grant_kill_refill", kind)
	if DisplayServer.get_name() != "headless":
		VfxManager.spawn_spark_burst(pos, Color(1.0, 0.72, 0.24), 22, Vector3.UP, 74.0)
		VfxManager.spawn_impact_flash(pos, Color(1.0, 0.84, 0.36), 6.2, 6.0, 0.20)
		AudioManager.play_3d("prop_shatter_1", pos, -2.2, 0.06, 1.18)
	remote_destroyed.emit(self, cause)
	queue_free()
