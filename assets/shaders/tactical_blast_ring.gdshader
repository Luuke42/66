shader_type spatial;
render_mode unshaded, depth_draw_never, cull_disabled, shadows_disabled;

// Order 66 v2.0.0 — The Division 2 3D World Tactical Grenade Blast Perimeter Ring.
// Razor-crisp outer lethal perimeter ring + concentric expanding radial fuse-fill wave
// (r <= fuse_progress) + segmented tactical warning ticks. Zero text, 100% diegetic.
// Quest 3 / Mobile Forward+ safe.

uniform float fuse_progress : hint_range(0.0, 1.0) = 0.0;
uniform vec4 ring_color : source_color = vec4(1.0, 0.22, 0.08, 1.0);
uniform float inner_alpha : hint_range(0.0, 0.5) = 0.09;
uniform float pulse_rate : hint_range(0.5, 16.0) = 4.0;

void fragment() {
	vec2 p = UV * 2.0 - vec2(1.0);
	float r = length(p);
	if (r > 1.0) {
		discard;
	}

	float ang = atan(p.y, p.x);
	float fp = clamp(fuse_progress, 0.0, 1.0);

	// Escalating urgency heartbeat as fuse approaches detonation.
	float urgency = mix(1.0, 2.35, fp * fp);
	float pulse = 0.76 + 0.24 * sin(TIME * pulse_rate * urgency * 3.14159265);

	// 1. Razor-crisp outer lethal blast perimeter ring.
	float outer_ring = smoothstep(0.935, 0.964, r) * smoothstep(1.0, 0.986, r);
	float outer_core = exp(-pow((r - 0.972) / 0.011, 2.0));

	// 2. Subtle segmented radial warning ticks + 4 cardinal alignment notches inside perimeter.
	float tick_band = smoothstep(0.875, 0.890, r) * smoothstep(0.936, 0.922, r);
	float tick_seg = smoothstep(0.76, 0.92, cos(ang * 24.0));
	float cardinal_band = smoothstep(0.830, 0.848, r) * smoothstep(0.945, 0.932, r);
	float cardinal_notch = smoothstep(0.96, 0.992, cos(ang * 4.0));
	float ticks = max(tick_band * tick_seg * 0.58, cardinal_band * cardinal_notch * 0.85);

	// 3. Concentric expanding radial fuse-fill wave (r <= fuse_progress) + bright leading wavefront crest.
	float fill_mask = (1.0 - smoothstep(max(fp - 0.024, 0.0), fp + 0.008, r)) * smoothstep(0.005, 0.03, fp);
	float wave_crest = exp(-pow((r - fp) / 0.026, 2.0)) * smoothstep(0.01, 0.05, fp) * smoothstep(1.0, 0.95, r);
	float fill_radial_grad = mix(0.45, 1.0, clamp(r / max(fp, 0.05), 0.0, 1.0));

	// Ultra-clean translucent interior danger glaze so floor tiles/stripes stay readable underneath.
	float base_disc = (1.0 - smoothstep(0.88, 0.97, r)) * inner_alpha * (0.28 + 0.34 * smoothstep(0.0, 0.95, r));
	float fuse_disc = fill_mask * (inner_alpha * 0.78) * fill_radial_grad * (0.85 + 0.25 * pulse);

	// Shift outer rim & advancing crest toward incandescent orange-white near detonation.
	vec3 hot_white = vec3(1.0, 0.88, 0.70);
	float critical_hot = smoothstep(0.72, 1.0, fp) * (0.42 + 0.38 * pulse);
	float highlight_k = clamp(outer_core * 0.45 + wave_crest * 0.65 + critical_hot * (outer_ring + wave_crest), 0.0, 0.92);
	vec3 col = mix(ring_color.rgb, hot_white, highlight_k);

	float line_alpha = clamp(outer_ring * 0.95 + outer_core * 0.72 + ticks * 0.78 + wave_crest * 0.90, 0.0, 1.0);
	float total_alpha = clamp(max(line_alpha * (0.86 + 0.14 * pulse), base_disc + fuse_disc), 0.0, 0.94) * ring_color.a;

	ALBEDO = col * (0.85 + line_alpha * (0.95 + outer_core * 0.95 + wave_crest * 1.25 + critical_hot * 0.55));
	ALPHA = total_alpha;
}
