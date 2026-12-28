shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_back, diffuse_burley, specular_schlick_ggx;

// Lightweight v1.31.0 N4 Full-Body FPV clip shader for non-armor Clone surfaces (black rubber undersuit & gloves).
// Uses the exact same 6-bone live TPV arm capsule discard as clone_modular_armor.gdshader so zero floating gloves
// or black sleeves ever appear alongside the 1st-person viewmodel arms!

uniform sampler2D albedo_tex : source_color, hint_default_white, filter_linear_mipmap, repeat_enable;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap, repeat_enable;
uniform bool has_normal_tex = false;
uniform vec4 albedo_col : source_color = vec4(0.08, 0.08, 0.09, 1.0);
uniform float rough_val = 0.72;
uniform float metal_val = 0.04;

uniform float fpv_body_clip = 0.0;
uniform vec3 fpv_head_world = vec3(0.0);
uniform vec3 fpv_l_sh = vec3(0.0, -99.0, 0.0);
uniform vec3 fpv_l_el = vec3(0.0, -99.0, 0.0);
uniform vec3 fpv_l_ha = vec3(0.0, -99.0, 0.0);
uniform vec3 fpv_r_sh = vec3(0.0, -99.0, 0.0);
uniform vec3 fpv_r_el = vec3(0.0, -99.0, 0.0);
uniform vec3 fpv_r_ha = vec3(0.0, -99.0, 0.0);

varying vec3 v_world_pos;

void vertex() {
	v_world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

float dist_to_seg(vec3 p, vec3 a, vec3 b) {
	vec3 ab = b - a;
	float ab2 = max(dot(ab, ab), 0.00001);
	float t = clamp(dot(p - a, ab) / ab2, 0.0, 1.0);
	return length(p - (a + ab * t));
}

void fragment() {
	if (fpv_body_clip > 0.5) {
		vec3 rel_eye = v_world_pos - fpv_head_world;
		if (rel_eye.y > -0.25 || length(rel_eye) < 0.30) {
			discard;
		}
		vec3 l_tip = fpv_l_ha + normalize(fpv_l_ha - fpv_l_el + vec3(0.0001)) * 0.18;
		vec3 r_tip = fpv_r_ha + normalize(fpv_r_ha - fpv_r_el + vec3(0.0001)) * 0.18;
		if (
			dist_to_seg(v_world_pos, fpv_l_sh, fpv_l_el) < 0.155
			|| dist_to_seg(v_world_pos, fpv_l_el, fpv_l_ha) < 0.150
			|| dist_to_seg(v_world_pos, fpv_l_ha, l_tip) < 0.165
			|| dist_to_seg(v_world_pos, fpv_r_sh, fpv_r_el) < 0.155
			|| dist_to_seg(v_world_pos, fpv_r_el, fpv_r_ha) < 0.150
			|| dist_to_seg(v_world_pos, fpv_r_ha, r_tip) < 0.165
		) {
			discard;
		}
	}
	ALBEDO = texture(albedo_tex, UV).rgb * albedo_col.rgb;
	ROUGHNESS = rough_val;
	METALLIC = metal_val;
	if (has_normal_tex) {
		NORMAL_MAP = texture(normal_tex, UV).rgb;
	}
}
