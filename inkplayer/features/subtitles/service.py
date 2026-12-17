"""字幕生成流程编排：翻译预检 -> 模型准备 -> 识别 -> 写 SRT -> （可选）翻译 -> 写双语 ASS。"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

from inkplayer.core import model_manager
from inkplayer.core.cancellation import TaskCancelled, TaskContext
from inkplayer.core.config import AsrConfig, TranslateConfig, cache_dir
from inkplayer.core.gpu import resolve_device
from inkplayer.features.subtitles import asr
from inkplayer.features.subtitles.srt_writer import fix_timeline, to_bilingual_ass, to_srt
from inkplayer.features.subtitles.translate import NllbTranslator, OnlineTranslator, Translator, to_nllb_code

logger = logging.getLogger(__name__)

CACHE_KEY_CHARS = 10


class NoSpeechError(Exception):
    """整段媒体没有识别出任何语音。"""


@dataclass(frozen=True)
class SubtitleResult:
    path: Path  # 要挂载的字幕：双语 ASS；未翻译或翻译失败时为 SRT
    warning: str = ""  # 非致命问题（如翻译失败但识别结果已保存），需要提示用户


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


def check_translation_ready(cfg: TranslateConfig, hf_endpoint: str, source_language: str) -> None:
    """识别动辄几十分钟，能提前发现的翻译问题（语言不支持、在线配置不全、离线模型未下载）都在识别前处理掉。
    源语言要等识别后才知道（自动检测时），那部分只能在翻译时报错。"""
    if cfg.backend == "offline":
        to_nllb_code(cfg.target_language)
        if source_language:
            to_nllb_code(source_language)
        model_manager.ensure_model(cfg.offline_model, hf_endpoint)
    elif cfg.backend == "online":
        OnlineTranslator(cfg.api_base_url, cfg.api_key, cfg.api_model)  # 构造时校验配置是否完整
    else:
        raise ValueError(f"未知翻译后端 {cfg.backend!r}")


def generate_subtitles(
    media_path: Path,
    asr_cfg: AsrConfig,
    translate_cfg: TranslateConfig | None,
    hf_endpoint: str,
    ctx: TaskContext,
) -> SubtitleResult:
    """不翻译时返回 SRT，翻译成功时返回双语 ASS；翻译失败时仍返回已保存的 SRT，并带上警告。"""
    if translate_cfg is not None:
        ctx.report(None, "检查翻译设置")
        check_translation_ready(translate_cfg, hf_endpoint, asr_cfg.language)
    device = resolve_device(asr_cfg.device)
    ctx.report(None, "准备语音模型")
    model_dir = model_manager.ensure_model(asr_cfg.model, hf_endpoint)

    segments, language = asr.transcribe(media_path, model_dir, device, asr_cfg.language, ctx)
    if not segments:  # 纯音乐，或语音检测把全部内容过滤掉了；不写空文件、不报"完成"
        raise NoSpeechError("没有识别到语音（可能是纯音乐，或音量太低被语音检测过滤掉了）")
    segments = fix_timeline(segments)
    srt_path = subtitle_output_path(media_path, language, ".srt")
    srt_path.write_text(to_srt(segments), encoding="utf-8")
    logger.info("字幕识别完成 segments=%d lang=%s path=%s", len(segments), language, srt_path)
    target = translate_cfg.target_language if translate_cfg else language
    if translate_cfg is None or target == language:
        return SubtitleResult(srt_path)

    ctx.report(None, "准备翻译")
    try:
        translator = build_translator(translate_cfg, hf_endpoint, device)
        translations = translator.translate([s.text for s in segments], language, target, ctx)
    except TaskCancelled:
        raise
    except Exception as exc:  # 识别结果已经保存，翻译失败不能让几十分钟的识别白做
        logger.exception("翻译失败，改为加载识别出的原文字幕 path=%s", srt_path)
        return SubtitleResult(srt_path, warning=f"翻译失败，已加载识别出的原文字幕。\n\n{exc}")
    ass_path = subtitle_output_path(media_path, f"{language}-{target}", ".ass")
    ass_path.write_text(to_bilingual_ass(segments, translations), encoding="utf-8")
    return SubtitleResult(ass_path)
