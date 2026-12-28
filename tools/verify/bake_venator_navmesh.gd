extends SceneTree
## Headless NavMesh pre-baker for the Venator-Class Star Destroyer theater (v1.34.0).
## Run with: godot --headless --xr-mode off --path . --script res://tools/verify/bake_venator_navmesh.gd

const ZONE_GLBS := [
	"res://assets/environment/venator_main_hangar.glb",
	"res://assets/environment/venator_bridge_command.glb",
	"res://assets/environment/venator_hyperdrive_reactor.glb",
	"res://assets/environment/venator_corridors_medbay.glb",
]
const OUT_PATH := "res://assets/environment/venator_navmesh.tres"


func _init() -> void:
	call_deferred("_run")


func _run() -> void:
	var nav_root := Node3D.new()
	nav_root.name = "VenatorBakeRoot"
	root.add_child(nav_root)

	var loaded := 0
	for p in ZONE_GLBS:
		if not ResourceLoader.exists(p):
			push_error("Missing Venator zone GLB: %s" % p)
			quit(1)
			return
		var packed := load(p) as PackedScene
		if packed == null:
			push_error("Failed to load Venator zone GLB: %s" % p)
			quit(1)
			return
		var inst := packed.instantiate() as Node3D
		nav_root.add_child(inst)
		_attach_trimeshes(inst)
		loaded += 1

	await physics_frame
	await physics_frame

	var nav_mesh := NavigationMesh.new()
	nav_mesh.agent_radius = 0.50
	nav_mesh.agent_height = 1.75
	nav_mesh.agent_max_climb = 0.50
	nav_mesh.agent_max_slope = 42.0
	nav_mesh.cell_size = 0.25
	nav_mesh.cell_height = 0.25
	nav_mesh.geometry_parsed_geometry_type = NavigationMesh.PARSED_GEOMETRY_STATIC_COLLIDERS
	nav_mesh.geometry_collision_mask = 1
	nav_mesh.geometry_source_geometry_mode = NavigationMesh.SOURCE_GEOMETRY_ROOT_NODE_CHILDREN

	var src := NavigationMeshSourceGeometryData3D.new()
	NavigationServer3D.parse_source_geometry_data(nav_mesh, src, nav_root)
	NavigationServer3D.bake_from_source_geometry_data(nav_mesh, src)

	var verts := nav_mesh.get_vertices().size()
	var polys := nav_mesh.get_polygon_count()
	print("[VENATOR NAVMESH] Zones=%d Vertices=%d Polygons=%d" % [loaded, verts, polys])
	if verts < 100 or polys < 50:
		push_error("Venator NavMesh bake produced too few polygons (%d)!" % polys)
		quit(2)
		return

	var err := ResourceSaver.save(nav_mesh, OUT_PATH)
	if err != OK:
		push_error("Failed saving %s (err=%d)" % [OUT_PATH, err])
		quit(3)
		return
	print("[VENATOR NAVMESH] Saved cleanly to %s" % OUT_PATH)
	quit(0)


func _attach_trimeshes(node: Node) -> void:
	if node is MeshInstance3D:
		var mi := node as MeshInstance3D
		var low := mi.name.to_lower()
		if mi.mesh != null and not low.contains("distant") and not low.contains("fx_"):
			mi.create_trimesh_collision()
			for c in mi.get_children():
				if c is StaticBody3D:
					(c as StaticBody3D).collision_layer = 1
					(c as StaticBody3D).collision_mask = 0
	for child in node.get_children():
		_attach_trimeshes(child)
