shader_type spatial;
render_mode unshaded, blend_mix, depth_draw_never, cull_disabled, shadows_disabled;

// Soft billowing volumetric FBM smoke cloud billboard (zero hard quad edges).
// Unshaded for mobile/Quest cost: the warm fire underglow and a cool ambient lift are baked
// directly into the colour instead of running per-pixel lighting on large overdraw quads.
uniform vec4 smoke_dark_color : source_color = vec4(0.065, 0.070, 0.088, 1.0);
uniform vec4 ember_tint_color : source_color = vec4(0.88, 0.34, 0.09, 1.0);
uniform vec4 ambient_lift_color : source_color = vec4(0.10, 0.11, 0.13, 1.0);
uniform float opacity : hint_range(0.0, 1.0) = 0.48;
uniform float underglow_strength : hint_range(0.0, 2.5) = 0.75;
uniform int fbm_octaves = 4;

float hash21(vec2 p) {
	return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(
		mix(hash21(i), hash21(i + vec2(1.0, 0.0)), u.x),
		mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), u.x),
		u.y
	);
}

float fbm(vec2 p) {
	float v = 0.0;
	float a = 0.5;
	for (int i = 0; i < 4; i++) {
		if (i >= fbm_octaves) break;
		v += a * vnoise(p);
		p *= 2.04;
		a *= 0.5;
	}
	return v;
}

void vertex() {
	// Full camera-facing billboard preserving particle scale and INSTANCE_CUSTOM.x roll.
	// Oriented by the MAIN camera so both VR eyes see the same card (no stereo swimming).
	float rot = INSTANCE_CUSTOM.x;
	float cr = cos(rot);
	float sr = sin(rot);
	vec3 cam_right = normalize(MAIN_CAM_INV_VIEW_MATRIX[0].xyz);
	vec3 cam_up = normalize(MAIN_CAM_INV_VIEW_MATRIX[1].xyz);
	vec3 cam_fwd = normalize(MAIN_CAM_INV_VIEW_MATRIX[2].xyz);
	vec3 sx = (cam_right * cr + cam_up * sr) * length(MODEL_MATRIX[0].xyz);
	vec3 sy = (-cam_right * sr + cam_up * cr) * length(MODEL_MATRIX[1].xyz);
	vec3 sz = cam_fwd * length(MODEL_MATRIX[2].xyz);
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(
		vec4(sx, 0.0),
		vec4(sy, 0.0),
		vec4(sz, 0.0),
		MODEL_MATRIX[3]
	);
}

void fragment() {
	vec2 p = UV - vec2(0.5);
	float r = length(p) * 2.0;
	float radial = smoothstep(1.0, 0.22, r);
	float t = TIME * 0.22;
	float n = fbm(UV * 3.4 + vec2(t * 0.5, -t));
	float puff = smoothstep(0.18, 0.85, radial * (0.48 + n * 0.88));

	// Particle COLOR carries lifetime fade (alpha) and lower-plume fire warmth.
	float fire_warmth = clamp(COLOR.r - COLOR.b, 0.0, 1.0);
	float bottom_bias = smoothstep(0.05, 0.78, UV.y);
	// Fake self-shadowing: denser noise cores read darker, thin wisps catch more ambient.
	float density_shade = mix(1.0, 0.62, smoothstep(0.35, 0.9, n));
	vec3 base_col = mix(smoke_dark_color.rgb, ember_tint_color.rgb * 0.52, fire_warmth * bottom_bias);
	base_col += ambient_lift_color.rgb * (1.0 - n) * 0.6;
	vec3 glow = ember_tint_color.rgb * fire_warmth * bottom_bias * underglow_strength * puff;

	ALBEDO = base_col * density_shade + glow;
	ALPHA = puff * opacity * COLOR.a;
}
