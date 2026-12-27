shader_type spatial;
render_mode cull_back, diffuse_burley, specular_schlick_ggx;

// Triple-A backface-culled Jedi Tunic / Tabard / Stitched Hem Embroidery cloth shader (v1.27.0):
// Shares exact live Verlet secondary bend vectors, 3-octave traveling waves, updraft & spin flare,
// and ORM-aware PBR + wool velvet micro-sheen with jedi_robe_cloth.gdshader.
uniform vec4 albedo_color : source_color = vec4(1.0, 1.0, 1.0, 1.0);
uniform sampler2D albedo_texture : source_color, filter_linear_mipmap, repeat_enable;
uniform float use_albedo_tex = 0.0;

uniform vec4 robe_tint_override : source_color = vec4(1.0, 1.0, 1.0, 1.0);
uniform float use_absolute_tint = 0.0;

uniform sampler2D normal_texture : hint_normal, filter_linear_mipmap, repeat_enable;
uniform float use_normal_tex = 0.0;
uniform float normal_scale = 1.0;

uniform float roughness_val : hint_range(0.0, 1.0) = 0.84;
uniform sampler2D roughness_texture : hint_roughness_g, filter_linear_mipmap, repeat_enable;
uniform float use_roughness_tex = 0.0;

uniform float metallic_val : hint_range(0.0, 1.0) = 0.0;
uniform sampler2D metallic_texture : hint_default_white, filter_linear_mipmap, repeat_enable;
uniform float use_metallic_tex = 0.0;

uniform sampler2D ao_texture : hint_default_white, filter_linear_mipmap, repeat_enable;
uniform float use_ao_tex = 0.0;
uniform float ao_light_affect : hint_range(0.0, 1.0) = 0.75;

uniform vec3 uv1_scale = vec3(1.0, 1.0, 1.0);
uniform vec3 uv1_offset = vec3(0.0, 0.0, 0.0);

// Live multi-node Verlet cloth & aerodynamics uniforms driven by RobeClothModifier every frame.
uniform vec3 u_cloth_local_vel = vec3(0.0, 0.0, 0.0);
uniform vec3 u_cloth_gust = vec3(0.0, 0.0, 0.0);
uniform float u_cloth_flutter_amp = 0.015;
uniform float u_cloth_time = 0.0;
uniform vec3 u_bend_back_l = vec3(0.0, 0.0, 0.0);
uniform vec3 u_bend_back_r = vec3(0.0, 0.0, 0.0);
uniform vec3 u_bend_front_l = vec3(0.0, 0.0, 0.0);
uniform vec3 u_bend_front_r = vec3(0.0, 0.0, 0.0);
uniform vec3 u_sleeve_lag_l = vec3(0.0, 0.0, 0.0);
uniform vec3 u_sleeve_lag_r = vec3(0.0, 0.0, 0.0);
uniform float u_updraft = 0.0;
uniform float u_spin_flare = 0.0;
uniform vec3 u_hips_origin_local = vec3(0.0, 1.02, 0.0);
uniform vec3 u_hips_left_local = vec3(1.0, 0.0, 0.0);

uniform float u_use_vertex_hem_mask = 1.0;
uniform float u_waist_y = 0.94;
uniform float u_hem_y = 0.72;

void vertex() {
	UV = UV * uv1_scale.xy + uv1_offset.xy;

	// Drive tunic/tabard/embroidery cloth strictly from baked COLOR_0 mask (R=hem, G=0.0 sentinel, B=front/back).
	float has_baked_mask = step(0.5, u_use_vertex_hem_mask) * step(COLOR.g, 0.5);
	float hem_lin = has_baked_mask * clamp(COLOR.r, 0.0, 1.0);

	if (hem_lin > 0.002) {
		float hem_curve = pow(hem_lin, 1.90);
		float hem_ripple = pow(hem_lin, 1.50);

		vec3 rel_hips = VERTEX - u_hips_origin_local;
		float side_l = smoothstep(-0.15, 0.15, dot(rel_hips, u_hips_left_local));
		vec3 bend_back = mix(u_bend_back_r, u_bend_back_l, side_l);
		vec3 bend_front = mix(u_bend_front_r, u_bend_front_l, side_l);
		vec3 panel_bend = mix(bend_back, bend_front, clamp(COLOR.b, 0.0, 1.0));

		float phase_y = VERTEX.y * 9.0 + u_cloth_time * 4.8;
		float wave_a = sin(VERTEX.x * 10.0 + VERTEX.z * 8.0 + phase_y);
		float wave_b = cos(VERTEX.z * 15.0 - VERTEX.x * 11.0 + u_cloth_time * 7.0 + VERTEX.y * 5.5);
		float wave_c = sin((VERTEX.x - VERTEX.z) * 19.0 + u_cloth_time * 9.6);
		float ripple = (wave_a * 0.58 + wave_b * 0.28 + wave_c * 0.14) * u_cloth_flutter_amp * hem_ripple;

		vec3 nrm = length(NORMAL) > 0.001 ? normalize(NORMAL) : vec3(0.0, 0.0, 1.0);
		vec3 radial = vec3(rel_hips.x, 0.0, rel_hips.z);
		float rlen = length(radial);
		radial = rlen > 0.01 ? (radial / rlen) : nrm;

		// Keep tunic & tabard displacement scaled gently so tight inner garments match stitched trims cleanly.
		vec3 flare_disp = (radial * (u_updraft * 0.065 + u_spin_flare * 0.085) + vec3(0.0, u_updraft * 0.03, 0.0)) * hem_curve;
		vec3 aero_disp = (-u_cloth_local_vel * 0.0075 + u_cloth_gust * 0.007) * hem_curve;
		vec3 disp = panel_bend * hem_curve + nrm * ripple + flare_disp + aero_disp;

		float dlen = length(disp);
		if (dlen > 0.18) {
			disp *= (0.18 / dlen);
		}
		VERTEX += disp;
	}
}

void fragment() {
	vec3 tex_rgb = vec3(1.0);
	if (use_albedo_tex > 0.5) {
		tex_rgb = texture(albedo_texture, UV).rgb;
	}

	vec3 base;
	if (use_absolute_tint > 0.5) {
		float tex_luma = max(dot(tex_rgb, vec3(0.2126, 0.7152, 0.0722)), 0.02);
		float weave_mod = clamp(tex_luma / 0.16, 0.68, 1.32);
		base = robe_tint_override.rgb * weave_mod;
	} else {
		base = albedo_color.rgb * tex_rgb;
	}

	float r = roughness_val;
	if (use_roughness_tex > 0.5) {
		r *= texture(roughness_texture, UV).g;
	}
	ROUGHNESS = clamp(r, 0.04, 1.0);

	float m = metallic_val;
	if (use_metallic_tex > 0.5) {
		m *= texture(metallic_texture, UV).b;
	}
	METALLIC = clamp(m, 0.0, 1.0);

	if (use_normal_tex > 0.5) {
		NORMAL_MAP = texture(normal_texture, UV).rgb;
		NORMAL_MAP_DEPTH = normal_scale;
	}

	float ndotv = clamp(dot(normalize(NORMAL), normalize(VIEW)), 0.0, 1.0);
	float wool_sheen = pow(1.0 - ndotv, 3.4) * (1.0 - step(0.3, m)) * 0.12;
	ALBEDO = mix(base, base * 1.38 + vec3(0.04, 0.036, 0.032), wool_sheen);

	if (use_ao_tex > 0.5) {
		AO = texture(ao_texture, UV).r;
		AO_LIGHT_AFFECT = ao_light_affect;
	}
	SPECULAR = 0.20;
}
