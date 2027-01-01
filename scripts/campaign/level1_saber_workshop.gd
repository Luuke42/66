class_name Level1SaberWorkshop
extends CampaignLevelBase
## Chapter I — The Forge of Ilum (Galaxy's Edge VR + Non-VR Lightsaber Workshop, v3.0.0).
##
## Features:
## - Dedicated Coruscant Jedi Temple Lightsaber Workshop (`temple_saber_workshop.glb`)
##   with interactive `saber_workbench.glb` at (0, 0, 0).
## - Cinematic Opening Beat: Master Mace Windu (with purple electrum saber) & Professor Huyang
##   receive an urgent holographic transmission from Anakin Skywalker on the workbench holo-pad;
##   Mace departs through the hydraulic sliding `WorkshopBlastDoorLeft/Right` doors.
## - 6-Step Galaxy's Edge Interactive Lightsaber Forge (100% playable in VR & Non-VR):
##     1. Kyber Crystal (6 glowing rotating faceted Ilum crystals)
##     2. Emitter (Graflex / Obi-Wan Thin-Neck / High Republic)
##     3. Switch (Graflex Clamp / Kenobi Clamp / Electrum Gold Collar)
##     4. Sleeve (T-Track Grips / Bantha Leather / Wookiee Brylark Wood)
##     5. Pommel (Graflex D-Ring / Kenobi Gear Cube / ROTJ Beveled Cap)
##     6. First Ignition (physically press `WorkbenchIgnitionButton` or grab hilt / press E)
## - Order 66 Cliffhanger Transition: 2.5s after ignition, crimson emergency strobes + alarm +
##   blaster fire scorching the blast doors -> transitions smoothly to Level 2 (Temple Escape).

signal forge_step_changed(step: int, slot_name: String)
signal forge_part_snapped(slot_name: String, part_id: String)
signal forge_blade_ignited(forged_saber: Dictionary)
signal order66_alarm_triggered()

enum WorkshopPhase {
	INTRO_MACE,
	INTRO_ANAKIN_HOLO,
	INTRO_MACE_DEPART,
	FORGE_ACTIVE,
	IGNITED_SURGE,
	ORDER66_ALARM,
	TRANSITIONING,
}

const WORKSHOP_GLB_PATH := "res://assets/environment/temple_saber_workshop.glb"
const WORKBENCH_GLB_PATH := "res://assets/environment/props/saber_workbench.glb"
const HUYANG_GLB_PATH := "res://assets/characters/huyang.glb"
const MACE_GLB_PATH := "res://assets/characters/mace_windu.glb"
const ANAKIN_BODY_GLB_PATH := "res://assets/characters/jedi_body_male.glb"
const ANAKIN_HEAD_GLB_PATH := "res://assets/characters/jedi_heads/head_human_male_b.glb"
const KYBER_GLB_PATH := "res://assets/weapons/saber_parts/kyber_crystal.glb"
const KYBER_SHADER_PATH := "res://assets/shaders/kyber_crystal.gdshader"
const HOLO_SHADER_PATH := "res://assets/shaders/temple_hologram.gdshader"

# Exact physical anchor coordinates matching temple_saber_workshop.glb & saber_workbench.glb
const PLAYER_STAND_POS := Vector3(0.0, 0.05, 1.05)
const MACE_START_POS := Vector3(-1.85, 0.0, -0.95)
const HUYANG_POS := Vector3(0.0, 0.0, -1.05)
const BLAST_DOOR_CENTER := Vector3(0.0, 0.0, -6.80)
const BLAST_DOOR_SLIDE_X := 1.55

const CRADLE_POS := Vector3(0.00, 1.110, -0.090)
const HOLO_PAD_POS := Vector3(-0.69, 0.980, -0.11)
const IGNITION_BTN_POS := Vector3(0.72, 1.010, 0.14)
const IGNITION_BTN_PRESS_DY := -0.015

const TRAY_POSITIONS := {
	"crystal": Vector3(-0.45, 0.955, 0.17),
	"emitter": Vector3(-0.22, 0.950, 0.24),
	"switch":  Vector3(0.00, 0.950, 0.27),
	"sleeve":  Vector3(0.22, 0.950, 0.24),
	"pommel":  Vector3(0.44, 0.950, 0.17),
}

const STEP_SLOTS := ["", "crystal", "emitter", "switch", "sleeve", "pommel", "ignite"]

const CRYSTAL_CHOICES := [
	{"id": "blue",   "name": "Guardian Blue",   "color": Color(0.18, 0.56, 1.00)},
	{"id": "green",  "name": "Consular Green",  "color": Color(0.16, 0.96, 0.30)},
	{"id": "purple", "name": "Amethyst Purple", "color": Color(0.62, 0.16, 1.00)},
	{"id": "cyan",   "name": "Ilum Cyan",       "color": Color(0.24, 0.88, 1.00)},
	{"id": "yellow", "name": "Sentinel Yellow", "color": Color(1.00, 0.86, 0.14)},
	{"id": "orange", "name": "Solaris Orange",  "color": Color(1.00, 0.42, 0.08)},
]

const PART_CHOICES := {
	"emitter": [
		{"id": "anakin_graflex",  "name": "Guardian Graflex",    "path": "res://assets/weapons/saber_parts/emitter_anakin_graflex.glb",  "center_y": 0.128},
		{"id": "obiwan_thinneck", "name": "Kenobi Thin-Neck",    "path": "res://assets/weapons/saber_parts/emitter_obiwan_thinneck.glb", "center_y": 0.130},
		{"id": "high_republic",   "name": "High Republic Crest", "path": "res://assets/weapons/saber_parts/emitter_high_republic.glb",   "center_y": 0.128},
	],
	"switch": [
		{"id": "graflex_clamp",   "name": "Graflex Clamp",        "path": "res://assets/weapons/saber_parts/switch_graflex_clamp.glb",  "center_y": 0.053},
		{"id": "obiwan_clamp",    "name": "Kenobi Control Box",   "path": "res://assets/weapons/saber_parts/switch_obiwan_clamp.glb",   "center_y": 0.053},
		{"id": "mace_gold_band",  "name": "Electrum Gold Collar", "path": "res://assets/weapons/saber_parts/switch_mace_gold_band.glb", "center_y": 0.053},
	],
	"sleeve": [
		{"id": "t_track_grips",   "name": "Graflex T-Tracks",   "path": "res://assets/weapons/saber_parts/sleeve_t_track_grips.glb", "center_y": -0.035},
		{"id": "leather_wrap",    "name": "Bantha Leather",     "path": "res://assets/weapons/saber_parts/sleeve_leather_wrap.glb",  "center_y": -0.035},
		{"id": "wood_brylark",    "name": "Brylark Wood",       "path": "res://assets/weapons/saber_parts/sleeve_wood_brylark.glb",  "center_y": -0.035},
	],
	"pommel": [
		{"id": "graflex_dring",    "name": "Graflex D-Ring",     "path": "res://assets/weapons/saber_parts/pommel_graflex_dring.glb",    "center_y": -0.110},
		{"id": "obiwan_gear_cube", "name": "Kenobi Gear Cap",    "path": "res://assets/weapons/saber_parts/pommel_obiwan_gear_cube.glb", "center_y": -0.110},
		{"id": "luke_beveled_cap", "name": "Beveled Crown Cap",  "path": "res://assets/weapons/saber_parts/pommel_luke_beveled_cap.glb", "center_y": -0.110},
	],
}

const VR_GRAB_RADIUS := 0.19
const VR_CRADLE_SNAP_RADIUS := 0.25
const VR_BUTTON_PRESS_RADIUS := 0.15

var phase: WorkshopPhase = WorkshopPhase.INTRO_MACE
var current_step: int = 0 # 0 = intro, 1..5 = forge parts, 6 = ignite, 7 = ignited
var selected_indices: Dictionary = {
	"crystal": 0,
	"emitter": 0,
	"switch": 0,
	"sleeve": 0,
	"pommel": 0,
}
var snapped_slots: Dictionary = {
	"crystal": "",
	"emitter": "",
	"switch": "",
	"sleeve": "",
	"pommel": "",
}
var is_blade_ignited: bool = false
var order66_alarm_active: bool = false
var blast_doors_open: bool = false

# Scene & architectural nodes
var _env_root: Node3D = null
var _props_root: Node3D = null
var _vfx_root: Node3D = null
var _workshop_root: Node3D = null
var _workbench_root: Node3D = null
var _blast_door_left: Node3D = null
var _blast_door_right: Node3D = null
var _blast_door_left_base_pos: Vector3 = Vector3.ZERO
var _blast_door_right_base_pos: Vector3 = Vector3.ZERO
var _ignition_btn_mesh: Node3D = null
var _ignition_btn_base_pos: Vector3 = Vector3.ZERO

# Lighting nodes (switched to crimson strobe on Order 66 cliffhanger!)
var _workshop_lights: Array[Light3D] = []
var _workshop_light_base_colors: Array[Color] = []
var _workshop_light_base_energies: Array[float] = []
var _workbench_key_spot: SpotLight3D = null
var _tray_guide_ring: MeshInstance3D = null
var _tray_guide_mat: StandardMaterial3D = null
var _cradle_light: OmniLight3D = null

# Characters & Hologram
var _mace_npc: Node3D = null
var _mace_saber: Lightsaber = null
var _huyang_npc: Node3D = null
var _anakin_holo_root: Node3D = null
var _anakin_holo_light: OmniLight3D = null
var _anakin_holo_mats: Array[ShaderMaterial] = []

# Workbench 3D forge nodes
var _cradle_root: Node3D = null
var _cradle_hilt_pivot: Node3D = null
var _cradle_rings: Array[MeshInstance3D] = []
var _cradle_core_crystal: Node3D = null
var _cradle_part_nodes: Dictionary = {}
var _forged_saber_node: Lightsaber = null
var _tray_crystal_nodes: Array[Node3D] = []
var _tray_part_nodes: Dictionary = {} # slot -> Array[Node3D]
var _tray_crystal_light: OmniLight3D = null

# Desktop Forge Camera & Minimal Diegetic Workbench Strip
var _forge_camera: Camera3D = null
var _forge_cam_target_pos: Vector3 = Vector3(0.0, 1.54, 1.42)
var _forge_cam_look_at: Vector3 = Vector3(-0.35, 1.15, -0.40)
var _forge_ui_panel: PanelContainer = null
var _forge_step_lbl: Label = null
var _forge_choice_row: HBoxContainer = null
var _forge_choice_btns: Array[Button] = []
var _forge_confirm_btn: Button = null
var _forge_hint_lbl: Label = null
var _vr_prompt_lbl: Label3D = null

# VR Physical Grab state
var _vr_held_hand: String = "" # "" | "left" | "right"
var _vr_held_slot: String = ""
var _vr_held_variant: int = 0
var _vr_held_node: Node3D = null
var _vr_held_origin_pos: Vector3 = Vector3.ZERO
var _vr_prev_skip_pressed: bool = false
var _vr_btn_debounce: float = 0.0

# Timers & Clocks
var _clock: float = 0.0
var _phase_timer: float = 0.0
var _mace_walk_t: float = 0.0
var _alarm_strobe_clock: float = 0.0
var _door_scorch_cd: float = 0.0
var _transition_started: bool = false


func _ready() -> void:
	level_index = 1
	_capture_mouse_on_desktop = false
	super._ready()
	add_to_group("level1_workshop")

	_resolve_roots()
	_setup_workshop_environment()
	_build_workshop_and_workbench()
	_build_cradle_and_trays()
	_spawn_story_characters_and_hologram()

	setup_player_and_vr(PLAYER_STAND_POS, 0.0, false)
	_hide_player_personal_saber_for_forge()
	_setup_desktop_forge_camera()
	_build_desktop_forge_selector()
	_build_vr_workbench_prompt()

	if not is_vr_active() and DisplayServer.get_name() != "headless":
		GameConfig.set_gameplay_input_blocked(true, "level1_forge")
		Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	if DisplayServer.get_name() != "headless" and AudioManager != null:
		AudioManager.play_music("temple_ambient_theme")

	show_campaign_message("CHAPTER I — THE FORGE OF ILUM", 3.6)
	_begin_story_intro()


func _exit_tree() -> void:
	GameConfig.set_gameplay_input_blocked(false, "level1_forge")
	super._exit_tree()


func _process(delta: float) -> void:
	super._process(delta)
	_clock += delta
	_animate_workshop_props(delta)
	_tick_story_and_alarm(delta)
	if is_vr_active():
		_tick_vr_forge_interaction(delta)
	else:
		_tick_desktop_camera(delta)


func _unhandled_input(event: InputEvent) -> void:
	if get_tree() != null and get_tree().paused:
		return
	if is_vr_active():
		return

	# Allow skipping opening story sequence cleanly on replay
	if phase in [WorkshopPhase.INTRO_MACE, WorkshopPhase.INTRO_ANAKIN_HOLO, WorkshopPhase.INTRO_MACE_DEPART]:
		if event is InputEventKey and (event as InputEventKey).pressed and not (event as InputEventKey).echo:
			var kc := (event as InputEventKey).keycode
			if kc == KEY_SPACE or kc == KEY_ENTER or kc == KEY_KP_ENTER:
				skip_story_intro()
				get_viewport().set_input_as_handled()
		return

	if phase != WorkshopPhase.FORGE_ACTIVE:
		return

	if event is InputEventKey and (event as InputEventKey).pressed and not (event as InputEventKey).echo:
		var kc := (event as InputEventKey).keycode
		if kc == KEY_A or kc == KEY_LEFT:
			_cycle_current_step_choice(-1)
			get_viewport().set_input_as_handled()
		elif kc == KEY_D or kc == KEY_RIGHT:
			_cycle_current_step_choice(1)
			get_viewport().set_input_as_handled()
		elif kc == KEY_E or kc == KEY_ENTER or kc == KEY_KP_ENTER or kc == KEY_SPACE:
			if current_step == 6:
				forge_ignite_blade()
			else:
				forge_snap_current_step()
			get_viewport().set_input_as_handled()
	elif event is InputEventJoypadButton and (event as InputEventJoypadButton).pressed:
		var jb := (event as InputEventJoypadButton).button_index
		if jb == JOY_BUTTON_DPAD_LEFT or jb == JOY_BUTTON_LEFT_SHOULDER:
			_cycle_current_step_choice(-1)
			get_viewport().set_input_as_handled()
		elif jb == JOY_BUTTON_DPAD_RIGHT or jb == JOY_BUTTON_RIGHT_SHOULDER:
			_cycle_current_step_choice(1)
			get_viewport().set_input_as_handled()
		elif jb == JOY_BUTTON_A or jb == JOY_BUTTON_X:
			if current_step == 6:
				forge_ignite_blade()
			else:
				forge_snap_current_step()
			get_viewport().set_input_as_handled()


# ==============================================================================
# PUBLIC TESTABLE FORGE API (FOR VR, DESKTOP & HEADLESS SUITE [59])
# ==============================================================================

func skip_story_intro() -> void:
	if phase == WorkshopPhase.FORGE_ACTIVE or phase == WorkshopPhase.IGNITED_SURGE or phase == WorkshopPhase.ORDER66_ALARM or phase == WorkshopPhase.TRANSITIONING:
		return
	stop_all_campaign_audio()
	_set_anakin_hologram_visible(false)
	_set_blast_doors_slide(0.0)
	if is_instance_valid(_mace_npc):
		_mace_npc.visible = false
	_enter_forge_phase()


func forge_select_part(slot: String, variant_idx: int) -> Dictionary:
	var norm := _normalize_slot(slot)
	if norm.is_empty():
		return {}
	var choices := _get_choices_for_slot(norm)
	if choices.is_empty():
		return {}
	var wrapped := posmod(variant_idx, choices.size())
	selected_indices[norm] = wrapped
	var entry: Dictionary = choices[wrapped]

	if norm == "crystal":
		var col_id := str(entry.get("id", "blue"))
		_update_crystal_tray_selection(wrapped)
		if DisplayServer.get_name() != "headless" and AudioManager != null and AudioManager.has_method("play_kyber_select"):
			AudioManager.call("play_kyber_select", col_id, -8.0)
	else:
		_update_part_tray_selection(norm, wrapped)
		if DisplayServer.get_name() != "headless":
			play_campaign_audio("camp_part_snap", "", "", TRAY_POSITIONS.get(norm, Vector3.ZERO), false)

	_refresh_forge_ui()
	return entry.duplicate(true)


func forge_snap_current_step() -> Dictionary:
	if phase in [WorkshopPhase.INTRO_MACE, WorkshopPhase.INTRO_ANAKIN_HOLO, WorkshopPhase.INTRO_MACE_DEPART]:
		skip_story_intro()
	if phase != WorkshopPhase.FORGE_ACTIVE:
		return get_forge_state()
	if current_step < 1 or current_step > 5:
		return get_forge_state()

	var slot: String = str(STEP_SLOTS[current_step])
	var choices := _get_choices_for_slot(slot)
	var idx := clampi(int(selected_indices.get(slot, 0)), 0, maxi(0, choices.size() - 1))
	var chosen: Dictionary = choices[idx]
	var chosen_id := str(chosen.get("id", ""))
	snapped_slots[slot] = chosen_id

	if slot == "crystal":
		_snap_crystal_into_cradle(chosen)
		play_campaign_audio("camp_crystal_seat", "", "", CRADLE_POS, true)
		if DisplayServer.get_name() != "headless" and AudioManager != null and AudioManager.has_method("play_kyber_select"):
			AudioManager.call("play_kyber_select", chosen_id, -6.0)
	else:
		_snap_part_into_cradle(slot, chosen)
		play_campaign_audio("camp_part_snap", "", "", CRADLE_POS, true)

	if DisplayServer.get_name() != "headless" and VfxManager != null:
		if VfxManager.has_method("spawn_sparks"):
			VfxManager.call("spawn_sparks", CRADLE_POS, Vector3.UP, 14)
		if VfxManager.has_method("spawn_force_ring"):
			VfxManager.call("spawn_force_ring", CRADLE_POS, Vector3.UP, 0.55)
	if is_vr_active() and XRManager != null:
		XRManager.trigger_haptic("left", 0.55, 0.12, 160.0)
		XRManager.trigger_haptic("right", 0.55, 0.12, 160.0)

	forge_part_snapped.emit(slot, chosen_id)
	current_step += 1

	if current_step <= 5:
		_update_active_step_guidance()
	else:
		# All 5 components snapped -> assemble gleaming live Lightsaber in the cradle for Step 6 Ignition!
		_assemble_final_cradle_lightsaber()
		_update_active_step_guidance()
		play_campaign_audio(
			"camp_huyang_complete",
			"PROFESSOR HUYANG",
			"Magnificent balance! Your blade awaits its first ignition — press the activation stud when ready."
		)

	_refresh_forge_ui()
	return get_forge_state()


func forge_ignite_blade() -> bool:
	if is_blade_ignited:
		return true
	if phase in [WorkshopPhase.INTRO_MACE, WorkshopPhase.INTRO_ANAKIN_HOLO, WorkshopPhase.INTRO_MACE_DEPART]:
		skip_story_intro()
	# Ensure every slot has a valid selected component even if ignited programmatically
	for step_i in range(1, 6):
		var slot: String = str(STEP_SLOTS[step_i])
		if str(snapped_slots.get(slot, "")).is_empty():
			var choices := _get_choices_for_slot(slot)
			var idx := clampi(int(selected_indices.get(slot, 0)), 0, maxi(0, choices.size() - 1))
			snapped_slots[slot] = str(choices[idx].get("id", ""))
	if _forged_saber_node == null or not is_instance_valid(_forged_saber_node):
		_assemble_final_cradle_lightsaber()

	# Depress physical WorkbenchIgnitionButton (-0.015 m along Y)
	_depress_ignition_button()

	is_blade_ignited = true
	current_step = 7
	phase = WorkshopPhase.IGNITED_SURGE
	_phase_timer = 2.5

	# Save custom forged saber to CampaignManager AND GameConfig.player_jedi_profile!
	var forged_cfg := _build_forged_saber_dict()
	CampaignManager.set_forged_saber(forged_cfg)
	refresh_player_jedi_appearance()

	# Dramatic blade ignition & energy surge!
	if is_instance_valid(_forged_saber_node):
		_forged_saber_node.ignite(false)
	if DisplayServer.get_name() != "headless":
		if AudioManager != null:
			AudioManager.play_2d("saber_ignite", -2.0, 1.0)
		if VfxManager != null:
			if VfxManager.has_method("spawn_force_ring"):
				VfxManager.call("spawn_force_ring", CRADLE_POS, Vector3.UP, 1.45)
			if VfxManager.has_method("spawn_sparks"):
				VfxManager.call("spawn_sparks", CRADLE_POS + Vector3(0.22, 0.0, 0.0), Vector3.RIGHT, 22)
	if is_instance_valid(_cradle_light):
		_cradle_light.light_color = _get_selected_crystal_color()
		_cradle_light.light_energy = 4.6
	if is_vr_active() and XRManager != null:
		XRManager.trigger_haptic("left", 0.72, 0.24, 140.0)
		XRManager.trigger_haptic("right", 0.72, 0.24, 140.0)

	if is_instance_valid(_forge_ui_panel):
		_forge_ui_panel.visible = false
	if is_instance_valid(_vr_prompt_lbl):
		_vr_prompt_lbl.visible = false
	if is_instance_valid(_tray_guide_ring):
		_tray_guide_ring.visible = false

	set_objective("Your lightsaber is forged")
	show_campaign_message("LIGHTSABER FORGED", 2.1)
	forge_blade_ignited.emit(forged_cfg)
	return true


func get_forge_state() -> Dictionary:
	return {
		"phase": WorkshopPhase.keys()[phase],
		"current_step": current_step,
		"current_slot": STEP_SLOTS[clampi(current_step, 0, STEP_SLOTS.size() - 1)],
		"selected_indices": selected_indices.duplicate(true),
		"snapped_slots": snapped_slots.duplicate(true),
		"forged_saber": _build_forged_saber_dict(),
		"is_ignited": is_blade_ignited,
		"order66_alarm_active": order66_alarm_active,
		"blast_doors_open": blast_doors_open,
		"huyang_present": is_instance_valid(_huyang_npc),
		"mace_present": is_instance_valid(_mace_npc),
		"anakin_holo_visible": is_instance_valid(_anakin_holo_root) and _anakin_holo_root.visible,
	}


# ==============================================================================
# SCENE SETUP — WORKSHOP, WORKBENCH, COLLIDERS & LIGHTING
# ==============================================================================

func _resolve_roots() -> void:
	_env_root = get_node_or_null("EnvironmentRoot") as Node3D
	if _env_root == null:
		_env_root = Node3D.new()
		_env_root.name = "EnvironmentRoot"
		add_child(_env_root)
	_props_root = get_node_or_null("PropsRoot") as Node3D
	if _props_root == null:
		_props_root = Node3D.new()
		_props_root.name = "PropsRoot"
		add_child(_props_root)
	_vfx_root = get_node_or_null("VfxRoot") as Node3D
	if _vfx_root == null:
		_vfx_root = Node3D.new()
		_vfx_root.name = "VfxRoot"
		add_child(_vfx_root)


func _setup_workshop_environment() -> void:
	_world_env_node = get_node_or_null("WorldEnvironment") as WorldEnvironment
	if _world_env_node == null:
		_world_env_node = WorldEnvironment.new()
		_world_env_node.name = "WorldEnvironment"
		add_child(_world_env_node)

	var env := Environment.new()
	env.background_mode = Environment.BG_SKY
	var sky := Sky.new()
	var sky_mat := ProceduralSkyMaterial.new()
	# Warm Coruscant dusk twilight through the upper workshop lancets
	sky_mat.sky_top_color = Color(0.06, 0.08, 0.16)
	sky_mat.sky_horizon_color = Color(0.56, 0.34, 0.20)
	sky_mat.ground_bottom_color = Color(0.03, 0.03, 0.05)
	sky_mat.ground_horizon_color = Color(0.22, 0.15, 0.11)
	sky.sky_material = sky_mat
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_energy = 0.56
	env.ambient_light_sky_contribution = 0.60
	env.tonemap_mode = Environment.TONE_MAPPER_AGX
	env.tonemap_exposure = 1.02
	env.glow_enabled = true
	env.glow_intensity = 0.52
	env.glow_bloom = 0.16
	env.glow_hdr_threshold = 1.05
	env.fog_enabled = true
	env.fog_light_color = Color(0.22, 0.16, 0.12)
	env.fog_light_energy = 0.48
	env.fog_density = 0.0045
	_world_env_node.environment = env

	_workshop_lights.clear()
	_workshop_light_base_colors.clear()
	_workshop_light_base_energies.clear()

	_sun_light_node = get_node_or_null("SunDirectionalLight") as DirectionalLight3D
	if _sun_light_node == null:
		_sun_light_node = DirectionalLight3D.new()
		_sun_light_node.name = "SunDirectionalLight"
		add_child(_sun_light_node)
	_sun_light_node.light_color = Color(1.0, 0.82, 0.56)
	_sun_light_node.light_energy = 1.15
	_sun_light_node.shadow_enabled = true
	_sun_light_node.rotation_degrees = Vector3(-58.0, -32.0, 0.0)
	_register_workshop_light(_sun_light_node)

	var lights_root := Node3D.new()
	lights_root.name = "WorkshopLights"
	add_child(lights_root)

	# Focused warm overhead gallery spotlight directly illuminating the workbench & cradle
	_workbench_key_spot = SpotLight3D.new()
	_workbench_key_spot.name = "WorkbenchOverheadSpot"
	_workbench_key_spot.position = Vector3(0.0, 4.15, 0.35)
	_workbench_key_spot.rotation_degrees = Vector3(-84.0, 0.0, 0.0)
	_workbench_key_spot.light_color = Color(1.0, 0.86, 0.64)
	_workbench_key_spot.light_energy = 4.2
	_workbench_key_spot.spot_range = 8.5
	_workbench_key_spot.spot_angle = 44.0
	_workbench_key_spot.shadow_enabled = true
	lights_root.add_child(_workbench_key_spot)
	_register_workshop_light(_workbench_key_spot)

	# 4 perimeter warm temple sconces (R = 5.4 m, height 3.4 m) — flip to crimson on Order 66!
	for i in 4:
		var ang := deg_to_rad(45.0 + float(i) * 90.0)
		var l := OmniLight3D.new()
		l.name = "WorkshopSconce_%d" % i
		l.position = Vector3(cos(ang) * 5.2, 3.35, sin(ang) * 5.2)
		l.light_color = Color(1.0, 0.74, 0.42)
		l.light_energy = 2.6
		l.omni_range = 12.0
		l.omni_attenuation = 1.35
		l.shadow_enabled = false
		lights_root.add_child(l)
		_register_workshop_light(l)


func _register_workshop_light(l: Light3D) -> void:
	_workshop_lights.append(l)
	_workshop_light_base_colors.append(l.light_color)
	_workshop_light_base_energies.append(l.light_energy)


func _build_workshop_and_workbench() -> void:
	# 1. Temple Lightsaber Workshop GLB (flat floor Y = 0.0, R = 6.80 m, ceiling 7.50 m)
	if ResourceLoader.exists(WORKSHOP_GLB_PATH):
		var packed := load(WORKSHOP_GLB_PATH) as PackedScene
		if packed != null:
			_workshop_root = packed.instantiate() as Node3D
			if _workshop_root != null:
				_workshop_root.name = "TempleSaberWorkshop"
				_env_root.add_child(_workshop_root)
				create_trimesh_colliders(_workshop_root, 1, PackedStringArray(["blastdoor"]))
				_blast_door_left = _workshop_root.find_child("WorkshopBlastDoorLeft", true, false) as Node3D
				_blast_door_right = _workshop_root.find_child("WorkshopBlastDoorRight", true, false) as Node3D
				if _blast_door_left != null:
					_blast_door_left_base_pos = _blast_door_left.position
				if _blast_door_right != null:
					_blast_door_right_base_pos = _blast_door_right.position

	# Solid safety floor & perimeter collar collider so player / VR rig never clips
	var safety_col := StaticBody3D.new()
	safety_col.name = "WorkshopSafetyCollision"
	safety_col.collision_layer = 1
	safety_col.collision_mask = 0
	var floor_cs := CollisionShape3D.new()
	var floor_cyl := CylinderShape3D.new()
	floor_cyl.radius = 7.2
	floor_cyl.height = 0.6
	floor_cs.shape = floor_cyl
	floor_cs.position = Vector3(0.0, -0.3, 0.0)
	safety_col.add_child(floor_cs)
	_env_root.add_child(safety_col)

	# 2. Saber Workbench GLB at (0, 0, 0), tabletop Y = 0.940 m
	if ResourceLoader.exists(WORKBENCH_GLB_PATH):
		var wb_packed := load(WORKBENCH_GLB_PATH) as PackedScene
		if wb_packed != null:
			_workbench_root = wb_packed.instantiate() as Node3D
			if _workbench_root != null:
				_workbench_root.name = "SaberWorkbench"
				_props_root.add_child(_workbench_root)
				_ignition_btn_mesh = _workbench_root.find_child("WorkbenchIgnitionButton", true, false) as Node3D
				if _ignition_btn_mesh != null:
					_ignition_btn_base_pos = _ignition_btn_mesh.position

	# Workbench solid physics table collider
	var wb_body := StaticBody3D.new()
	wb_body.name = "WorkbenchCollider"
	wb_body.collision_layer = 1
	wb_body.collision_mask = 0
	var wb_cs := CollisionShape3D.new()
	var wb_box := BoxShape3D.new()
	wb_box.size = Vector3(1.86, 0.94, 0.92)
	wb_cs.shape = wb_box
	wb_cs.position = Vector3(0.0, 0.47, 0.0)
	wb_body.add_child(wb_cs)
	_props_root.add_child(wb_body)


func _build_cradle_and_trays() -> void:
	# Central magnetic floating assembly cradle at (0.00, 1.110, -0.090)
	_cradle_root = Node3D.new()
	_cradle_root.name = "MagneticAssemblyCradle"
	_cradle_root.position = CRADLE_POS
	_props_root.add_child(_cradle_root)

	# Hilt pivot oriented horizontal along +X (pommel -X, emitter +X -> rotation.z = -PI/2)
	_cradle_hilt_pivot = Node3D.new()
	_cradle_hilt_pivot.name = "CradleHiltPivot"
	_cradle_hilt_pivot.rotation.z = -PI * 0.5
	_cradle_root.add_child(_cradle_hilt_pivot)

	# Dual translucent cyan magnetic containment rings
	_cradle_rings.clear()
	for r_idx in 2:
		var ring_mi := MeshInstance3D.new()
		ring_mi.name = "MagneticRing_%d" % r_idx
		var torus := TorusMesh.new()
		torus.inner_radius = 0.056
		torus.outer_radius = 0.064
		torus.rings = 32
		torus.ring_segments = 16
		ring_mi.mesh = torus
		ring_mi.rotation_degrees = Vector3(0.0, 0.0, 90.0)
		ring_mi.position = Vector3(-0.085 if r_idx == 0 else 0.085, 0.0, 0.0)
		ring_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var rmat := StandardMaterial3D.new()
		rmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		rmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		rmat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		rmat.albedo_color = Color(0.28, 0.84, 1.0, 0.65)
		ring_mi.material_override = rmat
		_cradle_root.add_child(ring_mi)
		_cradle_rings.append(ring_mi)

	# Glowing central Kyber cradle light
	if DisplayServer.get_name() != "headless":
		_cradle_light = OmniLight3D.new()
		_cradle_light.name = "CradleGlowLight"
		_cradle_light.light_color = Color(0.32, 0.82, 1.0)
		_cradle_light.light_energy = 1.25
		_cradle_light.omni_range = 2.8
		_cradle_light.omni_attenuation = 1.6
		_cradle_light.shadow_enabled = false
		_cradle_root.add_child(_cradle_light)

	# Active tray holographic highlight ring
	_tray_guide_ring = MeshInstance3D.new()
	_tray_guide_ring.name = "ActiveTrayGuideRing"
	var guide_t := TorusMesh.new()
	guide_t.inner_radius = 0.088
	guide_t.outer_radius = 0.098
	guide_t.rings = 32
	guide_t.ring_segments = 12
	_tray_guide_ring.mesh = guide_t
	_tray_guide_ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_tray_guide_mat = StandardMaterial3D.new()
	_tray_guide_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_tray_guide_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_tray_guide_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_tray_guide_mat.albedo_color = Color(0.96, 0.80, 0.38, 0.82)
	_tray_guide_ring.material_override = _tray_guide_mat
	_tray_guide_ring.visible = false
	_props_root.add_child(_tray_guide_ring)

	# Populate Step 1: 6 glowing rotating 3D Kyber Crystals above (-0.45, 0.955, +0.17)
	_build_crystal_tray()

	# Populate Steps 2..5: 3D modular saber parts in each workbench tray
	for slot in ["emitter", "switch", "sleeve", "pommel"]:
		_build_saber_part_tray(slot)


func _build_crystal_tray() -> void:
	_tray_crystal_nodes.clear()
	var bowl_pos: Vector3 = TRAY_POSITIONS["crystal"]
	var kyber_packed: PackedScene = load(KYBER_GLB_PATH) as PackedScene if ResourceLoader.exists(KYBER_GLB_PATH) else null
	var kyber_shader: Shader = load(KYBER_SHADER_PATH) as Shader if ResourceLoader.exists(KYBER_SHADER_PATH) else null

	for i in CRYSTAL_CHOICES.size():
		var cinfo: Dictionary = CRYSTAL_CHOICES[i]
		var holder := Node3D.new()
		holder.name = "TrayCrystal_%s" % str(cinfo["id"])
		var ang := deg_to_rad(-115.0 + float(i) * (230.0 / float(maxi(1, CRYSTAL_CHOICES.size() - 1))))
		var off := Vector3(sin(ang) * 0.082, 0.055, cos(ang) * 0.068)
		holder.position = bowl_pos + off
		holder.set_meta("base_pos", holder.position)
		holder.set_meta("crystal_idx", i)
		_props_root.add_child(holder)

		var cmat := _make_kyber_material(cinfo["color"] as Color, kyber_shader)
		var mesh_inst := _instantiate_kyber_visual(kyber_packed, cmat, 0.85)
		holder.add_child(mesh_inst)
		_tray_crystal_nodes.append(holder)

	if DisplayServer.get_name() != "headless":
		_tray_crystal_light = OmniLight3D.new()
		_tray_crystal_light.name = "CrystalBowlLight"
		_tray_crystal_light.position = bowl_pos + Vector3(0.0, 0.14, 0.0)
		_tray_crystal_light.light_color = CRYSTAL_CHOICES[0]["color"] as Color
		_tray_crystal_light.light_energy = 1.4
		_tray_crystal_light.omni_range = 1.4
		_tray_crystal_light.omni_attenuation = 1.8
		_tray_crystal_light.shadow_enabled = false
		_props_root.add_child(_tray_crystal_light)
	_update_crystal_tray_selection(0)


func _build_saber_part_tray(slot: String) -> void:
	var tray_pos: Vector3 = TRAY_POSITIONS[slot]
	var choices: Array = PART_CHOICES[slot]
	var arr: Array[Node3D] = []
	for i in choices.size():
		var info: Dictionary = choices[i]
		var holder := Node3D.new()
		holder.name = "Tray_%s_%s" % [slot, str(info["id"])]
		var spread_x := (float(i) - 1.0) * 0.062
		var spread_z := -0.024 if i == 1 else 0.020
		holder.position = tray_pos + Vector3(spread_x, 0.042, spread_z)
		holder.set_meta("base_pos", holder.position)
		holder.set_meta("slot", slot)
		holder.set_meta("variant_idx", i)
		_props_root.add_child(holder)

		var part_path := str(info.get("path", ""))
		var center_y := float(info.get("center_y", 0.0))
		if not part_path.is_empty() and ResourceLoader.exists(part_path):
			var packed := load(part_path) as PackedScene
			if packed != null:
				var inst := packed.instantiate() as Node3D
				if inst != null:
					inst.position = Vector3(0.0, -center_y, 0.0)
					inst.scale = Vector3.ONE * 0.85
					holder.add_child(inst)
		arr.append(holder)
	_tray_part_nodes[slot] = arr
	_update_part_tray_selection(slot, 0)


func _spawn_story_characters_and_hologram() -> void:
	# 1. Master Mace Windu standing beside the workbench with glowing purple electrum saber
	var mace_yaw := compute_yaw_toward(MACE_START_POS, PLAYER_STAND_POS)
	_mace_npc = spawn_campaign_npc(MACE_GLB_PATH, "Master Mace Windu", MACE_START_POS, mace_yaw)
	var mace_preset := GameConfig.find_entry(GameConfig.SABER_PRESET_CATALOG, "mace")
	_mace_saber = attach_npc_saber(_mace_npc, "purple", mace_preset, true)

	# 2. Professor Huyang standing across the workbench facing the Padawan
	var huyang_yaw := compute_yaw_toward(HUYANG_POS, PLAYER_STAND_POS)
	_huyang_npc = spawn_campaign_npc(HUYANG_GLB_PATH, "Professor Huyang", HUYANG_POS, huyang_yaw)

	# 3. Anakin Skywalker translucent holographic projection on workbench holo-pad (-0.69, 0.980, -0.11)
	_build_anakin_hologram()


func _build_anakin_hologram() -> void:
	_anakin_holo_root = Node3D.new()
	_anakin_holo_root.name = "AnakinHologram"
	_anakin_holo_root.position = HOLO_PAD_POS
	_anakin_holo_root.rotation.y = compute_yaw_toward(HOLO_PAD_POS, MACE_START_POS.lerp(PLAYER_STAND_POS, 0.35))
	_anakin_holo_root.visible = false
	_props_root.add_child(_anakin_holo_root)

	var holo_shader: Shader = load(HOLO_SHADER_PATH) as Shader if ResourceLoader.exists(HOLO_SHADER_PATH) else null
	var holo_mat := ShaderMaterial.new()
	if holo_shader != null:
		holo_mat.shader = holo_shader
		holo_mat.set_shader_parameter("holo_color", Color(0.22, 0.78, 1.0, 1.0))
		holo_mat.set_shader_parameter("core_color", Color(0.84, 0.96, 1.0, 1.0))
		holo_mat.set_shader_parameter("emission_boost", 3.1)
		holo_mat.set_shader_parameter("scanline_density", 95.0)
		holo_mat.set_shader_parameter("scanline_speed", 3.4)
		holo_mat.set_shader_parameter("glitch_intensity", 0.14)
		holo_mat.set_shader_parameter("opacity", 0.78)
	_anakin_holo_mats.clear()
	_anakin_holo_mats.append(holo_mat)

	# Upward volumetric holographic projection cone
	var cone_mi := MeshInstance3D.new()
	cone_mi.name = "HoloBeamCone"
	var cone := CylinderMesh.new()
	cone.top_radius = 0.16
	cone.bottom_radius = 0.045
	cone.height = 0.42
	cone.radial_segments = 24
	cone_mi.mesh = cone
	cone_mi.position = Vector3(0.0, 0.21, 0.0)
	cone_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var beam_mat := StandardMaterial3D.new()
	beam_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	beam_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	beam_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	beam_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	beam_mat.albedo_color = Color(0.20, 0.72, 1.0, 0.16)
	cone_mi.material_override = beam_mat
	_anakin_holo_root.add_child(cone_mi)

	# Holographic figure of Anakin Skywalker (scaled to 0.26x ~ 46cm tabletop holo projection!)
	var fig_root := Node3D.new()
	fig_root.name = "AnakinHoloFigure"
	fig_root.position = Vector3(0.0, 0.03, 0.0)
	fig_root.rotation.y = PI
	fig_root.scale = Vector3.ONE * 0.26
	_anakin_holo_root.add_child(fig_root)

	var skel: Skeleton3D = null
	if ResourceLoader.exists(ANAKIN_BODY_GLB_PATH):
		var bp := load(ANAKIN_BODY_GLB_PATH) as PackedScene
		if bp != null:
			var binst := bp.instantiate() as Node3D
			if binst != null:
				fig_root.add_child(binst)
				skel = _find_first_skeleton(binst)
				if skel != null:
					var ap := _bind_jedi_animations_to_skeleton(fig_root, skel)
					if ap != null and ap.has_animation("jedi_idle_ready"):
						ap.play("jedi_idle_ready")
				if ResourceLoader.exists(ANAKIN_HEAD_GLB_PATH):
					var hp := load(ANAKIN_HEAD_GLB_PATH) as PackedScene
					if hp != null:
						var hinst := hp.instantiate() as Node3D
						if hinst != null:
							if skel != null and skel.find_bone("Head") >= 0:
								var head_att := BoneAttachment3D.new()
								head_att.bone_name = "Head"
								skel.add_child(head_att)
								head_att.add_child(hinst)
							else:
								hinst.position = Vector3(0.0, 1.58, 0.0)
								fig_root.add_child(hinst)
	_apply_material_recursive(fig_root, holo_mat)

	if DisplayServer.get_name() != "headless":
		_anakin_holo_light = OmniLight3D.new()
		_anakin_holo_light.name = "AnakinHoloLight"
		_anakin_holo_light.position = Vector3(0.0, 0.26, 0.0)
		_anakin_holo_light.light_color = Color(0.26, 0.80, 1.0)
		_anakin_holo_light.light_energy = 1.8
		_anakin_holo_light.omni_range = 2.6
		_anakin_holo_light.omni_attenuation = 1.6
		_anakin_holo_light.shadow_enabled = false
		_anakin_holo_root.add_child(_anakin_holo_light)


func _set_anakin_hologram_visible(vis: bool) -> void:
	if is_instance_valid(_anakin_holo_root):
		_anakin_holo_root.visible = vis


func _hide_player_personal_saber_for_forge() -> void:
	if not is_instance_valid(player_node):
		return
	var sb: Variant = player_node.get("lightsaber") if ("lightsaber" in player_node) else player_node.find_child("Lightsaber", true, false)
	if is_instance_valid(sb) and sb is Node3D:
		if sb.has_method("retract"):
			sb.call("retract", true)
		(sb as Node3D).visible = false


# ==============================================================================
# STORY OPENING BEAT & ORDER 66 CLIFFHANGER STATE MACHINE
# ==============================================================================

func _begin_story_intro() -> void:
	phase = WorkshopPhase.INTRO_MACE
	current_step = 0
	_phase_timer = 5.4
	_forge_cam_target_pos = Vector3(0.45, 1.58, 1.62)
	_forge_cam_look_at = Vector3(-0.75, 1.28, -0.68)
	set_objective("Listen to Master Mace Windu")

	var pl := play_campaign_audio(
		"camp_mace_intro",
		"MASTER MACE WINDU",
		"Your trials on Ilum are behind you, Padawan. Professor Huyang will guide you as you forge your lightsaber."
	)
	if pl != null and pl.stream != null and pl.stream.get_length() > 0.5:
		_phase_timer = pl.stream.get_length() + 0.65


func _advance_to_anakin_holo() -> void:
	phase = WorkshopPhase.INTRO_ANAKIN_HOLO
	_phase_timer = 6.2
	_set_anakin_hologram_visible(true)
	_forge_cam_target_pos = Vector3(-0.12, 1.44, 1.04)
	_forge_cam_look_at = Vector3(-0.78, 1.20, -0.22)

	if is_instance_valid(_mace_npc):
		_mace_npc.rotation.y = compute_yaw_toward(_mace_npc.global_position, HOLO_PAD_POS)
	if is_instance_valid(_huyang_npc):
		_huyang_npc.rotation.y = compute_yaw_toward(_huyang_npc.global_position, HOLO_PAD_POS)

	var pl := play_campaign_audio(
		"camp_anakin_holocall",
		"ANAKIN SKYWALKER [HOLOGRAM]",
		"Master Windu! Chancellor Palpatine is the Sith Lord we've been looking for — he knows the ways of the Dark Side!",
		HOLO_PAD_POS,
		true
	)
	if pl != null and pl.stream != null and pl.stream.get_length() > 0.5:
		_phase_timer = pl.stream.get_length() + 0.65


func _advance_to_mace_depart() -> void:
	phase = WorkshopPhase.INTRO_MACE_DEPART
	_phase_timer = 5.2
	_mace_walk_t = 0.0
	_set_anakin_hologram_visible(false)
	_forge_cam_target_pos = Vector3(0.58, 1.62, 1.38)
	_forge_cam_look_at = Vector3(-0.55, 1.25, -3.20)

	var pl := play_campaign_audio(
		"camp_mace_depart",
		"MASTER MACE WINDU",
		"Then our worst fears have been realized. Finish your blade, Padawan — I am taking Masters Fisto, Kolar, and Tiin to arrest the Chancellor."
	)
	if pl != null and pl.stream != null and pl.stream.get_length() > 0.5:
		_phase_timer = maxf(4.6, pl.stream.get_length() + 0.9)

	_animate_blast_doors(true)
	if is_instance_valid(_mace_npc):
		_mace_npc.rotation.y = compute_yaw_toward(_mace_npc.global_position, BLAST_DOOR_CENTER)
		play_npc_anim(_mace_npc, "jedi_walk", 0.2, 1.0)


func _enter_forge_phase() -> void:
	phase = WorkshopPhase.FORGE_ACTIVE
	current_step = 1
	_animate_blast_doors(false)
	if is_instance_valid(_mace_npc):
		_mace_npc.visible = false
	if is_instance_valid(_huyang_npc):
		_huyang_npc.rotation.y = compute_yaw_toward(HUYANG_POS, PLAYER_STAND_POS)
		play_npc_anim(_huyang_npc, "jedi_idle_ready", 0.25, 1.0)

	_forge_cam_target_pos = Vector3(0.0, 1.48, 0.96)
	_forge_cam_look_at = Vector3(0.0, 1.06, -0.04)

	play_campaign_audio(
		"camp_huyang_welcome",
		"PROFESSOR HUYANG",
		"Ah, a thousand generations live in this workshop. Begin with your Kyber crystal, then choose each component of your hilt."
	)
	_update_active_step_guidance()
	_refresh_forge_ui()


func _trigger_order66_cliffhanger() -> void:
	if order66_alarm_active:
		return
	order66_alarm_active = true
	phase = WorkshopPhase.ORDER66_ALARM
	_phase_timer = 4.6
	_alarm_strobe_clock = 0.0
	_door_scorch_cd = 0.2

	play_campaign_audio(
		"camp_order66_alarm",
		"TEMPLE EMERGENCY KLAXON",
		"ALERT — SECURITY BREACH IN THE GRAND HALL! ALL JEDI TO EMERGENCY EVACUATION!"
	)
	set_objective("ORDER 66 — ESCAPE TO THE TEMPLE HANGAR")
	show_campaign_message("ORDER 66 — THE TEMPLE IS UNDER ATTACK!", 3.8)
	order66_alarm_triggered.emit()

	if is_instance_valid(_huyang_npc):
		_huyang_npc.rotation.y = compute_yaw_toward(HUYANG_POS, BLAST_DOOR_CENTER)
		play_npc_anim(_huyang_npc, "jedi_defend_idle", 0.15, 1.15)


func _tick_story_and_alarm(delta: float) -> void:
	match phase:
		WorkshopPhase.INTRO_MACE:
			_phase_timer -= delta
			if _phase_timer <= 0.0:
				_advance_to_anakin_holo()
		WorkshopPhase.INTRO_ANAKIN_HOLO:
			_phase_timer -= delta
			# Subtle hologram flicker on Anakin projection
			if is_instance_valid(_anakin_holo_light):
				_anakin_holo_light.light_energy = 1.65 + 0.35 * sin(_clock * 21.0)
			if _phase_timer <= 0.0:
				_advance_to_mace_depart()
		WorkshopPhase.INTRO_MACE_DEPART:
			_phase_timer -= delta
			_mace_walk_t += delta
			if is_instance_valid(_mace_npc) and _mace_npc.visible:
				var exit_target := BLAST_DOOR_CENTER + Vector3(0.0, 0.0, -1.25)
				var to_exit := exit_target - _mace_npc.global_position
				to_exit.y = 0.0
				if to_exit.length() > 0.22:
					var step_v := to_exit.normalized() * minf(1.85 * delta, to_exit.length())
					_mace_npc.global_position += step_v
					_mace_npc.rotation.y = compute_yaw_toward(_mace_npc.global_position, exit_target)
				else:
					_mace_npc.visible = false
					_animate_blast_doors(false)
			if _phase_timer <= 0.0:
				_enter_forge_phase()
		WorkshopPhase.IGNITED_SURGE:
			_phase_timer -= delta
			if _phase_timer <= 0.0:
				_trigger_order66_cliffhanger()
		WorkshopPhase.ORDER66_ALARM:
			_phase_timer -= delta
			_alarm_strobe_clock += delta
			_door_scorch_cd -= delta
			# Flashing crimson emergency strobes across every workshop light!
			var strobe := 0.35 + 0.65 * (0.5 + 0.5 * sin(_alarm_strobe_clock * 11.5))
			for i in _workshop_lights.size():
				var l := _workshop_lights[i]
				if not is_instance_valid(l):
					continue
				l.light_color = Color(1.0, 0.10, 0.08)
				l.light_energy = _workshop_light_base_energies[i] * (0.45 + 1.15 * strobe)

			# Blaster bolts scorching the outside of WorkshopBlastDoorLeft/Right!
			if _door_scorch_cd <= 0.0:
				_door_scorch_cd = 0.52
				var hit_pos := BLAST_DOOR_CENTER + Vector3(sin(_alarm_strobe_clock * 7.3) * 0.9, 1.35 + cos(_alarm_strobe_clock * 5.1) * 0.45, 0.14)
				if DisplayServer.get_name() != "headless":
					if AudioManager != null:
						AudioManager.play_3d("blaster_dc15s", hit_pos + Vector3(0.0, 0.0, -0.8), -4.0)
						AudioManager.play_3d("bolt_impact_stone", hit_pos, -2.0)
					if VfxManager != null and VfxManager.has_method("spawn_sparks"):
						VfxManager.call("spawn_sparks", hit_pos, Vector3(0.0, 0.1, 1.0), 18)

			if _phase_timer <= 1.9 and _phase_timer + delta > 1.9:
				play_campaign_audio(
					"",
					"PROFESSOR HUYANG",
					"Clones are breaching the corridor! Keep your lightsaber close — follow me to the Temple Hangar!"
				)
			if _phase_timer <= 0.0 and not _transition_started:
				_transition_started = true
				phase = WorkshopPhase.TRANSITIONING
				GameConfig.set_gameplay_input_blocked(false, "level1_forge")
				advance_to_next_level()


# ==============================================================================
# 3D FORGE MECHANICS — CRADLE SNAP, TRAYS, ANIMATION & FINAL SABER ASSEMBLY
# ==============================================================================

func _snap_crystal_into_cradle(choice: Dictionary) -> void:
	if is_instance_valid(_cradle_core_crystal):
		_cradle_core_crystal.queue_free()
	var kyber_packed: PackedScene = load(KYBER_GLB_PATH) as PackedScene if ResourceLoader.exists(KYBER_GLB_PATH) else null
	var kyber_shader: Shader = load(KYBER_SHADER_PATH) as Shader if ResourceLoader.exists(KYBER_SHADER_PATH) else null
	var ccol: Color = choice.get("color", Color(0.18, 0.56, 1.0))
	var cmat := _make_kyber_material(ccol, kyber_shader)

	var holder := Node3D.new()
	holder.name = "SeatedKyberCrystal"
	_cradle_hilt_pivot.add_child(holder)
	var mesh_inst := _instantiate_kyber_visual(kyber_packed, cmat, 0.72)
	holder.add_child(mesh_inst)
	_cradle_core_crystal = holder

	# Smooth magnetic pull from tray position into cradle center
	var start_local := _cradle_hilt_pivot.to_local(TRAY_POSITIONS["crystal"] + Vector3(0.0, 0.08, 0.0))
	holder.position = start_local
	if is_inside_tree():
		var tw := create_tween()
		tw.set_ease(Tween.EASE_OUT).set_trans(Tween.TRANS_BACK)
		tw.tween_property(holder, "position", Vector3.ZERO, 0.34)
	else:
		holder.position = Vector3.ZERO

	if is_instance_valid(_cradle_light):
		_cradle_light.light_color = ccol
		_cradle_light.light_energy = 2.4


func _snap_part_into_cradle(slot: String, choice: Dictionary) -> void:
	if _cradle_part_nodes.has(slot) and is_instance_valid(_cradle_part_nodes[slot]):
		(_cradle_part_nodes[slot] as Node).queue_free()
	var part_path := str(choice.get("path", ""))
	if part_path.is_empty() or not ResourceLoader.exists(part_path):
		return
	var packed := load(part_path) as PackedScene
	if packed == null:
		return
	var inst := packed.instantiate() as Node3D
	if inst == null:
		return
	inst.name = "CradlePart_%s" % slot
	_cradle_hilt_pivot.add_child(inst)
	_cradle_part_nodes[slot] = inst

	var tray_p: Vector3 = TRAY_POSITIONS.get(slot, CRADLE_POS)
	var start_local := _cradle_hilt_pivot.to_local(tray_p + Vector3(0.0, 0.08, 0.0))
	inst.position = start_local
	if is_inside_tree():
		var tw := create_tween()
		tw.set_ease(Tween.EASE_OUT).set_trans(Tween.TRANS_CUBIC)
		tw.tween_property(inst, "position", Vector3.ZERO, 0.32)
	else:
		inst.position = Vector3.ZERO


func _assemble_final_cradle_lightsaber() -> void:
	# Clear individual snap previews and spawn the real museum-grade Hero Lightsaber!
	for k in _cradle_part_nodes.keys():
		if is_instance_valid(_cradle_part_nodes[k]):
			(_cradle_part_nodes[k] as Node).queue_free()
	_cradle_part_nodes.clear()
	if is_instance_valid(_cradle_core_crystal):
		_cradle_core_crystal.queue_free()
		_cradle_core_crystal = null
	if is_instance_valid(_forged_saber_node):
		_forged_saber_node.queue_free()

	_forged_saber_node = Lightsaber.new()
	_forged_saber_node.name = "ForgedCradleLightsaber"
	_forged_saber_node.start_ignited = false
	_forged_saber_node.hero_detail_mode = true
	_cradle_hilt_pivot.add_child(_forged_saber_node)
	_forged_saber_node.transform = Transform3D.IDENTITY

	var forged_cfg := _build_forged_saber_dict()
	var prof := GameConfig.sanitize_jedi_profile({
		"blade_color": forged_cfg["blade_color"],
		"saber_emitter": forged_cfg["emitter"],
		"saber_switch": forged_cfg["switch"],
		"saber_sleeve": forged_cfg["sleeve"],
		"saber_pommel": forged_cfg["pommel"],
		"saber_preset": "custom",
	})
	_forged_saber_node.apply_profile(prof)


func _depress_ignition_button() -> void:
	if not is_instance_valid(_ignition_btn_mesh):
		return
	var target_pos := _ignition_btn_base_pos + Vector3(0.0, IGNITION_BTN_PRESS_DY, 0.0)
	if is_inside_tree():
		var tw := create_tween()
		tw.tween_property(_ignition_btn_mesh, "position", target_pos, 0.09)
		tw.tween_property(_ignition_btn_mesh, "position", _ignition_btn_base_pos, 0.22).set_delay(0.25)
	else:
		_ignition_btn_mesh.position = target_pos


func _animate_blast_doors(open: bool) -> void:
	blast_doors_open = open
	var target_dx := BLAST_DOOR_SLIDE_X if open else 0.0
	if DisplayServer.get_name() != "headless" and AudioManager != null:
		AudioManager.play_3d("laat_door_open" if open else "laat_door_close", BLAST_DOOR_CENTER + Vector3(0.0, 1.5, 0.0), -4.0)
	if is_inside_tree():
		var tw := create_tween().set_parallel(true)
		tw.set_ease(Tween.EASE_IN_OUT).set_trans(Tween.TRANS_SINE)
		if is_instance_valid(_blast_door_left):
			tw.tween_property(_blast_door_left, "position", _blast_door_left_base_pos + Vector3(-target_dx, 0.0, 0.0), 1.05)
		if is_instance_valid(_blast_door_right):
			tw.tween_property(_blast_door_right, "position", _blast_door_right_base_pos + Vector3(target_dx, 0.0, 0.0), 1.05)
	else:
		_set_blast_doors_slide(target_dx)


func _set_blast_doors_slide(dx: float) -> void:
	blast_doors_open = dx > 0.1
	if is_instance_valid(_blast_door_left):
		_blast_door_left.position = _blast_door_left_base_pos + Vector3(-dx, 0.0, 0.0)
	if is_instance_valid(_blast_door_right):
		_blast_door_right.position = _blast_door_right_base_pos + Vector3(dx, 0.0, 0.0)


func _animate_workshop_props(delta: float) -> void:
	# Gentle magnetic hover & rotation of floating saber cradle
	if is_instance_valid(_cradle_hilt_pivot):
		_cradle_hilt_pivot.position.y = sin(_clock * 2.2) * 0.008
		if phase == WorkshopPhase.FORGE_ACTIVE and not is_blade_ignited:
			_cradle_hilt_pivot.rotation.x = sin(_clock * 0.9) * 0.22
	for idx in _cradle_rings.size():
		var r := _cradle_rings[idx]
		if is_instance_valid(r):
			r.rotation.x += delta * (1.2 if idx == 0 else -1.4)

	# 6 floating rotating faceted 3D Kyber crystals above the Kyber bowl
	var sel_c := int(selected_indices.get("crystal", 0))
	for i in _tray_crystal_nodes.size():
		var holder := _tray_crystal_nodes[i]
		if not is_instance_valid(holder) or holder == _vr_held_node:
			continue
		var bp: Vector3 = holder.get_meta("base_pos", holder.position)
		var is_sel := (i == sel_c and current_step == 1)
		var hover_boost := 0.036 if is_sel else 0.0
		holder.position = bp + Vector3(0.0, hover_boost + sin(_clock * 2.6 + float(i) * 1.1) * 0.009, 0.0)
		holder.rotation.y += delta * (1.9 if is_sel else 0.95)
		var sc := 1.25 if is_sel else 0.92
		holder.scale = holder.scale.lerp(Vector3.ONE * sc, clampf(delta * 10.0, 0.0, 1.0))

	# Subtle selection lift on active saber part tray
	for slot in _tray_part_nodes.keys():
		var arr: Array = _tray_part_nodes[slot]
		var sel_i := int(selected_indices.get(slot, 0))
		var is_active_slot: bool = (current_step >= 2 and current_step <= 5 and str(STEP_SLOTS[current_step]) == str(slot))
		for i in arr.size():
			var h := arr[i] as Node3D
			if not is_instance_valid(h) or h == _vr_held_node:
				continue
			var bp: Vector3 = h.get_meta("base_pos", h.position)
			var lift := (0.040 + sin(_clock * 3.0) * 0.006) if (is_active_slot and i == sel_i) else 0.0
			h.position = h.position.lerp(bp + Vector3(0.0, lift, 0.0), clampf(delta * 10.0, 0.0, 1.0))
			if is_active_slot and i == sel_i:
				h.rotation.y += delta * 1.4
			else:
				h.rotation.y = lerp_angle(h.rotation.y, 0.0, clampf(delta * 6.0, 0.0, 1.0))

	# Active tray holographic guide ring pulse
	if is_instance_valid(_tray_guide_ring) and _tray_guide_ring.visible:
		_tray_guide_ring.rotation.y += delta * 1.6
		var s := 1.0 + 0.06 * sin(_clock * 5.0)
		_tray_guide_ring.scale = Vector3(s, 1.0, s)


# ==============================================================================
# VR HAND PHYSICAL GRAB & IGNITION BUTTON INTERACTION
# ==============================================================================

func _tick_vr_forge_interaction(delta: float) -> void:
	if vr_rig == null or not is_instance_valid(vr_rig):
		return
	if _vr_btn_debounce > 0.0:
		_vr_btn_debounce -= delta

	var left_grip: XRController3D = vr_rig.get("left_grip_ctrl") as XRController3D if ("left_grip_ctrl" in vr_rig) else null
	var right_grip: XRController3D = vr_rig.get("right_grip_ctrl") as XRController3D if ("right_grip_ctrl" in vr_rig) else null
	var left_aim: XRController3D = vr_rig.get("left_ctrl") as XRController3D if ("left_ctrl" in vr_rig) else null
	var right_aim: XRController3D = vr_rig.get("right_ctrl") as XRController3D if ("right_ctrl" in vr_rig) else null

	# Skip intro via VR A/X button
	var skip_now := false
	if is_instance_valid(right_aim) and right_aim.is_button_pressed("ax_button"):
		skip_now = true
	if is_instance_valid(left_aim) and left_aim.is_button_pressed("ax_button"):
		skip_now = true
	if skip_now and not _vr_prev_skip_pressed:
		if phase in [WorkshopPhase.INTRO_MACE, WorkshopPhase.INTRO_ANAKIN_HOLO, WorkshopPhase.INTRO_MACE_DEPART]:
			skip_story_intro()
	_vr_prev_skip_pressed = skip_now

	if phase != WorkshopPhase.FORGE_ACTIVE:
		return

	var hands := [
		{"name": "left",  "grip": left_grip,  "aim": left_aim},
		{"name": "right", "grip": right_grip, "aim": right_aim},
	]

	# Step 6: Physically press WorkbenchIgnitionButton (+0.72, 1.01, +0.14) OR grab floating hilt!
	if current_step == 6:
		for h in hands:
			var gc: XRController3D = h["grip"]
			var ac: XRController3D = h["aim"]
			if not is_instance_valid(gc):
				continue
			var hp := gc.global_position
			var squeezed := _is_vr_hand_squeezing(ac)
			if hp.distance_to(IGNITION_BTN_POS) <= VR_BUTTON_PRESS_RADIUS and _vr_btn_debounce <= 0.0:
				_vr_btn_debounce = 0.5
				forge_ignite_blade()
				return
			if squeezed and hp.distance_to(CRADLE_POS) <= VR_CRADLE_SNAP_RADIUS:
				forge_ignite_blade()
				return
		return

	# Steps 1..5: Physically grab a crystal/part from its tray and bring to the glowing central cradle!
	var active_slot: String = str(STEP_SLOTS[clampi(current_step, 1, 5)])
	if not _vr_held_hand.is_empty() and is_instance_valid(_vr_held_node):
		var held_grip: XRController3D = left_grip if _vr_held_hand == "left" else right_grip
		var held_aim: XRController3D = left_aim if _vr_held_hand == "left" else right_aim
		if not is_instance_valid(held_grip) or not _is_vr_hand_squeezing(held_aim):
			# Released early -> return cleanly to tray
			_vr_held_node.position = _vr_held_origin_pos
			_vr_held_hand = ""
			_vr_held_node = null
			return
		_vr_held_node.global_position = held_grip.global_position
		if held_grip.global_position.distance_to(CRADLE_POS) <= VR_CRADLE_SNAP_RADIUS:
			# Magnetic snap into cradle!
			_vr_held_node.position = _vr_held_origin_pos
			var snap_slot := _vr_held_slot
			var snap_var := _vr_held_variant
			_vr_held_hand = ""
			_vr_held_node = null
			forge_select_part(snap_slot, snap_var)
			forge_snap_current_step()
		return

	# Check if either hand reaches into the active tray and squeezes Grip or Trigger
	var candidates: Array = _tray_crystal_nodes if active_slot == "crystal" else (_tray_part_nodes.get(active_slot, []) as Array)
	for h in hands:
		var gc: XRController3D = h["grip"]
		var ac: XRController3D = h["aim"]
		if not is_instance_valid(gc) or not _is_vr_hand_squeezing(ac):
			continue
		var best_idx := -1
		var best_d := VR_GRAB_RADIUS
		for i in candidates.size():
			var node := candidates[i] as Node3D
			if not is_instance_valid(node):
				continue
			var d := gc.global_position.distance_to(node.global_position)
			if d < best_d:
				best_d = d
				best_idx = i
		if best_idx >= 0:
			_vr_held_hand = str(h["name"])
			_vr_held_slot = active_slot
			_vr_held_variant = best_idx
			_vr_held_node = candidates[best_idx] as Node3D
			_vr_held_origin_pos = _vr_held_node.get_meta("base_pos", _vr_held_node.position)
			forge_select_part(active_slot, best_idx)
			if XRManager != null:
				XRManager.trigger_haptic(_vr_held_hand, 0.32, 0.06, 120.0)
			return


func _is_vr_hand_squeezing(ctrl: XRController3D) -> bool:
	if not is_instance_valid(ctrl):
		return false
	return ctrl.get_float("grip") > 0.55 or ctrl.get_float("trigger") > 0.55


# ==============================================================================
# DESKTOP FORGE CAMERA & MINIMAL DIEGETIC WORKBENCH SELECTOR UI
# ==============================================================================

func _setup_desktop_forge_camera() -> void:
	if is_vr_active():
		return
	if is_instance_valid(player_node):
		set_character_camera_active(player_node, false)
	_forge_camera = Camera3D.new()
	_forge_camera.name = "WorkshopForgeCamera"
	_forge_camera.fov = 56.0
	_forge_camera.near = 0.04
	_forge_camera.far = 120.0
	add_child(_forge_camera)
	_forge_camera.global_position = _forge_cam_target_pos
	_forge_camera.look_at(_forge_cam_look_at, Vector3.UP)
	_forge_camera.make_current()


func _tick_desktop_camera(delta: float) -> void:
	if not is_instance_valid(_forge_camera) or is_vr_active():
		return
	var desired := _forge_cam_target_pos
	if phase == WorkshopPhase.FORGE_ACTIVE and DisplayServer.get_name() != "headless":
		var vp := get_viewport()
		if vp != null:
			var sz := vp.get_visible_rect().size
			if sz.x > 1.0 and sz.y > 1.0:
				var m := vp.get_mouse_position()
				var nx := clampf((m.x / sz.x) * 2.0 - 1.0, -1.0, 1.0)
				var ny := clampf((m.y / sz.y) * 2.0 - 1.0, -1.0, 1.0)
				desired += Vector3(nx * 0.09, -ny * 0.045, 0.0)
	_forge_camera.global_position = _forge_camera.global_position.lerp(desired, clampf(delta * 4.2, 0.0, 1.0))
	_forge_camera.look_at(_forge_cam_look_at, Vector3.UP)


func _build_desktop_forge_selector() -> void:
	_ensure_campaign_ui()
	if not is_instance_valid(_campaign_ui_layer):
		return
	var root := _campaign_ui_layer.get_node_or_null("CampaignUIRoot") as Control
	if root == null:
		return

	_forge_ui_panel = PanelContainer.new()
	_forge_ui_panel.name = "WorkbenchForgeSelector"
	_forge_ui_panel.visible = false
	_forge_ui_panel.anchor_left = 0.5
	_forge_ui_panel.anchor_right = 0.5
	_forge_ui_panel.anchor_top = 1.0
	_forge_ui_panel.anchor_bottom = 1.0
	_forge_ui_panel.offset_left = -380.0
	_forge_ui_panel.offset_right = 380.0
	_forge_ui_panel.offset_top = -182.0
	_forge_ui_panel.offset_bottom = -114.0
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color(0.022, 0.030, 0.052, 0.84)
	sb.border_color = Color(0.95, 0.80, 0.44, 0.72)
	sb.border_width_top = 2
	sb.corner_radius_top_left = 6
	sb.corner_radius_top_right = 6
	sb.corner_radius_bottom_left = 6
	sb.corner_radius_bottom_right = 6
	sb.content_margin_left = 16
	sb.content_margin_right = 16
	sb.content_margin_top = 8
	sb.content_margin_bottom = 8
	_forge_ui_panel.add_theme_stylebox_override("panel", sb)
	root.add_child(_forge_ui_panel)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 6)
	_forge_ui_panel.add_child(vbox)

	var top := HBoxContainer.new()
	top.add_theme_constant_override("separation", 12)
	vbox.add_child(top)

	_forge_step_lbl = Label.new()
	_forge_step_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	if _cinzel_font != null:
		_forge_step_lbl.add_theme_font_override("font", _cinzel_font)
	_forge_step_lbl.add_theme_font_size_override("font_size", 14)
	_forge_step_lbl.add_theme_color_override("font_color", COL_GOLD)
	top.add_child(_forge_step_lbl)

	_forge_hint_lbl = Label.new()
	_forge_hint_lbl.add_theme_font_size_override("font_size", 12)
	_forge_hint_lbl.add_theme_color_override("font_color", COL_CYAN)
	_forge_hint_lbl.text = "[A / D] Cycle   •   [E / Enter] Snap Part"
	top.add_child(_forge_hint_lbl)

	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	row.alignment = BoxContainer.ALIGNMENT_CENTER
	vbox.add_child(row)

	_forge_choice_row = HBoxContainer.new()
	_forge_choice_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_forge_choice_row.add_theme_constant_override("separation", 6)
	_forge_choice_row.alignment = BoxContainer.ALIGNMENT_CENTER
	row.add_child(_forge_choice_row)

	_forge_confirm_btn = Button.new()
	_forge_confirm_btn.name = "ForgeConfirmButton"
	_forge_confirm_btn.text = "SNAP TO CRADLE"
	_forge_confirm_btn.custom_minimum_size = Vector2(158.0, 32.0)
	_forge_confirm_btn.pressed.connect(func():
		if current_step == 6:
			forge_ignite_blade()
		else:
			forge_snap_current_step()
	)
	row.add_child(_forge_confirm_btn)


func _build_vr_workbench_prompt() -> void:
	_vr_prompt_lbl = Label3D.new()
	_vr_prompt_lbl.name = "VRWorkbenchGuideLabel"
	_vr_prompt_lbl.position = CRADLE_POS + Vector3(0.0, 0.24, -0.05)
	_vr_prompt_lbl.font_size = 24
	_vr_prompt_lbl.pixel_size = 0.0011
	_vr_prompt_lbl.modulate = COL_GOLD
	_vr_prompt_lbl.outline_modulate = Color(0.02, 0.03, 0.06, 0.90)
	_vr_prompt_lbl.outline_size = 5
	_vr_prompt_lbl.billboard = BaseMaterial3D.BILLBOARD_FIXED_Y
	_vr_prompt_lbl.visible = false
	_props_root.add_child(_vr_prompt_lbl)


func _update_active_step_guidance() -> void:
	var step_titles := {
		1: "Step 1/6 — Select & Seat Your Kyber Crystal",
		2: "Step 2/6 — Attach Lightsaber Emitter",
		3: "Step 3/6 — Attach Activation Switch",
		4: "Step 4/6 — Attach Handgrip Sleeve",
		5: "Step 5/6 — Attach Pommel Cap",
		6: "Step 6/6 — Press Ignition Button to Activate Blade",
	}
	var slot: String = str(STEP_SLOTS[clampi(current_step, 1, 6)])
	set_objective(str(step_titles.get(current_step, "Forge your lightsaber")))
	forge_step_changed.emit(current_step, slot)

	if is_instance_valid(_tray_guide_ring):
		_tray_guide_ring.visible = true
		if current_step == 6:
			_tray_guide_ring.position = IGNITION_BTN_POS + Vector3(0.0, 0.012, 0.0)
			if _tray_guide_mat != null:
				_tray_guide_mat.albedo_color = _get_selected_crystal_color()
		else:
			var tp: Vector3 = TRAY_POSITIONS.get(slot, CRADLE_POS)
			_tray_guide_ring.position = tp + Vector3(0.0, 0.015, 0.0)
			if _tray_guide_mat != null:
				_tray_guide_mat.albedo_color = Color(0.96, 0.80, 0.38, 0.85)

	if is_instance_valid(_vr_prompt_lbl):
		_vr_prompt_lbl.visible = is_vr_active()
		_vr_prompt_lbl.text = "PRESS IGNITION BUTTON OR GRAB HILT" if current_step == 6 else ("GRAB %s -> PLACE IN CRADLE" % slot.to_upper())


func _refresh_forge_ui() -> void:
	if not is_instance_valid(_forge_ui_panel):
		return
	var show_panel := (phase == WorkshopPhase.FORGE_ACTIVE) and (not is_vr_active())
	_forge_ui_panel.visible = show_panel
	if not show_panel:
		return

	for c in _forge_choice_row.get_children():
		_forge_choice_row.remove_child(c)
		c.queue_free()
	_forge_choice_btns.clear()

	if current_step == 6:
		_forge_step_lbl.text = "STEP 6 / 6 — FIRST IGNITION"
		_forge_hint_lbl.text = "[E / Enter / Click] Ignite Lightsaber"
		_forge_confirm_btn.text = "IGNITE BLADE"
		var ready_lbl := Label.new()
		ready_lbl.text = "Custom hilt locked in magnetic cradle — ready to ignite!"
		ready_lbl.add_theme_color_override("font_color", COL_TEXT)
		ready_lbl.add_theme_font_size_override("font_size", 14)
		_forge_choice_row.add_child(ready_lbl)
		return

	var slot: String = str(STEP_SLOTS[clampi(current_step, 1, 5)])
	_forge_step_lbl.text = "STEP %d / 6 — %s" % [current_step, slot.to_upper()]
	_forge_hint_lbl.text = "[A / D] Cycle   •   [E / Enter] Snap Into Cradle"
	_forge_confirm_btn.text = "SEAT CRYSTAL" if slot == "crystal" else "SNAP PART"

	var choices := _get_choices_for_slot(slot)
	var cur_idx := int(selected_indices.get(slot, 0))
	for i in choices.size():
		var info: Dictionary = choices[i]
		var btn := Button.new()
		btn.text = str(info.get("name", "Option %d" % (i + 1)))
		btn.toggle_mode = true
		btn.button_pressed = (i == cur_idx)
		btn.custom_minimum_size = Vector2(0.0, 30.0)
		var captured_i := i
		btn.pressed.connect(func():
			forge_select_part(slot, captured_i)
		)
		_forge_choice_row.add_child(btn)
		_forge_choice_btns.append(btn)


# ==============================================================================
# UTILITY HELPERS
# ==============================================================================

func _cycle_current_step_choice(dir: int) -> void:
	if current_step < 1 or current_step > 5:
		return
	var slot: String = str(STEP_SLOTS[current_step])
	var cur := int(selected_indices.get(slot, 0))
	forge_select_part(slot, cur + dir)


func _normalize_slot(slot: String) -> String:
	var low := slot.strip_edges().to_lower()
	if low == "blade_color" or low == "kyber" or low == "crystal":
		return "crystal"
	if low in ["emitter", "switch", "sleeve", "pommel"]:
		return low
	return ""


func _get_choices_for_slot(slot: String) -> Array:
	if slot == "crystal":
		return CRYSTAL_CHOICES
	return PART_CHOICES.get(slot, []) as Array


func _get_selected_crystal_color() -> Color:
	var idx := clampi(int(selected_indices.get("crystal", 0)), 0, CRYSTAL_CHOICES.size() - 1)
	return CRYSTAL_CHOICES[idx]["color"] as Color


func _build_forged_saber_dict() -> Dictionary:
	var c_idx := clampi(int(selected_indices.get("crystal", 0)), 0, CRYSTAL_CHOICES.size() - 1)
	var blade_id := str(snapped_slots.get("crystal", ""))
	if blade_id.is_empty():
		blade_id = str(CRYSTAL_CHOICES[c_idx]["id"])
	var out := {"blade_color": blade_id}
	for slot in ["emitter", "switch", "sleeve", "pommel"]:
		var sid := str(snapped_slots.get(slot, ""))
		if sid.is_empty():
			var choices: Array = PART_CHOICES[slot]
			var idx := clampi(int(selected_indices.get(slot, 0)), 0, choices.size() - 1)
			sid = str(choices[idx]["id"])
		out[slot] = sid
	return out


func _update_crystal_tray_selection(idx: int) -> void:
	if is_instance_valid(_tray_crystal_light) and idx >= 0 and idx < CRYSTAL_CHOICES.size():
		_tray_crystal_light.light_color = CRYSTAL_CHOICES[idx]["color"] as Color
		_tray_crystal_light.light_energy = 2.0


func _update_part_tray_selection(_slot: String, _idx: int) -> void:
	# Visual lift & rotation handled smoothly in _animate_workshop_props
	pass


func _make_kyber_material(col: Color, shader: Shader) -> Material:
	if shader != null:
		var sm := ShaderMaterial.new()
		sm.shader = shader
		sm.set_shader_parameter("crystal_color", col)
		sm.set_shader_parameter("unstable_amount", 0.0)
		sm.set_shader_parameter("pulse_speed", 2.8)
		return sm
	var std := StandardMaterial3D.new()
	std.albedo_color = col
	std.emission_enabled = true
	std.emission = col
	std.emission_energy_multiplier = 2.4
	std.roughness = 0.14
	std.metallic = 0.1
	return std


func _instantiate_kyber_visual(packed: PackedScene, mat: Material, scl: float) -> Node3D:
	if packed != null:
		var inst := packed.instantiate() as Node3D
		if inst != null:
			inst.scale = Vector3.ONE * scl
			_apply_material_recursive(inst, mat)
			return inst
	var mi := MeshInstance3D.new()
	var pm := PrismMesh.new()
	pm.size = Vector3(0.022, 0.064, 0.022) * scl
	mi.mesh = pm
	mi.material_override = mat
	return mi


func _apply_material_recursive(node: Node, mat: Material) -> void:
	if node is MeshInstance3D:
		(node as MeshInstance3D).material_override = mat
	for c in node.get_children():
		_apply_material_recursive(c, mat)
