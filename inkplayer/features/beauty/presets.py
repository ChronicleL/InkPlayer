"""轻美颜预设与参数分组定义（含日系纯欲仅人物美颜 + 分区轻妆容参数）。"""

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
        key="pure_desire",
        label="纯欲 · 仅美颜人物",
        tooltip="仅美颜人物（背景零提亮）：冷白瓷肌 + 眼下/苹果肌粉晕腮红 + 粉嫩唇釉 + 灵动大眼瘦鼻",
        config=BeautyConfig(
            smooth=0.52,
            whiten=0.28,
            sharpen=0.22,
            rosy=0.12,
            cool_white=0.34,
            highlight=0.22,
            contrast=0.14,
            blush=0.34,
            lip_tint=0.30,
            eye_makeup=0.35,
            slim_face=0.16,
            big_eyes=0.26,
            chin_v=0.08,
            slim_nose=0.32,
            person_only=True,
        ),
    ),
    BeautyPreset(
        key="oxygen",
        label="轻颜 · 氧气直出",
        tooltip="日常推荐：仅人物细腻柔肤 + 控油去暗沉 + 轻微气色点缀与温和轮廓微调",
        config=BeautyConfig(
            smooth=0.45,
            whiten=0.20,
            sharpen=0.20,
            rosy=0.14,
            cool_white=0.22,
            highlight=0.18,
            contrast=0.16,
            blush=0.16,
            lip_tint=0.14,
            slim_face=0.24,
            big_eyes=0.22,
            chin_v=0.12,
            slim_nose=0.18,
            person_only=True,
        ),
    ),
    BeautyPreset(
        key="douyin",
        label="抖音 · 奶油清透",
        tooltip="直播/短视频轻美颜：清透冷白奶油肌 + 明显均匀柔肤 + 粉嫩妆容与大眼瘦脸",
        config=BeautyConfig(
            smooth=0.58,
            whiten=0.26,
            sharpen=0.24,
            rosy=0.16,
            cool_white=0.36,
            highlight=0.24,
            contrast=0.18,
            blush=0.22,
            lip_tint=0.22,
            slim_face=0.34,
            big_eyes=0.30,
            chin_v=0.18,
            slim_nose=0.24,
            person_only=True,
        ),
    ),
    BeautyPreset(
        key="magazine",
        label="日杂 · 通透微光",
        tooltip="保留微纹理的通透肤质 + 暖粉好气色，五官微调克制自然",
        config=BeautyConfig(
            smooth=0.32,
            whiten=0.16,
            sharpen=0.22,
            rosy=0.20,
            cool_white=0.12,
            highlight=0.20,
            contrast=0.20,
            blush=0.24,
            lip_tint=0.18,
            slim_face=0.18,
            big_eyes=0.16,
            chin_v=0.10,
            slim_nose=0.14,
            person_only=True,
        ),
    ),
    BeautyPreset(
        key="skin_only",
        label="纯享 · 零变形",
        tooltip="100% 保留原生脸型五官（变形为 0），仅对人物皮肤磨皮、冷白提亮与控油",
        config=BeautyConfig(
            smooth=0.42,
            whiten=0.22,
            sharpen=0.20,
            rosy=0.15,
            cool_white=0.20,
            highlight=0.16,
            contrast=0.15,
            blush=0.0,
            lip_tint=0.0,
            slim_face=0.0,
            big_eyes=0.0,
            chin_v=0.0,
            slim_nose=0.0,
            person_only=True,
        ),
    ),
    BeautyPreset(
        key="reset",
        label="复位",
        tooltip="将全部肤质、轻妆容与五官塑形参数归零",
        config=BeautyConfig(
            smooth=0.0,
            whiten=0.0,
            sharpen=0.0,
            rosy=0.0,
            cool_white=0.0,
            highlight=0.0,
            contrast=0.0,
            blush=0.0,
            lip_tint=0.0,
            slim_face=0.0,
            big_eyes=0.0,
            chin_v=0.0,
            slim_nose=0.0,
            person_only=True,
        ),
    ),
)

SKIN_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("smooth", "质感磨皮", "推荐 35%-55%：仅柔化粗糙瑕疵与鼻尖油光，保留真实皮肤纹理"),
    ("whiten", "自然提亮", "推荐 15%-30%：开启「仅美颜人物」后只提亮人物皮肤，不漂白背景"),
    ("cool_white", "冷白清透", "去除暗黄，呈现柔和冷白瓷肌质感"),
    ("rosy", "红润气色", "推荐 10%-20%：增添整体肤色自然血色"),
    ("highlight", "立体提亮", "柔和提亮面部光影区与泪沟暗沉"),
    ("contrast", "自然对比度", "推荐 10%-18%：保留人物立体明暗对比，防止泛灰发白"),
    ("sharpen", "细节清晰", "仅强化发丝、眉眼轮廓，不锐化皮肤斑点"),
)

SHAPE_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("eye_makeup", "微醺眼妆", "推荐 25%-45%：外眼角下至粉棕眼影 + 极细内眼线 + 瞳孔亮眼"),
    ("blush", "眼下腮红", "仅在苹果肌与下眼睑叠加清透正片叠底粉腮红"),
    ("lip_tint", "自然唇色", "水润咬唇渐变唇釉（外淡粉内微深，自动避开牙齿）"),
    ("slim_face", "瘦脸", "推荐 14%-28%：水平微收下颌颧骨，绝不扯尖成三角脸"),
    ("big_eyes", "大眼", "推荐 15%-30%：柔和放大眼神比例"),
    ("chin_v", "下巴微调", "推荐 5%-15%：轻微修饰下颌线"),
    ("slim_nose", "瘦鼻", "推荐 15%-35%：轻微收窄鼻翼与鼻梁宽度"),
)

_WARP_FIELDS = ("slim_face", "big_eyes", "chin_v", "slim_nose")
_MAKEUP_FIELDS = ("blush", "lip_tint", "eye_makeup")
_PERSON_EFFECT_FIELDS = ("whiten", "cool_white", "rosy", "highlight", "contrast") + _MAKEUP_FIELDS


def has_face_shaping(params: BeautyConfig) -> bool:
    return any(getattr(params, field) > 0.0 for field in _WARP_FIELDS)


def needs_face_pipeline(params: BeautyConfig) -> bool:
    """五官微调和轻妆容都要靠人脸关键点定位，任何时候都需要人物管线；
    「仅美颜人物」开启且有提亮参数时，还要用管线里的人物分割把提亮限制在人物身上。"""
    if has_face_shaping(params) or any(getattr(params, field) > 0.0 for field in _MAKEUP_FIELDS):
        return True
    return params.person_only and any(getattr(params, field) > 0.0 for field in _PERSON_EFFECT_FIELDS)
