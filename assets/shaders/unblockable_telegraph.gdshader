shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_back, shadows_disabled;

// Order 66 v2.0.0 — Jedi: Fallen Order Unblockable Attack Crimson Telegraph Shader.
// Applied via material_overlay on enemies winding up unblockable cleaves, slams, or heavy attacks.
// Depth test stays ENABLED; zero HUD text — communicates "DODGE NOW" purely via crimson silhouette + sweep.
// Quest 3 / Mobile Forward+ safe.

uniform vec4 telegraph_color : source_color = vec4(1.0, 0.08, 0.04, 1.0);
uniform float intensity : hint_range(0.0, 4.0) = 2.2;
uniform float sweep_progress : hint_range(0.0, 1.0) = 0.5;

varying float v_local_y;

void vertex() {
	v_local_y = VERTEX.y;
}

void fragment() {
	vec3 n = normalize(NORMAL);
	vec3 v = normalize(VIEW);
	float ndv = clamp(abs(dot(n, v)), 0.0, 1.0);
	float inv_ndv = max(1.0 - ndv, 0.0001);

	// Signature Fallen Order bold crimson silhouette rim + razor hot edge.
	float fresnel = pow(inv_ndv, 2.15);
	float razor_rim = pow(inv_ndv, 4.3);

	// Upward-sweeping crimson warning band across character/weapon height driven by sweep_progress.
	float norm_h = clamp(v_local_y * 0.52, 0.0, 1.0);
	float sweep_center = mix(-0.14, 1.14, clamp(sweep_progress, 0.0, 1.0));
	float sweep_band = exp(-pow((norm_h - sweep_center) / 0.15, 2.0));
	float sweep_wake = smoothstep(sweep_center + 0.06, sweep_center - 0.36, norm_h) * smoothstep(sweep_center - 0.42, sweep_center - 0.04, norm_h) * 0.35;

	// Urgent plasma warning strobe.
	float strobe = 0.84 + 0.16 * sin(TIME * 24.0 + v_local_y * 10.0);

	// Deep AgX-vivid scarlet-crimson (never washed-out pink) with fiery orange-amber sweep crest.
	vec3 deep_crimson = pow(max(telegraph_color.rgb, vec3(0.001)), vec3(1.25));
	vec3 crest_ember = vec3(1.0, 0.40, 0.12);
	vec3 col = mix(deep_crimson, crest_ember, clamp(sweep_band * 0.52 + razor_rim * 0.36, 0.0, 0.82));

	float field = (fresnel * 1.15 + razor_rim * 0.92 + sweep_band * (0.48 + fresnel * 1.15) + sweep_wake * (0.30 + fresnel)) * strobe;
	ALBEDO = col * field * intensity;
	ALPHA = clamp((fresnel * 0.78 + razor_rim * 0.52 + sweep_band * 0.55) * min(intensity * 0.52, 1.0) * telegraph_color.a, 0.0, 0.96);
}
