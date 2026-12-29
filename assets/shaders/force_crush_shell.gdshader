shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_back, shadows_disabled;

// Order 66 v2.0.0 — Synapse Telekinetic Crush Implosion Compression Shell.
// Mount on a smooth 24x16+ SphereMesh surrounding a crushed target (Trooper, Power Cell, Crate).
// Features inward-contracting telekinetic grid lines + Fresnel implosion pressure bands.
// Quest 3 / Mobile Forward+ safe (zero screen-texture reads).

uniform float crush_progress : hint_range(0.0, 1.0) = 0.0;
uniform vec4 core_color : source_color = vec4(0.35, 0.82, 1.0, 1.0);
uniform vec4 hot_color : source_color = vec4(1.0, 0.42, 0.14, 1.0);

varying vec3 v_local_dir;

void vertex() {
	float vlen = length(VERTEX);
	v_local_dir = vlen > 0.0001 ? (VERTEX / vlen) : vec3(0.0, 1.0, 0.0);

	// Progressive inward vise constriction + high-pressure micro-shudder as implosion nears.
	float w_speed = 10.0 + crush_progress * 28.0;
	float wobble = sin(v_local_dir.y * 16.0 + TIME * w_speed) * cos(v_local_dir.x * 14.0 - TIME * (w_speed * 0.85));
	float scale_mod = 1.0 - crush_progress * 0.08 + wobble * (0.010 + 0.026 * crush_progress);
	VERTEX *= scale_mod;
}

void fragment() {
	vec3 n = normalize(NORMAL);
	vec3 v = normalize(VIEW);
	float ndv = clamp(abs(dot(n, v)), 0.0, 1.0);
	float inv_ndv = max(1.0 - ndv, 0.0001);

	vec3 dir = length(v_local_dir) > 0.0001 ? normalize(v_local_dir) : vec3(0.0, 1.0, 0.0);
	float elev = asin(clamp(dir.y, -1.0, 1.0));
	float azim = atan(dir.z, dir.x);

	// Inward-contracting latitude pressure rings + twisting meridian containment grid.
	float speed = 3.0 + crush_progress * 12.5;
	float lat_density = mix(10.0, 20.0, crush_progress);
	float lat_wave = 0.5 + 0.5 * sin(abs(elev) * lat_density + TIME * speed);
	float lat_grid = pow(max(lat_wave, 0.0001), mix(9.0, 4.5, crush_progress));

	float twist = sin(elev * 4.5 + TIME * (2.5 + crush_progress * 5.0)) * (0.5 + crush_progress * 1.6);
	float lon_wave = 0.5 + 0.5 * sin(azim * 8.0 + twist - TIME * (2.2 + crush_progress * 6.5));
	float lon_grid = pow(max(lon_wave, 0.0001), 10.0);

	// Concentric view-space Fresnel implosion pressure bands rushing inward from the silhouette edge.
	float fresnel = pow(inv_ndv, mix(2.8, 1.65, crush_progress));
	float razor_rim = pow(inv_ndv, 4.4);
	float implosion_band = pow(max(0.5 + 0.5 * sin(ndv * 18.0 - TIME * (5.5 + crush_progress * 16.0)), 0.0001), 6.5);

	float grid_energy = lat_grid * 0.85 + lon_grid * 0.52 + implosion_band * (0.45 + 0.75 * crush_progress);
	float shell_energy = fresnel * 1.15 + razor_rim * 0.85 + grid_energy * (0.36 + 0.64 * fresnel);

	// Progressive color ramp: Force cyan -> critical compression hot_color -> white-hot rupture crest.
	vec3 stage_col = mix(core_color.rgb, hot_color.rgb, smoothstep(0.12, 0.86, crush_progress));
	vec3 white_rupture = vec3(1.0, 0.94, 0.82);
	float crest_hot = clamp(smoothstep(0.68, 1.0, crush_progress) * 0.55 + razor_rim * 0.45 + lat_grid * crush_progress * 0.35, 0.0, 0.92);
	vec3 final_col = mix(stage_col, white_rupture, crest_hot);

	float pulse = 0.86 + 0.14 * sin(TIME * (6.0 + crush_progress * 26.0));
	float vis = (0.24 + crush_progress * 1.55) * pulse;

	ALBEDO = final_col * shell_energy * vis;
	ALPHA = clamp(shell_energy * (0.28 + crush_progress * 0.66) * core_color.a, 0.0, 0.95);
}
