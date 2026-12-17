"""主窗口里不依赖 libmpv 的编排逻辑。MainWindow 需要真实 mpv 才能构建，这里用替身对象直接调用方法。"""

from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from inkplayer.features.subtitles.service import SubtitleResult  # noqa: E402
from inkplayer.ui.main_window import MainWindow  # noqa: E402


def _window_stub(current: Path) -> SimpleNamespace:
    return SimpleNamespace(
        _player=SimpleNamespace(current_path=current),
        attached=[], messages=[],
        _attach_subtitle=None, _show_status_message=None,
    )


def _wire(stub: SimpleNamespace) -> SimpleNamespace:
    stub._attach_subtitle = stub.attached.append
    stub._show_status_message = stub.messages.append
    return stub


def test_subtitles_not_attached_after_switching_to_another_video(tmp_path):
    # 回归：识别 A 片期间切到 B 片，完成后 A 的字幕被挂到 B 上并被选中
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    stub = _wire(_window_stub(current=b))
    MainWindow._on_subtitles_ready(stub, a, SubtitleResult(tmp_path / "a.ja.srt"))
    assert stub.attached == []
    assert "a.mp4" in stub.messages[0] and "a.ja.srt" in stub.messages[0]


def test_subtitles_attached_when_still_playing_same_video(tmp_path):
    a = tmp_path / "a.mp4"
    stub = _wire(_window_stub(current=a))
    MainWindow._on_subtitles_ready(stub, a, SubtitleResult(tmp_path / "a.ja.srt"))
    assert stub.attached == [tmp_path / "a.ja.srt"]
