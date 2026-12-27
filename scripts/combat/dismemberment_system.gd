class_name DismembermentSystem
extends RefCounted
## Film-reference Exact-Plane Lightsaber Dismemberment System for Order 66 (v1.24.0).
##
## Features:
## - Slices fallen enemies along the EXACT 3D VR or Non-VR lightsaber slash plane & direction
##   (decapitation, diagonal/horizontal torso bisection, arm severing, leg severing).
## - Preserves 100% of custom Clone Legion PBR markings (501st, 212th, Rex, Shiny, etc.) via
##   per-instance shader plane clipping with blazing white-hot -> molten-orange -> charred slag
##   cauterized rims that cool naturally over 6.5 seconds.
## - Attaches sculpted molten-cauterized interior cross-section caps flush on BOTH the ragdoll
##   stump and the detached tumbling RigidBody3D severed piece (zero hollow mesh gaps even at
##   15 cm close-up in VR!).
## - Fully toggleable at runtime via GameConfig.dismemberment_enabled and replicated cleanly
##   across VR <-> Non-VR multiplayer peers.

const PBR_CLIP_SHADER_PATH := "res://assets/shaders/dismember_pbr_clip.gdshader"
const MAX_ACTIVE_SEVERED_PC := 5
const MAX_ACTIVE_SEVERED_MOBILE := 3
const COOL_DURATION_SEC := 6.5
const SEVERED_LIFETIME_SEC := 14.0
const LAYER_WORLD := 1
const LAYER_PROP := 4
const LAYER_RAGDOLL := 16

const CAP_SHADER_CODE := """
shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_disabled, diffuse_burley, specular_schlick_ggx;
uniform float heat : hint_range(0.0, 1.0) = 1.0;
uniform vec3 blade_col : source_color = vec3(0.25, 0.68, 1.0);
void fragment() {
	vec2 p = UV * 2.0 - vec2(1.0);
	float r = length(p);
	if (r > 0.96) {
		discard;
	}
	float n = fract(sin(dot(floor(UV * 34.0), vec2(127.1, 311.7))) * 43758.5453);
	float crack = smoothstep(0.68, 0.94, n) * (1.0 - smoothstep(0.0, 0.85, r));
	float rim = smoothstep(0.66, 0.94, r);
	vec3 char_core = mix(vec3(0.024, 0.018, 0.016), vec3(0.075, 0.032, 0.022), n * 0.45);
	ALBEDO = char_core;
	ROUGHNESS = mix(0.94, 0.45, rim * heat);
	METALLIC = 0.06;
	vec3 hot_col = mix(vec3(0.95, 0.18, 0.02), vec3(1.0, 0.78, 0.36), smoothstep(0.78, 0.95, r));
	hot_col = mix(hot_col, blade_col * 1.15, smoothstep(0.86, 0.96, r) * 0.20);
	EMISSION = hot_col * (rim * 0.88 + crack * 0.26) * heat * 3.8;
}
"""

static var _pbr_clip_shader: Shader = null
static var _cap_shader: Shader = null
static var _active_severed: Array[Node] = []


## Lightweight runtime driver that tracks a live cut bone (on the ragdoll stump) OR a tumbling
## severed RigidBody3D, updating shader plane uniforms and cooling molten cauterization over 6.5 s.
class _PlaneCoolingTracker extends Node:
	var materials: Array[ShaderMaterial] = []
	var cap_material: ShaderMaterial = null
	var skeleton: Skeleton3D = null
	var bone_idx: int = -1
	var rigid_body: Node3D = null
	var local_origin: Vector3 = Vector3.ZERO
	var local_normal: Vector3 = Vector3.UP
	var cool_elapsed: float = 0.0
	var max_lifetime: float = -1.0
	var spark_timer: float = 0.0
	var blade_color: Color = Color(0.25, 0.68, 1.0)

	func _process(delta: float) -> void:
		cool_elapsed += delta
		if max_lifetime > 0.0 and cool_elapsed >= max_lifetime:
			if rigid_body != null and is_instance_valid(rigid_body):
				rigid_body.queue_free()
			else:
				queue_free()
			return
		var heat := pow(clampf(1.0 - cool_elapsed / COOL_DURATION_SEC, 0.0, 1.0), 1.45)
		var world_xf := Transform3D.IDENTITY
		var valid_xf := false
		if skeleton != null and is_instance_valid(skeleton) and skeleton.is_inside_tree() and bone_idx >= 0:
			world_xf = skeleton.global_transform * skeleton.get_bone_global_pose(bone_idx)
			valid_xf = true
		elif rigid_body != null and is_instance_valid(rigid_body) and rigid_body.is_inside_tree():
			world_xf = rigid_body.global_transform
			valid_xf = true
		if valid_xf:
			var w_origin := world_xf * local_origin
			var w_normal := (world_xf.basis * local_normal).normalized()
			for m in materials:
				if m != null:
					m.set_shader_parameter("dismember_origin", w_origin)
					m.set_shader_parameter("dismember_normal", w_normal)
					m.set_shader_parameter("dismember_heat", heat)
			if cap_material != null:
				cap_material.set_shader_parameter("heat", heat)
			if heat > 0.35 and rigid_body != null:
				spark_timer += delta
				if spark_timer >= 0.24:
					spark_timer = 0.0
					VfxManager.spawn_spark_burst(w_origin, Color(1.0, 0.55, 0.14).lerp(blade_color, 0.25), 4, w_normal, 52.0)


static func _get_pbr_clip_shader() -> Shader:
	if _pbr_clip_shader == null and ResourceLoader.exists(PBR_CLIP_SHADER_PATH):
		_pbr_clip_shader = load(PBR_CLIP_SHADER_PATH) as Shader
	return _pbr_clip_shader


static func _get_cap_shader() -> Shader:
	if _cap_shader == null:
		_cap_shader = Shader.new()
		_cap_shader.code = CAP_SHADER_CODE
	return _cap_shader


## Pure testable helper: computes exact 3D cut plane normal from live blade axis x slash velocity.
## Works identically for both VR physical swings and Non-VR saber combo arcs.
static func compute_slash_plane(blade_base: Vector3, blade_tip: Vector3, slash_vel: Vector3, swing_kind: String = "light") -> Vector3:
	var blade_dir := blade_tip - blade_base
	blade_dir = blade_dir.normalized() if blade_dir.length_squared() > 0.0001 else Vector3.UP
	var sv := slash_vel
	if sv.length_squared() < 0.01:
		# Deterministic angle fallback matching Non-VR combo arcs when velocity is near-zero
		match swing_kind:
			"heavy":
				sv = Vector3(0.42, -0.82, 0.38).normalized()
			_:
				sv = Vector3(0.92, -0.28, 0.24).normalized()
	else:
		sv = sv.normalized()
	var n := blade_dir.cross(sv)
	if n.length_squared() < 0.02:
		# Blade moved almost parallel to its own axis -> derive plane perpendicular to sweep
		n = sv.cross(Vector3.RIGHT if absf(sv.dot(Vector3.RIGHT)) < 0.85 else Vector3.FORWARD)
	n = n.normalized() if n.length_squared() > 0.0001 else Vector3.UP
	# Canonical orientation: prefer upward-pointing normal (+Y) so severed upper half is positive side
	if n.y < -0.15:
		n = -n
	return n


## Pure testable helper: classifies the exact anatomical cut zone & anchor bone from hit_pos + slash normal.
## Returns {"zone": String, "bone": String, "origin": Vector3, "normal": Vector3, "radius": float, "cap_radius": float}.
static func classify_cut_zone(target: Node3D, hit_pos: Vector3, cut_normal: Vector3) -> Dictionary:
	var n := cut_normal.normalized() if cut_normal.length_squared() > 0.0001 else Vector3.UP
	var base_y := target.global_position.y if (target != null and target.is_inside_tree()) else 0.0
	var rel_y := hit_pos.y - base_y
	var skel: Skeleton3D = target.get("skeleton") as Skeleton3D if (target != null and "skeleton" in target) else null

	# Default fallback (horizontal/diagonal torso bisect)
	var zone := "torso"
	var bone_name := "Spine1"
	var anchor_pos := hit_pos
	var zone_radius := 2.4
	var cap_radius := 0.112

	if skel != null and is_instance_valid(skel) and skel.is_inside_tree():
		var head_idx := skel.find_bone("Head")
		var neck_idx := skel.find_bone("Neck")
		var spine2_idx := skel.find_bone("Spine2")
		var spine1_idx := skel.find_bone("Spine1")
		var r_arm_idx := skel.find_bone("RightArm")
		var r_fore_idx := skel.find_bone("RightForeArm")
		var r_hand_idx := skel.find_bone("RightHand")
		var l_arm_idx := skel.find_bone("LeftArm")
		var l_fore_idx := skel.find_bone("LeftForeArm")
		var l_hand_idx := skel.find_bone("LeftHand")
		var r_leg_idx := skel.find_bone("RightUpLeg")
		var r_knee_idx := skel.find_bone("RightLeg")
		var l_leg_idx := skel.find_bone("LeftUpLeg")
		var l_knee_idx := skel.find_bone("LeftLeg")

		var sxf := skel.global_transform
		var head_p := (sxf * skel.get_bone_global_pose(head_idx)).origin if head_idx >= 0 else target.global_position + Vector3.UP * 1.62
		var neck_p := (sxf * skel.get_bone_global_pose(neck_idx)).origin if neck_idx >= 0 else head_p - Vector3.UP * 0.12
		var spine2_p := (sxf * skel.get_bone_global_pose(spine2_idx)).origin if spine2_idx >= 0 else target.global_position + Vector3.UP * 1.24
		var spine1_p := (sxf * skel.get_bone_global_pose(spine1_idx)).origin if spine1_idx >= 0 else target.global_position + Vector3.UP * 1.06

		# Check distances to each anatomical cluster relative to the exact hit_pos
		var d_neck := hit_pos.distance_to(neck_p)
		var d_head := hit_pos.distance_to(head_p)
		var d_r_arm := 99.0
		var r_arm_axis := Vector3.RIGHT
		var r_arm_anchor := spine2_p
		if r_arm_idx >= 0 and r_fore_idx >= 0:
			var ra := (sxf * skel.get_bone_global_pose(r_arm_idx)).origin
			var rf := (sxf * skel.get_bone_global_pose(r_fore_idx)).origin
			var rh := (sxf * skel.get_bone_global_pose(r_hand_idx)).origin if r_hand_idx >= 0 else rf + (rf - ra) * 0.85
			d_r_arm = minf(hit_pos.distance_to(ra.lerp(rf, 0.55)), hit_pos.distance_to(rf.lerp(rh, 0.45)))
			r_arm_axis = (rh - ra).normalized() if rh.distance_squared_to(ra) > 0.001 else Vector3.RIGHT
			r_arm_anchor = ra.lerp(rf, 0.65)
		var d_l_arm := 99.0
		var l_arm_axis := Vector3.LEFT
		var l_arm_anchor := spine2_p
		if l_arm_idx >= 0 and l_fore_idx >= 0:
			var la := (sxf * skel.get_bone_global_pose(l_arm_idx)).origin
			var lf := (sxf * skel.get_bone_global_pose(l_fore_idx)).origin
			var lh := (sxf * skel.get_bone_global_pose(l_hand_idx)).origin if l_hand_idx >= 0 else lf + (lf - la) * 0.85
			d_l_arm = minf(hit_pos.distance_to(la.lerp(lf, 0.55)), hit_pos.distance_to(lf.lerp(lh, 0.45)))
			l_arm_axis = (lh - la).normalized() if lh.distance_squared_to(la) > 0.001 else Vector3.LEFT
			l_arm_anchor = la.lerp(lf, 0.65)
		var d_r_leg := 99.0
		var r_leg_anchor := target.global_position + Vector3.UP * 0.62
		var r_leg_axis := Vector3.DOWN
		if r_leg_idx >= 0 and r_knee_idx >= 0:
			var rl := (sxf * skel.get_bone_global_pose(r_leg_idx)).origin
			var rk := (sxf * skel.get_bone_global_pose(r_knee_idx)).origin
			d_r_leg = hit_pos.distance_to(rl.lerp(rk, 0.5))
			r_leg_anchor = rl.lerp(rk, 0.45)
			r_leg_axis = (rk - rl).normalized() if rk.distance_squared_to(rl) > 0.001 else Vector3.DOWN
		var d_l_leg := 99.0
		var l_leg_anchor := target.global_position + Vector3.UP * 0.62
		var l_leg_axis := Vector3.DOWN
		if l_leg_idx >= 0 and l_knee_idx >= 0:
			var ll := (sxf * skel.get_bone_global_pose(l_leg_idx)).origin
			var lk := (sxf * skel.get_bone_global_pose(l_knee_idx)).origin
			d_l_leg = hit_pos.distance_to(ll.lerp(lk, 0.5))
			l_leg_anchor = ll.lerp(lk, 0.45)
			l_leg_axis = (lk - ll).normalized() if lk.distance_squared_to(ll) > 0.001 else Vector3.DOWN

		if minf(d_neck, d_head) <= 0.29 or rel_y >= 1.46:
			zone = "head"
			bone_name = "Neck" if neck_idx >= 0 else "Head"
			anchor_pos = neck_p + Vector3.UP * 0.02
			# Keep exact VR/Non-VR slash tilt while ensuring normal points broadly toward head (+Y >= 0.45)
			var head_up := (head_p - spine2_p).normalized() if head_p.distance_squared_to(spine2_p) > 0.001 else Vector3.UP
			if n.dot(head_up) < 0.0:
				n = -n
			if n.dot(head_up) < 0.48:
				n = n.lerp(head_up, 0.42).normalized()
			zone_radius = 0.29
			cap_radius = 0.072
		elif d_r_arm <= 0.25 and d_r_arm <= d_l_arm and hit_pos.distance_to(spine2_p) > 0.16:
			zone = "right_arm"
			bone_name = "RightArm"
			anchor_pos = r_arm_anchor
			if n.dot(r_arm_axis) < 0.0:
				n = -n
			if n.dot(r_arm_axis) < 0.45:
				n = n.lerp(r_arm_axis, 0.45).normalized()
			zone_radius = 0.23
			cap_radius = 0.056
		elif d_l_arm <= 0.25 and hit_pos.distance_to(spine2_p) > 0.16:
			zone = "left_arm"
			bone_name = "LeftArm"
			anchor_pos = l_arm_anchor
			if n.dot(l_arm_axis) < 0.0:
				n = -n
			if n.dot(l_arm_axis) < 0.45:
				n = n.lerp(l_arm_axis, 0.45).normalized()
			zone_radius = 0.23
			cap_radius = 0.056
		elif rel_y <= 0.78 and minf(d_r_leg, d_l_leg) <= 0.34:
			if d_r_leg <= d_l_leg:
				zone = "right_leg"
				bone_name = "RightUpLeg"
				anchor_pos = r_leg_anchor
				if n.dot(r_leg_axis) < 0.0:
					n = -n
				if n.dot(r_leg_axis) < 0.45:
					n = n.lerp(r_leg_axis, 0.45).normalized()
			else:
				zone = "left_leg"
				bone_name = "LeftUpLeg"
				anchor_pos = l_leg_anchor
				if n.dot(l_leg_axis) < 0.0:
					n = -n
				if n.dot(l_leg_axis) < 0.45:
					n = n.lerp(l_leg_axis, 0.45).normalized()
			zone_radius = 0.25
			cap_radius = 0.075
		else:
			zone = "torso"
			bone_name = "Spine1" if spine1_idx >= 0 else ("Spine2" if spine2_idx >= 0 else "Hips")
			anchor_pos = spine1_p.lerp(spine2_p, clampf((hit_pos.y - spine1_p.y) / maxf(spine2_p.y - spine1_p.y, 0.08), 0.0, 1.0))
			# Preserve the EXACT diagonal / horizontal slash angle from VR or Non-VR swing!
			var torso_up := (spine2_p - spine1_p).normalized() if spine2_p.distance_squared_to(spine1_p) > 0.001 else Vector3.UP
			if n.dot(torso_up) < 0.0:
				n = -n
			# Prevent pure vertical split along spine where cap wouldn't sit cleanly — keep up to ~62 deg dramatic diagonal!
			if n.dot(torso_up) < 0.45:
				n = n.lerp(torso_up, 0.35).normalized()
			zone_radius = 2.4
			cap_radius = 0.112
	else:
		if rel_y >= 1.46:
			zone = "head"
			bone_name = "Head"
			zone_radius = 0.29
			cap_radius = 0.072
		elif rel_y <= 0.78:
			zone = "right_leg"
			bone_name = "RightUpLeg"
			zone_radius = 0.25
			cap_radius = 0.075

	return {
		"zone": zone,
		"bone": bone_name,
		"origin": anchor_pos,
		"normal": n.normalized(),
		"radius": zone_radius,
		"cap_radius": cap_radius,
	}


## Triggers exact-plane lightsaber dismemberment on a freshly slain character.
## Returns true when dismemberment was applied.
static func try_dismember(
	target: Node3D,
	hit_pos: Vector3,
	cut_normal: Vector3,
	slash_vel: Vector3,
	blade_color: Color = Color(0.25, 0.68, 1.0),
	from_network: bool = false
) -> bool:
	if not GameConfig.dismemberment_enabled:
		return false
	if target == null or not is_instance_valid(target) or not target.is_inside_tree():
		return false
	if target.has_meta("o66_dismembered"):
		return false
	var skel: Skeleton3D = target.get("skeleton") as Skeleton3D if "skeleton" in target else null
	if skel == null or not is_instance_valid(skel) or not skel.is_inside_tree():
		return false

	var info := classify_cut_zone(target, hit_pos, cut_normal)
	var bone_name := str(info["bone"])
	var b_idx := skel.find_bone(bone_name)
	if b_idx < 0:
		b_idx = skel.find_bone("Spine1")
	if b_idx < 0:
		b_idx = skel.find_bone("Hips")
	if b_idx < 0:
		return false

	var w_origin: Vector3 = info["origin"]
	var w_normal: Vector3 = (info["normal"] as Vector3).normalized()
	var zone_radius: float = float(info["radius"])
	var cap_radius: float = float(info["cap_radius"])
	var bone_world := skel.global_transform * skel.get_bone_global_pose(b_idx)
	var bone_inv := bone_world.affine_inverse()
	var local_origin := bone_inv * w_origin
	var local_normal := (bone_inv.basis * w_normal).normalized()

	var ok := apply_dismemberment_local(target, bone_name, local_origin, local_normal, slash_vel, blade_color, zone_radius, cap_radius, str(info["zone"]))
	if ok and not from_network and target.has_method("broadcast_dismemberment"):
		target.call("broadcast_dismemberment", bone_name, local_origin, local_normal, slash_vel, blade_color, zone_radius, cap_radius, str(info["zone"]))
	return ok


## Applies dismemberment deterministically from bone-local coordinates (shared by local strikes and ENet RPCs).
static func apply_dismemberment_local(
	target: Node3D,
	bone_name: String,
	local_origin: Vector3,
	local_normal: Vector3,
	slash_vel: Vector3,
	blade_color: Color,
	zone_radius: float,
	cap_radius: float,
	zone_name: String = "torso"
) -> bool:
	if not GameConfig.dismemberment_enabled:
		return false
	if target == null or not is_instance_valid(target) or not target.is_inside_tree():
		return false
	if target.has_meta("o66_dismembered"):
		return false
	var skel: Skeleton3D = target.get("skeleton") as Skeleton3D if "skeleton" in target else null
	if skel == null or not is_instance_valid(skel) or not skel.is_inside_tree():
		return false
	var vis_root: Node3D = target.get("visual_root") as Node3D if "visual_root" in target else null
	var b_idx := skel.find_bone(bone_name)
	if b_idx < 0:
		b_idx = skel.find_bone("Spine1")
	if b_idx < 0:
		return false

	target.set_meta("o66_dismembered", true)
	target.set_meta("o66_dismember_zone", zone_name)

	var bone_world := skel.global_transform * skel.get_bone_global_pose(b_idx)
	var w_origin := bone_world * local_origin
	var w_normal := (bone_world.basis * local_normal).normalized()

	# 1. Spawn the tumbling severed half FIRST (snapshots clean pre-clip posed skeleton & materials!)
	var severed_body := _spawn_severed_piece(target, vis_root, skel, w_origin, w_normal, slash_vel, blade_color, zone_radius, cap_radius, zone_name)

	# 2. Apply exact-plane clip + glowing molten cauterization rim to the main body stump (side = -1.0)
	var stump_mats := _apply_clip_materials_recursive(vis_root, w_origin, w_normal, -1.0, zone_radius, blade_color)

	# 3. Attach sculpted dark-charred molten interior cap onto the live cut bone on the ragdoll stump
	var stump_cap_mat := _attach_cauterized_cap_to_bone(skel, bone_name, local_origin, local_normal, cap_radius, blade_color)

	# 4. Track the live ragdoll cut bone every frame so the clip plane follows the falling body seamlessly!
	var stump_tracker := _PlaneCoolingTracker.new()
	stump_tracker.name = "DismemberStumpTracker"
	stump_tracker.materials = stump_mats
	stump_tracker.cap_material = stump_cap_mat
	stump_tracker.skeleton = skel
	stump_tracker.bone_idx = b_idx
	stump_tracker.local_origin = local_origin
	stump_tracker.local_normal = local_normal
	stump_tracker.blade_color = blade_color
	target.add_child(stump_tracker)

	# 5. If the Trooper's right blaster arm or upper torso was severed, release/hide held blaster cleanly
	if (zone_name == "right_arm" or zone_name == "torso") and target.is_in_group("trooper"):
		var wp := target.get("_weapon_pivot") as Node3D
		if wp != null and is_instance_valid(wp):
			wp.visible = false

	# 6. Dramatic cauterization plasma flash + sparks + sizzle right along the exact cut seam
	VfxManager.spawn_impact_flash(w_origin, Color(1.0, 0.48, 0.12).lerp(blade_color, 0.25), 5.4, 5.2, 0.22)
	VfxManager.spawn_spark_burst(w_origin, Color(1.0, 0.65, 0.22).lerp(blade_color, 0.30), 26, w_normal, 58.0)
	AudioManager.play_3d("saber_burn_sizzle", w_origin, -1.5, 0.06)

	if severed_body != null:
		target.set_meta("o66_severed_piece", severed_body)
	return true


static func _spawn_severed_piece(
	target: Node3D,
	vis_root: Node3D,
	src_skel: Skeleton3D,
	w_origin: Vector3,
	w_normal: Vector3,
	slash_vel: Vector3,
	blade_color: Color,
	zone_radius: float,
	cap_radius: float,
	zone_name: String
) -> RigidBody3D:
	var parent_world := target.get_parent()
	if parent_world == null or vis_root == null:
		return null

	_enforce_severed_cap()

	var rb := RigidBody3D.new()
	rb.name = "Severed_%s_%d" % [zone_name, target.get_instance_id()]
	rb.collision_layer = LAYER_RAGDOLL
	rb.collision_mask = LAYER_WORLD | LAYER_PROP
	rb.mass = 16.0 if zone_name == "torso" else (4.2 if zone_name == "head" else 5.5)
	rb.linear_damp = 0.22
	rb.angular_damp = 1.15
	rb.continuous_cd = true

	# Center RigidBody3D slightly on the positive (severed) side of the exact cut plane
	var com_offset := 0.24 if zone_name == "torso" else (0.12 if zone_name == "head" else 0.18)
	var rb_origin := w_origin + w_normal * com_offset
	rb.global_transform = Transform3D(Basis.IDENTITY, rb_origin)
	parent_world.add_child(rb)

	# Collider sized to severed chunk
	var cs := CollisionShape3D.new()
	if zone_name == "head":
		var sph := SphereShape3D.new()
		sph.radius = 0.125
		cs.shape = sph
	else:
		var cap := CapsuleShape3D.new()
		cap.radius = 0.14 if zone_name == "torso" else 0.065
		cap.height = 0.44 if zone_name == "torso" else 0.34
		cs.shape = cap
	rb.add_child(cs)

	# Duplicate ONLY the visual hierarchy (strip scripts/modifiers/simulators/AnimationPlayers)
	# and freeze exact live Skeleton3D pose so it renders identically to the sliced Clone/Jedi!
	var vis_dup := _clone_posed_visual(vis_root, src_skel)
	if vis_dup != null:
		rb.add_child(vis_dup)
		vis_dup.global_transform = vis_root.global_transform
		var sev_mats := _apply_clip_materials_recursive(vis_dup, w_origin, w_normal, 1.0, zone_radius, blade_color)

		var rb_inv := rb.global_transform.affine_inverse()
		var local_o := rb_inv * w_origin
		var local_n := (rb_inv.basis * w_normal).normalized()
		var cap_mat := _attach_cauterized_cap_to_node(rb, local_o, -local_n, cap_radius, blade_color)

		var tracker := _PlaneCoolingTracker.new()
		tracker.name = "SeveredCoolingTracker"
		tracker.materials = sev_mats
		tracker.cap_material = cap_mat
		tracker.rigid_body = rb
		tracker.local_origin = local_o
		tracker.local_normal = local_n
		tracker.max_lifetime = SEVERED_LIFETIME_SEC
		tracker.blade_color = blade_color
		rb.add_child(tracker)

	# Apply dramatic Star Wars slash-aligned separation velocity + tumble spin!
	var push_dir := slash_vel.normalized() if slash_vel.length_squared() > 0.04 else w_normal
	var sep_vel := w_normal * 2.4 + push_dir * clampf(slash_vel.length() * 0.48, 2.6, 7.8) + Vector3.UP * 1.9
	rb.linear_velocity = sep_vel
	var spin_axis := w_normal.cross(push_dir)
	spin_axis = spin_axis.normalized() if spin_axis.length_squared() > 0.01 else Vector3.RIGHT
	rb.angular_velocity = spin_axis * randf_range(5.5, 9.5) + w_normal * randf_range(-2.5, 2.5)

	_active_severed.append(rb)
	return rb


static func _clone_posed_visual(src_visual_root: Node3D, src_skel: Skeleton3D) -> Node3D:
	if src_visual_root == null or not is_instance_valid(src_visual_root):
		return null
	var dup := src_visual_root.duplicate(0) as Node3D
	if dup == null:
		return null
	# Strip active physics/animation/scripts from the frozen severed snapshot so nothing moves or leaks
	_strip_non_visual_nodes(dup)
	var dup_skel := _find_skeleton(dup)
	if dup_skel != null and src_skel != null and is_instance_valid(src_skel):
		var bcount := mini(dup_skel.get_bone_count(), src_skel.get_bone_count())
		for i in bcount:
			dup_skel.set_bone_pose_position(i, src_skel.get_bone_pose_position(i))
			dup_skel.set_bone_pose_rotation(i, src_skel.get_bone_pose_rotation(i))
			dup_skel.set_bone_pose_scale(i, src_skel.get_bone_pose_scale(i))
	return dup


static func _strip_non_visual_nodes(node: Node) -> void:
	for c in node.get_children():
		if c is AnimationPlayer or c is SkeletonModifier3D or c is PhysicalBoneSimulator3D or c is PhysicsBody3D or c is Area3D or c is AudioStreamPlayer3D or c is Camera3D or c is GPUParticles3D:
			node.remove_child(c)
			c.free()
			continue
		if c.get_script() != null:
			c.set_script(null)
		_strip_non_visual_nodes(c)


static func _find_skeleton(node: Node) -> Skeleton3D:
	if node is Skeleton3D:
		return node as Skeleton3D
	for c in node.get_children():
		var s := _find_skeleton(c)
		if s != null:
			return s
	return null


static func _apply_clip_materials_recursive(
	root_node: Node,
	w_origin: Vector3,
	w_normal: Vector3,
	side: float,
	zone_radius: float,
	blade_color: Color
) -> Array[ShaderMaterial]:
	var out: Array[ShaderMaterial] = []
	if root_node == null or not is_instance_valid(root_node):
		return out
	var clip_shader := _get_pbr_clip_shader()
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(root_node, meshes)
	for mi in meshes:
		if mi.mesh == null:
			continue
		var nm := String(mi.name).to_lower()
		if nm.contains("cauterizecap") or nm.contains("scorch"):
			continue
		for s in mi.mesh.get_surface_count():
			var src_mat := mi.get_surface_override_material(s)
			if src_mat == null:
				src_mat = mi.mesh.surface_get_material(s)
			var sm: ShaderMaterial = null
			if src_mat is ShaderMaterial and (src_mat as ShaderMaterial).shader != null and (src_mat as ShaderMaterial).shader.resource_path.ends_with("clone_modular_armor.gdshader"):
				# CRITICAL: duplicate per-instance so living Clones sharing CloneAppearance._mat_cache are NEVER clipped!
				sm = (src_mat as ShaderMaterial).duplicate() as ShaderMaterial
			elif clip_shader != null:
				sm = _convert_to_clip_shader(src_mat, clip_shader)
			if sm != null:
				sm.set_shader_parameter("dismember_active", 1.0)
				sm.set_shader_parameter("dismember_origin", w_origin)
				sm.set_shader_parameter("dismember_normal", w_normal)
				sm.set_shader_parameter("dismember_side", side)
				sm.set_shader_parameter("dismember_radius", zone_radius)
				sm.set_shader_parameter("dismember_heat", 1.0)
				sm.set_shader_parameter("dismember_blade_col", blade_color)
				mi.set_surface_override_material(s, sm)
				out.append(sm)
	return out


static func _convert_to_clip_shader(src_mat: Material, clip_shader: Shader) -> ShaderMaterial:
	var sm := ShaderMaterial.new()
	sm.shader = clip_shader
	if src_mat is StandardMaterial3D:
		var std := src_mat as StandardMaterial3D
		sm.set_shader_parameter("albedo_color", std.albedo_color)
		if std.albedo_texture != null:
			sm.set_shader_parameter("albedo_tex", std.albedo_texture)
		if std.normal_enabled and std.normal_texture != null:
			sm.set_shader_parameter("has_normal_tex", true)
			sm.set_shader_parameter("normal_tex", std.normal_texture)
			sm.set_shader_parameter("normal_scale", std.normal_scale)
		if std.roughness_texture != null:
			sm.set_shader_parameter("roughness_tex", std.roughness_texture)
		sm.set_shader_parameter("roughness_val", std.roughness)
		sm.set_shader_parameter("metallic_val", std.metallic)
	return sm


static func _collect_meshes(node: Node, acc: Array[MeshInstance3D]) -> void:
	if node is MeshInstance3D:
		acc.append(node as MeshInstance3D)
	for c in node.get_children():
		_collect_meshes(c, acc)


static func _attach_cauterized_cap_to_bone(
	skel: Skeleton3D,
	bone_name: String,
	local_origin: Vector3,
	local_normal: Vector3,
	cap_radius: float,
	blade_color: Color
) -> ShaderMaterial:
	var attach := BoneAttachment3D.new()
	attach.name = "DismemberCauterizeAttach"
	attach.bone_name = bone_name
	skel.add_child(attach)
	return _attach_cauterized_cap_to_node(attach, local_origin, local_normal, cap_radius, blade_color)


static func _attach_cauterized_cap_to_node(
	parent: Node3D,
	local_origin: Vector3,
	local_normal: Vector3,
	cap_radius: float,
	blade_color: Color
) -> ShaderMaterial:
	var mi := MeshInstance3D.new()
	mi.name = "CauterizeCap"
	var qm := QuadMesh.new()
	# Slight anatomical oval (wider X, trimmer front-back) so the charred molten core stays 100% flush inside the armor shell!
	qm.size = Vector2(cap_radius * 2.15, cap_radius * 1.72)
	mi.mesh = qm
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF

	var mat := ShaderMaterial.new()
	mat.shader = _get_cap_shader()
	mat.set_shader_parameter("heat", 1.0)
	mat.set_shader_parameter("blade_col", blade_color)
	mi.material_override = mat

	var n := local_normal.normalized() if local_normal.length_squared() > 0.0001 else Vector3.UP
	var up_ref := Vector3.UP if absf(n.dot(Vector3.UP)) < 0.92 else Vector3.RIGHT
	var x_ax := up_ref.cross(n).normalized()
	var y_ax := n.cross(x_ax).normalized()
	mi.transform = Transform3D(Basis(x_ax, y_ax, n), local_origin + n * 0.003)
	parent.add_child(mi)
	return mat


static func _enforce_severed_cap() -> void:
	var alive: Array[Node] = []
	for n in _active_severed:
		if n != null and is_instance_valid(n) and n.is_inside_tree():
			alive.append(n)
	_active_severed = alive
	var limit := MAX_ACTIVE_SEVERED_MOBILE if (OS.get_name() == "Android" or XRManager.is_vr_active()) else MAX_ACTIVE_SEVERED_PC
	while _active_severed.size() >= limit:
		var oldest: Node = _active_severed.pop_front() as Node
		if oldest != null and is_instance_valid(oldest):
			oldest.queue_free()
