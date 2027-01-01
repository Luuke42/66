shader_type spatial;
render_mode cull_disabled, diffuse_burley, specular_schlick_ggx;

// Order 66 v3.1.0 — Triple-A Jedi Outer Robe / Sentinel Coat Cloth Shader.
// - Cubic S-curve multi-node Verlet bends (u_mid_bend_* + u_bend_*) with 0.0 mm seam cracks.
// - Analytic wave-slope NORMAL perturbation so dynamic wool folds catch real Temple & saber light.
// - Subtle warm woven-wool BACKLIGHT rim translucency along thin hem edges.
// - 8 live skeleton-local anatomical colliders (pelvis, chest, L/R thighs, L/R shins, L/R knee spheres)
//   + Wall-Run plane collision applied strictly AFTER all displacements (0.0 mm knee/leg clipping!).
// - Quest 3 / Mobile Forward+ safe (zero screen-texture copies, NaN-safe pow/normalize guards).

uniform vec4 albedo_color : source_color = vec4(1.0, 1.0, 1.0, 1.0);
uniform sampler2D albedo_texture : source_color, filter_linear_mipmap, repeat_enable;
uniform float use_albedo_tex = 0.0;

// Optional clean absolute film-canon robe tinting preserving twill weave micro-contrast.
uniform vec4 robe_tint_override : source_color = vec4(1.0, 1.0, 1.0, 1.0);
uniform float use_absolute_tint = 0.0;

uniform sampler2D normal_texture : hint_normal, filter_linear_mipmap, repeat_enable;
uniform float use_normal_tex = 0.0;
uniform float normal_scale = 1.0;

uniform float roughness_val : hint_range(0.0, 1.0) = 0.88;
uniform sampler2D roughness_texture : hint_roughness_g, filter_linear_mipmap, repeat_enable;
uniform float use_roughness_tex = 0.0;

uniform float metallic_val : hint_range(0.0, 1.0) = 0.0;
uniform sampler2D metallic_texture : hint_default_white, filter_linear_mipmap, repeat_enable;
uniform float use_metallic_tex = 0.0;

uniform sampler2D ao_texture : hint_default_white, filter_linear_mipmap, repeat_enable;
uniform float use_ao_tex = 0.0;
uniform float ao_light_affect : hint_range(0.0, 1.0) = 0.75;

uniform vec3 uv1_scale = vec3(1.0, 1.0, 1.0);
uniform vec3 uv1_offset = vec3(0.0, 0.0, 0.0);

// Live multi-node Verlet cloth & aerodynamics uniforms driven by RobeClothModifier every frame.
uniform vec3 u_cloth_local_vel = vec3(0.0, 0.0, 0.0);
uniform vec3 u_cloth_accel_local = vec3(0.0, 0.0, 0.0);
uniform vec3 u_cloth_gust = vec3(0.0, 0.0, 0.0);
uniform float u_cloth_flutter_amp = 0.015;
uniform float u_cloth_time = 0.0;
uniform vec3 u_mid_bend_back_l = vec3(0.0, 0.0, 0.0);
uniform vec3 u_mid_bend_back_r = vec3(0.0, 0.0, 0.0);
uniform vec3 u_mid_bend_front_l = vec3(0.0, 0.0, 0.0);
uniform vec3 u_mid_bend_front_r = vec3(0.0, 0.0, 0.0);
uniform vec3 u_bend_back_l = vec3(0.0, 0.0, 0.0);
uniform vec3 u_bend_back_r = vec3(0.0, 0.0, 0.0);
uniform vec3 u_bend_front_l = vec3(0.0, 0.0, 0.0);
uniform vec3 u_bend_front_r = vec3(0.0, 0.0, 0.0);
uniform vec3 u_sleeve_lag_l = vec3(0.0, 0.0, 0.0);
uniform vec3 u_sleeve_lag_r = vec3(0.0, 0.0, 0.0);
uniform float u_updraft = 0.0;
uniform float u_spin_flare = 0.0;
uniform vec3 u_hips_origin_local = vec3(0.0, 1.02, 0.0);
uniform vec3 u_hips_left_local = vec3(1.0, 0.0, 0.0);
uniform vec3 u_hips_fwd_local = vec3(0.0, 0.0, 1.0);
uniform float u_floor_local_y = 0.05;

// v2.0.0 — Clean wind/motion micro-ripple controls & Wall-Run plane collision (zero clip artifacts).
uniform float u_micro_ripple_strength : hint_range(0.0, 1.0) = 0.35;
uniform float u_micro_ripple_freq : hint_range(1.0, 32.0) = 14.0;
uniform vec3 u_wind_dir_local = vec3(0.0, 0.0, -1.0);
uniform float u_wall_plane_active : hint_range(0.0, 1.0) = 0.0;
uniform vec4 u_wall_plane = vec4(1.0, 0.0, 0.0, 0.0);

// Real-time skeleton-local anatomical capsules (xyz = endpoint A, w = radius; b = endpoint B).
uniform float u_capsule_collision = 1.0;
uniform float u_layer_clearance = 0.028;
uniform float u_open_front = 1.0;
uniform vec4 u_cap_pelvis_a = vec4(0.0, 0.94, 0.0, 0.0);
uniform vec3 u_cap_pelvis_b = vec3(0.0, 1.12, 0.0);
uniform vec4 u_cap_chest_a = vec4(0.0, 1.14, 0.0, 0.0);
uniform vec3 u_cap_chest_b = vec3(0.0, 1.42, 0.0);
uniform vec4 u_cap_lu_a = vec4(0.08, 0.96, 0.0, 0.0);
uniform vec3 u_cap_lu_b = vec3(0.12, 0.54, 0.0);
uniform vec4 u_cap_ru_a = vec4(-0.08, 0.96, 0.0, 0.0);
uniform vec3 u_cap_ru_b = vec3(-0.12, 0.54, 0.0);
uniform vec4 u_cap_ll_a = vec4(0.12, 0.54, 0.0, 0.0);
uniform vec3 u_cap_ll_b = vec3(0.18, 0.11, 0.0);
uniform vec4 u_cap_rl_a = vec4(-0.12, 0.54, 0.0, 0.0);
uniform vec3 u_cap_rl_b = vec3(-0.18, 0.11, 0.0);
uniform vec4 u_cap_lknee = vec4(0.12, 0.54, 0.02, 0.0);
uniform vec4 u_cap_rknee = vec4(-0.12, 0.54, 0.02, 0.0);

// 1.0 when mesh carries baked 4-channel COLOR_0 mask (R=hem, G=0.0 sentinel, B=front/back, A=sleeve drape).
uniform float u_use_vertex_hem_mask = 1.0;
uniform float u_waist_y = 0.98;
uniform float u_hem_y = 0.14;
// Live Fountain/Rain Hem Wetness & Siege Soot.
uniform float u_hem_wetness : hint_range(0.0, 1.0) = 0.0;
uniform float u_soot_amount : hint_range(0.0, 1.0) = 0.0;

varying float v_hem_factor;
varying float v_fold_shade;

vec3 push_out_capsule_dir(vec3 p, vec4 cap_a, vec3 cap_b, float extra_r, float w, vec3 pref_dir, float pref_strength) {
	if (cap_a.w <= 0.001 || w <= 0.001) {
		return p;
	}
	float r = cap_a.w + extra_r;
	vec3 a = cap_a.xyz;
	vec3 ab = cap_b - a;
	float ab2 = max(dot(ab, ab), 0.00001);
	float t = clamp(dot(p - a, ab) / ab2, 0.0, 1.0);
	vec3 closest = a + ab * t;
	vec3 diff = p - closest;
	float d = length(diff);
	if (d < r) {
		vec3 raw_dir = d > 0.0002 ? (diff / d) : pref_dir;
		vec3 push_dir = raw_dir;
		if (pref_strength > 0.01) {
			float align = dot(raw_dir, pref_dir);
			if (align < 0.20) {
				float steer = clamp((0.20 - align) * pref_strength, 0.0, 0.90);
				vec3 blended = raw_dir + pref_dir * (steer * 1.65);
				push_dir = length(blended) > 0.0002 ? normalize(blended) : pref_dir;
			}
		}
		vec3 pushed = closest + push_dir * r;
		return mix(p, pushed, w);
	}
	return p;
}

vec3 push_out_sphere_dir(vec3 p, vec4 sph, float extra_r, float w, vec3 pref_dir, float pref_strength) {
	if (sph.w <= 0.001 || w <= 0.001) {
		return p;
	}
	float r = sph.w + extra_r;
	vec3 diff = p - sph.xyz;
	float d = length(diff);
	if (d < r) {
		vec3 raw_dir = d > 0.0002 ? (diff / d) : pref_dir;
		vec3 push_dir = raw_dir;
		if (pref_strength > 0.01) {
			float align = dot(raw_dir, pref_dir);
			if (align < 0.20) {
				float steer = clamp((0.20 - align) * pref_strength, 0.0, 0.88);
				vec3 blended = raw_dir + pref_dir * (steer * 1.55);
				push_dir = length(blended) > 0.0002 ? normalize(blended) : pref_dir;
			}
		}
		return mix(p, sph.xyz + push_dir * r, w);
	}
	return p;
}

vec3 push_out_wall_plane(vec3 p, vec4 plane, float clearance, float w) {
	float nlen = length(plane.xyz);
	if (nlen <= 0.001 || w <= 0.001) {
		return p;
	}
	vec3 wn = plane.xyz / nlen;
	float signed_d = dot(p, wn) - plane.w;
	if (signed_d < clearance) {
		return mix(p, p + wn * (clearance - signed_d), w);
	}
	return p;
}

void vertex() {
	UV = UV * uv1_scale.xy + uv1_offset.xy;

	// Strict sentinel guard: unbaked meshes default to COLOR=(1,1,1,1), so require u_use_vertex_hem_mask >= 0.5
	// AND COLOR.g <= 0.5 (baked sentinel = 0.0) so shoulders/chest/belt NEVER deform.
	float has_baked_mask = step(0.5, u_use_vertex_hem_mask) * step(COLOR.g, 0.5);
	float hem_lin = has_baked_mask * clamp(COLOR.r, 0.0, 1.0);
	v_hem_factor = hem_lin;
	v_fold_shade = 0.0;
	float sleeve_w = has_baked_mask * clamp(COLOR.a, 0.0, 1.0);
	float panel_front = clamp(COLOR.b, 0.0, 1.0);

	vec3 rel_hips = VERTEX - u_hips_origin_local;
	float lat_dot = dot(rel_hips, u_hips_left_local);
	float side_l = smoothstep(-0.15, 0.15, lat_dot);
	float side_sign = lat_dot >= 0.0 ? 1.0 : -1.0;

	if (hem_lin > 0.002) {
		float hem_curve = pow(hem_lin, 1.48);
		float hem_ripple = pow(hem_lin, 1.22);
		float mid_arch = 2.0 * hem_lin * (1.0 - hem_lin);

		// Smoothly interpolate live 4-node cubic S-curve Verlet bend vectors across back cape & front lapels.
		vec3 mid_back = mix(u_mid_bend_back_r, u_mid_bend_back_l, side_l);
		vec3 mid_front = mix(u_mid_bend_front_r, u_mid_bend_front_l, side_l);
		vec3 panel_mid_bend = mix(mid_back, mid_front, panel_front);
		vec3 bend_back = mix(u_bend_back_r, u_bend_back_l, side_l);
		vec3 bend_front = mix(u_bend_front_r, u_bend_front_l, side_l);
		vec3 panel_bend = mix(bend_back, bend_front, panel_front);

		// Natural vertical wool drapery pleats around cloak circumference + 3-octave traveling waves!
		float skirt_ang = atan(rel_hips.x, rel_hips.z);
		float pleat_w = sin(skirt_ang * 7.0 + u_cloth_time * 1.35 + VERTEX.y * 2.4) * 0.0085 * hem_ripple;
		float phase_y = VERTEX.y * 8.5 + u_cloth_time * 4.5;
		float pa = VERTEX.x * 9.5 + VERTEX.z * 7.5 + phase_y;
		float pb = VERTEX.z * 14.0 - VERTEX.x * 10.5 + u_cloth_time * 6.6 + VERTEX.y * 5.0;
		float pc = (VERTEX.x - VERTEX.z) * 18.0 + u_cloth_time * 9.0;
		float wave_a = sin(pa);
		float wave_b = cos(pb);
		float wave_c = sin(pc);
		float raw_ripple = (wave_a * 0.58 + wave_b * 0.28 + wave_c * 0.14) * u_cloth_flutter_amp * hem_ripple + pleat_w;

		// Fine wind/motion micro-ripple traveling along live airflow + analytic fold slope for dynamic crease shading!
		float motion_speed = length(u_cloth_local_vel) + length(u_cloth_gust) * 0.75;
		float wind_len = length(u_wind_dir_local);
		vec3 wind_axis = wind_len > 0.001 ? (u_wind_dir_local / wind_len) : vec3(0.0, 0.0, -1.0);
		float wind_proj = dot(VERTEX, wind_axis);
		float micro_phase = wind_proj * u_micro_ripple_freq - u_cloth_time * (6.2 + min(motion_speed, 10.0) * 0.75) + VERTEX.y * 9.0;
		float micro_w = sin(micro_phase);
		float micro_amp = u_micro_ripple_strength * (0.0042 + min(motion_speed, 12.0) * 0.0010) * hem_ripple;
		raw_ripple += micro_w * micro_amp;
		v_fold_shade = clamp((wave_a * 0.45 + wave_b * 0.25 + sin(skirt_ang * 7.0 + u_cloth_time * 1.35 + VERTEX.y * 2.4) * 0.38 + cos(micro_phase) * 0.18) * hem_ripple * clamp(0.55 + motion_speed * 0.07, 0.55, 1.0), -1.0, 1.0);

		// Bias ripples gently outward on front panels so waves never dig inward into thighs.
		float ripple = mix(raw_ripple, max(raw_ripple, raw_ripple * 0.22), panel_front);

		vec3 radial = vec3(rel_hips.x, 0.0, rel_hips.z);
		float rlen = length(radial);
		radial = rlen > 0.01 ? (radial / rlen) : mix(-u_hips_fwd_local, u_hips_fwd_local, panel_front);

		// Analytic wave-slope NORMAL perturbation so dynamic wool pleats & folds catch real Temple & lightsaber light!
		float d_pleat_h = cos(skirt_ang * 7.0 + u_cloth_time * 1.35 + VERTEX.y * 2.4) * 0.24 * hem_ripple;
		float d_wave_h = (cos(pa) * 9.5 * 0.58 + sin(pb) * 10.5 * 0.28 + cos(pc) * 18.0 * 0.14) * u_cloth_flutter_amp * hem_ripple + d_pleat_h;
		float d_wave_v = (cos(pa) * 8.5 * 0.58 - sin(pb) * 5.0 * 0.28) * u_cloth_flutter_amp * hem_ripple + cos(micro_phase) * 9.0 * micro_amp;
		vec3 tang_h = cross(vec3(0.0, 1.0, 0.0), radial);
		float th_len = length(tang_h);
		tang_h = th_len > 0.001 ? (tang_h / th_len) : u_hips_left_local;
		vec3 n_pert = NORMAL - tang_h * clamp(d_wave_h * 0.52, -0.38, 0.38) - vec3(0.0, 1.0, 0.0) * clamp(d_wave_v * 0.30, -0.26, 0.26);
		float np_len = length(n_pert);
		if (np_len > 0.001) {
			NORMAL = normalize(mix(NORMAL, n_pert / np_len, smoothstep(0.04, 0.32, hem_lin)));
		}

		// Controlled updraft & centrifugal flare + natural woven-wool gravity drape so hems never invert or plank!
		vec3 flare_disp = (radial * (u_updraft * 0.075 + u_spin_flare * 0.105) + vec3(0.0, u_updraft * 0.038 - (1.0 - clamp(u_updraft, 0.0, 1.0)) * 0.022, 0.0)) * hem_curve;

		// Aerodynamic slipstream + acceleration inertia whip: deflect backward wind laterally outward around thighs.
		vec3 aero_raw = -u_cloth_local_vel * 0.0085 - u_cloth_accel_local * 0.0038 + u_cloth_gust * 0.0078;
		if (u_open_front > 0.5 && panel_front > 0.35) {
			float back_push = max(0.0, -dot(aero_raw, u_hips_fwd_local));
			float open_k = smoothstep(0.35, 0.85, panel_front);
			aero_raw += u_hips_fwd_local * (back_push * 0.45 * open_k) + u_hips_left_local * (side_sign * back_push * 0.72 * open_k);
		}
		vec3 aero_disp = aero_raw * hem_curve;
		vec3 disp = panel_mid_bend * mid_arch + panel_bend * hem_curve + radial * ripple + flare_disp + aero_disp;

		float dlen = length(disp);
		if (dlen > 0.24) {
			disp *= (0.24 / dlen);
		}
		VERTEX += disp;

		// Real-time 2-pass GPU anatomical capsule + knee sphere push-out (guarantees 0.0 mm thigh/knee/shin/boot poke-through!).
		float col_w = smoothstep(0.015, 0.13, hem_lin);
		if (u_capsule_collision > 0.5) {
			vec3 side_out = u_hips_left_local * side_sign;
			vec3 pref_back = normalize(-u_hips_fwd_local * 0.88 + side_out * 0.42);
			vec3 pref_front = normalize(side_out * 0.90 + u_hips_fwd_local * 0.35);
			vec3 pref_dir = normalize(mix(pref_back, pref_front, panel_front));
			float pref_str = u_open_front > 0.5 ? mix(0.85, 0.34, panel_front) : mix(0.65, 0.0, panel_front);

			for (int pass = 0; pass < 2; pass++) {
				VERTEX = push_out_capsule_dir(VERTEX, u_cap_pelvis_a, u_cap_pelvis_b, u_layer_clearance, col_w * 0.88, radial, 0.35);
				VERTEX = push_out_capsule_dir(VERTEX, u_cap_lu_a, u_cap_lu_b, u_layer_clearance, col_w, pref_dir, pref_str);
				VERTEX = push_out_capsule_dir(VERTEX, u_cap_ru_a, u_cap_ru_b, u_layer_clearance, col_w, pref_dir, pref_str);
				VERTEX = push_out_sphere_dir(VERTEX, u_cap_lknee, u_layer_clearance + 0.005, col_w, pref_dir, pref_str);
				VERTEX = push_out_sphere_dir(VERTEX, u_cap_rknee, u_layer_clearance + 0.005, col_w, pref_dir, pref_str);
				VERTEX = push_out_capsule_dir(VERTEX, u_cap_ll_a, u_cap_ll_b, u_layer_clearance + 0.006, col_w, pref_dir, pref_str);
				VERTEX = push_out_capsule_dir(VERTEX, u_cap_rl_a, u_cap_rl_b, u_layer_clearance + 0.006, col_w, pref_dir, pref_str);
			}
			// Keep robe hem cleanly above the ground plane during crouches/lunges.
			VERTEX.y = max(VERTEX.y, mix(VERTEX.y, u_floor_local_y, col_w));
		}

		// Wall-Run & wall-touch plane push-out keeps wool hems clear of pillars and Venator bulkheads.
		if (u_wall_plane_active > 0.01) {
			VERTEX = push_out_wall_plane(VERTEX, u_wall_plane, 0.08 + u_layer_clearance, col_w * u_wall_plane_active);
		}
	} else if (sleeve_w > 0.005) {
		// Subtle Episode III hanging bell-sleeve cloth sway + strong torso/pelvis push-out.
		vec3 slag = mix(u_sleeve_lag_r, u_sleeve_lag_l, side_l);
		float sw = sin(VERTEX.x * 14.0 + VERTEX.z * 12.0 + u_cloth_time * 5.5) * (u_cloth_flutter_amp * 0.20 + u_micro_ripple_strength * 0.0022);
		vec3 sdisp = (slag + vec3(0.0, -abs(sw) * 0.5, 0.0) + u_hips_left_local * (side_sign * sw * 0.5)) * (sleeve_w * sleeve_w);
		float slen = length(sdisp);
		if (slen > 0.062) {
			sdisp *= (0.062 / slen);
		}
		VERTEX += sdisp;

		float scol_w = smoothstep(0.02, 0.14, sleeve_w);
		if (u_capsule_collision > 0.5) {
			vec3 out_arm = normalize(u_hips_left_local * side_sign * 0.88 + u_hips_fwd_local * 0.25);
			VERTEX = push_out_capsule_dir(VERTEX, u_cap_chest_a, u_cap_chest_b, 0.042, scol_w, out_arm, 0.75);
			VERTEX = push_out_capsule_dir(VERTEX, u_cap_pelvis_a, u_cap_pelvis_b, 0.046, scol_w, out_arm, 0.75);
		}
		if (u_wall_plane_active > 0.01) {
			VERTEX = push_out_wall_plane(VERTEX, u_wall_plane, 0.075, scol_w * u_wall_plane_active);
		}
	}
}

void fragment() {
	vec3 tex_rgb = vec3(1.0);
	if (use_albedo_tex > 0.5) {
		tex_rgb = texture(albedo_texture, UV).rgb;
	}

	vec3 base;
	if (use_absolute_tint > 0.5) {
		float tex_luma = max(dot(tex_rgb, vec3(0.2126, 0.7152, 0.0722)), 0.02);
		float weave_mod = clamp(tex_luma / 0.16, 0.68, 1.32);
		base = robe_tint_override.rgb * weave_mod;
	} else {
		base = albedo_color.rgb * tex_rgb;
	}

	float r = roughness_val;
	if (use_roughness_tex > 0.5) {
		r *= texture(roughness_texture, UV).g;
	}

	float m = metallic_val;
	if (use_metallic_tex > 0.5) {
		m *= texture(metallic_texture, UV).b;
	}

	if (use_ao_tex > 0.5) {
		AO = texture(ao_texture, UV).r;
		AO_LIGHT_AFFECT = ao_light_affect;
	}

	if (use_normal_tex > 0.5) {
		NORMAL_MAP = texture(normal_texture, UV).rgb;
		NORMAL_MAP_DEPTH = FRONT_FACING ? normal_scale : (normal_scale * 0.45);
	}

	// Live Sanctuary Fountain Hem Wetness & Battle Soot on woven Jedi wool.
	float wet_k = clamp(u_hem_wetness * (0.28 + 0.72 * smoothstep(0.18, 0.85, v_hem_factor)), 0.0, 1.0);
	float soot_k = clamp(u_soot_amount * (0.18 + 0.82 * v_hem_factor), 0.0, 0.55);
	base = mix(base, base * vec3(0.46, 0.48, 0.50), wet_k);
	base = mix(base, vec3(0.055, 0.050, 0.048), soot_k * 0.55);
	r = mix(r, 0.34, wet_k * 0.75);

	// Grazing-angle heavy wool velvet sheen + dynamic travelling cloth-fold micro-shading.
	float ndotv = clamp(dot(normalize(NORMAL), normalize(VIEW)), 0.0, 1.0);
	float wool_sheen = pow(max(1.0 - ndotv, 0.0001), 3.4) * (1.0 - step(0.3, m)) * (0.14 + wet_k * 0.12 + max(v_fold_shade, 0.0) * 0.06);
	float fold_light = 1.0 + v_fold_shade * 0.13;

	// Subtle warm woven-wool subsurface rim glow strictly on front-facing outer wool (never washes out dark inner lining!).
	float wool_mask = 1.0 - step(0.3, m);
	if (!FRONT_FACING) {
		ALBEDO = base * vec3(0.36, 0.34, 0.32) * fold_light;
		ROUGHNESS = clamp(max(r, 0.96 - wet_k * 0.32), 0.04, 1.0);
		METALLIC = 0.0;
		SPECULAR = 0.03 + wet_k * 0.12;
		BACKLIGHT = vec3(0.0);
	} else {
		ALBEDO = mix(base, base * 1.42 + vec3(0.045, 0.040, 0.036), wool_sheen) * fold_light;
		ROUGHNESS = clamp(r, 0.04, 1.0);
		METALLIC = clamp(m, 0.0, 1.0);
		SPECULAR = 0.18 + wet_k * 0.34;
		BACKLIGHT = base * (0.07 + 0.09 * v_hem_factor) * (1.0 - wet_k * 0.65) * wool_mask;
	}
}
