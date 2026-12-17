"""语音识别：faster-whisper + 内置 Silero VAD。"""

from __future__ import annotations

from pathlib import Path

from inkplayer.core.cancellation import TaskContext
from inkplayer.core.gpu import ensure_cuda_dll_paths
from inkplayer.features.subtitles.srt_writer import Segment

BEAM_SIZE = 5
CPU_COMPUTE_TYPE = "int8"
# GTX 10 系等算力不足的显卡不支持 float16，按速度从快到慢回退
CUDA_COMPUTE_PREFERENCE = ("float16", "int8_float16", "int8", "float32")


def pick_compute_type(device: str) -> str:
    if device != "cuda":
        return CPU_COMPUTE_TYPE
    import ctranslate2

    supported = ctranslate2.get_supported_compute_types("cuda")
    return next((t for t in CUDA_COMPUTE_PREFERENCE if t in supported), "float32")


def transcribe(
    media_path: Path,
    model_dir: Path,
    device: str,
    language: str,
    ctx: TaskContext,
) -> tuple[list[Segment], str]:
    """返回 (片段列表, 识别出的语言代码)。faster-whisper 通过 PyAV 直接读取音视频文件。"""
    ensure_cuda_dll_paths()
    from faster_whisper import WhisperModel

    compute_type = pick_compute_type(device)
    ctx.report(None, f"加载语音模型（{device} / {compute_type}）")
    model = WhisperModel(str(model_dir), device=device, compute_type=compute_type)
    segment_iter, info = model.transcribe(
        str(media_path),
        language=language or None,
        vad_filter=True,
        beam_size=BEAM_SIZE,
    )
    duration = info.duration or 0.0
    segments: list[Segment] = []
    for seg in segment_iter:  # 生成器：迭代时才真正解码推理
        ctx.check_cancelled()
        text = seg.text.strip()
        if text:
            segments.append(Segment(seg.start, seg.end, text))
        if duration > 0:
            ctx.report(seg.end / duration, f"识别中 {seg.end:.0f}/{duration:.0f}s")
    return segments, info.language
