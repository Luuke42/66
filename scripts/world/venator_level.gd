class_name VenatorLevel
extends TempleLevel
## Republic Venator-Class Star Destroyer ("Order 66 Fleet Purge") playable theater (v1.35.0).
##
## Subclasses TempleLevel cleanly so 100% of combat, AI, VR, ENet Multiplayer, Dismemberment,
## Force Powers, 3-Phase Siege ("Deck Lockdown"), Explore Mode, and Audio work seamlessly across:
##   1. Main Starfighter Hangar Bay (vaulted steel ribs, cantilevered upper catwalks, glowing blue Mag-Con shield)
##   2. Twin-Pit Command Bridge (raised crimson walkway, recessed officer trenches, panoramic bow hull viewport)
##   3. Hyperdrive Reactor Hall (multi-tier glowing cyan Cherenkov reactor pylon & 4 radial catwalk bridges)
##   4. Angled Gunmetal Corridors, Clone Medbay (Bacta pods), Detention Block (crimson laser cells) & Dark Aux Power
##   5. Exterior Forward Bow Hull & Live Orbital Space Battle (firing DBY-827 turbolasers, Sister Venator broadsides)

const VENATOR_LAYOUT_JSON_PATH := "res://assets/environment/venator_layout.json"
const VENATOR_NAVMESH_PATH := "res://assets/environment/venator_navmesh.tres"
const VENATOR_SKY_SHADER_PATH := "res://assets/shaders/venator_space_sky.gdshader"
const VENATOR_MAGCON_SHADER_PATH := "res://assets/shaders/venator_magcon_shield.gdshader"
const HOLO_SHADER_PATH := "res://assets/shaders/temple_hologram.gdshader"
const VENATOR_SKYBOX_GLB := "res://assets/environment/venator_skybox.glb"
const ARC170_GLB_PATH := "res://assets/environment/props/arc170_starfighter.glb"
const MUNIFICENT_GLB_PATH := "res://assets/environment/props/munificent_frigate.glb"
const VenatorTacticalSystemScript := preload("res://scripts/world/venator_tactical_system.gd")

const VENATOR_ZONE_GLBS := [
	{"id": "main_hangar", "path": "res://assets/environment/venator_main_hangar.glb"},
	{"id": "bridge_command", "path": "res://assets/environment/venator_bridge_command.glb"},
	{"id": "hyperdrive_reactor", "path": "res://assets/environment/venator_hyperdrive_reactor.glb"},
	{"id": "corridors_medbay", "path": "res://assets/environment/venator_corridors_medbay.glb"},
	{"id": "space_vista", "path": "res://assets/environment/venator_space_vista.glb"},
]

## Dynamic Republic LAAT/i Gunships enter from orbital space directly through the Aft Mag-Con Shield
## (Z = +26, open 32 m x 15 m portal), hover onto the Main Hangar Deck drop pad, deploy Clone squads,
## and bank smoothly back out through the shield into orbit with zero hull clipping.
const VENATOR_LAAT_DROP_ZONES := [
	{
		"name": "HangarCenterPad",
		"hover": Vector3(0.0, 0.24, 15.0),
		"yaw_deg": 90.0,
		"deploy_side": "right",
		"approach": Vector3(6.5, 6.2, 68.0),
		"extract": Vector3(-6.0, 7.2, 74.0),
	},
	{
		"name": "HangarForwardPad",
		"hover": Vector3(0.0, 0.24, 4.5),
		"yaw_deg": 90.0,
		"deploy_side": "right",
		"approach": Vector3(-5.0, 6.0, 68.0),
		"extract": Vector3(6.5, 7.0, 74.0),
	},
]

const REPULSORLIFT_BASE_POS := Vector3(-10.5, 0.0, -18.3)
const REPULSORLIFT_TOP_Y := 6.35
const REPULSORLIFT_RADIUS := 1.65

## v2.0.0: Balanced Multi-Wing Repulsorlift Columns giving fast vertical access to Y = 5.40 m decks
## across Port North Hangar -> Command Bridge Gallery, Starboard East Hangar -> East Catwalk,
## and Hyperdrive Reactor West -> Upper Reactor Gallery!
const VENATOR_REPULSORLIFTS := [
	{
		"name": "VenatorBridgeRepulsorlift",
		"pos": Vector3(-10.5, 0.0, -18.3),
		"top_y": 6.35,
		"radius": 1.65,
		"eject_vel": Vector3(0.0, 0.0, -5.2),
		"col": Color(0.20, 0.86, 1.0),
	},
	{
		"name": "VenatorEastHangarRepulsorlift",
		"pos": Vector3(20.4, 0.0, 10.2),
		"top_y": 6.35,
		"radius": 1.65,
		"eject_vel": Vector3(5.2, 0.0, 0.0),
		"col": Color(0.20, 0.86, 1.0),
	},
	{
		"name": "VenatorReactorRepulsorlift",
		"pos": Vector3(33.8, 0.0, -8.8),
		"top_y": 6.35,
		"radius": 1.65,
		"eject_vel": Vector3(-5.2, 0.0, 0.0),
		"col": Color(0.24, 0.92, 1.0),
	},
]


class VenatorHoloProjection extends Node3D:
	var owner_level: Node = null

	func trigger_force_spin(impulse: float = 1.0, _actor: Node = null) -> void:
		if owner_level != null and is_instance_valid(owner_level) and owner_level.has_method("trigger_bridge_holo_spin"):
			owner_level.call("trigger_bridge_holo_spin", impulse)

	func trigger_saber_glitch(_hit_pos: Vector3 = Vector3.ZERO, _actor: Node = null) -> void:
		if owner_level != null and is_instance_valid(owner_level) and owner_level.has_method("trigger_bridge_holo_glitch"):
			owner_level.call("trigger_bridge_holo_glitch")

var grand_hall_position: Vector3 = Vector3(0.0, 0.1, 0.0)
var _venator_root: Node3D = null
var _venator_tactical_sys: Node3D = null
var _magcon_shield_mesh: MeshInstance3D = null
var _reactor_core_lights: Array = []
var _alert_strobes: Array = []
var _bridge_holo_root: Node3D = null
var _bridge_holo_mats: Array[ShaderMaterial] = []
var _bridge_holo_spin_boost: float = 0.0
var _bridge_holo_glitch_timer: float = 0.0
var _venator_time: float = 0.0
var _venator_reflection_probes: int = 0
var _venator_escalation: float = 0.0

# Package 1: Live Space Battle pools (zero-GC recycled meshes)
var _space_bolts: Array[Dictionary] = []
var _space_flaks: Array[Dictionary] = []
var _space_fighters: Array[Dictionary] = []
var _munificent_frigates: Array = []
var _arc170_hangar_count: int = 0
var _space_salvo_timer: float = 0.8
var _space_flak_timer: float = 1.6
var _space_hull_rumble_timer: float = 14.0
var _space_salvos_fired: int = 0

# Package 3: Overhead Hangar Crane Trolley, Steam & Battle Wear Decals
var _crane_trolley: Node3D = null
var _venator_decal_count: int = 0
var _venator_battle_decal_count: int = 0
var _venator_steam_count: int = 0

# Package 4: Repulsorlift Columns & Eta-2 Standby Avionics
var _repulsorlift_rings: Array = []
var _repulsorlift_entries: Array[Dictionary] = []
var _repulsorlift_active_count: int = 0
var _eta2_cockpit_lights: Array = []
var _walkthrough_laat_count: int = 0


func _get_map_id() -> String:
	return "venator_hangar"


func _get_layout_json_path() -> String:
	return VENATOR_LAYOUT_JSON_PATH


func _get_prebaked_navmesh_path() -> String:
	return VENATOR_NAVMESH_PATH


func _get_zone_glbs() -> Array:
	return VENATOR_ZONE_GLBS


func _get_laat_drop_zones() -> Array:
	return VENATOR_LAAT_DROP_ZONES


func _get_explore_start_pos() -> Vector3:
	return Vector3(0.0, 0.12, 8.0)


func _get_nav_fallback_bounds() -> PackedVector3Array:
	return PackedVector3Array([
		Vector3(-64.0, 0.05, -64.0),
		Vector3(66.0, 0.05, -64.0),
		Vector3(66.0, 0.05, 27.0),
		Vector3(-64.0, 0.05, 27.0),
	])


func _get_static_architectural_prop_types() -> Array[String]:
	return [
		"venator_hyperdrive_core",
		"venator_medical_pod",
		"venator_holo_bridge_table",
		"venator_control_console",
	]


func _spawn_static_architectural_prop(anchor: Dictionary, idx: int) -> StaticBody3D:
	var prop_type := str(anchor.get("type", "prop"))
	if prop_type != "venator_hyperdrive_core":
		return super._spawn_static_architectural_prop(anchor, idx)
	# Custom multi-deck collider for the massive 18.5 m Hyperdrive Reactor Core so fighters & AI
	# can walk freely underneath the cantilevered mid-deck collar (Y = 0) AND step cleanly onto
	# the R = 4.3..6.15 m octagonal catwalk ring at Y = 5.40 m from all four radial bridges!
	var body := StaticBody3D.new()
	body.name = "Fixture_%s_%d" % [prop_type, idx]
	body.collision_layer = 1
	body.collision_mask = 0
	body.add_to_group("cover_surface")
	_props_root.add_child(body)

	var visual_anchor := Node3D.new()
	visual_anchor.name = "VisualAnchor"
	body.add_child(visual_anchor)

	var glb_path := "res://assets/environment/props/%s.glb" % prop_type
	var prop_scale: Vector3 = anchor.get("scale", Vector3.ONE)
	var bounds := AABB()
	if ResourceLoader.exists(glb_path):
		var packed := load(glb_path) as PackedScene
		if packed != null:
			var inst := packed.instantiate() as Node3D
			if inst != null:
				inst.scale = prop_scale
				visual_anchor.add_child(inst)
				bounds = _compute_hierarchy_aabb(visual_anchor)
	if bounds.size.length_squared() > 0.0001 and absf(bounds.position.y) > 0.001:
		visual_anchor.position.y -= bounds.position.y

	var s_xz := maxf(0.1, (prop_scale.x + prop_scale.z) * 0.5)
	var s_y := maxf(0.1, prop_scale.y)
	# Central reactor plasma shaft cylinder (R = 4.25 m, full height 18.5 m)
	var shaft_cs := CollisionShape3D.new()
	shaft_cs.name = "CoreShaftCollider"
	var shaft_cyl := CylinderShape3D.new()
	shaft_cyl.radius = 4.25 * s_xz
	shaft_cyl.height = 18.5 * s_y
	shaft_cs.shape = shaft_cyl
	shaft_cs.position = Vector3(0.0, 9.25 * s_y, 0.0)
	body.add_child(shaft_cs)

	# Walkable mid-deck octagonal collar floor disc (top surface flush with Y = 5.40 m radial bridges)
	var collar_cs := CollisionShape3D.new()
	collar_cs.name = "CollarDeckCollider"
	var collar_cyl := CylinderShape3D.new()
	collar_cyl.radius = 6.15 * s_xz
	collar_cyl.height = 0.36 * s_y
	collar_cs.shape = collar_cyl
	collar_cs.position = Vector3(0.0, 5.22 * s_y, 0.0)
	body.add_child(collar_cs)

	var spawn_pos: Vector3 = anchor["pos"]
	body.global_position = spawn_pos
	body.rotation.y = float(anchor.get("yaw", 0.0))
	for ang_deg in [0.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0, 315.0]:
		var rad := deg_to_rad(ang_deg)
		_cover_anchors.append(spawn_pos + Vector3(cos(rad) * 5.2 * s_xz, 0.0, sin(rad) * 5.2 * s_xz))
	return body


func _setup_level_atmosphere() -> void:
	var env := Environment.new()
	var sky := Sky.new()
	if ResourceLoader.exists(VENATOR_SKY_SHADER_PATH):
		var sky_sm := ShaderMaterial.new()
		sky_sm.shader = load(VENATOR_SKY_SHADER_PATH) as Shader
		sky_sm.set_shader_parameter("star_density", 0.75 if _is_quest_mobile else 1.15)
		sky.sky_material = sky_sm
	else:
		var sky_mat := ProceduralSkyMaterial.new()
		sky_mat.sky_top_color = Color(0.005, 0.010, 0.022)
		sky_mat.sky_horizon_color = Color(0.028, 0.055, 0.105)
		sky_mat.ground_bottom_color = Color(0.004, 0.008, 0.016)
		sky_mat.ground_horizon_color = Color(0.022, 0.042, 0.082)
		sky.sky_material = sky_mat

	env.background_mode = Environment.BG_SKY
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.24, 0.30, 0.42)
	env.ambient_light_energy = 0.72
	env.reflected_light_source = Environment.REFLECTION_SOURCE_SKY

	env.tonemap_mode = Environment.TONE_MAPPER_AGX
	env.tonemap_exposure = 1.32
	env.tonemap_white = 8.0

	env.ssao_enabled = not _is_quest_mobile
	env.ssao_radius = 1.05
	env.ssao_intensity = 1.95
	env.ssao_power = 1.55
	env.ssao_detail = 0.65

	env.ssil_enabled = not _is_quest_mobile
	env.ssil_radius = 4.0
	env.ssil_intensity = 0.72
	env.ssil_sharpness = 0.90

	env.ssr_enabled = not _is_quest_mobile
	env.ssr_max_steps = 36
	env.ssr_fade_in = 0.12
	env.ssr_fade_out = 2.0
	env.ssr_depth_tolerance = 0.25

	env.glow_enabled = true
	env.glow_normalized = true
	env.glow_intensity = 0.58
	env.glow_strength = 0.98
	env.glow_bloom = 0.12
	env.glow_hdr_threshold = 1.18
	env.glow_hdr_scale = 2.1
	env.glow_blend_mode = Environment.GLOW_BLEND_MODE_SCREEN

	env.fog_enabled = true
	env.fog_mode = Environment.FOG_MODE_EXPONENTIAL
	env.fog_light_color = Color(0.06, 0.10, 0.17)
	env.fog_light_energy = 0.55
	env.fog_density = 0.0022
	env.fog_sky_affect = 0.08

	env.volumetric_fog_enabled = not _is_quest_mobile
	env.volumetric_fog_density = 0.0075
	env.volumetric_fog_albedo = Color(0.28, 0.44, 0.65)
	env.volumetric_fog_emission = Color(0.03, 0.05, 0.09)
	env.volumetric_fog_emission_energy = 0.22
	env.volumetric_fog_anisotropy = 0.52
	env.volumetric_fog_length = 72.0

	_base_env_ambient = env.ambient_light_energy
	_base_env_fog_energy = env.fog_light_energy
	_base_env_vol_inject = 0.18
	_base_env_vol_emission = env.volumetric_fog_emission_energy
	_world_env.environment = env

	if is_instance_valid(_moon_light):
		_moon_light.light_color = Color(0.76, 0.87, 1.0)
		_moon_light.light_energy = 0.72
		_base_moon_energy = 0.72
		_moon_light.shadow_enabled = not _is_quest_mobile


func _spawn_level_specific_features() -> void:
	_venator_root = _get_or_create_node("VenatorSystemsRoot", Node3D, _vfx_root) as Node3D
	_v1280_root = _get_or_create_node("VenatorInteractiveRoot", Node3D, _vfx_root) as Node3D
	_v1280_blast_doors.clear()
	_v1280_power_cells.clear()
	_reactor_core_lights.clear()
	_alert_strobes.clear()
	_bridge_holo_mats.clear()
	_repulsorlift_rings.clear()
	_repulsorlift_entries.clear()
	_eta2_cockpit_lights.clear()
	_space_bolts.clear()
	_space_flaks.clear()
	_space_fighters.clear()
	_munificent_frigates.clear()
	_v1380_living_droids.clear()
	_arc170_hangar_count = 0
	_venator_decal_count = 0
	_venator_battle_decal_count = 0
	_venator_steam_count = 0
	_walkthrough_laat_count = 0
	_space_salvos_fired = 0

	var is_battle := not GameConfig.is_explore_mode()
	var headless := DisplayServer.get_name() == "headless"

	_spawn_physics_props()
	_spawn_hangar_ships()
	_spawn_magcon_shield_and_safety_barrier(headless)
	_spawn_venator_blast_doors(is_battle)
	_spawn_venator_gantries_and_runway(headless, is_battle)
	_spawn_venator_bridge_hologram(headless)
	_spawn_venator_lighting(headless, is_battle)
	_spawn_venator_space_battle(headless, is_battle)
	_spawn_venator_steam_and_decals(headless, is_battle)
	_spawn_venator_repulsorlift(headless)
	_spawn_venator_tactical_system()
	_spawn_venator_living_droids()
	_spawn_wall_run_panels(headless)
	_setup_venator_reflection_probes(headless)
	_setup_venator_acoustic_zones()


## Package 4: Override parked hangar ships so the two 501st LAAT/i Gunships have walk-through
## open troop-bay cabins (nose + tail + roof + wing colliders) and parked Eta-2s pulse standby avionics!
func _spawn_hangar_ships() -> void:
	if _hangar_ships.is_empty():
		return
	var headless := DisplayServer.get_name() == "headless"
	var ships_root := _get_or_create_node("HangarShipsRoot", Node3D, _props_root) as Node3D
	for idx in _hangar_ships.size():
		var entry: Dictionary = _hangar_ships[idx]
		var ship_id := str(entry.get("id", "hangar_ship_%d" % idx))
		var model_id := str(entry.get("model", "eta2_obiwan"))
		var ship_body := StaticBody3D.new()
		ship_body.name = ship_id
		ship_body.collision_layer = 1
		ship_body.collision_mask = 0
		ship_body.set_meta("ship_model", model_id)
		ship_body.set_meta("ship_name", str(entry.get("name", model_id)))
		ship_body.add_to_group("hangar_ship")
		ship_body.add_to_group("cover_surface")
		ships_root.add_child(ship_body)

		var visual_anchor := Node3D.new()
		visual_anchor.name = "VisualAnchor"
		ship_body.add_child(visual_anchor)

		var glb_path := "res://assets/environment/props/%s.glb" % model_id
		var bounds := AABB()
		if ResourceLoader.exists(glb_path):
			var packed := load(glb_path) as PackedScene
			if packed != null:
				var mesh_inst := packed.instantiate() as Node3D
				if mesh_inst != null:
					visual_anchor.add_child(mesh_inst)
					bounds = _compute_hierarchy_aabb(visual_anchor)
		if bounds.size.length_squared() < 0.001:
			var fallback_sz := Vector3(13.0, 5.2, 13.5) if model_id == "laat_gunship" else Vector3(4.67, 2.09, 5.47)
			bounds = AABB(Vector3(-fallback_sz.x * 0.5, 0.0, -fallback_sz.z * 0.5), fallback_sz)
		if absf(bounds.position.y) > 0.001:
			visual_anchor.position.y -= bounds.position.y
			bounds.position.y = 0.0

		var b_center := bounds.get_center()
		if model_id == "arc170_starfighter":
			_arc170_hangar_count += 1
		if model_id == "laat_gunship":
			# Split LAAT/i hull colliders leaving central troop bay (|local_z| < 1.9 m, Y < 2.4 m) open & walkable!
			var nose_cs := CollisionShape3D.new()
			nose_cs.name = "LaatNoseCollider"
			var nose_box := BoxShape3D.new()
			nose_box.size = Vector3(bounds.size.x * 0.24, bounds.size.y * 0.65, bounds.size.z * 0.34)
			nose_cs.shape = nose_box
			nose_cs.position = Vector3(b_center.x, bounds.size.y * 0.33, b_center.z - bounds.size.z * 0.32)
			ship_body.add_child(nose_cs)

			var tail_cs := CollisionShape3D.new()
			tail_cs.name = "LaatTailCollider"
			var tail_box := BoxShape3D.new()
			tail_box.size = Vector3(bounds.size.x * 0.24, bounds.size.y * 0.68, bounds.size.z * 0.30)
			tail_cs.shape = tail_box
			tail_cs.position = Vector3(b_center.x, bounds.size.y * 0.34, b_center.z + bounds.size.z * 0.34)
			ship_body.add_child(tail_cs)

			var roof_cs := CollisionShape3D.new()
			roof_cs.name = "LaatRoofCollider"
			var roof_box := BoxShape3D.new()
			roof_box.size = Vector3(bounds.size.x * 0.28, bounds.size.y * 0.38, bounds.size.z * 0.84)
			roof_cs.shape = roof_box
			roof_cs.position = Vector3(b_center.x, bounds.size.y * 0.78, b_center.z)
			ship_body.add_child(roof_cs)

			var wing_cs := CollisionShape3D.new()
			wing_cs.name = "LaatWingCollider"
			var wing_box := BoxShape3D.new()
			wing_box.size = Vector3(bounds.size.x * 0.90, 0.65, bounds.size.z * 0.26)
			wing_cs.shape = wing_box
			wing_cs.position = Vector3(b_center.x, bounds.size.y * 0.62, b_center.z + bounds.size.z * 0.04)
			ship_body.add_child(wing_cs)
			ship_body.add_to_group("walkthrough_laat")
			_walkthrough_laat_count += 1
		else:
			var fuse_col := CollisionShape3D.new()
			fuse_col.name = "FuselageCollision"
			var fuse_box := BoxShape3D.new()
			fuse_box.size = Vector3(bounds.size.x * 0.42, maxf(0.85, bounds.size.y * 0.92), bounds.size.z * 0.92)
			fuse_col.shape = fuse_box
			fuse_col.position = Vector3(b_center.x, bounds.size.y * 0.48, b_center.z)
			ship_body.add_child(fuse_col)

			var wing_col := CollisionShape3D.new()
			wing_col.name = "WingDeckCollision"
			var wing_box := BoxShape3D.new()
			wing_box.size = Vector3(bounds.size.x * 0.94, maxf(0.65, bounds.size.y * 0.46), bounds.size.z * 0.56)
			wing_col.shape = wing_box
			wing_col.position = Vector3(b_center.x, bounds.size.y * 0.52, b_center.z)
			ship_body.add_child(wing_col)

			if not headless and not _is_quest_mobile:
				# Gentle standby avionics glow inside parked Eta-2 Jedi Interceptor cockpits
				var av_lt := OmniLight3D.new()
				av_lt.name = "Eta2CockpitAvionics"
				av_lt.light_color = Color(0.26, 0.86, 1.0) if (idx % 2 == 0) else Color(1.0, 0.72, 0.26)
				av_lt.light_energy = 1.15
				av_lt.omni_range = 2.6
				av_lt.shadow_enabled = false
				av_lt.position = Vector3(b_center.x, bounds.size.y * 0.72, b_center.z)
				ship_body.add_child(av_lt)
				_eta2_cockpit_lights.append(av_lt)

		var spawn_pos: Vector3 = entry.get("pos", Vector3.ZERO)
		var yaw_rad := float(entry.get("yaw", 0.0))
		ship_body.global_position = spawn_pos
		ship_body.rotation.y = yaw_rad

		var basis_y := Basis(Vector3.UP, yaw_rad)
		var standoff_x := maxf(2.4, bounds.size.x * 0.5 + 0.72)
		var standoff_z := maxf(2.8, bounds.size.z * 0.5 + 0.72)
		for local_off in [
			Vector3(standoff_x, 0.0, 0.0),
			Vector3(-standoff_x, 0.0, 0.0),
			Vector3(0.0, 0.0, standoff_z),
			Vector3(0.0, 0.0, -standoff_z),
		]:
			_cover_anchors.append(spawn_pos + basis_y * local_off)


func _spawn_venator_tactical_system() -> void:
	if _venator_tactical_sys != null and is_instance_valid(_venator_tactical_sys):
		_venator_tactical_sys.queue_free()
	_venator_tactical_sys = VenatorTacticalSystemScript.new() as Node3D
	_venator_tactical_sys.name = "VenatorTacticalSystem"
	add_child(_venator_tactical_sys)
	_venator_tactical_sys.call("setup", self)
	_v1310_tactical_system = _venator_tactical_sys


func _spawn_magcon_shield_and_safety_barrier(headless: bool) -> void:
	# Invisible player/character safety wall across the Aft Hangar Mag-Con Shield opening (Z = +25.4)
	# so fighters cannot walk off into space, while LAAT/i gunships (non-colliding kinematic splines) pass freely!
	var barrier := StaticBody3D.new()
	barrier.name = "MagConSafetyBarrier"
	barrier.collision_layer = 1
	barrier.collision_mask = 0
	var bcs := CollisionShape3D.new()
	var bbox := BoxShape3D.new()
	bbox.size = Vector3(34.0, 16.0, 0.35)
	bcs.shape = bbox
	bcs.position = Vector3(0.0, 8.2, 25.45)
	barrier.add_child(bcs)
	_venator_root.add_child(barrier)

	if headless:
		return
	_magcon_shield_mesh = MeshInstance3D.new()
	_magcon_shield_mesh.name = "VenatorMagConShield"
	var quad := QuadMesh.new()
	quad.size = Vector2(32.8, 15.6)
	_magcon_shield_mesh.mesh = quad
	_magcon_shield_mesh.position = Vector3(0.0, 8.1, 25.85)
	_magcon_shield_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if ResourceLoader.exists(VENATOR_MAGCON_SHADER_PATH):
		var sm := ShaderMaterial.new()
		sm.shader = load(VENATOR_MAGCON_SHADER_PATH) as Shader
		_magcon_shield_mesh.material_override = sm
	else:
		var mat := StandardMaterial3D.new()
		mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		mat.albedo_color = Color(0.22, 0.78, 1.0, 0.28)
		_magcon_shield_mesh.material_override = mat
	_venator_root.add_child(_magcon_shield_mesh)


func _spawn_venator_blast_doors(is_battle: bool) -> void:
	var bd_script: Script = load(TEMPLE_BLAST_DOOR_SCRIPT_PATH) as Script if ResourceLoader.exists(TEMPLE_BLAST_DOOR_SCRIPT_PATH) else null
	if bd_script == null:
		return
	var specs := [
		{"id": "venator_door_hangar_reactor",   "pos": Vector3( 28.0, 0.0,   0.0), "yaw": PI * 0.5, "scale": Vector3(1.12, 1.06, 1.0), "closed_in_battle": false},
		{"id": "venator_door_hangar_corridors", "pos": Vector3(-28.0, 0.0,   0.0), "yaw": PI * 0.5, "scale": Vector3(1.12, 1.06, 1.0), "closed_in_battle": false},
		{"id": "venator_door_corridor_medbay",  "pos": Vector3(-49.0, 0.0, -10.0), "yaw": PI * 0.5, "scale": Vector3(1.10, 1.04, 1.0), "closed_in_battle": false},
		{"id": "venator_door_bridge_loop",      "pos": Vector3(-18.0, 0.0, -30.0), "yaw": PI * 0.5, "scale": Vector3(1.04, 1.02, 1.0), "closed_in_battle": true},
	]
	for sp in specs:
		var door := bd_script.new() as Node3D
		if door == null:
			continue
		door.name = str(sp["id"])
		door.set("door_id", str(sp["id"]))
		door.set("start_closed", is_battle and bool(sp["closed_in_battle"]))
		_v1280_root.add_child(door)
		door.global_position = sp["pos"] as Vector3
		door.rotation.y = float(sp["yaw"])
		door.scale = sp["scale"] as Vector3
		_v1280_blast_doors.append(door)


func _spawn_venator_gantries_and_runway(headless: bool, is_battle: bool) -> void:
	var gantry_path := "res://assets/environment/props/hangar_gantry_crane.glb"
	var gantry_packed: PackedScene = load(gantry_path) as PackedScene if ResourceLoader.exists(gantry_path) else null
	var gantry_specs := [
		{"pos": Vector3(-19.2, 0.0, -7.8), "yaw": PI * 0.5},
		{"pos": Vector3( 19.2, 0.0, -7.8), "yaw": -PI * 0.5},
	]
	for i in gantry_specs.size():
		var sp: Dictionary = gantry_specs[i]
		var body := StaticBody3D.new()
		body.name = "VenatorGantryCrane_%d" % i
		body.position = sp["pos"] as Vector3
		body.rotation.y = float(sp["yaw"])
		body.collision_layer = 1
		body.collision_mask = 0
		body.add_to_group("hangar_gantry")
		for sx in [-2.05, 2.05]:
			var cs := CollisionShape3D.new()
			var leg_box := BoxShape3D.new()
			leg_box.size = Vector3(0.45, 4.4, 1.25)
			cs.shape = leg_box
			cs.position = Vector3(sx, 2.2, 0.0)
			body.add_child(cs)
		_venator_root.add_child(body)
		if gantry_packed != null:
			var inst := gantry_packed.instantiate() as Node3D
			if inst != null:
				body.add_child(inst)

	# Package 3 + v2.0.0: Animated Overhead Hangar Ceiling Crane Trolley (always created so interactive
	# center VenatorCraneCargoSling tracks its carriage cleanly in both headless and rendered play!)
	_crane_trolley = Node3D.new()
	_crane_trolley.name = "VenatorOverheadCraneTrolley"
	_crane_trolley.position = Vector3(0.0, 17.6, 1.0)
	_venator_root.add_child(_crane_trolley)

	if headless:
		return

	var yellow_mat := StandardMaterial3D.new()
	yellow_mat.albedo_color = Color(0.76, 0.54, 0.12)
	yellow_mat.metallic = 0.35
	yellow_mat.roughness = 0.42
	var steel_mat := StandardMaterial3D.new()
	steel_mat.albedo_color = Color(0.22, 0.25, 0.29)
	steel_mat.metallic = 0.82
	steel_mat.roughness = 0.36
	var beacon_warn_mat := StandardMaterial3D.new()
	beacon_warn_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	beacon_warn_mat.albedo_color = Color(1.0, 0.64, 0.14)
	beacon_warn_mat.emission_enabled = true
	beacon_warn_mat.emission = Color(1.0, 0.58, 0.12)
	beacon_warn_mat.emission_energy_multiplier = 3.5

	var girder := MeshInstance3D.new()
	girder.mesh = VenatorTacticalSystem.VenatorCraneCargoSling._build_beveled_clamp_mesh(17.2, 0.65, 1.15, 0.08)
	girder.material_override = yellow_mat
	_crane_trolley.add_child(girder)

	var carriage := MeshInstance3D.new()
	carriage.mesh = VenatorTacticalSystem.VenatorCraneCargoSling._build_beveled_clamp_mesh(2.8, 0.95, 1.6, 0.09)
	carriage.material_override = steel_mat
	carriage.position = Vector3(0.0, -0.55, 0.0)
	_crane_trolley.add_child(carriage)

	for sx in [-0.95, 0.95]:
		var warn_lamp := MeshInstance3D.new()
		var wl_m := SphereMesh.new()
		wl_m.radius = 0.14
		wl_m.height = 0.28
		wl_m.radial_segments = 24
		wl_m.rings = 12
		warn_lamp.mesh = wl_m
		warn_lamp.material_override = beacon_warn_mat
		warn_lamp.position = Vector3(sx * 7.8, -0.38, 0.0)
		_crane_trolley.add_child(warn_lamp)

	# Glowing amber Republic starfighter taxi-lane runway markers leading straight toward the Mag-Con Shield
	var beacon_mat := StandardMaterial3D.new()
	beacon_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	beacon_mat.albedo_color = Color(1.0, 0.72, 0.22)
	beacon_mat.emission_enabled = true
	beacon_mat.emission = Color(1.0, 0.65, 0.16)
	beacon_mat.emission_energy_multiplier = 3.2
	var b_mesh := CylinderMesh.new()
	b_mesh.top_radius = 0.14
	b_mesh.bottom_radius = 0.18
	b_mesh.height = 0.07
	b_mesh.radial_segments = 24
	for bz in [-14.0, -4.0, 6.0, 16.0, 23.0]:
		for bx in [-7.5, 7.5]:
			var bmi := MeshInstance3D.new()
			bmi.name = "VenatorRunwayBeacon_%d_%d" % [int(bx), int(bz)]
			bmi.mesh = b_mesh
			bmi.material_override = beacon_mat
			bmi.position = Vector3(bx, 0.035, bz)
			bmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			_venator_root.add_child(bmi)

	if is_battle:
		# Subtle damaged bulkhead welding sparks in Main Hangar & Reactor conduit bay
		for sp_pos in [Vector3(-18.5, 2.1, 4.0), Vector3(36.0, 2.8, -11.5)]:
			var spark := GPUParticles3D.new()
			spark.amount = 10 if _is_quest_mobile else 18
			spark.lifetime = 0.85
			spark.position = sp_pos
			spark.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			var pm := ParticleProcessMaterial.new()
			pm.direction = Vector3(0.0, 0.8, 0.6).normalized()
			pm.spread = 52.0
			pm.initial_velocity_min = 1.4
			pm.initial_velocity_max = 4.0
			pm.gravity = Vector3(0.0, -9.8, 0.0)
			pm.scale_min = 0.04
			pm.scale_max = 0.09
			var qm := QuadMesh.new()
			qm.size = Vector2(0.09, 0.09)
			if ResourceLoader.exists(SPARK_SHADER_PATH):
				var sm := ShaderMaterial.new()
				sm.shader = load(SPARK_SHADER_PATH) as Shader
				sm.set_shader_parameter("core_intensity", 6.2)
				sm.set_shader_parameter("halo_softness", 2.2)
				qm.material = sm
			spark.process_material = pm
			spark.draw_pass_1 = qm
			_venator_root.add_child(spark)


## Package 3: True 3D Sculpted Holographic Republic Venator Fleet Projection on the Command Bridge!
## Responds to Jedi Force Push/Pull (spin boost) and Lightsaber strikes (scanline glitch + sparks).
func _spawn_venator_bridge_hologram(headless: bool) -> void:
	var holo_anchor := VenatorHoloProjection.new()
	holo_anchor.name = "VenatorBridgeFleetHolo"
	holo_anchor.owner_level = self
	holo_anchor.position = Vector3(0.0, 5.48, -56.5)
	holo_anchor.add_to_group("temple_holo_landmark")
	holo_anchor.add_to_group("venator_bridge_hologram")
	_venator_root.add_child(holo_anchor)

	# Bind hologram metadata onto the bolted holo-table StaticBody3D so direct melee saber slashes glitch it!
	if is_instance_valid(_props_root):
		for raw_p: Variant in _props_root.get_children():
			if is_instance_valid(raw_p) and raw_p is StaticBody3D and String((raw_p as Node).name).contains("venator_holo_bridge_table"):
				(raw_p as Node).set_meta("temple_holo_landmark", holo_anchor)

	_bridge_holo_root = Node3D.new()
	_bridge_holo_root.name = "HoloSpinRotor"
	_bridge_holo_root.position = Vector3(0.0, 1.24, 0.0)
	holo_anchor.add_child(_bridge_holo_root)

	if headless:
		return

	var holo_mat: Material = null
	if ResourceLoader.exists(HOLO_SHADER_PATH):
		var sm := ShaderMaterial.new()
		sm.shader = load(HOLO_SHADER_PATH) as Shader
		sm.set_shader_parameter("holo_color", Color(0.18, 0.82, 1.0, 1.0))
		sm.set_shader_parameter("core_color", Color(0.84, 0.98, 1.0, 1.0))
		sm.set_shader_parameter("emission_boost", 3.4)
		sm.set_shader_parameter("scanline_density", 95.0)
		sm.set_shader_parameter("scanline_speed", 2.2)
		sm.set_shader_parameter("opacity", 0.78)
		holo_mat = sm
		_bridge_holo_mats.append(sm)
	else:
		var std := StandardMaterial3D.new()
		std.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		std.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		std.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		std.albedo_color = Color(0.24, 0.84, 1.0, 0.72)
		holo_mat = std

	# 1. Centerpiece 3D Holographic Miniature Venator-Class Star Destroyer!
	var flagship_loaded := false
	if ResourceLoader.exists(VENATOR_SKYBOX_GLB):
		var vpack := load(VENATOR_SKYBOX_GLB) as PackedScene
		if vpack != null:
			var vinst := vpack.instantiate() as Node3D
			if vinst != null:
				vinst.name = "HoloVenatorFlagship"
				_bridge_holo_root.add_child(vinst)
				var vb := _compute_hierarchy_aabb(vinst)
				var max_dim := maxf(0.1, maxf(vb.size.x, maxf(vb.size.y, vb.size.z)))
				var target_scale := 1.42 / max_dim
				vinst.scale = Vector3.ONE * target_scale
				vinst.position = Vector3(0.0, 0.14, 0.0)
				vinst.rotation_degrees = Vector3(8.0, 24.0, -5.0)
				for raw_mi: Variant in vinst.find_children("*", "MeshInstance3D", true, false):
					if not is_instance_valid(raw_mi):
						continue
					var mesh_i := raw_mi as MeshInstance3D
					if mesh_i != null:
						mesh_i.material_override = holo_mat
						mesh_i.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
				flagship_loaded = true

	if not flagship_loaded:
		var hull := MeshInstance3D.new()
		var pm := PrismMesh.new()
		pm.size = Vector3(0.55, 1.25, 0.16)
		hull.mesh = pm
		hull.rotation_degrees = Vector3(90.0, 0.0, 0.0)
		hull.material_override = holo_mat
		hull.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_bridge_holo_root.add_child(hull)

	# 2. Two Flanking Escort Cruiser Holograms + Tactical Azimuth Rings
	var escort_mat: Material = holo_mat
	if ResourceLoader.exists(HOLO_SHADER_PATH):
		var esm := ShaderMaterial.new()
		esm.shader = load(HOLO_SHADER_PATH) as Shader
		esm.set_shader_parameter("holo_color", Color(0.26, 0.92, 0.88, 1.0))
		esm.set_shader_parameter("core_color", Color(0.90, 1.0, 1.0, 1.0))
		esm.set_shader_parameter("emission_boost", 2.8)
		esm.set_shader_parameter("scanline_density", 110.0)
		esm.set_shader_parameter("opacity", 0.65)
		escort_mat = esm
		_bridge_holo_mats.append(esm)

	for esc_spec in [
		{"pos": Vector3(-0.62, 0.24, 0.22), "rot": Vector3(6.0, 32.0, -8.0)},
		{"pos": Vector3( 0.64, 0.08, -0.26), "rot": Vector3(-4.0, 18.0, 6.0)},
	]:
		var esc := MeshInstance3D.new()
		var epm := PrismMesh.new()
		epm.size = Vector3(0.18, 0.42, 0.06)
		esc.mesh = epm
		esc.position = esc_spec["pos"] as Vector3
		esc.rotation_degrees = (esc_spec["rot"] as Vector3) + Vector3(90.0, 0.0, 0.0)
		esc.material_override = escort_mat
		esc.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_bridge_holo_root.add_child(esc)

	for ring_spec in [[0.88, 0.012, 0.0], [0.58, 0.010, 0.20]]:
		var ring_mi := MeshInstance3D.new()
		var torus := TorusMesh.new()
		torus.inner_radius = float(ring_spec[0]) - float(ring_spec[1])
		torus.outer_radius = float(ring_spec[0])
		torus.rings = 36
		torus.ring_segments = 10
		ring_mi.mesh = torus
		ring_mi.material_override = holo_mat
		ring_mi.rotation.x = float(ring_spec[2])
		ring_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_bridge_holo_root.add_child(ring_mi)


func trigger_bridge_holo_spin(impulse: float = 1.0) -> void:
	_bridge_holo_spin_boost = minf(8.5, _bridge_holo_spin_boost + clampf(absf(impulse), 0.4, 2.0) * 4.2)
	if DisplayServer.get_name() != "headless":
		VfxManager.spawn_spark_burst(Vector3(0.0, 6.85, -56.5), Color(0.24, 0.88, 1.0), 10, Vector3.UP, 68.0)


func trigger_bridge_holo_glitch() -> void:
	_bridge_holo_glitch_timer = 0.95
	_bridge_holo_spin_boost = minf(8.5, _bridge_holo_spin_boost + 2.2)
	if DisplayServer.get_name() != "headless":
		VfxManager.spawn_spark_burst(Vector3(0.0, 6.85, -56.5), Color(0.84, 0.96, 1.0), 14, Vector3.UP, 74.0)


## Package 1 + v1.38.0: Live Space Battle Outside Bridge Viewport & Aft Mag-Con Shield
## featuring 2 massive CIS Munificent-Class Star Frigates and 3D ARC-170 / LAAT/i orbital squadrons!
func _spawn_venator_space_battle(headless: bool, is_battle: bool) -> void:
	var vista_root := Node3D.new()
	vista_root.name = "VenatorSpaceBattleFX"
	_venator_root.add_child(vista_root)

	# 0. v1.38.0: Two Separatist CIS Munificent-Class Star Frigates exchanging broadsides with our Venator!
	var mun_pk := load(MUNIFICENT_GLB_PATH) as PackedScene if ResourceLoader.exists(MUNIFICENT_GLB_PATH) else null
	var mun_specs := [
		{
			"name": "MunificentCIS_BridgeBow",
			"pos": Vector3(-114.0, 16.0, -242.0),
			"rot_deg": Vector3(3.5, -34.0, -5.0),
			"scale": 1.48,
		},
		{
			"name": "MunificentCIS_AftMagCon",
			"pos": Vector3(106.0, 18.0, 224.0),
			"rot_deg": Vector3(-2.5, 146.0, 4.5),
			"scale": 1.38,
		},
	]
	for ms in mun_specs:
		var mroot := Node3D.new()
		mroot.name = str(ms["name"])
		mroot.position = ms["pos"] as Vector3
		mroot.rotation_degrees = ms["rot_deg"] as Vector3
		mroot.scale = Vector3.ONE * float(ms["scale"])
		mroot.add_to_group("cis_munificent_frigate")
		if mun_pk != null:
			var minst := mun_pk.instantiate() as Node3D
			if minst != null:
				for raw_gi: Variant in minst.find_children("*", "GeometryInstance3D", true, false):
					if is_instance_valid(raw_gi) and raw_gi is GeometryInstance3D:
						(raw_gi as GeometryInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
				mroot.add_child(minst)
		vista_root.add_child(mroot)
		_munificent_frigates.append(mroot)

	if headless:
		return

	# 1. Turbolaser Bolt Pool (Republic Blue-Green Bow Salvos + Separatist Red Broadsides)
	var blue_mat := StandardMaterial3D.new()
	blue_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	blue_mat.albedo_color = Color(0.32, 0.94, 1.0)
	blue_mat.emission_enabled = true
	blue_mat.emission = Color(0.24, 0.90, 1.0)
	blue_mat.emission_energy_multiplier = 6.5

	var red_mat := StandardMaterial3D.new()
	red_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	red_mat.albedo_color = Color(1.0, 0.24, 0.16)
	red_mat.emission_enabled = true
	red_mat.emission = Color(1.0, 0.18, 0.12)
	red_mat.emission_energy_multiplier = 6.5

	var bolt_mesh := BoxMesh.new()
	bolt_mesh.size = Vector3(0.55, 0.55, 16.0)
	var bolt_pool_n := 8 if _is_quest_mobile else 18
	for i in bolt_pool_n:
		var mi := MeshInstance3D.new()
		mi.name = "SpaceTurbolaser_%d" % i
		mi.mesh = bolt_mesh
		mi.material_override = blue_mat if (i % 2 == 0) else red_mat
		mi.visible = false
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		vista_root.add_child(mi)
		_space_bolts.append({"node": mi, "vel": Vector3.ZERO, "life": 0.0, "blue_mat": blue_mat, "red_mat": red_mat})

	# 2. Distant Capital-Ship Flak Detonation Blooms (soft radial fiery ILM burst shader — zero flat circles!)
	var flak_sh := Shader.new()
	flak_sh.code = """
shader_type spatial;
render_mode blend_add, depth_draw_never, cull_disabled, unshaded;
uniform float alpha_fade : hint_range(0.0, 1.0) = 1.0;
void vertex() {
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(INV_VIEW_MATRIX[0], INV_VIEW_MATRIX[1], INV_VIEW_MATRIX[2], MODEL_MATRIX[3]);
	MODELVIEW_MATRIX = MODELVIEW_MATRIX * mat4(vec4(length(MODEL_MATRIX[0].xyz),0,0,0), vec4(0,length(MODEL_MATRIX[1].xyz),0,0), vec4(0,0,length(MODEL_MATRIX[2].xyz),0), vec4(0,0,0,1));
}
void fragment() {
	vec2 p = UV * 2.0 - 1.0;
	float r = length(p);
	float ang = atan(p.y, p.x);
	float rays = 0.72 + 0.28 * sin(ang * 7.0 + TIME * 4.0) * cos(ang * 5.0 - TIME * 3.0);
	float core = exp(-r * r * 14.0);
	float halo = exp(-r * r * 3.8) * rays;
	float mask = clamp(core * 1.4 + halo * 0.75, 0.0, 1.0) * smoothstep(1.0, 0.35, r);
	vec3 col = mix(vec3(1.0, 0.36, 0.08), vec3(1.0, 0.94, 0.72), clamp(core * 1.35, 0.0, 1.0));
	ALBEDO = col * (4.6 * mask);
	ALPHA = mask * alpha_fade;
}
"""
	var flak_mesh := QuadMesh.new()
	flak_mesh.size = Vector2(2.4, 2.4)
	var flak_pool_n := 3 if _is_quest_mobile else 6
	for i in flak_pool_n:
		var fmi := MeshInstance3D.new()
		fmi.name = "SpaceFlakBloom_%d" % i
		fmi.mesh = flak_mesh
		var fmat := ShaderMaterial.new()
		fmat.shader = flak_sh
		fmat.set_shader_parameter("alpha_fade", 1.0)
		fmi.material_override = fmat
		fmi.visible = false
		fmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		vista_root.add_child(fmi)
		_space_flaks.append({"node": fmi, "mat": fmat, "t": -1.0, "dur": 0.85, "max_r": 9.0})

	# 3. Orbiting / Streaking 3D Republic ARC-170 & LAAT/i Gunship Escort Flybys (both Battle & Explore!)
	var arc_pk := load(ARC170_GLB_PATH) as PackedScene if ResourceLoader.exists(ARC170_GLB_PATH) else null
	var laat_pk := load(LAAT_ESCORT_GLB_PATH) as PackedScene if ResourceLoader.exists(LAAT_ESCORT_GLB_PATH) else null
	var sf_mesh := BoxMesh.new()
	sf_mesh.size = Vector3(1.1, 0.35, 3.8)
	var sf_mat := StandardMaterial3D.new()
	sf_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	sf_mat.albedo_color = Color(0.68, 0.92, 1.0)
	sf_mat.emission_enabled = true
	sf_mat.emission = Color(0.45, 0.86, 1.0)
	sf_mat.emission_energy_multiplier = 4.2
	var eng_mesh := SphereMesh.new()
	eng_mesh.radius = 0.55
	eng_mesh.height = 1.1
	var sf_n := 4 if _is_quest_mobile else 6
	for i in sf_n:
		var craft_root := Node3D.new()
		craft_root.name = "SpaceStarfighter_%d" % i
		var use_laat := (i == 2 or i == 5) and laat_pk != null
		var chosen_pk := laat_pk if use_laat else arc_pk
		if chosen_pk != null:
			var cinst := chosen_pk.instantiate() as Node3D
			if cinst != null:
				cinst.scale = Vector3.ONE * (0.58 if use_laat else 0.72)
				for raw_gi: Variant in cinst.find_children("*", "GeometryInstance3D", true, false):
					if is_instance_valid(raw_gi) and raw_gi is GeometryInstance3D:
						(raw_gi as GeometryInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
				craft_root.add_child(cinst)
			# Subtle cyan ion-engine glow tail so starfighters stand out cleanly against deep space
			var eng := MeshInstance3D.new()
			eng.mesh = eng_mesh
			eng.material_override = sf_mat
			eng.position = Vector3(0.0, 0.8, 3.4)
			eng.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			craft_root.add_child(eng)
		else:
			var smi := MeshInstance3D.new()
			smi.mesh = sf_mesh
			smi.material_override = sf_mat
			smi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			craft_root.add_child(smi)
		vista_root.add_child(craft_root)
		var is_aft := (i >= sf_n / 2)
		_space_fighters.append({
			"node": craft_root,
			"is_aft": is_aft,
			"phase": float(i) * 1.15,
			"speed": (0.34 if is_battle else 0.16) + float(i % 3) * 0.06,
			"alt": 14.0 + float(i % 3) * 10.5,
			"dist_z": (92.0 + float(i % 3) * 26.0) if is_aft else (-115.0 - float(i % 3) * 28.0),
		})


func _fire_space_turbolaser(start_pos: Vector3, dir: Vector3, speed: float, is_republic_blue: bool, ttl: float = 1.65) -> void:
	for b in _space_bolts:
		if float(b["life"]) <= 0.0:
			var mi_raw: Variant = b.get("node", null)
			if not is_instance_valid(mi_raw):
				continue
			var mi := mi_raw as MeshInstance3D
			if mi == null:
				continue
			mi.global_position = start_pos
			mi.look_at(start_pos + dir, Vector3.UP)
			mi.material_override = b["blue_mat"] if is_republic_blue else b["red_mat"]
			mi.visible = true
			b["vel"] = dir.normalized() * speed
			b["life"] = ttl
			_space_salvos_fired += 1
			return


func _spawn_space_flak(world_pos: Vector3, max_radius: float = 8.5) -> void:
	for fl in _space_flaks:
		if float(fl["t"]) < 0.0:
			var mi_raw: Variant = fl.get("node", null)
			if not is_instance_valid(mi_raw):
				continue
			var mi := mi_raw as MeshInstance3D
			if mi == null:
				continue
			mi.global_position = world_pos
			mi.scale = Vector3.ONE * 0.8
			mi.visible = true
			fl["t"] = 0.0
			fl["dur"] = _rng.randf_range(0.65, 1.05)
			fl["max_r"] = max_radius
			return


func _tick_venator_space_battle(delta: float, is_battle: bool) -> void:
	# 0. Slow ominous orbital roll/heave on the 2 flanking CIS Munificent-Class Frigates
	for mi_idx in _munificent_frigates.size():
		var mf_raw: Variant = _munificent_frigates[mi_idx]
		if not is_instance_valid(mf_raw):
			continue
		var mf := mf_raw as Node3D
		if mf != null:
			mf.position.y = (16.0 if mi_idx == 0 else 18.0) + sin(_venator_time * 0.28 + float(mi_idx) * 2.1) * 1.8

	# 1. Always glide distant Republic 3D ARC-170 & LAAT/i squadrons across Bridge & Mag-Con sightlines
	for sf in _space_fighters:
		var mi_raw: Variant = sf.get("node", null)
		if not is_instance_valid(mi_raw):
			continue
		var mi := mi_raw as Node3D
		if mi == null:
			continue
		sf["phase"] = float(sf["phase"]) + delta * float(sf["speed"])
		var ph := float(sf["phase"])
		var x := sin(ph) * (115.0 if bool(sf["is_aft"]) else 135.0)
		var y := float(sf["alt"]) + cos(ph * 1.7) * 6.5
		var z := float(sf["dist_z"]) + cos(ph * 0.8) * 18.0
		var next_pos := Vector3(x, y, z)
		var delta_move := next_pos - mi.global_position
		mi.global_position = next_pos
		if delta_move.length_squared() > 0.001:
			mi.look_at(next_pos + delta_move.normalized(), Vector3.UP)

	# 2. Update active turbolaser bolts & flak explosions
	for b in _space_bolts:
		var life := float(b["life"])
		if life <= 0.0:
			continue
		life -= delta
		b["life"] = life
		var mi_raw: Variant = b.get("node", null)
		if not is_instance_valid(mi_raw):
			b["life"] = 0.0
			continue
		var mi := mi_raw as MeshInstance3D
		if mi == null:
			b["life"] = 0.0
			continue
		if life <= 0.0:
			mi.visible = false
		else:
			mi.global_position += (b["vel"] as Vector3) * delta

	for fl in _space_flaks:
		var ft := float(fl["t"])
		if ft < 0.0:
			continue
		ft += delta
		var dur := float(fl["dur"])
		var mi_raw: Variant = fl.get("node", null)
		if not is_instance_valid(mi_raw):
			fl["t"] = -1.0
			continue
		var mi := mi_raw as MeshInstance3D
		if mi == null:
			fl["t"] = -1.0
			continue
		if ft >= dur:
			fl["t"] = -1.0
			mi.visible = false
		else:
			fl["t"] = ft
			var u := ft / dur
			var r := lerpf(0.8, float(fl["max_r"]), sin(u * PI * 0.65))
			mi.scale = Vector3.ONE * r
			var fmat := fl["mat"] as ShaderMaterial
			if fmat != null:
				fmat.set_shader_parameter("alpha_fade", clampf(1.0 - u, 0.0, 1.0))

	if not is_battle:
		return

	# 3. Fire synchronized Bow DBY-827 heavy turbolaser salvos & Sister Venator broadsides
	var cadence_scale := lerpf(1.0, 0.48, _venator_escalation)
	_space_salvo_timer -= delta
	if _space_salvo_timer <= 0.0:
		_space_salvo_timer = _rng.randf_range(0.55, 1.25) * cadence_scale
		var roll := _rng.randf()
		if roll < 0.52:
			# Own Venator Bow DBY-827 Dual-Barrel Turret Salvo (visible right outside Command Bridge!)
			var tz_list := [-92.0, -122.0, -152.0, -182.0]
			var tz: float = tz_list[_rng.randi() % tz_list.size()]
			var side := -1.0 if _rng.randf() < 0.5 else 1.0
			var t_frac := (-63.5 - tz) / (238.0 - 63.5)
			var ty := 4.95 * (1.0 - t_frac) + 2.35 * t_frac + 2.95
			var hw := 34.0 * (1.0 - t_frac) + 5.6 * t_frac
			var tx := side * hw * 0.72
			var aim_dir := Vector3(-side * _rng.randf_range(0.18, 0.42), _rng.randf_range(0.10, 0.34), -1.0).normalized()
			_fire_space_turbolaser(Vector3(tx - 0.7, ty, tz - 5.5), aim_dir, 260.0, true, 1.35)
			_fire_space_turbolaser(Vector3(tx + 0.7, ty, tz - 5.5), aim_dir, 260.0, true, 1.35)
		elif roll < 0.80:
			# Separatist Munificent-Class CIS Frigate Crimson Broadside vs Sister Venator Return Fire!
			var from_port := _rng.randf() < 0.5
			var origin := Vector3(-104.0, 18.0, -236.0) if from_port else Vector3(98.0, 29.0, -236.0)
			var aim := Vector3(1.0 if from_port else -1.0, _rng.randf_range(-0.18, 0.22), _rng.randf_range(0.10, 0.42)).normalized()
			_fire_space_turbolaser(origin + Vector3(0.0, _rng.randf_range(-3.0, 4.0), 0.0), aim, 235.0, not from_port, 1.65)
		else:
			# Aft Mag-Con Shield Orbital Exchange (CIS Munificent Frigate firing crimson bolts at Aft Hull)
			var aft_origin := Vector3(96.0, 19.0, 218.0)
			var aft_dir := Vector3(_rng.randf_range(-1.0, -0.45), _rng.randf_range(-0.18, 0.16), _rng.randf_range(-0.55, -0.15)).normalized()
			_fire_space_turbolaser(aft_origin, aft_dir, 225.0, _rng.randf() < 0.35, 1.65)

	# 4. Distant Flak Explosions
	_space_flak_timer -= delta
	if _space_flak_timer <= 0.0:
		_space_flak_timer = _rng.randf_range(1.1, 2.4) * cadence_scale
		if _rng.randf() < 0.65:
			_spawn_space_flak(Vector3(_rng.randf_range(-120.0, 120.0), _rng.randf_range(12.0, 56.0), _rng.randf_range(-260.0, -125.0)), _rng.randf_range(5.5, 12.5))
		else:
			_spawn_space_flak(Vector3(_rng.randf_range(-85.0, 95.0), _rng.randf_range(10.0, 52.0), _rng.randf_range(115.0, 235.0)), _rng.randf_range(6.0, 13.0))

	# 5. Subtle Capital-Ship Hull Impact Rumble (Battle mode only; respects reduced_camera_shake!)
	_space_hull_rumble_timer -= delta
	if _space_hull_rumble_timer <= 0.0:
		_space_hull_rumble_timer = _rng.randf_range(15.0, 24.0) * lerpf(1.0, 0.68, _venator_escalation)
		if DisplayServer.get_name() != "headless":
			# Dedicated capital-ship hull groan (no 0.34 infrasound pitch hack on force_push_release).
			if AudioManager.has_sfx("venator_hull_groan"):
				AudioManager.play_2d("venator_hull_groan", -17.0, _rng.randf_range(0.94, 1.04))
			else:
				AudioManager.play_2d("thermal_detonator_explode", -30.0, 0.88)
			if is_instance_valid(_player_node):
				var crig_raw: Variant = _player_node.get("camera_rig")
				if is_instance_valid(crig_raw) and crig_raw.has_method("add_shake"):
					crig_raw.call("add_shake", 0.13 + _venator_escalation * 0.06)


## Package 3: Subtle Deck Grate / Reactor Coolant Steam Plumes & Battle-Only Surface Wear Decals!
func _spawn_venator_steam_and_decals(headless: bool, is_battle: bool) -> void:
	if headless:
		return
	# 1. Rising Coolant & Grate Steam Wisps (soft radial vapor shader — zero square quad edges!)
	var steam_positions := [
		Vector3(-9.0, 0.08, 12.0),
		Vector3( 9.0, 0.08, -10.0),
		Vector3(41.5, 0.08, -7.5),
		Vector3(50.5, 0.08,  7.5),
	]
	var max_steam := 2 if _is_quest_mobile else steam_positions.size()
	var steam_sh := Shader.new()
	steam_sh.code = """
shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, unshaded;
void vertex() {
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(INV_VIEW_MATRIX[0], INV_VIEW_MATRIX[1], INV_VIEW_MATRIX[2], MODEL_MATRIX[3]);
	MODELVIEW_MATRIX = MODELVIEW_MATRIX * mat4(vec4(length(MODEL_MATRIX[0].xyz),0,0,0), vec4(0,length(MODEL_MATRIX[1].xyz),0,0), vec4(0,0,length(MODEL_MATRIX[2].xyz),0), vec4(0,0,0,1));
}
void fragment() {
	float d = length(UV - vec2(0.5)) * 2.0;
	float soft = exp(-d * d * 4.5) * smoothstep(1.0, 0.25, d);
	ALBEDO = vec3(0.72, 0.86, 0.96);
	ALPHA = soft * 0.14;
}
"""
	var smat := ShaderMaterial.new()
	smat.shader = steam_sh
	var qm := QuadMesh.new()
	qm.size = Vector2(1.55, 1.55)
	qm.material = smat
	for i in max_steam:
		var st := GPUParticles3D.new()
		st.name = "VenatorCoolantSteam_%d" % i
		st.amount = 6 if _is_quest_mobile else 12
		st.lifetime = 3.2
		st.preprocess = 1.5
		st.position = steam_positions[i]
		st.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var pm := ParticleProcessMaterial.new()
		pm.direction = Vector3(0.0, 1.0, 0.0)
		pm.spread = 20.0
		pm.initial_velocity_min = 0.55
		pm.initial_velocity_max = 1.15
		pm.gravity = Vector3(0.0, 0.18, 0.0)
		pm.scale_min = 0.75
		pm.scale_max = 1.65
		st.process_material = pm
		st.draw_pass_1 = qm
		_venator_root.add_child(st)
		_venator_steam_count += 1

	# 2. Procedural PBR Surface Wear Decals (Hangar Hydraulic Oil Sheen + Battle-Only Blaster Scorches!)
	_ensure_v1300_decal_textures()
	var decal_root := Node3D.new()
	decal_root.name = "VenatorSurfaceDecals"
	_venator_root.add_child(decal_root)

	# 6 Subtle Hangar Hydraulic Oil-Sheen Patches near parked LAATs & Eta-2s (Explore + Battle)
	var oil_specs := [
		{"pos": Vector3(-13.8, 0.02,  4.8), "sz": Vector3(3.4, 0.5, 2.8), "yaw": 0.4},
		{"pos": Vector3( 13.8, 0.02,  6.2), "sz": Vector3(3.6, 0.5, 2.9), "yaw": -0.6},
		{"pos": Vector3(-12.2, 0.02, -7.4), "sz": Vector3(2.4, 0.5, 2.1), "yaw": 0.9},
		{"pos": Vector3( 12.2, 0.02, -7.4), "sz": Vector3(2.4, 0.5, 2.1), "yaw": -0.8},
		{"pos": Vector3(-13.2, 0.02, 16.5), "sz": Vector3(2.6, 0.5, 2.2), "yaw": 1.2},
		{"pos": Vector3( 13.6, 0.02, 17.2), "sz": Vector3(2.6, 0.5, 2.2), "yaw": -1.1},
	]
	for i in oil_specs.size():
		var sp: Dictionary = oil_specs[i]
		var d := Decal.new()
		d.name = "HangarOilSheen_%d" % i
		d.position = sp["pos"] as Vector3
		d.size = sp["sz"] as Vector3
		d.rotation.y = float(sp["yaw"])
		d.texture_albedo = _v1300_wet_albedo_tex
		d.texture_orm = _v1300_wet_orm_tex
		d.albedo_mix = 0.46
		d.upper_fade = 0.22
		d.lower_fade = 0.22
		d.cull_mask = 1
		decal_root.add_child(d)
		_venator_decal_count += 1

	# 10 Battle-Only Scorch / Charred Combat Marks (omitted in pristine Explore mode!)
	if not is_battle:
		return
	var scorch_specs := [
		{"pos": Vector3( -3.5, 0.02, 11.5), "sz": Vector3(3.6, 0.5, 3.2), "yaw": 0.3},
		{"pos": Vector3(  4.2, 0.02,  8.5), "sz": Vector3(3.4, 0.5, 3.0), "yaw": -0.7},
		{"pos": Vector3(  0.0, 0.02, -6.5), "sz": Vector3(4.0, 0.5, 3.5), "yaw": 1.0},
		{"pos": Vector3( -5.2, 0.02,-14.0), "sz": Vector3(3.2, 0.5, 2.8), "yaw": -0.4},
		{"pos": Vector3( 36.5, 0.02,  1.2), "sz": Vector3(3.5, 0.5, 3.1), "yaw": 0.6},
		{"pos": Vector3( 53.5, 0.02, -3.4), "sz": Vector3(3.2, 0.5, 2.9), "yaw": -1.2},
		{"pos": Vector3(-37.0, 0.02,  0.2), "sz": Vector3(3.0, 0.5, 2.6), "yaw": 0.2},
		{"pos": Vector3(-46.5, 0.02, -4.0), "sz": Vector3(2.8, 0.5, 2.8), "yaw": 0.8},
		{"pos": Vector3(  0.0, 5.42,-44.0), "sz": Vector3(3.1, 0.5, 2.7), "yaw": -0.2},
		{"pos": Vector3(  0.0, 5.42,-51.5), "sz": Vector3(2.9, 0.5, 2.5), "yaw": 0.5},
	]
	for i in scorch_specs.size():
		var sp: Dictionary = scorch_specs[i]
		var d := Decal.new()
		d.name = "VenatorBattleScorch_%d" % i
		d.position = sp["pos"] as Vector3
		d.size = sp["sz"] as Vector3
		d.rotation.y = float(sp["yaw"])
		d.texture_albedo = _v1300_ash_albedo_tex
		d.texture_orm = _v1300_ash_orm_tex
		d.albedo_mix = 0.68
		d.upper_fade = 0.22
		d.lower_fade = 0.22
		d.cull_mask = 1
		decal_root.add_child(d)
		_venator_battle_decal_count += 1
		_venator_decal_count += 1


## Package 4 + v2.0.0: Balanced Multi-Wing Express Repulsorlift Columns lifting fighters smoothly
## from Y = 0 decks onto Y = 5.40 m Bridge Gallery, East Hangar Catwalk & Hyperdrive Reactor Gallery!
func _spawn_venator_repulsorlift(headless: bool) -> void:
	_repulsorlift_entries.clear()
	_repulsorlift_rings.clear()

	var base_mat: StandardMaterial3D = null
	var rim_mat: StandardMaterial3D = null
	var col_mat: ShaderMaterial = null
	var ring_mat: StandardMaterial3D = null
	var pcyl: CylinderMesh = null
	var trim_tor: TorusMesh = null
	var bcyl: CylinderMesh = null
	var rmesh: TorusMesh = null

	if not headless:
		base_mat = StandardMaterial3D.new()
		base_mat.albedo_color = Color(0.18, 0.22, 0.26)
		base_mat.metallic = 0.85
		base_mat.roughness = 0.32
		rim_mat = StandardMaterial3D.new()
		rim_mat.albedo_color = Color(0.11, 0.14, 0.18)
		rim_mat.metallic = 0.88
		rim_mat.roughness = 0.28

		pcyl = CylinderMesh.new()
		pcyl.top_radius = 1.48
		pcyl.bottom_radius = 1.68
		pcyl.height = 0.14
		pcyl.radial_segments = 28

		trim_tor = TorusMesh.new()
		trim_tor.inner_radius = 1.36
		trim_tor.outer_radius = 1.56
		trim_tor.rings = 32
		trim_tor.ring_segments = 12

		var col_sh := Shader.new()
		col_sh.code = """
shader_type spatial;
render_mode blend_add, depth_draw_never, cull_disabled, unshaded;
void fragment() {
	float v_fade = smoothstep(0.0, 0.18, UV.y) * smoothstep(1.0, 0.68, UV.y);
	float fres = pow(1.0 - abs(dot(normalize(NORMAL), normalize(VIEW))), 1.6);
	float streak = 0.72 + 0.28 * sin(UV.y * 36.0 + TIME * 9.0);
	ALBEDO = vec3(0.20, 0.86, 1.0) * (1.25 * streak);
	ALPHA = clamp((0.06 + 0.16 * fres) * v_fade * streak, 0.0, 0.26);
}
"""
		col_mat = ShaderMaterial.new()
		col_mat.shader = col_sh

		bcyl = CylinderMesh.new()
		bcyl.top_radius = 1.28
		bcyl.bottom_radius = 1.32
		bcyl.height = 6.5
		bcyl.radial_segments = 28
		bcyl.cap_top = false
		bcyl.cap_bottom = false

		ring_mat = StandardMaterial3D.new()
		ring_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		ring_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		ring_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		ring_mat.albedo_color = Color(0.32, 0.92, 1.0, 0.72)
		ring_mat.emission_enabled = true
		ring_mat.emission = Color(0.24, 0.88, 1.0)
		ring_mat.emission_energy_multiplier = 3.2

		rmesh = TorusMesh.new()
		rmesh.inner_radius = 1.24
		rmesh.outer_radius = 1.34
		rmesh.rings = 32
		rmesh.ring_segments = 10

	for l_idx in VENATOR_REPULSORLIFTS.size():
		var spec: Dictionary = VENATOR_REPULSORLIFTS[l_idx]
		var lift_pos: Vector3 = spec["pos"] as Vector3
		var lift_root := Node3D.new()
		lift_root.name = str(spec["name"])
		lift_root.position = lift_pos
		lift_root.add_to_group("venator_repulsorlift")
		_venator_root.add_child(lift_root)

		var local_rings: Array = []
		if not headless:
			var pad := MeshInstance3D.new()
			pad.mesh = pcyl
			pad.material_override = base_mat
			pad.position = Vector3(0.0, 0.07, 0.0)
			lift_root.add_child(pad)

			var collar := MeshInstance3D.new()
			collar.mesh = trim_tor
			collar.material_override = rim_mat
			collar.position = Vector3(0.0, 0.14, 0.0)
			lift_root.add_child(collar)

			var beam := MeshInstance3D.new()
			beam.mesh = bcyl
			beam.material_override = col_mat
			beam.position = Vector3(0.0, 3.35, 0.0)
			beam.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			lift_root.add_child(beam)

			for i in 4:
				var rmi := MeshInstance3D.new()
				rmi.mesh = rmesh
				rmi.material_override = ring_mat
				rmi.position = Vector3(0.0, 0.25 + float(i) * 1.35, 0.0)
				rmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
				lift_root.add_child(rmi)
				_repulsorlift_rings.append(rmi)
				local_rings.append(rmi)

			var lift_light := OmniLight3D.new()
			lift_light.light_color = spec["col"] as Color
			lift_light.light_energy = 2.2
			lift_light.omni_range = 6.5
			lift_light.shadow_enabled = false
			lift_light.position = Vector3(0.0, 1.4, 0.0)
			lift_root.add_child(lift_light)

		_repulsorlift_entries.append({
			"node": lift_root,
			"pos": lift_pos,
			"top_y": float(spec["top_y"]),
			"radius": float(spec["radius"]),
			"eject_vel": spec["eject_vel"] as Vector3,
			"rings": local_rings,
			"phase": float(l_idx) * 0.75,
		})


func _tick_venator_repulsorlift(delta: float) -> void:
	for entry in _repulsorlift_entries:
		var rings_arr: Array = entry["rings"] as Array
		var ph := float(entry["phase"])
		for i in rings_arr.size():
			var rmi_raw: Variant = rings_arr[i]
			if not is_instance_valid(rmi_raw):
				continue
			var rmi := rmi_raw as MeshInstance3D
			if rmi != null:
				var y := fmod(_venator_time * 2.6 + ph + float(i) * 1.55, 6.2)
				rmi.position.y = 0.16 + y

	for group_key in ["_jedi_nodes", "_trooper_nodes"]:
		var arr: Variant = get(group_key)
		if not (arr is Array):
			continue
		for raw_u: Variant in (arr as Array):
			if not is_instance_valid(raw_u):
				continue
			var ch := raw_u as CharacterBody3D
			if ch == null or (ch.get("is_dead") == true):
				continue
			var pos := ch.global_position
			if pos.y < -0.25 or pos.y > 7.0:
				continue
			for entry in _repulsorlift_entries:
				var base_p: Vector3 = entry["pos"] as Vector3
				var top_y := float(entry["top_y"])
				var rad := float(entry["radius"])
				if pos.y > top_y + 0.45:
					continue
				var dx := pos.x - base_p.x
				var dz := pos.z - base_p.z
				if dx * dx + dz * dz <= rad * rad:
					if pos.y < top_y:
						ch.velocity.y = maxf(ch.velocity.y, 9.6)
						ch.global_position.y = minf(top_y + 0.12, pos.y + 9.6 * delta)
						_repulsorlift_active_count += 1
					if ch.global_position.y >= top_y - 0.35:
						var eject: Vector3 = entry["eject_vel"] as Vector3
						if eject.x < -0.1:
							ch.velocity.x = minf(ch.velocity.x, eject.x)
						elif eject.x > 0.1:
							ch.velocity.x = maxf(ch.velocity.x, eject.x)
						if eject.z < -0.1:
							ch.velocity.z = minf(ch.velocity.z, eject.z)
						elif eject.z > 0.1:
							ch.velocity.z = maxf(ch.velocity.z, eject.z)
					break


func _spawn_venator_lighting(headless: bool, is_battle: bool) -> void:
	if headless:
		return
	var lights_root := Node3D.new()
	lights_root.name = "VenatorArchitecturalLights"
	_venator_root.add_child(lights_root)

	# 1. Hero Shadow-Casting Overhead SpotLights (budgeted <= 3 desktop / 0 shadows Quest 3)
	var hero_specs := [
		{"pos": Vector3(0.0, 20.5, 2.0),    "target": Vector3(0.0, 0.0, 2.0),     "col": Color(0.84, 0.91, 1.0), "energy": 6.5, "range": 38.0, "angle": 56.0},
		{"pos": Vector3(46.0, 18.2, 0.0),   "target": Vector3(46.0, 2.0, 0.0),    "col": Color(0.32, 0.80, 1.0), "energy": 6.2, "range": 34.0, "angle": 54.0},
		{"pos": Vector3(0.0, 13.4, -48.0),  "target": Vector3(0.0, 5.2, -52.0),   "col": Color(0.76, 0.88, 1.0), "energy": 5.0, "range": 26.0, "angle": 54.0},
	]
	for idx in hero_specs.size():
		var hs: Dictionary = hero_specs[idx]
		var sp := SpotLight3D.new()
		sp.name = "VenatorHeroSpot_%d" % idx
		sp.light_color = hs["col"] as Color
		sp.light_energy = float(hs["energy"])
		sp.spot_range = float(hs["range"])
		sp.spot_angle = float(hs["angle"])
		sp.spot_attenuation = 1.15
		sp.shadow_enabled = not _is_quest_mobile
		lights_root.add_child(sp)
		sp.global_position = hs["pos"] as Vector3
		sp.look_at(hs["target"] as Vector3, Vector3.FORWARD)
		_hero_spots.append(sp)

	# 2. Architectural Fill & Feature Lights (shadowless for silky FPS across all 4 interior wings)
	var omni_specs := [
		# Main Hangar Bay cool steel deck bounce + cyan Mag-Con shield spill
		{"pos": Vector3(-16.0, 11.0, -8.0),  "col": Color(0.80, 0.88, 1.0),  "energy": 3.4, "range": 26.0},
		{"pos": Vector3( 16.0, 11.0, -8.0),  "col": Color(0.80, 0.88, 1.0),  "energy": 3.4, "range": 26.0},
		{"pos": Vector3(-16.0, 11.0, 12.0),  "col": Color(0.76, 0.88, 1.0),  "energy": 3.2, "range": 26.0},
		{"pos": Vector3( 16.0, 11.0, 12.0),  "col": Color(0.76, 0.88, 1.0),  "energy": 3.2, "range": 26.0},
		{"pos": Vector3(  0.0,  9.5, 22.5),  "col": Color(0.24, 0.78, 1.0),  "energy": 4.8, "range": 28.0},
		{"pos": Vector3(  0.0,  9.2, -22.0), "col": Color(0.88, 0.90, 0.96), "energy": 3.0, "range": 22.0},
		# Command Bridge twin crew pits + holographic table glow + walkway architectural fill
		{"pos": Vector3(  0.0,  8.2, -56.5), "col": Color(0.28, 0.84, 1.0),  "energy": 4.2, "range": 18.0},
		{"pos": Vector3(  0.0,  9.8, -46.0), "col": Color(0.86, 0.90, 0.98), "energy": 3.0, "range": 22.0},
		{"pos": Vector3( -9.5,  6.8, -46.0), "col": Color(0.36, 0.78, 1.0),  "energy": 3.6, "range": 17.0},
		{"pos": Vector3(  9.5,  6.8, -46.0), "col": Color(0.36, 0.78, 1.0),  "energy": 3.6, "range": 17.0},
		{"pos": Vector3(  0.0,  8.5, -31.0), "col": Color(0.85, 0.86, 0.92), "energy": 2.8, "range": 16.0},
		# Hyperdrive Reactor Hall dramatic Cherenkov blue-cyan core & perimeter catwalks
		{"pos": Vector3( 46.0,  3.2,   0.0), "col": Color(0.20, 0.82, 1.0),  "energy": 6.2, "range": 26.0, "reactor": true},
		{"pos": Vector3( 46.0,  9.4,   0.0), "col": Color(0.24, 0.86, 1.0),  "energy": 5.8, "range": 26.0, "reactor": true},
		{"pos": Vector3( 34.0,  8.2, -13.0), "col": Color(0.70, 0.84, 1.0),  "energy": 2.4, "range": 18.0},
		{"pos": Vector3( 58.0,  8.2,  13.0), "col": Color(0.70, 0.84, 1.0),  "energy": 2.4, "range": 18.0},
		# Angled Gunmetal Corridors, Clone Medbay (aqua), Detention Block (crimson laser cells)
		{"pos": Vector3(-37.0,  3.8,   0.0), "col": Color(0.92, 0.90, 0.86), "energy": 2.4, "range": 15.0},
		{"pos": Vector3(-46.0,  3.8, -12.0), "col": Color(0.90, 0.88, 0.86), "energy": 2.4, "range": 16.0},
		{"pos": Vector3(-46.0,  3.8,  10.0), "col": Color(0.90, 0.86, 0.84), "energy": 2.2, "range": 15.0},
		{"pos": Vector3(-32.0,  3.8, -30.0), "col": Color(0.88, 0.86, 0.84), "energy": 2.3, "range": 16.0},
		{"pos": Vector3(-55.5,  3.6, -10.0), "col": Color(0.32, 0.88, 0.96), "energy": 3.8, "range": 16.0},
		{"pos": Vector3(-55.5,  3.6,  12.0), "col": Color(1.00, 0.16, 0.14), "energy": 3.4, "range": 15.0},
	]
	for idx in omni_specs.size():
		var os: Dictionary = omni_specs[idx]
		var om := OmniLight3D.new()
		om.name = "VenatorLight_%d" % idx
		om.light_color = os["col"] as Color
		om.light_energy = float(os["energy"])
		om.omni_range = float(os["range"])
		om.omni_attenuation = 1.25
		om.shadow_enabled = false
		om.position = os["pos"] as Vector3
		lights_root.add_child(om)
		_arch_lights.append(om)
		if bool(os.get("reactor", false)):
			_reactor_core_lights.append(om)

	# 3. Order 66 Crimson Emergency Alert Rotating Beacons (Battle/Siege only; pristine Explore stays calm!)
	if is_battle and not _is_quest_mobile:
		for st_pos in [Vector3(0.0, 12.6, -39.0), Vector3(-46.0, 4.3, 0.0), Vector3(0.0, 18.8, -22.0)]:
			var st := SpotLight3D.new()
			st.light_color = Color(1.0, 0.14, 0.10)
			st.light_energy = 4.2
			st.spot_range = 24.0
			st.spot_angle = 36.0
			st.shadow_enabled = false
			st.position = st_pos
			st.rotation_degrees = Vector3(-32.0, 0.0, 0.0)
			lights_root.add_child(st)
			_alert_strobes.append(st)


func _setup_venator_reflection_probes(headless: bool) -> void:
	_venator_reflection_probes = 0
	if headless or _is_quest_mobile:
		return
	var specs := [
		{"name": "RP_VenatorHangar",   "pos": Vector3(0.0, 10.5, 0.0),    "size": Vector3(58.0, 23.0, 54.0)},
		{"name": "RP_VenatorBridge",   "pos": Vector3(0.0, 9.2, -46.0),   "size": Vector3(38.0, 14.0, 38.0)},
		{"name": "RP_VenatorReactor",  "pos": Vector3(46.0, 10.0, 0.0),   "size": Vector3(38.0, 22.0, 46.0)},
		{"name": "RP_VenatorCorridor", "pos": Vector3(-44.0, 4.2, -4.0),  "size": Vector3(36.0, 10.0, 58.0)},
		{"name": "RP_VenatorMedbay",   "pos": Vector3(-55.5, 3.2, -10.0), "size": Vector3(16.0, 7.0, 18.0)},
		{"name": "RP_VenatorBrig",     "pos": Vector3(-55.5, 3.2, 12.0),  "size": Vector3(16.0, 7.0, 18.0)},
	]
	for sp in specs:
		var rp := ReflectionProbe.new()
		rp.name = str(sp["name"])
		rp.position = sp["pos"] as Vector3
		rp.size = sp["size"] as Vector3
		rp.interior = true
		rp.box_projection = true
		rp.intensity = 0.88
		rp.blend_distance = 3.0
		rp.enable_shadows = false
		rp.ambient_mode = ReflectionProbe.AMBIENT_ENVIRONMENT
		rp.update_mode = ReflectionProbe.UPDATE_ONCE
		_venator_root.add_child(rp)
		_venator_reflection_probes += 1


func _setup_ambient_audio() -> void:
	if DisplayServer.get_name() == "headless":
		return
	# Dedicated reactor hum stem (AudioManager falls back to saber_hum_deep until imported); no 0.62 pitch hack.
	var has_reactor := AudioManager.has_sfx("venator_reactor_hum")
	var reactor_hum := AudioManager.create_looping_player_3d("venator_reactor_hum", _venator_root, -12.0, 12.0, 44.0)
	if reactor_hum != null:
		reactor_hum.position = Vector3(46.0, 4.5, 0.0)
		reactor_hum.pitch_scale = 1.0 if has_reactor else 0.9
		reactor_hum.play()
	# Command Bridge stereo bed replaces the 0.54-pitched saber_hum_deep hull drone.
	var bridge_bed: AudioStreamPlayer = null
	if AudioManager.has_sfx("ambient_venator_bridge_stereo"):
		bridge_bed = AudioManager.create_looping_player_2d("ambient_venator_bridge_stereo", self, -19.0)
	else:
		bridge_bed = AudioManager.create_looping_player_2d("saber_hum_deep", self, -30.0)
		if bridge_bed != null:
			bridge_bed.bus = "SFX_Loops"
			bridge_bed.pitch_scale = 0.9
	if bridge_bed != null:
		var len_s := bridge_bed.stream.get_length() if bridge_bed.stream != null else 0.0
		bridge_bed.play(_rng.randf_range(0.0, maxf(0.0, len_s - 0.05)))
		_ambient_players.append(bridge_bed)


func _setup_venator_acoustic_zones() -> void:
	# v2.2.0: metallic Venator reverb (room 0.50 / damping 0.35 / 24 ms predelay) + tight early reflections.
	if AudioManager != null and AudioManager.has_method("set_reverb_preset"):
		AudioManager.set_reverb_preset("venator")
	var zone_root := _get_or_create_node("AcousticZones", Node3D) as Node3D
	if zone_root.get_child_count() > 0:
		return
	var specs := [
		{"name": "AcousticZone_VenatorHangar",   "center": Vector3(0.0, 11.0, 0.0),    "size": Vector3(56.0, 24.0, 52.0), "bus": "SFX_Cathedral_Hall", "amount": 0.28, "uniformity": 0.12},
		{"name": "AcousticZone_VenatorBridge",   "center": Vector3(0.0, 9.0, -45.0),   "size": Vector3(36.0, 14.0, 38.0), "bus": "SFX_Cloister",       "amount": 0.24, "uniformity": 0.12},
		{"name": "AcousticZone_VenatorReactor",  "center": Vector3(46.0, 10.0, 0.0),   "size": Vector3(36.0, 22.0, 44.0), "bus": "SFX_Cathedral_Hall", "amount": 0.30, "uniformity": 0.12},
		{"name": "AcousticZone_VenatorCorridor", "center": Vector3(-44.0, 5.0, -5.0),  "size": Vector3(44.0, 12.0, 58.0), "bus": "SFX_Cloister",       "amount": 0.26, "uniformity": 0.12},
	]
	for spec in specs:
		var area := Area3D.new()
		area.name = str(spec["name"])
		area.position = spec["center"] as Vector3
		area.monitoring = false
		area.monitorable = true
		area.collision_layer = AudioManager.REVERB_AREA_LAYER
		area.collision_mask = 0
		area.audio_bus_override = false
		area.reverb_bus_enabled = true
		area.reverb_bus_name = str(spec["bus"])
		area.reverb_bus_amount = float(spec["amount"])
		area.reverb_bus_uniformity = float(spec["uniformity"])
		var col := CollisionShape3D.new()
		var box := BoxShape3D.new()
		box.size = spec["size"] as Vector3
		col.shape = box
		area.add_child(col)
		zone_root.add_child(area)


func _tick_cinematic_intro(delta: float) -> void:
	if not _intro_active or _intro_cam == null or not is_instance_valid(_intro_cam):
		return
	_intro_t += delta
	var u := clampf(_intro_t / _intro_duration, 0.0, 1.0)
	var ease_u := u * u * (3.0 - 2.0 * u)
	# Sweeps smoothly from orbital space straight through the glowing cyan Mag-Con Shield (Z = +25.85)
	# into the Venator Main Starfighter Hangar Bay without clipping any bulkhead ribs!
	var p0 := Vector3(9.5, 9.2, 46.0)
	var p1 := Vector3(-4.5, 6.8, 19.0)
	var p2 := Vector3(0.0, 3.6, 6.0)
	var look_target := Vector3(0.0, 4.2, -12.0)
	if is_instance_valid(_player_node):
		p2 = _player_node.global_position + Vector3(0.0, 2.2, 4.2)
		look_target = _player_node.global_position + Vector3(0.0, 1.4, 0.0)
	var q0 := p0.lerp(p1, ease_u)
	var q1 := p1.lerp(p2, ease_u)
	var cam_pos := q0.lerp(q1, ease_u)
	_intro_cam.global_position = cam_pos
	if cam_pos.distance_squared_to(look_target) > 0.01:
		_intro_cam.look_at(look_target, Vector3.UP)
	if u >= 1.0:
		_stop_cinematic_intro()


## Package 4: Dynamic 3-Phase Venator Order 66 Escalation (0.0 Explore -> 1.0 Bridge Lockdown)
func _compute_venator_escalation_target() -> float:
	if GameConfig.is_explore_mode() or GameConfig.is_sandbox_mode():
		return 0.0
	if MatchManager.is_knightfall:
		match MatchManager.knightfall_phase:
			0:
				return 0.25 + MatchManager.knightfall_progress * 0.22
			1:
				return 0.62 + MatchManager.knightfall_progress * 0.22
			_:
				return 1.0
	var kill_frac := clampf(float(MatchManager.trooper_kills) / maxf(1.0, float(MatchManager.kill_target)), 0.0, 1.0)
	var ls_bonus := float(MatchManager.get_jedi_last_stand_tier()) * 0.24
	return clampf(0.22 + kill_frac * 0.58 + ls_bonus, 0.22, 1.0)


func _animate_level_specific(delta: float) -> void:
	_venator_time += delta
	var is_battle := not GameConfig.is_explore_mode()
	var target_esc := _compute_venator_escalation_target()
	_venator_escalation = lerpf(_venator_escalation, target_esc, clampf(delta * 1.4, 0.0, 1.0))

	# 1. Pulsing Cherenkov Hyperdrive Reactor core lighting (overdrives with Order 66 escalation!)
	var pulse_speed := 3.1 + _venator_escalation * 2.4
	var pulse_amp := 0.65 + _venator_escalation * 0.95
	for i in _reactor_core_lights.size():
		var rl_raw: Variant = _reactor_core_lights[i]
		if not is_instance_valid(rl_raw):
			continue
		var rl := rl_raw as OmniLight3D
		if rl != null:
			var base_e := (6.2 if i == 0 else 5.8) + _venator_escalation * 1.1
			rl.light_energy = base_e + sin(_venator_time * pulse_speed + float(i) * 1.4) * pulse_amp

	# 2. Rotating 3D Venator Command Bridge Fleet Hologram + Force-spin & Saber-glitch decay
	_bridge_holo_spin_boost = maxf(0.0, _bridge_holo_spin_boost - delta * 2.2)
	_bridge_holo_glitch_timer = maxf(0.0, _bridge_holo_glitch_timer - delta)
	if _bridge_holo_root != null and is_instance_valid(_bridge_holo_root):
		_bridge_holo_root.rotate_y(delta * (0.36 + _bridge_holo_spin_boost))
	for sm in _bridge_holo_mats:
		sm.set_shader_parameter("spin_boost", clampf(_bridge_holo_spin_boost / 4.5, 0.0, 1.0))
		sm.set_shader_parameter("glitch_intensity", clampf(_bridge_holo_glitch_timer, 0.0, 1.0))

	# 3. Rotating Crimson Order 66 Alert Strobes (accelerate & intensify with Phase 2/3 Bridge Lockdown!)
	var strobe_speed := 2.2 + _venator_escalation * 3.0
	var strobe_energy := 3.2 + _venator_escalation * 3.6
	for i in _alert_strobes.size():
		var st_raw: Variant = _alert_strobes[i]
		if not is_instance_valid(st_raw):
			continue
		var st := st_raw as SpotLight3D
		if st != null:
			st.rotate_y(delta * strobe_speed * (1.0 if (i % 2 == 0) else -1.0))
			st.light_energy = strobe_energy

	# 4. Overhead Hangar Ceiling Crane Trolley smooth glide along Hangar center bay rails
	if _crane_trolley != null and is_instance_valid(_crane_trolley):
		_crane_trolley.position.z = 1.0 + sin(_venator_time * 0.16) * 5.2

	# 5. Subtle standby cockpit avionics pulse on parked Eta-2 Jedi Interceptors
	for i in _eta2_cockpit_lights.size():
		var el_raw: Variant = _eta2_cockpit_lights[i]
		if not is_instance_valid(el_raw):
			continue
		var el := el_raw as OmniLight3D
		if el != null:
			el.light_energy = 1.05 + sin(_venator_time * 2.4 + float(i) * 1.3) * 0.25

	# 6. Live Space Battle + Express Repulsorlift + R2 Astromech audio
	_tick_venator_space_battle(delta, is_battle)
	_tick_venator_repulsorlift(delta)
	_tick_astromech_audio(delta)


func _spawn_parked_explore_laat() -> void:
	# venator_layout.json already parks two full LAAT/i Gunships cleanly on the Port & Starboard
	# Hangar bays (-14.2, 0, 4.5) and (+14.2, 0, 6.5) — skip extra spawn to avoid overlapping Eta-2s!
	for ship in _hangar_ships:
		if str((ship as Dictionary).get("model", "")) == "laat_gunship":
			return
	if _laat_script == null or not is_instance_valid(_laat_root):
		return
	var parked_raw: Variant = _laat_script.new()
	var parked: Node3D = parked_raw as Node3D if is_instance_valid(parked_raw) else null
	if parked == null:
		return
	parked.name = "LAAT_ParkedShowcase"
	_laat_root.add_child(parked)
	if parked.has_method("configure_parked_showcase"):
		parked.call("configure_parked_showcase", Vector3(-14.2, 0.0, 4.5), deg_to_rad(24.0), _is_quest_mobile)
	_active_laats.append(parked)


func _load_layout_data() -> void:
	super._load_layout_data()
	if _explore_npcs.is_empty():
		_explore_npcs = [
			{"id": "venator_bridge_master",   "team": "jedi",    "pos": [0.0, 5.4, -52.5],  "yaw_deg": 0.0,    "body": "male",     "head": "human_male_a", "saber_ignited": false},
			{"id": "venator_reactor_knight",  "team": "jedi",    "pos": [36.5, 0.0, -1.5],  "yaw_deg": 90.0,   "body": "female",   "head": "togruta",      "saber_ignited": false},
			{"id": "venator_medbay_guardian", "team": "jedi",    "pos": [-54.0, 0.0, -10.0],"yaw_deg": 90.0,   "body": "sentinel", "head": "keldor",       "saber_ignited": false},
			{"id": "venator_hangar_guard_l",  "team": "trooper", "pos": [-6.2, 0.0, 6.5],   "yaw_deg": 180.0,  "skin": "coruscant_guard", "flashlight": false},
			{"id": "venator_hangar_guard_r",  "team": "trooper", "pos": [6.2, 0.0, 6.5],    "yaw_deg": 180.0,  "skin": "coruscant_guard", "flashlight": false},
			{"id": "venator_corridor_guard",  "team": "trooper", "pos": [-38.0, 0.0, 0.0],  "yaw_deg": -90.0,  "skin": "coruscant_guard", "flashlight": false},
		]


func get_overhead_crane_trolley() -> Node3D:
	if _crane_trolley != null and is_instance_valid(_crane_trolley):
		return _crane_trolley
	return null


## v2.0.0: Mounts beveled ribbed gunmetal traction plates tagged "wall_run_surface" along Venator's
## signature canted corridors, NW Loop expressway, West Stairwell shaft & Hangar flank walls.
func _spawn_wall_run_panels(headless: bool) -> void:
	if _wall_run_panels_root != null and is_instance_valid(_wall_run_panels_root):
		_wall_run_panels_root.queue_free()
	_wall_run_panels_root = Node3D.new()
	_wall_run_panels_root.name = "VenatorWallRunTracks"
	_venator_root.add_child(_wall_run_panels_root)

	var gunmetal_mat: StandardMaterial3D = null
	var amber_inlay_mat: StandardMaterial3D = null
	if not headless:
		gunmetal_mat = StandardMaterial3D.new()
		gunmetal_mat.albedo_color = Color(0.19, 0.22, 0.26)
		gunmetal_mat.metallic = 0.82
		gunmetal_mat.roughness = 0.36
		amber_inlay_mat = StandardMaterial3D.new()
		amber_inlay_mat.albedo_color = Color(0.95, 0.62, 0.18)
		amber_inlay_mat.metallic = 0.35
		amber_inlay_mat.roughness = 0.28
		amber_inlay_mat.emission_enabled = true
		amber_inlay_mat.emission = Color(1.0, 0.58, 0.14)
		amber_inlay_mat.emission_energy_multiplier = 0.72

	# Gentle 8-deg inward upper cant (abs(normal.y)=0.139 <= 0.34 WALL_RUN_MAX_NORMAL_Y) matching Venator hulls!
	var cant_rad := deg_to_rad(8.0)
	var specs := [
		# Angled West Corridor Spine (X=-48.86 West wall & X=-44.14 East wall — clear of doorways AND glowing crimson detention alcove bays Z in [-5.4..-1.8] & [+2.0..+6.2]!)
		{"name": "WallRun_VenSpine_WNorth",    "pos": Vector3(-48.86, 2.35, -22.20), "yaw":  PI * 0.5, "pitch": cant_rad, "len": 16.4, "h": 2.1},
		{"name": "WallRun_VenSpine_WCenter",   "pos": Vector3(-48.86, 2.35,   0.10), "yaw":  PI * 0.5, "pitch": cant_rad, "len":  3.2, "h": 2.1},
		{"name": "WallRun_VenSpine_WSouth",    "pos": Vector3(-48.86, 2.35,  17.10), "yaw":  PI * 0.5, "pitch": cant_rad, "len":  4.6, "h": 2.1},
		{"name": "WallRun_VenSpine_ENorth",    "pos": Vector3(-44.14, 2.35, -21.00), "yaw": -PI * 0.5, "pitch": cant_rad, "len": 10.6, "h": 2.1},
		{"name": "WallRun_VenSpine_EMid",      "pos": Vector3(-44.14, 2.35,  -6.00), "yaw": -PI * 0.5, "pitch": cant_rad, "len":  5.6, "h": 2.1},
		{"name": "WallRun_VenSpine_ESouth",    "pos": Vector3(-44.14, 2.35,   7.20), "yaw": -PI * 0.5, "pitch": cant_rad, "len":  7.4, "h": 2.1},
		# North-West Loop Corridor twin-wall expressway (X in [-42.5, -19.5], Z=-32.36 & -27.64)
		{"name": "WallRun_VenNWLoop_North",    "pos": Vector3(-31.00, 2.35, -32.36), "yaw": 0.0,      "pitch": cant_rad, "len": 22.0, "h": 2.1},
		{"name": "WallRun_VenNWLoop_South",    "pos": Vector3(-31.00, 2.35, -27.64), "yaw": PI,       "pitch": cant_rad, "len": 22.0, "h": 2.1},
		# Hangar West Lower Entry Corridor North wall (X in [-42.5, -29.5], Z=-2.36)
		{"name": "WallRun_VenWestEntry_N",     "pos": Vector3(-36.00, 2.35,  -2.36), "yaw": 0.0,      "pitch": cant_rad, "len": 13.0, "h": 2.1},
		# West Upper Stairwell Vertical Shaft twin walls (steps Jedi right up to Y=5.4 m overlook!)
		{"name": "WallRun_VenStairShaft_N",    "pos": Vector3(-36.20, 4.30, -14.36), "yaw": 0.0,      "pitch": 0.0,      "len": 11.4, "h": 2.4},
		{"name": "WallRun_VenStairShaft_S",    "pos": Vector3(-36.20, 4.30,  -9.64), "yaw": PI,       "pitch": 0.0,      "len": 11.4, "h": 2.4},
		# Main Hangar West & East Flank Walls — split cleanly on solid wall bays clear of main doorways (Z in [-2.3, +2.3]),
		# portal pilasters (Z = +/-3.1), and diagonal catwalk struts / arch pilasters (Z = -22, -15, -8, +6, +13)!
		{"name": "WallRun_VenHangar_WestNorth", "pos": Vector3(-27.36, 2.85, -18.50), "yaw":  PI * 0.5, "pitch": 0.0,     "len":  5.6, "h": 2.4},
		{"name": "WallRun_VenHangar_WestMid",   "pos": Vector3(-27.36, 2.85, -11.50), "yaw":  PI * 0.5, "pitch": 0.0,     "len":  5.6, "h": 2.4},
		{"name": "WallRun_VenHangar_WestSouth", "pos": Vector3(-27.36, 2.85,   9.50), "yaw":  PI * 0.5, "pitch": 0.0,     "len":  5.6, "h": 2.4},
		{"name": "WallRun_VenHangar_EastNorth", "pos": Vector3( 27.36, 2.85, -18.50), "yaw": -PI * 0.5, "pitch": 0.0,     "len":  5.6, "h": 2.4},
		{"name": "WallRun_VenHangar_EastMid",   "pos": Vector3( 27.36, 2.85, -11.50), "yaw": -PI * 0.5, "pitch": 0.0,     "len":  5.6, "h": 2.4},
		{"name": "WallRun_VenHangar_EastSouth", "pos": Vector3( 27.36, 2.85,   9.50), "yaw": -PI * 0.5, "pitch": 0.0,     "len":  5.6, "h": 2.4},
	]
	for sp in specs:
		_mount_wall_run_track_panel(
			_wall_run_panels_root,
			str(sp["name"]),
			sp["pos"] as Vector3,
			float(sp["yaw"]),
			float(sp["pitch"]),
			float(sp["len"]),
			float(sp["h"]),
			gunmetal_mat,
			amber_inlay_mat,
			headless
		)


func _add_architectural_cover_anchors() -> void:
	# Bogus mid-air taxiway anchors (0,0,-8) and (0,0,4) removed; real taxiway barricades & crates
	# register live dynamic cover anchors that auto-invalidate when Force-ripped or shattered!
	for pt in [
		Vector3(-12.0, 0.0, -10.0), Vector3(12.0, 0.0, -10.0),
		Vector3(-12.0, 0.0,   4.0), Vector3(12.0, 0.0,   4.0),
		Vector3(-11.0, 0.0,  16.0), Vector3(11.0, 0.0,  16.0),
		Vector3(-24.5, 5.4,  -6.0), Vector3(24.5, 5.4,  -6.0),
		Vector3(-24.5, 5.4,   6.0), Vector3(24.5, 5.4,   6.0),
		Vector3(-10.0, 5.4, -22.0), Vector3(10.0, 5.4, -22.0),
		Vector3(  0.0, 5.4, -44.0), Vector3( 0.0, 5.4, -54.0),
		Vector3( -8.5, 4.2, -45.0), Vector3( 8.5, 4.2, -45.0),
		Vector3(-15.5, 5.4, -48.0), Vector3(15.5, 5.4, -48.0),
		Vector3( 38.0, 0.0,  -8.0), Vector3(38.0, 0.0,   8.0),
		Vector3( 54.0, 0.0,  -8.0), Vector3(54.0, 0.0,   8.0),
		Vector3( 36.0, 5.4,   0.0), Vector3(56.0, 5.4,   0.0),
		Vector3(-36.0, 0.0,   0.0), Vector3(-46.0, 0.0, -10.0),
		Vector3(-46.0, 0.0,  10.0), Vector3(-54.0, 0.0, -10.0),
		Vector3(-54.0, 0.0,  12.0), Vector3(-35.0, 0.0,  14.0),
		Vector3(-32.0, 0.0, -30.0),
	]:
		_cover_anchors.append(pt)


func _populate_jedi_hiding_spots() -> void:
	if not _jedi_hiding_spots.is_empty():
		return
	_jedi_hiding_spots = [
		{"id": "venator_aux_power_dark", "zone": "corridors_medbay", "pos": Vector3(-36.0, 0.0, 15.5), "ambush_dir": Vector3(0.0, 0.0, -1.0)},
		{"id": "venator_medbay_alcove",  "zone": "corridors_medbay", "pos": Vector3(-56.5, 0.0, -14.5), "ambush_dir": Vector3(1.0, 0.0, 0.0)},
		{"id": "venator_reactor_back",   "zone": "hyperdrive_reactor", "pos": Vector3(58.0, 0.0, -12.0), "ambush_dir": Vector3(-1.0, 0.0, 0.5).normalized()},
		{"id": "venator_bridge_flank",   "zone": "bridge_command", "pos": Vector3(-15.5, 5.4, -52.0), "ambush_dir": Vector3(1.0, 0.0, 0.3).normalized()},
	]


func _populate_high_ground_perches() -> void:
	if not _high_ground_perches.is_empty():
		return
	_high_ground_perches = [
		{"id": "hangar_west_cat", "zone": "main_hangar",        "pos": Vector3(-24.5, 5.4, 0.0),   "drop_dir": Vector3(1.0, 0.0, 0.0)},
		{"id": "hangar_east_cat", "zone": "main_hangar",        "pos": Vector3( 24.5, 5.4, 0.0),   "drop_dir": Vector3(-1.0, 0.0, 0.0)},
		{"id": "hangar_north",    "zone": "main_hangar",        "pos": Vector3(  0.0, 5.4, -22.5), "drop_dir": Vector3(0.0, 0.0, 1.0)},
		{"id": "reactor_north",   "zone": "hyperdrive_reactor", "pos": Vector3( 46.0, 5.4, -9.5),  "drop_dir": Vector3(0.0, 0.0, 1.0)},
		{"id": "reactor_south",   "zone": "hyperdrive_reactor", "pos": Vector3( 46.0, 5.4,  9.5),  "drop_dir": Vector3(0.0, 0.0, -1.0)},
		{"id": "bridge_center",   "zone": "bridge_command",     "pos": Vector3(  0.0, 5.4, -48.0), "drop_dir": Vector3(0.0, 0.0, 1.0)},
	]


func _populate_patrol_waypoints() -> void:
	if not _patrol_waypoints.is_empty():
		return
	_patrol_waypoints = [
		{"zone": "main_hangar",        "pos": Vector3(  0.0, 0.0,  10.0)},
		{"zone": "main_hangar",        "pos": Vector3(  0.0, 0.0,  -8.0)},
		{"zone": "main_hangar",        "pos": Vector3( 24.5, 5.4,  -6.0)},
		{"zone": "main_hangar",        "pos": Vector3(-24.5, 5.4,  -6.0)},
		{"zone": "main_hangar",        "pos": Vector3(  0.0, 5.4, -22.5)},
		{"zone": "bridge_command",     "pos": Vector3(  0.0, 5.4, -44.0)},
		{"zone": "bridge_command",     "pos": Vector3(  0.0, 5.4, -55.0)},
		{"zone": "hyperdrive_reactor", "pos": Vector3( 37.5, 0.0,   0.0)},
		{"zone": "hyperdrive_reactor", "pos": Vector3( 54.5, 0.0,   0.0)},
		{"zone": "hyperdrive_reactor", "pos": Vector3( 46.0, 5.4, -10.5)},
		{"zone": "corridors_medbay",   "pos": Vector3(-36.0, 0.0,   0.0)},
		{"zone": "corridors_medbay",   "pos": Vector3(-46.0, 0.0, -10.0)},
		{"zone": "corridors_medbay",   "pos": Vector3(-55.0, 0.0, -10.0)},
		{"zone": "corridors_medbay",   "pos": Vector3(-55.0, 0.0,  12.0)},
		{"zone": "corridors_medbay",   "pos": Vector3(-35.0, 0.0,  15.0)},
		{"zone": "corridors_medbay",   "pos": Vector3(-32.0, 0.0, -30.0)},
	]


func _spawn_venator_living_droids() -> void:
	# 1. Two Living GNK Gonk Power Droids (Main Hangar deck + Hyperdrive Reactor floor)
	var gonk_hangar_pts: Array[Vector3] = [Vector3(-6.8, 0.0, -5.0), Vector3(-6.8, 0.0, 3.8), Vector3(-4.2, 0.0, 2.2), Vector3(-4.2, 0.0, -4.5)]
	var gonk_reactor_pts: Array[Vector3] = [Vector3(35.8, 0.0, -3.2), Vector3(35.8, 0.0, 3.4)]
	_spawn_ambient_star_wars_droid("VenatorGonk_Hangar", "gonk", GONK_DROID_GLB_PATH, gonk_hangar_pts, 0.25)
	_spawn_ambient_star_wars_droid("VenatorGonk_Reactor", "gonk", GONK_DROID_GLB_PATH, gonk_reactor_pts, 1.57)

	# 2. Three Living MSE-6 Mouse Droids zipping through Hangar, Gunmetal Corridors & Bridge Promenade!
	var mouse_hangar_pts: Array[Vector3] = [Vector3(-5.8, 0.0, 12.2), Vector3(5.8, 0.0, 12.2), Vector3(6.2, 0.0, -9.8), Vector3(-6.2, 0.0, -9.8)]
	var mouse_corridor_pts: Array[Vector3] = [Vector3(-45.2, 0.0, -13.5), Vector3(-45.2, 0.0, 10.5)]
	var mouse_bridge_pts: Array[Vector3] = [Vector3(-13.8, 5.4, -36.5), Vector3(13.8, 5.4, -36.5)]
	_spawn_ambient_star_wars_droid("VenatorMouse_Hangar", "mouse", MOUSE_DROID_GLB_PATH, mouse_hangar_pts, 0.0)
	_spawn_ambient_star_wars_droid("VenatorMouse_Corridor", "mouse", MOUSE_DROID_GLB_PATH, mouse_corridor_pts, PI)
	_spawn_ambient_star_wars_droid("VenatorMouse_Bridge", "mouse", MOUSE_DROID_GLB_PATH, mouse_bridge_pts, -PI * 0.5)


func get_sketchfab_v1380_metrics() -> Dictionary:
	var base_m: Dictionary = super.get_sketchfab_v1380_metrics()
	base_m["arc170_hangar_ships"] = _arc170_hangar_count
	base_m["munificent_frigates"] = _munificent_frigates.size()
	base_m["space_3d_squadron"] = _space_fighters.size()
	return base_m


func get_venator_escalation() -> float:
	return _venator_escalation


func get_venator_feature_metrics() -> Dictionary:
	var tac: Dictionary = _venator_tactical_sys.call("get_metrics") if (_venator_tactical_sys != null and is_instance_valid(_venator_tactical_sys)) else {}
	var alive_r2 := 0
	for r2_raw: Variant in _v1310_living_astromechs:
		if is_instance_valid(r2_raw):
			alive_r2 += 1
	return {
		"map_id": _get_map_id(),
		"zones_loaded": _zone_roots.size(),
		"has_magcon_shield": is_instance_valid(_magcon_shield_mesh) or DisplayServer.get_name() == "headless",
		"blast_doors": _v1280_blast_doors.size(),
		"reactor_lights": _reactor_core_lights.size(),
		"alert_strobes": _alert_strobes.size(),
		"reflection_probes": _venator_reflection_probes,
		"jedi_spawns": _jedi_spawns.size(),
		"trooper_spawns": _trooper_spawns.size(),
		"prop_anchors": _prop_anchors.size(),
		"walkthrough_laats": _walkthrough_laat_count,
		"living_astromechs": alive_r2,
		"escalation": _venator_escalation,
		"repulsorlift_lifts": _repulsorlift_active_count,
		"repulsorlift_count": _repulsorlift_entries.size(),
		"wall_run_surfaces": _wall_run_surface_count,
		"tactical_barricades": _tactical_barricade_count,
		"explosive_power_cells_total": _layout_power_cell_count + _v1280_power_cells.size(),
		"dynamic_cover_anchors": get_active_dynamic_cover_anchor_count(),
		"crane_slings": int(tac.get("crane_slings_total", 0)),
		"space_salvos_fired": _space_salvos_fired,
		"steam_emitters": _venator_steam_count,
		"decals": _venator_decal_count,
		"battle_decals": _venator_battle_decal_count,
		"has_bridge_holo": is_instance_valid(_bridge_holo_root),
		"tactical": tac,
	}
