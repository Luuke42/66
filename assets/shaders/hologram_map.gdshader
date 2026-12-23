shader_type spatial;
render_mode unshaded, cull_disabled, blend_add, depth_draw_never, shadows_disabled;

// Star Wars Holomap projection shader (scanlines, fresnel rim, subtle flicker).
uniform vec4 holo_color : source_color = vec4(0.18, 0.68, 1.0, 1.0);
uniform float brightness : hint_range(0.5, 6.0) = 2.6;
uniform float scanline_density : hint_range(20.0, 240.0) = 90.0;
uniform float base_alpha : hint_range(0.05, 1.0) = 0.42;

void fragment() {
    float fresnel = pow(1.0 - abs(dot(normalize(NORMAL), normalize(VIEW))), 2.2);
    float scan = 0.65 + 0.35 * sin(UV.y * scanline_density - TIME * 4.2);
    float band = smoothstep(0.92, 1.0, sin(UV.y * 6.0 - TIME * 1.4));
    float flicker = 0.92 + 0.08 * sin(TIME * 37.0);
    float alpha = clamp((base_alpha + fresnel * 0.55 + band * 0.3) * scan * flicker, 0.0, 1.0);
    ALBEDO = holo_color.rgb * brightness * (0.7 + fresnel * 0.8 + band * 0.5);
    ALPHA = alpha;
}
