shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled, blend_mix, depth_draw_never;

// Cinema lightsaber motion-blur plasma ribbon shader (v2.0.0 AAA Upgrade).
// UV.x: 0.0 = oldest trailing edge -> 1.0 = live blade leading edge.
// UV.y: 0.0 = emitter root -> 1.0 = blade tip.
// Supports incandescent cut-arc impact_flash, Precision Evade counter cyan-white sheen,
// swing_energy plasma modulation, and true pitch-black crackling Mandalorian Darksaber void ribbon!
uniform vec4 blade_color : source_color = vec4(0.18, 0.56, 1.0, 1.0);
uniform float intensity : hint_range(0.5, 10.0) = 3.8;
uniform float unstable_amount : hint_range(0.0, 1.0) = 0.0;
uniform float impact_flash : hint_range(0.0, 1.0) = 0.0;
uniform float is_darksaber : hint_range(0.0, 1.0) = 0.0;
uniform float evade_tint_mix : hint_range(0.0, 1.0) = 0.0;
uniform float swing_energy : hint_range(0.5, 3.0) = 1.0;

float ds_hash(vec2 p) {
	p = fract(p * vec2(127.31, 311.73));
	p += dot(p, p + 41.27);
	return fract(p.x * p.y);
}

float ds_noise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	float a = ds_hash(i);
	float b = ds_hash(i + vec2(1.0, 0.0));
	float c = ds_hash(i + vec2(0.0, 1.0));
	float d = ds_hash(i + vec2(1.0, 1.0));
	return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}

void fragment() {
	float lead = clamp(UV.x, 0.0, 1.0);
	float span = clamp(UV.y, 0.0, 1.0);
	float energy_pos = clamp((swing_energy - 1.0) / 1.5, 0.0, 1.0);
	float energy_gain = clamp(1.0 + (swing_energy - 1.0) * 0.24, 0.72, 1.48);

	// Sweeping plasma streaks aligned along the swing arc (turbulence & brightness scale cleanly with swing_energy)
	float streak_freq = 32.0 + energy_pos * 14.0;
	float streak_speed = 28.0 + energy_pos * 16.0;
	float streak = 0.84 + (0.16 + energy_pos * 0.08) * sin(span * streak_freq - TIME * streak_speed + lead * (9.0 + energy_pos * 5.0));
	float turb_wave = 1.0 + energy_pos * 0.14 * cos(span * 54.0 + TIME * 42.0 - lead * 18.0);
	float crackle = 1.0;
	float eff_unstable = clamp(unstable_amount + energy_pos * 0.16 + evade_tint_mix * 0.12, 0.0, 1.0);
	if (eff_unstable > 0.01) {
		float c = sin(span * 92.0 - TIME * 64.0) * cos(lead * 44.0 + TIME * 42.0);
		crackle = 1.0 + eff_unstable * (c * 0.45 + 0.18);
	}

	// Soft emitter & tip envelope so ribbon edges never look like razor triangles
	float edge_fade = smoothstep(0.0, 0.14, span) * smoothstep(1.0, 0.92, span);
	float tail_fade = pow(max(lead, 0.0001), mix(1.65, 1.35, clamp(energy_pos * 0.65 + evade_tint_mix * 0.35, 0.0, 1.0)));

	// Standard Kyber plasma fan + Precision Evade electric cyan-white sheen + incandescent white-gold impact cut-arc flare
	float white_lead = smoothstep(mix(0.74, 0.56, max(impact_flash, evade_tint_mix * 0.55)), 0.985, lead);
	vec3 evade_cyan = vec3(0.32, 0.92, 1.0);
	vec3 evade_core = vec3(0.92, 0.99, 1.0);
	vec3 deep_col = pow(max(blade_color.rgb, vec3(0.001)), vec3(1.12));
	deep_col = mix(deep_col, evade_cyan, evade_tint_mix * (0.70 + 0.20 * smoothstep(0.25, 0.95, lead)));
	vec3 hot_white = mix(vec3(1.0, 0.99, 0.98), blade_color.rgb, 0.18);
	hot_white = mix(hot_white, evade_core, evade_tint_mix * 0.85);
	vec3 impact_gold = vec3(1.0, 0.92, 0.66);
	vec3 std_base = mix(deep_col, hot_white, white_lead * 0.85);
	float flash_arc = impact_flash * (0.45 + 0.55 * smoothstep(0.35, 0.96, lead));
	std_base = mix(std_base, impact_gold, clamp(flash_arc * 0.72, 0.0, 0.82));
	vec3 std_col = std_base * intensity * energy_gain * (1.0 + impact_flash * 1.05 + evade_tint_mix * 0.22) * streak * turb_wave * crackle;
	float std_alpha = clamp(tail_fade * edge_fade * COLOR.a * (0.86 + 0.12 * max(impact_flash, evade_tint_mix * 0.75)), 0.0, 0.96);

	// Mandalorian Darksaber obsidian void ribbon rimmed in razor crackling pure-white plasma arcs
	vec3 final_col = std_col;
	float final_alpha = std_alpha;
	if (is_darksaber > 0.01) {
		float t_fast = TIME * (18.0 + energy_pos * 7.0);
		float n1 = ds_noise(vec2(lead * 16.0 - t_fast * 0.45, span * 26.0 - t_fast));
		float n2 = ds_noise(vec2(lead * 28.0 + t_fast * 0.65, span * 48.0 + t_fast * 1.2));
		float bolt_a = pow(max(clamp(1.0 - abs(n1 * 2.0 - 1.0), 0.0, 1.0), 0.0001), 11.0);
		float bolt_b = pow(max(clamp(1.0 - abs(n2 * 2.0 - 1.0), 0.0, 1.0), 0.0001), 14.0);

		float lead_edge = smoothstep(0.84, 0.985, lead);
		float rim_span = smoothstep(0.18, 0.06, span) + smoothstep(0.82, 0.94, span);
		float crackle_vein = clamp((bolt_a * 1.25 + bolt_b * 1.1) * (0.35 + 0.65 * smoothstep(0.25, 0.95, lead)), 0.0, 1.0);
		float white_rim = clamp(max(lead_edge, rim_span * 0.72 * smoothstep(0.30, 0.92, lead)) + crackle_vein * (0.72 + 0.45 * impact_flash + 0.24 * energy_pos), 0.0, 1.0);
		white_rim = smoothstep(0.26, 0.74, white_rim);

		vec3 obsidian_void = vec3(0.002, 0.0025, 0.004);
		vec3 ds_base_rim = mix(vec3(0.96, 0.98, 1.0), evade_cyan, evade_tint_mix * 0.68);
		vec3 ds_spark_tint = mix(ds_base_rim, impact_gold, impact_flash * 0.58);
		vec3 ds_white_fire = ds_spark_tint * (intensity * energy_gain * (1.08 + impact_flash * 0.95 + evade_tint_mix * 0.24));
		vec3 ds_col = mix(obsidian_void, ds_white_fire, white_rim);
		float ds_tail = pow(max(lead, 0.0001), mix(1.18, 1.04, energy_pos));
		float ds_alpha = clamp(ds_tail * edge_fade * COLOR.a * mix(0.92, 0.98, white_rim), 0.0, 0.97);

		final_col = mix(std_col, ds_col, is_darksaber);
		final_alpha = mix(std_alpha, ds_alpha, is_darksaber);
	}

	ALBEDO = final_col;
	ALPHA = final_alpha;
}
