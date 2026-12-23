shader_type canvas_item;
render_mode blend_mix;

// Live volumetric domain-warped smoke & ember overlay for the burning Coruscant Jedi Temple menu backdrop.
uniform vec2 plume_a = vec2(0.441, 0.520);
uniform vec2 plume_b = vec2(0.548, 0.474);
uniform vec2 plume_c = vec2(0.652, 0.526);
uniform vec2 wind_velocity = vec2(0.036, -0.145);
uniform float smoke_density : hint_range(0.0, 1.5) = 0.92;
uniform float fire_glow_strength : hint_range(0.0, 2.5) = 1.15;
uniform float time_scale : hint_range(0.1, 3.0) = 1.0;

float hash21(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}

float vnoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    float a = hash21(i);
    float b = hash21(i + vec2(1.0, 0.0));
    float c = hash21(i + vec2(0.0, 1.0));
    float d = hash21(i + vec2(1.0, 1.0));
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

// 6-octave FBM with slight per-octave rotation to eliminate grid artifacts.
float fbm6(vec2 p) {
    float v = 0.0;
    float amp = 0.52;
    mat2 rot = mat2(vec2(0.80, 0.60), vec2(-0.60, 0.80));
    for (int i = 0; i < 6; i++) {
        v += amp * vnoise(p);
        p = rot * p * 2.03 + vec2(17.1, 31.7);
        amp *= 0.50;
    }
    return v;
}

// Returns vec2(smoke_alpha, fire_heat) for a single rising volumetric plume.
vec2 eval_plume(vec2 uv, vec2 origin, float width_base, float height_span, float t, float seed) {
    // Aspect-correct X so billowing plumes expand smoothly on 16:9 screens.
    float h = origin.y - uv.y;
    if (h < -0.04 || h > height_span) {
        return vec2(0.0);
    }
    float hn = clamp(h / height_span, 0.0, 1.0);

    // Subtle wind bend: rises nearly vertically near fire, curves gently right as altitude increases.
    float drift_x = (0.14 * pow(hn, 1.55)) * sign(wind_velocity.x + 0.0001) + sin(hn * 4.5 - t * 0.45 + seed) * 0.014 * hn;
    float dx = (uv.x - origin.x - drift_x) * 1.48;

    // Cone widens naturally with altitude.
    float cone_r = width_base + pow(hn, 0.85) * 0.24;
    float radial = abs(dx) / max(cone_r, 0.001);
    float envelope = smoothstep(1.18, 0.16, radial) * smoothstep(-0.02, 0.07, hn) * smoothstep(1.0, 0.18, hn);
    if (envelope <= 0.001) {
        return vec2(0.0);
    }

    // Two-stage domain-warped fluid turbulence (advected upward along wind vector).
    vec2 adv = vec2(dx * 3.4, h * 3.0) - wind_velocity * (t * 2.8) + vec2(seed * 3.1, seed * 1.7);
    vec2 warp1 = vec2(
        fbm6(adv * 1.15 + vec2(1.3, 4.7)),
        fbm6(adv * 1.15 + vec2(8.1, 2.3))
    ) - 0.5;
    vec2 warp2 = vec2(
        fbm6(adv * 2.1 + warp1 * 1.65 - vec2(t * 0.16, t * 0.28)),
        fbm6(adv * 2.1 + warp1 * 1.65 + vec2(t * 0.12, -t * 0.34))
    ) - 0.5;

    float density_n = fbm6(adv * 1.45 + warp1 * 1.35 + warp2 * 0.95);
    float billow = smoothstep(0.24, 0.78, density_n * 1.12 + 0.12 * (1.0 - radial));
    float smoke = envelope * billow;

    // Flickering amber/crimson fire under-glow concentrated at the burning plume base.
    float flicker = 0.78 + 0.22 * sin(t * 6.8 + seed * 5.0) + 0.15 * vnoise(vec2(uv.x * 26.0, t * 4.5 + seed));
    float base_falloff = smoothstep(0.42, 0.0, hn) * smoothstep(0.95, 0.0, radial * 1.15);
    float heat = base_falloff * (0.55 + 0.45 * density_n) * flicker;

    return vec2(smoke, heat);
}

// Rising ember sparks drifting upward from the burning roofline.
float eval_embers(vec2 uv, vec2 origin, float t, float seed) {
    float h = origin.y - uv.y;
    if (h < -0.02 || h > 0.46) {
        return 0.0;
    }
    vec2 p = vec2((uv.x - origin.x - h * 0.16) * 28.0, (h - t * 0.095) * 18.0) + vec2(seed * 7.3, seed * 2.9);
    vec2 cell = floor(p);
    vec2 f = fract(p) - 0.5;
    float rnd = hash21(cell);
    if (rnd < 0.86) {
        return 0.0;
    }
    vec2 jitter = vec2(hash21(cell + 11.4), hash21(cell + 23.8)) - 0.5;
    jitter.x += sin(t * 3.5 + rnd * 25.0) * 0.18;
    float d = length(f - jitter * 0.6);
    float spark = smoothstep(0.085, 0.012, d);
    float fade = smoothstep(0.44, 0.02, h) * smoothstep(-0.01, 0.03, h);
    float twinkle = 0.55 + 0.45 * sin(t * 9.0 + rnd * 50.0);
    return spark * fade * twinkle;
}

void fragment() {
    float t = TIME * time_scale;
    vec2 uv = UV;

    vec2 pa = eval_plume(uv, plume_a, 0.052, 0.56, t, 1.3);
    vec2 pb = eval_plume(uv, plume_b, 0.068, 0.62, t * 1.04, 4.7);
    vec2 pc = eval_plume(uv, plume_c, 0.050, 0.54, t * 0.96, 8.2);

    float raw_smoke = 1.0 - (1.0 - pa.x) * (1.0 - pb.x) * (1.0 - pc.x);
    float smoke_alpha = clamp(raw_smoke * smoke_density * 0.78, 0.0, 0.84);

    // Directional crest lighting gradient (cool midnight moonlight along upper-right/outer edges).
    float n_hi = fbm6(uv * vec2(7.5, 5.2) - wind_velocity * (t * 2.1));
    float crest = smoothstep(0.38, 0.84, n_hi) * (1.0 - smoothstep(0.55, 0.92, uv.y));
    vec3 soot_dark = vec3(0.032, 0.036, 0.050);
    vec3 soot_moon_rim = vec3(0.185, 0.235, 0.340);
    vec3 smoke_col = mix(soot_dark, soot_moon_rim, crest * 0.72);

    // Add flickering fire under-illumination inside lower billowing soot.
    float heat = clamp((pa.y + pb.y * 1.15 + pc.y) * fire_glow_strength, 0.0, 1.45);
    vec3 fire_deep = vec3(0.82, 0.22, 0.03);
    vec3 fire_bright = vec3(1.00, 0.58, 0.16);
    vec3 fire_tint = mix(fire_deep, fire_bright, clamp(heat * 0.72, 0.0, 1.0));
    smoke_col = mix(smoke_col, fire_tint, clamp(heat * 0.68, 0.0, 0.82));

    // Subtle rising orange embers.
    float embers = eval_embers(uv, plume_a, t, 1.1)
                 + eval_embers(uv, plume_b, t * 1.12, 3.7)
                 + eval_embers(uv, plume_c, t * 0.93, 6.4);
    embers = clamp(embers, 0.0, 1.0);
    vec3 ember_col = vec3(1.0, 0.68, 0.22) * embers * fire_glow_strength;

    // Gentle additive flame shimmer on the base even between soot wisps.
    float base_alpha = clamp(smoke_alpha + heat * 0.14 + embers * 0.92, 0.0, 0.92);
    vec3 final_col = smoke_col + ember_col;
    COLOR = vec4(final_col, base_alpha);
}
