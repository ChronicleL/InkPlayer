// Inkplayer 轻美颜着色器（mpv user shader）
// 广域匀肤磨皮 + 高光油斑柔焦压制 + 肤色冷白均匀化 + 泪沟法令纹提亮 + 立体对比度 + 眉眼发丝锐化。

//!PARAM beauty_smooth
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.42

//!PARAM beauty_whiten
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.24

//!PARAM beauty_sharpen
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.20

//!PARAM beauty_rosy
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.16

//!PARAM beauty_cool_white
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.22

//!PARAM beauty_highlight
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.18

//!PARAM beauty_contrast
//!TYPE float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.16

//!HOOK MAIN
//!BIND HOOKED
//!DESC Inkplayer beauty

#define RADIUS 4
#define SAMPLE_STEP 4.0
#define SIGMA_SPACE 7.5
#define SIGMA_COLOR 0.22
#define WHITEN_BETA 2.4

// 收紧亚洲肤色软掩码（排除米黄墙面/沙发/深黑发丝/瞳孔）
float skin_mask(vec3 rgb) {
    float luma = dot(rgb, vec3(0.299, 0.587, 0.114));
    float cb = 0.5 - 0.168736 * rgb.r - 0.331264 * rgb.g + 0.5 * rgb.b;
    float cr = 0.5 + 0.5 * rgb.r - 0.418688 * rgb.g - 0.081312 * rgb.b;
    float m_cb = smoothstep(0.28, 0.345, cb) * (1.0 - smoothstep(0.465, 0.505, cb));
    float m_cr = smoothstep(0.515, 0.548, cr) * (1.0 - smoothstep(0.69, 0.75, cr));
    float m_luma = smoothstep(0.20, 0.36, luma);
    return m_cb * m_cr * m_luma;
}

vec3 bilateral_wide(vec3 center) {
    vec3 sum = vec3(0.0);
    float weight_sum = 0.0;
    for (int y = -RADIUS; y <= RADIUS; y++) {
        for (int x = -RADIUS; x <= RADIUS; x++) {
            vec2 off = vec2(float(x), float(y)) * SAMPLE_STEP;
            vec3 s = HOOKED_texOff(off).rgb;
            vec3 d = s - center;
            float dist2 = dot(off, off);
            float w = exp(-dist2 / (2.0 * SIGMA_SPACE * SIGMA_SPACE)
                          - dot(d, d) / (2.0 * SIGMA_COLOR * SIGMA_COLOR));
            sum += s * w;
            weight_sum += w;
        }
    }
    return sum / max(weight_sum, 0.0001);
}

vec4 hook() {
    vec4 color = HOOKED_tex(HOOKED_pos);
    vec3 orig = color.rgb;
    float skin = skin_mask(orig);
    vec3 result = orig;

    vec3 fine_neighbors = (HOOKED_texOff(vec2(1.5, 0.0)).rgb + HOOKED_texOff(vec2(-1.5, 0.0)).rgb
                         + HOOKED_texOff(vec2(0.0, 1.5)).rgb + HOOKED_texOff(vec2(0.0, -1.5)).rgb) * 0.25;

    // 1. 广域匀肤磨皮 + 紧邻微柔化 + 高光油斑柔焦压制
    if (beauty_smooth > 0.0 && skin > 0.0) {
        vec3 smoothed = bilateral_wide(orig);
        // 混合近邻均色消除跨步采样残留颗粒
        vec3 smooth_mix = mix(smoothed, fine_neighbors, 0.25);
        // 压制直出高光油斑（额头/鼻尖强反光 >0.68 柔和压回奶油柔光）
        float lum_s = dot(smooth_mix, vec3(0.299, 0.587, 0.114));
        float oil_mask = smoothstep(0.66, 0.92, lum_s);
        vec3 matte = mix(smooth_mix, smooth_mix * 0.87 + vec3(0.055), oil_mask * beauty_smooth);

        vec3 micro = clamp(orig - fine_neighbors, -0.012, 0.012) * 0.12;
        vec3 clean_skin = clamp(matte + micro, 0.0, 1.0);
        float blend = clamp(beauty_smooth * 1.25, 0.0, 0.96) * skin;
        result = mix(result, clean_skin, blend);
    }

    // 2. 轻度提亮 + 中暗部阴影淡化（淡化泪沟、法令纹、嘴角暗沉，高光防过曝）
    if ((beauty_whiten > 0.0 || beauty_highlight > 0.0) && skin > 0.0) {
        float lum = dot(result, vec3(0.299, 0.587, 0.114));
        vec3 lifted = log(result * WHITEN_BETA + 1.0) / log(WHITEN_BETA + 1.0);
        float anti_blowout = 1.0 - smoothstep(0.64, 0.92, lum) * 0.70;
        result = mix(result, lifted, beauty_whiten * 0.56 * anti_blowout * skin);

        float shadow_lift = smoothstep(0.18, 0.62, 1.0 - lum) * 0.095;
        result += vec3(shadow_lift) * beauty_highlight * skin;
    }

    // 3. 肤色均匀化 + 清透去暗红去黄（减弱脸颊红血丝/人中泛红与暗黄不均）
    if (beauty_cool_white > 0.0 && skin > 0.0) {
        float lum = dot(result, vec3(0.299, 0.587, 0.114));
        float cb = 0.5 - 0.168736 * result.r - 0.331264 * result.g + 0.5 * result.b;
        float cr = 0.5 + 0.5 * result.r - 0.418688 * result.g - 0.081312 * result.b;
        float cb_u = mix(cb, 0.455, 0.36 * beauty_cool_white);
        float cr_u = mix(cr, 0.562, 0.38 * beauty_cool_white);
        float r_u = lum + 1.402 * (cr_u - 0.5);
        float g_u = lum - 0.344136 * (cb_u - 0.5) - 0.714136 * (cr_u - 0.5);
        float b_u = lum + 1.772 * (cb_u - 0.5);
        vec3 even_cool = clamp(vec3(r_u, g_u, b_u) * vec3(0.992, 0.996, 1.016), 0.0, 1.0);
        result = mix(result, even_cool, beauty_cool_white * 0.88 * skin);
    }

    // 4. 健康蜜桃气色（不加蓝通道，避免暗红发紫）
    if (beauty_rosy > 0.0 && skin > 0.0) {
        vec3 rosy = result + vec3(0.028, 0.004, -0.004) * beauty_rosy;
        result = mix(result, rosy, beauty_rosy * 0.70 * skin);
    }

    // 5. 人物肤质局部对比度（仅作用在皮肤掩码区，绝不对背景全局拉伸）
    if (beauty_contrast > 0.0 && skin > 0.0) {
        float c = 1.0 + beauty_contrast * 0.55;
        vec3 contrasted = (result - 0.47) * c + 0.47;
        result = mix(result, contrasted, skin * 0.88);
    }

    // 6. 眉眼发丝细节清晰锐化
    if (beauty_sharpen > 0.0) {
        vec3 detail = orig - fine_neighbors;
        result += beauty_sharpen * (1.35 - skin * 1.05) * detail;
    }

    return vec4(clamp(result, 0.0, 1.0), color.a);
}
