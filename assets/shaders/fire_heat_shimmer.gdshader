shader_type spatial;
render_mode unshaded, cull_disabled, blend_mix, depth_draw_never, shadows_disabled;

// Order 66 (v1.10.0) Layer 5: PC Forward+ Heat-Shimmer Refraction Card (STRICTLY GATED OFF ON QUEST 3 / MOBILE).
uniform sampler2D screen_tex : hint_screen_texture, filter_linear_mipmap;
uniform float shimmer_strength : hint_range(0.0, 0.025) = 0.0085;
uniform float speed : hint_range(0.5, 6.0) = 2.6;
uniform float seed_offset = 0.0;
uniform vec2 wind_lean = vec2(0.18, 0.08);

float hash(vec2 p) {
	return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
}

float noise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(
		mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x),
		mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x),
		u.y
	);
}

float fbm2(vec2 p) {
	return noise(p) * 0.66 + noise(p * 2.13 + vec2(4.1, 7.3)) * 0.34;
}

void vertex() {
	vec3 cam_z = vec3(MAIN_CAM_INV_VIEW_MATRIX[2].x, 0.0, MAIN_CAM_INV_VIEW_MATRIX[2].z);
	float cam_len = length(cam_z);
	vec3 right_axis = vec3(1.0, 0.0, 0.0);
	vec3 fwd_axis = vec3(0.0, 0.0, 1.0);
	if (cam_len > 0.0001) {
		fwd_axis = cam_z / cam_len;
		right_axis = normalize(cross(vec3(0.0, 1.0, 0.0), fwd_axis));
	}
	vec3 scale_v = vec3(
		length(MODEL_MATRIX[0].xyz),
		length(MODEL_MATRIX[1].xyz),
		length(MODEL_MATRIX[2].xyz)
	);
	float h_fac = clamp(1.0 - UV.y, 0.0, 1.0);
	vec3 world_bend = vec3(wind_lean.x, 0.0, wind_lean.y) * pow(h_fac, 1.65) * scale_v.y;

	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(
		vec4(right_axis * scale_v.x, 0.0),
		vec4(0.0, scale_v.y, 0.0, 0.0),
		vec4(fwd_axis * scale_v.z, 0.0),
		vec4(MODEL_MATRIX[3].xyz + world_bend, 1.0)
	);
}

void fragment() {
	vec2 uv = UV;
	uv.y = 1.0 - uv.y;
	vec2 p = (uv - vec2(0.5, 0.48)) * vec2(2.1, 1.9);
	float mask = smoothstep(1.0, 0.18, length(p)) * smoothstep(0.0, 0.16, uv.y);
	float t = TIME * speed + seed_offset;
	vec2 n_uv = vec2(uv.x * 4.5 + seed_offset * 0.21, uv.y * 5.2 - t * 1.45);
	vec2 warp = vec2(fbm2(n_uv) - 0.5, fbm2(n_uv + vec2(9.7, 3.1)) - 0.5) * 2.0;
	vec2 sample_uv = clamp(SCREEN_UV + warp * shimmer_strength * mask, vec2(0.002), vec2(0.998));
	ALBEDO = texture(screen_tex, sample_uv).rgb;
	ALPHA = clamp(mask * 0.72, 0.0, 0.72);
}
