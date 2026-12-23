shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, diffuse_burley;

// Soft billowing volumetric FBM smoke cloud billboard (zero hard quad edges).
uniform vec4 smoke_dark_color : source_color = vec4(0.065, 0.070, 0.088, 1.0);
uniform vec4 ember_tint_color : source_color = vec4(0.88, 0.34, 0.09, 1.0);
uniform float opacity : hint_range(0.0, 1.0) = 0.48;
uniform float underglow_strength : hint_range(0.0, 2.5) = 0.75;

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
		v += a * vnoise(p);
		p *= 2.04;
		a *= 0.5;
	}
	return v;
}

void vertex() {
	// Full camera-facing billboard preserving particle scale and INSTANCE_CUSTOM.x roll.
	float rot = INSTANCE_CUSTOM.x;
	float cr = cos(rot);
	float sr = sin(rot);
	vec3 cam_right = normalize(INV_VIEW_MATRIX[0].xyz);
	vec3 cam_up = normalize(INV_VIEW_MATRIX[1].xyz);
	vec3 cam_fwd = normalize(INV_VIEW_MATRIX[2].xyz);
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
	vec3 lit = mix(smoke_dark_color.rgb, ember_tint_color.rgb * 0.52, fire_warmth * bottom_bias);

	ALBEDO = lit;
	EMISSION = ember_tint_color.rgb * fire_warmth * bottom_bias * underglow_strength * puff;
	ROUGHNESS = 0.96;
	METALLIC = 0.0;
	ALPHA = puff * opacity * COLOR.a;
}
