shader_type canvas_item;
// Order 66 (v1.30.0 G4) — Subtle Zero-Text Cinema Combat Impact Post-FX Overlay.
// Pure optical edge shockwave, micro-chromatic aberration & combat vignette triggered
// only during heavy hits, lightsaber clash lockups, and Force Push/Slam impacts.
// Zero text, zero boxes, 100% transparent when pulse_strength == 0.0.

uniform sampler2D screen_tex : hint_screen_texture, repeat_disable, filter_linear_mipmap;
uniform float pulse_strength : hint_range(0.0, 1.0) = 0.0;
uniform float shock_radius : hint_range(0.0, 1.5) = 0.45;
uniform vec4 pulse_tint : source_color = vec4(0.30, 0.72, 1.0, 1.0);
uniform float chroma_px : hint_range(0.0, 10.0) = 3.2;

void fragment() {
	if (pulse_strength <= 0.001) {
		COLOR = vec4(0.0);
	} else {
		vec2 centered = SCREEN_UV - vec2(0.5);
		float dist = length(centered * vec2(1.18, 1.0));
		vec2 dir = dist > 0.0001 ? normalize(centered) : vec2(0.0);

		// Subtle expanding radial shock-ripple band
		float ring = exp(-pow((dist - shock_radius) * 11.5, 2.0)) * pulse_strength;
		// Edge-weighted micro-chromatic dispersion (clear center for crisp aiming/readability!)
		float edge_mask = smoothstep(0.24, 0.82, dist);
		vec2 ca_off = dir * (chroma_px * 0.0011) * (pulse_strength * edge_mask + ring * 0.75);

		float r = texture(screen_tex, clamp(SCREEN_UV + ca_off, vec2(0.001), vec2(0.999))).r;
		float g = texture(screen_tex, SCREEN_UV).g;
		float b = texture(screen_tex, clamp(SCREEN_UV - ca_off, vec2(0.001), vec2(0.999))).b;
		vec3 col = vec3(r, g, b);

		// Subtle luminous edge rim & impact ring tint (never muddies center frame)
		float vig_rim = smoothstep(0.46, 0.96, dist) * pulse_strength * 0.24;
		col += pulse_tint.rgb * (ring * 0.14 + vig_rim * 0.28);
		float alpha = clamp(edge_mask * pulse_strength * 0.72 + ring * 0.55, 0.0, 0.85);
		COLOR = vec4(col, alpha);
	}
}
