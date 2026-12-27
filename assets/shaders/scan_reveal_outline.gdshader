shader_type spatial;
render_mode unshaded, blend_add, depth_test_disabled, depth_draw_never, cull_back, shadows_disabled;

// Battlefront II (2017) Tactical Scan Dart / Recon Pulse through-wall silhouette highlight.
// Applied transiently via material_overlay on scanned Jedi so stealth threats reveal crisply through walls.
uniform vec4 reveal_color : source_color = vec4(1.0, 0.16, 0.12, 1.0);
uniform float reveal_strength : hint_range(0.0, 1.5) = 1.0;

void fragment() {
	float ndotv = clamp(abs(dot(normalize(NORMAL), normalize(VIEW))), 0.0, 1.0);
	float fresnel = pow(1.0 - ndotv, 2.2);
	// Subtle animated holographic scanline band sweeping vertically across the target silhouette
	float scan = 0.78 + 0.22 * sin(FRAGCOORD.y * 0.55 - TIME * 9.0);
	float pulse = 0.88 + 0.12 * sin(TIME * 6.5);
	float intensity = (0.24 + fresnel * 1.45) * scan * pulse * reveal_strength;
	ALBEDO = reveal_color.rgb * intensity;
	ALPHA = clamp(intensity * 0.62, 0.0, 0.88);
}
