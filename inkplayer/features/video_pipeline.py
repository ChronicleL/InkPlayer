"""统一 VapourSynth 视频处理管线：协调五官塑形美颜与 AI 插帧，共用同一个 mpv vf 节点与 hwdec 状态。"""

from __future__ import annotations

import logging
from pathlib import Path
from string import Template
from typing import Any, Protocol

from inkplayer.core.config import InterpolationConfig, cache_dir
from inkplayer.features.interpolation.controller import (
    BACKENDS,
    BUFFERED_FRAMES,
    COPY_BACK_HWDEC,
    MAX_MULTIPLIER,
    MIN_MULTIPLIER,
    mpv_quote,
    resolve_backend,
)

logger = logging.getLogger(__name__)

PIPE_LABEL = "@inkpipe"
TEMPLATE_PATH = Path(__file__).with_name("pipeline.vpy")
NO_INTERPOLATION = "none"


class MpvPlayer(Protocol):
    def command(self, *args: Any) -> Any: ...
    def get_property(self, name: str) -> Any: ...
    def set_property(self, name: str, value: Any) -> None: ...


def build_pipeline_script(
    *,
    face_shaping: bool,
    face_model_path: Path | None,
    warp_params_path: Path | None,
    interp_backend: str | None,
    interp_multiplier: int,
) -> str:
    """填充 pipeline.vpy 模板，支持单独五官塑形、单独插帧或两者串联。"""
    if not face_shaping and interp_backend is None:
        raise ValueError("五官塑形与插帧不能同时为空")
    if face_shaping and (face_model_path is None or warp_params_path is None):
        raise ValueError("开启五官塑形必须提供模型路径与参数路径")
    if interp_backend is not None:
        if interp_backend not in BACKENDS:
            raise ValueError(f"未知插帧后端 {interp_backend!r}")
        if not MIN_MULTIPLIER <= interp_multiplier <= MAX_MULTIPLIER:
            raise ValueError(f"插帧倍数应在 {MIN_MULTIPLIER}-{MAX_MULTIPLIER} 之间，实际 {interp_multiplier}")

    template = Template(TEMPLATE_PATH.read_text(encoding="utf-8"))
    return template.substitute(
        face_shaping=bool(face_shaping),
        face_model_path=repr(str(face_model_path)) if face_shaping else None,
        warp_params_path=repr(str(warp_params_path)) if face_shaping else None,
        backend=interp_backend or NO_INTERPOLATION,
        multiplier=int(interp_multiplier),
    )


class VideoPipelineController:
    """统一管理五官塑形与插帧的 VapourSynth 滤镜挂载、切换及 hwdec 恢复。"""

    def __init__(self, player: MpvPlayer) -> None:
        self._player = player
        self._saved_hwdec: Any = None
        self._attached = False
        self.face_shaping = False
        self.face_model_path: Path | None = None
        self.warp_params_path: Path | None = None
        self.segmenter_ready = False
        self.interp_enabled = False
        self.interp_backend: str | None = None
        self._interp_multiplier = 2

    def set_face_shaping(
        self, enabled: bool, model_path: Path | None, params_path: Path | None, segmenter_ready: bool = False,
    ) -> None:
        """segmenter_ready：人物分割模型文件是否已就绪。处理器只在启动时加载分割模型，
        所以它从无到有时必须重建滤镜，否则「仅美颜人物」只能用脸部轮廓当遮罩。"""
        segmenter_ready = segmenter_ready and enabled
        if (enabled, model_path, params_path, segmenter_ready) == (
            self.face_shaping, self.face_model_path, self.warp_params_path, self.segmenter_ready,
        ):
            return
        before = self._snapshot()
        self.face_shaping = enabled
        self.face_model_path = model_path
        self.warp_params_path = params_path
        self.segmenter_ready = segmenter_ready
        self._apply(before)

    def enable_interpolation(self, cfg: InterpolationConfig, has_nvidia: bool) -> str:
        backend = resolve_backend(cfg.backend, has_nvidia)
        before = self._snapshot()
        self.interp_enabled = True
        self.interp_backend = backend
        self._interp_multiplier = cfg.multiplier
        self._apply(before)
        return backend

    def disable_interpolation(self) -> None:
        if not self.interp_enabled:
            return
        before = self._snapshot()
        self.interp_enabled = False
        self.interp_backend = None
        self._apply(before)

    def set_user_hwdec(self, hwdec: str) -> None:
        """用户在设置里改了硬解码。管线挂着时 hwdec 被临时切到 copy-back，
        新值要等管线卸载时再恢复；直接写进播放器会被卸载时恢复的旧值覆盖。"""
        if self._saved_hwdec is not None:
            self._saved_hwdec = hwdec
        else:
            self._player.set_property("hwdec", hwdec)

    def _snapshot(self) -> tuple:
        return (self.face_shaping, self.face_model_path, self.warp_params_path, self.segmenter_ready,
                self.interp_enabled, self.interp_backend, self._interp_multiplier)

    def _apply(self, before: tuple) -> None:
        """按新状态重挂滤镜；失败时（如没装 VapourSynth）恢复原状态，避免界面显示已关闭、
        内部却仍标记为开启，hwdec 也停留在 copy-back 模式。"""
        try:
            self._sync()
        except Exception:
            (self.face_shaping, self.face_model_path, self.warp_params_path, self.segmenter_ready,
             self.interp_enabled, self.interp_backend, self._interp_multiplier) = before
            try:
                self._sync()
            except Exception:
                logger.exception("恢复视频管线原状态失败")
            raise

    def _sync(self) -> None:
        need_pipe = self.face_shaping or self.interp_enabled
        if self._attached:
            self._player.command("vf", "remove", PIPE_LABEL)
            self._attached = False

        if not need_pipe:
            if self._saved_hwdec is not None:
                self._player.set_property("hwdec", self._saved_hwdec)
                self._saved_hwdec = None
            return

        script = build_pipeline_script(
            face_shaping=self.face_shaping,
            face_model_path=self.face_model_path,
            warp_params_path=self.warp_params_path,
            interp_backend=self.interp_backend if self.interp_enabled else None,
            interp_multiplier=self._interp_multiplier,
        )
        script_path = cache_dir() / "pipeline.vpy"
        script_path.parent.mkdir(parents=True, exist_ok=True)
        script_path.write_text(script, encoding="utf-8")

        if self._saved_hwdec is None:
            self._saved_hwdec = self._player.get_property("hwdec")
        self._player.set_property("hwdec", COPY_BACK_HWDEC)
        vf = f"{PIPE_LABEL}:vapoursynth=file={mpv_quote(script_path.as_posix())}:buffered-frames={BUFFERED_FRAMES}"
        self._player.command("vf", "add", vf)
        self._attached = True
