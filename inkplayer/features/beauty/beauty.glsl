// Inkplayer 美颜着色器（mpv user shader）
// 肤色掩码（YCbCr 阈值）+ 双边滤波磨皮 + 美白（对数曲线提亮）+ 非肤色区域锐化。
// 参数通过 mpv 的 glsl-shader-opts 实时调整，例如：
//   glsl-shader-opts=beauty_smooth=0.5,beauty_whiten=0.2,beauty_sharpen=0.1
// 注：参数名带前缀，避免与 GLSL 关键字 smooth 冲突。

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

//!HOOK MAIN
//!BIND HOOKED
//!DESC Inkplayer beauty

#define RADIUS 4
#define SIGMA_SPACE 3.0
#define SIGMA_COLOR 0.08
#define WHITEN_BETA 4.0

// 经典 YCbCr 肤色范围：Cb ∈ [77,127]，Cr ∈ [133,173]（0-255），边缘做平滑过渡
float skin_mask(vec3 rgb) {
    float cb = 0.5 - 0.168736 * rgb.r - 0.331264 * rgb.g + 0.5 * rgb.b;
    float cr = 0.5 + 0.5 * rgb.r - 0.418688 * rgb.g - 0.081312 * rgb.b;
    float m_cb = smoothstep(0.29, 0.31, cb) * (1.0 - smoothstep(0.49, 0.51, cb));
    float m_cr = smoothstep(0.51, 0.53, cr) * (1.0 - smoothstep(0.67, 0.69, cr));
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

    if (beauty_smooth > 0.0 && skin > 0.0) {
        result = mix(result, bilateral(color.rgb), beauty_smooth * skin);
    }

    vec3 neighbors = (HOOKED_texOff(vec2(1, 0)).rgb + HOOKED_texOff(vec2(-1, 0)).rgb
                    + HOOKED_texOff(vec2(0, 1)).rgb + HOOKED_texOff(vec2(0, -1)).rgb) * 0.25;
    result += beauty_sharpen * (1.0 - skin) * (color.rgb - neighbors);

    vec3 lifted = log(result * WHITEN_BETA + 1.0) / log(WHITEN_BETA + 1.0);
    result = mix(result, lifted, beauty_whiten * skin);

    return vec4(clamp(result, 0.0, 1.0), color.a);
}
