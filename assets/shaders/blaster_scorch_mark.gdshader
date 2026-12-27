shader_type spatial;
render_mode cull_disabled, shadows_disabled, depth_draw_never, blend_mix;

// Battlefront II (2017) circular blaster carbon scorch decal with cooling incandescent core.
// Stamps cleanly onto Temple marble walls, pillars, floors, and props with zero Z-fighting.
uniform vec4 bolt_color : source_color = vec4(0.32, 0.72, 1.0, 1.0);
uniform float burn_age : hint_range(0.0, 25.0) = 0.0;
uniform float glow_duration : hint_range(0.3, 6.0) = 2.2;
uniform float total_lifetime : hint_range(3.0, 30.0) = 15.0;
uniform float seed : hint_range(0.0, 100.0) = 1.0;
uniform float surface_bias : hint_range(0.0, 0.025) = 0.006;

float hash21(vec2 p) {
	p = fract(p * vec2(127.34, 311.77) + vec2(seed * 11.3, seed * 17.9));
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
		p *= 2.18;
		a *= 0.48;
	}
	return v;
}

void vertex() {
	VERTEX += NORMAL * surface_bias;
}

void fragment() {
	vec2 p = UV * 2.0 - vec2(1.0);
	float r = length(p);
	float ang = atan(p.y, p.x);

	// Organic radial plasma splash rays & soot feathering (never a sterile circle)
	float rays = fbm(vec2(cos(ang) * 2.4 + seed, sin(ang) * 2.4 - seed * 0.6));
	float grain = fbm(p * 6.5 + vec2(seed * 0.4, -seed * 0.3));
	float warped_r = r + (rays - 0.5) * 0.24 + (grain - 0.5) * 0.08;

	// Outer carbon soot halo + crisp dark blast pit + hot inner crater core
	float soot_mask = 1.0 - smoothstep(0.42, 0.96, warped_r);
	float pit_mask = 1.0 - smoothstep(0.18, 0.48, warped_r);
	float core_mask = 1.0 - smoothstep(0.04, 0.34, r + (grain - 0.5) * 0.12);

	// Cooling curve: brief cyan-white plasma flash (0..0.28s) -> orange molten crater -> dark soot
	float heat_t = clamp(1.0 - (burn_age / max(glow_duration, 0.25)), 0.0, 1.0);
	float plasma_flash = clamp(1.0 - (burn_age / 0.28), 0.0, 1.0);
	float ember_heat = pow(heat_t, 1.25) * core_mask * (0.85 + 0.15 * grain);

	vec3 col_crimson = vec3(0.88, 0.08, 0.01);
	vec3 col_orange = vec3(1.0, 0.38, 0.04);
	vec3 col_hot = vec3(1.0, 0.90, 0.65);
	vec3 ember_rgb = mix(col_crimson, col_orange, smoothstep(0.08, 0.58, ember_heat));
	ember_rgb = mix(ember_rgb, col_hot, smoothstep(0.62, 0.95, ember_heat));
	ember_rgb = mix(ember_rgb, bolt_color.rgb * 1.1 + vec3(0.25), plasma_flash * 0.65);

	vec3 soot_col = mix(vec3(0.014, 0.013, 0.015), vec3(0.042, 0.036, 0.032), grain);
	float life_fade = 1.0 - smoothstep(total_lifetime * 0.78, total_lifetime, burn_age);

	ALBEDO = mix(soot_col, vec3(0.005, 0.004, 0.005), pit_mask * 0.8);
	ROUGHNESS = mix(0.94, 0.48, pit_mask * 0.5);
	METALLIC = 0.04;
	EMISSION = ember_rgb * (ember_heat * 3.8 + plasma_flash * core_mask * 4.5) * life_fade;
	ALPHA = clamp(max(soot_mask * 0.90, ember_heat) * life_fade, 0.0, 1.0);
}
