shader_type canvas_item;
// Order 66 (v2.0.0) — Zero-Text Cinema Combat Optical Post-FX Overlay (Desktop Only).
// Pure optical edge shockwave, micro-chromatic aberration, critical HP danger breathing,
// lock-on/cover focus framing, guard-break amber fracture ripple, and Division suppression tunnel.
// Zero text, zero boxes, 100% transparent when all FX channels are <= 0.001.

uniform sampler2D screen_tex : hint_screen_texture, repeat_disable, filter_linear_mipmap;
uniform float pulse_strength : hint_range(0.0, 1.0) = 0.0;
uniform float shock_radius : hint_range(0.0, 1.5) = 0.45;
uniform vec4 pulse_tint : source_color = vec4(0.30, 0.72, 1.0, 1.0);
uniform float chroma_px : hint_range(0.0, 10.0) = 3.2;

// v2.0.0 — Persistent & transient peripheral optical channels (strictly clear center frame!).
uniform float danger_vignette : hint_range(0.0, 1.0) = 0.0;
uniform float danger_pulse : hint_range(0.0, 1.0) = 0.0;
uniform float focus_vignette : hint_range(0.0, 0.4) = 0.0;
uniform float guard_break_flash : hint_range(0.0, 1.0) = 0.0;
uniform float suppression_vignette : hint_range(0.0, 1.0) = 0.0;

void fragment() {
	float total_fx = pulse_strength + danger_vignette + focus_vignette + guard_break_flash + suppression_vignette;
	if (total_fx <= 0.001) {
		COLOR = vec4(0.0);
	} else {
		vec2 centered = SCREEN_UV - vec2(0.5);
		float dist = length(centered * vec2(1.18, 1.0));
		vec2 dir = dist > 0.0001 ? normalize(centered) : vec2(0.0);

		// Clear center sight-window (dist < 0.24..0.34 stays crisp for aiming & parries!).
		float edge_mask = smoothstep(0.24, 0.82, dist);
		float outer_vig = smoothstep(0.42, 0.96, dist);
		float tunnel_mask = smoothstep(0.34, 0.92, dist);

		// 1. Expanding radial shock-ripple band (combat impact / parry / evade / Force blast).
		float ring = exp(-pow((dist - shock_radius) * 11.5, 2.0)) * pulse_strength;

		// 2. Guard-break fractured amber edge shock ring.
		float gb_ring = exp(-pow((dist - (0.52 + (1.0 - guard_break_flash) * 0.28)) * 9.5, 2.0)) * guard_break_flash;

		// Combined edge-weighted micro-chromatic dispersion across active impact/stress channels.
		float ca_weight = pulse_strength * edge_mask + ring * 0.75 + gb_ring * 0.95 + suppression_vignette * outer_vig * 0.45;
		vec2 ca_off = dir * (chroma_px * 0.0011) * ca_weight;

		float r = texture(screen_tex, clamp(SCREEN_UV + ca_off, vec2(0.001), vec2(0.999))).r;
		float g = texture(screen_tex, SCREEN_UV).g;
		float b = texture(screen_tex, clamp(SCREEN_UV - ca_off, vec2(0.001), vec2(0.999))).b;
		vec3 col = vec3(r, g, b);

		// Peripheral stress desaturation (critical HP danger + Division suppression tunnel).
		float luma = dot(col, vec3(0.299, 0.587, 0.114));
		float desat = clamp((danger_vignette * outer_vig * 0.34) + (suppression_vignette * tunnel_mask * 0.48), 0.0, 0.65);
		col = mix(col, vec3(luma), desat);

		// Darkening vignettes: R3 Lock-On / Cover-ADS optical framing + Division suppression tunnel.
		float focus_dark = smoothstep(0.46, 0.98, dist) * focus_vignette * 1.35;
		float supp_dark = tunnel_mask * suppression_vignette * 0.56;
		float danger_dark = outer_vig * danger_vignette * (0.28 + 0.14 * danger_pulse);
		col *= clamp(1.0 - focus_dark - supp_dark - danger_dark, 0.18, 1.0);

		// Luminous peripheral tints: impact pulse + critical crimson breathing + guard-break amber shatter.
		float vig_rim = smoothstep(0.46, 0.96, dist) * pulse_strength * 0.24;
		col += pulse_tint.rgb * (ring * 0.14 + vig_rim * 0.28);

		float danger_rim = outer_vig * danger_vignette * (0.22 + 0.32 * danger_pulse);
		col += vec3(0.76, 0.05, 0.03) * danger_rim;

		float gb_rim = (gb_ring * 0.32 + outer_vig * guard_break_flash * 0.34);
		col += vec3(1.0, 0.56, 0.12) * gb_rim;

		// Subtle cool steel fringe during heavy suppressive fire.
		col += vec3(0.10, 0.18, 0.26) * (outer_vig * suppression_vignette * 0.12);

		float a_pulse = edge_mask * pulse_strength * 0.72 + ring * 0.55;
		float a_danger = outer_vig * danger_vignette * (0.58 + 0.24 * danger_pulse);
		float a_focus = smoothstep(0.44, 0.96, dist) * focus_vignette * 1.65;
		float a_gb = outer_vig * guard_break_flash * 0.78 + gb_ring * 0.65;
		float a_supp = tunnel_mask * suppression_vignette * 0.78;

		float alpha = clamp(max(max(a_pulse, a_gb), max(max(a_danger, a_focus), a_supp)), 0.0, 0.90);
		COLOR = vec4(col, alpha);
	}
}
