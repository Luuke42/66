shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_never, shadows_disabled;

// Order 66 v2.0.0 — PC Forward+ Exclusive Optical Force Air-Refraction Distortion Ring.
// STRICTLY GATED OFF ON QUEST 3 / MOBILE (fall back to zero-copy force_distortion.gdshader!).
// Samples hint_screen_texture with radial shockwave UV displacement, subtle chromatic dispersion,
// and a crisp cyan Fresnel/Mach crest for Force Push funnels, Crush lenses, and Wall-Splat waves.

uniform sampler2D screen_tex : hint_screen_texture, repeat_disable, filter_linear_mipmap;
uniform vec4 tint_color : source_color = vec4(0.32, 0.80, 1.0, 1.0);
uniform float strength : hint_range(0.0, 4.0) = 1.0;
uniform float fade : hint_range(0.0, 1.0) = 1.0;
uniform float refract_strength : hint_range(0.0, 0.06) = 0.016;
uniform float chroma_offset : hint_range(0.0, 0.01) = 0.0022;
uniform float ring_radius : hint_range(0.1, 0.95) = 0.78;
uniform float ring_width : hint_range(0.03, 0.45) = 0.16;
uniform float floor_y = -100.0;

varying float v_world_y;

void vertex() {
	v_world_y = (MODEL_MATRIX * vec4(VERTEX, 1.0)).y;
}

void fragment() {
	vec2 centered = UV * 2.0 - vec2(1.0);
	float r = length(centered);
	float ang = atan(centered.y, centered.x);

	float outer_clip = smoothstep(1.0, 0.89, r);
	float floor_fade = smoothstep(floor_y - 0.05, floor_y + 0.55, v_world_y);

	// Dual radial shockwave compression wave + subtle azimuthal air shear ripples.
	float w_safe = max(ring_width, 0.02);
	float primary_ring = exp(-pow((r - ring_radius) / w_safe, 2.0));
	float secondary_ring = exp(-pow((r - ring_radius * 0.66) / (w_safe * 0.72), 2.0)) * 0.36;
	float hot_crest = exp(-pow((r - ring_radius) / 0.024, 2.0));
	float shear = 0.76 + 0.24 * sin(r * 34.0 - TIME * 22.0 + sin(ang * 6.0 + TIME * 3.0) * 0.4);

	// View-space Fresnel crest adds crisp optical rim lensing on curved spheres & glancing rings.
	float ndv = clamp(abs(dot(normalize(NORMAL), normalize(VIEW))), 0.0, 1.0);
	float fresnel = pow(max(1.0 - ndv, 0.0001), 2.4);

	float mask = clamp((primary_ring + secondary_ring) * shear * outer_clip, 0.0, 1.0);
	float env = mask * floor_fade * clamp(fade, 0.0, 1.0) * clamp(strength, 0.0, 2.5);

	// Radial optical air warp with subtle 3-channel chromatic dispersion.
	vec2 rad_dir = r > 0.0001 ? (centered / r) : vec2(0.0);
	vec2 warp_uv = rad_dir * refract_strength * env;
	vec2 ca_uv = rad_dir * chroma_offset * env;

	float r_ch = texture(screen_tex, clamp(SCREEN_UV + warp_uv + ca_uv, vec2(0.002), vec2(0.998))).r;
	float g_ch = texture(screen_tex, clamp(SCREEN_UV + warp_uv, vec2(0.002), vec2(0.998))).g;
	float b_ch = texture(screen_tex, clamp(SCREEN_UV + warp_uv - ca_uv, vec2(0.002), vec2(0.998))).b;
	vec3 refracted = vec3(r_ch, g_ch, b_ch);

	// Crisp luminous cyan Fresnel / Mach crest overlaid over the optically warped background.
	vec3 crest_rgb = mix(tint_color.rgb, vec3(0.86, 0.97, 1.0), clamp(hot_crest * 0.70, 0.0, 1.0));
	float crest_glow = (hot_crest * 0.52 + fresnel * primary_ring * 0.38) * outer_clip * floor_fade * fade * strength;

	ALBEDO = refracted + crest_rgb * crest_glow;
	ALPHA = clamp(env * 0.88 + hot_crest * outer_clip * floor_fade * fade * 0.45, 0.0, 0.92);
}
