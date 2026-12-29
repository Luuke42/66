class_name DivisionCoverHud3D
extends Node3D
## 100% 3D diegetic Tom Clancy's The Division 2-inspired tactical cover indicator
## for the local non-VR 501st Clone Trooper player.
##
## STRICTLY ZERO 2D HUD Controls, Labels, text prompts, or banners (AGENTS.md).
## Renders two pre-allocated, pooled unshaded additive 3D indicators in world space:
##   1) Near-cover floor/edge bracket (0.55 m beveled arc + directional chevron at y + 0.03,
##      plus subtle vertical side ticks on high cover) hugging nearby valid snap-cover.
##   2) Cover-to-Cover tactical dash preview: 16-segment curved floor-ribbon (ImmediateMesh)
##      with scrolling tactical dashes + destination cover anchor bracket + hold progress glow.

const FLOOR_MASK := 1 | 4
const FLOOR_LIFT := 0.03
const PATH_LIFT := 0.036
const PATH_SEGMENTS := 16
const NEAR_BRACKET_SPAN := 0.55
const DEST_BRACKET_SPAN := 0.62
const COLOR_501ST_CYAN := Color(0.24, 0.80, 1.0, 1.0)
const COLOR_COMMIT_GOLD := Color(1.0, 0.78, 0.30, 1.0)

const SHADER_BRACKET := """
shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_disabled, shadows_disabled;

uniform vec4 tint_color : source_color = vec4(0.24, 0.80, 1.0, 1.0);
uniform float opacity : hint_range(0.0, 1.0) = 0.0;
uniform float pulse_boost : hint_range(0.0, 2.0) = 0.0;

void fragment() {
	float edge_v = smoothstep(0.0, 0.22, UV.y) * smoothstep(1.0, 0.78, UV.y);
	float end_fade = smoothstep(0.0, 0.08, UV.x) * smoothstep(1.0, 0.92, UV.x);
	float scan = 0.88 + 0.12 * sin(UV.x * 24.0 - TIME * 4.2);
	float core = smoothstep(0.32, 0.50, 1.0 - abs(UV.y - 0.5) * 2.0);
	float alpha = clamp(edge_v * end_fade * scan * opacity, 0.0, 0.92);
	vec3 col = mix(tint_color.rgb, vec3(0.92, 0.98, 1.0), core * 0.42);
	ALBEDO = col * (1.35 + pulse_boost * 0.95) * alpha;
	ALPHA = alpha;
}
"""

const SHADER_RIBBON := """
shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_disabled, shadows_disabled;

uniform vec4 base_color : source_color = vec4(0.24, 0.80, 1.0, 1.0);
uniform vec4 fill_color : source_color = vec4(0.96, 0.82, 0.38, 1.0);
uniform float hold_ratio : hint_range(0.0, 1.0) = 0.0;
uniform float opacity : hint_range(0.0, 1.0) = 0.0;
uniform float path_length : hint_range(1.0, 30.0) = 6.0;

void fragment() {
	float u = UV.x;
	float v = UV.y;
	float dist_edge = abs(u - 0.5) * 2.0;

	// Twin Division-style parallel hairline floor rails along outer edges
	float rail = smoothstep(0.68, 0.86, dist_edge) * (1.0 - smoothstep(0.90, 1.0, dist_edge));

	// Scrolling forward directional chevron dashes down the center channel
	float chevron_v = v * path_length * 1.45 - TIME * (2.6 + hold_ratio * 4.2) + dist_edge * 0.35;
	float dash = smoothstep(0.32, 0.48, fract(chevron_v)) * (1.0 - smoothstep(0.76, 0.90, fract(chevron_v)));
	float center_channel = 1.0 - smoothstep(0.45, 0.72, dist_edge);
	float dashes = dash * center_channel * 0.88;

	// Smooth end feathering so the ribbon emerges cleanly from feet into destination anchor
	float ends = smoothstep(0.0, 0.09, v) * smoothstep(1.0, 0.92, v);

	// Energized fill sweep advancing from 0 -> 1 while holding Cover to commit
	float filled = 1.0 - smoothstep(max(0.0, hold_ratio - 0.06), hold_ratio + 0.02, v);
	float fill_wave = filled * step(0.01, hold_ratio);
	float fill_body = fill_wave * (1.0 - smoothstep(0.55, 0.92, dist_edge)) * 0.38;

	float mask = clamp((rail * 0.85 + dashes + fill_body) * ends * opacity, 0.0, 0.95);
	vec3 col = mix(base_color.rgb, mix(vec3(0.75, 0.96, 1.0), fill_color.rgb, 0.65), fill_wave);
	ALBEDO = col * (1.45 + fill_wave * 1.15) * mask;
	ALPHA = mask;
}
"""

var _built: bool = false
var _bracket_shader: Shader = null
var _ribbon_shader: Shader = null

# Near-cover indicator pool
var _near_root: Node3D = null
var _near_floor_inst: MeshInstance3D = null
var _near_high_inst: MeshInstance3D = null
var _near_mat: ShaderMaterial = null
var _near_alpha: float = 0.0
var _near_pos: Vector3 = Vector3.ZERO
var _near_normal: Vector3 = Vector3.FORWARD
var _near_has_pose: bool = false

# Cover-to-Cover path + destination anchor pool
var _c2c_root: Node3D = null
var _c2c_ribbon_inst: MeshInstance3D = null
var _c2c_ribbon_mesh: ImmediateMesh = null
var _c2c_ribbon_mat: ShaderMaterial = null
var _dest_root: Node3D = null
var _dest_floor_inst: MeshInstance3D = null
var _dest_high_inst: MeshInstance3D = null
var _dest_fill_inst: MeshInstance3D = null
var _dest_mat: ShaderMaterial = null
var _dest_fill_mat: ShaderMaterial = null
var _c2c_alpha: float = 0.0
var _c2c_hold_smooth: float = 0.0
var _dest_pos: Vector3 = Vector3.ZERO
var _dest_normal: Vector3 = Vector3.FORWARD
var _dest_has_pose: bool = false
var _floor_query: PhysicsRayQueryParameters3D = null


func _ready() -> void:
	top_level = true
	physics_interpolation_mode = Node.PHYSICS_INTERPOLATION_MODE_OFF
	_ensure_built()
	hide_all()


func is_near_cover_visible() -> bool:
	return _near_root != null and _near_root.visible and _near_alpha > 0.02


func is_c2c_visible() -> bool:
	return _c2c_root != null and _c2c_root.visible and _c2c_alpha > 0.02


## Immediately hides all 3D cover indicators and clears dynamic path geometry.
func hide_all() -> void:
	_near_alpha = 0.0
	_near_has_pose = false
	_c2c_alpha = 0.0
	_c2c_hold_smooth = 0.0
	_dest_has_pose = false
	if _near_root != null and is_instance_valid(_near_root):
		_near_root.visible = false
	if _c2c_root != null and is_instance_valid(_c2c_root):
		_c2c_root.visible = false
	if _dest_root != null and is_instance_valid(_dest_root):
		_dest_root.visible = false
	if _c2c_ribbon_mesh != null:
		_c2c_ribbon_mesh.clear_surfaces()


## Updates the subtle 501st-cyan 0.55 m floor/edge bracket hugging nearby valid snap-cover.
func update_near_cover(is_visible: bool, pos: Vector3 = Vector3.ZERO, normal: Vector3 = Vector3.FORWARD, cover_type: String = "low", delta: float = 0.016) -> void:
	_ensure_built()
	if _is_vr_or_headless_suppressed():
		if _near_root != null:
			_near_root.visible = false
		_near_alpha = 0.0
		return

	var dt: float = clampf(delta, 0.001, 0.1)
	var flat_n: Vector3 = _flat(normal)
	var show_now: bool = is_visible and cover_type != "none" and flat_n != Vector3.ZERO
	var target_alpha: float = 0.52 if show_now else 0.0
	_near_alpha = lerpf(_near_alpha, target_alpha, 1.0 - exp(-14.0 * dt))

	if show_now:
		var anchor_pos: Vector3 = pos + flat_n * 0.08 + Vector3.UP * FLOOR_LIFT
		if not _near_has_pose or _near_pos.distance_squared_to(anchor_pos) > 2.25:
			_near_pos = anchor_pos
			_near_normal = flat_n
			_near_has_pose = true
		else:
			var k: float = 1.0 - exp(-18.0 * dt)
			_near_pos = _near_pos.lerp(anchor_pos, k)
			_near_normal = _near_normal.slerp(flat_n, k).normalized()

	if _near_alpha <= 0.012:
		_near_alpha = 0.0
		_near_has_pose = false
		_near_root.visible = false
		return

	_near_root.visible = true
	_near_root.global_transform = _basis_from_cover_normal(_near_pos, _near_normal)
	var pop: float = lerpf(0.92, 1.0, clampf(_near_alpha / 0.52, 0.0, 1.0))
	_near_root.scale = Vector3(pop, 1.0, pop)
	if _near_high_inst != null:
		_near_high_inst.visible = (cover_type == "high")
	if _near_mat != null:
		_near_mat.set_shader_parameter("opacity", _near_alpha)
		_near_mat.set_shader_parameter("pulse_boost", 0.12 if cover_type == "high" else 0.0)


## Convenience overload accepting the Dictionary returned by CoverSystem.probe_cover().
func update_near_cover_from_info(info: Dictionary, delta: float = 0.016) -> void:
	if info.is_empty():
		update_near_cover(false, Vector3.ZERO, Vector3.FORWARD, "none", delta)
		return
	var ctype: String = str(info.get("cover_type", info.get("type", "none")))
	var valid: bool = bool(info.get("valid", ctype != "none")) and ctype != "none"
	var pt: Vector3 = info.get("pos", info.get("point", Vector3.ZERO)) as Vector3
	var n: Vector3 = info.get("normal", Vector3.FORWARD) as Vector3
	update_near_cover(valid, pt, n, ctype, delta)


## Updates the 16-segment curved Cover-to-Cover floor ribbon, destination anchor bracket,
## and hold-to-commit progress fill glow.
func update_c2c_path(
	is_visible: bool,
	start_pos: Vector3,
	end_pos: Vector3,
	end_normal: Vector3,
	hold_ratio: float = 0.0,
	delta: float = 0.016,
	cover_type: String = "low",
	custom_points: PackedVector3Array = PackedVector3Array()
) -> void:
	_ensure_built()
	if _is_vr_or_headless_suppressed():
		if _c2c_root != null:
			_c2c_root.visible = false
		if _dest_root != null:
			_dest_root.visible = false
		_c2c_alpha = 0.0
		return

	var dt: float = clampf(delta, 0.001, 0.1)
	var flat_n: Vector3 = _flat(end_normal)
	var dist_sq: float = start_pos.distance_squared_to(end_pos)
	var show_now: bool = is_visible and flat_n != Vector3.ZERO and dist_sq >= 0.25
	var clamped_hold: float = clampf(hold_ratio, 0.0, 1.0)
	_c2c_hold_smooth = lerpf(_c2c_hold_smooth, clamped_hold if show_now else 0.0, 1.0 - exp(-22.0 * dt))
	var target_alpha: float = (0.72 + 0.22 * _c2c_hold_smooth) if show_now else 0.0
	_c2c_alpha = lerpf(_c2c_alpha, target_alpha, 1.0 - exp(-16.0 * dt))

	if _c2c_alpha <= 0.012 or not show_now:
		if _c2c_alpha <= 0.012:
			_c2c_alpha = 0.0
			_dest_has_pose = false
			_c2c_root.visible = false
			_dest_root.visible = false
			_c2c_ribbon_mesh.clear_surfaces()
		else:
			if _c2c_ribbon_mat != null:
				_c2c_ribbon_mat.set_shader_parameter("opacity", _c2c_alpha)
			if _dest_mat != null:
				_dest_mat.set_shader_parameter("opacity", _c2c_alpha)
			if _dest_fill_mat != null:
				_dest_fill_mat.set_shader_parameter("opacity", _c2c_alpha * _c2c_hold_smooth)
		return

	# Smoothly anchor the destination cover bracket onto the target cover edge.
	var dest_anchor: Vector3 = end_pos + flat_n * 0.08 + Vector3.UP * FLOOR_LIFT
	if not _dest_has_pose or _dest_pos.distance_squared_to(dest_anchor) > 4.0:
		_dest_pos = dest_anchor
		_dest_normal = flat_n
		_dest_has_pose = true
	else:
		var k: float = 1.0 - exp(-20.0 * dt)
		_dest_pos = _dest_pos.lerp(dest_anchor, k)
		_dest_normal = _dest_normal.slerp(flat_n, k).normalized()

	_dest_root.visible = true
	_dest_root.global_transform = _basis_from_cover_normal(_dest_pos, _dest_normal)
	var dest_scale: float = 1.0 + _c2c_hold_smooth * 0.08
	_dest_root.scale = Vector3(dest_scale, 1.0, dest_scale)
	if _dest_high_inst != null:
		_dest_high_inst.visible = (cover_type == "high")

	var dest_tint: Color = COLOR_501ST_CYAN.lerp(COLOR_COMMIT_GOLD, _c2c_hold_smooth * 0.65)
	if _dest_mat != null:
		_dest_mat.set_shader_parameter("tint_color", dest_tint)
		_dest_mat.set_shader_parameter("opacity", _c2c_alpha)
		_dest_mat.set_shader_parameter("pulse_boost", _c2c_hold_smooth * 1.1)
	if _dest_fill_inst != null and _dest_fill_mat != null:
		_dest_fill_inst.visible = _c2c_hold_smooth > 0.02
		var fill_sc: float = lerpf(0.35, 1.06, _c2c_hold_smooth)
		_dest_fill_inst.scale = Vector3(fill_sc, 1.0, fill_sc)
		_dest_fill_mat.set_shader_parameter("tint_color", COLOR_501ST_CYAN.lerp(COLOR_COMMIT_GOLD, 0.45 + _c2c_hold_smooth * 0.55))
		_dest_fill_mat.set_shader_parameter("opacity", _c2c_alpha * (0.30 + _c2c_hold_smooth * 0.68))
		_dest_fill_mat.set_shader_parameter("pulse_boost", 0.4 + _c2c_hold_smooth * 1.4)

	# Build 16-segment curved floor-ribbon path into the pre-allocated ImmediateMesh.
	var ribbon_end: Vector3 = end_pos + flat_n * 0.42
	var pts: PackedVector3Array = _build_16_segment_curve(start_pos, ribbon_end, flat_n, custom_points)
	var total_len: float = _rebuild_ribbon_mesh(pts, lerpf(0.15, 0.20, _c2c_hold_smooth))
	_c2c_root.visible = total_len > 0.2
	if _c2c_ribbon_mat != null:
		_c2c_ribbon_mat.set_shader_parameter("hold_ratio", _c2c_hold_smooth)
		_c2c_ribbon_mat.set_shader_parameter("opacity", _c2c_alpha)
		_c2c_ribbon_mat.set_shader_parameter("path_length", clampf(total_len, 1.0, 30.0))


# -----------------------------------------------------------------------------
# Pooled Geometry & Shader Construction (Built Once)
# -----------------------------------------------------------------------------

func _ensure_built() -> void:
	if _built:
		return
	_built = true

	_bracket_shader = Shader.new()
	_bracket_shader.code = SHADER_BRACKET
	_ribbon_shader = Shader.new()
	_ribbon_shader.code = SHADER_RIBBON

	# 1) Near-cover floor/edge bracket (0.55 m beveled arc + chevron + high-cover side ticks).
	_near_root = Node3D.new()
	_near_root.name = "NearCoverBracket"
	add_child(_near_root)

	_near_mat = ShaderMaterial.new()
	_near_mat.shader = _bracket_shader
	_near_mat.set_shader_parameter("tint_color", COLOR_501ST_CYAN)
	_near_mat.set_shader_parameter("opacity", 0.0)

	_near_floor_inst = MeshInstance3D.new()
	_near_floor_inst.name = "NearFloorArc"
	_near_floor_inst.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_near_floor_inst.mesh = _build_beveled_bracket_mesh(NEAR_BRACKET_SPAN, 0.036, 0.13)
	_near_floor_inst.material_override = _near_mat
	_near_root.add_child(_near_floor_inst)

	_near_high_inst = MeshInstance3D.new()
	_near_high_inst.name = "NearHighTicks"
	_near_high_inst.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_near_high_inst.mesh = _build_high_cover_ticks_mesh(NEAR_BRACKET_SPAN * 0.48, 0.24, 0.022)
	_near_high_inst.material_override = _near_mat
	_near_root.add_child(_near_high_inst)

	# 2) Cover-to-Cover curved floor ribbon (ImmediateMesh).
	_c2c_root = Node3D.new()
	_c2c_root.name = "C2CRibbonRoot"
	add_child(_c2c_root)

	_c2c_ribbon_mesh = ImmediateMesh.new()
	_c2c_ribbon_mat = ShaderMaterial.new()
	_c2c_ribbon_mat.shader = _ribbon_shader
	_c2c_ribbon_mat.set_shader_parameter("base_color", COLOR_501ST_CYAN)
	_c2c_ribbon_mat.set_shader_parameter("fill_color", COLOR_COMMIT_GOLD)
	_c2c_ribbon_mat.set_shader_parameter("hold_ratio", 0.0)
	_c2c_ribbon_mat.set_shader_parameter("opacity", 0.0)

	_c2c_ribbon_inst = MeshInstance3D.new()
	_c2c_ribbon_inst.name = "C2CRibbonMesh"
	_c2c_ribbon_inst.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_c2c_ribbon_inst.mesh = _c2c_ribbon_mesh
	_c2c_ribbon_inst.material_override = _c2c_ribbon_mat
	_c2c_root.add_child(_c2c_ribbon_inst)

	# 3) Cover-to-Cover destination anchor bracket + progress fill glow.
	_dest_root = Node3D.new()
	_dest_root.name = "C2CDestAnchor"
	add_child(_dest_root)

	_dest_mat = ShaderMaterial.new()
	_dest_mat.shader = _bracket_shader
	_dest_mat.set_shader_parameter("tint_color", COLOR_501ST_CYAN)
	_dest_mat.set_shader_parameter("opacity", 0.0)

	_dest_fill_mat = ShaderMaterial.new()
	_dest_fill_mat.shader = _bracket_shader
	_dest_fill_mat.set_shader_parameter("tint_color", COLOR_COMMIT_GOLD)
	_dest_fill_mat.set_shader_parameter("opacity", 0.0)

	_dest_floor_inst = MeshInstance3D.new()
	_dest_floor_inst.name = "DestFloorBracket"
	_dest_floor_inst.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_dest_floor_inst.mesh = _build_beveled_bracket_mesh(DEST_BRACKET_SPAN, 0.044, 0.16)
	_dest_floor_inst.material_override = _dest_mat
	_dest_root.add_child(_dest_floor_inst)

	_dest_high_inst = MeshInstance3D.new()
	_dest_high_inst.name = "DestHighTicks"
	_dest_high_inst.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_dest_high_inst.mesh = _build_high_cover_ticks_mesh(DEST_BRACKET_SPAN * 0.48, 0.30, 0.026)
	_dest_high_inst.material_override = _dest_mat
	_dest_root.add_child(_dest_high_inst)

	_dest_fill_inst = MeshInstance3D.new()
	_dest_fill_inst.name = "DestProgressFill"
	_dest_fill_inst.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_dest_fill_inst.mesh = _build_progress_chevron_fill_mesh(DEST_BRACKET_SPAN * 0.68, 0.13)
	_dest_fill_inst.material_override = _dest_fill_mat
	_dest_fill_inst.position = Vector3(0.0, 0.004, 0.06)
	_dest_root.add_child(_dest_fill_inst)


## Builds a multi-layer beveled floor arc + tactical directional chevron + outer corner ticks.
## Local frame: +Z points outward along cover_normal (toward trooper), +X along cover_tangent, +Y up.
func _build_beveled_bracket_mesh(span: float, width: float, chevron_depth: float) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)

	# 1) Curved 24-segment beveled floor rail hugging the cover face.
	var arc_segs: int = 24
	var half_span: float = span * 0.5
	var arc_pts: Array[Vector3] = []
	for i in range(arc_segs + 1):
		var u: float = float(i) / float(arc_segs)
		var x: float = lerpf(-half_span, half_span, u)
		# Gentle parabolic bevel curving slightly out at the ends to frame pillars & crates.
		var norm_x: float = (u - 0.5) * 2.0
		var z: float = 0.03 + norm_x * norm_x * 0.045
		arc_pts.append(Vector3(x, 0.0, z))
	_append_ribbon_strip(st, arc_pts, width, true)

	# 2) Outer beveled end-caps / tactical corner ticks angled slightly toward the trooper.
	for side in [-1.0, 1.0]:
		var sx: float = side * half_span
		var tick_pts: Array[Vector3] = [
			Vector3(sx - side * 0.015, 0.0, 0.075),
			Vector3(sx + side * 0.012, 0.0, 0.095),
			Vector3(sx + side * 0.025, 0.0, 0.165),
		]
		_append_ribbon_strip(st, tick_pts, width * 0.72, false)

	# 3) Centered directional chevron pointing cleanly into the cover face (-Z).
	var chev_w: float = span * 0.24
	var chev_z_tip: float = 0.085
	var chev_pts: Array[Vector3] = [
		Vector3(-chev_w, 0.0, chev_z_tip + chevron_depth),
		Vector3(-chev_w * 0.48, 0.0, chev_z_tip + chevron_depth * 0.45),
		Vector3(0.0, 0.0, chev_z_tip),
		Vector3(chev_w * 0.48, 0.0, chev_z_tip + chevron_depth * 0.45),
		Vector3(chev_w, 0.0, chev_z_tip + chevron_depth),
	]
	_append_ribbon_strip(st, chev_pts, width * 0.85, false)

	return st.commit()


## Builds twin beveled vertical edge brackets for high-cover visual silhouette read (zero text).
func _build_high_cover_ticks_mesh(half_x: float, tick_height: float, width: float) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for side in [-1.0, 1.0]:
		var x0: float = side * half_x
		var pts: Array[Vector3] = [
			Vector3(x0 - side * 0.04, 0.02, 0.02),
			Vector3(x0, 0.05, 0.02),
			Vector3(x0, tick_height * 0.55, 0.02),
			Vector3(x0, tick_height, 0.02),
			Vector3(x0 - side * 0.045, tick_height + 0.03, 0.02),
		]
		_append_vertical_strip(st, pts, width)
	return st.commit()


## Builds the inner progress-fill chevron that swells smoothly as the player holds Cover.
func _build_progress_chevron_fill_mesh(span: float, depth: float) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var hw: float = span * 0.5
	var pts: Array[Vector3] = [
		Vector3(-hw, 0.0, depth),
		Vector3(-hw * 0.5, 0.0, depth * 0.48),
		Vector3(0.0, 0.0, 0.0),
		Vector3(hw * 0.5, 0.0, depth * 0.48),
		Vector3(hw, 0.0, depth),
	]
	_append_ribbon_strip(st, pts, 0.062, true)
	return st.commit()


func _append_ribbon_strip(st: SurfaceTool, pts: Array[Vector3], width: float, taper_ends: bool) -> void:
	var count: int = pts.size()
	if count < 2:
		return
	var left_v: Array[Vector3] = []
	var right_v: Array[Vector3] = []
	var u_vals: Array[float] = []
	for i in count:
		var u: float = float(i) / float(count - 1)
		u_vals.append(u)
		var prev_p: Vector3 = pts[maxi(i - 1, 0)]
		var next_p: Vector3 = pts[mini(i + 1, count - 1)]
		var tang: Vector3 = next_p - prev_p
		tang.y = 0.0
		if tang.length_squared() < 0.00001:
			tang = Vector3.RIGHT
		else:
			tang = tang.normalized()
		var side: Vector3 = Vector3(-tang.z, 0.0, tang.x)
		var half_w: float = width * 0.5
		if taper_ends:
			var end_k: float = sin(u * PI)
			half_w *= lerpf(0.45, 1.0, clampf(end_k * 2.2, 0.0, 1.0))
		left_v.append(pts[i] - side * half_w)
		right_v.append(pts[i] + side * half_w)

	for i in range(count - 1):
		var u0: float = u_vals[i]
		var u1: float = u_vals[i + 1]
		var a: Vector3 = left_v[i]
		var b: Vector3 = right_v[i]
		var c: Vector3 = left_v[i + 1]
		var d: Vector3 = right_v[i + 1]
		_emit_tri(st, a, Vector2(u0, 0.0), b, Vector2(u0, 1.0), d, Vector2(u1, 1.0))
		_emit_tri(st, a, Vector2(u0, 0.0), d, Vector2(u1, 1.0), c, Vector2(u1, 0.0))


func _append_vertical_strip(st: SurfaceTool, pts: Array[Vector3], width: float) -> void:
	var count: int = pts.size()
	if count < 2:
		return
	var left_v: Array[Vector3] = []
	var right_v: Array[Vector3] = []
	var u_vals: Array[float] = []
	for i in count:
		var u: float = float(i) / float(count - 1)
		u_vals.append(u)
		var prev_p: Vector3 = pts[maxi(i - 1, 0)]
		var next_p: Vector3 = pts[mini(i + 1, count - 1)]
		var tang: Vector3 = (next_p - prev_p).normalized()
		var side: Vector3 = Vector3(-tang.y, tang.x, 0.0)
		if side.length_squared() < 0.0001:
			side = Vector3.RIGHT
		else:
			side = side.normalized()
		var hw: float = width * 0.5
		left_v.append(pts[i] - side * hw)
		right_v.append(pts[i] + side * hw)

	for i in range(count - 1):
		var u0: float = u_vals[i]
		var u1: float = u_vals[i + 1]
		_emit_tri(st, left_v[i], Vector2(u0, 0.0), right_v[i], Vector2(u0, 1.0), right_v[i + 1], Vector2(u1, 1.0))
		_emit_tri(st, left_v[i], Vector2(u0, 0.0), right_v[i + 1], Vector2(u1, 1.0), left_v[i + 1], Vector2(u1, 0.0))


static func _emit_tri(st: SurfaceTool, p0: Vector3, uv0: Vector2, p1: Vector3, uv1: Vector2, p2: Vector3, uv2: Vector2) -> void:
	st.set_uv(uv0)
	st.add_vertex(p0)
	st.set_uv(uv1)
	st.add_vertex(p1)
	st.set_uv(uv2)
	st.add_vertex(p2)


# -----------------------------------------------------------------------------
# 16-Segment Curved Floor-Ribbon Path Builder
# -----------------------------------------------------------------------------

func _build_16_segment_curve(start_pos: Vector3, end_pos: Vector3, end_normal: Vector3, custom_points: PackedVector3Array) -> PackedVector3Array:
	var out := PackedVector3Array()
	if custom_points.size() >= 3:
		# Resample supplied NavMesh/CoverSystem spline cleanly into exact 16 segments (17 points).
		var total: float = 0.0
		var cum: PackedFloat32Array = PackedFloat32Array([0.0])
		for i in range(1, custom_points.size()):
			total += custom_points[i - 1].distance_to(custom_points[i])
			cum.append(total)
		if total > 0.1:
			for s in range(PATH_SEGMENTS + 1):
				var target_d: float = total * (float(s) / float(PATH_SEGMENTS))
				var pt: Vector3 = _sample_polyline_at(custom_points, cum, target_d)
				pt.y = _conform_floor_y(pt) + PATH_LIFT
				out.append(pt)
			return out

	# Smooth curved quadratic Bezier arriving perpendicular into the destination cover anchor.
	var dist: float = Vector2(end_pos.x - start_pos.x, end_pos.z - start_pos.z).length()
	var bow: float = clampf(dist * 0.24, 0.45, 1.85)
	var mid: Vector3 = (start_pos + end_pos) * 0.5
	var ctrl: Vector3 = mid + end_normal * bow

	for s in range(PATH_SEGMENTS + 1):
		var t: float = float(s) / float(PATH_SEGMENTS)
		var q0: Vector3 = start_pos.lerp(ctrl, t)
		var q1: Vector3 = ctrl.lerp(end_pos, t)
		var pt: Vector3 = q0.lerp(q1, t)
		# Sample actual floor height on key segments (every 4th point) or interpolate cleanly.
		if s == 0:
			pt.y = start_pos.y + PATH_LIFT
		elif s == PATH_SEGMENTS:
			pt.y = end_pos.y + PATH_LIFT
		else:
			pt.y = _conform_floor_y(pt) + PATH_LIFT
		out.append(pt)
	return out


func _rebuild_ribbon_mesh(pts: PackedVector3Array, ribbon_width: float) -> float:
	_c2c_ribbon_mesh.clear_surfaces()
	var count: int = pts.size()
	if count < 2:
		return 0.0

	var cum_len: PackedFloat32Array = PackedFloat32Array()
	cum_len.resize(count)
	cum_len[0] = 0.0
	for i in range(1, count):
		cum_len[i] = cum_len[i - 1] + pts[i - 1].distance_to(pts[i])
	var total_len: float = cum_len[count - 1]
	if total_len < 0.1:
		return 0.0

	var half_w: float = ribbon_width * 0.5
	var left_v: Array[Vector3] = []
	var right_v: Array[Vector3] = []
	for i in count:
		var prev_p: Vector3 = pts[maxi(i - 1, 0)]
		var next_p: Vector3 = pts[mini(i + 1, count - 1)]
		var tang: Vector3 = next_p - prev_p
		tang.y = 0.0
		if tang.length_squared() < 0.00001:
			tang = Vector3.FORWARD
		else:
			tang = tang.normalized()
		var side: Vector3 = Vector3.UP.cross(tang).normalized()
		left_v.append(pts[i] - side * half_w)
		right_v.append(pts[i] + side * half_w)

	_c2c_ribbon_mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLES)
	for i in range(count - 1):
		var v0: float = cum_len[i] / total_len
		var v1: float = cum_len[i + 1] / total_len
		var a: Vector3 = left_v[i]
		var b: Vector3 = right_v[i]
		var c: Vector3 = left_v[i + 1]
		var d: Vector3 = right_v[i + 1]

		_c2c_ribbon_mesh.surface_set_uv(Vector2(0.0, v0))
		_c2c_ribbon_mesh.surface_add_vertex(a)
		_c2c_ribbon_mesh.surface_set_uv(Vector2(1.0, v0))
		_c2c_ribbon_mesh.surface_add_vertex(b)
		_c2c_ribbon_mesh.surface_set_uv(Vector2(1.0, v1))
		_c2c_ribbon_mesh.surface_add_vertex(d)

		_c2c_ribbon_mesh.surface_set_uv(Vector2(0.0, v0))
		_c2c_ribbon_mesh.surface_add_vertex(a)
		_c2c_ribbon_mesh.surface_set_uv(Vector2(1.0, v1))
		_c2c_ribbon_mesh.surface_add_vertex(d)
		_c2c_ribbon_mesh.surface_set_uv(Vector2(0.0, v1))
		_c2c_ribbon_mesh.surface_add_vertex(c)
	_c2c_ribbon_mesh.surface_end()
	return total_len


func _conform_floor_y(pt: Vector3) -> float:
	if not is_inside_tree():
		return pt.y
	var world: World3D = get_world_3d()
	if world == null or world.direct_space_state == null:
		return pt.y
	if _floor_query == null:
		_floor_query = PhysicsRayQueryParameters3D.new()
		_floor_query.collision_mask = FLOOR_MASK
		_floor_query.collide_with_areas = false
		_floor_query.collide_with_bodies = true
		_floor_query.hit_back_faces = false
	_floor_query.from = Vector3(pt.x, pt.y + 0.75, pt.z)
	_floor_query.to = Vector3(pt.x, pt.y - 1.35, pt.z)
	var hit: Dictionary = world.direct_space_state.intersect_ray(_floor_query)
	if not hit.is_empty() and (hit["normal"] as Vector3).y > 0.65:
		var hy: float = float((hit["position"] as Vector3).y)
		if absf(hy - pt.y) <= 0.95:
			return hy
	return pt.y


func _is_vr_or_headless_suppressed() -> bool:
	var xr: Node = get_node_or_null("/root/XRManager")
	if xr != null and xr.has_method("is_vr_active") and bool(xr.call("is_vr_active")):
		return true
	return false


static func _sample_polyline_at(pts: PackedVector3Array, cum: PackedFloat32Array, target_d: float) -> Vector3:
	var n: int = pts.size()
	if n == 0:
		return Vector3.ZERO
	if target_d <= 0.0:
		return pts[0]
	for i in range(1, n):
		if cum[i] >= target_d:
			var seg_len: float = cum[i] - cum[i - 1]
			if seg_len < 0.0001:
				return pts[i]
			var k: float = clampf((target_d - cum[i - 1]) / seg_len, 0.0, 1.0)
			return pts[i - 1].lerp(pts[i], k)
	return pts[n - 1]


static func _basis_from_cover_normal(origin: Vector3, normal: Vector3) -> Transform3D:
	var z_axis: Vector3 = _flat(normal)
	if z_axis == Vector3.ZERO:
		z_axis = Vector3.BACK
	var y_axis: Vector3 = Vector3.UP
	var x_axis: Vector3 = y_axis.cross(z_axis).normalized()
	return Transform3D(Basis(x_axis, y_axis, z_axis), origin)


static func _flat(v: Vector3) -> Vector3:
	var f: Vector3 = Vector3(v.x, 0.0, v.z)
	if f.length_squared() < 0.000001:
		return Vector3.ZERO
	return f.normalized()
