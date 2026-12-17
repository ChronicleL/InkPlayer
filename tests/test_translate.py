import io
import threading
import urllib.error

import pytest

from inkplayer.core.cancellation import TaskCancelled, TaskContext
from inkplayer.features.subtitles import translate
from inkplayer.features.subtitles.translate import (
    OnlineTranslator, TransientTranslationError, TranslationError, parse_numbered_lines, to_nllb_code,
)


def test_numbered_lines_may_come_out_of_order():
    assert parse_numbered_lines("2|b\n1|a\n\nHope this helps", 2) == ["a", "b"]


def test_translation_split_over_two_lines_is_kept():
    # 回归：续行被静默丢弃（审查实测 '1|first\nsecond line\n2|x' 只得到 'first'）
    assert parse_numbered_lines("Sure:\n1|first\nsecond line\n2|x", 2) == ["first\nsecond line", "x"]


def _http_error(code, headers=None):
    return urllib.error.HTTPError("https://example.invalid", code, "err", headers or {}, io.BytesIO(b"body"))


@pytest.mark.parametrize("raised, retryable, retry_after", [
    (_http_error(429, {"Retry-After": "7"}), True, 7.0),
    (_http_error(503), True, None),
    (ConnectionResetError("reset"), True, None),
    (_http_error(401), False, None),  # Key 错了，重试没用
])
def test_errors_classified_for_retry(monkeypatch, raised, retryable, retry_after):
    def fail(*a, **k):
        raise raised

    monkeypatch.setattr(translate.urllib.request, "urlopen", fail)
    with pytest.raises(TranslationError) as info:
        OnlineTranslator("https://example.invalid/v1", "key", "m")._chat("1|a", "ja", "zh")
    assert isinstance(info.value, TransientTranslationError) is retryable
    if retryable:
        assert info.value.retry_after_s == retry_after


def _always_raise(exc, calls=None):
    def chat(*args):
        if calls is not None:
            calls.append(1)
        raise exc
    return chat


@pytest.fixture
def no_wait(monkeypatch):
    monkeypatch.setattr(translate, "ONLINE_RETRY_BASE_S", 0.0)


def test_transient_failures_are_retried_without_losing_earlier_batches(monkeypatch, no_wait):
    # 回归：38 批里第 30 批碰到 429，整个任务失败，前面付过费的批次全部丢弃
    translator = OnlineTranslator("https://example.invalid/v1", "key", "m")
    calls = {"n": 0}

    def flaky_chat(numbered, source, target):
        calls["n"] += 1
        if calls["n"] in (2, 3):  # 第 2 批前两次失败
            raise TransientTranslationError("HTTP 429")
        return "\n".join(f"{line.split('|')[0]}|T" for line in numbered.splitlines())

    monkeypatch.setattr(translator, "_chat", flaky_chat)
    out = translator.translate([f"s{i}" for i in range(80)], "ja", "zh", TaskContext())
    assert out == ["T"] * 80 and calls["n"] == 4


def test_gives_up_after_max_attempts(monkeypatch, no_wait):
    translator = OnlineTranslator("https://example.invalid/v1", "key", "m")
    calls = []
    monkeypatch.setattr(translator, "_chat", _always_raise(TransientTranslationError("503"), calls))
    with pytest.raises(TransientTranslationError):
        translator.translate(["a"], "ja", "zh", TaskContext())
    assert len(calls) == translate.ONLINE_MAX_ATTEMPTS


def test_non_retryable_error_is_not_retried(monkeypatch, no_wait):
    translator = OnlineTranslator("https://example.invalid/v1", "key", "m")
    calls = []
    monkeypatch.setattr(translator, "_chat", _always_raise(TranslationError("401"), calls))
    with pytest.raises(TranslationError):
        translator.translate(["a"], "ja", "zh", TaskContext())
    assert len(calls) == 1


def test_batch_with_missing_lines_is_split_and_retried(monkeypatch):
    # 模型把两行合成一行时，整批作废会让整个任务失败；拆小后单行总能对齐
    translator = OnlineTranslator("https://example.invalid/v1", "key", "m")

    def merging_chat(numbered, source, target):
        lines = numbered.splitlines()
        if len(lines) > 2:
            lines = lines[:-1]  # 漏掉最后一行
        return "\n".join(f"{line.split('|')[0]}|T{line.split('|')[1]}" for line in lines)

    monkeypatch.setattr(translator, "_chat", merging_chat)
    texts = [f"s{i}" for i in range(8)]
    assert translator.translate(texts, "ja", "zh", TaskContext()) == [f"T{t}" for t in texts]


def test_cancel_during_retry_wait(monkeypatch):
    translator = OnlineTranslator("https://example.invalid/v1", "key", "m")
    monkeypatch.setattr(translator, "_chat", _always_raise(TransientTranslationError("429", 30.0)))
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(TaskCancelled):
        translator.translate(["a"], "ja", "zh", TaskContext(cancel_event=cancel))


def test_missing_line_fails_instead_of_misaligning_subtitles():
    # 少一行时如果静默补齐，后面所有字幕都会错位
    with pytest.raises(TranslationError):
        parse_numbered_lines("1|a\n3|c", 3)


def test_unknown_language_for_offline_translation():
    assert to_nllb_code("ja") == "jpn_Jpan"
    with pytest.raises(TranslationError):
        to_nllb_code("xx")


def test_online_requires_complete_settings():
    with pytest.raises(TranslationError):
        OnlineTranslator("https://example.invalid/v1", "", "model")


def test_online_batches_and_flattens_newlines(monkeypatch):
    translator = OnlineTranslator("https://example.invalid/v1", "key", "model")
    sent = []

    def fake_chat(numbered, source, target):
        sent.append(numbered)
        lines = numbered.splitlines()
        return "\n".join(f"{line.split('|', 1)[0]}|T{line.split('|', 1)[1]}" for line in lines)

    monkeypatch.setattr(translator, "_chat", fake_chat)
    texts = [f"s{i}" for i in range(45)] + ["two\nlines"]
    out = translator.translate(texts, "ja", "zh", TaskContext())
    assert len(sent) == 2  # 46 行按 40 行一批
    assert out[0] == "Ts0" and out[-1] == "Ttwo lines"
