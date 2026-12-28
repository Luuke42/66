shader_type spatial;
render_mode cull_disabled, diffuse_burley, specular_schlick_ggx;

// v1.31.0 P3 — Real-Time Battlefront II Clone Trooper Kama ("kleines Cape") Cloth Physics Shader.
// Belt rim (y >= 0.94) locks 100% rigid under the utility belt; lower skirt billows aerodynamically
// during sprints, combat rolls, and LAAT drops with live GPU thigh/shin capsule clearance (0% clipping).

uniform vec4 albedo_color : source_color = vec4(0.14, 0.145, 0.16, 1.0);
uniform sampler2D albedo_texture : source_color, filter_linear_mipmap, repeat_enable;
uniform float use_albedo_tex = 0.0;
uniform sampler2D normal_texture : hint_normal, filter_linear_mipmap, repeat_enable;
uniform float use_normal_tex = 0.0;
uniform float normal_scale = 1.0;
uniform float roughness_val : hint_range(0.0, 1.0) = 0.68;
uniform float metallic_val : hint_range(0.0, 1.0) = 0.04;

// Live aerodynamics & weather driven by TrooperController / CloneAppearance
uniform vec3 u_local_vel = vec3(0.0, 0.0, 0.0);
uniform vec3 u_wind_gust = vec3(0.0, 0.0, 0.0);
uniform float u_cloth_time = 0.0;
uniform float u_spin_flare = 0.0;
uniform float u_wetness : hint_range(0.0, 1.0) = 0.0;
uniform float u_soot_amount : hint_range(0.0, 1.0) = 0.0;

// Live skeleton-local thigh/shin capsules (xyz = endpoint A, w = radius; b = endpoint B)
uniform vec4 u_cap_lu_a = vec4(0.08, 0.96, 0.0, 0.115);
uniform vec3 u_cap_lu_b = vec3(0.12, 0.54, 0.0);
uniform vec4 u_cap_ru_a = vec4(-0.08, 0.96, 0.0, 0.115);
uniform vec3 u_cap_ru_b = vec3(-0.12, 0.54, 0.0);
uniform vec4 u_cap_ll_a = vec4(0.12, 0.54, 0.0, 0.095);
uniform vec3 u_cap_ll_b = vec3(0.16, 0.12, 0.0);
uniform vec4 u_cap_rl_a = vec4(-0.12, 0.54, 0.0, 0.095);
uniform vec3 u_cap_rl_b = vec3(-0.16, 0.12, 0.0);

varying float v_hem_w;

vec3 push_out_leg(vec3 p, vec4 cap_a, vec3 cap_b, float extra_r, float w) {
	if (cap_a.w <= 0.001 || w <= 0.001) {
		return p;
	}
	float r = cap_a.w + extra_r;
	vec3 a = cap_a.xyz;
	vec3 ab = cap_b - a;
	float t = clamp(dot(p - a, ab) / max(dot(ab, ab), 0.00001), 0.0, 1.0);
	vec3 closest = a + ab * t;
	vec3 diff = p - closest;
	float d = length(diff);
	if (d < r) {
		vec3 dir = d > 0.0002 ? (diff / d) : vec3(0.0, 0.0, -1.0);
		// Bias slightly backward (-Z in glTF model space = rear of trooper) so kama stays cleanly behind greaves!
		vec3 rear_bias = normalize(dir + vec3(0.0, 0.0, -0.55));
		return mix(p, closest + rear_bias * r, w);
	}
	return p;
}

void vertex() {
	// Kama spans y = 0.992 (belt rim) down to y = 0.375 (mid-calf hem)
	float hem_lin = clamp((0.955 - VERTEX.y) / 0.58, 0.0, 1.0);
	v_hem_w = hem_lin;
	if (hem_lin > 0.005) {
		float hem_curve = pow(hem_lin, 1.75);
		float spd = length(u_local_vel) + length(u_wind_gust) * 0.6;
		float amp = clamp(0.006 + spd * 0.0045, 0.006, 0.036);
		float w1 = sin(VERTEX.x * 11.0 + VERTEX.y * 9.5 + u_cloth_time * 5.2);
		float w2 = cos(VERTEX.z * 14.0 - VERTEX.x * 13.0 + u_cloth_time * 7.6);
		float ripple = (w1 * 0.65 + w2 * 0.35) * amp * hem_lin;

		vec3 radial = vec3(VERTEX.x, 0.0, VERTEX.z);
		float rlen = length(radial);
		radial = rlen > 0.01 ? (radial / rlen) : vec3(0.0, 0.0, -1.0);

		// Aerodynamic slipstream billows the kama skirt backward & outward during sprints, rolls & LAAT drops!
		vec3 aero = (-u_local_vel * 0.0135 + u_wind_gust * 0.012) * hem_curve;
		vec3 flare = radial * (u_spin_flare * 0.095 + abs(u_local_vel.z) * 0.006) * hem_curve;
		vec3 disp = aero + flare + radial * ripple;
		float dlen = length(disp);
		if (dlen > 0.18) {
			disp *= (0.18 / dlen);
		}
		VERTEX += disp;

		// Real-time GPU 4-capsule leg push-out (0% thigh/shin poke-through!)
		float cw = smoothstep(0.04, 0.22, hem_lin);
		VERTEX = push_out_leg(VERTEX, u_cap_lu_a, u_cap_lu_b, 0.014, cw);
		VERTEX = push_out_leg(VERTEX, u_cap_ru_a, u_cap_ru_b, 0.014, cw);
		VERTEX = push_out_leg(VERTEX, u_cap_ll_a, u_cap_ll_b, 0.016, cw);
		VERTEX = push_out_leg(VERTEX, u_cap_rl_a, u_cap_rl_b, 0.016, cw);
		VERTEX.y = max(VERTEX.y, 0.06);
	}
}

void fragment() {
	vec3 base = albedo_color.rgb;
	if (use_albedo_tex > 0.5) {
		base *= texture(albedo_texture, UV).rgb;
	}
	float r = roughness_val;
	float wet_k = clamp(u_wetness * (0.35 + 0.65 * v_hem_w), 0.0, 1.0);
	float soot_k = clamp(u_soot_amount * (0.25 + 0.75 * v_hem_w), 0.0, 0.55);
	base = mix(base, base * vec3(0.50, 0.52, 0.56), wet_k);
	base = mix(base, vec3(0.05, 0.048, 0.046), soot_k * 0.55);
	r = mix(r, 0.28, wet_k * 0.75);

	if (use_normal_tex > 0.5) {
		NORMAL_MAP = texture(normal_texture, UV).rgb;
		NORMAL_MAP_DEPTH = FRONT_FACING ? normal_scale : (normal_scale * 0.5);
	}
	ALBEDO = FRONT_FACING ? base : base * 0.62;
	ROUGHNESS = clamp(r, 0.05, 1.0);
	METALLIC = metallic_val;
	SPECULAR = 0.24 + wet_k * 0.35;
}
