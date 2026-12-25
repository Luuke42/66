shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_disabled, specular_schlick_ggx;

// Order 66: Fall of the Temple -- Triple-A Animated Temple Fountain Water Shader
// Compatible with both Godot 4.8 Forward+ (PC) and Mobile (Quest 3) renderers.
// Zero screen/depth texture grabs so MSAA and mobile tile-based GPUs stay fast.
//
// Modes:
//   cascade_mode = false -> Pool & catch-bowl water: dual-scrolling procedural FBM
//                           ripples, concentric impact rings, Fresnel grazing sky
//                           reflection, and luminous underwater aqua caustics.
//   cascade_mode = true  -> Arching jets & waterfall curtains (UV.y = 0 at top lip,
//                           UV.y = 1 at bottom splash): fast downward-scrolling
//                           frothy streaks, lacy foam mist, and specular droplets.

uniform bool cascade_mode = false;
uniform float cascade_flow : hint_range(0.2, 5.0) = 1.85;

uniform vec4 deep_color : source_color = vec4(0.018, 0.125, 0.175, 0.86);
uniform vec4 shallow_color : source_color = vec4(0.055, 0.345, 0.430, 0.74);
uniform vec4 foam_color : source_color = vec4(0.86, 0.96, 1.00, 0.95);
uniform vec4 sky_reflect_color : source_color = vec4(0.30, 0.56, 0.74, 1.0);
uniform vec4 caustic_color : source_color = vec4(0.14, 0.74, 0.86, 1.0);

uniform float ripple_scale : hint_range(1.0, 24.0) = 6.5;
uniform float ripple_speed : hint_range(0.1, 4.0) = 0.62;
uniform float normal_strength : hint_range(0.0, 2.5) = 0.68;
uniform float ring_frequency : hint_range(4.0, 48.0) = 20.0;
uniform float ring_strength : hint_range(0.0, 1.5) = 0.46;
uniform float impact_ring_radius : hint_range(0.0, 1.0) = 0.54;
uniform float caustic_strength : hint_range(0.0, 2.0) = 0.42;
uniform float water_roughness : hint_range(0.01, 0.35) = 0.05;
uniform float water_specular : hint_range(0.0, 1.0) = 0.78;
uniform float fresnel_power : hint_range(1.0, 6.0) = 3.6;

varying vec3 v_world_pos;

float hash21(vec2 p) {
	p = fract(p * vec2(123.34, 456.21));
	p += dot(p, p + 45.32);
	return fract(p.x * p.y);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	float a = hash21(i);
	float b = hash21(i + vec2(1.0, 0.0));
	float c = hash21(i + vec2(0.0, 1.0));
	float d = hash21(i + vec2(1.0, 1.0));
	return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

float fbm2(vec2 p) {
	float v = vnoise(p) * 0.64;
	v += vnoise(p * 2.07 + vec2(17.3, 9.1)) * 0.36;
	return v;
}

float pool_height(vec2 wp, vec2 c_uv, float t) {
	vec2 uv_a = wp * (ripple_scale * 0.28) + vec2(t * 0.36, -t * 0.24);
	vec2 uv_b = wp * (ripple_scale * 0.46) + vec2(-t * 0.29, t * 0.41) + vec2(11.4, 5.7);
	float h_fbm = (fbm2(uv_a) - 0.5) * 0.62 + (fbm2(uv_b) - 0.5) * 0.38;

	// Concentric ripples radiating outward from center & jet splash impact ring
	float r = length(c_uv);
	float ring_c = sin(r * ring_frequency - t * 4.6) * exp(-r * 1.85);
	float d_imp = abs(r - impact_ring_radius);
	float ring_imp = sin(d_imp * (ring_frequency * 1.35) - t * 6.2) * exp(-d_imp * 7.5);
	return h_fbm + (ring_c * 0.55 + ring_imp * 0.45) * ring_strength * 0.35;
}

void vertex() {
	v_world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	vec3 n_view = normalize(NORMAL);
	vec3 v_dir = normalize(VIEW);
	float ndv = clamp(abs(dot(n_view, v_dir)), 0.0, 1.0);
	float fresnel = pow(1.0 - ndv, fresnel_power);

	if (!cascade_mode) {
		// ---- POOL / REFLECTION BASIN MODE ----
		float t = TIME * ripple_speed;
		vec2 c_uv = (UV - vec2(0.5)) * 2.0;
		float r = clamp(length(c_uv), 0.0, 1.25);

		// Finite-difference ripple gradient for crisp tangent-space normal perturbation
		float eps = 0.035;
		float h0 = pool_height(v_world_pos.xz, c_uv, t);
		float hx = pool_height(v_world_pos.xz + vec2(eps, 0.0), c_uv + vec2(eps * 0.25, 0.0), t);
		float hy = pool_height(v_world_pos.xz + vec2(0.0, eps), c_uv + vec2(0.0, eps * 0.25), t);
		vec2 grad = vec2(hx - h0, hy - h0) / eps;
		vec3 n_ts = normalize(vec3(-grad.x * 0.55, -grad.y * 0.55, 1.0));
		NORMAL_MAP = n_ts * 0.5 + 0.5;
		NORMAL_MAP_DEPTH = normal_strength;

		// Dual-layer animated underwater caustic web
		vec2 ca = v_world_pos.xz * (ripple_scale * 0.34) + vec2(t * 0.31, t * 0.22);
		vec2 cb = v_world_pos.xz * (ripple_scale * 0.42) + vec2(-t * 0.27, t * 0.35) + vec2(6.2, 13.8);
		float rid_a = 1.0 - abs(vnoise(ca) * 2.0 - 1.0);
		float rid_b = 1.0 - abs(vnoise(cb) * 2.0 - 1.0);
		float caustic = pow(clamp(rid_a * rid_b, 0.0, 1.0), 2.4) * 2.2;

		// Subtle aerated foam ring where waterfall jets splash into the pool + rim edge
		float splash_band = exp(-pow((r - impact_ring_radius) / 0.085, 2.0));
		float foam_noise = fbm2(v_world_pos.xz * 2.4 + vec2(t * 0.6, -t * 0.5));
		float splash_foam = smoothstep(0.32, 0.78, splash_band * (0.55 + foam_noise * 0.85)) * 0.58;
		float rim_foam = smoothstep(0.84, 1.02, r) * smoothstep(0.42, 0.78, foam_noise) * 0.35;
		float foam = clamp(splash_foam + rim_foam, 0.0, 0.85);

		// Depth & Fresnel color composition
		float shallow_fac = clamp(smoothstep(0.18, 0.96, r) * 0.55 + (1.0 - smoothstep(0.0, 0.36, r)) * 0.45, 0.0, 1.0);
		vec3 base_col = mix(deep_color.rgb, shallow_color.rgb, shallow_fac);
		base_col = mix(base_col, sky_reflect_color.rgb, fresnel * 0.52);
		base_col = mix(base_col, foam_color.rgb, foam);

		ALBEDO = base_col;
		ROUGHNESS = mix(water_roughness, 0.28, foam);
		SPECULAR = water_specular;
		METALLIC = 0.06;
		EMISSION = caustic_color.rgb * (0.14 + caustic * caustic_strength)
			+ foam_color.rgb * (foam * 0.20)
			+ sky_reflect_color.rgb * (fresnel * 0.10);
		ALPHA = clamp(mix(deep_color.a, 0.96, fresnel * 0.55 + foam * 0.40), 0.62, 0.97);
	} else {
		// ---- CASCADE / FALLING WATERFALL CURTAIN & ARCHING JET MODE ----
		float flow = TIME * cascade_flow;
		vec2 st_a = vec2(UV.x * 10.0, UV.y * 2.4 - flow);
		vec2 st_b = vec2(UV.x * 19.0 + 4.3, UV.y * 4.4 - flow * 1.42);
		float n_a = fbm2(st_a);
		float n_b = vnoise(st_b);
		float streaks = n_a * 0.62 + n_b * 0.38;

		// Crisp downward-flowing ripple normal along cascade curtain/jet
		float eps_u = 0.04;
		float s_u = fbm2(st_a + vec2(eps_u * 6.0, 0.0));
		float s_v = fbm2(st_a + vec2(0.0, eps_u * 3.0));
		vec3 n_ts = normalize(vec3(-(s_u - n_a) * 2.2, -(s_v - n_a) * 1.8, 1.0));
		NORMAL_MAP = n_ts * 0.5 + 0.5;
		NORMAL_MAP_DEPTH = normal_strength * 0.95;

		// Top spill crest aeration + bottom splash mist + lacy mid-fall foam filaments
		float top_crest = smoothstep(0.16, 0.0, UV.y) * 0.55;
		float bot_mist = smoothstep(0.74, 1.0, UV.y) * 0.72;
		float lacy_foam = smoothstep(0.46, 0.78, streaks);
		float foam = clamp(lacy_foam * 0.78 + top_crest + bot_mist, 0.0, 1.0);

		// Glittering specular water droplets streaming down
		float droplet_n = vnoise(vec2(UV.x * 28.0 + 1.9, UV.y * 14.0 - flow * 2.15));
		float sparkle = pow(clamp(droplet_n, 0.0, 1.0), 5.5) * 1.45;

		vec3 water_tint = mix(shallow_color.rgb, foam_color.rgb, clamp(foam * 0.82 + fresnel * 0.30, 0.0, 1.0));
		ALBEDO = water_tint;
		ROUGHNESS = mix(0.04, 0.24, foam * 0.75);
		SPECULAR = 0.86;
		METALLIC = 0.04;
		EMISSION = mix(caustic_color.rgb, foam_color.rgb, foam) * (0.28 + foam * 0.34 + sparkle * 0.65);

		// Translucent water sheet with lacy streak density and soft bottom-splash feathering
		float sheet_alpha = mix(0.34, 0.88, clamp(lacy_foam * 0.68 + top_crest * 0.5 + bot_mist * 0.45 + fresnel * 0.28, 0.0, 1.0));
		ALPHA = clamp(sheet_alpha, 0.24, 0.92);
	}
}
