"""字幕翻译：离线 NLLB-200（CTranslate2）或 OpenAI 兼容的在线接口。"""

from __future__ import annotations

import http.client
import json
import logging
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Protocol

from inkplayer.core.cancellation import TaskCancelled, TaskContext
from inkplayer.core.gpu import ensure_cuda_dll_paths

logger = logging.getLogger(__name__)

OFFLINE_BATCH_SIZE = 32
OFFLINE_BEAM_SIZE = 4
ONLINE_BATCH_SIZE = 40
ONLINE_TIMEOUT_S = 120
ONLINE_MAX_ATTEMPTS = 3
ONLINE_RETRY_BASE_S = 2.0
ONLINE_RETRY_MAX_WAIT_S = 30.0
RETRYABLE_HTTP_CODES = frozenset({408, 409, 425, 429, 500, 502, 503, 504})
ERROR_BODY_PREVIEW_CHARS = 300

# Whisper 语言代码（目标语言也可以写 zh-TW 这类地区写法）-> NLLB 语言代码，键为小写，按需补充
WHISPER_TO_NLLB = {
    "zh": "zho_Hans", "zh-cn": "zho_Hans", "zh-hans": "zho_Hans",
    "zh-tw": "zho_Hant", "zh-hk": "zho_Hant", "zh-hant": "zho_Hant",
    "yue": "yue_Hant",  # Whisper large-v3 / turbo 会把粤语识别为 yue
    "en": "eng_Latn", "ja": "jpn_Jpan", "ko": "kor_Hang",
    "fr": "fra_Latn", "de": "deu_Latn", "es": "spa_Latn", "ru": "rus_Cyrl",
    "pt": "por_Latn", "it": "ita_Latn", "vi": "vie_Latn", "th": "tha_Thai",
    "id": "ind_Latn", "ar": "arb_Arab",
    "nl": "nld_Latn", "tr": "tur_Latn", "uk": "ukr_Cyrl", "pl": "pol_Latn", "hi": "hin_Deva",
}


class TranslationError(Exception):
    pass


class Translator(Protocol):
    def translate(self, texts: list[str], source: str, target: str, ctx: TaskContext) -> list[str]: ...


def to_nllb_code(whisper_code: str) -> str:
    try:
        return WHISPER_TO_NLLB[whisper_code.strip().lower()]
    except KeyError:
        raise TranslationError(f"离线翻译暂不支持语言 {whisper_code!r}") from None


def _batches(items: list[str], size: int):
    for start in range(0, len(items), size):
        yield start, items[start:start + size]


class NllbTranslator:
    def __init__(self, model_dir: Path, tokenizer_dir: Path, device: str) -> None:
        ensure_cuda_dll_paths()
        import ctranslate2

        self._translator = ctranslate2.Translator(str(model_dir), device=device)
        self._tokenizer_dir = tokenizer_dir

    def translate(self, texts: list[str], source: str, target: str, ctx: TaskContext) -> list[str]:
        from transformers import AutoTokenizer

        src_code, tgt_code = to_nllb_code(source), to_nllb_code(target)
        tokenizer = AutoTokenizer.from_pretrained(str(self._tokenizer_dir), src_lang=src_code)
        results: list[str] = []
        for start, batch in _batches(texts, OFFLINE_BATCH_SIZE):
            ctx.check_cancelled()
            ctx.report(start / len(texts), f"翻译中 {start}/{len(texts)}")
            sources = [tokenizer.convert_ids_to_tokens(tokenizer.encode(t)) for t in batch]
            outputs = self._translator.translate_batch(
                sources, target_prefix=[[tgt_code]] * len(batch), beam_size=OFFLINE_BEAM_SIZE
            )
            for out in outputs:
                tokens = out.hypotheses[0][1:]  # 去掉开头的目标语言标记
                results.append(tokenizer.decode(tokenizer.convert_tokens_to_ids(tokens), skip_special_tokens=True))
        return results


_NUMBERED_LINE = re.compile(r"^\s*(\d+)\s*\|(.*)$")


class IncompleteTranslationError(TranslationError):
    """模型回复的编号行不完整（合并或漏掉了行）。"""


class TransientTranslationError(TranslationError):
    """限流、服务端错误或网络问题，稍后重试可能成功。"""

    def __init__(self, message: str, retry_after_s: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_s = retry_after_s


def parse_numbered_lines(content: str, expected: int) -> list[str]:
    """解析 `序号|译文` 格式的回复，序号从 1 开始且必须完整。
    紧跟在编号行后的无编号行是续行（模型把一句译成了两行），保留换行；
    空行之后、下一个编号行之前的内容视为模型附加的说明，忽略。"""
    found: dict[int, str] = {}
    current: int | None = None
    for line in content.splitlines():
        match = _NUMBERED_LINE.match(line)
        if match:
            current = int(match.group(1))
            found[current] = match.group(2).strip()
        elif not line.strip():
            current = None
        elif current is not None:
            found[current] = f"{found[current]}\n{line.strip()}"
    missing = [i for i in range(1, expected + 1) if i not in found]
    if missing:
        raise IncompleteTranslationError(f"在线翻译结果缺少第 {missing[:5]} 行（共 {expected} 行）")
    return [found[i] for i in range(1, expected + 1)]


def _retry_after_seconds(headers) -> float | None:
    value = headers.get("Retry-After") if headers is not None else None
    try:
        return float(value) if value is not None else None
    except ValueError:  # 也可能是 HTTP 日期格式，这种情况按指数退避处理
        return None


class OnlineTranslator:
    """调用 OpenAI 兼容的 /chat/completions 接口。API Key 不写入日志。"""

    def __init__(self, base_url: str, api_key: str, model: str) -> None:
        if not (base_url and api_key and model):
            raise TranslationError("在线翻译需要在设置中填写 API 地址、Key 和模型名")
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._api_key = api_key
        self._model = model

    def translate(self, texts: list[str], source: str, target: str, ctx: TaskContext) -> list[str]:
        results: list[str] = []
        for start, batch in _batches(texts, ONLINE_BATCH_SIZE):
            ctx.check_cancelled()
            ctx.report(start / len(texts), f"翻译中 {start}/{len(texts)}")
            results.extend(self._translate_batch(batch, source, target, ctx))
        return results

    def _translate_batch(self, batch: list[str], source: str, target: str, ctx: TaskContext) -> list[str]:
        """模型合并或漏掉行时，把这一批拆成两半分别重试，直到单行。"""
        numbered = "\n".join(f"{i}|{t.replace(chr(10), ' ')}" for i, t in enumerate(batch, start=1))
        try:
            return parse_numbered_lines(self._chat_with_retry(numbered, source, target, ctx), len(batch))
        except IncompleteTranslationError:
            if len(batch) == 1:
                raise
            logger.warning("在线翻译结果缺行，拆分重试 lines=%d", len(batch))
            mid = len(batch) // 2
            return (self._translate_batch(batch[:mid], source, target, ctx)
                    + self._translate_batch(batch[mid:], source, target, ctx))

    def _chat_with_retry(self, numbered: str, source: str, target: str, ctx: TaskContext) -> str:
        for attempt in range(1, ONLINE_MAX_ATTEMPTS + 1):
            try:
                return self._chat(numbered, source, target)
            except TransientTranslationError as exc:
                if attempt == ONLINE_MAX_ATTEMPTS:
                    raise
                wait_s = min(exc.retry_after_s or ONLINE_RETRY_BASE_S * 2 ** (attempt - 1), ONLINE_RETRY_MAX_WAIT_S)
                logger.warning("在线翻译暂时失败，%.1f 秒后重试 attempt=%d error=%s", wait_s, attempt, exc)
                ctx.report(None, f"在线翻译暂时失败，{wait_s:.0f} 秒后重试")
                if ctx.cancel_event.wait(wait_s):
                    raise TaskCancelled() from exc
        raise AssertionError("unreachable")

    def _chat(self, numbered: str, source: str, target: str) -> str:
        system = (
            f"You translate video subtitles from language code '{source}' to '{target}'. "
            "Each input line is '<number>|<text>'. Output every line in the same '<number>|<translation>' "
            "format, one per line, same numbering, no extra commentary."
        )
        payload = {
            "model": self._model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": numbered}],
            "temperature": 0.2,
        }
        request = urllib.request.Request(
            self._url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._api_key}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=ONLINE_TIMEOUT_S) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            preview = exc.read().decode("utf-8", "replace")[:ERROR_BODY_PREVIEW_CHARS]
            message = f"在线翻译 HTTP {exc.code}: {preview}"
            if exc.code in RETRYABLE_HTTP_CODES:
                raise TransientTranslationError(message, _retry_after_seconds(exc.headers)) from exc
            raise TranslationError(message) from exc
        except (OSError, http.client.HTTPException) as exc:  # 含 URLError、超时、连接被重置 / 断开
            raise TransientTranslationError(f"在线翻译请求失败: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise TranslationError(f"在线翻译返回的不是 JSON: {exc}") from exc
        try:
            return body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise TranslationError("在线翻译返回格式不符合 OpenAI 兼容接口") from exc
