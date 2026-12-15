// Inkplayer 抖音网红风美颜着色器（mpv user shader）
// 支持：高低频质感磨皮 + 美白 + 冷白奶油肌 + 气色红润 + 立体提亮 + 非肤色锐化。
// 参数通过 mpv 的 glsl-shader-opts 实时调整；参数名带 beauty_ 前缀避免与 GLSL 关键字冲突。

//!PARAM beauty_smooth
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.5

//!PARAM beauty_whiten
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.2

//!PARAM beauty_sharpen
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.0

//!PARAM beauty_rosy
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.0

//!PARAM beauty_cool_white
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.0

//!PARAM beauty_highlight
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.0

//!HOOK MAIN
//!BIND HOOKED
//!DESC Inkplayer beauty

#define RADIUS 4
#define SIGMA_SPACE 3.0
#define SIGMA_COLOR 0.08
#define WHITEN_BETA 4.0

// YCbCr 亚洲肤色范围（边缘做平滑过渡）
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

    // 1. 细腻磨皮（保留少量高频微细节，避免涂抹塑料感）
    if (beauty_smooth > 0.0 && skin > 0.0) {
        vec3 smoothed = bilateral(color.rgb);
        vec3 micro_detail = (color.rgb - neighbors) * 0.20;
        result = mix(result, clamp(smoothed + micro_detail, 0.0, 1.0), beauty_smooth * skin);
    }

    // 2. 美白（对数曲线提亮）
    if (beauty_whiten > 0.0 && skin > 0.0) {
        vec3 lifted = log(result * WHITEN_BETA + 1.0) / log(WHITEN_BETA + 1.0);
        result = mix(result, lifted, beauty_whiten * skin);
    }

    // 3. 冷白奶油肌（轻微去黄气，提清透冷光）
    if (beauty_cool_white > 0.0 && skin > 0.0) {
        float luma = dot(result, vec3(0.299, 0.587, 0.114));
        vec3 desaturated = mix(result, vec3(luma), 0.14 * beauty_cool_white);
        vec3 cool_tint = desaturated * vec3(0.99, 0.995, 1.045) + vec3(0.015, 0.018, 0.032) * beauty_cool_white;
        result = mix(result, cool_tint, beauty_cool_white * skin);
    }

    // 4. 红润气色（柔和腮红/粉嫩血色感）
    if (beauty_rosy > 0.0 && skin > 0.0) {
        vec3 rosy = result + vec3(0.065, -0.012, 0.018) * beauty_rosy;
        result = mix(result, rosy, beauty_rosy * skin);
    }

    // 5. 立体提亮（轻提暗沉区与中亮部对比，增加通透度）
    if (beauty_highlight > 0.0 && skin > 0.0) {
        float luma = dot(result, vec3(0.299, 0.587, 0.114));
        float shadow_lift = smoothstep(0.0, 0.65, 1.0 - luma) * 0.07;
        float s_curve = smoothstep(0.35, 0.90, luma) * 0.05;
        result += vec3(shadow_lift + s_curve) * beauty_highlight * skin;
    }

    // 6. 非肤色区域清晰锐化（发丝 / 眉眼 / 衣饰）
    if (beauty_sharpen > 0.0) {
        result += beauty_sharpen * (1.0 - skin * 0.85) * (color.rgb - neighbors);
    }

    return vec4(clamp(result, 0.0, 1.0), color.a);
}
