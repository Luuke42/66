shader_type spatial;
render_mode blend_add, depth_draw_never, cull_disabled, unshaded;
// Order 66 (v1.30.0 W2) — Episode III Jedi Temple Hologram Projection Shader.
// Animated scanlines, Fresnel edge luminosity, Force-spin energy shimmer, and
// lightsaber-slash electromagnetic glitch flicker for Map Room Star-Map & Recall Beacon.

uniform vec4 holo_color : source_color = vec4(0.24, 0.80, 1.0, 1.0);
uniform vec4 core_color : source_color = vec4(0.84, 0.96, 1.0, 1.0);
uniform float emission_boost : hint_range(0.5, 10.0) = 3.2;
uniform float scanline_density : hint_range(8.0, 160.0) = 58.0;
uniform float scanline_speed : hint_range(0.0, 12.0) = 2.6;
uniform float glitch_intensity : hint_range(0.0, 1.0) = 0.0;
uniform float spin_boost : hint_range(0.0, 1.0) = 0.0;
uniform float opacity : hint_range(0.05, 1.0) = 0.76;

varying vec3 v_world_pos;

float hash11(float p) {
	p = fract(p * 0.1031);
	p *= p + 33.33;
	p *= p + p;
	return fract(p);
}

void vertex() {
	vec3 wp = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	if (glitch_intensity > 0.01) {
		float band = floor(wp.y * 14.0 + TIME * 28.0);
		float jitter = (hash11(band) - 0.5) * 0.085 * glitch_intensity;
		VERTEX.x += jitter;
		VERTEX.z -= jitter * 0.7;
	}
	v_world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	float fresnel = pow(1.0 - abs(dot(normalize(NORMAL), normalize(VIEW))), 1.75);
	float scan = 0.64 + 0.36 * sin(v_world_pos.y * scanline_density - TIME * scanline_speed * 6.283);
	float pulse = 0.90 + 0.10 * sin(TIME * 4.5 + v_world_pos.y * 5.0);
	float glitch_drop = 1.0;
	if (glitch_intensity > 0.01) {
		float g_step = hash11(floor(TIME * 32.0) + floor(v_world_pos.y * 9.0));
		glitch_drop = mix(1.0, step(0.32, g_step) * 1.55, glitch_intensity);
	}
	vec3 col = mix(holo_color.rgb, core_color.rgb, clamp(fresnel * 0.75 + spin_boost * 0.35, 0.0, 1.0));
	float energy = emission_boost * (1.0 + spin_boost * 0.55) * scan * pulse * glitch_drop;
	ALBEDO = col * energy;
	ALPHA = clamp((0.36 + 0.64 * fresnel) * scan * opacity * glitch_drop, 0.0, 1.0);
}
