shader_type spatial;
render_mode unshaded, blend_add, cull_disabled, depth_draw_never, shadows_disabled;

// Order 66 v2.0.0 — Synapse-Grade Curved Force Telekinesis Tether Ribbon Shader.
// UV.x: 0.0 = Jedi palm origin -> 1.0 = held target anchor.
// UV.y: 0.0..1.0 across camera-facing ribbon width (0.5 = center axis).
// Dual braided sinusoidal plasma filaments + soft transverse edge taper + smooth end-caps.
// Quest 3 / Mobile Forward+ safe (zero screen-texture reads).

uniform vec4 tether_color : source_color = vec4(0.35, 0.85, 1.0, 1.0);
uniform float tension : hint_range(0.0, 1.0) = 0.3;
uniform float crush_amount : hint_range(0.0, 1.0) = 0.0;
uniform float intensity : hint_range(0.0, 4.0) = 1.6;
uniform float scroll_speed : hint_range(0.0, 10.0) = 3.5;

void fragment() {
	float u = clamp(UV.x, 0.0, 1.0);
	float v = UV.y * 2.0 - 1.0;

	// Smooth palm & target end-cap envelope + soft transverse edge falloff (zero hard quad borders).
	float end_cap = smoothstep(0.0, 0.09, u) * smoothstep(1.0, 0.88, u);
	float edge_taper = smoothstep(1.0, 0.18, abs(v));

	// Tension pulls the braided filaments tighter; crush accelerates energy flow and adds high-freq tremor.
	float strain = clamp(tension * 0.65 + crush_amount * 0.55, 0.0, 1.0);
	float flow_t = TIME * scroll_speed * (1.0 + tension * 0.85 + crush_amount * 1.65);
	float arch_env = sin(u * 3.14159265);
	float braid_amp = mix(0.38, 0.13, strain) * (0.25 + 0.75 * arch_env);
	float braid_freq = mix(10.5, 22.0, strain);

	float tremor = sin(u * 56.0 - TIME * 42.0) * 0.048 * (tension * 0.45 + crush_amount);
	float wave_a = sin(u * braid_freq - flow_t) * braid_amp + tremor;
	float wave_b = sin(u * (braid_freq * 1.17) - flow_t * 1.28 + 3.14159265) * braid_amp * 0.92 - tremor;

	float d_a = abs(v - wave_a);
	float d_b = abs(v - wave_b);
	float sharp = mix(20.0, 38.0, strain);
	float filament_a = exp(-d_a * d_a * sharp);
	float filament_b = exp(-d_b * d_b * (sharp * 1.08));

	// Central plasma spine + soft volumetric sheath.
	float core_spine = exp(-v * v * mix(9.5, 19.0, strain)) * (0.45 + 0.42 * strain);
	float outer_sheath = exp(-v * v * 3.2) * 0.34;

	// Traveling kinetic energy waves & crush compression knots flowing along UV.x.
	float flow_ripple = 0.76 + 0.24 * sin(u * 24.0 - flow_t * 2.1);
	float surge_knot = pow(max(0.5 + 0.5 * sin(u * 12.0 - flow_t * 1.55), 0.0001), 4.0) * (0.28 + 0.52 * crush_amount);

	float hot_core = clamp((filament_a + filament_b) * 0.72 + core_spine * 0.48, 0.0, 1.0);
	float energy = (filament_a * 0.95 + filament_b * 0.85 + core_spine + outer_sheath) * (flow_ripple + surge_knot);

	// Shift from cool Force cyan toward superheated amber-white during Telekinetic Crush.
	vec3 crush_amber = vec3(1.0, 0.52, 0.14);
	vec3 white_hot = vec3(1.0, 0.96, 0.88);
	vec3 base_rgb = mix(tether_color.rgb, crush_amber, smoothstep(0.10, 0.82, crush_amount));
	vec3 col = mix(base_rgb, white_hot, clamp(hot_core * (0.58 + 0.34 * crush_amount), 0.0, 0.94));

	float mask = clamp(end_cap * edge_taper * COLOR.a * tether_color.a, 0.0, 1.0);
	float boost = intensity * (1.0 + tension * 0.35 + crush_amount * 0.75);

	ALBEDO = col * energy * boost * mask;
	ALPHA = clamp(energy * mask * 0.74, 0.0, 0.96);
}
