shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled;

// Blinding white-core HDR lightsaber plasma blade shader with subtle energy flicker.
uniform vec4 blade_color : source_color = vec4(0.18, 0.55, 1.0, 1.0);
uniform float core_intensity : hint_range(1.0, 20.0) = 9.5;
uniform float edge_intensity : hint_range(1.0, 12.0) = 4.2;
uniform float flicker_speed : hint_range(0.0, 60.0) = 28.0;
uniform float flicker_amount : hint_range(0.0, 0.3) = 0.06;
uniform float ignition : hint_range(0.0, 1.0) = 1.0;

void fragment() {
    float view_dot = abs(dot(normalize(NORMAL), normalize(VIEW)));
    float core = smoothstep(0.66, 0.94, view_dot);
    float rim = smoothstep(0.05, 0.78, view_dot);
    float pulse = 1.0 + sin(TIME * flicker_speed + UV.y * 18.0) * flicker_amount
                      + cos(TIME * (flicker_speed * 1.73) - UV.y * 31.0) * (flicker_amount * 0.5);
    vec3 white_core = vec3(1.0, 1.0, 1.0) * core_intensity;
    vec3 color_halo = blade_color.rgb * edge_intensity;
    vec3 col = mix(color_halo, white_core, core * step(0.01, core_intensity)) * pulse;
    // Soft fade near tip and emitter
    float tip_fade = smoothstep(0.0, 0.04, UV.y) * smoothstep(1.0, 0.94, UV.y);
    ALBEDO = col;
    ALPHA = clamp(rim * tip_fade * ignition, 0.0, 1.0);
}
