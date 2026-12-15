"""语音识别：faster-whisper + 内置 Silero VAD。"""

from __future__ import annotations

from pathlib import Path

from inkplayer.core.cancellation import TaskContext
from inkplayer.core.gpu import ensure_cuda_dll_paths
from inkplayer.features.subtitles.srt_writer import Segment

BEAM_SIZE = 5
COMPUTE_TYPE = {"cuda": "float16", "cpu": "int8"}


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

    ctx.report(None, f"加载语音模型（{device}）")
    model = WhisperModel(str(model_dir), device=device, compute_type=COMPUTE_TYPE[device])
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
