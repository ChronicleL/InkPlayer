"""插帧：生成 VapourSynth 脚本并挂到 mpv 的视频滤镜链上。"""

from __future__ import annotations

from pathlib import Path
from string import Template
from typing import Any, Protocol

from inkplayer.core.config import InterpolationConfig, cache_dir

TEMPLATE_PATH = Path(__file__).with_name("rife.vpy")
VF_LABEL = "@inkinterp"
BACKENDS = ("trt", "ort_cuda", "mvtools")
MIN_MULTIPLIER, MAX_MULTIPLIER = 2, 4
BUFFERED_FRAMES = 8
# vapoursynth 滤镜需要 CPU 内存中的帧，硬解时改用 copy-back 模式
COPY_BACK_HWDEC = "auto-copy-safe"


class MpvPlayer(Protocol):
    def command(self, *args: Any) -> Any: ...
    def get_property(self, name: str) -> Any: ...
    def set_property(self, name: str, value: Any) -> None: ...


def resolve_backend(preference: str, has_nvidia: bool) -> str:
    if preference == "auto":
        return "trt" if has_nvidia else "mvtools"
    if preference not in BACKENDS:
        raise ValueError(f"未知插帧后端 {preference!r}，可选 auto / {' / '.join(BACKENDS)}")
    return preference


def render_script(backend: str, multiplier: int) -> str:
    if backend not in BACKENDS:
        raise ValueError(f"未知插帧后端 {backend!r}")
    if not MIN_MULTIPLIER <= multiplier <= MAX_MULTIPLIER:
        raise ValueError(f"插帧倍数应在 {MIN_MULTIPLIER}-{MAX_MULTIPLIER} 之间，实际 {multiplier}")
    template = Template(TEMPLATE_PATH.read_text(encoding="utf-8"))
    return template.substitute(backend=backend, multiplier=multiplier)


def mpv_quote(value: str) -> str:
    """mpv 选项值的长度前缀转义，避免 Windows 路径中的 ':' 被当作分隔符。"""
    return f"%{len(value.encode('utf-8'))}%{value}"


def build_vf(script_path: Path) -> str:
    return f"{VF_LABEL}:vapoursynth=file={mpv_quote(script_path.as_posix())}:buffered-frames={BUFFERED_FRAMES}"


class InterpolationController:
    def __init__(self, player: MpvPlayer) -> None:
        self._player = player
        self._saved_hwdec: str | None = None
        self.enabled = False
        self.backend: str | None = None

    def enable(self, cfg: InterpolationConfig, has_nvidia: bool) -> str:
        """返回实际使用的后端名。"""
        if self.enabled:
            self.disable()
        backend = resolve_backend(cfg.backend, has_nvidia)
        script_path = cache_dir() / "interpolation.vpy"
        script_path.parent.mkdir(parents=True, exist_ok=True)
        script_path.write_text(render_script(backend, cfg.multiplier), encoding="utf-8")

        self._saved_hwdec = self._player.get_property("hwdec")
        self._player.set_property("hwdec", COPY_BACK_HWDEC)
        self._player.command("vf", "add", build_vf(script_path))
        self.enabled, self.backend = True, backend
        return backend

    def disable(self) -> None:
        if not self.enabled:
            return
        self._player.command("vf", "remove", VF_LABEL)
        if self._saved_hwdec is not None:
            self._player.set_property("hwdec", self._saved_hwdec)
        self.enabled, self.backend = False, None
