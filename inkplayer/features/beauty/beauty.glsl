// Inkplayer 轻美颜着色器（mpv user shader）
// 质感磨皮（保留皮肤微细节）+ 自然提亮 + 冷白去黄 + 红润气色 + 立体提亮 + 自然对比度 + 清晰锐化。
// 参数带 beauty_ 前缀，避免与 GLSL 关键字冲突。

//!PARAM beauty_smooth
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.25

//!PARAM beauty_whiten
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.18

//!PARAM beauty_sharpen
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.12

//!PARAM beauty_rosy
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.10

//!PARAM beauty_cool_white
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.12

//!PARAM beauty_highlight
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.08

//!PARAM beauty_contrast
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.08

//!HOOK MAIN
//!BIND HOOKED
//!DESC Inkplayer beauty

#define RADIUS 3
#define SIGMA_SPACE 2.5
#define SIGMA_COLOR 0.075
#define WHITEN_BETA 3.2

// YCbCr 亚洲肤色范围（边缘柔和过渡）
float skin_mask(vec3 rgb) {
    float cb = 0.5 - 0.168736 * rgb.r - 0.331264 * rgb.g + 0.5 * rgb.b;
    float cr = 0.5 + 0.5 * rgb.r - 0.418688 * rgb.g - 0.081312 * rgb.b;
    float m_cb = smoothstep(0.28, 0.32, cb) * (1.0 - smoothstep(0.49, 0.52, cb));
    float m_cr = smoothstep(0.51, 0.53, cr) * (1.0 - smoothstep(0.67, 0.70, cr));
    return m_cb * m_cr;
}

vec3 bilateral(vec3 center) {
    vec3 sum = vec3(0.0);
    float weight_sum = 0.0;
    for (int y = -RADIUS; y <= RADIUS; y++) {
        for (int x = -RADIUS; x <= RADIUS; x++) {
            vec3 s = HOOKED_texOff(vec2(x, y)).rgb;
            vec3 d = s - center;
            float w = exp(-float(x * x + y * y) / (2.0 * SIGMA_SPACE * SIGMA_SPACE)
                          - dot(d, d) / (2.0 * SIGMA_COLOR * SIGMA_COLOR));
            sum += s * w;
            weight_sum += w;
        }
    }
    return sum / weight_sum;
}

vec4 hook() {
    vec4 color = HOOKED_tex(HOOKED_pos);
    float skin = skin_mask(color.rgb);
    vec3 result = color.rgb;

    vec3 neighbors = (HOOKED_texOff(vec2(1, 0)).rgb + HOOKED_texOff(vec2(-1, 0)).rgb
                    + HOOKED_texOff(vec2(0, 1)).rgb + HOOKED_texOff(vec2(0, -1)).rgb) * 0.25;

    // 1. 质感磨皮（保留毛孔与皮肤纹理，不涂抹成塑料假面）
    if (beauty_smooth > 0.0 && skin > 0.0) {
        vec3 smoothed = bilateral(color.rgb);
        vec3 texture_detail = (color.rgb - neighbors) * 0.32;
        result = mix(result, clamp(smoothed + texture_detail, 0.0, 1.0), beauty_smooth * 0.80 * skin);
    }

    // 2. 自然提亮美白
    if (beauty_whiten > 0.0 && skin > 0.0) {
        vec3 lifted = log(result * WHITEN_BETA + 1.0) / log(WHITEN_BETA + 1.0);
        result = mix(result, lifted, beauty_whiten * 0.75 * skin);
    }

    // 3. 轻度冷白去黄（克制提纯，避免和脖子产生色差）
    if (beauty_cool_white > 0.0 && skin > 0.0) {
        float luma = dot(result, vec3(0.299, 0.587, 0.114));
        vec3 desaturated = mix(result, vec3(luma), 0.10 * beauty_cool_white);
        vec3 cool_tint = desaturated * vec3(0.992, 0.996, 1.032) + vec3(0.010, 0.012, 0.022) * beauty_cool_white;
        result = mix(result, cool_tint, beauty_cool_white * 0.80 * skin);
    }

    // 4. 柔和红润气色
    if (beauty_rosy > 0.0 && skin > 0.0) {
        vec3 rosy = result + vec3(0.048, -0.008, 0.014) * beauty_rosy;
        result = mix(result, rosy, beauty_rosy * 0.80 * skin);
    }

    // 5. 立体提亮
    if (beauty_highlight > 0.0 && skin > 0.0) {
        float luma = dot(result, vec3(0.299, 0.587, 0.114));
        float shadow_lift = smoothstep(0.0, 0.65, 1.0 - luma) * 0.05;
        float s_curve = smoothstep(0.35, 0.90, luma) * 0.04;
        result += vec3(shadow_lift + s_curve) * beauty_highlight * skin;
    }

    // 6. 自然对比度（轻美颜核心：防止磨皮美白后人脸发灰扁平，保留眉眼鼻梁立体明暗）
    if (beauty_contrast > 0.0) {
        float c = 1.0 + beauty_contrast * 0.35;
        vec3 contrasted = (result - 0.5) * c + 0.5;
        result = mix(result, contrasted, 0.35 + 0.65 * skin);
    }

    // 7. 细节清晰锐化
    if (beauty_sharpen > 0.0) {
        result += beauty_sharpen * (1.0 - skin * 0.70) * (color.rgb - neighbors);
    }

    return vec4(clamp(result, 0.0, 1.0), color.a);
}
