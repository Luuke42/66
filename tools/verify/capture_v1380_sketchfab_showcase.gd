extends SceneTree
## Live Vulkan 2x2 Showcase Capture for Order 66 v1.38.0 (10 Sketchfab CC-BY 4.0 Hero Assets).
## Renders 4 full 1920x1080 in-engine frames to scratch/ and stitches a 2x2 labeled showcase PNG!

const OUT_DIR := "C:/Users/roese/.t3/userdata/providers/antigravity/ac0a3dfd6dddb20962cecff6ee5fe65e19d3923be20e52c5ab52ff877f7e4c32/antigravity-acp/brain/69ef078c-25be-4a01-8372-aa5fc1d40f82/scratch"


func _initialize() -> void:
	call_deferred("_run")


func _wait_frames(n: int) -> void:
	for _i in n:
		await process_frame


func _capture_shot(cam: Camera3D, pos: Vector3, target: Vector3, fov: float, out_name: String) -> void:
	cam.fov = fov
	cam.global_position = pos
	cam.look_at(target, Vector3.UP)
	cam.current = true
	await _wait_frames(8)
	var img := root.get_texture().get_image()
	if img != null:
		var path := "%s/%s" % [OUT_DIR, out_name]
		img.save_png(path)
		print("SAVED_SHOT: %s (%dx%d)" % [path, img.get_width(), img.get_height()])


func _hide_hud_and_characters(lvl: Node) -> void:
	for nm in ["HUD", "PauseMenu", "VignetteLayer"]:
		var n := lvl.get_node_or_null(nm)
		if n != null and n is CanvasItem:
			(n as CanvasItem).visible = false
		elif n != null and n is CanvasLayer:
			(n as CanvasLayer).visible = false
	for ch in get_nodes_in_group("character"):
		if ch is Node3D:
			(ch as Node3D).visible = false


func _run() -> void:
	var gc: Node = root.get_node("/root/GameConfig")
	var st: Node = root.get_node_or_null("/root/SceneTransition")
	if st != null and st is CanvasLayer:
		(st as CanvasLayer).visible = false

	# --- PART 1: VENATOR STAR DESTROYER (Hangar Fleet + Living Droids, Bridge Consoles + CIS Munificent Frigate) ---
	gc.set("active_map_id", "venator_hangar")
	gc.set("game_mode", "battle")
	gc.set("preferred_team", "jedi")
	var ven_ps := load("res://scenes/venator_arena.tscn") as PackedScene
	var ven := ven_ps.instantiate() as Node3D
	root.add_child(ven)
	await _wait_frames(10)
	_hide_hud_and_characters(ven)

	var cam := Camera3D.new()
	cam.name = "ShowcaseCam"
	cam.far = 1600.0
	ven.add_child(cam)

	# Shot 1: Venator Hangar — ARC-170 + Crimson Obi-Wan SWBF2 Eta-2 + Living Gonk Droid + Living Mouse Droid!
	var gonk := ven.find_child("VenatorGonk_Hangar", true, false) as RigidBody3D
	if gonk != null:
		gonk.freeze = true
		gonk.global_position = Vector3(5.6, 0.02, -5.8)
		gonk.rotation = Vector3(0.0, deg_to_rad(32.0), 0.0)
	var mouse := ven.find_child("VenatorMouse_Hangar", true, false) as RigidBody3D
	if mouse != null:
		mouse.freeze = true
		mouse.global_position = Vector3(3.7, 0.02, -4.4)
		mouse.rotation = Vector3(0.0, deg_to_rad(-48.0), 0.0)
	await _capture_shot(cam, Vector3(0.8, 2.35, -0.6), Vector3(11.0, 1.55, -11.5), 62.0, "v1380_shot1_venator_hangar.png")

	# Shot 2: Venator Command Bridge — Upgraded 3-Bay Star Wars Consoles + CIS Munificent Frigate + 3D ARC-170/LAAT Space Battle!
	# Position one Munificent closer in heroic Bridge sightline & bring 3D space fighters into frame
	var mun := ven.find_child("MunificentCIS_BridgeBow", true, false) as Node3D
	if mun != null:
		mun.global_position = Vector3(-48.0, 14.0, -185.0)
		mun.rotation_degrees = Vector3(4.0, -48.0, -5.0)
		mun.scale = Vector3.ONE * 1.45
	# Spawn a dramatic close 3D ARC-170 flyby outside Bridge glass for the showcase still
	var arc_pk := load("res://assets/environment/props/arc170_starfighter.glb") as PackedScene
	if arc_pk != null:
		var fly_arc := arc_pk.instantiate() as Node3D
		fly_arc.position = Vector3(22.0, 11.5, -96.0)
		fly_arc.rotation_degrees = Vector3(-8.0, 48.0, -24.0)
		fly_arc.scale = Vector3.ONE * 0.95
		ven.add_child(fly_arc)
	await _capture_shot(cam, Vector3(4.6, 7.35, -40.2), Vector3(-14.5, 6.2, -98.0), 66.0, "v1380_shot2_venator_bridge.png")

	ven.queue_free()
	await _wait_frames(6)

	# --- PART 2: CORUSCANT JEDI TEMPLE (Archives JN-66 + Hero Holocron + Console; Terrace Crashed XJ-6 + Escort LAAT/i) ---
	gc.set("active_map_id", "coruscant_temple")
	gc.set("game_mode", "battle")
	gc.set("preferred_team", "jedi")
	var temple_ps := load("res://scenes/temple_arena.tscn") as PackedScene
	var temple := temple_ps.instantiate() as Node3D
	root.add_child(temple)
	await _wait_frames(10)
	_hide_hud_and_characters(temple)

	var tcam := Camera3D.new()
	tcam.name = "TempleShowcaseCam"
	tcam.far = 1600.0
	temple.add_child(tcam)

	# Shot 3: Coruscant Jedi Archives — Hero Floating Open Jedi Holocron Shrine + Hovering JN-66 Analysis Droid + Upgraded Security Console!
	var jn66 := temple.find_child("TempleJN66_ArchivesNorth", true, false) as RigidBody3D
	if jn66 != null:
		jn66.freeze = true
		jn66.global_position = Vector3(36.0, 0.95, -1.55)
		jn66.rotation = Vector3(0.0, deg_to_rad(138.0), 0.0)
	# Also bring Archives Security Console briefly into clean side foreground to inspect all 3 together
	var arch_con := temple.find_child("SecurityConsole_console_archives", true, false) as Node3D
	if arch_con != null:
		arch_con.global_position = Vector3(35.8, 0.0, 2.05)
		arch_con.rotation = Vector3(0.0, deg_to_rad(-118.0), 0.0)
	await _capture_shot(tcam, Vector3(32.2, 1.95, 0.15), Vector3(37.4, 1.38, 0.05), 58.0, "v1380_shot3_temple_archives.png")

	# Shot 4: Coruscant Night Terrace — Crashed XJ-6 Airspeeder Wreckage + Low-Flying A308 LAAT/i Escort + Flying Clean XJ-6 in Skyline!
	var laat_pk := load("res://assets/environment/props/laat_gunship_escort.glb") as PackedScene
	if laat_pk != null:
		var low_laat := laat_pk.instantiate() as Node3D
		low_laat.position = Vector3(-13.5, 7.8, 72.0)
		low_laat.rotation_degrees = Vector3(6.0, -35.0, 14.0)
		low_laat.scale = Vector3.ONE * 0.95
		temple.add_child(low_laat)
	var xj6_pk := load("res://assets/environment/props/coruscant_xj6_speeder.glb") as PackedScene
	if xj6_pk != null:
		var fly_xj6 := xj6_pk.instantiate() as Node3D
		fly_xj6.position = Vector3(7.5, 4.4, 69.5)
		fly_xj6.rotation_degrees = Vector3(-4.0, 46.0, -16.0)
		temple.add_child(fly_xj6)
	await _capture_shot(tcam, Vector3(3.8, 2.35, 51.2), Vector3(-2.6, 2.15, 62.5), 62.0, "v1380_shot4_temple_terrace.png")

	temple.queue_free()
	await _wait_frames(3)
	quit(0)
