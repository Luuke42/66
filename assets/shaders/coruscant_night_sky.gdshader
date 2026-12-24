shader_type sky;

// Layered nocturnal Coruscant storm sky with optional 4K seamless 360-degree
// painted ecumenopolis panorama, live twinkling city micro-lights, sparse
// pulsing spire aviation beacons, drifting FBM storm cloud wisps, silver-blue
// moonlight rims, and warm Order 66 metropolitan bounce.
uniform bool use_panorama = false;
uniform sampler2D panorama_tex : source_color, filter_linear_mipmap, repeat_enable;
uniform float panorama_exposure = 1.15;
uniform float horizon_shift = -0.015;
uniform float sky_yaw_offset = 0.0;
uniform float twinkle_strength = 0.55;

uniform vec3 sky_top_color : source_color = vec3(0.018, 0.028, 0.068);
uniform vec3 sky_mid_color : source_color = vec3(0.045, 0.060, 0.115);
uniform vec3 horizon_ember_color : source_color = vec3(0.24, 0.105, 0.055);
uniform vec3 ground_glow_color : source_color = vec3(0.042, 0.028, 0.022);
uniform vec3 moon_dir = vec3(-0.42, 0.56, -0.71);
uniform vec3 moon_color : source_color = vec3(0.72, 0.84, 1.0);
uniform float cloud_speed = 0.009;
uniform int fbm_octaves = 5;

float hash21(vec2 p) {
	p = fract(p * vec2(123.34, 456.21));
	p += dot(p, p + 45.32);
	return fract(p.x * p.y);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	float a = hash21(i);
	float b = hash21(i + vec2(1.0, 0.0));
	float c = hash21(i + vec2(0.0, 1.0));
	float d = hash21(i + vec2(1.0, 1.0));
	return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

float fbm(vec2 p) {
	float v = 0.0;
	float a = 0.5;
	mat2 rot = mat2(vec2(0.80, -0.60), vec2(0.60, 0.80));
	for (int i = 0; i < 5; i++) {
		if (i >= fbm_octaves) break;
		v += a * vnoise(p);
		p = rot * p * 2.03 + vec2(17.1, 31.7);
		a *= 0.5;
	}
	return v;
}

void sky() {
	vec3 dir = normalize(EYEDIR);
	vec3 mdir = normalize(moon_dir);
	float elev = clamp(dir.y, -1.0, 1.0);
	float m_dot = max(dot(dir, mdir), 0.0);

	if (use_panorama) {
		float u = fract(atan(dir.x, -dir.z) / TAU + 0.5 + sky_yaw_offset);
		float v = clamp(0.5 - asin(clamp(dir.y, -1.0, 1.0)) / PI + horizon_shift, 0.002, 0.998);
		vec3 col = texture(panorama_tex, vec2(u, v)).rgb * panorama_exposure;

		// Real-time twinkling micro-lights across the painted ecumenopolis band
		float city_band = smoothstep(-0.20, -0.02, elev) * smoothstep(0.14, 0.005, elev);
		if (city_band > 0.01 && twinkle_strength > 0.001) {
			float luma = dot(col, vec3(0.299, 0.587, 0.114));
			vec2 tw_cell = floor(vec2(u * 480.0, v * 240.0));
			float seed = hash21(tw_cell);
			float pulse = 0.78 + 0.22 * sin(TIME * (1.8 + seed * 3.4) + seed * 40.0);
			float hi_mask = smoothstep(0.20, 0.52, luma) * city_band;
			col *= mix(1.0, pulse, hi_mask * twinkle_strength);

			// Sparse blinking red/cyan horizon spire aviation beacons
			float beacon_band = smoothstep(-0.005, 0.015, elev) * smoothstep(0.09, 0.03, elev);
			if (beacon_band > 0.01) {
				vec2 b_uv = vec2(u * 210.0, v * 90.0);
				vec2 b_cell = floor(b_uv);
				vec2 b_loc = fract(b_uv) - 0.5;
				float br = hash21(b_cell + vec2(9.3, 41.7));
				if (br > 0.986) {
					float d = length(b_loc);
					float blink = smoothstep(0.35, 0.92, sin(TIME * (2.1 + br * 2.8) + br * 62.0) * 0.5 + 0.5);
					vec3 bcol = (br > 0.994) ? vec3(0.32, 0.85, 1.0) : vec3(1.0, 0.20, 0.12);
					col += bcol * exp(-d * d * 42.0) * blink * beacon_band * 1.45 * twinkle_strength;
				}
			}
		}

		// Drifting live storm cloud wisps softly blended over the upper sky
		if (elev > 0.01) {
			float proj = 1.0 / (max(elev, 0.07) + 0.16);
			vec2 cuv = dir.xz * proj * 0.78;
			float t = TIME * cloud_speed;
			float n1 = fbm(cuv * 1.05 + vec2(t, -t * 0.55));
			float n2 = fbm(cuv * 2.05 - vec2(t * 1.15, t * 0.65) + n1 * 0.36);
			float density = smoothstep(0.34, 0.86, n1 * 0.60 + n2 * 0.40);
			float fade = smoothstep(0.01, 0.22, elev);
			float rim = smoothstep(0.28, 0.88, n2) * 0.62 * (0.28 + 0.72 * pow(m_dot, 3.0));
			float horiz_fire = exp(-max(elev, 0.0) * 3.8);
			vec3 cloud_dark = vec3(0.015, 0.020, 0.036);
			vec3 cloud_rim = moon_color * 0.22;
			vec3 cloud_under = horizon_ember_color * 0.52 * horiz_fire;
			vec3 wisp_col = mix(cloud_dark, cloud_rim, rim) + cloud_under;
			col = mix(col, wisp_col, density * fade * 0.34);

			// Subtle moonlight atmospheric halo (overcast Coruscant storm sky — no square grid stars)
			col += moon_color * pow(m_dot, 8.0) * 0.11 * smoothstep(0.02, 0.22, elev);
		}

		COLOR = col;
	} else {
		// Base twilight-to-midnight vertical gradient (studio / fallback)
		float top_t = smoothstep(0.0, 0.65, max(elev, 0.0));
		vec3 col = mix(sky_mid_color, sky_top_color, top_t);

		// Warm polluted Coruscant lower-city horizon glow
		float horiz_band = exp(-abs(elev) * 6.8);
		float horiz_fire = exp(-max(elev, 0.0) * 3.4);
		col = mix(col, horizon_ember_color, horiz_band * 0.82);

		// Ground hemisphere: dark ecumenopolis canyon with faint traffic warmth
		if (elev < 0.0) {
			float g_t = smoothstep(0.0, -0.45, elev);
			col = mix(horizon_ember_color * 0.55, ground_glow_color, g_t);
		}

		// Moonlight atmospheric scattering + soft halo
		col += moon_color * pow(m_dot, 8.0) * 0.14 * smoothstep(-0.05, 0.15, elev);
		col += moon_color * pow(m_dot, 180.0) * 0.65 * smoothstep(-0.02, 0.08, elev);

		// Multi-octave storm cloud deck overhead
		if (elev > -0.02) {
			float proj = 1.0 / (max(elev, 0.06) + 0.14);
			vec2 cuv = dir.xz * proj * 0.85;
			float t = TIME * cloud_speed;
			float n1 = fbm(cuv * 1.10 + vec2(t, -t * 0.6));
			float n2 = fbm(cuv * 2.15 - vec2(t * 1.2, t * 0.7) + n1 * 0.38);
			float density = smoothstep(0.28, 0.88, n1 * 0.62 + n2 * 0.42);
			float fade = smoothstep(-0.01, 0.16, elev);

			float rim = smoothstep(0.25, 0.88, n2) * 0.65 * (0.30 + 0.70 * pow(m_dot, 3.0));
			vec3 cloud_dark = vec3(0.014, 0.018, 0.032);
			vec3 cloud_rim = moon_color * 0.24;
			vec3 cloud_under = horizon_ember_color * 0.58 * horiz_fire;
			vec3 cloud_col = mix(cloud_dark, cloud_rim, rim) + cloud_under;
			col = mix(col, cloud_col, density * fade * 0.86);

			float star_mask = (1.0 - density * 0.92) * smoothstep(0.18, 0.62, elev);
			if (star_mask > 0.15) {
				vec2 suv = floor(dir.xz * proj * 110.0);
				float sr = hash21(suv);
				if (sr > 0.9965) {
					float twinkle = 0.7 + 0.3 * sin(TIME * 2.5 + sr * 900.0);
					col += vec3(0.75, 0.84, 1.0) * (sr - 0.9965) * 260.0 * star_mask * twinkle;
				}
			}
		}

		COLOR = col;
	}
}
