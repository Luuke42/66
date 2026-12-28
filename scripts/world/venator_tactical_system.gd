class_name VenatorTacticalSystem
extends Node3D
## v1.35.0 — Republic Venator-Class Star Destroyer Interactive Ship Systems:
##   1. Mag-Con Shield Decompression Vent Console (Main Hangar):
##      4.5 s shield drop & vacuum suction pulling fighters and crates toward the space portal
##      (with shimmering shader flicker, decompression air streaks & safety barrier arrest).
##   2. Hyperdrive Reactor Control Console (Reactor Hall):
##      Alternates an 18 s Ship Wing Power Blackout (dims Hangar & Corridors, activates red
##      emergency lighting & dark stealth AABBs so AI Clone flashlights snap ON) and a
##      Cherenkov Core Surge Shockwave (expanding cyan plasma ring around the 18.5 m core).
##   3. Detention Block Laser-Cell Override Console (Brig Entrance):
##      Toggles all 4 crimson laser holding cell barriers (bars, energy curtain & colliders)
##      OPEN <-> LOCKED live in combat.
##   4. 3 Functional Clone Medbay Bacta Healing Pods:
##      Interactive healing mist pods (+40 HP, 20 s per-pod cooldown) usable by both Jedi
##      and Clone Troopers via E / R1 or direct physical VR hand-tap.

signal magcon_vent_changed(active: bool)
signal blackout_changed(active: bool)
signal reactor_surge_triggered(actor: Node3D)
signal detention_cells_changed(cells_open: bool)
signal bacta_pod_used(pod_id: String, actor: Node3D, healed_hp: float)

const CONSOLE_GLB_PATH := "res://assets/environment/props/temple_security_console.glb"
const MAGCON_VENT_DURATION := 4.5
const MAGCON_VENT_COOLDOWN := 18.0
const BLACKOUT_DURATION := 18.0
const BLACKOUT_COOLDOWN := 22.0
const SURGE_COOLDOWN := 14.0
const SURGE_RADIUS := 11.8
const SURGE_DAMAGE := 30.0
const DETENTION_COOLDOWN := 2.0
const BACTA_HEAL_AMOUNT := 40.0
const BACTA_COOLDOWN := 20.0
const VR_TAP_RADIUS := 0.36

var level: Node = null
var _console_scene: PackedScene = null
var _interactables: Dictionary = {} # id -> Dictionary
var _magcon_vent_timer: float = 0.0
var _magcon_vent_cd: float = 0.0
var _magcon_vent_count: int = 0
var _vent_flicker_val: float = 0.0
var _vent_particles: GPUParticles3D = null

var _blackout_timer: float = 0.0
var _blackout_cd: float = 0.0
var _blackout_count: int = 0
var _blackout_saved_lights: Array[Dictionary] = []
var _blackout_dark_indices: Array[int] = []
var _reactor_next_mode: String = "blackout"
var _surge_cd: float = 0.0
var _surge_count: int = 0
var _surge_ring: MeshInstance3D = null
var _surge_ring_t: float = -1.0

var _detention_open: bool = false
var _detention_cd: float = 0.0
var _detention_toggle_count: int = 0
var _detention_visuals: Array[Node3D] = []
var _detention_colliders: Array[CollisionShape3D] = []

var _bacta_use_count: int = 0
var _vr_tap_cd: Dictionary = {} # id -> float
var _time: float = 0.0


func setup(owner_level: Node) -> void:
	level = owner_level
	if ResourceLoader.exists(CONSOLE_GLB_PATH):
		_console_scene = load(CONSOLE_GLB_PATH) as PackedScene
	_bind_detention_barriers()
	_spawn_ship_consoles()
	_bind_medbay_bacta_pods()
	_build_runtime_vfx()


func _process(delta: float) -> void:
	_time += delta
	_magcon_vent_cd = maxf(0.0, _magcon_vent_cd - delta)
	_blackout_cd = maxf(0.0, _blackout_cd - delta)
	_surge_cd = maxf(0.0, _surge_cd - delta)
	_detention_cd = maxf(0.0, _detention_cd - delta)

	for id_key in _vr_tap_cd.keys():
		_vr_tap_cd[id_key] = maxf(0.0, float(_vr_tap_cd[id_key]) - delta)

	_tick_magcon_vent(delta)
	_tick_blackout(delta)
	_tick_surge_ring(delta)
	_tick_bacta_pods(delta)
	_tick_vr_hand_taps()


func _bind_detention_barriers() -> void:
	_detention_visuals.clear()
	_detention_colliders.clear()
	if level == null:
		return
	var env_root := level.get("_environment_root") as Node3D
	if env_root == null:
		return
	for node in env_root.find_children("*", "Node3D", true, false):
		var nm := String(node.name).to_lower()
		if nm.begins_with("detention_laser_bars") or nm.begins_with("detention_laser_field"):
			_detention_visuals.append(node as Node3D)
			if nm.begins_with("detention_laser_field") and node is MeshInstance3D and DisplayServer.get_name() != "headless":
				_apply_detention_energy_curtain_shader(node as MeshInstance3D)
			for cs in node.find_children("*", "CollisionShape3D", true, false):
				_detention_colliders.append(cs as CollisionShape3D)
		elif nm.begins_with("detention_laser"):
			for cs in node.find_children("*", "CollisionShape3D", true, false):
				_detention_colliders.append(cs as CollisionShape3D)


func _apply_detention_energy_curtain_shader(mi: MeshInstance3D) -> void:
	var sh := Shader.new()
	sh.code = """
shader_type spatial;
render_mode blend_add, depth_draw_never, cull_disabled, unshaded;
void fragment() {
	float scan = 0.60 + 0.40 * sin(UV.y * 90.0 - TIME * 7.5);
	float pulse = 0.82 + 0.18 * sin(TIME * 4.2 + UV.x * 12.0);
	float edge = pow(1.0 - abs(dot(normalize(NORMAL), normalize(VIEW))), 1.8);
	vec3 col = mix(vec3(1.0, 0.06, 0.04), vec3(1.0, 0.28, 0.18), edge * 0.65);
	ALBEDO = col * (1.25 * scan * pulse);
	ALPHA = clamp((0.065 + 0.095 * edge) * scan, 0.02, 0.22);
}
"""
	var sm := ShaderMaterial.new()
	sm.shader = sh
	mi.material_override = sm
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


func _spawn_ship_consoles() -> void:
	var headless := DisplayServer.get_name() == "headless"
	var specs := [
		{
			"id": "venator_magcon_vent",
			"kind": "magcon_vent",
			"pos": Vector3(17.5, 0.0, 17.5),
			"yaw": -PI * 0.75,
			"col": Color(0.22, 0.84, 1.0),
		},
		{
			"id": "venator_reactor_control",
			"kind": "reactor_control",
			"pos": Vector3(34.2, 0.0, -4.6),
			"yaw": PI * 0.25,
			"col": Color(0.28, 0.76, 1.0),
		},
		{
			"id": "venator_detention_override",
			"kind": "detention_override",
			"pos": Vector3(-49.8, 0.0, 7.6),
			"yaw": PI * 0.5,
			"col": Color(1.0, 0.24, 0.18),
		},
	]
	for sp in specs:
		var cid := str(sp["id"])
		var body := StaticBody3D.new()
		body.name = "VenatorConsole_%s" % cid
		body.position = sp["pos"] as Vector3
		body.rotation.y = float(sp["yaw"])
		body.collision_layer = 1
		body.collision_mask = 0
		body.add_to_group("temple_security_console")
		body.add_to_group("venator_tactical_console")
		body.add_to_group("cover_surface")
		body.set_meta("tactical_system", self)
		body.set_meta("console_id", cid)
		var cs := CollisionShape3D.new()
		var box := BoxShape3D.new()
		box.size = Vector3(1.10, 1.38, 0.85)
		cs.shape = box
		cs.position = Vector3(0.0, 0.69, 0.0)
		body.add_child(cs)
		if _console_scene != null:
			var inst := _console_scene.instantiate() as Node3D
			if inst != null:
				body.add_child(inst)
		var status_light: OmniLight3D = null
		var tap_pad: MeshInstance3D = null
		var pad_mat: StandardMaterial3D = null
		if not headless:
			status_light = OmniLight3D.new()
			status_light.position = Vector3(0.0, 1.48, 0.18)
			status_light.light_color = sp["col"] as Color
			status_light.light_energy = 1.85
			status_light.omni_range = 4.6
			status_light.shadow_enabled = false
			body.add_child(status_light)

			# Tactile glowing VRAF push-button plate on the console face (also highlights desktop E/R1 target)
			tap_pad = MeshInstance3D.new()
			tap_pad.name = "VrafButtonPad"
			var pm := BoxMesh.new()
			pm.size = Vector3(0.28, 0.06, 0.18)
			tap_pad.mesh = pm
			pad_mat = StandardMaterial3D.new()
			pad_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			pad_mat.albedo_color = sp["col"] as Color
			pad_mat.emission_enabled = true
			pad_mat.emission = sp["col"] as Color
			pad_mat.emission_energy_multiplier = 2.8
			tap_pad.material_override = pad_mat
			tap_pad.position = Vector3(0.0, 1.12, 0.24)
			tap_pad.rotation_degrees = Vector3(24.0, 0.0, 0.0)
			body.add_child(tap_pad)
		add_child(body)
		_interactables[cid] = {
			"id": cid,
			"kind": str(sp["kind"]),
			"node": body,
			"tap_offset": Vector3(0.0, 1.12, 0.24),
			"light": status_light,
			"pad_mat": pad_mat,
			"base_col": sp["col"] as Color,
			"cooldown": 0.0,
		}


func _bind_medbay_bacta_pods() -> void:
	var headless := DisplayServer.get_name() == "headless"
	var pod_positions := [
		Vector3(-59.0, 0.16, -14.0),
		Vector3(-59.0, 0.16, -10.0),
		Vector3(-59.0, 0.16, -6.0),
	]
	for i in pod_positions.size():
		var pid := "venator_bacta_pod_%d" % i
		var anchor := Node3D.new()
		anchor.name = "BactaPodTerminal_%d" % i
		# Front touchscreen side facing +X into the Clone Medbay floor
		anchor.position = pod_positions[i] + Vector3(0.88, 0.0, 0.0)
		anchor.add_to_group("temple_security_console")
		anchor.add_to_group("venator_bacta_pod")
		anchor.set_meta("tactical_system", self)
		anchor.set_meta("console_id", pid)

		var ring_mat: StandardMaterial3D = null
		var pod_light: OmniLight3D = null
		if not headless:
			var ring := MeshInstance3D.new()
			ring.name = "BactaReadyRing"
			var tor := TorusMesh.new()
			tor.inner_radius = 0.86
			tor.outer_radius = 0.96
			tor.rings = 32
			tor.ring_segments = 10
			ring.mesh = tor
			ring_mat = StandardMaterial3D.new()
			ring_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			ring_mat.albedo_color = Color(0.24, 0.96, 0.84)
			ring_mat.emission_enabled = true
			ring_mat.emission = Color(0.20, 0.95, 0.82)
			ring_mat.emission_energy_multiplier = 2.6
			ring.material_override = ring_mat
			ring.position = Vector3(-0.88, 0.03, 0.0)
			ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			anchor.add_child(ring)

			pod_light = OmniLight3D.new()
			pod_light.position = Vector3(-0.35, 1.35, 0.0)
			pod_light.light_color = Color(0.26, 0.96, 0.86)
			pod_light.light_energy = 1.65
			pod_light.omni_range = 4.2
			pod_light.shadow_enabled = false
			anchor.add_child(pod_light)
		add_child(anchor)
		_interactables[pid] = {
			"id": pid,
			"kind": "bacta_pod",
			"node": anchor,
			"pod_center": pod_positions[i],
			"tap_offset": Vector3(0.0, 1.08, 0.0),
			"light": pod_light,
			"pad_mat": ring_mat,
			"base_col": Color(0.24, 0.96, 0.84),
			"cooldown": 0.0,
		}


func _build_runtime_vfx() -> void:
	if DisplayServer.get_name() == "headless":
		return
	var is_quest := XRManager.is_quest_standalone()

	# Horizontal decompression airflow streaks rushing toward the Mag-Con Shield (+Z) during Vent!
	_vent_particles = GPUParticles3D.new()
	_vent_particles.name = "MagConDecompressionStreaks"
	_vent_particles.amount = 32 if is_quest else 72
	_vent_particles.lifetime = 0.72
	_vent_particles.emitting = false
	_vent_particles.position = Vector3(0.0, 4.2, 6.0)
	_vent_particles.visibility_aabb = AABB(Vector3(-24.0, -5.0, -24.0), Vector3(48.0, 16.0, 48.0))
	_vent_particles.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var pm := ParticleProcessMaterial.new()
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	pm.emission_box_extents = Vector3(16.0, 4.0, 14.0)
	pm.direction = Vector3(0.0, 0.04, 1.0).normalized()
	pm.spread = 8.0
	pm.initial_velocity_min = 24.0
	pm.initial_velocity_max = 38.0
	pm.gravity = Vector3.ZERO
	pm.scale_min = 0.14
	pm.scale_max = 0.28
	var qm := BoxMesh.new()
	qm.size = Vector3(0.06, 0.06, 2.8)
	var smat := StandardMaterial3D.new()
	smat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	smat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	smat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	smat.albedo_color = Color(0.72, 0.92, 1.0, 0.48)
	qm.material = smat
	_vent_particles.process_material = pm
	_vent_particles.draw_pass_1 = qm
	add_child(_vent_particles)

	# Expanding Cherenkov Reactor Overload Shockwave Ring at (46, 0.65, 0)
	_surge_ring = MeshInstance3D.new()
	_surge_ring.name = "CherenkovSurgeRing"
	var st := TorusMesh.new()
	st.inner_radius = 0.82
	st.outer_radius = 1.0
	st.rings = 40
	st.ring_segments = 12
	_surge_ring.mesh = st
	var rmat := StandardMaterial3D.new()
	rmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	rmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	rmat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	rmat.albedo_color = Color(0.24, 0.90, 1.0, 0.85)
	rmat.emission_enabled = true
	rmat.emission = Color(0.24, 0.92, 1.0)
	rmat.emission_energy_multiplier = 4.2
	_surge_ring.material_override = rmat
	_surge_ring.position = Vector3(46.0, 0.65, 0.0)
	_surge_ring.visible = false
	_surge_ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_surge_ring)


func interact_console_by_id(cid: String, actor: Node3D = null) -> bool:
	if not _interactables.has(cid):
		return false
	var entry: Dictionary = _interactables[cid]
	var kind := str(entry.get("kind", ""))
	match kind:
		"magcon_vent":
			return trigger_magcon_vent(actor)
		"reactor_control":
			if _reactor_next_mode == "blackout":
				var ok := trigger_reactor_blackout(actor)
				if ok:
					_reactor_next_mode = "surge"
				return ok
			else:
				var ok2 := trigger_reactor_surge(actor)
				if ok2:
					_reactor_next_mode = "blackout"
				return ok2
		"detention_override":
			return toggle_detention_cells(actor)
		"bacta_pod":
			return activate_bacta_pod(cid, actor)
	return false


func trigger_magcon_vent(actor: Node3D = null) -> bool:
	if _magcon_vent_timer > 0.0 or _magcon_vent_cd > 0.0:
		return false
	_magcon_vent_timer = MAGCON_VENT_DURATION
	_magcon_vent_cd = MAGCON_VENT_COOLDOWN
	_magcon_vent_count += 1
	if _vent_particles != null:
		_vent_particles.emitting = true
	if DisplayServer.get_name() != "headless":
		AudioManager.play_3d("force_push_charge", Vector3(0.0, 6.0, 22.0), -5.0, 0.04, 0.72)
		AudioManager.play_3d("force_push_release", Vector3(0.0, 4.0, 16.0), -4.5, 0.05, 0.54)
		VfxManager.spawn_spark_burst(Vector3(17.5, 1.3, 17.5), Color(0.28, 0.88, 1.0), 14, Vector3.UP, 60.0)
		if actor != null and actor.get("is_player_controlled"):
			AudioManager.play_2d("flashlight_click", -7.0, 0.86)
	magcon_vent_changed.emit(true)
	return true


func trigger_reactor_blackout(_actor: Node3D = null) -> bool:
	if _blackout_timer > 0.0 or _blackout_cd > 0.0:
		return false
	_blackout_timer = BLACKOUT_DURATION
	_blackout_cd = BLACKOUT_COOLDOWN
	_blackout_count += 1
	_blackout_saved_lights.clear()
	_blackout_dark_indices.clear()

	# Dim Main Hangar & Corridor lights to 10% (leaving crimson Detention & emergency glow!)
	var blackout_zones := [
		AABB(Vector3(-28.0, -1.0, -26.0), Vector3(56.0, 24.0, 52.0)),
		AABB(Vector3(-62.0, -1.0, -34.0), Vector3(44.0, 12.0, 58.0)),
	]
	if level != null:
		var lights_arr: Variant = level.get("_arch_lights")
		if lights_arr is Array:
			for l in lights_arr:
				var om := l as OmniLight3D
				if om == null or not is_instance_valid(om):
					continue
				var lp := om.global_position
				var in_zone := false
				for bz in blackout_zones:
					if (bz as AABB).has_point(lp):
						in_zone = true
						break
				if in_zone:
					_blackout_saved_lights.append({"light": om, "energy": om.light_energy, "col": om.light_color})
					om.light_energy = om.light_energy * 0.14
					om.light_color = Color(1.0, 0.18, 0.14)
		var dark_zones: Variant = level.get("dark_stealth_zones")
		if dark_zones is Array:
			for bz in blackout_zones:
				_blackout_dark_indices.append((dark_zones as Array).size())
				(dark_zones as Array).append(bz)
		# Wake AI Clone Troopers inside the blacked-out ship sectors to snap flashlights ON!
		var troopers: Variant = level.get("_trooper_nodes")
		if troopers is Array:
			for tn in troopers:
				var tr := tn as Node3D
				if tr == null or not is_instance_valid(tr) or bool(tr.get("is_dead")):
					continue
				var in_b := false
				for bz in blackout_zones:
					if (bz as AABB).has_point(tr.global_position):
						in_b = true
						break
				if in_b and tr.has_method("set_flashlight_enabled"):
					tr.call("set_flashlight_enabled", true)

	if DisplayServer.get_name() != "headless":
		AudioManager.play_3d("force_push_release", Vector3(34.2, 2.0, -4.6), -6.5, 0.05, 0.42)
		VfxManager.spawn_spark_burst(Vector3(34.2, 1.3, -4.6), Color(1.0, 0.28, 0.18), 16, Vector3.UP, 65.0)
	blackout_changed.emit(true)
	return true


func trigger_reactor_surge(actor: Node3D = null) -> bool:
	if _surge_cd > 0.0:
		return false
	_surge_cd = SURGE_COOLDOWN
	_surge_count += 1
	_surge_ring_t = 0.0
	if _surge_ring != null:
		_surge_ring.visible = true
		_surge_ring.scale = Vector3(4.2, 1.0, 4.2)

	var core_pos := Vector3(46.0, 0.8, 0.0)
	var actor_team := str(actor.get("team")) if actor != null and "team" in actor else ""
	if level != null:
		for group_key in ["_jedi_nodes", "_trooper_nodes"]:
			var arr: Variant = level.get(group_key)
			if not (arr is Array):
				continue
			for u in arr:
				var ch := u as CharacterBody3D
				if ch == null or not is_instance_valid(ch) or ch == actor or bool(ch.get("is_dead")):
					continue
				if ch.global_position.y > 4.6:
					continue
				var delta_v := ch.global_position - core_pos
				delta_v.y = 0.0
				var dist := delta_v.length()
				if dist > SURGE_RADIUS or dist < 0.05:
					continue
				var dir := delta_v / dist
				ch.velocity += dir * 13.5 + Vector3.UP * 4.2
				if actor_team.is_empty() or str(ch.get("team")) != actor_team:
					if ch.has_method("apply_damage"):
						ch.call("apply_damage", SURGE_DAMAGE, actor, ch.global_position + Vector3.UP * 1.0, dir * 12.0)

	if DisplayServer.get_name() != "headless":
		VfxManager.spawn_spark_burst(Vector3(46.0, 3.2, 0.0), Color(0.24, 0.90, 1.0), 28, Vector3.UP, 88.0)
		VfxManager.spawn_impact_flash(Vector3(46.0, 2.5, 0.0), Color(0.24, 0.92, 1.0), 9.5, 22.0, 0.35)
		AudioManager.play_3d("force_push_release", core_pos, -4.0, 0.05, 0.65)
	reactor_surge_triggered.emit(actor)
	return true


func toggle_detention_cells(actor: Node3D = null) -> bool:
	if _detention_cd > 0.0:
		return false
	_detention_cd = DETENTION_COOLDOWN
	_detention_open = not _detention_open
	_detention_toggle_count += 1
	var locked := not _detention_open

	for vn in _detention_visuals:
		if is_instance_valid(vn):
			vn.visible = locked
	for cs in _detention_colliders:
		if is_instance_valid(cs):
			cs.set_deferred("disabled", not locked)

	var entry: Dictionary = _interactables.get("venator_detention_override", {})
	var col := Color(0.22, 0.96, 0.52) if _detention_open else Color(1.0, 0.24, 0.18)
	var light := entry.get("light", null) as OmniLight3D
	if light != null and is_instance_valid(light):
		light.light_color = col
	var pmat := entry.get("pad_mat", null) as StandardMaterial3D
	if pmat != null:
		pmat.albedo_color = col
		pmat.emission = col

	if DisplayServer.get_name() != "headless":
		AudioManager.play_3d("saber_retract" if _detention_open else "saber_ignite", Vector3(-56.0, 2.0, 11.5), -6.5, 0.04, 0.82)
		VfxManager.spawn_spark_burst(Vector3(-49.8, 1.25, 7.6), col, 12, Vector3.UP, 55.0)
		if actor != null and actor.get("is_player_controlled"):
			AudioManager.play_2d("flashlight_click", -8.0, 1.15 if _detention_open else 0.85)
	detention_cells_changed.emit(_detention_open)
	return true


func activate_bacta_pod(pod_id: String, actor: Node3D = null) -> bool:
	if not _interactables.has(pod_id):
		return false
	var entry: Dictionary = _interactables[pod_id]
	if float(entry.get("cooldown", 0.0)) > 0.0:
		return false
	entry["cooldown"] = BACTA_COOLDOWN
	_bacta_use_count += 1

	var healed := 0.0
	if actor != null and is_instance_valid(actor) and "health" in actor and "max_health" in actor:
		var cur_hp := float(actor.get("health"))
		var max_hp := float(actor.get("max_health"))
		var new_hp := minf(max_hp, cur_hp + BACTA_HEAL_AMOUNT)
		healed = maxf(0.0, new_hp - cur_hp)
		actor.set("health", new_hp)
		if actor.has_signal("health_changed"):
			actor.emit_signal("health_changed", new_hp, max_hp)

	var p_center: Vector3 = entry.get("pod_center", Vector3(-59.0, 0.16, -10.0))
	if DisplayServer.get_name() != "headless":
		VfxManager.spawn_spark_burst(p_center + Vector3(0.65, 1.45, 0.0), Color(0.28, 0.98, 0.90), 20, Vector3.RIGHT, 62.0)
		VfxManager.spawn_impact_flash(p_center + Vector3(0.5, 1.5, 0.0), Color(0.26, 0.96, 0.88), 4.5, 7.2, 0.32)
		AudioManager.play_3d("force_pull", p_center + Vector3(0.5, 1.3, 0.0), -7.5, 0.05, 1.32)
		if actor != null and actor.get("is_player_controlled"):
			AudioManager.play_2d("flashlight_click", -9.0, 1.28)
	bacta_pod_used.emit(pod_id, actor, healed)
	return true


func _tick_magcon_vent(delta: float) -> void:
	var target_f := 1.0 if _magcon_vent_timer > 0.0 else 0.0
	_vent_flicker_val = lerpf(_vent_flicker_val, target_f, clampf(delta * 8.0, 0.0, 1.0))
	if level != null:
		var shield := level.get("_magcon_shield_mesh") as MeshInstance3D
		if shield != null and is_instance_valid(shield):
			var sm := shield.material_override as ShaderMaterial
			if sm != null:
				sm.set_shader_parameter("vent_flicker", _vent_flicker_val)

	if _magcon_vent_timer <= 0.0:
		return
	_magcon_vent_timer = maxf(0.0, _magcon_vent_timer - delta)
	var hangar_box := AABB(Vector3(-24.0, -0.5, -18.0), Vector3(48.0, 14.0, 42.8))

	if level != null:
		for group_key in ["_jedi_nodes", "_trooper_nodes"]:
			var arr: Variant = level.get(group_key)
			if not (arr is Array):
				continue
			for u in arr:
				var ch := u as CharacterBody3D
				if ch == null or not is_instance_valid(ch) or bool(ch.get("is_dead")):
					continue
				if hangar_box.has_point(ch.global_position) and ch.global_position.z < 24.4:
					var prox := clampf((ch.global_position.z + 18.0) / 42.0, 0.25, 1.0)
					ch.velocity += Vector3(0.0, 0.35, 16.5 * prox) * delta
		var props_root := level.get("_props_root") as Node3D
		if props_root != null:
			for p in props_root.get_children():
				var rb := p as RigidBody3D
				if rb != null and is_instance_valid(rb) and hangar_box.has_point(rb.global_position) and rb.global_position.z < 24.2:
					rb.apply_central_force(Vector3(0.0, 22.0, 240.0 * clampf(rb.mass * 0.06, 0.5, 2.5)))

	if _magcon_vent_timer <= 0.0:
		if _vent_particles != null:
			_vent_particles.emitting = false
		magcon_vent_changed.emit(false)


func _tick_blackout(delta: float) -> void:
	if _blackout_timer <= 0.0:
		return
	_blackout_timer = maxf(0.0, _blackout_timer - delta)
	if _blackout_timer > 0.0:
		return
	for item in _blackout_saved_lights:
		var om := item["light"] as OmniLight3D
		if om != null and is_instance_valid(om):
			om.light_energy = float(item["energy"])
			om.light_color = item["col"] as Color
	_blackout_saved_lights.clear()
	if level != null:
		var dark_zones: Variant = level.get("dark_stealth_zones")
		if dark_zones is Array:
			_blackout_dark_indices.sort()
			for i in range(_blackout_dark_indices.size() - 1, -1, -1):
				var idx := _blackout_dark_indices[i]
				if idx >= 0 and idx < (dark_zones as Array).size():
					(dark_zones as Array).remove_at(idx)
	_blackout_dark_indices.clear()
	blackout_changed.emit(false)


func _tick_surge_ring(delta: float) -> void:
	if _surge_ring_t < 0.0 or _surge_ring == null:
		return
	_surge_ring_t += delta
	var dur := 0.72
	if _surge_ring_t >= dur:
		_surge_ring_t = -1.0
		_surge_ring.visible = false
		return
	var u := _surge_ring_t / dur
	var rad := lerpf(4.2, SURGE_RADIUS + 1.2, u)
	_surge_ring.scale = Vector3(rad, 1.0 + u * 0.4, rad)
	var rmat := _surge_ring.material_override as StandardMaterial3D
	if rmat != null:
		rmat.albedo_color.a = (1.0 - u) * 0.85


func _tick_bacta_pods(delta: float) -> void:
	for cid in _interactables.keys():
		var entry: Dictionary = _interactables[cid]
		if str(entry.get("kind", "")) != "bacta_pod":
			continue
		var cd := maxf(0.0, float(entry.get("cooldown", 0.0)) - delta)
		entry["cooldown"] = cd
		var ready := cd <= 0.0
		var col := Color(0.24, 0.96, 0.84) if ready else Color(1.0, 0.56, 0.16)
		var pulse := 1.0 + sin(_time * (2.6 if ready else 5.2)) * 0.16
		var rmat := entry.get("pad_mat", null) as StandardMaterial3D
		if rmat != null:
			rmat.albedo_color = col
			rmat.emission = col
			rmat.emission_energy_multiplier = (2.6 if ready else 1.4) * pulse
		var lt := entry.get("light", null) as OmniLight3D
		if lt != null and is_instance_valid(lt):
			lt.light_color = col
			lt.light_energy = (1.65 if ready else 0.85) * pulse


func _tick_vr_hand_taps() -> void:
	if not XRManager.is_vr_active():
		return
	var player := level.get("_player_node") as Node3D if level != null else null
	if player == null or not is_instance_valid(player):
		return
	var hands := {
		"left": XRManager.get("_left_controller"),
		"right": XRManager.get("_right_controller"),
	}
	for hand_name in hands.keys():
		var ctrl := hands[hand_name] as Node3D
		if ctrl == null or not is_instance_valid(ctrl) or not ctrl.is_inside_tree():
			continue
		var hpos := ctrl.global_position
		for cid in _interactables.keys():
			if float(_vr_tap_cd.get(cid, 0.0)) > 0.0:
				continue
			var entry: Dictionary = _interactables[cid]
			var node := entry.get("node", null) as Node3D
			if node == null or not is_instance_valid(node):
				continue
			var pad_pos := node.to_global(entry.get("tap_offset", Vector3(0.0, 1.1, 0.0)) as Vector3)
			if hpos.distance_to(pad_pos) <= VR_TAP_RADIUS:
				_vr_tap_cd[cid] = 1.25
				if interact_console_by_id(cid, player):
					XRManager.trigger_haptic(hand_name, 0.55, 0.09, 140.0)


func is_magcon_venting() -> bool:
	return _magcon_vent_timer > 0.0


func is_blackout_active() -> bool:
	return _blackout_timer > 0.0


func are_detention_cells_open() -> bool:
	return _detention_open


func get_metrics() -> Dictionary:
	return {
		"console_count": 3,
		"bacta_pod_count": 3,
		"detention_visuals": _detention_visuals.size(),
		"detention_colliders": _detention_colliders.size(),
		"magcon_vent_count": _magcon_vent_count,
		"blackout_count": _blackout_count,
		"surge_count": _surge_count,
		"detention_toggle_count": _detention_toggle_count,
		"bacta_use_count": _bacta_use_count,
		"detention_open": _detention_open,
		"blackout_active": is_blackout_active(),
		"magcon_venting": is_magcon_venting(),
	}
