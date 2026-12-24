shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_disabled, fog_disabled;

// Pulsing Coruscant skyline spire aviation warning beacon (1-draw-call MultiMesh).
// INSTANCE_CUSTOM.x = phase offset [0..1]
// INSTANCE_CUSTOM.y = color selector (<0.62 red, 0.62..0.84 amber, >0.84 cyan)
uniform float pulse_speed = 1.65;
uniform float energy = 4.2;

varying vec4 v_custom;

void vertex() {
	v_custom = INSTANCE_CUSTOM;
	// Camera-facing spherical billboard preserving per-instance quad scale
	vec3 sx = vec3(length(MODEL_MATRIX[0].xyz), length(MODEL_MATRIX[1].xyz), length(MODEL_MATRIX[2].xyz));
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(
		INV_VIEW_MATRIX[0] * sx.x,
		INV_VIEW_MATRIX[1] * sx.y,
		INV_VIEW_MATRIX[2] * sx.z,
		MODEL_MATRIX[3]
	);
}

void fragment() {
	vec2 p = UV * 2.0 - 1.0;
	float d = length(p);
	float core = exp(-d * d * 12.0);
	float halo = exp(-d * d * 3.2) * 0.42;

	float phase = v_custom.x * 6.2831853;
	float strobe = pow(max(sin(TIME * pulse_speed + phase) * 0.5 + 0.5, 0.0), 2.4);
	float pulse = 0.22 + 0.78 * strobe;

	float sel = v_custom.y;
	vec3 col = vec3(1.0, 0.16, 0.10);
	if (sel > 0.84) {
		col = vec3(0.32, 0.84, 1.0);
	} else if (sel > 0.62) {
		col = vec3(1.0, 0.64, 0.22);
	}

	ALBEDO = col * (core + halo) * pulse * energy;
	ALPHA = clamp((core + halo) * pulse, 0.0, 1.0);
}
