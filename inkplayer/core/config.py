"""应用配置。

配置以 JSON 存放在用户目录（Windows 为 %APPDATA%/Inkplayer/config.json），
文件中缺失的项使用默认值，类型不符时直接报错而不是静默回退。
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

APP_NAME = "Inkplayer"
CONFIG_FILENAME = "config.json"


class ConfigError(Exception):
    """配置文件无法解析或字段类型错误。"""


def app_data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / APP_NAME


def models_dir() -> Path:
    return app_data_dir() / "models"


def cache_dir() -> Path:
    return app_data_dir() / "cache"


@dataclass
class PlayerConfig:
    hwdec: str = "auto-safe"
    volume: int = 80
    screenshot_dir: str = ""  # 空 = 用户图片目录


@dataclass
class AsrConfig:
    model: str = "whisper-large-v3-turbo"  # model_manager.MODELS 中的 key
    device: str = "auto"  # auto | cuda | cpu
    language: str = ""  # 空 = 自动检测；否则为 Whisper 语言代码，如 ja / en


@dataclass
class TranslateConfig:
    backend: str = "offline"  # offline | online
    target_language: str = "zh"
    offline_model: str = "nllb-200-distilled-600m-ct2"
    api_base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    api_model: str = ""


@dataclass
class BeautyConfig:
    smooth: float = 0.45
    whiten: float = 0.20
    sharpen: float = 0.20
    rosy: float = 0.14
    cool_white: float = 0.22
    highlight: float = 0.18
    contrast: float = 0.16
    blush: float = 0.20
    lip_tint: float = 0.18
    eye_makeup: float = 0.0
    slim_face: float = 0.26
    big_eyes: float = 0.22
    chin_v: float = 0.12
    slim_nose: float = 0.18
    person_only: bool = True


@dataclass
class InterpolationConfig:
    backend: str = "auto"  # auto | trt | ort_cuda | mvtools
    multiplier: int = 2


def _default_lada_command() -> list[str]:
    return ["lada-cli", "--input", "{input}", "--output", "{output}"]


@dataclass
class DemosaicConfig:
    command: list[str] = field(default_factory=_default_lada_command)
    mode: str = "smart"  # smart | full
    scan_interval_s: float = 1.0


@dataclass
class AppConfig:
    hf_endpoint: str = ""  # 空 = HuggingFace 官方；可填 https://hf-mirror.com
    theme: str = "dark"  # dark | light
    player: PlayerConfig = field(default_factory=PlayerConfig)
    asr: AsrConfig = field(default_factory=AsrConfig)
    translate: TranslateConfig = field(default_factory=TranslateConfig)
    beauty: BeautyConfig = field(default_factory=BeautyConfig)
    custom_beauty: BeautyConfig = field(default_factory=BeautyConfig)
    interpolation: InterpolationConfig = field(default_factory=InterpolationConfig)
    demosaic: DemosaicConfig = field(default_factory=DemosaicConfig)
    playlist: list[str] = field(default_factory=list)
    last_played: str = ""


def _check_type(value: Any, default: Any, where: str) -> None:
    if isinstance(default, float) and isinstance(value, int) and not isinstance(value, bool):
        return
    if isinstance(default, list):
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            return
        raise ConfigError(f"配置项 {where} 应为字符串列表")
    if type(value) is not type(default):
        raise ConfigError(f"配置项 {where} 应为 {type(default).__name__}，实际为 {type(value).__name__}")


def _from_dict(cls: type, data: Any, where: str) -> Any:
    if not isinstance(data, dict):
        raise ConfigError(f"配置项 {where} 应为对象")
    defaults = cls()
    known = {f.name for f in fields(cls)}
    kwargs: dict[str, Any] = {}
    for key, value in data.items():
        path = f"{where}.{key}" if where else key
        if key not in known:
            logger.warning("忽略未知配置项 %s", path)
            continue
        default = getattr(defaults, key)
        if is_dataclass(default):
            kwargs[key] = _from_dict(type(default), value, path)
        else:
            _check_type(value, default, path)
            kwargs[key] = float(value) if isinstance(default, float) else value
    return cls(**kwargs)


def config_path() -> Path:
    return app_data_dir() / CONFIG_FILENAME


def load_config(path: Path | None = None) -> AppConfig:
    path = path or config_path()
    if not path.exists():
        return AppConfig()
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"无法读取配置文件 {path}: {exc}") from exc
    return _from_dict(AppConfig, data, "")


def save_config(config: AppConfig, path: Path | None = None) -> None:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(config), ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
