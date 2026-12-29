shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_back, shadows_disabled;

// Order 66 v2.0.0 — Jedi: Fallen Order Precision Evade Cyan Force Afterimage Ghost.
// Applied to frozen posed Jedi/combatant afterimage meshes along the evade trajectory.
// Resolution-independent world-Y ethereal shimmer; Quest 3 / Mobile Forward+ safe.

uniform vec4 ghost_color : source_color = vec4(0.28, 0.88, 1.0, 1.0);
uniform float alpha_fade : hint_range(0.0, 1.0) = 0.85;
uniform float rim_power : hint_range(1.0, 5.0) = 2.2;

varying float v_world_y;

void vertex() {
	v_world_y = (MODEL_MATRIX * vec4(VERTEX, 1.0)).y;
}

void fragment() {
	vec3 n = normalize(NORMAL);
	vec3 v = normalize(VIEW);
	float ndv = clamp(abs(dot(n, v)), 0.0, 1.0);
	float inv_ndv = max(1.0 - ndv, 0.0001);

	float fade = clamp(alpha_fade, 0.0, 1.0);
	float fresnel = pow(inv_ndv, rim_power);
	float razor_rim = pow(inv_ndv, rim_power + 2.2);

	// Resolution-independent subtle Force hologram shimmer bands (identical across 720p, 4K & Quest 3).
	float shimmer = 0.86 + 0.14 * sin(v_world_y * 36.0 - TIME * 15.0);

	// Interior evaporates first as fade drops while the crisp cyan contour lingers a beat longer.
	float interior_fill = 0.11 * fade * fade;
	float silhouette = (interior_fill + fresnel * 1.18 + razor_rim * 0.95) * shimmer;

	vec3 hot_cyan = vec3(0.84, 0.98, 1.0);
	vec3 col = mix(ghost_color.rgb, hot_cyan, clamp(razor_rim * 0.72 + fade * 0.16, 0.0, 0.90));

	ALBEDO = col * silhouette * (0.55 + fade * 1.25);
	ALPHA = clamp(silhouette * fade * ghost_color.a, 0.0, 0.92);
}
