class_name TempleTacticalSystem
extends Node3D
## v1.31.0 I2 — Interactive Tactical Temple Systems:
##   - 3 Wing Power / Blackout Security Consoles (Archives, Map Room, East Dojo):
##     22 s localized wing power outage (dims wing lights, enables stealth darkness,
##     auto-switches nearby AI Clone flashlights ON!).
##   - 1 Hangar Control Console: alternates Overhead Gantry Crane cargo drop (145 dmg smash)
##     and 5 s Containment Force-Field Vent decompression pull toward the Coruscant skyline!
##   - 3 Interactive Jedi Holocron Shrines: Jedi channel for +45 Force & +35 HP surge,
##     or 501st Clones blast/shatter them to deny Jedi power!

signal wing_blackout_changed(wing_id: String, active: bool)
signal hangar_event_triggered(mode: String)
signal holocron_channeled(shrine_id: String, jedi: Node3D)
signal holocron_destroyed(shrine_id: String, attacker: Node3D)

const CONSOLE_GLB_PATH := "res://assets/environment/props/temple_security_console.glb"
const HOLOCRON_SHRINE_GLB_PATH := "res://assets/environment/props/temple_holocron_shrine.glb"
const HOLOCRON_HERO_GLB_PATH := "res://assets/environment/props/jedi_holocron_hero.glb"
const BLACKOUT_DURATION := 22.0
const HANGAR_VENT_DURATION := 5.0
const HANGAR_CRANE_COOLDOWN := 14.0
const HOLOCRON_COOLDOWN := 18.0
const HOLOCRON_MAX_HP := 75.0
const HOLOCRON_FORCE_SURGE := 45.0
const HOLOCRON_HP_SURGE := 35.0

var level: Node = null
var _consoles: Array[Dictionary] = []
var _shrines: Array[Dictionary] = []
var _wing_blackouts: Dictionary = {} # wing_id -> {remaining, aabb, lights: [{light, base_energy}], dark_aabb_idx}
var _hangar_vent_timer: float = 0.0
var _hangar_crane_cd: float = 0.0
var _hangar_next_mode: String = "crane_drop"
var _hangar_crane_drop_count: int = 0
var _hangar_vent_count: int = 0
var _blackout_trigger_count: int = 0
var _holocron_channel_count: int = 0
var _holocron_destroy_count: int = 0
var _holo_time: float = 0.0
var _console_scene: PackedScene = null
var _shrine_scene: PackedScene = null
var _holocron_hero_scene: PackedScene = null
var _hero_holocron_count: int = 0


func setup(owner_level: Node) -> void:
	level = owner_level
	if ResourceLoader.exists(CONSOLE_GLB_PATH):
		_console_scene = load(CONSOLE_GLB_PATH) as PackedScene
	if ResourceLoader.exists(HOLOCRON_SHRINE_GLB_PATH):
		_shrine_scene = load(HOLOCRON_SHRINE_GLB_PATH) as PackedScene
	if ResourceLoader.exists(HOLOCRON_HERO_GLB_PATH):
		_holocron_hero_scene = load(HOLOCRON_HERO_GLB_PATH) as PackedScene
	_spawn_security_consoles()
	_spawn_holocron_shrines()


func _process(delta: float) -> void:
	_holo_time += delta
	_tick_wing_blackouts(delta)
	_tick_hangar_vent(delta)
	_tick_shrines(delta)
	if _hangar_crane_cd > 0.0:
		_hangar_crane_cd = maxf(0.0, _hangar_crane_cd - delta)


func _spawn_security_consoles() -> void:
	var specs := [
		{
			"id": "console_archives",
			"kind": "blackout",
			"wing": "archives",
			"pos": Vector3(24.6, 0.0, 4.4),
			"yaw": -PI * 0.5,
			"aabb": AABB(Vector3(18.0, -2.0, -20.0), Vector3(34.0, 14.0, 40.0)),
		},
		{
			"id": "console_map_room",
			"kind": "blackout",
			"wing": "map_room",
			"pos": Vector3(-24.8, 0.0, -4.4),
			"yaw": PI * 0.5,
			"aabb": AABB(Vector3(-52.0, -2.0, -22.0), Vector3(34.0, 14.0, 42.0)),
		},
		{
			"id": "console_east_dojo",
			"kind": "blackout",
			"wing": "east_training",
			"pos": Vector3(53.4, 0.0, 5.2),
			"yaw": -PI * 0.5,
			"aabb": AABB(Vector3(48.0, -2.0, -20.0), Vector3(32.0, 14.0, 40.0)),
		},
		{
			"id": "console_hangar",
			"kind": "hangar",
			"wing": "hangar",
			"pos": Vector3(84.2, 0.0, -6.0),
			"yaw": PI * 0.5,
			"aabb": AABB(Vector3(78.0, -2.0, -26.0), Vector3(48.0, 22.0, 52.0)),
		},
	]
	var headless := DisplayServer.get_name() == "headless"
	for sp in specs:
		var root := StaticBody3D.new()
		root.name = "SecurityConsole_%s" % str(sp["id"])
		root.position = sp["pos"] as Vector3
		root.rotation.y = float(sp["yaw"])
		root.collision_layer = 1
		root.collision_mask = 0
		root.add_to_group("temple_security_console")
		root.add_to_group("cover_surface")
		var cs := CollisionShape3D.new()
		var box := BoxShape3D.new()
		box.size = Vector3(1.10, 1.38, 0.85)
		cs.shape = box
		cs.position = Vector3(0.0, 0.69, 0.0)
		root.add_child(cs)
		if _console_scene != null:
			var inst := _console_scene.instantiate() as Node3D
			if inst != null:
				root.add_child(inst)
		var status_light: OmniLight3D = null
		if not headless:
			status_light = OmniLight3D.new()
			status_light.name = "ConsoleScreenGlow"
			status_light.position = Vector3(0.0, 1.24, 0.28)
			status_light.light_color = Color(0.24, 0.86, 1.0) if str(sp["kind"]) == "blackout" else Color(1.0, 0.66, 0.18)
			status_light.light_energy = 1.85
			status_light.omni_range = 4.2
			status_light.shadow_enabled = false
			root.add_child(status_light)
		var rec := {
			"id": str(sp["id"]),
			"kind": str(sp["kind"]),
			"wing": str(sp["wing"]),
			"aabb": sp["aabb"] as AABB,
			"node": root,
			"light": status_light,
			"cooldown": 0.0,
		}
		root.set_meta("tactical_system", self)
		root.set_meta("console_id", str(sp["id"]))
		add_child(root)
		_consoles.append(rec)


func _spawn_holocron_shrines() -> void:
	var specs := [
		{"id": "shrine_grand_hall", "pos": Vector3(11.4, 0.40, -14.2)},
		{"id": "shrine_archives",   "pos": Vector3(37.5, 0.00, 0.0)},
		{"id": "shrine_council",    "pos": Vector3(-6.2, 0.40, -32.0)},
	]
	var headless := DisplayServer.get_name() == "headless"
	for sp in specs:
		var root := StaticBody3D.new()
		root.name = "HolocronShrine_%s" % str(sp["id"])
		root.position = sp["pos"] as Vector3
		root.collision_layer = 1
		root.collision_mask = 0
		root.add_to_group("temple_holocron_shrine")
		var cs := CollisionShape3D.new()
		var cyl := CylinderShape3D.new()
		cyl.radius = 0.44
		cyl.height = 1.55
		cs.shape = cyl
		cs.position = Vector3(0.0, 0.775, 0.0)
		root.add_child(cs)

		# Film-reference Blender 5.3 Jedi Holocron Shrine (beveled dark veined marble plinth, bronze ribs, cyan runes & open-lattice brass/gold Holocron cube!)
		var holo_pivot: Node3D = null
		var holo_mat: StandardMaterial3D = null
		if _shrine_scene != null:
			var shrine_vis := _shrine_scene.instantiate() as Node3D
			if shrine_vis != null:
				shrine_vis.name = "HolocronShrineVisual"
				root.add_child(shrine_vis)
				holo_pivot = shrine_vis.find_child("HolocronCubePivot", true, false) as Node3D
				var core_mi := shrine_vis.find_child("HolocronKyberCube", true, false) as MeshInstance3D
				if core_mi != null and core_mi.mesh != null and core_mi.mesh.get_surface_count() > 0:
					var base_m := core_mi.get_active_material(0) as StandardMaterial3D
					if base_m != null:
						holo_mat = base_m.duplicate() as StandardMaterial3D
						core_mi.set_surface_override_material(0, holo_mat)
		if holo_pivot == null:
			holo_pivot = Node3D.new()
			holo_pivot.name = "HolocronCubePivot"
			holo_pivot.position = Vector3(0.0, 1.38, 0.0)
			root.add_child(holo_pivot)

		# v1.38.0: Mount Decronn's open floating-facet Hero Jedi Holocron onto HolocronCubePivot!
		if _holocron_hero_scene != null:
			for raw_ch: Variant in holo_pivot.get_children():
				if is_instance_valid(raw_ch) and raw_ch is Node3D:
					(raw_ch as Node3D).visible = false
			var hero_holo := _holocron_hero_scene.instantiate() as Node3D
			if hero_holo != null:
				hero_holo.name = "HeroJediHolocron"
				holo_pivot.add_child(hero_holo)
				_hero_holocron_count += 1

		var light: OmniLight3D = null
		if not headless:
			light = OmniLight3D.new()
			light.name = "HolocronLight"
			light.position = Vector3(0.0, 1.42, 0.0)
			light.light_color = Color(0.30, 0.86, 1.0)
			light.light_energy = 2.4
			light.omni_range = 6.2
			light.shadow_enabled = false
			root.add_child(light)

		var srec := {
			"id": str(sp["id"]),
			"node": root,
			"pivot": holo_pivot,
			"mat": holo_mat,
			"light": light,
			"hp": HOLOCRON_MAX_HP,
			"destroyed": false,
			"cooldown": 0.0,
		}
		root.set_meta("temple_holocron_shrine", self)
		root.set_meta("shrine_id", str(sp["id"]))
		add_child(root)
		_shrines.append(srec)


## Unified interact entrypoint called from CharacterBase.try_interact_nearest_blast_door().
func interact_console_by_id(console_id: String, actor: Node3D = null, force_hangar_mode: String = "") -> bool:
	for rec in _consoles:
		if str(rec["id"]) != console_id:
			continue
		var kind := str(rec["kind"])
		var cnode_raw: Variant = rec.get("node", null)
		var cnode: Node3D = cnode_raw as Node3D if is_instance_valid(cnode_raw) else null
		var cpos := cnode.global_position if cnode != null else Vector3.ZERO
		if kind == "blackout":
			var sl_raw: Variant = rec.get("light", null)
			var sl: OmniLight3D = sl_raw as OmniLight3D if is_instance_valid(sl_raw) else null
			return trigger_wing_blackout(str(rec["wing"]), rec["aabb"] as AABB, cpos, sl)
		if kind == "hangar":
			var mode := force_hangar_mode if not force_hangar_mode.is_empty() else _hangar_next_mode
			_hangar_next_mode = "vent_suction" if mode == "crane_drop" else "crane_drop"
			if mode == "vent_suction":
				return trigger_hangar_vent_suction(cpos)
			return trigger_hangar_crane_drop(actor)
	return false


func trigger_wing_blackout(wing_id: String, wing_aabb: AABB, console_pos: Vector3 = Vector3.ZERO, status_light: OmniLight3D = null) -> bool:
	if _wing_blackouts.has(wing_id) and float(_wing_blackouts[wing_id]["remaining"]) > 1.0:
		return false
	var dimmed: Array[Dictionary] = []
	if level != null and is_instance_valid(level):
		for raw_child: Variant in level.find_children("*", "Light3D", true, false):
			if not is_instance_valid(raw_child):
				continue
			var l := raw_child as Light3D
			if l == null or l is DirectionalLight3D or l == status_light:
				continue
			if String(l.name).contains("Flashlight") or String(l.name).contains("BladeLight") or String(l.name).contains("FaceRim"):
				continue
			if wing_aabb.has_point(l.global_position):
				dimmed.append({"light": l, "base_energy": l.light_energy})
				l.light_energy *= 0.08
		if "dark_stealth_zones" in level:
			var dz: Array = level.get("dark_stealth_zones")
			dz.append(wing_aabb)
	if status_light != null and is_instance_valid(status_light):
		status_light.light_color = Color(1.0, 0.20, 0.14)
		status_light.light_energy = 2.6
	_wing_blackouts[wing_id] = {
		"remaining": BLACKOUT_DURATION,
		"aabb": wing_aabb,
		"lights": dimmed,
		"status_light": status_light,
	}
	_blackout_trigger_count += 1
	# Auto-enable tactical flashlights on all AI Clone Troopers inside the blacked-out wing!
	if is_inside_tree():
		for raw_tn: Variant in get_tree().get_nodes_in_group("trooper"):
			if not is_instance_valid(raw_tn):
				continue
			var tr := raw_tn as Node3D
			if tr == null or bool(tr.get("is_dead")):
				continue
			if wing_aabb.has_point(tr.global_position) and tr.has_method("set_flashlight"):
				tr.call("set_flashlight", true, false)
	AudioManager.play_3d("force_slam_boom", console_pos if console_pos != Vector3.ZERO else wing_aabb.get_center(), -5.0, 0.06, 0.72)
	VfxManager.spawn_spark_burst(console_pos + Vector3.UP * 1.1, Color(0.42, 0.88, 1.0), 14, Vector3.UP, 60.0)
	wing_blackout_changed.emit(wing_id, true)
	return true


func _tick_wing_blackouts(delta: float) -> void:
	if _wing_blackouts.is_empty():
		return
	var done: Array[String] = []
	for wid in _wing_blackouts.keys():
		var rec: Dictionary = _wing_blackouts[wid]
		rec["remaining"] = float(rec["remaining"]) - delta
		if float(rec["remaining"]) <= 0.0:
			done.append(str(wid))
	for wid in done:
		var rec: Dictionary = _wing_blackouts[wid]
		for le in rec.get("lights", []):
			var l_raw: Variant = le.get("light", null)
			if is_instance_valid(l_raw) and l_raw is Light3D:
				(l_raw as Light3D).light_energy = float(le.get("base_energy", 1.5))
		var sl_raw: Variant = rec.get("status_light", null)
		if is_instance_valid(sl_raw) and sl_raw is OmniLight3D:
			var sl := sl_raw as OmniLight3D
			sl.light_color = Color(0.24, 0.86, 1.0)
			sl.light_energy = 1.85
		if level != null and is_instance_valid(level) and "dark_stealth_zones" in level:
			var dz: Array = level.get("dark_stealth_zones")
			dz.erase(rec["aabb"])
		_wing_blackouts.erase(wid)
		wing_blackout_changed.emit(wid, false)


func trigger_hangar_crane_drop(actor: Node3D = null) -> bool:
	if _hangar_crane_cd > 0.0 or not is_inside_tree():
		return false
	_hangar_crane_cd = HANGAR_CRANE_COOLDOWN
	_hangar_crane_drop_count += 1
	var drop_origin := Vector3(102.0, 8.8, 0.0)
	var parent: Node = level.get_node_or_null("PropsRoot") if is_instance_valid(level) else self
	if parent == null:
		parent = self
	var crate := PhysicsProp.new()
	crate.name = "HangarCraneDropCrate_%d" % _hangar_crane_drop_count
	crate.prop_id = "republic_crate_tall"
	crate.mass = 82.0
	crate.destructible = true
	crate.prop_max_hp = 120.0
	var cs := CollisionShape3D.new()
	var bsh := BoxShape3D.new()
	bsh.size = Vector3(1.5, 1.5, 1.5)
	cs.shape = bsh
	crate.add_child(cs)
	var glb_p := "res://assets/environment/props/republic_crate_tall.glb"
	if ResourceLoader.exists(glb_p):
		var ps := load(glb_p) as PackedScene
		if ps != null:
			var mi := ps.instantiate() as Node3D
			if mi != null:
				mi.position = Vector3(0.0, -0.75, 0.0)
				crate.add_child(mi)
	else:
		var fallback_mi := MeshInstance3D.new()
		var fm := BoxMesh.new()
		fm.size = Vector3(1.5, 1.5, 1.5)
		fallback_mi.mesh = fm
		crate.add_child(fallback_mi)
	parent.add_child(crate)
	crate.global_position = drop_origin
	crate.apply_force_push(Vector3(0.0, -14.5, 0.0), actor)
	AudioManager.play_3d("force_slam_boom", drop_origin, -3.5, 0.05, 0.85)
	VfxManager.spawn_spark_burst(drop_origin + Vector3.UP * 0.9, Color(1.0, 0.72, 0.24), 16, Vector3.DOWN, 52.0)
	hangar_event_triggered.emit("crane_drop")
	return true


func trigger_hangar_vent_suction(console_pos: Vector3 = Vector3(84.2, 0.0, -6.0)) -> bool:
	if _hangar_vent_timer > 0.0:
		return false
	_hangar_vent_timer = HANGAR_VENT_DURATION
	_hangar_vent_count += 1
	AudioManager.play_3d("force_push_release", Vector3(114.0, 4.0, 0.0), -1.0, 0.04, 0.68)
	VfxManager.spawn_force_ring(Vector3(122.0, 5.0, 0.0), Vector3.LEFT, 10.0)
	VfxManager.spawn_spark_burst(console_pos + Vector3.UP * 1.1, Color(1.0, 0.52, 0.16), 14, Vector3.UP, 60.0)
	hangar_event_triggered.emit("vent_suction")
	return true


func _tick_hangar_vent(delta: float) -> void:
	if _hangar_vent_timer <= 0.0 or not is_inside_tree():
		return
	_hangar_vent_timer = maxf(0.0, _hangar_vent_timer - delta)
	var hangar_box := AABB(Vector3(80.0, -1.0, -24.0), Vector3(44.0, 20.0, 48.0))
	# Pull PhysicsProps smoothly toward the open Hangar containment skyline (+X)!
	for raw_pn: Variant in get_tree().get_nodes_in_group("physics_prop"):
		if not is_instance_valid(raw_pn):
			continue
		var prop := raw_pn as PhysicsProp
		if prop == null or prop.is_force_grabbed:
			continue
		if hangar_box.has_point(prop.global_position) and prop.global_position.x < 121.5:
			prop.apply_central_force(Vector3(1.0, 0.14, 0.0).normalized() * prop.mass * 16.5)
	# Tug unanchored/airborne enemies & characters gently toward the skyline force-field
	for raw_cn: Variant in get_tree().get_nodes_in_group("character"):
		if not is_instance_valid(raw_cn):
			continue
		var c := raw_cn as CharacterBase
		if c == null or c.is_dead:
			continue
		if hangar_box.has_point(c.global_position) and c.global_position.x < 120.0:
			var pull_a := 9.5 if not c.is_on_floor() else 4.2
			c.velocity.x += pull_a * delta


func interact_shrine_by_id(shrine_id: String, actor: Node3D) -> bool:
	var actor_valid: Node3D = actor if is_instance_valid(actor) else null
	for rec in _shrines:
		if str(rec["id"]) != shrine_id:
			continue
		if bool(rec["destroyed"]):
			return false
		var team := str(actor_valid.get("team")) if actor_valid != null else ""
		var snode_raw: Variant = rec.get("node", null)
		var snode: Node3D = snode_raw as Node3D if is_instance_valid(snode_raw) else null
		var spos := snode.global_position + Vector3.UP * 1.38 if snode != null else Vector3.ZERO
		if team == "jedi":
			if float(rec["cooldown"]) > 0.0:
				return false
			rec["cooldown"] = HOLOCRON_COOLDOWN
			_holocron_channel_count += 1
			var fsys: Variant = actor_valid.get("force") if actor_valid != null else null
			if fsys != null and is_instance_valid(fsys) and fsys.has_method("restore_energy"):
				fsys.call("restore_energy", HOLOCRON_FORCE_SURGE)
			if actor_valid != null and actor_valid is CharacterBase:
				var jc := actor_valid as CharacterBase
				jc.health = minf(jc.max_health, jc.health + HOLOCRON_HP_SURGE)
				jc.health_changed.emit(jc.health, jc.max_health)
			VfxManager.spawn_force_ring(spos, Vector3.UP, 3.2)
			VfxManager.spawn_impact_flash(spos, Color(0.32, 0.90, 1.0), 6.5, 9.0, 0.32)
			AudioManager.play_3d("force_pull", spos, -2.0, 0.04, 1.25)
			holocron_channeled.emit(shrine_id, actor_valid)
			return true
		else:
			# Clone smashing/sabotaging Holocron Shrine!
			return apply_shrine_damage(shrine_id, HOLOCRON_MAX_HP, spos, actor_valid)
	return false


func apply_shrine_damage(shrine_id: String, amount: float, hit_pos: Vector3 = Vector3.ZERO, attacker: Node3D = null) -> bool:
	var attacker_valid: Node3D = attacker if is_instance_valid(attacker) else null
	for rec in _shrines:
		if str(rec["id"]) != shrine_id or bool(rec["destroyed"]):
			continue
		rec["hp"] = float(rec["hp"]) - amount
		var snode_raw: Variant = rec.get("node", null)
		var snode: Node3D = snode_raw as Node3D if is_instance_valid(snode_raw) else null
		var spos := hit_pos if hit_pos != Vector3.ZERO else (snode.global_position + Vector3.UP * 1.38 if snode != null else Vector3.ZERO)
		VfxManager.spawn_spark_burst(spos, Color(0.35, 0.90, 1.0), 10, Vector3.UP, 65.0)
		if float(rec["hp"]) <= 0.0:
			rec["destroyed"] = true
			_holocron_destroy_count += 1
			var piv_raw: Variant = rec.get("pivot", null)
			if is_instance_valid(piv_raw) and piv_raw is Node3D:
				(piv_raw as Node3D).visible = false
			var l_raw: Variant = rec.get("light", null)
			if is_instance_valid(l_raw) and l_raw is OmniLight3D:
				(l_raw as OmniLight3D).visible = false
			VfxManager.spawn_spark_burst(spos, Color(1.0, 0.84, 0.34), 22, Vector3.UP, 88.0)
			VfxManager.spawn_impact_flash(spos, Color(0.45, 0.90, 1.0), 7.2, 10.0, 0.28)
			AudioManager.play_3d("blaster_deflect_perfect", spos, -1.5, 0.06, 0.78)
			holocron_destroyed.emit(shrine_id, attacker_valid)
			return true
	return false


func _tick_shrines(delta: float) -> void:
	for rec in _shrines:
		if bool(rec["destroyed"]):
			continue
		var cd := maxf(0.0, float(rec["cooldown"]) - delta)
		rec["cooldown"] = cd
		var piv_raw: Variant = rec.get("pivot", null)
		if is_instance_valid(piv_raw) and piv_raw is Node3D:
			var piv := piv_raw as Node3D
			piv.rotation.y += delta * (1.25 if cd <= 0.0 else 0.25)
			piv.rotation.x = sin(_holo_time * 1.4) * 0.22
			piv.position.y = 1.38 + sin(_holo_time * 2.2) * 0.06
		var l_raw: Variant = rec.get("light", null)
		if is_instance_valid(l_raw) and l_raw is OmniLight3D:
			var l := l_raw as OmniLight3D
			l.light_energy = (2.4 + 0.35 * sin(_holo_time * 3.0)) if cd <= 0.0 else 0.45
		var mat := rec.get("mat", null) as StandardMaterial3D
		if mat != null:
			mat.emission_energy_multiplier = 4.2 if cd <= 0.0 else 0.8


func is_wing_blacked_out(wing_id: String) -> bool:
	return _wing_blackouts.has(wing_id) and float(_wing_blackouts[wing_id]["remaining"]) > 0.0


func is_hangar_vent_active() -> bool:
	return _hangar_vent_timer > 0.0


func get_metrics() -> Dictionary:
	return {
		"security_consoles": _consoles.size(),
		"holocron_shrines": _shrines.size(),
		"active_blackouts": _wing_blackouts.size(),
		"blackout_triggers": _blackout_trigger_count,
		"hangar_crane_drops": _hangar_crane_drop_count,
		"hangar_vent_triggers": _hangar_vent_count,
		"hangar_vent_active": is_hangar_vent_active(),
		"holocron_channels": _holocron_channel_count,
		"holocron_destroyed": _holocron_destroy_count,
		"hero_holocrons_mounted": _hero_holocron_count,
	}
