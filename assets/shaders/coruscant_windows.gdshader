shader_type spatial;
render_mode specular_schlick_ggx;

// Coruscant night skyline facade shader with tangent-space parallax interior
// room mapping, warm-amber & cool-cyan office spire clusters, and animated
// aerial speeder traffic streaks calibrated for AgX exposure 1.18.
uniform vec4 wall_color : source_color = vec4(0.035, 0.042, 0.062, 1.0);
uniform vec4 warm_window : source_color = vec4(1.0, 0.68, 0.30, 1.0);
uniform vec4 cool_window : source_color = vec4(0.38, 0.78, 1.0, 1.0);
uniform float window_density : hint_range(0.1, 0.9) = 0.56;
uniform float emissive_power : hint_range(0.5, 6.0) = 2.05;
uniform vec2 window_grid = vec2(26.0, 56.0);
uniform float interior_depth : hint_range(0.1, 1.5) = 0.65;
uniform float traffic_intensity : hint_range(0.0, 3.0) = 1.45;
uniform float traffic_speed : hint_range(0.0, 2.0) = 0.14;
uniform float spire_crown_glow : hint_range(0.0, 2.5) = 0.85;

float hash21(vec2 p) {
	p = fract(p * vec2(123.34, 456.21));
	p += dot(p, p + 45.32);
	return fract(p.x * p.y);
}

vec2 hash22(vec2 p) {
	float n = hash21(p);
	return vec2(n, hash21(p + vec2(37.2, 19.7)));
}

void fragment() {
	vec2 uv = UV;
	vec2 g_uv = uv * window_grid;
	vec2 cell = floor(g_uv);
	vec2 local = fract(g_uv);

	// Architectural floor spandrels & Art-Deco vertical mullions
	float frame_x = smoothstep(0.10, 0.17, local.x) * smoothstep(0.90, 0.83, local.x);
	float frame_y = smoothstep(0.18, 0.25, local.y) * smoothstep(0.84, 0.77, local.y);
	float win_mask = frame_x * frame_y;

	// Clustered office suite occupancy (horizontal floor bands + executive clusters)
	vec2 suite_cell = floor(vec2(cell.x * 0.25, cell.y * 0.5));
	float suite_occ = hash21(suite_cell + vec2(11.4, 5.3));
	float floor_occ = hash21(vec2(0.0, cell.y) + vec2(3.1, 7.7));
	float room_rand = hash21(cell);
	float occ_score = room_rand * 0.52 + suite_occ * 0.30 + floor_occ * 0.18;
	float lit = step(1.0 - window_density, occ_score);

	// Keep upper architectural crown band more reserved with bright accent strips
	float crown_fade = 1.0 - smoothstep(0.88, 0.96, uv.y) * 0.72;
	lit *= crown_fade;

	// Tangent-space parallax interior room raycast
	vec3 view_ts = vec3(
		dot(VIEW, TANGENT),
		dot(VIEW, BINORMAL),
		max(dot(VIEW, NORMAL), 0.20)
	);
	vec2 room_seed = hash22(cell + vec2(29.1, 13.7));
	float depth = interior_depth * (0.65 + 0.55 * room_seed.x);

	// Map window aperture to [-1, 1] room opening coordinates
	vec2 win_p = clamp((local - vec2(0.14, 0.21)) / vec2(0.72, 0.60), vec2(0.0), vec2(1.0));
	vec2 p0 = win_p * 2.0 - 1.0;

	// Ray direction going INTO the room (-view_ts.xy / view_ts.z)
	vec2 rdir = (-view_ts.xy) / view_ts.z;
	float t_back = depth;
	float t_x = (rdir.x != 0.0) ? ((sign(rdir.x) - p0.x) / rdir.x) : 1e4;
	float t_y = (rdir.y != 0.0) ? ((sign(rdir.y) - p0.y) / rdir.y) : 1e4;
	float t_hit = min(t_back, min(max(t_x, 0.0), max(t_y, 0.0)));
	vec2 hit_xy = p0 + rdir * t_hit;

	// Shade virtual room surfaces: ceiling light strip, back wall, side walls, dark floor
	float is_back = step(t_back - 0.002, t_hit);
	float is_ceil = (1.0 - is_back) * step(t_y, t_x) * step(0.0, rdir.y);
	float is_floor = (1.0 - is_back) * step(t_y, t_x) * step(rdir.y, 0.0);

	// Subtle interior architectural column / blinds silhouette on back wall
	float interior_pillar = smoothstep(0.14, 0.22, abs(hit_xy.x - (room_seed.y - 0.5) * 0.8));
	float back_shade = (0.48 + 0.34 * interior_pillar) * (0.72 + 0.28 * hit_xy.y);
	// Bright overhead luminaire bar on virtual ceiling
	float ceil_lamp = smoothstep(0.42, 0.08, abs(hit_xy.x)) * 1.45 + 0.55;
	float side_shade = 0.58 + 0.22 * (1.0 - t_hit / max(depth, 0.05));
	float floor_shade = 0.24;

	float room_luma = mix(
		mix(side_shade, mix(floor_shade, ceil_lamp, is_ceil), step(t_y, t_x)),
		back_shade,
		is_back
	);

	// Warm-amber, cool-cyan & executive ivory office color palette
	float tone = hash21(cell + vec2(17.3, 9.1));
	vec3 ivory_win = vec3(1.0, 0.90, 0.72);
	vec3 win_col = mix(warm_window.rgb, ivory_win, smoothstep(0.52, 0.68, tone) * 0.55);
	win_col = mix(win_col, cool_window.rgb, smoothstep(0.68, 0.86, tone));
	float room_bright = 0.72 + 0.56 * hash21(cell + vec2(3.7, 21.3));
	vec3 win_emission = win_col * (win_mask * lit * room_luma * room_bright);

	// Vertical Art-Deco spire accent strips & upper skyline beacon bands
	float deco_col = floor(uv.x * 10.0);
	float deco_local = fract(uv.x * 10.0);
	float has_deco = step(0.76, hash21(vec2(deco_col, 41.2)));
	float deco_strip = smoothstep(0.06, 0.01, abs(deco_local - 0.5)) * has_deco;
	float deco_band = smoothstep(0.32, 0.55, uv.y) * smoothstep(0.94, 0.72, uv.y);
	vec3 deco_col_rgb = mix(warm_window.rgb, cool_window.rgb, step(0.55, hash21(vec2(deco_col, 88.1))));
	vec3 spire_accent = deco_col_rgb * deco_strip * deco_band * spire_crown_glow * 0.52;

	// Subtle horizontal crown ring accent near tower tops
	float crown_ring = smoothstep(0.012, 0.002, abs(uv.y - 0.915)) * (0.45 + 0.55 * step(0.45, hash21(vec2(deco_col, 19.3))));
	spire_accent += mix(cool_window.rgb, warm_window.rgb, 0.45) * crown_ring * spire_crown_glow * 0.65;

	// Animated aerial speeder traffic streaks weaving across mid/lower skyline elevations
	vec3 traffic_em = vec3(0.0);
	if (traffic_intensity > 0.001) {
		for (int lane = 0; lane < 4; lane++) {
			float fl = float(lane);
			float lane_y = 0.16 + fl * 0.17 + sin(uv.x * 6.2831 + fl * 1.9) * 0.012;
			float dy = abs(uv.y - lane_y);
			float lane_mask = exp(-(dy * dy) / 0.000038);
			float dir = (lane % 2 == 0) ? 1.0 : -1.0;
			float spd = traffic_speed * (0.75 + 0.35 * fract(fl * 0.37));
			float tx = uv.x * (9.0 + fl * 3.0) - TIME * spd * dir + fl * 2.13;
			float seg_id = floor(tx);
			float seg_f = fract(tx);
			float present = step(0.48, hash21(vec2(seg_id, fl * 13.7 + 2.0)));
			// Tapered luminous light streak with bright head & fading trail
			float head_f = (dir > 0.0) ? seg_f : (1.0 - seg_f);
			float streak = smoothstep(0.28, 0.88, head_f) * smoothstep(0.98, 0.88, head_f);
			vec3 lane_col = (dir > 0.0) ? vec3(1.0, 0.72, 0.32) : mix(vec3(1.0, 0.28, 0.16), vec3(0.45, 0.84, 1.0), step(0.65, float(lane) * 0.3));
			traffic_em += lane_col * (lane_mask * streak * present * traffic_intensity);
		}
	}

	// Lower-city warm atmospheric smog underglow + subtle fluted facade shading
	float rib = 0.88 + 0.12 * sin(uv.x * window_grid.x * 6.28318);
	float lower_glow = exp(-uv.y * 4.2) * 0.16;
	vec3 base_wall = wall_color.rgb * rib + vec3(0.04, 0.032, 0.028) * lower_glow;

	ALBEDO = mix(base_wall, win_col * 0.22, win_mask * lit);
	ROUGHNESS = mix(0.62, 0.16, win_mask);
	METALLIC = mix(0.32, 0.08, win_mask);
	EMISSION = (win_emission + spire_accent) * emissive_power + traffic_em + vec3(0.22, 0.11, 0.05) * lower_glow;
}
