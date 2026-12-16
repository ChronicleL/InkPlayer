"""美颜：协调 GPU GLSL 着色器与 CPU 人物隔离美颜/轻妆容/五官塑形参数。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

from inkplayer.core.config import BeautyConfig, cache_dir
from inkplayer.features.beauty.presets import needs_face_pipeline

SHADER_PATH = Path(__file__).with_name("beauty.glsl")


def warp_params_path() -> Path:
    return cache_dir() / "beauty_warp.json"


class MpvCommander(Protocol):
    def command(self, *args: object) -> object: ...


def shader_opts(params: BeautyConfig, person_pipeline_active: bool = False) -> str:
    """当人物隔离管线就绪时，GPU 只保留零开销磨皮与发丝锐化；美白提亮完全交给带掩码的人物分支。"""
    offload = params.person_only and person_pipeline_active
    whiten = 0.0 if offload else params.whiten
    rosy = 0.0 if offload else params.rosy
    cool_white = 0.0 if offload else params.cool_white
    highlight = 0.0 if offload else params.highlight
    contrast = 0.0 if offload else params.contrast
    return (
        f"beauty_smooth={params.smooth:.3f},"
        f"beauty_whiten={whiten:.3f},"
        f"beauty_sharpen={params.sharpen:.3f},"
        f"beauty_rosy={rosy:.3f},"
        f"beauty_cool_white={cool_white:.3f},"
        f"beauty_highlight={highlight:.3f},"
        f"beauty_contrast={contrast:.3f}"
    )


def write_warp_params(params: BeautyConfig, enabled: bool) -> None:
    path = warp_params_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    on = bool(enabled)
    payload = {
        "person_only": bool(params.person_only) if on else False,
        "whiten": params.whiten if on else 0.0,
        "cool_white": params.cool_white if on else 0.0,
        "rosy": params.rosy if on else 0.0,
        "highlight": params.highlight if on else 0.0,
        "contrast": params.contrast if on else 0.0,
        "blush": params.blush if on else 0.0,
        "lip_tint": params.lip_tint if on else 0.0,
        "eye_makeup": params.eye_makeup if on else 0.0,
        "slim_face": params.slim_face if on else 0.0,
        "big_eyes": params.big_eyes if on else 0.0,
        "chin_v": params.chin_v if on else 0.0,
        "slim_nose": params.slim_nose if on else 0.0,
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


class BeautyController:
    def __init__(self, player: MpvCommander) -> None:
        self._player = player
        self.enabled = False
        self.shaping_active = False

    def enable(self, params: BeautyConfig, person_pipeline_active: bool = False) -> None:
        if not self.enabled:
            self._player.command("change-list", "glsl-shaders", "append", SHADER_PATH.as_posix())
            self.enabled = True
        self.update(params, person_pipeline_active=person_pipeline_active)

    def update(self, params: BeautyConfig, person_pipeline_active: bool = False) -> None:
        if self.enabled:
            self._player.command("set", "glsl-shader-opts", shader_opts(params, person_pipeline_active))
            self.shaping_active = needs_face_pipeline(params)
            write_warp_params(params, enabled=True)

    def disable(self) -> None:
        if not self.enabled:
            return
        self._player.command("change-list", "glsl-shaders", "remove", SHADER_PATH.as_posix())
        self.enabled = False
        self.shaping_active = False
        write_warp_params(BeautyConfig(), enabled=False)
