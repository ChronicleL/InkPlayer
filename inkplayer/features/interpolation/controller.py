"""插帧：后端选择与 mpv 滤镜参数工具。

脚本生成和滤镜挂载统一由 features/video_pipeline.py（模板 features/pipeline.vpy）负责，
插帧与人物美颜共用同一个 VapourSynth 节点。
"""

from __future__ import annotations

BACKENDS = ("trt", "ort_cuda", "mvtools")
MIN_MULTIPLIER, MAX_MULTIPLIER = 2, 4
BUFFERED_FRAMES = 8
# vapoursynth 滤镜需要 CPU 内存中的帧，硬解时改用 copy-back 模式
COPY_BACK_HWDEC = "auto-copy-safe"


def resolve_backend(preference: str, has_nvidia: bool) -> str:
    if preference == "auto":
        return "trt" if has_nvidia else "mvtools"
    if preference not in BACKENDS:
        raise ValueError(f"未知插帧后端 {preference!r}，可选 auto / {' / '.join(BACKENDS)}")
    return preference


def mpv_quote(value: str) -> str:
    """mpv 选项值的长度前缀转义，避免 Windows 路径中的 ':' 被当作分隔符。"""
    return f"%{len(value.encode('utf-8'))}%{value}"
