class_name JediFacialAnimator
extends Node
## Procedural Jedi Facial Micro-Animation & Breathing Controller (v1.30.0 A3).
##
## Mounted directly on JediAppearance so BOTH live gameplay Jedi and the 3D Jedi Customizer
## close-up preview exhibit natural lifelike expression without requiring blendshape morphs:
## - Natural eyelid blinking (3.2-5.8 s randomized cadence, occasional human double-blink,
##   130 ms ease-in-out curve) via fitted skin-matched upper eyelid shutters over MakeHuman
##   Eyes_* meshes (gracefully skipped on helmeted heads).
## - Subtle eye micro-saccades (+/- 2.2 deg gaze darts) & combat-intensity brow focus.
## - Clean breathing phase telemetry (0.22 Hz calm idle -> 0.55 Hz active combat) consumed
##   by CharacterIKModifier for natural chest/shoulder breathing motion.

var _head_root: Node3D = null
var _head_id: String = ""
var _eye_meshes: Array = []
var _brow_meshes: Array = []
var _eyelid_shutters: Array = []
var _eyelid_open_y: Array[float] = []
var _eyelid_travel: float = 0.0125
var _eye_base_xforms: Array[Transform3D] = []
var _brow_base_y: Array[float] = []
var _lekku_meshes: Array = []
var _lekku_base_rots: Array[Vector3] = []
var _lekku_sway_phase: float = 0.0

var _rng := RandomNumberGenerator.new()
var _blink_timer: float = 2.4
var _blink_elapsed: float = -1.0
var _blink_duration: float = 0.135
var _double_blink_queued: bool = false
var _blink_weight: float = 0.0
var _blink_count: int = 0

var _saccade_timer: float = 1.2
var _gaze_current: Vector2 = Vector2.ZERO
var _gaze_target: Vector2 = Vector2.ZERO
var _combat_intensity: float = 0.0
var _breath_phase: float = 0.0
var _breath_rate_hz: float = 0.22
var _active: bool = false


func _ready() -> void:
	_rng.seed = int(get_instance_id()) ^ 0x5EED1300
	_blink_timer = _rng.randf_range(1.6, 4.4)
	_saccade_timer = _rng.randf_range(0.7, 1.9)


func bind_head(head_root: Node3D, head_id: String) -> void:
	_cleanup_shutters()
	_head_root = head_root
	_head_id = head_id
	_eye_meshes.clear()
	_brow_meshes.clear()
	_eye_base_xforms.clear()
	_brow_base_y.clear()
	_lekku_meshes.clear()
	_lekku_base_rots.clear()
	_active = false

	if head_root == null or not is_instance_valid(head_root):
		return
	var low_id := head_id.to_lower()
	if low_id.contains("helmet") or low_id.contains("mask"):
		return

	_active = true
	var skin_col := _estimate_head_skin_color(head_root, low_id)
	var is_goggled := low_id.contains("keldor")
	for child_raw: Variant in head_root.find_children("*", "MeshInstance3D", true, false):
		if not is_instance_valid(child_raw) or not (child_raw is MeshInstance3D):
			continue
		var mi := child_raw as MeshInstance3D
		if mi.mesh == null:
			continue
		var cname := mi.name.to_lower()
		if cname.contains("lekku") or cname.contains("montral") or cname.contains("padawan_braid"):
			_lekku_meshes.append(mi)
			_lekku_base_rots.append(mi.rotation)
		elif not is_goggled and cname.contains("eye") and not cname.contains("eyebrow") and not cname.contains("eyelash"):
			_eye_meshes.append(mi)
			_eye_base_xforms.append(mi.transform)
		elif not is_goggled and (cname.contains("eyebrow") or cname.contains("brow")):
			_brow_meshes.append(mi)
			_brow_base_y.append(mi.position.y)

	# Build anatomically fitted, skin-matched upper eyelid blink shutters over real Eyes_* orbits
	if not is_goggled and not _eye_meshes.is_empty():
		var first_eye_raw: Variant = _eye_meshes[0]
		if is_instance_valid(first_eye_raw) and first_eye_raw is MeshInstance3D:
			_build_eyelid_shutters(first_eye_raw as MeshInstance3D, skin_col)


func set_combat_intensity(intensity: float) -> void:
	_combat_intensity = clampf(intensity, 0.0, 1.0)
	_breath_rate_hz = lerpf(0.22, 0.55, _combat_intensity)


func _process(delta: float) -> void:
	if not _active or _head_root == null or not is_instance_valid(_head_root):
		return
	var dt := minf(delta, 0.05)
	_breath_phase = fmod(_breath_phase + dt * _breath_rate_hz * TAU, TAU)

	# 1. Natural randomized eyelid blinking (3.2-5.8 s cadence + 18% human double-blink)
	if _blink_elapsed >= 0.0:
		_blink_elapsed += dt
		if _blink_elapsed >= _blink_duration:
			_blink_elapsed = -1.0
			_blink_weight = 0.0
			if _double_blink_queued:
				_double_blink_queued = false
				_blink_timer = 0.14
			else:
				_blink_timer = _rng.randf_range(3.2, 5.8) * lerpf(1.0, 0.78, _combat_intensity)
		else:
			var u := _blink_elapsed / _blink_duration
			# Fast close (0..0.42), smooth natural lid lift (0.42..1.0)
			if u < 0.42:
				var c := u / 0.42
				_blink_weight = c * c * (3.0 - 2.0 * c)
			else:
				var o := 1.0 - (u - 0.42) / 0.58
				_blink_weight = o * o * (3.0 - 2.0 * o)
	else:
		_blink_timer -= dt
		if _blink_timer <= 0.0:
			trigger_blink()

	# 2. Subtle eye micro-saccades (+/- 2.2 deg yaw, +/- 1.1 deg pitch)
	_saccade_timer -= dt
	if _saccade_timer <= 0.0:
		_saccade_timer = _rng.randf_range(0.85, 2.35) * lerpf(1.0, 0.65, _combat_intensity)
		if _rng.randf() < 0.35:
			_gaze_target = Vector2.ZERO
		else:
			_gaze_target = Vector2(
				_rng.randf_range(-2.2, 2.2),
				_rng.randf_range(-1.0, 1.1)
			)
	_gaze_current = _gaze_current.lerp(_gaze_target, minf(1.0, dt * 14.0))

	_apply_facial_pose()


func trigger_blink() -> void:
	if not _active:
		return
	_blink_elapsed = 0.0
	_blink_count += 1
	_double_blink_queued = (_rng.randf() < 0.16) and _combat_intensity < 0.4


func _apply_facial_pose() -> void:
	# Eyelid shutters: invisible when fully open (0.0mm artifact risk!), glide down cleanly during blink!
	var show_lid := _blink_weight > 0.04
	for i in _eyelid_shutters.size():
		var lid_raw: Variant = _eyelid_shutters[i]
		if not is_instance_valid(lid_raw) or not (lid_raw is MeshInstance3D):
			continue
		var lid := lid_raw as MeshInstance3D
		lid.visible = show_lid
		if show_lid:
			lid.position.y = _eyelid_open_y[i] - _eyelid_travel * _blink_weight
			lid.scale.y = lerpf(0.28, 1.0, _blink_weight)

	# Eye micro-saccade rotation around eye center (tiny natural life-spark, never wall-eyed!)
	var yaw_r := deg_to_rad(_gaze_current.x)
	var pitch_r := deg_to_rad(_gaze_current.y)
	for i in _eye_meshes.size():
		var em_raw: Variant = _eye_meshes[i]
		if not is_instance_valid(em_raw) or not (em_raw is MeshInstance3D) or i >= _eye_base_xforms.size():
			continue
		var em := em_raw as MeshInstance3D
		if em.mesh == null:
			continue
		var base_xf: Transform3D = _eye_base_xforms[i]
		var aabb := em.mesh.get_aabb()
		var piv := aabb.get_center()
		var rot_b := Basis.from_euler(Vector3(pitch_r, yaw_r, 0.0))
		em.transform = base_xf * Transform3D(Basis.IDENTITY, piv) * Transform3D(rot_b, Vector3.ZERO) * Transform3D(Basis.IDENTITY, -piv)

	# Focused combat brow intensity (subtle -1.4 mm lower when defending / fighting)
	for i in _brow_meshes.size():
		var bm_raw: Variant = _brow_meshes[i]
		if not is_instance_valid(bm_raw) or not (bm_raw is MeshInstance3D) or i >= _brow_base_y.size():
			continue
		var bm := bm_raw as MeshInstance3D
		bm.position.y = _brow_base_y[i] - 0.0014 * _combat_intensity - 0.0008 * _blink_weight

	# v1.31.0 P2 — Organic Togruta Lekku / Padawan Braid gentle secondary sway synced with breathing
	if not _lekku_meshes.is_empty():
		_lekku_sway_phase = _breath_phase
		var sway_amp := lerpf(0.018, 0.044, _combat_intensity)
		for i in _lekku_meshes.size():
			var lm_raw: Variant = _lekku_meshes[i]
			if not is_instance_valid(lm_raw) or not (lm_raw is MeshInstance3D) or i >= _lekku_base_rots.size():
				continue
			var lm := lm_raw as MeshInstance3D
			var br: Vector3 = _lekku_base_rots[i]
			lm.rotation = br + Vector3(sin(_lekku_sway_phase) * sway_amp * 0.65, 0.0, cos(_lekku_sway_phase * 0.85) * sway_amp)


func _build_eyelid_shutters(eye_mi: MeshInstance3D, skin_col: Color) -> void:
	if eye_mi == null or eye_mi.mesh == null:
		return
	var aabb := eye_mi.mesh.get_aabb()
	if aabb.size.x < 0.02 or aabb.size.y < 0.005:
		return
	var center := aabb.get_center()
	var eye_half_sep := aabb.size.x * 0.31
	var lid_r := clampf(aabb.size.y * 0.56, 0.0085, 0.0155)
	_eyelid_travel = clampf(aabb.size.y * 0.68, 0.007, 0.014)

	var mat := StandardMaterial3D.new()
	mat.albedo_color = skin_col
	mat.roughness = 0.62
	mat.metallic = 0.0
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_PER_PIXEL

	var sph := SphereMesh.new()
	sph.radius = lid_r
	sph.height = lid_r * 1.45
	sph.radial_segments = 16
	sph.rings = 8
	sph.material = mat

	var parent_n := eye_mi.get_parent()
	if parent_n == null:
		return
	for side in [-1.0, 1.0]:
		var lid := MeshInstance3D.new()
		lid.name = "BlinkEyelid_%s" % ("L" if side < 0.0 else "R")
		lid.mesh = sph
		lid.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var open_y := center.y + lid_r * 0.62
		# Seat snugly right over the forward eyeball surface (glTF faces +Z)
		lid.position = Vector3(center.x + side * eye_half_sep, open_y, aabb.end.z - lid_r * 0.35)
		lid.scale = Vector3(1.18, 0.28, 0.52)
		lid.visible = false
		parent_n.add_child(lid)
		_eyelid_shutters.append(lid)
		_eyelid_open_y.append(open_y)


func _estimate_head_skin_color(head_root: Node3D, low_id: String) -> Color:
	if low_id.contains("togruta"):
		return Color(0.45, 0.16, 0.07)
	if low_id.contains("zabrak"):
		return Color(0.72, 0.50, 0.33)
	if low_id.contains("african"):
		return Color(0.28, 0.18, 0.13)
	if low_id.contains("asian"):
		return Color(0.76, 0.62, 0.50)
	if low_id.contains("elder"):
		return Color(0.74, 0.58, 0.48)
	for child_raw: Variant in head_root.find_children("*", "MeshInstance3D", true, false):
		if not is_instance_valid(child_raw) or not (child_raw is MeshInstance3D):
			continue
		var mi := child_raw as MeshInstance3D
		if mi.name.to_lower().contains("head") and mi.mesh != null and mi.mesh.get_surface_count() > 0:
			var m := mi.mesh.surface_get_material(0) as BaseMaterial3D
			if m != null and m.albedo_color.v > 0.15:
				return m.albedo_color.lerp(Color(0.72, 0.56, 0.46), 0.55)
	return Color(0.75, 0.58, 0.48)


func _cleanup_shutters() -> void:
	for s_raw: Variant in _eyelid_shutters:
		if is_instance_valid(s_raw) and s_raw is Node:
			(s_raw as Node).queue_free()
	_eyelid_shutters.clear()
	_eyelid_open_y.clear()


func get_blink_weight() -> float:
	return _blink_weight


func get_blink_count() -> int:
	return _blink_count


func get_gaze_offset_deg() -> Vector2:
	return _gaze_current


func get_breath_phase() -> float:
	return _breath_phase


func get_breath_rate_hz() -> float:
	return _breath_rate_hz


func is_active() -> bool:
	return _active
