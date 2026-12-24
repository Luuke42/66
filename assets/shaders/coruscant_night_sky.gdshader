shader_type sky;

// Layered nocturnal Coruscant storm sky with drifting FBM clouds, silver-blue
// moonlight cloud rims, warm metropolitan horizon bounce, and burning Temple haze.
uniform vec3 sky_top_color : source_color = vec3(0.018, 0.028, 0.068);
uniform vec3 sky_mid_color : source_color = vec3(0.045, 0.060, 0.115);
uniform vec3 horizon_ember_color : source_color = vec3(0.24, 0.105, 0.055);
uniform vec3 ground_glow_color : source_color = vec3(0.042, 0.028, 0.022);
uniform vec3 moon_dir = vec3(-0.42, 0.56, -0.71);
uniform vec3 moon_color : source_color = vec3(0.72, 0.84, 1.0);
uniform float cloud_speed = 0.008;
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

	// Base twilight-to-midnight vertical gradient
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
	float m_dot = max(dot(dir, mdir), 0.0);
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

		// Cloud dark slate core, soft silver-blue moonlit rim, warm city underbelly
		float rim = smoothstep(0.25, 0.88, n2) * 0.65 * (0.30 + 0.70 * pow(m_dot, 3.0));
		vec3 cloud_dark = vec3(0.014, 0.018, 0.032);
		vec3 cloud_rim = moon_color * 0.24;
		vec3 cloud_under = horizon_ember_color * 0.58 * horiz_fire;
		vec3 cloud_col = mix(cloud_dark, cloud_rim, rim) + cloud_under;
		col = mix(col, cloud_col, density * fade * 0.86);

		// Faint high-altitude stars peeking through thin upper cloud rifts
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
