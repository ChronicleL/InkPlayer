"""模型注册表与按需下载。

模型不进仓库，首次使用时从 HuggingFace（或配置的镜像）下载到用户目录。
RIFE 模型随 vs-mlrt 安装，lada 模型随 lada 安装，不在此管理。
"""

from __future__ import annotations

import logging
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from inkplayer.core.config import models_dir

logger = logging.getLogger(__name__)

COMPLETE_MARKER = ".complete"
FACE_LANDMARKER_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
)
FACE_LANDMARKER_FILENAME = "face_landmarker.task"
FACE_DOWNLOAD_TIMEOUT_S = 60


@dataclass(frozen=True)
class ModelSpec:
    key: str
    repo_id: str
    license: str
    description: str
    allow_patterns: tuple[str, ...] | None = None
    revision: str | None = None


_SPECS = (
    ModelSpec("whisper-large-v3-turbo", "mobiuslabsgmbh/faster-whisper-large-v3-turbo", "MIT",
              "Whisper large-v3-turbo（CT2），推荐 NVIDIA 显卡使用",
              revision="0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf"),
    ModelSpec("whisper-medium", "Systran/faster-whisper-medium", "MIT", "Whisper medium（CT2）",
              revision="08e178d48790749d25932bbc082711ddcfdfbc4f"),
    ModelSpec("whisper-small", "Systran/faster-whisper-small", "MIT", "Whisper small（CT2），适合 CPU",
              revision="536b0662742c02347bc0e980a01041f333bce120"),
    ModelSpec("nllb-200-distilled-600m-ct2", "JustFrederik/nllb-200-distilled-600M-ct2-int8", "CC-BY-NC-4.0",
              "NLLB-200 600M 离线翻译（CT2 int8，自带分词文件，非商用许可）",
              revision="302d78f00e6fdb50a1064059df7c392b735e9d05"),
    ModelSpec("demosaic-detector-v4-fast", "LIGA1998/Lada-ONNX", "AGPL-3.0",
              "Lada v4-fast 马赛克快速检测模型（ONNX，仅用于片段扫描）",
              allow_patterns=("lada_mosaic_detection_model_v4_fast_dynamic_fp16.onnx",),
              revision="6c2380793b7c0d605089238b1092bebd0c16e220"),
)

MODELS: dict[str, ModelSpec] = {spec.key: spec for spec in _SPECS}


def get_spec(key: str) -> ModelSpec:
    try:
        return MODELS[key]
    except KeyError:
        raise ValueError(f"未知模型 {key!r}，可选: {', '.join(MODELS)}") from None


def whisper_model_keys() -> list[str]:
    return [key for key in MODELS if key.startswith("whisper-")]


def model_dir(key: str) -> Path:
    return models_dir() / key


def is_downloaded(key: str) -> bool:
    return (model_dir(key) / COMPLETE_MARKER).exists()


def ensure_model(key: str, endpoint: str = "") -> Path:
    """返回模型本地目录，未下载时先下载（阻塞，应在后台任务中调用）。"""
    spec = get_spec(key)
    target = model_dir(key)
    if is_downloaded(key):
        return target
    from huggingface_hub import snapshot_download

    logger.info("下载模型 key=%s repo=%s endpoint=%s", key, spec.repo_id, endpoint or "default")
    snapshot_download(
        repo_id=spec.repo_id,
        revision=spec.revision,
        local_dir=target,
        allow_patterns=list(spec.allow_patterns) if spec.allow_patterns else None,
        endpoint=endpoint or None,
    )
    (target / COMPLETE_MARKER).write_text(spec.revision or "unpinned", encoding="utf-8")
    return target


def ensure_face_landmarker() -> Path:
    """确保 MediaPipe 人脸关键点模型已就绪，返回 `.task` 文件路径。"""
    target = models_dir() / "face-landmarker" / FACE_LANDMARKER_FILENAME
    if target.is_file() and target.stat().st_size > 0:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".task.part")
    logger.info("下载人脸关键点模型 url=%s", FACE_LANDMARKER_URL)
    try:
        with urllib.request.urlopen(FACE_LANDMARKER_URL, timeout=FACE_DOWNLOAD_TIMEOUT_S) as resp:
            partial.write_bytes(resp.read())
        partial.replace(target)
    except Exception:
        partial.unlink(missing_ok=True)
        raise
    return target
