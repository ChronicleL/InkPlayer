"""美颜：加载/卸载 GLSL 着色器，并通过 glsl-shader-opts 实时调参；五官塑形参数同步写入热更新文件。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

from inkplayer.core.config import BeautyConfig, cache_dir
from inkplayer.features.beauty.presets import has_face_shaping

SHADER_PATH = Path(__file__).with_name("beauty.glsl")


def warp_params_path() -> Path:
    return cache_dir() / "beauty_warp.json"


class MpvCommander(Protocol):
    def command(self, *args: object) -> object: ...


def shader_opts(params: BeautyConfig) -> str:
    return (
        f"beauty_smooth={params.smooth:.3f},"
        f"beauty_whiten={params.whiten:.3f},"
        f"beauty_sharpen={params.sharpen:.3f},"
        f"beauty_rosy={params.rosy:.3f},"
        f"beauty_cool_white={params.cool_white:.3f},"
        f"beauty_highlight={params.highlight:.3f},"
        f"beauty_contrast={params.contrast:.3f}"
    )


def write_warp_params(params: BeautyConfig, enabled: bool) -> None:
    path = warp_params_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "slim_face": params.slim_face if enabled else 0.0,
        "big_eyes": params.big_eyes if enabled else 0.0,
        "chin_v": params.chin_v if enabled else 0.0,
        "slim_nose": params.slim_nose if enabled else 0.0,
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


class BeautyController:
    def __init__(self, player: MpvCommander) -> None:
        self._player = player
        self.enabled = False
        self.shaping_active = False

    def enable(self, params: BeautyConfig) -> None:
        if not self.enabled:
            self._player.command("change-list", "glsl-shaders", "append", SHADER_PATH.as_posix())
            self.enabled = True
        self.update(params)

    def update(self, params: BeautyConfig) -> None:
        if self.enabled:
            self._player.command("set", "glsl-shader-opts", shader_opts(params))
            self.shaping_active = has_face_shaping(params)
            write_warp_params(params, enabled=True)

    def disable(self) -> None:
        if not self.enabled:
            return
        self._player.command("change-list", "glsl-shaders", "remove", SHADER_PATH.as_posix())
        self.enabled = False
        self.shaping_active = False
        write_warp_params(BeautyConfig(), enabled=False)
