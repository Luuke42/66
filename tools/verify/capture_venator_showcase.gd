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

	for _i in 36:
		await process_frame
	# Trigger live bow turbolaser salvo & distant flak right in front of the Bridge Viewport so the
	# live Vulkan showcase captures the orbital battle in action!
	if lvl.has_method("_fire_space_turbolaser"):
		lvl.call("_fire_space_turbolaser", Vector3(-18.0, 7.6, -98.0), Vector3(0.22, 0.16, -1.0).normalized(), 85.0, true, 3.0)
		lvl.call("_fire_space_turbolaser", Vector3( 18.0, 7.6, -112.0), Vector3(-0.24, 0.18, -1.0).normalized(), 85.0, true, 3.0)
		lvl.call("_fire_space_turbolaser", Vector3(-76.0, 26.0, -225.0), Vector3(1.0, 0.08, 0.12).normalized(), 75.0, false, 3.0)
		lvl.call("_fire_space_turbolaser", Vector3( 35.0, 26.0, 195.0), Vector3(-0.9, -0.06, -0.15).normalized(), 70.0, false, 3.0)
	if lvl.has_method("_spawn_space_flak"):
		lvl.call("_spawn_space_flak", Vector3(-28.0, 24.0, -175.0), 10.5)
		lvl.call("_spawn_space_flak", Vector3( 42.0, 22.0, -190.0), 9.5)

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
		{"name": "02_command_bridge_pits.png", "pos": Vector3(-4.2, 7.8, -50.8),  "look": Vector3(0.0, 6.9, -68.0)},
		{"name": "03_hyperdrive_reactor.png",  "pos": Vector3(31.5, 6.8, -14.5),  "look": Vector3(46.0, 6.2, 0.0)},
		{"name": "04_corridors_medbay.png",    "pos": Vector3(-50.6, 2.2, -11.4), "look": Vector3(-58.2, 1.6, -12.6)},
		{"name": "05_detention_brig.png",      "pos": Vector3(-50.5, 2.2, 6.5),   "look": Vector3(-58.0, 1.9, 13.0)},
		{"name": "06_hangar_upper_catwalk.png","pos": Vector3(-16.2, 4.4, -10.8), "look": Vector3(-9.5, 3.8, -21.0)},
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
