class_name VenatorLevel
extends TempleLevel
## Republic Venator-Class Star Destroyer ("Order 66 Fleet Purge") playable theater (v1.34.0).
##
## Subclasses TempleLevel cleanly so 100% of combat, AI, VR, ENet Multiplayer, Dismemberment,
## Force Powers, 3-Phase Siege ("Deck Lockdown"), Explore Mode, and Audio work seamlessly across:
##   1. Main Starfighter Hangar Bay (vaulted steel ribs, cantilevered upper catwalks, glowing blue Mag-Con shield)
##   2. Twin-Pit Command Bridge (raised crimson walkway, recessed officer trenches, panoramic bow hull viewport)
##   3. Hyperdrive Reactor Hall (multi-tier glowing cyan Cherenkov reactor pylon & 4 radial catwalk bridges)
##   4. Angled Gunmetal Corridors, Clone Medbay (Bacta pods), Detention Block (crimson laser cells) & Dark Aux Power
##   5. Exterior Forward Bow Hull & Orbital Republic Fleet Vista

const VENATOR_LAYOUT_JSON_PATH := "res://assets/environment/venator_layout.json"
const VENATOR_NAVMESH_PATH := "res://assets/environment/venator_navmesh.tres"
const VENATOR_SKY_SHADER_PATH := "res://assets/shaders/venator_space_sky.gdshader"
const VENATOR_MAGCON_SHADER_PATH := "res://assets/shaders/venator_magcon_shield.gdshader"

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

var grand_hall_position: Vector3 = Vector3(0.0, 0.1, 0.0)
var _venator_root: Node3D = null
var _magcon_shield_mesh: MeshInstance3D = null
var _reactor_core_lights: Array[OmniLight3D] = []
var _alert_strobes: Array[SpotLight3D] = []
var _bridge_holo_root: Node3D = null
var _venator_time: float = 0.0
var _venator_reflection_probes: int = 0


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

	if _moon_light != null:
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

	var is_battle := not GameConfig.is_explore_mode()
	var headless := DisplayServer.get_name() == "headless"

	_spawn_physics_props()
	_spawn_hangar_ships()
	_spawn_magcon_shield_and_safety_barrier(headless)
	_spawn_venator_blast_doors(is_battle)
	_spawn_venator_gantries_and_runway(headless, is_battle)
	_spawn_venator_bridge_hologram(headless)
	_spawn_venator_lighting(headless, is_battle)
	_setup_venator_reflection_probes(headless)
	_setup_venator_acoustic_zones()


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

	if headless:
		return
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


func _spawn_venator_bridge_hologram(headless: bool) -> void:
	if headless:
		return
	_bridge_holo_root = Node3D.new()
	_bridge_holo_root.name = "VenatorBridgeFleetHolo"
	_bridge_holo_root.position = Vector3(0.0, 6.72, -56.5)
	_venator_root.add_child(_bridge_holo_root)

	var holo_mat := StandardMaterial3D.new()
	holo_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	holo_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	holo_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	holo_mat.albedo_color = Color(0.24, 0.82, 1.0, 0.68)
	holo_mat.emission_enabled = true
	holo_mat.emission = Color(0.22, 0.78, 1.0)
	holo_mat.emission_energy_multiplier = 2.6

	# Concentric Republic tactical orbit rings + holographic miniature starship display
	for ring_spec in [[0.82, 0.015, 0.0], [0.56, 0.014, 0.24], [0.30, 0.012, -0.18]]:
		var ring_mi := MeshInstance3D.new()
		var torus := TorusMesh.new()
		torus.inner_radius = float(ring_spec[0]) - float(ring_spec[1])
		torus.outer_radius = float(ring_spec[0])
		torus.rings = 32
		torus.ring_segments = 12
		ring_mi.mesh = torus
		ring_mi.material_override = holo_mat
		ring_mi.rotation.x = float(ring_spec[2])
		ring_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_bridge_holo_root.add_child(ring_mi)

	var core_orb := MeshInstance3D.new()
	var sp := SphereMesh.new()
	sp.radius = 0.16
	sp.height = 0.32
	sp.radial_segments = 24
	sp.rings = 16
	core_orb.mesh = sp
	core_orb.material_override = holo_mat
	core_orb.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_bridge_holo_root.add_child(core_orb)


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
	# Subtle Star Destroyer hull/reactor hum instead of outdoor Coruscant wind/fire
	var reactor_hum := AudioManager.create_looping_player_3d("force_grab_loop", _venator_root, -14.0, 12.0, 44.0)
	if reactor_hum != null:
		reactor_hum.position = Vector3(46.0, 4.5, 0.0)
		reactor_hum.pitch_scale = 0.62
		reactor_hum.play()
	var hull_hum := AudioManager.create_looping_player_2d("saber_hum_deep", self, -28.0)
	if hull_hum != null:
		hull_hum.pitch_scale = 0.54
		hull_hum.play()
		_ambient_players.append(hull_hum)


func _setup_venator_acoustic_zones() -> void:
	var zone_root := _get_or_create_node("AcousticZones", Node3D) as Node3D
	if zone_root.get_child_count() > 0:
		return
	var specs := [
		{"name": "AcousticZone_VenatorHangar",   "center": Vector3(0.0, 11.0, 0.0),    "size": Vector3(56.0, 24.0, 52.0), "bus": "SFX_Cathedral_Hall", "amount": 0.14, "uniformity": 0.05},
		{"name": "AcousticZone_VenatorBridge",   "center": Vector3(0.0, 9.0, -45.0),   "size": Vector3(36.0, 14.0, 38.0), "bus": "SFX_Cloister",       "amount": 0.09, "uniformity": 0.04},
		{"name": "AcousticZone_VenatorReactor",  "center": Vector3(46.0, 10.0, 0.0),   "size": Vector3(36.0, 22.0, 44.0), "bus": "SFX_Cathedral_Hall", "amount": 0.15, "uniformity": 0.06},
		{"name": "AcousticZone_VenatorCorridor", "center": Vector3(-44.0, 5.0, -5.0),  "size": Vector3(44.0, 12.0, 58.0), "bus": "SFX_Cloister",       "amount": 0.11, "uniformity": 0.04},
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


func _animate_level_specific(delta: float) -> void:
	_venator_time += delta
	for i in _reactor_core_lights.size():
		var rl := _reactor_core_lights[i]
		if is_instance_valid(rl):
			var base_e := 6.2 if i == 0 else 5.8
			rl.light_energy = base_e + sin(_venator_time * 3.1 + float(i) * 1.4) * 0.65
	if _bridge_holo_root != null and is_instance_valid(_bridge_holo_root):
		_bridge_holo_root.rotate_y(delta * 0.42)
	for i in _alert_strobes.size():
		var st := _alert_strobes[i]
		if is_instance_valid(st):
			st.rotate_y(delta * 2.4 * (1.0 if (i % 2 == 0) else -1.0))
	_tick_astromech_audio(delta)


func _spawn_parked_explore_laat() -> void:
	# venator_layout.json already parks two full LAAT/i Gunships cleanly on the Port & Starboard
	# Hangar bays (-14.2, 0, 4.5) and (+14.2, 0, 6.5) — skip extra spawn to avoid overlapping Eta-2s!
	for ship in _hangar_ships:
		if str((ship as Dictionary).get("model", "")) == "laat_gunship":
			return
	if _laat_script == null or _laat_root == null:
		return
	var parked: Node3D = _laat_script.new() as Node3D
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


func _add_architectural_cover_anchors() -> void:
	# Multi-level Venator Star Destroyer cover anchors across Hangar, Catwalks, Bridge, Reactor & Corridors
	for pt in [
		# Main Hangar Deck
		Vector3(-12.0, 0.0, -10.0), Vector3(12.0, 0.0, -10.0),
		Vector3(-12.0, 0.0,   4.0), Vector3(12.0, 0.0,   4.0),
		Vector3(-11.0, 0.0,  16.0), Vector3(11.0, 0.0,  16.0),
		Vector3(  0.0, 0.0,  -8.0), Vector3( 0.0, 0.0,   4.0),
		# Upper Hangar Catwalks & North Gallery (Y = 5.4)
		Vector3(-24.5, 5.4,  -6.0), Vector3(24.5, 5.4,  -6.0),
		Vector3(-24.5, 5.4,   6.0), Vector3(24.5, 5.4,   6.0),
		Vector3(-10.0, 5.4, -22.0), Vector3(10.0, 5.4, -22.0),
		# Command Bridge walkway & twin recessed crew pits
		Vector3(  0.0, 5.4, -44.0), Vector3( 0.0, 5.4, -54.0),
		Vector3( -8.5, 4.2, -45.0), Vector3( 8.5, 4.2, -45.0),
		Vector3(-15.5, 5.4, -48.0), Vector3(15.5, 5.4, -48.0),
		# Hyperdrive Reactor lower floor & upper catwalk ring
		Vector3( 38.0, 0.0,  -8.0), Vector3(38.0, 0.0,   8.0),
		Vector3( 54.0, 0.0,  -8.0), Vector3(54.0, 0.0,   8.0),
		Vector3( 36.0, 5.4,   0.0), Vector3(56.0, 5.4,   0.0),
		# Corridors, Medbay, Detention Block & Aux Power
		Vector3(-36.0, 0.0,   0.0), Vector3(-46.0, 0.0, -10.0),
		Vector3(-46.0, 0.0,  10.0), Vector3(-54.0, 0.0, -10.0),
		Vector3(-54.0, 0.0,  12.0), Vector3(-35.0, 0.0,  14.0),
		Vector3(-32.0, 0.0, -30.0),
	]:
		_cover_anchors.append(pt)


func _populate_jedi_hiding_spots() -> void:
	_jedi_hiding_spots = [
		{"id": "venator_aux_power_dark", "zone": "corridors_medbay", "pos": Vector3(-36.0, 0.0, 15.5), "ambush_dir": Vector3(0.0, 0.0, -1.0)},
		{"id": "venator_medbay_alcove",  "zone": "corridors_medbay", "pos": Vector3(-56.5, 0.0, -14.5), "ambush_dir": Vector3(1.0, 0.0, 0.0)},
		{"id": "venator_reactor_back",   "zone": "hyperdrive_reactor", "pos": Vector3(58.0, 0.0, -12.0), "ambush_dir": Vector3(-1.0, 0.0, 0.5).normalized()},
		{"id": "venator_bridge_flank",   "zone": "bridge_command", "pos": Vector3(-15.5, 5.4, -52.0), "ambush_dir": Vector3(1.0, 0.0, 0.3).normalized()},
	]


func _populate_high_ground_perches() -> void:
	_high_ground_perches = [
		{"zone": "main_hangar",        "pos": Vector3(-24.5, 5.4, 0.0)},
		{"zone": "main_hangar",        "pos": Vector3( 24.5, 5.4, 0.0)},
		{"zone": "main_hangar",        "pos": Vector3(  0.0, 5.4, -22.5)},
		{"zone": "hyperdrive_reactor", "pos": Vector3( 46.0, 5.4, -9.5)},
		{"zone": "hyperdrive_reactor", "pos": Vector3( 46.0, 5.4,  9.5)},
		{"zone": "bridge_command",     "pos": Vector3(  0.0, 5.4, -48.0)},
	]


func _populate_patrol_waypoints() -> void:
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


func get_venator_feature_metrics() -> Dictionary:
	return {
		"map_id": _get_map_id(),
		"zones_loaded": _zone_roots.size(),
		"has_magcon_shield": _magcon_shield_mesh != null or DisplayServer.get_name() == "headless",
		"blast_doors": _v1280_blast_doors.size(),
		"reactor_lights": _reactor_core_lights.size(),
		"alert_strobes": _alert_strobes.size(),
		"reflection_probes": _venator_reflection_probes,
		"jedi_spawns": _jedi_spawns.size(),
		"trooper_spawns": _trooper_spawns.size(),
		"prop_anchors": _prop_anchors.size(),
	}
