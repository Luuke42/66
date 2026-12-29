shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_disabled, diffuse_burley, specular_schlick_ggx;

// Order 66 v2.0.0 — Precompiled Molten Lightsaber Dismemberment Cross-Section Cap Shader.
// Replaces runtime Shader.new() CAP_SHADER_CODE compilation to eliminate first-kill Vulkan hitches.
// Renders a blazing molten orange-white cauterized interior cooling radially toward charred black crust.

uniform vec4 core_color : source_color = vec4(1.0, 0.52, 0.12, 1.0);
uniform vec4 crust_color : source_color = vec4(0.08, 0.06, 0.06, 1.0);
uniform float heat : hint_range(0.0, 1.0) = 1.0;
uniform vec3 blade_col : source_color = vec3(0.25, 0.68, 1.0);

float hash21(vec2 p) {
	p = fract(p * vec2(127.34, 311.77));
	p += dot(p, p + 34.23);
	return fract(p.x * p.y);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	float a = hash21(i);
	float b = hash21(i + vec2(1.0, 0.0));
	float c = hash21(i + vec2(0.0, 1.0));
	float d = hash21(i + vec2(1.0, 1.0));
	return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}

float fbm(vec2 p) {
	float v = 0.0;
	float a = 0.55;
	for (int i = 0; i < 3; i++) {
		v += a * vnoise(p);
		p *= 2.18;
		a *= 0.48;
	}
	return v;
}

void fragment() {
	vec2 p = UV * 2.0 - vec2(1.0);
	float r = length(p);

	// Organic seared edge contour so sliced cross-sections never look like a sterile compass disk.
	float slag = fbm(UV * 11.5);
	float fine_crack = fbm(UV * 26.0 + vec2(slag * 1.4, -slag * 1.1));
	float edge_r = r + (slag - 0.5) * 0.075;
	if (edge_r > 0.96) {
		discard;
	}

	float h = clamp(heat, 0.0, 1.0);

	// Outer charred slag crust cools first while the molten cauterized interior retains heat longest.
	float radial_cool = clamp(r * 0.62 + (1.0 - slag) * 0.22, 0.0, 0.85);
	float local_heat = clamp(pow(max(h, 0.0001), 0.85) * 1.24 - radial_cool * (1.0 - h * 0.36), 0.0, 1.0);

	// Glowing magma fissure network across the seared interior + incandescent outer shear rim.
	float fissure = smoothstep(0.42, 0.78, fine_crack) * (1.0 - smoothstep(0.18, 0.92, r));
	float core_pool = 1.0 - smoothstep(0.08, 0.76, r + (slag - 0.5) * 0.16);
	float shear_rim = smoothstep(0.68, 0.92, edge_r) * (1.0 - smoothstep(0.92, 0.96, edge_r));

	// Dark carbonized crust albedo with micro-slag contrast.
	vec3 char_albedo = mix(crust_color.rgb * 0.55, crust_color.rgb * 1.45, slag * 0.75 + fine_crack * 0.25);
	ALBEDO = char_albedo;
	ROUGHNESS = mix(0.95, 0.36, clamp((core_pool * 0.65 + shear_rim * 0.8) * h, 0.0, 1.0));
	METALLIC = 0.05;

	// AgX-calibrated molten blackbody ramp: deep cherry magma -> core_color orange -> white-hot interior core.
	vec3 deep_magma = vec3(0.88, 0.08, 0.01);
	vec3 white_hot = vec3(1.0, 0.92, 0.68);
	float pulse = 0.92 + 0.08 * sin(TIME * 7.0 + slag * 12.0);
	float glow_mask = clamp((core_pool * 0.92 + fissure * 0.55 + shear_rim * 0.88) * local_heat * pulse, 0.0, 1.25);

	vec3 molten_rgb = mix(deep_magma, core_color.rgb, smoothstep(0.10, 0.55, glow_mask));
	molten_rgb = mix(molten_rgb, white_hot, smoothstep(0.58, 1.05, glow_mask * (0.65 + 0.35 * core_pool)));
	// Subtle saber crystal plasma glint along the sheared rim while fresh.
	molten_rgb = mix(molten_rgb, blade_col * 1.2, shear_rim * smoothstep(0.55, 1.0, h) * 0.24);

	EMISSION = molten_rgb * glow_mask * (3.6 + core_pool * 1.4 * h);
}
