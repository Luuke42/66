shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_disabled, diffuse_burley, specular_schlick_ggx;

// Hair shader supporting alpha-scissor cards plus head-local hood-cavity clipping
// so front bangs and cheek-framing strands stay cleanly visible under a raised Jedi hood
// without crown, bun, ponytail, or rear-cloak poke-through.

uniform sampler2D albedo_tex : source_color, filter_linear_mipmap, repeat_enable;
uniform bool has_albedo_tex = false;
uniform vec4 hair_color : source_color = vec4(0.22, 0.14, 0.08, 1.0);
uniform float roughness_val : hint_range(0.0, 1.0) = 0.56;
uniform bool is_opaque = false;
uniform float alpha_scissor : hint_range(0.0, 1.0) = 0.38;

uniform bool hood_clip_enabled = true;
uniform float clip_z_min = -0.012;
uniform float clip_y_max = 0.214;
uniform float clip_y_min = -0.105;
uniform float clip_x_max = 0.096;

varying vec3 v_local_pos;

void vertex() {
	v_local_pos = VERTEX;
}

void fragment() {
	if (hood_clip_enabled) {
		float dyn_y_max = clip_y_max - max(0.0, 0.045 - v_local_pos.z) * 0.28;
		float dyn_x_max = clip_x_max - max(0.0, v_local_pos.y - 0.155) * 0.42;
		if (
			v_local_pos.z < clip_z_min
			|| v_local_pos.y > dyn_y_max
			|| v_local_pos.y < clip_y_min
			|| abs(v_local_pos.x) > dyn_x_max
		) {
			discard;
		}
	}

	vec4 tex = has_albedo_tex ? texture(albedo_tex, UV) : vec4(1.0);
	if (!is_opaque && tex.a < alpha_scissor) {
		discard;
	}

	// Natural cloth-brow interior shading for hair tucked beneath the raised hood lip.
	float hood_ao = hood_clip_enabled
		? mix(0.46, 1.0, smoothstep(clip_z_min, 0.072, v_local_pos.z))
		: 1.0;

	ALBEDO = tex.rgb * hair_color.rgb * hood_ao;
	ROUGHNESS = roughness_val;
	METALLIC = 0.0;
	SPECULAR = 0.35;
}
