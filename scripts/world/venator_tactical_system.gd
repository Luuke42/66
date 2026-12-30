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
signal crane_sling_dropped(sling_id: String, origin: Vector3, attacker: Node)
signal crane_sling_crashed(sling_id: String, impact_pos: Vector3, hit_count: int)

const CONSOLE_GLB_PATH := "res://assets/environment/props/temple_security_console.glb"
const CRANE_CARGO_GLB_PATH := "res://assets/environment/props/republic_crate_tall.glb"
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
const BLACKOUT_AI_FLASHLIGHT_CAP := 6


## v2.0.0: Interactive Force-Pullable, Force-Pushable, Saber-Sliceable & Blaster-Shootable
## Overhead Venator Hangar Crane Cargo Sling.
## Dropping snaps the glowing amber magnetic clamp and plunges a real heavy PhysicsProp cargo
## container straight onto 501st Clone Trooper squads below with seismic AoE crush!
class VenatorCraneCargoSling extends Node3D:
	enum State { HANGING, FALLING, CRASHED }

	const CRASH_RADIUS := 5.8
	const CRASH_DAMAGE := 165.0
	const CARGO_MASS := 115.0
	const CARGO_SCALE := Vector3(1.45, 1.25, 1.45)
	const CARGO_COLLIDER_SIZE := Vector3(1.75, 1.65, 1.75)

	var sling_id: String = "venator_crane_sling"
	var floor_y: float = 0.0
	var ceiling_y: float = 17.6
	var follow_trolley: Node3D = null
	var owner_system: Node = null
	var owner_level: Node = null
	var cargo_packed: PackedScene = null
	var state: State = State.HANGING

	var _attacker: Node = null
	var _dropped_prop: PhysicsProp = null
	var _drop_origin: Vector3 = Vector3.ZERO
	var _fall_elapsed: float = 0.0
	var _sway_time: float = 0.0
	var _sway_seed: float = 0.0
	var _hanging_visual: Node3D = null
	var _upper_cables: Node3D = null
	var _latch_body: StaticBody3D = null
	var _latch_col: CollisionShape3D = null
	var _latch_light: OmniLight3D = null
	var _latch_glow_mat: StandardMaterial3D = null


	func _ready() -> void:
		add_to_group("temple_chandelier")
		add_to_group("force_pull_hazard")
		add_to_group("venator_crane_sling")
		_sway_seed = fmod(absf(float(get_instance_id()) * 0.419), TAU)
		_build_sling_rig()


	static func _build_beveled_clamp_mesh(sx: float, sy: float, sz: float, bev: float) -> ArrayMesh:
		var st := SurfaceTool.new()
		st.begin(Mesh.PRIMITIVE_TRIANGLES)
		var hx := sx * 0.5
		var hy := sy * 0.5
		var hz := sz * 0.5
		var b := minf(bev, minf(hx * 0.35, minf(hy * 0.35, hz * 0.35)))
		var add_q := func(p0: Vector3, p1: Vector3, p2: Vector3, p3: Vector3) -> void:
			st.add_vertex(p0); st.add_vertex(p3); st.add_vertex(p2)
			st.add_vertex(p0); st.add_vertex(p2); st.add_vertex(p1)
		# Octagonal-chamfered industrial yoke/clamp housing (24 beveled faces, zero bare boxes)
		var top_in := [
			Vector3(-hx + b, hy, -hz + b), Vector3(hx - b, hy, -hz + b),
			Vector3(hx - b, hy, hz - b), Vector3(-hx + b, hy, hz - b),
		]
		var top_out := [
			Vector3(-hx, hy - b, -hz), Vector3(hx, hy - b, -hz),
			Vector3(hx, hy - b, hz), Vector3(-hx, hy - b, hz),
		]
		var bot_out := [
			Vector3(-hx, -hy + b, -hz), Vector3(hx, -hy + b, -hz),
			Vector3(hx, -hy + b, hz), Vector3(-hx, -hy + b, hz),
		]
		var bot_in := [
			Vector3(-hx + b, -hy, -hz + b), Vector3(hx - b, -hy, -hz + b),
			Vector3(hx - b, -hy, hz - b), Vector3(-hx + b, -hy, hz - b),
		]
		add_q.call(top_in[3], top_in[2], top_in[1], top_in[0])
		add_q.call(bot_in[0], bot_in[1], bot_in[2], bot_in[3])
		for k in 4:
			var kn := (k + 1) % 4
			add_q.call(top_out[kn], top_out[k], top_in[k], top_in[kn])
			add_q.call(bot_out[kn], bot_out[k], top_out[k], top_out[kn])
			add_q.call(bot_in[kn], bot_in[k], bot_out[k], bot_out[kn])
		st.generate_normals()
		return st.commit()


	func _build_sling_rig() -> void:
		var headless := DisplayServer.get_name() == "headless"
		# 1. Shootable magnetic release latch collider (layer 1 so BlasterBolt raycasts hit it cleanly!)
		_latch_body = StaticBody3D.new()
		_latch_body.name = "CraneReleaseLatch"
		_latch_body.collision_layer = 1
		_latch_body.collision_mask = 0
		_latch_body.position = Vector3(0.0, 1.38, 0.0)
		_latch_body.add_to_group("venator_crane_latch")
		# Hook into BlasterBolt's direct collider hit callback (not in group "temple_holocron_shrine" so no shrine interact)
		_latch_body.set_meta("temple_holocron_shrine", self)
		_latch_body.set_meta("shrine_id", sling_id)
		_latch_col = CollisionShape3D.new()
		var lbox := BoxShape3D.new()
		lbox.size = Vector3(1.15, 0.80, 1.15)
		_latch_col.shape = lbox
		_latch_body.add_child(_latch_col)
		add_child(_latch_body)

		_hanging_visual = Node3D.new()
		_hanging_visual.name = "HangingCargoRig"
		add_child(_hanging_visual)

		if headless:
			return

		var steel_mat := StandardMaterial3D.new()
		steel_mat.albedo_color = Color(0.20, 0.23, 0.27)
		steel_mat.metallic = 0.84
		steel_mat.roughness = 0.34

		var yellow_mat := StandardMaterial3D.new()
		yellow_mat.albedo_color = Color(0.76, 0.54, 0.12)
		yellow_mat.metallic = 0.38
		yellow_mat.roughness = 0.42

		_latch_glow_mat = StandardMaterial3D.new()
		_latch_glow_mat.albedo_color = Color(1.0, 0.62, 0.16)
		_latch_glow_mat.emission_enabled = true
		_latch_glow_mat.emission = Color(1.0, 0.56, 0.12)
		_latch_glow_mat.emission_energy_multiplier = 3.6

		# 2. Upper ceiling hoist cables spanning from release clamp up to overhead girder/ceiling
		_upper_cables = Node3D.new()
		_upper_cables.name = "UpperHoistCables"
		add_child(_upper_cables)
		var cable_h := maxf(2.0, ceiling_y - global_position.y - 1.55)
		var cab_mesh := CylinderMesh.new()
		cab_mesh.top_radius = 0.048
		cab_mesh.bottom_radius = 0.048
		cab_mesh.height = cable_h
		cab_mesh.radial_segments = 24
		for sx in [-0.72, 0.72]:
			var cmi := MeshInstance3D.new()
			cmi.mesh = cab_mesh
			cmi.material_override = steel_mat
			cmi.position = Vector3(sx, 1.55 + cable_h * 0.5, 0.0)
			cmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			_upper_cables.add_child(cmi)

		# Overhead fixed hoist beam when not mounted to the moving trolley
		if follow_trolley == null:
			var beam_mi := MeshInstance3D.new()
			beam_mi.name = "FixedHoistBridge"
			beam_mi.mesh = _build_beveled_clamp_mesh(16.8, 0.56, 0.96, 0.08)
			beam_mi.material_override = yellow_mat
			beam_mi.position = Vector3(0.0, ceiling_y - global_position.y, 0.0)
			beam_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			_upper_cables.add_child(beam_mi)

		# 3. Sculpted beveled spreader yoke & glowing amber magnetic release clamp
		var yoke_mi := MeshInstance3D.new()
		yoke_mi.name = "SpreaderYoke"
		yoke_mi.mesh = _build_beveled_clamp_mesh(1.88, 0.28, 0.72, 0.05)
		yoke_mi.material_override = yellow_mat
		yoke_mi.position = Vector3(0.0, 1.46, 0.0)
		_hanging_visual.add_child(yoke_mi)

		var clamp_housing := MeshInstance3D.new()
		clamp_housing.name = "ClampHousing"
		clamp_housing.mesh = _build_beveled_clamp_mesh(0.76, 0.44, 0.76, 0.06)
		clamp_housing.material_override = steel_mat
		clamp_housing.position = Vector3(0.0, 1.38, 0.0)
		_hanging_visual.add_child(clamp_housing)

		var latch_core := MeshInstance3D.new()
		latch_core.name = "GlowReleaseLatchCore"
		var lcyl := CylinderMesh.new()
		lcyl.top_radius = 0.24
		lcyl.bottom_radius = 0.28
		lcyl.height = 0.34
		lcyl.radial_segments = 24
		latch_core.mesh = lcyl
		latch_core.material_override = _latch_glow_mat
		latch_core.position = Vector3(0.0, 1.26, 0.0)
		latch_core.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_hanging_visual.add_child(latch_core)

		# 4 diagonal steel sling straps descending from spreader yoke to the suspended Republic container
		var strap_mesh := CylinderMesh.new()
		strap_mesh.top_radius = 0.032
		strap_mesh.bottom_radius = 0.032
		strap_mesh.height = 1.45
		strap_mesh.radial_segments = 24
		for sx: float in [-0.72, 0.72]:
			for sz: float in [-0.56, 0.56]:
				var smi := MeshInstance3D.new()
				smi.mesh = strap_mesh
				smi.material_override = steel_mat
				smi.position = Vector3(sx * 0.85, 0.74, sz * 0.72)
				smi.rotation = Vector3(sz * 0.24, 0.0, -sx * 0.14)
				smi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
				_hanging_visual.add_child(smi)

		# Shadowless glowing amber clamp beacon light (visible from across the Hangar!)
		_latch_light = OmniLight3D.new()
		_latch_light.name = "ClampReleaseBeacon"
		_latch_light.position = Vector3(0.0, 1.22, 0.0)
		_latch_light.light_color = Color(1.0, 0.58, 0.14)
		_latch_light.light_energy = 1.85
		_latch_light.omni_range = 3.2
		_latch_light.shadow_enabled = false
		_hanging_visual.add_child(_latch_light)

		# 4. Suspended sculpted Republic Heavy Cargo Container
		if cargo_packed != null:
			var cinst := cargo_packed.instantiate() as Node3D
			if cinst != null:
				cinst.name = "SuspendedCargoVisual"
				cinst.scale = CARGO_SCALE
				cinst.position = Vector3(0.0, -1.05, 0.0)
				_hanging_visual.add_child(cinst)


	func is_hanging() -> bool:
		return state == State.HANGING


	func is_crashed() -> bool:
		return state == State.CRASHED


	func get_state_name() -> String:
		match state:
			State.HANGING: return "hanging"
			State.FALLING: return "falling"
			_: return "crashed"


	func get_dropped_cargo_prop() -> PhysicsProp:
		if _dropped_prop != null and is_instance_valid(_dropped_prop):
			return _dropped_prop
		return null


	func apply_blaster_hit(_damage: float, _hit_pos: Vector3 = Vector3.ZERO, attacker: Node = null) -> bool:
		return trigger_drop(attacker)


	func apply_shrine_damage(_shrine_id: String, _damage: float, _hit_pos: Vector3 = Vector3.ZERO, attacker: Node = null) -> bool:
		return trigger_drop(attacker)


	func trigger_drop(attacker: Node = null) -> bool:
		if state != State.HANGING:
			return false
		state = State.FALLING
		_attacker = attacker if is_instance_valid(attacker) else null
		_drop_origin = global_position
		_fall_elapsed = 0.0

		if _latch_col != null and is_instance_valid(_latch_col):
			_latch_col.set_deferred("disabled", true)
		if _hanging_visual != null and is_instance_valid(_hanging_visual):
			_hanging_visual.visible = false
		if follow_trolley != null and _upper_cables != null and is_instance_valid(_upper_cables):
			_upper_cables.visible = false

		var snap_pos := global_position + Vector3(0.0, 1.32, 0.0)
		var drop_pos := global_position + Vector3(0.0, -0.20, 0.0)
		if DisplayServer.get_name() != "headless":
			VfxManager.spawn_spark_burst(snap_pos, Color(1.0, 0.68, 0.22), 26, Vector3.DOWN, 66.0)
			VfxManager.spawn_impact_flash(snap_pos, Color(1.0, 0.64, 0.18), 6.2, 6.8, 0.20)
			AudioManager.play_3d("prop_shatter", snap_pos, -1.0, 0.06, 0.84)

		# Spawn a real heavy PhysicsProp cargo container that plunges onto clones below and stays live cover!
		var parent_node: Node = null
		if is_instance_valid(owner_level):
			var pr_raw: Variant = owner_level.get("_props_root")
			if is_instance_valid(pr_raw) and pr_raw is Node:
				parent_node = pr_raw as Node
		if not is_instance_valid(parent_node):
			parent_node = get_parent() if is_instance_valid(get_parent()) else self

		var prop := PhysicsProp.new()
		prop.name = "DroppedCraneCargo_%s" % sling_id
		prop.prop_id = "venator_crane_cargo"
		prop.mass = CARGO_MASS
		prop.destructible = false # Re-enabled after floor contact in _detonate_seismic_crunch() so crate survives as live cover!
		prop.prop_max_hp = 160.0
		prop.prop_hp = 160.0
		prop.cover_height = CARGO_COLLIDER_SIZE.y
		prop.is_force_throwable = true
		prop.add_to_group("physics_prop")
		prop.add_to_group("physics_props")
		prop.add_to_group("cover_surface")
		prop.add_to_group("venator_crane_cargo")

		var cs := CollisionShape3D.new()
		cs.name = "CollisionShape3D"
		var bsh := BoxShape3D.new()
		bsh.size = CARGO_COLLIDER_SIZE
		cs.shape = bsh
		prop.add_child(cs)

		var va := Node3D.new()
		va.name = "VisualAnchor"
		prop.add_child(va)
		if cargo_packed != null:
			var inst := cargo_packed.instantiate() as Node3D
			if inst != null:
				inst.scale = CARGO_SCALE
				inst.position = Vector3(0.0, -CARGO_COLLIDER_SIZE.y * 0.5, 0.0)
				va.add_child(inst)
		elif DisplayServer.get_name() != "headless":
			var fb := MeshInstance3D.new()
			fb.mesh = _build_beveled_clamp_mesh(CARGO_COLLIDER_SIZE.x, CARGO_COLLIDER_SIZE.y, CARGO_COLLIDER_SIZE.z, 0.08)
			va.add_child(fb)

		parent_node.add_child(prop)
		prop.global_position = drop_pos
		prop.thrower = _attacker
		prop.sleeping = false
		prop.linear_velocity = Vector3(0.0, -13.8, 0.0)
		_dropped_prop = prop

		if owner_system != null and is_instance_valid(owner_system) and owner_system.has_method("_on_crane_sling_dropped"):
			owner_system.call("_on_crane_sling_dropped", sling_id, snap_pos, attacker)
		return true


	func _process(_delta: float) -> void:
		if follow_trolley != null and is_instance_valid(follow_trolley):
			global_position.z = follow_trolley.global_position.z


	func _physics_process(delta: float) -> void:
		if follow_trolley != null and is_instance_valid(follow_trolley):
			global_position.z = follow_trolley.global_position.z
		if state == State.HANGING:
			_sway_time += delta
			if _hanging_visual != null and is_instance_valid(_hanging_visual):
				_hanging_visual.rotation.z = sin(_sway_time * 0.92 + _sway_seed) * 0.018
				_hanging_visual.rotation.x = cos(_sway_time * 0.68 + _sway_seed) * 0.012
			if _latch_light != null and is_instance_valid(_latch_light):
				var pulse := 0.5 + 0.5 * sin(_sway_time * TAU * 2.4 + _sway_seed)
				_latch_light.light_energy = lerpf(1.25, 2.35, pulse)
				if _latch_glow_mat != null:
					_latch_glow_mat.emission_energy_multiplier = lerpf(2.8, 4.4, pulse)
			return

		if state == State.FALLING:
			_fall_elapsed += delta
			var landed := false
			var impact_pos := Vector3(_drop_origin.x, floor_y + 0.25, _drop_origin.z)
			if _dropped_prop != null and is_instance_valid(_dropped_prop) and _dropped_prop.is_inside_tree():
				if _dropped_prop.linear_velocity.y > -11.0 and _dropped_prop.global_position.y > floor_y + 2.8 and _fall_elapsed < 0.35:
					_dropped_prop.linear_velocity.y = minf(_dropped_prop.linear_velocity.y - 18.0 * delta, -12.0)
				impact_pos = Vector3(
					_dropped_prop.global_position.x,
					maxf(floor_y + 0.25, _dropped_prop.global_position.y - CARGO_COLLIDER_SIZE.y * 0.45),
					_dropped_prop.global_position.z
				)
				var hit_floor := _dropped_prop.global_position.y <= floor_y + CARGO_COLLIDER_SIZE.y * 0.5 + 0.35
				var hit_contact := _fall_elapsed >= 0.14 and _dropped_prop.get_contact_count() > 0
				var hit_arrest := _fall_elapsed >= 0.16 and _dropped_prop.global_position.y <= floor_y + 3.4 and _dropped_prop.linear_velocity.y > -3.5
				if hit_floor or hit_contact or hit_arrest:
					landed = true
			elif _fall_elapsed >= 0.55:
				landed = true
			if landed or _fall_elapsed >= 1.50:
				_detonate_seismic_crunch(impact_pos)


	func _detonate_seismic_crunch(impact_pos: Vector3) -> void:
		if state == State.CRASHED:
			return
		state = State.CRASHED
		if _dropped_prop != null and is_instance_valid(_dropped_prop):
			_dropped_prop.destructible = true
			_dropped_prop.prop_hp = _dropped_prop.prop_max_hp
		if DisplayServer.get_name() != "headless":
			AudioManager.play_3d("force_slam_boom", impact_pos, -0.5, 0.05, 0.76)
			if AudioManager.has_method("report_noise"):
				AudioManager.report_noise(impact_pos, 56.0, "neutral")
			if VfxManager.has_method("spawn_surface_shockwave"):
				VfxManager.call("spawn_surface_shockwave", impact_pos + Vector3.UP * 0.12, Vector3.UP, CRASH_RADIUS * 1.05, Color(1.0, 0.68, 0.26))
			else:
				VfxManager.spawn_force_ring(impact_pos, Vector3.UP, CRASH_RADIUS * 1.05)
			VfxManager.spawn_impact_flash(impact_pos + Vector3.UP * 0.45, Color(1.0, 0.66, 0.24), 9.2, 8.8, 0.30)
			VfxManager.spawn_spark_burst(impact_pos + Vector3.UP * 0.35, Color(1.0, 0.74, 0.30), 34, Vector3.UP, 82.0)
			if owner_level != null and is_instance_valid(owner_level):
				var pnode_raw: Variant = owner_level.get("_player_node")
				var pnode: Node3D = pnode_raw as Node3D if is_instance_valid(pnode_raw) else null
				if pnode != null and pnode.global_position.distance_to(impact_pos) <= 24.0:
					var crig: Variant = pnode.get("camera_rig")
					if is_instance_valid(crig) and crig is Node and (crig as Node).has_method("add_shake"):
						(crig as Node).call("add_shake", 0.38)
		if is_inside_tree():
			RobeClothModifier.broadcast_force_gust(get_tree(), impact_pos, Vector3.UP, 22.0, CRASH_RADIUS + 4.5)

		var hits := 0
		if is_inside_tree():
			var r2 := CRASH_RADIUS * CRASH_RADIUS
			var attacker_valid: Node = _attacker if is_instance_valid(_attacker) else null
			var attacker_char: CharacterBase = attacker_valid as CharacterBase if attacker_valid != null else null
			for raw_n: Variant in get_tree().get_nodes_in_group("character"):
				if not is_instance_valid(raw_n):
					continue
				var c := raw_n as CharacterBase
				if c == null or c.is_dead:
					continue
				if attacker_char != null and c == attacker_char:
					continue
				var diff := c.global_position - impact_pos
				var flat_d2 := diff.x * diff.x + diff.z * diff.z
				if flat_d2 > r2 or absf(diff.y) > 3.2:
					continue
				var d := sqrt(flat_d2)
				var falloff := clampf(1.0 - (d / CRASH_RADIUS) * 0.55, 0.45, 1.0)
				var away := Vector3(diff.x, 0.0, diff.z).normalized() if d > 0.05 else Vector3.FORWARD
				var launch := away * (11.5 * falloff) + Vector3.UP * (5.8 * falloff)
				c.set_pending_damage_kind("force")
				c.set_pending_hit_context("heavy", away)
				c.apply_damage(CRASH_DAMAGE * falloff, attacker_valid, c.get_chest_position(), launch)
				if is_instance_valid(c) and not c.is_dead and c.has_method("launch_as_thrown"):
					c.launch_as_thrown(launch, attacker_valid)
				hits += 1
			# Seismic crunch chains into nearby volatile explosive power cells!
			for raw_pn: Variant in get_tree().get_nodes_in_group("physics_prop"):
				if not is_instance_valid(raw_pn):
					continue
				var pp := raw_pn as PhysicsProp
				if pp == null or pp == _dropped_prop or not pp.is_explosive or pp.is_exploded:
					continue
				if pp.global_position.distance_squared_to(impact_pos) <= r2:
					pp.thrower = attacker_valid
					pp.call_deferred("detonate_power_cell", pp.global_position, attacker_valid)

		if owner_system != null and is_instance_valid(owner_system) and owner_system.has_method("_on_crane_sling_crashed"):
			owner_system.call("_on_crane_sling_crashed", sling_id, impact_pos, hits)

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
var _blackout_zones_active: Array[AABB] = []
var _blackout_flashlight_tick: float = 0.0
var _blackout_flashlights_activated: int = 0
var _reactor_next_mode: String = "blackout"
var _surge_cd: float = 0.0
var _surge_count: int = 0
var _surge_ring: MeshInstance3D = null
var _surge_ring_t: float = -1.0

var _detention_open: bool = false
var _detention_cd: float = 0.0
var _detention_toggle_count: int = 0
var _detention_visuals: Array = []
var _detention_colliders: Array = []

var _crane_cargo_scene: PackedScene = null
var _crane_slings: Array = []
var _crane_slings_dropped: int = 0

var _bacta_use_count: int = 0
var _vr_tap_cd: Dictionary = {} # id -> float
var _time: float = 0.0


func setup(owner_level: Node) -> void:
	level = owner_level
	if ResourceLoader.exists(CONSOLE_GLB_PATH):
		_console_scene = load(CONSOLE_GLB_PATH) as PackedScene
	if ResourceLoader.exists(CRANE_CARGO_GLB_PATH):
		_crane_cargo_scene = load(CRANE_CARGO_GLB_PATH) as PackedScene
	_bind_detention_barriers()
	_spawn_ship_consoles()
	_bind_medbay_bacta_pods()
	_spawn_crane_cargo_slings()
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
	if not is_instance_valid(level):
		return
	var env_raw: Variant = level.get("_environment_root")
	var env_root: Node3D = env_raw as Node3D if is_instance_valid(env_raw) else null
	if env_root == null:
		return
	for raw_node: Variant in env_root.find_children("*", "Node3D", true, false):
		if not is_instance_valid(raw_node) or not (raw_node is Node3D):
			continue
		var node := raw_node as Node3D
		var nm := String(node.name).to_lower()
		if nm.begins_with("detention_laser_bars") or nm.begins_with("detention_laser_field"):
			_detention_visuals.append(node)
			if nm.begins_with("detention_laser_field") and node is MeshInstance3D and DisplayServer.get_name() != "headless":
				_apply_detention_energy_curtain_shader(node as MeshInstance3D)
			for raw_cs: Variant in node.find_children("*", "CollisionShape3D", true, false):
				if is_instance_valid(raw_cs) and raw_cs is CollisionShape3D:
					_detention_colliders.append(raw_cs)
		elif nm.begins_with("detention_laser"):
			for raw_cs: Variant in node.find_children("*", "CollisionShape3D", true, false):
				if is_instance_valid(raw_cs) and raw_cs is CollisionShape3D:
					_detention_colliders.append(raw_cs)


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
	if is_instance_valid(_vent_particles):
		_vent_particles.emitting = true
	if DisplayServer.get_name() != "headless":
		AudioManager.play_3d("force_push_charge", Vector3(0.0, 6.0, 22.0), -5.0, 0.04, 0.72)
		AudioManager.play_3d("force_push_release", Vector3(0.0, 4.0, 16.0), -4.5, 0.05, 0.54)
		VfxManager.spawn_spark_burst(Vector3(17.5, 1.3, 17.5), Color(0.28, 0.88, 1.0), 14, Vector3.UP, 60.0)
		if is_instance_valid(actor) and actor.get("is_player_controlled"):
			AudioManager.play_2d("flashlight_click", -7.0, 0.86)
	magcon_vent_changed.emit(true)
	return true


func _spawn_crane_cargo_slings() -> void:
	for raw_s: Variant in _crane_slings:
		if is_instance_valid(raw_s):
			(raw_s as Node).queue_free()
	_crane_slings.clear()
	_crane_slings_dropped = 0

	var trolley: Node3D = null
	if is_instance_valid(level) and level.has_method("get_overhead_crane_trolley"):
		var tr_raw: Variant = level.call("get_overhead_crane_trolley")
		trolley = tr_raw as Node3D if is_instance_valid(tr_raw) else null

	var sling_specs := [
		{"id": "venator_crane_sling_north",  "pos": Vector3(0.0, 9.2, -10.5), "follow": null},
		{"id": "venator_crane_sling_center", "pos": Vector3(0.0, 9.2,   1.0), "follow": trolley},
		{"id": "venator_crane_sling_aft",    "pos": Vector3(0.0, 9.2,  11.2), "follow": null},
	]
	for sp in sling_specs:
		var sling := VenatorCraneCargoSling.new()
		sling.name = "VenatorCraneSling_%s" % str(sp["id"])
		sling.sling_id = str(sp["id"])
		sling.floor_y = 0.0
		sling.ceiling_y = 17.6
		var fol_raw: Variant = sp["follow"]
		sling.follow_trolley = fol_raw as Node3D if is_instance_valid(fol_raw) else null
		sling.owner_system = self
		sling.owner_level = level
		sling.cargo_packed = _crane_cargo_scene
		sling.position = sp["pos"] as Vector3
		add_child(sling)
		sling.global_position = sp["pos"] as Vector3
		_crane_slings.append(sling)


func _on_crane_sling_dropped(sling_id: String, origin: Vector3, attacker: Node) -> void:
	_crane_slings_dropped += 1
	crane_sling_dropped.emit(sling_id, origin, attacker)


func _on_crane_sling_crashed(sling_id: String, impact_pos: Vector3, hit_count: int) -> void:
	crane_sling_crashed.emit(sling_id, impact_pos, hit_count)


func get_crane_slings() -> Array[Node3D]:
	var alive: Array[Node3D] = []
	for raw_s: Variant in _crane_slings:
		if is_instance_valid(raw_s) and raw_s is Node3D:
			alive.append(raw_s as Node3D)
	return alive


func _enable_trooper_flashlights_in_zones(zones: Array[AABB], play_player_sfx: bool = true) -> int:
	var seen := {}
	var candidates: Array = []
	if is_instance_valid(level):
		var troopers: Variant = level.get("_trooper_nodes")
		if troopers is Array:
			for raw_tn: Variant in (troopers as Array):
				if not is_instance_valid(raw_tn):
					continue
				var tr := raw_tn as Node3D
				if tr != null and not seen.has(tr.get_instance_id()):
					seen[tr.get_instance_id()] = true
					candidates.append(tr)
	if is_inside_tree():
		for raw_tn: Variant in get_tree().get_nodes_in_group("trooper"):
			if not is_instance_valid(raw_tn):
				continue
			var tr := raw_tn as Node3D
			if tr != null and not seen.has(tr.get_instance_id()):
				seen[tr.get_instance_id()] = true
				candidates.append(tr)

	var activated := 0
	for raw_cand: Variant in candidates:
		if not is_instance_valid(raw_cand):
			continue
		var tr := raw_cand as Node3D
		if tr == null or tr.get("is_dead") == true:
			continue
		var in_b := false
		for bz in zones:
			if bz.has_point(tr.global_position):
				in_b = true
				break
		if not in_b:
			continue
		var is_player: bool = (tr.get("is_player_controlled") == true)
		var was_on: bool = (tr.get("flashlight_on") == true)
		if tr.has_method("set_flashlight"):
			tr.call("set_flashlight", true, play_player_sfx and is_player)
		elif tr.has_method("ai_set_flashlight"):
			tr.call("ai_set_flashlight", true)
		if (tr.get("flashlight_on") == true) and not was_on:
			activated += 1
	return activated


func trigger_reactor_blackout(_actor: Node3D = null) -> bool:
	if _blackout_timer > 0.0 or _blackout_cd > 0.0:
		return false
	_blackout_timer = BLACKOUT_DURATION
	_blackout_cd = BLACKOUT_COOLDOWN
	_blackout_count += 1
	_blackout_flashlight_tick = 0.0
	_blackout_saved_lights.clear()
	_blackout_dark_indices.clear()

	# Dim Main Hangar & Corridor lights to 14% crimson emergency glow!
	var blackout_zones: Array[AABB] = [
		AABB(Vector3(-28.0, -1.0, -26.0), Vector3(56.0, 24.0, 52.0)),
		AABB(Vector3(-62.0, -1.0, -34.0), Vector3(44.0, 12.0, 58.0)),
	]
	_blackout_zones_active = blackout_zones
	if is_instance_valid(level):
		var lights_arr: Variant = level.get("_arch_lights")
		if lights_arr is Array:
			for raw_l: Variant in (lights_arr as Array):
				if not is_instance_valid(raw_l):
					continue
				var om := raw_l as OmniLight3D
				if om == null:
					continue
				var lp := om.global_position
				var in_zone := false
				for bz in blackout_zones:
					if bz.has_point(lp):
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
		# Immediately snap AI & player Clone Trooper flashlights ON across all blacked-out sectors!
		_blackout_flashlights_activated += _enable_trooper_flashlights_in_zones(blackout_zones, true)
		if level.has_method("_update_character_shadow_culling"):
			level.call("_update_character_shadow_culling")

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
	if is_instance_valid(_surge_ring):
		_surge_ring.visible = true
		_surge_ring.scale = Vector3(4.2, 1.0, 4.2)

	var core_pos := Vector3(46.0, 0.8, 0.0)
	var actor_valid: Node3D = actor if is_instance_valid(actor) else null
	var actor_team := str(actor_valid.get("team")) if actor_valid != null and "team" in actor_valid else ""
	if is_instance_valid(level):
		for group_key in ["_jedi_nodes", "_trooper_nodes"]:
			var arr: Variant = level.get(group_key)
			if not (arr is Array):
				continue
			for raw_u: Variant in (arr as Array):
				if not is_instance_valid(raw_u):
					continue
				var ch := raw_u as CharacterBody3D
				if ch == null or ch == actor_valid or bool(ch.get("is_dead")):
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
						ch.call("apply_damage", SURGE_DAMAGE, actor_valid, ch.global_position + Vector3.UP * 1.0, dir * 12.0)

	if DisplayServer.get_name() != "headless":
		VfxManager.spawn_spark_burst(Vector3(46.0, 3.2, 0.0), Color(0.24, 0.90, 1.0), 28, Vector3.UP, 88.0)
		VfxManager.spawn_impact_flash(Vector3(46.0, 2.5, 0.0), Color(0.24, 0.92, 1.0), 9.5, 22.0, 0.35)
		AudioManager.play_3d("force_push_release", core_pos, -4.0, 0.05, 0.65)
	reactor_surge_triggered.emit(actor_valid)
	return true


func toggle_detention_cells(actor: Node3D = null) -> bool:
	if _detention_cd > 0.0:
		return false
	_detention_cd = DETENTION_COOLDOWN
	_detention_open = not _detention_open
	_detention_toggle_count += 1
	var locked := not _detention_open

	for raw_vn: Variant in _detention_visuals:
		if is_instance_valid(raw_vn) and raw_vn is Node3D:
			(raw_vn as Node3D).visible = locked
	for raw_cs: Variant in _detention_colliders:
		if is_instance_valid(raw_cs) and raw_cs is CollisionShape3D:
			(raw_cs as CollisionShape3D).set_deferred("disabled", not locked)

	var entry: Dictionary = _interactables.get("venator_detention_override", {})
	var col := Color(0.22, 0.96, 0.52) if _detention_open else Color(1.0, 0.24, 0.18)
	var light_raw: Variant = entry.get("light", null)
	if is_instance_valid(light_raw) and light_raw is OmniLight3D:
		(light_raw as OmniLight3D).light_color = col
	var pmat := entry.get("pad_mat", null) as StandardMaterial3D
	if pmat != null:
		pmat.albedo_color = col
		pmat.emission = col

	if DisplayServer.get_name() != "headless":
		AudioManager.play_3d("saber_retract" if _detention_open else "saber_ignite", Vector3(-56.0, 2.0, 11.5), -6.5, 0.04, 0.82)
		VfxManager.spawn_spark_burst(Vector3(-49.8, 1.25, 7.6), col, 12, Vector3.UP, 55.0)
		if is_instance_valid(actor) and actor.get("is_player_controlled"):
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
		if is_instance_valid(actor) and actor.get("is_player_controlled"):
			AudioManager.play_2d("flashlight_click", -9.0, 1.28)
	bacta_pod_used.emit(pod_id, actor, healed)
	return true


func _tick_magcon_vent(delta: float) -> void:
	var target_f := 1.0 if _magcon_vent_timer > 0.0 else 0.0
	_vent_flicker_val = lerpf(_vent_flicker_val, target_f, clampf(delta * 8.0, 0.0, 1.0))
	if is_instance_valid(level):
		var shield_raw: Variant = level.get("_magcon_shield_mesh")
		if is_instance_valid(shield_raw) and shield_raw is MeshInstance3D:
			var sm := (shield_raw as MeshInstance3D).material_override as ShaderMaterial
			if sm != null:
				sm.set_shader_parameter("vent_flicker", _vent_flicker_val)

	if _magcon_vent_timer <= 0.0:
		return
	_magcon_vent_timer = maxf(0.0, _magcon_vent_timer - delta)
	var hangar_box := AABB(Vector3(-24.0, -0.5, -18.0), Vector3(48.0, 14.0, 42.8))

	if is_instance_valid(level):
		for group_key in ["_jedi_nodes", "_trooper_nodes"]:
			var arr: Variant = level.get(group_key)
			if not (arr is Array):
				continue
			for raw_u: Variant in (arr as Array):
				if not is_instance_valid(raw_u):
					continue
				var ch := raw_u as CharacterBody3D
				if ch == null or bool(ch.get("is_dead")):
					continue
				if hangar_box.has_point(ch.global_position) and ch.global_position.z < 24.4:
					var prox := clampf((ch.global_position.z + 18.0) / 42.0, 0.25, 1.0)
					ch.velocity += Vector3(0.0, 0.35, 16.5 * prox) * delta
		var pr_raw: Variant = level.get("_props_root")
		var props_root: Node3D = pr_raw as Node3D if is_instance_valid(pr_raw) else null
		if props_root != null:
			for raw_p: Variant in props_root.get_children():
				if not is_instance_valid(raw_p):
					continue
				var rb := raw_p as RigidBody3D
				if rb != null and hangar_box.has_point(rb.global_position) and rb.global_position.z < 24.2:
					rb.apply_central_force(Vector3(0.0, 22.0, 240.0 * clampf(rb.mass * 0.06, 0.5, 2.5)))

	if _magcon_vent_timer <= 0.0:
		if is_instance_valid(_vent_particles):
			_vent_particles.emitting = false
		magcon_vent_changed.emit(false)


func _tick_blackout(delta: float) -> void:
	if _blackout_timer <= 0.0:
		return
	_blackout_timer = maxf(0.0, _blackout_timer - delta)
	if _blackout_timer > 0.0:
		_blackout_flashlight_tick += delta
		if _blackout_flashlight_tick >= 0.40 and not _blackout_zones_active.is_empty():
			_blackout_flashlight_tick = 0.0
			_blackout_flashlights_activated += _enable_trooper_flashlights_in_zones(_blackout_zones_active, false)
		return
	for item in _blackout_saved_lights:
		var om_raw: Variant = item.get("light", null)
		if is_instance_valid(om_raw) and om_raw is OmniLight3D:
			var om := om_raw as OmniLight3D
			om.light_energy = float(item["energy"])
			om.light_color = item["col"] as Color
	_blackout_saved_lights.clear()
	_blackout_zones_active.clear()
	if is_instance_valid(level):
		var dark_zones: Variant = level.get("dark_stealth_zones")
		if dark_zones is Array:
			_blackout_dark_indices.sort()
			for i in range(_blackout_dark_indices.size() - 1, -1, -1):
				var idx := _blackout_dark_indices[i]
				if idx >= 0 and idx < (dark_zones as Array).size():
					(dark_zones as Array).remove_at(idx)
	_blackout_dark_indices.clear()
	if level != null and is_instance_valid(level) and level.has_method("_update_character_shadow_culling"):
		level.call("_update_character_shadow_culling")
	blackout_changed.emit(false)


func _tick_surge_ring(delta: float) -> void:
	if _surge_ring_t < 0.0 or not is_instance_valid(_surge_ring):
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
		var lt_raw: Variant = entry.get("light", null)
		if is_instance_valid(lt_raw) and lt_raw is OmniLight3D:
			var lt := lt_raw as OmniLight3D
			lt.light_color = col
			lt.light_energy = (1.65 if ready else 0.85) * pulse


func _tick_vr_hand_taps() -> void:
	if not XRManager.is_vr_active():
		return
	var player_raw: Variant = level.get("_player_node") if is_instance_valid(level) else null
	var player: Node3D = player_raw as Node3D if is_instance_valid(player_raw) else null
	if player == null:
		return
	var hands := {
		"left": XRManager.get("_left_controller"),
		"right": XRManager.get("_right_controller"),
	}
	for hand_name in hands.keys():
		var ctrl_raw: Variant = hands[hand_name]
		if not is_instance_valid(ctrl_raw):
			continue
		var ctrl := ctrl_raw as Node3D
		if ctrl == null or not ctrl.is_inside_tree():
			continue
		var hpos := ctrl.global_position
		for cid in _interactables.keys():
			if float(_vr_tap_cd.get(cid, 0.0)) > 0.0:
				continue
			var entry: Dictionary = _interactables[cid]
			var node_raw: Variant = entry.get("node", null)
			if not is_instance_valid(node_raw):
				continue
			var node := node_raw as Node3D
			if node == null:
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
	var hanging_slings := 0
	for raw_s: Variant in _crane_slings:
		if is_instance_valid(raw_s) and raw_s.has_method("is_hanging") and (raw_s.call("is_hanging") == true):
			hanging_slings += 1
	return {
		"console_count": 3,
		"bacta_pod_count": 3,
		"detention_visuals": _detention_visuals.size(),
		"detention_colliders": _detention_colliders.size(),
		"magcon_vent_count": _magcon_vent_count,
		"blackout_count": _blackout_count,
		"blackout_flashlights_activated": _blackout_flashlights_activated,
		"surge_count": _surge_count,
		"detention_toggle_count": _detention_toggle_count,
		"bacta_use_count": _bacta_use_count,
		"detention_open": _detention_open,
		"blackout_active": is_blackout_active(),
		"magcon_venting": is_magcon_venting(),
		"crane_slings_total": _crane_slings.size(),
		"crane_slings_hanging": hanging_slings,
		"crane_slings_dropped": _crane_slings_dropped,
	}
