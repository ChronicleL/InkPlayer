"""美颜预设与参数分组定义。"""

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
        key="douyin",
        label="抖音网红风",
        tooltip="亚洲女性网红直播/短视频质感：冷白奶油肌 + 明显瘦脸大眼 + 粉嫩气色",
        config=BeautyConfig(
            smooth=0.72,
            whiten=0.45,
            sharpen=0.25,
            rosy=0.36,
            cool_white=0.42,
            highlight=0.35,
            slim_face=0.42,
            big_eyes=0.38,
            chin_v=0.25,
            slim_nose=0.20,
        ),
    ),
    BeautyPreset(
        key="natural",
        label="清透自然",
        tooltip="保留真实肤质纹理的轻量提亮与微调塑形",
        config=BeautyConfig(
            smooth=0.40,
            whiten=0.22,
            sharpen=0.15,
            rosy=0.20,
            cool_white=0.15,
            highlight=0.15,
            slim_face=0.18,
            big_eyes=0.15,
            chin_v=0.10,
            slim_nose=0.08,
        ),
    ),
    BeautyPreset(
        key="pure",
        label="纯欲氛围",
        tooltip="偏暖粉腮红气色 + 柔光高光 + 甜美大眼瘦脸",
        config=BeautyConfig(
            smooth=0.65,
            whiten=0.35,
            sharpen=0.15,
            rosy=0.55,
            cool_white=0.22,
            highlight=0.45,
            slim_face=0.35,
            big_eyes=0.42,
            chin_v=0.20,
            slim_nose=0.15,
        ),
    ),
    BeautyPreset(
        key="reset",
        label="零美颜复位",
        tooltip="将全部肤质与五官塑形参数归零",
        config=BeautyConfig(
            smooth=0.0,
            whiten=0.0,
            sharpen=0.0,
            rosy=0.0,
            cool_white=0.0,
            highlight=0.0,
            slim_face=0.0,
            big_eyes=0.0,
            chin_v=0.0,
            slim_nose=0.0,
        ),
    ),
)

SKIN_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("smooth", "细腻磨皮", "平滑皮肤瑕疵同时保留微细节"),
    ("whiten", "通透美白", "整体提亮肤色亮度"),
    ("cool_white", "冷白奶油", "去除黄气，偏向冷白通透皮质感"),
    ("rosy", "红润气色", "增添面部粉嫩血色，避免惨白"),
    ("highlight", "立体提亮", "柔和高光提拉与去暗沉感"),
    ("sharpen", "清晰锐化", "增强发丝、眼睫与边缘清晰度"),
)

SHAPE_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("slim_face", "瘦脸", "收窄两颊与下颌轮廓（需人脸识别）"),
    ("big_eyes", "大眼", "双眼局部平滑放大（需人脸识别）"),
    ("chin_v", "V 下巴", "微收下巴长度与下颌线（需人脸识别）"),
    ("slim_nose", "瘦鼻", "收窄鼻翼宽度（需人脸识别）"),
)


def has_face_shaping(params: BeautyConfig) -> bool:
    return any(getattr(params, field) > 0.0 for field, _, _ in SHAPE_FIELDS)
