shader_type spatial;
render_mode unshaded, cull_disabled, blend_add, depth_draw_never, shadows_disabled;

// Layered multi-octave turbulent FBM flame card shader with realistic blackbody ramp
// (deep crimson-soot edge -> rich ember orange -> controlled incandescent yellow-gold core).
uniform vec4 core_color : source_color = vec4(1.0, 0.84, 0.40, 1.0);
uniform vec4 mid_color : source_color = vec4(1.0, 0.30, 0.04, 1.0);
uniform vec4 tip_color : source_color = vec4(0.32, 0.035, 0.008, 1.0);
uniform float speed : hint_range(0.5, 6.0) = 2.3;
uniform float intensity : hint_range(0.5, 6.0) = 2.15;
uniform int fbm_octaves = 5;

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
	// Y-axis cylindrical billboard toward the *main* camera (stereo-safe: both VR eyes share one
	// orientation, so the card no longer swims/rotates differently per eye) preserving scale.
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
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(
		vec4(right_axis * scale_v.x, 0.0),
		vec4(0.0, scale_v.y, 0.0, 0.0),
		vec4(fwd_axis * scale_v.z, 0.0),
		MODEL_MATRIX[3]
	);
}

void fragment() {
	vec2 uv = UV;
	uv.y = 1.0 - uv.y;
	float t = TIME * speed;

	// Wispy curling flame warp from two scrolling FBM octaves.
	float warp = (fbm(vec2(uv.x * 3.1 + 1.3, uv.y * 2.6 - t * 0.85)) - 0.5) * (0.28 + uv.y * 0.42);
	float n = fbm(vec2((uv.x + warp) * 4.8, uv.y * 4.2 - t * 1.15));
	float n_fine = fbm(vec2((uv.x - warp * 0.6) * 8.5, uv.y * 7.2 - t * 1.85));
	float turb = n * 0.68 + n_fine * 0.32;

	float x_dist = abs((uv.x + warp * 0.38) - 0.5) * 2.0;
	float taper = mix(1.0, 1.85, uv.y);
	float body = (1.0 - uv.y * 0.92) * clamp(1.0 - x_dist * taper, 0.0, 1.0);
	float flame = smoothstep(0.24, 0.80, body + turb * 0.52 - uv.y * 0.24);
	float inner_core = smoothstep(0.56, 0.94, body + turb * 0.36 - uv.y * 0.34);

	vec3 col = mix(tip_color.rgb, mid_color.rgb, smoothstep(0.08, 0.52, flame));
	col = mix(col, core_color.rgb, inner_core);

	float side_fade = smoothstep(1.0, 0.48, abs(uv.x - 0.5) * 2.0);
	float vertical_fade = smoothstep(0.0, 0.14, uv.y) * smoothstep(1.0, 0.52, uv.y);
	ALBEDO = col * intensity * (0.72 + 0.55 * inner_core);
	ALPHA = clamp(flame * side_fade * vertical_fade, 0.0, 1.0);
}
