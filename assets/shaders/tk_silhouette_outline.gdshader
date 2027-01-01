shader_type spatial;
render_mode unshaded, cull_front, depth_draw_never, shadows_disabled, blend_mix;

// Order 66 v3.1.0 — Subtle Diegetic Force Grip Silhouette Outline ("Umriss").
// Chained via next_pass on VfxManager.set_tk_highlight() so EVERY liftable target
// (flat-sided crates, power cells, thermal detonators, boulders, and 501st Clone Troopers)
// shows a refined, distance-compensated Force-cyan contour around its exact silhouette.
// Depth testing stays ENABLED so outlines never bleed through Temple pillars or walls.
// Quest 3 / Mobile Forward+ stereo-safe (zero screen-texture copies, zero dynamic loops).

uniform vec4 outline_color : source_color = vec4(0.42, 0.88, 1.0, 0.54);
uniform float outline_width : hint_range(0.0, 3.0) = 0.92;
uniform float pulse_speed : hint_range(0.0, 12.0) = 2.2;
uniform float crush_amount : hint_range(0.0, 1.0) = 0.0;
// 0.24 on rigid PhysicsProps/Detonators bridges sharp 90-deg box corners cleanly; 0.0 on skinned characters.
uniform float use_radial_corner_bridge : hint_range(0.0, 0.5) = 0.0;

void vertex() {
	vec3 world_p = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	float cam_dist = length(CAMERA_POSITION_WORLD - world_p);
	// Subtle ~2-3 px screen-consistent contour thickness from 1.2 m VR close-up out to 18 m range.
	float world_thick = clamp(cam_dist * 0.0034 * outline_width, 0.0032, 0.022);
	if (crush_amount > 0.02) {
		float tremor = sin(world_p.y * 42.0 + TIME * 46.0) * cos(world_p.x * 36.0 - TIME * 38.0);
		world_thick += tremor * 0.0020 * crush_amount;
	}

	float nlen = length(NORMAL);
	vec3 extrude_dir = nlen > 0.0001 ? (NORMAL / nlen) : vec3(0.0, 1.0, 0.0);
	float vlen = length(VERTEX);
	if (use_radial_corner_bridge > 0.01 && vlen > 0.001) {
		vec3 blended = mix(extrude_dir, VERTEX / vlen, use_radial_corner_bridge);
		float blen = length(blended);
		if (blen > 0.0001) {
			extrude_dir = blended / blen;
		}
	}

	// Compensate cleanly for scaled props/meshes so world contour width stays uniform.
	vec3 inv_scale = vec3(
		1.0 / max(length(MODEL_MATRIX[0].xyz), 0.01),
		1.0 / max(length(MODEL_MATRIX[1].xyz), 0.01),
		1.0 / max(length(MODEL_MATRIX[2].xyz), 0.01)
	);
	VERTEX += extrude_dir * (world_thick * inv_scale);
}

void fragment() {
	float pulse = 0.88 + 0.12 * sin(TIME * max(pulse_speed, 0.01) * (1.0 + crush_amount * 2.4));
	vec3 amber_hot = vec3(1.0, 0.58, 0.18);
	vec3 white_hot = vec3(1.0, 0.96, 0.86);
	vec3 col = mix(outline_color.rgb, amber_hot, smoothstep(0.08, 0.72, crush_amount));
	col = mix(col, white_hot, smoothstep(0.62, 1.0, crush_amount) * 0.55);

	ALBEDO = col * (0.94 + 0.16 * pulse + crush_amount * 0.35);
	ALPHA = clamp(outline_color.a * pulse, 0.0, 0.88);
}
