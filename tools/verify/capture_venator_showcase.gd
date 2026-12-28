extends SceneTree
## Live Vulkan 6-panel visual capture for the Venator-Class Star Destroyer theater (v1.34.0).
## Captures Main Hangar + Mag-Con Shield, Twin-Pit Command Bridge + Bow Hull, Hyperdrive Reactor Hall,
## Angled Gunmetal Corridors + Medbay, Detention Block + Laser Cells, and Live Battle Action.

const OUT_DIR := "C:/Users/roese/.t3/userdata/providers/antigravity/ac0a3dfd6dddb20962cecff6ee5fe65e19d3923be20e52c5ab52ff877f7e4c32/antigravity-acp/brain/69ef078c-25be-4a01-8372-aa5fc1d40f82/scratch/venator_live"


func _init() -> void:
	call_deferred("_run")


func _run() -> void:
	DirAccess.make_dir_recursive_absolute(OUT_DIR)
	var gc := root.get_node_or_null("/root/GameConfig")
	if gc != null:
		gc.set("active_map_id", "venator_hangar")
		gc.set("game_mode", "battle")
		gc.set("match_mode", "skirmish")
		gc.set("trooper_count", 8)
		gc.set("quality_preset", "Ultra")
		gc.call("apply_settings")

	var packed := load("res://scenes/venator_arena.tscn") as PackedScene
	var lvl := packed.instantiate() as Node3D
	root.add_child(lvl)
	if lvl.has_method("_stop_cinematic_intro"):
		lvl.call("_stop_cinematic_intro")

	for _i in 24:
		await process_frame

	# Hide HUD overlay for pure clean architectural/action verification shots
	var hud := lvl.get_node_or_null("HUD") as CanvasLayer
	if hud != null:
		hud.visible = false

	var cam := Camera3D.new()
	cam.fov = 68.0
	cam.near = 0.08
	cam.far = 1600.0
	lvl.add_child(cam)
	cam.make_current()

	var shots := [
		{"name": "01_main_hangar_magcon.png",  "pos": Vector3(-16.5, 4.2, -14.5), "look": Vector3(2.0, 5.2, 24.0)},
		{"name": "02_command_bridge_pits.png", "pos": Vector3(-10.5, 8.2, -37.5), "look": Vector3(0.0, 6.2, -64.0)},
		{"name": "03_hyperdrive_reactor.png",  "pos": Vector3(31.5, 6.8, -14.5),  "look": Vector3(46.0, 6.2, 0.0)},
		{"name": "04_corridors_medbay.png",    "pos": Vector3(-50.8, 2.1, -13.8), "look": Vector3(-59.0, 1.7, -9.5)},
		{"name": "05_detention_brig.png",      "pos": Vector3(-46.5, 2.2, 1.5),   "look": Vector3(-55.0, 1.8, 12.5)},
		{"name": "06_hangar_upper_catwalk.png","pos": Vector3(23.5, 7.6, 12.0),   "look": Vector3(-4.0, 2.2, -10.0)},
	]

	for sh in shots:
		cam.global_position = sh["pos"] as Vector3
		cam.look_at(sh["look"] as Vector3, Vector3.UP)
		cam.make_current()
		for _f in 6:
			await process_frame
		var img := root.get_viewport().get_texture().get_image()
		if img != null:
			img.save_png(OUT_DIR.path_join(str(sh["name"])))
			print("[CAPTURED] %s (%dx%d)" % [str(sh["name"]), img.get_width(), img.get_height()])

	print("[DONE] Venator live Vulkan capture complete.")
	quit(0)
