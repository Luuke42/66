shader_type spatial;
render_mode unshaded, cull_disabled, blend_mix, depth_draw_never, shadows_disabled;

// Order 66 (v1.10.0) Multi-Tongue Turbulent Blackbody Flame Shader (Mobile / Quest 3 Depth-Copy-Free).
// Switches from additive neon washout to blend_mix with dark crimson-charcoal soot edge silhouette
// and controlled HDR incandescent core, deterministic per-instance phase seed, stereo-safe billboard,
// in-plane tongue tilt, and quadratic world-space wind shear.
uniform vec4 core_color : source_color = vec4(1.0, 0.90, 0.52, 1.0);
uniform vec4 mid_color : source_color = vec4(1.0, 0.34, 0.04, 1.0);
uniform vec4 tip_color : source_color = vec4(0.58, 0.06, 0.008, 1.0);
uniform vec4 soot_edge_color : source_color = vec4(0.10, 0.025, 0.015, 1.0);
uniform float speed : hint_range(0.5, 6.0) = 2.35;
uniform float intensity : hint_range(0.5, 5.0) = 1.95;
uniform float seed_offset = 0.0;
uniform int fbm_octaves = 5;
uniform float billboard_tilt : hint_range(-0.5, 0.5) = 0.0;
uniform vec2 wind_lean = vec2(0.18, 0.08);
uniform float tongue_width : hint_range(0.6, 1.5) = 1.0;
uniform float flicker_amp : hint_range(0.0, 0.35) = 0.14;

float hash(vec2 p) {
	return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
}

float noise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(
		mix(hash(i + vec2(0.0, 0.0)), hash(i + vec2(1.0, 0.0)), u.x),
		mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x),
		u.y
	);
}

float fbm(vec2 p) {
	float v = 0.0;
	float a = 0.5;
	mat2 r = mat2(vec2(0.80, -0.60), vec2(0.60, 0.80));
	for (int i = 0; i < 5; i++) {
		if (i >= fbm_octaves) break;
		v += a * noise(p);
		p = r * p * 2.06;
		a *= 0.5;
	}
	return v;
}

void vertex() {
	// Stereo-safe Y-axis cylindrical billboard toward MAIN camera + in-plane tilt + quadratic wind shear.
	vec3 cam_z = vec3(MAIN_CAM_INV_VIEW_MATRIX[2].x, 0.0, MAIN_CAM_INV_VIEW_MATRIX[2].z);
	float cam_len = length(cam_z);
	vec3 right_axis = vec3(1.0, 0.0, 0.0);
	vec3 fwd_axis = vec3(0.0, 0.0, 1.0);
	if (cam_len > 0.0001) {
		fwd_axis = cam_z / cam_len;
		right_axis = normalize(cross(vec3(0.0, 1.0, 0.0), fwd_axis));
	}
	float ct = cos(billboard_tilt);
	float st = sin(billboard_tilt);
	vec3 up_axis = vec3(0.0, 1.0, 0.0);
	vec3 tilted_right = right_axis * ct + up_axis * st;
	vec3 tilted_up = -right_axis * st + up_axis * ct;

	vec3 scale_v = vec3(
		length(MODEL_MATRIX[0].xyz),
		length(MODEL_MATRIX[1].xyz),
		length(MODEL_MATRIX[2].xyz)
	);
	// QuadMesh UV.y == 0 at top, 1 at bottom -> bend increases quadratically toward flame tips.
	float h_fac = clamp(1.0 - UV.y, 0.0, 1.0);
	vec3 world_bend = vec3(wind_lean.x, 0.0, wind_lean.y) * pow(h_fac, 1.65) * scale_v.y;

	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(
		vec4(tilted_right * scale_v.x, 0.0),
		vec4(tilted_up * scale_v.y, 0.0),
		vec4(fwd_axis * scale_v.z, 0.0),
		vec4(MODEL_MATRIX[3].xyz + world_bend, 1.0)
	);
}

void fragment() {
	vec2 uv = UV;
	uv.y = 1.0 - uv.y;
	float t = TIME * speed + seed_offset;
	vec2 seed_v = vec2(seed_offset * 0.37, seed_offset * 0.19);

	// Dual-scale curling domain warp + asymmetric horizontal sway breaking symmetric cone look.
	float warp_lo = (fbm(vec2(uv.x * 2.6 + seed_v.x, uv.y * 2.2 - t * 0.78)) - 0.5);
	float warp_hi = (fbm(vec2(uv.x * 5.8 - seed_v.y, uv.y * 4.8 - t * 1.45)) - 0.5);
	float warp = (warp_lo * 0.72 + warp_hi * 0.28) * (0.22 + uv.y * 0.56);
	float asym_sway = sin(uv.y * 5.2 - t * 1.4 + seed_offset * 0.73) * 0.14 * uv.y;

	float n_main = fbm(vec2((uv.x + warp + asym_sway) * 4.4 + seed_v.x, uv.y * 3.8 - t * 1.18));
	float n_fine = fbm(vec2((uv.x - warp * 0.65) * 8.2 + seed_v.y, uv.y * 7.4 - t * 1.95));
	float turb = n_main * 0.64 + n_fine * 0.36;

	// Broad grounded base lobe + rising narrow turbulent spire + detached upper flame licks.
	float x_centered = (uv.x + warp * 0.42 + asym_sway * 0.65) - 0.5;
	float x_dist = abs(x_centered) * 2.0;
	float base_lobe = (1.0 - smoothstep(0.0, 0.48, uv.y)) * clamp(1.0 - (x_dist / max(tongue_width, 0.5)) * 1.08, 0.0, 1.0);
	float spire_taper = mix(1.05 / max(tongue_width, 0.5), 2.35, pow(uv.y, 1.15));
	float spire = (1.0 - uv.y * 0.90) * clamp(1.0 - x_dist * spire_taper, 0.0, 1.0);
	float body = max(base_lobe * 0.96, spire);

	// High-frequency ridge tear above uv.y > 0.52 so wispy licks break free & evaporate cleanly.
	float ridge_cut = (1.0 - abs(n_fine * 2.0 - 1.0)) * smoothstep(0.46, 0.92, uv.y) * 0.48;
	float field = body + turb * 0.56 - uv.y * 0.24 - ridge_cut;

	float soot_silhouette = smoothstep(0.16, 0.54, field);
	float flame_body = smoothstep(0.32, 0.76, field);
	float inner_core = smoothstep(0.62, 0.96, field - uv.y * 0.34);

	// Authentic cinema blackbody temperature ramp: smoky crimson-charcoal -> vermilion -> orange -> pale gold core.
	vec3 col = mix(soot_edge_color.rgb, tip_color.rgb, smoothstep(0.06, 0.48, flame_body));
	col = mix(col, mid_color.rgb, smoothstep(0.34, 0.80, flame_body));
	col = mix(col, core_color.rgb, inner_core);

	float flicker = 1.0 + flicker_amp * (sin(t * 2.8 + uv.y * 3.4) * 0.65 + cos(t * 5.3 + seed_offset) * 0.35);
	float hdr_boost = mix(0.68, intensity * (1.15 + 0.85 * inner_core), flame_body);

	float side_fade = smoothstep(1.0, 0.56, abs(uv.x - 0.5) * 2.0);
	float base_fade = smoothstep(0.0, 0.11, uv.y);
	float top_fade = smoothstep(1.0, 0.62, uv.y);

	ALBEDO = col * hdr_boost * flicker;
	ALPHA = clamp(soot_silhouette * side_fade * base_fade * top_fade, 0.0, 0.96);
}
