extends SceneTree
## Real GPU Vulkan screenshot capture suite for Order 66: Fall of the Temple.
## Run WITHOUT --headless so Forward+ lighting, Glow/Bloom, Volumetric Fog & PBR render cleanly:
##   Godot_v4.8-stable_win64_console.exe --path C:\Users\roese\Documents\Modding\order66 --script res://tools/verify/capture_views.gd

const OUT_DIR := "res://_renders/godot"


func _initialize() -> void:
	OS.set_environment("ORDER66_DISABLE_AUTO_UPDATE", "1")
	OS.set_environment("ORDER66_WINDOWED", "1")
	DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_WINDOWED)
	DisplayServer.window_set_size(Vector2i(1600, 900))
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
	if "--v1230-only" in OS.get_cmdline_user_args():
		await _capture_v1230_vraf_closeup_and_crossplay()
		print("[CAPTURE] v1.23.0 VRAF & Cross-Play subset complete.")
		quit(0)
		return
	if "--v1240-only" in OS.get_cmdline_user_args():
		await _capture_v1240_dismemberment_grip_and_rebind()
		print("[CAPTURE] v1.24.0 Dismemberment, Saber Grip & Rebind UI subset complete.")
		quit(0)
		return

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
	# 2d. Close-up of Jedi hands wrapping around the lightsaber hilt inside the live studio viewport
	var studio_cam := cust.find_child("StudioCamera", true, false) as Camera3D
	if studio_cam == null:
		for n in cust.find_children("*", "Camera3D", true, false):
			studio_cam = n as Camera3D
			break
	if studio_cam != null:
		var saved_pos := studio_cam.global_position
		var saved_basis := studio_cam.global_transform.basis
		var saved_fov := studio_cam.fov
		var skel_c: Skeleton3D = cust.find_children("*", "Skeleton3D", true, false)[0] as Skeleton3D if cust.find_children("*", "Skeleton3D", true, false).size() > 0 else null
		if skel_c != null:
			cust.set_process(false)
			var rh_idx := skel_c.find_bone("RightHand")
			var lh_idx := skel_c.find_bone("LeftHand")
			var hands_mid := skel_c.global_transform * ((skel_c.get_bone_global_pose(rh_idx).origin + skel_c.get_bone_global_pose(lh_idx).origin) * 0.5)
			studio_cam.near = 0.03
			studio_cam.fov = 34.0
			studio_cam.global_position = hands_mid + Vector3(0.32, 0.14, 0.48)
			studio_cam.look_at(hands_mid + Vector3(0.0, 0.02, 0.0), Vector3.UP)
			await _save_shot("08b_jedi_hands_hilt_closeup.png")
			studio_cam.global_transform = Transform3D(saved_basis, saved_pos)
			studio_cam.fov = saved_fov
			cust.set_process(true)
	if cust.has_method("set_jedi_wear_robe"):
		cust.call("set_jedi_wear_robe", false)
		await _wait_frames(8)
		await _save_shot("02c_jedi_customizer_no_robe.png")
	if cust.has_method("set_jedi_head_and_hair"):
		cust.call("set_jedi_head_and_hair", "mh_female_caucasian", "braid_guardian", 2)
		if cust.has_method("set_jedi_wear_robe"):
			cust.call("set_jedi_wear_robe", false)
		await _wait_frames(10)
		await _save_shot("02d_jedi_customizer_hair_heads.png")
	if cust.has_method("set_mode"):
		cust.call("set_mode", "trooper")
		if cust.has_method("set_clone_profile"):
			cust.call("set_clone_profile", {
				"helmet_marking": "501st", "helmet_color": "501st",
				"torso_marking": "501st", "torso_color": "501st",
				"legs_marking": "501st", "legs_color": "501st",
				"visor": "sun_visor", "backpack": "field_backpack", "kama": "kama", "pauldron": "officer",
			}, "gear")
		if cust.has_method("_frame_camera_for_focus"):
			cust.call("_frame_camera_for_focus", "full")
		if cust.has_method("_snap_camera_to_target"):
			cust.call("_snap_camera_to_target")
		await _wait_frames(12)
		await _save_shot("02b_trooper_skin_customizer.png")
	cust.queue_free()
	await _wait_frames(3)

	# 3-9. Temple Arena live Vulkan views
	var arena = load("res://scenes/temple_arena.tscn").instantiate()
	root.add_child(arena)
	current_scene = arena
	await _wait_frames(18)
	if arena.has_method("clear_active_laats"):
		arena.call("clear_active_laats")

	var layout := _load_layout()
	var views: Dictionary = layout.get("camera_views", {}) if layout.has("camera_views") else {}

	var cam := Camera3D.new()
	cam.fov = 62.0
	cam.far = 1400.0
	arena.add_child(cam)
	cam.current = true

	var shots := [
		["03_grand_hall_battle.png",      views.get("grand_hall", {}),          Vector3(-1.8, 2.75, 32.2),  Vector3(0.8, 5.8, -22.0)],
		["17_grand_hall_entrance_battle.png", views.get("grand_hall_entrance", {}), Vector3(-3.6, 2.45, 18.5), Vector3(0.6, 2.2, 37.2)],
		["04_archives_blue_glow.png",     views.get("archives", {}),            Vector3(22.2, 5.85, 0.0),   Vector3(49.5, 5.65, 0.0)],
		["05_council_chamber_night.png",  views.get("council", {}),             Vector3(0, 2.75, -45.6),    Vector3(0, 3.25, -58.0)],
		["06_map_room_dark_stealth.png",  views.get("map_room", {}),            Vector3(-26.4, 3.85, -2.4), Vector3(-34.6, 2.55, -10.6)],
		["07_terrace_coruscant_venator.png", views.get("terrace_venator", {}),  Vector3(-26.8, 3.45, 58.0), Vector3(27.5, 19.5, 34.5)],
		["15_exterior_processional_pad.png", views.get("exterior_causeway", {}), Vector3(-18.5, 4.2, 89.5), Vector3(12.0, 13.5, 44.0)],
		["18_coruscant_skyline_vista.png", {"pos": [0.0, 5.2, 68.0], "target": [28.0, 10.0, 160.0], "fov": 68.0}, Vector3(0.0, 5.2, 68.0), Vector3(28.0, 10.0, 160.0)],
		["11_east_training_fountains.png",   views.get("east_training", {}),    Vector3(52.5, 3.4, 10.5),   Vector3(67.0, 2.2, -3.5)],
		["12_west_sanctum_cloister.png",    views.get("west_sanctum", {}),      Vector3(-44.4, 3.0, -20.9), Vector3(-40.0, 1.6, -31.5)],
		["19_hangar_starfighters.png",      views.get("hangar_hero", {}),       Vector3(82.5, 5.4, 11.5),   Vector3(114.0, 2.2, -2.5)],
		["20_hangar_droids_closeup.png",    views.get("hangar_bays_closeup", {}), Vector3(96.5, 2.6, -6.2), Vector3(106.5, 1.1, -14.5)],
	]
	for s in shots:
		var vdict: Dictionary = s[1] if typeof(s[1]) == TYPE_DICTIONARY else {}
		var pos := _vec3(vdict.get("pos", null), s[2])
		var tgt := _vec3(vdict.get("target", null), s[3])
		cam.fov = float(vdict.get("fov", 62.0))
		cam.global_position = pos
		cam.look_at(tgt, Vector3.UP)
		var demo_bolts: Array[Node] = []
		if s[0] == "03_grand_hall_battle.png":
			var bolt_specs := [
				[Vector3(-4.6, 2.2, 13.5), Vector3(0.35, -0.02, -0.94)],
				[Vector3(4.8, 3.0, 7.0), Vector3(-0.38, -0.04, -0.92)],
				[Vector3(-4.2, 2.6, 0.5), Vector3(0.32, -0.02, -0.95)],
			]
			var bolt_script := load("res://scripts/combat/blaster_bolt.gd") as Script
			for bs in bolt_specs:
				var b := bolt_script.call("create", arena, bs[0], bs[1], null, "trooper") as Node3D
				b.set("speed", 0.25)
				b.set("lifetime", 10.0)
				demo_bolts.append(b)
		await _save_shot(s[0])
		for b in demo_bolts:
			if is_instance_valid(b):
				b.queue_free()

	# 21. Live LAAT/i Gunship hovering over the upgraded Episode III Exterior Terrace Facade
	if arena.has_method("spawn_laat_showcase_for_capture"):
		var showcase_laat: Node3D = arena.call("spawn_laat_showcase_for_capture") as Node3D
		if showcase_laat != null:
			cam.fov = 62.0
			cam.global_position = Vector3(-21.5, 5.0, 68.5)
			cam.look_at(Vector3(-0.5, 3.8, 51.0), Vector3.UP)
			await _wait_frames(12)
			await _save_shot("21_terrace_laat_drop.png")
			if is_instance_valid(showcase_laat):
				showcase_laat.queue_free()
			await _wait_frames(3)

	# 8. Jedi combat close-up (frame first spawned Jedi)
	cam.fov = 58.0
	var jedis := get_nodes_in_group("jedi")
	if jedis.size() > 0:
		var j: Node3D = jedis[0]
		var forward: Vector3 = -j.global_transform.basis.z
		cam.global_position = j.global_position + forward * 3.6 + Vector3(1.6, 1.8, 0.0)
		cam.look_at(j.global_position + Vector3(0, 1.25, 0), Vector3.UP)
		await _save_shot("08_jedi_combat_closeup.png")

	# 9. Trooper close-up & armor view (bind Trooper HUD so reticle & 501st chips match)
	var troopers := get_nodes_in_group("trooper")
	if troopers.size() > 0:
		var t: Node3D = troopers[0]
		var hud: Node = arena.get_node_or_null("HUD")
		if hud != null and hud.has_method("bind_player"):
			hud.call("bind_player", t, "trooper")
		var forward: Vector3 = -t.global_transform.basis.z
		cam.global_position = t.global_position + forward * 3.2 + Vector3(-1.4, 1.65, 0.0)
		cam.look_at(t.global_position + Vector3(0, 1.15, 0), Vector3.UP)
		await _save_shot("09_trooper_cover_and_fpv.png")

	# 16. Live Force Push funnel shockwave VFX mid-blast in the Grand Hall
	var push_temp: Array[Node] = []
	var push_jedi_scene := load("res://scenes/characters/jedi.tscn") as PackedScene
	var push_trooper_scene := load("res://scenes/characters/trooper.tscn") as PackedScene
	if push_jedi_scene != null and push_trooper_scene != null:
		var p_jedi := push_jedi_scene.instantiate() as Node3D
		p_jedi.name = "CapturePushJedi"
		p_jedi.set("is_player_controlled", false)
		p_jedi.set("is_peaceful_npc", true)
		p_jedi.set("ignite_on_spawn", true)
		arena.add_child(p_jedi)
		p_jedi.global_position = Vector3(0.0, 0.05, 11.5)
		p_jedi.rotation = Vector3(0.0, 0.0, 0.0)
		push_temp.append(p_jedi)

		var hud_p: Node = arena.get_node_or_null("HUD")
		if hud_p != null and hud_p.has_method("bind_player"):
			hud_p.call("bind_player", p_jedi, "jedi")

		var fan_specs := [
			Vector3(0.0, 0.05, 6.8),
			Vector3(-2.4, 0.05, 2.2),
			Vector3(2.4, 0.05, 1.8),
			Vector3(-3.6, 0.05, -2.6),
		]
		var fan_troopers: Array[Node3D] = []
		for i in fan_specs.size():
			var pt := push_trooper_scene.instantiate() as Node3D
			pt.name = "CapturePushTrooper_%d" % i
			pt.set("is_player_controlled", false)
			arena.add_child(pt)
			pt.global_position = fan_specs[i]
			pt.rotation = Vector3(0.0, PI, 0.0)
			fan_troopers.append(pt)
			push_temp.append(pt)

		cam.fov = 66.0
		cam.global_position = Vector3(3.15, 2.75, 15.8)
		cam.look_at(Vector3(-0.35, 1.35, 2.8), Vector3.UP)
		await _wait_frames(6)
		var vfx_mgr: Node = root.get_node_or_null("/root/VfxManager")
		# Warm up Force Push funnel shaders & GPU particle pipelines once so the real capture isn't skipped by compile delta.
		if vfx_mgr != null and vfx_mgr.has_method("spawn_force_push_funnel"):
			vfx_mgr.call("spawn_force_push_funnel", Vector3(0.0, 1.28, 11.2), Vector3(0.0, 0.0, -1.0), 17.0, 38.0, 1.0)
			await _wait_frames(3)
			var warm_node: Node = arena.get_node_or_null("ForcePushFunnelVFX")
			if warm_node != null:
				warm_node.free()
			await _wait_frames(2)

		p_jedi.set_physics_process(false)
		var pj_ap := p_jedi.get("anim_player") as AnimationPlayer
		if pj_ap != null and pj_ap.has_animation("jedi_force_push_release"):
			pj_ap.play("jedi_force_push_release", 0.0)
			pj_ap.seek(0.22, true)
			pj_ap.pause()
		var pj_saber := p_jedi.find_child("Lightsaber", true, false)
		if pj_saber != null and pj_saber.has_method("ignite"):
			pj_saber.call("ignite", true)
		var t0_ms := Time.get_ticks_msec()
		if vfx_mgr != null and vfx_mgr.has_method("spawn_force_push_funnel"):
			vfx_mgr.call("spawn_force_push_funnel", Vector3(0.0, 1.28, 11.2), Vector3(0.0, 0.0, -1.0), 17.0, 38.0, 1.0)
		if fan_troopers.size() >= 2:
			fan_troopers[0].call("apply_force_impulse", Vector3(0.0, 3.8, -19.0), p_jedi)
			fan_troopers[1].call("apply_force_impulse", Vector3(-3.8, 3.0, -12.0), p_jedi)
		await _wait_frames(4)
		var live_fx: Node = arena.get_node_or_null("ForcePushFunnelVFX")
		var wave_p := -1.0
		var fade_v := -1.0
		if live_fx != null:
			var o_shell := live_fx.get_node_or_null("OuterFunnelShell") as MeshInstance3D
			if o_shell != null and o_shell.material_override is ShaderMaterial:
				var sm := o_shell.material_override as ShaderMaterial
				wave_p = float(sm.get_shader_parameter("wave_progress"))
				fade_v = float(sm.get_shader_parameter("fade"))
		print("[CAPTURE] ForcePushFunnelVFX alive=%s dt_ms=%d wave=%.3f fade=%.3f" % [str(live_fx != null), Time.get_ticks_msec() - t0_ms, wave_p, fade_v])
		var vp_push := root.get_viewport()
		var img_push := vp_push.get_texture().get_image() if vp_push != null and vp_push.get_texture() != null else null
		if img_push != null and not img_push.is_empty():
			var p_out := ProjectSettings.globalize_path(OUT_DIR + "/16_force_push_funnel_vfx.png")
			var p_err := img_push.save_png(p_out)
			print("[CAPTURE] 16_force_push_funnel_vfx.png (%dx%d, err=%d)" % [img_push.get_width(), img_push.get_height(), p_err])
		for node_tmp in push_temp:
			if is_instance_valid(node_tmp):
				node_tmp.queue_free()
		await _wait_frames(3)

	# 13a / 13c / 13b. Darkened Training Chamber: unlit pitch-black vs sparking cable vs ignited lightsaber
	var bv_dict: Dictionary = views.get("black_vault", {}) if typeof(views.get("black_vault", {})) == TYPE_DICTIONARY else {}
	var bv_pos := _vec3(bv_dict.get("pos", null), Vector3(-51.5, -4.2, 15.2))
	var bv_tgt := _vec3(bv_dict.get("target", null), Vector3(-50.8, -5.3, 6.5))
	cam.fov = float(bv_dict.get("fov", 66.0))
	cam.global_position = bv_pos
	cam.look_at(bv_tgt, Vector3.UP)
	if arena.has_method("set_sparking_cables_override"):
		arena.call("set_sparking_cables_override", "off")
	await _wait_frames(28)
	await _save_shot("13a_black_vault_unlit.png")

	if arena.has_method("set_sparking_cables_override"):
		arena.call("set_sparking_cables_override", "spark")
	await _wait_frames(6)
	await _save_shot("13c_black_vault_cable_spark.png")

	if arena.has_method("set_sparking_cables_override"):
		arena.call("set_sparking_cables_override", "off")
	var vault_jedi: Node3D = null
	var jedi_scene := load("res://scenes/characters/jedi.tscn") as PackedScene
	if jedi_scene != null:
		vault_jedi = jedi_scene.instantiate() as Node3D
		if vault_jedi != null:
			vault_jedi.name = "CaptureVaultJedi"
			vault_jedi.set("is_player_controlled", false)
			vault_jedi.set("is_peaceful_npc", true)
			vault_jedi.set("ignite_on_spawn", false)
			arena.add_child(vault_jedi)
			vault_jedi.global_position = Vector3(-51.2, -6.78, 10.8)
			vault_jedi.look_at(Vector3(bv_pos.x, -6.78, bv_pos.z), Vector3.UP)
			var vsaber := vault_jedi.find_child("Lightsaber", true, false)
			if vsaber != null and vsaber.has_method("ignite"):
				vsaber.call("ignite", true)
	await _wait_frames(18)
	await _save_shot("13b_black_vault_saber_lit.png")
	if is_instance_valid(vault_jedi):
		vault_jedi.queue_free()
	if arena.has_method("set_sparking_cables_override"):
		arena.call("set_sparking_cables_override", "auto")

	current_scene = null
	arena.queue_free()
	await _wait_frames(4)

	# 14. Peaceful Explore Mode (HUD zone pill + standing Jedi NPC + 501st Honor Guard)
	var game_cfg: Node = root.get_node_or_null("/root/GameConfig")
	var saved_mode := str(game_cfg.get("game_mode")) if game_cfg != null else "battle"
	if game_cfg != null:
		game_cfg.set("game_mode", "explore")
		game_cfg.set("preferred_team", "jedi")
	var exp_arena = load("res://scenes/temple_arena.tscn").instantiate()
	root.add_child(exp_arena)
	await _wait_frames(18)
	var exp_cam := Camera3D.new()
	exp_cam.fov = 62.0
	exp_cam.far = 1400.0
	exp_arena.add_child(exp_cam)
	exp_cam.global_position = Vector3(3.4, 2.5, 4.0)
	exp_cam.look_at(Vector3(0.5, 1.5, -14.0), Vector3.UP)
	exp_cam.current = true
	await _save_shot("14_explore_mode_peaceful.png")
	exp_arena.queue_free()
	await _wait_frames(3)
	if game_cfg != null:
		game_cfg.set("game_mode", saved_mode)

	# 10. VR Hands & Weapons Studio Preview (501st Clone gauntlet + DC-15S & Jedi leather gauntlet + ignited hilt + wrist HUD)
	await _capture_vr_hands_preview()
	await _capture_v1230_vraf_closeup_and_crossplay()
	await _capture_v1240_dismemberment_grip_and_rebind()
	print("[CAPTURE] Complete.")
	quit(0)


func _capture_vr_hands_preview() -> void:
	var vp := SubViewport.new()
	vp.size = Vector2i(1600, 900)
	vp.own_world_3d = true
	vp.msaa_3d = Viewport.MSAA_4X
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	root.add_child(vp)

	var studio := Node3D.new()
	vp.add_child(studio)

	var we := WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0.032, 0.042, 0.068)
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.32, 0.40, 0.56)
	env.ambient_light_energy = 0.72
	env.tonemap_mode = Environment.TONE_MAPPER_AGX
	env.glow_enabled = true
	env.glow_intensity = 0.52
	env.glow_hdr_threshold = 1.15
	we.environment = env
	studio.add_child(we)

	var key_l := DirectionalLight3D.new()
	key_l.rotation_degrees = Vector3(-34.0, 28.0, 0.0)
	key_l.light_color = Color(1.0, 0.94, 0.86)
	key_l.light_energy = 2.0
	studio.add_child(key_l)

	var rim_l := DirectionalLight3D.new()
	rim_l.rotation_degrees = Vector3(-18.0, -148.0, 0.0)
	rim_l.light_color = Color(0.45, 0.72, 1.0)
	rim_l.light_energy = 1.4
	studio.add_child(rim_l)

	# Left pair: 501st Clone right gauntlet holding DC-15S + left Clone gauntlet showing wrist micro-HUD
	var hv_script := load("res://scripts/vr/vr_hand_visual.gd") as Script
	var saber_script := load("res://scripts/combat/lightsaber.gd") as Script

	var clone_grp := Node3D.new()
	clone_grp.position = Vector3(-0.34, 0.0, 0.0)
	studio.add_child(clone_grp)

	var c_right := hv_script.new() as Node3D
	c_right.call("configure", "right", "trooper")
	c_right.position = Vector3(0.0, 0.06, 0.0)
	c_right.rotation_degrees = Vector3(6.0, -34.0, -6.0)
	c_right.call("set_grip_pose", 0.92, 0.45, true)
	clone_grp.add_child(c_right)

	if ResourceLoader.exists("res://assets/weapons/dc15s_blaster.glb"):
		var blaster := (load("res://assets/weapons/dc15s_blaster.glb") as PackedScene).instantiate() as Node3D
		if blaster != null:
			blaster.transform = Transform3D.IDENTITY
			c_right.add_child(blaster)

	var c_left := hv_script.new() as Node3D
	c_left.call("configure", "left", "trooper")
	c_left.position = Vector3(0.08, -0.17, 0.14)
	c_left.rotation_degrees = Vector3(8.0, -108.0, 14.0)
	c_left.call("set_grip_pose", 0.30, 0.15, false)
	c_left.call("update_wrist_hud", 0.86, 1.0, false, true, true)
	clone_grp.add_child(c_left)

	# Right pair: Jedi right leather gauntlet holding ignited Guardian lightsaber + left Jedi gauntlet showing HP/Force wrist HUD
	var jedi_grp := Node3D.new()
	jedi_grp.position = Vector3(0.32, 0.0, 0.0)
	studio.add_child(jedi_grp)

	var j_right := hv_script.new() as Node3D
	j_right.call("configure", "right", "jedi")
	j_right.position = Vector3(-0.06, 0.04, 0.02)
	j_right.rotation_degrees = Vector3(8.0, 26.0, 8.0)
	j_right.call("set_grip_pose", 0.96, 0.90, true)
	jedi_grp.add_child(j_right)

	var saber := saber_script.new() as Node3D
	j_right.add_child(saber)
	saber.call("configure", "res://assets/weapons/hilt_guardian.glb", Color(0.18, 0.56, 1.0))
	saber.transform = Transform3D(Basis(Vector3.RIGHT, deg_to_rad(-24.0)), Vector3(0.0, 0.0, -0.012))
	saber.call("ignite", true)

	var j_left := hv_script.new() as Node3D
	j_left.call("configure", "left", "jedi")
	j_left.position = Vector3(0.04, -0.17, 0.14)
	j_left.rotation_degrees = Vector3(8.0, -108.0, 14.0)
	j_left.call("set_grip_pose", 0.30, 0.18, false)
	j_left.call("update_wrist_hud", 0.92, 0.72, true, false, false)
	jedi_grp.add_child(j_left)

	var cam := Camera3D.new()
	cam.fov = 38.0
	cam.position = Vector3(0.0, 0.24, 1.12)
	studio.add_child(cam)
	cam.look_at(Vector3(0.0, 0.02, -0.02), Vector3.UP)
	cam.current = true

	await _wait_frames(12)
	var img := vp.get_texture().get_image()
	var path := OUT_DIR.path_join("10_vr_hands_weapons_preview.png")
	var err := img.save_png(path)
	print("[CAPTURE] 10_vr_hands_weapons_preview.png (%dx%d, err=%d)" % [img.get_width(), img.get_height(), err])
	vp.queue_free()
	await _wait_frames(2)


func _capture_v1230_vraf_closeup_and_crossplay() -> void:
	# Dedicated 22 cm true VR HMD-POV macro audit captures + Desktop Cross-Play VR Avatar IK capture!
	var vp := SubViewport.new()
	vp.size = Vector2i(1600, 900)
	vp.own_world_3d = true
	vp.msaa_3d = Viewport.MSAA_4X
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	root.add_child(vp)

	var studio := Node3D.new()
	vp.add_child(studio)

	var we := WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0.045, 0.056, 0.088)
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.46, 0.52, 0.66)
	env.ambient_light_energy = 0.92
	env.tonemap_mode = Environment.TONE_MAPPER_AGX
	env.glow_enabled = true
	env.glow_intensity = 0.52
	env.glow_hdr_threshold = 1.12
	we.environment = env
	studio.add_child(we)

	# Grounded marble Temple floor deck so physics actors never fall & reflections read naturally
	var floor_body := StaticBody3D.new()
	floor_body.collision_layer = 1
	var fcs := CollisionShape3D.new()
	var fbox := BoxShape3D.new()
	fbox.size = Vector3(24.0, 0.4, 24.0)
	fcs.shape = fbox
	floor_body.position = Vector3(0.0, -0.2, 0.0)
	floor_body.add_child(fcs)
	var fmi := MeshInstance3D.new()
	var fpm := PlaneMesh.new()
	fpm.size = Vector2(24.0, 24.0)
	fmi.mesh = fpm
	fmi.position = Vector3(0.0, 0.2, 0.0)
	var fmat := StandardMaterial3D.new()
	fmat.albedo_color = Color(0.14, 0.13, 0.125)
	fmat.roughness = 0.34
	fmat.metallic = 0.08
	fmi.material_override = fmat
	floor_body.add_child(fmi)
	studio.add_child(floor_body)

	var key_l := DirectionalLight3D.new()
	key_l.rotation_degrees = Vector3(-34.0, 32.0, 0.0)
	key_l.light_color = Color(1.0, 0.94, 0.86)
	key_l.light_energy = 2.35
	studio.add_child(key_l)

	var rim_l := DirectionalLight3D.new()
	rim_l.rotation_degrees = Vector3(-16.0, -142.0, 0.0)
	rim_l.light_color = Color(0.45, 0.76, 1.0)
	rim_l.light_energy = 1.65
	studio.add_child(rim_l)

	var fill_l := OmniLight3D.new()
	fill_l.position = Vector3(0.0, 2.2, 1.6)
	fill_l.light_color = Color(0.86, 0.90, 1.0)
	fill_l.light_energy = 1.4
	fill_l.omni_range = 10.0
	studio.add_child(fill_l)

	var cam := Camera3D.new()
	cam.fov = 56.0
	cam.near = 0.03
	studio.add_child(cam)
	cam.current = true

	var rig_script := load("res://scripts/vr/vr_player_rig.gd") as Script
	var trooper_ps := load("res://scenes/characters/trooper.tscn") as PackedScene
	var jedi_ps := load("res://scenes/characters/jedi.tscn") as PackedScene

	# Shot 17: True VR HMD-POV 28cm macro inspection of Trooper VRAF:
	# Right 1024px 501st gauntlet + DC-15S + glowing 3D Diegetic Blue/Gold Active-Cool Gauge + sweeping needle
	# Left 1024px 501st gauntlet + zero-text 512px Wrist HUD + armed glowing crimson Thermal Detonator!
	var tr := trooper_ps.instantiate() as CharacterBody3D
	tr.set("is_player_controlled", true)
	tr.position = Vector3(0.0, 0.0, 0.0)
	studio.add_child(tr)
	var vr_rig := rig_script.new() as Node3D
	studio.add_child(vr_rig)
	await _wait_frames(3)
	vr_rig.call("bind_to_character", tr)
	await _wait_frames(3)
	tr.set_physics_process(false)
	var tr_cr: Node = tr.get("camera_rig") as Node
	if tr_cr != null and tr_cr.has_method("set_active"):
		tr_cr.call("set_active", false)
	var xr_cam: Camera3D = vr_rig.get("xr_camera") as Camera3D
	if xr_cam != null:
		xr_cam.current = false
	cam.make_current()
	var tr_vis := tr.get_node_or_null("VisualRoot") as Node3D
	if tr_vis != null:
		tr_vis.visible = false
	var r_grip := vr_rig.get("right_grip_ctrl") as Node3D
	var l_grip := vr_rig.get("left_grip_ctrl") as Node3D
	var vraf_h := vr_rig.get("blaster_vraf_handler") as Node
	if r_grip != null:
		r_grip.position = Vector3(0.12, 1.44, -0.35)
		r_grip.rotation_degrees = Vector3(14.0, 32.0, 16.0)
	if l_grip != null:
		l_grip.position = Vector3(-0.14, 1.43, -0.30)
		l_grip.rotation_degrees = Vector3(12.0, -76.0, -10.0)
	# Force overheat mid-sweep so the diegetic 3D Blue/Gold Active-Cooling zones & white needle glow crisply!
	var hmap: Dictionary = tr.get("_weapon_heat_state")
	if hmap.has("dc15s"):
		var dst: Dictionary = hmap["dc15s"]
		dst["heat"] = 0.44
		dst["overheated"] = true
		dst["overheat_progress"] = 0.44
		dst["cool_failed"] = false
	if vraf_h != null and vraf_h.has_method("force_showcase_held_detonator"):
		vraf_h.call("force_showcase_held_detonator", true)
	var l_vis := vr_rig.get("left_hand_vis") as Node
	if l_vis != null and l_vis.has_method("update_wrist_hud"):
		l_vis.call("update_wrist_hud", 0.84, 1.0, false, true, true, true, true)
	await _wait_frames(3)
	var mid_tr := (r_grip.global_position + l_grip.global_position) * 0.5 + Vector3(0.0, 0.03, -0.02)
	cam.fov = 54.0
	cam.global_position = mid_tr + Vector3(0.0, 0.14, 0.42)
	cam.look_at(mid_tr, Vector3.UP)
	cam.make_current()
	await _wait_frames(10)
	var img_tr := vp.get_texture().get_image()
	var err_tr := img_tr.save_png(OUT_DIR.path_join("17_v1230_vr_closeup_trooper_vraf.png"))
	print("[CAPTURE] 17_v1230_vr_closeup_trooper_vraf.png (%dx%d, err=%d)" % [img_tr.get_width(), img_tr.get_height(), err_tr])

	# Shot 18: True VR HMD-POV 28cm macro inspection of Jedi VRAF:
	# Right 1024px stitched leather hand + bronze buckle + Hero 48-seg Lightsaber hilt/emitter plasma
	# Left 1024px stitched leather hand + zero-text 512px green-HP / blue-Force Wrist HUD!
	vr_rig.call("unbind")
	tr.queue_free()
	await _wait_frames(2)

	var jedi := jedi_ps.instantiate() as CharacterBody3D
	jedi.set("is_player_controlled", true)
	jedi.set("ignite_on_spawn", false)
	jedi.position = Vector3(0.0, 0.0, 0.0)
	studio.add_child(jedi)
	await _wait_frames(3)
	vr_rig.call("bind_to_character", jedi)
	await _wait_frames(3)
	jedi.set_physics_process(false)
	var j_cr: Node = jedi.get("camera_rig") as Node
	if j_cr != null and j_cr.has_method("set_active"):
		j_cr.call("set_active", false)
	if xr_cam != null:
		xr_cam.current = false
	cam.make_current()
	var j_vis := jedi.get_node_or_null("VisualRoot") as Node3D
	if j_vis != null:
		j_vis.visible = false
	var jsaber: Node = jedi.get("lightsaber") as Node
	if jsaber != null and jsaber.has_method("ignite"):
		jsaber.call("ignite", true)
	if r_grip != null:
		r_grip.position = Vector3(0.13, 1.44, -0.34)
		r_grip.rotation_degrees = Vector3(-18.0, 32.0, 14.0)
	if l_grip != null:
		l_grip.position = Vector3(-0.13, 1.44, -0.30)
		l_grip.rotation_degrees = Vector3(14.0, -96.0, 14.0)
	if l_vis != null and l_vis.has_method("update_wrist_hud"):
		l_vis.call("update_wrist_hud", 0.92, 0.76, true, false, false, true, true)
	await _wait_frames(3)
	var mid_j := (r_grip.global_position + l_grip.global_position) * 0.5 + Vector3(0.0, 0.06, -0.02)
	cam.fov = 52.0
	cam.global_position = mid_j + Vector3(0.0, 0.13, 0.36)
	cam.look_at(mid_j, Vector3.UP)
	cam.make_current()
	await _wait_frames(10)
	var img_j := vp.get_texture().get_image()
	var err_j := img_j.save_png(OUT_DIR.path_join("18_v1230_vr_closeup_jedi_saber.png"))
	print("[CAPTURE] 18_v1230_vr_closeup_jedi_saber.png (%dx%d, err=%d)" % [img_j.get_width(), img_j.get_height(), err_j])

	# Shot 19: Desktop 3rd-Person Cross-Play View of Remote VR Jedi + Remote VR Clone facing camera, driven live by VRAvatarIKModifier!
	vr_rig.call("unbind")
	vr_rig.queue_free()
	if j_vis != null:
		j_vis.visible = true
	jedi.set("is_player_controlled", true)
	jedi.set("peer_id", 2)
	jedi.global_position = Vector3(-0.78, 0.0, 0.0)
	jedi.rotation.y = PI - deg_to_rad(16.0)
	jedi.call("apply_remote_vr_pose",
		Quaternion.from_euler(Vector3(-0.08, 0.18, 0.04)),
		Vector3(0.28, 1.48, -0.44),
		Quaternion.from_euler(Vector3(-0.22, -0.15, 0.28)),
		Vector3(-0.32, 1.32, -0.48),
		Quaternion.IDENTITY,
		0,
		true
	)
	var tr2 := trooper_ps.instantiate() as CharacterBody3D
	tr2.set("is_player_controlled", true)
	tr2.set("peer_id", 3)
	studio.add_child(tr2)
	tr2.global_position = Vector3(0.78, 0.0, 0.0)
	tr2.rotation.y = PI + deg_to_rad(20.0)
	tr2.set_physics_process(false)
	await _wait_frames(3)
	var tr2_cr: Node = tr2.get("camera_rig") as Node
	if tr2_cr != null and tr2_cr.has_method("set_active"):
		tr2_cr.call("set_active", false)
	tr2.call("apply_remote_vr_pose",
		Quaternion.from_euler(Vector3(-0.06, -0.16, 0.0)),
		Vector3(0.20, 1.34, -0.34),
		Quaternion.IDENTITY,
		Vector3(-0.06, 1.36, -0.58),
		Quaternion.IDENTITY,
		2,
		true
	)
	jedi.call("_sync_remote_vr_saber")
	tr2.call("_update_weapon_pose", 0.016)
	cam.fov = 44.0
	cam.global_position = Vector3(0.0, 1.38, 3.15)
	cam.look_at(Vector3(0.0, 1.15, 0.0), Vector3.UP)
	cam.make_current()
	await _wait_frames(12)
	var img_xp := vp.get_texture().get_image()
	var err_xp := img_xp.save_png(OUT_DIR.path_join("19_v1230_vr_crossplay_avatars.png"))
	print("[CAPTURE] 19_v1230_vr_crossplay_avatars.png (%dx%d, err=%d)" % [img_xp.get_width(), img_xp.get_height(), err_xp])

	jedi.queue_free()
	tr2.queue_free()
	vp.queue_free()
	await _wait_frames(2)


func _capture_v1240_dismemberment_grip_and_rebind() -> void:
	var vp := SubViewport.new()
	vp.size = Vector2i(1600, 900)
	vp.own_world_3d = true
	vp.msaa_3d = Viewport.MSAA_4X
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	root.add_child(vp)

	var studio := Node3D.new()
	vp.add_child(studio)

	var we := WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0.045, 0.056, 0.088)
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.46, 0.52, 0.66)
	env.ambient_light_energy = 0.94
	env.tonemap_mode = Environment.TONE_MAPPER_AGX
	env.glow_enabled = true
	env.glow_intensity = 0.55
	env.glow_hdr_threshold = 1.10
	we.environment = env
	studio.add_child(we)

	var floor_body := StaticBody3D.new()
	floor_body.collision_layer = 1
	var fcs := CollisionShape3D.new()
	var fbox := BoxShape3D.new()
	fbox.size = Vector3(24.0, 0.4, 24.0)
	fcs.shape = fbox
	floor_body.position = Vector3(0.0, -0.2, 0.0)
	floor_body.add_child(fcs)
	var fmi := MeshInstance3D.new()
	var fpm := PlaneMesh.new()
	fpm.size = Vector2(24.0, 24.0)
	fmi.mesh = fpm
	fmi.position = Vector3(0.0, 0.2, 0.0)
	var fmat := StandardMaterial3D.new()
	fmat.albedo_color = Color(0.14, 0.13, 0.125)
	fmat.roughness = 0.34
	fmat.metallic = 0.08
	fmi.material_override = fmat
	floor_body.add_child(fmi)
	studio.add_child(floor_body)

	var key_l := DirectionalLight3D.new()
	key_l.rotation_degrees = Vector3(-34.0, 32.0, 0.0)
	key_l.light_color = Color(1.0, 0.94, 0.86)
	key_l.light_energy = 2.35
	studio.add_child(key_l)

	var rim_l := DirectionalLight3D.new()
	rim_l.rotation_degrees = Vector3(-16.0, -142.0, 0.0)
	rim_l.light_color = Color(0.45, 0.76, 1.0)
	rim_l.light_energy = 1.75
	studio.add_child(rim_l)

	var fill_l := OmniLight3D.new()
	fill_l.position = Vector3(0.0, 2.0, 1.6)
	fill_l.light_color = Color(0.88, 0.92, 1.0)
	fill_l.light_energy = 1.45
	fill_l.omni_range = 10.0
	studio.add_child(fill_l)

	var cam := Camera3D.new()
	cam.fov = 44.0
	cam.near = 0.03
	studio.add_child(cam)
	cam.make_current()

	var trooper_ps := load("res://scenes/characters/trooper.tscn") as PackedScene
	var jedi_ps := load("res://scenes/characters/jedi.tscn") as PackedScene
	var rig_script := load("res://scripts/vr/vr_player_rig.gd") as Script
	var dism_scr := load("res://scripts/combat/dismemberment_system.gd") as Script

	# Shot 20: Exact-Plane Diagonal Lightsaber Dismemberment on a 501st Clone Trooper (glowing molten seam + cauterized cap + severed upper torso!)
	var tr_d := trooper_ps.instantiate() as CharacterBody3D
	tr_d.set("is_player_controlled", false)
	tr_d.position = Vector3(0.0, 0.0, 0.0)
	tr_d.rotation.y = PI + deg_to_rad(14.0)
	studio.add_child(tr_d)
	await _wait_frames(5)
	tr_d.set_physics_process(false)
	var diag_n := Vector3(-0.46, 0.86, 0.22).normalized()
	dism_scr.call("try_dismember", tr_d, Vector3(0.0, 1.15, 0.0), diag_n, Vector3(4.4, 1.2, -0.5), Color(0.18, 0.62, 1.0), true)
	var sev_d := tr_d.get_meta("o66_severed_piece") as RigidBody3D if tr_d.has_meta("o66_severed_piece") else null
	if sev_d != null:
		sev_d.freeze = true
		sev_d.global_position += diag_n * 0.34 + Vector3(0.24, 0.14, 0.06)
		sev_d.rotate_z(-0.34)
		sev_d.rotate_y(0.28)
	cam.fov = 42.0
	cam.global_position = Vector3(0.15, 1.48, 2.25)
	cam.look_at(Vector3(0.08, 1.14, 0.0), Vector3.UP)
	cam.make_current()
	await _wait_frames(10)
	var img_d := vp.get_texture().get_image()
	var err_d := img_d.save_png(OUT_DIR.path_join("20_v1240_dismemberment_exact_plane.png"))
	print("[CAPTURE] 20_v1240_dismemberment_exact_plane.png (%dx%d, err=%d)" % [img_d.get_width(), img_d.get_height(), err_d])
	if sev_d != null and is_instance_valid(sev_d):
		sev_d.queue_free()
	tr_d.queue_free()
	await _wait_frames(2)

	# Shot 21: Extreme 20cm Macro of Upgraded Sculpted Jedi Hands in Persistent 2-Handed Lightsaber Grip!
	var jedi := jedi_ps.instantiate() as CharacterBody3D
	jedi.set("is_player_controlled", true)
	jedi.set("ignite_on_spawn", false)
	jedi.position = Vector3(0.0, 0.0, 0.0)
	studio.add_child(jedi)
	var vr_rig := rig_script.new() as Node3D
	studio.add_child(vr_rig)
	await _wait_frames(3)
	vr_rig.call("bind_to_character", jedi)
	await _wait_frames(3)
	jedi.set_physics_process(false)
	var j_cr: Node = jedi.get("camera_rig") as Node
	if j_cr != null and j_cr.has_method("set_active"):
		j_cr.call("set_active", false)
	var xr_cam: Camera3D = vr_rig.get("xr_camera") as Camera3D
	if xr_cam != null:
		xr_cam.current = false
	var j_vis := jedi.get_node_or_null("VisualRoot") as Node3D
	if j_vis != null:
		j_vis.visible = false
	var jsaber: Node = jedi.get("lightsaber") as Node
	if jsaber != null and jsaber.has_method("ignite"):
		jsaber.call("ignite", true)
	var r_grip := vr_rig.get("right_grip_ctrl") as Node3D
	var l_grip := vr_rig.get("left_grip_ctrl") as Node3D
	if r_grip != null:
		r_grip.position = Vector3(0.06, 1.44, -0.34)
		r_grip.rotation_degrees = Vector3(-16.0, 26.0, 12.0)
	if l_grip != null:
		l_grip.position = Vector3(0.02, 1.33, -0.32)
		l_grip.rotation_degrees = Vector3(-16.0, 26.0, 12.0)
	var sh := vr_rig.get("saber_handler") as Node
	if sh != null:
		sh.set_physics_process(false)
		sh.set("is_two_handed", true)
	await _wait_frames(5)
	var grip_center := r_grip.global_position + Vector3(-0.02, -0.04, -0.01)
	cam.fov = 44.0
	cam.global_position = grip_center + Vector3(-0.20, 0.14, 0.36)
	cam.look_at(grip_center + Vector3(0.0, 0.01, 0.0), Vector3.UP)
	cam.make_current()
	await _wait_frames(10)
	var img_g := vp.get_texture().get_image()
	var err_g := img_g.save_png(OUT_DIR.path_join("21_v1240_vr_saber_grip_1h_2h.png"))
	print("[CAPTURE] 21_v1240_vr_saber_grip_1h_2h.png (%dx%d, err=%d)" % [img_g.get_width(), img_g.get_height(), err_g])

	vr_rig.call("unbind")
	vr_rig.queue_free()
	jedi.queue_free()
	vp.queue_free()
	await _wait_frames(2)

	# Shot 22: Interactive Controls & Keybindings UI (VR & Desktop/Gamepad full rebinding!)
	var pm_scr := load("res://scripts/ui/pause_menu.gd") as Script
	var pm := pm_scr.new() as CanvasLayer
	root.add_child(pm)
	await _wait_frames(3)
	pm.call("open_pause")
	pm.call("_show_controls_card")
	var rbp := pm.get("_controls_rebind_panel") as Control
	if rbp != null and rbp.has_method("select_tab"):
		rbp.call("select_tab", "vr")
	await _save_shot("22_v1240_controls_rebind_ui.png")
	pm.call("close_pause")
	pm.queue_free()
	await _wait_frames(2)
