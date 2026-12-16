"""轻美颜预设与参数分组定义（参考主流直播/短视频自然轻美颜比例）。"""

from __future__ import annotations

from dataclasses import dataclass

from inkplayer.core.config import BeautyConfig


@dataclass(frozen=True)
class BeautyPreset:
    key: str
    label: str
    tooltip: str
    config: BeautyConfig


PRESETS: tuple[BeautyPreset, ...] = (
    BeautyPreset(
        key="oxygen",
        label="轻颜 · 氧气直出",
        tooltip="日常推荐：真实可见的细腻柔肤 + 控油去暗沉 + 自然对比与温和轮廓微调",
        config=BeautyConfig(
            smooth=0.45,
            whiten=0.20,
            sharpen=0.20,
            rosy=0.14,
            cool_white=0.22,
            highlight=0.18,
            contrast=0.16,
            slim_face=0.26,
            big_eyes=0.22,
            chin_v=0.12,
            slim_nose=0.18,
        ),
    ),
    BeautyPreset(
        key="douyin",
        label="抖音 · 奶油清透",
        tooltip="直播/短视频轻美颜：清透冷白奶油肌 + 明显均匀柔肤 + 灵动大眼瘦脸",
        config=BeautyConfig(
            smooth=0.58,
            whiten=0.26,
            sharpen=0.24,
            rosy=0.18,
            cool_white=0.36,
            highlight=0.24,
            contrast=0.20,
            slim_face=0.36,
            big_eyes=0.30,
            chin_v=0.18,
            slim_nose=0.24,
        ),
    ),
    BeautyPreset(
        key="magazine",
        label="日杂 · 通透微光",
        tooltip="保留微纹理的高对比度通透感 + 暖粉好气色，五官微调克制自然",
        config=BeautyConfig(
            smooth=0.32,
            whiten=0.16,
            sharpen=0.22,
            rosy=0.24,
            cool_white=0.10,
            highlight=0.20,
            contrast=0.22,
            slim_face=0.20,
            big_eyes=0.16,
            chin_v=0.10,
            slim_nose=0.14,
        ),
    ),
    BeautyPreset(
        key="skin_only",
        label="纯享 · 零变形",
        tooltip="100% 保留原生脸型五官（所有变形为 0），仅优化柔肤、控油与光影对比度",
        config=BeautyConfig(
            smooth=0.42,
            whiten=0.22,
            sharpen=0.20,
            rosy=0.15,
            cool_white=0.20,
            highlight=0.16,
            contrast=0.15,
            slim_face=0.0,
            big_eyes=0.0,
            chin_v=0.0,
            slim_nose=0.0,
        ),
    ),
    BeautyPreset(
        key="reset",
        label="复位",
        tooltip="将全部肤质与五官塑形参数归零",
        config=BeautyConfig(
            smooth=0.0,
            whiten=0.0,
            sharpen=0.0,
            rosy=0.0,
            cool_white=0.0,
            highlight=0.0,
            contrast=0.0,
            slim_face=0.0,
            big_eyes=0.0,
            chin_v=0.0,
            slim_nose=0.0,
        ),
    ),
)

SKIN_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("smooth", "质感磨皮", "推荐 20%-35%：仅柔化粗糙瑕疵，保留真实皮肤纹理"),
    ("whiten", "自然提亮", "推荐 15%-25%：温和提亮肤色，避免死白"),
    ("cool_white", "冷白清透", "去除暗黄，呈现柔和冷白通透感"),
    ("rosy", "红润气色", "推荐 10%-20%：增添自然暖粉血色"),
    ("highlight", "立体提亮", "柔和提亮面部光影区，改善暗沉"),
    ("contrast", "自然对比度", "推荐 5%-12%：保留五官明暗轮廓，防止磨皮扁平"),
    ("sharpen", "细节清晰", "提升发丝、眉眼与轮廓清晰度"),
)

SHAPE_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("slim_face", "瘦脸", "推荐 10%-18%：水平微收下颌颧骨，绝不扯尖成三角脸"),
    ("big_eyes", "大眼", "推荐 5%-12%：柔和微调眼神比例，避免外星人眼"),
    ("chin_v", "下巴微调", "推荐 4%-8%：轻微修饰下颌线"),
    ("slim_nose", "瘦鼻", "推荐 6%-12%：轻微收窄鼻翼宽度"),
)


def has_face_shaping(params: BeautyConfig) -> bool:
    return any(getattr(params, field) > 0.0 for field, _, _ in SHAPE_FIELDS)
