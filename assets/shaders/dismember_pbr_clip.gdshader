shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_disabled, diffuse_burley, specular_schlick_ggx;

// Universal PBR + Exact-Plane Lightsaber Dismemberment & Molten Cauterization Shader (v1.24.0).
// Preserves source albedo/normal/roughness/metallic textures while clipping cleanly along any
// live 3D VR or Non-VR lightsaber slash plane with a cooling white-hot -> molten-orange slag rim.

uniform vec4 albedo_color : source_color = vec4(1.0);
uniform sampler2D albedo_tex : source_color, hint_default_white, filter_linear_mipmap, repeat_enable;
uniform bool has_normal_tex = false;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap, repeat_enable;
uniform float normal_scale : hint_range(0.0, 2.0) = 1.0;
uniform sampler2D roughness_tex : hint_default_white, filter_linear_mipmap, repeat_enable;
uniform float roughness_val : hint_range(0.0, 1.0) = 0.65;
uniform float metallic_val : hint_range(0.0, 1.0) = 0.0;

uniform float dismember_active = 1.0;
uniform vec3 dismember_origin = vec3(0.0);
uniform vec3 dismember_normal = vec3(0.0, 1.0, 0.0);
uniform float dismember_side = -1.0;
uniform float dismember_radius = 2.5;
uniform float dismember_heat : hint_range(0.0, 1.0) = 1.0;
uniform vec3 dismember_blade_col : source_color = vec3(0.25, 0.68, 1.0);

varying vec3 v_dismember_world;

void vertex() {
	v_dismember_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	vec4 tex_c = texture(albedo_tex, UV);
	vec3 col = tex_c.rgb * albedo_color.rgb;
	float rough = clamp(texture(roughness_tex, UV).g * roughness_val, 0.08, 0.98);
	float metal = metallic_val;
	vec3 emis = vec3(0.0);

	if (dismember_active > 0.5) {
		vec3 dn = normalize(dismember_normal);
		vec3 rel = v_dismember_world - dismember_origin;
		float signed_d = dot(rel, dn);
		float radial_d = length(rel - dn * signed_d);
		bool in_zone = radial_d <= dismember_radius && abs(signed_d) <= 1.25;
		if (dismember_side < 0.0) {
			if (in_zone && signed_d > 0.0) {
				discard;
			}
		} else {
			if (!in_zone || signed_d < 0.0) {
				discard;
			}
		}
		float edge_d = abs(signed_d);
		if (in_zone && edge_d < 0.044) {
			float char_t = 1.0 - smoothstep(0.010, 0.044, edge_d);
			col = mix(col, vec3(0.032, 0.024, 0.022), char_t * 0.94);
			rough = mix(rough, 0.92, char_t);
			metal = mix(metal, 0.08, char_t);
			float hot_rim = (1.0 - smoothstep(0.0, 0.022, edge_d)) * dismember_heat;
			float core_white = (1.0 - smoothstep(0.0, 0.0065, edge_d)) * dismember_heat;
			vec3 ember = mix(vec3(1.0, 0.24, 0.03), vec3(1.0, 0.88, 0.54), core_white);
			ember = mix(ember, dismember_blade_col * 1.35, core_white * 0.24);
			emis = ember * (hot_rim * 5.0 + core_white * 4.4);
		}
	}

	ALBEDO = col;
	ROUGHNESS = rough;
	METALLIC = metal;
	EMISSION = emis;
	if (has_normal_tex) {
		NORMAL_MAP = texture(normal_tex, UV).rgb;
		NORMAL_MAP_DEPTH = normal_scale;
	}
}
