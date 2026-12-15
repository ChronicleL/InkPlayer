"""统一 VapourSynth 视频处理管线：协调五官塑形美颜与 AI 插帧，共用同一个 mpv vf 节点与 hwdec 状态。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from inkplayer.core.config import InterpolationConfig, cache_dir
from inkplayer.features.interpolation.controller import (
    BUFFERED_FRAMES,
    COPY_BACK_HWDEC,
    MAX_MULTIPLIER,
    MIN_MULTIPLIER,
    mpv_quote,
    render_script,
    resolve_backend,
)

PIPE_LABEL = "@inkpipe"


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
    """生成 VapourSynth 管线脚本，支持单独五官塑形、单独插帧或两者串联。"""
    if not face_shaping and interp_backend is None:
        raise ValueError("五官塑形与插帧不能同时为空")

    if not face_shaping and interp_backend is not None:
        return render_script(interp_backend, interp_multiplier)

    if face_model_path is None or warp_params_path is None:
        raise ValueError("开启五官塑形必须提供模型路径与参数路径")
    if interp_backend is not None and not (MIN_MULTIPLIER <= interp_multiplier <= MAX_MULTIPLIER):
        raise ValueError(f"插帧倍数应在 {MIN_MULTIPLIER}-{MAX_MULTIPLIER} 之间，实际 {interp_multiplier}")

    lines = [
        "import os",
        "import sys",
        "from fractions import Fraction",
        "from pathlib import Path",
        "import numpy as np",
        "import vapoursynth as vs",
        "from vapoursynth import core",
        "from inkplayer.features.beauty.face_warp import FaceBeautyProcessor",
        "",
        "FALLBACK_FPS = 24000 / 1001",
        "FPS_MAX_DENOMINATOR = 1001",
        "src_fps = container_fps if container_fps > 0 else FALLBACK_FPS",
        "in_fps = Fraction(src_fps).limit_denominator(FPS_MAX_DENOMINATOR)",
        "clip = core.std.AssumeFPS(video_in, fpsnum=in_fps.numerator, fpsden=in_fps.denominator)",
        "",
        f"_proc = FaceBeautyProcessor(Path({str(face_model_path)!r}), Path({str(warp_params_path)!r}))",
    ]
    lines.extend(
        [
            "",
            "def _warp_frame(n, f):",
            "    rgb = np.dstack([np.asarray(f[p]) for p in range(3)])",
            "    out = _proc.process(rgb)",
            "    if out is rgb:",
            "        return f",
            "    fout = f.copy()",
            "    for p in range(3):",
            "        np.copyto(np.asarray(fout[p]), out[:, :, p])",
            "    return fout",
            "",
            'rgb24 = core.resize.Bicubic(clip, format=vs.RGB24, matrix_in_s="709")',
            "rgb24 = core.std.ModifyFrame(rgb24, rgb24, _warp_frame)",
        ]
    )

    if interp_backend is None:
        lines.extend(
            [
                'clip = core.resize.Bicubic(rgb24, format=vs.YUV420P8, matrix_s="709")',
                "clip = core.std.AssumeFPS(clip, fpsnum=in_fps.numerator, fpsden=in_fps.denominator)",
                "clip.set_output()",
            ]
        )
        return "\n".join(lines) + "\n"

    lines.append(
        f"out_fps = Fraction(src_fps * {interp_multiplier}).limit_denominator(FPS_MAX_DENOMINATOR)"
    )
    if interp_backend == "mvtools":
        lines.extend(
            [
                'clip = core.resize.Bicubic(rgb24, format=vs.YUV420P8, matrix_s="709")',
                "sup = core.mv.Super(clip, pel=2)",
                "backward = core.mv.Analyse(sup, isb=True)",
                "forward = core.mv.Analyse(sup, isb=False)",
                "clip = core.mv.FlowFPS(clip, sup, backward, forward, num=out_fps.numerator, den=out_fps.denominator)",
            ]
        )
    else:
        lines.extend(
            [
                'vsmlrt_dir = os.environ.get("INKPLAYER_VSMLRT_DIR")',
                "if vsmlrt_dir and os.path.isdir(vsmlrt_dir):",
                "    if vsmlrt_dir not in sys.path:",
                "        sys.path.insert(0, vsmlrt_dir)",
                f"    plugin_name = {'vstrt.dll'!r} if {interp_backend!r} == 'trt' else {'vsort.dll'!r}",
                f"    ns = 'trt' if {interp_backend!r} == 'trt' else 'ort'",
                "    plugin_path = os.path.join(vsmlrt_dir, plugin_name)",
                "    if not hasattr(core, ns) and os.path.isfile(plugin_path):",
                "        core.std.LoadPlugin(plugin_path)",
                "from vsmlrt import RIFE, Backend, RIFEModel",
                f"backend = Backend.TRT(fp16=True) if {interp_backend!r} == 'trt' else Backend.ORT_CUDA(fp16=True)",
                "rgb = core.resize.Bicubic(rgb24, format=vs.RGBS)",
                "pad_w = (-rgb.width) % 32",
                "pad_h = (-rgb.height) % 32",
                "if pad_w or pad_h:",
                "    rgb = core.std.AddBorders(rgb, right=pad_w, bottom=pad_h)",
                f"rgb = RIFE(rgb, multi={interp_multiplier}, model=RIFEModel.v4_6, backend=backend)",
                "if pad_w or pad_h:",
                "    rgb = core.std.Crop(rgb, right=pad_w, bottom=pad_h)",
                'clip = core.resize.Bicubic(rgb, format=vs.YUV420P8, matrix_s="709")',
            ]
        )

    lines.extend(
        [
            "clip = core.std.AssumeFPS(clip, fpsnum=out_fps.numerator, fpsden=out_fps.denominator)",
            "clip.set_output()",
        ]
    )
    return "\n".join(lines) + "\n"


class VideoPipelineController:
    """统一管理五官塑形与插帧的 VapourSynth 滤镜挂载、切换及 hwdec 恢复。"""

    def __init__(self, player: MpvPlayer) -> None:
        self._player = player
        self._saved_hwdec: Any = None
        self._attached = False
        self.face_shaping = False
        self.face_model_path: Path | None = None
        self.warp_params_path: Path | None = None
        self.interp_enabled = False
        self.interp_backend: str | None = None
        self._interp_multiplier = 2

    def set_face_shaping(self, enabled: bool, model_path: Path | None, params_path: Path | None) -> None:
        if enabled == self.face_shaping and model_path == self.face_model_path and params_path == self.warp_params_path:
            return
        self.face_shaping = enabled
        self.face_model_path = model_path
        self.warp_params_path = params_path
        self._sync()

    def enable_interpolation(self, cfg: InterpolationConfig, has_nvidia: bool) -> str:
        backend = resolve_backend(cfg.backend, has_nvidia)
        self.interp_enabled = True
        self.interp_backend = backend
        self._interp_multiplier = cfg.multiplier
        self._sync()
        return backend

    def disable_interpolation(self) -> None:
        if not self.interp_enabled:
            return
        self.interp_enabled = False
        self.interp_backend = None
        self._sync()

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
