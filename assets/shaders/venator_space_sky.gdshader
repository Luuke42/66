shader_type sky;

// Deep orbital space sky for the Republic Venator-Class Star Destroyer (Order 66).
// High-contrast crisp starfield, faint Core-Worlds nebula band, and soft blue-amber orbital horizon bounce.
uniform vec3 deep_space_color : source_color = vec3(0.004, 0.008, 0.018);
uniform vec3 nebula_blue_color : source_color = vec3(0.024, 0.068, 0.145);
uniform vec3 nebula_amber_color : source_color = vec3(0.085, 0.048, 0.028);
uniform float star_density = 1.0;

float hash31(vec3 p) {
	p = fract(p * vec3(443.8975, 397.2973, 491.1871));
	p += dot(p, p.yxz + 19.19);
	return fract((p.x + p.y) * p.z);
}

void sky() {
	vec3 d = normalize(EYEDIR);

	// Galactic plane dust band angled cleanly across the orbital starfield
	float plane_band = exp(-pow(d.y * 2.4 + d.x * 0.95 - 0.12, 2.0) * 3.8);
	float planet_bounce = smoothstep(-0.35, 0.35, d.z) * exp(-pow(d.y + 0.18, 2.0) * 5.2);

	vec3 col = deep_space_color;
	col += nebula_blue_color * plane_band * 0.65;
	col += nebula_amber_color * planet_bounce * 0.48;
	col += vec3(0.022, 0.052, 0.110) * smoothstep(-0.2, 0.6, d.z) * 0.35;

	// Two-layer razor-sharp cinema pinpoint starfield (bright nav stars + fine galactic dust)
	vec3 g1 = floor(d * 290.0);
	float r1 = hash31(g1);
	if (r1 > (1.0 - 0.0042 * star_density)) {
		vec3 cell_center = normalize(g1 + 0.5);
		float ang = acos(clamp(dot(d, cell_center), -1.0, 1.0));
		float star = exp(-ang * ang * 1400000.0);
		float twinkle = 0.86 + 0.14 * sin(TIME * (1.4 + r1 * 3.5) + r1 * 80.0);
		vec3 tint = mix(vec3(0.75, 0.88, 1.0), vec3(1.0, 0.88, 0.72), fract(r1 * 43.7));
		col += tint * star * (1.6 + 1.3 * fract(r1 * 17.3)) * twinkle;
	}

	vec3 g2 = floor(d * 520.0);
	float r2 = hash31(g2 + vec3(11.3, 27.9, 5.1));
	if (r2 > (1.0 - 0.0055 * star_density)) {
		vec3 cell_center2 = normalize(g2 + 0.5);
		float ang2 = acos(clamp(dot(d, cell_center2), -1.0, 1.0));
		float star2 = exp(-ang2 * ang2 * 2800000.0);
		col += vec3(0.84, 0.90, 1.0) * star2 * 0.82;
	}

	COLOR = col;
}
