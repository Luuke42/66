shader_type spatial;
render_mode cull_disabled, shadows_disabled, depth_draw_never, blend_mix;

// Physical cooling molten lightsaber burn mark shader (world stone/metal & Clone Trooper plastoid armor).
// UV.x in [0, 1] across cut width (0.5 = molten core groove), UV.y in [0, 1] along cut length.
// Cools organically from 3000K white-hot incandescent -> 1800K molten orange -> 900K crimson ember -> dark charred slag.
uniform vec4 blade_color : source_color = vec4(0.18, 0.56, 1.0, 1.0);
uniform float burn_age : hint_range(0.0, 20.0) = 0.0;
uniform float glow_duration : hint_range(0.5, 8.0) = 3.5;
uniform float total_lifetime : hint_range(2.0, 25.0) = 12.0;
uniform float seed : hint_range(0.0, 100.0) = 1.0;
uniform float surface_bias : hint_range(0.0, 0.03) = 0.008;

float hash21(vec2 p) {
	p = fract(p * vec2(127.34, 311.77) + vec2(seed * 13.7, seed * 7.3));
	p += dot(p, p + 34.23);
	return fract(p.x * p.y);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	float a = hash21(i);
	float b = hash21(i + vec2(1.0, 0.0));
	float c = hash21(i + vec2(0.0, 1.0));
	float d = hash21(i + vec2(1.0, 1.0));
	return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}

float fbm(vec2 p) {
	float v = 0.0;
	float a = 0.55;
	for (int i = 0; i < 3; i++) {
		v += a * vnoise(p);
		p *= 2.15;
		a *= 0.48;
	}
	return v;
}

void vertex() {
	VERTEX += NORMAL * surface_bias;
}

void fragment() {
	vec2 p = UV * 2.0 - vec2(1.0);

	// Organic molten slag micro-warping along the cut edge
	float n_edge = fbm(vec2(p.y * 5.2 + seed, p.x * 4.0));
	float n_slag = fbm(vec2(p.y * 11.5 - seed * 0.7, p.x * 13.0));
	float warp = (n_edge - 0.5) * 0.28;

	// Bold tapered saber cut profile: thick dark carbonized soot rim + glowing molten magma trench + razor white-hot slit
	float len_profile = clamp(1.0 - pow(abs(p.y), 2.3), 0.0, 1.0);
	float half_width = mix(0.18, 0.84, sqrt(len_profile));
	float dist_x = abs(p.x + warp * 0.42) / max(half_width, 0.06);
	float dist_len = abs(p.y);

	float radial = max(dist_x, smoothstep(0.82, 1.02, dist_len));
	float char_mask = 1.0 - smoothstep(0.68, 1.02, radial + (n_edge - 0.5) * 0.18);
	float core_mask = 1.0 - smoothstep(0.16, 0.64, dist_x + (n_slag - 0.5) * 0.18);
	core_mask *= smoothstep(0.98, 0.78, dist_len);
	float slit_mask = 1.0 - smoothstep(0.05, 0.26, dist_x + (n_slag - 0.5) * 0.10);
	slit_mask *= smoothstep(0.95, 0.76, dist_len);

	// Physical thermal cooling: charred outer edge cools faster while central molten trench stays blazing hot
	float base_heat = clamp(1.0 - (burn_age / max(glow_duration, 0.25)), 0.0, 1.0);
	float edge_cool_penalty = clamp(dist_x * 0.52 + (1.0 - n_slag) * 0.20, 0.0, 0.70);
	float local_heat = clamp(pow(base_heat, 0.82) * 1.18 - edge_cool_penalty * (1.0 - base_heat * 0.42), 0.0, 1.0);
	float ember_pulse = 0.90 + 0.10 * sin(TIME * 7.5 + n_slag * 14.0 + seed);
	float heat = clamp(local_heat * core_mask * ember_pulse, 0.0, 1.0);

	// AgX-calibrated molten blackbody ramp: Dark Soot -> Deep Magma Crimson -> Fiery Molten Orange -> Thin Incandescent Slit
	vec3 col_red = vec3(0.92, 0.04, 0.005);
	vec3 col_orange = vec3(1.0, 0.28, 0.015);
	vec3 col_white = vec3(1.0, 0.86, 0.48);
	vec3 blackbody = mix(col_red, col_orange, smoothstep(0.08, 0.62, heat));
	blackbody = mix(blackbody, col_white, smoothstep(0.55, 0.95, slit_mask * base_heat));

	// Subtle crystal-color thermal glint during the first 0.45 s after blade contact
	float blade_flash = clamp(1.0 - burn_age / 0.45, 0.0, 1.0);
	vec3 thermal_col = mix(blackbody, blade_color.rgb * 0.95 + vec3(0.15), blade_flash * 0.18 * (1.0 - slit_mask));

	// Deep soot-black carbonized scorch rim (vivid contrast on white 501st Clone armor & Temple stone!)
	vec3 char_albedo = mix(vec3(0.008, 0.007, 0.008), vec3(0.028, 0.024, 0.022), n_slag);

	float life_fade = 1.0 - smoothstep(total_lifetime * 0.78, total_lifetime, burn_age);

	ALBEDO = char_albedo;
	ROUGHNESS = mix(0.95, 0.36, core_mask * 0.60);
	METALLIC = 0.04;
	EMISSION = thermal_col * pow(heat, 1.12) * (4.1 + slit_mask * 2.2 + blade_flash * 1.4) * life_fade;
	ALPHA = clamp(max(char_mask * 0.97, heat) * life_fade, 0.0, 1.0);
}
