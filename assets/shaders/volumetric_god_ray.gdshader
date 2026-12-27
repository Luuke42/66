shader_type spatial;
render_mode blend_add, depth_draw_never, cull_disabled, unshaded, fog_disabled;

// Cinema volumetric cathedral light-shaft shader (God-Rays) with Fresnel edge feathering
// and subtle drifting dust motes. Lightweight enough for Desktop Forward+ AND Meta Quest 3!
uniform vec4 ray_color : source_color = vec4(0.62, 0.76, 0.98, 1.0);
uniform float intensity : hint_range(0.0, 2.5) = 0.28;
uniform float edge_softness : hint_range(0.5, 5.0) = 2.4;
uniform float top_fade : hint_range(0.0, 0.5) = 0.14;
uniform float bottom_fade : hint_range(0.05, 0.95) = 0.85;
uniform float dust_strength : hint_range(0.0, 1.0) = 0.28;
uniform float drift_speed : hint_range(0.0, 2.0) = 0.22;

float hash21(vec2 p) {
	p = fract(p * vec2(123.34, 456.21));
	p += dot(p, p + 45.32);
	return fract(p.x * p.y);
}

float noise2d(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	float a = hash21(i);
	float b = hash21(i + vec2(1.0, 0.0));
	float c = hash21(i + vec2(0.0, 1.0));
	float d = hash21(i + vec2(1.0, 1.0));
	return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}

void fragment() {
	// UV.y = 0 at window aperture (top), UV.y = 1 at temple floor (bottom).
	float v = UV.y;
	float along = smoothstep(0.0, top_fade, v) * (1.0 - smoothstep(bottom_fade * 0.45, 1.0, v));

	// Soft cylindrical Fresnel fade so cone edges NEVER show hard geometry lines from any angle.
	float ndv = abs(dot(normalize(NORMAL), normalize(VIEW)));
	float fresnel = pow(clamp(ndv, 0.0, 1.0), edge_softness);

	// Distance near-fade so walking right inside the beam never washes out the player's camera / VR HMD.
	float cam_dist = length(VERTEX);
	float near_fade = smoothstep(1.2, 4.2, cam_dist);

	// Subtle animated drifting temple dust motes & smoky turbulence inside the shaft.
	vec2 dust_uv1 = vec2(UV.x * 5.0 + TIME * drift_speed * 0.18, v * 3.5 - TIME * drift_speed * 0.26);
	vec2 dust_uv2 = vec2(UV.x * 11.0 - TIME * drift_speed * 0.12, v * 7.0 + TIME * drift_speed * 0.15);
	float wisp = noise2d(dust_uv1) * 0.65 + noise2d(dust_uv2) * 0.35;
	float motes = mix(1.0, 0.62 + wisp * 0.85, dust_strength);

	float alpha = along * fresnel * near_fade * motes * intensity;
	ALBEDO = ray_color.rgb * alpha;
	ALPHA = clamp(alpha, 0.0, 0.85);
}
