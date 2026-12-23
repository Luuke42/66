shader_type spatial;
render_mode cull_disabled, diffuse_burley, specular_schlick_ggx;

// PBR surface properties mirrored from StandardMaterial3D (ORM-aware) so woven wool textures
// and all GameConfig.ROBE_TINTS stay film-reference faithful.
uniform vec4 albedo_color : source_color = vec4(1.0, 1.0, 1.0, 1.0);
uniform sampler2D albedo_texture : source_color, filter_linear_mipmap, repeat_enable;
uniform float use_albedo_tex = 0.0;

// Optional clean absolute film-canon robe tinting preserving twill weave micro-contrast.
uniform vec4 robe_tint_override : source_color = vec4(1.0, 1.0, 1.0, 1.0);
uniform float use_absolute_tint = 0.0;

uniform sampler2D normal_texture : hint_normal, filter_linear_mipmap, repeat_enable;
uniform float use_normal_tex = 0.0;
uniform float normal_scale = 1.0;

uniform float roughness_val : hint_range(0.0, 1.0) = 0.88;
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
// 1.0 when mesh carries baked COLOR.r hem mask (COLOR.g = 0.0 sentinel); 0.0 disables vertex flutter safely.
uniform float u_use_vertex_hem_mask = 1.0;
// Retained for API compatibility with RobeClothModifier presets; never drives world-space VERTEX.y masking.
uniform float u_waist_y = 0.95;
uniform float u_hem_y = 0.14;

void vertex() {
	UV = UV * uv1_scale.xy + uv1_offset.xy;

	// Drive hem flutter strictly from baked vertex color COLOR.r (0.0 torso/shoulders/sleeves -> 1.0 hem).
	// Safe guard: unbaked meshes default to COLOR=(1,1,1,1) in Godot, so require u_use_vertex_hem_mask >= 0.5
	// AND COLOR.g <= 0.5 (baked sentinel = 0.0) so chest/shoulders NEVER flutter when ragdolled or horizontal.
	float has_baked_mask = step(0.5, u_use_vertex_hem_mask) * step(COLOR.g, 0.5);
	float hem = has_baked_mask * pow(clamp(COLOR.r, 0.0, 1.0), 1.65);

	if (hem > 0.001) {
		float wave_a = sin(VERTEX.x * 11.0 + VERTEX.z * 9.0 + u_cloth_time * 4.5);
		float wave_b = cos(VERTEX.z * 16.0 - VERTEX.y * 8.0 + u_cloth_time * 6.8);
		float ripple = (wave_a * 0.65 + wave_b * 0.35) * u_cloth_flutter_amp * hem;

		// Subtle aerodynamic drag + Force shockwave gust strictly on the lower hem.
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
	vec3 tex_rgb = vec3(1.0);
	if (use_albedo_tex > 0.5) {
		tex_rgb = texture(albedo_texture, UV).rgb;
	}

	vec3 base;
	if (use_absolute_tint > 0.5) {
		// Absolute film-canon robe swatch preserving twill weave micro-contrast cleanly.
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

	float m = metallic_val;
	if (use_metallic_tex > 0.5) {
		m *= texture(metallic_texture, UV).b;
	}

	if (use_ao_tex > 0.5) {
		AO = texture(ao_texture, UV).r;
		AO_LIGHT_AFFECT = ao_light_affect;
	}

	if (use_normal_tex > 0.5) {
		NORMAL_MAP = texture(normal_texture, UV).rgb;
		NORMAL_MAP_DEPTH = FRONT_FACING ? normal_scale : (normal_scale * 0.45);
	}

	if (!FRONT_FACING) {
		// Real inner/backface dark-wool robe lining: removes bright orange backface rim shards (P0-16).
		ALBEDO = base * vec3(0.46, 0.44, 0.42);
		ROUGHNESS = clamp(max(r, 0.94), 0.04, 1.0);
		METALLIC = 0.0;
		SPECULAR = 0.06;
	} else {
		ALBEDO = base;
		ROUGHNESS = clamp(r, 0.04, 1.0);
		METALLIC = clamp(m, 0.0, 1.0);
		SPECULAR = 0.18;
	}
}
