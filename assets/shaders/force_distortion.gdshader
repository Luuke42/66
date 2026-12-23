shader_type spatial;
render_mode unshaded, cull_disabled, blend_add, depth_draw_never, shadows_disabled;

// Expanding kinetic Force Push / Grab shimmer ring.
uniform vec4 tint_color : source_color = vec4(0.62, 0.82, 1.0, 1.0);
uniform float strength : hint_range(0.0, 3.0) = 1.0;
uniform float fade : hint_range(0.0, 1.0) = 1.0;

void fragment() {
    vec2 centered = UV * 2.0 - 1.0;
    float r = length(centered);
    float ring = smoothstep(0.55, 0.78, r) * smoothstep(1.0, 0.82, r);
    float ripples = 0.5 + 0.5 * sin(r * 26.0 - TIME * 18.0);
    float inner = smoothstep(0.8, 0.0, r) * 0.14 * ripples;
    float a = clamp((ring * 0.85 + inner) * strength * fade, 0.0, 1.0);
    ALBEDO = tint_color.rgb * (1.8 * strength);
    ALPHA = a;
}
