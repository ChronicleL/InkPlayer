"""模型注册表与按需下载。

模型不进仓库，首次使用时从 HuggingFace（或配置的镜像）下载到用户目录。
注意：下表 repo_id 尚未逐个核实（见 docs/PROGRESS.md 的 P0），revision 核实后固定为 commit。
RIFE 模型随 vs-mlrt 安装，lada 模型随 lada 安装，不在此管理。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from inkplayer.core.config import models_dir

logger = logging.getLogger(__name__)

COMPLETE_MARKER = ".complete"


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
              "Whisper large-v3-turbo（CT2），推荐 NVIDIA 显卡使用"),
    ModelSpec("whisper-medium", "Systran/faster-whisper-medium", "MIT", "Whisper medium（CT2）"),
    ModelSpec("whisper-small", "Systran/faster-whisper-small", "MIT", "Whisper small（CT2），适合 CPU"),
    ModelSpec("nllb-200-distilled-600m-ct2", "JustFrederik/nllb-200-distilled-600M-ct2-int8", "CC-BY-NC-4.0",
              "NLLB-200 600M 离线翻译（CT2 int8，非商用许可）"),
    ModelSpec("nllb-200-tokenizer", "facebook/nllb-200-distilled-600M", "CC-BY-NC-4.0",
              "NLLB-200 分词器（只下载分词文件）",
              allow_patterns=("tokenizer*", "sentencepiece.bpe.model", "special_tokens_map.json")),
)

MODELS: dict[str, ModelSpec] = {spec.key: spec for spec in _SPECS}
NLLB_TOKENIZER_KEY = "nllb-200-tokenizer"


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
