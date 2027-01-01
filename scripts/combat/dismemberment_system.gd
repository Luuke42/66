class_name DismembermentSystem
extends RefCounted
## Film-reference Exact-Plane Lightsaber Dismemberment System for Order 66 (v2.0.0).
##
## Features:
## - Slices fallen enemies along the EXACT 3D VR or Non-VR lightsaber slash plane & direction
##   (decapitation, diagonal/horizontal torso bisection, arm severing, leg severing).
## - Preserves 100% of custom Clone Legion PBR markings (501st, 212th, Rex, Shiny, etc.) AND
##   undersuit, Kama cloth, and Jedi hair ShaderMaterials via per-instance plane clipping with
##   blazing white-hot -> molten-orange -> charred slag cauterized rims cooling over 6.5 s.
## - Disables severed PhysicalBone3D branches via RagdollSystem.disable_severed_branch() and
##   collapses downstream stump bones + non-severed sibling bones so zero ghost colliders or
##   floating limbs ever appear.
## - Preloads res://assets/shaders/dismember_cap.gdshader (zero first-kill Vulkan compile hitch)
##   and attaches sculpted 24-segment beveled molten caps with obliquity-matched ellipse scaling
##   and inward back-face sealing skirts flush on BOTH stump and severed piece.
## - Uses lean mesh+frozen-skeleton snapshotting (skipping physics/anim/weapons pre-clone) and
##   fully stops cooling tracker ticks once cooled & settled.

const PBR_CLIP_SHADER_PATH := "res://assets/shaders/dismember_pbr_clip.gdshader"
const CAP_SHADER_PATH := "res://assets/shaders/dismember_cap.gdshader"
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
uniform vec4 core_color : source_color = vec4(1.0, 0.72, 0.28, 1.0);
uniform vec4 crust_color : source_color = vec4(0.032, 0.024, 0.020, 1.0);
uniform float heat : hint_range(0.0, 1.0) = 1.0;
uniform vec3 blade_col : source_color = vec3(0.25, 0.68, 1.0);
void fragment() {
	vec2 p = UV * 2.0 - vec2(1.0);
	float r = length(p);
	if (r > 0.98) {
		discard;
	}
	float n = fract(sin(dot(floor(UV * 34.0), vec2(127.1, 311.7))) * 43758.5453);
	float crack = smoothstep(0.66, 0.93, n) * (1.0 - smoothstep(0.0, 0.85, r));
	float rim = smoothstep(0.62, 0.94, r);
	vec3 char_core = mix(crust_color.rgb, crust_color.rgb * 2.1 + vec3(0.03, 0.01, 0.006), n * 0.45);
	ALBEDO = FRONT_FACING ? char_core : char_core * 0.55;
	ROUGHNESS = mix(0.94, 0.44, rim * heat);
	METALLIC = 0.06;
	vec3 hot_col = mix(vec3(0.96, 0.22, 0.03), core_color.rgb, smoothstep(0.74, 0.95, r));
	hot_col = mix(hot_col, blade_col * 1.15, smoothstep(0.86, 0.96, r) * 0.18);
	EMISSION = hot_col * (rim * 0.92 + crack * 0.28) * heat * 3.8;
}
"""

static var _pbr_clip_shader: Shader = null
static var _cap_shader: Shader = null
static var _cap_disc_mesh: ArrayMesh = null
static var _active_severed: Array = []


## Lightweight SkeletonModifier3D placed on the stump skeleton to keep strictly downstream
## severed bones collapsed to zero scale every frame (eliminates floating hands/feet/heads
## and prevents bent limbs from ever swinging back across the clip plane).
class _SeveredBoneCollapseModifier extends SkeletonModifier3D:
	var collapsed_indices: PackedInt32Array = PackedInt32Array()

	func _process_modification_with_delta(_delta: float) -> void:
		if collapsed_indices.is_empty():
			return
		var skel := get_skeleton()
		if skel == null:
			return
		var bcount := skel.get_bone_count()
		var tiny := Vector3(0.0001, 0.0001, 0.0001)
		for bi in collapsed_indices:
			if bi >= 0 and bi < bcount:
				skel.set_bone_pose_scale(bi, tiny)


## Lightweight runtime driver that tracks a live cut bone (on the ragdoll stump) OR a tumbling
## severed RigidBody3D, updating shader plane uniforms and cooling molten cauterization over 6.5 s,
## then shuts down cleanly once cooled & settled.
class _PlaneCoolingTracker extends Node:
	var materials: Array[ShaderMaterial] = []
	var cap_material: ShaderMaterial = null
	var skeleton: Skeleton3D = null
	var bone_idx: int = -1
	var rigid_body: RigidBody3D = null
	var local_origin: Vector3 = Vector3.ZERO
	var local_normal: Vector3 = Vector3.UP
	var cool_elapsed: float = 0.0
	var max_lifetime: float = -1.0
	var spark_timer: float = 0.0
	var blade_color: Color = Color(0.25, 0.68, 1.0)
	var _settled_elapsed: float = 0.0
	var _last_w_origin: Vector3 = Vector3(1e9, 1e9, 1e9)
	var _last_w_normal: Vector3 = Vector3.UP
	var _cooled_pushed: bool = false

	func _process(delta: float) -> void:
		cool_elapsed += delta
		if max_lifetime > 0.0 and cool_elapsed >= max_lifetime:
			if rigid_body != null and is_instance_valid(rigid_body):
				rigid_body.queue_free()
			else:
				queue_free()
			return
		var heat := pow(clampf(1.0 - cool_elapsed / COOL_DURATION_SEC, 0.0, 1.0), 1.45)
		var cooled := cool_elapsed >= COOL_DURATION_SEC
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
			var xf_changed := w_origin.distance_squared_to(_last_w_origin) > 0.000004 or w_normal.dot(_last_w_normal) < 0.9998
			if xf_changed or not cooled or not _cooled_pushed:
				for m in materials:
					if m != null:
						m.set_shader_parameter("dismember_origin", w_origin)
						m.set_shader_parameter("dismember_normal", w_normal)
						m.set_shader_parameter("dismember_heat", heat)
				if cap_material != null:
					cap_material.set_shader_parameter("heat", heat)
				_last_w_origin = w_origin
				_last_w_normal = w_normal
				if cooled:
					_cooled_pushed = true
			if heat > 0.35 and rigid_body != null and is_instance_valid(rigid_body):
				spark_timer += delta
				if spark_timer >= 0.24:
					spark_timer = 0.0
					VfxManager.spawn_spark_burst(w_origin, Color(1.0, 0.55, 0.14).lerp(blade_color, 0.25), 4, w_normal, 52.0)
			# Once molten rim has finished cooling AND body/stump has settled, disable _process completely!
			if cooled and _cooled_pushed:
				var body_still := not xf_changed
				if rigid_body != null and is_instance_valid(rigid_body):
					body_still = rigid_body.sleeping or (rigid_body.linear_velocity.length_squared() < 0.006 and rigid_body.angular_velocity.length_squared() < 0.006)
				if body_still:
					_settled_elapsed += delta
					if _settled_elapsed >= 0.5:
						set_process(false)
				else:
					_settled_elapsed = 0.0
		elif cooled:
			set_process(false)


## Preloads dismemberment & molten cauterize cap shaders and builds the shared cap mesh once
## so the first lethal dismemberment incurs zero runtime Vulkan pipeline compilation hitch.
static func preload_shaders() -> void:
	_get_pbr_clip_shader()
	_get_cap_shader()
	_get_cap_disc_mesh()


static func _get_pbr_clip_shader() -> Shader:
	if _pbr_clip_shader == null and ResourceLoader.exists(PBR_CLIP_SHADER_PATH):
		_pbr_clip_shader = load(PBR_CLIP_SHADER_PATH) as Shader
	return _pbr_clip_shader


static func _get_cap_shader() -> Shader:
	if _cap_shader != null:
		return _cap_shader
	if ResourceLoader.exists(CAP_SHADER_PATH):
		_cap_shader = load(CAP_SHADER_PATH) as Shader
	if _cap_shader == null:
		_cap_shader = Shader.new()
		_cap_shader.code = CAP_SHADER_CODE
	return _cap_shader


## Cached 24-segment sculpted molten cross-section cap disc with subtle convex cauterized dome
## and a short recessed inward sealing skirt so hollow back-face armor never gaps at oblique angles.
static func _get_cap_disc_mesh() -> ArrayMesh:
	if _cap_disc_mesh != null:
		return _cap_disc_mesh
	const SEGS := 24
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)

	# Center apex (index 0)
	st.set_uv(Vector2(0.5, 0.5))
	st.set_normal(Vector3(0.0, 0.0, 1.0))
	st.add_vertex(Vector3(0.0, 0.0, 0.005))

	# Ring 1: mid-face molten crust (indices 1..SEGS)
	# Ring 2: outer glowing bevel rim (indices 1+SEGS..2*SEGS)
	# Ring 3: recessed inward sealing skirt (indices 1+2*SEGS..3*SEGS)
	var ring_specs: Array[Array] = [
		[0.72, 0.003, 0.36, Vector3(0.0, 0.0, 1.0)],
		[0.96, 0.000, 0.475, Vector3(0.0, 0.0, 1.0)],
		[0.91, -0.024, 0.30, Vector3(0.0, 0.0, -1.0)],
	]
	for rspec in ring_specs:
		var rad: float = float(rspec[0])
		var z_off: float = float(rspec[1])
		var uv_rad: float = float(rspec[2])
		var n_base: Vector3 = rspec[3] as Vector3
		for s in SEGS:
			var ang: float = TAU * float(s) / float(SEGS)
			var cx: float = cos(ang)
			var cy: float = sin(ang)
			var nrm: Vector3 = (Vector3(cx * 0.25, cy * 0.25, n_base.z)).normalized()
			st.set_uv(Vector2(0.5 + cx * uv_rad, 0.5 + cy * uv_rad))
			st.set_normal(nrm)
			st.add_vertex(Vector3(cx * rad, cy * rad, z_off))

	# Center triangle fan
	for s in SEGS:
		var sn := (s + 1) % SEGS
		st.add_index(0)
		st.add_index(1 + s)
		st.add_index(1 + sn)

	# Concentric strips: Ring1 -> Ring2 -> Ring3 (sealing skirt)
	for r_idx in 2:
		var b0 := 1 + r_idx * SEGS
		var b1 := 1 + (r_idx + 1) * SEGS
		for s in SEGS:
			var sn := (s + 1) % SEGS
			st.add_index(b0 + s)
			st.add_index(b1 + s)
			st.add_index(b0 + sn)
			st.add_index(b0 + sn)
			st.add_index(b1 + s)
			st.add_index(b1 + sn)

	_cap_disc_mesh = st.commit()
	return _cap_disc_mesh


## Pure testable helper: computes exact 3D cut plane normal from live blade axis x slash velocity.
## Works identically for both VR physical swings and Non-VR saber combo arcs.
static func compute_slash_plane(blade_base: Vector3, blade_tip: Vector3, slash_vel: Vector3, swing_kind: String = "light") -> Vector3:
	var blade_dir := blade_tip - blade_base
	blade_dir = blade_dir.normalized() if blade_dir.length_squared() > 0.0001 else Vector3.UP
	var sv := slash_vel
	if sv.length_squared() < 0.01:
		# Deterministic angle fallback matching Non-VR combo arcs when velocity is near-zero
		match swing_kind:
			"heavy", "delay_cleave", "dash_strike":
				sv = Vector3(0.42, -0.82, 0.38).normalized()
			"combo_finisher":
				sv = Vector3(-0.78, -0.52, 0.34).normalized()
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
## Returns {"zone", "bone", "origin", "normal", "radius", "cap_radius", "bone_axis"}.
static func classify_cut_zone(target: Node3D, hit_pos: Vector3, cut_normal: Vector3) -> Dictionary:
	var n := cut_normal.normalized() if cut_normal.length_squared() > 0.0001 else Vector3.UP
	var target_valid := target != null and is_instance_valid(target)
	var base_y := target.global_position.y if (target_valid and target.is_inside_tree()) else 0.0
	var rel_y := hit_pos.y - base_y
	var skel_raw: Variant = target.get("skeleton") if (target_valid and "skeleton" in target) else null
	var skel: Skeleton3D = skel_raw as Skeleton3D if (is_instance_valid(skel_raw) and skel_raw is Skeleton3D) else null

	# Default fallback (horizontal/diagonal torso bisect)
	var zone := "torso"
	var bone_name := "Spine1"
	var anchor_pos := hit_pos
	var zone_radius := 2.4
	var cap_radius := 0.112
	var bone_axis := Vector3.UP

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
			r_arm_axis = (rf - ra).normalized() if rf.distance_squared_to(ra) > 0.001 else Vector3.RIGHT
			r_arm_anchor = ra.lerp(rf, 0.65)
		var d_l_arm := 99.0
		var l_arm_axis := Vector3.LEFT
		var l_arm_anchor := spine2_p
		if l_arm_idx >= 0 and l_fore_idx >= 0:
			var la := (sxf * skel.get_bone_global_pose(l_arm_idx)).origin
			var lf := (sxf * skel.get_bone_global_pose(l_fore_idx)).origin
			var lh := (sxf * skel.get_bone_global_pose(l_hand_idx)).origin if l_hand_idx >= 0 else lf + (lf - la) * 0.85
			d_l_arm = minf(hit_pos.distance_to(la.lerp(lf, 0.55)), hit_pos.distance_to(lf.lerp(lh, 0.45)))
			l_arm_axis = (lf - la).normalized() if lf.distance_squared_to(la) > 0.001 else Vector3.LEFT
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
			bone_axis = head_up
			if n.dot(head_up) < 0.0:
				n = -n
			if n.dot(head_up) < 0.48:
				n = n.lerp(head_up, 0.42).normalized()
			zone_radius = 0.34
			cap_radius = 0.072
		elif d_r_arm <= 0.25 and d_r_arm <= d_l_arm and hit_pos.distance_to(spine2_p) > 0.16:
			zone = "right_arm"
			bone_name = "RightArm"
			anchor_pos = r_arm_anchor
			bone_axis = r_arm_axis
			if n.dot(r_arm_axis) < 0.0:
				n = -n
			if n.dot(r_arm_axis) < 0.45:
				n = n.lerp(r_arm_axis, 0.45).normalized()
			zone_radius = 0.34
			cap_radius = 0.056
		elif d_l_arm <= 0.25 and hit_pos.distance_to(spine2_p) > 0.16:
			zone = "left_arm"
			bone_name = "LeftArm"
			anchor_pos = l_arm_anchor
			bone_axis = l_arm_axis
			if n.dot(l_arm_axis) < 0.0:
				n = -n
			if n.dot(l_arm_axis) < 0.45:
				n = n.lerp(l_arm_axis, 0.45).normalized()
			zone_radius = 0.34
			cap_radius = 0.056
		elif rel_y <= 0.78 and minf(d_r_leg, d_l_leg) <= 0.34:
			if d_r_leg <= d_l_leg:
				zone = "right_leg"
				bone_name = "RightUpLeg"
				anchor_pos = r_leg_anchor
				bone_axis = r_leg_axis
				if n.dot(r_leg_axis) < 0.0:
					n = -n
				if n.dot(r_leg_axis) < 0.45:
					n = n.lerp(r_leg_axis, 0.45).normalized()
			else:
				zone = "left_leg"
				bone_name = "LeftUpLeg"
				anchor_pos = l_leg_anchor
				bone_axis = l_leg_axis
				if n.dot(l_leg_axis) < 0.0:
					n = -n
				if n.dot(l_leg_axis) < 0.45:
					n = n.lerp(l_leg_axis, 0.45).normalized()
			zone_radius = 0.36
			cap_radius = 0.075
		else:
			zone = "torso"
			bone_name = "Spine1" if spine1_idx >= 0 else ("Spine2" if spine2_idx >= 0 else "Hips")
			anchor_pos = spine1_p.lerp(spine2_p, clampf((hit_pos.y - spine1_p.y) / maxf(spine2_p.y - spine1_p.y, 0.08), 0.0, 1.0))
			# Preserve the EXACT diagonal / horizontal slash angle from VR or Non-VR swing!
			var torso_up := (spine2_p - spine1_p).normalized() if spine2_p.distance_squared_to(spine1_p) > 0.001 else Vector3.UP
			bone_axis = torso_up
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
			zone_radius = 0.34
			cap_radius = 0.072
		elif rel_y <= 0.78:
			zone = "right_leg"
			bone_name = "RightUpLeg"
			zone_radius = 0.36
			cap_radius = 0.075
			bone_axis = Vector3.DOWN

	return {
		"zone": zone,
		"bone": bone_name,
		"origin": anchor_pos,
		"normal": n.normalized(),
		"radius": zone_radius,
		"cap_radius": cap_radius,
		"bone_axis": bone_axis.normalized(),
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
	var skel_raw: Variant = target.get("skeleton") if "skeleton" in target else null
	var skel: Skeleton3D = skel_raw as Skeleton3D if (is_instance_valid(skel_raw) and skel_raw is Skeleton3D) else null
	if skel == null or not skel.is_inside_tree():
		return false

	# Non-VR 1-frame velocity safeguard: recover true cached m/s swing velocity from attacking Lightsaber
	# whenever instant frame displacement arrived near zero.
	var eff_slash_vel: Vector3 = slash_vel
	var eff_cut_normal: Vector3 = cut_normal
	if eff_slash_vel.length_squared() < 0.25 and "last_attacker" in target:
		var attacker_v: Variant = target.get("last_attacker")
		if attacker_v != null and is_instance_valid(attacker_v) and attacker_v is Object:
			var saber_v: Variant = (attacker_v as Object).get("lightsaber") if "lightsaber" in (attacker_v as Object) else null
			if saber_v != null and is_instance_valid(saber_v) and (saber_v as Object).has_method("get_cached_slash_velocity"):
				var cached_v: Variant = (saber_v as Object).call("get_cached_slash_velocity")
				if cached_v is Vector3 and (cached_v as Vector3).length_squared() >= 0.25:
					eff_slash_vel = cached_v as Vector3
					if eff_cut_normal.length_squared() < 0.01 and (saber_v as Object).has_method("get_blade_base") and (saber_v as Object).has_method("get_blade_tip"):
						var b_base: Vector3 = (saber_v as Object).call("get_blade_base") as Vector3
						var b_tip: Vector3 = (saber_v as Object).call("get_blade_tip") as Vector3
						eff_cut_normal = compute_slash_plane(b_base, b_tip, eff_slash_vel, "heavy")

	var info := classify_cut_zone(target, hit_pos, eff_cut_normal)
	var bone_name := str(info["bone"])
	var b_idx := skel.find_bone(bone_name)
	if b_idx < 0:
		b_idx = skel.find_bone("Spine1")
	if b_idx < 0:
		b_idx = skel.find_bone("Spine2")
	if b_idx < 0:
		b_idx = skel.find_bone("Hips")
	if b_idx < 0:
		return false

	var w_origin: Vector3 = info["origin"]
	var w_normal: Vector3 = (info["normal"] as Vector3).normalized()
	var w_axis: Vector3 = (info.get("bone_axis", Vector3.UP) as Vector3).normalized()
	var zone_radius: float = float(info["radius"])
	var cap_radius: float = float(info["cap_radius"])
	var bone_world := skel.global_transform * skel.get_bone_global_pose(b_idx)
	var bone_inv := bone_world.affine_inverse()
	var local_origin := bone_inv * w_origin
	var local_normal := (bone_inv.basis * w_normal).normalized()
	var local_axis := (bone_inv.basis * w_axis).normalized()

	var ok := apply_dismemberment_local(target, bone_name, local_origin, local_normal, eff_slash_vel, blade_color, zone_radius, cap_radius, str(info["zone"]), local_axis)
	if ok and not from_network and target.has_method("broadcast_dismemberment"):
		target.call("broadcast_dismemberment", bone_name, local_origin, local_normal, eff_slash_vel, blade_color, zone_radius, cap_radius, str(info["zone"]))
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
	zone_name: String = "torso",
	local_bone_axis: Vector3 = Vector3.UP
) -> bool:
	if not GameConfig.dismemberment_enabled:
		return false
	if target == null or not is_instance_valid(target) or not target.is_inside_tree():
		return false
	if target.has_meta("o66_dismembered"):
		return false
	var skel_raw: Variant = target.get("skeleton") if "skeleton" in target else null
	var skel: Skeleton3D = skel_raw as Skeleton3D if (is_instance_valid(skel_raw) and skel_raw is Skeleton3D) else null
	if skel == null or not skel.is_inside_tree():
		return false
	var vis_raw: Variant = target.get("visual_root") if "visual_root" in target else null
	var vis_root: Node3D = vis_raw as Node3D if (is_instance_valid(vis_raw) and vis_raw is Node3D) else null
	var b_idx := skel.find_bone(bone_name)
	if b_idx < 0:
		b_idx = skel.find_bone("Spine1")
	if b_idx < 0:
		b_idx = skel.find_bone("Spine2")
	if b_idx < 0:
		b_idx = skel.find_bone("Hips")
	if b_idx < 0:
		return false

	target.set_meta("o66_dismembered", true)
	target.set_meta("o66_dismember_zone", zone_name)

	var resolved_bone_name := skel.get_bone_name(b_idx)
	var bone_world := skel.global_transform * skel.get_bone_global_pose(b_idx)
	var w_origin := bone_world * local_origin
	var w_normal := (bone_world.basis * local_normal).normalized()
	var w_axis := (bone_world.basis * local_bone_axis).normalized() if local_bone_axis.length_squared() > 0.0001 else w_normal

	# Collect cut-bone hierarchy sets ONCE:
	# - branch_set: cut_bone + all descendants (kept intact on the severed piece)
	# - strict_desc_indices: strictly downstream bones of cut_bone (collapsed on the stump so zero floating hands/heads)
	# - ancestor_set: strict ancestors of cut_bone (preserved on severed skeleton so branch transforms stay exact)
	var branch_set := _collect_bone_subtree(skel, b_idx, true)
	var strict_desc_set := _collect_bone_subtree(skel, b_idx, false)
	var ancestor_set := _collect_bone_ancestors(skel, b_idx)

	# 1. Spawn the tumbling severed half FIRST (lean mesh+frozen-skeleton snapshot, pre-clip clean pose!)
	var severed_body := _spawn_severed_piece(
		target, vis_root, skel, b_idx, branch_set, ancestor_set,
		w_origin, w_normal, w_axis, slash_vel, blade_color, zone_radius, cap_radius, zone_name
	)

	# 2. Disable severed PhysicalBone3D branch on RagdollSystem so ghost limbs NEVER prop up stumps!
	if "ragdoll_system" in target:
		var ragdoll_v: Variant = target.get("ragdoll_system")
		if ragdoll_v != null and is_instance_valid(ragdoll_v) and (ragdoll_v as Object).has_method("disable_severed_branch"):
			(ragdoll_v as Object).call("disable_severed_branch", resolved_bone_name)

	# 3. Collapse strictly downstream severed bones on the stump skeleton & hide detached BoneAttachment3D gear!
	_collapse_stump_downstream_bones(skel, strict_desc_set, zone_name, resolved_bone_name)

	# 4. Apply exact-plane clip + glowing molten cauterization rim to the main body stump (side = -1.0)
	var stump_zone_r := zone_radius if zone_name == "torso" else maxf(zone_radius, 0.34)
	var stump_mats := _apply_clip_materials_recursive(vis_root, w_origin, w_normal, -1.0, stump_zone_r, blade_color)

	# 5. Attach sculpted dark-charred molten interior cap onto the live cut bone on the ragdoll stump
	var stump_cap_mat := _attach_cauterized_cap_to_bone(skel, resolved_bone_name, local_origin, local_normal, cap_radius, blade_color, local_bone_axis)

	# 6. Track the live ragdoll cut bone every frame so the clip plane follows the falling body seamlessly!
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

	# 7. If the Trooper's right blaster arm or upper torso was severed, release/hide held blaster cleanly
	if (zone_name == "right_arm" or zone_name == "torso") and target.is_in_group("trooper"):
		var wp: Variant = target.get("_weapon_pivot") if "_weapon_pivot" in target else null
		if is_instance_valid(wp) and wp is Node3D:
			(wp as Node3D).visible = false

	# 8. Dramatic cauterization plasma flash + sparks + sizzle right along the exact cut seam
	VfxManager.spawn_impact_flash(w_origin, Color(1.0, 0.48, 0.12).lerp(blade_color, 0.25), 5.4, 5.2, 0.22)
	VfxManager.spawn_spark_burst(w_origin, Color(1.0, 0.65, 0.22).lerp(blade_color, 0.30), 26, w_normal, 58.0)
	AudioManager.play_3d("saber_burn_sizzle", w_origin, -1.5, 0.06)

	if severed_body != null:
		target.set_meta("o66_severed_piece", severed_body)
	return true


static func _collect_bone_subtree(skel: Skeleton3D, root_idx: int, include_root: bool) -> Dictionary:
	var out: Dictionary = {}
	if skel == null or root_idx < 0:
		return out
	var bcount := skel.get_bone_count()
	for bi in bcount:
		if bi == root_idx:
			if include_root:
				out[bi] = true
			continue
		var cur := skel.get_bone_parent(bi)
		var guard := 0
		while cur >= 0 and guard < 64:
			if cur == root_idx:
				out[bi] = true
				break
			cur = skel.get_bone_parent(cur)
			guard += 1
	return out


static func _collect_bone_ancestors(skel: Skeleton3D, bone_idx: int) -> Dictionary:
	var out: Dictionary = {}
	if skel == null or bone_idx < 0:
		return out
	var cur := skel.get_bone_parent(bone_idx)
	var guard := 0
	while cur >= 0 and guard < 64:
		out[cur] = true
		cur = skel.get_bone_parent(cur)
		guard += 1
	return out


static func _collapse_stump_downstream_bones(skel: Skeleton3D, strict_desc_set: Dictionary, zone_name: String, cut_bone_name: String) -> void:
	if skel == null or not is_instance_valid(skel):
		return
	var hide_bone_names: Dictionary = {}
	var desc_arr := PackedInt32Array()
	var tiny := Vector3(0.0001, 0.0001, 0.0001)
	for bi_v in strict_desc_set.keys():
		var bi := int(bi_v)
		desc_arr.append(bi)
		hide_bone_names[skel.get_bone_name(bi)] = true
		skel.set_bone_pose_scale(bi, tiny)
	# Also hide attachments pinned directly onto a severed Head or Spine2 when bisected
	if zone_name == "head" or (zone_name == "torso" and cut_bone_name == "Spine2"):
		hide_bone_names[cut_bone_name] = true

	if not desc_arr.is_empty():
		var mod := _SeveredBoneCollapseModifier.new()
		mod.name = "DismemberBoneCollapse"
		mod.collapsed_indices = desc_arr
		mod.active = true
		mod.influence = 1.0
		skel.add_child(mod)
		# Keep collapse modifier positioned after PhysicalBoneSimulator3D so ragdoll updates never un-collapse severed bones
		var sim_node := skel.get_node_or_null("RagdollSimulator")
		if sim_node != null:
			skel.move_child(mod, mini(sim_node.get_index() + 1, skel.get_child_count() - 1))

	# Hide modular BoneAttachment3D props attached to severed bones (visor, backpack, pauldron, hand saber/blaster)
	for raw_ch: Variant in skel.get_children():
		if is_instance_valid(raw_ch) and raw_ch is BoneAttachment3D:
			var ba := raw_ch as BoneAttachment3D
			var bname := String(ba.bone_name)
			if hide_bone_names.has(bname) and not String(ba.name).begins_with("Dismember"):
				ba.visible = false


static func _spawn_severed_piece(
	target: Node3D,
	vis_root: Node3D,
	src_skel: Skeleton3D,
	cut_bone_idx: int,
	branch_set: Dictionary,
	ancestor_set: Dictionary,
	w_origin: Vector3,
	w_normal: Vector3,
	w_axis: Vector3,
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

	# Build a lean mesh+frozen-skeleton visual snapshot directly (skips RagdollSimulator, AnimationTree,
	# WeaponPivot, Lightsaber, ArmorSaberScorch BEFORE duplicating — eliminates first-kill hitch!).
	var vis_dup := _build_lean_posed_visual(vis_root, src_skel, cut_bone_idx, branch_set, ancestor_set)
	if vis_dup != null:
		rb.add_child(vis_dup)
		vis_dup.global_transform = vis_root.global_transform
		# Use generous zone_radius on severed piece because non-branch sibling bones are already collapsed
		# -> bent forearms, hands, shins & helmets stay 100% intact with zero radial cutoff!
		var sev_zone_r := 2.4 if zone_name == "torso" else maxf(zone_radius, 1.25)
		var sev_mats := _apply_clip_materials_recursive(vis_dup, w_origin, w_normal, 1.0, sev_zone_r, blade_color)

		var rb_inv := rb.global_transform.affine_inverse()
		var local_o := rb_inv * w_origin
		var local_n := (rb_inv.basis * w_normal).normalized()
		var local_ax := (rb_inv.basis * w_axis).normalized()
		var cap_mat := _attach_cauterized_cap_to_node(rb, local_o, -local_n, cap_radius, blade_color, local_ax)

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

	# Independent cleanup timer so severed piece always despawns at SEVERED_LIFETIME_SEC even after
	# _PlaneCoolingTracker disables _process() upon cooling & settling.
	var tree := rb.get_tree()
	if tree != null:
		var rb_id := rb.get_instance_id()
		tree.create_timer(SEVERED_LIFETIME_SEC, false).timeout.connect(func():
			var obj := instance_from_id(rb_id)
			if obj != null and is_instance_valid(obj) and obj is Node:
				(obj as Node).queue_free()
		)

	# Apply dramatic Star Wars slash-aligned separation velocity + tumble spin!
	var push_dir := slash_vel.normalized() if slash_vel.length_squared() > 0.04 else w_normal
	var sep_vel := w_normal * 2.4 + push_dir * clampf(slash_vel.length() * 0.48, 2.6, 7.8) + Vector3.UP * 1.9
	rb.linear_velocity = sep_vel
	var spin_axis := w_normal.cross(push_dir)
	spin_axis = spin_axis.normalized() if spin_axis.length_squared() > 0.01 else Vector3.RIGHT
	rb.angular_velocity = spin_axis * randf_range(5.5, 9.5) + w_normal * randf_range(-2.5, 2.5)

	_active_severed.append(rb)
	return rb


## Lean visual snapshot builder: walks `src_visual_root` and copies ONLY renderable MeshInstance3D,
## Node3D hierarchy, relevant BoneAttachment3D modular gear, and a frozen posed Skeleton3D — skipping
## physics bodies, ragdoll simulators, animation trees, weapons, lights, audio, and particles up front.
static func _build_lean_posed_visual(
	src_visual_root: Node3D,
	src_skel: Skeleton3D,
	_cut_bone_idx: int,
	branch_set: Dictionary,
	ancestor_set: Dictionary
) -> Node3D:
	if src_visual_root == null or not is_instance_valid(src_visual_root):
		return null
	var branch_names: Dictionary = {}
	if src_skel != null and is_instance_valid(src_skel):
		for bi_v in branch_set.keys():
			branch_names[src_skel.get_bone_name(int(bi_v))] = true
	var root_copy := Node3D.new()
	root_copy.name = "SeveredVisualRoot"
	root_copy.transform = src_visual_root.transform
	var skel_map: Dictionary = {}
	_copy_visual_children_lean(src_visual_root, root_copy, src_skel, branch_set, ancestor_set, branch_names, skel_map)
	return root_copy


static func _should_skip_visual_node(c: Node) -> bool:
	if c == null or not is_instance_valid(c):
		return true
	if c is AnimationPlayer or c is AnimationTree or c is SkeletonModifier3D or c is PhysicalBoneSimulator3D \
		or c is PhysicsBody3D or c is Area3D or c is AudioStreamPlayer3D or c is Camera3D \
		or c is GPUParticles3D or c is CPUParticles3D or c is Light3D or c is Lightsaber:
		return true
	if c is Node3D and not (c as Node3D).visible:
		return true
	if c.is_in_group("fpv_visible") or c.is_in_group("lightsabers"):
		return true
	var nm := String(c.name).to_lower()
	if nm.contains("scorch") or nm.contains("weaponpivot") or nm.contains("ragdoll") or nm.contains("cauterizecap") or nm.contains("lightsaber"):
		return true
	return false


static func _copy_visual_children_lean(
	src_parent: Node,
	dst_parent: Node,
	src_skel: Skeleton3D,
	branch_set: Dictionary,
	ancestor_set: Dictionary,
	branch_names: Dictionary,
	skel_map: Dictionary
) -> void:
	for raw_c: Variant in src_parent.get_children():
		if not is_instance_valid(raw_c) or not (raw_c is Node):
			continue
		var c := raw_c as Node
		if _should_skip_visual_node(c):
			continue
		if c is Skeleton3D:
			var s_src := c as Skeleton3D
			var s_dst := Skeleton3D.new()
			s_dst.name = s_src.name
			s_dst.transform = s_src.transform
			var bcount := s_src.get_bone_count()
			for bi in bcount:
				s_dst.add_bone(s_src.get_bone_name(bi))
			for bi in bcount:
				var p_idx := s_src.get_bone_parent(bi)
				if p_idx >= 0:
					s_dst.set_bone_parent(bi, p_idx)
				s_dst.set_bone_rest(bi, s_src.get_bone_rest(bi))
				# Compute post-modifier local pose from live global poses so ragdoll/IK victims snapshot accurately!
				var bone_g: Transform3D = s_src.get_bone_global_pose(bi)
				var local_xf: Transform3D = bone_g
				if p_idx >= 0:
					var parent_g: Transform3D = s_src.get_bone_global_pose(p_idx)
					if absf(parent_g.basis.determinant()) > 0.000001:
						local_xf = parent_g.affine_inverse() * bone_g
					else:
						local_xf = Transform3D(Basis(s_src.get_bone_pose_rotation(bi)).scaled(s_src.get_bone_pose_scale(bi)), s_src.get_bone_pose_position(bi))
				s_dst.set_bone_pose_position(bi, local_xf.origin)
				var local_det: float = local_xf.basis.determinant()
				var local_rot: Quaternion = local_xf.basis.orthonormalized().get_rotation_quaternion() if local_det > 0.000001 else s_src.get_bone_pose_rotation(bi)
				s_dst.set_bone_pose_rotation(bi, local_rot)
				# Preserve live scale on severed branch & its strict ancestor chain; collapse all sibling branches!
				var keep_bone := (s_src != src_skel) or branch_set.has(bi) or ancestor_set.has(bi)
				if keep_bone:
					var local_sc: Vector3 = local_xf.basis.get_scale() if absf(local_det) > 0.000001 else s_src.get_bone_pose_scale(bi)
					s_dst.set_bone_pose_scale(bi, local_sc)
				else:
					s_dst.set_bone_pose_scale(bi, Vector3(0.0001, 0.0001, 0.0001))
			dst_parent.add_child(s_dst)
			skel_map[s_src.get_instance_id()] = s_dst
			_copy_visual_children_lean(s_src, s_dst, src_skel, branch_set, ancestor_set, branch_names, skel_map)
		elif c is BoneAttachment3D:
			var ba_src := c as BoneAttachment3D
			var bname := String(ba_src.bone_name)
			# Only copy modular gear / head / hand attachments belonging to the severed branch!
			if not branch_names.is_empty() and not branch_names.has(bname):
				continue
			var ba_dst := BoneAttachment3D.new()
			ba_dst.name = ba_src.name
			ba_dst.bone_name = ba_src.bone_name
			ba_dst.transform = ba_src.transform
			dst_parent.add_child(ba_dst)
			_copy_visual_children_lean(ba_src, ba_dst, src_skel, branch_set, ancestor_set, branch_names, skel_map)
		elif c is MeshInstance3D:
			var mi_src := c as MeshInstance3D
			if mi_src.mesh == null:
				continue
			var mi_dst := MeshInstance3D.new()
			mi_dst.name = mi_src.name
			mi_dst.transform = mi_src.transform
			mi_dst.mesh = mi_src.mesh
			mi_dst.skin = mi_src.skin
			mi_dst.cast_shadow = mi_src.cast_shadow
			mi_dst.material_override = mi_src.material_override
			for s in mi_src.mesh.get_surface_count():
				var ov := mi_src.get_surface_override_material(s)
				if ov != null:
					mi_dst.set_surface_override_material(s, ov)
			dst_parent.add_child(mi_dst)
			if dst_parent is Skeleton3D:
				mi_dst.skeleton = NodePath("..")
			elif not mi_src.skeleton.is_empty():
				mi_dst.skeleton = mi_src.skeleton
			_copy_visual_children_lean(mi_src, mi_dst, src_skel, branch_set, ancestor_set, branch_names, skel_map)
		elif c is Node3D:
			var n_src := c as Node3D
			var n_dst := Node3D.new()
			n_dst.name = n_src.name
			n_dst.transform = n_src.transform
			dst_parent.add_child(n_dst)
			_copy_visual_children_lean(n_src, n_dst, src_skel, branch_set, ancestor_set, branch_names, skel_map)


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


static func _get_first_shader_param(src_sm: ShaderMaterial, names: Array[String]) -> Variant:
	for pname in names:
		var val: Variant = src_sm.get_shader_parameter(pname)
		if val != null:
			return val
	return null


## Converts BaseMaterial3D OR custom ShaderMaterial (clone_fpv_clip_undersuit, clone_kama_cloth,
## jedi_hood_hair, etc.) into a per-instance dismember_pbr_clip ShaderMaterial while preserving
## exact albedo tint, textures, normals, roughness & metallic values (zero chalk-white undersuits!).
static func _convert_to_clip_shader(src_mat: Material, clip_shader: Shader) -> ShaderMaterial:
	var sm := ShaderMaterial.new()
	sm.shader = clip_shader
	if src_mat is BaseMaterial3D:
		var std := src_mat as BaseMaterial3D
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

	if src_mat is ShaderMaterial:
		var src_sm := src_mat as ShaderMaterial
		var sh_path := src_sm.shader.resource_path if src_sm.shader != null else ""

		# Shader-accurate fallback defaults (Godot returns null for non-overridden shader defaults!)
		var def_col := Color(0.18, 0.18, 0.20, 1.0)
		var def_rough := 0.68
		var def_metal := 0.04
		var allow_albedo_tex := true
		var allow_normal_tex := true
		if sh_path.ends_with("clone_fpv_clip_undersuit.gdshader"):
			def_col = Color(0.08, 0.08, 0.09, 1.0)
			def_rough = 0.72
			def_metal = 0.04
			var hn: Variant = src_sm.get_shader_parameter("has_normal_tex")
			allow_normal_tex = bool(hn) if hn != null else false
		elif sh_path.ends_with("clone_kama_cloth.gdshader"):
			def_col = Color(0.14, 0.145, 0.16, 1.0)
			def_rough = 0.68
			def_metal = 0.04
			var uat: Variant = src_sm.get_shader_parameter("use_albedo_tex")
			allow_albedo_tex = (float(uat) > 0.5) if uat != null else false
			var unt: Variant = src_sm.get_shader_parameter("use_normal_tex")
			allow_normal_tex = (float(unt) > 0.5) if unt != null else false
		elif sh_path.ends_with("jedi_hood_hair.gdshader"):
			def_col = Color(0.22, 0.14, 0.08, 1.0)
			def_rough = 0.56
			def_metal = 0.0
			var hat: Variant = src_sm.get_shader_parameter("has_albedo_tex")
			allow_albedo_tex = bool(hat) if hat != null else false
			allow_normal_tex = false

		var col_v: Variant = _get_first_shader_param(src_sm, ["albedo_color", "albedo_col", "hair_color", "base_color", "tint_color", "primary_color"])
		if col_v is Color:
			sm.set_shader_parameter("albedo_color", col_v as Color)
		elif col_v is Vector3:
			var cv3 := col_v as Vector3
			sm.set_shader_parameter("albedo_color", Color(cv3.x, cv3.y, cv3.z, 1.0))
		else:
			sm.set_shader_parameter("albedo_color", def_col)

		if allow_albedo_tex:
			var atex_v: Variant = _get_first_shader_param(src_sm, ["albedo_tex", "albedo_texture", "base_albedo_tex"])
			if atex_v is Texture2D:
				sm.set_shader_parameter("albedo_tex", atex_v as Texture2D)

		if allow_normal_tex:
			var ntex_v: Variant = _get_first_shader_param(src_sm, ["normal_tex", "normal_texture"])
			if ntex_v is Texture2D:
				sm.set_shader_parameter("has_normal_tex", true)
				sm.set_shader_parameter("normal_tex", ntex_v as Texture2D)
				var nsc_v: Variant = _get_first_shader_param(src_sm, ["normal_scale"])
				if nsc_v != null:
					sm.set_shader_parameter("normal_scale", float(nsc_v))

		var rtex_v: Variant = _get_first_shader_param(src_sm, ["roughness_tex", "orm_tex"])
		if rtex_v is Texture2D:
			sm.set_shader_parameter("roughness_tex", rtex_v as Texture2D)

		var rough_v: Variant = _get_first_shader_param(src_sm, ["roughness_val", "rough_val", "roughness"])
		sm.set_shader_parameter("roughness_val", float(rough_v) if rough_v != null else def_rough)

		var metal_v: Variant = _get_first_shader_param(src_sm, ["metallic_val", "metal_val", "metallic"])
		sm.set_shader_parameter("metallic_val", float(metal_v) if metal_v != null else def_metal)
		return sm

	# Unknown / null fallback: dark neutral undersuit charcoal rather than glaring white
	sm.set_shader_parameter("albedo_color", Color(0.10, 0.10, 0.11, 1.0))
	sm.set_shader_parameter("roughness_val", 0.72)
	sm.set_shader_parameter("metallic_val", 0.04)
	return sm


static func _collect_meshes(node: Node, acc: Array[MeshInstance3D]) -> void:
	if not is_instance_valid(node):
		return
	if node is MeshInstance3D:
		acc.append(node as MeshInstance3D)
	for raw_c: Variant in node.get_children():
		if is_instance_valid(raw_c) and raw_c is Node:
			_collect_meshes(raw_c as Node, acc)


static func _attach_cauterized_cap_to_bone(
	skel: Skeleton3D,
	bone_name: String,
	local_origin: Vector3,
	local_normal: Vector3,
	cap_radius: float,
	blade_color: Color,
	local_bone_axis: Vector3 = Vector3.UP
) -> ShaderMaterial:
	var attach := BoneAttachment3D.new()
	attach.name = "DismemberCauterizeAttach"
	attach.bone_name = bone_name
	skel.add_child(attach)
	return _attach_cauterized_cap_to_node(attach, local_origin, local_normal, cap_radius, blade_color, local_bone_axis)


static func _attach_cauterized_cap_to_node(
	parent: Node3D,
	local_origin: Vector3,
	local_normal: Vector3,
	cap_radius: float,
	blade_color: Color,
	local_bone_axis: Vector3 = Vector3.UP
) -> ShaderMaterial:
	var mi := MeshInstance3D.new()
	mi.name = "CauterizeCap"
	mi.mesh = _get_cap_disc_mesh()
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF

	var mat := ShaderMaterial.new()
	mat.shader = _get_cap_shader()
	var hot_core := Color(1.0, 0.74, 0.30, 1.0).lerp(blade_color, 0.20)
	var dark_crust := Color(0.032, 0.024, 0.020, 1.0)
	mat.set_shader_parameter("heat", 1.0)
	mat.set_shader_parameter("core_color", hot_core)
	mat.set_shader_parameter("crust_color", dark_crust)
	mat.set_shader_parameter("blade_col", blade_color)
	mi.material_override = mat

	var n := local_normal.normalized() if local_normal.length_squared() > 0.0001 else Vector3.UP
	var b_ax := local_bone_axis.normalized() if local_bone_axis.length_squared() > 0.0001 else Vector3.UP
	var abs_dot := clampf(absf(n.dot(b_ax)), 0.50, 1.0)
	var oblique_stretch := clampf(1.0 / abs_dot, 1.0, 1.55)

	# Align elliptical major axis along the slash obliquity projection in the cut plane
	var proj := b_ax - n * b_ax.dot(n)
	var y_ax: Vector3
	var x_ax: Vector3
	if proj.length_squared() > 0.001:
		y_ax = proj.normalized()
		x_ax = y_ax.cross(n).normalized()
		y_ax = n.cross(x_ax).normalized()
	else:
		var up_ref := Vector3.UP if absf(n.dot(Vector3.UP)) < 0.92 else Vector3.RIGHT
		x_ax = up_ref.cross(n).normalized()
		y_ax = n.cross(x_ax).normalized()

	var rx := cap_radius * 1.04
	var ry := cap_radius * 0.92 * oblique_stretch
	var cap_basis := Basis(x_ax * rx, y_ax * ry, n)
	mi.transform = Transform3D(cap_basis, local_origin + n * 0.002)
	parent.add_child(mi)
	return mat


static func _enforce_severed_cap() -> void:
	var alive: Array = []
	for raw_n: Variant in _active_severed:
		if is_instance_valid(raw_n) and raw_n is Node:
			var n := raw_n as Node
			if n.is_inside_tree():
				alive.append(n)
	_active_severed = alive
	var limit := MAX_ACTIVE_SEVERED_MOBILE if (OS.get_name() == "Android" or XRManager.is_vr_active()) else MAX_ACTIVE_SEVERED_PC
	while _active_severed.size() >= limit:
		var raw_oldest: Variant = _active_severed.pop_front()
		if is_instance_valid(raw_oldest) and raw_oldest is Node:
			(raw_oldest as Node).queue_free()
