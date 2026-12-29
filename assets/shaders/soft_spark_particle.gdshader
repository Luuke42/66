shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_disabled, shadows_disabled;

// Soft feathered incandescent spark/ember & velocity-stretched streak shader (v2.0.0 AAA Upgrade).
// When streak_aspect == 1.0: renders isotropic camera-facing billboard glow (VR stereo-safe).
// When streak_aspect > 1.0: aligns Y along particle velocity (use with FLAG_ALIGN_Y_TO_VELOCITY)
// with a blazing incandescent leading core and sleek tapered cooling tail.
uniform float core_intensity : hint_range(0.5, 16.0) = 5.5;
uniform float halo_softness : hint_range(1.0, 6.0) = 2.6;
uniform float streak_aspect : hint_range(1.0, 6.0) = 1.0;
uniform vec4 tint_color : source_color = vec4(1.0, 1.0, 1.0, 1.0);

varying float v_eff_stretch;

void vertex() {
	vec3 cam_right = normalize(MAIN_CAM_INV_VIEW_MATRIX[0].xyz);
	vec3 cam_up = normalize(MAIN_CAM_INV_VIEW_MATRIX[1].xyz);
	vec3 cam_fwd = normalize(MAIN_CAM_INV_VIEW_MATRIX[2].xyz);
	float len_x = length(MODEL_MATRIX[0].xyz);
	float len_y = length(MODEL_MATRIX[1].xyz);
	float len_z = length(MODEL_MATRIX[2].xyz);

	if (streak_aspect > 1.01 && len_y > 0.0001) {
		// Axial velocity billboard: keeps Y locked to particle velocity while facing camera around Y!
		vec3 vel_axis = MODEL_MATRIX[1].xyz / len_y;
		vec3 to_cam = MAIN_CAM_INV_VIEW_MATRIX[3].xyz - MODEL_MATRIX[3].xyz;
		vec3 view_dir = length(to_cam) > 0.0001 ? normalize(to_cam) : cam_fwd;
		vec3 side = cross(view_dir, vel_axis);
		float side_len = length(side);
		// Smoothly collapse stretch back to a crisp hot point if flying head-on toward the camera.
		float align_k = smoothstep(0.08, 0.38, side_len);
		float eff_aspect = mix(1.0, streak_aspect, align_k);
		float slim_x = mix(1.0, mix(1.0, 0.56, clamp((streak_aspect - 1.0) / 5.0, 0.0, 1.0)), align_k);

		vec3 ax_x = side_len > 0.0001 ? (side / side_len) : cam_right;
		ax_x = normalize(mix(cam_right, ax_x, align_k));
		vec3 ax_y = normalize(mix(cam_up, vel_axis, align_k));
		vec3 ax_z = normalize(cross(ax_x, ax_y));

		v_eff_stretch = clamp((eff_aspect - 1.0) / 3.0, 0.0, 1.0);
		MODELVIEW_MATRIX = VIEW_MATRIX * mat4(
			vec4(ax_x * (len_x * slim_x), 0.0),
			vec4(ax_y * (len_y * eff_aspect), 0.0),
			vec4(ax_z * len_z, 0.0),
			MODEL_MATRIX[3]
		);
	} else {
		// Camera-facing billboard (oriented by main camera so both VR eyes agree).
		v_eff_stretch = 0.0;
		MODELVIEW_MATRIX = VIEW_MATRIX * mat4(
			vec4(cam_right * len_x, 0.0),
			vec4(cam_up * len_y, 0.0),
			vec4(cam_fwd * len_z, 0.0),
			MODEL_MATRIX[3]
		);
	}
}

void fragment() {
	vec2 p = (UV - vec2(0.5)) * 2.0;

	// Taper width smoothly toward trailing tail (+p.y) when stretched into a velocity streak.
	float tail_u = clamp((p.y + 0.55) / 1.55, 0.0, 1.0);
	float width_scale = mix(1.0, mix(0.95, 0.28, tail_u), v_eff_stretch);
	vec2 p_shaped = vec2(p.x / max(width_scale, 0.18), p.y);
	float d = length(p_shaped);

	// Shift incandescent hot head slightly forward along velocity direction (-p.y is Quad top / +Y).
	vec2 core_p = vec2(p.x / mix(1.0, 0.65, v_eff_stretch), p.y + 0.34 * v_eff_stretch);
	float d_core = length(core_p);

	float tail_fade = mix(1.0, smoothstep(1.0, -0.35, p.y) * smoothstep(-1.0, -0.68, p.y), v_eff_stretch);
	float halo = exp(-d * d * halo_softness) * tail_fade;
	float core = exp(-d_core * d_core * mix(12.0, 15.0, v_eff_stretch)) * tail_fade;
	float edge = smoothstep(1.0, 0.42, d);

	vec3 tint = COLOR.rgb * tint_color.rgb;
	vec3 col = tint * halo * (core_intensity * 0.48) + vec3(1.0, 0.96, 0.88) * core * core_intensity;
	ALBEDO = col;
	ALPHA = clamp(halo * edge * COLOR.a * tint_color.a, 0.0, 1.0);
}
