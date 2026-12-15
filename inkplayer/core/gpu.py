"""计算设备探测。"""

from __future__ import annotations

import logging
import shutil
import subprocess
from dataclasses import dataclass

logger = logging.getLogger(__name__)

NVIDIA_SMI_TIMEOUT_S = 5
VALID_DEVICE_PREFERENCES = ("auto", "cuda", "cpu")


@dataclass(frozen=True)
class GpuInfo:
    name: str
    memory_mb: int


def parse_nvidia_smi_output(text: str) -> GpuInfo | None:
    """解析 `nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits` 的第一行。"""
    lines = [line for line in text.strip().splitlines() if line.strip()]
    if not lines:
        return None
    name, _, memory = lines[0].rpartition(",")
    try:
        return GpuInfo(name=name.strip(), memory_mb=int(memory.strip()))
    except ValueError:
        logger.warning("无法解析 nvidia-smi 输出: %r", lines[0])
        return None


def detect_nvidia_gpu() -> GpuInfo | None:
    exe = shutil.which("nvidia-smi")
    if exe is None:
        return None
    try:
        result = subprocess.run(
            [exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=NVIDIA_SMI_TIMEOUT_S,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("nvidia-smi 调用失败: %s", exc)
        return None
    return parse_nvidia_smi_output(result.stdout)


def ctranslate2_cuda_available() -> bool:
    """faster-whisper / NLLB 都基于 CTranslate2，以它能否看到 CUDA 设备为准。"""
    try:
        import ctranslate2
    except ImportError:
        return False
    return ctranslate2.get_cuda_device_count() > 0


def resolve_device(preference: str) -> str:
    if preference not in VALID_DEVICE_PREFERENCES:
        raise ValueError(f"未知设备选项 {preference!r}，可选 {VALID_DEVICE_PREFERENCES}")
    if preference != "auto":
        return preference
    return "cuda" if ctranslate2_cuda_available() else "cpu"
