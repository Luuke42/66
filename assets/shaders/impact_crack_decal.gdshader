shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_never, shadows_disabled;

// Order 66 v2.0.0 — Procedural Wall-Splat & Slam Impact Fracture Crack Decal.
// Radiates multi-branch angular fracture cracks from impact center with stone dust halo
// and warm cooling kinetic micro-glow in the deepest central fissures.
// Quest 3 / Mobile Forward+ safe (pure procedural ALU, zero extra textures).

uniform vec4 crack_color : source_color = vec4(0.06, 0.05, 0.05, 0.92);
uniform vec4 glow_color : source_color = vec4(0.85, 0.36, 0.12, 1.0);
uniform float fade_alpha : hint_range(0.0, 1.0) = 1.0;
uniform float seed : hint_range(0.0, 100.0) = 1.0;

float hash21(vec2 p) {
	p = fract(p * vec2(127.34, 311.77) + vec2(seed * 11.7, seed * 19.3));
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
		p *= 2.14;
		a *= 0.48;
	}
	return v;
}

float radial_crack_layer(float ang, float r, float count, float offset_seed, float max_reach, float thickness) {
	float a_norm = (ang + 3.14159265) / 6.28318530;
	// Sharp angular zig-zag displacement along radius so cracks look like sheared stone/marble.
	float zig_coarse = (vnoise(vec2(a_norm * count * 1.4 + offset_seed, r * 5.2 + seed * 0.3)) - 0.5) * 0.58;
	float zig_fine = (vnoise(vec2(a_norm * count * 3.1 - offset_seed, r * 14.5)) - 0.5) * 0.24;
	float sector = a_norm * count + zig_coarse + zig_fine;
	float idx = floor(sector);
	float cell_d = abs(fract(sector) - 0.5) * 2.0;

	// Vary each ray's reach organically so fractures terminate at uneven jagged lengths.
	float ray_len = max_reach * (0.58 + 0.42 * hash21(vec2(idx + offset_seed, count)));
	float len_mask = 1.0 - smoothstep(ray_len * 0.72, ray_len, r);
	float w = thickness * (1.0 - r * 0.58) / max(r, 0.07);
	return (1.0 - smoothstep(w * 0.35, w, cell_d)) * len_mask;
}

void vertex() {
	// Tiny surface-normal bias prevents Z-fighting on Temple marble walls, pillars, and floors.
	VERTEX += NORMAL * 0.006;
}

void fragment() {
	vec2 p = UV * 2.0 - vec2(1.0);
	float r = length(p);
	float ang = atan(p.y, p.x);

	float outer_clip = smoothstep(0.98, 0.74, r);
	float grain = fbm(p * 7.5 + vec2(seed * 0.37, -seed * 0.51));

	// Multi-branch radial fractures: 7 primary deep cracks + 13 secondary split offshoots.
	float primary_cracks = radial_crack_layer(ang, r, 7.0, seed * 1.31, 0.92, 0.022);
	float branch_cracks = radial_crack_layer(ang + 0.42, r, 13.0, seed * 2.73 + 5.1, 0.74, 0.013) * smoothstep(0.10, 0.24, r);

	// Concentric shattered stone rings broken up by angular noise.
	float ring_warp = (grain - 0.5) * 0.14;
	float ring_a = exp(-pow((r + ring_warp - 0.24) / 0.022, 2.0)) * smoothstep(0.30, 0.72, vnoise(vec2(ang * 3.5 + seed, 2.1)));
	float ring_b = exp(-pow((r - ring_warp - 0.46) / 0.018, 2.0)) * smoothstep(0.42, 0.80, vnoise(vec2(ang * 5.0 - seed, 4.7)));

	// Crushed center impact pit + soft radial marble/plaster dust scuff halo.
	float pit = 1.0 - smoothstep(0.05, 0.19, r + (grain - 0.5) * 0.09);
	float dust_halo = (1.0 - smoothstep(0.14, 0.86, r + (grain - 0.5) * 0.24)) * (0.24 + 0.22 * grain);

	float crack_mask = clamp(max(max(primary_cracks, branch_cracks * 0.85), max(ring_a * 0.78, ring_b * 0.58)), 0.0, 1.0);
	crack_mask = clamp(max(crack_mask, pit * 0.92), 0.0, 1.0) * outer_clip;

	// Warm cooling kinetic micro-glow deep inside the center fissures (cools faster than dark cracks fade).
	float glow_life = pow(clamp(fade_alpha, 0.0, 1.0), 2.1);
	float core_fissure = clamp(crack_mask * (1.0 - smoothstep(0.06, 0.50, r)), 0.0, 1.0);
	float micro_glow = core_fissure * glow_life * (0.72 + 0.28 * grain);

	// Dust rim subtly lighter charcoal-ash around dark carbonized fractures.
	vec3 dust_col = mix(crack_color.rgb * 1.8 + vec3(0.08, 0.075, 0.07), crack_color.rgb, crack_mask);
	vec3 base_col = mix(dust_col, crack_color.rgb * 0.55, pit * 0.75);
	vec3 final_col = base_col + glow_color.rgb * micro_glow * 2.1;

	float final_alpha = clamp(max(crack_mask * crack_color.a, dust_halo * outer_clip * 0.55) * fade_alpha, 0.0, 0.96);
	ALBEDO = final_col;
	ALPHA = final_alpha;
}
