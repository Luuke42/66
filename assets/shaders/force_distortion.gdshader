shader_type spatial;
render_mode unshaded, cull_disabled, blend_add, depth_draw_never, shadows_disabled;

// Expanding kinetic Force Push / Grab / Mach shock shimmer ring.
uniform vec4 tint_color : source_color = vec4(0.32, 0.76, 1.0, 1.0);
uniform float strength : hint_range(0.0, 4.0) = 1.0;
uniform float fade : hint_range(0.0, 1.0) = 1.0;
uniform float floor_y = -100.0;

varying float v_world_y;

void vertex() {
	v_world_y = (MODEL_MATRIX * vec4(VERTEX, 1.0)).y;
}

void fragment() {
	vec2 centered = UV * 2.0 - 1.0;
	float r = length(centered);
	float ang = atan(centered.y, centered.x);

	float outer_edge = smoothstep(1.0, 0.90, r);
	float mach_ring = smoothstep(0.74, 0.83, r) * smoothstep(0.92, 0.85, r);
	float hot_crest = exp(-pow((r - 0.84) / 0.018, 2.0));
	float inner_ring = exp(-pow((r - 0.58) / 0.022, 2.0)) * 0.30;
	float ripples = 0.5 + 0.5 * sin(r * 34.0 - TIME * 22.0 + sin(ang * 6.0 + TIME * 3.0) * 0.35);
	float shear = 0.65 + 0.35 * pow(0.5 + 0.5 * sin(ang * 14.0 - TIME * 11.0), 3.0);
	float inner_wake = smoothstep(0.78, 0.14, r) * 0.045 * ripples;
	float floor_fade = smoothstep(floor_y - 0.05, floor_y + 0.65, v_world_y);

	float a = clamp((mach_ring * 0.56 * shear + hot_crest * 0.88 + inner_ring * shear + inner_wake) * outer_edge * floor_fade * strength * fade, 0.0, 0.82);
	vec3 col = mix(tint_color.rgb, vec3(0.84, 0.96, 1.0), clamp(hot_crest * 0.72, 0.0, 1.0));
	ALBEDO = col * (0.95 * strength + hot_crest * 0.55);
	ALPHA = a;
}
