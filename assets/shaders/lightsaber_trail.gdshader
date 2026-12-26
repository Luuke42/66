shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled, blend_add, depth_draw_never;

// Cinema lightsaber motion-blur plasma ribbon shader.
// UV.x: 0.0 = oldest trailing edge -> 1.0 = live blade leading edge.
// UV.y: 0.0 = emitter root -> 1.0 = blade tip.
uniform vec4 blade_color : source_color = vec4(0.18, 0.56, 1.0, 1.0);
uniform float intensity : hint_range(0.5, 10.0) = 3.8;
uniform float unstable_amount : hint_range(0.0, 1.0) = 0.0;

void fragment() {
	float lead = clamp(UV.x, 0.0, 1.0);
	float span = clamp(UV.y, 0.0, 1.0);

	// Sweeping plasma streaks aligned along the swing arc
	float streak = 0.84 + 0.16 * sin(span * 32.0 - TIME * 28.0 + lead * 9.0);
	float crackle = 1.0;
	if (unstable_amount > 0.01) {
		float c = sin(span * 92.0 - TIME * 64.0) * cos(lead * 44.0 + TIME * 42.0);
		crackle = 1.0 + unstable_amount * (c * 0.45 + 0.18);
	}

	// Blazing white-hot core near the leading blade edge, fading into vivid crystal chroma across the fan
	float white_lead = smoothstep(0.74, 0.985, lead);
	vec3 deep_col = pow(max(blade_color.rgb, vec3(0.001)), vec3(1.12));
	vec3 hot_white = mix(vec3(1.0, 0.99, 0.98), blade_color.rgb, 0.18);
	vec3 col = mix(deep_col, hot_white, white_lead * 0.85) * intensity * streak * crackle;

	// Soft emitter & tip envelope so ribbon edges never look like razor triangles
	float edge_fade = smoothstep(0.0, 0.14, span) * smoothstep(1.0, 0.92, span);
	float tail_fade = pow(lead, 1.65);
	float alpha = clamp(tail_fade * edge_fade * COLOR.a, 0.0, 1.0);

	ALBEDO = col * alpha;
	ALPHA = alpha;
}
