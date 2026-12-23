shader_type spatial;
render_mode cull_disabled, diffuse_burley, specular_schlick_ggx;

// PBR surface properties mirrored from StandardMaterial3D so robe wool textures
// and all GameConfig.ROBE_TINTS stay film-reference faithful.
uniform vec4 albedo_color : source_color = vec4(1.0, 1.0, 1.0, 1.0);
uniform sampler2D albedo_texture : source_color, filter_linear_mipmap, repeat_enable;
uniform float use_albedo_tex = 0.0;

uniform sampler2D normal_texture : hint_normal, filter_linear_mipmap, repeat_enable;
uniform float use_normal_tex = 0.0;
uniform float normal_scale = 1.0;

uniform float roughness_val : hint_range(0.0, 1.0) = 0.88;
uniform sampler2D roughness_texture : hint_roughness_g, filter_linear_mipmap, repeat_enable;
uniform float use_roughness_tex = 0.0;

uniform float metallic_val : hint_range(0.0, 1.0) = 0.0;
uniform sampler2D metallic_texture : hint_default_white, filter_linear_mipmap, repeat_enable;
uniform float use_metallic_tex = 0.0;

uniform vec3 uv1_scale = vec3(1.0, 1.0, 1.0);
uniform vec3 uv1_offset = vec3(0.0, 0.0, 0.0);

// Live secondary hem-flutter uniforms driven by RobeClothModifier every frame.
uniform vec3 u_cloth_local_vel = vec3(0.0, 0.0, 0.0);
uniform vec3 u_cloth_gust = vec3(0.0, 0.0, 0.0);
uniform float u_cloth_flutter_amp = 0.012;
uniform float u_cloth_time = 0.0;
uniform float u_waist_y = 0.95;
uniform float u_hem_y = 0.14;

void vertex() {
	UV = UV * uv1_scale.xy + uv1_offset.xy;

	// Only lower skirt fabric below the waist flexes; shoulders, chest, sleeves, and belt stay rigid.
	float span = max(u_waist_y - u_hem_y, 0.1);
	float hem_t = clamp((u_waist_y - VERTEX.y) / span, 0.0, 1.0);
	float hem = pow(hem_t, 1.85);

	if (hem > 0.001) {
		float wave_a = sin(VERTEX.x * 11.0 + VERTEX.z * 9.0 + u_cloth_time * 4.5);
		float wave_b = cos(VERTEX.z * 16.0 - VERTEX.y * 8.0 + u_cloth_time * 6.8);
		float ripple = (wave_a * 0.65 + wave_b * 0.35) * u_cloth_flutter_amp * hem;

		// Subtle aerodynamic drag + Force shockwave gust on the lower hem.
		vec3 nrm = length(NORMAL) > 0.001 ? normalize(NORMAL) : vec3(0.0, 0.0, 1.0);
		vec3 disp = nrm * ripple + (-u_cloth_local_vel * 0.010 + u_cloth_gust * 0.008) * hem;
		float dlen = length(disp);
		if (dlen > 0.095) {
			disp *= (0.095 / dlen);
		}
		VERTEX += disp;
	}
}

void fragment() {
	vec3 base = albedo_color.rgb;
	float alpha = albedo_color.a;
	if (use_albedo_tex > 0.5) {
		vec4 tex = texture(albedo_texture, UV);
		base *= tex.rgb;
		alpha *= tex.a;
	}
	ALBEDO = base;
	ALPHA = alpha;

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
	SPECULAR = 0.25;
}
