"""字幕生成流程编排：模型准备 -> 识别 -> 写 SRT -> （可选）翻译 -> 写双语 ASS。"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from inkplayer.core import model_manager
from inkplayer.core.cancellation import TaskContext
from inkplayer.core.config import AsrConfig, TranslateConfig, cache_dir
from inkplayer.core.gpu import resolve_device
from inkplayer.features.subtitles import asr
from inkplayer.features.subtitles.srt_writer import to_bilingual_ass, to_srt
from inkplayer.features.subtitles.translate import NllbTranslator, OnlineTranslator, Translator

logger = logging.getLogger(__name__)

CACHE_KEY_CHARS = 10


def subtitle_output_path(media_path: Path, tag: str, suffix: str) -> Path:
    """优先写到视频同目录（mpv 会自动加载同名字幕），目录不可写时写到缓存目录。

    同名文件已存在时依次改用 `_2`、`_3`……，绝不覆盖用户已有的字幕（比如下载的 movie.en.srt）。
    用独占创建（"x" 模式）探测并占住文件名，已存在的文件不会被打开。
    """
    index = 1
    while True:
        name = f"{media_path.stem}.{tag}{suffix}" if index == 1 else f"{media_path.stem}.{tag}_{index}{suffix}"
        candidate = media_path.with_name(name)
        try:
            with open(candidate, "x", encoding="utf-8"):
                pass
            return candidate
        except FileExistsError:
            index += 1
        except OSError:
            break
    digest = hashlib.sha1(str(media_path.resolve()).encode("utf-8")).hexdigest()[:CACHE_KEY_CHARS]
    fallback = cache_dir() / "subtitles" / f"{media_path.stem}.{digest}.{tag}{suffix}"
    fallback.parent.mkdir(parents=True, exist_ok=True)
    logger.warning("视频目录不可写，字幕改写到缓存目录 path=%s", fallback)
    return fallback


def build_translator(cfg: TranslateConfig, hf_endpoint: str, device: str) -> Translator:
    if cfg.backend == "online":
        return OnlineTranslator(cfg.api_base_url, cfg.api_key, cfg.api_model)
    if cfg.backend == "offline":
        model_dir = model_manager.ensure_model(cfg.offline_model, hf_endpoint)
        return NllbTranslator(model_dir, model_dir, device)
    raise ValueError(f"未知翻译后端 {cfg.backend!r}")


def generate_subtitles(
    media_path: Path,
    asr_cfg: AsrConfig,
    translate_cfg: TranslateConfig | None,
    hf_endpoint: str,
    ctx: TaskContext,
) -> Path:
    """返回最终字幕文件路径：不翻译时为 SRT，翻译时为双语 ASS。"""
    device = resolve_device(asr_cfg.device)
    ctx.report(None, "准备语音模型")
    model_dir = model_manager.ensure_model(asr_cfg.model, hf_endpoint)

    segments, language = asr.transcribe(media_path, model_dir, device, asr_cfg.language, ctx)
    srt_path = subtitle_output_path(media_path, language, ".srt")
    srt_path.write_text(to_srt(segments), encoding="utf-8")
    logger.info("字幕识别完成 segments=%d lang=%s path=%s", len(segments), language, srt_path)
    target = translate_cfg.target_language if translate_cfg else language
    if translate_cfg is None or target == language:
        return srt_path

    ctx.report(None, "准备翻译")
    translator = build_translator(translate_cfg, hf_endpoint, device)
    translations = translator.translate([s.text for s in segments], language, target, ctx)
    ass_path = subtitle_output_path(media_path, f"{language}-{target}", ".ass")
    ass_path.write_text(to_bilingual_ass(segments, translations), encoding="utf-8")
    return ass_path
