"""美颜：加载/卸载 GLSL 着色器，并通过 glsl-shader-opts 实时调参。"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from inkplayer.core.config import BeautyConfig

SHADER_PATH = Path(__file__).with_name("beauty.glsl")


class MpvCommander(Protocol):
    def command(self, *args: object) -> object: ...


def shader_opts(params: BeautyConfig) -> str:
    return (
        f"beauty_smooth={params.smooth:.3f},"
        f"beauty_whiten={params.whiten:.3f},"
        f"beauty_sharpen={params.sharpen:.3f}"
    )


class BeautyController:
    def __init__(self, player: MpvCommander) -> None:
        self._player = player
        self.enabled = False

    def enable(self, params: BeautyConfig) -> None:
        if not self.enabled:
            self._player.command("change-list", "glsl-shaders", "append", SHADER_PATH.as_posix())
            self.enabled = True
        self.update(params)

    def update(self, params: BeautyConfig) -> None:
        if self.enabled:
            self._player.command("set", "glsl-shader-opts", shader_opts(params))

    def disable(self) -> None:
        if self.enabled:
            self._player.command("change-list", "glsl-shaders", "remove", SHADER_PATH.as_posix())
            self.enabled = False
