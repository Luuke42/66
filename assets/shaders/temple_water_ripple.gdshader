shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_disabled;
// Order 66 (v1.30.0 W3) — Room of a Thousand Fountains & Reflection Rotunda Living Water Shader.
// Animated multi-layered sanctuary water ripples, aqua subsurface glow, Fresnel specular reflections,
// and up to 4 dynamic footstep/wade impact ripple centers pushed by TempleLevel.

uniform vec4 shallow_color : source_color = vec4(0.08, 0.34, 0.42, 0.78);
uniform vec4 deep_color : source_color = vec4(0.02, 0.11, 0.18, 0.90);
uniform vec4 caustic_tint : source_color = vec4(0.34, 0.88, 1.0, 1.0);
uniform float ripple_speed : hint_range(0.1, 4.0) = 1.35;
uniform float caustic_strength : hint_range(0.0, 2.0) = 0.65;
uniform vec4 impact_ripple_0 = vec4(0.0, 0.0, -10.0, 0.0); // xy = world xz, z = age_sec, w = amp
uniform vec4 impact_ripple_1 = vec4(0.0, 0.0, -10.0, 0.0);
uniform vec4 impact_ripple_2 = vec4(0.0, 0.0, -10.0, 0.0);
uniform vec4 impact_ripple_3 = vec4(0.0, 0.0, -10.0, 0.0);

varying vec3 v_world_pos;

float eval_impact(vec2 xz, vec4 imp) {
	if (imp.w <= 0.001 || imp.z < 0.0 || imp.z > 2.2) {
		return 0.0;
	}
	float d = length(xz - imp.xy);
	float radius = 0.25 + imp.z * 2.15;
	float envelope = exp(-pow((d - radius) * 3.8, 2.0)) * exp(-imp.z * 1.45) * imp.w;
	return sin((d - radius) * 20.0) * envelope;
}

float water_height(vec2 xz, float t) {
	float h = 0.0;
	h += sin(xz.x * 2.4 + t * 1.7) * cos(xz.y * 2.1 - t * 1.3) * 0.018;
	h += sin((xz.x * 1.4 - xz.y * 1.9) * 2.2 + t * 2.3) * 0.012;
	float r_center = length(fract(xz * 0.09) - vec2(0.5)) * 12.0;
	h += sin(r_center * 3.2 - t * 2.6) * 0.008;
	h += eval_impact(xz, impact_ripple_0) * 0.032;
	h += eval_impact(xz, impact_ripple_1) * 0.032;
	h += eval_impact(xz, impact_ripple_2) * 0.032;
	h += eval_impact(xz, impact_ripple_3) * 0.032;
	return h;
}

void vertex() {
	vec3 wp = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	float h = water_height(wp.xz, TIME * ripple_speed);
	VERTEX.y += h * 0.65;
	v_world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	float t = TIME * ripple_speed;
	float eps = 0.06;
	float hc = water_height(v_world_pos.xz, t);
	float hx = water_height(v_world_pos.xz + vec2(eps, 0.0), t);
	float hz = water_height(v_world_pos.xz + vec2(0.0, eps), t);
	vec3 n_world = normalize(vec3(hc - hx, eps * 0.85, hc - hz));
	NORMAL = normalize((VIEW_MATRIX * vec4(n_world, 0.0)).xyz);

	float fresnel = pow(1.0 - clamp(dot(NORMAL, VIEW), 0.0, 1.0), 3.0);
	float caust = pow(clamp(0.5 + 0.5 * sin(v_world_pos.x * 4.5 + t * 1.8) * cos(v_world_pos.z * 4.2 - t * 1.5), 0.0, 1.0), 3.0);
	float impact_crest = abs(eval_impact(v_world_pos.xz, impact_ripple_0))
		+ abs(eval_impact(v_world_pos.xz, impact_ripple_1))
		+ abs(eval_impact(v_world_pos.xz, impact_ripple_2))
		+ abs(eval_impact(v_world_pos.xz, impact_ripple_3));

	vec3 base_col = mix(deep_color.rgb, shallow_color.rgb, clamp(0.42 + fresnel * 0.58, 0.0, 1.0));
	vec3 foam = caustic_tint.rgb * clamp(impact_crest * 0.72, 0.0, 0.85);
	ALBEDO = base_col + foam;
	ROUGHNESS = clamp(0.06 + (1.0 - fresnel) * 0.08 - impact_crest * 0.02, 0.03, 0.18);
	METALLIC = 0.12;
	SPECULAR = 0.88;
	EMISSION = caustic_tint.rgb * (caust * caustic_strength * 0.32 + impact_crest * 0.42);
	ALPHA = clamp(mix(shallow_color.a, deep_color.a, fresnel) + impact_crest * 0.14, 0.68, 0.94);
}
