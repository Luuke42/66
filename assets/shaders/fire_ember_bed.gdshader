shader_type spatial;
render_mode unshaded, cull_disabled, blend_add, depth_draw_never, shadows_disabled;

// Order 66 (v1.10.0) Layer 1: Grounded Domed Molten Ember Bed Shader.
// Anchors multi-tongue flame cards physically into smoldering coals with zero floating base seam.
uniform vec4 coal_color : source_color = vec4(0.95, 0.16, 0.015, 1.0);
uniform vec4 hot_color : source_color = vec4(1.0, 0.74, 0.24, 1.0);
uniform float intensity : hint_range(0.5, 6.0) = 2.6;
uniform float seed_offset = 0.0;
uniform int fbm_octaves = 3;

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

float fbm(vec2 p) {
	float v = 0.0;
	float a = 0.5;
	mat2 r = mat2(vec2(0.80, -0.60), vec2(0.60, 0.80));
	for (int i = 0; i < 3; i++) {
		if (i >= fbm_octaves) break;
		v += a * noise(p);
		p = r * p * 2.08;
		a *= 0.5;
	}
	return v;
}

void fragment() {
	vec2 p = (UV - vec2(0.5)) * 2.0;
	float r = length(p);
	float radial = smoothstep(1.0, 0.14, r);

	vec2 seed_v = vec2(seed_offset * 0.43, seed_offset * 0.29);
	float n1 = fbm(p * 3.8 + seed_v);
	float n2 = fbm(p * 7.2 - seed_v + vec2(TIME * 0.12, -TIME * 0.08));

	// Molten coal fracture veins pulsing organically at 1.4 Hz + 2.9 Hz
	float veins = pow(clamp(1.0 - abs(n1 * 2.0 - 1.0), 0.0, 1.0), 2.2);
	float coals = smoothstep(0.28, 0.88, veins * 0.78 + n2 * 0.42);
	float pulse = 0.78 + 0.14 * sin(TIME * 1.4 * 6.28318 + seed_offset) + 0.08 * cos(TIME * 2.9 * 6.28318 + seed_offset * 1.7 + n1 * 4.0);

	float core_hot = pow(clamp(coals * radial, 0.0, 1.0), 1.9);
	vec3 col = mix(coal_color.rgb, hot_color.rgb, smoothstep(0.25, 0.85, core_hot));

	ALBEDO = col * intensity * pulse * (0.45 + 0.85 * core_hot);
	ALPHA = clamp(radial * (0.35 + 0.65 * coals), 0.0, 1.0);
}
