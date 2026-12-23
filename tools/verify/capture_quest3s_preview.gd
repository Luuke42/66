extends SceneTree
## Authentic Meta Quest 3S Standalone (72 Hz Mobile Vulkan) 1st-person preview capture.
## Run with real Godot mobile Vulkan renderer:
##   Godot_v4.8-stable_win64_console.exe --rendering-method mobile --xr-mode off --resolution 1600x900 --path <repo> --script res://tools/verify/capture_quest3s_preview.gd

const OUT_PATH := "res://_renders/godot/quest3s_preview.png"


func _initialize() -> void:
	OS.set_environment("ORDER66_DISABLE_AUTO_UPDATE", "1")
	OS.set_environment("ORDER66_WINDOWED", "1")
	DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_WINDOWED)
	DisplayServer.window_set_size(Vector2i(1600, 900))
	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path("res://_renders/godot"))
	call_deferred("_capture")


func _wait_frames(count: int = 10) -> void:
	for i in count:
		await process_frame


func _capture() -> void:
	var arena := (load("res://scenes/temple_arena.tscn") as PackedScene).instantiate() as Node3D
	root.add_child(arena)
	await _wait_frames(16)

	# Apply exact Meta Quest 3S standalone 72 Hz mobile profile
	var vp := root.get_viewport()
	if vp != null:
		vp.msaa_3d = Viewport.MSAA_2X
		vp.screen_space_aa = Viewport.SCREEN_SPACE_AA_DISABLED

	for we_node in arena.find_children("*", "WorldEnvironment", true, false):
		var we := we_node as WorldEnvironment
		if we != null and we.environment != null:
			var env := we.environment
			env.ssao_enabled = false
			env.ssil_enabled = false
			env.ssr_enabled = false
			env.volumetric_fog_enabled = false
			env.fog_enabled = true
			env.glow_enabled = true
			env.glow_intensity = 0.50
			env.glow_hdr_threshold = 1.15
			env.tonemap_mode = Environment.TONE_MAPPER_AGX

	for l_node in arena.find_children("*", "DirectionalLight3D", true, false):
		var dl := l_node as DirectionalLight3D
		if dl != null:
			dl.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS
			dl.directional_shadow_max_distance = 55.0

	for s_node in arena.find_children("*", "SpotLight3D", true, false):
		var sl := s_node as SpotLight3D
		if sl != null:
			sl.shadow_enabled = false

	var hud := arena.get_node_or_null("HUD") as CanvasLayer
	if hud != null:
		hud.visible = false
	var vignette := arena.find_child("OpticalVignette", true, false) as CanvasItem
	if vignette != null:
		vignette.visible = false

	# 1st-person Quest 3S VR Jedi camera in the Grand Hall
	var cam := Camera3D.new()
	cam.name = "Quest3SPreviewCam"
	cam.fov = 84.0
	cam.near = 0.03
	cam.far = 400.0
	arena.add_child(cam)
	cam.global_position = Vector3(-0.85, 1.66, 17.8)
	cam.look_at(Vector3(0.45, 1.85, -8.0), Vector3.UP)
	cam.current = true

	# Attach sculpted VR Jedi hands directly to the Quest 3S camera
	var hv_script := load("res://scripts/vr/vr_hand_visual.gd") as Script
	var saber_script := load("res://scripts/combat/lightsaber.gd") as Script

	var r_hand := hv_script.new() as Node3D
	r_hand.call("configure", "right", "jedi", true)
	r_hand.position = Vector3(0.32, -0.23, -0.45)
	r_hand.rotation_degrees = Vector3(16.0, -18.0, 12.0)
	r_hand.call("set_grip_pose", 0.95, 0.85, true)
	cam.add_child(r_hand)

	var saber := saber_script.new() as Node3D
	r_hand.add_child(saber)
	saber.call("configure", "res://assets/weapons/hilt_guardian.glb", Color(0.18, 0.56, 1.0))
	saber.transform = Transform3D(Basis(Vector3.RIGHT, deg_to_rad(-28.0)), Vector3(0.0, 0.0, -0.012))
	saber.call("ignite", true)

	var l_hand := hv_script.new() as Node3D
	l_hand.call("configure", "left", "jedi", true)
	l_hand.position = Vector3(-0.30, -0.22, -0.42)
	l_hand.rotation_degrees = Vector3(10.0, -68.0, 16.0)
	l_hand.call("set_grip_pose", 0.30, 0.15, false)
	l_hand.call("update_wrist_hud", 0.88, 0.76, true, false, false)
	cam.add_child(l_hand)

	# 3 live mid-flight blaster bolts illuminating the Grand Hall columns & marble floor (Mobile light budget)
	var bolt_specs := [
		[Vector3(-4.2, 2.2, 11.2), Vector3(0.32, -0.03, -0.95)],
		[Vector3(4.5, 2.8, 6.2), Vector3(-0.36, -0.04, -0.93)],
		[Vector3(-3.6, 2.3, 2.4), Vector3(0.28, -0.02, -0.96)],
	]
	var bolt_script := load("res://scripts/combat/blaster_bolt.gd") as Script
	for bs in bolt_specs:
		var b := bolt_script.call("create", arena, bs[0], bs[1], null, "trooper") as Node3D
		b.set("speed", 0.25)
		b.set("lifetime", 10.0)

	await _wait_frames(12)
	var img := root.get_viewport().get_texture().get_image()
	if img == null or img.is_empty():
		printerr("[QUEST3S] Failed to read viewport image")
		arena.queue_free()
		quit(1)
		return
	var abs_out := ProjectSettings.globalize_path(OUT_PATH)
	var err := img.save_png(abs_out)
	print("[QUEST3S] renderer=%s saved=%s (%dx%d, err=%d)" % [
		RenderingServer.get_current_rendering_method(),
		abs_out,
		img.get_width(),
		img.get_height(),
		err,
	])
	arena.queue_free()
	await _wait_frames(2)
	quit(0 if err == OK else 1)
