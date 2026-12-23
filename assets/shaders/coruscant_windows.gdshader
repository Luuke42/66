shader_type spatial;
render_mode specular_schlick_ggx;

// Coruscant night skyline facade shader with warm amber & cool cyan window clusters.
uniform vec4 wall_color : source_color = vec4(0.04, 0.045, 0.06, 1.0);
uniform vec4 warm_window : source_color = vec4(1.0, 0.66, 0.28, 1.0);
uniform vec4 cool_window : source_color = vec4(0.45, 0.72, 1.0, 1.0);
uniform float window_density : hint_range(0.1, 0.9) = 0.45;
uniform float emissive_power : hint_range(0.5, 6.0) = 2.4;

float hash21(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}

void fragment() {
    vec2 grid = vec2(22.0, 48.0);
    vec2 cell = floor(UV * grid);
    vec2 local = fract(UV * grid);
    float lit = step(1.0 - window_density, hash21(cell));
    float mask_x = smoothstep(0.16, 0.24, local.x) * smoothstep(0.84, 0.76, local.x);
    float mask_y = smoothstep(0.24, 0.32, local.y) * smoothstep(0.76, 0.68, local.y);
    float win = lit * mask_x * mask_y;
    float tone = hash21(cell + vec2(17.3, 9.1));
    vec3 win_col = mix(warm_window.rgb, cool_window.rgb, smoothstep(0.78, 0.95, tone));
    ALBEDO = wall_color.rgb;
    ROUGHNESS = 0.68;
    METALLIC = 0.25;
    EMISSION = win_col * win * emissive_power * (0.65 + 0.55 * hash21(cell + 3.7));
}
