shader_type spatial;
render_mode cull_back, diffuse_burley, specular_schlick_ggx;

// Backface-culled cloth shader variant for closed Jedi garments (Outer tunic, Outer tunic covered, Tabard).
// Shares exact ORM-aware PBR tinting and baked vertex-color COLOR.r hem-flutter masking with jedi_robe_cloth.gdshader.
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

// Live secondary hem-flutter uniforms driven by RobeClothModifier every frame.
uniform vec3 u_cloth_local_vel = vec3(0.0, 0.0, 0.0);
uniform vec3 u_cloth_gust = vec3(0.0, 0.0, 0.0);
uniform float u_cloth_flutter_amp = 0.012;
uniform float u_cloth_time = 0.0;
uniform float u_use_vertex_hem_mask = 1.0;
uniform float u_waist_y = 0.95;
uniform float u_hem_y = 0.68;

void vertex() {
	UV = UV * uv1_scale.xy + uv1_offset.xy;

	// Drive hem flutter strictly from baked vertex color COLOR.r (0.0 above waist -> 1.0 at skirt hem),
	// guarded by u_use_vertex_hem_mask and COLOR.g <= 0.5 sentinel so torso/shoulders stay 100% rigid.
	float has_baked_mask = step(0.5, u_use_vertex_hem_mask) * step(COLOR.g, 0.5);
	float hem = has_baked_mask * pow(clamp(COLOR.r, 0.0, 1.0), 1.65);

	if (hem > 0.001) {
		float wave_a = sin(VERTEX.x * 11.0 + VERTEX.z * 9.0 + u_cloth_time * 4.5);
		float wave_b = cos(VERTEX.z * 16.0 - VERTEX.y * 8.0 + u_cloth_time * 6.8);
		float ripple = (wave_a * 0.65 + wave_b * 0.35) * u_cloth_flutter_amp * hem;

		vec3 nrm = length(NORMAL) > 0.001 ? normalize(NORMAL) : vec3(0.0, 0.0, 1.0);
		vec3 disp = nrm * ripple + (-u_cloth_local_vel * 0.010 + u_cloth_gust * 0.008) * hem;
		float dlen = length(disp);
		if (dlen > 0.085) {
			disp *= (0.085 / dlen);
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

	ALBEDO = base;

	if (use_normal_tex > 0.5) {
		NORMAL_MAP = texture(normal_texture, UV).rgb;
		NORMAL_MAP_DEPTH = normal_scale;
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

	if (use_ao_tex > 0.5) {
		AO = texture(ao_texture, UV).r;
		AO_LIGHT_AFFECT = ao_light_affect;
	}
	SPECULAR = 0.20;
}
