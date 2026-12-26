shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled;

// Cinema-grade white-hot inner plasma core + rich saturated Fresnel halo tuned for AgX tonemapping.
// Supports Standard, Kylo Ren Cracked-Kyber Unstable Plasma, and High Republic Pure blade styles.
uniform vec4 blade_color : source_color = vec4(0.18, 0.55, 1.0, 1.0);
uniform float core_intensity : hint_range(1.0, 20.0) = 9.5;
uniform float edge_intensity : hint_range(1.0, 12.0) = 4.6;
uniform float flicker_speed : hint_range(0.0, 60.0) = 28.0;
uniform float flicker_amount : hint_range(0.0, 0.3) = 0.055;
uniform float ignition : hint_range(0.0, 1.0) = 1.0;
// Transient emissive multiplier (1-frame x1.5 flash on VR hit confirms / clashes; 1.0 = neutral).
uniform float emissive_boost : hint_range(0.0, 4.0) = 1.0;
// 0.0 = calm standard plasma, 1.0 = Kylo Ren volatile jagged cracked-kyber plasma.
uniform float unstable_amount : hint_range(0.0, 1.0) = 0.0;
// 0.0 = standard, 1.0 = High Republic razor-pure high-intensity plasma core.
uniform float high_rep_boost : hint_range(0.0, 1.0) = 0.0;

varying float v_crackle;

void vertex() {
	v_crackle = 0.0;
	if (unstable_amount > 0.005) {
		float env = smoothstep(0.02, 0.14, UV.y) * smoothstep(0.99, 0.87, UV.y);
		float w1 = sin(UV.y * 54.0 - TIME * 42.0 + VERTEX.x * 95.0);
		float w2 = cos(UV.y * 118.0 + TIME * 67.0 - VERTEX.z * 110.0);
		float w3 = sin(UV.y * 230.0 - TIME * 93.0);
		float spike = pow(max(0.0, w1 * 0.52 + w2 * 0.33 + w3 * 0.15), 2.0);
		float disp = (w1 * 0.32 + w2 * 0.24 + spike * 0.95) * 0.0052 * unstable_amount * env;
		VERTEX += NORMAL * disp;
		v_crackle = clamp(spike * 1.25 + abs(w2) * 0.38, 0.0, 1.5);
	}
}

void fragment() {
	float view_dot = abs(dot(normalize(NORMAL), normalize(VIEW)));
	float core_lo = mix(0.72, 0.63, unstable_amount * 0.72) + high_rep_boost * 0.03;
	float core = smoothstep(core_lo, 0.95, view_dot);
	float rim = smoothstep(0.04, mix(0.80, 0.70, unstable_amount * 0.5), view_dot);
	float pulse = 1.0 + sin(TIME * flicker_speed + UV.y * 18.0) * flicker_amount
	                  + cos(TIME * (flicker_speed * 1.73) - UV.y * 31.0) * (flicker_amount * 0.5);
	float crackle_wave = 0.5 + 0.5 * sin(UV.y * 94.0 - TIME * 58.0 + cos(UV.y * 172.0 + TIME * 41.0) * 2.2);
	float unstable_surge = 1.0 + unstable_amount * (crackle_wave * 0.44 + v_crackle * 0.36 - 0.16);
	float hr_mul = mix(1.0, 1.18, high_rep_boost);
	vec3 white_core = vec3(1.0, 0.99, 0.98) * core_intensity * hr_mul;
	vec3 color_halo = blade_color.rgb * edge_intensity * mix(1.0, 1.24, unstable_amount);
	vec3 col = mix(color_halo, white_core, core * step(0.01, core_intensity)) * pulse * unstable_surge * emissive_boost;
	float tip_fade = smoothstep(0.0, 0.035, UV.y) * smoothstep(1.0, 0.945, UV.y);
	ALBEDO = col;
	ALPHA = clamp(rim * tip_fade * ignition, 0.0, 1.0);
}
