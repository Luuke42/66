shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_back, shadows_disabled;

// Order 66 v2.0.0 — Synapse-Grade Diegetic Telekinesis Fresnel Silhouette Highlight.
// Applied via material_overlay on hovered/locked/crushed props, detonators, and Troopers.
// Depth testing stays ENABLED so targets never bleed through Temple pillars or walls.
// Quest 3 / Mobile Forward+ safe (zero screen-texture copies, zero dynamic loops).

uniform vec4 rim_color : source_color = vec4(0.32, 0.82, 1.0, 1.0);
uniform float rim_power : hint_range(1.0, 6.0) = 2.6;
uniform float rim_strength : hint_range(0.0, 3.0) = 1.35;
uniform float pulse_speed : hint_range(0.0, 12.0) = 3.2;
uniform float crush_amount : hint_range(0.0, 1.0) = 0.0;

varying vec3 v_world_pos;

void vertex() {
	vec3 world_p = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	if (crush_amount > 0.02) {
		float tremor = sin(world_p.y * 42.0 + TIME * 46.0) * cos(world_p.x * 36.0 - TIME * 38.0);
		VERTEX += NORMAL * (tremor * 0.0022 * crush_amount);
	}
	v_world_pos = world_p;
}

void fragment() {
	vec3 n = normalize(NORMAL);
	vec3 v = normalize(VIEW);
	float ndv = clamp(abs(dot(n, v)), 0.0, 1.0);

	// Steep Fresnel rim tightens & broadens slightly into a high-pressure halo during Telekinetic Crush.
	float eff_power = mix(rim_power, max(1.15, rim_power * 0.68), crush_amount);
	float inv_ndv = max(1.0 - ndv, 0.0001);
	float fresnel = pow(inv_ndv, eff_power);
	float razor_rim = pow(inv_ndv, eff_power + 1.85);

	// Rising world-Y Force energy bands that accelerate & sharpen as crush pressure builds.
	float spd = pulse_speed * (1.0 + crush_amount * 2.6);
	float band_freq = mix(14.0, 26.0, crush_amount);
	float band_a = 0.5 + 0.5 * sin(v_world_pos.y * band_freq - TIME * spd * 2.4);
	float band_b = 0.5 + 0.5 * cos(v_world_pos.y * 32.0 + (v_world_pos.x + v_world_pos.z) * 10.0 - TIME * spd * 3.8);
	float energy_bands = 0.76 + 0.18 * band_a + 0.06 * band_b;

	// Living Force breathing pulse, surging rapidly under crush tension.
	float pulse = 0.88 + 0.12 * sin(TIME * max(pulse_speed, 0.01) * (1.0 + crush_amount * 3.2));

	// Diegetic thermal shift: cool Force cyan -> critical amber-orange -> incandescent white-gold under crush.
	vec3 amber_hot = vec3(1.0, 0.56, 0.16);
	vec3 white_hot = vec3(1.0, 0.95, 0.84);
	vec3 crush_tint = mix(rim_color.rgb, amber_hot, smoothstep(0.08, 0.78, crush_amount));
	crush_tint = mix(crush_tint, white_hot, smoothstep(0.62, 1.0, crush_amount) * 0.65 + razor_rim * (0.28 + 0.42 * crush_amount));

	// Subtle interior glaze keeps small targets (Thermal Detonators) readable without muddying PBR textures.
	float inner_sheen = (0.045 + 0.13 * crush_amount) * band_a;
	float field = (fresnel * 1.12 + razor_rim * 0.82 + inner_sheen) * energy_bands * pulse;
	float boost = 1.0 + crush_amount * 0.85;

	ALBEDO = crush_tint * field * rim_strength * boost;
	ALPHA = clamp(field * rim_strength * 0.62 * rim_color.a, 0.0, 0.95);
}
