shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_back, diffuse_burley, specular_schlick_ggx;

// Battlefront II (2017) Modular Phase II Clone Trooper Plastoid Armor & Helmet Shader.
// Independently paints Helmet, Torso & Legs with 12 marking patterns + Shiny White / 8 Legion colors,
// preserving crevice AO, normal-mapped panel lines, edge paint-chipping, and ceramic clearcoat sheen.

uniform bool is_helmet = false;

uniform sampler2D base_albedo_tex : source_color, filter_linear_mipmap, repeat_enable;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap, repeat_enable;
uniform sampler2D orm_tex : hint_default_white, filter_linear_mipmap, repeat_enable;
uniform sampler2D part_wear_tex : hint_default_white, filter_linear_mipmap, repeat_enable;

// Packed 4-channel marking masks:
//   A: 1=501st, 2=Shock, 3=212th, 4=41st
//   B: 5=Commander, 6=Heavy/Wolfpack, 7=Captain Rex, 8=ARC Trooper
//   C: 9=Commander Cody, 10=ARC Fives, 11=ARC Echo, 12=501st Siege Veteran
uniform sampler2D torso_or_helmet_masks_a : hint_default_black, filter_linear_mipmap, repeat_enable;
uniform sampler2D torso_or_helmet_masks_b : hint_default_black, filter_linear_mipmap, repeat_enable;
uniform sampler2D torso_or_helmet_masks_c : hint_default_black, filter_linear_mipmap, repeat_enable;
uniform sampler2D legs_masks_a : hint_default_black, filter_linear_mipmap, repeat_enable;
uniform sampler2D legs_masks_b : hint_default_black, filter_linear_mipmap, repeat_enable;
uniform sampler2D legs_masks_c : hint_default_black, filter_linear_mipmap, repeat_enable;

// Pattern IDs: 0=Clean/Shiny, 1=501st, 2=Coruscant Guard, 3=212th, 4=41st, 5=Commander, 6=Heavy/Wolfpack,
//              7=Captain Rex, 8=ARC Trooper, 9=Commander Cody, 10=ARC Fives, 11=ARC Echo, 12=501st Siege Veteran
uniform int primary_pattern = 1; // Helmet pattern when is_helmet=true, Torso pattern when is_helmet=false
uniform vec3 primary_color : source_color = vec3(0.09, 0.27, 0.64);
uniform float primary_is_shiny = 0.0; // 1.0 = pure glossy Shiny White (no colored paint)

uniform int legs_pattern = 1;
uniform vec3 legs_color : source_color = vec3(0.09, 0.27, 0.64);
uniform float legs_is_shiny = 0.0;

uniform float wear_strength : hint_range(0.0, 1.0) = 0.44;
uniform float normal_scale : hint_range(0.0, 2.0) = 1.0;

// Optional v1.24.0 Exact-Plane Lightsaber Dismemberment + Molten Cauterization Rim (zero-cost when inactive)
uniform float dismember_active = 0.0;
uniform vec3 dismember_origin = vec3(0.0);
uniform vec3 dismember_normal = vec3(0.0, 1.0, 0.0);
uniform float dismember_side = -1.0;
uniform float dismember_radius = 2.5;
uniform float dismember_heat : hint_range(0.0, 1.0) = 0.0;
uniform vec3 dismember_blade_col : source_color = vec3(0.25, 0.68, 1.0);

varying vec3 v_dismember_world;

void vertex() {
	v_dismember_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

float sample_pattern(sampler2D ma, sampler2D mb, sampler2D mc, vec2 uv, int pat) {
	if (pat <= 0) {
		return 0.0;
	}
	if (pat <= 4) {
		vec4 a = texture(ma, uv);
		if (pat == 1) return a.r;
		if (pat == 2) return a.g;
		if (pat == 3) return a.b;
		return a.a;
	}
	if (pat <= 8) {
		vec4 b = texture(mb, uv);
		if (pat == 5) return b.r;
		if (pat == 6) return b.g;
		if (pat == 7) return b.b;
		return max(0.0, (b.a - 0.01) / 0.99);
	}
	vec4 c = texture(mc, uv);
	if (pat == 9) return c.r;
	if (pat == 10) return c.g;
	if (pat == 11) return c.b;
	return max(0.0, (c.a - 0.01) / 0.99);
}

void fragment() {
	vec3 base_col = texture(base_albedo_tex, UV).rgb;
	vec4 pw = texture(part_wear_tex, UV);
	vec4 orm = texture(orm_tex, UV);
	float chip_noise = pw.b;
	float paintable = pw.a;

	// Preserve baked ambient occlusion, grime & panel crevices from the Battlefront II plastoid base
	float base_luma = dot(base_col, vec3(0.299, 0.587, 0.114));
	float ao_factor = clamp(base_luma / 0.78, 0.24, 1.12);

	float paint_mask = 0.0;
	vec3 paint_rgb = vec3(1.0);
	float shiny_boost = 0.0;

	if (is_helmet) {
		float m = sample_pattern(torso_or_helmet_masks_a, torso_or_helmet_masks_b, torso_or_helmet_masks_c, UV, primary_pattern);
		paint_mask = m * (1.0 - primary_is_shiny);
		paint_rgb = primary_color;
		shiny_boost = primary_is_shiny;
	} else {
		float w_torso = pw.r;
		float w_legs = pw.g;
		float mt = sample_pattern(torso_or_helmet_masks_a, torso_or_helmet_masks_b, torso_or_helmet_masks_c, UV, primary_pattern) * w_torso * (1.0 - primary_is_shiny);
		float ml = sample_pattern(legs_masks_a, legs_masks_b, legs_masks_c, UV, legs_pattern) * w_legs * (1.0 - legs_is_shiny);
		paint_mask = clamp(mt + ml, 0.0, 1.0);
		vec3 sum_c = primary_color * mt + legs_color * ml;
		paint_rgb = (paint_mask > 0.001) ? (sum_c / max(mt + ml, 0.001)) : vec3(1.0);
		shiny_boost = clamp(w_torso * primary_is_shiny + w_legs * legs_is_shiny, 0.0, 1.0);
	}

	// Crisp Battlefront II edge paint chipping: scratches break up painted edges to reveal white plastoid underneath
	float chip_cut = smoothstep(0.32, 0.78, chip_noise) * wear_strength;
	float final_paint = clamp(paint_mask * paintable * (1.0 - chip_cut), 0.0, 1.0);

	// Glossy Shiny White cadets have slightly brighter, cleaner white plastoid
	vec3 shiny_plate = mix(base_col, min(base_col * 1.07 + vec3(0.015), vec3(0.95)), shiny_boost * paintable * 0.75);
	vec3 painted_col = paint_rgb * ao_factor;
	// Subtle dark scuff specks along heavily chipped painted edges
	float dark_nick = smoothstep(0.76, 0.94, chip_noise) * paint_mask * paintable * wear_strength * 0.25;
	vec3 final_albedo = mix(shiny_plate, painted_col, final_paint);
	final_albedo = mix(final_albedo, final_albedo * 0.45, dark_nick);

	// Battlefront II PBR response: glossy ceramic white plastoid vs satin-matte legion paint
	float src_rough = orm.g;
	float src_metal = orm.b;
	float plastoid_rough = mix(clamp(src_rough * 0.86, 0.22, 0.85), clamp(src_rough * 0.72, 0.18, 0.76), shiny_boost * paintable);
	float painted_rough = clamp(src_rough * 1.04 + 0.08, 0.34, 0.90);
	float final_rough = mix(plastoid_rough, painted_rough, final_paint);

	// Frostbite-grade ceramic plastoid Fresnel grazing highlight so Phase II armor pops crisply in moody Temple corridors
	float fresnel = pow(1.0 - clamp(dot(NORMAL, VIEW), 0.0, 1.0), 3.6);
	float plastoid_fresnel = fresnel * paintable;
	vec3 rim_edge_lift = vec3(0.048, 0.055, 0.068) * plastoid_fresnel * (1.0 - final_paint * 0.45) * ao_factor;
	final_albedo = min(final_albedo + rim_edge_lift, vec3(0.95));

	float final_metal = mix(src_metal, src_metal * 0.5, final_paint * 0.6);
	float final_spec = mix(0.54, 0.78, plastoid_fresnel);
	float grazing_rough = clamp(final_rough - plastoid_fresnel * 0.06, 0.16, 0.92);
	float final_coat = clamp((mix(0.38 + 0.14 * shiny_boost, 0.18, final_paint) + fresnel * 0.16) * paintable, 0.0, 0.90);
	float final_coat_rough = clamp(mix(0.20, 0.34, final_paint) - plastoid_fresnel * 0.04, 0.10, 0.42);

	// Helmet T-visor polarized black-glass optics so Temple fires and lightsaber blades reflect cinematically
	if (is_helmet && paintable < 0.15 && base_luma < 0.14) {
		grazing_rough = 0.08;
		final_metal = 0.18;
		final_coat = 0.92;
		final_coat_rough = 0.06;
		final_spec = 0.85;
	}

	ALBEDO = final_albedo;
	METALLIC = final_metal;
	ROUGHNESS = grazing_rough;
	SPECULAR = final_spec;
	CLEARCOAT = final_coat;
	CLEARCOAT_ROUGHNESS = final_coat_rough;
	NORMAL_MAP = texture(normal_tex, UV).rgb;
	NORMAL_MAP_DEPTH = normal_scale;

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
			ALBEDO = mix(ALBEDO, vec3(0.032, 0.024, 0.022), char_t * 0.94);
			ROUGHNESS = mix(ROUGHNESS, 0.92, char_t);
			CLEARCOAT = mix(CLEARCOAT, 0.0, char_t);
			float hot_rim = (1.0 - smoothstep(0.0, 0.022, edge_d)) * dismember_heat;
			float core_white = (1.0 - smoothstep(0.0, 0.0065, edge_d)) * dismember_heat;
			vec3 ember = mix(vec3(1.0, 0.24, 0.03), vec3(1.0, 0.88, 0.54), core_white);
			ember = mix(ember, dismember_blade_col * 1.35, core_white * 0.24);
			EMISSION = ember * (hot_rim * 5.0 + core_white * 4.4);
		}
	}
}
