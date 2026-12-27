shader_type spatial;
render_mode blend_add, depth_draw_never, cull_disabled, unshaded;

// Diegetic Battlefront II / Operation Knightfall holographic sector capture ring on the Temple floor.
uniform vec4 zone_color : source_color = vec4(0.22, 0.62, 1.0, 1.0);
uniform float capture_progress : hint_range(0.0, 1.0) = 0.0;
uniform float contested_pulse : hint_range(0.0, 1.0) = 0.0;
uniform float ring_opacity : hint_range(0.0, 1.0) = 0.85;

void fragment() {
	vec2 centered = UV * 2.0 - 1.0;
	float r = length(centered);
	if (r > 1.0) {
		discard;
	}
	float angle = atan(centered.y, centered.x); // -PI..PI
	float norm_ang = fract((angle + 3.14159265) / 6.2831853);

	// Crisp outer perimeter ring + subtle inner radar ring
	float outer_ring = smoothstep(0.91, 0.955, r) * (1.0 - smoothstep(0.965, 1.0, r));
	float inner_ring = smoothstep(0.76, 0.785, r) * (1.0 - smoothstep(0.79, 0.815, r)) * 0.45;

	// Radial capture progress arc sweeping cleanly around the ring
	float prog_band = smoothstep(0.82, 0.85, r) * (1.0 - smoothstep(0.90, 0.92, r));
	float prog_fill = step(norm_ang, clamp(capture_progress, 0.0, 1.0));
	float prog_arc = prog_band * mix(0.14, 1.0, prog_fill);

	// Subtle animated scanline sweep across the floor pad
	float scan = smoothstep(0.0, 0.85, r) * (0.04 + 0.06 * sin(r * 26.0 - TIME * 4.5));
	float pulse = 1.0 + contested_pulse * (0.35 * sin(TIME * 11.0));

	float mask = (outer_ring * 1.15 + inner_ring + prog_arc * 0.95 + scan) * pulse * ring_opacity;
	ALBEDO = zone_color.rgb * (1.8 + contested_pulse * 0.8);
	ALPHA = clamp(mask, 0.0, 0.92);
}
