import pytest

from inkplayer.core.cancellation import TaskContext
from inkplayer.features.subtitles.translate import (
    OnlineTranslator, TranslationError, parse_numbered_lines, to_nllb_code,
)


def test_numbered_lines_may_come_out_of_order():
    assert parse_numbered_lines("2|b\n1|a\nnoise", 2) == ["a", "b"]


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
