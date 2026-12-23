extends SceneTree
## Real GPU Vulkan screenshot capture suite for Order 66: Fall of the Temple.
## Run WITHOUT --headless so Forward+ lighting, Glow/Bloom, Volumetric Fog & PBR render cleanly:
##   Godot_v4.8-stable_win64_console.exe --path C:\Users\roese\Documents\Modding\order66 --script res://tools/verify/capture_views.gd

const OUT_DIR := "res://_renders/godot"


func _initialize() -> void:
	OS.set_environment("ORDER66_DISABLE_AUTO_UPDATE", "1")
	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(OUT_DIR))
	call_deferred("_capture_all")


func _wait_frames(count: int = 8) -> void:
	for i in count:
		await process_frame


func _save_shot(filename: String) -> void:
	await _wait_frames(10)
	var vp := root.get_viewport()
	if vp == null:
		return
	var tex := vp.get_texture()
	if tex == null:
		return
	var img := tex.get_image()
	if img == null or img.is_empty():
		printerr("[CAPTURE] Empty image for %s" % filename)
		return
	var out_path := ProjectSettings.globalize_path(OUT_DIR + "/" + filename)
	var err := img.save_png(out_path)
	print("[CAPTURE] %s (%dx%d, err=%d)" % [filename, img.get_width(), img.get_height(), err])


func _load_layout() -> Dictionary:
	var path := "res://assets/environment/temple_layout.json"
	if not FileAccess.file_exists(path):
		return {}
	var f := FileAccess.open(path, FileAccess.READ)
	if f == null:
		return {}
	var parsed = JSON.parse_string(f.get_as_text())
	f.close()
	return parsed if typeof(parsed) == TYPE_DICTIONARY else {}


func _vec3(arr, fallback: Vector3) -> Vector3:
	if typeof(arr) == TYPE_ARRAY and arr.size() >= 3:
		return Vector3(float(arr[0]), float(arr[1]), float(arr[2]))
	return fallback


func _capture_all() -> void:
	# 1. Main Menu
	var menu = load("res://scenes/ui/main_menu.tscn").instantiate()
	root.add_child(menu)
	await _save_shot("01_main_menu.png")
	if menu.has_method("open_update_modal"):
		menu.call("open_update_modal")
		await _wait_frames(4)
		await _save_shot("01b_main_menu_update_modal.png")
	menu.queue_free()
	await _wait_frames(3)

	# 2. Jedi Customizer & 501st Trooper Skin Selector
	var cust = load("res://scenes/ui/jedi_customizer.tscn").instantiate()
	root.add_child(cust)
	await _save_shot("02_jedi_customizer.png")
	if cust.has_method("set_jedi_wear_robe"):
		cust.call("set_jedi_wear_robe", false)
		await _wait_frames(8)
		await _save_shot("02c_jedi_customizer_no_robe.png")
	if cust.has_method("set_mode"):
		cust.call("set_mode", "trooper")
		await _wait_frames(8)
		await _save_shot("02b_trooper_skin_customizer.png")
	cust.queue_free()
	await _wait_frames(3)

	# 3-9. Temple Arena live Vulkan views
	var arena = load("res://scenes/temple_arena.tscn").instantiate()
	root.add_child(arena)
	await _wait_frames(18)

	var layout := _load_layout()
	var views: Dictionary = layout.get("camera_views", {}) if layout.has("camera_views") else {}

	var cam := Camera3D.new()
	cam.fov = 62.0
	cam.far = 900.0
	arena.add_child(cam)
	cam.current = true

	var shots := [
		["03_grand_hall_battle.png",      views.get("grand_hall", {}),      Vector3(0, 4.2, 18.0),   Vector3(0, 2.2, -10.0)],
		["04_archives_blue_glow.png",     views.get("archives", {}),        Vector3(22.0, 5.2, 10.0), Vector3(34.0, 2.5, -2.0)],
		["05_council_chamber_night.png",  views.get("council", {}),         Vector3(0, 3.6, -34.0),  Vector3(0, 2.4, -44.0)],
		["06_map_room_dark_stealth.png",  views.get("map_room", {}),        Vector3(-22.0, 3.8, -8.0), Vector3(-30.0, 1.8, 10.0)],
		["07_terrace_coruscant_venator.png", views.get("terrace_venator", {}), Vector3(12.0, 4.2, 34.0), Vector3(-8.0, 18.0, 120.0)],
	]
	for s in shots:
		var vdict: Dictionary = s[1] if typeof(s[1]) == TYPE_DICTIONARY else {}
		var pos := _vec3(vdict.get("pos", null), s[2])
		var tgt := _vec3(vdict.get("target", null), s[3])
		cam.fov = float(vdict.get("fov", 62.0))
		cam.global_position = pos
		cam.look_at(tgt, Vector3.UP)
		await _save_shot(s[0])

	# 8. Jedi combat close-up (frame first spawned Jedi)
	cam.fov = 58.0
	var jedis := get_nodes_in_group("jedi")
	if jedis.size() > 0:
		var j: Node3D = jedis[0]
		var forward: Vector3 = -j.global_transform.basis.z
		cam.global_position = j.global_position + forward * 3.6 + Vector3(1.6, 1.8, 0.0)
		cam.look_at(j.global_position + Vector3(0, 1.25, 0), Vector3.UP)
		await _save_shot("08_jedi_combat_closeup.png")

	# 9. Trooper close-up & armor view
	var troopers := get_nodes_in_group("trooper")
	if troopers.size() > 0:
		var t: Node3D = troopers[0]
		var forward: Vector3 = -t.global_transform.basis.z
		cam.global_position = t.global_position + forward * 3.2 + Vector3(-1.4, 1.65, 0.0)
		cam.look_at(t.global_position + Vector3(0, 1.15, 0), Vector3.UP)
		await _save_shot("09_trooper_cover_and_fpv.png")

	arena.queue_free()
	print("[CAPTURE] Complete.")
	quit(0)
