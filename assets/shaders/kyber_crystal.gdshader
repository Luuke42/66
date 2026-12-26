shader_type spatial;
render_mode unshaded, cull_back, shadows_disabled, blend_mix;

// Faceted Ilum Kyber Crystal gemstone shader calibrated for AgX tonemapping (Jedi: Fallen Order / Ilum Cavern).
// Uses self-contained dual-light gemstone facet optics so nearby Saber/Fire rim lights never wash out
// the deep royal sapphire / blood ruby / emerald quartz facets into pastel peach or baby-blue!
uniform vec4 crystal_color : source_color = vec4(0.18, 0.56, 1.0, 1.0);
uniform float unstable_amount : hint_range(0.0, 1.0) = 0.0;
uniform float pulse_speed : hint_range(0.5, 10.0) = 2.6;

void fragment() {
	vec3 n = normalize(NORMAL);
	vec3 v = normalize(VIEW);
	float ndv = clamp(dot(n, v), 0.0, 1.0);
	float fresnel = pow(1.0 - ndv, 2.15);

	// Dual virtual studio directional lights in view space for crisp museum-cut crystal facet contrast
	vec3 l_key = normalize(vec3(0.45, 0.68, 0.58));
	vec3 l_rim = normalize(vec3(-0.72, -0.25, 0.64));
	float diff_key = clamp(dot(n, l_key), 0.0, 1.0);
	float diff_rim = clamp(dot(n, l_rim), 0.0, 1.0);
	float spec_key = pow(clamp(dot(reflect(-l_key, n), v), 0.0, 1.0), 42.0);
	float spec_rim = pow(clamp(dot(reflect(-l_rim, n), v), 0.0, 1.0), 22.0);

	float beat = 0.90 + 0.10 * sin(TIME * pulse_speed + UV.y * 5.2);
	float striation = 0.5 + 0.5 * sin(UV.y * 96.0 + UV.x * 12.56);
	float inner_heart = pow(ndv, 1.8) * (0.45 + 0.55 * sin(UV.y * 3.14159));

	float crackle = 0.0;
	if (unstable_amount > 0.01) {
		float c1 = sin(UV.y * 65.0 - TIME * 19.0 + UV.x * 24.0);
		float c2 = cos(UV.y * 120.0 + TIME * 27.0 - UV.x * 18.0);
		crackle = pow(max(0.0, c1 * c2), 3.0) * unstable_amount * 1.65;
	}

	// Normalized ultra-pure gemstone chroma so AgX renders deep sapphire, crimson ruby, vivid emerald & amethyst
	vec3 raw_c = max(crystal_color.rgb, vec3(0.0003));
	vec3 deep_c = pow(raw_c, vec3(1.95));
	float peak_c = max(max(deep_c.r, deep_c.g), max(deep_c.b, 0.001));
	vec3 pure_gem = deep_c / peak_c;

	// Deep translucent mineral shadow facets -> luminous lit facets -> blazing internal Kyber heart + sharp bevel glint
	vec3 facet_body = pure_gem * (0.08 + diff_key * 0.56 + diff_rim * 0.18 + striation * 0.06);
	vec3 core_glow = mix(pure_gem, vec3(1.0, 0.99, 0.97), 0.08) * inner_heart * 0.54;
	vec3 edge_fire = pure_gem * fresnel * 1.48;
	vec3 bevel_glint = mix(pure_gem, vec3(1.0, 0.99, 0.98), 0.42) * (spec_key * 1.35 + spec_rim * 0.35);
	vec3 crackle_vein = mix(pure_gem * 1.55, vec3(1.0, 0.85, 0.65), 0.22) * crackle;

	ALBEDO = (facet_body + core_glow + edge_fire + bevel_glint + crackle_vein) * beat;
	ALPHA = clamp(0.88 + fresnel * 0.10 + spec_key * 0.10 + crackle * 0.10, 0.84, 0.98);
}
