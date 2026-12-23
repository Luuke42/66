shader_type spatial;
render_mode unshaded, cull_disabled, blend_add, depth_draw_never, shadows_disabled;

// Flickering volumetric-style fire & rising ember flame card shader.
uniform vec4 core_color : source_color = vec4(1.0, 0.85, 0.32, 1.0);
uniform vec4 mid_color : source_color = vec4(1.0, 0.34, 0.05, 1.0);
uniform vec4 tip_color : source_color = vec4(0.35, 0.04, 0.01, 1.0);
uniform float speed : hint_range(0.5, 6.0) = 2.4;
uniform float intensity : hint_range(0.5, 8.0) = 3.2;

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
}

float noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(
        mix(hash(i + vec2(0.0, 0.0)), hash(i + vec2(1.0, 0.0)), u.x),
        mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x),
        u.y
    );
}

float fbm(vec2 p) {
    float v = 0.0;
    float a = 0.5;
    for (int i = 0; i < 4; i++) {
        v += a * noise(p);
        p *= 2.05;
        a *= 0.5;
    }
    return v;
}

void vertex() {
    // Billboard around Y axis toward camera while preserving node scale and avoiding zero-length normals
    vec3 cam_z = vec3(INV_VIEW_MATRIX[2].x, 0.0, INV_VIEW_MATRIX[2].z);
    float cam_len = length(cam_z);
    vec3 right_axis = vec3(1.0, 0.0, 0.0);
    vec3 fwd_axis = vec3(0.0, 0.0, 1.0);
    if (cam_len > 0.0001) {
        fwd_axis = cam_z / cam_len;
        right_axis = normalize(cross(vec3(0.0, 1.0, 0.0), fwd_axis));
    }
    vec3 scale_v = vec3(
        length(MODEL_MATRIX[0].xyz),
        length(MODEL_MATRIX[1].xyz),
        length(MODEL_MATRIX[2].xyz)
    );
    MODELVIEW_MATRIX = VIEW_MATRIX * mat4(
        vec4(right_axis * scale_v.x, 0.0),
        vec4(0.0, scale_v.y, 0.0, 0.0),
        vec4(fwd_axis * scale_v.z, 0.0),
        MODEL_MATRIX[3]
    );
}

void fragment() {
    vec2 uv = UV;
    uv.y = 1.0 - uv.y;
    float t = TIME * speed;
    float n = fbm(vec2(uv.x * 4.2, uv.y * 3.8 - t));
    float shape = (1.0 - uv.y) * (1.0 - abs(uv.x - 0.5) * 2.15);
    float flame = smoothstep(0.18, 0.72, shape + n * 0.52 - uv.y * 0.25);
    vec3 col = mix(tip_color.rgb, mid_color.rgb, smoothstep(0.1, 0.5, flame));
    col = mix(col, core_color.rgb, smoothstep(0.58, 0.92, flame));
    ALBEDO = col * intensity;
    ALPHA = flame * smoothstep(0.0, 0.12, uv.y) * smoothstep(1.0, 0.6, uv.y);
}
