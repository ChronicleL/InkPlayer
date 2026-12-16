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
        tooltip="日常推荐：保留皮肤纹理与骨骼比例，轻微提亮对比度与自然轮廓微调",
        config=BeautyConfig(
            smooth=0.25,
            whiten=0.18,
            sharpen=0.12,
            rosy=0.10,
            cool_white=0.12,
            highlight=0.08,
            contrast=0.08,
            slim_face=0.12,
            big_eyes=0.08,
            chin_v=0.05,
            slim_nose=0.08,
        ),
    ),
    BeautyPreset(
        key="douyin",
        label="抖音 · 奶油清透",
        tooltip="直播/短视频轻美颜：清透冷白皮 + 立体对比 + 适度自然瘦脸大眼",
        config=BeautyConfig(
            smooth=0.32,
            whiten=0.24,
            sharpen=0.15,
            rosy=0.15,
            cool_white=0.28,
            highlight=0.14,
            contrast=0.10,
            slim_face=0.16,
            big_eyes=0.12,
            chin_v=0.08,
            slim_nose=0.10,
        ),
    ),
    BeautyPreset(
        key="magazine",
        label="日杂 · 通透微光",
        tooltip="偏暖粉好气色与较高自然对比度，突出五官通透立体感",
        config=BeautyConfig(
            smooth=0.22,
            whiten=0.15,
            sharpen=0.15,
            rosy=0.20,
            cool_white=0.08,
            highlight=0.16,
            contrast=0.12,
            slim_face=0.10,
            big_eyes=0.06,
            chin_v=0.04,
            slim_nose=0.06,
        ),
    ),
    BeautyPreset(
        key="skin_only",
        label="纯享 · 零变形",
        tooltip="100% 保留原生脸型五官（所有变形为 0），仅优化肤质光影与对比度",
        config=BeautyConfig(
            smooth=0.28,
            whiten=0.18,
            sharpen=0.15,
            rosy=0.12,
            cool_white=0.15,
            highlight=0.10,
            contrast=0.08,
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
