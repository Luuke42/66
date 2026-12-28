shader_type spatial;
render_mode blend_add, depth_draw_never, cull_disabled, unshaded;

// Republic Venator-Class Star Destroyer Atmospheric Mag-Con Containment Shield.
// Translucent glowing cyan-blue hexagonal energy barrier separating the Hangar Bay from deep space.
uniform vec4 shield_color : source_color = vec4(0.16, 0.72, 1.0, 1.0);
uniform vec4 rim_color : source_color = vec4(0.55, 0.92, 1.0, 1.0);
uniform float hex_scale = 28.0;
uniform float shimmer_speed = 1.65;
uniform float base_alpha = 0.055;
uniform float rim_boost = 1.25;
uniform float vent_flicker : hint_range(0.0, 1.0) = 0.0;

float hex_dist(vec2 p) {
	p = abs(p);
	return max(dot(p, normalize(vec2(1.0, 1.7320508))), p.x);
}

float hex_edge(vec2 uv) {
	vec2 r = vec2(1.0, 1.7320508);
	vec2 h = r * 0.5;
	vec2 a = mod(uv, r) - h;
	vec2 b = mod(uv - h, r) - h;
	vec2 gv = (dot(a, a) < dot(b, b)) ? a : b;
	float d = 0.5 - hex_dist(gv);
	return smoothstep(0.032, 0.008, d);
}

void fragment() {
	vec2 uv = UV;
	// Subtle scrolling scanlines + gentle plasma wave across the containment field
	float wave = sin(uv.y * 28.0 - TIME * shimmer_speed * 2.4) * 0.5 + 0.5;
	float ripple = sin((uv.x * 11.0 + uv.y * 7.0) - TIME * shimmer_speed) * 0.5 + 0.5;
	float hex_grid = hex_edge(vec2(uv.x * hex_scale * 2.1, uv.y * hex_scale));

	// Octagonal emitter perimeter glow so the orbital planet & Sister Venator shine clearly through the center
	vec2 centered = abs(uv * 2.0 - 1.0);
	float oct_dist = max(max(centered.x, centered.y), (centered.x + centered.y) * 0.72);
	float frame_glow = smoothstep(0.76, 1.0, oct_dist);
	float fresnel = pow(1.0 - abs(dot(normalize(NORMAL), normalize(VIEW))), 2.8);

	// Decompression vent mode: sputters open across the center while emitters arc amber-cyan at the perimeter!
	float vent_stutter = 0.25 + 0.75 * step(0.45, fract(sin(floor(TIME * 22.0) * 12.9898 + uv.y * 4.0) * 43758.5453));
	float center_mask = mix(1.0, smoothstep(0.55, 0.92, oct_dist) * vent_stutter, vent_flicker);
	vec3 vent_col = mix(rim_color.rgb, vec3(1.0, 0.55, 0.22), vent_flicker * frame_glow * 0.55);

	float pattern = (base_alpha * (0.72 + 0.28 * wave) + hex_grid * (0.065 + 0.055 * ripple) + fresnel * 0.14) * center_mask + frame_glow * (0.52 + 0.25 * vent_flicker * vent_stutter);
	vec3 col = mix(shield_color.rgb, vent_col, clamp(frame_glow * 0.78 + hex_grid * 0.40, 0.0, 1.0));
	ALBEDO = col * (0.95 + frame_glow * (rim_boost + vent_flicker * 0.9) + hex_grid * 0.45);
	ALPHA = clamp(pattern, 0.0, 0.88);
}
