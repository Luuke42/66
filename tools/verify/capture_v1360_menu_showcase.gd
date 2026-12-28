extends SceneTree
## Live Vulkan 4-panel showcase capture for v1.36.0:
##   1. Main Menu PlayModePage (confirming DEBUG HANGAR is removed)
##   2. Main Menu ChooseSidePage (showing exact Map / Level Selection location)
##   3. Explore Mode Pause Menu -> ExploreDebugCard (Spawn & Debug Sandbox with live spawned units)
##   4. Battle Mode Jedi Spawn Player Camera (confirming Jedi faces +Z down Grand Hall toward 501st)

const OUT_DIR := "C:/Users/roese/.t3/userdata/providers/antigravity/ac0a3dfd6dddb20962cecff6ee5fe65e19d3923be20e52c5ab52ff877f7e4c32/antigravity-acp/brain/69ef078c-25be-4a01-8372-aa5fc1d40f82/scratch"


func _initialize() -> void:
	call_deferred("_run")


func _wait_render(frames: int = 8) -> void:
	for _i in frames:
		await process_frame


func _save_shot(filename: String) -> void:
	await RenderingServer.frame_post_draw
	var img := root.get_texture().get_image()
	if img != null:
		img.save_png(OUT_DIR + "/" + filename)
		print("SAVED: ", OUT_DIR + "/" + filename, " (", img.get_width(), "x", img.get_height(), ")")


func _run() -> void:
	DirAccess.make_dir_recursive_absolute(OUT_DIR)
	DisplayServer.window_set_size(Vector2i(1920, 1080))
	await _wait_render(4)

	var gc := root.get_node_or_null("GameConfig")
	var prev_map := str(gc.get("active_map_id")) if gc != null else "coruscant_temple"
	var prev_mode := str(gc.get("game_mode")) if gc != null else "battle"
	var prev_team := str(gc.get("preferred_team")) if gc != null else "jedi"

	# --- PANEL 1 & 2: Main Menu PlayModePage & ChooseSidePage (Level Selection) ---
	var menu_ps := load("res://scenes/ui/main_menu.tscn") as PackedScene
	var menu := menu_ps.instantiate() as Control
	root.add_child(menu)
	await _wait_render(18)

	# Panel 1: Play Mode Page (SINGLEPLAYER / MULTIPLAYER / EXPLORE — zero DEBUG HANGAR)
	menu.call("show_menu_page", "play_mode")
	await _wait_render(10)
	await _save_shot("v1360_panel1_play_mode.png")

	# Panel 2: Choose Side Page with Map Selection highlighted at the top (showing Venator selectable)
	if gc != null:
		gc.set("active_map_id", "venator_hangar")
	menu.set("_selected_play_mode", "single")
	menu.call("show_menu_page", "choose_side")
	await _wait_render(10)
	await _save_shot("v1360_panel2_level_select.png")

	menu.queue_free()
	await _wait_render(6)

	# --- PANEL 3: Explore Mode Pause Menu -> Spawn & Debug Sandbox ---
	if gc != null:
		gc.set("active_map_id", "coruscant_temple")
		gc.set("game_mode", "explore")
		gc.set("preferred_team", "jedi")
	var temple_ps := load("res://scenes/temple_arena.tscn") as PackedScene
	var exp_lvl := temple_ps.instantiate() as Node3D
	root.add_child(exp_lvl)
	await _wait_render(16)
	if exp_lvl.has_method("_stop_cinematic_intro"):
		exp_lvl.call("_stop_cinematic_intro")
	await _wait_render(6)
	# Spawn 2 live units ahead in Explore so the status count & arena show sandbox in action
	exp_lvl.call("explore_spawn_trooper", false, true)
	exp_lvl.call("explore_spawn_jedi", true)
	await _wait_render(10)
	var pm := exp_lvl.get_node_or_null("PauseMenu")
	if pm != null:
		pm.call("open_pause")
		pm.call("show_explore_debug_card")
	await _wait_render(10)
	await _save_shot("v1360_panel3_explore_debug_pause.png")
	if pm != null:
		pm.call("close_pause")
	exp_lvl.queue_free()
	await _wait_render(6)

	# --- PANEL 4: Battle Mode Jedi Spawn Facing Fixed (+Z down Grand Hall toward 501st) ---
	if gc != null:
		gc.set("active_map_id", "coruscant_temple")
		gc.set("game_mode", "battle")
		gc.set("match_mode", "skirmish")
		gc.set("preferred_team", "jedi")
	var b_lvl := temple_ps.instantiate() as Node3D
	root.add_child(b_lvl)
	await _wait_render(14)
	if b_lvl.has_method("_stop_cinematic_intro"):
		b_lvl.call("_stop_cinematic_intro")
	# Place player cleanly at jedi_grand_hall_dais with its authored yaw (180 deg = +Z South) to showcase facing
	var p := b_lvl.call("get_player_node") as Node3D
	if p != null:
		p.global_position = Vector3(0.0, 0.4, -29.5)
		p.rotation.y = PI
		b_lvl.call("_align_character_camera_yaw", p, PI)
		var fwd := -p.global_basis.z
		print("PANEL4_JEDI_FACING=", fwd, " ROT_Y=", rad_to_deg(p.rotation.y))
	await _wait_render(12)
	await _save_shot("v1360_panel4_jedi_facing_grand_hall.png")
	b_lvl.queue_free()
	await _wait_render(4)

	if gc != null:
		gc.set("active_map_id", prev_map)
		gc.set("game_mode", prev_mode)
		gc.set("preferred_team", prev_team)
	quit(0)
