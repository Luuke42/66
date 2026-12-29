shader_type spatial;
render_mode unshaded, cull_back, shadows_disabled, blend_mix, depth_draw_opaque;

// Film-reference Mandalorian Darksaber flat katana black-plasma shader (The Mandalorian / The Clone Wars).
// Layer 0 (BladeCore, render_priority=4): PURE VELVET PITCH-BLACK OBSIDIAN VOID flat katana sword blade,
//   rimmed by a razor-crisp incandescent pure-white plasma outline + hairline crackling white arcs along the edge!
// Layer 1 (BladeAura, render_priority=1): Jagged crackling pure-white plasma flame sheath drawn BEHIND BladeCore
//   so it blazes fiercely AROUND the black katana silhouette without ever greying out the pitch-black void center!
// Layer 2 (BladeGlow, render_priority=0): Feathered silver-white atmospheric corona behind BladeCore!
uniform vec4 blade_color : source_color = vec4(0.95, 0.98, 1.0, 1.0);
uniform int layer_mode : hint_range(0, 2) = 0;
uniform float core_intensity : hint_range(0.0, 24.0) = 3.8;
uniform float edge_intensity : hint_range(0.0, 14.0) = 2.6;
uniform float flicker_speed : hint_range(0.0, 60.0) = 44.0;
uniform float flicker_amount : hint_range(0.0, 0.35) = 0.085;
uniform float ignition : hint_range(0.0, 1.0) = 1.0;
uniform float emissive_boost : hint_range(0.0, 4.0) = 1.0;
uniform float unstable_amount : hint_range(0.0, 1.0) = 1.0;
uniform float high_rep_boost : hint_range(0.0, 1.0) = 0.0;
uniform float unblockable_glow : hint_range(0.0, 1.0) = 0.0;
uniform float clash_flare : hint_range(0.0, 1.0) = 0.0;

varying float v_height;
varying float v_crackle;

float hash21(vec2 p) {
	p = fract(p * vec2(127.31, 311.73));
	p += dot(p, p + 41.27);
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

void vertex() {
	v_height = clamp(UV.y, 0.0, 1.0);
	v_crackle = 0.0;
	float env = smoothstep(0.008, 0.07, v_height) * smoothstep(1.0, 0.93, v_height);
	if (layer_mode >= 1) {
		// Sharp jagged crackling Mandalorian plasma flames licking outward from the katana outline
		float w1 = sin(v_height * 72.0 - TIME * 42.0 + UV.x * 12.56);
		float w2 = cos(v_height * 168.0 + TIME * 64.0 - UV.x * 25.12);
		float spike = pow(max(0.0, w1 * 0.55 + w2 * 0.45), 2.4);
		float sc = (layer_mode == 1) ? 0.0036 : 0.0065;
		float surge_scale = 1.0 + unblockable_glow * 0.35 + clash_flare * 0.45;
		VERTEX += NORMAL * ((w1 * 0.22 + spike * 1.55) * sc * surge_scale * env);
		v_crackle = clamp(spike * 1.8 * surge_scale, 0.0, 2.4);
	}
}

void fragment() {
	vec3 n = normalize(NORMAL);
	vec3 v = normalize(VIEW);
	float ndv = clamp(abs(dot(n, v)), 0.0, 1.0);

	// Distance to the sharp katana cutting edge (UV.x=0/1) and straight spine (UV.x=0.5)
	float dist_edge_a = min(UV.x, 1.0 - UV.x);
	float dist_edge_b = abs(UV.x - 0.5);
	float edge_dist = min(dist_edge_a, dist_edge_b);

	// High-frequency crisp jagged electrical wisp pattern (NO wide blurry blobs!)
	float t_fast = TIME * 16.0;
	float n1 = vnoise(vec2(UV.x * 18.0 + sin(v_height * 34.0 - t_fast) * 0.55, v_height * 42.0 - t_fast));
	float n2 = vnoise(vec2(UV.x * 32.0 - cos(v_height * 64.0 + t_fast * 1.4) * 0.4, v_height * 86.0 - t_fast * 1.5));
	float hairline = pow(clamp(1.0 - abs(n1 * 2.0 - 1.0), 0.0, 1.0), 14.0) * 1.65;
	float spark_line = pow(clamp(1.0 - abs(n2 * 2.0 - 1.0), 0.0, 1.0), 18.0) * 1.45;
	float wisp = clamp(hairline + spark_line, 0.0, 1.5);

	float pulse = 1.0 + sin(TIME * flicker_speed + v_height * 22.0) * flicker_amount;
	float axial = smoothstep(0.0, 0.008, v_height) * smoothstep(1.0, 0.992, v_height);

	// Iconic stark pure white energy outline (only subtly tinted by custom Kyber crystals when not White)
	vec3 aura_tint = mix(vec3(0.96, 0.985, 1.0), clamp(blade_color.rgb, vec3(0.10), vec3(1.0)), 0.22);
	vec3 pure_white = vec3(1.0, 0.996, 1.0);

	// v2.0.0 — Fallen Order Unblockable Crimson Outer-Edge Surge & Incandescent White-Gold Clash Bloom
	// (Strictly applied to the crackling plasma rim & outer sheaths so the obsidian core stays pure velvet black!)
	float unb_wave = 0.72 + 0.28 * sin(v_height * 24.0 - TIME * 30.0);
	float unb_emitter = exp(-v_height * 9.5) * unblockable_glow * 0.72;
	vec3 crimson_warn = vec3(1.0, 0.045, 0.02);
	float unb_mix = clamp(unblockable_glow * (0.78 + 0.18 * unb_wave), 0.0, 0.96);

	float clash_band = 0.55 + 0.45 * exp(-pow((v_height - 0.50) / 0.28, 2.0));
	float clash_crackle = 1.0 + 0.16 * sin(v_height * 78.0 + TIME * 66.0) * clash_flare;
	vec3 clash_gold = vec3(1.0, 0.94, 0.72);
	float clash_boost = 1.0 + clash_flare * (0.58 * clash_band);
	float unb_boost = 1.0 + unblockable_glow * (0.28 * unb_wave + unb_emitter * 0.45);
	float hr_mul = mix(1.0, 1.14, high_rep_boost);

	vec3 out_col = vec3(0.0);
	float out_alpha = 0.0;

	if (layer_mode == 0) {
		// LAYER 0 (RENDERED LAST, OPAQUE): VELVET PITCH-BLACK OBSIDIAN VOID + RAZOR WHITE KATANA RIM!
		// 1. Razor-thin incandescent white border strictly along the katana spine & cutting edge + angled tanto tip
		float katana_border = smoothstep(0.058, 0.012, edge_dist);
		float tip_border = smoothstep(0.925, 0.988, v_height);
		// 2. Grazing Fresnel rim catches the white silhouette from ANY angle (even edge-on!)
		float fresnel_rim = smoothstep(0.64, 0.93, 1.0 - ndv);
		// 3. Tiny jagged white crackling edge wisps licking just inside the white rim (keeps >85% center pitch black!)
		float edge_lick_zone = smoothstep(0.115, 0.025, edge_dist);
		float inner_bolt = (wisp * edge_lick_zone * 0.95 + spark_line * 0.22) * (1.0 + unblockable_glow * 0.22 + clash_flare * 0.30);
		float white_mask = clamp(max(max(katana_border, tip_border), fresnel_rim) + inner_bolt, 0.0, 1.0);
		// Hard-contrast S-curve so black-to-white transition is razor-crisp like animated/live-action Darksaber!
		white_mask = smoothstep(0.28, 0.72, white_mask);

		vec3 obsidian_void = vec3(0.001, 0.0012, 0.0022);
		vec3 rim_col = mix(aura_tint, pure_white, 0.78);
		rim_col = mix(rim_col, crimson_warn, unb_mix * 0.82);
		rim_col = mix(rim_col, clash_gold, clash_flare * 0.62 * clash_band);
		vec3 white_fire = rim_col * core_intensity * (1.0 + unb_emitter * 0.35) * pulse * unb_boost * clash_boost * clash_crackle * hr_mul * emissive_boost;
		out_col = mix(obsidian_void, white_fire, white_mask);
		// Solid opaque alpha so BladeCore cleanly punches a pure black void on top of BladeAura & BladeGlow!
		out_alpha = clamp(axial * ignition, 0.0, 1.0);
	} else if (layer_mode == 1) {
		// LAYER 1 (DRAWN BEHIND BLADECORE): Blazing jagged crackling pure-white plasma border corona!
		float sheath = pow(max(ndv, 0.0001), 1.05) * (0.78 + 0.55 * wisp + v_crackle * 0.42);
		vec3 sheath_col = mix(aura_tint, pure_white, 0.68);
		sheath_col = mix(sheath_col, crimson_warn, unb_mix);
		sheath_col = mix(sheath_col, clash_gold, clash_flare * 0.66 * clash_band);
		out_col = sheath_col * edge_intensity * (1.0 + unb_emitter * 0.45) * pulse * unb_boost * clash_boost * clash_crackle * hr_mul * emissive_boost;
		out_alpha = clamp(sheath * (0.88 + 0.08 * max(unblockable_glow, clash_flare)) * axial * ignition, 0.0, 0.96);
	} else {
		// LAYER 2 (DRAWN BEHIND ALL): Soft atmospheric silver-white optical bloom halo around the dark katana!
		float halo = pow(max(ndv, 0.0001), 2.35) * (0.78 + 0.35 * wisp);
		float halo_tip = smoothstep(0.0, 0.028, v_height) * smoothstep(1.0, 0.91, v_height);
		vec3 halo_col = mix(aura_tint, crimson_warn, unb_mix);
		halo_col = mix(halo_col, clash_gold, clash_flare * 0.62 * clash_band);
		out_col = halo_col * (edge_intensity * 0.92) * (1.0 + unb_emitter * 0.55) * pulse * unb_boost * clash_boost * clash_crackle * hr_mul * emissive_boost;
		out_alpha = clamp(halo * (0.52 + 0.18 * max(unblockable_glow, clash_flare)) * halo_tip * ignition, 0.0, 0.84);
	}

	ALBEDO = out_col;
	ALPHA = out_alpha;
}
