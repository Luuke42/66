shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_disabled, shadows_disabled;

// Soft feathered incandescent spark/ember billboard shader (replaces blocky BoxMesh particles).
uniform float core_intensity : hint_range(0.5, 16.0) = 5.5;
uniform float halo_softness : hint_range(1.0, 6.0) = 2.6;

void vertex() {
	// Camera-facing billboard (oriented by the main camera so both VR eyes agree) preserving
	// particle scale & optional spin.
	vec3 cam_right = normalize(MAIN_CAM_INV_VIEW_MATRIX[0].xyz);
	vec3 cam_up = normalize(MAIN_CAM_INV_VIEW_MATRIX[1].xyz);
	vec3 cam_fwd = normalize(MAIN_CAM_INV_VIEW_MATRIX[2].xyz);
	vec3 sx = cam_right * length(MODEL_MATRIX[0].xyz);
	vec3 sy = cam_up * length(MODEL_MATRIX[1].xyz);
	vec3 sz = cam_fwd * length(MODEL_MATRIX[2].xyz);
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(
		vec4(sx, 0.0),
		vec4(sy, 0.0),
		vec4(sz, 0.0),
		MODEL_MATRIX[3]
	);
}

void fragment() {
	vec2 p = (UV - vec2(0.5)) * 2.0;
	float d = length(p);
	float halo = exp(-d * d * halo_softness);
	float core = exp(-d * d * 12.0);
	float edge = smoothstep(1.0, 0.45, d);

	vec3 tint = COLOR.rgb;
	vec3 col = tint * halo * (core_intensity * 0.48) + vec3(1.0, 0.96, 0.88) * core * core_intensity;
	ALBEDO = col;
	ALPHA = clamp(halo * edge * COLOR.a, 0.0, 1.0);
}
