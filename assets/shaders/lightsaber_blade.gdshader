shader_type spatial;
render_mode unshaded, cull_back, shadows_disabled, blend_mix, depth_draw_never;

// Film-reference 3-layer volumetric lightsaber plasma shader calibrated for AgX tonemapping
// (Episode III / Battlefront II / Jedi: Survivor).
// Calibrated at AgX's peak-chroma sweet spot (~1.35..1.65 sheath / 2.65 pure-white core) so
// Red stays blazing Sith Crimson, Blue stays electric Cobalt, Green stays vivid Emerald, and
// Purple stays deep Mace Windu Violet — without bloom-whiteout or pastel AgX shift!
uniform vec4 blade_color : source_color = vec4(0.18, 0.56, 1.0, 1.0);
uniform int layer_mode : hint_range(0, 2) = 0;
uniform float core_intensity : hint_range(0.0, 24.0) = 2.65;
uniform float edge_intensity : hint_range(0.0, 14.0) = 1.55;
uniform float flicker_speed : hint_range(0.0, 60.0) = 32.0;
uniform float flicker_amount : hint_range(0.0, 0.35) = 0.055;
uniform float ignition : hint_range(0.0, 1.0) = 1.0;
uniform float emissive_boost : hint_range(0.0, 4.0) = 1.0;
uniform float unstable_amount : hint_range(0.0, 1.0) = 0.0;
uniform float high_rep_boost : hint_range(0.0, 1.0) = 0.0;

varying float v_crackle;
varying float v_height;

void vertex() {
	v_crackle = 0.0;
	v_height = clamp(UV.y, 0.0, 1.0);
	float env = smoothstep(0.015, 0.12, v_height) * smoothstep(0.995, 0.88, v_height);
	if (unstable_amount > 0.005) {
		float w1 = sin(v_height * 60.0 - TIME * 48.0 + VERTEX.x * 110.0);
		float w2 = cos(v_height * 128.0 + TIME * 74.0 - VERTEX.z * 122.0);
		float w3 = sin(v_height * 245.0 - TIME * 102.0 + UV.x * 12.56);
		float spike = pow(max(0.0, w1 * 0.50 + w2 * 0.34 + w3 * 0.16), 2.0);
		float layer_scale = (layer_mode == 0) ? 0.55 : ((layer_mode == 1) ? 1.25 : 1.75);
		float disp = (w1 * 0.32 + w2 * 0.25 + spike * 1.40) * 0.0064 * layer_scale * unstable_amount * env;
		VERTEX += NORMAL * disp;
		v_crackle = clamp(spike * 1.45 + abs(w2) * 0.45, 0.0, 1.8);
	} else if (layer_mode >= 1) {
		float micro = sin(v_height * 42.0 - TIME * 28.0 + UV.x * 6.28318) * 0.00055 * env;
		VERTEX += NORMAL * micro;
	}
}

void fragment() {
	vec3 n = normalize(NORMAL);
	vec3 v = normalize(VIEW);
	float view_dot = clamp(abs(dot(n, v)), 0.0, 1.0);

	// Fast upward-flowing plasma current (emitter -> tip)
	float flow_a = sin(v_height * 26.0 - TIME * 22.0 + UV.x * 6.28318);
	float flow_b = cos(v_height * 58.0 - TIME * 37.0 - UV.x * 12.566);
	float plasma_flow = 1.0 + (flow_a * 0.65 + flow_b * 0.35) * (0.05 + unstable_amount * 0.20);

	float pulse = 1.0
		+ sin(TIME * flicker_speed + v_height * 16.0) * flicker_amount
		+ cos(TIME * (flicker_speed * 1.79) - v_height * 34.0) * (flicker_amount * 0.48);

	float crackle_wave = 0.5 + 0.5 * sin(v_height * 96.0 - TIME * 62.0 + cos(v_height * 176.0 + TIME * 43.0) * 2.3);
	float unstable_surge = 1.0 + unstable_amount * (crackle_wave * 0.45 + v_crackle * 0.35 - 0.14);
	float hr_mul = mix(1.0, 1.14, high_rep_boost);

	float emitter_flare = exp(-v_height * 16.0) * (0.38 + 0.22 * unstable_amount);
	float axial_env = smoothstep(0.0, 0.018, v_height) * smoothstep(1.0, 0.968, v_height);

	// Normalize pure deeply-saturated crystal chroma so AgX renders vivid Star Wars hues (never salmon-pink or powder-blue!)
	vec3 raw_c = max(blade_color.rgb, vec3(0.0003));
	vec3 deep_c = pow(raw_c, vec3(1.90));
	float peak_c = max(max(deep_c.r, deep_c.g), max(deep_c.b, 0.001));
	vec3 pure_chroma = deep_c / peak_c;
	vec3 hot_white = mix(vec3(1.0, 0.995, 0.99), pure_chroma * 0.18 + vec3(0.84), 0.12);

	vec3 out_col = vec3(0.0);
	float out_alpha = 0.0;

	if (layer_mode == 0) {
		// Layer 0: Razor-crisp incandescent pure-white core tightly rimmed by deep crystal chroma
		float core_mask = smoothstep(mix(0.48, 0.40, unstable_amount * 0.6), 0.78, view_dot);
		float edge_mask = smoothstep(0.10, 0.55, view_dot);
		vec3 white_core = hot_white * core_intensity * hr_mul * (1.0 + emitter_flare * 0.25);
		vec3 inner_edge = pure_chroma * edge_intensity * 1.15;
		out_col = mix(inner_edge, white_core, core_mask) * pulse * plasma_flow * unstable_surge * emissive_boost;
		out_alpha = clamp(edge_mask * axial_env * ignition, 0.0, 1.0);
	} else if (layer_mode == 1) {
		// Layer 1: Dense, deeply saturated chromatic plasma sheath hugging the white core
		float sheath = pow(view_dot, mix(1.55, 1.30, unstable_amount));
		vec3 sheath_col = pure_chroma * edge_intensity * (1.0 + emitter_flare * 0.26);
		out_col = sheath_col * pulse * plasma_flow * unstable_surge * hr_mul * emissive_boost;
		out_alpha = clamp(sheath * 0.88 * axial_env * ignition, 0.0, 0.94);
	} else {
		// Layer 2: Wide feathered exponential-Fresnel optical bloom corona (vivid crystal glow, ZERO hard edge)
		float halo = pow(view_dot, mix(2.75, 2.25, unstable_amount));
		float halo_tip = smoothstep(0.0, 0.042, v_height) * smoothstep(1.0, 0.90, v_height);
		vec3 halo_col = pure_chroma * edge_intensity * (1.0 + emitter_flare * 0.35);
		out_col = halo_col * pulse * unstable_surge * hr_mul * emissive_boost;
		out_alpha = clamp(halo * 0.64 * halo_tip * ignition, 0.0, 0.78);
	}

	ALBEDO = out_col;
	ALPHA = out_alpha;
}
