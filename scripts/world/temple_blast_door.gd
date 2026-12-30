class_name TempleBlastDoor
extends Node3D
## Interactive Temple Security Blast Door (v1.28.0 M3).
##
## Placed at key tactical choke-points (Archives, Hangar, Map Room):
## - Starts OPEN in peaceful Explore mode; interactive in Battle & Knightfall Siege modes.
## - Troopers can hack/toggle the keypad (`interact_toggle`) or shoot the lock (`apply_blaster_hit`).
## - Jedi can carve straight through closed durasteel leaves with Lightsaber cuts (`apply_saber_cut`)
##   or Force-Push breach them into permanent glowing molten-edged BREACHED state!
## - Anti-stuck guarantee: closed doors automatically yield after a tactical lockdown window or
##   when approaching AI squads initiate breach/hack so navigation never deadlocks.

signal door_state_changed(door_id: String, new_state: String)

const GLB_PATH := "res://assets/environment/props/temple_blast_door.glb"
const OPEN_SLIDE_X := 1.88
const DOOR_MAX_HP := 90.0
const HACK_DURATION := 1.40
const AUTO_UNLOCK_SEC := 14.0

enum DoorState { OPEN, CLOSED, HACKING, BREACHED }

@export var door_id: String = "blast_door"
@export var start_closed: bool = false

var state: DoorState = DoorState.OPEN
var door_hp: float = DOOR_MAX_HP
var _slide_alpha: float = 1.0  # 0.0 = fully closed, 1.0 = fully open
var _hack_timer: float = 0.0
var _closed_timer: float = 0.0
var _ai_prox_timer: float = 0.0

var _leaf_left: Node3D = null
var _leaf_right: Node3D = null
var _blocker_body: StaticBody3D = null
var _blocker_shape: CollisionShape3D = null
var _status_light: OmniLight3D = null
var _seam_melt_light: OmniLight3D = null
var _led_mat: StandardMaterial3D = null


func _ready() -> void:
	add_to_group("temple_blast_door")
	add_to_group("interactive_door")
	_build_door()
	if start_closed:
		force_close()
	else:
		force_open()


func _build_door() -> void:
	if ResourceLoader.exists(GLB_PATH):
		var packed := load(GLB_PATH) as PackedScene
		if packed != null:
			var inst := packed.instantiate() as Node3D
			if inst != null:
				inst.name = "BlastDoorMesh"
				add_child(inst)
				_leaf_left = inst.find_child("LeafLeft", true, false) as Node3D
				_leaf_right = inst.find_child("LeafRight", true, false) as Node3D
				for raw_mi: Variant in inst.find_children("*", "MeshInstance3D", true, false):
					if not is_instance_valid(raw_mi):
						continue
					var m3 := raw_mi as MeshInstance3D
					if m3 == null or m3.mesh == null:
						continue
					for s in m3.mesh.get_surface_count():
						var mat := m3.mesh.surface_get_material(s)
						if mat != null and mat.resource_name.to_lower().contains("led"):
							if _led_mat == null:
								_led_mat = (mat as BaseMaterial3D).duplicate() as StandardMaterial3D
							m3.set_surface_override_material(s, _led_mat)

	# Solid doorway collision wall active ONLY while door is closed/hacking
	_blocker_body = StaticBody3D.new()
	_blocker_body.name = "DoorBlocker"
	_blocker_body.collision_layer = 1
	_blocker_body.collision_mask = 0
	_blocker_body.set_meta("temple_blast_door", self)
	_blocker_body.add_to_group("blast_door_collider")
	_blocker_shape = CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(4.02, 4.15, 0.34)
	_blocker_shape.shape = box
	_blocker_shape.position = Vector3(0.0, 2.08, 0.0)
	_blocker_body.add_child(_blocker_shape)
	add_child(_blocker_body)

	if DisplayServer.get_name() != "headless":
		_status_light = OmniLight3D.new()
		_status_light.position = Vector3(0.0, 2.45, 0.0)
		_status_light.omni_range = 4.2
		_status_light.light_energy = 1.2
		_status_light.shadow_enabled = false
		add_child(_status_light)

		_seam_melt_light = OmniLight3D.new()
		_seam_melt_light.position = Vector3(0.0, 1.85, 0.0)
		_seam_melt_light.light_color = Color(1.0, 0.42, 0.08)
		_seam_melt_light.omni_range = 4.6
		_seam_melt_light.light_energy = 0.0
		_seam_melt_light.shadow_enabled = false
		add_child(_seam_melt_light)


func get_door_state() -> String:
	match state:
		DoorState.OPEN: return "open"
		DoorState.CLOSED: return "closed"
		DoorState.HACKING: return "hacking"
		_: return "breached"


func is_passable() -> bool:
	return state == DoorState.OPEN or state == DoorState.BREACHED


func force_open() -> void:
	state = DoorState.OPEN
	_slide_alpha = 1.0
	_closed_timer = 0.0
	_hack_timer = 0.0
	_apply_leaf_visuals()
	_update_status_visuals()


func force_close() -> void:
	if state == DoorState.BREACHED:
		return
	state = DoorState.CLOSED
	_slide_alpha = 0.0
	_closed_timer = 0.0
	_hack_timer = 0.0
	_apply_leaf_visuals()
	_update_status_visuals()


## Player / Trooper keypad interact: hacks closed door open (1.4s) or locks an open door tactically.
func interact_toggle(_actor: Node = null) -> bool:
	if state == DoorState.BREACHED:
		return false
	if state == DoorState.OPEN:
		state = DoorState.CLOSED
		_closed_timer = 0.0
		AudioManager.play_3d("laat_door_close", global_position + Vector3.UP * 2.0, -4.0)
		_update_status_visuals()
		door_state_changed.emit(door_id, "closed")
		return true
	if state == DoorState.CLOSED:
		state = DoorState.HACKING
		_hack_timer = HACK_DURATION
		AudioManager.play_3d("blaster_cool_success", global_position + Vector3.UP * 1.4, -4.5, 0.04, 0.85)
		_update_status_visuals()
		door_state_changed.emit(door_id, "hacking")
		return true
	return false


## Jedi Lightsaber melt-cut or Force-Push breach against closed durasteel blast doors!
func apply_saber_cut(damage: float, hit_pos: Vector3 = Vector3.ZERO, _attacker: Node = null) -> bool:
	if state == DoorState.OPEN or state == DoorState.BREACHED:
		return false
	var fx := hit_pos if hit_pos != Vector3.ZERO else (global_position + Vector3.UP * 1.55)
	door_hp = maxf(0.0, door_hp - maxf(damage, 28.0))
	VfxManager.spawn_spark_burst(fx, Color(1.0, 0.54, 0.14), 22, Vector3.UP, 68.0)
	var clash_name := AudioManager.pick_saber_clash_sfx() if AudioManager.has_method("pick_saber_clash_sfx") else "saber_clash"
	AudioManager.play_3d(clash_name, fx, -2.0, 0.06, 0.82)
	if is_instance_valid(_seam_melt_light):
		_seam_melt_light.light_energy = lerpf(1.2, 4.8, 1.0 - (door_hp / DOOR_MAX_HP))
	if door_hp <= 0.0:
		_complete_breach(fx)
		return true
	return false


## Blaster bolts hitting the security lock panel weaken/override the blast door cleanly.
func apply_blaster_hit(damage: float, hit_pos: Vector3 = Vector3.ZERO) -> bool:
	if state == DoorState.OPEN or state == DoorState.BREACHED:
		return false
	door_hp = maxf(0.0, door_hp - maxf(damage * 0.45, 8.0))
	if hit_pos != Vector3.ZERO:
		VfxManager.spawn_spark_burst(hit_pos, Color(0.55, 0.82, 1.0), 8, Vector3.UP, 36.0)
	if door_hp <= 0.0:
		_complete_breach(hit_pos if hit_pos != Vector3.ZERO else (global_position + Vector3.UP * 1.5))
		return true
	if state == DoorState.CLOSED and door_hp < DOOR_MAX_HP * 0.65:
		interact_toggle(null)
	return false


func _complete_breach(fx: Vector3) -> void:
	state = DoorState.BREACHED
	door_hp = 0.0
	AudioManager.play_3d("prop_shatter", fx, 0.0, 0.06)
	VfxManager.spawn_impact_flash(fx, Color(1.0, 0.48, 0.12), 7.5, 6.5, 0.26)
	VfxManager.spawn_spark_burst(fx, Color(1.0, 0.52, 0.12), 34, Vector3.UP, 84.0)
	if is_inside_tree():
		RobeClothModifier.broadcast_force_gust(get_tree(), fx, global_basis.z, 14.0, 9.0)
	_update_status_visuals()
	door_state_changed.emit(door_id, "breached")


func _physics_process(delta: float) -> void:
	if state == DoorState.HACKING:
		_hack_timer -= delta
		if _hack_timer <= 0.0:
			state = DoorState.OPEN
			AudioManager.play_3d("laat_door_open", global_position + Vector3.UP * 2.0, -4.0)
			_update_status_visuals()
			door_state_changed.emit(door_id, "open")
	elif state == DoorState.CLOSED:
		_closed_timer += delta
		if _closed_timer >= AUTO_UNLOCK_SEC:
			interact_toggle(null)
		elif is_inside_tree():
			# Anti-stuck AI awareness: if any combatant queues within 3.2m of a closed blast door, auto-hack open!
			var near_actor := false
			for raw_n: Variant in get_tree().get_nodes_in_group("character"):
				if not is_instance_valid(raw_n):
					continue
				var c := raw_n as CharacterBase
				if c != null and not c.is_dead and c.global_position.distance_squared_to(global_position) < 10.5:
					near_actor = true
					break
			if near_actor:
				_ai_prox_timer += delta
				if _ai_prox_timer >= 2.2:
					_ai_prox_timer = 0.0
					interact_toggle(null)
			else:
				_ai_prox_timer = maxf(0.0, _ai_prox_timer - delta)

	var target_alpha := 1.0 if (state == DoorState.OPEN or state == DoorState.BREACHED) else 0.0
	var speed := 3.6 if state == DoorState.BREACHED else 2.2
	if absf(_slide_alpha - target_alpha) > 0.002:
		_slide_alpha = move_toward(_slide_alpha, target_alpha, speed * delta)
		_apply_leaf_visuals()

	if is_instance_valid(_seam_melt_light) and _seam_melt_light.light_energy > 0.01 and state == DoorState.BREACHED:
		_seam_melt_light.light_energy = maxf(0.0, _seam_melt_light.light_energy - 0.55 * delta)


func _apply_leaf_visuals() -> void:
	var slide := _slide_alpha * OPEN_SLIDE_X
	if is_instance_valid(_leaf_left):
		_leaf_left.position.x = -slide
	if is_instance_valid(_leaf_right):
		_leaf_right.position.x = slide
	if is_instance_valid(_blocker_shape):
		_blocker_shape.disabled = (_slide_alpha > 0.65)


func _update_status_visuals() -> void:
	var col: Color
	match state:
		DoorState.OPEN:
			col = Color(0.16, 0.94, 0.42)
		DoorState.CLOSED:
			col = Color(1.0, 0.18, 0.12)
		DoorState.HACKING:
			col = Color(1.0, 0.72, 0.12)
		_:
			col = Color(1.0, 0.40, 0.08)
	if _led_mat != null:
		_led_mat.albedo_color = col
		_led_mat.emission = col
	if is_instance_valid(_status_light):
		_status_light.light_color = col
		_status_light.light_energy = 1.6 if state != DoorState.OPEN else 0.55
