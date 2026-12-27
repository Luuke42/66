shader_type spatial;
render_mode specular_schlick_ggx, fog_disabled;

// v1.28.0 M4 Cinematic Coruscant Megastructure Facade Shader:
// Tri-planar Art-Deco office suites, animated holographic billboard bands, illuminated
// sky-pad landing rims, warm undercity canyon glow, and rich 2-layer atmospheric aerial
// perspective (warm amber lower-city smog + cool midnight indigo depth haze across Near/Mid/Far rings).
uniform vec3 wall_color : source_color = vec3(0.016, 0.020, 0.030);
uniform vec3 canyon_glow_color : source_color = vec3(0.92, 0.46, 0.14);
uniform vec3 horizon_haze_color : source_color = vec3(0.068, 0.092, 0.155);
uniform vec3 warm_horizon_color : source_color = vec3(0.32, 0.155, 0.068);
uniform vec3 warm_window : source_color = vec3(0.98, 0.64, 0.24);
uniform vec3 ivory_window : source_color = vec3(0.96, 0.82, 0.58);
uniform vec3 cool_window : source_color = vec3(0.32, 0.76, 0.98);
uniform vec3 holo_cyan : source_color = vec3(0.18, 0.82, 1.00);
uniform vec3 holo_magenta : source_color = vec3(0.94, 0.26, 0.56);
uniform float window_scale_x = 1.65;
uniform float window_scale_y = 1.15;
uniform float window_density = 0.27;
uniform float emissive_power = 1.08;
uniform float canyon_glow_strength = 0.48;
uniform float haze_start = 95.0;
uniform float haze_end = 400.0;
uniform bool mobile_fast = false;

varying vec3 v_world_pos;
varying vec3 v_world_nrm;

float hash21(vec2 p) {
	p = fract(p * vec2(123.34, 456.21));
	p += dot(p, p + 45.32);
	return fract(p.x * p.y);
}

void vertex() {
	v_world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_world_nrm = normalize((MODEL_MATRIX * vec4(NORMAL, 0.0)).xyz);
}

void fragment() {
	float use_z = step(abs(v_world_nrm.z), abs(v_world_nrm.x));
	float h_coord = mix(v_world_pos.x, v_world_pos.z, use_z);
	float y_coord = v_world_pos.y;
	float roof_mask = 1.0 - smoothstep(0.55, 0.85, abs(v_world_nrm.y));

	float block_seed = hash21(floor(vec2(v_world_pos.x, v_world_pos.z) / 14.0));

	vec2 g_uv = vec2(h_coord * window_scale_x, y_coord * window_scale_y);
	vec2 cell = floor(g_uv);
	vec2 local = fract(g_uv);

	float frame_x = smoothstep(0.18, 0.28, local.x) * smoothstep(0.82, 0.72, local.x);
	float frame_y = smoothstep(0.30, 0.42, local.y) * smoothstep(0.76, 0.64, local.y);
	float win_mask = frame_x * frame_y * roof_mask;

	vec2 suite_cell = floor(vec2(cell.x * 0.18, cell.y * 0.45));
	float suite_occ = hash21(suite_cell + vec2(11.4, 5.3 + block_seed * 9.0));
	float floor_occ = hash21(vec2(block_seed * 17.0, cell.y) + vec2(3.1, 7.7));
	float room_rand = hash21(cell + vec2(block_seed * 31.0, 2.3));
	float occ_score = room_rand * 0.44 + suite_occ * 0.34 + floor_occ * 0.22;
	float lit = step(1.0 - window_density, occ_score);

	float dist = length(v_world_pos - CAMERA_POSITION_WORLD);
	float crown_mask = smoothstep(98.0, 34.0, y_coord);
	float far_soft = 1.0 - smoothstep(200.0, 480.0, dist) * 0.58;
	lit *= crown_mask * far_soft;

	// Horizontal sky-lobby / landing-pad rim bands
	float tier_pos = fract((y_coord + block_seed * 19.0) / 30.0);
	float tier_band = smoothstep(0.028, 0.008, abs(tier_pos - 0.5)) * roof_mask * crown_mask;
	float tier_mull = smoothstep(0.08, 0.22, abs(fract(h_coord * 0.45) - 0.5));
	float gallery_lit = tier_band * tier_mull * step(0.42, hash21(vec2(floor(y_coord / 30.0), block_seed * 41.0)));

	// Vertical Art-Deco accent light ribs
	float rib_id = floor(h_coord / 14.0);
	float rib_local = fract(h_coord / 14.0);
	float has_rib = step(0.82, hash21(vec2(rib_id, block_seed * 57.0)));
	float rib_mask = smoothstep(0.026, 0.006, abs(rib_local - 0.5)) * has_rib * roof_mask;
	float rib_fade = smoothstep(-48.0, -8.0, y_coord) * smoothstep(105.0, 42.0, y_coord);

	// M4 Episode II/III Holographic Coruscant Billboard Signage Panels on select mid-range towers!
	vec3 holo_emit = vec3(0.0);
	if (!mobile_fast && roof_mask > 0.5) {
		vec2 bill_cell = floor(vec2(h_coord / 18.0, y_coord / 22.0));
		vec2 bill_loc = fract(vec2(h_coord / 18.0, y_coord / 22.0));
		float bill_seed = hash21(bill_cell + vec2(block_seed * 13.0, 77.1));
		float has_bill = step(0.915, bill_seed) * smoothstep(-10.0, 5.0, y_coord) * smoothstep(75.0, 38.0, y_coord);
		float bx = smoothstep(0.14, 0.20, bill_loc.x) * smoothstep(0.86, 0.80, bill_loc.x);
		float by = smoothstep(0.24, 0.30, bill_loc.y) * smoothstep(0.76, 0.70, bill_loc.y);
		float scan = 0.78 + 0.22 * sin(bill_loc.y * 42.0 - TIME * 3.8);
		float bar_pat = 0.65 + 0.35 * step(0.35, fract(bill_loc.x * 5.0 + bill_seed * 7.0));
		vec3 bcol = mix(holo_cyan, warm_window, step(0.945, bill_seed));
		bcol = mix(bcol, holo_magenta, step(0.975, bill_seed));
		holo_emit = bcol * (has_bill * bx * by * scan * bar_pat * 0.92 * far_soft);
	}

	float tower_cyan_bias = step(0.80, block_seed) * 0.38;
	float tone = hash21(cell + vec2(17.3, 9.1)) + tower_cyan_bias;
	vec3 win_col = mix(warm_window, ivory_window, smoothstep(0.58, 0.74, tone) * 0.55);
	win_col = mix(win_col, cool_window, smoothstep(0.82, 0.94, tone));
	float room_bright = 0.45 + 0.55 * hash21(cell + vec2(3.7, 21.3));

	float interior_mod = 1.0;
	if (!mobile_fast) {
		float ndotv = clamp(abs(dot(normalize(VIEW), normalize(NORMAL))), 0.15, 1.0);
		float blinds = smoothstep(0.24, 0.46, local.y);
		interior_mod = mix(0.58, 1.12, ndotv) * mix(0.76, 1.04, blinds);
		float tw_seed = hash21(cell + vec2(43.2, 19.7));
		room_bright *= mix(1.0, 0.90 + 0.10 * sin(TIME * (1.2 + tw_seed * 2.0) + tw_seed * 31.0), 0.25);
	}

	float bay_shade = 0.78 + 0.22 * sin(h_coord * 0.24 + block_seed * 6.2831);
	vec3 base_alb = wall_color * bay_shade;

	// Warm lower-city Coruscant smog & canyon bounce upglow
	float low_t = smoothstep(32.0, -52.0, y_coord);
	float up_mask = mix(0.24, 1.0, roof_mask);
	vec3 canyon_bounce = canyon_glow_color * (low_t * canyon_glow_strength * up_mask);
	base_alb += canyon_bounce * 0.085;

	float horiz_mask = 1.0 - roof_mask;
	vec3 horiz_emit = vec3(0.0);
	if (horiz_mask > 0.05) {
		float is_deep_floor = smoothstep(-53.5, -58.5, y_coord);
		vec2 p_xz = v_world_pos.xz;
		vec2 maj_cell = floor(p_xz / 26.0);
		vec2 maj_loc = fract(p_xz / 26.0);
		float maj_road = max(
			smoothstep(0.065, 0.018, abs(maj_loc.x - 0.5)),
			smoothstep(0.065, 0.018, abs(maj_loc.y - 0.5))
		);
		vec2 min_loc = fract(p_xz / 6.5);
		float min_grid = max(
			smoothstep(0.07, 0.02, abs(min_loc.x - 0.5)),
			smoothstep(0.07, 0.02, abs(min_loc.y - 0.5))
		);
		vec2 dot_cell = floor(p_xz / 3.2);
		vec2 dot_loc = fract(p_xz / 3.2);
		float dot_shape = smoothstep(0.36, 0.14, length(dot_loc - 0.5));
		float dot_occ = step(0.76, hash21(dot_cell + vec2(19.1, 47.3)));
		float dot_cool = step(0.78, hash21(dot_cell + vec2(71.2, 13.7)));
		vec3 dot_col = mix(warm_window * 0.85, cool_window * 0.85, dot_cool);
		float road_pulse = 0.55 + 0.45 * hash21(maj_cell + vec2(5.7, 9.2));
		float block_tone = 0.45 + 0.55 * hash21(floor(p_xz / 13.0));
		vec3 floor_alb = vec3(0.014, 0.016, 0.024) * block_tone;
		vec3 floor_emit = vec3(0.22, 0.085, 0.030) * (0.30 + 0.35 * min_grid)
			+ warm_window * (maj_road * 0.26 * road_pulse)
			+ dot_col * (dot_shape * dot_occ * 0.58);

		vec2 roof_panel = fract(p_xz / 5.5);
		float panel_seam = max(smoothstep(0.06, 0.01, roof_panel.x), smoothstep(0.06, 0.01, roof_panel.y));
		float panel_var = 0.72 + 0.28 * hash21(floor(p_xz / 5.5) + vec2(3.1, 8.4));
		vec2 vent_cell = floor(p_xz / 9.0);
		vec2 vent_loc = fract(p_xz / 9.0);
		float vent_glow = smoothstep(0.20, 0.06, max(abs(vent_loc.x - 0.5), abs(vent_loc.y - 0.5)))
			* step(0.84, hash21(vent_cell + vec2(23.4, 61.8)));
		// Illuminated rooftop landing-pad rim rings on select mid-rise towers
		vec2 pad_loc = fract(p_xz / 18.0) - 0.5;
		float pad_ring = smoothstep(0.045, 0.012, abs(length(pad_loc) - 0.32)) * step(0.82, hash21(floor(p_xz / 18.0) + vec2(9.1, 4.4)));
		vec3 roof_alb = wall_color * panel_var * (1.0 - 0.35 * panel_seam);
		vec3 roof_emit = mix(warm_window, cool_window, step(0.65, hash21(vent_cell))) * (vent_glow * 0.34)
			+ holo_cyan * (pad_ring * 0.45);

		base_alb = mix(base_alb, mix(roof_alb, floor_alb, is_deep_floor), horiz_mask);
		horiz_emit = mix(roof_emit, floor_emit, is_deep_floor) * horiz_mask;
	}

	vec3 rib_col = mix(warm_window, cool_window, step(0.68, hash21(vec2(rib_id, 88.1))));
	vec3 gal_col = mix(warm_window, ivory_window, 0.35);
	vec3 emit = win_col * (win_mask * lit * room_bright * interior_mod) * emissive_power;
	emit += gal_col * (gallery_lit * 0.56) * emissive_power;
	emit += rib_col * (rib_mask * rib_fade * 0.44) * emissive_power;
	emit += holo_emit * emissive_power;
	emit += canyon_bounce * mix(0.05, 0.22, roof_mask);
	emit += horiz_emit * emissive_power;

	// Rich 2-layer Aerial Perspective: warm amber smog in lower canyons + deep midnight blue-indigo mist across rings!
	float near_smog = smoothstep(70.0, 260.0, dist) * smoothstep(26.0, -35.0, y_coord) * 0.42;
	float depth_haze = smoothstep(haze_start, haze_end, dist) * 0.84;
	float elev_t = smoothstep(2.0, 42.0, y_coord);
	vec3 haze_col = mix(warm_horizon_color, horizon_haze_color, elev_t);
	float total_haze = clamp(depth_haze + near_smog, 0.0, 0.90);

	ALBEDO = mix(base_alb, haze_col, total_haze * 0.68);
	EMISSION = mix(emit, haze_col * 0.68, total_haze);
	ROUGHNESS = 0.52;
	METALLIC = 0.28;
	SPECULAR = 0.45;
}
