shader_type spatial;
render_mode unshaded, cull_disabled, blend_add, depth_draw_never, shadows_disabled;

// Expanding 3D volumetric Force Push funnel shockwave shell.
uniform vec4 tint_core : source_color = vec4(0.62, 0.90, 1.0, 1.0);
uniform vec4 tint_rim : source_color = vec4(0.14, 0.56, 1.0, 1.0);
uniform float near_radius = 1.05;
uniform float far_radius = 10.5;
uniform float funnel_length = 14.0;
uniform float flare_power : hint_range(0.4, 2.0) = 0.92;
uniform float wave_progress : hint_range(-0.2, 1.5) = 0.0;
uniform float fade : hint_range(0.0, 1.0) = 1.0;
uniform float intensity : hint_range(0.1, 6.0) = 0.95;
uniform float bulge_amp : hint_range(0.0, 1.2) = 0.24;
uniform float floor_y = 0.0;

varying float v_world_y;

void vertex() {
	float u = UV.y;
	float u_safe = max(u, 0.0001);
	float r_base = mix(near_radius, far_radius, pow(u_safe, flare_power));
	float wave_d = (u - wave_progress) / 0.11;
	float bulge = exp(-wave_d * wave_d) * bulge_amp * (1.0 - 0.55 * u) * fade;
	float r = r_base + bulge;
	float xy_len = length(VERTEX.xy);
	vec2 radial = xy_len > 0.0001 ? (VERTEX.xy / xy_len) : vec2(1.0, 0.0);
	VERTEX = vec3(radial * r, -u * funnel_length);
	float dr_dz = (far_radius - near_radius) * flare_power * pow(max(u, 0.005), flare_power - 1.0) / max(funnel_length, 0.1);
	NORMAL = normalize(vec3(radial, dr_dz));
	v_world_y = (MODEL_MATRIX * vec4(VERTEX, 1.0)).y;
}

void fragment() {
	float ang = UV.x * 6.2831853;
	float u = UV.y;

	float lead_d = (u - wave_progress) / 0.055;
	float lead = exp(-lead_d * lead_d);
	float behind = smoothstep(wave_progress + 0.02, wave_progress - 0.06, u) * smoothstep(wave_progress - 0.52, wave_progress - 0.05, u);
	float ripples = 0.5 + 0.5 * sin((u * 32.0 - wave_progress * 22.0) + 0.45 * sin(ang * 6.0 + TIME * 5.0));

	float streak_a = pow(0.5 + 0.5 * sin(ang * 11.0 + u * 8.5 - TIME * 14.0), 5.0);
	float streak_b = pow(0.5 + 0.5 * sin(ang * 19.0 - u * 13.0 - TIME * 18.0), 6.0);
	float streaks = (streak_a * 0.68 + streak_b * 0.52) * (0.18 + 0.82 * lead + 0.42 * behind);

	float ndv = abs(dot(normalize(NORMAL), normalize(VIEW)));
	float fresnel = pow(1.0 - clamp(ndv, 0.0, 1.0), 1.95);

	float dist_atten = mix(1.0, 0.22, pow(max(u, 0.0001), 0.88));
	float ends = smoothstep(0.0, 0.06, u) * smoothstep(1.0, 0.68, u);
	float floor_fade = smoothstep(floor_y - 0.04, floor_y + 0.72, v_world_y);

	float shell = (0.07 + 0.93 * fresnel) * (lead * 0.92 + behind * (0.06 + 0.14 * ripples) + streaks * 0.55);
	vec3 col = mix(tint_rim.rgb, tint_core.rgb, clamp(lead * 0.72 + (1.0 - u) * 0.35, 0.0, 1.0));
	ALBEDO = col * (intensity * dist_atten * (0.58 + 0.78 * lead));
	ALPHA = clamp(shell * dist_atten * ends * floor_fade * fade * 0.76, 0.0, 0.78);
}
